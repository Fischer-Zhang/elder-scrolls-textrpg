"""Web 版的渲染與輸入接層(本專案已 Web-only,終端版已移除)。

把所有畫面輸出 / 輸入收斂在這層,規則邏輯不直接碰 IO。
渲染走 rich → 錄製用 Console → 匯出 HTML(供 web 前端顯示尚未原生化的面板),
或直接 `_emit_view()` 發原生 view block;輸入一律走 `_web_prompt()`。
"""

from __future__ import annotations

from rich import box
from rich.align import Align
from rich.columns import Columns
from rich.console import Console, Group
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text
from rich.tree import Tree

from tesrpg import formulas
from tesrpg.gamedata import GameData
from tesrpg.models import Character
from tesrpg.state import GameState
from tesrpg.systems import achievements, mastery

console = Console()

# --- Web 後端接點(單人/本機;終端模式 _web=None 時完全惰性)----------------
# launcher 呼叫 use_web_backend() 後:`console` 換成錄製用 Console,5 個輸入原語
# 改走 _web_prompt()(沖出累積畫面 HTML + 輸入規格 → backend,阻塞等回覆)。
# 渲染函式一律不動(照常 console.print → 錄進緩衝)。
_web = None
_hud_state = None       # web:常駐 HUD 的資料來源(同一 state 物件就地變動 → 即時值)
_hud_gamedata = None    # web HUD 顯示隊伍同伴所需(同伴 HP 由 party 系統算,需 gamedata)
_hud_allies = None      # web HUD:當前情境召喚物清單(地城預召喚;非戰鬥時 None)


def _party_status(char, gamedata) -> list:
    """當前隊伍同伴狀態(名稱 + HP + 負傷),供持久狀態條。無 gamedata → 空。"""
    if gamedata is None:
        return []
    from tesrpg.systems import party
    out = []
    for cid in getattr(char, "companions", []) or []:
        if cid not in gamedata.companions:
            continue
        out.append({"name": gamedata.companions[cid].get("name", cid),
                    "hp": [party.current_hp(char, gamedata, cid), party.max_hp(char, gamedata, cid)],
                    "downed": party.is_downed(char, gamedata, cid)})
    return out


def _is_persistent_servant(a) -> bool:
    """HUD「永駐」標記:契僕(R203b)或屍僕(R203d)——不逾時者。單一出處在 systems.combat.is_persistent_servant(console 不在頂層依賴 systems)。"""
    from tesrpg.systems import combat as _combat
    return _combat.is_persistent_servant(a)


def _allies_status(allies) -> list:
    """當前召喚物狀態(名稱 + HP + 剩餘回合),供持久狀態條。"""
    return [{"name": a.name, "hp": [max(0, int(a.health)), int(a.max_health)],
             "turns": getattr(a, "summon_turns", None), "anchor": _is_persistent_servant(a)}
            for a in (allies or [])
            if a.health > 0 and (getattr(a, "summon_turns", None) is None or a.summon_turns > 0)]


def _renown_title(c) -> str | None:
    """R101 聲望稱號(由 fame 衍生;tier0=無 → None)。惡名稱號另由 crime.notoriety_title。"""
    from tesrpg.systems import renown
    return renown.renown_title(c) or None


def _cover_badge(c, gamedata=None) -> str | None:
    """R100 雙面間諜狀態徽記(掩護公會 · 密 secrecy · 忠 loyalty · 知情者警示);非臥底回 None。"""
    from tesrpg.systems import undercover
    if not undercover.on_mission(c):
        return None
    b = (gamedata.factions.get(c.cover_guild, {}) or {}).get("name", c.cover_guild) if gamedata else c.cover_guild
    s = f"🎭 臥底·掩護{b}·密{c.cover_secrecy}·忠{c.cover_loyalty:+d}"
    if c.cover_knower:
        s += "·⚠知情者"
    return s


def _blessing_badge(c, now=None) -> str | None:
    """R107 九神祝福徽記(⛪ 某神之佑·帶剩餘時數);無祝福回 None。時基剔除由 game_loop update 負責。
    R114:傳 now(絕對小時)才顯「餘 N 時」(修 F1 半 bug:唯一呼叫點原不傳 now)。"""
    from tesrpg.systems import divines
    label = divines.blessing_label(c, now)
    return f"⛪ {label}" if label else None


# --- 增益與狀態(R114 資訊可見性:限時增益/持續狀態 單一資料源)---------------
_SPELLFX_CN = {"charm": "魅惑術", "invisibility": "隱形術", "feather": "羽落術", "detect_life": "偵知生物",
               "telekinesis": "念力術"}


def _timed_buffs(char: Character, now: int, gamedata: GameData, include_blessing: bool = True) -> list:
    """當前限時增益 [{label, remain, cls}]:藥水(potion_buffs)/實用幻術(spell_effects)/
    精神飽滿(well_rested)/(可選)九神祝福。remain=剩餘遊戲時(祝福 label 已內含 → None)。
    純讀,零 char 變動;各系統的到期剔除由 game_loop 各自 update 負責。"""
    from tesrpg.systems import potion_buff, spellfx, divines, meals, encumbrance
    lapse = {x["key"] for x in encumbrance.lapse_outlook(char, gamedata, now)}   # 超重修正:限時負重加成消退後會超重者(標籤加註)
    lapse_tag = "(⚠到期後超重)"
    out = []
    for b in getattr(char, "potion_buffs", []) or []:
        if potion_buff._valid(b) and b["expires_at"] > now:
            out.append({"label": potion_buff._buff_label(b["kind"], b["param"], b["magnitude"], gamedata),
                        "remain": b["expires_at"] - now, "cls": "good"})
    for e in getattr(char, "spell_effects", []) or []:
        if spellfx._valid(e) and e["expires_at"] > now:
            label = _SPELLFX_CN.get(e.get("kind"), str(e.get("kind")))
            if e.get("kind") == "feather" and "feather" in lapse:
                label += lapse_tag
            out.append({"label": label, "remain": e["expires_at"] - now, "cls": "good"})
    if getattr(char, "well_rested_until", 0) > now:
        out.append({"label": "精神飽滿(技能成長加速)", "remain": char.well_rested_until - now, "cls": "good"})
    meal = meals.active(char, gamedata, now)       # R231 階段 3:旅店用餐的飽食(單槽;標籤含效果文字)
    if meal:
        out.append({"label": meals.buff_label(char, gamedata) + (lapse_tag if "meal" in lapse else ""),
                    "remain": meal["expires_at"] - now, "cls": "good"})
    if include_blessing:
        b = getattr(char, "divine_blessing", None)
        # blessing_label 不查到期(剔除交 game_loop update)→ 此處自行過濾未到期者,免顯示殘留祝福
        if isinstance(b, dict) and isinstance(b.get("expires_at"), int) and b["expires_at"] > now:
            bl = divines.blessing_label(char, now)
            if bl:
                out.append({"label": f"⛪ {bl}", "remain": None, "cls": "good"})
    return out


def _status_flags(char: Character, state, gamedata: GameData, include_disease: bool = True) -> list:
    """持續狀態短標籤(詛咒潛伏/獸形/成癮/染病)—— 鏡像終端 status_line 的 extras,
    但**排除已有專屬 HUD chip 者**(吸血鬼階段/掩護/祝福/通緝)。web-only 下這些原本全隱形。
    `include_disease=False`:角色卡效果頁另列逐病明細 → 略去此處的「染病×N」計數避免重複。"""
    from tesrpg.systems import skooma
    out = []
    if not getattr(char, "is_vampire", False) and getattr(char, "vampire_infected_day", -1) >= 0:
        out.append("🦠 吸血熱潛伏")
    if getattr(char, "beast_form", False):
        out.append("🐺 獸形")
    elif getattr(char, "is_werewolf", False):
        out.append("🐺 狼人")
    elif getattr(char, "werewolf_infected_day", -1) >= 0:
        out.append("🌑 狼人熱潛伏")
    if skooma.is_high(char, state):
        out.append("🌙 月糖之醉")
    elif skooma.is_addicted(char):
        out.append("💀 斯庫瑪戒斷")
    if include_disease:
        n = len(getattr(char, "diseases", []) or [])
        if n:
            out.append(f"🩹 染病×{n}")
    if state is not None:                                  # R229 押運契約(行商押運):剩餘時間 / 逾期
        from tesrpg.systems import freight
        flag = freight.flag_text(char, gamedata, state.time.absolute_hours())
        if flag:
            out.append(flag)
    return out


def use_web_backend(backend, recording_console) -> None:
    global console, _web
    console = recording_console
    _web = backend


def _plain(markup: str) -> str:
    try:
        return Text.from_markup(markup).plain
    except Exception:
        return markup


def pct(p: float) -> int:
    """R197:機率 → 顯示用整數百分比(四捨五入)。`int(p * 100)` 會因浮點誤差少顯示 1%(0.58 * 100 = 57.99999…)。
    所有「給玩家看的機率」一律走此(事件檢定 chip、隱遁/撤退/威嚇/說服/開鎖/行竊…),同一機率不因畫面不同差 1%。"""
    return round(p * 100)


def guard_stance_numbers(char: Character, gamedata: GameData) -> tuple[int, int]:
    """R200 格擋姿態的顯示數字 (物理卸力%, 元素卸力%):取自 `combat.guard_stance_mitigation`(與實擲 `_guard_stance_factor`
    同一出處;含 R107 斯丹達爾之佑與總夾 0.60),戰鬥選單標籤與角色卡武器行共用;四捨五入(`pct`)。"""
    from tesrpg.systems import combat
    return (pct(combat.guard_stance_mitigation(char, gamedata, False)),
            pct(combat.guard_stance_mitigation(char, gamedata, True)))


def _web_prompt(spec: dict):
    """沖出殘餘畫面 HTML(未轉換面板的裸 <span> 片段)+ 輸入規格,阻塞等回覆。"""
    html = console.export_html(inline_styles=True, code_format="{code}", clear=True)
    return _web.prompt(html, spec, _hud_view())


def _hud_view():
    """常駐 HUD 的即時值(跨所有子畫面顯示 HP/MP/體力/金幣/時間)。無遊戲進行中→None。"""
    if _hud_state is None:
        return None
    c = _hud_state.player
    now = _hud_state.time.absolute_hours()
    # R114 資訊可見性:限時增益(藥水/幻術/飽滿·祝福另有專屬 chip 故排除)+ 持續狀態(詛咒/成癮/病)
    buffs = _timed_buffs(c, now, _hud_gamedata, include_blessing=False) if _hud_gamedata else []
    statuses = _status_flags(c, _hud_state, _hud_gamedata) if _hud_gamedata else []
    w = mw = ob = None
    if _hud_gamedata is not None:
        from tesrpg.systems import encumbrance, inventory
        w, mw = inventory.total_weight(c, _hud_gamedata), inventory.max_weight(c, _hud_gamedata)
        ob = encumbrance.badge(c, _hud_gamedata)         # R232 超重徽記(超重才有:{pct, stage, text, tip};沒超重 None)
    v = {"name": c.name, "level": c.level, "time": _hud_state.time.label(),
         "hp": [int(c.health), int(c.max_health)],
         "mp": [int(c.magicka), int(c.max_magicka)],
         "fp": [int(c.fatigue), int(c.max_fatigue)],
         "gold": c.gold, "bounty": sum(c.bounties.values()),
         "can_level": c.can_level_up(), "vampire": None, "cover": _cover_badge(c, _hud_gamedata),
         "blessing": _blessing_badge(c, now),
         "renown": _renown_title(c),               # R101 聲望稱號(live·原僅在死 _status_view 從不上 web)
         "souls": getattr(c, "soul_tokens", 0),    # R106 死靈師靈魂 token(>0 才顯 chip;非死靈師恆 0)
         "buffs": [{"label": b["label"], "remain": b["remain"]} for b in buffs],
         "statuses": statuses,
         "encumbered": bool(w is not None and mw and w > mw * 0.9),   # ⚖ 將滿(>90%)
         "overload": ob,                                            # R232 ⚖ 超重 N%·階段(有懲罰時取代「將滿」chip;title = 各管道效果)
         "party": _party_status(c, _hud_gamedata), "allies": _allies_status(_hud_allies)}
    if getattr(c, "is_vampire", False):
        from tesrpg.systems import vampirism
        v["vampire"] = vampirism.STAGE_NAMES[min(3, max(0, c.vampire_stage))]
    return v


def clear_hud() -> None:
    """一局結束、回到主選單時清掉常駐 HUD,使下一局/重開的主選單不殘留前一角色的
    血條/金幣(web;主選單無進行中角色 → HUD 應隱藏)。終端模式無副作用。"""
    global _hud_state, _hud_gamedata, _hud_allies
    _hud_state = None
    _hud_gamedata = None
    _hud_allies = None


def _emit_view(name: str, data) -> None:
    """web 模式:把一個面板渲成原生 view block(先沖出未轉換面板的殘餘 HTML 以保序)。"""
    html = console.export_html(inline_styles=True, code_format="{code}", clear=True)
    _web.add_block(html, name, data)


def clear_screen() -> None:
    """清空 #screen 狀態快照(web)——離開帶面板的子畫面(如創角開局一覽)後呼叫,
    使後續純選單畫面不殘留前一面板。終端模式無副作用。"""
    if _web is not None:
        html = console.export_html(inline_styles=True, code_format="{code}", clear=True)
        _web.clear_block(html)


_fmt_console = None


def _markup_html(markup: str) -> str:
    """把一行 rich 標記渲成彩色 HTML span(供 log/flavor 行原生顯示;非等寬框線)。"""
    global _fmt_console
    if _fmt_console is None:
        import io
        import os
        _fmt_console = Console(record=True, file=open(os.devnull, "w"), width=400,
                               force_terminal=True, color_system="truecolor")
    _fmt_console.print(Text.from_markup(markup))
    return _fmt_console.export_html(inline_styles=True, code_format="{code}", clear=True).strip()


def _emit_log(markup: str, ephemeral: bool = False) -> None:
    """web 模式:一行 log/flavor → log block(無框彩色文字行)。
    ephemeral=True(戰鬥流水帳)→ 只顯於「本回合」區、退役時不入永久故事日誌(D1)。"""
    pending = console.export_html(inline_styles=True, code_format="{code}", clear=True)
    _web.add_log(pending, _markup_html(markup), ephemeral)


# 通用原生面板列(供角色卡 sheet_* 子檢視)
def _kv(k, v) -> dict:
    return {"t": "kv", "k": str(k), "v": str(v)}


def _hd(s) -> dict:
    return {"t": "head", "s": str(s)}


def _ln(s, c=None) -> dict:
    return {"t": "line", "s": str(s), "c": c}


def _emit_panel(title: str, rows: list) -> None:
    _emit_view("panel", {"title": title, "rows": rows})


# --- web view-models(原生 HTML 渲染用;與終端渲染函式同源資料,客戶端畫成元件)-----
# (R101 聲望稱號/血脈/掩護/祝福等即時狀態改由常駐 HUD `_hud_view` 顯示;
#  舊 `_status_view`「status 卡」在 web 從不發送〔status_line 直接回 HUD〕→ 已移除死碼。)
def _location_view(char: Character, gamedata: GameData, brief: bool = False) -> dict:
    from tesrpg.systems import landmarks, politics, world, quests
    loc = gamedata.location(char.location_id)
    v = {"name": loc["name"], "province": loc["province"],
         "type": LOC_TYPE_NAME.get(loc["type"], loc["type"]), "danger": loc.get("danger", 0),
         "desc": loc["desc"], "landmark": None, "ruler": None,
         "faction": None, "bloc": None, "exits": [],
         "tracked": quests.tracked_lines(char, gamedata) if not brief else [],   # R114 F3:常駐追蹤中任務
         # R160b 就地易讀性:本地設施 chips(公會/服務/馬廄/房產·訓練師標宗師技·法師公會標學派)——
         #   此前地點卡無服務欄,站在城裡竟比地圖點節點還不清楚;麵包屑(brief)不重畫故省略。
         "services": _town_facility_chips(gamedata, char.location_id) if not brief else [],
         "brief": brief}
    lm = gamedata.landmark_at(char.location_id)
    if lm and landmarks.is_discovered(char, char.location_id):
        v["landmark"] = {"name": lm["name"], "revisit": lm.get("revisit")}
    ruler = gamedata.ruler_at(char.location_id)
    if ruler:
        v["ruler"] = {"title": ruler["title"], "name": ruler["name"]}
        v["faction"] = politics.stance_label(politics.faction_of(char, gamedata, char.location_id))
        v["bloc"] = ruler.get("bloc_label")
    _f = world.travel_factor(char, gamedata)          # R197:出口時數 = 實際時數(與旅行選單 / 真正出發同源)
    for d, h in loc.get("links", {}).items():
        if not world.is_visible(char, gamedata, d):   # 隱藏地點(湮滅之門未開/已閉)不列為出口
            continue
        v["exits"].append({"name": gamedata.location(d)["name"], "hours": world.scaled_hours(h, _f), "key": "go:" + d})
    return v


def _sheet_view(char: Character, gamedata: GameData) -> dict:
    from tesrpg.systems import factions
    from tesrpg.systems import inventory as _inv
    cls = "自訂" if char.class_id == "custom" else gamedata.classes[char.class_id]["name"]
    return {
        "name": char.name, "race": gamedata.races[char.race]["name"],
        "sex": "男" if char.sex == "male" else "女",
        "sign": gamedata.birthsigns[char.birthsign]["name"], "cls": cls,
        "spec": formulas.SPEC_NAMES.get(char.specialization, char.specialization),
        "level": char.level,
        "level_xp": [int(char.level_xp), int(formulas.levelup_xp_threshold(char.level))],
        "hp": [int(char.health), int(char.max_health)],
        "mp": [int(char.magicka), int(char.max_magicka)],
        "fp": [int(char.fatigue), int(char.max_fatigue)],
        "encumbrance": _inv.max_weight(char, gamedata),     # R200:含羽落術 / 鞍袋(原只讀力量×5 → 有加成時顯示偏低)
        "encumbrance_tip": _carry_tip(char, gamedata),
        "overload": _overload_badge(char, gamedata),         # R232 超重徽記(沒超重 None)
        "gold": char.gold, "weapon": _plain(weapon_line(char, gamedata)),
        "armor": _armor_display(char, gamedata), "armor_tip": _armor_tip(char, gamedata),
        "barter": _barter_display(char, gamedata), "barter_tip": _barter_tip(char, gamedata),   # R222:議價看得見

        "resist": _resist_summary(char, gamedata),
        "fame": char.fame, "infamy": char.infamy, "bounty": sum(char.bounties.values()),
        "attrs": [{"name": formulas.ATTRIBUTE_NAMES[k], "value": char.attr(k),
                   "favored": k in char.favored_attributes} for k in formulas.ATTRIBUTES],
        "skills": {s: [{"name": gamedata.skill_name(sid), "level": char.skill(sid),
                        "major": char.is_major_skill(sid)} for sid in gamedata.skills_by_spec(s)]
                   for s in ("combat", "magic", "stealth")},
        "spec_names": {s: formulas.SPEC_NAMES[s] for s in ("combat", "magic", "stealth")},
        "masteries": [{"name": e["name"], "skill": gamedata.skill_name(e["skill"]),
                       "threshold": e["threshold"], "desc": e["desc"]}
                      for e in mastery.unlocked(char, gamedata)],
        "guilds": [f"{gamedata.factions[f]['name']}「{factions.rank_name(char, gamedata, f)}」"
                   for f in char.factions if f in gamedata.factions],
        "effects": [_effect_label(e) for e in char.active_effects],
        "origin": gamedata.origins.get(char.origin, {}).get("name", ""),
        "origin_blurb": gamedata.origins.get(char.origin, {}).get("blurb", ""),
        "intro_quest": _active_origin_quest(char, gamedata),
    }


def _echo_label(entity, e: dict, seen: set) -> str | None:
    """R190 餘韻標籤「破綻·踉」:僅當該狀態的實際效果已消失才顯示(否則與原標籤重複);同一 of 只顯一次。
    餘韻是純讀取用標記(看破/獵手之眼的『下一擊仍算受制』窗口),讓玩家看得見為何補傷仍在。"""
    of = e.get("of")
    if of in seen or any(x.get("kind") == of and x.get("turns", 0) > 0 for x in entity.active_effects):
        return None
    seen.add(of)
    return f"破綻·{_STATUS_TAG.get(of, of)}"


def _status_tags_list(entity, echo: bool = False) -> list:
    out = []
    seen: set = set()
    for e in entity.active_effects:
        if e.get("turns", 0) <= 0 or e["kind"] in _HIDDEN_TAG_KINDS:   # R125:略過純內部記帳標記
            continue
        kind = e["kind"]
        if kind == "echo":                    # R190 餘韻:只在敵方卡片(echo=True)顯示
            label = _echo_label(entity, e, seen) if echo else None
            if label:
                out.append({"s": label, "good": False})
            continue
        good = True if kind in _BUFF_KINDS else (False if kind in _STATUS_TAG else None)
        out.append({"s": f"{_tag_name(e)}{_tag_num(e)}", "good": good})
    return out


def _combatant(ent, idx=None, down=False, echo: bool = False) -> dict:
    return {"name": ent.name, "idx": idx, "down": down,
            "hp": [max(0, int(ent.health)), int(ent.max_health)],
            "mp": [max(0, int(getattr(ent, "magicka", 0))), int(getattr(ent, "max_magicka", 0))],
            "fp": [int(getattr(ent, "fatigue", 0)), int(getattr(ent, "max_fatigue", 0))],
            "tags": [] if down else _status_tags_list(ent, echo=echo)}


def _player_state_tags(player, gamedata, enemies=()) -> list:
    """R197 戰鬥卡片(我方)的可見性標籤:體力懲罰 + 二次呼吸狀態。數字一律取自 systems.combat 的純讀函式
    (命中 = 真實命中鏈〔含武器速度 / 里程碑 / 0.95 上限〕的實際損失、法效 = 施法實際用的式子 → 預覽 = 實擲;
    命中本就頂著上限的構築不亮「命中−N%」)。`tip` = 滑鼠停留說明(前端 title);敵方 / 同伴卡片不帶。"""
    from tesrpg.systems import combat as _combat, mastery as _mastery   # 區域匯入(慣例:console 不在頂層依賴 systems)
    out = []
    fv = _combat.fatigue_penalty_view(player, gamedata, enemies)
    if fv:
        hit, power, evasion = pct(fv["hit"]), pct(fv["power"]), pct(fv["evasion"])
        parts, tips = [], []
        if hit >= 1:
            parts.append(f"命中−{hit}%")
            tips.append(f"普通攻擊命中率 −{hit} 個百分點(已計入武器速度、里程碑與 {pct(formulas.HIT_CHANCE_CEIL)}% 命中上限後的實際損失,取在場敵人中最大者;"
                        f"出招會先耗體力再擲命中,故以出招後的體力計)")
        elif fv["hit_nominal"] >= _combat.FATIGUE_TAG_MIN:
            tips.append(f"你的普通攻擊命中已頂著上限,體力不足(公式上 −{pct(fv['hit_nominal'])} 個百分點)對命中幾乎無損")
        if evasion >= 1:                                   # R235:閃避併入體力曲線(不再是歸零才砍半的懸崖)
            parts.append(f"閃避−{evasion}%")
            tips.append(f"閃避值 ×{fv['evasion_mult']:.2f}:敵方攻擊命中你的機率最多 +{evasion} 個百分點"
                        f"(已計入 {pct(formulas.EVASION_TOTAL_CAP)}% 閃避上限與超重;敵方在你出手之後才攻擊,故以出招後的體力計;"
                        f"命中率本來就很低的弱敵,實際增幅較小)")
        if fv["caster"] and power >= 1:
            parts.append(f"法效−{power}%")
            tips.append(f"法術效果 −{power}%(以出招前的體力計)")
        tip = ("體力偏低的懲罰:" + ";".join(tips) + "。") if tips else ""
        tip += ("力竭時另有:格擋姿態暫停、盾牆會落下(須重立)。" if fv["exhausted"] else "體力恢復後消失。")
        red_pct = pct(_combat.FATIGUE_TAG_RED)             # 紅字看「畫面上顯示的數字」(四捨五入後)≥ 門檻,與 chip 同口徑(R235 審查 N4:原用原始值 →
        red = (fv["exhausted"] or hit >= red_pct or evasion >= red_pct                   # 原始 9.6% 顯示「命中−10%」卻不紅)
               or (fv["caster"] and power >= red_pct))
        out.append({"s": " ".join(["力竭" if fv["exhausted"] else "體力不足"] + parts),
                    "good": False if red else None, "tip": tip})
    status = _combat.second_breath_status(player, gamedata) if gamedata is not None else None
    if status:
        below = pct(_mastery.second_breath(player, gamedata)["below"])
        out.append({"s": "二次呼吸 " + ("可用" if status == "available" else "已用"),
                    "good": True if status == "available" else None,
                    "tip": f"運動 100 里程碑:每場戰鬥一次,體力降到 {below}% 以下時,於你的回合開頭免耗回合回一次調息量。"})
    qs = _combat.quick_seal_status(player, gamedata) if gamedata is not None else None   # R203c 瞬發契印(與選單閘共用本場已用記帳)
    if qs:
        out.append({"s": "瞬發契印 " + ("可用" if qs == "available" else "已用"),
                    "good": True if qs == "available" else None,
                    "tip": "召喚 75 里程碑:每場戰鬥第一道召喚系法術(召喚 / 復生 / 束縛)不耗你的回合,施放後仍可行動;"
                           "你的非亡者召喚物被擊殺後,契印重新凝聚(最多存一次)。"})
    qw = _combat.quick_ward_status(player, gamedata) if gamedata is not None else None   # R215 瞬發護體(與選單閘共用本場已用記帳)
    if qw:
        out.append({"s": "瞬發護體 " + ("可用" if qw == "available" else "已用"),
                    "good": True if qw == "available" else None,
                    "tip": "變化 75 里程碑:每場戰鬥第一道自我護盾(橡木膚 / 石膚 / 鐵膚)不耗你的回合,施放後仍可行動(一場一次)。"})
    return out


def _combat_view(player: Character, allies: list, enemies: list, show_echo: bool = False) -> dict:
    # R190 餘韻標籤「破綻·X」只給持有狀態加乘里程碑(mastery.exploit_reader)的玩家看;show_echo 由呼叫端依 gamedata 算。
    # 存活敵人先列(帶 0-based key 對齊 _choose_enemy_target 目標選單);已倒下者集中到末尾:
    # ≤2 具照列(strikethrough),>2 具收束成單列「☠ 已倒下 ×N」(D4:召喚波/群戰屍體不再洗版)。
    foes, n = [], 0
    for e in enemies:
        if e.health > 0:
            n += 1
            foes.append({**_combatant(e, idx=n, echo=show_echo), "key": str(n - 1)})
    down_list = [e for e in enemies if e.health <= 0]
    if len(down_list) <= 2:
        foes += [_combatant(e, down=True) for e in down_list]
    else:
        foes.append({"name": f"已倒下 ×{len(down_list)}", "down": True, "collapsed": True})
    me = _combatant(player)
    me["tags"] = _player_state_tags(player, _hud_gamedata, enemies) + me["tags"]   # R197:體力懲罰 / 二次呼吸(只給玩家本人)
    return {"me": me, "has_fp": True,
            "allies": [_combatant(a) for a in allies if a.health > 0], "enemies": foes}


def _legacy_view(s: dict) -> dict:
    origins = []   # 身世:出身/詛咒/血業/功業/精通
    for key in ("origin", "condition", "lycanthropy", "addiction", "dark_deeds", "comrade", "loyalty",
                "dominion", "homestead"):
        label = {"origin": "出身", "condition": "詛咒", "lycanthropy": "獸血", "addiction": "癮疾",
                 "dark_deeds": "血業", "comrade": "羈絆", "loyalty": "忠誠", "dominion": "功業",
                 "homestead": "家業"}[key]
        if s.get(key):
            origins.append([label, str(s[key])])
    if s.get("masteries"):
        origins.append(["精通", "、".join(s["masteries"])])

    life = [["等級", str(s["level"])],
            ["在世", f"{s['years']} 年 {s['days']} 天"],
            ["足跡", f"踏遍 {s['places_visited']}/{s['total_locations']} 處地點"]]
    if s.get("total_landmarks"):
        life.append(["奇景", f"尋得 {s.get('landmarks_found', 0)}/{s['total_landmarks']} 處具名地標"])

    deeds = [["地城", f"肅清 {s['dungeons_cleared']} 座"],
             ["任務", f"完成 {s['quests_completed']} 件"],
             ["斬獲", f"擊殺 {s['total_kills']} 敵"]]
    if s["factions"]:
        deeds.append(["公會", "、".join(f"{n}「{r}」" for n, r in s["factions"])])

    fame = [["聲望", f"{s['fame']}" + (f"  惡名 {s['infamy']}" if s["infamy"] else "")],
            ["財富", f"{s['gold']} 金" + (f"  通緝 {s['bounty']}" if s["bounty"] else "")]]
    if s.get("seed") is not None:
        fame.append(["種子", str(s["seed"])])

    achv = []
    if s.get("achievements"):
        achv = ([["達成", f"{len(s['achievements'])}/{s.get('achievements_total', len(s['achievements']))}"]]
                + [["✦", name] for name in s["achievements"]])
    sections = [{"header": h, "items": it} for h, it in
                (("身世", origins), ("生涯", life), ("功績", deeds),
                 ("名望", fame), ("成就", achv)) if it]
    return {"head": "⚰ 傳 奇 落 幕" if s["ending"] == "death" else "🌅 功 成 身 退",
            "name": s["name"], "sub": f"{s['race']} · {s['sex']} · {s['birthsign']} · {s['class']}",
            "playstyle": s["playstyle"], "sections": sections,
            "top_skills": "  ".join(f"{n} {lv}" for n, lv in s["top_skills"]),
            "score": s["score"], "title": s["title"]}


def _item_tier(d: dict) -> str:
    """物品品質階(由價值推導,附魔/神器升頂;value 永遠存在故比 material 可靠)。
    common < 80 ≤ uncommon < 250 ≤ rare < 700 ≤ legendary(或帶附魔)。"""
    if d.get("enchant"):
        return "legendary"
    v = d.get("value", 0) or 0
    if v >= 700:
        return "legendary"
    if v >= 250:
        return "rare"
    if v >= 80:
        return "uncommon"
    return "common"


def _inventory_view(char: Character, gamedata: GameData) -> dict:
    from tesrpg.systems import inventory as inv
    order = {"weapon": 0, "armor": 1, "jewelry": 2, "potion": 3, "book": 4, "misc": 5}
    stacks = sorted(char.inventory, key=lambda s: order.get(gamedata.item(s["id"])["kind"], 9))
    items = [{"key": s["id"], "label": _plain(item_label(gamedata, char, s["id"], s["qty"])),
              "kind": gamedata.item(s["id"])["kind"], "tier": _item_tier(gamedata.item(s["id"]))}
             for s in stacks]
    w = inv.total_weight(char, gamedata)
    mx = inv.max_weight(char, gamedata)
    from tesrpg.systems import encumbrance
    return {"items": items, "weight": float(w), "max": mx, "over": inv.is_overencumbered(char, gamedata), "gold": char.gold,
            "overload": encumbrance.badge(char, gamedata)}                       # R232:超重 N%·階段 + 效果提示(沒超重 None)


def _shop_view(char: Character, gamedata: GameData, loc_id: str, qids: list) -> dict:
    from tesrpg.systems import world, inventory
    items = []
    for iid in qids:
        d = gamedata.item(iid)
        price = world.buy_price(char, gamedata, iid)
        items.append({"key": iid,
                      "label": f"{d['name']} ×{world.stock_qty(char, loc_id, iid)} — {price} 金",
                      "kind": d["kind"], "afford": char.gold >= price})
    # R114 F4:買貨面板也顯負重(原只有背包/賣貨有 → 買到一半才撞「太重」)
    w, mx = inventory.total_weight(char, gamedata), inventory.max_weight(char, gamedata)
    from tesrpg.systems import encumbrance
    return {"items": items, "gold": char.gold, "weight": float(w), "max": mx, "over": inventory.is_overencumbered(char, gamedata),
            "overload": encumbrance.badge(char, gamedata)}                       # R232:買到超重前先看得到


def shop_panel(char: Character, gamedata: GameData, loc_id: str, qids: list) -> None:
    """web:商店買貨可點面板(列 key=item id,對齊買單 → wireActionableRows 接管);終端不發。"""
    if _web is not None:
        _emit_view("shop", _shop_view(char, gamedata, loc_id, qids))


def _guild_view(char: Character, gamedata: GameData, faction_id: str) -> dict:
    from tesrpg.systems import factions
    f = gamedata.factions[faction_id]
    v = {"name": f["name"], "blurb": f["blurb"], "member": factions.is_member(char, faction_id)}
    if v["member"]:
        reason = factions.advance_block_reason(char, gamedata, faction_id)
        v.update({"rank": factions.rank_name(char, gamedata, faction_id),
                  "perk": factions.perk_desc(char, gamedata, faction_id) or None,
                  "advance": reason or "已可接取下一階晉升任務", "advance_blocked": bool(reason)})
    else:
        reason = factions.join_block_reason(char, gamedata, faction_id)
        v.update({"join_req": f"{factions.gate_skill_names(gamedata, faction_id)} 任一達 "
                              f"{f.get('join_skill', 0)}(你目前 {factions.gate_level(char, gamedata, faction_id)})",
                  "rivals": "、".join(gamedata.factions[r]["name"] for r in f["rivals"]) if f.get("rivals") else None,
                  "join_status": reason or "你已符合入會資格,可申請加入。", "join_blocked": bool(reason)})
    return v


_QUEST_GROUPS = [("main", "🌋 湮滅危機"), ("origin", "🧭 起手任務"), ("guild", "⚜ 公會"),
                 ("trial", "🕯 試煉"), ("companion", "🤝 同伴"), ("other", "📜 委託")]

# R168:source 顯式查表(17 種全登錄;relic=騎士團聖物線、undercover=公會間諜生涯 → 併公會;
# 四種神祇/大師試煉合一桶;ruler 任務名自帶「領主委託:」前綴、rumor/cure 為指路短工 → 留委託)。
_QUEST_SOURCE_BUCKET = {
    "main": "main", "origin": "origin",
    "guild": "guild", "relic": "guild", "undercover": "guild",
    "daedric": "trial", "divine": "trial", "arcane": "trial", "holy": "trial",
    "companion": "companion",
    "board": "other", "npc": "other", "ruler": "other", "rumor": "other",
    "vampire_cure": "other", "skooma_cure": "other", "werewolf_cure": "other",
}


def _quest_group(q: dict) -> str:
    """三層判別:source 查表 → faction 後備(未登錄新 source 掛陣營者歸公會)→ 委託兜底。
    任何任務必落桶;source 優先於 faction,未來 daedric 等來源補掛 faction 也不會誤入公會桶。"""
    bucket = _QUEST_SOURCE_BUCKET.get(q.get("source"))
    if bucket:
        return bucket
    return "guild" if q.get("faction") else "other"


def _quest_entry(char: Character, gamedata: GameData, qid: str) -> dict:
    """單一任務的呈現資料:當前目標 + 各階段進度(done/cur/todo)。"""
    from tesrpg.systems import quests
    q = gamedata.quests[qid]
    obj, idx, total = quests.current_objective(char, gamedata, qid)
    rq = quests.resolved(char, gamedata, qid)
    stage_defs = rq.get("stages") or [{"text": rq.get("text", "")}]
    stages = [{"text": s.get("text", ""),
               "state": ("done" if i < idx else "cur" if i == idx else "todo")}
              for i, s in enumerate(stage_defs)]
    return {"name": q["name"],
            "faction": (gamedata.factions[q["faction"]]["name"] if q.get("faction") else None),
            "objective": quests.objective_text(char, gamedata, qid),
            "stage": [idx + 1, total], "stages": stages}


def _quests_view(char: Character, gamedata: GameData) -> dict:
    buckets: dict = {k: [] for k, _ in _QUEST_GROUPS}
    for qid in char.quests:
        buckets[_quest_group(gamedata.quests[qid])].append(_quest_entry(char, gamedata, qid))
    groups = [{"title": title, "quests": buckets[k]} for k, title in _QUEST_GROUPS if buckets[k]]
    return {"groups": groups, "completed": len(char.completed_quests)}


def _active_origin_quest(char: Character, gamedata: GameData) -> dict | None:
    """進行中的起手任務(出身任務)摘要;無則 None。"""
    from tesrpg.systems import quests
    for qid in char.quests:
        if gamedata.quests.get(qid, {}).get("source") == "origin":
            return {"name": gamedata.quests[qid]["name"],
                    "objective": quests.objective_text(char, gamedata, qid)}
    return None


def _board_view(char: Character, gamedata: GameData, qids: list) -> dict:
    from tesrpg.systems import quests
    cards = []
    for qid in qids:
        q = gamedata.quests[qid]
        rw = q.get("reward", {})
        chips = []
        if rw.get("gold"):
            chips.append({"text": f"{rw['gold']} 金", "tone": "gold"})
        if rw.get("fame"):
            chips.append({"text": f"聲望 +{rw['fame']}", "tone": "cyan"})
        for iid in rw.get("items", []):
            chips.append({"text": gamedata.item_name(iid), "tone": "green"})
        cards.append({"key": qid, "name": q["name"],
                      "faction": (gamedata.factions[q["faction"]]["name"] if q.get("faction") else None),
                      "objective": quests.objective_text(char, gamedata, qid), "rewards": chips})
    return {"quests": cards}


def board_panel(char: Character, gamedata: GameData, qids: list) -> None:
    """web:告示板可點委託卡(列 key=quest id,對齊委託選單 → wireActionableRows 接管);終端不發。"""
    if _web is not None:
        _emit_view("board", _board_view(char, gamedata, qids))


def _origin_card(gamedata: GameData, oid: str, od: dict) -> dict:
    """單一開局的「起始處境」摘要(供創角資訊面板;終端+Web 共用)。"""
    loc_id = od.get("location") or gamedata.world.get("start_location", "bruma")
    gear = ([gamedata.item_name(od["weapon"])] if od.get("weapon") else []) \
        + [gamedata.item_name(e) for e in od.get("equip", [])]
    tags = [gamedata.factions[f]["name"] for f in od.get("faction", {}) if f in gamedata.factions]
    if od.get("vampire"):
        tags.append("吸血鬼")
    if od.get("werewolf"):
        tags.append("狼人")
    if od.get("bounty"):
        tags.append("通緝在身")
    if od.get("companions"):
        tags.append("帶同伴")
    if od.get("spells"):
        tags.append("會法術")
    q = gamedata.quests.get(od.get("quest", ""), {})
    rec = [gamedata.classes[c]["name"] for c in od.get("classes", []) if c in gamedata.classes]
    return {"id": oid, "name": od["name"], "blurb": od["blurb"],
            "location": gamedata.location(loc_id)["name"],
            "gold": od.get("gold"), "gear": gear, "tags": tags, "quest": q.get("name", ""),
            "classes": rec}


def _origins_view(gamedata: GameData, oids: list | None = None) -> dict:
    ids = oids if oids is not None else list(gamedata.origins)
    return {"origins": [_origin_card(gamedata, oid, gamedata.origins[oid]) for oid in ids]}


def origins_panel(gamedata: GameData, oids: list | None = None, numbered: bool = False) -> None:
    """創角開局選擇的資訊面板:逐開局列出起始地/金幣/裝備·身分/起手任務(終端表 + Web 可點卡)。
    oids 給定時只列該批(類別篩選);numbered=True 終端在最前加編號(面板即選單,輸入編號選)。"""
    if _web is not None:
        _emit_view("origins", _origins_view(gamedata, oids))
        return
    tbl = Table(box=None, pad_edge=False, padding=(0, 1))
    if numbered:
        tbl.add_column("#", justify="right", style=GOLD)
    tbl.add_column("開局", style=f"bold {PARCH}", no_wrap=True)
    tbl.add_column("起始地", style=INK, no_wrap=True)
    tbl.add_column("金幣", justify="right", style=GOLD_DIM)
    tbl.add_column("裝備 · 身分", style=INK)
    tbl.add_column("推薦職業", style=GOLD)
    tbl.add_column("起手任務", style="cyan")
    for i, c in enumerate(_origins_view(gamedata, oids)["origins"], 1):
        ident = "、".join(c["gear"] + c["tags"]) or "標準起始"
        gold = str(c["gold"]) if c["gold"] is not None else "標準"
        rec = "、".join(c["classes"]) or "任意"
        row = ([str(i)] if numbered else []) + [c["name"], c["location"], gold, ident, rec, c["quest"]]
        tbl.add_row(*row)
    console.print(_panel(tbl, title="🧭 開局背景一覽(各自帶起手任務)"))


def origin_picker(gamedata: GameData, oids: list) -> str | None:
    """以「一覽」本身作選擇器:web 直接點開局卡(extra_keys),終端輸入編號;0/返回 回 None。"""
    if _web is not None:
        _emit_view("origins", _origins_view(gamedata, oids))     # 可點卡(data-key=開局 id)
        choice = grouped_menu("點選上方開局卡以選擇(或返回)",
                              [("", [("__back__", "↩ 返回類別")])], extra_keys=oids)
        return None if choice == "__back__" else choice
    origins_panel(gamedata, oids, numbered=True)
    n = ask_int("選擇開局(輸入編號,0=返回)", default=1, lo=0, hi=len(oids))
    return None if n == 0 else oids[n - 1]


def _court_view(ruler, gamedata, reception, standing, thane, politics, territory) -> dict:
    v = {"title": ruler["title"], "name": ruler["name"], "reception": reception, "blurb": ruler["blurb"],
         "race": gamedata.races.get(ruler["race"], {}).get("name", ruler["race"]),
         "garrison": (politics or {}).get("garrison", ruler["garrison"]), "bloc": ruler.get("bloc_label"),
         "stance": (f"{politics['stance']} · 與你 {politics['relation']}" if politics else None),
         "thane": thane, "standing": (standing if (not thane and standing is not None) else None),
         "territory": None}
    if territory:
        v["territory"] = {"population": territory["population"], "tax": territory["tax"],
                          "garrison": territory["garrison"], "base": territory["base"],
                          "maint": territory["maint"], "unrest": territory["unrest"], "net": territory.get("net")}
    return v


def _territory_view(rows, gamedata, gold) -> dict:
    out = []
    for r in rows:
        cd = r["countdown"]
        out.append({"name": gamedata.location(r["loc"])["name"], "population": r["population"],
                    "tax": r["tax"], "garrison": r["garrison"], "base": r["base"], "maint": r["maint"],
                    "net": r["net"], "unrest": r["unrest"],
                    "countdown": ("—" if cd is None else f"{cd // 24}天{cd % 24}時")})
    return {"rows": out, "gold": gold}


def _quest_target_location_set(char: Character, gamedata: GameData) -> set:
    """R114 F5:進行中任務的目標地點集合(reach/clear_dungeon/assassinate/kill-hunt/purge)。純讀。"""
    from tesrpg.systems import quests
    locs = gamedata.world["locations"]
    dungeon_loc = {l.get("dungeon"): lid for lid, l in locs.items() if l.get("dungeon")}
    npc_loc = gamedata.npcs
    out = set()
    for qid in char.quests:
        if qid not in gamedata.quests or qid in char.completed_quests:
            continue
        obj, _, _ = quests.current_objective(char, gamedata, qid)
        t = obj.get("type")
        if t == "reach" and obj.get("location") in locs:
            out.add(obj["location"])
        elif t in ("clear_dungeon", "purge_dungeon") and obj.get("dungeon") in dungeon_loc:
            out.add(dungeon_loc[obj["dungeon"]])
        elif t == "assassinate":
            for nid in quests._hit_targets(obj):
                lc = (npc_loc.get(nid) or {}).get("location")
                if lc in locs:
                    out.add(lc)
        elif t == "kill":
            hl = gamedata.quests[qid].get("hunt_location")
            if hl in locs:
                out.add(hl)
    return out


# 公會大廳全名(地圖節點面板 + codex 服務目錄共用)。鍵集須涵蓋 world.json services 的公會值、
# 名稱須與 factions.json 的正典名一致 —— 兩者皆由 test_web 詞彙守衛鎖住(R153 回歸的成因即鍵集漂移)。
_GUILD_HALL_CN = {"mages_guild": "法師公會", "fighters_guild": "戰士公會", "thieves_guild": "盜賊公會",
                  "dark_brotherhood": "黑暗兄弟會", "companions": "戰友團",
                  "knights_nine": "九神騎士團", "mythic_dawn": "神話黎明"}

# 地圖節點面板通用服務全名(svc_all 用;單字碼 _SERVICE_CN 留給終端 fallback 的密集列表)
_SVC_FULL = {"inn": "旅店", "merchant": "商人", "trainer": "訓練師",
             "armorer": "鐵匠", "task_board": "告示板"}


def _map_view(char: Character, gamedata: GameData, reach: dict | None = None,
              blocked: set | None = None) -> dict:
    from tesrpg.systems import landmarks, politics, world, dungeon
    reach = reach or {}   # {lid:(hops,hours)} 可達性;空 → 各 node hops/hours 皆 None(唯讀,back-compat)
    blocked = blocked or set()   # R180:只因路線偏好而到不了的地點(前端標「避險設定下無路可通」)
    locs = gamedata.world["locations"]
    vis = {lid for lid in locs if world.is_visible(char, gamedata, lid)}   # 隱藏地點不上圖
    _tf = world.travel_factor(char, gamedata)   # R197:邊標 / 出口時數 = 實際時數(reach 由呼叫端以 routes_from(actual=True) 傳入)
    _quest_target_locs = _quest_target_location_set(char, gamedata)
    now = _hud_state.time.absolute_hours() if _hud_state is not None else 0
    _reinfest_locs = {lid for lid, l in locs.items()
                      if l.get("dungeon") and dungeon.is_reinfested(char, gamedata, l["dungeon"], now)}
    by_prov: dict[str, list[str]] = {}
    order: list[str] = []
    for lid, loc in locs.items():
        by_prov.setdefault(loc["province"], []).append(lid)
        if loc["province"] not in order:
            order.append(loc["province"])
    _FAC = {"imperial": "帝", "independent": "獨", "neutral": "中", "daedric": "湮", "own": "己"}
    gm = gamedata.world.get("map", {"cols": 40, "rows": 24})
    grid_nodes = []          # 扁平節點清單(供 web 相對位置地圖:總覽 + 行省放大,皆用 pos)
    provs = []
    for prov in order:
        nodes = []
        visited_n = 0
        prov_ids = [lid for lid in by_prov[prov] if lid in vis]
        for lid in prov_ids:
            loc = locs[lid]
            here = lid == char.location_id
            visited = lid in char.visited_locations
            if visited:
                visited_n += 1
            fac = None
            if gamedata.ruler_at(lid):
                fac = "己" if lid in char.city_faction else _FAC.get(politics.faction_of(char, gamedata, lid))
            lm = bool(gamedata.landmark_at(lid) and landmarks.is_discovered(char, lid))
            nodes.append({"name": loc["name"], "type": LOC_TYPE_NAME.get(loc["type"], ""),
                          "here": here, "visited": visited,
                          "danger": loc.get("danger", 0), "faction": fac, "landmark": lm,
                          "services": [_SERVICE_CN[s] for s in loc.get("services", []) if s in _SERVICE_CN],
                          "exits": [{"name": locs[d]["name"], "hours": world.scaled_hours(h, _tf)}
                                    for d, h in loc.get("links", {}).items() if d in vis]})
            _r = reach.get(lid)   # 互動地圖:可達則 (hops, hours),否則 None(當前地/不可達=None)
            grid_nodes.append({"id": lid, "name": loc["name"], "pos": loc.get("pos", [0, 0]),
                               "type": loc["type"], "type_cn": LOC_TYPE_NAME.get(loc["type"], ""),
                               "here": here, "visited": visited, "danger": loc.get("danger", 0),
                               "province": prov, "faction": fac, "landmark": lm,
                               "quest": lid in _quest_target_locs,   # R114 F5:任務目標地點
                               "reinfested": lid in _reinfest_locs,   # R114 F5:重踞中可再掃地城
                               "hops": _r[0] if _r else None,         # 互動:N 段
                               "hours": _r[1] if _r else None,        # 互動:約 M 時
                               "blocked": lid in blocked,             # R180:被路線偏好擋下
                               "svc": [_GUILD_HALL_CN[s] for s in loc.get("services", []) if s in _GUILD_HALL_CN],
                               # ⚠ 修 R153 回歸:svc_all 原只取 _SERVICE_CN(缺 戰友團/聖騎士團/黑暗兄弟會 鍵),
                               #   而前端 svc_all 非空即優先於 svc → 公會大廳被永久遮蔽;
                               #   現改公會全名領頭 + 通用服務全名(面板脈絡下全名比單字碼可讀)。
                               # 馬廄/房產不在 services vocab(R160b)→ 由 accessor 衍生補入,免地圖漏顯
                               "svc_all": ([_GUILD_HALL_CN[s] for s in loc.get("services", []) if s in _GUILD_HALL_CN]
                                           + [_SVC_FULL[s] for s in loc.get("services", []) if s in _SVC_FULL]
                                           + (["馬廄"] if gamedata.has_stable(lid) else [])
                                           + (["房產"] if gamedata.house_at(lid) else []))})
        provs.append({"name": prov, "nodes": nodes,
                      "visited": visited_n, "total": len(prov_ids)})
    seen_e: set = set()      # 無向去重的連線(供地圖畫路徑 + 標時長)
    edges = []
    for lid, loc in locs.items():
        if lid not in vis:
            continue
        for dest, h in loc.get("links", {}).items():
            key = frozenset((lid, dest))
            if key in seen_e or dest not in vis:
                continue
            seen_e.add(key)
            edges.append({"a": lid, "b": dest, "h": world.scaled_hours(h, _tf)})   # R197:邊標 = 實際時數
    return {"provinces": provs,
            "grid": {"cols": gm["cols"], "rows": gm["rows"],
                     "nodes": grid_nodes, "edges": edges}}


# --- 視覺識別 -----------------------------------------------------------
# 金=主結構/強調色(面板邊框、選項編號、標題);語意色維持(紅戰鬥/青魔法/綠潛行)。
GOLD = "gold1"
GOLD_DIM = "gold3"
PARCH = "wheat1"   # 面板內文淺色(羊皮紙感)
INK = "grey70"     # 次要資訊
FAINT = "grey50"   # 註腳/分隔

PANEL = box.ROUNDED       # 一般面板
HERO = box.DOUBLE_EDGE    # 標題/結算/升級等重點畫面

SPEC_COLOR = {"combat": "red", "magic": "cyan", "stealth": "green"}
RESOURCE_STYLE = {"health": "red", "magicka": "cyan", "fatigue": "green"}


def _panel(body, title: str | None = None, style: str = GOLD,
           box_=PANEL, **kw) -> Panel:
    """統一框線風格的面板工廠。"""
    return Panel(body, title=title, border_style=style, box=box_,
                 title_align="left", **kw)


# --- 基本元件 -----------------------------------------------------------
def banner() -> None:
    if _web is not None:
        return                   # 報頭已是標題;web 模式不重複畫 banner
    title = Text("流   亡   者", justify="center", style=f"bold {GOLD}")
    orn = Text("⚔  ◈  ✦  ◈  ⚔", justify="center", style=GOLD_DIM)
    sub = Text("上古卷軸風格 · 技能驅動沙盒文字 RPG", justify="center", style=PARCH)
    body = Group(Text(), title, Text(), orn, Text(), sub, Text())
    console.print(Align.center(_panel(body, box_=HERO, padding=(0, 4), width=54)))


def _bar(cur: float, mx: float, color: str, width: int = 16) -> Text:
    mx = max(1, mx)
    filled = int(round(width * max(0, min(cur, mx)) / mx))
    t = Text()
    t.append("█" * filled, style=color)
    t.append("░" * (width - filled), style="grey37")
    t.append(f" {int(cur)}/{int(mx)}", style="white")
    return t


def status_line(state: GameState, gamedata: GameData | None = None, allies: list | None = None) -> None:
    """行動之間的精簡狀態列(金色頂欄分隔)。allies=當前情境召喚物(地城預召喚);
    gamedata 提供 → 一併顯示隊伍同伴狀態(名稱+HP+負傷)。"""
    if _web is not None:
        global _hud_state, _hud_gamedata, _hud_allies
        _hud_state = state          # web:不發 status 卡,改由常駐 HUD(frame.hud)顯示
        _hud_gamedata = gamedata
        _hud_allies = allies
        return
    c = state.player
    t = Text()
    t.append("❖ ", style=GOLD)
    t.append(f"{c.name}", style="bold")
    t.append(f"  Lv.{c.level}", style=GOLD)
    t.append(f"   ◷ {state.time.label()}", style=INK)
    extra = []
    if getattr(c, "is_vampire", False):
        from tesrpg.systems import vampirism
        extra.append(f"[bold red]🩸 {vampirism.STAGE_NAMES[min(3, max(0, c.vampire_stage))]}吸血鬼[/]")
    elif getattr(c, "vampire_infected_day", -1) >= 0:
        extra.append("[red]🦠 吸血熱潛伏中[/]")
    if getattr(c, "beast_form", False):
        extra.append("[bold red]🐺 獸形[/]")
    elif getattr(c, "is_werewolf", False):
        extra.append("[red]🐺 狼人[/]")
    elif getattr(c, "werewolf_infected_day", -1) >= 0:
        extra.append("[red]🌑 狼人熱潛伏中[/]")
    from tesrpg.systems import skooma
    if skooma.is_high(c, state):
        extra.append("[magenta]🌙 月糖之醉[/]")
    elif skooma.is_addicted(c):
        extra.append("[red]💀 斯庫瑪戒斷[/]")
    _cb = _cover_badge(c, gamedata)                        # R100:雙面間諜掩護狀態徽記
    if _cb:
        extra.append(f"[bold yellow]{_cb}[/]")
    if getattr(c, "diseases", None):                       # R53:疾病標記(數量;名稱見染病/惡化播報)
        extra.append(f"[yellow]🩹 染病×{len(c.diseases)}[/]")
    if c.fame:
        extra.append(f"[cyan]聲望 {c.fame}[/]")
    total_bounty = sum(c.bounties.values())
    if total_bounty:
        extra.append(f"[red]通緝 {total_bounty}[/]")
    console.print(t)
    rsrc = (("生命", c.health, c.max_health, "red"),
            ("法力", c.magicka, c.max_magicka, "cyan"),
            ("體力", c.fatigue, c.max_fatigue, "green"))
    if console.width >= 84:   # 寬終端:血條
        grid = Table.grid(padding=(0, 2))
        grid.add_row(*[x for label, cur, mx, color in rsrc
                       for x in (Text(label, style=color), _bar(cur, mx, color))])
        console.print(grid)
    else:                     # 窄終端:一行純數字,避免折行
        line = Text()
        for label, cur, mx, color in rsrc:
            line.append(f"{label} ", style=color)
            line.append(f"{int(cur)}/{int(mx)}", style=f"bold {color}")
            line.append("   ")
        console.print(line)
    if extra:
        console.print(" " + "   ".join(extra))
    for p in _party_status(c, gamedata):     # 隊伍同伴(名稱+HP+負傷)
        tag = "[red](負傷)[/]" if p["downed"] else ""
        console.print(f"  [cyan]└ {p['name']}[/] {p['hp'][0]}/{p['hp'][1]} {tag}")
    for a in _allies_status(allies):         # 當前召喚物(名稱+HP+剩餘回合)
        tt = f" · {a['turns']} 回合" if a["turns"] is not None else ""
        console.print(f"  [magenta]└ {a['name']}(召喚)[/] {a['hp'][0]}/{a['hp'][1]}{tt}")
    if c.can_level_up():
        console.print(f"  [bold {GOLD}]★ 可以升級了![/]")


# --- 角色卡 -------------------------------------------------------------
_RESIST_CN = {"physical": "物理", "fire": "火焰", "frost": "冰霜", "shock": "雷電", "magic": "魔法",
              "poison": "毒素", "disease": "疾病", "bleed": "撕裂"}
_RES_ELEMS = ("physical", "fire", "frost", "shock", "magic", "poison", "disease")
_SLOT_CN = {"helmet": "頭盔", "cuirass": "胸甲", "gauntlets": "護手", "boots": "靴",
            "shield": "盾", "amulet": "項鍊", "ring1": "戒指一", "ring2": "戒指二"}


def _resist_summary(char: Character, gamedata: GameData) -> str:
    """非零抗性的精簡摘要(供 overview):火焰+30% 毒素+50% …;負值=弱點。"""
    from tesrpg.systems import magic
    r = magic.entity_resist(char, gamedata)
    return "　".join(f"{_RESIST_CN.get(e, e)}{r[e]:+d}%" for e in _RES_ELEMS if r.get(e))


def _effect_label(e: dict) -> str:
    k = e.get("kind"); turns = e.get("turns", 0); mag = e.get("magnitude", 0)
    elem = _RESIST_CN.get(e.get("element"), "")
    names = {"shield": f"護盾 +{mag}", "regen": f"再生 +{mag}/回合",
             "dot": f"{elem}侵蝕 {mag}/回合", "fear": "恐懼", "paralyze": "麻痺",
             "weaken": "衰弱", "stagger": "踉蹌", "soul_trap": "擒魂",
             "berserk_buff": f"狂暴 +{pct(mag)}%傷"}
    base = names.get(k, k or "效果")
    return f"{base}（{turns} 回合)" if turns else base


_WSTATUS_CN = {"vampiric": "吸血", "paralyze": "麻痺", "fear": "恐懼", "regen": "再生", "weaken": "衰弱"}


def _enchant_desc(gamedata: GameData, item_id: str) -> str:
    """物品的內建附魔/具名神器效果簡述(供武器行/穿戴面板/背包顯示);無→空字串。
    神器(獵者之戒 hircine 旗、魔銳茲之刃 weapon_element 等)效果一律可見。
    玩家自製附魔(synth)的名稱已內嵌效果 → 略過,免重複顯示。任意 enchant dict 皆防崩(缺鍵落回空/原 key)。"""
    from tesrpg import synth
    if synth.is_synth(item_id):
        return ""
    d = gamedata.item_or_none(item_id) or {}
    parts = []
    e = d.get("enchant")
    if e:
        k = e.get("kind"); mag = int(e.get("magnitude", 0))
        elem = _RESIST_CN.get(e.get("element"), e.get("element", ""))
        if k == "weapon_element":
            parts.append(f"{elem}傷+{mag}")
        elif k == "weapon_status":
            parts.append(f"命中觸{_WSTATUS_CN.get(e.get('status'), e.get('status', ''))}")
        elif k == "fortify_skill":
            sid = e.get("skill", "")
            parts.append(f"{(gamedata.skills.get(sid) or {}).get('name', sid)}+{mag}")
        elif k == "fortify_attribute":
            attr = e.get("attr", "")
            parts.append(f"{formulas.ATTRIBUTE_NAMES.get(attr, attr)}+{mag}")
        elif k in ("armor_fortify", "fortify_resource"):
            parts.append(f"{_STAT_CN.get(e.get('stat'), e.get('stat', ''))}上限+{mag}")
        elif k == "resist_element":
            parts.append(f"抗{elem}+{mag}%")
        else:
            parts.append("已附魔")
    if d.get("hircine"):
        parts.append("可隨意獸化")
    return "、".join(parts)


def _ench_suffix(gamedata: GameData, item_id: str) -> str:
    """穿戴/物品列的附魔效果小標(『·<效果>』;無→空)。"""
    d = _enchant_desc(gamedata, item_id)
    return f" ·{d}" if d else ""


def _charge_suffix(char: Character, gamedata: GameData, item_id: str) -> str:
    """充能型附魔武器的剩餘充能小標(『·充能 N/cap』;耗盡加⚠;非充能型→空)。
    只有充能型附魔(擒魂/麻痺)會進 `char.enchant_charges`,故以其為閘 → 一般裝備恆回空。"""
    cur = (getattr(char, "enchant_charges", None) or {}).get(item_id)
    if cur is None:
        return ""
    it = gamedata.item_or_none(item_id)
    if not it or not (it.get("enchant") or {}).get("magnitude"):
        return ""                       # 防毀損存檔:充能記錄殘留但物品已無附魔/無電池容量(避 charge_capacity KeyError)
    from tesrpg.systems import enchanting
    cap = enchanting.charge_capacity(gamedata, item_id)
    return f" ·充能 {cur}/{cap}" + ("⚠耗盡" if cur <= 0 else "")


def _sheet_overview_extra(char: Character, gamedata: GameData) -> Text | None:
    """overview 底部的精簡狀態塊(公會/血脈/進行中效果);全為 state-independent。"""
    from tesrpg.systems import factions
    extra = Text()
    guilds = [f"{gamedata.factions[f]['name']}「{factions.rank_name(char, gamedata, f)}」"
              for f in char.factions if f in gamedata.factions]
    if guilds:
        extra.append("公會  ", style=GOLD)
        extra.append("　".join(guilds) + "\n", style=PARCH)
    if getattr(char, "is_vampire", False):
        from tesrpg.systems import vampirism
        nm = vampirism.STAGE_NAMES[min(3, max(0, char.vampire_stage))]
        extra.append("血脈  ", style="red")
        extra.append(f"吸血鬼 階級{char.vampire_stage}「{nm}」\n", style=PARCH)
    _bl = _blessing_badge(char)                            # R107:九神祝福(單槽限時)
    if _bl:
        from tesrpg.systems import divines
        b = char.divine_blessing
        desc = divines.BLESSINGS.get(b.get("divine"), {}).get("desc", "")
        extra.append("祝福  ", style=GOLD)
        extra.append(f"{_bl}({desc})\n", style=PARCH)
    if char.active_effects:
        extra.append("效果  ", style=GOLD)
        extra.append("、".join(_effect_label(e) for e in char.active_effects), style=PARCH)
    return extra if extra.plain.strip() else None


def character_sheet(char: Character, gamedata: GameData) -> None:
    if _web is not None:
        _emit_view("sheet", _sheet_view(char, gamedata))
        return
    from tesrpg.systems import inventory as _inv_cap
    race = gamedata.races[char.race]["name"]
    sign = gamedata.birthsigns[char.birthsign]["name"]
    cls = ("自訂" if char.class_id == "custom"
           else gamedata.classes[char.class_id]["name"])
    sex = "男" if char.sex == "male" else "女"
    spec = formulas.SPEC_NAMES.get(char.specialization, char.specialization)

    header = Text()
    header.append(f"{char.name}\n", style=f"bold {GOLD}")
    header.append(f"{race} · {sex} · {sign} · {cls}（{spec}專精）\n", style=PARCH)
    header.append(f"等級 {char.level}", style=GOLD)
    header.append(f"   等級經驗 {int(char.level_xp)}/{int(formulas.levelup_xp_threshold(char.level))}",
                  style=INK)

    # 資源
    res = Table.grid(padding=(0, 2))
    res.add_row(Text("生命", style="red"), _bar(char.health, char.max_health, "red"))
    res.add_row(Text("法力", style="cyan"), _bar(char.magicka, char.max_magicka, "cyan"))
    res.add_row(Text("體力", style="green"), _bar(char.fatigue, char.max_fatigue, "green"))
    res.add_row(Text("負重", style=GOLD),
                Text(f"上限 {_inv_cap.max_weight(char, gamedata)}", style=INK))
    res.add_row(Text("金幣", style=GOLD), Text(str(char.gold), style=PARCH))
    _od = gamedata.origins.get(char.origin)
    if _od:
        res.add_row(Text("出身", style=GOLD), Text(_od["name"], style=PARCH))
    _iq = _active_origin_quest(char, gamedata)
    if _iq:
        res.add_row(Text("起手", style="cyan"), Text(f"{_iq['name']} — {_iq['objective']}", style=INK))
    res.add_row(Text("武器", style=GOLD), Text(weapon_line(char, gamedata), style=PARCH))
    _worn = _armor_display(char, gamedata)      # 含永久淬鍊 → 淬甲後此值上升
    if _worn:
        res.add_row(Text("護甲", style=GOLD), Text(str(_worn), style=PARCH))
    _rsum = _resist_summary(char, gamedata)
    if _rsum:
        res.add_row(Text("抗性", style=GOLD), Text(_rsum, style=PARCH))
    res.add_row(Text("聲望", style=GOLD),
                Text(f"{char.fame}" + (f"   惡名 {char.infamy}" if char.infamy else ""), style=PARCH))
    _bounty = sum(char.bounties.values())
    if _bounty:
        res.add_row(Text("通緝", style="red"), Text(f"{_bounty} 金", style=PARCH))

    # 屬性
    attr_tbl = Table(title="屬性", title_style=f"bold {GOLD}", box=None, pad_edge=False)
    attr_tbl.add_column("", style=INK)
    attr_tbl.add_column("", justify="right", style=PARCH)
    attr_tbl.add_column("", style=INK)
    attr_tbl.add_column("", justify="right", style=PARCH)
    items = [(k, formulas.ATTRIBUTE_NAMES[k], char.attr(k)) for k in formulas.ATTRIBUTES]
    for i in range(0, len(items), 2):
        left = items[i]
        right = items[i + 1] if i + 1 < len(items) else ("", "", "")
        fav_l = f"[{GOLD}]★[/]" if left[0] in char.favored_attributes else " "
        fav_r = f"[{GOLD}]★[/]" if right and right[0] in char.favored_attributes else " "
        attr_tbl.add_row(f"{fav_l}{left[1]}", str(left[2]),
                         (f"{fav_r}{right[1]}" if right[1] else ""),
                         (str(right[2]) if right[1] else ""))

    parts = [header, Rule(style=GOLD_DIM), Columns([res, attr_tbl], padding=(0, 6))]
    extra = _sheet_overview_extra(char, gamedata)
    if extra is not None:
        parts += [Rule(style=GOLD_DIM), extra]
    console.print(_panel(Group(*parts)))
    skill_table(char, gamedata)


def skill_table(char: Character, gamedata: GameData) -> None:
    """三系技能並排成單一對齊格線(去除冗餘欄頭)。"""
    specs = ("combat", "magic", "stealth")
    lists = {s: gamedata.skills_by_spec(s) for s in specs}
    rows = max(len(v) for v in lists.values())

    tbl = Table(box=box.SIMPLE_HEAD, pad_edge=False, padding=(0, 1),
                header_style="", border_style=GOLD_DIM, expand=True)
    for s in specs:
        tbl.add_column(formulas.SPEC_NAMES[s], header_style=f"bold {SPEC_COLOR[s]}",
                       style=PARCH, ratio=3, no_wrap=True)
        tbl.add_column("", justify="right", style="bold", ratio=1)

    for i in range(rows):
        cells: list[str] = []
        for s in specs:
            ids = lists[s]
            if i < len(ids):
                sid = ids[i]
                star = f"[{GOLD}]✦[/]" if char.is_major_skill(sid) else "·"
                cells += [f"{star} {gamedata.skill_name(sid)}", str(char.skill(sid))]
            else:
                cells += ["", ""]
        tbl.add_row(*cells)

    console.print(_panel(tbl, title="技能"))
    console.print(f"  [{FAINT}]✦ = 主修技能(升點給 ×{formulas.MAJOR_SKILL_XP_MULT:g} 等級經驗);右欄為技能等級[/]")
    unlocked = mastery.unlocked(char, gamedata)
    if unlocked:
        lines = Text()
        for i, e in enumerate(unlocked):
            sk = gamedata.skill_name(e["skill"])
            lines.append(f"✦ {e['name']}", style="bold magenta")
            lines.append(f"（{sk} {e['threshold']}） {e['desc']}", style=INK)
            if i < len(unlocked) - 1:
                lines.append("\n")
        console.print(_panel(lines, title="技能里程碑"))


# --- 角色卡:互動式檢視(各支唯讀渲染器;不改 char 狀態、不耗時)----------
def sheet_resistances(char: Character, gamedata: GameData) -> None:
    from tesrpg.systems import magic
    r = magic.entity_resist(char, gamedata)
    if _web is not None:
        _emit_view("resistances",
                   {"rows": [{"name": _RESIST_CN[e], "value": int(r.get(e, 0))} for e in _RES_ELEMS]})
        return
    tbl = Table(box=box.SIMPLE_HEAD, border_style=GOLD_DIM, pad_edge=False)
    tbl.add_column("元素", style=INK)
    tbl.add_column("抗性", justify="right", style=PARCH)
    tbl.add_column("", style=FAINT)
    for e in _RES_ELEMS:
        v = r.get(e, 0)
        note = "弱點" if v < 0 else ("免疫" if v >= 100 else "")
        tbl.add_row(_RESIST_CN[e], f"{v:+d}%", note)
    console.print(_panel(tbl, title="元素抗性(種族+裝備+血脈)"))


def _effect_sheet_lines(char: Character, state: GameState, gamedata: GameData) -> list:
    """角色卡「進行中效果」的完整清單(R114:限時增益 + 持續狀態 + 戰鬥內效果)。
    回 [(text, cls)];cls ∈ good/bad/muted/None。空 → 單行提示。"""
    now = state.time.absolute_hours()
    lines = []
    for b in _timed_buffs(char, now, gamedata, include_blessing=True):
        suffix = f"(餘 {b['remain']} 時)" if b.get("remain") is not None else ""
        lines.append((f"✨ {b['label']}{suffix}", "good"))
    for s in _status_flags(char, state, gamedata, include_disease=False):   # 疾病改列逐病明細(下)避免重複計數
        lines.append((s, "bad"))
    from tesrpg.systems import diseases
    for dl in diseases.active_labels(char, gamedata):   # F2:病名+症狀(原 active_labels 為死碼)
        lines.append((f"🩹 {dl}", "bad"))
    for e in getattr(char, "active_effects", []) or []:   # 戰鬥內護盾/再生/控場(入場即清)
        lines.append((f"⚔ {_effect_label(e)}", None))
    return lines or [("目前沒有進行中的效果。", "muted")]


def sheet_effects(char: Character, state: GameState, gamedata: GameData) -> None:
    lines = _effect_sheet_lines(char, state, gamedata)
    if _web is not None:
        _emit_panel("進行中效果", [_ln(f"• {t}" if c != "muted" else t, c) for t, c in lines])
        return
    body = Text()
    for t, c in lines:
        body.append(f"• {t}\n" if c != "muted" else f"{t}\n", style=PARCH if c != "muted" else INK)
    console.print(_panel(body, title="進行中效果"))


def sheet_factions(char: Character, gamedata: GameData) -> None:
    from tesrpg.systems import factions
    members = [f for f in char.factions if f in gamedata.factions]
    if _web is not None:
        rows = []
        for fid in members:
            rows.append(_hd(f"{gamedata.factions[fid]['name']}「{factions.rank_name(char, gamedata, fid)}」"))
            perk = factions.perk_desc(char, gamedata, fid)
            if perk:
                rows.append(_ln(perk, "muted"))
        _emit_panel("公會與階級", rows or [_ln("你尚未加入任何公會。", "muted")])
        return
    body = Text()
    if not members:
        body.append("你尚未加入任何公會。", style=INK)
    for fid in members:
        body.append(f"{gamedata.factions[fid]['name']}", style=f"bold {GOLD}")
        body.append(f"　「{factions.rank_name(char, gamedata, fid)}」\n", style=PARCH)
        perk = factions.perk_desc(char, gamedata, fid)
        if perk:
            body.append(f"   {perk}\n", style=INK)
    console.print(_panel(body, title="公會與階級"))


# --- 遊戲內指南/圖鑑(codex;唯讀 how-to 內容,R60)------------------------
_CODEX_TONES = {"muted", "faint", "green", "red", "cyan", "gold", "magenta", "yellow"}


def codex_index(gamedata: GameData) -> list:
    """codex 主選單項:[(id, "icon title")],依 order 排序;跳過 _ 前綴的 meta 鍵。"""
    items = [(cid, e) for cid, e in gamedata.codex.items()
             if not cid.startswith("_") and isinstance(e, dict)]
    items.sort(key=lambda kv: (kv[1].get("order", 9999), kv[0]))
    return [(cid, f"{e.get('icon', '📖')} {e.get('title', cid)}") for cid, e in items]


def _shrine_index_rows(gamedata: GameData) -> list:
    """動態『神殿一覽』:掃 world 帶 shrine 欄的地點 → 地名 + 省(隨新增親王自動更新,防陳舊)。"""
    rows = [_hd("已知神殿一覽(隨世界更新)")]
    for loc in (gamedata.world or {}).get("locations", {}).values():
        if loc.get("shrine"):
            rows.append(_kv(loc.get("name", "?"), loc.get("province", "")))
    return rows


def _divine_index_rows(gamedata: GameData) -> list:
    """動態『九神祭壇一覽』:掃 world 帶 divine 欄的地點 → 神名·祝福 + 地名(隨佈點自動更新,防陳舊)。"""
    from tesrpg.systems import divines
    rows = [_hd("九神祭壇一覽(隨世界更新)")]
    for loc in (gamedata.world or {}).get("locations", {}).values():
        god = loc.get("divine")
        if god and god in divines.BLESSINGS:
            bl = divines.BLESSINGS[god]
            rows.append(_kv(f"{bl['name']}({bl['desc']})", loc.get("name", "?")))
    return rows


def _trial_index_rows(gamedata: GameData) -> list:
    """R124 動態『終極真言試煉一覽』:神秘/聖光終極法術的試煉發起地點 + 技能閘(戴德拉/九神見各自條目)。"""
    from tesrpg.systems import trials
    rows = [_hd("終極真言試煉一覽(隨世界更新)")]
    for fam, where, gate, qname in trials.index_sites(gamedata):
        rows.append(_kv(f"{qname}（{fam}）", f"{where}·門檻 {gate}"))
    return rows


def _races_signs_index_rows(gamedata: GameData) -> list:
    """動態『種族 / 星座速查』:掃 gamedata 列各族招牌能力 + 各星座特性(隨資料更新,防陳舊)。"""
    rows = [_hd("十大種族(創角一次性加成 + 招牌能力)")]
    for r in (gamedata.races or {}).values():
        rows.append(_kv(r.get("name", "?"), r.get("ability", "")))
    rows.append(_hd("出生星座(被動天賦 / 每日異能)"))
    for s in (gamedata.birthsigns or {}).values():
        rows.append(_kv(s.get("name", "?"), s.get("note", "")))
    return rows


def _city_advanced_schools(gamedata: GameData, loc_id: str, base: set | None = None) -> list:
    """該城法師公會的進階學派 id 清單(= spell_stock − 全公會保底集 的法術學派;R159)。
    `base`(全 spell_stock 城交集)可預算好傳入 → 只讀本城 stock(directory 逐城呼叫免重掃);
    None → 就地掃全城算 base(地點卡單次呼叫)。無 spell_stock / 隱藏設施 → []。"""
    locs = gamedata.world["locations"]
    loc = locs.get(loc_id, {})
    st = set(loc.get("spell_stock") or [])
    if not st or loc.get("visible"):
        return []
    if base is None:      # 就地算保底集(全 spell_stock 城交集);base 已傳則免全掃
        stocks = [set(l.get("spell_stock") or []) for l in locs.values()
                  if l.get("spell_stock") and not l.get("visible")]
        base = set.intersection(*stocks) if stocks else set()
    return sorted({(gamedata.spells.get(s) or {}).get("school", "") for s in (st - base)} - {""})


def _town_facility_chips(gamedata: GameData, loc_id: str) -> list:
    """地點卡『本地設施』chips(R160b):公會大廳 + 通用服務 + 馬廄/房產;訓練師標宗師技、
    法師公會標進階學派 —— 讓 R29 城鎮專精在現場(而非只在地圖/目錄)可見。純唯讀衍生。"""
    svcs = gamedata.world["locations"].get(loc_id, {}).get("services", [])
    chips = []
    for gid, cn in _GUILD_HALL_CN.items():
        if gid not in svcs:
            continue
        if gid == "mages_guild":
            schools = _city_advanced_schools(gamedata, loc_id)
            if set(schools) >= set(_SCHOOL_CN):
                chips.append("法師公會（通才）")
            elif schools:
                chips.append("法師公會（" + "、".join(_SCHOOL_CN.get(sc, sc) + "系" for sc in schools) + "）")
            else:
                chips.append(cn)
        else:
            chips.append(cn)
    for s, cn in _SVC_FULL.items():
        if s not in svcs:
            continue
        if s == "trainer":
            m = (gamedata.trainer_data(loc_id) or {}).get("master")
            sk = (gamedata.skills.get(m.get("skill")) or {}).get("name", "") if m else ""
            chips.append(f"訓練師（{sk}宗師）" if sk else "訓練師")
        else:
            chips.append(cn)
    if gamedata.has_stable(loc_id):
        chips.append("馬廄")
    if gamedata.house_at(loc_id):
        chips.append("房產")
    return chips


def _services_index_rows(gamedata: GameData) -> list:
    """動態『城鎮服務/宗師目錄』:掃 world services + trainers 宗師 + spell_stock 推導學派佈局
    + 馬廄/房產(R160b:兩者不在 services vocab,補入反查)(R29 城鎮專精化的遊戲內反查表;
    隨資料自動更新,防陳舊)。唯讀推導、零存檔;只列無 visible 閘的地點(隱藏設施不入目錄)。"""
    locs = (gamedata.world or {}).get("locations", {})
    open_locs = {lid: l for lid, l in locs.items() if not l.get("visible")}   # 隱藏地點不入目錄
    rows = [_hd("服務覆蓋速覽(隨世界更新)")]
    rows.append(_kv("通用服務", "·".join(
        f"{cn} {sum(1 for l in open_locs.values() if s in l.get('services', []))} 城"
        for s, cn in _SVC_FULL.items())))
    rows.append(_hd("公會大廳一覽"))
    for gid, cn in _GUILD_HALL_CN.items():
        halls = [l for l in open_locs.values() if gid in l.get("services", [])]
        if not halls:
            continue
        if len(halls) > 6:      # 大公會遍地開花 → 摘要;稀有大廳才逐一列名
            rows.append(_kv(cn, f"{len(halls)} 城·遍佈 {len({l.get('province', '') for l in halls})} 省"))
        else:
            rows.append(_kv(cn, "、".join(f"{l['name']}({l.get('province', '')})" for l in halls)))
    rows.append(_hd(f"宗師指點一覽(可破一般上限 {formulas.TRAINER_CAP})"))
    for lid, td in (gamedata.trainers or {}).items():
        m = (td or {}).get("master")
        loc = locs.get(lid)
        if not m or not loc or loc.get("visible"):
            continue
        sk_name = (gamedata.skills.get(m.get("skill")) or {}).get("name", m.get("skill", "?"))
        rows.append(_kv(f"{sk_name}宗師",
                        f"{loc['name']}({loc.get('province', '')})·可指點至 {m.get('cap', formulas.SKILL_CAP)}"))
    rows.append(_hd("法師公會進階學派(基礎法術各公會皆備)"))
    stocks = {lid: set(locs[lid].get("spell_stock") or []) for lid in open_locs if locs[lid].get("spell_stock")}
    if stocks:
        base = set.intersection(*stocks.values())          # 保底集=全公會共有的基礎法術
        by_school: dict[str, dict[str, list[str]]] = {}    # school → province → [city]
        general: list[str] = []
        base_only: list[str] = []
        for lid, st in stocks.items():
            loc = locs[lid]
            schools = _city_advanced_schools(gamedata, lid, base)   # 共用衍生(地點卡亦用),防兩處漂移
            if set(schools) >= set(_SCHOOL_CN):            # 六學派齊備 → 通才(帝都);4-5 派城落各學派列
                general.append(f"{loc['name']}({loc.get('province', '')})")
            elif not schools:                              # 只賣保底集 → 顯式列出(不靜默消失,防資料漂移誤判)
                base_only.append(loc["name"])
            else:
                for sc in schools:
                    by_school.setdefault(sc, {}).setdefault(loc.get("province", ""), []).append(loc["name"])
        for sc in list(_SCHOOL_CN) + sorted(set(by_school) - set(_SCHOOL_CN)):   # 未知學派鍵退原名(防陳舊)
            if sc in by_school:
                rows.append(_kv(_SCHOOL_CN.get(sc, sc),
                                "·".join(f"{p}:{'、'.join(ns)}" for p, ns in by_school[sc].items())))
        if general:
            rows.append(_kv("通才(六學派)", "、".join(general)))
        if base_only:
            rows.append(_kv("僅基礎法術", "、".join(base_only)))
    # 馬廄/房產(R160b:皆不在 services vocab → 此前只能站進城才看得到;此處補反查)
    rows.append(_hd("馬廄與房產"))
    stables = [loc["name"] + f"({loc.get('province', '')})"
               for lid, loc in open_locs.items() if gamedata.has_stable(lid)]
    rows.append(_kv("馬廄(售坐騎/長槍)", "、".join(stables) if stables else "—"))
    houses = []
    for lid, loc in open_locs.items():
        h = gamedata.house_at(lid)
        if h:
            houses.append(f"{loc['name']}·{h.get('name', '房產')}(第 {h.get('tier', 1)} 級·{h.get('price', 0)} 金)")
    for h in houses:                                       # 房產逐城一列(帶宅名/等級/價)
        rows.append(_kv("房產", h))
    return rows


def _codex_rows(entry: dict, gamedata: GameData) -> list:
    """codex entry.sections → panel rows(h/p/kv/li → _hd/_kv/_ln);未知形狀靜默略過(防陳舊)。"""
    rows = []
    for sec in entry.get("sections", []):
        if "h" in sec:
            rows.append(_hd(sec["h"]))
        elif "kv" in sec and isinstance(sec["kv"], (list, tuple)) and len(sec["kv"]) == 2:
            rows.append(_kv(sec["kv"][0], sec["kv"][1]))
        elif "li" in sec:
            rows.append(_ln("• " + str(sec["li"]), sec.get("c") if sec.get("c") in _CODEX_TONES else None))
        elif "p" in sec:
            rows.append(_ln(str(sec["p"]), sec.get("c") if sec.get("c") in _CODEX_TONES else None))
    if entry.get("dynamic") == "shrines":          # 動態鉤子:curated 內容後追加神殿清單
        rows += _shrine_index_rows(gamedata)
    elif entry.get("dynamic") == "divines":        # R107:九神祭壇清單(掃 world divine 欄,防陳舊)
        rows += _divine_index_rows(gamedata)
    elif entry.get("dynamic") == "trials":         # R124:終極真言試煉一覽(神秘/聖光·掃 quests,防陳舊)
        rows += _trial_index_rows(gamedata)
    elif entry.get("dynamic") == "races_signs":    # 新手清晰度:種族/星座速查(掃 gamedata,防陳舊)
        rows += _races_signs_index_rows(gamedata)
    elif entry.get("dynamic") == "services":       # R159:城鎮服務/宗師目錄(掃 world/trainers/spell_stock,防陳舊)
        rows += _services_index_rows(gamedata)
    return rows or [_ln("(本條目尚無內容)", "muted")]


def codex_panel(entry: dict, gamedata: GameData) -> None:
    """渲染一條 codex 條目(web:原生 panel view;終端:rich fallback)。唯讀、零副作用。"""
    title = f"{entry.get('icon', '📖')} {entry.get('title', '指南')}"
    rows = _codex_rows(entry, gamedata)
    if _web is not None:
        _emit_panel(title, rows)
        return
    body = Text()                                  # 終端 fallback(R27;web-only 下不執行)
    for r in rows:
        if r["t"] == "head":
            body.append(r["s"] + "\n", style=f"bold {GOLD}")
        elif r["t"] == "kv":
            body.append(f"{r['k']}：", style=PARCH)
            body.append(f"{r['v']}\n", style=INK)
        else:
            body.append(r["s"] + "\n", style=INK)
    console.print(_panel(body, title=title))


def _masteries_view(char: Character, gamedata: GameData) -> dict:
    """里程碑頁面(web 原生):按 系統(戰鬥/魔法/潛行)→ 技能 折疊;每節點一張卡含
    二選一兩 option 並列、三態著色(✦已選 / ◆待選=達門檻未選 / ○未達);預設只展開
    有待選的技能。降噪:把扁平 154 卡壓成 22 個可掃技能列、按需展開。唯讀、零存檔。"""
    choices = getattr(char, "mastery_choices", {}) or {}
    by_skill: dict = {}
    for n in mastery._nodes(gamedata):
        by_skill.setdefault(n["skill"], []).append(n)
    n_chosen = n_pending = 0
    systems = []
    for sysk in ("combat", "magic", "stealth"):
        skills_vm = []
        for sid in gamedata.skills_by_spec(sysk):
            nlist = sorted(by_skill.get(sid, []), key=lambda nd: nd["threshold"])
            if not nlist:
                continue
            cur = char.base_skill(sid)
            nodes_vm = []
            c = p = f = 0
            for node in nlist:
                thr = node["threshold"]
                opts = mastery._choosable_options(node)
                single = len(opts) == 1
                oid = choices.get(node["id"])
                if oid is not None:                          # 已選
                    c += 1
                    co = next((o for o in node["options"] if o.get("opt_id") == oid), None)
                    nodes_vm.append({"threshold": thr, "state": "chosen", "single": single,
                                     "options": [{"name": co["name"], "desc": co["desc"]}] if co else [],
                                     "foregone": [] if single else
                                                 [o["name"] for o in opts if o.get("opt_id") != oid]})
                else:                                        # 待選(達門檻)/ 未達
                    reached = cur >= thr
                    if reached:
                        p += 1
                    else:
                        f += 1
                    nodes_vm.append({"threshold": thr, "state": "pending" if reached else "future",
                                     "single": single,
                                     "options": [{"name": o["name"], "desc": o["desc"]} for o in opts],
                                     "remaining": 0 if reached else max(0, thr - cur)})
            n_chosen += c
            n_pending += p
            skills_vm.append({"skill": gamedata.skill_name(sid), "cur": cur, "nodes": nodes_vm,
                              "counts": {"chosen": c, "pending": p, "future": f}, "has_pending": p > 0})
        systems.append({"key": sysk, "name": formulas.SPEC_NAMES[sysk], "skills": skills_vm})
    return {"summary": {"chosen": n_chosen, "pending": n_pending}, "systems": systems}


def sheet_masteries(char: Character, gamedata: GameData) -> None:
    """技能里程碑(v2 二選一):已選(✦)/ 待選=達門檻未選(◆)/ 未達門檻(○)。

    Web:按 系統→技能 折疊的手風琴(`_masteries_view`,二選一配對卡 + 三態著色)。
    終端退路(R27;web-only 下不執行)維持扁平三段列表。
    """
    if _web is not None:
        _emit_view("masteries", _masteries_view(char, gamedata))
        return
    unl = mastery.unlocked(char, gamedata)
    chosen_nodes = set(getattr(char, "mastery_choices", {}).keys())
    other = [e for e in mastery._defs(gamedata)
             if e not in unl and e["node_id"] not in chosen_nodes]
    pending = sorted([e for e in other if char.base_skill(e["skill"]) >= e["threshold"]],
                     key=lambda x: (x["skill"], x["threshold"]))
    future = sorted([e for e in other if char.base_skill(e["skill"]) < e["threshold"]],
                    key=lambda x: (x["skill"], x["threshold"]))
    body = Text()
    if unl:
        body.append("已銘刻\n", style=f"bold {GOLD}")
        for e in unl:
            body.append(f"  ✦ {e['name']}", style="bold magenta")
            body.append(f"（{gamedata.skill_name(e['skill'])} {e['threshold']}） {e['desc']}\n", style=INK)
    if pending:
        single_nodes = {n["id"] for n in mastery._nodes(gamedata) if len(mastery._choosable_options(n)) == 1}
        body.append("\n待選(已達門檻 —— 回城或升級時生效;二選一者擇一,單一者自動授予)\n", style=f"bold {GOLD}")
        for e in pending:
            auto = "(自動授予)" if e["node_id"] in single_nodes else ""
            body.append(f"  ◆ {e['name']}{auto}（{gamedata.skill_name(e['skill'])} {e['threshold']}） {e['desc']}\n",
                        style=PARCH)
    if future:
        body.append("\n未達門檻\n", style=f"bold {GOLD}")
        for e in future:
            cur = char.base_skill(e["skill"])
            body.append(f"  ○ {e['name']}（{gamedata.skill_name(e['skill'])} {cur}/{e['threshold']}）"
                        f" {e['desc']}\n", style=FAINT)
    if not unl and not pending and not future:
        body.append("(無里程碑資料)", style=INK)
    console.print(_panel(body, title="技能里程碑"))


def sheet_achievements(char: Character, gamedata: GameData) -> None:
    """成就子檢視:已達成(✦)+ 未達成(○,desc 兼作如何取得的提示)。唯讀推導。"""
    won, locked = achievements.earned_and_locked(char, gamedata)
    if _web is not None:
        _emit_view("achievements", {
            "earned": [{"name": a["name"], "desc": a["desc"]} for a in won],
            "locked": [{"name": a["name"], "desc": a["desc"]} for a in locked],
        })
        return
    body = Text()
    total = len(achievements._defs(gamedata))
    body.append(f"已達成 {len(won)}/{total}\n", style=f"bold {GOLD}")
    for a in won:
        body.append(f"  ✦ {a['name']}", style="bold magenta")
        body.append(f"  {a['desc']}\n", style=INK)
    if locked:
        body.append("\n未達成\n", style=f"bold {GOLD}")
        for a in locked:
            body.append(f"  ○ {a['name']}  {a['desc']}\n", style=FAINT)
    if not won and not locked:
        body.append("(無成就資料)", style=INK)
    console.print(_panel(body, title="成就"))


def sheet_power(char: Character, state: GameState, gamedata: GameData) -> None:
    from tesrpg.systems import powers
    pid = powers.power_id(char, gamedata)
    if _web is not None:
        if not pid:
            _emit_panel("星座之力", [_ln("你沒有可施展的星座之力。", "muted")])
            return
        pdef = powers.power_def(pid)
        rows = [_hd(pdef["name"])]
        if pdef.get("desc"):
            rows.append(_ln(pdef["desc"]))
        if pdef.get("contexts"):
            rows.append(_kv("可用場景", "、".join(pdef["contexts"])))
        ready = powers.available(char, state, gamedata)
        rows.append(_ln("狀態:今日就緒" if ready else "狀態:今日已施展", "green" if ready else "yellow"))
        _emit_panel("星座之力", rows)
        return
    body = Text()
    if not pid:
        body.append("你沒有可施展的星座之力。", style=INK)
    else:
        pdef = powers.power_def(pid)
        body.append(f"{pdef['name']}\n", style=f"bold {GOLD}")
        if pdef.get("desc"):
            body.append(f"{pdef['desc']}\n", style=PARCH)
        if pdef.get("contexts"):
            body.append(f"可用場景:{'、'.join(pdef['contexts'])}\n", style=INK)
        ready = powers.available(char, state, gamedata)
        body.append("狀態:今日就緒" if ready else "狀態:今日已施展",
                    style="green" if ready else "yellow")
    console.print(_panel(body, title="星座之力"))


def _signed_pct_text(n: int) -> str:
    """整數百分比 → 帶正負號字串(3 → 「+3%」、−6 → 「−6%」、0 → 「±0%」);負號用 U+2212,與圖鑑一致。"""
    return "±0%" if n == 0 else f"{'+' if n > 0 else '−'}{abs(n)}%"


def _bounty_rows(char: Character, gamedata: GameData) -> list:
    """「聲望與通緝」面板的列(web 與文字版共用)。2026-12-08 補:階級、下一階門檻、目前的實際作用。

    所有數字走與實際結算同一出處的函式(預覽 = 實擲,不另算一份):階梯與下一階 = renown / crime 的門檻表,
    買價 = renown.price_parts / price_factor(與 world._buy_chain 乘進買價的是同一個),旁人的敬意 / 忌憚 = 兩個反應話題
    的 requires 用 events.meets 判(與 dialogue.topics_for 過濾話題同一個判斷;2026-12-09 兩軸各管各的,不再有態度位移),
    銷贓加價 = crime.fence_bonus,亡命徒 = crime.is_outlaw。"""
    from tesrpg.systems import crime, events as _ev, renown
    fame, infamy = char.fame, char.infamy
    f_tier, s_tier, o_tier = renown.renown_tier(char), renown.notoriety_social_tier(char), crime.outlaw_standing(char)

    def next_row(value: int, nxt: int | None, title: str | None = None) -> dict:
        if nxt is None:
            return _kv("下一階", "已達頂階")
        return _kv("下一階", f"{title + ' · ' if title else ''}{nxt}(還差 {nxt - value} 點)")

    rows = [_hd("聲望"), _kv("聲望", fame),
            _kv("稱號", f"{renown.renown_title(char)}(第 {f_tier} 階 / 共 {len(renown.FAME_THRESHOLDS)} 階)"
                if f_tier else "尚無稱號"),
            next_row(fame, renown.next_fame_threshold(char), renown.next_renown_title(char)),
            _hd("惡名"), _kv("惡名", infamy),
            _kv("地下身份", f"{crime.notoriety_title(char)}(第 {o_tier} 階 / 共 {len(crime.OUTLAW_THRESHOLDS)} 階)"
                if o_tier else "尚無"),
            next_row(infamy, crime.next_outlaw_threshold(char), crime.next_notoriety_title(char)),
            _kv("令人忌憚", f"第 {s_tier} 階 / 共 {len(renown.INFAMY_SOCIAL_THRESHOLDS)} 階" if s_tier else "尚無"),
            next_row(infamy, renown.next_social_threshold(char))]

    effects = []
    disc, markup = renown.price_parts(char)
    if disc or markup:
        net = pct(renown.price_factor(char) - 1.0)
        parts = "、".join(p for p in (f"聲望 −{pct(disc)}%" if disc else "", f"惡名 +{pct(markup)}%" if markup else "") if p)
        effects.append(_kv("商人買價", f"{'相抵' if net == 0 else _signed_pct_text(net)}({parts})"))
    topics = (getattr(gamedata, "dialogue", None) or {}).get("topics", {})
    for tid, key, text in (("renown_praise", "旁人的敬意", "同袍、友善或中立的居民會說起你的事蹟(多一個「聽聽旁人怎麼說你」話題)"),
                           ("infamy_dread", "旁人的忌憚", "友善、中立或冷淡的居民面露忌憚(多一個「探其口風」話題)")):
        td = topics.get(tid)
        if td and _ev.meets(char, gamedata, td.get("requires")):     # 與 dialogue.topics_for 過濾話題同一個判斷(預覽 = 實擲)
            effects.append(_kv(key, text))
    fence = crime.fence_bonus(char)
    if fence:
        effects.append(_kv("銷贓加價", f"+{pct(fence)}%"))
    if crime.is_outlaw(char):                                   # 開門的原因:地下身份(清賞金洗不掉,只有朝聖能洗)或只是身上有賞金(清掉就關上)
        why = "惡名已成地下身份" if o_tier else "只因身上有賞金,賞金清掉就關上"
        effects.append(_kv("地下世界", f"向你敞開:藏身處、銷贓窩點、地下委託({why})"))
    rows.append(_hd("目前的作用"))
    rows += effects or [_ln(f"聲望滿 {renown.FAME_THRESHOLDS[0]} 或惡名滿 {crime.OUTLAW_THRESHOLDS[0]} 之前,沒有任何加減。", "muted")]
    note = "態度與話題上,名聲與惡名各管各的、不互相抵銷:居民對你的態度只看交情、陣營與身分;兩者都夠,中立或友善的居民兩種反應都有。商人買價是例外:兩邊相加,可能相抵。"
    codex_title = ((getattr(gamedata, "codex", None) or {}).get("crime_bounty") or {}).get("title")
    rows.append(_ln(note + (f"規則全文見圖鑑〈{codex_title}〉。" if codex_title else ""), "muted"))

    rows.append(_hd("通緝"))
    if getattr(char, "guard_kills", 0):                         # R226 續:殺官數(拔劍打死的衛兵;有紀錄才顯示)
        rows.append(_kv("殺官", f"{char.guard_kills} 名"))
    total = sum(char.bounties.values())
    if total:
        rows.append(_ln(f"通緝總額 {total} 金", "red"))
        for prov, amt in sorted(char.bounties.items()):
            if amt:
                rows.append(_kv(prov, f"{amt} 金"))
    else:
        rows.append(_ln("目前無通緝在身。", "green"))
    return rows


_ROW_TONE_TEXT = {"red": "red", "green": "green", "yellow": "yellow", "muted": FAINT}   # 文字版:_ln 色名 → rich 樣式


def sheet_bounty(char: Character, gamedata: GameData) -> None:
    rows = _bounty_rows(char, gamedata)
    if _web is not None:
        _emit_panel("聲望與通緝", rows)
        return
    body = Text()
    for i, r in enumerate(rows):                                # 文字版與 web 同一份列(免兩邊各寫一份而分歧)
        if i:
            body.append("\n")
        if r["t"] == "head":
            body.append(r["s"], style=f"bold {GOLD}")
        elif r["t"] == "kv":
            body.append(f"{r['k']} {r['v']}", style=PARCH)
        else:
            body.append(r["s"], style=_ROW_TONE_TEXT.get(r.get("c"), INK))
    console.print(_panel(body, title="聲望與通緝"))


def _tr_bonus(category: str, key: str, gamedata: GameData) -> str:
    if category == "skills":
        return gamedata.skill_name(key)
    if category == "attrs":
        return formulas.ATTRIBUTE_NAMES.get(key, key)
    if category == "resist":
        return _RESIST_CN.get(key, key)
    return {"health": "生命", "magicka": "法力", "fatigue": "體力"}.get(key, key)


def _describe_set_bonus(b: dict | None, gamedata: GameData) -> str:
    """把套裝 bonus dict 譯成人話(供角色卡顯示實際效果,如「法力上限 +40、施法省力 20%」)。"""
    if not b:
        return ""
    k = b.get("kind"); mag = int(b.get("magnitude", 0)); parts = []
    if k in ("fortify_resource", "armor_fortify"):
        parts.append(f"{_tr_bonus('resources', b['stat'], gamedata)}上限 +{mag}")
    elif k == "fortify_skill":
        parts.append(f"{_tr_bonus('skills', b['skill'], gamedata)} +{mag}")
    elif k == "fortify_attribute":
        parts.append(f"{_tr_bonus('attrs', b['attr'], gamedata)} +{mag}")
    elif k == "resist_element":
        parts.append(f"{_tr_bonus('resist', b['element'], gamedata)}抗性 +{mag}%")
    if "cast_fatigue_factor" in b:
        parts.append(f"施法省力 {int(round((1 - b['cast_fatigue_factor']) * 100))}%")
    return "、".join(parts)


def sheet_equipment(char: Character, gamedata: GameData) -> None:
    from tesrpg.systems import inventory
    if _web is not None:
        rows = [_kv("武器", _plain(weapon_line(char, gamedata)))]
        if char.offhand:
            rows.append(_kv("副手", gamedata.item_name(char.offhand)
                            + _ench_suffix(gamedata, char.offhand) + _charge_suffix(char, gamedata, char.offhand)))
        for slot in ("helmet", "cuirass", "gauntlets", "boots", "shield", "amulet", "ring1", "ring2"):
            iid = char.equipped.get(slot)
            if iid:
                rows.append(_kv(_SLOT_CN[slot], gamedata.item_name(iid)
                                + _temper_suffix(char, iid) + _ench_suffix(gamedata, iid)))
        rows.append(_kv("護甲值", f"{_armor_display(char, gamedata)}"))  # R200:戰鬥實際護甲值(淬鍊 / 護甲技能折算都算進去)
        _atip = _armor_tip(char, gamedata, short=True)
        if _atip:
            rows.append(_ln(f"　{_atip}", "faint"))      # 分解(總值不再等於上列各件名目值相加)
        _smat, _scnt, _sb = inventory.set_progress(char, gamedata)
        if _scnt == 4 and _sb:                          # 穿滿四件同材質 → 套裝啟用
            _sn = gamedata.armor_sets.get(_smat, {}).get("name", "整套同材質")
            rows.append(_ln(f"套裝加成　{_sn}（{_describe_set_bonus(_sb, gamedata)}）", "green"))
        elif _scnt >= 2 and _sb:                         # 部分湊齊 → 進度提示(讓玩家知道快湊滿)
            _sn = gamedata.armor_sets.get(_smat, {}).get("name", "套裝")
            rows.append(_ln(f"套裝進度　{_sn} {_scnt}/4(穿滿享:{_describe_set_bonus(_sb, gamedata)})", "faint"))
        bon = inventory.equipment_bonuses(char, gamedata)
        for label, cat in (("技能", "skills"), ("屬性", "attrs"), ("抗性", "resist"), ("資源", "resources")):
            d = bon.get(cat) or {}
            if d:
                rows.append(_kv(f"{label}加成", "、".join(f"{_tr_bonus(cat, k, gamedata)}{v:+d}" for k, v in d.items())))
        _emit_panel("穿戴與套裝", rows)
        return
    body = Text()
    body.append("武器  ", style=GOLD)
    body.append(weapon_line(char, gamedata) + "\n", style=PARCH)
    if char.offhand:
        body.append("副手  ", style=GOLD)
        body.append(gamedata.item_name(char.offhand)
                    + _ench_suffix(gamedata, char.offhand) + _charge_suffix(char, gamedata, char.offhand)
                    + "\n", style=PARCH)
    for slot in ("helmet", "cuirass", "gauntlets", "boots", "shield", "amulet", "ring1", "ring2"):
        iid = char.equipped.get(slot)
        if iid:
            body.append(f"{_SLOT_CN[slot]}  ", style=GOLD)
            body.append(gamedata.item_name(iid) + _temper_suffix(char, iid)
                        + _ench_suffix(gamedata, iid) + "\n", style=PARCH)
    body.append(f"護甲值  {_armor_display(char, gamedata)}\n", style=INK)  # R200:戰鬥實際護甲值
    _atip = _armor_tip(char, gamedata, short=True)
    if _atip:
        body.append(f"        {_atip}\n", style=FAINT)
    _smat, _scnt, _sb = inventory.set_progress(char, gamedata)
    if _scnt == 4 and _sb:                              # 穿滿四件同材質 → 套裝啟用(顯示實際效果)
        _setname = gamedata.armor_sets.get(_smat, {}).get("name", "整套同材質")
        body.append(f"套裝加成  {_setname}（{_describe_set_bonus(_sb, gamedata)}）\n", style="bold green")
    elif _scnt >= 2 and _sb:                            # 部分湊齊 → 進度提示
        _setname = gamedata.armor_sets.get(_smat, {}).get("name", "套裝")
        body.append(f"套裝進度  {_setname} {_scnt}/4(穿滿享:{_describe_set_bonus(_sb, gamedata)})\n", style="grey62")
    bon = inventory.equipment_bonuses(char, gamedata)
    for label, cat in (("技能", "skills"), ("屬性", "attrs"), ("抗性", "resist"), ("資源", "resources")):
        d = bon.get(cat) or {}
        if d:
            body.append(f"{label}加成  ", style=GOLD)
            body.append("、".join(f"{_tr_bonus(cat, k, gamedata)}{v:+d}" for k, v in d.items()) + "\n",
                        style=PARCH)
    console.print(_panel(body, title="穿戴與套裝"))


def sheet_vampirism(char: Character, gamedata: GameData) -> None:
    from tesrpg.systems import vampirism
    if _web is not None:
        if not vampirism.is_vampire(char):
            _emit_panel("吸血鬼狀態", [_ln("你不是吸血鬼。", "muted")])
            return
        nm = vampirism.STAGE_NAMES[min(3, max(0, char.vampire_stage))]
        rows = [_ln(f"吸血鬼 階級 {char.vampire_stage} 「{nm}」", "red")]
        for cat, label, d in (("attrs", "屬性", char.vampire_attr_bonus),
                              ("skills", "技能", char.vampire_skill_bonus),
                              ("resist", "抗性", char.vampire_resist)):
            if d:
                rows.append(_kv(label, "、".join(f"{_tr_bonus(cat, k, gamedata)}{v:+d}" for k, v in d.items())))
        rows.append(_ln("(階級越餓越高,進食歸 0;火焰轉弱點、免疫疾病)", "faint"))
        _emit_panel("吸血鬼狀態", rows)
        return
    body = Text()
    if not vampirism.is_vampire(char):
        body.append("你不是吸血鬼。", style=INK)
    else:
        nm = vampirism.STAGE_NAMES[min(3, max(0, char.vampire_stage))]
        body.append(f"吸血鬼 階級 {char.vampire_stage} 「{nm}」\n", style="bold red")
        for cat, label, d in (("attrs", "屬性", char.vampire_attr_bonus),
                              ("skills", "技能", char.vampire_skill_bonus),
                              ("resist", "抗性", char.vampire_resist)):
            if d:
                body.append(f"{label}  ", style=GOLD)
                body.append("、".join(f"{_tr_bonus(cat, k, gamedata)}{v:+d}" for k, v in d.items())
                            + "\n", style=PARCH)
        body.append("（階級越餓越高,進食歸 0;火焰轉弱點、免疫疾病)", style=FAINT)
    console.print(_panel(body, title="吸血鬼狀態"))


def sheet_lycanthropy(char: Character, state: GameState, gamedata: GameData) -> None:
    from tesrpg.systems import lycanthropy
    beast = lycanthropy.is_beast(char, state)
    is_ww = lycanthropy.is_werewolf(char)
    has_ring = is_ww and lycanthropy.has_hircine_ring(char, gamedata)
    if beast:
        remain = max(0, getattr(char, "beast_form_until", 0) - state.time.absolute_hours())
        phase = f"🐺 獸形中(尚餘約 {remain} 小時;吞噬獵物可續)"
    elif is_ww:
        phase = "人形(可於戰鬥中獸化變身," + ("獵者之戒:可隨意變身)" if has_ring else "每日一次)")
    elif lycanthropy.is_infected(char):
        phase = "🌑 狼人熱潛伏中(數日後將轉化)"
    else:
        phase = "未染狼人之血"
    # 獸血進程(餵食成長):階名 + 距下一階
    tier_lines: list[str] = []
    if is_ww:
        prog = lycanthropy.tier_progress(char)
        tline = f"獸血階 {prog['tier']}「{prog['name']}」(累計吞噬 {prog['feeds']})"
        if "remaining" in prog:
            tline += f" · 距「{prog['next_name']}」還 {prog['remaining']} 次吞噬"
        tier_lines.append(tline)
        if prog["tier"] >= lycanthropy.HOWL_TIER:
            tier_lines.append("已習「恫嚇之嚎」(獸形中可嚎叫懼敵)")
        if has_ring:
            tier_lines.append("✦ 佩戴獵者之戒 —— 不受每日變身次數所限")
    layers = (("attrs", "屬性", getattr(char, "werewolf_attr_bonus", {})),
              ("resist", "抗性", getattr(char, "werewolf_resist", {})))
    note = "(獸形:利爪撕敵、巨量生命、刀槍難傷,但脫去裝備、無法施法/用物/持械;與潛行互斥。越常以獸形吞噬獵物,獸血越濃。入城會被驅避;尋獵巫女巫可解咒)"
    if _web is not None:
        rows = [_ln(phase, "red" if beast else "muted")]
        for t in tier_lines:
            rows.append(_ln(t, "magenta"))
        if beast and getattr(char, "werewolf_health_bonus", 0):
            rows.append(_kv("獸形生命", f"+{char.werewolf_health_bonus}"))
        for cat, label, d in layers:
            if d:
                rows.append(_kv(label, "、".join(f"{_tr_bonus(cat, k, gamedata)}{v:+d}" for k, v in d.items())))
        rows.append(_ln(note, "faint"))
        _emit_panel("狼人狀態", rows)
        return
    body = Text()
    body.append(phase + "\n", style="bold red" if beast else INK)
    for t in tier_lines:
        body.append(t + "\n", style="magenta")
    if beast and getattr(char, "werewolf_health_bonus", 0):
        body.append("獸形生命  ", style=GOLD)
        body.append(f"+{char.werewolf_health_bonus}\n", style=PARCH)
    for cat, label, d in layers:
        if d:
            body.append(f"{label}  ", style=GOLD)
            body.append("、".join(f"{_tr_bonus(cat, k, gamedata)}{v:+d}" for k, v in d.items())
                        + "\n", style=PARCH)
    body.append(note, style=FAINT)
    console.print(_panel(body, title="狼人狀態"))


def party_panel(char: Character, gamedata: GameData) -> None:
    """隊伍面板:各同伴 HP/上限 + 羈絆級(倒下標『負傷待療』)+ 忠誠弧/頂點狀態。"""
    from tesrpg.systems import party
    items = []
    for cid in char.companions:
        nm = gamedata.companions.get(cid, {}).get("name", cid)   # 防毀損存檔的已移除同伴 id
        cur, mx = party.current_hp(char, gamedata, cid), party.max_hp(char, gamedata, cid)
        downed = party.is_downed(char, gamedata, cid)
        hp_s = "負傷待療" if downed else f"{cur}/{mx}"
        if party.arc_done(char, gamedata, cid):          # 忠誠弧已成 → 標頂點名
            cap = gamedata.companions.get(cid, {}).get("capstone", {})
            arc = f"★ {cap.get('label', '忠誠')}"
        elif party.arc_offerable(char, gamedata, cid):   # 羈絆達門檻 → 暗示可傾聽心事
            arc = "（有心事可傾聽）"
        else:
            arc = ""
        items.append((nm, hp_s, party.bond_name(char, cid), downed, arc))
    note = "(同伴 HP 跨戰持久;倒下→負傷退場,休息/旅店過夜可康復再上陣。並肩獲勝累積羈絆 → 更耐打;達羈絆門檻可『與同伴交談』傾聽其專屬支線)"
    if _web is not None:
        rows = []
        for nm, hp_s, bond, downed, arc in items:
            rows.append(_kv(nm, f"{hp_s} · 羈絆「{bond}」{('· ' + arc) if arc else ''}"))
        if not rows:
            rows = [_ln("你目前沒有同伴。", "muted")]
        rows.append(_ln(note, "faint"))
        _emit_panel("隊伍", rows)
        return
    body = Text()
    if not items:
        body.append("你目前沒有同伴。", style=INK)
    for nm, hp_s, bond, downed, arc in items:
        body.append(f"{nm}  ", style=GOLD)
        body.append(hp_s, style=("red" if downed else PARCH))
        body.append(f"  羈絆「{bond}」", style="cyan")
        if arc:
            body.append(f"  {arc}", style="gold1")
        body.append("\n")
    body.append(note, style=FAINT)
    console.print(_panel(body, title="隊伍"))


def companion_manage_panel(char: Character, gamedata: GameData, cid: str) -> None:
    """同伴管理面板:由「屬性+技能+裝備」導出的戰力 + 穿戴裝備 + 戰術傾向 + 羈絆(同伴深化 Tier 2)。"""
    from tesrpg.systems import party
    t = gamedata.companions.get(cid, {})
    nm = t.get("name", cid)
    dmg, wskill, wid = party.derived_weapon(char, gamedata, cid)
    armor, _ = party.derived_armor(char, gamedata, cid, t.get("armor_rating", 0))
    cur, mx = party.current_hp(char, gamedata, cid), party.max_hp(char, gamedata, cid)
    wname = gamedata.item(wid)["name"] if wid else f"{t.get('attack', {}).get('name', '自備武器')}(自備)"
    aid = char.companion_gear.get(cid, {}).get("armor")
    aname = f"{gamedata.item(aid)['name']}" if aid else "自備護甲"
    tactic = party.build_label(char, cid) or ("可選定" if party.build_offerable(char, gamedata, cid) else "未定")
    data = [("生命", f"{cur}/{mx}"),
            ("武器", f"{wname} · 傷 {dmg} · 技 {wskill}"),
            ("護甲", f"{aname} · 護甲值 {armor}"),
            ("戰術傾向", tactic),
            ("羈絆", party.bond_name(char, cid))]
    note = "裝備武器/護甲即依同伴屬性/技能導出戰力(裝上的裝備移出背包·可卸下收回);達羈絆門檻可定下戰術傾向。"
    if _web is not None:
        rows = [_kv(k, v) for k, v in data]
        rows.append(_ln(note, "faint"))
        _emit_panel(f"同伴 · {nm}", rows)
        return
    body = Text()
    for k, v in data:
        body.append(f"{k}：", style=GOLD)
        body.append(f"{v}\n", style=PARCH)
    body.append(note, style=FAINT)
    console.print(_panel(body, title=f"同伴 · {nm}"))


def companion_talk(name: str, line: str, bond: str) -> None:
    """同伴對話:名 + 依羈絆階的台詞(就地交談,非分支對話樹)。"""
    if _web is not None:
        _emit_panel(f"💬 {name}", [_ln(f"「{line}」"), _ln(f"羈絆「{bond}」", "faint")])
        return
    body = Text()
    body.append(f"{name}：", style=GOLD)
    body.append(f"「{line}」\n", style="italic " + PARCH)
    body.append(f"（羈絆「{bond}」)", style=FAINT)
    console.print(_panel(body, title="交談", style="green"))


def _boon_bonus_parts(attr, skill, resist, magicka, spell_power, gamedata: GameData) -> list:
    """把誓福/達貢層的加成 dict 譯成人話小段(供角色卡顯示實際數值)。"""
    parts = []
    for k, v in (attr or {}).items():
        parts.append(f"{_tr_bonus('attrs', k, gamedata)}{v:+d}")
    for k, v in (skill or {}).items():
        parts.append(f"{_tr_bonus('skills', k, gamedata)}{v:+d}")
    for k, v in (resist or {}).items():
        parts.append(f"{_tr_bonus('resist', k, gamedata)}抗{v:+d}%")
    if magicka:
        parts.append(f"法力上限 +{int(magicka)}")
    if spell_power:
        parts.append(f"法術威力 +{int(round(spell_power * 100))}%")
    return parts


def sheet_boons(char: Character, gamedata: GameData) -> None:
    """R45/R107/R115 永久誓福總覽:戴德拉親王 + 九神 + 詛咒/收尾誓福(`char.boons`)+ 達貢之力(主線慘勝)。
    唯讀;各為獨立疊加層,絕不寫回基礎值(此處只讀 boons.json 登錄表 + dagon_* 快取)。"""
    from tesrpg.systems import dagon_boon
    reg = getattr(gamedata, "boons", {}) or {}
    held = [(bid, reg[bid]) for bid in (getattr(char, "boons", None) or []) if bid in reg]
    dagon = dagon_boon.has_boon(char)
    total = len(held) + (1 if dagon else 0)

    def _parts(spec):
        return _boon_bonus_parts(spec.get("attr", {}), spec.get("skill", {}), spec.get("resist", {}),
                                 spec.get("magicka", 0), spec.get("spell_power", 0.0), gamedata)

    if _web is not None:
        if not total:
            _emit_panel("永久誓福", [_ln("你尚未獲得任何戴德拉親王或九神的永久誓福。", "muted"),
                                    _ln("(完成親王神殿試煉 / 九神選民試煉可得)", "faint")])
            return
        rows: list = []
        if dagon:
            rows.append(_hd("達貢之力 —— 主線慘勝"))
            rows.append(_ln("、".join(_boon_bonus_parts(char.dagon_attr_bonus, char.dagon_skill_bonus,
                            char.dagon_resist, char.dagon_magic_bonus, 0.0, gamedata)) or "(無數值)", "cyan"))
        for _bid, spec in held:
            rows.append(_hd(spec.get("name", _bid)))
            rows.append(_ln("、".join(_parts(spec)) or "(無數值)", "cyan"))
        rows.append(_ln(f"共 {total} 道永久誓福(各為獨立疊加層,絕不寫回基礎值)", "faint"))
        _emit_panel("永久誓福", rows)
        return
    body = Text()
    if not total:
        body.append("你尚未獲得任何戴德拉親王或九神的永久誓福。", style=INK)
    else:
        if dagon:
            body.append("達貢之力 —— 主線慘勝\n", style="bold gold1")
            body.append("　" + ("、".join(_boon_bonus_parts(char.dagon_attr_bonus, char.dagon_skill_bonus,
                        char.dagon_resist, char.dagon_magic_bonus, 0.0, gamedata)) or "(無數值)") + "\n", style=PARCH)
        for _bid, spec in held:
            body.append(f"{spec.get('name', _bid)}\n", style="bold gold1")
            body.append("　" + ("、".join(_parts(spec)) or "(無數值)") + "\n", style=PARCH)
        body.append(f"共 {total} 道永久誓福(各為獨立疊加層,絕不寫回基礎值)", style=FAINT)
    console.print(_panel(body, title="永久誓福"))


def sheet_diseases(char: Character, state: GameState, gamedata: GameData) -> None:
    """R53 疾病總覽:名稱/症狀 + 當前懲罰(含惡化階)+ 下次惡化 + 流行病 DoT。唯讀。"""
    from tesrpg.systems import diseases
    reg = getattr(gamedata, "diseases", {}) or {}
    now = state.time.absolute_hours()
    active = [d for d in (getattr(char, "diseases", None) or []) if d.get("id") in reg]

    def _fields(d):
        spec = reg[d["id"]]
        at = d.get("at", now)
        step = diseases._worsen_step(spec, at, now)
        w = spec.get("worsen") or {}
        pen = []
        for k, v in spec.get("attr", {}).items():
            pen.append(f"{_tr_bonus('attrs', k, gamedata)}{v + w.get('attr', {}).get(k, 0) * step:+d}")
        for k, v in spec.get("skill", {}).items():
            pen.append(f"{_tr_bonus('skills', k, gamedata)}{v + w.get('skill', {}).get(k, 0) * step:+d}")
        if not w:
            worsen = "不惡化"
        elif step >= w.get("max_steps", 0):
            worsen = f"已達最重(第 {step} 階)"
        else:
            days_to_next = (step + 1) * max(1, w.get("per_days", 1)) - max(0, (now - at) // 24)
            worsen = f"第 {step} 階 · 約 {max(0, days_to_next)} 日後加重"
        dot = spec.get("dot")
        dot_txt = f"每 {dot.get('per_hours', 6)} 時 -{dot.get('magnitude', 0)} 血" if dot else None
        return spec["name"], spec.get("symptom", ""), "、".join(pen) or "(無)", worsen, dot_txt

    if _web is not None:
        if not active:
            _emit_panel("疾病", [_ln("你目前沒有染上任何疾病。", "muted")])
            return
        rows = []
        for d in active:
            name, symptom, pen, worsen, dot = _fields(d)
            rows.append(_hd(name))
            if symptom:
                rows.append(_ln(symptom, "faint"))
            rows.append(_kv("懲罰", pen))
            rows.append(_kv("惡化", worsen))
            if dot:
                rows.append(_kv("流行病", dot))
        rows.append(_ln("治癒:療疾藥水 / 神殿祈禱 / 淨疫術(恢復系)", "faint"))
        _emit_panel("疾病", rows)
        return
    body = Text()
    if not active:
        body.append("你目前沒有染上任何疾病。", style=INK)
    else:
        for d in active:
            name, symptom, pen, worsen, dot = _fields(d)
            body.append(f"{name}\n", style="bold yellow")
            if symptom:
                body.append(f"　{symptom}\n", style=FAINT)
            body.append(f"　懲罰 {pen}　惡化 {worsen}" + (f"　流行病 {dot}" if dot else "") + "\n", style=PARCH)
        body.append("治癒:療疾藥水 / 神殿祈禱 / 淨疫術(恢復系)", style=FAINT)
    console.print(_panel(body, title="疾病"))


def sheet_skooma(char: Character, state: GameState, gamedata: GameData) -> None:
    from tesrpg.systems import skooma
    add = getattr(char, "skooma_addiction", 0)
    high = skooma.is_high(char, state)
    remain = max(0, getattr(char, "skooma_high_until", 0) - state.time.absolute_hours()) if high else 0
    step = skooma.withdrawal_step(char, state)
    if high:
        phase = f"🌙 亢奮中(尚餘 {remain} 小時)"
    elif step > 0:
        phase = f"💀 戒斷中(階 {step}/{skooma.WITHDRAWAL_MAX_STEPS})"
    elif add > 0:
        phase = "清醒(殘癮未消;持續清醒會慢慢戒掉)"
    else:
        phase = "未沾染月糖"
    layers = (("attrs", "屬性", char.skooma_attr_bonus),
              ("skills", "技能", char.skooma_skill_bonus))
    note = "(亢奮短而戒斷長;追藥越深、越久未用藥越痛。清醒夠久可自行戒除,或行淨糖之儀解癮)"
    if _web is not None:
        rows = [_ln(phase, "magenta" if high else ("red" if step else "muted")),
                _kv("成癮度", f"{add} / 上限 {skooma.MAX_ADDICTION}(門檻 {skooma.WITHDRAWAL_THRESHOLD})")]
        for cat, label, d in layers:
            if d:
                rows.append(_kv(label, "、".join(f"{_tr_bonus(cat, k, gamedata)}{v:+d}" for k, v in d.items())))
        rows.append(_ln(note, "faint"))
        _emit_panel("斯庫瑪/月糖狀態", rows)
        return
    body = Text()
    body.append(phase + "\n", style="bold magenta" if high else ("bold red" if step else INK))
    body.append("成癮度  ", style=GOLD)
    body.append(f"{add} / 上限 {skooma.MAX_ADDICTION}(戒斷門檻 {skooma.WITHDRAWAL_THRESHOLD})\n", style=PARCH)
    for cat, label, d in layers:
        if d:
            body.append(f"{label}  ", style=GOLD)
            body.append("、".join(f"{_tr_bonus(cat, k, gamedata)}{v:+d}" for k, v in d.items())
                        + "\n", style=PARCH)
    body.append(note, style=FAINT)
    console.print(_panel(body, title="斯庫瑪/月糖狀態"))


def _practice_note(char: Character, gamedata: GameData, skill_id: str) -> str:
    """R224 技能詳情的「練習」一行:做什麼、練得到哪裡、現在能不能練(原因取自 `progression.practice_block`,
    與練習選單、實際拒絕同一個出處)。"""
    from tesrpg.systems import progression
    label = gamedata.skills[skill_id].get("practice", {}).get("label", "")
    why = progression.practice_block(char, gamedata, skill_id)
    return (f"{label}(只能練到 {formulas.PRACTICE_CAP} 級,再上去靠訓練師或實戰)"
            + (f" —— 現在不能練:{why}" if why else ""))


def sheet_skill_detail(char: Character, gamedata: GameData, skill_id: str) -> None:
    sd = gamedata.skills[skill_id]
    eff, base = char.skill(skill_id), char.base_skill(skill_id)
    if _web is not None:
        rows = [_hd(f"{sd['name']}（{formulas.SPEC_NAMES.get(sd['spec'], sd['spec'])}）　等級 {eff}"
                    + (f"(基礎 {base})" if eff != base else ""))]
        if char.is_major_skill(skill_id):
            rows.append(_ln(f"✦ 主修技能(升點給 ×{formulas.MAJOR_SKILL_XP_MULT:g} 等級經驗)", "magenta"))
        if sd.get("desc"):
            rows.append(_ln(sd["desc"], "muted"))
        if sd.get("mechanic"):
            rows.append(_kv("作用", sd["mechanic"]))
        need = formulas.skill_threshold(base)
        cur = char.skill_xp.get(skill_id, 0.0)
        pct = int(cur / need * 100) if need > 0 else 0   # trunc-ok:進度百分比刻意截斷(未滿不顯示 100%)
        rows.append(_kv("熟練進度", f"{pct}%（{cur:.1f}/{need:.1f} → {base + 1} 級)"))
        nxt = mastery.next_threshold(char, gamedata, skill_id)
        if nxt:
            rows.append(_ln(f"下一里程碑　{nxt['name']}（{nxt['threshold']} 級,還差 {nxt['remaining']}）", "faint"))
        p = sd.get("practice", {})
        if p:
            rows.append(_kv("練習成本", f"體力 {p.get('fatigue', '?')} · {p.get('hours', '?')} 小時 · "
                                       f"+{p.get('xp', 0):.2f} xp(體力不足時 xp 減半)"))
            rows.append(_kv("練習", _practice_note(char, gamedata, skill_id)))     # R224:上限與條件
        _emit_panel("技能詳情", rows)
        return
    body = Text()
    body.append(f"{sd['name']}（{formulas.SPEC_NAMES.get(sd['spec'], sd['spec'])}）", style=f"bold {GOLD}")
    body.append(f"   等級 {eff}" + (f"(基礎 {base})" if eff != base else "") + "\n", style=PARCH)
    if char.is_major_skill(skill_id):
        body.append(f"✦ 主修技能(升點給 ×{formulas.MAJOR_SKILL_XP_MULT:g} 等級經驗)\n", style="bold magenta")
    if sd.get("desc"):
        body.append(sd["desc"] + "\n", style=INK)
    if sd.get("mechanic"):
        body.append("作用  ", style=GOLD)
        body.append(sd["mechanic"] + "\n", style=PARCH)
    need = formulas.skill_threshold(base)
    cur = char.skill_xp.get(skill_id, 0.0)
    pct = int(cur / need * 100) if need > 0 else 0   # trunc-ok:進度百分比刻意截斷(未滿不顯示 100%)
    body.append(f"熟練進度  {pct}%（{cur:.1f}/{need:.1f} → {base + 1} 級)\n", style=INK)
    nxt = mastery.next_threshold(char, gamedata, skill_id)
    if nxt:
        body.append(f"下一里程碑  {nxt['name']}（{nxt['threshold']} 級,還差 {nxt['remaining']}）\n", style=FAINT)
    p = sd.get("practice", {})       # 唯讀:直接讀靜態 practice 價碼(切勿呼叫 progression.practice_cost,它會扣體力)
    if p:
        body.append(f"練習成本  體力 {p.get('fatigue', '?')} · {p.get('hours', '?')} 小時 · "
                    f"+{p.get('xp', 0):.2f} xp(體力不足時 xp 減半)\n", style=INK)
        body.append(f"練習  {_practice_note(char, gamedata, skill_id)}", style=INK)
    console.print(_panel(body, title="技能詳情"))


_SCHOOL_CN = {"destruction": "毀滅", "restoration": "恢復", "alteration": "變化",
              "conjuration": "召喚", "illusion": "幻術", "mysticism": "神秘"}


def school_name(school: str) -> str:
    """法術學派英文 id → 繁中名(未知則原樣回傳)。"""
    return _SCHOOL_CN.get(school, school)


def spell_effect_summary(gamedata: GameData, spell_id: str, anchor: bool = False) -> str:
    """把法術 effect 結構渲染成一行可讀「作用」(資料驅動,直接讀 effect 結構顯示基礎效果;
    施法者加成如達貢之佑增幅召喚不計入此基礎摘要)。anchor=True(R203b 永契之僕:這隻召喚物會成為契僕)→ 召喚改標「永駐」。"""
    sp = gamedata.spells[spell_id]
    e = sp["effect"]
    k = e["kind"]
    elem = _RESIST_CN.get(e.get("element"), "")
    mag = e.get("magnitude", 0)
    turns = e.get("turns", 0)
    tgt = sp.get("target")
    ally_p = "群體" if tgt == "allies" else ""              # 群體前綴
    ally_who = "同伴" if tgt in ("ally", "allies") else ""   # 對同伴

    def _st(st: dict) -> str:
        s = st.get("status")
        el = _RESIST_CN.get(st.get("element"), "")
        m = st.get("magnitude", 0)
        t = st.get("turns", 0)
        return {"dot": f"{el}持續傷害 {m}/回合×{t}", "regen": f"再生 +{m}/回合×{t}",
                "paralyze": f"麻痺 {t} 回合", "fear": f"恐懼 {t} 回合",
                "soul_trap": f"擒魂 {t} 回合", "stagger": f"踉蹌 {t} 回合",
                "weaken": f"衰弱 {pct(m)}%·{t} 回合", "slow": f"遲緩 {t} 回合",
                "benumb": f"凍麻(降命中){t} 回合", "calm": f"安撫 {t} 回合",
                "consecration": f"聖化減傷 {pct(m)}%·{t} 回合"}.get(s, "狀態")

    if k == "damage":
        return f"{elem}傷害 {mag}"
    if k == "damage_status":
        return f"{elem}傷害 {mag} + {_st(e['status'])}"
    if k == "damage_all":
        return f"全體{elem}傷害 {mag}"
    if k == "damage_status_all":
        return f"全體{elem}傷害 {mag} + {_st(e['status'])}"
    if k == "heal":
        base = f"{ally_p}治療{ally_who} +{mag}"
        return base + "(對不死敵灼燒)" if sp.get("smite_undead") else base   # R123 治療傷害不死
    if k == "radiant":   # R123 破曉之光:治全隊 + 灼燒全體不死
        return f"治全隊 +{e.get('heal', 0)}・全體不死聖光傷害 {mag}"
    if k == "shield":
        return f"{ally_who}護盾 +{mag}（{turns} 回合)"
    if k == "weapon_imbue":   # 戰法師奧術灌注
        return f"兵刃附{elem} +{mag}/擊（{turns} 回合)"
    if k == "empower":        # 騎士號令
        return f"{ally_p}鼓舞{ally_who}攻擊 +{round(mag * 100)}%（{turns} 回合)"
    if k == "restore_fatigue":
        return f"回復體力 +{mag}"
    if k == "fear":
        return f"使目標恐懼（{turns} 回合)"
    if k == "weaken":
        return f"削弱目標攻擊 {round(mag * 100)}%（{turns} 回合)"
    if k == "soul_trap":
        return f"擒魂:死亡時捕獲靈魂（{turns} 回合)"
    if k == "summon":
        cn = gamedata.bestiary.get(e.get("creature"), {}).get("name", e.get("creature", ""))
        return f"召喚 {cn}（永駐 · 不逾時)" if anchor else f"召喚 {cn}（{turns} 回合)"
    if k == "bound_weapon":   # 召喚束縛兵刃
        return f"束縛兵刃:傷害 {mag},無視護甲{'·雙手' if e.get('two_handed') else ''}（{turns} 回合)"
    if k == "ward":           # 神秘結界
        ab = "・吸魔" if e.get("absorb") else ""
        return f"結界:吸收法術傷害 {mag}{ab}（{turns} 回合)"
    if k == "dispel":         # 神秘驅散
        return "驅散自身的恐懼/麻痺/侵蝕等不良效果"
    if k == "cure_disease":   # R53 淨疫術
        return "淨化自身的疾病 + 吸血/狼人潛伏期(不解已轉化詛咒)"
    if k == "reanimate":      # 召喚亡者復生
        return f"復生一具敵屍為盟友（{turns} 回合)"
    if k == "apply_status":
        who = "使目標" if tgt == "enemy" else (ally_who or "自身")
        return who + _st(e["status"])
    if k == "status_all":
        return f"全體{_st(e['status'])}"
    # R104 實用/幻術魔法(戰鬥外)
    if k == "calm":
        return f"安撫敵人暫失戰意（{turns} 回合;敵越多越難、solo BOSS 免疫;全數安撫可從容脫戰)"
    if k == "charm":
        return f"魅惑:提升說服/套話/議價、降低偷竊風險（{e.get('hours', 0)} 小時)"
    if k == "invisibility":
        return f"隱形:重獲偷襲先機 + 降低旅途遭遇 + 繞過城門盤查（{e.get('hours', 0)} 小時;攻擊即破)"
    if k == "feather":
        from tesrpg.systems import spellfx
        return f"羽落:負重上限 +{spellfx.FEATHER_CARRY_BONUS}（{e.get('hours', 0)} 小時)"
    if k == "detect_life":
        return f"偵知生物:預先揭露敵情並取得偵查先機（{e.get('hours', 0)} 小時)"
    if k == "scry":
        return "靈視:地城中對任一遠格主動揭露(" + ("中心 + 四鄰" if e.get("radius") else "單格") + ")"
    if k == "telekinesis":
        return f"念力:地城中隔空撥開陷阱機關、毫髮無傷（{e.get('hours', 0)} 小時)"
    return "效果"


def sheet_spellbook(char: Character, gamedata: GameData) -> None:
    """法術書:已習法術依學派分組,逐道顯示魔耗 + 作用(資料驅動的效果摘要)。"""
    from tesrpg.systems import magic
    known = [s for s in char.spells if s in gamedata.spells]
    if _web is not None:
        bs: dict[str, list[str]] = {}
        for sid in known:
            bs.setdefault(gamedata.spells[sid]["school"], []).append(sid)
        schools = []
        for school in ("destruction", "restoration", "alteration", "conjuration", "illusion", "mysticism"):
            ids = bs.get(school)
            if not ids:
                continue
            schools.append({"key": school, "name": _SCHOOL_CN.get(school, school),
                            "spells": [{"name": gamedata.spells[sid]["name"],
                                        "cost": magic.effective_cost(char, gamedata, sid),
                                        "effect": spell_effect_summary(gamedata, sid)} for sid in ids]})
        _emit_view("spellbook", {"schools": schools})
        return
    if not known:
        console.print(_panel(Text("你還沒學會任何法術。", style=INK), title="法術書"))
        return
    by_school: dict[str, list[str]] = {}
    for sid in known:
        by_school.setdefault(gamedata.spells[sid]["school"], []).append(sid)
    body = Text()
    for school in ("destruction", "restoration", "alteration", "conjuration", "illusion", "mysticism"):
        ids = by_school.get(school)
        if not ids:
            continue
        body.append(f"{_SCHOOL_CN.get(school, school)}\n", style=f"bold {GOLD}")
        for sid in ids:
            sp = gamedata.spells[sid]
            body.append(f"  {sp['name']}", style=PARCH)
            body.append(f"（{magic.effective_cost(char, gamedata, sid)} 法力)", style=INK)
            body.append(f"  {spell_effect_summary(gamedata, sid)}\n", style=FAINT)
    console.print(_panel(body, title="法術書"))


# --- 事件訊息 -----------------------------------------------------------
def show_events(events: list[dict], gamedata: GameData, combat: bool = False) -> None:
    """combat=True(戰鬥回合內的技能升)→ skill_up 走 ephemeral(顯本回合、不灌永久故事日誌·R167 #6);
    ★可升級/✦里程碑待選 仍非 ephemeral(要玩家後續行動的通知,須持久)。非戰鬥呼叫預設 False → 逐位元組不變。"""
    for ev in events:
        eph = False
        if ev["type"] == "skill_up":
            m = f"[bold green]↑ {gamedata.skill_name(ev['skill'])} 提升到 {ev['level']}![/]"
            eph = combat     # R167:戰鬥中每擊技能升只進本回合(避免逐幀灌爆永久故事日誌);非戰鬥升級仍持久
        elif ev["type"] == "level_ready":
            m = "[bold yellow]★ 你感到脫胎換骨 —— 可以升級了!（選單選「升級」）[/]"
        elif ev["type"] == "mastery_choice_ready":
            if ev.get("single"):     # 退化節點(單一 perk 自動授予)→ 措辭為「習得」,不誤導去做不存在的二選一
                m = (f"[bold magenta]✦ 你的{gamedata.skill_name(ev['skill'])}已臻新境({ev['threshold']})"
                     f" —— 回城或升級時將習得里程碑「{ev.get('name', '')}」![/]")
            else:
                m = (f"[bold magenta]✦ 你的{gamedata.skill_name(ev['skill'])}已臻新境({ev['threshold']})"
                     f" —— 回到城鎮或升級時可擇一里程碑![/]")
        else:
            continue
        if _web is not None:
            _emit_log(m, eph)
        else:
            console.print("  " + m)


def message(text: str, style: str = "white", ephemeral: bool = False) -> None:
    """ephemeral=True(戰鬥逐回合流水帳:施法傷害/戰技/威能/援護等)→ 只顯本回合區、不入永久
    故事日誌(D1;與 combat_event 一致)。預設 False → 所有非戰鬥呼叫與終端路徑逐位元組不變。"""
    if _web is not None:
        _emit_log(f"[{style}]{text}[/]", ephemeral)
        return
    console.print(f"  [{style}]{text}[/]")


def event_panel(event: dict) -> None:
    if _web is not None:
        _emit_view("event", {"title": event["title"], "text": event["text"]})
        return
    console.print(_panel(Text(event["text"], style=PARCH),
                         title=f"✦ {event['title']}", style="magenta"))


def landmark_discovery(res: dict) -> None:
    """首次抵達某地的『發現』:意境文字 + 一次性獎勵(systems.landmarks.discover 回傳)。"""
    if _web is not None:
        _emit_view("discovery", {"name": res["name"], "text": res["text"],
                                 "rewards": res.get("reward_lines", [])})
        return
    body = Text()
    body.append(res["text"] + "\n", style=PARCH)
    for line in res.get("reward_lines", []):
        body.append(f"  {line}\n", style="green")
    console.print(_panel(body, title=f"✦ 發現:{res['name']}", style=GOLD))


def legacy_screen(s: dict) -> None:
    """一生傳奇總結畫面(英雄級結算)。"""
    if _web is not None:
        _emit_view("legacy", _legacy_view(s))
        return
    head = "⚰  傳 奇 落 幕" if s["ending"] == "death" else "🌅  功 成 身 退"
    title = Text(justify="center")
    title.append(f"{s['name']}\n", style=f"bold {GOLD}")
    title.append(f"{s['race']} · {s['sex']} · {s['birthsign']} · {s['class']}\n", style=PARCH)
    title.append(f"{s['playstyle']}", style="cyan")

    body = Table.grid(padding=(0, 3))
    body.add_column(justify="right", style=GOLD)
    body.add_column(style=PARCH)
    if s.get("origin"):
        body.add_row("出身", str(s["origin"]))
    if s.get("condition"):
        body.add_row("詛咒", str(s["condition"]))
    if s.get("lycanthropy"):
        body.add_row("獸血", str(s["lycanthropy"]))
    if s.get("comrade"):
        body.add_row("羈絆", str(s["comrade"]))
    if s.get("loyalty"):
        body.add_row("忠誠", str(s["loyalty"]))
    if s.get("dark_deeds"):
        body.add_row("血業", str(s["dark_deeds"]))
    if s.get("dominion"):
        body.add_row("功業", str(s["dominion"]))
    if s.get("homestead"):
        body.add_row("家業", str(s["homestead"]))
    if s.get("masteries"):
        body.add_row("精通", "、".join(s["masteries"]))
    body.add_row("等級", str(s["level"]))
    body.add_row("在世", f"{s['years']} 年 {s['days']} 天")
    body.add_row("足跡", f"踏遍 {s['places_visited']}/{s['total_locations']} 處地點")
    if s.get("total_landmarks"):
        body.add_row("奇景", f"尋得 {s.get('landmarks_found', 0)}/{s['total_landmarks']} 處具名地標")
    body.add_row("地城", f"肅清 {s['dungeons_cleared']} 座")
    body.add_row("任務", f"完成 {s['quests_completed']} 件")
    body.add_row("斬獲", f"擊殺 {s['total_kills']} 敵")
    if s["factions"]:
        body.add_row("公會", "、".join(f"{n}「{r}」" for n, r in s["factions"]))
    body.add_row("聲望", f"{s['fame']}" + (f"  惡名 {s['infamy']}" if s["infamy"] else ""))
    body.add_row("財富", f"{s['gold']} 金" + (f"  通緝 {s['bounty']}" if s["bounty"] else ""))
    if s.get("achievements"):
        body.add_row("成就", f"{len(s['achievements'])}/{s.get('achievements_total', len(s['achievements']))}  "
                            + "、".join(s["achievements"]))
    if s.get("seed") is not None:
        body.add_row("種子", str(s["seed"]))

    skills = "  ".join(f"{n} {lv}" for n, lv in s["top_skills"])

    score = Text(justify="center")
    score.append("✦ 傳 奇 分 數 ✦\n", style=GOLD_DIM)
    score.append(str(s["score"]), style=f"bold {GOLD}")
    score.append(f"\n「{s['title']}」", style="bold magenta")

    console.print(Align.center(_panel(
        Group(title, Rule(style=GOLD_DIM),
              Align.center(body), Text(),
              Text(f"最高技能:{skills}", style=INK, justify="center"),
              Rule(style=GOLD_DIM), score),
        title=head, box_=HERO, padding=(1, 4), width=58)))


def _hall_rows(entries: list) -> list:
    """名人堂 → panel rows(依傳奇分數排名);空 → 提示句。純顯示、零副作用。"""
    from tesrpg.systems import hall
    if not entries:
        return [_ln("名人堂尚無往昔英雄 —— 走完一生(隱退,或傳奇模式殞落)即會在此留名。", "muted")]
    rows = [_hd("名人堂 · 往昔英雄(依傳奇分數)")]
    for i, e in enumerate(entries, 1):
        tag = f"{hall.mode_cn(e.get('mode', 'adventure'))}·{hall.ending_cn(e.get('ending', 'death'))}"
        rows.append(_kv(f"#{i} {e.get('name', '?')}",
                        f"{e.get('title', '')}　{e.get('score', 0)} 分"))
        rows.append(_ln(f"    {e.get('race', '')}·{e.get('class', '')}·{e.get('playstyle', '')}"
                        f"｜Lv{e.get('level', 1)}·在世 {e.get('years', 0)} 年 {e.get('days', 0)} 天·{tag}"
                        + (f"·成就 {e.get('achievements', 0)}/{e['achievements_total']}"
                           if e.get("achievements_total") else ""), "faint"))
        if e.get("feats"):
            rows.append(_ln("    " + "　".join(str(f) for f in e["feats"][:4]), "muted"))
    return rows


def hall_screen(entries: list) -> None:
    """名人堂畫面(web:原生 panel view;終端:rich fallback)。唯讀、零副作用(比照 codex_panel)。"""
    rows = _hall_rows(entries)
    if _web is not None:
        _emit_panel("🏛 名人堂 · 往昔英雄", rows)
        return
    body = Text()                                  # 終端 fallback(R27;web-only 下不執行)
    for r in rows:
        if r["t"] == "head":
            body.append(r["s"] + "\n", style=f"bold {GOLD}")
        elif r["t"] == "kv":
            body.append(f"{r['k']}：", style=PARCH)
            body.append(f"{r['v']}\n", style=INK)
        else:
            body.append(r["s"] + "\n", style=INK)
    console.print(Panel(body, title="🏛 名人堂 · 往昔英雄", border_style=GOLD, box=box.ROUNDED))


# --- 戰鬥 ---------------------------------------------------------------
def _temper_suffix(char: Character, item_id: str) -> str:
    """已淬鍊裝備的「·淬+N」小標(武器行/角色卡穿戴行顯示;未淬鍊或舊存檔→空)。"""
    lvl = max(getattr(char, "weapon_temper", {}).get(item_id, 0),
              getattr(char, "armor_temper", {}).get(item_id, 0))
    return f" ·淬+{lvl}" if lvl else ""


def _armor_display(char: Character, gamedata: GameData) -> int:
    """UI 顯示用護甲值 = **戰鬥實際使用的護甲值**(單一出處 `combat._armor_rating`)。
    R200:原本只顯示「穿戴值 + 淬鍊」,戰鬥實際用的是 穿戴值×(0.5+護甲技能/100) + 被動護甲 + 淬鍊 + 護盾術 + 亡者護甲
    → 同名「護甲值」兩個口徑(技能 0 時戰鬥值約為顯示的一半、技能 100 時 1.5 倍)。分解見 `_armor_tip`。"""
    from tesrpg.systems import combat as _cb
    if _has_corrupt_equipment(char, gamedata):   # 毀損存檔防呆(equipped 含未知 id):戰鬥路徑本來就會在此崩,但角色卡不可崩 → 退回名目值
        from tesrpg.systems import inventory as _inv, smithing
        return _inv.worn_armor_rating(char, gamedata) + smithing.armor_temper_bonus(char, gamedata)
    return _cb._armor_rating(char, gamedata)


def _has_corrupt_equipment(char: Character, gamedata: GameData) -> bool:
    """equipped 是否含未知物品 id(毀損 / 舊版存檔)。明確檢查,不用 except KeyError 吞掉 armor_parts 內可能的真 bug。"""
    return any(gamedata.item_or_none(i) is None for i in char.equipped.values())


def _armor_tip(char: Character, gamedata: GameData, short: bool = False) -> str:
    """R200 護甲值分解(hover 提示 / 穿戴面板分解行):與 `_armor_display` 同一出處 `combat.armor_parts`,各項相加 = 顯示值。
    short=True → 不帶「戰鬥護甲 N:」前綴(穿戴面板已有「護甲值 N」那一列)。"""
    from tesrpg.systems import combat as _cb
    if _has_corrupt_equipment(char, gamedata):   # 毀損存檔防呆(見 _armor_display):不給分解
        return ""
    p = _cb.armor_parts(char, gamedata)
    if "beast" in p:
        body = "獸形脫去穿戴護甲,只剩野獸厚皮"
    else:
        head = (f"穿戴 {p['worn']} → 護甲技能折算 {p['base']}" if p["worn"] else "未穿甲")   # Bug 修正:未穿甲 = 0(技能只放大穿上去的護甲)
        extras = [f"{n} +{p[k]}" for k, n in (("passive", "被動護甲"), ("temper", "淬鍊"), ("shield", "護盾"),
                                              ("undead", "亡者護甲")) if p[k]]
        body = " · ".join([head] + extras)
    return body if short else f"戰鬥護甲 {_cb._armor_rating(char, gamedata)}:{body}"


def _carry_tip(char: Character, gamedata: GameData) -> str:
    """R200 負重上限分解(hover 提示):與顯示值同一出處 `inventory.max_weight_parts`。"""
    from tesrpg.systems import inventory as _inv
    p = _inv.max_weight_parts(char, gamedata)
    parts = [f"力量 {char.attr('strength')} → {p['base']}"]
    if p["feather"]:
        parts.append(f"羽落術 +{p['feather']}")
    if p["meal"]:
        parts.append(f"飽食 +{p['meal']}")
    if p["saddlebag"]:
        parts.append(f"鞍袋 +{p['saddlebag']}")
    tip = f"負重上限 {_inv.max_weight(char, gamedata)}:" + " · ".join(parts)
    ob = _overload_badge(char, gamedata)
    if ob:                                              # R232:超重時 hover 一併說目前負重與各管道懲罰(同一份 effects)
        tip += f"。目前負重 {_inv.total_weight(char, gamedata):g} → {ob['text']}:{ob['tip']}"
    return tip


def _overload_badge(char: Character, gamedata: GameData):
    """R232 超重徽記 {pct, stage, text, tip}(`encumbrance.badge` 單一出處);沒超重 → None。"""
    from tesrpg.systems import encumbrance
    return encumbrance.badge(char, gamedata)


def _barter_shown(char: Character, gamedata: GameData) -> dict:
    """R222 議價顯示用的數字:全部取自 `world.barter_breakdown`(與 buy_price / sell_price 同一條鏈)。
    買價倍率再套「買價至少比賣價高」的地板(world.buy_price 的反套利鐵則)——折扣疊到比賣價還低時,
    實際買價會被地板抬回賣價之上,顯示也跟著抬,不印出一個買不到的倍率。"""
    from tesrpg.systems import world as _w
    b = _w.barter_breakdown(char, gamedata)
    b["buy_shown"] = max(b["buy_goods"], b["sell_base"])        # R225 ④:買價地板看基準賣價(不含公會加成)
    b["gear_shown"] = max(b["buy_gear"], b["sell_base"])
    b["capped"] = b["raw"] >= b["cap"]
    return b


def barter_line(char: Character, gamedata: GameData) -> str:
    """R222 商店標題用的一句話:議價係數與實際買賣倍率(底價 × 多少)。"""
    b = _barter_shown(char, gamedata)
    return (f"議價 {b['d']:.2f}{' 已達上限' if b['capped'] else ''}:"
            f"買 ×{b['buy_shown']:.2f}、賣 ×{b['sell_all']:.2f}")


def _barter_display(char: Character, gamedata: GameData) -> str:
    """R222 角色卡「議價」列的值:一般貨的實際買賣倍率。來源分解見 `_barter_tip`。"""
    b = _barter_shown(char, gamedata)
    return f"買 ×{b['buy_shown']:.2f}　賣 ×{b['sell_all']:.2f}"


def _barter_tip(char: Character, gamedata: GameData) -> str:
    """R222 議價來源分解(hover 提示):各來源加了多少、多少被上限吃掉、公式,以及議價以外的修正。"""
    from tesrpg.systems import world as _w
    b = _barter_shown(char, gamedata)
    rows = [f"{r['label']} +{r['value']:.2f}" for r in b["rows"]]
    if b["wasted"] > 0.004:
        rows.append(f"超出上限的 {b['wasted']:.2f} 折抵服務價 −{_w.rebate_pct_text(b['service_rebate'])}"
                    f"(訓練、法術、房產、坐騎、雇傭兵、投資商店)")
    tip = (f"議價係數 {b['d']:.2f}(上限 {b['cap']:.2f}):" + " · ".join(rows)
           + f"。買價 = 底價 ×({_w.BUY_BASE_MULT} − 係數),賣價 = 底價 ×({_w.SELL_BASE_MULT} + 係數 × {_w.SELL_BARTER_MULT})")
    if abs(b["buy_goods"] - b["buy_mult"]) > 1e-9:
        tip += f";聲望、神恩、商誼使買價再 ×{b['buy_goods'] / b['buy_mult']:.2f}"
    if abs(b["buy_gear"] - b["buy_goods"]) > 1e-9:
        tip += f";武器護甲買 ×{b['gear_shown']:.2f}"
    if abs(b["sell_all"] - b["sell_mult"]) > 1e-9 or b["sell_nominal"] > b["sell_all"] + 1e-9:
        tip += f";公會使賣價再 ×{b['sell_all'] / b['sell_mult']:.2f}"
        if b["sell_nominal"] > b["sell_all"] + 1e-9:
            tip += f"(名目 ×{b['sell_nominal'] / b['sell_mult']:.2f},買價折扣疊太多時被夾在買價之下)"
    if b["buy_shown"] > b["buy_goods"] + 1e-9:
        tip += ";折扣已低於賣價,買價以賣價為底"
    return tip


def weapon_line(char: Character, gamedata: GameData) -> str:
    from tesrpg.systems import inventory, smithing
    gs = char.equipped.get("shield")
    if inventory.is_great_shield(gamedata, gs):    # 雙手重盾:以盾擊作戰(手持武器休眠)
        sd = gamedata.item(gs)
        from tesrpg import formulas as _f   # R138 可見性:重盾掩體特性(卸力隨格擋技能·元素=卸力×0.7·回氣)標在武器行
        _gp, _gpct = guard_stance_numbers(char, gamedata)   # R200:與實擲同一出處(含斯丹達爾之佑與總夾 0.60)
        return (f"{sd['name']}（盾擊 傷害 {sd.get('bash_damage', 0)} · "
                f"{gamedata.skill_name('block')} {char.skill('block')} · 卸力 {pct(sd.get('mitigation', 0))}% · "
                f"掩體姿態:物理-{_gp}%·元素-{_gpct}%·回氣+{_f.GREAT_SHIELD_BUNKER_FATIGUE}/回·雙手重盾)")
    if getattr(char, "beast_form", False):         # 獸形以獸爪作戰,手上的武器與淬鍊、附魔都用不到 → 顯示實際的傷害(與戰鬥同一出處)
        from tesrpg.systems import combat
        claws, skill, _ = combat._weapon_profile(char, gamedata)
        return f"獸爪（傷害 {claws:.0f} · {gamedata.skill_name('hand_to_hand')} {skill} · 獸形中不用武器)"
    wp = gamedata.item_or_none(char.weapon)
    if wp is None:                       # 毀損/未知武器 id → 顯示原 id,不崩潰(防毀損存檔)
        return f"{char.weapon}(未知武器)"
    poison = ""
    if char.weapon_poison:
        poison = f" [green]· 塗毒:{char.weapon_poison['name']}×{char.weapon_poison['charges']}[/]"
    arch = _ARCHETYPE_CN.get(wp.get("archetype"), "")
    arch_tag = f"·{arch}" if arch else ""
    if wp.get("two_handed"):
        arch_tag += "·雙手"          # 戰錘/戰斧/弓(R219 起):雙手握法(占雙手,無盾/副手/格擋)
    from tesrpg.systems import inventory, smithing
    if inventory.is_dual_wielding(char, gamedata):
        oh_bonus = int(round(inventory.dual_wield_bonus_damage(char, gamedata)))   # 副手 ×0.6 補刀 → 顯示有效加傷
        dual = f" [bold red]· 雙持 {gamedata.item(char.offhand)['name']}(每擊 +{oh_bonus} 傷)[/]"
    else:
        dual = ""
    if char.weapon == "fists":       # R248:拳頭隨技能變硬 → 顯示實際的基礎傷害(與戰鬥同一出處)
        from tesrpg.systems import combat
        return (f"{wp['name']}（傷害 {combat.fist_damage(char, gamedata):.0f} · {gamedata.skill_name('hand_to_hand')} "
                f"{char.skill('hand_to_hand')})" + poison)
    dmg = wp.get("damage", 0) + smithing.weapon_temper_bonus(char, gamedata)     # 含永久淬鍊加傷(+鋒銳倍率)→ 淬鍊效果可見
    dmg_tag = f"傷害 {dmg} · "
    return (f"{wp['name']}（{dmg_tag}{gamedata.skill_name(wp['skill'])} {char.skill(wp['skill'])}"
            f"{arch_tag})" + _temper_suffix(char, char.weapon)
            + _ench_suffix(gamedata, char.weapon) + _charge_suffix(char, gamedata, char.weapon)
            + poison + dual)


def combat_intro(creature, player: Character, gamedata: GameData) -> None:
    if _web is not None:
        _emit_view("encounter", {"name": creature.name,
                                 "flavor": creature.flavor or f"你遇上了{creature.name}!"})
        return
    console.print(_panel(
        Text(creature.flavor or f"你遇上了{creature.name}!", style=PARCH),
        title=f"⚔ 遭遇:{creature.name}", style="red", box_=box.HEAVY))


def combat_status(player: Character, creature, gamedata: GameData) -> None:
    if _web is not None:
        _emit_view("combat", _combat_view(player, [], [creature], show_echo=mastery.exploit_reader(player, gamedata)))
        return
    grid = Table.grid(padding=(0, 2))
    grid.add_row(Text(player.name, style="bold"), _bar(player.health, player.max_health, "red"),
                 Text("體力", style="green"), _bar(player.fatigue, player.max_fatigue, "green", 10))
    grid.add_row(Text(creature.name, style="bold red"),
                 _bar(creature.health, creature.max_health, "red"), Text(""), Text(""))
    console.print(grid)


# R125 戰鬥狀態標籤中文化:補齊近期內容的招牌狀態(slow/benumb/conduct/erosion/失衡/烙印/聖化/戰旗…),
# 免生英文+回合數洩到卡片上。減益(紅)在前、增益(綠)在後。
_STATUS_TAG = {
    # 減益(紅)
    "dot": "蝕", "fear": "懼", "paralyze": "痺", "weaken": "弱", "soul_trap": "魂",
    "stagger": "踉", "slow": "緩", "benumb": "凍麻", "conduct": "導電", "erosion": "蝕抗",
    "calm": "安撫", "frenzied": "狂亂", "offbalance": "失衡", "deathmark": "烙印",
    "sear": "灼傷",               # R250 達貢:受到的治療法術減半
    # 增益(綠)
    "shield": "盾", "regen": "生", "ward": "結界", "consecration": "聖化", "empower": "鼓舞",
    "berserk_buff": "狂暴", "bound_weapon": "束縛", "weapon_imbue": "灌注", "resonance": "共鳴",
    "cascade": "連鎖", "battle_standard": "戰旗", "rally_banner": "號令", "shield_wall": "盾牆",
    "ride_evasion": "疾避", "taunt": "嘲諷",   # R125 審查補:坐騎閃避(玩家)/召喚物嘲諷(拉仇恨)
    "guard_stance": "格擋姿態",   # R137:攻擊變緩·舉盾卸力減傷(常駐)
    "afterimage": "殘影",         # R186 幻影步:輕甲 100 殘影層(尾綴顯層數 ×N,見 _tag_num)
    "momentum": "氣勢",           # R187 解法二:殘影擊燃料(尾綴顯點數 ×N,見 _tag_num)
    "lurk": "潛伏",               # R242 踏影·潛伏:隱遁成功後的持續狀態(常駐哨兵 → 不顯回合數)
    "windup": "蓄力",             # R245 蓄力重擊:已舉起武器,下一次攻擊就是重擊(常駐哨兵 → 不顯回合數)
}
_BUFF_KINDS = {"shield", "regen", "ward", "consecration", "empower", "berserk_buff",   # 增益(綠)
               "bound_weapon", "weapon_imbue", "resonance", "cascade",
               "battle_standard", "rally_banner", "shield_wall", "ride_evasion", "taunt", "guard_stance",
               "afterimage", "momentum", "lurk", "windup"}
# 純內部記帳/冷卻標記 —— 不顯示於戰鬥卡片(避免 deathmark_cd/support_cd/atk_cooldown 等洩漏)
_HIDDEN_TAG_KINDS = {"support_cd", "deathmark_cd", "atk_cooldown", "triage_ready", "prep_used", "second_breath_spent",   # R194 一氣呵成本場已用記帳
                     "quick_seal_spent",   # R203c 瞬發契印本場已用記帳(狀態由 _player_state_tags 的「瞬發契印 可用/已用」呈現)
                     "quick_ward_spent"}   # R215 瞬發護體本場已用記帳(同上,「瞬發護體 可用/已用」)
_STANCE_MAINTAINED = 99   # 常駐光環維持中的 turns 哨兵 → 不顯示回合數


def _tag_name(e: dict) -> str:
    """狀態標籤的名稱;震傷(R247 蓄力重擊)也是持續傷害,但和元素侵蝕分開顯示。"""
    return "震傷" if e["kind"] == "dot" and e.get("element") == "trauma" else _STATUS_TAG.get(e["kind"], e["kind"])


def _tag_num(e: dict) -> str:
    """狀態標籤尾綴:殘影(R186)顯層數 ×N;常駐光環(turns≥哨兵)不顯回合數;其餘顯剩餘回合數。"""
    if e["kind"] in ("afterimage", "momentum"):
        return f"×{e.get('stacks', 0)}"
    return "" if e["turns"] >= _STANCE_MAINTAINED else str(e["turns"])


def _status_tags(entity, echo: bool = False) -> str:
    tags = []
    seen: set = set()
    for e in entity.active_effects:
        if e.get("turns", 0) <= 0 or e["kind"] in _HIDDEN_TAG_KINDS:
            continue
        if e["kind"] == "echo":               # R190 餘韻:僅敵方(echo=True)顯示
            label = _echo_label(entity, e, seen) if echo else None
            if label:
                tags.append(label)
            continue
        tags.append(f"{_tag_name(e)}{_tag_num(e)}")
    return " ".join(tags)


def combat_status_group(player: Character, allies: list, enemies: list, gamedata: GameData) -> None:
    """團隊/多敵戰鬥狀態:我方(玩家+同伴)在上,敵方在下(編號供指定目標)。"""
    if _web is not None:
        _emit_view("combat", _combat_view(player, allies, enemies, show_echo=mastery.exploit_reader(player, gamedata)))
        return
    side = Table.grid(padding=(0, 2))
    side.add_row(Text(player.name, style="bold"), _bar(player.health, player.max_health, "red"),
                 Text("體力", style="green"), _bar(player.fatigue, player.max_fatigue, "green", 10),
                 Text(_status_tags(player), style="cyan"))
    for a in allies:
        if a.health > 0:
            side.add_row(Text("└ " + a.name, style="cyan"), _bar(a.health, a.max_health, "cyan"),
                         Text(""), Text(""), Text(_status_tags(a), style="cyan"))
    console.print(side)
    console.print(Rule("[bold red]⚔ VS ⚔[/]", style="red", characters="─"))
    foes = Table.grid(padding=(0, 2))
    n = 0
    for e in enemies:
        if e.health > 0:
            n += 1
            foes.add_row(Text(f"{n}. {e.name}", style="bold red"),
                         _bar(e.health, e.max_health, "red"),
                         Text(_status_tags(e, echo=mastery.exploit_reader(player, gamedata)), style="magenta"))
        else:
            foes.add_row(Text(f"   {e.name}(已倒下)", style="grey42"), Text(""), Text(""))
    console.print(foes)


LOC_TYPE_NAME = {"city": "大城", "town": "城鎮", "dungeon": "地城", "wilderness": "荒野"}


def location_panel(char: Character, gamedata: GameData, brief: bool = False) -> None:
    if _web is not None:
        _emit_view("location", _location_view(char, gamedata, brief))
        return
    loc = gamedata.location(char.location_id)
    body = Text()
    body.append(loc["desc"] + "\n", style=PARCH)
    from tesrpg.systems import landmarks    # 局部匯入避免循環
    lm = gamedata.landmark_at(char.location_id)   # 已發現的具名地標 → 標記(未發現則此地看來尋常)
    if lm and landmarks.is_discovered(char, char.location_id):
        body.append("❖ 已發現  ", style=GOLD)
        body.append(lm["name"] + "\n", style=PARCH)
        if lm.get("revisit"):
            body.append(lm["revisit"] + "\n", style=FAINT)
    ruler = gamedata.ruler_at(char.location_id)
    if ruler:
        body.append("👑 統治者  ", style=GOLD)
        body.append(f"{ruler['title']}·{ruler['name']}", style=PARCH)
        body.append("（大空位·自治)\n", style=FAINT)
        from tesrpg.systems import politics    # 局部匯入避免循環;旗號=大義·正史陣營
        fac = politics.stance_label(politics.faction_of(char, gamedata, char.location_id))
        bloc = ruler.get("bloc_label")
        body.append("🏴 旗號  ", style=GOLD)
        body.append(f"{fac}·{bloc}\n" if bloc else f"{fac}\n", style=PARCH)
    exits = loc.get("links", {})
    if exits:
        body.append("出口  ", style=GOLD)
        body.append("　".join(
            f"{gamedata.location(d)['name']}（{h}時）" for d, h in exits.items()), style=INK)
    danger = loc.get("danger", 0)
    dtag = "" if danger == 0 else f"  [red]⚠危險度 {danger}[/]"
    console.print(_panel(
        body,
        title=f"📍 {loc['name']} · {loc['province']}"
              f"（{LOC_TYPE_NAME.get(loc['type'], loc['type'])}）{dtag}"))


def item_label(gamedata: GameData, char: Character, item_id: str, qty: int = 1, tags: bool = True) -> str:
    """物品一行標籤。tags=False 不標手持 / 穿戴 / 贓物(R228:商會訂貨清單是「還沒擁有的貨」,
    標上身上同款的贓物記號會讓人誤以為訂來的也是贓物);預設 True = 逐字同舊。"""
    d = gamedata.item(item_id)
    tag = ""
    if tags:
        if char.weapon == item_id:
            tag = " [yellow](手持)[/]"
        elif item_id in char.equipped.values():
            tag = " [green](穿戴)[/]"
        from tesrpg.systems import inventory as _inv
        hot = _inv.stolen_on_person(char, item_id)        # R223:身上算作贓物的件數(一般商店不收、被捕會沒收)
        if hot:
            tag += " [red](贓物)[/]" if hot >= qty else f" [red](其中贓物 ×{hot})[/]"
    extra = ""
    if d["kind"] == "weapon":
        arch = _ARCHETYPE_CN.get(d.get("archetype"), "")
        extra = f" 傷害{d['damage']}/{gamedata.skill_name(d['skill'])}" + (f"/{arch}" if arch else "")
    elif d["kind"] == "armor":
        extra = f" 護甲{d['armor_rating']}/{d['slot']}"
    elif d["kind"] == "jewelry":
        extra = " 飾品"
    ed = _enchant_desc(gamedata, item_id)        # 內建附魔/神器效果(取代籠統「已附魔」,神器效果可見)
    if ed:
        extra += f"·{ed}"
    qtystr = f" ×{qty}" if qty > 1 else ""
    return f"{d['name']}{qtystr}（{d['weight']:g}斤{extra}){tag}"


def inventory_panel(char: Character, gamedata: GameData) -> None:
    if _web is not None:
        _emit_view("inventory", _inventory_view(char, gamedata))
        return
    from tesrpg.systems import inventory as inv
    if not char.inventory:
        console.print(_panel(f"[{INK}]背包空空如也。[/]", title="🎒 背包"))
        return
    tbl = Table(box=None, pad_edge=False)
    tbl.add_column("物品", style=PARCH)
    order = {"weapon": 0, "armor": 1, "potion": 2, "misc": 3}
    stacks = sorted(char.inventory, key=lambda s: order.get(gamedata.item(s["id"])["kind"], 9))
    for s in stacks:
        tbl.add_row(item_label(gamedata, char, s["id"], s["qty"]))
    w = inv.total_weight(char, gamedata)
    mx = inv.max_weight(char, gamedata)
    over = " [red]超重![/]" if inv.is_overencumbered(char, gamedata) else ""     # R232 起玩家文字統一一種寫法;2026-12-03 定名「超重」(R232 原用「超載」,與毀滅 100 里程碑「過載」太像)
    foot = Text()
    foot.append(f"負重 {w:g}/{mx}", style=GOLD if w <= mx else "red")
    foot.append(over, style="")
    foot.append(f"   金幣 {char.gold}", style=GOLD)
    console.print(_panel(Group(tbl, Rule(style=GOLD_DIM), foot), title="🎒 背包"))


_TIER_CN = {"common": "凡品", "uncommon": "精良", "rare": "稀有", "legendary": "傳奇"}


def _armor_after_equip(char: Character, gamedata: GameData, slot: str, item_id: str) -> int:
    """R202 換上 `item_id` 於 `slot` 之後的**戰鬥護甲**:單一出處 `_armor_display`(→ `combat._armor_rating`,與角色卡同一個數);
    淺拷角色只換 equipped(與 `inventory.equip_armor` 對 equipped 的寫入同形),不改本體。"""
    import copy
    from tesrpg.systems import stats
    ghost = copy.copy(char)
    ghost.equipped = {**char.equipped, slot: item_id}
    if not _has_corrupt_equipment(ghost, gamedata):
        # 真流程穿完會 recompute(鐵律):強化重 / 輕甲的附魔、帶技能加成的套裝,其 equip_skill_bonus 也要跟著換
        # (R202 審查 F1:只換 equipped 會讓「強化重甲 +30」的換上 / 卸下顯示持平)。recompute_equipment 只重指派 ghost 自己的
        # equip_* 屬性(新 dict),不動本體。
        stats.recompute_equipment(ghost, gamedata)
    return _armor_display(ghost, gamedata)


def _weapon_damage_display(char: Character, gamedata: GameData, weapon_id: str) -> int:
    """武器「含淬鍊」傷害 = 物品傷害 + 該武器在手時的淬鍊加傷(`smithing.weapon_temper_bonus`,與戰鬥讀取鉤同一個)。"""
    import copy
    from tesrpg.systems import smithing
    if weapon_id == "fists":
        return _held_damage(char, gamedata)
    ghost = copy.copy(char)
    ghost.weapon = weapon_id
    return gamedata.item(weapon_id)["damage"] + smithing.weapon_temper_bonus(ghost, gamedata)


def _held_damage(char: Character, gamedata: GameData) -> int:
    """現在手上的傷害:武器的名目值;空手 = 拳頭實際的傷害(隨技能成長、虎人利爪〔R248〕,與角色卡、戰鬥同一出處)。"""
    if char.weapon != "fists":
        return gamedata.item(char.weapon)["damage"]
    from tesrpg.systems import combat
    return int(f"{combat.fist_damage(char, gamedata):.0f}")


def item_compare_panel(char: Character, gamedata: GameData, item_id: str) -> None:
    """換裝對比:選了可換裝的武器/護甲時,先呈現「此物 vs 當前同位裝備」的傷害/護甲增減
    (供 main._item_actions 在動作選單前呼叫;純呈現,不改狀態)。
    R202:護甲另列「戰鬥護甲 A → B」(換上後角色卡 / 戰鬥實際用的值,含護甲技能折算 / 被動 / 淬鍊…);
    武器若有淬鍊差異另列「含淬鍊傷害」。「護甲 / 傷害」列仍是物品自身的名目值。"""
    d = gamedata.item(item_id)

    def _delta(new: int, old: int) -> str:
        n = new - old
        return "(持平)" if n == 0 else (f"(+{n})" if n > 0 else f"({n})")

    rows = [{"t": "head", "s": f"{d['name']} · {_TIER_CN.get(_item_tier(d), '')}"}]
    if d["kind"] == "weapon":
        held = _held_damage(char, gamedata)
        rows.append({"t": "kv", "k": "傷害", "v": f"{d['damage']}　·　手持 {held} {_delta(d['damage'], held)}"})
        from tesrpg.systems import inventory as _inv
        block = _inv.weapon_equip_block(char, gamedata, item_id)    # 與 equip_weapon 同一個阻擋判定
        cur_eff, new_eff = _weapon_damage_display(char, gamedata, char.weapon), _weapon_damage_display(char, gamedata, item_id)
        if block:
            rows.append({"t": "kv", "k": "含淬鍊傷害", "v": f"目前無法裝備({block})"})
        elif cur_eff != held or new_eff != d["damage"]:   # 有淬鍊差異才列(否則與上列重複)
            rows.append({"t": "kv", "k": "含淬鍊傷害", "v": f"手持 {cur_eff} → 換上 {new_eff} {_delta(new_eff, cur_eff)}"})
        if not block:   # R219 握法「最後裝的贏」:換上這把會一併收起什麼(與 equip_weapon 同一個單一出處 → 預覽 = 實擲)
            _gone = _inv.grip_displaced(char, gamedata, item_id, "weapon")
            if _gone:
                rows.append({"t": "kv", "k": "同時收起", "v": "、".join(gamedata.item_name(i) for _s, i in _gone)})
        rows.append({"t": "kv", "k": "技能", "v": gamedata.skill_name(d["skill"])})
        arch = _ARCHETYPE_CN.get(d.get("archetype"))
        if arch:
            rows.append({"t": "kv", "k": "流派", "v": arch})
    elif d["kind"] == "armor":
        slot = d.get("slot", "")
        cur_id = char.equipped.get(slot)
        cur_r = gamedata.item(cur_id)["armor_rating"] if cur_id else 0
        cur_n = gamedata.item(cur_id)["name"] if cur_id else "未穿戴"
        rows.append({"t": "kv", "k": "護甲", "v": f"{d['armor_rating']}　·　該位現 {cur_r} {_delta(d['armor_rating'], cur_r)}"})
        from tesrpg.systems import inventory as _inv
        block = _inv.armor_equip_block(char, gamedata, item_id)     # 與 equip_armor 同一個阻擋判定:穿不上就不宣稱數字
        if block:
            rows.append({"t": "kv", "k": "戰鬥護甲", "v": f"目前無法穿戴({block})"})
        else:
            before, after = _armor_display(char, gamedata), _armor_after_equip(char, gamedata, slot, item_id)
            rows.append({"t": "kv", "k": "戰鬥護甲", "v": f"{before} → {after} {_delta(after, before)}"})
            if slot == "shield":   # R219:換盾會收起副手 / (雙手重盾)手持武器 —— 同一個單一出處
                _gone = _inv.grip_displaced(char, gamedata, item_id, "shield")
                if _gone:
                    rows.append({"t": "kv", "k": "同時收起", "v": "、".join(gamedata.item_name(i) for _s, i in _gone)})
        rows.append({"t": "kv", "k": "現穿", "v": cur_n})
    if d.get("value"):
        rows.append({"t": "kv", "k": "價值", "v": f"{d['value']} 金"})
    if _web is not None:
        _emit_panel("換裝對比", rows)
    else:
        lines = [f"{r['k']}: {r['v']}" for r in rows if r.get("t") == "kv"]
        console.print(_panel("\n".join(lines), title=f"換裝對比 — {d['name']}"))


def _emit_or_print(markup: str, ephemeral: bool = False) -> None:
    if _web is not None:
        _emit_log(markup, ephemeral)
    else:
        console.print("  " + markup)


def loot_report(result: dict, gamedata: GameData) -> None:
    lines = []
    if result.get("gold"):
        lines.append(f"[yellow]獲得 {result['gold']} 枚金幣。[/]")
    for item_id, qty in result.get("items", []):
        q = f" ×{qty}" if qty > 1 else ""
        lines.append(f"[green]拾得 {gamedata.item_name(item_id)}{q}。[/]")
    if not lines:
        lines.append("[grey62]沒有任何收穫。[/]")
    for m in lines:
        _emit_or_print(m)


def guild_panel(char: Character, gamedata: GameData, faction_id: str) -> None:
    if _web is not None:
        _emit_view("guild", _guild_view(char, gamedata, faction_id))
        return
    from tesrpg.systems import factions
    f = gamedata.factions[faction_id]
    gate = factions.gate_level(char, gamedata, faction_id)
    body = Text()
    body.append(f["blurb"] + "\n\n", style=PARCH)

    if factions.is_member(char, faction_id):
        body.append("你的階級  ", style=GOLD)
        body.append(factions.rank_name(char, gamedata, faction_id) + "\n", style=f"bold {PARCH}")
        perk = factions.perk_desc(char, gamedata, faction_id)
        if perk:
            body.append("會員福利  ", style=GOLD)
            body.append(perk + "\n", style="green")
        reason = factions.advance_block_reason(char, gamedata, faction_id)
        body.append("晉升      ", style=GOLD)
        body.append((reason or "已可接取下一階晉升任務") + "\n",
                    style=INK if reason else "cyan")
    else:
        body.append("入會條件  ", style=GOLD)
        body.append(f"{factions.gate_skill_names(gamedata, faction_id)} 任一達 "
                    f"{f.get('join_skill', 0)}(你目前 {gate})\n", style=INK)
        if f.get("rivals"):
            rn = "、".join(gamedata.factions[r]["name"] for r in f["rivals"])
            body.append("敵對公會  ", style=GOLD)
            body.append(rn + "\n", style=INK)
        reason = factions.join_block_reason(char, gamedata, faction_id)
        body.append(reason or "你已符合入會資格,可申請加入。",
                    style="yellow" if reason else "cyan")
    console.print(_panel(body, title=f"🏛 {f['name']}"))


def quest_log(char: Character, gamedata: GameData) -> None:
    if _web is not None:
        _emit_view("quests", _quests_view(char, gamedata))
        return
    from rich.console import Group
    if not char.quests:
        console.print(_panel(f"[{INK}]目前沒有進行中的任務。[/]", title="📜 任務日誌"))
    else:
        v = _quests_view(char, gamedata)
        parts = []
        for g in v["groups"]:
            t = Text()
            t.append(g["title"] + "\n", style=f"bold {GOLD}")
            for q in g["quests"]:
                head = f"〔{q['faction']}〕{q['name']}" if q.get("faction") else q["name"]
                t.append(f"  {head}  ", style=f"bold {PARCH}")
                t.append(f"({q['stage'][0]}/{q['stage'][1]})\n", style=INK)
                for s in q["stages"]:
                    mark, st = (("✔", FAINT) if s["state"] == "done"
                                else ("▶", "cyan") if s["state"] == "cur" else ("·", INK))
                    t.append(f"      {mark} {s['text']}\n", style=st)
            parts.append(t)
        console.print(_panel(Group(*parts), title="📜 任務日誌"))
    if char.completed_quests:
        console.print(f"  [{FAINT}]已完成 {len(char.completed_quests)} 項任務。[/]")


def npc_panel(npc: dict, disposition: int, greeting: str | None = None) -> None:
    line = greeting or npc["greeting"]      # 條件式對話:依 attitude 的動態問候(預設用 NPC 既有 greeting)
    if _web is not None:
        _emit_view("npc", {"name": npc["name"], "greeting": line,
                           "rumor": npc.get("rumor"), "disposition": disposition,
                           "hearts": disposition // 10})
        return
    body = Text()
    body.append(line + "\n", style="italic " + PARCH)
    if npc.get("rumor"):       # 在地傳聞:指向同省的地城/野外/奇景(細化省分)
        body.append("傳聞:" + npc["rumor"] + "\n", style="grey62")
    body.append("\n")
    filled = disposition // 10
    body.append("好感 ", style=INK)
    body.append("♥" * filled, style="red")
    body.append("·" * (10 - filled), style="grey37")
    body.append(f" {disposition}/100", style=INK)
    console.print(_panel(body, title=f"💬 {npc['name']}", style="green"))


def court_panel(ruler: dict, gamedata: GameData, reception: str,
                standing: int | None = None, thane: bool = False,
                politics: dict | None = None, territory: dict | None = None) -> None:
    """謁見領主:接待語氣 + 考據背景 + 種族/駐軍/時局/政治立場,並顯示功勳/武士身分(領主區)。
    territory 給定時(你親手攻下的城)額外顯示「你的領地」:居民稅/駐軍維護/民心/淨收。"""
    if _web is not None:
        _emit_view("court", _court_view(ruler, gamedata, reception, standing, thane, politics, territory))
        return
    race = gamedata.races.get(ruler["race"], {}).get("name", ruler["race"])
    body = Text()
    body.append(reception + "\n\n", style="italic " + PARCH)
    body.append(ruler["blurb"] + "\n\n", style=PARCH)
    body.append("種族  ", style=GOLD)
    body.append(f"{race}\n", style=INK)
    body.append("駐軍  ", style=GOLD)
    body.append(f"{(politics or {}).get('garrison', ruler['garrison'])} 兵\n", style=INK)
    if ruler.get("bloc_label"):
        body.append("旗號  ", style=GOLD)
        body.append(f"{ruler['bloc_label']}\n", style=INK)
    if politics:
        body.append("立場  ", style=GOLD)
        body.append(f"{politics['stance']} · 與你 {politics['relation']}\n", style=INK)
    body.append("時局  ", style=GOLD)
    body.append("大空位 · 各城自治(紅寶石王座空懸)", style=FAINT)
    if thane:
        body.append("\n✦ ", style=GOLD)
        body.append("你是本城武士,享領地禮遇", style="bold " + GOLD)
    elif standing is not None:
        body.append("\n城邦功勳  ", style=GOLD)
        body.append(f"{standing}", style=INK)
    if territory:
        body.append("\n\n【你的領地】\n", style="bold " + GOLD)
        body.append("居民  ", style=GOLD)
        body.append(f"{territory['population']} 口 → 週稅 {territory['tax']} 金\n", style=INK)
        body.append("駐軍  ", style=GOLD)
        body.append(f"{territory['garrison']}/{territory['base']}(維護 {territory['maint']} 金/週)\n", style=INK)
        if territory["unrest"]:
            body.append("民心  ", style=GOLD)
            body.append("浮動 —— 稅收中斷,速加強駐軍回防!", style="bold red")
        else:
            body.append("淨收  ", style=GOLD)
            body.append(f"{territory['net']:+d} 金/週", style="green" if territory["net"] >= 0 else "red")
    console.print(_panel(body, title=f"👑 {ruler['title']}·{ruler['name']}", style=GOLD))


def territory_panel(rows: list[dict], gamedata: GameData, gold: int) -> None:
    """領地總覽:一覽所有親手攻下的城(階段四)。rows = politics.territory_overview 結果清單。"""
    if _web is not None:
        _emit_view("territory", _territory_view(rows, gamedata, gold))
        return
    tbl = Table(box=box.SIMPLE_HEAD, pad_edge=False, padding=(0, 1),
                border_style=GOLD_DIM, expand=True)
    for h in ("城邦", "居民", "週稅", "駐軍", "維護", "淨收", "民心", "下次徵稅"):
        tbl.add_column(h, header_style=f"bold {GOLD}", style=PARCH)
    for r in rows:
        name = gamedata.location(r["loc"])["name"]
        cd = r["countdown"]
        cd_s = "—" if cd is None else f"{cd // 24}天{cd % 24}時"
        if r["unrest"]:
            heart, net_s = "[red]浮動[/]", "[red]稅斷[/]"
            gar = f"[red]{r['garrison']}/{r['base']}[/]"
        else:
            heart = "[green]安定[/]"
            net_s = f"[{'green' if r['net'] >= 0 else 'red'}]{r['net']:+d}[/]"
            gar = f"{r['garrison']}/{r['base']}"
        tbl.add_row(name, str(r["population"]), str(r["tax"]), gar,
                    str(r["maint"]), net_s, heart, cd_s)
    console.print(_panel(Group(tbl, Rule(style=GOLD_DIM),
                               Text(f"金庫 {gold} 金", style=GOLD)),
                         title="🏰 領地總覽", style=GOLD))


_DUNGEON_ICON = {"stairs": "↓", "boss": "✦", "entrance": "◊"}   # 結構格:已探即恆顯
_DUNGEON_CONTENT_ICON = {"monster": "!", "container": "$", "trap": "^", "feature": "✧"}  # 內容格:已探「未結算」才顯(偵查揭示用;R146 特色格 ✧)
_DUNGEON_LEGEND = "@你  ✦首領  ↓樓梯  ◊入口  !敵  $寶  ^阱  ✧祕  ·已探  ?未探"


def dungeon_grid(grid: dict, z: int, cx: int, cy: int, explored: list, resolved: list | None = None) -> None:
    """格子地城小地圖 + 當前層;迷霧:未探 ?,已探顯示型別圖示。雙端渲染。
    resolved(可選):已結算(清空)的內容格顯示 ·,未結算的顯示內容圖示(怪/寶/陷阱)→ 偵查揭示有資訊量。"""
    from tesrpg.systems import dungeoncrawl
    n, m = grid["n"], grid["m"]
    adj = {(nx, ny): "go:" + k for k, _l, nx, ny in dungeoncrawl.neighbors(grid, cx, cy)}
    rows = []
    for yy in range(n):
        row = []
        for xx in range(n):
            t = grid["layers"][z][yy][xx]["type"]
            ex = bool(explored[z][yy][xx])
            cur = (xx == cx and yy == cy)
            done = bool(resolved[z][yy][xx]) if resolved is not None else False
            if cur:
                icon = "@"
            elif not ex:
                icon = "?"
            elif t in _DUNGEON_ICON:                       # 樓梯/首領/入口:結構格,恆顯
                icon = _DUNGEON_ICON[t]
            elif t in _DUNGEON_CONTENT_ICON and not done:  # 怪/寶/陷阱:未結算(偵查揭示或未踏入)→ 顯內容
                icon = _DUNGEON_CONTENT_ICON[t]
            else:
                icon = "·"                                 # 已結算/空格 → 純已探
            row.append({"icon": icon, "explored": ex, "current": cur,
                        "type": t, "move": adj.get((xx, yy))})
        rows.append(row)
    if _web is not None:
        _emit_view("dungeon_grid", {"name": grid["name"], "n": n, "layer": z + 1, "layers": m,
                                    "pos": [cx, cy], "rows": rows, "legend": _DUNGEON_LEGEND})
        return
    body = Text("\n".join("   " + "  ".join(c["icon"] for c in row) for row in rows), style=PARCH)
    console.print(_panel(body, title=f"🗺 {grid['name']} · 第 {z + 1}/{m} 層 · 座標 ({cx},{cy})",
                         style="magenta"))
    console.print(Text("   " + _DUNGEON_LEGEND, style="grey50"))


_ELEM_CN = {"fire": "火焰", "frost": "冰霜", "shock": "雷電", "poison": "毒素", "magic": "魔法", "bleed": "撕裂"}
_STAT_CN = {"health": "生命", "magicka": "法力", "fatigue": "體力"}
# 怪物控場命中(R43):status_applied 為 kind(非元素)→ 對應敘事
_CC_CN = {"stagger": "陣腳大亂(下一擊更難命中)", "slow": "步伐遲滯(命中下降、更難脫身)",
          "weaken": "體力被削(攻勢轉弱)", "fear": "心生恐懼(失去一次行動)",
          "paralyze": "僵立當場(麻痺,失去一次行動)"}   # R181:措辭對玩家(敵人階段上身→損失下一次行動)與召喚物打敵人(同回合敵階段即失能)皆成立
_ARCHETYPE_CN = {"dagger": "匕首", "sword": "劍", "blunt": "鈍器", "bow": "弓",
                 "staff": "法杖", "hand_to_hand": "徒手",
                 "mace": "釘錘", "axe": "短斧", "war_axe": "短斧"}


def combat_event(ev: dict, gamedata: GameData) -> None:
    lines = []
    mv = f"使出【{ev['attack_name']}】" if ev.get("attack_name") else ""   # 怪物選定招名(玩家=空)
    if ev.get("absorbed"):
        lines.append(f"[bold cyan]{ev['defender']} 吸收了來襲的魔法,化為法力![/]")
    elif ev["hit"]:
        blk = "(被格擋)" if ev["blocked"] else ""
        if ev.get("sneak"):
            lines.append(f"[bold magenta]🗡 偷襲![/] [white]{ev['attacker']}[/] 自暗處突襲 "
                         f"[white]{ev['defender']}[/],致命一擊造成 "
                         f"[bold red]{ev['damage']}[/] 傷害(×{ev['sneak']:.1f}){blk}")
        else:
            lines.append(f"[white]{ev['attacker']}[/] {mv}命中 [white]{ev['defender']}[/]"
                         f",造成 [bold red]{ev['damage']}[/] 傷害{blk}")
    else:
        sneak_miss = "[magenta](偷襲落空!)[/] " if ev.get("sneak") else ""
        lines.append(f"{sneak_miss}[grey62]{ev['attacker']} {mv}的攻擊被 {ev['defender']} 閃過了。[/]")
    if ev.get("trauma"):          # R247 蓄力重擊:其餘傷害化成震傷,之後分回合發作
        lines.append(f"[yellow]力道透入 {ev['defender']} 體內 —— 震傷將在接下來幾回合再造成約 {ev['trauma']} 點傷害。[/]")
    if ev.get("seared"):          # R250 達貢灼傷(只在新掛上時說,免得每一擊重報)
        lines.append("[red]🔥 烈焰燒進了傷口 —— 接下來兩次行動,你受到的治療法術減半(再被打中會延續)。[/]")
    if ev.get("mended"):          # R249 生生不息:生機在身,傷口當場癒合
        lines.append(f"[green]傷口當場癒合 —— {ev['defender']} 回復了 {ev['mended']} 點生命。[/]")
    if ev.get("iron_absorbed"):   # R193 鐵布衫:物理傷害由體力代扣
        lines.append(f"[cyan]鐵布衫化去 {ev['iron_absorbed']} 點傷害(體力 −{ev['iron_absorbed']})[/]")
    if ev.get("status_applied"):
        sa = ev["status_applied"]
        if sa in _CC_CN:   # 控場 kind(R43):stagger/slow/weaken/fear/paralyze
            lines.append(f"[magenta]{ev['defender']} {_CC_CN[sa]}![/]")
        else:              # 元素 dot:status_applied 為元素名
            lines.append(f"[magenta]{ev['defender']} 中了{_ELEM_CN.get(sa, '異常')}![/]")
    if ev.get("poison_applied"):
        lines.append(f"[green]武器上的{ev['poison_applied']}滲入了{ev['defender']}的傷口![/]")
    if ev.get("poison_wasted"):   # 毒免疫的目標(毒免疫 ≠ 無血肉):毒傷對牠沒用,塗層仍耗一次 —— 明說免得以為塗層無故消失
        lines.append(f"[grey62]武器上的{ev['poison_wasted']}對{ev['defender']}無效(毒傷對牠沒用,毒液白費了)。[/]")
    if ev.get("lifesteal_wasted"):   # 無血肉之軀沒有血可汲(武器吸血 / 吸取生命附魔)
        lines.append(f"[grey62]🩸 {ev['defender']} 沒有血肉,兵刃汲不到血。[/]")
    if ev.get("lifesteal"):
        if ev.get("lifesteal_innate"):   # 怪物天生吸血招(吸血鬼宗主的汲血爪擊):汲的是對方的血,不是兵刃
            lines.append(f"[red]🩸 {ev['attacker']} 汲取了 {ev['defender']} 的血,回復了 {ev['lifesteal']} 點生命。[/]")
        else:
            lines.append(f"[red]🩸 兵刃汲血,{ev['attacker']} 回復了 {ev['lifesteal']} 點生命。[/]")
    if ev.get("counter"):   # R206 閃身反打(閃過後的反擊):原本只悄悄扣敵血、玩家看不到發生了什麼
        ct = ev["counter"]
        dmg_txt = f"造成 {ct['damage']} 點傷害" if ct["damage"] > 0 else "卻傷不了對方"
        lines.append(f"[cyan]{ev['defender']} 閃身反打 {ev['attacker']},{dmg_txt}"
                     f"{'(對方陣腳大亂)' if ct.get('stagger') else ''}![/]")
    if ev.get("aftermath"):
        am = ev["aftermath"]
        bits = []
        if am.get("staggered"):
            bits.append("陣腳大亂(這一擊更難命中你)")
        if am.get("bleed"):
            bits.append(f"傷口撕裂(每回合 {am['bleed']} 傷)")
        if bits:
            lines.append(f"[magenta]🩸 暗殺殘響 —— {ev['defender']}{'、'.join(bits)}![/]")
    if ev.get("self_restored"):
        stat, amt = ev["self_restored"]
        lines.append(f"[cyan]法杖將生機回流,{_STAT_CN.get(stat, stat)} +{amt}。[/]")
    for m in lines:
        _emit_or_print(m, ephemeral=True)   # D1:逐擊流水帳只顯本回合區,不淹沒永久故事日誌
    show_events(ev.get("skill_events", []), gamedata, combat=True)   # R167 #6:戰鬥中技能升只進本回合


def combat_tick(messages: list) -> None:
    for m in messages:
        _emit_or_print(f"[magenta]{m}[/]", ephemeral=True)   # D1:DoT/狀態計時流水帳(本回合區)


def rule(title: str = "") -> None:
    if _web is not None:
        _emit_view("divider", {"title": title})
        return
    console.rule(title, style="grey37")


# --- 選單 / 輸入 --------------------------------------------------------
def grouped_menu(title: str, groups: list, extra_keys: list | None = None,
                 cta_keys: list | None = None) -> str:
    """分組顯示的編號選單(連續編號、依分類加小標),回傳選中的 key。

    groups: [(分類名, [(key, 顯示文字), ...]), ...];空分類自動略過。
    extra_keys:額外合法但不渲染成按鈕的 key(web:供可點內容列 submit,如地點出口 go:dest)。
    """
    if _web is None:
        raise RuntimeError("ui.grouped_menu 需要 web backend(終端版已移除;測試請 patch ui.grouped_menu)")
    def _gopt(t):
        o = {"key": t[0], "label": _plain(t[1])}
        if len(t) > 2 and t[2]:                       # (key, label, meta):meta 可帶 chips/note(R162 戰鬥選單決策數字 chip + hover 備註);2-tuple 不帶額外鍵 → byte-identical
            if t[2].get("chips"):
                o["chips"] = t[2]["chips"]
            if t[2].get("note"):
                o["note"] = _plain(t[2]["note"])
        return o
    g = [{"header": header, "options": [_gopt(t) for t in opts]}
         for header, opts in groups if opts]
    return _web_prompt({"type": "grouped", "title": title or "", "groups": g,
                        "extra_keys": list(extra_keys or []),
                        "cta_keys": list(cta_keys or [])})


_SERVICE_CN = {"inn": "宿", "merchant": "商", "trainer": "訓", "mages_guild": "法",
               "fighters_guild": "戰", "thieves_guild": "盜", "armorer": "鐵", "task_board": "板"}
_MAP_ICON = {"city": "◆", "town": "◇", "dungeon": "✦", "wilderness": "·"}


def world_map(char: Character, gamedata: GameData, reach: dict | None = None,
              blocked: set | None = None) -> None:
    """資料驅動的 Tamriel 地圖:依行省分組,標出當前位置、危險度、服務與出口。
    `reach`(world.routes_from 結果 {lid:(hops,hours)})供 web 互動地圖標「N 段·約 M 時」並開放
    面板內點擊前往;None=純唯讀(back-compat,終端 fallback 一律忽略)。"""
    if _web is not None:
        _emit_view("map", _map_view(char, gamedata, reach, blocked))
        return
    locs = gamedata.world["locations"]
    by_prov: dict[str, list[str]] = {}
    order: list[str] = []
    for lid, loc in locs.items():
        p = loc["province"]
        by_prov.setdefault(p, []).append(lid)
        if p not in order:
            order.append(p)

    from tesrpg.systems import landmarks, politics    # 局部匯入避免循環;標每城現時大義 + 已發現地標
    _FAC_MARK = {"imperial": "[red]帝[/]", "independent": "[cyan]獨[/]",
                 "neutral": "[grey62]中[/]", "daedric": "[magenta]湮[/]", "own": "[gold1]己[/]"}
    tree = Tree(f"[bold {GOLD}]Tamriel · 泰姆瑞爾[/]", guide_style=GOLD_DIM)
    for prov in order:
        pb = tree.add(f"[bold cyan]{prov}[/]")
        for lid in by_prov[prov]:
            loc = locs[lid]
            here = lid == char.location_id
            visited = lid in char.visited_locations
            icon = _MAP_ICON.get(loc["type"], "·")
            style = "bold green" if here else ("white" if visited else "grey42")
            star = "★ " if here else ("" if visited else "[grey42]?[/] ")
            danger = f" [red]⚠{loc['danger']}[/]" if loc.get("danger") else ""
            svc = "·".join(_SERVICE_CN[s] for s in loc.get("services", []) if s in _SERVICE_CN)
            svc = f" [grey46]({svc})[/]" if svc else ""
            fac = "" if not gamedata.ruler_at(lid) else (
                "[bold gold1]★己[/]" if lid in char.city_faction
                else _FAC_MARK.get(politics.faction_of(char, gamedata, lid), ""))
            fac = f" {fac}" if fac else ""
            lm = " [gold1]❖[/]" if (gamedata.landmark_at(lid)        # ❖=已發現地標(避開 ✦=地城圖示)
                                    and landmarks.is_discovered(char, lid)) else ""
            node = pb.add(f"{star}{icon} [{style}]{loc['name']}[/]"
                          f"[grey50]·{LOC_TYPE_NAME.get(loc['type'], '')}[/]{danger}{fac}{lm}{svc}")
            exits = loc.get("links", {})
            if exits:
                ex = "、".join(f"{locs[d]['name']}{h}時" for d, h in exits.items())
                node.add(f"[grey42]→ {ex}[/]")
    legend = (f"[{FAINT}]★=所在 ◆城 ◇鎮 ✦地城 ·荒野 ❖已發現地標 ⚠危險度 ?未到訪"
              "  服務:宿商訓法戰盜鐵板[/]")
    console.print(_panel(Group(tree, Rule(style=GOLD_DIM), Text.from_markup(legend)),
                         title="🗺 世界地圖"))


def menu(title: str, options: list[tuple], allow_back: bool = False) -> str | None:
    """顯示編號選單,回傳選中的 key;allow_back 時 0 回傳 None。

    options: [(key, 顯示文字), ...] 或 [(key, 顯示文字, chips), ...]
      chips(選用)= [{"text": 文字, "tone": 色調}, ...] —— web 渲成選項下的數值小標;
      （web 渲成選項下的數值小標。）
    """
    if _web is None:
        raise RuntimeError("ui.menu 需要 web backend(終端版已移除;測試請 patch ui.menu)")
    opts = []
    for opt in options:
        o = {"key": opt[0], "label": _plain(opt[1])}
        if len(opt) > 2 and opt[2]:
            o["chips"] = opt[2]
        opts.append(o)
    spec = {"type": "menu", "title": title or "", "allow_back": bool(allow_back), "options": opts}
    return _web_prompt(spec)


def ask_text(prompt: str, default: str | None = None) -> str:
    if _web is None:
        raise RuntimeError("ui.ask_text 需要 web backend(終端版已移除;測試請 patch ui.ask_text)")
    return _web_prompt({"type": "text", "prompt": prompt, "default": default})


def ask_int(prompt: str, default: int, lo: int, hi: int) -> int:
    if _web is None:
        raise RuntimeError("ui.ask_int 需要 web backend(終端版已移除;測試請 patch ui.ask_int)")
    return _web_prompt({"type": "int", "prompt": prompt,
                        "default": default, "lo": lo, "hi": hi})


def confirm(prompt: str) -> bool:
    if _web is None:
        raise RuntimeError("ui.confirm 需要 web backend(終端版已移除;測試請 patch ui.confirm)")
    return _web_prompt({"type": "confirm", "prompt": prompt})
