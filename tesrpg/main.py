"""進入點與主行動迴圈(M1:練功場沙盒)。

目前可玩內容:創角 → 在練功場「做什麼練什麼」累積技能 → 升級選屬性 → 存讀檔。
戰鬥、世界探索、魔法製作、公會任務見 DESIGN.md 後續里程碑。
"""

from __future__ import annotations

from pathlib import Path

from tesrpg import creation, formulas
from tesrpg.gamedata import GameData, get_gamedata
from tesrpg.rng import RNG, make_seed
from tesrpg.state import GameState
from tesrpg.systems import (achievements, aiwar, alchemy, boons, brotherhood, camp, combat, court, crafting, crime, dialogue, diseases, divines, dungeon,
                            dungeoncrawl, enchanting, encumbrance, events, factions, freight, hall, housing, inventory, landmarks, legacy,
                            lycanthropy, magic, mastery, meals, mounts, necromancy, party, politics, potion_buff, powers,
                            progression, quests, race_ability, saves, skooma, smithing, spellfx, stats, trials, undercover, vampirism, warband, world, worldpulse, worldstate)
from tesrpg.ui import console as ui

_active_save: Path | None = None   # G:當前這趟遊戲寫入的槽位存檔路徑(主選單 繼續/新角色 時設定;None=尚未開局)


# ======================================================================
# 角色創建
# ======================================================================
def create_character(gamedata: GameData, rng: RNG):
    ui.rule("創建角色")
    # 新手清晰度:一句話講明選單怎麼讀 + 指南何在(創角時 codex 尚不可開,故就地點一句)
    ui.message("每張選擇卡上的小標(chip)= 該選項給的加成(屬性、技能、抗性、法力、天賦/威能,職業另有專精·★偏好·主修)。"
               "技能靠使用成長(做什麼練什麼);開局後可在『人物 → 指南/圖鑑 📖』隨時查閱各系統玩法。", style="grey70")
    if ui.confirm("快速開始(隨機種族/職業)?"):
        return _quick_character(gamedata, rng)

    # 逐步創角:每步可返回上一步(選單按「返回」→ 退回重選);走完進總覽,可逐項改、確認才生成。
    # 角色直到 build_character 才真正生成 → 全程零存檔、零遊戲時間,任何重選皆無損失。
    sex = _pick_sex()                     # 首步:無上一步
    race = sign = origin_id = class_id = custom = name = None
    STEPS = ("race", "sign", "origin", "class", "name", "review")
    i = 0
    while i < len(STEPS):
        step = STEPS[i]
        if step == "race":
            r = _pick_race(gamedata, allow_back=True)
            if r is None:                 # 返回 → 退回性別(再選一次)
                sex = _pick_sex()
            else:
                race, i = r, i + 1
        elif step == "sign":
            sg = _pick_sign(gamedata, allow_back=True)
            sign, i = (sign, i - 1) if sg is None else (sg, i + 1)
        elif step == "origin":
            o = _choose_origin(gamedata, allow_back=True)
            origin_id, i = (origin_id, i - 1) if o is None else (o, i + 1)
        elif step == "class":
            cid = _choose_class(gamedata, origin_id, allow_back=True)
            if cid is None:
                i -= 1
            else:
                class_id = cid
                custom = _create_custom_class(gamedata) if cid == "custom" else None
                i += 1
        elif step == "name":
            name = ui.ask_text("姓名", default=creation.random_name(gamedata, race, sex, rng))
            i += 1                        # 文字輸入無返回 → 進總覽(可在總覽改名)
        elif step == "review":
            action = _creation_review(gamedata, sex, race, sign, origin_id, class_id, custom, name)
            if action == "confirm":
                break
            if action == "sex":
                sex = _pick_sex(allow_back=True) or sex
            elif action == "race":
                race = _pick_race(gamedata, allow_back=True) or race
            elif action == "sign":
                sign = _pick_sign(gamedata, allow_back=True) or sign
            elif action == "origin":
                origin_id = _choose_origin(gamedata, allow_back=True) or origin_id
            elif action == "class":
                cid = _choose_class(gamedata, origin_id, allow_back=True)
                if cid is not None:
                    class_id = cid
                    custom = _create_custom_class(gamedata) if cid == "custom" else None
            elif action == "name":
                name = ui.ask_text("姓名", default=name)
            # 改完留在總覽(i 不變)→ 再確認

    char = creation.build_character(
        gamedata, name=name, sex=sex, race=race, birthsign=sign,
        class_id=class_id, custom_class=custom, origin_id=origin_id, rng=rng,
    )
    ui.message(f"歡迎來到 Tamriel,{char.name}。", style="bold green")
    return char


def _pick_sex(allow_back: bool = False) -> str | None:
    return ui.menu("性別", [("male", "男"), ("female", "女")], allow_back=allow_back)


def _pick_race(gamedata: GameData, allow_back: bool = False) -> str | None:
    return ui.menu("種族", [(rid, f"{r['name']} — {r['ability']}", _race_chips(gamedata, r))
                            for rid, r in gamedata.races.items()], allow_back=allow_back)


def _pick_sign(gamedata: GameData, allow_back: bool = False) -> str | None:
    return ui.menu("出生星座", [(sid, f"{s['name']} — {s['note']}", _sign_chips(s))
                               for sid, s in gamedata.birthsigns.items()], allow_back=allow_back)


def _creation_review(gamedata: GameData, sex, race, sign, origin_id, class_id, custom, name) -> str:
    """創角總覽:先預覽這套選擇的實際角色卡,再列出可逐項改;回傳 'confirm' 或要改的欄位 key。"""
    # 新手清晰度:確認前先看到衍生數值(屬性/技能/血魔體)。build_character 是純函式(R33:零存檔、
    # 零遊戲時間、任何重建無損)→ 用獨立丟棄 rng 建預覽,不觸真正的 rng(確認時才以真 rng 生成)。
    try:
        preview = creation.build_character(
            gamedata, name=name, sex=sex, race=race, birthsign=sign,
            class_id=class_id, custom_class=custom, origin_id=origin_id, rng=RNG(1))
        ui.character_sheet(preview, gamedata)
    except Exception:
        pass   # 預覽純加值:任何邊角問題都不該擋住創角(確認時的真正生成才是權威)
    rn = gamedata.races[race]["name"]
    sn = gamedata.birthsigns[sign]["name"]
    on = gamedata.origins.get(origin_id, {}).get("name", origin_id)
    cn = custom["name"] if custom else gamedata.classes.get(class_id, {}).get("name", class_id)
    sx = "男" if sex == "male" else "女"
    return ui.menu(f"確認開局 —— {name}", [
        ("confirm", "✔ 確認,以此踏上 Tamriel 之旅"),
        ("race", f"改種族(目前:{rn})"),
        ("sign", f"改星座(目前:{sn})"),
        ("origin", f"改開局(目前:{on})"),
        ("class", f"改職業(目前:{cn})"),
        ("sex", f"改性別(目前:{sx})"),
        ("name", f"改名字(目前:{name})"),
    ])


# 開局分類(兩層選單:24 種太長 → 先選一類、再選開局)。新增開局未列入者自動歸「浪人 · 處境」。
ORIGIN_CATEGORIES = [
    ("⚔ 戰士 · 近戰", ["sellsword", "fighters_recruit", "alikr_blade", "orc_outcast",
                       "legion_veteran", "caravan_guard", "knight_aspirant",
                       "hist_warden", "oathbound_paladin", "desert_spellsword", "cloud_monk",
                       "sunhold_marine"]),
    ("✦ 法師 · 法術", ["mage_initiate", "temple_healer", "reach_witch",
                       "marsh_conjurer", "apprentice_necromancer", "tribunal_battlemage", "arcane_scholar", "marsh_healer",
                       "sapiarch_auditor"]),
    ("🗡 潛行 · 弓手", ["dark_initiate", "guild_thief", "tomb_seeker", "dockside_stowaway",
                       "wood_hunter", "ranger_scout", "skywatch_runner"]),
    ("🩸 特殊血脈", ["nightborn", "beast_blooded"]),
    ("🧭 浪人 · 處境", ["newcomer", "fugitive", "pilgrim", "fallen_noble",
                       "shipwreck_survivor", "ashlander", "wandering_bard", "khajiit_trader"]),
]


def _choose_origin(gamedata: GameData, allow_back: bool = False) -> str | None:
    """兩層開局選單:先選類別 → 看該類資訊面板 → 選開局。
    類別選單可返回(allow_back → 回上一步,回傳 None);開局卡選單返回 → 退回類別(內層 always-on)。"""
    listed = {oid for _, oids in ORIGIN_CATEGORIES for oid in oids}
    extra = [oid for oid in gamedata.origins if oid not in listed]   # 安全網:漏歸類者進浪人
    cats = [(lbl, [o for o in oids if o in gamedata.origins] + (extra if i == len(ORIGIN_CATEGORIES) - 1 else []))
            for i, (lbl, oids) in enumerate(ORIGIN_CATEGORIES)]
    cats = [(lbl, oids) for lbl, oids in cats if oids]
    while True:
        ui.clear_screen()                     # 進類別選單前清 #screen → 沖掉上一輪 picker 的開局一覽面板(免殘留)
        cat = ui.menu("開局背景(不一樣的人生)—— 先選一類",
                      [(lbl, f"{lbl}（{len(oids)} 種)") for lbl, oids in cats], allow_back=allow_back)
        if cat is None:                       # 類別選單返回 → 退回上一步(星座);#screen 已於本圈頂清乾淨
            return None
        pick = ui.origin_picker(gamedata, dict(cats)[cat])   # 一覽即選單:點開局卡(web)/輸入編號(終端)
        if pick is not None:
            ui.clear_screen()                 # 選定 → 沖開局一覽面板,讓下一步(職業)從乾淨畫面開始
            return pick


def _explain_build_levers() -> None:
    """新手清晰度:講明三個 build 槓桿的實際效果(對照選單卡上的 chip:專精·/★偏好/主修N)。
    過去只有自訂職業分支有說明,預設(★推薦)職業的槓桿效果對新手隱形(R125 只補了自訂分支)。"""
    ui.message(f"專精 —— 該系(戰/法/潛)技能練得更快(做什麼練什麼 +{round((formulas.SPEC_SKILL_XP_MULT - 1) * 100)}% 熟練)。",
               style="grey70")
    ui.message(f"★偏好屬性 —— 創角時各 +{formulas.FAVORED_ATTR_BONUS}(共 2 個)。", style="grey70")
    ui.message("主修技能 —— 升點給更多等級經驗、起始較高(共 7 個);技能靠使用成長,做得多的自然變強。",
               style="grey70")


def _choose_class(gamedata: GameData, origin_id: str, allow_back: bool = False) -> str | None:
    """選職業:把契合所選出身的職業標★推薦並排到最前(不過濾、不強制——自由組合保留)。

    出身的 `classes` 欄(origins.json,選用)是純 UI 推薦清單:只排序/標記,不碰屬性/技能(守 R18)。
    出身沒列推薦(處境型開局,適配任何職業)時 → 不排序、不標★、標題回「職業」。
    """
    _explain_build_levers()   # 講明選單卡上「專精·/★偏好/主修N」三個 chip 的實際效果(含預設職業路徑)
    odef = gamedata.origins.get(origin_id, {})
    rec = set(odef.get("classes", []))
    ordered = sorted(gamedata.classes.items(), key=lambda kv: kv[0] not in rec)  # 推薦在前(穩定)
    class_opts = []
    for cid, c in ordered:
        chips = _class_chips(c)
        if cid in rec:
            chips = [{"text": "★推薦", "tone": "gold"}] + chips
        class_opts.append((cid, f"{c['name']} — {c['desc']}", chips))
    class_opts.append(("custom", "自訂職業（選專精、偏好屬性、主修技能）"))
    title = f"職業(★ = 契合你的出身「{odef.get('name', '')}」)" if rec else "職業"
    return ui.menu(title, class_opts, allow_back=allow_back)


def _intro_quest_briefing(state: GameState, gamedata: GameData) -> None:
    """創角後、入主迴圈前:若有起手任務,提示其敘事動機與第一個目標(單次)。"""
    char = state.player
    for qid in char.quests:
        q = gamedata.quests.get(qid, {})
        if q.get("source") == "origin":
            ui.rule("你的去向")
            ui.message(q.get("text", ""), style="bold cyan")
            ui.message("起手任務:" + quests.objective_text(char, gamedata, qid), style="white")
            break


def _quick_character(gamedata: GameData, rng: RNG):
    sex = rng.choice(["male", "female"])
    race = rng.choice(list(gamedata.races.keys()))
    sign = rng.choice(list(gamedata.birthsigns.keys()))
    origin_id = rng.choice(list(gamedata.origins.keys()))
    rec = gamedata.origins[origin_id].get("classes")   # 出身有推薦職業 → 隨機也抽契合的,免得身分與本事打架
    class_id = rng.choice(rec) if rec else rng.choice(list(gamedata.classes.keys()))
    name = creation.random_name(gamedata, race, sex, rng)
    char = creation.build_character(
        gamedata, name=name, sex=sex, race=race, birthsign=sign, class_id=class_id,
        origin_id=origin_id, rng=rng,
    )
    ui.message(
        f"{name} —— {gamedata.races[race]['name']}·"
        f"{gamedata.birthsigns[sign]['name']}·{gamedata.classes[class_id]['name']}·"
        f"{gamedata.origins[origin_id]['name']}",
        style="bold green",
    )
    return char


def _create_custom_class(gamedata: GameData) -> dict:
    # 三個 build 槓桿的效果已由 _choose_class 的 _explain_build_levers 講明(選單標題含 N/N 計數)→ 此處不重述。
    spec = ui.menu("專精", [(s, formulas.SPEC_NAMES[s]) for s in ("combat", "magic", "stealth")])
    favored = _pick_distinct(
        [(a, formulas.ATTRIBUTE_NAMES[a]) for a in formulas.ATTRIBUTES], 2, "偏好屬性")
    skill_opts = [(sid, f"{s['name']}（{formulas.SPEC_NAMES[s['spec']]}）")
                  for sid, s in gamedata.skills.items()]
    majors = _pick_distinct(skill_opts, 7, "主修技能")
    return {"specialization": spec, "favored_attributes": favored, "major_skills": majors}


def _pick_distinct(options: list[tuple[str, str]], count: int, label: str) -> list[str]:
    chosen: list[str] = []
    remaining = list(options)
    for i in range(count):
        key = ui.menu(f"{label} ({i + 1}/{count})", remaining)
        chosen.append(key)
        remaining = [o for o in remaining if o[0] != key]
    return chosen


# --- 創角 build chips:把種族/星座/職業的數值加成做成選單上的視覺小標 -------------
_RESIST_CN_MAIN = {"physical": "物理", "fire": "火焰", "frost": "冰霜", "shock": "雷電",
                   "magic": "魔法", "poison": "毒素", "disease": "疾病"}


def _attr_chips(attr_mods: dict) -> list[dict]:
    out = []
    for attr, v in attr_mods.items():
        if not v:
            continue
        name = formulas.ATTRIBUTE_NAMES.get(attr, attr)
        out.append({"text": f"{name}{'+' if v > 0 else '−'}{abs(v)}",
                    "tone": "green" if v > 0 else "red"})
    return out


def _race_chips(gamedata: GameData, r: dict) -> list[dict]:
    chips = _attr_chips(r.get("attr_mods", {}))
    if r.get("magicka_bonus"):
        chips.append({"text": f"法力+{r['magicka_bonus']}", "tone": "gold"})
    for sid, v in r.get("skill_bonuses", {}).items():
        if v:
            chips.append({"text": f"{gamedata.skill_name(sid)}+{v}", "tone": "cyan"})
    for elem, v in r.get("resist", {}).items():
        if v:
            name = _RESIST_CN_MAIN.get(elem, elem)
            chips.append({"text": f"抗{name}{v}%" if v > 0 else f"{name}弱{abs(v)}%",
                          "tone": "gold" if v > 0 else "red"})
    if r.get("racial_power"):                       # R61:種族每日主動威能(比照星座「異能×N」)
        chips.append({"text": "種族威能", "tone": "mag"})
    if r.get("passive"):                            # R61:種族持續被動天賦
        chips.append({"text": "天賦", "tone": "mag"})
    return chips


def _sign_chips(s: dict) -> list[dict]:
    chips = _attr_chips(s.get("attr_mods", {}))
    if s.get("magicka_bonus"):
        chips.append({"text": f"法力+{s['magicka_bonus']}", "tone": "gold"})
    if s.get("powers"):
        chips.append({"text": f"異能×{len(s['powers'])}", "tone": "mag"})
    return chips


def _class_chips(c: dict) -> list[dict]:
    chips = [{"text": f"專精·{formulas.SPEC_NAMES.get(c['spec'], c['spec'])}", "tone": "gold"}]
    for a in c.get("favored_attributes", []):
        chips.append({"text": f"★{formulas.ATTRIBUTE_NAMES.get(a, a)}", "tone": "gold"})
    chips.append({"text": f"主修{len(c.get('major_skills', []))}", "tone": "cyan"})
    return chips


# ======================================================================
# 行動
# ======================================================================
_last_practice_skill = None   # R114C:上次練的技能(session 暫態 UI 捷徑·不入檔·跨載入自癒=re-validate)

# 新手清晰度「系統開場指路」:某系統首次登場時指一次遊戲內指南(session 暫態·零存檔)。
# None = 未啟用(→ _hint_once 為 no-op):只有 game_loop 內才 set(),使測試/sim 直呼 run_battle 等不噴提示。
_onset_hinted: set | None = None


def _hint_once(key: str, msg: str) -> None:
    """某系統首次開場的一次性指路(僅 game_loop 內啟用·去重·灰字·不入檔)。"""
    global _onset_hinted
    if _onset_hinted is None or key in _onset_hinted:
        return
    _onset_hinted.add(key)
    ui.message(msg, style="grey70")


def _practice_option_label(char, gamedata: GameData, sid: str) -> str:
    """R224 練習選單每個技能的標籤:現在不能練的附上原因(與實際拒絕同一個出處 `progression.practice_block`)。"""
    s = gamedata.skills[sid]
    why = progression.practice_block(char, gamedata, sid)
    head = f"{s['name']} (Lv {char.base_skill(sid)}) — "     # 練的是基礎等級(上限 PRACTICE_CAP 與 practice_block 都看 base)→ 標籤同口徑
    return head + (s["practice"]["label"] if why is None else f"〔現在不能練:{why}〕")


def action_practice(state: GameState, gamedata: GameData) -> None:
    """練習:免費、只花時間與體力。R224:只能練到 formulas.PRACTICE_CAP,而且要符合技能自己的描述
    (場地 / 器材 / 材料 / 法術,見 progression.practice_block);再上去是訓練師、宗師與實戰的事。"""
    global _last_practice_skill
    char = state.player
    sid = None
    # R114C 再練上次:上次練的技能現在還能練 → 一鍵直達時數(跳過 類別→技能 兩層純重複)
    lp = _last_practice_skill
    if lp in gamedata.skills and progression.practice_block(char, gamedata, lp) is None:
        pick = ui.menu("要練什麼?", [("__last__", f"↻ 再練 {gamedata.skill_name(lp)}(Lv {char.base_skill(lp)})"),
                                     ("__pick__", "選其他技能")], allow_back=True)
        if pick is None:
            return
        if pick == "__last__":
            sid = lp
    while sid is None:
        spec = ui.menu("要練哪一類?", [
            ("combat", "戰鬥技能"), ("magic", "魔法技能"), ("stealth", "潛行技能"),
        ], allow_back=True)
        if spec is None:
            return
        opts = [(_sid, _practice_option_label(char, gamedata, _sid)) for _sid in gamedata.skills_by_spec(spec)]
        pick = ui.menu("練習哪項技能?", opts, allow_back=True)
        if pick is None:
            return
        why = progression.practice_block(char, gamedata, pick)
        if why:                                  # 選了現在不能練的 → 說明原因,回到類別選單(不耗時間)
            ui.message(f"{gamedata.skill_name(pick)}:{why}。", style="yellow")
            continue
        sid = pick
    _last_practice_skill = sid           # 記住供下次一鍵重練(session 暫態·不入檔)

    pdef = gamedata.skills[sid]["practice"]
    # 一次可練多小時:每小時 = 一輪 practice;體力足以全效的小時數當預設,之後成效遞減
    fat_cost = pdef["fatigue"]
    fresh = max(1, char.fatigue // fat_cost) if fat_cost > 0 else 24
    supply = progression.practice_supply(char, gamedata, sid)     # R224:每小時要耗的材料(安全 = 開鎖器、煉金 = 材料)
    hi = 24 if supply is None else max(1, min(24, supply[1]))
    note = "" if supply is None else f";每小時耗 1 件{supply[0]},手邊有 {supply[1]} 件"
    hours = ui.ask_int(
        f"練習幾小時?(每小時耗 {fat_cost} 體力;體力足以全效約 {min(fresh, hi)} 小時,之後成效減半{note})",
        default=min(fresh, hi), lo=1, hi=hi)

    total_hours, tired_hours, events, used, stopped = 0, 0, [], {}, None
    for _ in range(hours):
        stopped = progression.practice_block(char, gamedata, sid)   # 練到頂 / 材料用完 → 停,不空耗時間與體力
        if stopped:
            break
        item = progression.practice_consume(char, gamedata, sid)
        if item:
            used[item] = used.get(item, 0) + 1
        xp, hrs, tired = progression.practice_cost(char, gamedata, sid)
        events += progression.use_skill(char, gamedata, sid, xp)
        state.time.advance(hrs)
        total_hours += hrs
        tired_hours += 1 if tired else 0

    ui.message(f"你{pdef['label']}……(共 {total_hours} 小時)")
    if used:
        ui.message("用掉了" + "、".join(f"{gamedata.item_name(i)} ×{n}" for i, n in used.items()) + "。", style="grey70")
    if tired_hours:
        ui.message(f"其中 {tired_hours} 小時體力不濟、成效減半 —— 先休息會更有效率。", style="yellow")
    ui.show_events(events, gamedata)
    if char.base_skill(sid) >= formulas.PRACTICE_CAP:
        ui.message(f"{gamedata.skill_name(sid)} 已練到自學的上限({formulas.PRACTICE_CAP})—— 再上去得找訓練師,或在實戰中磨練。",
                   style="green")
    elif stopped:
        ui.message(f"中途停下:{stopped}。", style="yellow")
    elif not events:
        need = formulas.skill_threshold(char.base_skill(sid))     # 熟練度分母 = 升到下一「基礎」等級所需(use_skill 結算看 base)
        prog = char.skill_xp.get(sid, 0.0)
        ui.message(f"{gamedata.skill_name(sid)} 熟練度 {prog:.1f}/{need:.1f} → 下一點",
                   style="grey70")


REST_PREVIEW_HOURS = (4, 8, 24)   # R202:休息提示列出的預估時數(小憩 / 預設 / 上限)


def rest_outcome(char, gamedata: GameData, hours: int, now: int | None = None) -> dict:
    """R202 原地休息 `hours` 小時後的 {fatigue, health, magicka} 新值(含上限夾限)。
    單一出處:`action_rest` 的實際回復與休息提示的「預估回復」共用,預覽不自己重算公式層。
    體力 = 最大體力 × 時數/8;生命 = 最大生命 × 時數/24 ×(1 + 亞龍癒膚 R61);法力(非巨魔像座)= 最大法力 × 時數/12 ×
    意志「施法續航」係數(base-40 中性 ×1.0)× 高精靈高貴血脈係數(非高精靈 ×1)。
    R231 階段 3:給 `now`(絕對遊戲小時)→ 旅店用餐的「飽食」窗口內的休息小時 ×meals.REST_MULT(法力另加料理附帶);窗口外 ×1
    (時間感知:窗口剩 N 小時、休息 M 小時 → 只有 min(M, N) 小時加成)。沒給 now / 沒吃 = `h_eff` 就是原 `hours`,與舊版逐位元組同。"""
    boost = meals.boost_left(char, gamedata, now) if now is not None else 0
    h_eff = meals.boosted_hours(hours, boost) if boost else hours
    fatigue = min(char.max_fatigue, char.fatigue + char.max_fatigue * h_eff / 8)
    health = min(char.max_health, char.health
                 + char.max_health * h_eff / 24 * (1 + race_ability.histskin_factor(char, gamedata)))
    magicka = char.magicka
    if char.birthsign != "atronach":   # 巨魔像座:法力不會自然回復
        h_mag = meals.boosted_hours(hours, boost, meals.rest_magicka_extra(char, gamedata)) if boost else hours
        rate = (h_mag / 12 * formulas.magicka_regen_rest_factor(char.attr("willpower"))
                * race_ability.magicka_regen_factor(char, gamedata))
        magicka = min(char.max_magicka, char.magicka + char.max_magicka * rate)
    return {"fatigue": fatigue, "health": health, "magicka": magicka}


def _rest_gain_text(char, new: dict) -> str:
    """回復量文字:新值 − 現值(四捨五入);已滿標「滿」;巨魔像座不列法力(不會回)。"""
    def seg(label, cur, nxt, cap):
        gain = round(nxt - cur)
        return f"{label}+{gain}" if gain > 0 else (f"{label}滿" if cur >= cap else f"{label}+0")
    parts = [seg("體力", char.fatigue, new["fatigue"], char.max_fatigue),
             seg("生命", char.health, new["health"], char.max_health)]
    if char.birthsign != "atronach":
        parts.append(seg("法力", char.magicka, new["magicka"], char.max_magicka))
    return " ".join(parts)


def rest_prompt(char, gamedata: GameData, now: int | None = None) -> str:
    """R202 「休息幾小時?」提示:附 4 / 8 / 24 小時各自的預估回復(取自與實際休息同一個 `rest_outcome`)。
    R231:此地不安全(野外 / 地城門口)且給了 now → 加一行紮營風險(取自與實際擲骰同一個 `camp.ambush_chance`)。
    R231 階段 3:給了 now 且正在飽食 → 預估回復含加成(同一個 `rest_outcome(..., now)`),並標出窗口剩幾小時。"""
    parts = [f"{h} 小時:{_rest_gain_text(char, rest_outcome(char, gamedata, h, now))}" for h in REST_PREVIEW_HOURS]
    text = "休息幾小時?(預估回復 — " + " ｜ ".join(parts) + ")"
    left = meals.boost_left(char, gamedata, now) if now is not None else 0
    if left:
        text += f"　🍲 飽食加成中(還剩 {left} 小時,這段時間內休息回復 ×{meals.REST_MULT:g})"
    risk = camp.risk_line(char, gamedata, now) if now is not None else None
    if risk:
        p, settle = risk
        text += f"　⚠ 此地沒有旅店:接下來 8 小時約 {ui.pct(p)}% 遭襲" + (f"(安頓期還剩 {settle} 小時,風險減半)" if settle else "")
    if now is not None:     # 超重修正:限時負重加成(羽落術 / 飽食)會在睡眠期間消退、消退後會超重 → 決定睡幾小時之前先看到
        for x in encumbrance.lapse_outlook(char, gamedata, now):
            text += f"　⚖ {x['name']}還剩 {x['hours']} 小時消退,消退後會超重 {max(1, round(x['o'] * 100))}%"
    return text


def _expire_meal(state: GameState, gamedata: GameData) -> None:
    """R231 階段 3:旅店飽食到期處理 + 報訊息。每圈(`_expire_timed_effects`)、長途逐跳(`_travel_hop` 起點)、休息逐段(`action_rest._sleep`)共用。
    讀取端(腳程 / 抗疾病)不查到期、剔除交這裡,所以任何「一個動作跨很多小時」的流程都要在中途自己收(審查補:長途趕路原本過期還吃腳程)。
    沒吃 = 什麼都不做(零 rng、零訊息)。"""
    for ev in meals.update(state, gamedata):
        if ev["kind"] == "meal_expire":
            ui.message(f"飽足感過去了 —— 「{ev['name']}」的飽食效果消退。", style="grey70")


def _warn_overload(state: GameState, gamedata: GameData) -> None:
    """R232 超重提示:剛進入超重(撿太多 / 羽落術到期 / 下坐騎 / 力量被削)時當下報一次;回到上限內才重置。
    暫態旗 `_overload_warned` 不入檔(比照九神 `_virtue_warned`)→ 讀檔後仍超重會再報一次;沒超重 = 什麼都不做(零訊息、零 rng)。"""
    char = state.player
    e = encumbrance.effects(char, gamedata)
    if not e["u"]:
        char._overload_warned = False
        return
    if getattr(char, "_overload_warned", False):
        return
    char._overload_warned = True
    w, cap = inventory.total_weight(char, gamedata), inventory.max_weight(char, gamedata)
    ui.message(f"⚖ 你背得超過上限了(負重 {w:g}/{cap},超重 {max(1, round(e['o'] * 100))}%·{e['stage']}):{encumbrance.effect_text(e)}。"
               "丟棄、賣掉、存進房產倉庫或交給同伴,可以減輕負重。", style="yellow")


def _warn_lapse(state: GameState, gamedata: GameData) -> None:
    """超重修正 限時負重加成(羽落術 / 飽食的負重附帶)到期前預警:剩 ≤ `encumbrance.EXPIRY_WARN_HOURS` 小時、且到期後會超重 → 當下報一次。
    暫態旗 `_lapse_warned`(key → 已報過的到期時刻)不入檔(比照 `_overload_warned`):重施 / 重吃(到期時刻改變)會再報一次;
    不再有警示(到期了 / 丟東西後不會超重)就重置;沒有這類加成 / 到期後不超重 = 什麼都不做(零訊息、零 rng)。
    與 `_warn_overload`(剛進入超重才報)互補:這個是「還沒超重、但快要了」。"""
    char = state.player
    out = encumbrance.lapse_outlook(char, gamedata, state.time.absolute_hours())
    warned = getattr(char, "_lapse_warned", None)
    if not isinstance(warned, dict):
        warned = char._lapse_warned = {}
    live = {x["key"] for x in out}
    for k in [k for k in warned if k not in live]:
        del warned[k]
    for x in out:
        if x["hours"] > encumbrance.EXPIRY_WARN_HOURS or warned.get(x["key"]) == x["expires_at"]:
            continue
        warned[x["key"]] = x["expires_at"]
        e = x["effects"]
        ui.message(f"⚖ {x['name']}還剩 {x['hours']} 小時就要消退 —— 消退後負重上限剩 {x['cap']},"
                   f"你背著 {x['w']:g},會超重 {max(1, round(x['o'] * 100))}%·{e['stage']}:{encumbrance.effect_text(e)}。"
                   "先丟棄、存進房產倉庫或交給同伴,免得到時被拖慢。", style="yellow")


def _expire_timed_effects(state: GameState, gamedata: GameData) -> None:
    """限時藥水(R30)與限時法術效果(R104)的到期處理 + 報訊息。game_loop 每圈頂端與休息時間線(R231 A1)共用:
    同一組函式、同一順序(藥水 → 法術)、同一組訊息。長休中途先收掉到期的增益,襲擊戰鬥看到的才不是過期的狀態。"""
    for ev in potion_buff.update(state, gamedata):
        if ev["kind"] == "expire":
            ui.message("藥力散去 —— 你體內方才的增益逐漸消退。", style="grey70")
    for ev in spellfx.update(state, gamedata):
        if ev["kind"] == "spellfx_expire":
            ui.message("法術的餘韻散去 —— 你身上的幻術/變換效果消退了。", style="grey70")
    _expire_meal(state, gamedata)                     # R231 階段 3:旅店飽食到期(接在最後,既有訊息順序不動)


def action_rest(state: GameState, gamedata: GameData) -> str | None:
    """原地休息。R231:休息是一條時間線 —— 睡眠回復 + 休息中途的事情(紮營襲擊 / 休息事件)。
    事件發生在它的時點(休息事件在第 hours // 2 小時;紮營襲擊在每 8 小時段的中點),事件前只回復到那一刻:
    被襲打的是半恢復的英雄(使用者:「休息中途打的不該是完全恢復的英雄」);活下來再睡完剩下的小時(回復從事件後的數值算)。
    沒有任何事件 = 一次 `rest_outcome` 睡完(與舊版逐位元組同)。野外 / 地城門口(沒有旅店)才有紮營襲擊(`systems/camp.py`)。"""
    char = state.player
    t0 = state.time.absolute_hours()
    hours = ui.ask_int(rest_prompt(char, gamedata, t0), default=8, lo=1, hi=24)
    no_magicka_regen = char.birthsign == "atronach"
    loc_id = char.location_id
    unsafe = camp.is_unsafe(gamedata, loc_id, char)      # 玩家自己的軍營駐地也安全(駐軍守夜)
    used0 = camp.settle_used(char, loc_id, t0) if unsafe else 0
    slept = [0]                                     # 已睡的小時

    def _sleep(h: int) -> str:
        """睡 h 小時:回復從「當下」的數值算(單一出處 rest_outcome)、同伴同步康復、推進時間。回回復量文字。"""
        out = rest_outcome(char, gamedata, h, state.time.absolute_hours())   # R231 階段 3:給當下鐘點 → 飽食窗口逐段時間感知
        gained = _rest_gain_text(char, out)          # 先取回復量(新值 − 現值),再寫回
        char.fatigue, char.health, char.magicka = out["fatigue"], out["health"], out["magicka"]
        party.heal(char, gamedata, h / 24)           # 同伴隨休息回復(負傷者康復後可再上陣)
        state.time.advance(h)
        slept[0] += h
        if unsafe:
            _expire_timed_effects(state, gamedata)   # 睡了這幾小時:到期的限時藥水 / 法術效果先收掉(襲擊戰鬥與下一段的檢查看到的是此刻的狀態)
        else:
            _expire_meal(state, gamedata)            # R231 階段 3:安全地點只收飽食(其餘限時增益維持舊行為),休息事件的戰鬥看到的才是此刻的抗性
        return gained

    # 時間線:(已睡幾小時, 順序, 種類, 內容)。休息事件先擲「會不會發生」(deferred),再和各段紮營襲擊的檢查依時間排序
    timeline: list[tuple[int, int, str, object]] = []
    if unsafe:
        for seg in camp.segments(hours):
            timeline.append((camp.checkpoint(seg), 0, "ambush", seg))
    pending = maybe_event(state, gamedata, "rest", deferred=True)
    if pending:
        timeline.append((hours // 2, 1, "event", pending[1]))
    timeline.sort(key=lambda x: (x[0], x[1]))
    fired = False
    for at, _order, kind, what in timeline:
        if kind == "ambush":
            seg = what
            extra = state.time.absolute_hours() - t0 - slept[0]       # 先前襲擊戰鬥自己耗掉的小時(run_battle 結尾 +1h):後面各段的鐘點照真實時鐘
            if not state.rng.chance(camp.ambush_chance(char, gamedata, t0 + extra, seg[0], seg[1], used0)):
                continue                             # 這一段平安 → 不必在這裡中斷睡眠(睡眠只在真的有事時才拆段)
            eid = camp.AMBUSH_EVENT
        else:
            eid = what
        if at > slept[0]:
            _sleep(at - slept[0])
        fired = True
        if run_event(state, gamedata, eid) == "dead":
            return "dead"
    rest_h = hours - slept[0]                        # 事件時點(襲擊檢查點 / hours // 2)都 < hours → 恆 ≥ 1
    gained = _sleep(rest_h)
    if unsafe:
        camp.record(char, loc_id, t0, hours, end=state.time.absolute_hours())   # 記真實結束時刻(襲擊戰鬥多耗的小時也算)
    if fired:
        ui.message(f"你重新躺下,把剩下的 {rest_h} 小時睡完。({gained})")
    else:
        ui.message(f"你休息了 {hours} 小時,神清氣爽。({gained})")
    if no_magicka_regen:
        ui.message("（巨魔像座:法力不會自然回復,需靠吸收魔法補充。)", style="grey70")

    _maybe_db_recruit(state, gamedata)   # 血債在身者,夜母使者入夢招募
    return None


def _maybe_db_recruit(state: GameState, gamedata: GameData) -> None:
    """血債招募:謀殺過無辜者、尚未入會者,在睡夢中被黑暗兄弟會使者找上門。"""
    char = state.player
    if not brotherhood.should_recruit(char, gamedata):
        return
    ui.rule("夢中的訪客")
    ui.message("你自夢中驚醒 —— 床畔的暗影裡,一個兜帽身影端坐如石,聲音如墓中低語:", style="bold magenta")
    ui.message("「你奪人性命的手藝,夜母都看在眼裡。黑暗兄弟會……想請你入會。」", style="magenta")
    if ui.confirm("接受黑暗兄弟會的邀請、踏入暗影之中嗎?"):
        brotherhood.recruit(char)
        ui.message(f"「{brotherhood.SANCTUARY_PASSWORD_A}」—— 你已是兄弟會的『"
                   f"{brotherhood.rank_name(char, gamedata)}』。聖所之門,自此為你而開。",
                   style="bold green")
        ui.message("(在設有聖所的城市可找到『黑暗兄弟會』,接取與執行合約。)", style="grey70")
    else:
        brotherhood.decline_recruit(char)
        ui.message("兜帽身影微微頷首:「想清楚了,便來尋我們。聖所,設於海芬古與布魯瑪的暗處。」",
                   style="grey70")


def _prompt_mastery_choice(state: GameState, gamedata: GameData, node: dict) -> bool:
    """呈現單一里程碑節點的二選一。回傳 True=已選/已授予,False=玩家選擇稍後再決定。

    絕不在戰鬥中呼叫(run_battle 全域 patch ui.menu);只在升級畫面/回城安全點。
    """
    char = state.player
    opts = mastery._choosable_options(node)
    if not opts:
        return True
    if len(opts) == 1:                       # 退化節點:無真正選擇 → 直接授予,不打擾
        mastery.choose(char, gamedata, node["id"], opts[0]["opt_id"])
        ui.message(f"✦ 技能里程碑「{opts[0]['name']}」確立!", style="bold magenta")
        return True
    sk = gamedata.skill_name(node["skill"])
    _hint_once("mastery", "（技能練到門檻會解鎖「里程碑」二選一,永久強化該技能的玩法方向;"
               "完整說明見『人物 → 指南/圖鑑 📖 → 技能與里程碑』。)")
    ui.rule(f"技能里程碑 · {sk} {node['threshold']}")
    menu_opts = [(o["opt_id"], f"{o['name']}　{o['desc']}") for o in opts]
    choice = ui.menu("你已臻宗師之境 —— 擇一銘刻你的道(此選擇永久):", menu_opts, allow_back=True)
    if choice is None:                       # 稍後再選(留 pending,下次安全點再問)
        return False
    opt = mastery.choose(char, gamedata, node["id"], choice)
    if opt:
        ui.message(f"✦ 你選擇了「{opt['name']}」,此道已定。", style="bold magenta")
    return True


def _drain_mastery_choices(state: GameState, gamedata: GameData) -> None:
    """在安全互動點消化所有待決的里程碑二選一;玩家選擇稍後 → 本回合不再追問。"""
    for node in mastery.pending_choices(state.player, gamedata):
        if not _prompt_mastery_choice(state, gamedata, node):
            break


def action_level_up(state: GameState, gamedata: GameData) -> None:
    char = state.player
    if not char.can_level_up():
        ui.message("還不能升級 —— 多練些技能累積等級經驗吧。", style="yellow")
        return

    ui.rule(f"升級 → Lv {char.level + 1}")

    # 自由分配屬性點(逐點挑屬性,clamp 100;選到已滿的不耗點,重挑)。
    # R64:資源已純屬性驅動(endurance→生命·int→法力·str/wil/agi/end→體力)→ 無資源三選一,屬性點 4→5。
    points = formulas.LEVELUP_ATTRIBUTE_POINTS
    alloc: dict[str, int] = {}

    def _cur(a):   # 該屬性「含本次尚未送出的分配」的當前值
        return char.attr(a) + alloc.get(a, 0)

    ui.message(f"分配 {points} 點屬性(可集中或分散):", style="bold")
    remaining = points
    while remaining > 0:
        if all(_cur(a) >= formulas.ATTRIBUTE_CAP for a in formulas.ATTRIBUTES):
            break   # 八屬性全滿(極高等),無處可加
        opts = [(a, f"{formulas.ATTRIBUTE_NAMES[a]} {_cur(a)} — {formulas.ATTRIBUTE_FUNCTION[a]}"
                 + ("（已滿）" if _cur(a) >= formulas.ATTRIBUTE_CAP else ""))
                for a in formulas.ATTRIBUTES]
        a = ui.menu(f"剩 {remaining} 點 →", opts)
        if _cur(a) < formulas.ATTRIBUTE_CAP:
            alloc[a] = alloc.get(a, 0) + 1
            remaining -= 1

    summary = progression.apply_level_up(char, gamedata, alloc)
    ui.message(f"★ 升級!現在是 Lv {summary['level']}。", style="bold yellow")
    for a, g in summary["attr_gains"].items():
        ui.message(f"  {formulas.ATTRIBUTE_NAMES[a]} +{g}", style="green")
    ui.message("  三圍已回滿。", style="green")
    if summary["can_level_again"]:
        ui.message("  你還能再升一級!", style="yellow")
    _drain_mastery_choices(state, gamedata)   # 升級是「你成長了」的自然節拍 → 順勢二選一


def action_save(state: GameState) -> None:
    if _active_save is None:
        ui.message("尚無存檔槽位(請從主選單開始一趟冒險)。", style="grey70")
        return
    state.save(_active_save)
    ui.message("已存檔。", style="green")


# ======================================================================
# 戰鬥
# ======================================================================
def _choose_enemy_target(state: GameState, gamedata: GameData, enemies: list, allies: list,
                         last=None):
    """從存活敵人中選一個目標(僅一個時自動選)。R113:`last`=上次目標(存活則標「↻ 上次」);
    可「返回」→ 回 None(呼叫端退回行動選單,誤按攻擊不再鎖死)。"""
    alive = [e for e in enemies if combat.is_alive(e)]
    if len(alive) == 1:
        return alive[0]
    if ui._web is not None:        # web:重新顯示戰場(blocks 每幀清空),讓敵方卡片可點選目標
        ui.combat_status_group(state.player, allies, enemies, gamedata)
    opts = [(str(i), f"{e.name}（{int(e.health)}/{e.max_health}){'　↻ 上次' if e is last else ''}")
            for i, e in enumerate(alive)]
    pick = ui.menu("攻擊哪個目標?", opts, allow_back=True)
    return None if pick is None else alive[int(pick)]


def _choose_ally_target(state: GameState, gamedata: GameData, allies: list, spell_id: str | None = None, mounted: bool = False):
    """從存活同伴中選一個施放(無同伴回 None;僅一個時自動選)。供治療師援護法術。
    spell_id(R249):給了就在每個同伴後面標「補多少、會不會反擊」(聖療·振作;沒選 → 不標)。
    ⚠ 回 None 有兩義(無同伴/返回)—— 呼叫端把 None 當「不施放」處理即可,語意相容。"""
    living = [a for a in allies if combat.is_alive(a)]
    if not living:
        return None
    if len(living) == 1:
        return living[0]
    if ui._web is not None:
        ui.combat_status_group(state.player, allies, [], gamedata)
    opts = [(str(i), f"{a.name}（{int(a.health)}/{a.max_health})"
                     + (_heal_rally_suffix(state.player, a, gamedata, spell_id, mounted) if spell_id else ""))
            for i, a in enumerate(living)]
    pick = ui.menu("援護哪個同伴?", opts, allow_back=True)
    return None if pick is None else living[int(pick)]


def _has_standard(char) -> bool:
    """騎士是否已立戰旗(存 active_effects 的常駐 stance)。"""
    return any(e.get("kind") == "battle_standard" and e.get("turns", 0) > 0
               for e in getattr(char, "active_effects", []))


def _has_rally(char) -> bool:
    """口才是否已立戰陣號令(存 active_effects 的常駐 stance;鼓舞盟友增傷)。"""
    return any(e.get("kind") == "rally_banner" and e.get("turns", 0) > 0
               for e in getattr(char, "active_effects", []))


def _on_deathmark_cd(enemy) -> bool:
    """該敵是否在致命烙印冷卻中(防每回合重標)。"""
    return any(e.get("kind") == "deathmark_cd" and e.get("turns", 0) > 0
               for e in getattr(enemy, "active_effects", []))


def _triage_armed(char) -> bool:
    """治療師「戰地搶救」是否已武裝(下一道治療折扣;存 active_effects)。"""
    return any(e.get("kind") == "triage_ready" and e.get("turns", 0) > 0
               for e in getattr(char, "active_effects", []))


def _spell_token_suffix(char, gamedata: GameData, spell_id: str) -> str:
    """R106C 施法選單:召喚/復生法術的靈魂 token 花費後綴(非 token 法術回空字串;不足標『不足』)。
    can_cast 只看法力不看 token → 選單需另外標示,否則 token 法術看似可選卻在施法時被 token 閘擋。"""
    base = gamedata.spells[spell_id].get("effect", {}).get("token_cost", 0)
    if base <= 0:
        return ""
    tc = necromancy.spend_cost(char, base)
    return f" · 魂 {tc}{'(不足)' if getattr(char, 'soul_tokens', 0) < tc else ''}"


def _summon_slot_suffix(char, gamedata: GameData, spell_id: str, allies) -> str:
    """R203 施法選單:非亡者召喚法術的同場名額(場上 N/3)與「成為契僕(永駐)」預覽。
    取自與實際召喚同一個 `magic.summon_outcome` / `nonundead_summon_count`(預覽 = 實擲);非召喚 / 亡者法術回空字串。"""
    eff = gamedata.spells[spell_id].get("effect", {})
    if eff.get("kind") != "summon" or eff.get("undead"):
        return ""
    n = magic.nonundead_summon_count({"allies": list(allies or [])})
    if n >= formulas.SUMMON_FIELD_CAP:   # 名額已滿 → 實際施放會被拒,不預告契僕(審查 #3)
        return f" · 場上 {n}/{formulas.SUMMON_FIELD_CAP}〔已滿〕"
    return (f" · 場上 {n}/{formulas.SUMMON_FIELD_CAP}"
            + (" · 成為契僕(永駐)" if _summon_will_anchor(char, gamedata, spell_id, allies) else ""))


def _summon_will_anchor(char, gamedata: GameData, spell_id: str, allies) -> bool:
    """這道召喚法術現在施放會不會讓召喚物成為契僕(名額未滿 + `magic.summon_outcome` 判定;與實際召喚同一出處)。"""
    eff = gamedata.spells[spell_id].get("effect", {})
    if eff.get("kind") != "summon" or eff.get("undead"):
        return False
    battle = {"allies": list(allies or [])}
    if magic.nonundead_summon_count(battle) >= formulas.SUMMON_FIELD_CAP:
        return False
    return bool(magic.summon_outcome(char, gamedata, eff, battle)["anchor"])


def _spell_effect_text(char, gamedata: GameData, spell_id: str, allies) -> str:
    """施法選單的「作用」摘要:將成為契僕的召喚法術標「永駐」而非基礎回合數(審查 #3:舊版仍寫「(5 回合)」與同行「永駐」自相矛盾)。"""
    return ui.spell_effect_summary(gamedata, spell_id, anchor=_summon_will_anchor(char, gamedata, spell_id, allies))


def _heal_rally_note(player, who, gamedata: GameData, spell_id: str, mounted: bool = False) -> str:
    """R249 恢復 100「聖療·振作」:現在用這道單體治療補 `who`,實際補多少、會不會換到反擊。沒選里程碑 / 不是單體治療 → ""。
    補量走 `magic.heal_preview`、資格走 `combat.heal_rally_ready`,與結算同一個出處(預覽 = 實擲)。"""
    if who is None or magic.single_heal_target(player, gamedata, spell_id, who if who is not player else None) is not who:
        return ""
    need = combat.heal_rally_need(player, who, gamedata)
    if not need:
        return ""
    healed = magic.heal_preview(player, gamedata, spell_id, who, mounted)
    if combat.heal_rally_ready(player, who, healed, gamedata):
        tail = "會反擊"
    elif healed < need:
        tail = f"不會反擊(需補 {need})"
    else:                       # 補得夠多,但現在出不了手 → 說出原因(與 `heal_rally_ready` 同一組條件)
        why = "動彈不得" if magic.is_incapacitated(who) else "潛伏中" if combat.has_lurk(player) else "重擊蓄勢中"
        tail = f"不會反擊({why})"
    return f"補 {int(healed)} 血·{tail}"


def _heal_rally_suffix(player, who, gamedata: GameData, spell_id: str, mounted: bool = False) -> str:
    note = _heal_rally_note(player, who, gamedata, spell_id, mounted)
    return f" · {note}" if note else ""


def _sure_heal_target(player, gamedata: GameData, spell_id: str, allies):
    """在法術清單上就能確定這道治療會補到誰(清單用它標「會不會反擊」):援護術而場上只有一名同伴 → 牠(選了直接施放,不會再開選同伴的選單);
    有好幾名 → None(留給選同伴的選單逐一標);其餘 → 你。"""
    if gamedata.spells[spell_id]["target"] != "ally":
        return player
    living = combat.alive_list(allies or [])
    return living[0] if len(living) == 1 else None


def _sear_suffix(char, gamedata: GameData, spell_id: str) -> str:
    """R250 灼傷中:會補到自己的治療法術在選單上標「灼傷中」。選單的「作用」是法術基礎值 → 這句緊跟在它後面;
    再後面的「補 N 血」「當場癒合至多 N」是打折後的實際數字。"""
    eff = gamedata.spells[spell_id]["effect"]
    heals_me = gamedata.spells[spell_id]["target"] == "self" and (eff["kind"] == "heal" or magic.is_regen_spell(gamedata, spell_id))
    cut = 1.0 - magic.healing_received(char, 100) / 100
    return f" · 灼傷中,治療 −{ui.pct(cut)}%" if cut and (heals_me or eff["kind"] == "radiant") else ""


def _regen_mend_suffix(char, gamedata: GameData, spell_id: str) -> str:
    """R249 恢復 100「生生不息」:生機 / 生機共鳴的選單標「受擊當場癒合至多 N」(沒選 / 不是持續回復 → "")。"""
    amount = magic.mend_preview(char, gamedata, spell_id)
    return f" · 受擊當場癒合至多 {amount}" if amount else ""


def _bound_grip_suffix(char, gamedata: GameData, spell_id: str) -> str:
    """R204 施法選單:束縛兵刃握法衝突時標「需先卸下盾牌」(與實際施放共用 `magic.bound_conflict`;預覽 = 實擲)。"""
    return " · ⚠需先卸下盾牌" if magic.bound_conflict(char, gamedata, spell_id) else ""


def _quick_seal_suffix(char, gamedata: GameData, spell_id: str) -> str:
    """R203c 戰鬥施法選單:契印在手時,召喚系法術標「瞬發(不耗回合)」;R215 瞬發護體在手時,自我護盾法術同標。
    與實際施放共用 `combat.quick_seal_ready` / `combat.quick_ward_ready`(預覽 = 實擲);已用 / 未選 / 不符資格的法術回空字串
    (已用狀態由戰鬥卡片標籤「瞬發契印 / 瞬發護體 已用」呈現)。"""
    return (" · 瞬發(不耗回合)" if (combat.quick_seal_ready(char, gamedata, spell_id)
                                  or combat.quick_ward_ready(char, gamedata, spell_id)) else "")


def _repeat_cast_hint(player, gamedata: GameData, spell_id: str, heal_who=None, mounted: bool = False) -> str:
    """R218「↻ 再施」附註(預覽 = 實擲;零 rng、純讀):讓一鍵重複不再悄悄耗回合 / 悄悄換掉現有效果(R216 B4)。
    · 瞬發資格仍在手(契印 / 護體未用)→「瞬發·不耗回合」(與施法選單 `_quick_seal_suffix` 同一個閘);
    · 此法術本屬瞬發類、但本場那道免費額度已用掉(剛瞬發完再按 ↻ 的情形)→「耗回合」;
    · 施放會取代身上單槽舊效果(R211 護盾 / 灌注、R212 回復、結界、束縛兵刃;`magic.replaced_slot`,與戰報同源)→「取代原有 X」。
    · R249 聖療·振作:這一下補多少、會不會反擊(heal_who = 這次會補到的人);R250 灼傷中:會補到自己的治療打幾折。
    都不適用 → 空字串(標籤逐字同舊)。"""
    parts = []
    if combat.quick_seal_ready(player, gamedata, spell_id) or combat.quick_ward_ready(player, gamedata, spell_id):
        parts.append("瞬發·不耗回合")
    elif ((gamedata.spells[spell_id].get("school") == "conjuration" and combat.quick_seal_status(player, gamedata) == "spent")
          or (combat.is_self_shield_spell(gamedata, spell_id) and combat.quick_ward_status(player, gamedata) == "spent")):
        parts.append("耗回合")
    old = magic.replaced_slot(player, gamedata, spell_id)
    if old:
        parts.append(f"取代原有{old}")
    if heal_who is player and (sear := _sear_suffix(player, gamedata, spell_id)):
        parts.append(sear.removeprefix(" · "))
    if note := _heal_rally_note(player, heal_who, gamedata, spell_id, mounted):
        parts.append(note)
    return "·".join(parts)


def _repeat_smite_pool(gamedata: GameData, enemies: list, last: dict) -> list:
    """上次是「用治療術灼燒不死」(對自己的法術卻記了目標)→ 按「↻ 再施」這次能灼的對象(標籤與出手共用同一個判斷):
    原目標還在場 → 只有牠;已經倒下 → 場上其他不死(好幾隻就重選);上次是補自己、或場上已經沒有不死 → [] = 這次是補自己。"""
    tgt = last.get("target")
    if tgt is None:
        return []
    alive = combat.alive_list(enemies)
    return [e for e in alive if e is tgt] or [e for e in alive if magic._is_undead(e, gamedata)]


def _windup_numbers(spec: dict) -> str:
    """重擊的數字(R247;舉起與揮下兩個選項共用,取自與結算相同的 `combat.windup_spec`)。"""
    return f"當下 {ui.pct(spec['factor'])}% 傷害,另外 {ui.pct(spec['trauma'])}% 化成震傷分 {spec['trauma_turns']} 回合發作"


def _windup_chip(spec: dict) -> str:
    """按鈕上直接看得到的短字(完整說明在提示裡,觸控裝置看不到)。"""
    return f"{ui.pct(spec['factor'])}%+震傷{ui.pct(spec['trauma'])}%"


def _repeat_swing(player, gamedata: GameData, enemies: list, last: dict) -> str:
    """上次是攻擊 / 橫掃時,「↻ 再次」這回合實際會做什麼:sweep / heavy / attack(標籤、先機警示、出手三處共用;R245)。"""
    if last["type"] == "sweep" and combat.sweep_ready(player, enemies, gamedata):   # 只剩一敵時掃不成 → 退回再攻
        return "sweep"
    return "heavy" if combat.is_winding(player, gamedata) else "attack"


def _repeat_option(player, gamedata: GameData, enemies: list, allies: list, mem, mounted: bool = False) -> str | None:
    """R113「↻ 再次」選項標籤:上次動作(attack/cast)當下仍可行才提供;否則 None。
    目標死亡不擋(選了會重開目標選單;僅剩一敵時自動選之,標籤如實顯示其名);
    cast 需仍 can_cast;援護型法術需仍有存活同伴(否則 repeat 置頂=一鍵保證浪費回合)。
    R218:施法標籤可帶附註(瞬發 / 耗回合 / 取代原有 X,見 `_repeat_cast_hint`)—— 併進同一組括號,`_split_combat_label` 拆成 chip。"""
    last = (mem or {}).get("last")
    if not last:
        return None

    def _enemy_where(prefix: str, extra: str = "") -> str:
        tgt = mem.get("target")
        alive = [e for e in enemies if combat.is_alive(e)]
        if tgt is not None and combat.is_alive(tgt):
            who = tgt.name
        elif len(alive) == 1:
            who = alive[0].name
        else:
            return f"（重選目標{'·' + extra if extra else ''})"
        return f"{prefix}{who}" + (f"（{extra})" if extra else "")

    if last["type"] in ("attack", "sweep"):
        verb = {"sweep": "再掃", "heavy": "揮下重擊", "attack": "再攻"}[_repeat_swing(player, gamedata, enemies, last)]
        return f"↻ {verb}{_enemy_where(':')}"
    if last["type"] == "cast":
        sid = last["spell_id"]
        if sid not in player.spells or not magic.can_cast(player, gamedata, sid) or combat.casting_locked(player, gamedata):
            return None   # R220:雙手重盾姿態中結不了印 → 不給「↻ 再施」(否則置頂一鍵 = 保證失敗)
        name = gamedata.spells[sid]["name"]
        tk = gamedata.spells[sid]["target"]

        def _cast_label(who, *notes) -> str:
            """who = 這次會落在誰身上("" = 沒有歧義,不寫);notes 併進同一組括號。
            🔴 網頁按鈕只露出括號前面的字(括號內收進 ⓘ 提示)→ 打誰 / 補誰一定要寫在 who,不能只放 notes。"""
            inside = "·".join(n for n in notes if n)
            return f"↻ 再施:{name}" + (f"→{who}" if who else "") + (f"（{inside})" if inside else "")

        if tk == "enemy":
            return f"↻ 再施:{name}{_enemy_where('→', _repeat_cast_hint(player, gamedata, sid, None, mounted))}"
        if tk == "ally":                     # 重施會補到誰:上次那位(還在場);不在了而只剩一名 → 就是牠(與出手同一條規則)
            living, la = combat.alive_list(allies), mem.get("ally")
            if not living:
                return None   # 無存活同伴 → 援護必然落空,不給 repeat(手動路徑仍可選=舊語意)
            who = next((a for a in living if a is la), None) or (living[0] if len(living) == 1 else None)
            return _cast_label(who.name if who else "", "" if who else "重選同伴", _repeat_cast_hint(player, gamedata, sid, who, mounted))
        smite = _repeat_smite_pool(gamedata, enemies, last)
        if smite:                            # 上次是用治療灼燒不死 → 這次也是打牠,不是補自己(低血時一定要看得出來)
            who, note = (smite[0].name, "灼燒不死") if len(smite) == 1 else ("不死", "重選目標")
            return _cast_label(who, note, _repeat_cast_hint(player, gamedata, sid, None, mounted))
        # 這道治療也能灼燒不死:上次就是灼燒(已無不死可灼)、或場上有不死 → 明說這次是補自己
        unsure = gamedata.spells[sid].get("smite_undead") and (
            last.get("target") is not None or any(magic._is_undead(e, gamedata) for e in combat.alive_list(enemies)))
        return _cast_label("自己" if unsure else "", _repeat_cast_hint(player, gamedata, sid, player, mounted))
    return None


# D2:戰鬥動作分桶(scannable);grouped_menu 連續編號、回同 key → 下方 dispatch 完全不變。
_COMBAT_BUCKETS = {
    "repeat": "攻擊", "attack": "攻擊", "aimed": "攻擊", "crippling": "攻擊",
    "skirmish": "攻擊", "volley": "攻擊", "phantom_flurry": "攻擊", "reckless": "攻擊", "release": "攻擊", "sweep": "攻擊", "windup": "攻擊", "throat_cut": "攻擊", "charge": "攻擊", "skirmish_ride": "攻擊",
    "cast": "威能·戰技", "power": "威能·戰技", "racial_power": "威能·戰技",
    "standard": "威能·戰技", "rally": "威能·戰技", "vampire_charm": "威能·戰技", "deathmark": "威能·戰技",
    "guard": "架式", "wall": "架式",
    "vanish": "應變", "item": "應變", "coat": "應變", "rest": "應變",
    "leave": "脫戰", "flee": "脫戰",
}
_COMBAT_BUCKET_ORDER = ["攻擊", "威能·戰技", "架式", "應變", "脫戰"]


def _split_combat_label(label: str):
    """R164 戰鬥動作標籤拆解:「動作詞（效果)」→ (動作詞, 可見效果 chip, 完整原標籤 note)。
    括號內每一段都會進 chip；「不閃避/攻擊變緩/護同袍」和數值同樣是決策資訊，不能只藏在 hover。
    無括號標籤(施法/逃跑/↻ 再攻:X)→ 原樣當動作詞、無 chip、無 note。全形/半形括號皆可拆。"""
    lefts = [i for i in (label.find("（"), label.find("(")) if i >= 0]
    if not lefts or not (label.endswith(")") or label.endswith("）")):
        return label, [], ""
    verb = label[:min(lefts)].strip()
    inner = label[min(lefts) + 1:-1]
    segs = [s.strip() for s in inner.replace("，", "·").replace(",", "·").split("·") if s.strip()]
    details = ["".join(s.split()) for s in segs]
    chips = [{"text": "·".join(details)}] if details else []
    return verb, chips, label


def _combat_option(key: str, label: str, visible_detail: str | None = None):
    """建立 Web 可掃讀、終端仍可還原完整標籤的戰鬥選項。"""
    verb, chips, note = _split_combat_label(label)
    if visible_detail is not None:
        chips = [{"text": visible_detail.strip()}] if visible_detail.strip() else []
    meta = {}
    if chips:
        meta["chips"] = chips
    if note:
        meta["note"] = note
    return (key, verb, meta) if meta else (key, verb)


def _flag_lost_opening(option: tuple, opening: bool) -> tuple:
    """不吃偷襲倍率的戰技:握有偷襲先機時加一枚紅色警示 —— 選了它,先機照樣被這個動作用掉。沒有先機 → 原樣返回。"""
    if not opening:
        return option
    key, label, *rest = option
    meta = dict(rest[0]) if rest else {}
    meta["chips"] = list(meta.get("chips", [])) + [{"text": "⚠放掉偷襲先機", "tone": "red"}]
    return (key, label, meta)


def _grouped_combat_menu(opts: list) -> str:
    """把扁平的戰鬥動作選單依類別分桶顯示(可掃視);未知 key 落「其他」桶(防呆)。
    grouped_menu 連續編號 + 回選中 key → 呼叫端 dispatch 完全不變(repeat 在「攻擊」桶首=編號 1,守 R113 置頂)。
    **分桶純 web 呈現**:無 web backend(終端/測試)退回扁平 `ui.menu`(回同 key、原樣完整標籤)→ 既有 combat 測試零改。
    2-tuple 舊選項自動拆出完整可見效果；3-tuple 已由 `_combat_option` 提供精簡效果與完整 note。"""
    if ui._web is None:
        flat = [(o[0], o[2].get("note", o[1])) if len(o) > 2 else (o[0], o[1]) for o in opts]
        return ui.menu("你的回合", flat)
    buckets: dict[str, list] = {}
    for opt in opts:
        k, lbl = opt[0], opt[1]
        if len(opt) > 2:
            verb, meta = lbl, dict(opt[2])
        else:
            verb, chips, note = _split_combat_label(lbl)
            meta = {}
            if chips:
                meta["chips"] = chips
            if note:
                meta["note"] = note
        buckets.setdefault(_COMBAT_BUCKETS.get(k, "其他"), []).append((k, verb, meta) if meta else (k, verb))
    groups = [(g, buckets[g]) for g in _COMBAT_BUCKET_ORDER if buckets.get(g)]
    if buckets.get("其他"):
        groups.append(("其他", buckets["其他"]))
    return ui.grouped_menu("你的回合", groups)


def _choose_combat_action(state: GameState, gamedata: GameData, enemies: list, allies: list,
                          vanish_used: int = 0, mounted: bool = False, first_round: bool = False,
                          charm_used: bool = False, mem: dict | None = None):
    """回傳玩家本回合的行動 dict:{type, spell_id?, target?}。

    mounted/first_round:野外騎乘遭遇的第一回合 → 開放坐騎戰技(戰馬衝鋒 / 獵馬騎射)。
    mem(R113 戰鬥記憶,run_battle 持有):{"last": 上次動作, "target": 上次敵目標, "ally": 上次援護對象}
    → 選單頂「↻ 再次」一鍵重複、目標選單標「上次」;目標選單可返回(誤按不鎖死)。
    超重修正:mem 另帶 "opening"(本回合是否握有偷襲先機;run_battle 每回合重寫,直接呼叫沒給 = False)→ 搏命連斬標籤警示。
    """
    player = state.player

    def _fx(base):   # R233:固定耗體乘超重(閘 / 標籤 / 扣除同一個整數;`encumbrance.scaled_fatigue` 單一出處)
        return encumbrance.scaled_fatigue(player, gamedata, base)

    def _back():   # 目標選單「返回」→ 退回行動選單(保留 vanish/charm 等場內狀態)
        return _choose_combat_action(state, gamedata, enemies, allies, vanish_used,
                                     mounted, first_round, charm_used, mem)

    # 每次進入(含子選單「返回」遞迴)都重顯戰場 → 動作選單恆見敵情(web 每幀清空重繪)。
    ui.combat_status_group(player, allies, enemies, gamedata)
    if getattr(player, "beast_form", False):     # 獸形:爪擊 /(達階)恫嚇之嚎 / 變回人形 / 逃跑
        opts = [("attack", f"獸爪猛擊（{combat.effective_weapon_name(player, gamedata)})")]
        if lycanthropy.can_howl(player, state) and player.fatigue >= _fx(lycanthropy.HOWL_FATIGUE):
            opts.append(("howl", f"恫嚇之嚎（懼敵 · 耗 {_fx(lycanthropy.HOWL_FATIGUE)} 體力)"))
        opts += [("revert", "變回人形"), ("flee", "逃跑")]
        choice = ui.menu("你的回合(獸形)", opts)
        if choice == "attack":
            tgt = _choose_enemy_target(state, gamedata, enemies, allies, last=(mem or {}).get("target"))
            if tgt is None:
                return _back()
            return {"type": "attack", "target": tgt}
        return {"type": choice}
    _gs = inventory.is_great_shield(gamedata, player.equipped.get("shield"))
    _weapon_name = combat.effective_weapon_name(player, gamedata)
    _attack_detail = _weapon_name + ("·盾擊" if _gs else "")
    _opening = bool((mem or {}).get("opening"))        # 本回合握有偷襲先機:不吃偷襲的戰技要警示「會白白放掉」
    _lost = "〔你握有偷襲先機,選這招會白白放掉〕" if _opening else ""
    if combat.is_winding(player, gamedata):   # R245 已蓄力:這一次「攻擊」就是重擊 → 如實改名(與 run_battle 分派共用同一個判定)
        _wspec = combat.windup_spec(player, gamedata)
        opts = [_flag_lost_opening(_combat_option("attack", f"揮下重擊（{_weapon_name} · {_windup_numbers(_wspec)} · 不吃偷襲{_lost})",
                                                  f"{_weapon_name}·{_windup_chip(_wspec)}"), _opening)]
    else:
        opts = [_combat_option("attack", f"攻擊（{_weapon_name}{' · 盾擊' if _gs else ''})", _attack_detail)]
    _rep = _repeat_option(player, gamedata, enemies, allies, mem, mounted)   # R113:一鍵重複上次動作(置頂)
    if _rep is not None:
        again = ("repeat", _rep)
        if _opening and mem["last"]["type"] in ("attack", "sweep") and _repeat_swing(player, gamedata, enemies, mem["last"]) != "attack":
            again = _flag_lost_opening(_combat_option("repeat", f"{_rep}（{_lost.strip('〔〕')})", ""), True)   # 置頂的一鍵重複也要警示(R245 審查)
        opts.insert(0, again)
    # R242 踏影·潛伏:潛伏中,喝藥 / 塗毒 / 自身或友方目標的法術是「安靜動作」(維持潛伏、不丟偷襲先機),選單把維持機率與維持費標在選項上
    # (預覽 = 實擲:機率走 combat.lurk_hold_chance、維持費走 combat.lurk_spec,與 run_battle 的維持檢定 / 扣體同一個出處)。
    _lurk_on = combat.has_lurk(player) and bool(combat.lurk_spec(player, gamedata))
    _lurk_tag = ""
    if _lurk_on:
        _lurk_up = combat.lurk_spec(player, gamedata)["upkeep"]
        _lurk_low = player.fatigue < _lurk_up
        if _lurk_low:   # 審查 F3:付不起維持費 → 選了不擲維持、潛伏直接結束(不扣剩餘體力);標籤如實說,不再標一個不會發生的機率
            _lurk_tag = f"體力不足(需{_lurk_up})·潛伏將結束"
        else:
            _lurk_tag = (f"潛伏維持{ui.pct(combat.lurk_hold_chance(player, len([e for e in enemies if combat.is_alive(e)])))}%"
                         f"·耗{_lurk_up}體")
    castable = _combat_castable(player, gamedata)   # R121 靈視/靈識僅地城揭露·排除;R204 握法衝突的束縛兵刃不列
    if any(magic.bound_conflict(player, gamedata, s) for s in player.spells):
        _hint_once("bound_grip", "（束縛兵刃的握法:雙手形〔束縛巨劍 / 戰斧〕不能與盾同持,雙手重盾下任何束縛兵刃都凝不出 —— 戰前先卸下盾牌。)")
    if castable and not player.beast_form:   # R144 現實邏輯:巨狼之爪無法結印施法
        if combat.casting_locked(player, gamedata):   # R220:雙手重盾姿態 → 仍列出但標「鎖定」(選了只會告知原因、不耗回合;與 magic.cast 的閘同一個判定)
            opts.append(("cast", "施法（鎖定 · 先收起格擋姿態)"))
        elif _lurk_on:
            _cast_note = "" if _lurk_low else " · 僅療傷 / 護盾 / 增益 / 召喚類法術不現身"   # 審查 F2:無戰鬥效果的法術(隱形 / 羽落…)與對敵法術都會現身
            opts.append(_combat_option("cast", f"施法（{_lurk_tag.replace('·', ' · ')}{_cast_note})",
                                       f"{_lurk_tag}" + ("" if _lurk_low else "·僅增益類不現身")))   # R242:機率與維持費同時寫進完整標籤 → 終端退路與測試讀得到
        else:
            opts.append(("cast", "施法"))
    if powers.usable_in(player, state, gamedata, "combat"):
        pid = powers.power_id(player, gamedata)
        if pid == "beast_form":
            opts.append(_combat_option("power", "🐺 獸化變身（化身嗜血巨狼)", "嗜血巨狼"))
        else:
            plabel = "吸血之力" if player.is_vampire else "星座之力"
            _power_name = powers.power_def(pid)["name"]
            opts.append(_combat_option("power", f"{plabel}({_power_name})", _power_name))
    # 種族之力(R61):與星座威能槽不相交的第二槽 —— 戰系種族每日一招。控場威能須有合類存活敵才提供。
    if powers.racial_available(player, state, gamedata, "combat"):
        rpid = powers.racial_power_id(player, gamedata)
        if "control" not in powers.racial_def(rpid)["effect"] or powers.racial_combat_targets(rpid, enemies, gamedata):
            _racial_name = powers.racial_def(rpid)["name"]
            opts.append(_combat_option("racial_power", f"🐾 種族之力（{_racial_name})", _racial_name))
    if (not inventory.is_dual_wielding(player, gamedata)
            and not inventory.is_two_handed(gamedata, player.weapon)):   # 雙持/雙手武器占雙手 → 不能格擋
        if combat.has_guard_stance(player):
            opts.append(_combat_option("guard", "收起格擋姿態（恢復全力攻擊)", "恢復全力攻擊"))   # R137:取代整回合格擋動作(純減傷·不碰命中)
        elif inventory.is_great_shield(gamedata, player.equipped.get("shield")):
            _gp, _ge = ui.guard_stance_numbers(player, gamedata)   # R200:與實擲 _guard_stance_factor 同一出處(含斯丹達爾之佑與總夾 0.60);R138b 元素 ≤ 物理
            _guard_detail = f"攻擊變緩·卸力-{_gp}%·元素-{_ge}%·回氣+{formulas.GREAT_SHIELD_BUNKER_FATIGUE}/回"
            _guard_lock = " · 架著無法施法" if player.spells and not player.beast_form else ""   # R220:會施法的人立架前就看得到代價(無法施法者不顯示)
            opts.append(_combat_option("guard", f"重盾掩體（攻擊變緩 · 卸力-{_gp}% · 元素-{_ge}% · 回氣+{formulas.GREAT_SHIELD_BUNKER_FATIGUE}/回{_guard_lock})",
                                       _guard_detail + _guard_lock.replace(" · ", "·")))   # R138 可見性:持重盾時姿態效果直接標在選項上
        else:
            opts.append(_combat_option("guard", "格擋姿態（攻擊變緩 · 舉盾卸力減傷)", "攻擊變緩·舉盾卸力"))
    vcap = combat.vanish_cap(player, gamedata)
    if combat.can_vanish(player, gamedata) and vanish_used < vcap:
        n_alive = len([e for e in enemies if combat.is_alive(e)])
        pct = ui.pct(combat.vanish_chance(player, n_alive, vanish_used, gamedata))
        left = "∞" if vcap >= 99 else (vcap - vanish_used)
        # R71:隱遁不再閃避(敵照常攻擊)→ 純重獲偷襲先機;標籤如實說明
        _vn_lurk = combat.lurk_can_enter(player, enemies, gamedata)   # R242:選了踏影·潛伏且無 solo 首領 → 成功後可潛伏
        if combat.has_lurk(player):    # 已在潛伏:成功 = 延續潛伏;失敗 = 連潛伏與先機一起丟(標籤如實警示)
            _vn_tail, _vn_chip = "·潛伏中:失敗會失去潛伏與先機", "·潛伏中失敗失先機"
        elif _vn_lurk:
            _vn_tail = _vn_chip = "·成功可潛伏"
        else:
            _vn_tail = _vn_chip = ""
        opts.append(_combat_option("vanish", f"隱遁再襲（重獲偷襲·不閃避·成功率 {pct}%,剩 {left} 次{_vn_tail})",
                                   f"偷襲·不閃避·{pct}%·剩{left}次{_vn_chip}"))
    # 弓手「散兵」武技:持弓 + 選了對應 marksman 里程碑才開放(瞄準射 75 / 牽制射 50 / 散兵走位 50)
    # —— 不再「裝備弓即免費全給」;散兵走位選了即可用(解鎖自帶,不再要 sneak 隱遁),仍受每場 vanish 次數上限。
    if (gamedata.item(player.weapon).get("archetype") == "bow"
            and not getattr(player, "beast_form", False)):
        if mastery.has_bow_technique(player, gamedata, "aimed"):
            opts.append(_combat_option("aimed", "瞄準射（蓄力強擊 · 額外耗體)", "強擊·額外耗體"))
        if mastery.has_bow_technique(player, gamedata, "crippling"):
            opts.append(_combat_option("crippling", "牽制射（削弱目標攻勢)", "削弱攻勢"))
        if mastery.has_bow_technique(player, gamedata, "skirmish") and vanish_used < vcap:
            _sk_lurk = combat.lurk_can_enter(player, enemies, gamedata)   # R242:散兵走位的隱遁成功也能進潛伏 → 標籤同隱遁選項如實說明
            opts.append(_combat_option("skirmish", f"散兵走位（射一箭後遁走{'·成功可潛伏' if _sk_lurk else ''})",
                                       f"射後遁走{'·成功可潛伏' if _sk_lurk else ''}"))
        if mastery.has_bow_technique(player, gamedata, "volley") and sum(1 for e in enemies if combat.is_alive(e)) >= 2:
            _vp = ui.pct(formulas.VOLLEY_DAMAGE_FACTOR)      # R200:取自常數,不再寫死 60%
            opts.append(_combat_option("volley", f"箭雨（齊射全體 {_vp}% 傷害 · 倍耗體)", f"全體{_vp}%·倍耗體"))   # R136:單敵時無意義 → 不顯示
    # R186 幻影步(輕甲 100):殘影達門檻 → 殘影連襲(耗盡殘影,每層連斬當下最低血敵一記;只耗一次攻擊體力)
    # —— 開放條件走 combat.afterimage_ready(與 sim 共用同一個閘);獸形無武器連斬 → 不開放。
    if (combat.afterimage_ready(player, gamedata, sum(1 for e in enemies if combat.is_alive(e)))
            and not getattr(player, "beast_form", False)):
        _ai_n = combat.afterimage_stacks(player)
        _ai_k = combat.phantom_flurry_strikes(player, gamedata)      # 實際出手記數(氣勢不足時 < 層數)
        _ai_m = combat.momentum(player, gamedata)
        _ai_pct = ui.pct(mastery.afterimage(player, gamedata)["strike_factor"])
        if combat.momentum_enabled(player, gamedata):                # R187 氣勢:第一擊免費、其餘每記耗 1 點(選單如實標示成本)
            opts.append(_combat_option("phantom_flurry",
                                       f"殘影連襲（耗盡 {_ai_n} 層殘影 · 連擊最低血敵 {_ai_k} 記 · 第 2 記起每記耗 1 氣勢〔現有 {_ai_m}〕 · 各 {_ai_pct}% 傷害)",
                                       f"{_ai_k}擊·耗氣勢{max(0, _ai_k - 1)}/{_ai_m}·各{_ai_pct}%"))
        else:
            opts.append(_combat_option("phantom_flurry",
                                       f"殘影連襲（耗盡 {_ai_n} 層殘影 · 連擊最低血敵 · 各 {_ai_pct}% 傷害)",
                                       f"{_ai_n}層·連擊最低血·各{_ai_pct}%"))
    # R191 搏命連斬(刀劍 100 savage):主動戰技 —— 同一目標連斬,目標沒倒下會趁隙還擊 + 額外耗體。
    # 開放條件走 combat.reckless_ready(與 sim 共用同一個閘);🔴 永不吃偷襲倍率(標籤如實告知)。
    if combat.reckless_ready(player, gamedata):
        _rk = combat.reckless_spec(player, gamedata)
        _rk_pct = int(round(_rk["factor"] * 100))
        # 超重修正(使用者「R191 待決 ③ 選 B」):握有偷襲先機時選搏命 = 先機照樣被這個動作用掉(行動後 opening 重置),卻吃不到偷襲倍率 →
        # 標籤與可見 chip 都警示「會放掉先機」(紅色 chip),仍可選;沒有先機時逐字同舊。
        _rk_open = bool((mem or {}).get("opening"))
        _rk_warn = "〔你握有偷襲先機,選這招會白白放掉〕" if _rk_open else ""
        _rk_opt = _combat_option("reckless",
                                 f"搏命連斬（同一目標連斬 {_rk['strikes']} 記 · 第 2 記起 {_rk_pct}% · 不吃偷襲{_rk_warn} · "
                                 f"目標沒倒下會立刻還擊一記 · 還擊時你的閃避與格擋卸力不計 · 額外耗 {_rk['fatigue']} 體力)",
                                 f"{_rk['strikes']}連斬·{_rk_pct}%·耗{_rk['fatigue']}體·會還擊")   # 最大代價(還擊)放進可見 chip,不只藏 hover(R164)
        opts.append(_flag_lost_opening(_rk_opt, _rk_open))
    # R245 鈍器 100:橫掃 / 蓄力重擊。開放條件走 combat.sweep_ready / windup_ready(與 sim 共用同一個閘);🔴 永不吃偷襲倍率。
    if combat.sweep_ready(player, enemies, gamedata):
        _sw = combat.sweep_spec(player, gamedata)
        _sw_pct = ui.pct(_sw["factor"])
        _sw_n = min(_sw["side"], sum(1 for e in enemies if combat.is_alive(e)) - 1)
        opts.append(_flag_lost_opening(
            _combat_option("sweep", f"橫掃（主目標完整一擊 · 旁邊生命最低的 {_sw_n} 名{'各' if _sw_n > 1 else ''}受 {_sw_pct}% 傷害 · 不吃偷襲{_lost})",
                           f"主目標全傷·旁及{_sw_n}名各{_sw_pct}%"), _opening))
    if combat.windup_ready(player, gamedata):
        _wu = combat.windup_spec(player, gamedata)
        opts.append(_flag_lost_opening(
            _combat_option("windup", f"蓄力重擊（這回合舉起武器 · 下一次攻擊{_windup_numbers(_wu)} · 舉著時照樣挨打 · "
                                     f"不吃偷襲{_lost} · 耗 {_wu['fatigue']} 體力)",
                           f"下一擊{_windup_chip(_wu)}·耗{_wu['fatigue']}體"), _opening))
    # R193 崩勁釋放(徒手 100 transcend_fist):主動戰技 —— 把目標累積的失衡層一口氣釋放成一記重擊。
    # 開放條件走 combat.release_ready(與 sim 共用同一個閘:任一存活敵失衡達門檻);🔴 永不吃偷襲倍率。
    _rl = combat.release_spec(player, gamedata)
    if _rl and any(combat.release_ready(player, e, gamedata) for e in enemies):
        _rl_pct = int(round(_rl["per_stack"] * 100))
        opts.append(_combat_option("release",
                                   f"崩勁（釋放目標全部失衡層數 · 一記重擊 每層 +{_rl_pct}% 傷害 · 需目標失衡達 {_rl['min_stacks']} 層 · "
                                   f"不吃偷襲 · 命中後踉蹌(滿層時有機會改為擊倒),層數歸零(落空保留) · 額外耗 {_rl['fatigue']} 體力)",
                                   f"失衡≥{_rl['min_stacks']}層·每層+{_rl_pct}%·耗{_rl['fatigue']}體"))
    # R242 影刃·割喉(sneak_100 shadowblade):主動戰技 —— 對帶著踉蹌 + 流血的目標割喉(非首領血量 ≤ 門檻 → 處決;solo 首領 → 再劃一刀)。
    # 開放條件走 combat.throat_cut_mode(與實擲、sim 共用同一個判定 → 預覽 = 實擲)。
    _tc = combat.throat_cut_spec(player, gamedata)
    if _tc and any(combat.throat_cut_mode(player, e, gamedata) for e in enemies):
        _tc_pct = int(round(_tc["hp_frac"] * 100))
        opts.append(_combat_option("throat_cut",
                                   f"🗡 割喉（對踉蹌 + 流血的目標 · 非首領血量 ≤ {_tc_pct}% 當場處決 · solo 首領改為再劃一刀 · 耗 {_tc['fatigue']} 體力)",
                                   f"處決≤{_tc_pct}%血·首領再劃一刀·耗{_tc['fatigue']}體"))
    # 坐騎戰技(僅野外騎乘遭遇的第一回合;戰馬+近戰=衝鋒、獵馬+弓=騎射)
    if mounted and first_round and mounts.can_charge(player, gamedata, True):
        opts.append(_combat_option("charge", "🐎 衝鋒（坐騎開場突擊 · 長槍藉馬勢洞穿)", "開場突擊·長槍加成"))
    if mounted and first_round and mounts.can_skirmish_ride(player, gamedata, True):
        opts.append(_combat_option("skirmish_ride", "🏹 騎射（馬背放箭 · 大幅提升閃避)", "馬背放箭·閃避↑"))
    # 戰士「盾牆」:持盾 + 格擋達門檻 → 立/撤防禦架勢(前向減傷 + 嘲諷 + 護同袍 · 耗體力)
    if (player.equipped.get("shield") and player.base_skill("block") >= SHIELD_WALL_BLOCK_GATE
            and not inventory.is_dual_wielding(player, gamedata)
            and not inventory.is_two_handed(gamedata, player.weapon)):   # 雙手武器無盾 → 自然無盾牆(舊存檔保險)
        if combat.has_shield_wall(player):
            opts.append(("wall", "撤下盾牆"))
        elif player.fatigue > _fx(SHIELD_WALL_UPKEEP):   # 須有體力維持 → 體力耗盡後不可免費再立(盾牆是有限防禦資源,堵 fatigue-0 永久免費坦);R233:維持量乘超重
            opts.append(_combat_option("wall", "🛡 立盾牆（減傷·嘲諷·護同袍 · 每回合耗體)",
                                       f"減傷·嘲諷·護同袍·每回合耗{_fx(SHIELD_WALL_UPKEEP)}體"))
    # 騎士「戰旗」:幻術達門檻 → 立戰旗(全隊不需重施的增傷光環 + 自身護甲);已立則不重複
    if (player.base_skill("illusion") >= STANDARD_ILLUSION_GATE and not _has_standard(player)
            and player.magicka >= STANDARD_COST_MAGICKA
            and player.fatigue >= _fx(STANDARD_COST_FATIGUE)):   # R237:標籤與實扣都耗體力,閘也要比(原只比法力 → 體力不足時短付被 max(0) 吞掉;同號令 / 魅惑凝視 / 致命烙印)
        opts.append(_combat_option("standard", "🚩 立戰旗（鼓舞全隊增傷 · 耗魔體)",
                                   f"全隊增傷·耗{STANDARD_COST_MAGICKA}魔/{_fx(STANDARD_COST_FATIGUE)}體"))
    # 口才「戰陣號令」:選了里程碑 + 體力足 → 立號令(全隊增傷光環;純耗體不耗魔);已立則不重複
    if (mastery.has_rally(player, gamedata) and not _has_rally(player)
            and player.fatigue >= _fx(RALLY_FATIGUE)):
        opts.append(_combat_option("rally", "📣 號令（鼓舞全隊增傷 · 耗體)", f"全隊增傷·耗{_fx(RALLY_FATIGUE)}體"))
    # 吸血鬼「魅惑凝視」:轉化後 + 體力足 + 本場未用 → 迷惑一敵使其恐懼不進攻(每場一次;R56)
    if (vampirism.is_vampire(player) and not charm_used
            and player.fatigue >= _fx(VAMPIRE_CHARM_FATIGUE)
            and any(combat.is_alive(e) for e in enemies)):
        opts.append(_combat_option("vampire_charm", f"🩸 魅惑凝視（迷惑一敵 · 使其恐懼不進攻 · 耗 {_fx(VAMPIRE_CHARM_FATIGUE)} 體力)",
                                   f"恐懼一敵·耗{_fx(VAMPIRE_CHARM_FATIGUE)}體"))
    # 刺客「致命烙印」:選了里程碑 + 潛行達門檻 + 體力足 → 標記一敵(後續近戰破甲)
    _dm = mastery.deathmark(player, gamedata)
    if (_dm and player.base_skill("sneak") >= _dm.get("sneak_gate", 50)
            and player.fatigue >= _fx(_dm.get("fatigue_cost", 15))
            and any(combat.is_alive(e) and not combat._has_deathmark(e)
                    and not _on_deathmark_cd(e) for e in enemies)):
        _deathmark_cost = _fx(_dm.get("fatigue_cost", 15))
        opts.append(_combat_option("deathmark", f"🔪 致命烙印（標記一敵 · 耗 {_deathmark_cost} 體力)",
                                   f"標記一敵·耗{_deathmark_cost}體"))
    # R104 幻術安撫:全體存活敵皆被安撫 → 從容脫戰(免逃跑檢定)
    _alive_calm = [e for e in enemies if combat.is_alive(e)]
    if _alive_calm and all(magic.is_calm(e) for e in _alive_calm):
        opts.append(_combat_option("leave", "🕊 從容離去（敵意已全平息 · 安然脫身)", "安全脫戰"))
    # R126 戰鬥中用藥(耗一回合):持有消耗品時提供 —— 治療/續資源/淨疾/限時強化(use_item 全支援)
    if any(gamedata.item(s["id"]).get("kind") == "potion" for s in player.inventory):
        opts.append(_combat_option("item", "🧪 用藥（喝下藥水 · 耗一回合" + (f" · {_lurk_tag.replace('·', ' · ')}" if _lurk_on else "") + ")",
                                   "喝藥·耗1回合" + (f"·{_lurk_tag}" if _lurk_on else "")))
    # R242 潛伏專屬:戰鬥內塗毒(原本只有備戰階段有;複用 inventory.coat_weapon)。只在潛伏中開放,耗一個潛伏回合。
    if (_lurk_on and player.weapon != "fists"
            and any(gamedata.item(s["id"]).get("kind") == "poison" for s in player.inventory)):
        opts.append(_combat_option("coat", f"🧪 塗毒（潛伏中 · 把毒藥抹上刃口 · {_lurk_tag.replace('·', ' · ')})", f"抹毒上刃·{_lurk_tag}"))
    # R147 運動「調息」(耗一回合換回體·自動解除姿態):體力未滿時提供;運動越高、選開源里程碑回越多
    if player.fatigue < player.max_fatigue:
        _rest_amt = formulas.rest_fatigue_amount(player.skill("athletics")) + mastery.rest_bonus(player, gamedata)
        opts.append(_combat_option("rest", f"😮‍💨 調息（喘息回體 ~{_rest_amt} · 耗一回合 · 解除架式)",
                                   f"回體~{_rest_amt}·耗1回合·解架式"))
    opts.append(("flee", "逃跑"))
    choice = _grouped_combat_menu(opts)   # D2:扁平動作分桶(回同 key → 下方 dispatch 不變)

    _last_tgt = (mem or {}).get("target")
    if choice == "repeat":                       # R113:重放上次動作(目標死亡 → 重開目標選單)
        last = mem["last"]
        if last["type"] in ("attack", "sweep"):
            tgt = _last_tgt if (_last_tgt is not None and combat.is_alive(_last_tgt)) \
                else _choose_enemy_target(state, gamedata, enemies, allies, last=_last_tgt)
            if tgt is None:
                return _back()
            swing = _repeat_swing(state.player, gamedata, enemies, last)
            return {"type": "sweep" if swing == "sweep" else "attack", "target": tgt}
        sid = last["spell_id"]
        # R123 聖騎士:上次是「治療灼燒不死」(smite)→ 重放須保留不死目標(否則靜態 target=self 退化成自療,審查修)
        if gamedata.spells[sid].get("smite_undead"):
            pool = _repeat_smite_pool(gamedata, enemies, last)      # 與標籤同一個判斷
            tgt = _choose_enemy_target(state, gamedata, pool, allies) if pool else None   # 只有一隻 → 直接就是牠
            if pool and tgt is None:
                return _back()
            return {"type": "cast", "spell_id": sid, "target": tgt}   # None = 補自己(上次就是,或已經沒有不死可灼)
        tk = gamedata.spells[sid]["target"]
        if tk == "enemy":
            tgt = _last_tgt if (_last_tgt is not None and combat.is_alive(_last_tgt)) \
                else _choose_enemy_target(state, gamedata, enemies, allies, last=_last_tgt)
            if tgt is None:
                return _back()
        elif tk == "ally":
            la = (mem or {}).get("ally")
            # 🔴 `la in allies`:過期召喚物已被移出戰場但 health>0 —— 只驗 is_alive 會對「已離場者」
            # 施放(耗魔耗回合零效果);back 接 _back()(鏡像手動路徑,取消不燒回合;審查 MAJOR)
            tgt = la if (la is not None and la in allies and combat.is_alive(la)) \
                else _choose_ally_target(state, gamedata, allies, sid, mounted)
            if tgt is None and any(combat.is_alive(a) for a in allies):
                return _back()
        else:
            tgt = None
        return {"type": "cast", "spell_id": sid, "target": tgt}
    if choice == "attack":
        tgt = _choose_enemy_target(state, gamedata, enemies, allies, last=_last_tgt)
        if tgt is None:
            return _back()
        return {"type": "attack", "target": tgt}
    if choice == "cast":
        _lock = magic.stance_cast_conflict(player, gamedata)
        if _lock:   # R220:告知原因、不耗回合,退回行動選單(與 magic.cast 的閘同一個出處)
            ui.message(_lock, style="grey70")
            return _back()
        if ui._web is not None:    # web:blocks 每幀清空 → 選法術時重顯戰場,免「敵狀態丟失」
            ui.combat_status_group(player, allies, enemies, gamedata)
        spell_opts = [(s, f"{gamedata.spells[s]['name']}"
                       f"（{magic.effective_cost(player, gamedata, s)} 法力{_spell_token_suffix(player, gamedata, s)}{_summon_slot_suffix(player, gamedata, s, allies)}{_quick_seal_suffix(player, gamedata, s)}) · "
                       f"{_spell_effect_text(player, gamedata, s, allies)}"
                       f"{_sear_suffix(player, gamedata, s)}"
                       f"{_heal_rally_suffix(player, _sure_heal_target(player, gamedata, s, allies), gamedata, s, mounted)}{_regen_mend_suffix(player, gamedata, s)}")
                      for s in castable]
        _qs = combat.quick_seal_status(player, gamedata)   # R203c 標題帶契印狀態(可用 / 已用;未選不顯示)
        _qw = combat.quick_ward_status(player, gamedata)   # R215 瞬發護體同理(兩者可同時持有,各自標示)
        sid = ui.menu("施放哪道法術?" + {"available": "(瞬發契印:可用)", "spent": "(瞬發契印:已用)"}.get(_qs, "")
                      + {"available": "(瞬發護體:可用)", "spent": "(瞬發護體:已用)"}.get(_qw, ""),
                      spell_opts, allow_back=True)
        if sid is None:
            return _back()   # 施法→返回重入(保 charm_used 等場內狀態,「每場一次」不重置)
        # R123 聖騎士:治療能量可灼燒不死 —— 場上有不死敵時,治療法術可選「治己」或「灼燒不死」
        if gamedata.spells[sid].get("smite_undead"):
            undead = [e for e in enemies if combat.is_alive(e) and magic._is_undead(e, gamedata)]
            if undead:
                mode = ui.menu(gamedata.spells[sid]["name"],
                               [("heal", "🩹 治療自己"), ("smite", "☀️ 灼燒不死")], allow_back=True)
                if mode is None:
                    return _back()
                if mode == "smite":
                    target = _choose_enemy_target(state, gamedata, undead, allies, last=_last_tgt)
                    if target is None:
                        return _back()
                    return {"type": "cast", "spell_id": sid, "target": target}
            return {"type": "cast", "spell_id": sid, "target": None}   # 無不死或選治己 → 自療
        tk = gamedata.spells[sid]["target"]
        if tk == "enemy":
            target = _choose_enemy_target(state, gamedata, enemies, allies, last=_last_tgt)
            if target is None:
                return _back()
        elif tk == "ally":                       # 治療師援護:選一個同伴施放
            target = _choose_ally_target(state, gamedata, allies, sid, mounted)
            if target is None and any(combat.is_alive(a) for a in allies):
                return _back()   # 有同伴卻按「返回」= 取消(無同伴 None 照舊=不指定,保舊語意)
        else:
            target = None
        return {"type": "cast", "spell_id": sid, "target": target}
    if choice == "release":                     # R193 崩勁釋放:只列失衡層數達門檻的敵人(選單閘 = combat.release_ready)
        _rl_targets = [e for e in enemies if combat.release_ready(state.player, e, gamedata)]
        tgt = _choose_enemy_target(state, gamedata, _rl_targets, allies, last=_last_tgt)
        if tgt is None:
            return _back()
        return {"type": "release", "target": tgt}
    if choice == "throat_cut":                  # R242 割喉:只列「此刻割得下去」的敵人(選單閘 = combat.throat_cut_mode)
        _tc_targets = [e for e in enemies if combat.throat_cut_mode(state.player, e, gamedata)]
        tgt = _choose_enemy_target(state, gamedata, _tc_targets, allies, last=_last_tgt)
        if tgt is None:
            return _back()
        return {"type": "throat_cut", "target": tgt}
    if choice == "coat":                        # R242 潛伏中塗毒:選一瓶毒藥(執行走 run_battle 的 coat 分支,算一個潛伏回合)
        poisons = list(dict.fromkeys(
            s["id"] for s in player.inventory if gamedata.item(s["id"]).get("kind") == "poison"))
        pid = ui.menu("塗哪瓶毒?(潛伏中的安靜動作)",
                      [(p, f"{gamedata.item_name(p)} ×{inventory.count_item(player, p)}") for p in poisons],
                      allow_back=True) if poisons else None
        if pid is None:
            return _back()
        return {"type": "coat", "item_id": pid}
    if choice in ("aimed", "crippling", "skirmish", "deathmark", "charge", "skirmish_ride", "vampire_charm", "reckless", "sweep"):   # 皆先選敵方目標(散兵武技 / 刺客烙印 / 坐騎戰技 / 吸血鬼魅惑)
        tgt = _choose_enemy_target(state, gamedata, enemies, allies, last=_last_tgt)
        if tgt is None:
            return _back()
        return {"type": choice, "target": tgt}
    if choice == "power":
        eff = powers.power_def(powers.power_id(player, gamedata))["effect"]
        needs_target = any(k in eff for k in ("paralyze", "poison", "drain"))
        if needs_target:
            pool = enemies
            if "drain" in eff:        # 汲血擁抱只能汲有血的:無血肉者(白骨 / 幽魂 / 構造體 / 元素體 / 植物 / 不死…)汲不到,別讓每日一次的能力白費
                pool = powers.drain_targets(enemies, gamedata)
                if not pool:
                    ui.message("場上沒有可汲血的敵人(白骨 / 幽魂 / 構造體 / 元素體 / 植物 / 不死…都沒有血肉)。", style="grey70")
                    return _back()
            target = _choose_enemy_target(state, gamedata, pool, allies, last=_last_tgt)
            if target is None:
                return _back()
        else:
            target = None
        return {"type": "power", "target": target}
    if choice == "racial_power":
        rpid = powers.racial_power_id(player, gamedata)
        if powers.racial_needs_target(rpid):    # 單體控場:限定合類(野獸/人形)存活敵
            valid = powers.racial_combat_targets(rpid, enemies, gamedata)
            tgt = _choose_enemy_target(state, gamedata, valid, allies, last=_last_tgt)
            if tgt is None:
                return _back()
            return {"type": "racial_power", "target": tgt}
        return {"type": "racial_power", "target": None}
    if choice == "item":   # R126 戰鬥中用藥:選一瓶消耗品(執行走 run_battle 的 item 分支,耗一回合)
        potions = list(dict.fromkeys(
            s["id"] for s in player.inventory if gamedata.item(s["id"]).get("kind") == "potion"))
        pid = ui.menu("喝哪瓶藥水?(耗一回合)",
                      [(p, f"{gamedata.item_name(p)} ×{inventory.count_item(player, p)}") for p in potions],
                      allow_back=True) if potions else None
        if pid is None:
            return _back()
        return {"type": "item", "item_id": pid}
    return {"type": choice}


_PREP_SELF_BUFF_KINDS = ("heal", "shield", "restore_fatigue", "apply_status", "bound_weapon")   # R204:束縛兵刃可備戰預凝(原缺 → 野外偵查備戰凝不了,地城預施可以)


def _prep_buff_spells(player, gamedata: GameData, cast_done) -> list:
    """備戰「增益」可選法術:自身目標、屬 `_PREP_SELF_BUFF_KINDS`、本場尚未施放、付得起;握法衝突的束縛兵刃不列(備戰時換不了裝)。"""
    return [s for s in player.spells
            if gamedata.spells[s]["target"] == "self"
            and gamedata.spells[s]["effect"]["kind"] in _PREP_SELF_BUFF_KINDS
            and s not in cast_done and magic.can_cast(player, gamedata, s)
            and not magic.bound_conflict(player, gamedata, s)]


def _combat_castable(player, gamedata: GameData) -> list:
    """戰鬥「施法」選單可選法術:付得起、非靈視 / 靈識(R121)、非握法衝突的束縛兵刃(R204:戰中卸不了盾,選了只會白耗回合)。"""
    return [s for s in player.spells if magic.can_cast(player, gamedata, s)
            and gamedata.spells[s]["effect"]["kind"] != "scry"
            and not magic.bound_conflict(player, gamedata, s)]


def _prep_phase(state: GameState, gamedata: GameData, enemies, battle: dict, budget: int,
                hurried: bool = False) -> None:
    """開戰前備戰(偵查掙得):花預算施增益/召喚(鎖高 scout)/喝藥/塗毒。

    增益走 active_effects(計時從第一回合 tick)、召喚 append battle["allies"](開場即在場、
    免去首回合施法),皆不持久、戰後隨 run_battle 出口 clear,無存檔影響、不送永久強度。
    同一法術每場備戰不可重施(避免零成本疊滿同一護盾)。"""
    player = state.player
    ui.rule("備戰")
    if hurried:   # R187 臨陣預判→臨危備戰:潛近失敗/遭伏擊 → 倉促備戰(訊息中性:兩種原因共用,不與前文「搶得先機」矛盾)
        ui.message(f"局勢雖不如預期,你卻早已預判敵人的動向 —— 倉促備戰,可進行 {budget} 個準備。", style="bold yellow")
    else:
        ui.message(f"你搶得先機、從容布置 —— 可進行 {budget} 個準備。", style="bold green")
    cast_done: set[str] = set()
    while budget > 0:
        buffs = _prep_buff_spells(player, gamedata, cast_done)
        summons = [s for s in player.spells
                   if gamedata.spells[s]["effect"]["kind"] == "summon"
                   and s not in cast_done and magic.can_cast(player, gamedata, s)] \
            if player.skill("scout") >= formulas.PREP_SUMMON_MIN_SCOUT else []
        potions = list(dict.fromkeys(
            s["id"] for s in player.inventory if gamedata.item(s["id"]).get("kind") == "potion"))
        poisons = list(dict.fromkeys(
            s["id"] for s in player.inventory if gamedata.item(s["id"]).get("kind") == "poison"))
        opts = []
        if buffs:
            opts.append(("buff", "施放增益法術"))
        if summons:
            opts.append(("summon", "召喚助戰"))
        if potions:
            opts.append(("potion", "喝藥水"))
        if poisons and player.weapon != "fists":
            opts.append(("coat", "武器塗毒"))
        if not opts:
            ui.message("沒有可進行的備戰了。", style="grey70")
            break
        ui.message(f"(剩餘備戰 {budget})", style="grey62")
        choice = ui.menu("備戰", opts, allow_back=True)
        if choice is None:
            break
        spent = False
        if choice in ("buff", "summon"):
            pool = buffs if choice == "buff" else summons
            sid = ui.menu("施放哪道法術?",
                          [(s, f"{gamedata.spells[s]['name']}（{magic.effective_cost(player, gamedata, s)} 法力{_spell_token_suffix(player, gamedata, s)}{_summon_slot_suffix(player, gamedata, s, battle['allies'] if battle else [])})")
                           for s in pool], allow_back=True)
            if sid is not None:
                res = magic.cast(player, gamedata, sid, state.rng, battle=battle, state=state)
                ui.message(res["message"], style="cyan")
                ui.show_events(res.get("skill_events", []), gamedata)
                cast_done.add(sid)
                spent = True
        elif choice == "potion":
            pid = ui.menu("喝哪瓶?",
                          [(p, f"{gamedata.item_name(p)} ×{inventory.count_item(player, p)}") for p in potions],
                          allow_back=True)
            if pid is not None:
                ui.message(inventory.use_item(player, gamedata, pid, state) or "你飲下藥水。", style="green")
                spent = True
        elif choice == "coat":
            pid = ui.menu("塗哪瓶毒?",
                          [(p, f"{gamedata.item_name(p)} ×{inventory.count_item(player, p)}") for p in poisons],
                          allow_back=True)
            if pid is not None and inventory.coat_weapon(player, gamedata, pid):
                ui.message(f"你把{gamedata.item_name(pid)}抹上了刃口。", style="green")
                spent = True
        if spent:
            budget -= 1
    stats.clamp_resources(player)


_CAPSTONE_AURA_KIND = {"ally_empower": "empower", "ally_shield": "shield", "ally_regen": "regen"}


def _apply_companion_capstone_auras(char: Character, gamedata: GameData, roster: list, allies: list) -> None:
    """忠誠弧頂點(戰術型):弧完成 + 存活的同伴 → 對盟友側套盟友限定光環(empower/shield/regen)。
    複用戰旗/盾牆同模式(turns:1、source 去重、逐回合刷新),**只作用盟友** ——
    empower 在 combat 端另有 `not _is_player` 守門 → 永不碰玩家偷襲倍率(sim 零位移)。"""
    living = [a for a in allies if combat.is_alive(a)]
    if not living:
        return
    for cid, cre in roster:
        if not combat.is_alive(cre):
            continue                                  # 倒下的頂點持有者不發光環
        cap = party.active_capstone(char, gamedata, cid)
        eff_kind = _CAPSTONE_AURA_KIND.get(cap.get("kind")) if cap else None
        if not eff_kind:
            continue                                  # 無頂點 / 被動型(barter/travel 不在戰鬥套用)
        src = f"capstone:{cid}"
        mag = cap.get("magnitude", 0)
        for a in living:
            a.active_effects[:] = [e for e in a.active_effects if e.get("source") != src]
            a.active_effects.append({"kind": eff_kind, "magnitude": mag, "turns": 1, "source": src})


def run_battle(state: GameState, gamedata: GameData, enemies, companions=None,
               alerted: bool = False, prep_budget: int = 0, casualties: list | None = None,
               carry_allies: list | None = None, preserve_buffs: bool = False,
               mounted: bool = False, flee_after_rounds: int | None = None,
               hurried_prep: bool = False) -> str:
    """團隊/多敵回合制戰鬥。階段制回合:玩家 → 同伴 → 敵人 → 結算。

    enemies:敵方 Creature 清單(也接受單一 Creature)。companions 未指定時用玩家隊伍。
    casualties:若給定一個 list,戰後把**陣亡盟友的來源 id** 填入(供攻城永久折損用;
    一般戰鬥不傳 → 同伴照常滿血復生)。回傳 'victory' / 'fled' / 'dead'。
    carry_allies:地城戰鬥情境帶入的「預召喚物」(不在 roster → 不回寫持久同伴),併入戰列。
    preserve_buffs:為 True 時不清玩家 active_effects(地城預施增益帶進本場;仍剝 cascade/過期)。
    """
    player = state.player
    # R114D:每場實戰計數(session 暫態·不入檔)→ 長途旅行 `_travel_hop` 據此偵測「本跳是否真打了一場」
    # (比「進了戰鬥分支」更準:偵查/潛行撤退/威嚇喝退未交戰則不計 → 不誤停行程)。單一計數點涵蓋所有戰鬥。
    state.battles_fought = getattr(state, "battles_fought", 0) + 1
    _hint_once("combat", "戰鬥是回合制:每回合可攻擊、施法、用藥、使用戰技或逃跑;面對多敵時先選目標。"
               "攻擊或施法後,選單頂會出現一鍵重複(↻ 再攻／↻ 再施)快速重打上一擊。")
    if not isinstance(enemies, list):
        enemies = [enemies]
    # 上陣名單:略過已不存在的同伴;排除冊封坐鎮的總管(已離隊治理);**排除倒下/負傷者**(benched 至治療)。
    if companions is None:
        field_ids = party.fieldable(player, gamedata)
    else:                                                       # 顯式名冊(城戰等)→ 同樣排除坐鎮總管與倒下者
        stationed = set(getattr(player, "stewards", {}).values())
        field_ids = [cid for cid in companions if cid in gamedata.companions and cid not in stationed
                     and not party.is_downed(player, gamedata, cid)]
    # roster:本場一開始上陣的盟友(cid → 戰鬥單位);召喚物不在此列。戰後查 is_alive 判陣亡。
    # 持久 HP:以 spawn_hp 帶入(夾上限);羈絆 → 該同伴 max_health 加成。
    roster = [(cid, combat.spawn_companion(gamedata, cid, state.rng,
                                           current_hp=party.spawn_hp(player, gamedata, cid),
                                           max_health_bonus=party.bond_hp_bonus(player, cid),
                                           char=player))   # 同伴深化:屬性+技能+裝備 → 生成時導出戰力 + 附魔平價
              for cid in field_ids]
    battle = {"allies": [cre for _, cre in roster]}
    if carry_allies:   # 地城預召喚物併入戰列(不在 roster → record_after_battle 不回寫持久同伴)
        battle["allies"].extend(carry_allies)

    def tally_casualties():
        # 同伴持久 HP 回寫(0=倒下 benched,須治療);攻城另填 casualties 供 apply_casualties 永久折損。
        downed = party.record_after_battle(player, gamedata, roster)
        if casualties is None:
            for nm in downed:
                ui.message(f"{nm}重傷倒地,暫時退出戰列 —— 休養(旅店過夜 / 原地休息)後方能再上陣。",
                           style="yellow")
        else:
            casualties.extend(cid for cid, cre in roster if not combat.is_alive(cre))
    trapped_kills: set[int] = set()
    # R104 幻術隱形:入戰時若隱形 → 重獲開場偷襲先機(即使潛近失敗/被伏擊);入戰即消耗(一次偷襲)。
    # 🔴 紅線:此偷襲首擊走同一條 combat.resolve_attack(對首領吃首領戒心 R247)。無隱形 → 行為逐位元組同。
    entered_invisible = spellfx.is_invisible(player)
    if entered_invisible:
        spellfx.break_invisibility(player)
    opening = (not alerted) or entered_invisible   # 開場偷襲:首個攻擊吃潛行加成;若敵人已警覺(撤退失敗)則無(隱形可強行重獲)
    vanishes_done = 0  # 本場已成功隱遁次數(成功率遞減,防無限風箏)
    charm_used = False  # 本場是否已用吸血鬼「魅惑凝視」(每場一次;暫態,不入檔)
    cmem: dict = {"last": None, "target": None, "ally": None, "opening": False}  # R113 戰鬥記憶(場內暫態):↻ 再次 / 目標標記;超重修正 +opening:本回合是否握有偷襲先機(選單警示用,每回合由下方重寫)

    # 獸形快取對齊:旅行/休息可能在「同一動作內」推進時間過了獸形時效又觸發戰鬥,
    # 而 combat 讀快取布林、game_loop 的 update 只在每圈頂端刷新 → 進戰前對齊,杜絕以過期獸形作戰。
    if lycanthropy.sync_beast_form(player, state, gamedata):
        ui.message("獸形的狂暴恰在此刻退去 —— 你以人形之軀迎敵。", style="magenta")

    # active_effects 是「戰鬥內」臨時效果 —— 進場先清,杜絕戰鬥外施法(如里程碑「聖光·溢盾」)
    # 殘留的護盾/效果洩漏進本場。必須在 _prep_phase「之前」清(備戰施放的增益在清除後才套用,照常保留)。
    # preserve_buffs(地城預施帶入):不全清,只剝 cascade/afterimage(戰鬥內累積層)+ 已過期效果。
    if preserve_buffs:
        player.active_effects[:] = [e for e in player.active_effects
                                    if e.get("kind") not in combat.BATTLE_LOCAL_KINDS and e.get("turns", 1) > 0]
    else:
        player.active_effects.clear()

    # 偵查掙得的開戰前備戰空間:在第一個交戰回合「之前」進行(opening 因此保留;
    # buff/召喚的計時從第一回合照 tick,故不延長時效、只省下開場那一動)。
    if prep_budget > 0:
        _prep_phase(state, gamedata, enemies, battle, prep_budget, hurried=hurried_prep)
        # 奧術連鎖不由「備戰施法」預堆(備戰只省開場一動、不送額外威力)→ 清連鎖層,保留 prep 的增益/召喚
        player.active_effects[:] = [e for e in player.active_effects if e.get("kind") not in combat.BATTLE_LOCAL_KINDS]

    combat.momentum_reset(player, gamedata)   # R187 氣勢:開戰重置(未啟用 no-op);HUD 一開場即顯示

    def alive_e():
        return [e for e in enemies if combat.is_alive(e)]

    def note_trap(e):
        if not combat.is_alive(e) and magic.has_soul_trap(e):
            trapped_kills.add(id(e))

    def _cast_action(act):
        """戰鬥中施放一道法術(玩家階段的一般施法與 R203c 瞬發契印的免費施法共用同一份施放與戰報)。
        亡者復生需見「完整」敵群(含已死屍體)→ corpses=enemies;存活清單仍走 enemies=alive_e()。
        R249 恢復 100「聖療·振作」:單體治療實際補回夠多 → 被補的人立刻反擊(備戰 / 戰鬥外的施法不經過這裡 → 不觸發)。"""
        who = magic.single_heal_target(player, gamedata, act["spell_id"], act.get("target"))
        hp_before = who.health if who is not None else 0
        r = magic.cast(player, gamedata, act["spell_id"], state.rng,
                       target=act.get("target"), battle=battle, enemies=alive_e(),
                       corpses=enemies, mounted=mounted, state=state)
        _cmsg(r["message"], style="cyan")
        ui.show_events(r["skill_events"], gamedata, combat=True)   # R167 #6:戰鬥中施法技能升只進本回合
        if who is not None and combat.heal_rally_ready(player, who, who.health - hp_before, gamedata):   # 施法失敗 → 沒補到血 → 不會過
            struck = combat.heal_rally_strike(player, who, enemies, gamedata, state.rng, last_target=cmem["target"], damage_mult=_df)
            if struck is not None:
                _cmsg("傷勢一穩,你精神大振,順勢反擊!" if who is player else f"{who.name}傷勢一穩,精神大振,立刻反擊!", style="bold green")
                ui.combat_event(struck[1], gamedata)
        return r

    def _infect_player(ev):
        """疾病傳染:依種類分派到吸血鬼 / 狼人狀態機 / 疾病系統。敵方階段的攻擊與 R191 搏命連斬的還擊共用同一條分派
        (還擊是真實的一擊,resolve_attack 已擲過傳染 rng,結果不得被丟棄)。"""
        if not ev.get("infected"):
            return
        kind = ev.get("infect_kind", "vampire")
        if kind == "lycanthropy" and lycanthropy.infect(player, state):
            ui.message("利爪撕開你的皮肉 —— 傷口深處傳來灼燒的悸動。你染上了某種野性的熱症……",
                       style="bold red")
            _hint_once("curse_werewolf", "（潛伏數日後將轉化。想了解狼人的力量與代價、或如何在轉化前根治?"
                       "查『人物 → 指南/圖鑑 📖 → 詛咒:狼人』。)")
        elif kind == "vampire" and vampirism.infect(player, state):
            ui.message("獠牙刺入你的頸側 —— 傷口隱隱發燙。你染上了某種不祥的熱症……",
                       style="bold red")
            _hint_once("curse_vampire", "（潛伏數日後將轉化。想了解吸血鬼的力量與代價、或如何在轉化前根治?"
                       "查『人物 → 指南/圖鑑 📖 → 詛咒:吸血鬼』。)")
        elif kind == "disease" and diseases.contract(player, state, gamedata, ev.get("disease_id")):
            _spec = gamedata.diseases.get(ev.get("disease_id"), {})
            ui.message(f"傷口紅腫發熱、隱隱作痛 —— 你染上了「{_spec.get('name', '某種疾病')}」。"
                       f"{_spec.get('symptom', '')}", style="bold red")

    def _df():
        """R137 格擋姿態攻擊稅:姿態中玩家一切攻擊傷害 ×GUARD_STANCE_DAMAGE_TAX(獸形無姿態);
        走 damage_factor 車道(在偷襲倍率之前縮)。非姿態 → 1.0(byte-identical)。
        力竭(fatigue 0)→ 姿態整組暫停(稅與減傷/反擊對稱·皆由 fatigue>0 閘)。"""
        return (formulas.GUARD_STANCE_DAMAGE_TAX
                if combat.has_guard_stance(player) and player.fatigue > 0
                and not getattr(player, "beast_form", False) else 1.0)

    def _rapid_extra_arrow(tgt, prev_ev):
        """R136 連珠箭(marksman_100):持弓**命中後**機率追加一箭(prev_ev 落空不觸發·對齊描述)。
        追加箭=普通射擊(🔴 sneak_attack=False,鏡像 R63 追擊)、免額外耗體。
        非弓手/無里程碑 → 機率 0 → 不擲 rng。"""
        if not (prev_ev.get("hit") and combat.is_alive(tgt)
                and gamedata.item(player.weapon).get("archetype") == "bow"
                and not getattr(player, "beast_form", False)):
            return
        xs = mastery.weapon_mod(player, gamedata, "marksman").get("extra_shot", 0.0)
        if xs and state.rng.chance(xs):
            _cmsg("你指間連珠,順勢追加一箭!", style="cyan")
            ui.combat_event(combat.resolve_attack(player, tgt, gamedata, state.rng,
                                                  sneak_attack=False, damage_factor=_df()), gamedata)

    # 忠誠弧頂點(戰術型):開場即套盟友限定光環,使第一回合的同伴也受惠(後續逐回合於回合末刷新)
    _apply_companion_capstone_auras(player, gamedata, roster, battle["allies"])

    round_no = 0
    while combat.is_alive(player) and alive_e():
        round_no += 1
        # R100 限時決鬥(殺知情者):未在 flee_after_rounds 回合內擊殺 → 對方脫逃回報(預設 None 不影響任何既有戰鬥)。
        if flee_after_rounds is not None and round_no > flee_after_rounds:
            player.active_effects.clear()
            state.time.advance(1)
            tally_casualties()
            return "fled_enemy"
        vanish_success = False        # 本回合是否成功隱遁(R71:成功 → 只重置偷襲;不再跳過敵人階段)
        _was_lurk = combat.has_lurk(player)   # R242 踏影·潛伏:進入本回合時是否處於潛伏(本回合的行動決定潛伏維持與否)
        _lurk_quiet = False                    # 本回合是否做了「安靜動作」(維持檢定只在做了安靜動作的那一輪擲)
        # 怪物硬控(R43):恐懼/麻痺 → 玩家本回合無法行動 → 跳過選單與玩家階段(同伴/敵人照常,回合末 tick 解除)。
        # 防禦雙軌第二道(命中後)已由 willpower resisted_mind 機率擋下;此處只結算「已成功上身」的硬控。
        if magic.is_incapacitated(player):
            why = "恐懼" if magic.is_feared(player) else ("麻痺" if magic.is_paralyzed(player) else "安撫")   # R104 三態(對稱;玩家實務上不會被 calm)
            _cmsg(f"你因{why}而無法行動!", style="bold red")
            action = {"type": "incapacitated"}
        else:
            # R194 運動 100「二次呼吸·一氣呵成」:行動時體力 ≤ 25% → 免耗回合回一次調息量(一場一次·未選 → 0·零 rng)。
            # 放在選單「之前」→ 回氣後的體力/姿態/動作可用性立即反映在本回合選單。
            _sw = combat.second_breath_use(player, gamedata)
            if _sw:
                _cmsg(f"一口氣湧上 —— 你喘過氣來,回復 {_sw} 點體力(免耗回合)!", style="green")
            _qs_fails = 0   # R203c 本回合免費施法連續失敗次數(安全閥,見下)
            while True:
                cmem["opening"] = bool(opening)   # 超重修正:選單讀這旗(握有偷襲先機時,搏命連斬標籤警示會白白放掉先機);場內暫態、不入檔
                action = _choose_combat_action(state, gamedata, enemies, battle["allies"], vanishes_done,
                                               mounted=mounted, first_round=(round_no == 1), charm_used=charm_used,
                                               mem=cmem)
                # R113 戰鬥記憶:attack/cast 可「↻ 再次」;任何帶敵目標的動作都更新目標記憶
                if action["type"] in ("attack", "sweep"):
                    cmem["last"] = {"type": action["type"]}
                elif action["type"] == "cast":
                    # 目標要一起記:「↻ 再施」靠它分辨上次是補自己還是灼燒不死(R123;原本漏記 → 灼燒後按 ↻ 變成補自己)
                    cmem["last"] = {"type": "cast", "spell_id": action["spell_id"], "target": action.get("target")}
                _t = action.get("target")
                if _t is not None:
                    if _t in enemies:
                        cmem["target"] = _t
                    elif _t in battle["allies"]:
                        cmem["ally"] = _t
                # R203c 瞬發契印(召喚 75):契印在手 + 召喚系法術 → 當場施放、不耗回合,然後重新提示本回合的真正行動。
                # R215 瞬發護體(變化 75)同一條路:護體在手 + 自我護盾法術 → 同樣當場施放、不耗回合(記帳各自獨立;兩者資格互斥〔召喚系 / 護盾〕)。
                # 失敗的施法(名額已滿 / 無屍體 / 靈魂不足…)不耗記帳也不耗回合;安全閥:同一回合連續 3 次失敗後,
                # 之後的施法照一般施法結算(耗回合)—— 防自動作答驅動器對必敗施法無限空轉。兩者皆未選 → 此段永不進入(零 rng、逐位元組同舊)。
                _free = None
                if action["type"] == "cast" and _qs_fails < QUICK_SEAL_RETRY_CAP:
                    if combat.quick_seal_ready(player, gamedata, action["spell_id"]):
                        _free = "seal"
                    elif combat.quick_ward_ready(player, gamedata, action["spell_id"]):
                        _free = "ward"
                if _free is None:
                    break
                if _cast_action(action)["ok"]:
                    if _free == "seal":
                        combat.quick_seal_spend(player)
                        _cmsg("契印一閃 —— 這道召喚術瞬發,不耗你的回合,你仍可行動!", style="bold cyan")
                    else:
                        combat.quick_ward_spend(player)
                        _cmsg("護體隨念成形 —— 這道護盾瞬發,不耗你的回合,你仍可行動!", style="bold cyan")
                else:
                    _qs_fails += 1

        # ---- 玩家階段 ----
        if action["type"] == "flee":
            foe = max(alive_e(), key=lambda e: e.speed)
            if combat.try_flee(player, foe, state.rng, gamedata):
                ui.message("你成功擺脫了敵人,脫離戰鬥!", style="yellow")
                player.active_effects.clear()
                state.time.advance(1)
                tally_casualties()
                return "fled"
            _cmsg("逃跑失敗!", style="red")
        elif action["type"] == "leave":   # R104 幻術安撫:全體被安撫 → 從容脫戰(免檢定;solo boss 免疫故此路不通)
            ui.message("敵人皆已平息殺意、茫然佇立 —— 你不動聲色地退出戰場。", style="yellow")
            player.active_effects.clear()
            state.time.advance(1)
            tally_casualties()
            return "fled"
        elif action["type"] == "attack" and combat.is_winding(player, gamedata):   # R245 已蓄力:這一次攻擊就是重擊(🔴 不吃偷襲、無追擊)
            tgt = action["target"]
            if combat.is_alive(tgt):
                _cmsg("你掄圓了手中的重兵,猛然砸下!", style="bold red")
                _wev = combat.windup_strike(player, tgt, gamedata, state.rng, damage_mult=_df)
                if _wev is not None:
                    ui.combat_event(_wev, gamedata)
        elif action["type"] == "attack":
            tgt = action["target"]
            if combat.is_alive(tgt):
                combat.player_attack_cost(player, gamedata)
                # 🔴 紅線:獸形攻擊永不吃偷襲倍率(變身破壞潛行)。
                # 即使帶著殘留獸形入場 + 潛近成功(opening=True),此 guard 也使首爪不偷襲。
                sneak = opening and not getattr(player, "beast_form", False)
                _atk_ev = combat.resolve_attack(player, tgt, gamedata, state.rng, sneak_attack=sneak,
                                                damage_factor=_df())
                ui.combat_event(_atk_ev, gamedata)
                # R63 速度第二段:過 100 漸近 30% 機率追擊一記。追擊強制 sneak_attack=False
                # → 普通擊(首擊已耗 opening),耗體力自限。
                if combat.is_alive(tgt) and state.rng.chance(
                        formulas.speed_extra_action_chance(player.attr("speed"))):
                    combat.player_attack_cost(player, gamedata)
                    _cmsg("你身形如電,順勢追擊!", style="cyan")
                    ui.combat_event(combat.resolve_attack(player, tgt, gamedata, state.rng,
                                                          sneak_attack=False, damage_factor=_df()), gamedata)
                _rapid_extra_arrow(tgt, _atk_ev)   # R136 連珠箭(命中後才觸發;非弓手 0 機率不擲 rng)
        elif action["type"] in ("aimed", "crippling", "skirmish"):   # 弓手散兵武技
            tgt = action["target"]
            if combat.is_alive(tgt):
                combat.player_attack_cost(player, gamedata)
                if action["type"] == "aimed":
                    combat.player_attack_cost(player, gamedata)       # 瞄準蓄力:額外耗體
                sneak = opening and not getattr(player, "beast_form", False)
                _tech_ev = combat.resolve_attack(player, tgt, gamedata, state.rng,
                                                 sneak_attack=sneak,
                                                 aimed=(action["type"] == "aimed"),
                                                 damage_factor=_df())
                ui.combat_event(_tech_ev, gamedata)
                if action["type"] == "crippling" and combat.is_alive(tgt):
                    magic.apply_control(tgt, "weaken", gamedata, state.rng,   # R44:集中 helper
                                        magnitude=formulas.CRIPPLING_WEAKEN, turns=formulas.CRIPPLING_TURNS)
                    _cmsg(f"{tgt.name}被牽制射壓制,攻勢一時削弱。", style="cyan")
                if action["type"] == "skirmish":   # 射後遁走:複用既有 vanish 三道煞車(防無限風箏)
                    combat.player_vanish_cost(player, gamedata)
                    attempt = vanishes_done
                    vanishes_done += 1
                    if combat.try_vanish(player, len(alive_e()), attempt, state.rng, gamedata):
                        vanish_success = True
                        _cmsg("你射出一箭,旋即翻身遁走 —— 重獲偷襲先機。", style="bold magenta")
                        if combat.lurk_can_enter(player, enemies, gamedata):   # R242:散兵走位的隱遁成功也能進入潛伏
                            combat.lurk_enter(player)
                            _cmsg("你伏身暗處屏住氣息 —— 可以趁機做些準備,也可以直接出手。", style="bold magenta")
                    else:
                        _cmsg("你射後欲走,卻被敵人緊咬不放。", style="grey70")
                if action["type"] in ("aimed", "crippling"):
                    _rapid_extra_arrow(tgt, _tech_ev)   # R136 連珠箭:單體射擊技命中後也可觸發(散兵/箭雨不觸發)
        elif action["type"] == "volley":   # R136 箭雨:齊射全體(每箭 VOLLEY_DAMAGE_FACTOR 倍傷害·倍耗體·🔴 永不吃偷襲倍率)
            combat.player_attack_cost(player, gamedata)
            combat.player_attack_cost(player, gamedata)       # 倍耗體(同瞄準射蓄力)
            _cmsg("你張弓連珠,一輪箭雨傾瀉而下!", style="bold cyan")
            for e in list(alive_e()):
                if combat.is_alive(e) and combat.is_alive(player):
                    ui.combat_event(combat.resolve_attack(player, e, gamedata, state.rng,
                                                          sneak_attack=False,
                                                          damage_factor=formulas.VOLLEY_DAMAGE_FACTOR * _df()),
                                    gamedata)
        elif action["type"] == "phantom_flurry":   # R186 幻影步:殘影連襲(逐斬戰報·🔴 永不吃偷襲倍率·疊格擋姿態攻擊稅)
            _fn, _fk = combat.afterimage_stacks(player), combat.phantom_flurry_strikes(player, gamedata)
            if _fk < _fn:   # 氣勢不足:如實告知實際出手數
                _cmsg(f"你身形連閃,{_fn} 道殘影中只有 {_fk} 道得以出手(氣勢不足)!", style="bold magenta")
            else:
                _cmsg(f"你身形連閃,{_fn} 道殘影一齊出手!", style="bold magenta")
            for _fev in combat.phantom_flurry(player, enemies, gamedata, state.rng, damage_mult=_df):   # callable:耗體後才求姿態稅(同普攻序)
                ui.combat_event(_fev, gamedata)
        elif action["type"] == "reckless":   # R191 搏命連斬(逐擊戰報·🔴 每記 sneak_attack=False·疊格擋姿態攻擊稅)
            tgt = action["target"]
            if combat.is_alive(tgt):
                _cmsg("你豁出全力,刀勢連綿搶攻!", style="bold red")
                for _rkind, _rev in combat.reckless_flurry(player, tgt, gamedata, state.rng, damage_mult=_df):
                    if _rkind == "counter":
                        _cmsg(f"{tgt.name}趁你收勢不及,搶進還擊!", style="red")
                    ui.combat_event(_rev, gamedata)
                    if _rkind == "counter":
                        _infect_player(_rev)   # 還擊是真實的一擊:可傳染(與敵方階段同一條分派)
        elif action["type"] == "sweep":   # R245 橫掃(鈍器 100·逐擊戰報·🔴 每擊 sneak_attack=False·疊格擋姿態攻擊稅)
            tgt = action["target"]
            if combat.is_alive(tgt):
                _cmsg("你沉腰發力,重兵橫掃而出!", style="bold red")
                for _sev in combat.sweep_strike(player, tgt, enemies, gamedata, state.rng, damage_mult=_df):
                    ui.combat_event(_sev, gamedata)
        elif action["type"] == "windup":   # R245 蓄力(鈍器 100):這回合只舉起武器,下一次「攻擊」變成重擊
            if combat.windup_raise(player, gamedata):
                _cmsg("你把武器高舉過肩,蓄勢待發 —— 下一擊將傾盡全力。", style="bold yellow")
        elif action["type"] == "release":   # R193 崩勁釋放(徒手 100·🔴 sneak_attack=False·疊格擋姿態攻擊稅·命中清層)
            tgt = action["target"]
            if combat.is_alive(tgt):
                _cmsg("你吐氣開聲,積蓄在對手身上的勁力一口氣崩出!", style="bold red")
                _rev = combat.release_strike(player, tgt, gamedata, state.rng, damage_mult=_df)
                if _rev is not None:
                    ui.combat_event(_rev, gamedata)
        elif action["type"] == "throat_cut":   # R242 影刃·割喉:非首領 ≤ 門檻血量 → 處決;solo 首領 → 再劃一刀(重施踉蹌 + 流血)
            tgt = action["target"]
            if combat.is_alive(tgt):
                _tcr = combat.throat_cut(player, tgt, gamedata, state.rng)
                if _tcr["mode"] == "execute":
                    _cmsg(f"你自陰影中欺近,一刀割開{tgt.name}的喉嚨 —— 牠倒下了。", style="bold red")
                elif _tcr["mode"] == "wound":
                    _cmsg(f"你在{tgt.name}的舊傷上再劃一刀 —— 牠踉蹌失措,傷口重新裂開(每回合流血 {_tcr['bleed']})。", style="bold red")
                else:
                    _cmsg("此刻割不下去。", style="grey70")
                if _tcr["mode"] is not None:   # 做什麼練什麼:割喉練潛行(同隱遁成功 / 偷襲命中的 COMBAT_SNEAK_XP)
                    ui.show_events(progression.use_skill(player, gamedata, "sneak", formulas.COMBAT_SNEAK_XP), gamedata, combat=True)
        elif action["type"] == "coat":   # R242 潛伏中塗毒(複用備戰的 inventory.coat_weapon;戰鬥內原本沒有這個入口;算一個潛伏回合)
            if inventory.coat_weapon(player, gamedata, action["item_id"]):
                _cmsg(f"你屏息把{gamedata.item_name(action['item_id'])}抹上了刃口。", style="green")
            else:
                _cmsg("這瓶毒塗不上去。", style="grey70")
        elif action["type"] == "charge":   # 坐騎「衝鋒」(開場;近戰/長槍;不走偷襲倍率)
            tgt = action["target"]
            if combat.is_alive(tgt):
                combat.player_attack_cost(player, gamedata)
                _cmsg("你策馬挺進,藉馬勢猛然衝鋒!", style="bold yellow")
                ui.combat_event(combat.resolve_attack(player, tgt, gamedata, state.rng,
                                                      mounted_charge=True,
                                                      charge_spec=mounts.charge_spec(player, gamedata)), gamedata)
        elif action["type"] == "skirmish_ride":   # 獵馬「騎射」(弓;給閃避增益 + 一記弓擊)
            tgt = action["target"]
            if combat.is_alive(tgt):
                spec = mounts.ride_evasion_spec(player, gamedata) or {}
                player.active_effects.append({"kind": "ride_evasion",
                                              "evasion": spec.get("amount", 0.0),
                                              "turns": spec.get("turns", 1)})
                _cmsg("你策馬繞射 —— 馬背的機動讓你大幅更難被擊中。", style="bold cyan")
                combat.player_attack_cost(player, gamedata)
                sneak = opening and not getattr(player, "beast_form", False)
                ui.combat_event(combat.resolve_attack(player, tgt, gamedata, state.rng,
                                                      sneak_attack=sneak), gamedata)
        elif action["type"] == "cast":
            action["cast_ok"] = bool(_cast_action(action).get("ok", True))   # R242 審查 F2:失敗的施法(無屍體 / 靈魂不足…)沒有效果,不算潛伏的安靜動作
        elif action["type"] == "item":   # R126 戰鬥中用藥(耗一回合;use_item 支援治療/續資源/淨疾/限時強化)
            _cmsg(inventory.use_item(player, gamedata, action["item_id"], state) or "你飲下藥水。", style="green")   # R167 方向1:戰鬥動作走本回合(不污染永久故事日誌)
        elif action["type"] == "rest":   # R147 運動「調息」:耗一回合換回體(不攻擊=唯一成本閘)
            recovered = formulas.rest_fatigue_amount(player.skill("athletics")) + mastery.rest_bonus(player, gamedata)
            # 🔴 自動解除姿態/盾牆(不能持盾架式喘息)→ 恢復與持姿態互斥 → 姿態 fatigue 煞車天然守(防無限姿態)
            _postures = ("guard_stance", "shield_wall", combat.WINDUP_KIND)   # R245:舉起的重兵也得放下才喘得過氣
            dropped = any(e.get("kind") in _postures for e in player.active_effects)
            player.active_effects[:] = [e for e in player.active_effects if e.get("kind") not in _postures]
            player.fatigue = min(player.max_fatigue, player.fatigue + recovered)
            _rest_msg = "你穩住呼吸、卸下架式,喘了口氣" if dropped else "你穩住呼吸,喘了口氣"
            _cmsg(f"{_rest_msg} —— 回復 {recovered} 點體力。", style="green")   # R167 方向1:調息=戰鬥動作走本回合
        elif action["type"] == "power":
            pres = powers.use(player, state, gamedata, target=action.get("target"))
            for m in pres["messages"]:
                _cmsg(m, style="bold magenta")
            if pres["escape"]:
                player.active_effects.clear()
                state.time.advance(1)
                tally_casualties()
                return "fled"
        elif action["type"] == "racial_power":   # 種族之力(R61):自身增傷 / 控場(走 apply_control)/ 召喚靈體
            rres = powers.racial_use(player, state, gamedata, target=action.get("target"),
                                     battle=battle, enemies=alive_e())
            for m in rres["messages"]:
                _cmsg(m, style="bold magenta")
        elif action["type"] == "revert":          # 狼人:主動變回人形(力竭代價)
            lycanthropy.revert(player, state, gamedata)
            _cmsg("你壓下狂暴,重歸人形 —— 筋疲力盡。", style="magenta")   # R167 方向1:變身=戰鬥動作走本回合
        elif action["type"] == "howl":            # 狼人(達階):恫嚇之嚎 → 使敵恐懼
            res = lycanthropy.howl(player, state, gamedata, alive_e())
            if res["affected"]:
                _cmsg(f"你仰天發出撕裂夜空的狼嚎 —— {res['affected']} 名敵人膽寒退縮!",
                           style="bold magenta")
            else:
                _cmsg("你發出震懾的狼嚎,但眼前的強敵毫不退縮。", style="grey70")
        elif action["type"] == "vampire_charm":   # 吸血鬼:魅惑凝視 → 迷惑一敵使其恐懼不進攻(每場一次;R56)
            tgt = action["target"]
            if combat.is_alive(tgt):
                player.fatigue = max(0, player.fatigue - encumbrance.scaled_fatigue(player, gamedata, VAMPIRE_CHARM_FATIGUE))   # R233
                charm_used = True
                res = magic.apply_control(tgt, "fear", gamedata, state.rng,   # R44:走集中 helper(solo BOSS 機率抵抗 + 去重)
                                          turns=VAMPIRE_CHARM_TURNS, source="vampire_charm")
                if res == "applied":
                    _cmsg(f"你以血族魅力凝視{tgt.name} —— 牠目光渙散、心神被攝,不敢進攻。", style="bold magenta")
                else:
                    _cmsg(f"你施展魅惑凝視,但{tgt.name}意志如鐵,掙脫了你的蠱惑。", style="grey70")
        elif action["type"] == "guard":           # R137 格擋姿態:立/收(常駐 stance·取代整回合格擋動作)
            if combat.has_guard_stance(player):
                player.active_effects[:] = [e for e in player.active_effects if e.get("kind") != "guard_stance"]
                _cmsg("你收起格擋姿態,全力搶攻。", style="grey70")
            else:
                player.active_effects.append({"kind": "guard_stance", "turns": combat.PERSISTENT_TURNS})   # R188:常駐哨兵(原 99 會倒數顯示/99 回合失效)
                if inventory.is_great_shield(gamedata, player.equipped.get("shield")):   # R138 可見性:重盾掩體效果立架即告知
                    _cmsg("你架穩重盾掩體 —— 攻勢放緩;盾面連烈焰亦能卸開(元素大減),盾後喘息緩緩回氣。"
                          + ("雙手占滿,架著結不了印(要施法得先收起姿態)。" if player.spells else ""), style="bold cyan")   # R220
                else:
                    _cmsg("你側身舉盾入架 —— 攻勢放緩,盾面隨時準備接下來襲。", style="bold cyan")
        elif action["type"] == "wall":            # 戰士:立/撤盾牆架勢(常駐 stance)
            if combat.has_shield_wall(player):
                player.active_effects[:] = [e for e in player.active_effects if e.get("kind") != "shield_wall"]
                _cmsg("你卸下盾牆,恢復機動。", style="grey70")
            else:
                player.active_effects.append({"kind": "shield_wall",
                                              "mitigation": SHIELD_WALL_MITIGATION, "turns": combat.PERSISTENT_TURNS})
                _cmsg("你舉盾結陣 —— 化身移動堡壘,敵火力盡向你而來。", style="bold cyan")
        elif action["type"] == "standard":        # 騎士:立戰旗(增傷光環 + 自身護甲,常駐)
            player.magicka = max(0, player.magicka - STANDARD_COST_MAGICKA)
            player.fatigue = max(0, player.fatigue - encumbrance.scaled_fatigue(player, gamedata, STANDARD_COST_FATIGUE))   # R233
            player.active_effects.append({"kind": "battle_standard", "turns": combat.PERSISTENT_TURNS})
            _cmsg("你將戰旗插上戰場 —— 旗影所及,同袍士氣大振、敵膽皆寒。", style="bold cyan")
        elif action["type"] == "rally":           # 口才:立戰陣號令(增傷光環,常駐;純耗體,鼓舞他人)
            player.fatigue = max(0, player.fatigue - encumbrance.scaled_fatigue(player, gamedata, RALLY_FATIGUE))   # R233
            player.active_effects.append({"kind": "rally_banner", "turns": combat.PERSISTENT_TURNS})
            _cmsg("你振臂高呼、鼓舞士氣 —— 號令所及,同袍鬥志昂揚、攻勢如潮。", style="bold cyan")
        elif action["type"] == "deathmark":       # 刺客:標記一敵(後續近戰破甲;開場偷襲不受惠)
            tgt = action["target"]
            dm = mastery.deathmark(player, gamedata)
            if dm and combat.is_alive(tgt) and not combat._has_deathmark(tgt) and not _on_deathmark_cd(tgt):
                player.fatigue = max(0, player.fatigue - encumbrance.scaled_fatigue(player, gamedata, dm.get("fatigue_cost", 15)))   # R233
                tgt.active_effects.append({"kind": "deathmark", "turns": dm.get("turns", 4)})
                tgt.active_effects.append({"kind": "deathmark_cd", "turns": dm.get("cooldown", 3)})
                _cmsg(f"你以殺意鎖定{tgt.name},烙下無形的致命標記 —— 後續每擊直取要害。",
                           style="bold magenta")
            else:
                _cmsg("此刻無法標記該目標。", style="grey70")
        elif action["type"] == "vanish":
            combat.player_vanish_cost(player, gamedata)   # 隱遁耗大量體力(連續隱遁會耗竭;R232 超重再加重)
            attempt_used = vanishes_done
            vanishes_done += 1                       # 每次「嘗試」即遞增 → 成功率遞減真正生效
            if combat.try_vanish(player, len(alive_e()), attempt_used, state.rng, gamedata):
                vanish_success = True
                ui.show_events(progression.use_skill(player, gamedata, "sneak",
                                                     formulas.COMBAT_SNEAK_XP), gamedata, combat=True)   # R167 #6
                ui.show_events(progression.use_skill(player, gamedata, "acrobatics",
                                                     formulas.COMBAT_DODGE_XP), gamedata, combat=True)   # R167 #6
                _cmsg("你遁回陰影,重獲偷襲先機 —— 但敵人並未被甩脫,下一擊將再度致命。",
                           style="bold magenta")
                if combat.lurk_can_enter(player, enemies, gamedata):   # R242 踏影·潛伏:選了且無 solo 首領 → 進入潛伏
                    combat.lurk_enter(player)
                    _cmsg("你屏住氣息融入陰影 —— 接下來可以趁機做些準備(喝藥、補增益、塗毒),也可以直接出手。", style="bold magenta")
            else:
                _cmsg("隱遁失敗!你的身形仍暴露在敵人眼前。", style="red")

        if combat.windup_lapse(player, gamedata):   # R245 審查:凝出束縛兵刃 / 變成獸形 → 舉著的重兵不在手上了
            _cmsg("你手上已不是那柄重兵,高舉的架勢散了。", style="grey70")

        # R242 踏影·潛伏:進入本回合時在潛伏 → 安靜動作(喝藥 / 塗毒 / 自身或友方目標的非敵對法術)維持,其餘一律現身
        # (出手 = 偷襲,吃先機;敵對法術 / 逃跑 / 戰技…也現身)。維持要付維持體力;付不起 → 潛伏結束(不算被搜出、沒有突襲)。
        if _was_lurk:
            if vanish_success:
                pass   # 潛伏中再度隱遁 / 散兵走位成功 = 重新藏好:潛伏延續(已潛伏回合數不重置;這一輪不算安靜動作,敵人照常攻擊 R71)
            elif combat.is_alive(player) and combat.lurk_quiet_action(action, gamedata, enemies):
                _lurk_quiet = True
                if not combat.lurk_pay_upkeep(player, gamedata):
                    combat.lurk_end(player)
                    _lurk_quiet = False
                    _cmsg("你體力不繼,屏不住氣息了 —— 潛伏結束。", style="grey70")
            else:
                combat.lurk_end(player)
        # 隱遁成功 → 重新點亮偷襲(下一次攻擊再吃 sneak 倍率);R242:潛伏中先機不因安靜動作而消失;其餘行動後敵人已警覺
        opening = vanish_success or combat.has_lurk(player)

        # 玩家階段可能殺死(被擒魂的)敵人 → 統一記錄(涵蓋單體/AoE/星座之力)
        for e in enemies:
            note_trap(e)

        # 玩家階段就可能致死(R191 搏命連斬的還擊、R117 敵方反傷):玩家已死 → 不再進同伴/敵人階段,
        # 讓 while 條件收束戰鬥(→ "dead")。否則治療型同伴的援護術會把 HP=0 的玩家救活
        # (敵方階段的死亡是終局,玩家階段的死亡也必須是;對齊下方 hregen 的 is_alive 閘)。
        if not combat.is_alive(player):
            continue

        # ---- R242 踏影·潛伏:安靜動作之後、同伴階段之前擲維持檢定 ----
        # 維持 → 這一輪敵人命中你 −LURK_HIT_PENALTY(combat._hit_chain)、有友方時更常去打友方(pick_player_side_target);
        # 失守 → 潛伏結束、先機消失,這一輪敵人攻擊視為突襲(overextended:閃避與格擋不計;沿用 R191 的效果,輪末移除)。
        # 🔴 審查 F1:必須在同伴階段「之前」擲 —— 選單標的維持機率用的是玩家出手前的存活敵數,同伴先殺敵再擲會讓實擲高於預覽
        #    (預覽 = 實擲)。held / found 只被敵人階段讀取(命中鏈防守側 / 目標挑選 / 突襲),同伴階段不讀 → 提前擲不改任何結算。
        _ambush = None
        if _lurk_quiet and combat.is_alive(player):
            _lr = combat.lurk_resolve_round(player, enemies, state.rng)
            if _lr == "held":
                _cmsg("敵人在陰影中四下搜尋,沒能找到你。", style="cyan")
            elif _lr == "found":
                opening = False
                _ambush = {"kind": "overextended", "turns": 1}
                player.active_effects.append(_ambush)
                _cmsg("你被搜出來了!敵人趁你露出的破綻搶攻。", style="bold red")

        # ---- 同伴階段(輔助型先試支援施法,否則攻擊一個隨機存活敵人)----
        for a in battle["allies"]:
            if not alive_e():
                break
            if not combat.is_alive(a) or magic.is_incapacitated(a):
                continue
            # R86 角色感知支援:輔助型同伴在受傷/缺 buff 時施治療/護盾/激勵(含照顧玩家),否則攻擊。
            # R106:召喚物(summon_turns 標記)走 summon_support_act(讀 bestiary spells·如治療精靈);
            #       一般同伴走 companion_support_act(讀 companions.json)→ 既有同伴路徑逐位元組同。
            if getattr(a, "summon_turns", None) is not None:
                support = magic.summon_support_act(a, player, battle["allies"], gamedata)
            else:
                support = magic.companion_support_act(a, player, battle["allies"], gamedata)
            if support is not None:
                _cmsg(support["message"], style="green")
                continue
            # 同伴戰術傾向(羈絆階解鎖·功能性·複用既有 taunt/目標選擇·零新戰鬥數值·召喚物不適用):
            #   鎮守 bulwark → tactic="taunt"=自施嘲諷吸火護同袍;
            #   游擊 skirmisher → tactic="focus"=集火最脆弱敵(先點治療者·party.focus_target)。
            #   未選/vanguard → None → 隨機目標(= 既有行為·sim 不設 build → byte-identical)。
            #   🔴 R129 修:companion_tactic 回 tactic-kind("taunt"/"focus"),非 build id;
            #     原比對 "bulwark"/"skirmisher" 恆 False → 兩傾向從未生效(招牌功能死機制)。
            tactic = (party.companion_tactic(player, gamedata, a.template_id)
                      if getattr(a, "summon_turns", None) is None else None)
            if tactic == "taunt" and not any(ef.get("kind") == "taunt" and ef.get("turns", 0) > 0
                                             for ef in a.active_effects):
                a.active_effects.append({"kind": "taunt", "turns": 2})
                _cmsg(f"{a.name}穩住陣腳、吸引敵人火力,護住同袍。", style="bold cyan")
                continue
            tgt = party.ally_target(player, a, alive_e(), gamedata, state.rng, tactic)   # R205 單一決策點(游擊集火 / 戰陣號令集火 / 隨機)
            a_atk = combat.choose_attack(a, state.rng, tgt)   # 同伴多攻擊模式(無曲目 → 後備單招,行為不變)
            if a_atk.get("taunt"):   # R105 坦克召喚(魔人/魔靈伴)嘲諷 action:掛嘲諷態 → 敵人幾回合內機率改打它(pick_player_side_target)
                a.active_effects.append({"kind": "taunt", "turns": a_atk.get("turns", 3)})
                _cmsg(f"{a.name}發出震懾的{a_atk.get('name', '嘲諷')},吸引了敵人的注意!", style="bold cyan")
                continue
            ui.combat_event(combat.resolve_attack(a, tgt, gamedata, state.rng, attack=a_atk), gamedata)
            note_trap(tgt)

        # R134 殺王=爪牙潰散(玩家/同伴階段擊殺召主 → 爪牙不再行動,即刻潰散)
        if combat.scatter_orphan_summons(enemies, gamedata):
            _cmsg("失去召主的爪牙化作餘燼,潰散於風中。", style="magenta")
        # ---- 敵人階段(各自挑我方一個目標)----R71:隱遁不再無敵 → 敵人照常攻擊(隱遁只重置偷襲,防禦純靠 evasion)----
        for e in enemies:
            if not combat.is_alive(player):
                break
            if not combat.is_alive(e):
                continue
            if magic.is_incapacitated(e):
                why = "恐懼" if magic.is_feared(e) else ("麻痺" if magic.is_paralyzed(e) else "安撫")   # R104 三態:恐懼/麻痺/安撫
                _cmsg(f"{e.name}因{why}而無法行動。", style="blue")
                continue
            # R152 幻術狂亂:心智被劫持 → **完全劫持**(不施法/不召喚),改攻隨機另一隻同類敵人(借刀殺人)。
            # 🔴 置於 support/summon 之前 → 狂亂的祭司/召主不會先治療/召喚才被劫持(否則反噬機制語意)。
            # 🔴 is_frenzied 純掃 active_effects(零 rng);**非狂亂敵走 else → support→summon→pick 順序/rng 與改前逐位元組同**
            #    (sim 各跑自有迴圈不觸此,雙重 byte-identical)。
            if magic.is_frenzied(e):
                kin = [o for o in enemies if o is not e and combat.is_alive(o)]
                if not kin:                                        # 孤身無同類 → 空轉(自限·≈ paralyze 跳過;不破終王牆)
                    _cmsg(f"{e.name}在狂亂中揮向虛空,徒然一擊。", style="blue")
                    continue                                        # 🔴 rng.choice([]) 會 IndexError → 必守空表
                tgt = state.rng.choice(kin)
                _cmsg(f"{e.name}在狂亂中將攻勢轉向了同伴!", style="magenta")
            else:
                # R87 敵方支援施法者:法系/祭司怪在隊友血低/缺 buff 時治療/護盾/號令其他敵人(換損該回合攻擊)。
                support = magic.enemy_support_act(e, enemies, gamedata)
                if support is not None:
                    _cmsg(support["message"], style="cyan")
                    continue
                # R134 BOSS 召喚爪牙:冷卻到 + 場上無存活爪牙 + 未達總量 → 召喚(換損該回合攻擊=自限;
                # 被恐懼/麻痺已在上方 incapacitated 閘擋下 → 硬控自然停召)。爪牙本回合即參戰(list 迭代會走到)。
                summon_msg = combat.try_boss_summon(e, enemies, gamedata, state.rng)
                if summon_msg is not None:
                    _cmsg(summon_msg, style="bold magenta")
                    continue
                tgt = combat.pick_player_side_target(player, battle["allies"], state.rng)
            # R137 格擋姿態=純減傷:resolve_attack 內自動套 _guard_stance_factor(不碰命中 →
            # 荊棘/反擊樹「被命中即觸發」照常發動)→ 此處不需任何格擋旗標/rng。
            e_atk = combat.choose_enemy_attack(e, state.rng, tgt)   # 怪物多攻擊模式選招(R134:嘲諷招對敵方退回基礎單招)
            ev = combat.resolve_attack(e, tgt, gamedata, state.rng, attack=e_atk)
            ui.combat_event(ev, gamedata)
            if tgt is player:   # R187 借風騰挪:閃過 → 機率讓那一擊誤中另一名敵人(無里程碑/命中/無他敵 → 於任何 rng 之前返回)
                _mev = combat.misdirect_redirect(player, e, enemies, gamedata, state.rng, ev, e_atk)
                if _mev is not None:
                    if _mev.get("hit"):   # 如實:誤傷可能落空;「另一名敵人」不是玩家同伴(審查發現原訊息誤稱同伴且不分命中)
                        _cmsg(f"你翻身讓開 —— {e.name}那一擊誤中了另一名敵人!", style="cyan")
                    else:
                        _cmsg(f"你翻身讓開 —— {e.name}那一擊朝另一名敵人劈去,卻也落空。", style="cyan")
                    ui.combat_event(_mev, gamedata)
            _infect_player(ev)    # 疾病傳染:依種類分派(與 R191 搏命連斬的還擊共用)
        for e in enemies:          # 敵人階段可能因「重甲反震」反殺被擒魂的敵 → 補記擒魂(免漏靈魂石)
            note_trap(e)
        combat.lurk_clear_held(player)                                  # R242:維持只管這一輪敵人階段
        if _ambush is not None and _ambush in player.active_effects:
            player.active_effects.remove(_ambush)                       # 突襲只存在於這一輪(不跨回合)

        # ---- 回合結束:持續傷害/狀態計時 ----
        # 意志「施法續航」:戰鬥每回合被動回魔(base-40 中性;巨魔像座不自然回魔,沿用既有設定)
        mregen = formulas.magicka_regen_combat(player.attr("willpower"))
        _rf = race_ability.magicka_regen_factor(player, gamedata)   # 高精靈高貴血脈:戰鬥回魔加成(非高精靈 ×1 不變)
        if _rf != 1.0:
            mregen *= _rf
        if mregen and player.birthsign != "atronach" and player.magicka < player.max_magicka:
            player.magicka = min(player.max_magicka, player.magicka + mregen)
        bregen = combat.bunker_fatigue_regen(player, gamedata)   # R138 重盾「掩體回氣」(單一決策點;力竭也回=脫困非永動)
        if bregen and combat.is_alive(player) and player.fatigue < player.max_fatigue:
            player.fatigue = min(player.max_fatigue, player.fatigue + bregen)
        pre_trap = {id(e): magic.has_soul_trap(e) for e in enemies if combat.is_alive(e)}
        ui.combat_tick(magic.tick_effects(player, gamedata))
        for a in battle["allies"]:
            if combat.is_alive(a):
                ui.combat_tick(magic.tick_effects(a, gamedata))
        for e in enemies:
            if combat.is_alive(e):
                ui.combat_tick(combat.tick_foe(player, e, gamedata))
        for e in enemies:                       # 持續傷害收掉的、原本被擒魂的敵人
            if not combat.is_alive(e) and pre_trap.get(id(e)):
                trapped_kills.add(id(e))
        # ---- 八職常駐 stance 的回合末維護(盾牆/戰旗/戰地搶救;暫態存 active_effects,戰鬥邊界清)----
        living_allies = [a for a in battle["allies"] if combat.is_alive(a)]
        # R137 格擋姿態**無回合上繳**(代價=攻擊稅 25%;調參實證:上繳 4/回合誘發力竭螺旋
        # 〔自身命中 −25% 懲罰〕+ 落架重立死迴圈 → sim 全滅 0%,故姿態成本只走攻擊稅;
        # 力竭時姿態效果〔減傷/反擊/稅〕由 fatigue>0 閘整組暫停,體力恢復自動續)。
        if combat.has_shield_wall(player):       # 戰士「盾牆」:上繳體力(歸 0 落陣)+ 護同袍護甲光環
            player.fatigue = max(0, player.fatigue - encumbrance.scaled_fatigue(player, gamedata, SHIELD_WALL_UPKEEP))   # R233:維持量乘超重(立盾牆的閘與標籤同值)
            if player.fatigue <= 0:
                player.active_effects[:] = [e for e in player.active_effects if e.get("kind") != "shield_wall"]
                _cmsg("你力竭難支,盾牆隨之鬆動落下。", style="yellow")   # R167 方向1:回合末戰鬥狀態走本回合(對齊立盾)
            else:
                for a in living_allies:
                    a.active_effects[:] = [e for e in a.active_effects if e.get("source") != "shield_wall_aura"]
                    a.active_effects.append({"kind": "shield", "magnitude": SHIELD_WALL_ALLY_ARMOR,
                                             "turns": 1, "source": "shield_wall_aura"})
        if _has_standard(player):                # 騎士「戰旗」:全隊增傷光環(不需重施)+ 自身護甲
            emp = round(STANDARD_EMPOWER_BASE * magic._power(player, gamedata, "illusion"), 3)
            for a in living_allies:
                a.active_effects[:] = [e for e in a.active_effects if e.get("source") != "standard"]
                a.active_effects.append({"kind": "empower", "magnitude": emp, "turns": 1, "source": "standard"})
            player.active_effects[:] = [e for e in player.active_effects if e.get("source") != "standard_self"]
            player.active_effects.append({"kind": "shield", "magnitude": STANDARD_SELF_ARMOR,
                                          "turns": 1, "source": "standard_self"})
        if _has_rally(player):                    # 口才「戰陣號令」:全隊增傷光環(固定 0.15,不吃 power;自身無益)
            for a in living_allies:               # empower MAX 聚合(combat) → 與戰旗同開不疊加,取較強者
                a.active_effects[:] = [e for e in a.active_effects if e.get("source") != "rally"]
                a.active_effects.append({"kind": "empower", "magnitude": RALLY_EMPOWER, "turns": 1, "source": "rally"})
        if mastery.triage(player, gamedata) and not _triage_armed(player):   # 治療師「戰地搶救」:同伴瀕死 → 武裝折扣急救
            if any(a.health < a.max_health * TRIAGE_ALLY_HP_RATIO for a in living_allies):
                player.active_effects.append({"kind": "triage_ready", "turns": 2})
                _cmsg("同袍命懸一線 —— 你的戰地醫者本能瞬間繃緊,下一道治療近乎免費。", style="bold green")   # R167 方向1:回合末戰鬥狀態走本回合
        _apply_companion_capstone_auras(player, gamedata, roster, battle["allies"])   # 忠誠弧頂點:逐回合刷新盟友光環
        # R203d 就地起屍:回合末、召喚物計時之前 —— 每場第一具符合資格的敵屍自動起屍(不耗行動 / 法力 / token;未選 → 零 rng 直接略過)
        _raised = necromancy.auto_raise(player, gamedata, state.rng, battle, enemies)
        # 召喚物計時、移除陣亡/到期的同伴(R203 combat.tick_summons:與地城每格遞減同一出處)
        battle["allies"], _gone = combat.tick_summons(battle["allies"])
        if _raised is not None:   # 戰報在計時「之後」印:新亡者同回合末已 −1,玩家看到的回合數 = 它實際還能出手的次數(審查 #1);屍僕不遞減 → 不顯回合
            if getattr(_raised, "_servant", False):
                _cmsg(f"倒下的{_raised.name}在你的死靈術下重新站起,成為你的屍僕 —— 不會逾時消散!", style="magenta")
            else:
                _cmsg(f"倒下的{_raised.name}在你的死靈術下重新站起,成為亡者為你而戰({_raised.summon_turns} 回合)!", style="magenta")
        if combat.quick_seal_recharge(player, gamedata, _gone):   # R203c 非亡者召喚物陣亡 → 契印重新凝聚(逾時消散不算)
            _cmsg("召喚物倒下了 —— 契印重新凝聚,下一道召喚系法術又能瞬發。", style="cyan")
        # R134 殺王=爪牙潰散:召主在本回合(敵階段反傷/回合末 DoT 等)死亡 → 存活爪牙即刻潰散
        # (自 enemies 移除 → 不進勝利結算 = 無戰利品/擒魂/擊殺計數;while 條件隨之收束戰鬥)。
        if combat.scatter_orphan_summons(enemies, gamedata):
            _cmsg("失去召主的爪牙化作餘燼,潰散於風中。", style="magenta")   # R167 方向1:統一分類(對齊玩家/同伴階段的 _cmsg)

    # R203b 地城契僕跨戰(使用者 2026-11-22 拍板「寫回並跨戰留存」):戰鬥**中**召出、戰後仍存活的契僕,寫回呼叫端的盟友清單
    # (carry_allies = 地城 battle["allies"] 本體;原本只有探索時預召喚者在清單裡 → 戰中召出者戰後即消失)。
    # 野外戰鬥(carry_allies 為 None)不寫回:召喚物照舊隨戰鬥結束消散。必須以身分比對(Creature 是 dataclass,== 會把同數值的兩隻當同一隻)。
    if carry_allies is not None and combat.is_alive(player):
        for _a in battle["allies"]:
            if combat.is_persistent_servant(_a) and combat.is_alive(_a) and all(_a is not _x for _x in carry_allies):
                carry_allies.append(_a)
                _who = "屍僕" if getattr(_a, "_servant", False) else "契僕"
                _cmsg(f"{_a.name}仍追隨在你身側 —— {_who}將隨你深入地城,直到被擊殺。", style="cyan")
    player.active_effects.clear()
    state.time.advance(1)
    if not combat.is_alive(player):
        tally_casualties()
        return "dead"

    # ---- 勝利結算:全部敵人的戰利品 / 擒魂 / 擊殺與任務 ----
    if len(enemies) == 1:
        ui.message(f"你擊敗了{enemies[0].name}!", style="bold green")
    else:
        ui.message(f"你擊敗了所有敵人({len(enemies)} 名)!", style="bold green")
    total = {"gold": 0, "items": []}
    for e in enemies:
        if getattr(e, "summoned", False):
            continue    # R134 爪牙三重排除(使用者定案):法力構造無屍可掠 —— 無戰利品、不擒魂、不計擊殺
        r = combat.grant_loot(player, e, gamedata, state.rng)
        total["gold"] += r["gold"]
        total["items"] += r["items"]
        if id(e) in trapped_kills:                     # 擒魂結算:填手上空魂石(人形→空黑魂石+法術)
            msg = magic.resolve_soul_capture(player, e, gamedata)
            if msg:
                ui.message(msg, style="magenta")
        quests.record_kill(player, e.template_id)
    ui.loot_report(total, gamedata)
    # R106C 死靈經濟:擊殺收割靈魂 token(含「就地起屍」兼帶的 +1)+ 回收倖存的真·亡者(只 victory 給予,封逃跑刷)
    # R134:召喚爪牙不計 token(比照三重排除 —— 否則召喚王變 token 泵)
    harvest = necromancy.harvest_and_recover(
        player, gamedata, sum(1 for e in enemies if not getattr(e, "summoned", False)), battle["allies"])
    if harvest["message"]:
        ui.message(harvest["message"], style="magenta")
    _report_quests(state, gamedata)
    if getattr(player, "beast_form", False):    # 獸形勝利:吞噬獵物續時 + 回血(每場有上限,封無限獸形)
        dv = lycanthropy.devour(player, state, gamedata)
        if dv["extended"]:
            ui.message(f"你俯身吞噬倒下的獵物 —— 狂暴得以延續(回復 {dv['healed']} 點生命)。",
                       style="bold red")
    for nm, tier_name in party.award_victory(player, gamedata, roster):   # 並肩獲勝 → 羈絆累積
        ui.message(f"並肩奮戰,你與{nm}的情誼更深了 —— 羈絆提升至「{tier_name}」。", style="bold cyan")
    tally_casualties()
    return "victory"


def _cmsg(text: str, style: str = "white") -> None:
    """戰鬥逐回合流水帳訊息(D1:標 ephemeral → 只顯本回合區,不入永久故事日誌;與 combat_event 一致)。"""
    ui.message(text, style=style, ephemeral=True)


def _report_quests(state: GameState, gamedata: GameData) -> None:
    """結算任務的階段推進與完成,並向玩家報告。"""
    for ev in quests.check_completion(state.player, gamedata):
        if ev["type"] == "stage_advanced":
            ui.message(f"▸ 任務推進:{ev['name']}(階段 {ev['stage_idx'] + 1}/{ev['total']})",
                       style="yellow")
            if ev["stage_text"]:
                ui.message(f"  {ev['stage_text']}", style="white")
            continue
        ui.message(f"✔ 任務完成:{ev['name']}", style="bold yellow")
        r = ev["reward"]
        if r.get("gold"):
            ui.message(f"  獎勵 {r['gold']} 金", style="yellow")
        for iid in r.get("items", []):
            ui.message(f"  獎勵 {gamedata.item_name(iid)}", style="green")
        for sid in r.get("spells", []):                # R-arcane:奧術試煉授終極法術(實際發放在 quests._complete)
            ui.message(f"  ✦ 習得終極奧義:{gamedata.spells[sid]['name']}", style="bold magenta")
        if r.get("fame"):
            ui.message(f"  聲望 +{r['fame']}", style="cyan")
        if r.get("companion"):                         # 同伴角色化:招募任務授予具名同伴(入夥 / 滿員待召集)
            cid = r["companion"]; cnm = gamedata.companions.get(cid, {}).get("name", cid)
            if cid in state.player.companions:
                ui.message(f"  ◈ {cnm}加入了你的隊伍!", style="bold green")
            else:
                ui.message(f"  ◈ {cnm}願追隨你 —— 隊伍已滿,可在「隊伍」選單召集歸隊。", style="green")
        for bcid, n in (r.get("bond") or {}).items():  # 專屬支線完成 → 羈絆躍升(與 _complete 的套用條件一致)
            if bcid in gamedata.companions and (bcid in state.player.companions
                                                or party.keeps_state_on_dismiss(gamedata, bcid)):
                bnm = gamedata.companions[bcid].get("name", bcid)
                ui.message(f"  ◈ 你與{bnm}並肩交心,羈絆躍升至「{party.bond_name(state.player, bcid)}」",
                           style="bold cyan")
        if ev.get("standing_loc"):
            loc_name = gamedata.location(ev["standing_loc"])["name"]
            ui.message(f"  ◈ {loc_name}城邦功勳 +{r.get('standing', 1)}", style="gold1")
        if ev["promoted"]:
            fac, rank = ev["promoted"]
            ui.message(f"  ★ 你在{gamedata.factions[fac]['name']}晉升為「{rank}」!", style="bold magenta")
            if ev.get("stipend"):
                ui.message(f"  ◈ 晉升俸祿 {ev['stipend']} 金", style="yellow")
        # R108:朝聖首次走完 → 佩利納爾異象(只在旗標「首次寫入」時播,repeatable 重走不重播)
        if "pilgrim_vision" in (ev.get("new_flags") or []):
            ui.rule("異象")
            ui.message("走完九神之路的那夜,夢裡有白金羽影與一柄斷劍 —— 一名披甲的亡靈向你俯身低語:"
                       "「聖十字軍的遺物散落人間……去安維爾的小修道院,潔身者方見其路。」", style="bold cyan")


# ======================================================================
# 事件引擎(DESIGN 3.8)
# ======================================================================
def _event_check_chips(state: GameState, opt: dict) -> list[dict] | None:
    """R196:有技能判定的事件選項附金色 chip「成功率 N%」(沿用說服選單先例)。

    機率直接取 events.check_chance —— 與 resolve_check 實擲同一函式(預覽 = 實擲);
    四捨五入顯示(int() 會把 0.58 顯示成 57%)。無檢定回 None → 維持 2-tuple 選項(逐位元組同舊)。"""
    chk = opt.get("check")
    if not chk:
        return None
    return [{"text": f"成功率 {ui.pct(events.check_chance(state.player, chk))}%", "tone": "gold"}]


def run_event(state: GameState, gamedata: GameData, event_id: str) -> str | None:
    """呈現一個事件並結算所選選項。回傳 'dead'(若觸發的戰鬥致死)或 None。"""
    e = gamedata.events[event_id]
    ui.event_panel(e)

    opts = []
    for i, opt in enumerate(e["options"]):
        if not events.option_available(state.player, gamedata, opt):
            continue
        chips = _event_check_chips(state, opt)
        opts.append((str(i), opt["text"], chips) if chips else (str(i), opt["text"]))
    if not opts:                       # 全部選項都不符資格(理論上事件應留安全選項)
        ui.message("你權衡之後,選擇了離開。", style="grey70")
        return None
    idx = int(ui.menu("你要怎麼做?", opts))
    opt = e["options"][idx]

    if "check" in opt:
        ok = events.resolve_check(state.player, opt["check"], state.rng)
        branch = opt["check"]["success" if ok else "failure"]
        ui.message(branch.get("text", "成功!" if ok else "失敗……"),
                   style="green" if ok else "yellow")
        result = events.apply_effects(state, gamedata, branch.get("effects", []), state.rng)
    else:
        result = events.apply_effects(state, gamedata, opt.get("effects", []), state.rng)

    for m in result["messages"]:
        ui.message(m)
    ui.show_events(result["skill_events"], gamedata)     # R197:事件經驗造成的升點 / 可升級 / 里程碑通知(原被吞掉)
    for tid in result["combat"]:
        foe = (camp.local_ambusher(gamedata, state, state.rng) if tid == camp.LOCAL_FOE     # R231:紮營襲擊 = 在地敵人
               else combat.spawn_creature(gamedata, tid, state.rng))
        ui.combat_intro(foe, state.player, gamedata)
        if run_battle(state, gamedata, foe) == "dead":
            return "dead"
    if state.player.health <= 0:       # 例如陷阱傷害致死
        return "dead"
    _report_quests(state, gamedata)
    return None


def maybe_event(state: GameState, gamedata: GameData, context: str, deferred: bool = False):
    """按情境機率擲一次事件。回傳 'dead' / 'fired'(有事件發生)/ None(無)。
    deferred=True(R231,休息用):只擲「會不會發生、發生哪個」,不呈現 —— 回 ("pending", 事件 id) 或 None,由呼叫端挑時點再 run_event
    (休息把事件排進時間線,事件看到的是當下那一刻的英雄;擲骰順序與非 deferred 相同)。"""
    if not state.rng.chance(events.CONTEXT_CHANCE.get(context, 0.0)):
        return None
    eid = events.pick_event(state, gamedata, context, state.rng)
    if eid is None or eid == camp.AMBUSH_EVENT:
        # R231 A1:camp_ambush 仍留在休息事件池,只為保住其他休息事件(夜半竊手…)原本的相對機率;
        # 抽中它不演 —— 紮營襲擊改由 action_rest 的時間線擲(systems/camp.py;抽到不演不多耗一次擲骰)
        return None
    if deferred:
        return ("pending", eid)
    return "dead" if run_event(state, gamedata, eid) == "dead" else "fired"


def _group_name(enemies: list) -> str:
    """把敵群摘要成「強盜×2、野狼」之類的字串。"""
    counts: dict[str, int] = {}
    for e in enemies:
        counts[e.name] = counts.get(e.name, 0) + 1
    return "、".join(f"{n}×{c}" if c > 1 else n for n, c in counts.items())


def _scout_report(state: GameState, gamedata: GameData, enemies: list) -> None:
    """偵查敵情:依偵查技能逐級揭露情報(數量→生命/危險度→偷襲估傷→抗性弱點),並練偵查。"""
    char = state.player
    # 弓手「獵手偵察」里程碑:無 scout 技能也視同偵查 50(獵人之眼);取兩者高者
    sk = max(char.skill("scout"), mastery.recon_scout_floor(char, gamedata))
    ui.rule("偵查敵情")
    if sk < 20:
        ui.message(f"你壓低身形觀察,但看不真切 —— 約莫有 {len(enemies)} 個敵人。"
                   "(偵查越高,看得越清楚)", style="grey70")
    else:
        for e in enemies:
            parts = [e.name, f"生命 {int(e.health)}/{e.max_health}", f"危險度 {e.danger}"]
            if sk >= 50:
                low, est, high = combat.sneak_damage_range(char, gamedata, e)   # 與實擲同一條計算;傷害骰有高低,別把「有機會」說成「一定」
                verdict = ("可一擊斃命" if low >= e.health else "有機會一擊斃命" if high >= e.health
                           else "重傷但秒不掉" if est >= e.health * 0.5 else "搔癢而已")
                parts.append(f"偷襲約 {est} 傷 → {verdict}")
            if sk >= mastery.recon_reveal_threshold(char, gamedata) and e.resist:   # 「洞察弱點」降門檻 75→50
                weak = [magic._ELEMENT_CN.get(k, k) for k, v in e.resist.items() if v < 0]
                tough = [magic._ELEMENT_CN.get(k, k) for k, v in e.resist.items() if v >= 50]
                if weak:
                    parts.append("弱點:" + "/".join(weak))
                if tough:
                    parts.append("抗:" + "/".join(tough))
            ui.message("· " + "  |  ".join(parts), style="white")
    ui.show_events(progression.use_skill(char, gamedata, "scout", formulas.COMBAT_SNEAK_XP), gamedata)


def _approach_prep(char: Character, gamedata: GameData, got_drop: bool, surprise: bool = False) -> tuple[int, bool]:
    """入戰前備戰預算(offer_battle / action_murder 共用單一出處):潛近成功且未被伏擊 → 偵查備戰(偵查技能 + 先機在握等 prep_bonus);
    其餘(潛近失敗 / 遭伏擊)→ R187 臨危備戰 alert_prep(未選 = 0)。回傳 (預算, 是否倉促備戰)。兩條預算互斥、不疊加。"""
    calm = got_drop and not surprise
    pb = (formulas.prep_budget(char.skill("scout")) + mastery.prep_bonus(char, gamedata)) if calm \
        else mastery.alert_prep(char, gamedata)
    return pb, not calm


def offer_battle(state: GameState, gamedata: GameData, enemies, ambush_chance: float = 0.25,
                 surprise: bool = False, mounted: bool = False, recruit: str | None = None) -> str | None:
    """呈現遭遇 → 接戰 / 偵查 / 潛行撤退。回傳結果或 None(撤退成功,未交戰)。

    接戰時擲「入場潛行檢定」決定有無開場偷襲(吃潛行/敵警覺/敵數/護甲/夜間/偵查)。
    surprise=True(被伏擊)大幅扣減先機 → 受害者難以反偷襲加害者。
    ambush_chance 保留作簽名相容(舊呼叫端傳入);避戰已改為吃潛行/速度的潛行撤退。
    """
    if not isinstance(enemies, list):
        enemies = [enemies]
    char = state.player
    lycanthropy.sync_beast_form(char, state, gamedata)   # 偵查估傷前對齊獸形快取(時間可能已推進過時效)
    name = _group_name(enemies)
    night = state.time.hour < 6 or state.time.hour >= 21
    ui.combat_intro(enemies[0], state.player, gamedata)
    if len(enemies) > 1:
        ui.message(f"來者不止一個 —— 你面對的是:{name}!", style="bold red")
    if surprise:
        ui.message("猝不及防 —— 你已陷入埋伏,難以搶得先機!", style="bold red")
    scouted = False
    if spellfx.is_detecting(char):   # R104 偵知生物:預先揭露敵情 + 給偵查先機(scouted),消耗一場
        ui.message("偵知之術在你感官中亮起 —— 你早已看清對手的位置與虛實。", style="cyan")
        _scout_report(state, gamedata, enemies)
        scouted = True
        spellfx.consume_detect(char)
    while True:
        apct = ui.pct(combat.stealth_approach_chance(char, enemies, gamedata, night, scouted, surprise))
        opts = [("fight", f"接戰（偷襲先機 {apct}%)")]
        if not scouted and not surprise:
            opts.append(("scout", "偵查敵情(看清敵情並提升偷襲先機)"))
        if dialogue.can_intimidate(gamedata, enemies):       # 全為弱人形敵(盜匪)→ 可口才喝退
            ipct = ui.pct(dialogue.intimidate_chance(char, enemies, night, gamedata))
            opts.append(("intimidate", f"威嚇喝退(口才,成功率 {ipct}%)"))
        if recruit and not factions.is_member(char, recruit):   # 教徒招募:口才說服可入會(否則開打)
            opts.append(("recruit", f"說服加入(口才,成功率 {ui.pct(dialogue.recruit_chance(char))}%)"))
        rpct = ui.pct(combat.stealth_retreat_chance(char, enemies, gamedata))   # R195:含健步如飛加成(預覽=實擲)
        opts.append(("retreat", f"潛行撤退（成功率 {rpct}%)"))
        choice = ui.menu(f"要與{name}交戰嗎?", opts)
        if choice == "scout":
            _scout_report(state, gamedata, enemies)
            scouted = True
            continue
        if choice == "intimidate":
            r = dialogue.intimidate(char, gamedata, enemies, night, state.rng)
            state.time.advance(r["hours"])
            ui.show_events(r["skill_events"], gamedata)
            if r["ok"]:                                       # 喝退成功 → 避戰(無戰利/擊殺/xp 來自敵)
                ui.message("你冷然報出幾個名號、目光如刀 —— 對方面面相覷,終於悻悻退去。", style="green")
                return None
            ui.message("對方非但不退,反被你激怒,拔刀撲上!", style="red")
            return run_battle(state, gamedata, enemies, alerted=True, mounted=mounted)
        if choice == "recruit":
            r = dialogue.recruit_persuade(char, gamedata, state.rng)
            state.time.advance(r["hours"])
            ui.show_events(r["skill_events"], gamedata)
            if r["ok"]:
                if ui.confirm("赤袍信徒低語:「達貢在等你。」 —— 加入神話黎明?"):
                    factions.join(char, recruit)
                    ui.message(f"你誦下達貢的誓言,成為神話黎明的「{factions.rank_name(char, gamedata, recruit)}」"
                               " —— 信徒引你望向湖深處,神話黎明聖殿就此向你顯現。", style="bold green")
                    return None
                ui.message("你婉拒了皈依 —— 信徒臉色一沉,赤刃出鞘!", style="red")
                return run_battle(state, gamedata, enemies, alerted=True, mounted=mounted)
            ui.message("你的言辭未能取信 —— 信徒拔刀撲上!", style="red")
            return run_battle(state, gamedata, enemies, alerted=True, mounted=mounted)
        if choice == "retreat":
            if combat.try_stealth_retreat(char, enemies, state.rng, gamedata):
                ui.message("你悄無聲息地退入暗處,沒有驚動任何人。", style="grey70")
                return None
            ui.message("撤退失敗 —— 敵人發現了你,且已有戒備!", style="red")
            return run_battle(state, gamedata, enemies, alerted=True, mounted=mounted)
        # 接戰 → 入場潛行檢定:成功取得開場偷襲先機,失敗則敵人警覺(無偷襲)
        got_drop = combat.try_stealth_approach(char, enemies, state.rng, gamedata, night, scouted, surprise)
        if got_drop:
            ui.message("你屏息潛近,敵人渾然未覺 —— 搶得致命先機!", style="bold green")
        else:
            ui.message("你的接近被察覺了,沒能搶到偷襲的先機。", style="yellow")
        # 偵查掙得的備戰空間:潛近成功且未被伏擊時,依偵查技能換得開戰前準備
        pb, hurried = _approach_prep(char, gamedata, got_drop, surprise)   # R187 臨危備戰(與先機在握互補、不疊加)
        return run_battle(state, gamedata, enemies, alerted=not got_drop, prep_budget=pb, mounted=mounted,
                          hurried_prep=hurried)


def _maybe_sunburn(state: GameState, gamedata: GameData, hours: int) -> None:
    """吸血鬼在戶外、白天活動 hours 小時 → 陽光灼傷(不致死,只削血)。"""
    burn = vampirism.expose_to_sun(state, gamedata, hours)
    if burn:
        ui.message(f"烈日炙烤著你不死的血肉 —— 灼傷 {burn} 點生命。", style="red")


def action_explore(state: GameState, gamedata: GameData) -> str | None:
    """荒野探索:隨機遭遇一隻敵人(回傳 'dead' 表示陣亡)。"""
    player = state.player
    if player.fatigue < formulas.ATTACK_FATIGUE_COST:
        ui.message("你太疲憊了,先休息再出發吧。", style="yellow")
        return None
    state.time.advance(1)
    _maybe_sunburn(state, gamedata, 1)
    ev = maybe_event(state, gamedata, "explore")    # 探索可能引發奇遇而非戰鬥
    if ev == "dead":
        return "dead"
    if ev == "fired":
        return None
    # 神話黎明招募:阿留斯湖洞窟(凱瓦奇陷落後信徒現身),非會員且可入會 → 有機率遇上教徒,口才可入會
    if (player.location_id == "lake_arrius_caverns"
            and politics.DAEDRIC_UNLOCK_EVENT in getattr(player, "world_events_fired", [])
            and not factions.is_member(player, "mythic_dawn")
            and factions.join_block_reason(player, gamedata, "mythic_dawn") is None
            and state.rng.chance(0.5)):
        cultists = [combat.spawn_creature(gamedata, "mythic_dawn_acolyte", state.rng) for _ in range(2)]
        ui.message("湖畔陰影裡走出幾名赤袍人 —— 神話黎明的信徒,正不動聲色地打量著你。", style="red")
        return offer_battle(state, gamedata, cultists, recruit="mythic_dawn", mounted=True)
    danger = world.current_location(player, gamedata).get("danger", 1)
    hunt = quests.active_hunt_target(player, gamedata, player.location_id)   # R109:狩獵中的劇情敵目標
    if hunt is not None and state.rng.chance(world.HUNT_ENCOUNTER_CHANCE):
        enemies = [combat.spawn_creature(gamedata, hunt, state.rng)]         # 任務啟動 → 狩獵高機率遇到目標
    else:
        enemies = combat.random_encounter_group(gamedata, player.level, state.rng, max_danger=danger + 1,
                                                biome=world.current_location(player, gamedata).get("biome"))
    return offer_battle(state, gamedata, enemies, mounted=True)   # 野外探索=騎乘語境(坐騎戰技生效)


def end_run(state: GameState, gamedata: GameData, ending: str) -> None:
    """結束此生:呈現傳奇總結;依模式決定是否抹除存檔。

    ending = 'death'(陣亡)或 'retire'(隱退)。
    """
    c = state.player
    if ending == "death":
        ui.rule("陣亡")
        ui.message(f"{c.name} 倒下了……一生的冒險就此終結。", style="bold red")
    else:
        ui.rule("隱退")
        ui.message(f"{c.name} 卸下行囊,從此歸隱山林。", style="yellow")

    s = legacy.compute(state, gamedata, ending=ending)
    ui.legacy_screen(s)

    # 名人堂(R160):走完一生(隱退,或傳奇模式殞落)即留名 —— 尤其傳奇死亡下方會抹除槽位,
    # 名人堂讓被永久抹除的英雄仍留傳於世。冒險陣亡=回上次存檔續命(非終局)→ 不留名,避免重複記錄。
    if hall.is_terminal(ending, state.game_mode):
        hall.record(s, state.game_mode)

    if ending == "retire" and _active_save is not None:
        state.save(_active_save)   # G:隱退保存最終狀態 → 名冊/繼續反映實際隱退點(非上次手動存檔·審查修)
    if state.game_mode == GameState.LEGEND and ending == "death":
        if _active_save is not None:
            _active_save.unlink(missing_ok=True)   # 傳奇模式死亡:永久抹除該角色槽位(隱退保留)
        ui.message("【傳奇模式】此生已成定局,存檔已封存。", style="magenta")
    elif ending == "death" and state.game_mode == GameState.ADVENTURE and _active_save is not None and _active_save.exists():
        ui.message("(冒險模式:可從主選單選此角色,回到上次存檔點。)", style="grey70")


# ======================================================================
# 旅行
# ======================================================================
ROUTE_BLOCKED_NOTE = "避險設定下無路可通"                  # R180:清單/提示共用字樣(前端地圖同字)


def _route_caution_option(char) -> tuple[str, str]:
    """R180 旅行選單/地圖共用的「路線偏好」切換項。"""
    return ("__caution__", f"🛡 路線偏好:{world.ROUTE_CAUTION_LABEL[world.route_caution(char)]}(切換)")


def _cycle_route_caution(char) -> None:
    tier = world.cycle_route_caution(char)
    label = world.ROUTE_CAUTION_LABEL[tier]
    tail = ("自動趕路一律取最短路。" if tier == "off"
            else "自動趕路只過濾途中經過的地點,目的地本身不受限。")
    ui.message(f"路線偏好改為「{label}」—— {tail}", style="grey70")


def _travel_hours_label(char, gamedata: GameData, base_hours: int) -> str:
    """R197 旅行選單的時數標示 = 實際時數(套用運動 / 坐騎 / 星座 / 同伴 / 神殿旅速;與真正出發同一個
    `world.travel_hours` → 預覽 = 實擲);有差異才附「·原 N」(沒有加速來源 → 與 R197 前逐位元組同)。"""
    actual = world.travel_hours(char, gamedata, base_hours)
    return f"{actual} 時" if actual == base_hours else f"{actual} 時·原 {base_hours}"


def action_travel(state: GameState, gamedata: GameData) -> str | None:
    char = state.player
    while True:
        topts = world.travel_options(char, gamedata)
        adj = {dest for dest, _h in topts}
        targets = ui._quest_target_location_set(char, gamedata)   # R125:進行中任務目標地(指路 ◎)
        opts = [(dest, f"{'◎ ' if dest in targets else ''}{gamedata.location(dest)['name']}"
                       f"（{_travel_hours_label(char, gamedata, h)}{' · 任務' if dest in targets else ''})")
                for dest, h in topts]
        # R125 導航:前往任務目標捷徑(有可達的非相鄰任務目標時)——引擎 BFS 已就緒,只是過去 UI 不讓走。
        # R180:以「不設限」的可達性決定要不要顯示,免得目標因避險設定而無聲消失(進去後會標明無路可通)。
        goal = [t for t in targets if t != char.location_id and t not in adj
                and world.route_to(char, gamedata, t, caution="off")]
        if goal:
            opts.append(("__goal__", "🎯 前往任務目標(自動趕路)"))
        opts.append(("__far__", "🧭 長途前往(城鎮/任務目標 · 沿途自動趕路)"))
        opts.append(_route_caution_option(char))
        dest = ui.menu("前往何處?", opts, allow_back=True)
        if dest == "__caution__":
            _cycle_route_caution(char)
            continue
        if dest is None:
            return None
        if dest == "__goal__":
            return _action_goal_travel(state, gamedata, goal)
        if dest == "__far__":
            return _action_long_travel(state, gamedata, adj)
        return _travel_to(state, gamedata, dest)


def action_map(state: GameState, gamedata: GameData) -> str | None:
    """互動世界地圖:emit 帶可達性中繼的地圖 → 面板內點地點可直接前往(route:<lid>),
    或走清單退路(鍵盤/無法點地圖時)。回 'dead'(身亡)/ None。

    marker 只選取看設施(維持 showInfo/拖曳);旅行由 `.mapinfo` 面板按鈕觸發 → submit 'route:<lid>'
    → 走 `_travel_route`(R114D BFS 逐跳趕路,單跳亦正確)。抵達/途中遇襲中斷後迴圈以新位置重繪。"""
    while True:
        reach = world.routes_from(state.player, gamedata, actual=True)   # 一次 BFS:{lid:(hops,實際 hours)}(R197:套旅速)
        # R180:放寬到不限才到得了的地點 = 被路線偏好擋下 → 地圖標「避險設定下無路可通」(不給前往鍵)
        blocked = (set(world.routes_from(state.player, gamedata, caution="off")) - set(reach)
                   if world.route_caution(state.player) != "off" else set())
        ui.world_map(state.player, gamedata, reach, blocked)   # emit map view(帶旅行中繼)
        extra = ["route:" + lid for lid in reach]              # 面板前往按鈕的合法 key(grouped extra_keys)
        groups = [("", [("__list__", "📋 從清單前往(鍵盤模式)"), _route_caution_option(state.player),
                        ("__back__", "← 返回")])]
        choice = ui.grouped_menu("世界地圖 —— 點地點看設施,可直接前往", groups, extra_keys=extra)
        if choice == "__back__":
            return None
        if choice == "__caution__":                            # 切換後以新偏好重算可達性並重繪
            _cycle_route_caution(state.player)
            continue
        if choice == "__list__":                               # 清單退路(鍵盤/無障礙):複用既有旅行選單
            if action_travel(state, gamedata) == "dead":
                return "dead"
            continue
        if choice.startswith("route:"):
            if _travel_route(state, gamedata, choice[len("route:"):]) == "dead":
                return "dead"
            # 抵達 / 途中遇襲中斷 → 迴圈以當前(可能中途)位置重繪地圖,可歇息再續


def _action_goal_travel(state: GameState, gamedata: GameData, targets: list) -> str | None:
    """R125 🎯 前往任務目標:單一目標直接趕路,多個則列選(BFS 逐跳自動趕路)。"""
    char = state.player
    locs = gamedata.world["locations"]
    entries = []
    for t in targets:
        loc, path = locs.get(t), world.route_to(char, gamedata, t)
        if loc and path:
            entries.append((t, loc, len(path), world.route_hours_actual(char, gamedata, path)))
        elif loc and world.route_blocked(char, gamedata, t):               # R180:照列,選了會說明原因
            entries.append((t, loc, None, None))
    if not entries:
        ui.message("目前沒有可趕路前往的任務目標。", style="grey70")
        return None
    entries.sort(key=lambda d: (d[2] is None, d[2] or 0, d[1]["province"], d[1]["name"]))   # 可達在前;近→省→名
    if len(entries) == 1:
        return _travel_route(state, gamedata, entries[0][0])
    opts = [(t, f"◎ {loc['province']} · {loc['name']}"
                + (f"（{hops} 段 · 約 {hrs} 時)" if hops is not None else f"（{ROUTE_BLOCKED_NOTE})"))
            for t, loc, hops, hrs in entries]
    pick = ui.menu("前往哪個任務目標?(沿途遇襲/變故會停下)", opts, allow_back=True)
    return _travel_route(state, gamedata, pick) if pick else None


def _action_long_travel(state: GameState, gamedata: GameData, adj: set) -> str | None:
    """長途前往:列出可達、非相鄰的目的地 —— 已到訪城/鎮 + 進行中任務目標地(含地城/未訪點·◎),
    BFS 逐跳自動趕路(引擎 route_to 只經可見地點,已測)。"""
    char = state.player
    locs = gamedata.world["locations"]
    targets = ui._quest_target_location_set(char, gamedata)
    cand = {lid for lid in char.visited_locations
            if (l := locs.get(lid)) and l["type"] in ("city", "town")} | set(targets)
    dests = []
    for lid in cand:
        loc = locs.get(lid)
        if not loc or lid == char.location_id or lid in adj or not world.is_visible(char, gamedata, lid):
            continue
        path = world.route_to(char, gamedata, lid)
        if path:
            dests.append((lid, loc, len(path), world.route_hours_actual(char, gamedata, path), lid in targets))
        elif world.route_blocked(char, gamedata, lid):                     # R180:照列,選了會說明原因
            dests.append((lid, loc, None, None, lid in targets))
    if not dests:
        ui.message("目前沒有可長途前往之處(近處請用一般旅行)。", style="grey70")
        return None
    # 決定性:任務目標優先(◎)→省→可達在前→跳數→名
    dests.sort(key=lambda d: (not d[4], d[1]["province"], d[2] is None, d[2] or 0, d[1]["name"]))
    opts = [(lid, f"{'◎ ' if tgt else ''}{loc['province']} · {loc['name']}"
                  + (f"（{hops} 段 · 約 {hrs} 時{' · 任務' if tgt else ''})" if hops is not None
                     else f"（{ROUTE_BLOCKED_NOTE}{' · 任務' if tgt else ''})"))
            for lid, loc, hops, hrs, tgt in dests]
    pick = ui.menu("長途前往何處?(沿途遇襲/變故會停下)", opts, allow_back=True)
    if pick is None:
        return None
    return _travel_route(state, gamedata, pick)


def _travel_to(state: GameState, gamedata: GameData, dest: str) -> str | None:
    """前往相鄰地點一步(供旅行選單與 hub/地點卡的可點出口共用)。回傳 'dead' 或 None。
    (R114D:對外契約不變;內部委派 `_travel_hop`,其 'fought' 對單跳等同 None。)"""
    return "dead" if _travel_hop(state, gamedata, dest) == "dead" else None


def _travel_hop(state: GameState, gamedata: GameData, dest: str) -> str:
    """走一步到相鄰 `dest`(含途中埋伏/遭遇 + 抵達事件/衛兵/圍捕/奇遇)。
    回 'dead'(身亡)/ 'fought'(本跳**真的打了一場**:埋伏/遭遇/衛兵盤查/詛咒圍捕/事件戰鬥
    任一,靠 run_battle 計數偵測 → 偵查/撤退/威嚇未交戰則不算)/ 'clear'(平安通過)。
    供 `_travel_to`(單跳)與 `_travel_route`(長途逐跳,遇戰中斷交還控制)共用。"""
    _b0 = getattr(state, "battles_fought", 0)   # R114D:本跳前的實戰數 → 末尾比對判「是否打過」
    interrupted = False   # R114D:遇到「懲罰類」敵意遭遇(即使逃/繳/服刑未開打)也中斷長途,不繞過處罰
    _expire_timed_effects(state, gamedata)   # R231 階段 3 / R232:長途逐跳之間沒有每圈 update → 每跳起點先收掉到期的限時效果(飽食的腳程 / 抗疾病附帶、羽落術的 +50 負重、限時藥水都不會過期還生效;與手動逐跳等價 —— 審查發現原本只收飽食)
    res = world.travel(state.player, gamedata, dest, state.time, state.rng)
    foe = res["foe"]
    # 路途伏擊:R84 賞金獵人(通緝)優先,否則 R96 宿敵公會打手;觸發則「取代」本趟一般遭遇
    # (一趟最多一場戰);騎馬降低被攔機率。優先序 bounty > guild → 絕不雙觸。
    evade = mounts.encounter_evade(state.player, gamedata)
    heat = crime.active_heat(state.player)
    bounty_ambush = heat >= 1 and state.rng.chance(
        min(0.75, _BOUNTY_HUNT_BASE_CHANCE + 0.12 * (heat - 1)) * (1 - evade))
    g_fid, g_tier, guild_ambush = None, 0, False
    if not bounty_ambush:
        g_fid, g_tier = factions.most_hostile_guild(state.player, gamedata)
        guild_ambush = g_tier >= _GUILD_HOSTILITY_AMBUSH_MIN and state.rng.chance(
            min(0.35, _GUILD_AMBUSH_BASE * g_tier) * (1 - evade))
    if bounty_ambush or guild_ambush:
        foe = None
    if dest not in state.player.visited_locations:   # 已抵達(location_id 已更新)→ 先記足跡,
        state.player.visited_locations.append(dest)  # 即使途中埋伏致死也算到過此地
    ui.message(f"你啟程前往{gamedata.location(dest)['name']}……", style="grey70")
    _maybe_sunburn(state, gamedata, res["hours"])    # 吸血鬼:白天趕路會被日光灼傷
    if res["hours"] < res["base_hours"]:
        ui.message(f"矯健的身手讓旅程縮短到 {res['hours']} 時(原需 {res['base_hours']} 時)。",
                   style="grey70")
    ui.show_events(res["skill_events"], gamedata)
    if bounty_ambush:
        interrupted = True   # R84 賞金獵人=通緝的處罰:不論打贏/逃走都停下(不繞過被獵殺的壓力)
        if _bounty_hunter_ambush(state, gamedata) == "dead":
            return "dead"
    elif guild_ambush:
        interrupted = True   # R96 公會打手=宿敵的處罰:同上
        if _guild_enforcer_ambush(state, gamedata, g_fid, g_tier) == "dead":
            return "dead"
    elif foe is not None:
        # 隨機野獸/盜匪埋伏:非處罰 → 只在「真開打」才停(靠 run_battle 計數);逃/嚇退則續行,免逃隻狼就打斷旅程
        ui.message("途中遭遇了埋伏!", style="yellow")
        result = offer_battle(state, gamedata, foe, ambush_chance=0.4, surprise=True, mounted=True)   # 旅途=騎乘語境
        if result == "dead":
            return "dead"
    ui.message(f"你抵達了{gamedata.location(dest)['name']}。", style="cyan")
    _report_quests(state, gamedata)              # 「抵達」類任務結算

    # 旅途中的奇遇(途中事件)
    if maybe_event(state, gamedata, "travel") == "dead":
        return "dead"

    loc = gamedata.location(dest)
    # 抵達城鎮的見聞事件
    if loc["type"] in ("city", "town"):
        if maybe_event(state, gamedata, "arrive") == "dead":
            return "dead"
    # 帶著賞金進城 → 衛兵盤查(懲罰類:真被攔下盤問〔繳/服刑/反抗/說退〕即中斷長途,不繞過;隱形溜過不算)
    if loc["type"] in ("city", "town") and crime.bounty(state.player, loc["province"]) > 0:
        gc = guard_confrontation(state, gamedata)
        if gc == "dead":
            return "dead"
        if gc == "confronted":
            interrupted = True
    # R50:詛咒被識破 → 衛兵圍捕(高階吸血鬼被看破 / 獸形現於城中)—— 圍捕開打由 run_battle 計數涵蓋
    if loc["type"] in ("city", "town"):
        if _curse_manhunt(state, gamedata) == "dead":
            return "dead"
    # R100:臥底在城鎮被某 B NPC 起疑(低 secrecy → 機率識破 → 指派知情者 + 限時追殺)
    if loc["type"] in ("city", "town"):
        _undercover_detection(state, gamedata)
    # 中斷判定:懲罰類敵意遭遇(interrupted)或本跳真打過一場(run_battle 計數增)→ 'fought'(長途據此停下)
    return "fought" if (interrupted or getattr(state, "battles_fought", 0) > _b0) else "clear"


def _travel_route(state: GameState, gamedata: GameData, dest_final: str) -> str | None:
    """R114D 長途旅行:BFS 逐跳自動前往 `dest_final`,途中埋伏/遭遇 **中斷行程**(停在該地、
    交還控制,讓玩家歇息後再續);身亡則止。回 'dead' 或 None。"""
    path = world.route_to(state.player, gamedata, dest_final)
    if not path:
        if world.route_blocked(state.player, gamedata, dest_final):        # R180:不悄悄改走危險的路
            label = world.ROUTE_CAUTION_LABEL[world.route_caution(state.player)]
            stop = world.route_blocker(state.player, gamedata, dest_final)
            via = (f"最短的路得穿過{gamedata.location(stop)['name']} —— 可以先前往那裡(目的地本身不受限),或"
                   if stop else "可")
            ui.message(f"{ROUTE_BLOCKED_NOTE}:依目前的路線偏好「{label}」,到不了{gamedata.location(dest_final)['name']}。"
                       f"{via}在旅行選單或世界地圖切換「路線偏好」。", style="yellow")
        else:
            ui.message("你已在此地,或無路可通往那裡。", style="grey70")
        return None
    name = gamedata.location(dest_final)["name"]
    if len(path) > 1:
        ui.message(f"你循著長路啟程,取道 {len(path)} 段前往{name}……", style="grey70")
    for hop in path:
        status = _travel_hop(state, gamedata, hop)
        if status == "dead":
            return "dead"
        _warn_overload(state, gamedata)   # R232:途中撿戰利品 / 事件獎勵而超重 → 當下報(長途趕路中途沒有 game_loop 圈,原本要等到抵達;審查發現)
        _warn_lapse(state, gamedata)      # 超重修正:長途途中羽落術 / 飽食的負重加成快到期 → 同樣在每跳之後預警(逐跳之間沒有每圈頂端)
        if status == "fought" and hop != dest_final:   # 途中遇襲且未達終點 → 停下(可歇息後再續行)
            ui.message(f"途中的變故打斷了行程,你在{gamedata.location(hop)['name']}停下腳步 ——"
                       f" 歇息後可再啟程前往{name}。", style="yellow")
            return None
    return None


# ======================================================================
# 地城探索
# ======================================================================
def _resolve_container(state: GameState, gamedata: GameData, container: dict, label: str) -> None:
    if container is None:
        return
    lock = container.get("locked", 0)
    if lock > 0:
        if state.player.beast_form:   # R144 現實邏輯:巨狼之爪捏不住開鎖器
            ui.message("巨狼的利爪捏不住細巧的開鎖器 —— 這鎖只能留給人形的你。", style="grey70")
            return
        picks = inventory.count_item(state.player, "lockpick")
        key = dungeon.lock_key_kind(state.player, gamedata)         # R200:免擲骰的鑰(塔之鑰充能 > 骷髏鑰匙),與 pick_lock 同一判定
        if picks <= 0 and not key:
            ui.message(f"這個{label}上了鎖,而你沒有開鎖器 —— 撬不開(城鎮可買開鎖器)。", style="grey70")
            return
        ch = dungeon.effective_pick_lock_chance(state.player, gamedata, lock)
        how = {"tower": "塔之鑰已蓄勢:必定成功,用掉這次蓄勢", "skeleton": "骷髏鑰匙:必定成功,不耗開鎖器"}.get(key) \
            or f"成功率約 {ui.pct(ch)}%,開鎖器 ×{picks}"
        if not ui.confirm(f"發現一個上鎖的{label}(鎖難度 {lock},{how}),嘗試撬鎖?"):
            return
        auto_pick = False                                # R113:失敗後可選「連試到底」免逐次確認
        while True:
            r = dungeon.pick_lock(state.player, gamedata, lock, state.rng)
            state.time.advance(r["hours"])               # 不耗時(hours 恆 0)
            ui.show_events(r["skill_events"], gamedata)
            if r.get("no_pick"):                         # 開鎖器用盡 → 收手(主成本閘)
                ui.message("你的開鎖器用盡了,只得作罷(城鎮可補開鎖器)。", style="yellow")
                return
            if r["success"]:
                ui.message("骷髏鑰匙輕輕一轉,任何鎖都形同虛設。" if r.get("skeleton_key")
                           else "塔之鑰應驗,鎖無聲而開。" if r.get("tower_key")
                           else "喀噠 —— 鎖開了!(用掉一根開鎖器)", style="green")
                break
            broke = "(折斷了一根開鎖器)" if r.get("broke_pick") else ""
            if r["tired"]:
                ui.message(f"撬鎖失敗{broke},你已精疲力竭 —— 得先歇口氣。", style="yellow")
                return
            if auto_pick:                                # R113 連試:免逐次確認,靠既有終止閘收斂
                ui.message(f"撬鎖失敗{broke},你咬牙再上。", style="grey70")
                continue
            nxt = ui.menu(f"撬鎖失敗{broke}。",
                          [("retry", "再試一次"),
                           ("auto", f"連試到開（或開鎖器用盡/力竭;剩 ×{inventory.count_item(state.player, 'lockpick')})")],
                          allow_back=True)
            if nxt is None:
                return
            if nxt == "auto":
                auto_pick = True
    spoils = dungeon.open_container(state.player, gamedata, container, state.rng)
    ui.message(f"你打開了{label}:", style="green")
    ui.loot_report(spoils, gamedata)


def _trap_dodge_chance(char, gamedata: GameData) -> float:
    """R202 陷阱規避率(單一出處:`_resolve_trap` 的實擲與移動選項 / 結果訊息的預覽共用)。
    敏捷 / 安全 / 幸運為底(上限 0.9),里程碑「機關通曉」避陷保底。念力術(R121)不擲骰、直接免傷 → 呼叫端先判。"""
    dodge = min(0.9, 0.30 + (char.attr("agility") - 40) * 0.01 + char.skill("security") * 0.003
                + formulas.luck_fortune(char.attr("luck")))
    return max(dodge, mastery.trap_floor(char, gamedata))   # 里程碑「機關通曉」:避陷保底


def _trap_step_hint(char, gamedata: GameData, trap: dict) -> str:
    """R202 已揭示未結算的陷阱格(UI 顯 ^):移動前就看到閃避率與失手傷害範圍(念力術 → 免傷)。"""
    if spellfx.is_telekinetic(char):
        return "(^ 機關·念力:免傷)"
    lo, hi = trap.get("damage", [4, 8])
    return f"(^ 機關·閃避 {ui.pct(_trap_dodge_chance(char, gamedata))}%·失手 {lo}–{hi} 傷)"


def _dungeon_move_options(player, gamedata: GameData, grid: dict, z: int, x: int, y: int,
                          explored: list, resolved: list) -> list:
    """地城探索選單的方位選項 [("go:<key>", "往<方位>[(^ 機關·閃避 N%·失手 a–b 傷)]")]。
    R202:已揭示未結算的陷阱格(小地圖顯 ^)→ 移動選項先標閃避率與失手傷害,踏上去前就能評估;
    未揭示的鄰格不標(不洩漏未探明內容),已結算者不標。"""
    opts = []
    for key, label, nx, ny in dungeoncrawl.neighbors(grid, x, y):
        ncell = dungeoncrawl.cell_at(grid, z, nx, ny)
        hint = (_trap_step_hint(player, gamedata, ncell["trap"])
                if explored[z][ny][nx] and not resolved[z][ny][nx] and ncell["type"] == dungeoncrawl.TRAP else "")
        opts.append(("go:" + key, f"往{label}{hint}"))
    return opts


def _resolve_trap(state: GameState, gamedata: GameData, trap: dict) -> None:
    """陷阱格:擲 敏捷/安全/幸運 規避;失敗受少量傷(可被治療,刻意非高致命;極低血才可能致死)。
    避陷/觸發皆鍛鍊 security(learn-by-doing:避陷=用技能 full xp,觸發=從失誤學 少量 xp)。"""
    char = state.player
    base_xp = gamedata.skills["security"]["practice"]["xp"]
    if spellfx.is_telekinetic(char):   # R121 念力術:隔空撥開機關,毫髮無傷(仍鍛鍊 security)
        ui.message("你以念力隔空撥開了機關的機栝,毫髮無傷地越了過去。", style="green")
        ui.show_events(progression.use_skill(char, gamedata, "security", base_xp), gamedata)
        return
    dodge = _trap_dodge_chance(char, gamedata)
    if state.rng.chance(dodge):
        ui.message(f"你察覺地面的機關,及時閃避(閃避率 {ui.pct(dodge)}%)。", style="green")
        ui.show_events(progression.use_skill(char, gamedata, "security", base_xp), gamedata)
        return
    lo, hi = trap.get("damage", [4, 8])
    dmg = state.rng.randint(lo, hi)
    char.health = max(0, char.health - dmg)
    ui.message(f"機關觸發 —— 你閃避不及(閃避率 {ui.pct(dodge)}%),受了 {dmg} 點傷害!", style="red")
    if combat.is_alive(char):   # 對抗審查:陷阱致死則不給 xp(死者不成長,也不回血)
        ui.show_events(progression.use_skill(char, gamedata, "security", base_xp * formulas.SECURITY_FAIL_XP_FRAC), gamedata)


# ---- R146 地城第三互動格:祭壇(風險回報)/碑文(環境敘事)/機關(技能檢定) ----------
def _apply_feature_risk(state: GameState, gamedata: GameData, risk: dict) -> None:
    """特色格風險:直接扣血(比照 _resolve_trap)或暫態技能詛咒(_dungeon_curse·負層·離場即清·R121)。
    curse 只減不加 → 對任意技能安全(不可能餵出偷襲/武器增益)。"""
    char = state.player
    if risk.get("type") == "damage":
        lo, hi = risk["amount"]
        dmg = state.rng.randint(lo, hi)
        char.health = max(0, char.health - dmg)
        ui.message(risk.get("text", "你受了 {dmg} 點傷害。").replace("{dmg}", str(dmg)), style="red")
    elif risk.get("type") == "curse":
        curse = getattr(char, "_dungeon_curse", None)
        if curse is None:
            curse = char._dungeon_curse = {}
        sid = risk["skill"]
        pen = _curse_penalty(char, risk)
        curse[sid] = curse.get(sid, 0) - pen
        ui.message(risk.get("text", f"你的【{gamedata.skills[sid]['name']}】一時遲鈍(−{pen})。"), style="red")


def _curse_penalty(char, risk: dict) -> int:
    """詛咒型風險實際扣多少:magnitude 夾在現有基礎技能內(不使技能低於 0)。`_apply_feature_risk` 與祭壇預覽共用。"""
    return min(char.base_skill(risk["skill"]), risk.get("magnitude", 20))


def _risk_preview_text(char, gamedata: GameData, risk: dict) -> str:
    """R202 祭壇 / 機關失敗代價預覽:damage → 「損血 lo–hi」;curse → 「【技能】−N 直到離開地城」(N 與實際同夾法)。"""
    if risk.get("type") == "damage":
        lo, hi = risk["amount"]
        return f"損血 {lo}–{hi}"
    if risk.get("type") == "curse":
        return f"【{gamedata.skills[risk['skill']]['name']}】−{_curse_penalty(char, risk)} 直到離開地城"
    return ""


def _shrine_offer_label(char, gamedata: GameData, offer: dict) -> str:
    """R202 祭壇選項標籤:原敘述 + 「得 增益標籤·時數 ｜ 代價」(增益標籤取自與 `apply_buff` 同一個 `potion_buff.buff_label`)。"""
    b = offer["buff"]
    gain = f"{potion_buff.buff_label(b['kind'], b['param'], b['magnitude'], gamedata)}·{b['hours']} 小時"
    cost = _risk_preview_text(char, gamedata, offer["risk"]) if offer.get("risk") else "無"
    return f"{offer['label']} —— 得 {gain} ｜ 代價 {cost}"


def _resolve_shrine(state: GameState, gamedata: GameData, feat: dict) -> None:
    """祭壇=風險/回報抉擇:ui.menu 擇一 offer → potion_buff 限時增益(安全池)+ 風險結算。
    返回(不擇)=不驚動它離開(原子探索:離場即棄)。"""
    char = state.player
    ui.message(feat.get("text", ""), style="magenta")
    offers = feat.get("offers") or []
    choice = ui.menu(feat.get("prompt", "祭壇前,你要?"),
                     [(o["key"], _shrine_offer_label(char, gamedata, o)) for o in offers], allow_back=True)
    if choice is None:
        ui.message("你決定不去驚動它,轉身離開。", style="grey70")
        return
    off = next(o for o in offers if o["key"] == choice)
    b = off["buff"]
    label = potion_buff.apply_buff(char, state, gamedata,
                                   b["kind"], b["param"], b["magnitude"], b["hours"])
    ui.message(off.get("gain_text", f"一股力量湧入 —— {label}(限時)。"), style="green")
    if off.get("risk"):
        _apply_feature_risk(state, gamedata, off["risk"])


def _puzzle_chance(char, gamedata: GameData, feat: dict) -> float:
    """R202 機關謎題檢定成功率(單一出處:`_resolve_puzzle` 的實擲與擲骰前的成功率提示共用)。"""
    sid = feat["check"]
    attr_id = gamedata.skills[sid]["attr"]
    diff = feat.get("difficulty", 50)
    return min(0.95, max(0.05,
                         0.30 + (char.attr(attr_id) - 40) * 0.008 + char.skill(sid) * 0.004
                         + formulas.luck_fortune(char.attr("luck")) - diff * 0.006))


def _resolve_puzzle(state: GameState, gamedata: GameData, feat: dict) -> None:
    """機關=技能檢定(比照 _resolve_trap):成功→ open_container 式獎勵 + full xp;失敗→ 風險 + 少量 xp。"""
    char = state.player
    ui.message(feat.get("text", ""), style="cyan")
    sid = feat["check"]
    base_xp = gamedata.skills[sid]["practice"]["xp"]
    chance = _puzzle_chance(char, gamedata, feat)
    ui.message(f"〔{gamedata.skills[sid]['name']}檢定 · 難度 {feat.get('difficulty', 50)} — 成功率 {ui.pct(chance)}%〕", style="grey70")
    if state.rng.chance(chance):
        ui.message(feat.get("success_text", "機關順利解開。"), style="green")
        spoils = dungeon.open_container(char, gamedata,
                                        {"loot": (feat.get("reward") or {}).get("loot", [])}, state.rng)
        ui.loot_report(spoils, gamedata)   # open_container 已入袋
        ui.show_events(progression.use_skill(char, gamedata, sid, base_xp), gamedata)
    else:
        _apply_feature_risk(state, gamedata, feat.get("penalty") or {"type": "damage", "amount": [4, 8]})
        if combat.is_alive(char):   # 致死不給 xp(鏡像 _resolve_trap)
            ui.show_events(progression.use_skill(char, gamedata, sid, base_xp * formulas.SECURITY_FAIL_XP_FRAC), gamedata)


def _resolve_feature(state: GameState, gamedata: GameData, feature_id: str) -> None:
    """R146 第三互動格:依 kind(lore/shrine/puzzle)分派。致傷後由呼叫端檢 is_alive(比照 _resolve_trap)。"""
    feat = gamedata.dungeon_features.get(feature_id)
    if not feat:   # 防呆:陳舊/壞 id 靜默略過(R03)
        return
    kind = feat.get("kind")
    if kind == "lore":
        ui.message(feat.get("text", ""), style=feat.get("style", "cyan"))
    elif kind == "shrine":
        _resolve_shrine(state, gamedata, feat)
    elif kind == "puzzle":
        _resolve_puzzle(state, gamedata, feat)


def _dungeon_scry(state: GameState, gamedata: GameData, grid: dict, z: int, explored: list) -> None:
    """R121 靈視/靈識:對地城當前層任一未探格主動施展揭露(靈視術=單格·靈識術=中心+四鄰)。
    與偵查 25 里程碑互補 —— recon 移動時揭四鄰(近身),scry 主動揭遠格(規劃路線·探明樓梯/首領/機關);
    免耗回合、耗法力、鍛鍊 mysticism。（Phase B:靈識亦用於揭露法術封印。)"""
    player = state.player
    n = grid["n"]
    known = [s for s in player.spells if gamedata.spells[s]["effect"].get("kind") == "scry"]
    if not known:
        return
    targets = [(tx, ty) for ty in range(n) for tx in range(n) if not explored[z][ty][tx]]
    if not targets:
        ui.message("此層已無未探之處可供靈視。", style="grey70")
        return
    afford = [s for s in known if magic.can_cast(player, gamedata, s)]
    if not afford:
        ui.message("法力不足以施展靈視之法。", style="red")
        return
    if len(afford) == 1:
        sid = afford[0]
    else:
        sid = ui.menu("施展哪道靈視之法?", [
            (s, f"{gamedata.spells[s]['name']}（{magic.effective_cost(player, gamedata, s)} 法力 · "
                f"{'中心 + 四鄰' if gamedata.spells[s]['effect'].get('radius') else '單格'})") for s in afford],
            allow_back=True)
        if sid is None:
            return
    topts = [(f"{tx}_{ty}", f"未探格（第 {ty + 1} 排 · 第 {tx + 1} 格)") for tx, ty in targets]
    tkey = ui.menu("靈視哪一格?", topts, allow_back=True)
    if tkey is None:
        return
    tx, ty = (int(v) for v in tkey.split("_"))
    player.magicka -= magic.effective_cost(player, gamedata, sid)
    cells = [(tx, ty)]
    if gamedata.spells[sid]["effect"].get("radius"):
        cells += [(nx, ny) for _k, _l, nx, ny in dungeoncrawl.neighbors(grid, tx, ty)]
    newly = 0
    for cx, cy in cells:
        if not explored[z][cy][cx]:
            explored[z][cy][cx] = True
            newly += 1
    ui.show_events(progression.use_skill(player, gamedata, "mysticism",
                                         gamedata.skills["mysticism"]["practice"]["xp"]), gamedata)
    ui.message(f"{gamedata.spells[sid]['name']} —— 奧術之光探入遠方,{newly} 格幽暗自你心眼中浮現。", style="cyan")


_ORB_CURSE = 40   # R121 念力球反噬:隨機非神秘技能大減幅度(暫態·地城限·夾不低於 0)


def _dungeon_orb_break(state: GameState, gamedata: GameData) -> bool:
    """R121 念力破球:以念力術破除本層懸浮的念力球 → 免反噬。需會念力術 + 足夠法力;耗魔、鍛鍊 mysticism。"""
    player = state.player
    if "telekinesis" not in player.spells:
        ui.message("那顆念力球懸浮於半空、非血肉所能觸及 —— 你需要念力之法(念力術)方能破除。", style="grey70")
        return False
    if not magic.can_cast(player, gamedata, "telekinesis"):
        ui.message("你的法力不足以驅動念力術。", style="red")
        return False
    player.magicka -= magic.effective_cost(player, gamedata, "telekinesis")
    ui.show_events(progression.use_skill(player, gamedata, "mysticism",
                                         gamedata.skills["mysticism"]["practice"]["xp"]), gamedata)
    ui.message("你以念力扣住那顆躁動的念力球,將其力量緩緩導引消散 —— 反噬之危已解。", style="cyan")
    return True


def _apply_orb_curse(state: GameState, gamedata: GameData) -> None:
    """R121 念力球未破 → 反噬:隨機挑一項**非神秘**技能大減(暫態 `_dungeon_curse` 負層·僅地城限·離場即清)。
    優先挑玩家有點數的技能(確保有感)、已反噬者不重複;效果大(−_ORB_CURSE·夾不使技能低於 0)。決定性走 state.rng+sorted。"""
    player = state.player
    curse = getattr(player, "_dungeon_curse", None)
    if curse is None:
        curse = player._dungeon_curse = {}
    pool = sorted(sid for sid in gamedata.skills
                  if sid != "mysticism" and sid not in curse and player.base_skill(sid) > 0)
    if not pool:   # 退路:任何非神秘、未反噬技能(玩家幾無其他技能點的極端情形)
        pool = sorted(sid for sid in gamedata.skills if sid != "mysticism" and sid not in curse)
    if not pool:
        return
    sid = pool[state.rng.randint(0, len(pool) - 1)]
    pen = min(player.base_skill(sid), _ORB_CURSE)   # 夾:反噬本身不使技能低於 0
    curse[sid] = -pen
    ui.message(f"未破的念力球在你身後炸開 —— 一股躁動的反噬湧入四肢百骸,你的【{gamedata.skills[sid]['name']}】"
               f"驟然遲鈍了(−{pen},直到你走出地城)。", style="red")


def action_dungeon(state: GameState, gamedata: GameData) -> str | None:
    """地城探索入口(包一層:任何出口離場都清掉預施的束縛兵刃)。審查 R204 minor-1:戰外沒有任何 tick,殘留的束縛效果會讓
    `inventory.armor_equip_block` 無限期擋住裝盾(直到下一場戰鬥才清);其餘預施效果離場後本就無作用(進戰清空),只清束縛這一類有「握法」副作用者。"""
    try:
        return _action_dungeon(state, gamedata)
    finally:
        state.player.active_effects[:] = [e for e in state.player.active_effects if e.get("kind") != "bound_weapon"]


def _action_dungeon(state: GameState, gamedata: GameData) -> str | None:
    """格子探索地城 —— **視為戰鬥情境**的自足子迴圈(維持盟友清單 + 回合制效果計時)。

    清空末層 boss = 肅清(record_dungeon_clear);離開/逃跑/死亡皆不計。
    原子探索:格子進場現生、離場即棄(零新存檔欄)。boss 死亡 → 寶藏自動解鎖。
    可預施增益 / 預召喚召喚物(隨移動逐回合衰減,經 carry_allies/preserve_buffs 帶進觸發戰鬥);
    偵查 perk → 探明四鄰;每探明一新格 → 少量偵查 xp。
    """
    player = state.player
    loc = world.current_location(player, gamedata)
    # R111 再滋擾:已清地城隔時被新勢力重踞 → 用變體 spec(monsters/boss/loot 換血);
    # 掃蕩重踞頭目得其自帶較小寶藏(首通大寶藏仍唯一)。cleared_dungeons 恆不動(單調)。
    infested = dungeon.is_reinfested(player, gamedata, loc["dungeon"], state.time.absolute_hours())
    spec = dungeon.effective_spec(gamedata, loc["dungeon"], infested)
    # 首次肅清才給保證戰利品(boss 寶藏 + 一般格寶箱)→ 反「重訪刷寶」:已清地城再衝,
    # 怪物/陷阱照常(戰鬥 XP/掉落是有風險的正常 grind),但寶箱與寶藏皆已被你搬空。
    first_clear = loc["dungeon"] not in player.cleared_dungeons
    grid = dungeoncrawl.generate(spec, gamedata, state.rng)
    n, m = grid["n"], grid["m"]
    explored = [[[False] * n for _ in range(n)] for _ in range(m)]
    resolved = [[[False] * n for _ in range(n)] for _ in range(m)]
    z = x = y = 0
    battle = {"allies": []}   # 戰鬥情境:預召喚物(transient,不入持久同伴;隨移動衰減)
    has_orbs = bool(spec.get("orbs"))   # R121 念力球:每層懸一顆·念力術破之,否則下樓/決戰時反噬(隨機非神秘技能大減·暫態)
    orb_broken = [False] * m
    player._dungeon_curse = {}          # 暫態反噬層(離場於呼叫端清·不入檔;byte-identical:非 orb 地城恆空)
    ui.message(f"你踏入了{gamedata.dungeons[loc['dungeon']]['name']}的幽暗深處……（{n}×{n} 格 · 共 {m} 層）", style="magenta")
    if infested:
        rb = dungeon.reinfest_block(gamedata, loc["dungeon"]) or {}
        ui.message(rb.get("desc") or "（你肅清過的此地,如今又被新的勢力盤踞 —— 掃蕩牠們的頭目,奪回被囤積的財貨。）",
                   style="yellow")
    elif not first_clear:
        ui.message("（你早已肅清此地 —— 首領寶藏已被你取走;一般寶箱與機關則隨歲月重新佈設,游蕩的新怪亦不少。）", style="grey70")

    def reveal_and_train(zz, xx, yy):
        """標記 (xx,yy) 及(有偵查 perk 時)四鄰為已探;每「新探明」格授少量偵查 xp(已探不重複給)。"""
        cells = [(xx, yy)]
        if mastery.has_recon_perk(player, gamedata):   # 偵查 25 里程碑:移動時揭四鄰(靈視/靈識 scry 則對遠格主動揭露,互補)
            cells += [(nx, ny) for _k, _l, nx, ny in dungeoncrawl.neighbors(grid, xx, yy)]
        newly = 0
        for cx, cy in cells:
            if not explored[zz][cy][cx]:
                explored[zz][cy][cx] = True
                newly += 1
        if newly:
            ui.show_events(progression.use_skill(player, gamedata, "scout",
                                                 newly * formulas.DUNGEON_REVEAL_SCOUT_XP), gamedata)

    def case_layer(zz):
        """賊眼·窺探(security_100):進該層即揭所有陷阱/上鎖寶箱格(不含怪/樓梯/首領);
        零回合、不結算、不發 scout xp(守 security≠scout 界線)。UI 自動顯 ^/$(已探未結算)。"""
        if not mastery.has_dungeon_casing(player, gamedata):
            return
        for cy in range(n):
            for cx in range(n):
                if grid["layers"][zz][cy][cx]["type"] in (dungeoncrawl.TRAP, dungeoncrawl.CONTAINER):
                    explored[zz][cy][cx] = True

    def tick_turn() -> bool:
        """行動 1 格 = 1 回合:玩家增益 + 召喚物 summon_turns/效果衰減。回 True = 玩家陣亡(DoT)。"""
        for msg in magic.tick_effects(player, gamedata):
            ui.message(msg, style="grey70")
        for a in battle["allies"]:
            for msg in magic.tick_effects(a, gamedata):   # 召喚物的 DoT/再生也報(與玩家 tick 對稱)
                ui.message(msg, style="grey70")
        keep, gone = combat.tick_summons(battle["allies"])   # R203:與戰鬥每輪遞減同一出處
        for a in gone:
            ui.message(f"{a.name}的身影消散了。", style="grey70")
        battle["allies"][:] = keep
        return not combat.is_alive(player)

    def sync_allies():
        """戰後重濾預召喚物為存活且未逾時者(run_battle 已就地更新其 HP/summon_turns)。"""
        battle["allies"][:] = [a for a in battle["allies"]
                               if combat.is_alive(a) and (a.summon_turns is None or a.summon_turns > 0)]

    def announce_orb(zz):
        """R121 念力球:提示本層懸浮之球(未破則離層/決戰時反噬)。"""
        if has_orbs and not orb_broken[zz]:
            ui.message("本層深處懸浮著一顆躁動的念力球 —— 以念力術破之,否則離開此層時將遭反噬(隨機大減一項非神秘技能,直到你走出地城)。", style="magenta")

    reveal_and_train(z, x, y)   # 進場格(不耗回合)
    case_layer(z)               # 賊眼·窺探:進場層即揭該層陷阱/寶箱
    announce_orb(z)

    while True:
        cell = dungeoncrawl.cell_at(grid, z, x, y)
        fresh_cell = not resolved[z][y][x]
        # R167 未解3:進格先重畫小地圖(@ 已移到新格)再結算 → 撬鎖/機關的確認選單顯示新格而非舊格。
        # 戰鬥格例外(combat 接管 #screen,先畫會與戰況卡疊 render)→ 改由戰後重畫(見下)。
        # 一格至多一次 dungeon_grid:結算若彈出提示則被該幀消耗、無提示則與探索選單同幀,皆不重疊。
        combat_cell = fresh_cell and cell["type"] in (dungeoncrawl.MONSTER, dungeoncrawl.BOSS)
        if not combat_cell:
            ui.status_line(state, gamedata, allies=battle["allies"])
            ui.dungeon_grid(grid, z, x, y, explored, resolved)
        if fresh_cell:                                     # 首次進入該格 → 結算內容
            resolved[z][y][x] = True
            t = cell["type"]
            if t == dungeoncrawl.MONSTER:
                foes = [combat.spawn_creature(gamedata, tid, state.rng) for tid in cell["enemies"]]
                res = run_battle(state, gamedata, foes,
                                 carry_allies=battle["allies"], preserve_buffs=True)
                sync_allies()
                if res == "dead":
                    return "dead"
                if res == "fled":
                    ui.message("你逃離了戰鬥,倉皇退出了地城。", style="yellow")
                    state.time.advance(1)
                    return None
            elif t == dungeoncrawl.CONTAINER:
                # 一般寶箱隨機刷新:generate() 每次重入生新寶箱/鎖 → 可重撬(可再生 security 練功 + 戰利品;
                # 首領寶藏仍 first_clear 限定,見下)。自然閘:每撬耗開鎖器(金幣)+ 推進時間 + 游蕩怪風險。
                _resolve_container(state, gamedata, cell["container"], "箱子")
            elif t == dungeoncrawl.TRAP:
                _resolve_trap(state, gamedata, cell["trap"])
                if not combat.is_alive(player):
                    return "dead"
            elif t == dungeoncrawl.FEATURE:   # R146 第三互動格:祭壇/碑文/機關(進格自動觸發)
                _resolve_feature(state, gamedata, cell["feature"])
                if not combat.is_alive(player):   # 祭壇/機關風險可致傷(比照 TRAP)
                    return "dead"
            elif t == dungeoncrawl.BOSS:
                boss = grid["boss"]
                if boss.get("desc"):
                    ui.message(boss["desc"], style="magenta")
                # 教徒終局「逆轉法陣的反噬」:玩家入場即被抽乾(雙方削弱 —— 削弱版達貢由 bestiary 變體承載)。
                # 血量夾 ≥1(不致死);法力/體力砍至三分。重訪照樣反噬(死亡之地位面本就不穩)。
                if loc.get("dungeon") == "dawn_sanctum":
                    player.health = max(1, player.health // 3)
                    player.magicka //= 3
                    player.fatigue //= 3
                    ui.message("逆轉召喚法陣的反噬撕裂你的血肉與心神 —— 你氣力僅存三分,但半成的達貢化身同樣虛弱。", style="yellow")
                if has_orbs and not orb_broken[z]:   # R121 決戰前未破本層念力球 → 反噬(隨機非神秘技能大減)
                    _apply_orb_curse(state, gamedata)
                # R178:具名頭目(boss.named)以圖鑑本名登場;未帶者維持「地城名+首領」(既有地城逐位元組不變)
                boss_name = None if boss.get("named") else f"{spec['name']}首領"
                if boss.get("raw"):   # 已是 elite 的首領以原始強度登場(避免 spawn_boss 再 ×1.6 疊加)
                    foe = combat.spawn_creature(gamedata, boss["enemy"], state.rng)
                    if boss_name:
                        foe.name = boss_name
                else:
                    foe = combat.spawn_boss(gamedata, boss["enemy"], state.rng, name=boss_name)
                res = run_battle(state, gamedata, foe,
                                 carry_allies=battle["allies"], preserve_buffs=True)
                sync_allies()
                if res == "dead":
                    return "dead"
                if res == "fled":                          # 從首領逃離 → 未肅清:不開寶藏、不計清剿、不結算
                    ui.message("你從首領面前倉皇逃離,未能肅清地城。", style="yellow")
                    state.time.advance(1)
                    return None
                if first_clear:
                    # 🔴 首次肅清 → 寶藏「自動解鎖」直接開啟(免開鎖器/免技能,一般格寶箱才走 pick_lock)
                    spoils = dungeon.open_container(player, gamedata, boss.get("treasure") or {}, state.rng)
                    ui.message("首領倒下,守護的寶藏應聲而開 ——", style="bold green")
                    ui.loot_report(spoils, gamedata)
                elif infested:
                    # R111 掃蕩重踞:變體頭目自帶「較小」寶藏(定義於 reinfest 區塊,絕無神器);
                    # mark_purged 把重踞時間戳推進未來 → purge_dungeon 委託據此達標 + 排下一輪滋擾。
                    spoils = dungeon.open_container(player, gamedata, boss.get("treasure") or {}, state.rng)
                    ui.message("重踞的頭目倒下 —— 牠們囤積的財貨歸你了。", style="bold green")
                    ui.loot_report(spoils, gamedata)
                else:                                      # 重訪:首領照常重生再戰,但寶藏早已被你取走
                    ui.message("首領再度倒下,但守護的寶藏早已被你取走 —— 空空如也。", style="grey70")
                ui.message(f"你肅清了{spec['name']}!", style="bold green")
                quests.record_dungeon_clear(player, loc["dungeon"])
                # R111:任何 boss 擊殺皆排下一輪滋擾(無 reinfest 區塊的特殊地城 no-op)——
                # 無條件呼叫治「計時器爬行中到期」邊角(進場快照 not infested、爬行間到期、
                # 殺完原 boss 一出門即刻重踞的怪異觀感);順帶語意自洽:剛掃過的地城,勢力要重新聚集。
                dungeon.mark_purged(player, gamedata, loc["dungeon"], state.time.absolute_hours())
                _report_quests(state, gamedata)
                state.time.advance(1)
                return None

        if combat_cell:                                    # R167 未解3:戰後 #screen 停在戰況卡 → 重畫小地圖供探索選單
            ui.status_line(state, gamedata, allies=battle["allies"])   # 持久狀態條:英雄 + 夥伴 + 召喚物
            ui.dungeon_grid(grid, z, x, y, explored, resolved)  # 小地圖 + 當前格(偵查揭示鄰格內容)
        opts = _dungeon_move_options(player, gamedata, grid, z, x, y, explored, resolved)
        if any(gamedata.spells[s]["target"] == "self" and gamedata.spells[s]["effect"]["kind"] not in ("reanimate", "scry")
               for s in player.spells) and not player.beast_form:    # 僅當有可施的 self 法術才列 cast;獸形不可結印(R144)
            opts.append(("cast", "施法(預施/預召喚)"))
        if any(gamedata.spells[s]["effect"].get("kind") == "scry" for s in player.spells):   # R121 靈視/靈識:對遠格主動揭露
            opts.append(("scry", "🔮 靈識揭露"))
        if has_orbs and not orb_broken[z]:                 # R121 念力球:念力術破之免反噬
            opts.append(("orb", "🌀 念力破球"))
        opts.append(("inventory", "背包"))
        opts.append(("sheet", "角色卡"))
        if player.can_level_up():                          # 地城內也能升級(達門檻即可,免回城)
            opts.append(("levelup", "★ 升級"))
        if cell["type"] == dungeoncrawl.STAIRS:
            opts.append(("descend", f"⬇ 下到第 {z + 2}/{m} 層"))
        opts.append(("leave", "離開地城"))
        choice = ui.menu("地城探索", opts)
        if choice is None or choice == "leave":
            # R113:離開確認 —— 選項與方向鍵相鄰、位號隨鄰格數漂移,誤觸即失全部探索進度
            if not ui.confirm("離開地城?（本次的地圖探索與清怪進度不會保留)"):
                continue
            ui.message("你循來路退出了地城。", style="grey70")
            state.time.advance(1)
            return None
        if choice == "cast":                               # 自由行動(不耗回合)
            action_cast_self(state, gamedata, battle=battle)
        elif choice == "scry":                             # R121 靈視/靈識:自由行動(不耗回合)· 對遠格主動揭露
            _dungeon_scry(state, gamedata, grid, z, explored)
        elif choice == "orb":                              # R121 念力破球:自由行動(不耗回合)· 念力術破本層念力球免反噬
            if _dungeon_orb_break(state, gamedata):
                orb_broken[z] = True
        elif choice == "levelup":                          # 自由行動(不耗回合):安全點主動升級
            action_level_up(state, gamedata)
        elif choice == "inventory":
            action_inventory(state, gamedata)
        elif choice == "sheet":
            action_character_sheet(state, gamedata)
        elif choice == "descend":
            if has_orbs and not orb_broken[z]:             # R121 未破本層念力球 → 下樓時反噬(隨機非神秘技能大減)
                _apply_orb_curse(state, gamedata)
            z += 1
            x = y = 0
            ui.message(f"你拾級而下,來到第 {z + 1}/{m} 層。", style="magenta")
            reveal_and_train(z, x, y)
            case_layer(z)                                  # 賊眼·窺探:新層即揭陷阱/寶箱
            announce_orb(z)                                # R121 新層念力球提示
            if tick_turn():                                # 移動=1 回合(增益/召喚衰減 + DoT 結算)
                return "dead"
        elif choice.startswith("go:"):
            key = choice[3:]
            for k, _l, nx, ny in dungeoncrawl.neighbors(grid, x, y):
                if k == key:
                    x, y = nx, ny
                    break
            reveal_and_train(z, x, y)
            if tick_turn():
                return "dead"


# ======================================================================
# 背包與裝備
# ======================================================================
def _read_book(state: GameState, gamedata: GameData, item_id: str) -> None:
    """閱讀一本「擇徑禁書」(R49:赫麥尤斯·莫拉的無限祕典)——

    三選一永久誓福機制:讀者於力量/暗影/魔法之徑中擇一,授予對應誓福(走通用 boons 層),
    書隨即消耗(Mora 收回)。**選擇永久且不可逆**;未選(返回)則不消耗,可日後再讀。
    UI 留在 main.py(R27:systems 不直呼 ui),比照 action_shrine。
    """
    char = state.player
    d = gamedata.item(item_id)
    eff = d.get("effect") or {}
    if eff.get("type") != "grant_choice" or inventory.count_item(char, item_id) <= 0:
        return
    paths = eff.get("paths") or []
    opts = [(p["boon"], p["label"]) for p in paths
            if p.get("boon") in getattr(gamedata, "boons", {})]
    if not opts:
        return
    ui.message(f"你翻開了{d['name']} —— 書頁自行翻動,墨綠色的字句在眼前重組,"
               "要你擇一徑而行。此選擇永久且不可逆。", style="cyan")
    choice = ui.menu("無限祕典 —— 擇一徑而行(永久且不可逆)", opts, allow_back=True)
    if choice is None:
        return   # 未擇徑:書不消耗,可日後再讀
    boons.grant(char, gamedata, choice)            # 末尾自帶 recompute_max_resources
    inventory.remove_item(char, item_id, 1)        # 書隨即消失(Mora 收回)
    bname = gamedata.boons[choice]["name"]
    ui.message(f"真知如潮水般湧入你的識海 —— 你得到了永久的誓福「{bname}」。"
               f"{d['name']}在你掌中化作墨綠色的霧氣消散,回到了莫拉的書架上。", style="green")


def action_inventory(state: GameState, gamedata: GameData) -> None:
    char = state.player
    while True:
        ui.inventory_panel(char, gamedata)
        if not char.inventory:
            return
        opts = [(s["id"], ui.item_label(gamedata, char, s["id"], s["qty"])) for s in char.inventory]
        item_id = ui.menu("選擇物品(查看/操作)", opts, allow_back=True)
        if item_id is None:
            return
        _item_actions(state, gamedata, item_id)


def _equipped_slot_of(char: Character, item_id: str) -> str | None:
    """找出該物品實際佔用的裝備槽鍵(護甲=slot;飾品=ring1/ring2/amulet)。"""
    for slot, wid in char.equipped.items():
        if wid == item_id:
            return slot
    return None


def _equip_refusal_message(char: Character, gamedata: GameData, item_id: str) -> None:
    """裝備失敗的專屬敘事(R108 聖物戒律 / R56 血裔專屬;其餘走通用)。"""
    d = gamedata.item(item_id)
    if inventory._virtue_locked(char, gamedata, item_id):
        from tesrpg.systems import lycanthropy, vampirism
        if vampirism.is_vampire(char) or lycanthropy.is_werewolf(char):
            ui.message(f"{d['name']}的聖輝灼痛你的手 —— 眾神的聖物拒斥被詛咒的血脈,"
                       "解除詛咒方能執持。", style="red")
        else:
            ui.message(f"{d['name']}在你手中黯淡沉重 —— 「懺悔你的罪行吧!」"
                       "重走朝聖之路洗淨惡名,聖物方肯認你。", style="red")
    elif inventory._vampire_locked(char, gamedata, item_id):
        ui.message(f"{d['name']}唯有血裔方能駕馭。", style="red")
    else:
        why = (inventory.armor_equip_block(char, gamedata, item_id) if d.get("kind") == "armor"
               else inventory.weapon_equip_block(char, gamedata, item_id))   # R202 單一出處:顯示真正原因(R204:束縛兵刃在手裝不了盾等)
        ui.message(f"你無法裝備{d['name']}" + (f":{why}。" if why else "。"), style="grey70")


def _grip_gone_text(gamedata: GameData, gone: list) -> str:
    """R219 裝備訊息:被收起的東西(`inventory.grip_displaced` 的結果;預覽 = 實擲)→「收起了魔族重盾、鋼匕首」;沒有 → ""。"""
    return ("收起了" + "、".join(gamedata.item_name(iid) for _slot, iid in gone)) if gone else ""


def _item_actions(state: GameState, gamedata: GameData, item_id: str) -> None:
    char = state.player
    d = gamedata.item(item_id)
    worn = sum(1 for v in char.equipped.values() if v == item_id)
    acts = []
    if d["kind"] == "weapon" and char.weapon != item_id:
        acts.append(("equip_w", "裝備為手持武器"))
    # 雙持匕首:主手是匕首、此物也是匕首、且持有足夠(同型需 2 把)→ 可作副手
    if (d["kind"] == "weapon" and d.get("archetype") == "dagger" and char.offhand != item_id
            and gamedata.item(char.weapon).get("archetype") == "dagger"
            and inventory.count_item(char, item_id) >= (2 if item_id == char.weapon else 1)):
        acts.append(("equip_off", "雙持(副手匕首)"))
    if char.offhand == item_id:
        acts.append(("unequip_off", "卸下副手"))
    if d["kind"] == "armor" and char.equipped.get(d["slot"]) != item_id:
        acts.append(("equip_a", "穿戴"))
    if d["kind"] == "jewelry" and inventory.count_item(char, item_id) > worn:
        acts.append(("equip_j", "戴上"))
    if worn > 0:
        acts.append(("unequip", "卸下"))
    if d["kind"] == "potion":
        acts.append(("use", "使用"))
    if d["kind"] == "book" and (d.get("effect") or {}).get("type") == "grant_choice":
        acts.append(("read", "閱讀"))
    if item_id in ("moon_sugar", "skooma"):
        acts.append(("dose", "服用(亢奮 ↔ 成癮)"))
    if inventory.is_freight(gamedata, item_id):          # R229 押運貨箱:不能丟,只能放棄押運(違約)或送到
        acts.append(("abandon_freight", "放棄這趟押運(貨箱作廢,違約)"))
    else:
        acts.append(("drop", "丟棄一件"))
    if any(a[0] in ("equip_w", "equip_a") for a in acts):   # 可換裝武器/護甲 → 先呈現換裝對比
        ui.item_compare_panel(char, gamedata, item_id)
    act = ui.menu(d["name"], acts, allow_back=True)
    if act == "equip_w":
        gone = inventory.grip_displaced(char, gamedata, item_id, "weapon")   # R219:先算會收起什麼(裝完就看不到了)
        if not inventory.equip_weapon(char, gamedata, item_id):
            _equip_refusal_message(char, gamedata, item_id)   # R108/R56:鎖裝拒絕(修「假成功」訊息)
        else:
            stats.recompute_max_resources(char, gamedata)   # R05:雙手武器自動卸盾 → 沖掉盾的 fortify/resist 幽靈值
            lead = "你雙手握起了" if inventory.is_two_handed(gamedata, item_id) else "你握起了"
            _gt = _grip_gone_text(gamedata, gone)
            ui.message(f"{lead}{d['name']}" + (f",{_gt}" if _gt else "") + "。", style="green")
    elif act == "equip_off":
        gone = inventory.grip_displaced(char, gamedata, item_id, "offhand")
        if not inventory.equip_offhand(char, gamedata, item_id):
            _equip_refusal_message(char, gamedata, item_id)
        else:
            stats.recompute_max_resources(char, gamedata)   # R219:雙持收起了盾 → 沖掉盾的 fortify/resist
            _gt = _grip_gone_text(gamedata, gone)
            ui.message(f"你以副手握起了另一把{d['name']},擺出雙持架式 —— 傷害大增,但無法再格擋。"
                       + (f"同時{_gt}。" if _gt else ""), style="green")
    elif act == "unequip_off":
        inventory.unequip_offhand(char)
        ui.message("你收起了副手匕首。", style="grey70")
    elif act == "equip_a":
        gone = inventory.grip_displaced(char, gamedata, item_id, "shield") if d.get("slot") == "shield" else []   # R219
        if not inventory.equip_armor(char, gamedata, item_id):
            _equip_refusal_message(char, gamedata, item_id)
        else:
            stats.recompute_max_resources(char, gamedata)   # 套用護甲 fortify/套裝
            _gt = _grip_gone_text(gamedata, gone)
            ui.message(f"你穿上了{d['name']}" + (f",{_gt}" if _gt else "") + "。", style="green")
    elif act == "equip_j":
        if inventory.equip_jewelry(char, gamedata, item_id) is None:
            _equip_refusal_message(char, gamedata, item_id)
        else:
            stats.recompute_max_resources(char, gamedata)   # 套用飾品附魔
            ui.message(f"你戴上了{d['name']}。", style="green")
    elif act == "unequip":
        inventory.unequip(char, _equipped_slot_of(char, item_id))
        stats.recompute_max_resources(char, gamedata)   # 移除護甲/飾品加成
        ui.message(f"你卸下了{d['name']}。", style="grey70")
    elif act == "use":
        msg = inventory.use_item(char, gamedata, item_id, state)
        ui.message(msg or "無法使用。", style="green")
    elif act == "read":
        _read_book(state, gamedata, item_id)
    elif act == "dose":
        res = skooma.dose(state, gamedata, strong=(item_id == "skooma"))
        inventory.remove_item(char, item_id, 1)
        state.time.advance(1)
        cn = {"fatigue": "體力", "health": "生命", "magicka": "法力"}
        bits = "、".join(f"{cn[k]} +{v}" for k, v in res["restored"].items() if v)
        ui.message(f"你服下了{d['name']} —— 一陣暖流竄遍全身,反射與耐力陡然亢奮({res['hours']} 小時)"
                   + (f";{bits}。" if bits else "。"), style="magenta")
        if res["addiction"] >= skooma.WITHDRAWAL_THRESHOLD:
            ui.message(f"……但你越來越離不開這抹甜了(成癮 {res['addiction']})。", style="red")
    elif act == "abandon_freight":
        if not ui.confirm("放棄押運等於違約:貨箱作廢、拿不到運費。確定?"):
            return
        freight.abandon(char, gamedata)
        ui.message("你把貨箱退回商會,這趟押運作廢了。", style="grey70")
    elif act == "drop":
        # R114C:高價品丟棄加確認(與「使用」相鄰易誤點;低價雜物零摩擦)
        if d.get("value", 0) >= DESTROY_CONFIRM_VALUE and not ui.confirm(f"確定丟棄{d['name']}?丟了就沒了。"):
            return
        inventory.remove_item(char, item_id, 1)
        # 丟棄最後一件會自動卸下;若是 fortify 護甲,須重算以移除其加成並夾限當前值
        stats.recompute_max_resources(char, gamedata)
        ui.message(f"你丟棄了一件{d['name']}。", style="grey70")


# ======================================================================
# 城鎮服務:商店 / 旅店 / 訓練師
# ======================================================================
# R114C 經濟 QoL:賣/銷「僅有一件」的高價品(value≥此)才彈確認,防誤點賣掉精品;一般雜貨零摩擦
SELL_CONFIRM_VALUE = 150
# 丟棄/回爐「精品」(value≥此)才彈確認(飾品/魂石/藥水低於此不擾);純安全閘,不影響經濟
DESTROY_CONFIRM_VALUE = 150


_STEAL_KEY = "steal:"    # 行竊選單 key 命名空間(見 action_shop 行竊分支)
_ORDER_KEY = "order:"    # 商會訂貨選單 key 命名空間(R228;理由同 _STEAL_KEY:裸物品 id 會被殘留的買貨 / 賣貨面板列接管)
_PORTER_KEY = "porter:"  # 腳夫寄賣選單 key 命名空間(R229;理由同上)
_FREIGHT_KEY = "freight:"  # 押貨單選單 key 命名空間(R229;理由同上)


def _steal_option_label(char, gamedata: GameData, iid: str, qty: int) -> str:
    """R199 行竊選單每件的標籤:得手率逐件標示,取自與實擲 `crime.steal_item` 同一個 `crime.steal_chance(…, iid)`
    (含 R144 依重量扣減,最多 −0.35)。原本標題只標「不帶物品」的得手率 → 沉重物品實際遠低於預覽
    (例:偷襲 60·保全 40:舊標題 67%,重量 ≥23.4 的物品實際 32%)。
    R202:再標「失手賞金 +N」,取自與實擲同一個 `crime.steal_fine`(失手才會加到當地賞金)。"""
    p = crime.steal_chance(char, gamedata, iid)
    shown = "<1" if 0 < p < 0.005 else ui.pct(p)        # R225 ④:衰減後極小的機率不顯示成「0%」(實際仍大於 0)
    return (f"{gamedata.item_name(iid)} ×{qty}"
            f"（價值 {gamedata.item(iid)['value']} · 得手 {shown}%"
            f" · 失手賞金 +{crime.steal_fine(char, gamedata, iid)})")


_SHOP_REFUSE_LINE = "店主把你擋在門外:「通緝犯,我們不做你的生意!」(賞金 {b} 金 ≥ {t};去向衛兵自首或洗清賞金再來)"


def _shop_theft_aftermath(state: GameState, gamedata: GameData) -> str | None:
    """R226 行竊失手後(賞金已加):衛兵聞聲趕到 → 盤查;賞金達封店線 → 店家把你轟出去。
    回 'dead'(反抗身亡)/ 'leave'(這次進店到此為止)/ None(繼續逛:武士放行小額賞金)。
    隱形者:衛兵撲空(不盤查),但賞金照加 → 由封店線兜底(隱形擋得住衛兵,擋不住店家記恨)。"""
    char = state.player
    province = crime.province_of(char, gamedata)
    if spellfx.is_invisible(char):
        ui.message("你隱著身形 —— 衛兵循聲趕來,卻只撲了個空。", style="grey70")
    else:
        gc = guard_confrontation(state, gamedata, context="caught")
        if gc == "dead":
            return "dead"
        # 繳罰金 / 入獄 / 反抗 / 說退:被帶離商店;None 且賞金還在 = 沒有真正處置(只有腳本化 / 異常環境的空選單會走到,
        # 當場被抓沒有「離開」選項)→ 一樣帶離,不當成武士放行;武士放行賞金已歸零,才繼續逛
        if gc == "confronted" or crime.bounty(char, province) > 0:
            return "leave"
    if crime.shop_refuses(char, province):
        ui.message(_SHOP_REFUSE_LINE.format(b=crime.bounty(char, province), t=crime.SHOP_REFUSE_BOUNTY), style="red")
        return "leave"
    return None


def action_surrender(state: GameState, gamedata: GameData) -> str | None:
    """R226 廣場動作:向衛兵自首 / 繳罰金(清當地賞金的就地出口;沿用盤查選單,但沒有「反抗」、可轉身離開)。"""
    char = state.player
    province = crime.province_of(char, gamedata)
    if crime.bounty(char, province) <= 0:
        ui.message("衛兵翻了翻通緝名冊:「你在這裡沒有案底。」", style="grey70")
        return None
    return "dead" if guard_confrontation(state, gamedata, context="surrender") == "dead" else None


def _shop_order(state: GameState, gamedata: GameData) -> None:
    """R228 向商會訂貨:選貨 → 確認(價錢 / 到貨時間 / 不退款)→ 付清下單;可連續下單,直到本店訂單滿了或按返回。
    價錢、可訂清單、能不能下單全走 world.order_price / orderable_items / order_block(預覽 = 實扣)。"""
    char = state.player
    loc_id = char.location_id
    shown = False
    while True:
        now = state.time.absolute_hours()
        ost = world.order_status(char, loc_id, now)
        items = world.orderable_items(gamedata, loc_id)
        if not items:
            ui.message("商會目錄上沒有這家店能代訂的貨。", style="grey70")
            return
        if ost["open"] >= world.ORDER_MAX_OPEN:
            ui.message(f"這家店的訂單已滿({world.ORDER_MAX_OPEN} 張未取貨);先取貨再訂。", style="yellow")
            return
        if ost["open"] and not shown:           # 進訂貨畫面先交代已下的單(只講一次)
            ui.message("已下的訂單:" + "、".join(world.order_lines(char, gamedata, loc_id, now)), style="grey70")
        shown = True
        wait = world.order_eta(char, loc_id, now) - now
        opts = [(f"{_ORDER_KEY}{iid}",
                 f"{ui.item_label(gamedata, char, iid, tags=False)} — {world.order_price(char, gamedata, iid)} 金") for iid in items]
        choice = ui.menu(f"向商會訂哪樣貨?(你有 {char.gold} 金 · 現買價 +{world.ORDER_MARKUP:.0%} · 約 {wait} 小時後到貨"
                         f" · 本店未取貨 {ost['open']}/{world.ORDER_MAX_OPEN} 張)", opts, allow_back=True)
        if choice is None:
            return
        iid = choice.removeprefix(_ORDER_KEY)
        name, price = gamedata.item_name(iid), world.order_price(char, gamedata, iid)
        block = world.order_block(char, gamedata, loc_id, iid)
        if block == "gold":
            ui.message(f"向商會訂{name}要 {price} 金,你的金幣不足。", style="red")
            continue
        if block:                                # tier / unlisted / full:選單剛畫完不該發生(防禦:狀態在兩步之間被改)
            ui.message("這張單現在下不了(商會門路 / 品項 / 訂單額度有變)。", style="red")
            continue
        if not ui.confirm(f"以 {price} 金向商會訂{name}嗎?(約 {wait} 小時後、這家店下次補貨時到貨,回來免費取貨;"
                          "訂單付清後不可取消、不退款)"):
            continue
        paid = world.place_order(char, gamedata, loc_id, iid, now)
        ui.message(f"你向商會訂了{name}(付 {paid} 金)—— 約 {wait} 小時後到貨,記得回這家店取貨。", style="green")


def _shop_collect(state: GameState, gamedata: GameData) -> None:
    """R228 取貨(免費):已到貨的訂單放進背包;背不下的留在單子上。"""
    char = state.player
    taken = world.collect_orders(char, gamedata, char.location_id, state.time.absolute_hours())
    if taken:
        tally: dict = {}
        for iid in taken:
            tally[iid] = tally.get(iid, 0) + 1
        ui.message("取回了訂的貨:" + "、".join(f"{gamedata.item_name(i)} ×{n}" for i, n in tally.items()) + "。", style="bold green")
    left = world.order_status(char, char.location_id, state.time.absolute_hours())["arrived"]
    if left:
        ui.message(f"還有 {left} 件已到貨,但背負不下 —— 騰出空間再來取。", style="red")
    elif not taken:
        ui.message("目前沒有已到貨的訂單。", style="grey70")


def _freight_offer_label(char, gamedata: GameData, o: dict) -> str:
    tier, dest = freight.tier_of(o["tier"]), gamedata.location(o["to"])
    gap = freight.capacity_gap(char, gamedata, o["tier"])
    trip = f"路程 {o['hours']} 小時" + (f"(你約 {o['est_hours']} 小時)" if o["est_hours"] != o["hours"] else "")   # 名目 = 規則用的數字;你約 = 依旅速估
    return (f"{tier['name']}貨 {freight.crate_weight(gamedata, o['tier']):g} 斤 → {dest['name']}({dest['province']})"
            f" · {trip} · 期限 {o['deadline_hours']} 小時{'(急件)' if o['rush'] else ''}"
            f" · 運費 {o['fee']} 金" + (f" ⚠ 負重還差 {gap} 斤" if gap else ""))


def action_freight(state: GameState, gamedata: GameData) -> None:
    """R229 行商押運:押貨單(看板接單 / 進行中契約的檢視與放棄)。報價與規則全走 freight.*(預覽 = 實領)。
    貨箱不能賣 / 丟 / 存倉,只能送到或放棄;同時至多 1 張。"""
    char = state.player
    if not mastery.has_freight_license(char, gamedata):
        return
    void = freight.reconcile(char, gamedata)
    if void:
        ui.message(void, style="yellow")
    while True:
        now = state.time.absolute_hours()
        f = freight.active(char)
        if f:
            ui.message(f"{freight.status_text(char, gamedata, now)};若現在送達可領 {freight.payout(f, now)[0]} 金。", style="cyan")
            pick = ui.menu("押貨單(進行中)", [("abandon", "放棄這趟押運(貨箱作廢、沒有運費)")], allow_back=True)
            if pick == "abandon" and ui.confirm("放棄押運等於違約:貨箱作廢、拿不到運費。確定?"):
                freight.abandon(char, gamedata)
                ui.message("你把貨箱退回商會,這趟押運作廢了。", style="grey70")
            return
        offers = freight.board_offers(char, gamedata, now)
        if not offers:
            ui.message("商會告示板上暫時沒有適合你的押貨單。", style="grey70")
            return
        room = inventory.max_weight(char, gamedata) - inventory.total_weight(char, gamedata)
        opts = [(f"{_FREIGHT_KEY}{o['to']}", _freight_offer_label(char, gamedata, o)) for o in offers]
        pick = ui.menu(f"押貨單(剩餘負重 {room:g} 斤 · 貨箱不能賣 / 丟 / 存倉 · 逾期運費減半 · 看板每 {freight.BOARD_WINDOW_HOURS} 小時換一批)",
                       opts, allow_back=True)
        if pick is None:
            return
        dest = pick.removeprefix(_FREIGHT_KEY)
        offer = next((o for o in offers if o["to"] == dest), None)
        block = freight.accept_block(char, gamedata, dest, now)
        if block == "capacity":
            ui.message(f"這箱貨 {freight.crate_weight(gamedata, offer['tier']):g} 斤,你的負重還差 "
                       f"{freight.capacity_gap(char, gamedata, offer['tier'])} 斤(騰出空間、喝羽落術或騎坐騎再來)。", style="red")
            continue
        if block or offer is None:
            ui.message("這張單現在接不了(看板或你的狀態有變)。", style="red")
            continue
        if not ui.confirm(f"接下這張押貨單嗎?({_freight_offer_label(char, gamedata, offer)};逾期運費減半,"
                          "放棄或貨箱遺失視同違約、沒有運費)"):
            continue
        freight.accept(char, gamedata, dest, now)
        ui.message(f"你簽下押貨單:{freight.tier_of(offer['tier'])['name']}貨 → {gamedata.location(dest)['name']},運費 {offer['fee']} 金,"
                   f"期限 {offer['deadline_hours']} 小時。貨箱放進了背包 —— 它不能賣、不能丟,只能送到或放棄。", style="green")
        return


def _freight_deliver(state: GameState, gamedata: GameData) -> None:
    """R229 交貨:到了目的地的商店,把押運貨箱交給商會領運費(準時全額、逾期減半)。"""
    res = freight.deliver(state.player, gamedata, state.time.absolute_hours())
    if res is None:
        ui.message("現在交不了貨。", style="red")
        return
    ui.message(f"貨送到了!商會點收貨箱,付你 {res['fee']} 金" + (f"(逾期,運費減半;原本 {res['full_fee']} 金)" if res["late"] else "") + "。",
               style="bold green")


def action_porter(state: GameState, gamedata: GameData) -> None:
    """R229 商會網路:託腳夫賣貨(非商店地點;價 = 基準賣價 · 不吃行情 · 不收贓物 / no_sell;受通緝封店限制)。
    價錢、可賣清單全走 world.road_sale_price / road_sale_stacks(預覽 = 實收);賣完腳夫跑一趟 PORTER_HOURS 小時(整場一次)。"""
    char = state.player
    loc_id = char.location_id
    if not mastery.has_trade_network(char, gamedata) or world.is_shop_location(gamedata, loc_id):
        return
    _prov = crime.province_of(char, gamedata)
    if crime.shop_refuses(char, _prov):
        ui.message("腳夫瞧了瞧你的通緝告示,搖搖頭走開了:「這種生意我們不接!」"
                   f"(賞金 {crime.bounty(char, _prov)} 金 ≥ {crime.SHOP_REFUSE_BOUNTY};去向衛兵自首或洗清賞金再來)", style="red")
        return
    sold_any = False
    while True:
        stacks = world.road_sale_stacks(char, gamedata)
        if not stacks:
            ui.message("身上沒有腳夫肯收的貨(贓物與不可賣的東西不收)。", style="grey70")
            break
        opts = [(f"{_PORTER_KEY}{st['id']}",
                 f"{ui.item_label(gamedata, char, st['id'], st['qty'], tags=False)} — 每件 {st['price']} 金") for st in stacks]
        choice = ui.menu(f"託腳夫賣貨(你有 {char.gold} 金 · 只拿基準賣價、不吃行情 · 不收贓物 · 賣完腳夫跑一趟約 {world.PORTER_HOURS} 小時)",
                         opts, allow_back=True)
        if choice is None:
            break
        iid = choice.removeprefix(_PORTER_KEY)
        owned = inventory.clean_count(char, iid)
        price = world.road_sale_price(char, gamedata, iid)
        if owned <= 0 or gamedata.item_or_none(iid) is None:
            continue
        value = gamedata.item(iid)["value"]
        if owned <= 1:
            if value >= SELL_CONFIRM_VALUE and not ui.confirm(f"託腳夫賣掉你僅有的{gamedata.item_name(iid)}(每件 {price} 金)?"):
                continue
            qty = 1
        else:
            qty = ui.ask_int(f"賣幾個?(共 {owned};每件 {price} 金)", 1 if value >= SELL_CONFIRM_VALUE else owned, 1, owned)
        qty = min(qty, inventory.clean_count(char, iid))
        if qty <= 0 or not inventory.remove_item(char, iid, qty, clean=True):
            continue
        char.gold += price * qty
        stats.recompute_max_resources(char, gamedata)      # 賣掉最後一件會自動卸下;若是 fortify 護甲,須重算(同 action_shop)
        ui.message(f"託腳夫賣出{gamedata.item_name(iid)} ×{qty},得 {price * qty} 金。", style="green")
        sold_any = True
    if sold_any:
        state.time.advance(world.PORTER_HOURS)
        ui.message(f"腳夫來回跑了一趟(約 {world.PORTER_HOURS} 小時)。", style="grey70")


def action_market_book(state: GameState, gamedata: GameData) -> None:
    """R229 商會網路:行情簿(十省固定偏好 + 現有脈動 + 背包各類貨最賺的去處);純查詢,不耗時、不動狀態。"""
    ui.message("📒 行情簿 —— 十省商人的收購行情(只動賣給商店的價;賣價仍壓在你買得到的最低價之下)", style="bold")
    for line in world.market_book_lines(state.player, gamedata, worldpulse.day_index(state)):
        ui.message(line, style="grey70" if line.startswith("  ") else "white")


def action_shop(state: GameState, gamedata: GameData) -> str | None:
    char = state.player
    loc_id = char.location_id
    _prov = crime.province_of(char, gamedata)
    if crime.shop_refuses(char, _prov):      # R226 通緝中 → 一般商店拒絕服務(銷贓 / 黑市 / 旅店 / 訓練不受影響)
        ui.message(_SHOP_REFUSE_LINE.format(b=crime.bounty(char, _prov), t=crime.SHOP_REFUSE_BOUNTY), style="red")
        return None
    _void = freight.reconcile(char, gamedata)     # R229:押運契約與貨箱對帳(貨箱不見 / 資料損毀 → 契約作廢,不讓它卡死)
    if _void:
        ui.message(_void, style="yellow")
    world.ensure_stock(char, gamedata, loc_id, state.time, state.rng)   # 首訪/逾期 → 補貨
    _ml = world.market_line(char, gamedata, loc_id, worldpulse.day_index(state))   # R225 ③:本地行情(進店一次)
    if _ml:
        ui.message(_ml, style="yellow")
    while True:
        # R225 ②:投資商店 —— 付錢永久升級這家店(補貨加倍不缺貨 / R228 起第二階=商會門路:可向商會訂貨);價錢吃 ① 的議價折抵
        nxt = world.shop_invest_next(char, gamedata, loc_id)
        tier = world.shop_tier(char, loc_id)
        modes = [("buy", "購買"), ("sell", "出售"), ("steal", "行竊(觸法)")]
        if nxt:
            modes.append(("invest", f"投資這家店:{nxt['name']}({nxt['price']} 金)—— {nxt['desc']}"))
        # R228 商會門路:訂貨 + 取貨(到貨了才出現取貨選項;未到貨的張數與最近一張的等候時數寫在標題)
        ost = world.order_status(char, loc_id, state.time.absolute_hours())
        if world.can_order(char, loc_id) and world.orderable_items(gamedata, loc_id):
            modes.append(("order", f"向商會訂貨(本店未取貨 {ost['open']}/{world.ORDER_MAX_OPEN} 張)"
                                   f"—— 現買價 +{world.ORDER_MARKUP:.0%},下次補貨時到貨"))
        if ost["arrived"]:
            modes.append(("collect", f"取貨({ost['arrived']} 件已到)"))
        # R229 行商押運:押貨單 + 交貨(契約進行中時標題寫剩餘時間;到了目的地且貨箱在身上才出現交貨)
        _now, _fr = state.time.absolute_hours(), freight.active(char)
        if mastery.has_freight_license(char, gamedata):
            modes.append(("freight", "押貨單 📦" + (f"(進行中:→ {gamedata.location(_fr['to'])['name']})" if _fr else "(商會的押運單,跨省送貨領運費)")))
        if freight.deliver_block(char, gamedata) is None:
            _amt, _late = freight.payout(_fr, _now)
            modes.append(("deliver", f"交貨:{freight.tier_of(_fr['tier'])['name']}貨 → 領運費 {_amt} 金" + ("(已逾期,減半)" if _late else "")))
        mode = ui.menu(f"商店(你有 {char.gold} 金幣 · {ui.barter_line(char, gamedata)})"   # R222:議價看得見
                       + (f" · 店面:{world.SHOP_INVEST_TIERS[tier - 1]['name']}" if tier else "")
                       + (f" · 訂單 {ost['pending']} 張未到貨(最近一張約 {ost['next_in']} 小時後)" if ost["pending"] else "")
                       + (f" · {freight.status_text(char, gamedata, _now)}" if _fr else ""),
                       modes, allow_back=True)
        if mode is None:
            return
        if mode == "freight":
            action_freight(state, gamedata)
            continue
        if mode == "deliver":
            _freight_deliver(state, gamedata)
            continue
        if mode == "order":
            _shop_order(state, gamedata)
            continue
        if mode == "collect":
            _shop_collect(state, gamedata)
            continue
        if mode == "invest":
            if nxt is None:
                continue
            if char.gold < nxt["price"]:
                ui.message(f"投資「{nxt['name']}」要 {nxt['price']} 金,你的金幣不足。", style="red")
                continue
            if not ui.confirm(f"以 {nxt['price']} 金投資「{nxt['name']}」嗎?({nxt['desc']};"
                              "此店永久升級、不退款,落成當下重新補貨一次)"):
                continue
            paid = world.invest_shop(char, gamedata, loc_id)
            world.ensure_stock(char, gamedata, loc_id, state.time, state.rng)   # 清了補貨時點 → 立刻照新階數補貨
            ui.message(f"你出資 {paid} 金整修店面 —— 「{nxt['name']}」落成,貨架重新上滿了。", style="bold green")
            continue
        if mode == "steal":
            avail = world.in_stock_items(char, gamedata, loc_id)
            if not avail:
                ui.message("貨架上空空如也,沒什麼好下手的。", style="grey70")
                continue
            # 🔴 key 一律帶 steal: 命名空間(比照 R113 go:*):裸 iid 會與畫面上殘留的買貨 / 賣貨面板列(data-key=iid)相撞,
            # 前端 wireActionableRows 讓殘留面板列「接管」同 key 的選項、移除選單按鈕 → 每件的「得手 N%」整個被蓋掉(R199 審查 major)。
            opts = [(f"{_STEAL_KEY}{iid}", _steal_option_label(char, gamedata, iid, world.stock_qty(char, loc_id, iid)))
                    for iid in avail]
            _n = crime.theft_count(char, loc_id)
            choice = ui.menu("行竊哪件?(重物更難得手)"
                             + (f" · 店家已有戒心(本補貨期下手 {_n} 次,得手率 ×{crime.SHOP_THEFT_DECAY ** _n:.2f})" if _n else "")
                             + f" · 失手衛兵會趕來;賞金 {crime.bounty(char, _prov)}/{crime.SHOP_REFUSE_BOUNTY},滿了店家拒絕服務",   # R226
                             opts, allow_back=True)
            if choice is None:
                continue
            iid = choice.removeprefix(_STEAL_KEY)
            r = crime.steal_item(char, gamedata, iid, state.rng)
            state.time.advance(r["hours"])
            if r["ok"]:
                world.take_stock(char, loc_id, iid)
                ui.message(f"你神不知鬼不覺地摸走了{gamedata.item_name(iid)}。"
                           "(贓物:一般商店不收,得找銷贓的門路;被衛兵逮到會沒收)", style="green")   # R223
            else:
                ui.message(f"「住手!小偷!」 —— 你被逮個正著,賞金 +{r['bounty_added']}。", style="red")
            if r["tired"]:
                ui.message("體力不濟,手腳不聽使喚,差點失風。", style="yellow")
            ui.show_events(r["skill_events"], gamedata)
            if not r["ok"]:                      # R226:當場失手 → 衛兵趕來 / 賞金達線被轟出
                _after = _shop_theft_aftermath(state, gamedata)
                if _after == "dead":
                    return "dead"
                if _after == "leave":
                    return None
            continue
        if mode == "buy":
            while True:                          # 停留在買貨清單 → 可連續買多樣不同商品
                avail = world.in_stock_items(char, gamedata, loc_id)
                if not avail:
                    ui.message("貨架空空如也,等商人補貨再來吧。", style="grey70")
                    break
                opts = [(iid, f"{gamedata.item_name(iid)} ×{world.stock_qty(char, loc_id, iid)}"
                         f" — {world.buy_price(char, gamedata, iid)} 金") for iid in avail]
                ui.shop_panel(char, gamedata, loc_id, avail)    # web:可點買貨面板(對齊選單 key=iid)
                iid = ui.menu(f"買什麼?(你有 {char.gold} 金)", opts, allow_back=True)
                if iid is None:
                    break
                price = world.buy_price(char, gamedata, iid)
                stock = world.stock_qty(char, loc_id, iid)
                cap = min(stock, char.gold // price) if price > 0 else stock
                if cap < 1:
                    ui.message("金幣不足。", style="red")
                elif not inventory.can_carry(char, gamedata, iid):
                    ui.message("背負不下,太重了。", style="red")
                else:
                    qty = 1 if cap == 1 else ui.ask_int(f"買幾個?(上限 {cap})", 1, 1, cap)
                    bought = 0
                    for _ in range(qty):
                        if (char.gold < price or world.stock_qty(char, loc_id, iid) <= 0
                                or not inventory.can_carry(char, gamedata, iid)):
                            break
                        char.gold -= price
                        inventory.add_item(char, iid, 1)
                        world.take_stock(char, loc_id, iid)
                        bought += 1
                    if bought:
                        ui.message(f"買下了{gamedata.item_name(iid)} ×{bought}。", style="green")
                    else:
                        ui.message("背負不下,太重了。", style="red")
        else:
            while True:                          # 停留在賣貨清單 → 可連續賣多樣不同商品
                valued = [s for s in char.inventory
                          if gamedata.item(s["id"])["value"] > 0 and not gamedata.item(s["id"]).get("no_sell")]   # R108:聖物不可賣(可存倉庫)
                # R223:一般商店不收贓物 —— 只列「還有乾淨件數」的堆疊;全是贓物的那幾樣不出現在清單上
                sellable = [s for s in valued if inventory.clean_count(char, s["id"]) > 0]
                if not sellable:
                    ui.message("剩下的都是贓物,商人不收 —— 得找銷贓的門路。" if valued else "沒有可賣的東西。",
                               style="grey70")
                    break
                today = worldpulse.day_index(state)     # R225 ③:賣價吃本地行情(固定偏好 + 脈動短期行情)
                opts = [(s["id"], f"{ui.item_label(gamedata, char, s['id'], s['qty'])} — 售 "
                         f"{world.shop_sell_price(char, gamedata, s['id'], loc_id, today)} 金"
                         + (f"({_t})" if (_t := world.market_tag(char, gamedata, s['id'], loc_id, today)) else ""))
                        for s in sellable]
                ui.inventory_panel(char, gamedata)    # web:複用背包面板,可賣列(key=stack id)可點
                iid = ui.menu(f"賣什麼?(你有 {char.gold} 金)", opts, allow_back=True)
                if iid is None:
                    break
                owned = inventory.clean_count(char, iid)        # R223:可賣件數 = 背包件數 − 身上的贓物
                # R114C:預設賣「全部」(免手打數字);僅有一件的高價品加確認(防誤點賣掉精品)
                if owned <= 1:
                    if (gamedata.item(iid)["value"] >= SELL_CONFIRM_VALUE
                            and not ui.confirm(f"賣出你僅有的{gamedata.item_name(iid)}"
                                               f"(售 {world.shop_sell_price(char, gamedata, iid, loc_id, today)} 金)?")):
                        continue
                    qty = 1
                else:
                    # 高價品堆疊預設賣 1(防 Enter 誤傾銷精品堆);一般雜貨預設全部
                    dflt = 1 if gamedata.item(iid)["value"] >= SELL_CONFIRM_VALUE else owned
                    hot = inventory.stolen_on_person(char, iid)
                    qty = ui.ask_int(f"賣幾個?(共 {owned}" + (f";另有 {hot} 件贓物商人不收" if hot else "") + ")",
                                     dflt, 1, owned)
                total = sold = 0
                for _ in range(qty):
                    if inventory.clean_count(char, iid) <= 0:
                        break
                    total += world.shop_sell_price(char, gamedata, iid, loc_id, today)   # 隨交易技能微升,逐件結算(含行情)
                    inventory.remove_item(char, iid, 1, clean=True)   # R223:商人只收乾淨的(贓物記錄不動)
                    sold += 1
                    ui.show_events(progression.use_skill(char, gamedata, "mercantile", 0.3), gamedata)   # R197 審查:賣貨升點原被丟棄
                char.gold += total
                # 賣掉最後一件會自動卸下;若是 fortify 護甲,須重算以移除其加成並夾限當前值
                stats.recompute_max_resources(char, gamedata)
                ui.message(f"賣出{gamedata.item_name(iid)} ×{sold},得 {total} 金。", style="green")


MAX_PARTY = party.MAX_PARTY              # 同時在隊上限(單一真實來源在 party.py)
COMPANIONS_CIRCLE_RANK = lycanthropy.RITUAL_RANK_INDEX   # 戰友團「內圈」門檻(獸血儀式 + 召集盾袍兄弟)
# R-smuggle:盜賊公會「斯庫瑪走私生意」(高階解鎖·只在艾爾斯維爾分舵=月糖源)。兩段 gate 讓階級梯有意義。
SMUGGLE_PROVINCE = "艾爾斯維爾"           # 走私生意只在貓人故土的盜賊公會分舵(森查爾/科林斯)經營
SMUGGLE_RANK_1 = 2                        # 拉拔手:解鎖走私生意(精煉 + 近程走私委託)
SMUGGLE_RANK_2 = 4                        # 夜行者:解鎖長程大宗走私委託
_SCOMM_MIN_RANK = {"scomm_riften": SMUGGLE_RANK_2, "scomm_wayrest": SMUGGLE_RANK_2}   # 長程委託需高階;其餘 = SMUGGLE_RANK_1
CINT_RANK = 2                             # R99 反間委託榜:犯罪公會高階(rank≥2)在大廳解鎖獵敵方諜員的反間契約
# R89:戰士/法師公會「招牌動詞」rank-gated 服務(承 R88·功能化原本只有折扣的冷階級梯)。不限省份(一般公會服務)。
FORGE_RANK = 2            # 戰士公會步兵:軍械庫淬鍊(公會供料·免材料)
ARCANE_RECHARGE_RANK = 2  # 法師公會魔導士:奧術回充(免靈魂石回充充能型附魔武器)
ARCANE_SUPPLY_RANK = 3    # 法師公會巫師:法力補給(補滿法力藥水)
MAGE_POTION_SUPPLY_N = 3  # 法力補給上限(低值 minor_magicka_potion·< R52 治療藥水補給先例 → 售賣套利可忽略)

# 八職功能性身份:戰士盾牆 / 騎士戰旗 為戰鬥動作的常數(技能門檻用 base_skill;暫態存 active_effects)
SHIELD_WALL_BLOCK_GATE = 50     # 持盾 + 格擋達此 base 技能 → 可立盾牆
SHIELD_WALL_MITIGATION = 0.30   # 盾牆物理減傷
SHIELD_WALL_ALLY_ARMOR = 8      # 盾牆給每位同伴的護甲光環
SHIELD_WALL_UPKEEP = 6          # 盾牆每回合體力上繳(歸 0 自動落陣)
STANDARD_ILLUSION_GATE = 50     # 幻術達此 base 技能 → 可立戰旗(騎士專屬軸)
STANDARD_EMPOWER_BASE = 0.20    # 戰旗對同伴的基礎增傷(隨幻術 power 縮放)
STANDARD_SELF_ARMOR = 6         # 戰旗給騎士自身的護甲(單挑也值得立)
STANDARD_COST_MAGICKA = 15      # 立旗法力代價
STANDARD_COST_FATIGUE = 10      # 立旗體力代價
RALLY_EMPOWER = 0.15            # 口才「戰陣號令」對同伴的增傷(固定,不吃 power;嚴格 < 戰旗 0.20 上界)
RALLY_FATIGUE = 12             # 立號令體力代價(純耗體不耗魔;口才宗師以聲喝振士氣)
VAMPIRE_CHARM_FATIGUE = 10     # 吸血鬼「魅惑凝視」體力代價(每場一次;R56)
VAMPIRE_CHARM_TURNS = 2        # 魅惑凝視:被迷惑之敵恐懼不進攻的回合數
TRIAGE_ALLY_HP_RATIO = 0.30     # 同伴生命低於此 → 觸發治療師「戰地搶救」武裝
QUICK_SEAL_RETRY_CAP = 3        # R203c 瞬發契印:同一回合免費施法連續失敗幾次後,改照一般施法結算(安全閥,非規則數值;防自動作答空轉)


INN_REST_FEE = 10        # 旅店過夜費(金);扣款與所有選單標籤共用此常數(R200:原本 fee 與兩處標籤各寫一個 10)


def _inn_rest(state: GameState, gamedata: GameData) -> None:
    """過夜:完全回復(玩家+同伴)+ 推進 8 時,費用 INN_REST_FEE。R114C:hub 直達與旅店選單共用。"""
    char = state.player
    fee = INN_REST_FEE
    if char.gold < fee:
        ui.message(f"住一晚要 {fee} 金,你付不起。", style="red")
        return
    char.gold -= fee
    char.health, char.magicka, char.fatigue = char.max_health, char.max_magicka, char.max_fatigue
    party.heal_full(char, gamedata)   # 同伴一併滿血(負傷盡復,可再上陣)
    state.time.advance(8)
    ui.message("一夜好眠,你與同伴皆氣力盡復。", style="green")


def _inn_meal(state: GameState, gamedata: GameData) -> None:
    """R231 階段 3:旅店用餐。菜單 = 通用菜 + 本省名菜(`meals.menu`);吃了 → 單槽「飽食」(取代舊菜會明說)。
    選單 key 帶 `meal:` 前綴(R201:防殘留面板劫持);吸血鬼 / 獸形進不了菜單(`meals.cannot_eat`);被擋下(金幣不足)留在菜單可改點。"""
    char = state.player
    why = meals.cannot_eat(char)
    if why:
        ui.message(why, style="grey70")
        return
    while True:
        now = state.time.absolute_hours()
        cur = meals.active(char, gamedata, now)
        title = f"旅店菜單(你有 {char.gold} 金"
        if cur:
            title += f";目前:{meals.name(gamedata, cur['id'])},餘 {cur['expires_at'] - now} 小時"
        title += f";用餐耗 {meals.EAT_HOURS} 小時,飽食 {meals.MEAL_HOURS} 小時)"
        opts = []
        for mid in meals.menu(gamedata, char.location_id):
            p = meals.price(gamedata, mid)
            lbl = (f"{meals.name(gamedata, mid)}({meals.tier_label(gamedata, mid)}) — {p} 金"
                   + ("(金幣不足)" if char.gold < p else "") + f" · {meals.desc(gamedata, mid)}")
            opts.append((f"meal:{mid}", lbl, meals.chips(gamedata, mid, char)))
        choice = ui.menu(title, opts, allow_back=True)
        if choice is None:
            return
        if not (isinstance(choice, str) and choice.startswith("meal:")):
            continue                                     # 殘留面板 / 他處的 key(R201)→ 忽略並重畫,不崩也不亂報「沒有這道菜」
        mid = choice[len("meal:"):]
        res = meals.eat(char, state, gamedata, mid)
        if not res["ok"]:
            ui.message(res["reason"], style="red")
            continue
        text = (f"你點了{meals.name(gamedata, mid)}({res['price']} 金),花 {meals.EAT_HOURS} 小時慢慢吃完。"
                f"飽食 {meals.MEAL_HOURS} 小時:{meals.effect_text(gamedata, mid, char)}。")
        if res["replaced"]:
            text += f"(取代了原有的「{meals.name(gamedata, res['replaced'])}」。)"
        ui.message(text, style="green")
        return


def action_inn(state: GameState, gamedata: GameData) -> None:
    char = state.player
    while True:
        roster_str = "、".join(_party_label(char, gamedata, c) for c in char.companions) or "無"
        now = state.time.absolute_hours()
        cur = meals.active(char, gamedata, now)
        meal_label = f"用餐(飽食 {meals.MEAL_HOURS} 小時:休息回復 ×{meals.REST_MULT:g})"
        if cur:
            meal_label += f"　目前:{meals.name(gamedata, cur['id'])}(餘 {cur['expires_at'] - now} 小時)"
        opts = [("rest", f"過夜({INN_REST_FEE} 金,完全回復)"), ("meal", meal_label), ("hire", "雇用傭兵同伴")]
        if char.companions:
            opts.append(("dismiss", "解散傭兵"))
        choice = ui.menu(f"旅店(目前隊伍:{roster_str})", opts, allow_back=True)
        if choice is None:
            return
        if choice == "rest":
            _inn_rest(state, gamedata)
        elif choice == "meal":
            _inn_meal(state, gamedata)
        elif choice == "hire":
            _hire_mercenary(state, gamedata)
        elif choice == "dismiss":
            _dismiss_mercenary(state, gamedata)


# ======================================================================
# 馬廄(坐騎 + 騎兵長槍)
# ======================================================================
def action_stable(state: GameState, gamedata: GameData) -> None:
    """馬廄:購置坐騎(戰馬/獵馬/法駒)、切換現乘、選購長槍(騎兵武器)。"""
    char = state.player
    while True:
        cur = gamedata.mount(char.active_mount)
        opts: list = []
        for mid, m in gamedata.mounts.items():        # 購買尚未擁有的坐騎
            if not mounts.owns(char, mid):
                opts.append((f"buy:{mid}", f"購買{m['name']}({world.service_price(char, gamedata, m['price'])} 金) · {m['desc']}"))
        if char.mounts_owned:
            opts.append(("switch", "切換現乘坐騎"))
        opts.append(("spear", "選購長槍(騎兵武器)"))
        _rn = world.rebate_note(char, gamedata)
        choice = ui.menu(f"馬廄(現乘:{cur['name'] if cur else '步行'}" + (f"·{_rn}" if _rn else "") + ")", opts, allow_back=True)
        if choice is None:
            return
        if choice.startswith("buy:"):
            mid = choice[4:]
            m = gamedata.mount(mid)
            mprice = world.service_price(char, gamedata, m["price"])
            if char.gold < mprice:
                ui.message("金幣不足,買不起這匹坐騎。", style="red")
                continue
            char.gold -= mprice
            mounts.buy(char, gamedata, mid)
            ui.message(f"你購得{m['name']},翻身上馬 —— 從此趕路更快、馱載更多。", style="bold green")
        elif choice == "switch":
            sopts = [("__walk__", "步行(下馬)")] + [(mid, gamedata.mount(mid)["name"])
                                                    for mid in char.mounts_owned]
            pick = ui.menu("現乘哪匹坐騎?", sopts, allow_back=True)
            if pick is None:
                continue
            char.active_mount = "" if pick == "__walk__" else pick
            ui.message("你選擇步行。" if pick == "__walk__"
                       else f"你改乘{gamedata.mount(pick)['name']}。", style="cyan")
        elif choice == "spear":
            _buy_stable_spears(state, gamedata)


def _buy_stable_spears(state: GameState, gamedata: GameData) -> None:
    """馬廄選購長槍(騎兵武器;可衝鋒高倍率)。價格走一般商店定價。"""
    char = state.player
    while True:
        opts = []
        for sid in gamedata.stable_spears:
            d = gamedata.item(sid)
            opts.append((sid, f"{d['name']}(傷 {d['damage']} · {world.buy_price(char, gamedata, sid)} 金)"))
        pick = ui.menu("選購長槍(騎兵武器)", opts, allow_back=True)
        if pick is None:
            return
        price = world.buy_price(char, gamedata, pick)
        if char.gold < price:
            ui.message("金幣不足。", style="red")
            continue
        if not inventory.can_carry(char, gamedata, pick):
            ui.message("負重不足,背不動了。", style="red")
            continue
        char.gold -= price
        inventory.add_item(char, pick, 1)
        ui.message(f"你購得{gamedata.item_name(pick)}。", style="green")


# ======================================================================
# 房產(收納倉庫 + 最佳休息 + 精神飽滿 + 擴建;R110 家園基地化)
# ======================================================================
def action_house(state: GameState, gamedata: GameData) -> None:
    """房產:未擁有 → 置產;已擁有 → 在家安睡(全回 + 精神飽滿)+ 採收藥草園 +
    擴建居所 + 收納倉庫存取(R110:比照 action_lair 條件式選項)。"""
    char = state.player
    loc_id = char.location_id
    if not housing.owns(char, loc_id):
        h = gamedata.house_at(loc_id)
        if not h:
            ui.message("此地沒有可置辦的房產。", style="grey70")
            return
        ui.message(h["desc"], style="grey70")
        ui.message(f"規格:{housing.tier_name(gamedata, loc_id)}"
                   f"(可添置 {housing.slots(gamedata, loc_id)} 格設施 —— 藥草園、臥房、商誼)",
                   style="grey70")
        hprice = world.service_price(char, gamedata, h["price"])
        if char.gold < hprice:
            ui.message(f"「{h['name']}」售價 {hprice} 金,你的金幣不足。", style="red")
            return
        if not ui.confirm(f"以 {hprice} 金購置「{h['name']}」嗎?"):
            return
        char.gold -= hprice
        housing.buy(char, gamedata, loc_id)
        ui.message(f"你購置了「{h['name']}」—— 從此在此地有了一個家。", style="bold green")
        return
    h = gamedata.house_at(loc_id) or {}
    while True:
        now = state.time.absolute_hours()
        used = len(housing.owned_upgrades(char, gamedata, loc_id))
        title = (f"{h.get('name', '你的房產')}"
                 f"({housing.tier_name(gamedata, loc_id)} · 設施 {used}/{housing.slots(gamedata, loc_id)})")
        rest_label = "在家安睡(免費全回 + 精神飽滿)"
        if housing.has_upgrade(char, gamedata, loc_id, "bedroom"):
            rest_label = f"在家安睡(免費全回 + 精神飽滿 {housing.BEDROOM_WELL_RESTED_HOURS} 小時)"
        opts = [("rest", rest_label)]
        if housing.has_upgrade(char, gamedata, loc_id, "garden"):
            wait = housing.garden_wait(char, loc_id, now)
            opts.append(("harvest", "🌿 採收藥草園" if wait <= 0 else f"🌿 藥草園(還需 {wait} 小時)"))
        if housing.available_upgrades(char, gamedata, loc_id):
            free = housing.slots(gamedata, loc_id) - used
            opts.append(("upgrade", f"🔨 擴建居所(空位 {free})"))
        opts += [("deposit", "存入倉庫(卸下負重)"), ("withdraw", "從倉庫取出")]
        choice = ui.menu(title, opts, allow_back=True)
        if choice is None:
            return
        if choice == "rest":
            char.health, char.magicka, char.fatigue = char.max_health, char.max_magicka, char.max_fatigue
            party.heal_full(char, gamedata)
            housing.set_well_rested(char, state.time.absolute_hours(),
                                    housing.rest_hours(char, gamedata, loc_id))
            state.time.advance(8)
            ui.message("你在自家床榻上安睡一夜 —— 氣力盡復,精神飽滿(此後一段時間技能成長加速)。",
                       style="bold green")
        elif choice == "harvest":
            picks = housing.harvest_garden(char, gamedata, loc_id, now, state.rng)
            if picks is None:
                ui.message("藥圃還未到採收的時候。", style="grey70")
            elif not picks:
                ui.message("這一季藥圃長得稀疏,沒什麼可採的。", style="grey70")
            else:
                for iid, qty in picks:
                    ui.message(f"採得 {gamedata.item_name(iid)} ×{qty}。", style="green")
        elif choice == "upgrade":
            _house_upgrade_menu(state, gamedata, loc_id)
        elif choice == "deposit":
            _stash_transfer(state, gamedata, loc_id, deposit=True)
        elif choice == "withdraw":
            _stash_transfer(state, gamedata, loc_id, deposit=False)


def _house_upgrade_menu(state: GameState, gamedata: GameData, loc_id: str) -> None:
    """擴建居所:目錄選單 → 金幣檢查 → 確認 → 扣款 + housing.buy_upgrade(嚴格金幣沉,
    永不退款;鏡像購房流程)。"""
    char = state.player
    while True:
        avail = housing.available_upgrades(char, gamedata, loc_id)
        if not avail:
            ui.message("沒有可再添置的設施了。", style="grey70")
            return
        opts = []
        for uid in avail:
            u = gamedata.house_upgrades[uid]
            opts.append((uid, f"{u.get('icon', '')} {u['name']}({world.service_price(char, gamedata, u['price'])} 金)—— {u['desc']}"))
        _rn = world.rebate_note(char, gamedata)
        pick = ui.menu("添置哪項設施?" + (f"({_rn})" if _rn else ""), opts, allow_back=True)
        if pick is None:
            return
        u = gamedata.house_upgrades[pick]
        uprice = world.service_price(char, gamedata, u["price"])
        if char.gold < uprice:
            ui.message("金幣不足。", style="red")
            continue
        if not ui.confirm(f"以 {uprice} 金添置「{u['name']}」嗎?"):
            continue
        # 成功才扣款(buy_upgrade 可能 False → 不靜默沉金;比購房嚴,因升級閘可失敗)
        if not housing.buy_upgrade(char, gamedata, loc_id, pick, state.time.absolute_hours()):
            continue
        char.gold -= uprice
        ui.message(f"「{u['name']}」落成 —— {u['desc']}", style="bold green")


def _stash_transfer(state: GameState, gamedata: GameData, loc_id: str, deposit: bool) -> None:
    """房產倉庫存取一件(deposit=True 背包→倉庫;False 倉庫→背包)。"""
    char = state.player
    while True:
        if deposit:   # 可存:背包中「非穿戴/手持」的堆疊
            rows = [(s["id"], s["qty"]) for s in char.inventory
                    if not housing.is_equipped(char, s["id"]) and not inventory.is_freight(gamedata, s["id"])]   # R229:貨箱不可存倉
            title = "存入哪件?(穿戴/手持中的裝備須先卸下)"
        else:
            rows = [(s["id"], s["qty"]) for s in char.house_stash.get(loc_id, [])]
            title = "取出哪件?"

        def hot_of(iid):          # R223:這一側這款物品有幾件是贓物(存入看背包、取出看這個倉庫)
            return inventory.stolen_on_person(char, iid) if deposit else housing.stash_stolen(char, loc_id, iid)

        def hot_tag(n, of):
            return "" if not n else ("(贓物)" if n >= of else f"(其中贓物 ×{n})")
        if any(hot_of(iid) for iid, _q in rows):      # 有贓物才提示搬動規則(沒有時標題逐字同舊)
            title = ("存入哪件?(穿戴/手持中的裝備須先卸下;贓物會先存入)" if deposit
                     else "取出哪件?(乾淨的先取出)")
        if not rows:
            ui.message("沒有可" + ("存入" if deposit else "取出") + "的物品。", style="grey70")
            return
        # R114C:一鍵「全部存入/取出」(免逐件操作;取出以負重為閘,能背多少算多少)
        opts = [("__all__", "⇊ 全部存入(非穿戴)" if deposit else "⇈ 全部取出(至負重上限)")]
        opts += [(iid, f"{gamedata.item_name(iid)} ×{qty}{hot_tag(min(hot_of(iid), qty), qty)}") for iid, qty in rows]
        pick = ui.menu(title, opts, allow_back=True)
        if pick is None:
            return
        if pick == "__all__":
            moved = 0
            for iid, qty in list(rows):
                fn = housing.deposit if deposit else housing.withdraw
                for _ in range(qty):
                    if not fn(char, gamedata, loc_id, iid, 1):
                        break                             # 取出撞負重上限 → 停該件,續下一件
                    moved += 1
            ui.message(f"{'存入' if deposit else '取出'} {moved} 件。"
                       + ("" if deposit else "(負重滿則止)"),
                       style="green" if moved else "grey70")
            continue
        avail = dict(rows)[pick]
        n = 1 if avail == 1 else ui.ask_int(f"幾個?(上限 {avail})", default=avail, lo=1, hi=avail)
        # R223:這次搬動裡有幾件贓物(存入 = 贓物先存;取出 = 乾淨的先取)—— 與 housing.deposit / withdraw 同一套算法
        moving = min(n, hot_of(pick)) if deposit else max(0, n - (avail - hot_of(pick)))
        if deposit:
            ok = housing.deposit(char, gamedata, loc_id, pick, n)
            ui.message(f"存入 {gamedata.item_name(pick)} ×{n}{hot_tag(moving, n)}。" if ok else "無法存入此物。",
                       style="green" if ok else "red")
        else:
            ok = housing.withdraw(char, gamedata, loc_id, pick, n)
            ui.message(f"取出 {gamedata.item_name(pick)} ×{n}{hot_tag(moving, n)}。" if ok else "負重不足,取不出這麼多。",
                       style="green" if ok else "red")


def _player_is_lair_kin(player, loc: dict) -> bool:
    """R51:玩家是否為此巢穴的同類(吸血鬼隱穴↔吸血鬼、狼人巢穴↔狼人)。"""
    lr = loc.get("lair")
    return ((lr == "vampire" and vampirism.is_vampire(player))
            or (lr == "werewolf" and lycanthropy.is_werewolf(player)))


_LAIR_FACTION = {"vampire": "coven_vampire", "werewolf": "werewolf_pack"}   # R52:巢穴 → 詛咒陣營


def _lair_pending_duel(char, gamedata: GameData, fac: str):
    """頂階任務已接、未完成 → 回 (qid, master 生物 id)(決鬥對象);否則 (None, None)。"""
    cap_qid = gamedata.factions[fac]["rank_quests"][-1]
    if cap_qid in char.quests and cap_qid not in char.completed_quests:
        obj = quests.resolved(char, gamedata, cap_qid).get("objective") or {}
        if obj.get("type") == "kill":
            return cap_qid, obj.get("creature")
    return None, None


def _lair_affairs(state: GameState, gamedata: GameData, fac: str) -> str | None:
    """R52 血族/獵群事務:入會 / 接晉階任務 / 頂階決鬥(挑戰現任血主·頭狼)。比照 action_guild_hall。
    回傳 'dead'(決鬥身亡)或 None。"""
    char = state.player
    f = gamedata.factions[fac]
    while True:
        opts = []
        if not factions.is_member(char, fac):
            opts.append(("join", f"加入{f['name']}"))
        else:
            _qid, master = _lair_pending_duel(char, gamedata, fac)
            if master:
                opts.append(("duel", f"⚔ {f['ranks'][-1]}之爭 —— 挑戰{gamedata.bestiary[master]['name']}"))
            avail = quests.available_quests(char, gamedata, "guild", fac)
            if avail:
                opts.append(("accept", f"接取晉階任務:{gamedata.quests[avail[0]]['name']}"))
        rank_lbl = f"(階級:{factions.rank_name(char, gamedata, fac)})" if factions.is_member(char, fac) else ""
        choice = ui.menu(f"{f['name']}事務{rank_lbl}", opts, allow_back=True)
        if choice is None:
            return None
        if choice == "join":
            reason = factions.join_block_reason(char, gamedata, fac)
            if reason:
                ui.message(reason, style="yellow")
            else:
                factions.join(char, fac)
                ui.message(f"你被接納為{f['name']}的{factions.rank_name(char, gamedata, fac)} —— "
                           "自此巢穴是你的家,階序是你攀爬的路。", style="bold red")
        elif choice == "accept":
            avail = quests.available_quests(char, gamedata, "guild", fac)
            if avail:
                _accept_and_brief(state, gamedata, avail[0])
                return None
        elif choice == "duel":
            _qid, master = _lair_pending_duel(char, gamedata, fac)
            if not master:
                continue
            ui.rule(f"{f['ranks'][-1]}之爭")
            ui.message(f"最後一階只能以血與牙來定 —— 你直面{gamedata.bestiary[master]['name']}。", style="bold red")
            boss = combat.spawn_creature(gamedata, master, state.rng)
            if run_battle(state, gamedata, boss) == "dead":
                return "dead"
            quests.record_kill(char, master)
            quests.check_completion(char, gamedata)   # 頂階任務完成 → 晉升 + 授頂階誓福(grant_boon)+ 頭銜旗
            ui.message(f"你踏著對手的血,坐上了{f['name']}的最高之位 —— 你成了"
                       f"{factions.rank_name(char, gamedata, fac)}。", style="bold green")
            return None


def action_lair(state: GameState, gamedata: GameData) -> str | None:
    """R51 巢穴(安全區)+ R52 血族/獵群階級事務 + 巢穴升級(rank-gated 設施)。
    回傳 'dead'(頂階決鬥身亡)或 None。巢穴非城/鎮 → R50 圍捕不觸發;hub 已以詛咒閘擋凡人。"""
    char = state.player
    loc = world.current_location(char, gamedata)
    if not _player_is_lair_kin(char, loc):
        return None
    lair = loc.get("lair")
    fac = _LAIR_FACTION[lair]
    loc_id = char.location_id
    kin = next((n for n in gamedata.npcs if gamedata.npcs[n].get("location") == loc_id), None)
    while True:
        rank = factions.rank_index(char, fac)
        affairs_lbl = ("🩸 血族事務" if lair == "vampire" else "🐺 獵群事務") \
            + (f"(階級:{factions.rank_name(char, gamedata, fac)})" if rank >= 0 else "(入會)")
        opts = [("affairs", affairs_lbl)]
        if lair == "vampire":
            opts.append(("feed", "🩸 安心進食(同類供血,不被撞見)"))
        elif lair == "werewolf" and lycanthropy.can_transform(char, state, gamedata):
            opts.append(("shift", "🐺 在巢穴中獸化(安全)"))
        if rank >= 1:        # R52 巢穴升級:血泉/獵壇(即時全回)
            opts.append(("font", "🩸 血泉(即時全回)" if lair == "vampire" else "🐺 獵壇(即時全回)"))
        if rank >= 2:        # R52 巢穴升級:補給(補滿治療藥水)
            opts.append(("supply", "血庫補給(補滿治療藥水)" if lair == "vampire" else "獸糧補給(補滿治療藥水)"))
        opts += [("rest", "在此安歇(免費全回 + 精神飽滿)"),
                 ("deposit", "存入密窖(卸下負重)"), ("withdraw", "從密窖取出")]
        if kin:
            opts.append(("kin", f"與{gamedata.npcs[kin]['name']}交談"))
        choice = ui.menu(loc["name"], opts, allow_back=True)
        if choice is None:
            return None
        if choice == "affairs":
            if _lair_affairs(state, gamedata, fac) == "dead":
                return "dead"
        elif choice == "feed":
            res = vampirism.feed(state, gamedata, safe=True)     # 同類供血:必不被撞見
            ui.message(f"同類為你引來溫順的活人 —— 你飽飲一頓,飢渴盡退(回復 {res['healed']} 生命),無人撞見。",
                       style="bold green")
        elif choice == "shift":
            action_use_power(state, gamedata)                    # 變身;巢穴非城鎮 → 無圍捕
        elif choice == "font":
            char.health, char.magicka, char.fatigue = char.max_health, char.max_magicka, char.max_fatigue
            party.heal_full(char, gamedata)
            ui.message("你俯身飲下巢穴湧出的血泉 —— 傷勢瞬間癒合、氣力如新(即時、不耗時)。" if lair == "vampire"
                       else "你在獵壇前飽食生肉 —— 傷勢瞬間癒合、氣力如新(即時、不耗時)。", style="bold green")
        elif choice == "supply":
            got = 0
            while inventory.count_item(char, "healing_potion") < 3:
                inventory.add_item(char, "healing_potion", 1)
                got += 1
            ui.message(f"同類替你備足了補給(治療藥水 +{got},補至 3 瓶)。" if got else "你的補給已滿。",
                       style="green")
        elif choice == "rest":
            char.health, char.magicka, char.fatigue = char.max_health, char.max_magicka, char.max_fatigue
            party.heal_full(char, gamedata)
            housing.set_well_rested(char, state.time.absolute_hours())
            state.time.advance(8)
            ui.message("你在同類環伺的巢穴中安歇一晚 —— 氣力盡復,精神飽滿(此後一段時間技能成長加速)。",
                       style="bold green")
        elif choice == "deposit":
            _stash_transfer(state, gamedata, loc_id, deposit=True)
        elif choice == "withdraw":
            _stash_transfer(state, gamedata, loc_id, deposit=False)
        elif choice == "kin" and kin:
            _lair_kin_talk(state, gamedata, kin)


def _lair_kin_talk(state: GameState, gamedata: GameData, nid: str) -> None:
    """與巢穴同類交談:招呼 +(好感足夠且未接/未完成)接其委託(招募同類同伴)。複用 dialogue/任務管線。"""
    char = state.player
    npc = gamedata.npcs[nid]
    ui.message(npc.get("greeting", ""), style="cyan")
    offered = dialogue.offered_quest(char, gamedata, nid)
    if offered:
        if ui.confirm(f"接受{npc['name']}的委託「{gamedata.quests[offered]['name']}」?"):
            _accept_and_brief(state, gamedata, offered)
    else:
        ui.message("(你與同類在火光邊低語了一陣 —— 暫無新的託付。)", style="grey70")


# R84 亡命徒地下世界:銷贓 fence + 地下委託 + 藏身處(安全區)。is_outlaw 閘可見性;refuge 地點 danger1·非城鎮 → 天然安全區。
_BLACK_MARKET = ["lockpick", "skooma", "moon_sugar", "nightshade"]   # 黑市常售(亡命徒窩點;防套利地板恆守)

# R98 神話黎明同志「禁術貨源」可購清單:廣義黑市稀材(平時難買的試劑 + 靈魂石)。
# 🔴 全為既有可購 id、刻意排除 world._LOOT_ONLY_MATERIALS(daedra_heart/dragon_scale);
# 售價走 world.buy_price(內建 max(1,round,sell+1) 地板 → 買回再賣恆虧,金幣只出不進)。
_MYTHIC_SUPPLY = ["vampire_dust", "void_salts", "deathbell", "nightshade",
                  "crimson_nirnroot", "glow_dust",
                  "empty_common_soul_gem", "empty_greater_soul_gem"]


def action_fence(state: GameState, gamedata: GameData) -> None:
    """銷贓窩點:贓物/雜物以加價(fence_bonus·隨惡名分級)賣出 + 購入黑市貨。
    🔴 防套利:黑市買價恆 = max(正常買價, 該物銷價+1) > 銷價 → 買來回銷必虧,杜絕無限刷錢(比照 R33)。"""
    char = state.player
    bonus = crime.fence_bonus(char)

    def fprice_text(iid):                           # R225 ④:選單標籤的銷贓價(有贓物件數時分贓物 / 一般兩個價;單一出處 = world.fence_*)
        hot = inventory.stolen_on_person(char, iid)
        if not hot:
            return f"銷 {world.fence_sell_price(char, gamedata, iid)} 金"
        return (f"銷 贓物 {world.fence_stolen_price(char, gamedata, iid)} 金(×{hot})"
                f" · 一般 {world.fence_sell_price(char, gamedata, iid)} 金")

    def bm_price(iid):                              # R200 黑市買價單一出處:選單標籤與扣款共用(防套利地板:恆 > 銷贓價)
        return world.black_market_price(char, gamedata, iid)

    while True:
        choice = ui.menu(f"銷贓窩點(加價 +{ui.pct(bonus)}%)",
                         [("sell", "銷贓(賣出贓物/雜物)"), ("buy", "購入黑市貨")], allow_back=True)
        if choice is None:
            return
        if choice == "sell":
            while True:
                sellable = [s for s in char.inventory
                            if gamedata.item(s["id"])["value"] > 0 and not gamedata.item(s["id"]).get("no_sell")]   # R108:聖物不可賣(可存倉庫)
                if not sellable:
                    ui.message("沒有可銷的東西。", style="grey70")
                    break
                opts = [(s["id"], f"{ui.item_label(gamedata, char, s['id'], s['qty'])} — {fprice_text(s['id'])}")
                        for s in sellable]
                iid = ui.menu(f"銷什麼?(你有 {char.gold} 金)", opts, allow_back=True)
                if iid is None:
                    break
                owned = inventory.count_item(char, iid)
                # R114C:預設銷「全部」;僅有一件的高價品加確認
                if owned <= 1:
                    if (gamedata.item(iid)["value"] >= SELL_CONFIRM_VALUE
                            and not ui.confirm(f"銷出你僅有的{gamedata.item_name(iid)}"
                                               f"(銷 {world.fence_quote(char, gamedata, iid, 1)['total']} 金)?")):
                        continue
                    qty = 1
                else:
                    dflt = 1 if gamedata.item(iid)["value"] >= SELL_CONFIRM_VALUE else owned
                    _hot = inventory.stolen_on_person(char, iid)
                    qty = ui.ask_int(f"銷幾個?(共 {owned}" + (f";其中 {_hot} 件贓物,先出" if _hot else "") + ")", dflt, 1, owned)
                # R225 ④:報價在迴圈前一次算定(贓物先出、價錢固定),實收 = 報價;逐件的交易經驗微升不再讓實收與預覽分家
                quote = world.fence_quote(char, gamedata, iid, qty)
                unit_prices = [quote["hot_price"]] * quote["hot"] + [quote["clean_price"]] * (qty - quote["hot"])
                sold = 0
                for _ in range(qty):
                    if inventory.count_item(char, iid) <= 0:
                        break
                    inventory.remove_item(char, iid, 1)              # R223:離開背包一律贓物先走(記錄在 remove_item 裡扣)
                    sold += 1
                    ui.show_events(progression.use_skill(char, gamedata, "mercantile", 0.3), gamedata)   # R197 審查:賣貨升點原被丟棄
                total = sum(unit_prices[:sold])
                char.gold += total
                stats.recompute_max_resources(char, gamedata)   # 銷掉穿戴中最後一件會自動卸下 → 重算
                ui.message(f"銷出 {gamedata.item_name(iid)} ×{sold},得 {total} 金"
                           + (f"(其中贓物 {min(quote['hot'], sold)} 件,每件 {quote['hot_price']} 金)" if quote["hot"] else "") + "。",
                           style="green")
        elif choice == "buy":
            while True:
                opts = [(iid, f"{gamedata.item_name(iid)} — {bm_price(iid)} 金") for iid in _BLACK_MARKET]
                iid = ui.menu(f"購入什麼?(你有 {char.gold} 金)", opts, allow_back=True)
                if iid is None:
                    break
                price = bm_price(iid)
                if char.gold < price:
                    ui.message("錢不夠。", style="yellow")
                    continue
                char.gold -= price
                inventory.add_item(char, iid, 1)
                ui.message(f"購入 {gamedata.item_name(iid)},付 {price} 金。", style="green")


def _comrade_supply(state: GameState, gamedata: GameData) -> None:
    """R98 神話黎明同志「禁術貨源」:買入廣義黑市稀材(buy-only)。
    price 走 world.buy_price 內建防套利地板(買回再賣恆虧),金幣只出不進。"""
    char = state.player
    while True:
        opts = [(iid, f"{gamedata.item_name(iid)} — {world.buy_price(char, gamedata, iid)} 金")
                for iid in _MYTHIC_SUPPLY]
        iid = ui.menu(f"禁術貨源(你有 {char.gold} 金)", opts, allow_back=True)
        if iid is None:
            return
        price = world.buy_price(char, gamedata, iid)
        if char.gold < price:
            ui.message("錢不夠。", style="yellow")
            continue
        char.gold -= price
        inventory.add_item(char, iid, 1)
        ui.message(f"購入 {gamedata.item_name(iid)},付 {price} 金。", style="green")


def _comrade_contract(state: GameState, gamedata: GameData) -> str | None:
    """R98 黑暗兄弟會同志「接私活」:就地領受/執行合約(複用聖所合約池,無雙重獎勵)。
    刻意只開接取/執行(不含聖所專屬的洗白/五戒)→ 不把可攜式賞金洗白偷渡進來。回傳 'dead'|None。"""
    char = state.player
    _report_quests(state, gamedata)   # 先結算可能已交付的合約
    while True:
        active = _active_db_quest(state, gamedata)
        opts: list = []
        if active:
            hint = _contract_hint(state, gamedata, active)   # R109 鐵律:不出擊·只指路
            if hint:
                ui.message(hint, style="magenta")
        else:
            avail = quests.available_quests(char, gamedata, "guild", brotherhood.FACTION)
            if avail:
                opts.append(("accept", "接取新合約"))
            else:
                ui.message("「……眼下沒有見得了人的活計。靜候風聲。」", style="grey70")
        choice = ui.menu("私活", opts, allow_back=True) if opts else None
        if choice is None:
            return None
        if choice == "accept":
            avail = quests.available_quests(char, gamedata, "guild", brotherhood.FACTION)
            if avail:
                _accept_and_brief(state, gamedata, avail[0])


def _undercover_missions(state: GameState, gamedata: GameData) -> str | None:
    """R100 潛入任務榜:列出掩護期可接的滲透/破壞(向 A·降忠降密)與證明忠誠(向 B·升忠升密)
    及結局(抽身/叛變)任務(source:undercover·requires_cover/requires_loyalty 閘)。回傳 'dead'|None。"""
    char = state.player
    while True:
        avail = quests.available_quests(char, gamedata, "undercover")
        if not avail:
            ui.message("眼下沒有可接的潛入差事 —— 維持低調,靜待時機(忠誠或掩護的變化會帶來新選擇)。",
                       style="grey70")
            return None
        opts = [(qid, f"{gamedata.quests[qid]['name']} — {quests.objective_text(char, gamedata, qid)}")
                for qid in avail]
        qid = ui.menu("潛入任務", opts, allow_back=True)
        if qid is None:
            return None
        _accept_and_brief(state, gamedata, qid)


def _undercover_hall(state: GameState, gamedata: GameData, true_guild: str) -> None:
    """R100 間諜事務(真實公會 A 大廳的 rank-gated 入口):接受潛入任務(入局)或處理潛入差事。"""
    char = state.player
    b = undercover.INFILTRATE_PAIRS[true_guild]
    bname = gamedata.factions[b]["name"]
    while True:
        opts = []
        active = undercover.on_mission(char) and char.cover_true_guild == true_guild
        if active:
            opts.append(("missions", f"🎭 潛入差事(滲透破壞{bname} 或 取信於敵 · 結局)"))
        elif undercover.can_infiltrate(char, gamedata, true_guild):
            opts.append(("infiltrate", f"🎭 領受潛入任務 —— 滲透{bname}(取得掩護身分)"))
        if not opts:
            return
        if active:
            ui.message(f"【掩護狀態】滲透{bname}中 · 掩護完整度 {char.cover_secrecy}/100 · "
                       f"忠誠 {char.cover_loyalty:+d}(負=忠於我方 / 正=傾向{bname})"
                       + ("·⚠ 有人起疑,速去滅口" if char.cover_knower else ""), style="yellow")
        choice = ui.menu("間諜事務", opts, allow_back=True)
        if choice is None:
            return
        if choice == "infiltrate":
            undercover.infiltrate(char, state, gamedata, true_guild=true_guild, cover_guild=b)
            ui.message(f"你領命潛入{bname} —— 自此你有兩張面孔。替他們賣力可鞏固掩護(卻漸生同情);"
                       f"為我方蒐證破壞則推進任務(卻降低掩護、招致疑心)。", style="bold yellow")
        elif choice == "missions":
            if _undercover_missions(state, gamedata) == "dead":
                return


def _counterintel_board(state: GameState, gamedata: GameData) -> None:
    """R99 反間委託榜:列出本省被脈動聚光的 cint_* 反間契約(獵敵方諜員)。
    犯罪公會 rank-gated 大廳服務(由各大廳閘 rank≥CINT_RANK);複用 R79 board+pulse,與正規告示板分流。"""
    char = state.player
    province = world.current_location(char, gamedata)["province"]
    while True:
        today = worldpulse.day_index(state)
        avail = [q for q in quests.available_quests(char, gamedata, "board", province=province, day=today)
                 if q.startswith("cint_")]
        if not avail:
            ui.message("眼下沒有反間的線報 —— 敵方諜員蟄伏未動,或風聲尚未傳到本地。"
                       "(反間委託隨『四方傳聞』的風向起落)", style="grey70")
            return
        opts = [(qid, f"{gamedata.quests[qid]['name']} — {quests.objective_text(char, gamedata, qid)}"
                 f"(賞 {gamedata.quests[qid]['reward'].get('gold', 0)} 金·聲望 +{gamedata.quests[qid]['reward'].get('fame', 0)})")
                for qid in avail]
        qid = ui.menu("反間委託榜", opts, allow_back=True)
        if qid is None:
            return
        _accept_and_brief(state, gamedata, qid)


def _underworld_contracts(state: GameState, gamedata: GameData) -> None:
    """地下委託:列出本省被聚光的 ucomm_* 可重複契約(複用 R79 board+pulse;與正規告示板分流)。"""
    char = state.player
    province = world.current_location(char, gamedata)["province"]
    while True:
        today = worldpulse.day_index(state)
        avail = [q for q in quests.available_quests(char, gamedata, "board", province=province, day=today)
                 if q.startswith("ucomm_")]
        if not avail:
            ui.message("地下風聲未起 —— 眼下沒有見得了人的委託。(地下委託隨『四方傳聞』的風向起落)", style="grey70")
            return
        opts = [(qid, f"{gamedata.quests[qid]['name']} — {quests.objective_text(char, gamedata, qid)}"
                 f"(賞 {gamedata.quests[qid]['reward'].get('gold', 0)} 金·惡名 +{gamedata.quests[qid]['reward'].get('infamy', 0)})")
                for qid in avail]
        qid = ui.menu("地下委託", opts, allow_back=True)
        if qid is None:
            return
        _accept_and_brief(state, gamedata, qid)


def action_refuge(state: GameState, gamedata: GameData) -> None:
    """R84 亡命徒藏身處(安全區):休息 / 密窖 / 銷贓 / 地下委託。
    refuge 地點 danger1·非城鎮 → guard_confrontation/_curse_manhunt 天然不觸發;hub 已以 is_outlaw 閘擋良民。"""
    char = state.player
    loc = world.current_location(char, gamedata)
    if not crime.is_outlaw(char) or not loc.get("refuge"):
        return
    loc_id = char.location_id
    while True:
        title = crime.notoriety_title(char)
        header = loc["name"] + (f"(身分:{title})" if title else "")
        opts = [("rest", "在此安歇(免費全回 + 精神飽滿)"),
                ("fence", "🪙 銷贓窩點"),
                ("contracts", "📜 地下委託"),
                ("deposit", "存入密窖(卸下負重)"),
                ("withdraw", "從密窖取出")]
        choice = ui.menu(header, opts, allow_back=True)
        if choice is None:
            return
        if choice == "rest":
            char.health, char.magicka, char.fatigue = char.max_health, char.max_magicka, char.max_fatigue
            party.heal_full(char, gamedata)
            housing.set_well_rested(char, state.time.absolute_hours())
            state.time.advance(8)
            ui.message("你在亡命徒環伺的窩點歇了一晚 —— 氣力盡復,精神飽滿(此後一段時間技能成長加速)。",
                       style="bold green")
        elif choice == "fence":
            action_fence(state, gamedata)
        elif choice == "contracts":
            _underworld_contracts(state, gamedata)
        elif choice == "deposit":
            _stash_transfer(state, gamedata, loc_id, deposit=True)
        elif choice == "withdraw":
            _stash_transfer(state, gamedata, loc_id, deposit=False)


def action_feed(state: GameState, gamedata: GameData) -> None:
    """吸血鬼進食:獵取活人 → 飢餓歸零(階級 0)、回血;白天易被撞見而染上賞金。"""
    char = state.player
    stg = vampirism.stage(char, state)
    if stg == 0:
        if not ui.confirm("你尚未飢渴(已是初擁之境),仍要進食嗎?"):
            return
    if not ui.confirm("你潛近一名落單的活人,獠牙逼近其頸動脈 —— 下手嗎?"):
        return
    res = vampirism.feed(state, gamedata)
    ui.message(f"溫熱的鮮血湧入,飢渴退去 —— 回復了 {res['healed']} 點生命,血之飢餓重歸初擁。",
               style="bold red")
    if res["caught"]:
        ui.message(f"但你被人撞見了!{res['province']}懸起了你的賞金(+{res['bounty']}),惡名加身。",
                   style="yellow")
    else:
        ui.message("夜色掩護了你,無人知曉。", style="grey70")


CURE_QID = "cure_vampirism"


def action_vampire_cure(state: GameState, gamedata: GameData) -> None:
    """探詢/推進/完成「驅逐血咒」——D 治療任務(任何法師公會,僅吸血鬼可見)。"""
    char = state.player
    if not char.is_vampire:
        return
    _report_quests(state, gamedata)   # 先結算可能已達標的採集/擊殺階段

    if quests.is_done(char, CURE_QID):
        ui.message("梅莉桑德取出你備齊的大蒜、毒茄參與那瓶受詛之血,在燭火與符文間低聲誦咒……",
                   style="white")
        if not ui.confirm("血咒之根將在此夜被斬斷 —— 進行解咒儀式嗎?"):
            return
        vampirism.cure(char, gamedata)
        char.completed_quests.remove(CURE_QID)   # 解咒可重複(日後再被感染,可再求一次)
        ui.rule("血咒已解")
        ui.message("一陣撕裂般的劇痛後,暖意重回血脈 —— 你的心臟再度跳動,恢復了凡人之身。",
                   style="bold green")
        return

    if quests.is_active(char, CURE_QID):
        ui.message(f"解咒進度:{quests.objective_text(char, gamedata, CURE_QID)}", style="white")
        ui.message("備齊媒介、取得受詛之血後,回到任一法師公會行儀式。", style="grey70")
        return

    ui.message(gamedata.quests[CURE_QID]["text"], style="white")
    if ui.confirm("接下『驅逐血咒』,踏上解咒之路嗎?"):
        quests.accept_quest(char, gamedata, CURE_QID)
        ui.message("已接取任務:驅逐血咒", style="bold yellow")
        _report_quests(state, gamedata)


SKOOMA_CURE_QID = skooma.CURE_QUEST_ID   # 唯一來源在 skooma.py(自然戒除時亦由其棄置殘留任務)


def action_skooma_cure(state: GameState, gamedata: GameData) -> None:
    """探詢/推進/完成『淨糖之儀』—— 解除斯庫瑪/月糖之癮(任何聚落療者,僅成癮者可見)。"""
    char = state.player
    if not skooma.is_addicted(char):
        return
    _report_quests(state, gamedata)   # 先結算可能已達標的採集/擊殺階段

    if quests.is_done(char, SKOOMA_CURE_QID):
        ui.message("療者取來你備齊的大蒜、毒茄參與那縷暗潮腐血,在雙月的微光下行起古老的淨糖之儀……",
                   style="white")
        if not ui.confirm("月糖之癮將在此夜被滌淨 —— 進行淨糖之儀嗎?"):
            return
        skooma.cure(char, gamedata)
        char.completed_quests.remove(SKOOMA_CURE_QID)   # 解咒可重複(日後再沾染,可再求一次)
        ui.rule("月糖之癮已解")
        ui.message("一陣翻江倒海的冷顫後,渴求自血脈退散 —— 你的神智重歸澄澈,不再為那抹甜所縛。",
                   style="bold green")
        return

    if quests.is_active(char, SKOOMA_CURE_QID):
        ui.message(f"淨糖進度:{quests.objective_text(char, gamedata, SKOOMA_CURE_QID)}", style="white")
        ui.message("備齊淨化媒介、取得暗潮腐血後,回到任一聚落療者處行儀式。", style="grey70")
        return

    ui.message(gamedata.quests[SKOOMA_CURE_QID]["text"], style="white")
    if ui.confirm("接下『淨糖之儀』,踏上戒除之路嗎?"):
        quests.accept_quest(char, gamedata, SKOOMA_CURE_QID)
        ui.message("已接取任務:淨糖之儀", style="bold yellow")
        _report_quests(state, gamedata)


WEREWOLF_CURE_QID = "cure_lycanthropy"


def action_disease_cure(state: GameState, gamedata: GameData) -> None:
    """R53 神殿療者淨化(任何聚落,僅有病/潛伏時可見):免費治好普通病 + 解吸血/狼人**潛伏期**。
    🔴 **不解已轉化的吸血鬼/狼人**(那仍須各自的深度解咒任務)。"""
    char = state.player
    if not (diseases.has_any(char) or vampirism.is_infected(char) or lycanthropy.is_infected(char)):
        ui.message("神殿療者端詳了你一陣:「你身上並無需要淨化的病症,旅人。」", style="grey70")
        return
    if not ui.confirm("讓神殿療者為你誦經淨化(免費)?"):
        return
    res = diseases.purify(char, gamedata)
    ui.rule("神殿淨化")
    ui.message("神殿療者以聖水與禱詞為你淨化 —— " + diseases.purify_message(res), style="bold green")


def action_werewolf_cure(state: GameState, gamedata: GameData) -> None:
    """探詢/推進/完成『滌淨獸血』—— 解除狼人化(任何聚落的獵巫女巫,僅狼人可見)。"""
    char = state.player
    if not lycanthropy.is_werewolf(char):
        return
    _report_quests(state, gamedata)   # 先結算可能已達標的採集/擊殺階段

    if quests.is_done(char, WEREWOLF_CURE_QID):
        ui.message("獵巫女巫取來你備齊的格倫摩女巫之首與那縷受詛獸血,在篝火與符文間誦起淨化的古調……",
                   style="white")
        if not ui.confirm("獸血之咒將在此夜被滌淨 —— 進行解咒儀式嗎?"):
            return
        lycanthropy.cure(char, gamedata)
        char.completed_quests.remove(WEREWOLF_CURE_QID)   # 解咒可重複(日後再染,可再求一次)
        ui.rule("獸血之咒已解")
        ui.message("一陣翻江倒海的灼痛後,奔流的狼血漸漸冷卻 —— 你重歸純粹的凡人之軀,不再受月之牽引。",
                   style="bold green")
        return

    if quests.is_active(char, WEREWOLF_CURE_QID):
        ui.message(f"滌淨進度:{quests.objective_text(char, gamedata, WEREWOLF_CURE_QID)}", style="white")
        ui.message("備齊淨化媒介、取得受詛獸血後,回到任一聚落的獵巫女巫處行儀式。", style="grey70")
        return

    ui.message(gamedata.quests[WEREWOLF_CURE_QID]["text"], style="white")
    if ui.confirm("接下『滌淨獸血』,踏上解咒之路嗎?"):
        quests.accept_quest(char, gamedata, WEREWOLF_CURE_QID)
        ui.message("已接取任務:滌淨獸血", style="bold yellow")
        _report_quests(state, gamedata)


# ======================================================================
# 黑暗兄弟會聖所(合約晉升 + 夜母祝福 + 洗白賞金)
# ======================================================================
def _active_faction_quest(state: GameState, gamedata: GameData, faction_id: str) -> str | None:
    """目前進行中、屬於某公會的任務 id(沒有則 None)。"""
    for qid in state.player.quests:
        if gamedata.quests.get(qid, {}).get("faction") == faction_id:
            return qid
    return None


def _contract_hint(state: GameState, gamedata: GameData, active: str) -> str | None:
    """R109 鐵律:公會合約**一律不在大廳出擊**,目標存在於世界裡、須親自前往了結。
    回傳大廳顯示的「前往何處」指路文字(全數已了結則 None,待 _report_quests 結算):
    - kill(怪物合約·db3/md3/kn 等)→ 在指定省(provinces)荒野狩獵;
    - assassinate(DB/神話黎明置放 NPC)→ 前往目標潛伏的城市暗殺(目擊制)。"""
    char = state.player
    q = gamedata.quests.get(active, {})
    obj, _, _ = quests.current_objective(char, gamedata, active)
    if obj.get("type") == "kill":
        tname = gamedata.bestiary[obj["creature"]]["name"]
        hl = q.get("hunt_location")
        if hl and hl in (gamedata.world or {}).get("locations", {}):
            where = gamedata.location(hl)["name"]            # 精確地點(唯一 villain)
        else:
            provs = q.get("provinces")
            where = f"{'、'.join(provs)}的荒野" if provs else "荒野"
        return f"合約目標「{tname}」出沒於{where} —— 循線親自前往狩獵了結。"
    tgts = [n for n in quests._hit_targets(obj) if n not in getattr(char, "murdered_npcs", [])]
    if not tgts:
        return None   # 全數已了結,待 _report_quests 結算
    names = "、".join(gamedata.npcs[n]["name"] for n in tgts)
    locs = "、".join(sorted({gamedata.location(gamedata.npcs[n]["location"])["name"] for n in tgts}))
    return f"待了結的合約目標:{names}(潛伏於 {locs})—— 前往該地取其性命。"


def _active_db_quest(state: GameState, gamedata: GameData) -> str | None:
    """目前進行中的黑暗兄弟會合約 id(沒有則 None)。"""
    return _active_faction_quest(state, gamedata, brotherhood.FACTION)


def action_sanctuary(state: GameState, gamedata: GameData) -> str | None:
    """黑暗兄弟會聖所:接取/執行合約、洗白賞金、重溫五戒。回傳 'dead'|None。"""
    char = state.player
    if not brotherhood.is_member(char):
        return None
    _report_quests(state, gamedata)   # 先結算可能已交付的合約
    ui.guild_panel(char, gamedata, brotherhood.FACTION)
    rk = brotherhood.rank(char)
    if rk > 0:
        ui.message(f"夜母祝福:潛殺傷害 +{int(round(rk * formulas.NIGHT_MOTHER_SNEAK_PER_RANK * 100))}%。",
                   style="magenta")

    while True:
        opts: list = []
        active = _active_db_quest(state, gamedata)
        if active:
            hint = _contract_hint(state, gamedata, active)   # R109 鐵律:不出擊·只指路
            if hint:
                ui.message(hint, style="magenta")
        else:
            avail = quests.available_quests(char, gamedata, "guild", brotherhood.FACTION)
            if avail:
                opts.append(("accept", "接取新合約"))
        province = crime.province_of(char, gamedata)
        if crime.bounty(char, province) > 0:
            owed = crime.bounty(char, province)
            cost = brotherhood.launder_cost(char, gamedata, owed)
            opts.append(("launder", f"洗白{province}的賞金({owed} → {cost} 金)"))
        if factions.rank_index(char, brotherhood.FACTION) >= CINT_RANK:   # R99 高階反間委託榜
            opts.append(("counterintel", "🕵 反間委託榜（獵敵方諜員)"))
        if undercover.hall_has_business(char, gamedata, brotherhood.FACTION):   # R100 間諜事務
            opts.append(("spy", "🎭 間諜事務（潛入宿敵)"))
        opts.append(("tenets", "重溫五戒"))
        choice = ui.menu("聖所", opts, allow_back=True)
        if choice is None:
            return None
        if choice == "accept":
            avail = quests.available_quests(char, gamedata, "guild", brotherhood.FACTION)
            if avail:
                _accept_and_brief(state, gamedata, avail[0])
        elif choice == "launder":
            r = brotherhood.launder_bounty(state, gamedata)
            if r["ok"]:
                ui.message(f"兄弟會的門路替你抹去了{r['province']}的 {r['cleared']} 金賞金"
                           f"(花費 {r['paid']} 金)。", style="green")
            elif "owed" in r:
                ui.message(f"洗白需 {r['owed']} 金,你付不起。", style="red")
        elif choice == "counterintel":
            _counterintel_board(state, gamedata)
        elif choice == "spy":
            _undercover_hall(state, gamedata, brotherhood.FACTION)
        elif choice == "tenets":
            ui.message("黑暗兄弟會五戒:", style="bold magenta")
            for t in brotherhood.TENETS:
                ui.message(f"  {t}", style="white")


# R109 鐵律:傳統「大廳出擊」(action_contract 就地生成合約目標)已移除 —— 公會合約目標一律存在於
# 世界裡,須親自前往了結:唯一 villain 精確到 hunt_location(狩獵鉤子)、置放 NPC 走城內暗殺(assassinate)、
# 泛用群獵走 provinces。大廳只以 _contract_hint 指路,不再生成敵人。


# ======================================================================
# 合約制公會大廳(神話黎明 / 九神騎士團 共用骨架;
# 黑暗兄弟會聖所另有 launder/tenets,維持自有 action_sanctuary 不走此處)
# ======================================================================
_MYTHIC_DAWN_VERSES = [
    "「諸界皆達貢之夢,凡塵不過待焚的薪柴。」",
    "「九聖是牢籠,湮滅之門才是解脫之路。」",
    "「於黎明破曉之時,曼卡將領我等步入天堂。」",
]
_KNIGHTS_NINE_VERSES = [
    "「以無翼者佩利納爾之名,吾劍只為守護而出鞘。」",
    "「九聖同在 —— 阿卡托什的堅毅、瑪拉的慈悲、史丹達爾的公義。」",
    "「縱使秩序將傾,聖徽之光永不熄滅。」",
]


def _contract_hall(state: GameState, gamedata: GameData, faction_id: str, *,
                   stealth: bool, title: str,
                   accept_label: str, execute_label: str, no_quest_msg: str,
                   verses_label: str, verses_intro: str, verses: list,
                   verses_style: str = "bold red",
                   join_prompt: str | None = None, join_success: str | None = None) -> str | None:
    """合約制公會大廳通用骨架:(可選)走入式入會 → 領受/執行委託 → 風味箴言。
    有傳 `join_prompt` 才提供走入入會(九神騎士團於安維爾正面招募);神話黎明改回史實後
    招募只在阿留斯湖遭遇(見 action_explore),故不傳 join_prompt → 對非會員不開門。
    R109 鐵律:合約目標不在大廳生成 —— active 合約僅以 _contract_hint 指路,玩家親自前往了結。回傳 'dead'|None。
    (黑暗兄弟會聖所另有洗白/五戒,維持自有 action_sanctuary。)"""
    char = state.player
    _report_quests(state, gamedata)   # 先結算可能已交付的委託
    ui.guild_panel(char, gamedata, faction_id)

    if not factions.is_member(char, faction_id):
        reason = factions.join_block_reason(char, gamedata, faction_id)
        if reason is not None:
            ui.message(reason, style="yellow")
            return None
        # 走入式入會僅限有傳 join_prompt 的公會(九神騎士團);神話黎明不傳 → 此處對非會員不開門
        # (其神殿服務本就 after_faction-gated,非會員無從抵達;此守門僅為自我文件化+防未來誤接服務)。
        if join_prompt is not None and ui.confirm(join_prompt):
            factions.join(char, faction_id)
            ui.message(join_success.format(rank=factions.rank_name(char, gamedata, faction_id)),
                       style="bold green")
        return None

    while True:
        opts: list = []
        active = _active_faction_quest(state, gamedata, faction_id)
        if active:
            hint = _contract_hint(state, gamedata, active)   # R109 鐵律:公會合約一律不在大廳出擊·只指路
            if hint:
                ui.message(hint, style="magenta")
        else:
            avail = quests.available_quests(char, gamedata, "guild", faction_id)
            if avail:
                opts.append(("accept", accept_label))
            else:
                ui.message(factions.advance_block_reason(char, gamedata, faction_id)
                           or no_quest_msg, style="grey70")
        # R99:犯罪邪教高階(神話黎明)解鎖反間委託榜;九神騎士團非犯罪公會 → 不顯示
        if factions.is_criminal_guild(faction_id) and factions.rank_index(char, faction_id) >= CINT_RANK:
            opts.append(("counterintel", "🕵 反間委託榜（獵敵方諜員)"))
        # R100:神話黎明派你潛入九神騎士團 —— 間諜事務(knights 非 INFILTRATE_PAIRS → 不顯示)
        if undercover.hall_has_business(char, gamedata, faction_id):
            opts.append(("spy", "🎭 間諜事務（潛入宿敵)"))
        # R108:聖物的召喚(九神騎士團限定)—— 走過朝聖(pilgrim_vision)的聖殿騎士(rank≥2)
        # 方見佩利納爾的異象;available_quests 以 requires_event/faction_rank/quest 鏈把關。
        if faction_id == "knights_nine" and quests.available_quests(char, gamedata, "relic"):
            opts.append(("relic", "⚜ 聖物的召喚（佩利納爾的異象)"))
        opts.append(("verses", verses_label))
        choice = ui.menu(title, opts, allow_back=True)
        if choice is None:
            return None
        if choice == "accept":
            avail = quests.available_quests(char, gamedata, "guild", faction_id)
            if avail:
                _accept_and_brief(state, gamedata, avail[0])
        elif choice == "counterintel":
            _counterintel_board(state, gamedata)
        elif choice == "spy":
            _undercover_hall(state, gamedata, faction_id)
        elif choice == "relic":
            relics = quests.available_quests(char, gamedata, "relic")
            if relics:
                _accept_and_brief(state, gamedata, relics[0])
        elif choice == "verses":
            ui.message(verses_intro, style=verses_style)
            for line in verses:
                ui.message(f"  {line}", style="white")


def action_mythic_dawn(state: GameState, gamedata: GameData) -> str | None:
    """神話黎明聖堂(神殿內,僅會員可達):領受/執行『獻祭』合約、聆聽《魔典》箴言。回傳 'dead'|None。
    不設走入式入會 —— 招募改回史實,只在阿留斯湖洞窟遭遇教徒、口才說服(見 action_explore)。"""
    return _contract_hall(
        state, gamedata, "mythic_dawn", stealth=True,
        title="神話黎明聖堂", accept_label="領受新的獻祭",
        execute_label="執行獻祭 —— 行刺{tname}",
        no_quest_msg="聖堂目前沒有交付給你的獻祭。",
        verses_label="聆聽《魔典》箴言", verses_intro="赤袍信徒誦讀《魔典》:",
        verses=_MYTHIC_DAWN_VERSES, verses_style="bold red")


def action_knights_hall(state: GameState, gamedata: GameData) -> str | None:
    """九聖小修道院:入會、領受/出征聖戰委託、聆聽聖訓。回傳 'dead'|None。"""
    return _contract_hall(
        state, gamedata, "knights_nine", stealth=False,
        join_prompt="騎士團長按劍而立:「湮滅之門已開,聖團需要新的劍。可願以聖光與鋼鐵,加入九神騎士團?」",
        join_success="你跪在九聖祭壇前立誓,成為九神騎士團的「{rank}」。",
        title="九聖小修道院", accept_label="領受新的聖戰",
        execute_label="出征討伐 —— {tname}",
        no_quest_msg="修道院目前沒有交付給你的聖戰。",
        verses_label="聆聽聖訓", verses_intro="騎士團長誦念聖訓:",
        verses=_KNIGHTS_NINE_VERSES, verses_style="bold cyan")


def _hire_mercenary(state: GameState, gamedata: GameData) -> None:
    char = state.player
    if len(char.companions) >= MAX_PARTY:
        ui.message(f"隊伍已滿(最多 {MAX_PARTY} 名傭兵),先解散一名吧。", style="yellow")
        return
    avail = [cid for cid in gamedata.companions
             if cid not in char.companions and not gamedata.companions[cid].get("troop")
             and not gamedata.companions[cid].get("warlord")    # warlord 將領唯營地可招
             and not gamedata.companions[cid].get("circle")     # circle 盾袍兄弟唯戰友團聖殿召集
             and not gamedata.companions[cid].get("recruit_quest")]  # 具名招募同伴唯任務取得(非花錢即得)
    disc = factions.merc_discount(char, gamedata)               # 戰友團「盾袍之誼」:招募折扣
    def _merc_price(cid: str) -> int:
        return world.service_price(char, gamedata, gamedata.companions[cid]["cost"], disc)
    opts = [(cid, f"{gamedata.companions[cid]['name']} — {_merc_price(cid)} 金:"
             f"{gamedata.companions[cid]['blurb']}") for cid in avail]
    _rn = world.rebate_note(char, gamedata)
    cid = ui.menu(f"雇用哪位?(你有 {char.gold} 金" + (f",{_rn}" if _rn else "") + ")", opts, allow_back=True)
    if cid is None:
        return
    cost = _merc_price(cid)
    if char.gold < cost:
        ui.message("金幣不足。", style="red")
        return
    char.gold -= cost
    char.companions.append(cid)
    ui.message(f"{gamedata.companions[cid]['name']}加入了你的隊伍,將在戰鬥中並肩作戰。", style="bold green")


def _available_shield_siblings(char: Character, gamedata: GameData) -> list[str]:
    """戰友團圈內可召集、尚未在隊伍中的盾袍兄弟(companions.json `circle:true`)。"""
    return [cid for cid in gamedata.companions
            if gamedata.companions[cid].get("circle") and cid not in char.companions]


def _rally_shield_sibling(state: GameState, gamedata: GameData) -> None:
    """內圈戰友召集一名盾袍兄弟並肩作戰(免費,受隊伍上限)。"""
    char = state.player
    if len(char.companions) >= MAX_PARTY:
        ui.message(f"隊伍已滿(最多 {MAX_PARTY} 名),先解散一名再來召集盾袍兄弟。", style="yellow")
        return
    avail = _available_shield_siblings(char, gamedata)
    opts = [(cid, f"{gamedata.companions[cid]['name']} —— {gamedata.companions[cid]['blurb']}")
            for cid in avail]
    cid = ui.menu("召集哪位盾袍兄弟並肩作戰?", opts, allow_back=True)
    if cid is None:
        return
    char.companions.append(cid)
    ui.message(f"{gamedata.companions[cid]['name']}握住你的前臂:「同袍同澤,與子偕行。」"
               "—— 他加入了你的隊伍。", style="bold green")


def _dismiss_mercenary(state: GameState, gamedata: GameData) -> None:
    char = state.player
    opts = [(cid, _party_label(char, gamedata, cid)) for cid in char.companions]
    cid = ui.menu("解散哪位傭兵?", opts, allow_back=True)
    if cid is None:
        return
    char.companions.remove(cid)
    for _loc in [l for l, s in char.stewards.items() if s == cid]:
        char.stewards.pop(_loc, None)        # 解散坐鎮中的總管 → 同步清掉指派,免殘留死 cid 占住總管位
    nm = gamedata.companions.get(cid, {}).get("name", cid)
    # 一律保留持久 HP/負傷/羈絆(離隊不忘交情):具名同伴可免費再召集;雇傭兵再雇用須付酬金。
    # 不清狀態 → 防「解散→再得」零成本回滿血/解負傷(負傷者仍負傷),且羈絆有記憶(玩家要求)。
    if party.keeps_state_on_dismiss(gamedata, cid):
        ui.message(f"{nm}暫別你的隊伍待命 —— 你隨時能再召集{'他' if gamedata.companions.get(cid,{}).get('circle') else '其'}並肩作戰。",
                   style="grey70")
    else:
        ui.message(f"{nm}拿了酬勞暫別 —— 日後可再花酬金雇回,你們並肩的交情仍在。", style="grey70")


def _party_label(char: Character, gamedata: GameData, cid: str) -> str:
    """同伴列表標籤:名 + HP/上限 + 羈絆級(倒下標『負傷』;冊封坐鎮者標『坐鎮〔城〕』=已離隊治理)。"""
    name = gamedata.companions.get(cid, {}).get("name", cid)   # 防毀損存檔的已移除同伴 id
    loc = next((l for l, s in getattr(char, "stewards", {}).items() if s == cid), None)
    if loc:                                                    # 冊封坐鎮 → 離隊不隨行出戰
        return f"{name}（坐鎮 {gamedata.location(loc)['name']}·{party.bond_name(char, cid)})"
    cur, mx = party.current_hp(char, gamedata, cid), party.max_hp(char, gamedata, cid)
    state = "負傷待療" if party.is_downed(char, gamedata, cid) else f"{cur}/{mx}"
    return f"{name}（{state}·{party.bond_name(char, cid)})"


def _summon_named_companion(state: GameState, gamedata: GameData) -> None:
    """召集一名待命同伴歸隊:招募任務具名同伴 + 領主待命侍從(pending)。免費,受隊伍上限。"""
    char = state.player
    if len(char.companions) >= MAX_PARTY:
        ui.message(f"隊伍已滿(最多 {MAX_PARTY} 名),先解散一名再召集。", style="yellow")
        return
    avail = party.summonable(char, gamedata)
    opts = [(cid, f"{gamedata.companions[cid]['name']} —— {gamedata.companions[cid]['blurb']}")
            for cid in avail]
    cid = ui.menu("召集哪位同伴歸隊?", opts, allow_back=True)
    if cid is None:
        return
    char.companions.append(cid)
    if cid in char.pending_companions:            # 領主待命侍從 → 召集後移出待命池
        char.pending_companions.remove(cid)
    ui.message(f"{gamedata.companions[cid]['name']}應召歸隊,與你並肩同行。", style="bold green")


def _talk_companion(state: GameState, gamedata: GameData) -> None:
    """與一名在隊同伴交談:依羈絆階呈現對話;達羈絆門檻 → 可傾聽其心事(接取專屬支線)。"""
    char = state.player
    cid = ui.menu("與哪位同伴交談?",
                  [(c, gamedata.companions.get(c, {}).get("name", c)) for c in char.companions],
                  allow_back=True)
    if cid is None:
        return
    c = gamedata.companions.get(cid, {})
    nm = c.get("name", cid)
    tier = party.bond_tier(char, cid)
    lines = c.get("dialogue", [])
    line = lines[min(tier, len(lines) - 1)] if lines else c.get("blurb", "")
    ui.companion_talk(nm, line, party.bond_name(char, cid))
    if party.arc_done(char, gamedata, cid):
        cap = c.get("capstone", {})
        if cap.get("label"):
            ui.message(f"（忠誠弧已成 · {cap['label']}:{cap.get('desc', '')}）", style="cyan")
        return
    if party.arc_offerable(char, gamedata, cid):
        qid = party.personal_quest_id(gamedata, cid)
        pick = ui.menu(f"{nm}的神情似有未了的心事 —— 願意傾聽嗎?",
                       [("listen", "傾聽他的心事")], allow_back=True)
        if pick == "listen" and qid:
            _accept_and_brief(state, gamedata, qid)


def _equip_companion_gear(state: GameState, gamedata: GameData, cid: str, slot: str) -> None:
    """為同伴裝上背包中的一件武器/護甲(戰利品 sink;呈現導出戰力對比)。"""
    char = state.player
    items = party.equippable_for(char, gamedata, slot)
    label = "武器" if slot == "weapon" else "護甲"
    if not items:
        ui.message(f"背包裡沒有可裝的{label}。", style="grey70")
        return
    nm = gamedata.companions.get(cid, {}).get("name", cid)
    pick = ui.menu(f"為 {nm} 裝上哪件{label}?",
                   [(iid, ui.item_label(gamedata, char, iid)) for iid in items], allow_back=True)
    if pick is None:
        return
    prev = party.preview_gear_stat(char, gamedata, cid, pick)
    if prev:
        lbl, cur, new = prev
        arrow = "↑" if new > cur else ("↓" if new < cur else "＝")
        ui.message(f"換裝對比 · {lbl}:{cur} → {new} {arrow}", style="cyan")
    # 交出的若是你正穿 / 手持的最後一件,會自動從身上脫下(加成隨之收回,見 party.equip_gear)→ 先講明,免得靜默少一件
    _worn_note = ("(你正穿 / 手持著這件,交出後會自動脫下)"
                  if inventory.spare_count(char, pick) <= 0 < inventory.worn_count(char, pick) else "")
    if ui.menu(f"確定把{gamedata.item(pick)['name']}交給{nm}?{_worn_note}", [("yes", "裝上")], allow_back=True) != "yes":
        return
    if party.equip_gear(char, gamedata, cid, pick):
        ui.message(f"你把{gamedata.item(pick)['name']}交給了{nm}。", style="green")


def _choose_companion_build(state: GameState, gamedata: GameData, cid: str) -> None:
    """為同伴定下戰術傾向(永久·功能性)。"""
    char = state.player
    nm = gamedata.companions.get(cid, {}).get("name", cid)
    opts = [(b, f"{party.TACTICS[b]['label']} —— {party.TACTICS[b]['desc']}")
            for b in party.allowed_builds(gamedata, cid)]
    pick = ui.menu(f"為 {nm} 定下戰術傾向(永久,無法更改):", opts, allow_back=True)
    if pick is None:
        return
    if party.choose_build(char, gamedata, cid, pick):
        ui.message(f"{nm} 從此以「{party.TACTICS[pick]['label']}」之姿並肩作戰。", style="green")


def _manage_companion(state: GameState, gamedata: GameData) -> None:
    """檢視/裝備/設定一名同伴:裝備武器護甲(戰力=屬性+技能+裝備)、選戰術傾向。"""
    char = state.player
    cid = ui.menu("管理哪位同伴?",
                  [(c, gamedata.companions.get(c, {}).get("name", c)) for c in char.companions],
                  allow_back=True)
    if cid is None:
        return
    while True:
        ui.companion_manage_panel(char, gamedata, cid)
        gear = char.companion_gear.get(cid, {})
        acts = [("equip_w", "裝備武器"), ("equip_a", "穿戴護甲")]
        if gear.get("weapon"):
            acts.append(("unequip_w", "卸下武器"))
        if gear.get("armor"):
            acts.append(("unequip_a", "卸下護甲"))
        if party.build_offerable(char, gamedata, cid):
            acts.append(("build", "選擇戰術傾向"))
        act = ui.menu(gamedata.companions.get(cid, {}).get("name", cid), acts, allow_back=True)
        if act is None:
            return
        if act in ("equip_w", "equip_a"):
            _equip_companion_gear(state, gamedata, cid, "weapon" if act == "equip_w" else "armor")
        elif act == "unequip_w" and party.unequip_gear(char, gamedata, cid, "weapon"):
            ui.message("你卸下了同伴的武器,收回背包。", style="grey70")
        elif act == "unequip_a" and party.unequip_gear(char, gamedata, cid, "armor"):
            ui.message("你卸下了同伴的護甲,收回背包。", style="grey70")
        elif act == "build":
            _choose_companion_build(state, gamedata, cid)


def action_party(state: GameState, gamedata: GameData) -> None:
    """隊伍管理:檢視/裝備同伴、與同伴交談(專屬支線)、召集待命具名同伴、就地解散(不限旅店)。"""
    char = state.player
    while True:
        summonable = party.summonable(char, gamedata)
        if not char.companions and not summonable:
            ui.message("你目前沒有同伴。(旅店可雇用傭兵;受封武士得侍從;營地可延攬將領)", style="grey70")
            return
        ui.party_panel(char, gamedata)
        opts = []
        if char.companions:
            opts.append(("manage", "檢視 / 裝備同伴 🛡"))
            opts.append(("talk", "與同伴交談"))
        if summonable and len(char.companions) < MAX_PARTY:
            opts.append(("summon", f"召集同伴歸隊({len(summonable)} 人待命)"))
        if char.companions:
            opts.append(("dismiss", "解散一名同伴"))
        choice = ui.menu("隊伍", opts, allow_back=True)
        if choice is None:
            return
        if choice == "manage":
            _manage_companion(state, gamedata)
        elif choice == "talk":
            _talk_companion(state, gamedata)
        elif choice == "summon":
            _summon_named_companion(state, gamedata)
        elif choice == "dismiss":
            _dismiss_mercenary(state, gamedata)


_TRAINER_SPEC_LABEL = {"combat": "戰鬥", "magic": "魔法", "stealth": "潛行"}


def _training_note(char) -> str:
    """R227 訓練師選單的額度顯示(與擋下 / 計次共用 world.trainings_left → 預覽 = 實扣)。"""
    left = world.trainings_left(char)
    return f"本級訓練額度 剩 {left}/{formulas.TRAININGS_PER_LEVEL}" + ("(用完了,升級後恢復)" if left <= 0 else "")


def action_trainer(state: GameState, gamedata: GameData) -> None:
    char = state.player
    loc_id = char.location_id
    while True:                                       # 可連續訓練,返回才離開
        specs = world.trainer_specs(gamedata, loc_id)   # 此城訓練師有得教的系(已依公會/lore 專精)
        if not specs:                                   # 防禦:有 trainer 服務必能推導,理論上不為空
            ui.message("此地的訓練師沒什麼能指點你的。", style="grey70")
            return
        if len(specs) == 1:
            spec = specs[0]                             # 單系城直接列技能,免空選單
        else:
            spec = ui.menu(f"向訓練師學哪一類? · {_training_note(char)}",
                           [(sp, _TRAINER_SPEC_LABEL[sp]) for sp in specs], allow_back=True)
            if spec is None:
                return
        opts = []
        for sid in world.trainer_skills(gamedata, loc_id, spec):
            # 訓練的是「基礎」等級:費用 / 上限 / 經驗一律只認 base_skill(成長 / 夾限只用 base 的紅線;裝備 / 藥水 / 疾病等疊加層不算,
            # 否則正層會讓訓練師提早說「已傾囊相授」、負層會讓基礎衝過上限)。本函式內不得出現 `.skill(`(tests/test_trainer_base_only.py 守)。
            lvl = char.base_skill(sid)
            cost = world.service_price(char, gamedata, world.train_cost(lvl))
            cap = world.trainer_cap(gamedata, loc_id, sid)
            label = f"{gamedata.skill_name(sid)} (Lv {lvl}) — {cost} 金 +1"
            tags = []
            if cap > formulas.TRAINER_CAP:              # 招牌城宗師之技(可破一般上限)
                tags.append({"text": "宗師", "tone": "gold"})
            nxt = mastery.next_threshold(char, gamedata, sid)   # 顯示距下一個技能里程碑還幾級
            if nxt:
                tags.append({"text": f"距 {nxt['name']} 還 {nxt['remaining']} 級", "tone": "mag"})
            opts.append((sid, label, tags) if tags else (sid, label))
        _rn = world.rebate_note(char, gamedata)
        sid = ui.menu("訓練哪項技能?" + (f"({_rn})" if _rn else "") + f" · {_training_note(char)}", opts, allow_back=True)
        if sid is None:
            if len(specs) == 1:
                return                                  # 單系:技能選單即頂層,返回=離開
            continue
        cap = world.trainer_cap(gamedata, loc_id, sid)
        if char.base_skill(sid) >= cap:
            if cap < formulas.SKILL_CAP:
                ui.message("此城訓練師已傾囊相授;更高深處,須另尋宗師或親身歷練。", style="grey70")
            else:
                ui.message("此技能已臻化境,無需再學。", style="grey70")
            continue
        if world.trainings_left(char) <= 0:             # R227:每個角色等級最多 formulas.TRAININGS_PER_LEVEL 次(限制金幣換實力)
            ui.message("這一級你的學習已到極限 —— 先消化所學(升級)再來。", style="grey70")
            continue
        cost = world.service_price(char, gamedata, world.train_cost(char.base_skill(sid)))
        if char.gold < cost:
            ui.message("金幣不足。", style="red")
            continue
        char.gold -= cost
        world.record_training(char)
        events = progression.use_skill(char, gamedata, sid, formulas.skill_threshold(char.base_skill(sid)), raw=True)   # R227 審查 F1:剛好 +1 級,不吃倍率;灌的量必須是「基礎等級」的門檻(use_skill 升級也看 base),有效等級不同會多灌 / 少灌
        ui.message(f"訓練師指點了你的{gamedata.skill_name(sid)}。", style="green")
        ui.show_events(events, gamedata)
        # R114C:連續 +1 免每級重選類別/技能(達 cap 或錢不足即止;確認式)
        while char.base_skill(sid) < cap:
            if world.trainings_left(char) <= 0:
                ui.message("本級訓練額度用完了 —— 升級後再來。", style="grey70")
                break
            nc = world.service_price(char, gamedata, world.train_cost(char.base_skill(sid)))
            if char.gold < nc or not ui.confirm(f"↻ 再訓練 {gamedata.skill_name(sid)}(+1,{nc} 金;本級額度剩 {world.trainings_left(char)} 次)?"):
                break
            char.gold -= nc
            world.record_training(char)
            ui.show_events(progression.use_skill(char, gamedata, sid, formulas.skill_threshold(char.base_skill(sid)), raw=True), gamedata)   # 同上:剛好 +1


# ======================================================================
# 領主區(宮廷):謁見領主(Phase 1)
#   後續分層(藍圖見 handoff §6):Phase 2 領主委託 + 武士冊封;
#   Phase 3 政治/選邊;Phase 4 攻城戰(複用 combat 群戰)。
# ======================================================================
_COURT_NOTICE = 15   # 名聲 / 惡名各自「夠讓領主留意」的門檻(純風味文字,兩軸各看各的)


def _court_reception(char) -> str:
    """依名聲、惡名**各自**決定領主的接待語氣(Oblivion 風;2026-12-09 兩軸各管各的:不再互比誰大,
    兩邊都夠就是敬重與提防並存)。"""
    fame, infamy = char.fame, char.infamy
    known, feared = fame >= _COURT_NOTICE, infamy >= _COURT_NOTICE
    if known and feared:
        return "領主起身相迎,對你赫赫威名禮遇有加,守衛卻按劍不放 —— 朝堂上的敬重與提防,同時落在你身上。"
    if feared:
        return "守衛按劍戒備,領主冷眼端詳你這聲名狼藉之徒,語氣中盡是提防。"
    if known:
        return "領主起身相迎,對你赫赫威名禮遇有加,左右無不側目。"
    if fame == 0 and infamy == 0:
        return "領主只略一頷首 —— 在這朝堂上,你不過是個無名過客。"
    return "領主端坐王座,以例行的禮節接見你。"


def _governing_ruler(state: GameState, gamedata: GameData, loc_id: str, base_ruler: dict):
    """佔領城的朝堂顯示(A3 自任領主/冊封總管):你即事實領主,或由冊封的總管代你坐鎮 ——
    取代被推翻的舊領主顯示(修補「領主沒變」)。回傳 (ruler_dict, reception)。"""
    char = state.player
    city = gamedata.location(loc_id)["name"]
    banner = politics.current_banner_label(char, gamedata, loc_id) or base_ruler.get("bloc_label")
    garrison = politics.garrison_of(char, gamedata, loc_id)
    sid = politics.steward_of(char, loc_id)
    if sid and sid in char.companions:                 # 冊封的總管代你坐鎮
        comp = gamedata.companions.get(sid, {})
        ruler = {"title": "總管", "name": comp.get("name", sid),
                 "race": comp.get("race", base_ruler["race"]),
                 "blurb": f"奉你之命坐鎮「{city}」,代你安民理政、彈壓不臣。",
                 "garrison": garrison, "bloc_label": banner}
        reception = "總管起身行禮:「主上,城中諸事安好,謹候吩咐。」"
    else:                                              # 你親自坐鎮(征服者即領主)
        ruler = {"title": "征服者", "name": char.name, "race": char.race,
                 "blurb": f"你以刀鋒奪下「{city}」,自此這城奉你的旗號、聽你號令。",
                 "garrison": garrison, "bloc_label": banner}
        reception = "你端坐於昔日領主的主位,廳中文武皆肅立候命。"
    return ruler, reception


def action_court(state: GameState, gamedata: GameData) -> str | None:
    """領主區:謁見 + 領主委託 + 受封武士 + 選邊/攻城(Phase 2+3+4)。回傳 'dead'(攻城陣亡)或 None。"""
    char = state.player
    loc_id = char.location_id
    ruler = gamedata.ruler_at(loc_id)
    if not ruler:
        ui.message("此地沒有領主可謁見。", style="grey70")
        return None
    while True:                                       # 可連續處理朝堂事務,返回才離開(攻城仍為終局)
        rel = politics.relationship(char, gamedata, loc_id)
        pol = {"stance": politics.stance_label(politics.faction_of(char, gamedata, loc_id)),
               "relation": politics.REL_LABEL.get(rel, rel),
               "garrison": politics.garrison_of(char, gamedata, loc_id)}
        held = loc_id in politics.held_tax_cities(char, gamedata)   # 你親手攻下的城 → 你即領主 + 領地經營
        territory = (politics.territory_overview(char, gamedata, loc_id, state.time.absolute_hours())
                     if held else None)
        if held:                                       # A3:朝堂顯示你/總管為領主(取代被推翻的舊領主)
            disp_ruler, reception = _governing_ruler(state, gamedata, loc_id, ruler)
        else:
            disp_ruler, reception = ruler, _court_reception(char)
        ui.court_panel(disp_ruler, gamedata, reception,
                       standing=court.standing(char, loc_id), thane=court.is_thane(char, loc_id),
                       politics=pol, territory=territory)
        opts = []
        offered = court.offered_ruler_quest(char, gamedata, loc_id)
        if rel != "enemy" and not held and offered:   # 敵城/自家領地不接領主委託
            opts.append(("quest", f"領取委託:{gamedata.quests[offered]['name']}"))
        if rel != "enemy" and court.can_become_thane(char, gamedata, loc_id):
            opts.append(("thane", "✦ 受封武士"))
        if held:                                       # A3 佔領治理:冊封/召回總管(緩叛亂、令城自給)
            sid = politics.steward_of(char, loc_id)
            if sid and sid in char.companions:
                opts.append(("recall_steward", f"召回總管({gamedata.companions.get(sid, {}).get('name', sid)})"))
            elif any(c not in set(char.stewards.values()) for c in char.companions):
                opts.append(("appoint_steward", "✦ 冊封總管 —— 派一名親衛坐鎮安民(緩叛亂、令城自給)"))
        if politics.can_reinforce(char, gamedata, loc_id):
            opts.append(("reinforce", f"加強駐軍({politics.REINFORCE_COST_PER} 金/兵 → 鎮民心、防叛亂)"))
        if not char.allegiance:
            opts.append(("pledge", "宣誓效忠 —— 選擇你的大義"))
        if politics.can_siege(char, gamedata, loc_id):
            opts.append(("siege", f"⚔ 發動攻城(守軍 {politics.garrison_of(char, gamedata, loc_id)})"))
        if not opts:
            return None                             # 純謁見:領主暫無吩咐
        prompt = "你坐鎮朝堂,有何決斷?" if held else "領主有何吩咐?"
        choice = ui.menu(prompt, opts, allow_back=True)
        if choice is None:
            return None
        if choice == "quest":
            _accept_and_brief(state, gamedata, offered)
        elif choice == "thane":
            _become_thane(state, gamedata, loc_id, ruler)
        elif choice == "appoint_steward":
            _appoint_steward(state, gamedata, loc_id)
        elif choice == "recall_steward":
            sid = politics.steward_of(char, loc_id)
            politics.recall_steward(char, loc_id)
            ui.message(f"你召回了總管{gamedata.companions.get(sid, {}).get('name', '')} —— "
                       f"該城重歸你親自坐鎮(叛亂流失回升)。", style="yellow")
        elif choice == "reinforce":
            _reinforce_garrison(state, gamedata, loc_id)
        elif choice == "pledge":
            _pledge_allegiance(state, gamedata)
        elif choice == "siege":
            return action_siege(state, gamedata, loc_id)


def _appoint_steward(state: GameState, gamedata: GameData, loc_id: str) -> None:
    """冊封一名親衛為該佔領城的總管(每名親衛只能坐鎮一城 → 須把親衛分派到各領地)。"""
    char = state.player
    busy = set(char.stewards.values())                 # 已派任他城的親衛不重複任用
    opts = [(cid, gamedata.companions.get(cid, {}).get("name", cid))
            for cid in char.companions if cid not in busy]
    if not opts:
        ui.message("你麾下沒有可委任的親衛(其餘皆已派任他城)。", style="grey70")
        return
    cid = ui.menu("冊封誰為總管坐鎮此城?", opts, allow_back=True)
    if cid is None:
        return
    politics.appoint_steward(char, loc_id, cid)
    name = gamedata.companions.get(cid, {}).get("name", cid)
    ui.message(f"你冊封 {name} 為「{gamedata.location(loc_id)['name']}」總管 —— "
               f"由其坐鎮安民,叛亂流失大減,城可自給。", style="green")


def _reinforce_garrison(state: GameState, gamedata: GameData, loc_id: str) -> None:
    """出資加強佔領城的駐軍(鎮壓民心浮動、抵銷叛亂流失)。"""
    char = state.player
    cur = politics.garrison_of(char, gamedata, loc_id)
    cap = politics.base_garrison(gamedata, loc_id)
    affordable = char.gold // politics.REINFORCE_COST_PER
    hi = min(cap - cur, affordable)
    ui.message(f"現存駐軍 {cur}/{cap};你有 {char.gold} 金(每兵 {politics.REINFORCE_COST_PER} 金,"
               f"最多可補 {hi} 兵)。", style="gold1")
    n = ui.ask_int("加強多少駐軍?", default=min(hi, politics.UNREST_DECAY), lo=0, hi=hi)
    got = politics.reinforce_garrison(char, gamedata, loc_id, n)
    if got:
        state.time.advance(2)
        ui.message(f"你出資招募 {got} 名守兵入駐,城防為之一振(駐軍 "
                   f"{politics.garrison_of(char, gamedata, loc_id)})。", style="green")
    else:
        ui.message("金幣不足,或駐軍已滿。", style="yellow")


def _pledge_allegiance(state: GameState, gamedata: GameData) -> None:
    char = state.player
    ui.message("大空位之世,紅寶石王座空懸 —— 你決意擁護哪一方大義?", style="white")
    _CAUSE_DESC = {
        "imperial": "復辟賽普汀帝國,重整長老會與軍團的秩序。",
        "independent": "支持各省自治,讓地方掙脫帝國的羈縻。",
        "own": "不奉帝國、不附獨立 —— 以己之名舉旗,問鼎這片無主之地。",
    }
    opts = [(c, f"{politics.cause_name(c)} —— {_CAUSE_DESC.get(c, '')}")
            for c in politics.pledgeable_causes(char)]
    cause = ui.menu("宣誓效忠", opts, allow_back=True)
    if cause is None:
        return
    politics.pledge(char, cause)
    if cause == "own":
        ui.message("你舉起自己的旗幟 —— 自此天下皆敵、寸土皆需親取,問鼎之路由你的刀鋒開闢。",
                   style="bold gold1")
    else:
        ui.message(f"你宣誓擁護「{politics.cause_name(cause)}」。從此同道之城以你為友,"
                   f"對立之城則成你刀鋒所向。", style="bold gold1")


def action_siege(state: GameState, gamedata: GameData, loc_id: str) -> str | None:
    """圍攻敵城:混合制 —— 先施圍城方略(全套技能各有用)削弱守軍,再發動輕量化強攻。
    回傳 'dead'(強攻陣亡)或 None。"""
    char = state.player
    city = gamedata.location(loc_id)["name"]
    while True:
        remaining = politics.garrison_of(char, gamedata, loc_id)
        opts = []
        for op in politics.available_ops(char, gamedata, loc_id):
            est = politics.op_deplete_amount(char, op)
            cost = "、".join(f"{v}{ {'gold':'金','magicka':'魔','fatigue':'體'}[k] }"
                            for k, v in op["cost"].items()) or "免"
            tag = "" if politics.can_afford_op(char, op) else "(資源不足)"
            risk = "(有風險)" if op["risk"] else ""
            opts.append((op["id"], f"{op['name']}〔{gamedata.skill_name(op['skill'])}〕"
                                   f"耗 {op['hours']}時/{cost}{risk} → 削守軍約 {est}{tag}"))
        # 大軍壓境:以軍隊規模(非個人技能)削守軍 —— 招兵買馬的攻城路。每役一次。
        if char.soldiers > 0 and "army" not in politics.ops_done(char, loc_id):
            opts.append(("army", f"⚑ 大軍壓境〔軍隊 {char.soldiers}〕→ 削守軍約 {warband.army_soften(char)}"))
        opts.append(("assault", f"⚔ 發動強攻(現存守軍 {remaining})"))
        choice = ui.menu(f"圍攻「{city}」—— 守軍 {remaining}", opts, allow_back=True)
        if choice is None:
            return None
        if choice == "assault":
            return _siege_assault(state, gamedata, loc_id, city)
        if choice == "army":
            amount = warband.army_soften(char)
            politics.deplete_garrison(char, gamedata, loc_id, amount)
            char.siege_ops.setdefault(loc_id, []).append("army")
            state.time.advance(2)
            ui.message(f"你的大軍壓向城下,連日襲擾消磨 —— 守軍折損約 {amount}。", style="green")
            continue
        op = politics.SIEGE_OP_BY_ID[choice]
        if not politics.can_afford_op(char, op):
            ui.message("資源不足,難以施行此略。", style="red")
            continue
        r = politics.resolve_op(char, gamedata, loc_id, choice, state.rng)
        state.time.advance(op["hours"])
        if r["ok"]:
            ui.message(f"{op['desc']} 守軍折損約 {r['deplete']}。", style="green")
        else:
            ui.message("行動被守軍察覺,無功而返 —— 此略已不可再用。", style="yellow")


def _siege_assault(state: GameState, gamedata: GameData, loc_id: str, city: str) -> str | None:
    """波次總攻(β):守軍折算成數波,每波一場群戰、波間不恢復(消耗戰)、傷亡永久、可鳴金收兵。
    每破一波永久削 WAVE_GARRISON 守軍 → 中途退兵亦保留戰果。回傳 'dead'(陣亡)或 None。"""
    char = state.player
    remaining = politics.garrison_of(char, gamedata, loc_id)
    waves = politics.assault_waves(remaining)
    if not ui.confirm(f"向「{city}」發動總攻?守軍 {remaining} → 須連破 {waves} 波("
                      f"波間不得休整、傷亡永久,倒下即死)。決意一戰?"):
        return None
    ui.message(f"號角長鳴,你率眾撞開{city}的城門 ——", style="bold magenta")
    for wave in range(1, waves + 1):
        last = wave == waves
        enemies = [combat.spawn_creature(gamedata, politics.SIEGE_SOLDIER, state.rng)
                   for _ in range(politics.WAVE_GUARDS)]
        if last:                                       # 末波:守將親自壓陣
            enemies.append(combat.spawn_boss(gamedata, politics.SIEGE_SOLDIER, state.rng, name=f"{city}守將"))
        # 親衛 + 麾下士兵每波重新上陣(以當前名冊計;陣亡者已折損 → 兵力遞減=消耗戰)
        fielded = warband.fielded_soldiers(char)
        allies = char.companions + [warband.SOLDIER_TROOP] * fielded
        cur = politics.garrison_of(char, gamedata, loc_id)
        ui.message(f"⚔ 第 {wave}/{waves} 波 —— "
                   + ("守將親自壓陣,這是最後一搏!" if last else f"守軍湧上城頭(殘存 {cur})。"),
                   style="bold magenta" if last else "yellow")
        # 攻城的盟友永久折損:run_battle 回報陣亡者 → 名冊扣減(階段二「戰爭的代價」)
        fallen: list = []
        res = run_battle(state, gamedata, enemies, companions=allies, casualties=fallen)
        if res == "dead":
            return "dead"
        loss = warband.apply_casualties(char, gamedata, fallen)
        if loss["officers"] or loss["soldiers"]:
            parts = list(loss["officers"]) + ([f"{loss['soldiers']} 名士兵"] if loss["soldiers"] else [])
            ui.message(f"此波折損:{'、'.join(parts)} —— 戰死城下者,長眠不歸。", style="red")
        politics.deplete_garrison(char, gamedata, loc_id, politics.WAVE_GARRISON)   # 破一波 → 守軍永久折損
        if res == "fled":
            ui.message("你且戰且退 —— 城未下,但已破的城防仍在,改日可再攻。", style="yellow")
            return None
        if not last and not ui.confirm(
                f"第 {wave} 波已破(尚餘 {waves - wave} 波)。傷勢、體力、法力皆不予恢復 —— 繼續總攻?"):
            ui.message("你暫且鳴金收兵 —— 已破的城防仍在,養精蓄銳後可再戰。", style="yellow")
            return None
    politics.conquer(char, gamedata, loc_id, now=state.time.absolute_hours())
    char.fame += politics.SIEGE_FAME
    ui.message(f"城門洞開,守將伏誅 —— 「{city}」易幟,自此歸於{politics.cause_name(char.allegiance)}!",
               style="bold gold1")
    ui.message(f"你的威名響徹四方(聲望 +{politics.SIEGE_FAME})。", style="cyan")


def action_warband(state: GameState, gamedata: GameData) -> None:
    """整軍經武:建立/移動營地、招募士兵、檢視軍勢(招兵買馬階段一)。"""
    char = state.player
    while True:
        loc_id = char.location_id
        camp_name = gamedata.location(char.camp)["name"] if char.camp else "未建立"
        _stationed = set(char.stewards.values())   # 坐鎮總管已離隊治理,不計入軍勢親衛
        officers = "、".join(gamedata.companions[c]["name"]
                            for c in char.companions if c not in _stationed) or "無"
        ui.message(f"【軍勢】親衛:{officers} | 士兵:{char.soldiers}/{warband.MAX_SOLDIERS} | "
                   f"營地:{camp_name}", style="gold1")
        opts = []
        # R111:重踞中的地城須先掃蕩才可紮營(now 閘;防「接清剿委託→紮營免戰完成」)
        if warband.can_make_camp(char, gamedata, loc_id, now=state.time.absolute_hours()):
            opts.append(("camp", "移營至此" if char.camp else "在此建立營地(野外/已肅清地城)"))
        if warband.has_camp(char):
            opts.append(("recruit", f"招募士兵({warband.SOLDIER_COST} 金/名)"))
            if warband.recruitable_officers(char, gamedata):
                opts.append(("officer", "招募親衛將領(領袖專屬)"))
        if not opts:
            if not warband.is_warlord(char, gamedata):
                ui.message("唯有領主(武士 / 征服城)或公會掌門方能招兵買馬。", style="grey70")
            else:
                ui.message("此地無法紮營 —— 需在野外或已肅清的地城建立營地。", style="grey70")
            return
        choice = ui.menu("整軍經武 ⚑", opts, allow_back=True)
        if choice is None:
            return
        if choice == "camp":
            warband.make_camp(char, loc_id)
            ui.message(f"你在{gamedata.location(loc_id)['name']}立起營地,旌旗招展。", style="green")
        elif choice == "recruit":
            n = ui.ask_int("招募幾名士兵?", default=1, lo=0, hi=warband.MAX_SOLDIERS)
            got = warband.recruit_soldiers(char, n)
            if got:
                ui.message(f"{got} 名士兵入伍,你的軍隊更壯大了(共 {char.soldiers} 名)。", style="green")
            else:
                ui.message("金幣不足,或軍隊已達上限。", style="yellow")
        elif choice == "officer":
            if len(char.companions) >= MAX_PARTY:
                ui.message(f"親衛已滿(最多 {MAX_PARTY} 名),先解散一名吧。", style="yellow")
                continue
            pool = warband.recruitable_officers(char, gamedata)
            oopts = [(cid, f"{gamedata.companions[cid]['name']} — "
                      f"{warband.officer_cost(gamedata, cid)} 金:{gamedata.companions[cid]['blurb']}")
                     for cid in pool]
            cid = ui.menu(f"招募哪位將領?(你有 {char.gold} 金)", oopts, allow_back=True)
            if cid is None:
                continue
            cost = warband.officer_cost(gamedata, cid)
            if char.gold < cost:
                ui.message("金幣不足。", style="red")
                continue
            char.gold -= cost
            char.companions.append(cid)
            ui.message(f"{gamedata.companions[cid]['name']}受你延攬,從此為你執掌一軍。", style="bold green")
    return None


def action_territory(state: GameState, gamedata: GameData) -> None:
    """領地總覽(城戰階段四):一覽所有親手攻下的城,並可就地遠程加強任一城駐軍。"""
    char = state.player
    while True:
        cities = politics.held_tax_cities(char, gamedata)   # 🔴 紅線:只認攻下的城,絕不可 held_cities
        if not cities:
            ui.message("你目前沒有親手攻下的領地。", style="grey70")
            return
        now = state.time.absolute_hours()
        rows = [politics.territory_overview(char, gamedata, loc, now) for loc in cities]
        ui.territory_panel(rows, gamedata, char.gold)
        opts = [(loc, f"加強駐軍:{gamedata.location(loc)['name']}")
                for loc in cities if politics.can_reinforce(char, gamedata, loc)]
        if not opts:
            ui.message("各城駐軍皆已滿,或金幣不足以增兵。", style="grey70")
            return
        choice = ui.menu("領地總覽 🏰 —— 加強哪座城的駐軍?", opts, allow_back=True)
        if choice is None:
            return
        _reinforce_garrison(state, gamedata, choice)        # 複用逐城回防(含時間推進/訊息)


def _become_thane(state: GameState, gamedata: GameData, loc_id: str, ruler: dict) -> None:
    char = state.player
    granted = court.make_thane(char, gamedata, loc_id)   # 記入 thaneships + 授信物
    city = gamedata.location(loc_id)["name"]
    ui.message(f"{ruler['title']}起身,當眾冊封你為「{city}武士」—— 領地的榮譽與守護從此繫於你身。",
               style="bold gold1")
    if granted["gift"]:
        ui.message(f"領主賜下信物:{gamedata.item_name(granted['gift'])}。", style="green")
    hc = granted["housecarl"]
    if hc and hc in gamedata.companions and hc not in char.companions:
        if len(char.companions) < MAX_PARTY:
            char.companions.append(hc)
            ui.message(f"侍從 {gamedata.companions[hc]['name']} 從此追隨左右。", style="green")
        else:                                          # 隊伍已滿 → 侍從於領地待命,可日後召集(不丟棄)
            if hc not in char.pending_companions:
                char.pending_companions.append(hc)
            ui.message(f"領主賜下侍從 {gamedata.companions[hc]['name']},但你隊伍已滿 —— "
                       f"他在領地待命,隊伍有空位時可於「隊伍」選單召集他歸隊。", style="green")
    ui.message(f"自此{gamedata.location(loc_id)['province']}的衛兵,對你的小過睜隻眼閉隻眼。",
               style="grey70")


# ======================================================================
# 魔法與製作:施法 / 法師公會 / 煉金 / 附魔 / 修理
# ======================================================================
def action_cast_self(state: GameState, gamedata: GameData, battle: dict | None = None) -> None:
    """戰鬥外施法:治療、回體力等自我增益(練功也行)。

    battle 非 None(地城戰鬥情境):放寬為「所有 self-target、非 reanimate」法術 —— 含召喚與
    各式自我增益(預施/預召喚);召喚物加入 battle["allies"]。battle 為 None(城鎮):僅 heal/restore。"""
    char = state.player
    if char.beast_form:   # R144 現實邏輯:巨狼之爪無法結印施法
        ui.message("巨狼的利爪結不出法印 —— 先變回人形。", style="yellow")
        return
    if battle is not None:   # 地城戰鬥情境:可預施增益 + 預召喚(reanimate 需屍體 → 地城無,排除;scry 走「靈識揭露」動作)
        usable = [s for s in char.spells
                  if gamedata.spells[s]["target"] == "self"
                  and gamedata.spells[s]["effect"]["kind"] not in ("reanimate", "scry")]
    else:
        usable = [s for s in char.spells
                  if gamedata.spells[s]["target"] == "self"
                  and gamedata.spells[s]["effect"]["kind"] in
                  ("heal", "restore_fatigue", "charm", "invisibility", "feather", "detect_life",
                   "telekinesis")]   # R104 實用/幻術 + R121 念力 戰鬥外可施(靈視/靈識走地城揭露動作)
    if not usable:
        ui.message("你沒有可施放的法術。", style="grey70")
        return
    opts = [(s, f"{gamedata.spells[s]['name']}（{magic.effective_cost(char, gamedata, s)} 法力{_spell_token_suffix(char, gamedata, s)}{_summon_slot_suffix(char, gamedata, s, battle['allies'] if battle else [])}{_bound_grip_suffix(char, gamedata, s)})"
             f" · {_spell_effect_text(char, gamedata, s, battle['allies'] if battle else [])}{_regen_mend_suffix(char, gamedata, s)}") for s in usable]
    sid = ui.menu(f"施放哪道法術?(法力 {int(char.magicka)}/{char.max_magicka})", opts, allow_back=True)
    if sid is None:
        return
    if not magic.can_cast(char, gamedata, sid):
        ui.message("法力不足。", style="red")
        return
    res = magic.cast(char, gamedata, sid, state.rng, battle=battle, state=state)
    ui.message(res["message"], style="cyan")
    ui.show_events(res["skill_events"], gamedata)


def action_use_power(state: GameState, gamedata: GameData) -> None:
    """平時施展出生星座能力(治療/淨化/塔之鑰)。"""
    pid = powers.power_id(state.player, gamedata)
    pdef = powers.power_def(pid)
    if not ui.confirm(f"施展「{pdef['name']}」?({pdef['desc']}每日一次)"):
        return
    res = powers.use(state.player, state, gamedata)
    for m in res["messages"]:
        ui.message(m, style="bold magenta")


def action_spell_vendor(state: GameState, gamedata: GameData) -> None:
    char = state.player
    loc = world.current_location(char, gamedata)
    while True:                                       # 可連續學多道法術,返回才離開
        for_sale = [s for s in loc.get("spell_stock", []) if s not in char.spells]
        if not for_sale:
            ui.message("公會裡沒有你還沒學會的法術了。", style="grey70")
            return
        disc = factions.spell_discount(char, gamedata)   # 法師公會階級折扣

        def _sp(s):
            return world.service_price(char, gamedata, world.spell_price(gamedata, s), disc)
        label = f"學習法術(你有 {char.gold} 金"
        label += f",會員 -{ui.pct(disc)}%)" if disc else ")"
        _rn = world.rebate_note(char, gamedata)
        if _rn:
            label = label[:-1] + f",{_rn})"
        opts = [(s, f"{gamedata.spells[s]['name']}（{ui.school_name(gamedata.spells[s]['school'])}) — {_sp(s)} 金"
                 f" · {ui.spell_effect_summary(gamedata, s)}") for s in for_sale]
        sid = ui.menu(label, opts, allow_back=True)
        if sid is None:
            return
        price = _sp(sid)
        if char.gold < price:
            ui.message("金幣不足。", style="red")
            continue
        char.gold -= price
        char.spells.append(sid)
        ui.message(f"你習得了{gamedata.spells[sid]['name']}!", style="bold green")


def action_alchemy(state: GameState, gamedata: GameData) -> None:
    if state.player.beast_form:   # R144 現實邏輯:獸形無法使用精細服務
        ui.message("巨狼的利爪擺弄不了蒸餾器與藥瓶。", style="yellow")
        return
    char = state.player
    while True:                                       # 可連續煉製/嚐試,返回才離開
        ings = [s["id"] for s in char.inventory if gamedata.item(s["id"]).get("kind") == "ingredient"]
        if not ings:
            ui.message("你沒有任何煉金材料。", style="grey70")
            return

        # R32:憑煉金學識被動辨識(開選單即觸發,idempotent)→ 報新揭露
        newly = [(iid, k) for iid in ings for k in alchemy.passive_reveal(char, gamedata, iid)]
        if newly:
            ui.message("憑著煉金學識,你一眼看出了:" +
                       "、".join(f"{gamedata.item_name(i)}的{_effect_cn(k)}" for i, k in newly),
                       style="cyan")

        def _effect_label(iid):
            parts = []
            for e in alchemy.ingredient_effects(gamedata, iid):
                if alchemy.is_known(char, iid, e["kind"]):
                    parts.append(f"{_effect_cn(e['kind'])}{e['magnitude']}")
                else:
                    parts.append("???")           # R32:未揭露的效果隱藏
            return "、".join(parts)

        def _ing_opts(exclude=None):
            return [(iid, f"{gamedata.item_name(iid)} ×{inventory.count_item(char, iid)}（{_effect_label(iid)})")
                    for iid in ings if iid != exclude]

        has_taste = any(alchemy.undiscovered_kinds(char, gamedata, iid) for iid in ings)
        if len(ings) < 2 and not has_taste:
            ui.message("材料不足調配,也沒有可再試出的效果(調配需兩種不同材料)。", style="grey70")
            return

        mode = "brew"
        if has_taste:                                  # 有未知效果 → 提供「嚐一口」分支
            mode = ui.menu("煉金台", [("brew", "調配藥水/毒藥"),
                                      ("taste", "嚐一口材料(試出效果)")], allow_back=True)
            if mode is None:
                return

        if mode == "taste":
            # 只列「仍有未知效果」的材料(全已知者不該被當嚐試目標 → 避免白白吃掉)
            taste_opts = [o for o in _ing_opts() if alchemy.undiscovered_kinds(char, gamedata, o[0])]
            tid = ui.menu("嚐哪種材料?", taste_opts, allow_back=True)
            if tid is None:
                continue
            r = alchemy.taste(char, gamedata, tid)
            if r["ok"]:                                   # 確有揭露才付體力/時間(no-op 不消耗、不收成本)
                char.fatigue = max(0, char.fatigue - alchemy.TASTE_FATIGUE)
                state.time.advance(1)
            ui.message(r["message"], style="green" if r["revealed"] else "grey70")
            if r["revealed"]:
                ui.message(f"你記住了:{gamedata.item_name(tid)} → {_effect_cn(r['revealed'])}。",
                           style="bold cyan")
            continue

        if len(ings) < 2:
            ui.message("調配至少需要兩種不同材料。", style="grey70")
            continue                                   # has_taste 必為真(否則上方已 return)→ 回模式選單
        a = ui.menu("選第一種材料", _ing_opts(), allow_back=True)
        if a is None:
            if has_taste:
                continue                               # 回模式選單
            return                                     # 無模式選單 → 直接離開
        b = ui.menu("選第二種材料", _ing_opts(exclude=a), allow_back=True)
        if b is None:
            continue

        def _brew_and_report(x, y):
            _hint_once("alchemy", "（煉金靠試出材料的「共有效果」:兩種材料同時帶某效果,調出的藥就帶該效果;"
                       "嚐一口或釀成功會揭露材料效果。詳見『人物 → 指南/圖鑑 📖 → 煉金、毒藥與效果揭露』。)")
            r = alchemy.brew(char, gamedata, x, y, state.rng)
            state.time.advance(r["hours"])
            ui.message(r["message"], style="green" if r["ok"] else "yellow")
            if r["tired"]:
                ui.message("體力不濟,煉製時心不在焉,成效減半。", style="yellow")
            learned = []                                   # R32:本次揭露的共有效果 → 報新學會
            for iid, kinds in r.get("learn", {}).items():
                for k in kinds:
                    if alchemy.reveal(char, gamedata, iid, k):
                        learned.append(f"{gamedata.item_name(iid)}→{_effect_cn(k)}")
            if learned:
                ui.message("這鍋讓你看清了材料的本性:" + "、".join(learned), style="bold cyan")
            ui.show_events(r["skill_events"], gamedata)
            return r

        _brew_and_report(a, b)
        # R114C 再煉一鍋:同配方連煉免每鍋重選兩材料(材料耗盡即止;確認式,零意外)
        while inventory.count_item(char, a) > 0 and inventory.count_item(char, b) > 0:
            if not ui.confirm(f"↻ 再煉一鍋?({gamedata.item_name(a)} + {gamedata.item_name(b)})"):
                break
            _brew_and_report(a, b)


def action_enchant(state: GameState, gamedata: GameData) -> None:
    char = state.player
    while True:                                       # 可連續附魔,任一選單返回即離開
        gems = enchanting.filled_soul_gems(char, gamedata)
        if not gems:
            ui.message("你沒有充能的靈魂石(用『擒魂術』擊殺敵人可獲得)。", style="grey70")
            return
        weapons = enchanting.enchantable_weapons(char, gamedata)
        armors = enchanting.enchantable_armor(char, gamedata)
        jewels = enchanting.enchantable_jewelry(char, gamedata)
        # 附魔會銷毀底材:玩家正穿 / 手持的「唯一一件」不在清單裡(與回爐 / 存倉同一條規矩),在這裡明說免得以為它消失了
        _hidden = enchanting.worn_only_enchantables(char, gamedata)
        _names = "、".join(gamedata.item_name(i) for i in _hidden[:3]) + (f" 等共 {len(_hidden)} 件" if len(_hidden) > 3 else "")   # 全身披掛時別洗版
        _hidden_note = (f"(穿戴 / 手持中的唯一一件不能當附魔底材:{_names}"
                        f" —— 附魔會銷毀底材,請先卸下;手持武器請改持別把)") if _hidden else ""

        kinds = []
        if weapons:
            kinds.append(("weapon", "武器(元素 / DoT / 吸取 / 命中觸發)"))
        if armors:
            kinds.append(("armor", "護甲(強化資源 / 技能 / 抗性)"))
        if jewels:
            kinds.append(("jewelry", "飾品(強化技能/屬性/抗性/資源)"))
        if not kinds:
            ui.message("沒有可附魔的武器、護甲或飾品。" + _hidden_note, style="grey70")
            return
        if _hidden_note:
            ui.message(_hidden_note, style="grey70")
        kind = kinds[0][0] if len(kinds) == 1 else ui.menu("附魔什麼?", kinds, allow_back=True)
        if kind is None:
            return

        gem = ui.menu("使用哪顆靈魂石?",
                      [(g, f"{gamedata.item_name(g)}(靈魂 {gamedata.item(g)['soul']})") for g in gems],
                      allow_back=True)
        if gem is None:
            return

        if kind == "weapon":
            wid = ui.menu("為哪把武器附魔?",
                          [(w, gamedata.item_name(w)) for w in weapons], allow_back=True)
            if wid is None:
                return
            fam = ui.menu(f"附魔效果?({enchanting.cost_text(char, gamedata, gem, wid)})", [
                ("element", "元素傷害(即時)"),
                ("dot", "元素持續(DoT + 異常)"),
                ("absorb", "命中吸取(生命 / 法力 / 體力)"),
                ("trigger", "命中觸發(吸血 / 再生 / 麻痺 · 擒魂 · 充能)"),
            ], allow_back=True)
            if fam is None:
                return
            if fam == "element":
                # R202:每個選項標出「結果標籤」(= 附魔品名稱括號內的字;強度取自與實擲同一個 quote_*)
                elem = ui.menu("附上哪種元素?",
                               [(e, enchanting.preview_label(char, gamedata, "weapon_element", e, "", gem))
                                for e in ("fire", "frost", "shock")],
                               allow_back=True)
                if elem is None:
                    return
                res = enchanting.enchant_weapon(char, gamedata, wid, elem, gem)
            else:
                kinds_of = {"dot": enchanting.WEAPON_DOT_KINDS, "absorb": enchanting.WEAPON_ABSORB_KINDS,
                            "trigger": enchanting.WEAPON_TRIGGER_KINDS}[fam]
                st = ui.menu("選擇效果?",
                             [(k, f"{n} → {enchanting.preview_label(char, gamedata, 'weapon_status', k, '', gem)}")
                              for k, n in kinds_of], allow_back=True)
                if st is None:
                    return
                res = enchanting.enchant_weapon_status(char, gamedata, wid, st, gem)
        elif kind == "armor":
            aid = ui.menu("為哪件護甲附魔?",
                          [(a, gamedata.item_name(a)) for a in armors], allow_back=True)
            if aid is None:
                return
            akind = ui.menu(f"附魔型別?({enchanting.cost_text(char, gamedata, gem, aid)})",
                            [(k, n if k != "thorns" else
                              f"{n} → {enchanting.preview_label(char, gamedata, 'armor', 'thorns', '', gem)}")
                             for k, n in enchanting.ARMOR_KINDS], allow_back=True)
            if akind is None:
                return
            if akind == "thorns":   # 荊棘無 param(純反傷%,靈魂石階決定)
                aparam = ""
            else:
                if akind == "skill":
                    aparam_opts = [(sid, gamedata.skill_name(sid)) for sid in gamedata.skills]
                elif akind == "resist":
                    aparam_opts = [("fire", "烈焰"), ("frost", "冰霜"), ("shock", "雷電"),
                                   ("poison", "毒素"), ("magic", "魔法")]
                else:  # res
                    aparam_opts = [("health", "生命"), ("magicka", "法力"), ("fatigue", "體力")]
                # R202:選項直接標「結果標籤」(如「強化刀劍 +9」「抗火焰 +12%」)
                aparam = ui.menu("強化哪一項?",
                                 [(v, enchanting.preview_label(char, gamedata, "armor", akind, v, gem))
                                  for v, _n in aparam_opts], allow_back=True)
                if aparam is None:
                    return
            res = enchanting.enchant_armor(char, gamedata, aid, akind, aparam, gem)
        else:   # jewelry
            jid = ui.menu("為哪件飾品附魔?",
                          [(j, gamedata.item_name(j)) for j in jewels], allow_back=True)
            if jid is None:
                return
            jkind = ui.menu(f"附魔型別?({enchanting.cost_text(char, gamedata, gem, jid)})",
                            enchanting.JEWELRY_KINDS, allow_back=True)
            if jkind is None:
                return
            if jkind == "skill":
                param_opts = [(sid, gamedata.skill_name(sid)) for sid in gamedata.skills]
            elif jkind == "attr":
                param_opts = [(a, formulas.ATTRIBUTE_NAMES[a]) for a in formulas.ATTRIBUTES]
            elif jkind == "resist":
                param_opts = [(e, n) for e, n in
                              [("fire", "烈焰"), ("frost", "冰霜"), ("shock", "雷電"),
                               ("poison", "毒素"), ("magic", "魔法")]]
            else:  # res
                param_opts = [("health", "生命"), ("magicka", "法力"), ("fatigue", "體力")]
            param = ui.menu("強化哪一項?",
                            [(v, enchanting.preview_label(char, gamedata, "jewelry", jkind, v, gem))
                             for v, _n in param_opts], allow_back=True)
            if param is None:
                return
            res = enchanting.enchant_jewelry(char, gamedata, jid, jkind, param, gem)

        state.time.advance(res["hours"])
        ui.message(res["message"], style="bold green" if res["ok"] else "red")
        if res["tired"]:
            ui.message("精神衰弱,難以將靈魂束入符文,神秘練習的經驗減半。", style="yellow")   # 只減半 xp,附魔強度不受影響(R202 審查 F4)
        ui.show_events(res["skill_events"], gamedata)


def action_craft(state: GameState, gamedata: GameData) -> None:
    """製革/加工:把獸皮等原料依配方做成裝備(需鐵匠/製革處)。
    兩層選單:第一層選材質系列,點進去後才列該系列要做的裝備。"""
    if state.player.beast_form:   # R144 現實邏輯:獸形無法使用精細服務
        ui.message("巨狼的利爪握不住鍛鎚。", style="yellow")
        return
    char = state.player
    loc = world.current_location(char, gamedata)
    station = "smith" if "armorer" in loc.get("services", []) else None
    groups = crafting.recipes_by_material(gamedata, station)
    if not groups:
        ui.message("這裡沒有可用的工坊。", style="grey70")
        return
    while True:                                       # 第一層:選材質系列
        mat_opts = []
        for mat, rids in groups:
            name = crafting.MATERIAL_SERIES_NAME.get(mat, mat)
            craftable = sum(1 for rid in rids
                            if crafting.meets_skill_req(char, gamedata, rid)
                            and crafting.can_craft(char, gamedata, rid))
            tag = f"(可做 {craftable}/{len(rids)})" if craftable else f"(共 {len(rids)} 件)"
            mat_opts.append((mat, f"{name} {tag}"))
        mat = ui.menu("鍛造哪個材質系列?", mat_opts, allow_back=True)
        if mat is None:
            return
        rids = next(r for m, r in groups if m == mat)
        _craft_series(state, gamedata, mat, rids)


def _craft_series(state: GameState, gamedata: GameData, mat: str, rids: list) -> None:
    """鍛造選單第二層:在選定材質系列下挑要做的裝備(可連續製作,返回才回上層)。"""
    char = state.player
    name = crafting.MATERIAL_SERIES_NAME.get(mat, mat)
    while True:
        opts = []
        for rid in rids:
            r = gamedata.recipes[rid]
            inp = "、".join(f"{gamedata.item_name(i)}×{n}" for i, n in r["inputs"].items())
            if not crafting.meets_skill_req(char, gamedata, rid):
                tag = f"(需鍛造 {r.get('skill_req', 0)} 級)"
            elif not crafting.can_craft(char, gamedata, rid):
                tag = "(材料不足)"
            else:
                tag = ""
            opts.append((rid, f"{r['name']}:{inp} → {gamedata.item_name(r['output'])}{tag}"))
        rid = ui.menu(f"鍛造{name}系列 — 做什麼?", opts, allow_back=True)
        if rid is None:
            return
        res = crafting.craft(char, gamedata, rid)
        state.time.advance(res["hours"])
        ui.message(res["message"], style="green" if res["ok"] else "red")
        if res["tired"]:
            ui.message("體力不濟,做工馬虎。", style="yellow")
        ui.show_events(res["skill_events"], gamedata)


def _temper_effect_text(char, gamedata: GameData, iid: str, cap: int) -> str:
    """R202 淬鍊選單每件的效果預覽:淬鍊後實際加成(傷害 / 護甲加成合計)現值 → 再一級。取自 `smithing.temper_preview`
    (與戰鬥讀取鉤同一條 `_scaled` 算式;每級增量因 int 截斷不是常數)。已達上限只列現值。"""
    pv = smithing.temper_preview(char, gamedata, iid)
    # 護甲是「全身穿戴件淬鍊加成的合計」(每件顯示同一個數);標「合計」免被讀成單件加成(R202 審查 F3)
    stat = "傷害" if pv["stat"] == "damage" else "護甲淬鍊合計"
    if smithing.current_temper(char, gamedata, iid) >= cap:
        return f"{stat} +{pv['now']}·已達上限"
    return f"{stat} +{pv['now']}→+{pv['after']}"


def action_temper(state: GameState, gamedata: GameData) -> None:
    """淬鍊強化:在鐵匠處消耗對應材質的錠,把手持武器/穿戴護甲永久淬鍊一級(練鍛造)。"""
    if state.player.beast_form:   # R144 現實邏輯:獸形無法使用精細服務
        ui.message("巨狼的利爪握不住鍛鎚。", style="yellow")
        return
    char = state.player
    loc = world.current_location(char, gamedata)
    if "armorer" not in loc.get("services", []):
        ui.message("這裡沒有鐵匠的鐵砧。", style="grey70")
        return
    while True:                                       # 可連續淬鍊,返回才離開
        cap = smithing.effective_temper_cap(char, gamedata)
        ids = []
        if char.weapon != "fists":
            ids.append(char.weapon)
        for slot in ("helmet", "cuirass", "gauntlets", "boots", "shield"):
            iid = char.equipped.get(slot)
            if iid:
                ids.append(iid)
        ids = [i for i in dict.fromkeys(ids) if smithing.is_temperable(gamedata, i)]
        if not ids:
            ui.message("沒有可淬鍊的裝備(手持武器或穿戴護甲須為可鍛材質:鐵/鋼/精靈/矮人/玻璃/黑檀/皮/布;飾品與法杖不可淬)。", style="grey70")
            return
        opts = []
        for iid in ids:
            lvl = smithing.current_temper(char, gamedata, iid)
            ingot = smithing.required_ingot(gamedata, iid)
            have = inventory.count_item(char, ingot)
            ok, _ = smithing.can_temper(char, gamedata, iid)
            opts.append((iid, f"{gamedata.item_name(iid)} +{lvl}/{cap}({_temper_effect_text(char, gamedata, iid, cap)})"
                              f"　需 {gamedata.item_name(ingot)}(有 {have}){'' if ok else ' ✗'}"))
        iid = ui.menu(f"淬鍊強化哪件?(鍛造 {char.skill('smithing')} 級 → 上限 +{cap})", opts, allow_back=True)
        if iid is None:
            return
        res = smithing.temper(char, gamedata, iid, state.rng)
        state.time.advance(res["hours"])
        ui.message(res["message"], style="green" if res["ok"] else "red")
        if res.get("tired"):
            ui.message("體力不濟,鍛打得馬虎。", style="yellow")
        ui.show_events(res["skill_events"], gamedata)


def action_meltdown(state: GameState, gamedata: GameData) -> None:
    """回爐熔解:把背包裡不需要的武器/護甲熔回部分材料(有損耗),同時練鍛造(需鐵匠鐵砧)。"""
    char = state.player
    loc = world.current_location(char, gamedata)
    if "armorer" not in loc.get("services", []):
        ui.message("這裡沒有鐵匠的鐵砧。", style="grey70")
        return
    while True:                                       # 可連續回爐,返回才離開
        opts = []
        for s in char.inventory:
            iid = s["id"]
            if not smithing.meltable(gamedata, iid):
                continue
            spare = s["qty"] - smithing.worn_count(char, iid)   # 只熔多餘份(穿戴/手持中的受保護)
            if spare <= 0:
                continue
            ingot, qty = smithing.meltdown_yield(gamedata, iid)
            held = f"可熔 {spare}/{s['qty']}" if spare < s["qty"] else f"可熔 {spare}"
            opts.append((iid, f"{gamedata.item_name(iid)}({held}) → 每件 {gamedata.item_name(ingot)} ×{qty}"))
        if not opts:
            ui.message("背包裡沒有可回爐的多餘武器/護甲(穿戴/手持中的份受保護,無多餘者請先卸下;"
                       "法杖·弓·飾品·附魔神器·龍鱗裝、及熔之無得的廉價單品不可回爐)。", style="grey70")
            return
        iid = ui.menu(f"回爐哪件?(熔解有損耗,煉回部分材料並練鍛造 {char.skill('smithing')} 級)",
                      opts, allow_back=True)
        if iid is None:
            return
        # R114C:高價品回爐加確認(熔解有損耗且不可逆;廉價品零摩擦)
        if gamedata.item(iid).get("value", 0) >= DESTROY_CONFIRM_VALUE \
                and not ui.confirm(f"確定回爐{gamedata.item_name(iid)}?熔解有損耗且不可逆。"):
            continue
        res = smithing.meltdown(char, gamedata, iid)
        state.time.advance(res["hours"])
        ui.message(res["message"], style="green" if res["ok"] else "red")
        if res.get("tired"):
            ui.message("體力不濟,熔煉得馬虎。", style="yellow")
        ui.show_events(res["skill_events"], gamedata)


_EFFECT_CN = {"heal": "回血", "restore_magicka": "回魔", "restore_fatigue": "回體",
              "damage_health": "毒傷", "paralyze": "麻痺",
              # 限時增益(R30):強化屬性/技能/抗元素(參數內嵌的 kind)
              "fattr_willpower": "強意志", "fattr_agility": "強敏捷",
              "fskill_alchemy": "精煉金", "resist_magic": "抗魔法",
              # 毒劑深化(R31):特殊有害效果
              "damage_strength": "弱攻", "slow": "遲緩", "fear": "恐懼",
              # 疾病可釀(R54):療疾類
              "cure_disease": "療疾"}


def _effect_cn(kind: str) -> str:
    """煉金效果 kind → 中文標籤。resist_<元素> 走參數化(抗<元素>;R127 含 physical=抗物理,
    順帶修 resist_fire/frost/… 原顯示 raw 的缺口);其餘查 _EFFECT_CN,未知回原 key。"""
    if kind in _EFFECT_CN:
        return _EFFECT_CN[kind]
    if kind.startswith("resist_"):
        return "抗" + _RESIST_CN_MAIN.get(kind[len("resist_"):], kind[len("resist_"):])
    return kind


def action_coat_weapon(state: GameState, gamedata: GameData) -> None:
    """把一瓶毒藥塗到手持武器上。"""
    char = state.player
    if char.weapon == "fists":
        ui.message("徒手無從塗毒,先裝備一把武器。", style="yellow")
        return
    poisons = [s["id"] for s in char.inventory if gamedata.item(s["id"]).get("kind") == "poison"]
    if not poisons:
        ui.message("你沒有可用的毒藥(用煉金把有害材料調成毒藥)。", style="grey70")
        return
    if char.weapon_poison:
        ui.message(f"目前武器已塗:{char.weapon_poison['name']}(剩 {char.weapon_poison['charges']} 次)。",
                   style="grey70")
    opts = [(p, f"{gamedata.item_name(p)} ×{inventory.count_item(char, p)}") for p in poisons]
    pid = ui.menu(f"塗哪瓶毒?(可附著 {inventory.poison_charges(char)} 次攻擊)", opts, allow_back=True)
    if pid is None:
        return
    if inventory.coat_weapon(char, gamedata, pid):
        ui.message(f"你把{gamedata.item_name(pid)}抹上了{gamedata.item(char.weapon)['name']}的刃口。",
                   style="green")


def _recharge_gem_label(char, gamedata: GameData, wid: str, gem: str) -> str:
    """R200 充能選單每顆靈魂石的標籤:顯示**實際**充入量(夾在容量內),近滿時標出溢出白耗
    (原本只顯示未夾上限的名義增量 → 近滿時高估、大魂石可能白耗)。與實際結算共用 enchanting.recharge_outcome。"""
    o = enchanting.recharge_outcome(char, gamedata, wid, gem)
    return (f"{gamedata.item_name(gem)}(靈魂 {gamedata.item(gem)['soul']} → +{o['applied']} 充能"
            + (f"·溢出 {o['wasted']} 白耗" if o["wasted"] else "") + ")")


def action_recharge_enchant(state: GameState, gamedata: GameData) -> None:
    """以靈魂石為「充能型」附魔武器(命中擒魂 / 麻痺)回充使用次數。"""
    char = state.player
    chargeable = enchanting.chargeable_weapons(char, gamedata)
    if not chargeable:
        ui.message("沒有可充能的附魔武器(命中擒魂 / 麻痺)。", style="grey70")
        return
    gems = enchanting.filled_soul_gems(char, gamedata)
    if not gems:
        ui.message("你沒有充能的靈魂石可灌注(用『擒魂術』擊殺取得)。", style="grey70")
        return

    def _cap(iid):
        return enchanting.charge_capacity(gamedata, iid)
    wid = ui.menu("為哪把附魔武器充能?",
                  [(iid, f"{gamedata.item_name(iid)}(充能 {char.enchant_charges.get(iid, _cap(iid))}/{_cap(iid)})")
                   for iid in chargeable], allow_back=True)
    if wid is None:
        return
    cap = _cap(wid)
    if char.enchant_charges.get(wid, cap) >= cap:
        ui.message("此武器充能已滿。", style="grey70")
        return
    gem = ui.menu("用哪顆靈魂石灌注?",
                  [(g, _recharge_gem_label(char, gamedata, wid, g)) for g in gems], allow_back=True)
    if gem is None:
        return
    out = enchanting.recharge_outcome(char, gamedata, wid, gem)     # R200:預覽與實際結算同一出處
    inventory.remove_item(char, gem, 1)
    char.enchant_charges[wid] = out["new"]
    ui.message(f"靈魂石碎裂,{gamedata.item_name(wid)} 重獲鋒芒(充能 {char.enchant_charges[wid]}/{cap})。"
               + (f"(溢出 {out['wasted']} 點白耗)" if out["wasted"] else ""),
               style="bold green")


# ======================================================================
# 公會、任務、犯罪、對話
# ======================================================================
def action_guild_hall(state: GameState, gamedata: GameData, faction_id: str) -> None:
    if state.player.beast_form:   # R144:獸形進不了公會大廳(人們尖叫逃散)
        ui.message("你這副模樣踏進大廳,只會換來一片尖叫與拔劍聲。", style="yellow")
        return
    char = state.player
    f = gamedata.factions[faction_id]
    while True:                                      # 留在公會可連續處理(入會→接任務),返回才離開
        ui.guild_panel(char, gamedata, faction_id)
        opts = []
        # 戰友團內圈的祕密:晉內圈戰友(非吸血鬼、未狼人化)會被獻上獸血儀式
        ritual_ok = (faction_id == "companions" and lycanthropy.can_offer_ritual(char))
        # 內圈戰友可召集尚未入隊的盾袍兄弟(免費,受隊伍上限)
        circle_recruit_ok = (faction_id == "companions"
                             and factions.rank_index(char, "companions") >= COMPANIONS_CIRCLE_RANK
                             and bool(_available_shield_siblings(char, gamedata))
                             and len(char.companions) < MAX_PARTY)
        # R-smuggle:盜賊公會高階(只在艾爾斯維爾分舵=月糖源)解鎖斯庫瑪走私生意(精煉 + 走私委託)
        smuggle_ok = (faction_id == "thieves_guild"
                      and world.current_location(char, gamedata).get("province") == SMUGGLE_PROVINCE
                      and factions.rank_index(char, "thieves_guild") >= SMUGGLE_RANK_1)
        # R89:戰士公會軍械庫淬鍊(公會供料·免材料)/ 法師公會奧術服務(回充 + 法力補給)
        forge_ok = (faction_id == "fighters_guild"
                    and factions.rank_index(char, "fighters_guild") >= FORGE_RANK)
        arcane_ok = (faction_id == "mages_guild"
                     and factions.rank_index(char, "mages_guild") >= ARCANE_RECHARGE_RANK)
        # R99:犯罪公會高階(此處唯盜賊;黑兄/神話黎明各走自有大廳)解鎖反間委託榜
        cint_ok = (factions.is_criminal_guild(faction_id)
                   and factions.rank_index(char, faction_id) >= CINT_RANK)
        # R100:犯罪公會(A)派你潛入其宿敵(B)—— 間諜事務入口(入局 / 潛入差事)
        spy_ok = undercover.hall_has_business(char, gamedata, faction_id)
        if not factions.is_member(char, faction_id):
            reason = factions.join_block_reason(char, gamedata, faction_id)
            if reason is not None:                   # 門檻/對立/通緝 → 說明原因
                ui.message(reason, style="yellow")
                return
            opts.append(("join", "申請入會"))
        else:
            avail = quests.available_quests(char, gamedata, "guild", faction_id)
            if avail:
                opts.append(("accept", "接取晉升任務"))
            else:
                # 區分「手上還有公會任務沒交」與「技能/通緝/已達頂點擋住晉升」
                has_active = any(gamedata.quests[q].get("faction") == faction_id for q in char.quests)
                if has_active:
                    ui.message("先完成你手上的公會任務,再回來談晉升。", style="grey70")
                else:
                    ui.message(factions.advance_block_reason(char, gamedata, faction_id)
                               or "公會目前沒有你能接的委託。", style="grey70")
                if not ritual_ok and not circle_recruit_ok and not smuggle_ok \
                        and not forge_ok and not arcane_ok and not cint_ok and not spy_ok:   # 無委託且無任何階級服務 → 離開
                    return
        if ritual_ok:
            opts.append(("beast_ritual", "🐺 獸血儀式（內圈戰友的祕密)"))
        if circle_recruit_ok:
            opts.append(("rally_sibling", "🛡 召集盾袍兄弟（免費 · 受隊伍上限)"))
        if smuggle_ok:
            opts.append(("smuggle", "🌙 斯庫瑪走私生意"))
        if forge_ok:
            opts.append(("forge", "⚒ 軍械庫淬鍊（公會供料 · 免材料)"))
        if arcane_ok:
            opts.append(("arcane_svc", "✨ 奧術服務（回充 / 法力補給)"))
        if cint_ok:
            opts.append(("counterintel", "🕵 反間委託榜（獵敵方諜員)"))
        if spy_ok:
            opts.append(("spy", "🎭 間諜事務（潛入宿敵)"))
        choice = ui.menu("公會事務", opts, allow_back=True)
        if choice is None:
            return
        if choice == "join":
            factions.join(char, faction_id)
            ui.message(f"你加入了{f['name']},現為「{factions.rank_name(char, gamedata, faction_id)}」。",
                       style="bold green")
        elif choice == "accept":
            avail = quests.available_quests(char, gamedata, "guild", faction_id)
            _accept_and_brief(state, gamedata, avail[0])
        elif choice == "beast_ritual":
            _beast_blood_ritual(state, gamedata)
        elif choice == "rally_sibling":
            _rally_shield_sibling(state, gamedata)
        elif choice == "smuggle":
            _skooma_smuggling(state, gamedata)
        elif choice == "forge":
            _guild_armory_temper(state, gamedata)
        elif choice == "arcane_svc":
            _arcane_services(state, gamedata)
        elif choice == "counterintel":
            _counterintel_board(state, gamedata)
        elif choice == "spy":
            _undercover_hall(state, gamedata, faction_id)


def _beast_blood_ritual(state: GameState, gamedata: GameData) -> None:
    """戰友團獸血儀式:飲下戰友的獸血,成為狼人(內圈祕密)。"""
    char = state.player
    ui.message("圈內的戰友引你至地底密室,一只盛著漆黑獸血的石碗在火光中泛著腥光:"
               "「飲下它,你便與我等同族 —— 月之裔,獸之兄弟。」", style="white")
    if not ui.confirm("飲下獸血,接受狼人之軀嗎?(可日後尋獵巫女巫解咒)"):
        return
    if lycanthropy.contract(char, state, gamedata):
        ui.rule("獸血之契")
        ui.message("熾熱的獸血灼過喉嚨、沉入骨髓 —— 你聽見了血脈深處野獸的低吼。"
                   "戰鬥中,你已能化身嗜血巨狼。", style="bold red")
    else:
        ui.message("某種力量排斥著這份契約 —— 你無法接受獸血。", style="yellow")


def _skooma_smuggling(state: GameState, gamedata: GameData) -> None:
    """R-smuggle:盜賊公會高階解鎖的斯庫瑪走私生意 —— 精煉月糖→斯庫瑪 + 跨省走私委託。
    只在艾爾斯維爾分舵(月糖源)、thieves rank≥SMUGGLE_RANK_1 可達(由 action_guild_hall 閘)。
    精煉刻意是嚴格 sink(見 alchemy 反套利不等式),利潤走固定報酬走私委託。"""
    char = state.player
    while True:
        ms = inventory.count_item(char, "moon_sugar")
        opts = [("refine", f"🌙 精煉斯庫瑪(月糖 ×{alchemy.SKOOMA_REFINE_COST} → 斯庫瑪 ×1;你有月糖 ×{ms})"),
                ("contracts", "📦 走私委託(運月糖出省 · 固定酬勞 · 惡名加身)")]
        choice = ui.menu("斯庫瑪走私生意", opts, allow_back=True)
        if choice is None:
            return
        if choice == "refine":
            res = alchemy.refine_skooma(char, gamedata)
            if res["ok"]:
                state.time.advance(res["hours"])
            ui.message(res["message"], style="green" if res["ok"] else "grey70")
            if res.get("tired"):
                ui.message("熬煉時體力不濟,手腳發軟。", style="yellow")
            ui.show_events(res.get("skill_events", []), gamedata)
        elif choice == "contracts":
            _smuggling_contracts(state, gamedata)


def _smuggling_contracts(state: GameState, gamedata: GameData) -> None:
    """走私委託:列出艾爾斯維爾被脈動聚光、且達階級門檻的 scomm_* 委託(複用 R79 board+pulse·與正規告示板分流)。"""
    char = state.player
    rank = factions.rank_index(char, "thieves_guild")
    while True:
        today = worldpulse.day_index(state)
        avail = [q for q in quests.available_quests(char, gamedata, "board", province=SMUGGLE_PROVINCE, day=today)
                 if q.startswith("scomm_") and rank >= _SCOMM_MIN_RANK.get(q, SMUGGLE_RANK_1)]
        if not avail:
            ui.message("眼下沒有走私的單子 —— 月糖商隊的窗口未開,或你的地位還搆不上長程大宗的貨。"
                       "(走私委託隨『四方傳聞』的風向起落)", style="grey70")
            return
        opts = [(qid, f"{gamedata.quests[qid]['name']} — {quests.objective_text(char, gamedata, qid)}"
                 f"(賞 {gamedata.quests[qid]['reward'].get('gold', 0)} 金·惡名 +{gamedata.quests[qid]['reward'].get('infamy', 0)})")
                for qid in avail]
        qid = ui.menu("走私委託", opts, allow_back=True)
        if qid is None:
            return
        _accept_and_brief(state, gamedata, qid)


def _guild_armory_temper(state: GameState, gamedata: GameData) -> None:
    """R89 戰士公會軍械庫:公會供料**免材料**淬鍊手持武器/穿戴護甲(rank-gated 由 action_guild_hall 閘)。
    比照 action_temper 但不查 location armorer 服務(公會自有鐵砧)+ `guild_free=True`;仍受 `effective_temper_cap` 夾、耗時/體力。"""
    char = state.player
    while True:
        cap = smithing.effective_temper_cap(char, gamedata)
        ids = []
        if char.weapon != "fists":
            ids.append(char.weapon)
        for slot in ("helmet", "cuirass", "gauntlets", "boots", "shield"):
            iid = char.equipped.get(slot)
            if iid:
                ids.append(iid)
        ids = [i for i in dict.fromkeys(ids) if smithing.is_temperable(gamedata, i)]
        if not ids:
            ui.message("沒有可淬鍊的裝備(手持武器或穿戴護甲須為可鍛材質)。", style="grey70")
            return
        opts = []
        for iid in ids:
            lvl = smithing.current_temper(char, gamedata, iid)
            ok, _ = smithing.can_temper(char, gamedata, iid, guild_free=True)
            opts.append((iid, f"{gamedata.item_name(iid)} +{lvl}/{cap}({_temper_effect_text(char, gamedata, iid, cap)})"
                              f"{'' if ok else ' ✗(已達上限)'}"))
        iid = ui.menu(f"軍械庫淬鍊哪件?(公會供料免材料 · 鍛造 {char.skill('smithing')} 級 → 上限 +{cap})",
                      opts, allow_back=True)
        if iid is None:
            return
        res = smithing.temper(char, gamedata, iid, guild_free=True)
        if res["ok"]:
            state.time.advance(res["hours"])
        ui.message(res["message"], style="green" if res["ok"] else "grey70")
        if res.get("tired"):
            ui.message("體力不濟,鍛打得馬虎。", style="yellow")
        ui.show_events(res.get("skill_events", []), gamedata)


def _arcane_services(state: GameState, gamedata: GameData) -> None:
    """R89 法師公會奧術服務:免靈魂石回充充能型附魔武器(rank≥RECHARGE)+ 補給法力藥水(rank≥SUPPLY)。"""
    char = state.player
    while True:
        rank = factions.rank_index(char, "mages_guild")
        opts = [("recharge", "✨ 奧術回充(免費充滿擒魂/麻痺附魔武器)")]
        if rank >= ARCANE_SUPPLY_RANK:
            have = inventory.count_item(char, "minor_magicka_potion")
            opts.append(("supply", f"🔮 法力補給(補次級法力藥水至 {MAGE_POTION_SUPPLY_N};你有 {have})"))
        choice = ui.menu("奧術服務", opts, allow_back=True)
        if choice is None:
            return
        if choice == "recharge":
            chargeable = enchanting.chargeable_weapons(char, gamedata)
            recharged = [iid for iid in chargeable if enchanting.recharge_full(char, gamedata, iid)]
            if recharged:
                ui.message("公會奧術師為你的附魔武器重新灌注法力 —— "
                           + "、".join(gamedata.item_name(i) for i in recharged) + " 充能已滿。", style="bold green")
            elif chargeable:
                ui.message("你的充能型附魔武器都已是滿充能。", style="grey70")
            else:
                ui.message("你沒有充能型附魔武器(命中擒魂 / 麻痺)。", style="grey70")
        elif choice == "supply":
            got = 0
            while inventory.count_item(char, "minor_magicka_potion") < MAGE_POTION_SUPPLY_N:
                inventory.add_item(char, "minor_magicka_potion", 1)
                got += 1
            ui.message(f"公會替你備足了法力藥水(次級法力藥水 +{got},補至 {MAGE_POTION_SUPPLY_N} 瓶)。" if got
                       else "你的法力藥水已滿。", style="green")


def action_board(state: GameState, gamedata: GameData) -> None:
    if state.player.beast_form:   # R144 現實邏輯:獸形無法使用精細服務
        ui.message("獸形之軀看不懂告示,人們只會尖叫逃散。", style="yellow")
        return
    char = state.player
    province = world.current_location(char, gamedata)["province"]
    while True:                                       # 留在告示板可連續接多個委託,返回才離開
        # 主線(湮滅危機)在 kvatch_falls 後現於各地告示板;md7 教徒頂點受 requires_faction 閘只對教徒露出。
        # 常態世界脈動:board 傳 day → 可重複委託只在被 active 脈動聚光時現身(R-pulse)。
        # day 必用 worldpulse.day_index(開局後天數)= 與 world_pulse_day 同基準,否則 active 視窗永不命中。
        today = worldpulse.day_index(state)
        main = quests.available_quests(char, gamedata, "main")
        # R111:now(絕對小時)供 purge_dungeon 清剿委託判定「目標地城正被重踞」(天然閘,不走脈動聚光)
        board = [q for q in quests.available_quests(char, gamedata, "board", province=province, day=today,
                                                    now=state.time.absolute_hours())
                 if not q.startswith(("ucomm_", "scomm_", "cint_"))]   # R84 地下委託(ucomm_)走藏身處;R-smuggle 走私委託(scomm_)走盜賊公會走私生意;R99 反間委託(cint_)走犯罪公會大廳 rank-gated:皆不上正規告示板
        avail = main + board
        if not avail:
            ui.message("告示板上沒有你還沒接的委託。", style="grey70")
            return
        opts = [(qid, f"{'【主線】' if gamedata.quests[qid].get('source') == 'main' else ''}"
                 f"{gamedata.quests[qid]['name']} — {quests.objective_text(char, gamedata, qid)}"
                 f"({'可重複·' if gamedata.quests[qid].get('repeatable') else ''}"
                 f"賞 {gamedata.quests[qid]['reward'].get('gold', 0)} 金)") for qid in avail]
        ui.board_panel(char, gamedata, avail)     # web:可點委託卡(對齊選單 key=qid)
        qid = ui.menu("告示板委託", opts, allow_back=True)
        if qid is None:
            return
        _accept_and_brief(state, gamedata, qid)


def action_shrine(state: GameState, gamedata: GameData) -> None:
    """戴德拉神殿:供奉祈願 → 接取該親王的試煉任務(R45)。

    任務 source="daedric"、帶 `shrine` 欄對應本地點的 `shrine`;requires_level/requires_fame
    門檻不達則親王沉默(任務不現)。複用既有 _accept_and_brief(含分支選路/簡報)。
    """
    char = state.player
    loc = world.current_location(char, gamedata)
    prince = loc.get("shrine")
    if not prince:
        return
    avail = [qid for qid in quests.available_quests(char, gamedata, "daedric")
             if gamedata.quests[qid].get("shrine") == prince]
    if not avail:
        # R125:給門檻提示(比照 arcane/holy 試煉)—— 區隔 在途中/已了結/門檻未達,而非空泛沉默(審查修:原對進行中誤報「已了結」)
        pq = [(qid, v) for qid, v in gamedata.quests.items()
              if v.get("source") == "daedric" and v.get("shrine") == prince]
        if any(qid in char.quests and qid not in char.completed_quests for qid, _ in pq):
            ui.message("你在祭壇前俯首祈願 —— 親王的試煉已在你肩上,去了結它。", style="grey70")
            return
        pending = next((v for qid, v in pq if qid not in char.completed_quests and qid not in char.quests), None)
        need = []
        if pending:
            if pending.get("requires_level") and char.level < pending["requires_level"]:
                need.append(f"等級 {pending['requires_level']}")
            if pending.get("requires_fame") and char.fame < pending["requires_fame"]:
                need.append(f"聲名 {pending['requires_fame']}")
        if pending is None:
            ui.message("你在祭壇前俯首祈願 —— 這位親王的試煉,你已了結。", style="grey70")
        elif need:
            ui.message(f"你在祭壇前俯首祈願,親王的低語掠過心頭:「時候未到 —— 待你{'、'.join(need)},再來尋我。」", style="grey70")
        else:
            ui.message("你在祭壇前俯首祈願,神殿一片寂靜 —— 此刻無人應你之聲。", style="grey70")
        return
    opts = [(qid, f"{gamedata.quests[qid]['name']} — {quests.objective_text(char, gamedata, qid)}")
            for qid in avail]
    qid = ui.menu("祭壇前的低語", opts, allow_back=True)
    if qid is None:
        return
    _accept_and_brief(state, gamedata, qid)


def action_divine_altar(state: GameState, gamedata: GameData) -> None:
    """九神祭壇(R107):祈禱受福(Skyrim 單槽限時祝福 + Oblivion 德行閘)+ 朝聖之路贖罪。

    德行閘 = 惡名不高於聲望 且 本省無通緝賞金,否則神明拒賜福(並指引朝聖之路);
    祈禱附帶淨疾(複用 diseases.purify,同神殿療者);祝福單槽 —— 拜新壇即覆蓋(divines.bless)。
    朝聖之路(pilgrimage_nine·repeatable)任一祭壇可接,完成 → 惡名歸零(reward clear_infamy)。
    """
    char = state.player
    loc = world.current_location(char, gamedata)
    god = loc.get("divine")
    if not god or god not in divines.BLESSINGS:
        return
    bl = divines.BLESSINGS[god]
    while True:
        opts = [("pray", f"祈禱受福 —— {bl['name']}之佑({bl['desc']}·{divines.BLESSING_HOURS} 時)")]
        pq = divines.PILGRIMAGE_QID
        if pq in gamedata.quests and pq not in char.quests:
            opts.append(("pilgrimage", "🕯 踏上朝聖之路(巡禮九神·試煉贖罪 → 惡名歸零)"))
        # 神之選民試煉(R115):德行無虧的信徒 + 達等級 → 該神深線試煉,結局授永久神性誓福。
        # 比照 action_shrine 的戴德拉列法:available_quests 依 requires_level 把關,再篩 divine==本神;
        # 德行閘(can_bless)確保只有無愧於神者能受召(有惡名/本省賞金者先去朝聖贖罪)。
        if divines.can_bless(char, loc["province"])[0]:
            for qid in quests.available_quests(char, gamedata, "divine"):
                if gamedata.quests[qid].get("divine") == god:
                    opts.append((f"trial:{qid}", f"⚔ {gamedata.quests[qid]['name']} —— "
                                 f"{quests.objective_text(char, gamedata, qid)}"))
        pick = ui.menu(f"{bl['name']}祭壇 —— {bl['title']}", opts, allow_back=True)
        if pick is None:
            return
        if pick == "pray":
            ok, reason = divines.can_bless(char, loc["province"])
            if not ok:
                if reason == "bounty":
                    ui.message("祭壇的聖輝在你面前黯了下去 —— 此地的通緝令橫在你與神恩之間:"
                               "先向法度贖清罪責,再來求神的寬恕。", style="red")
                else:
                    ui.message("祭壇的聖輝在你面前黯了下去 —— 「懺悔你的罪行吧,惡徒!」"
                               "唯有踏上朝聖之路、巡禮九神通過試煉,方能洗淨惡名、重獲神恩。", style="red")
                continue
            # 祈禱附帶淨疾(Oblivion/Skyrim 正典:祭壇治癒疾病;免費,同神殿療者 R53)
            if diseases.has_any(char) or vampirism.is_infected(char) or lycanthropy.is_infected(char):
                res = diseases.purify(char, gamedata)
                ui.message("聖輝滌過你的血脈 —— " + diseases.purify_message(res), style="green")
            r = divines.bless(char, state, gamedata, god)
            if r["replaced"]:
                old = divines.BLESSINGS[r["replaced"]]["name"]
                ui.message(f"{old}的祝福悄然退去 —— {bl['name']}的神恩降臨於你:{bl['desc']}"
                           "(九神祝福同時只能領受一道)。", style="bold green")
            else:
                ui.message(f"{bl['name']}的神恩降臨於你 —— {bl['desc']}。", style="bold green")
        elif pick == "pilgrimage":
            _accept_and_brief(state, gamedata, pq)
            return
        elif pick.startswith("trial:"):
            _accept_and_brief(state, gamedata, pick.split(":", 1)[1])
            return


def action_necromancy_altar(state: GameState, gamedata: GameData) -> None:
    """死靈祭壇(R106C):在召喚重鎮花 soul_token 買永久死靈升級(亡者護甲 / 亡者軍團上限 / 喚魂精算)。"""
    char = state.player
    while True:
        opts = []
        for uid, cat in gamedata.necromancy.items():
            cur = necromancy.upgrade_level(char, uid)
            mx = necromancy.upgrade_max_level(cat)
            tag = f"滿級 {cur}/{mx}" if cur >= mx else f"等級 {cur}/{mx}·下級 {cat['costs'][cur]} token"
            opts.append((uid, f"{cat['name']}({tag})— {cat['desc']}"))
        pick = ui.menu(f"死靈祭壇 —— 靈魂 token:{char.soul_tokens}", opts, allow_back=True)
        if pick is None:
            return
        res = necromancy.buy_upgrade(char, gamedata, pick)
        ui.message(res["message"], style="magenta" if res["ok"] else "grey70")


def action_arcane_trials(state: GameState, gamedata: GameData) -> None:
    """奧術試煉的在地引路人(R-arcane):毀滅 base≥75 → 該地點對應的元素試煉。

    比照 action_shrine:地點 `arcane_trials` 標籤(fire/frost/shock 分散各省法師城·fused 在帝都)
    配對任務 `arcane_site`,列可接者 → 複用 _accept_and_brief。門檻(requires_skill/level/quests)
    由 available_quests 把關。
    """
    char = state.player
    loc = world.current_location(char, gamedata)
    site = loc.get("arcane_trials")
    if not site:
        return
    avail = [qid for qid in quests.available_quests(char, gamedata, "arcane")
             if gamedata.quests[qid].get("arcane_site") == site]
    if not avail:
        if site == "true_dagon" and "oblivion_crisis_ended" not in char.world_events_fired:   # R127 真身試煉閘:湮滅危機須先落幕
            ui.message("引路人凝視裂隙殘光,搖頭:「達貢的化身尚未伏誅、湮滅危機未平 —— "
                       "先了結那場浩劫,真身的裂隙才會為你顯現。」", style="grey70")
        elif site == "true_dagon" and char.base_skill("mysticism") < 75:
            ui.message("引路人打量你:「撕開位面之軀非蠻力可為 —— 你的秘法造詣尚淺,"
                       "神秘之道至少登堂入室(神秘 75)方談得上這一戰。」", style="grey70")
        elif site == "soul" and char.base_skill("mysticism") < 75:   # R121 神秘試煉閘 mysticism 75(非 destruction)
            ui.message("織魂的引路人瞥了你一眼,搖頭:「你的秘法造詣尚不足以承載湮識真言 —— "
                       "回去再研習神秘之道,至少登堂入室(神秘 75)方談得上試煉。」", style="grey70")
        elif site not in ("soul", "true_dagon") and char.base_skill("destruction") < 75:
            ui.message("引路人瞥了你一眼,搖頭:「你的毀滅之術還沒到能承受終極奧義的境界 —— "
                       "回去再淬煉,毀滅之道至少要登堂入室(75)才談得上試煉。」", style="grey70")
        elif site == "fused":
            ui.message("引路人凝視著你:「三系真言尚未在你身上齊聚 —— 先走遍各省、集齊火冰雷的試煉,"
                       "融合的試煉方會在此顯現。」", style="grey70")
        elif site == "true_dagon" and "trial_true_dagon" not in char.completed_quests:   # R127:危機平+神秘75 但等級未達 22 → 不誤報「已了結」
            ui.message("引路人端詳你:「秘法已至,但你的歷練尚淺 —— 撕開位面之軀的試煉,"
                       "得等你更深地見過這世界(等級 22)方會顯現。」", style="grey70")
        else:
            ui.message("引路人微微頷首:「此地的試煉你已了結 —— 其餘真言,得往別省的法師公會尋訪。」",
                       style="grey70")
        return
    ui.message("一名眼瞳燃著奧術微光的引路人打量著你:「終極真言不予空有天賦者 —— "
               "你不能用一個元素去征服它的化身,先以血肉與鋼鐵勝過牠,真言才會降臨於你。」", style="cyan")
    opts = [(qid, f"{gamedata.quests[qid]['name']} — {quests.objective_text(char, gamedata, qid)}")
            for qid in avail]
    qid = ui.menu("奧術試煉的引路人", opts, allow_back=True)
    if qid is None:
        return
    _accept_and_brief(state, gamedata, qid)


def action_holy_trials(state: GameState, gamedata: GameData) -> None:
    """聖光試煉的在地引路人(R122 聖騎士·Phase C):恢復 base≥75 → 破曉之光終極試煉。

    比照 action_arcane_trials(平行 site,使用者拍板):地點 `holy_trials` 標籤配對任務 `holy_site`,
    列可接者 → 複用 _accept_and_brief。門檻(requires_skill/level)由 available_quests 把關。
    """
    char = state.player
    loc = world.current_location(char, gamedata)
    site = loc.get("holy_trials")
    if not site:
        return
    avail = [qid for qid in quests.available_quests(char, gamedata, "holy")
             if gamedata.quests[qid].get("holy_site") == site]
    if not avail:
        if char.base_skill("restoration") < 75:   # R122 聖光試煉閘 restoration 75(真本事·非臨時加成)
            ui.message("破曉的引路人端詳你片刻,搖頭:「你的恢復造詣尚不足以承載破曉之光 —— "
                       "回去精進聖法,至少登堂入室(恢復 75)方談得上試煉。」", style="grey70")
        elif "trial_dawn" in char.completed_quests:   # 已完成:如實道賀(區隔 in-progress/歷練未足,審查修)
            ui.message("引路人微微頷首:「破曉的試煉你已了結 —— 願聖光長伴你的道途。」", style="grey70")
        else:   # 尚在途中,或聖法已足但歷練未達(requires_level 18)
            ui.message("引路人凝視著你:「破曉的試煉尚未為你顯現 —— 或你已在途中未竟,或聲名歷練仍淺(需等級 18)。」",
                       style="grey70")
        return
    ui.message("一名眼瞳映著晨曦微光的引路人打量著你:「破曉之光不予未經試煉的信徒 —— "
               "先以真正的聖光穿透永夜、將不朽的邪祟燒回塵土,真言才會降臨於你。」", style="cyan")
    opts = [(qid, f"{gamedata.quests[qid]['name']} — {quests.objective_text(char, gamedata, qid)}")
            for qid in avail]
    qid = ui.menu("破曉試煉的引路人", opts, allow_back=True)
    if qid is None:
        return
    _accept_and_brief(state, gamedata, qid)


def _accept_and_brief(state: GameState, gamedata: GameData, qid: str) -> None:
    q = gamedata.quests[qid]
    branch = 0
    brs = quests.branches(q)
    if brs:                                  # 敘事分支:接取前先選路線
        ui.message(q.get("text", ""), style="white")
        pick = ui.menu("選擇你的路線", [(str(i), b["label"]) for i, b in enumerate(brs)],
                       allow_back=True)
        if pick is None:
            return
        branch = int(pick)
    quests.accept_quest(state.player, gamedata, qid, branch)
    ui.message(brs[branch]["text"] if brs else q.get("text", ""), style="white")
    ui.message(f"已接取任務:{q['name']}", style="bold yellow")
    # R109(使用者拍板「允許預先謀殺+補敘事」):暗殺合約若目標早已死在你手上 → 補一句免掃興
    _obj = quests.current_objective(state.player, gamedata, qid)[0]
    if _obj.get("type") == "assassinate" and any(
            n in state.player.murdered_npcs for n in quests._hit_targets(_obj)):
        ui.message("你想起這些人早已死在你手上 —— 這樁委託,等於已了。", style="magenta")
    _report_quests(state, gamedata)   # 可能當下即達標(如已持有上繳物 / 目標早已伏誅)


def action_quest_log(state: GameState, gamedata: GameData) -> None:
    ui.quest_log(state.player, gamedata)


def _living_npcs_at(state: GameState, gamedata: GameData) -> list[str]:
    """當地仍在世(未被你滅口)的可攀談 NPC。R51:巢穴同類只透過 action_lair(詛咒閘)互動,
    不入一般「攀談」→ 凡人/異種詛咒在巢穴只見沉寂,不外露同類。"""
    if gamedata.location(state.player.location_id).get("lair"):
        return []
    return [n for n in gamedata.npcs_at(state.player.location_id)
            if n not in state.player.murdered_npcs]


def _resolve_dialogue_topic(state: GameState, gamedata: GameData, nid: str,
                            topic: dict, ctx: dict, depth: int = 0) -> None:
    """解析並呈現一個對話話題(套 effects/外交立場、套話、淺子話題;深度封頂 2)。"""
    res = dialogue.resolve_topic(state, gamedata, nid, topic, ctx, state.rng)
    if res.get("hours"):
        state.time.advance(res["hours"])
    if res.get("text"):
        ui.message(res["text"], style="italic white")
    for m in res.get("messages", []):
        ui.message(m, style="grey70")
    if res.get("tired"):
        ui.message("舌乾口燥,話都說不利索了。", style="yellow")
    ui.show_events(res.get("skill_events", []), gamedata)
    subs = res.get("subtopics", []) if depth == 0 else []
    if subs:
        char = state.player
        subopts = []
        for sid in subs:
            sd = dialogue._topic_def(gamedata, nid, sid)
            if sd and dialogue.meets_dialogue(char, state, gamedata,
                                              dialogue._resolve_req(sd.get("requires"), ctx), ctx):
                subopts.append((sid, sd.get("label", sid), dialogue._topic_chips(sd)))
        if subopts:
            pick = ui.menu("追問", subopts, allow_back=True)
            if pick:
                sd = dialogue._topic_def(gamedata, nid, pick)
                _resolve_dialogue_topic(state, gamedata, nid, {"id": pick, **sd}, ctx, depth=1)


def action_talk(state: GameState, gamedata: GameData) -> str | None:
    char = state.player
    npc_ids = _living_npcs_at(state, gamedata)
    if not npc_ids:
        ui.message("這裡沒有可攀談的人。", style="grey70")
        return None
    nid = ui.menu("與誰攀談?", [(n, gamedata.npcs[n]["name"]) for n in npc_ids], allow_back=True)
    if nid is None:
        return None
    npc = gamedata.npcs[nid]
    ctx = dialogue.talk_ctx(state, gamedata, nid)
    att = dialogue.attitude(char, state, gamedata, nid, ctx)
    # 看破吸血鬼 → 驚呼報官,對話即止(賞金嚇阻)
    if att == "vampire_seen":
        ui.npc_panel(npc, dialogue.disposition(char, gamedata, nid),
                     greeting=dialogue.greeting_for(char, state, gamedata, nid, ctx, att))
        rep = dialogue.report_vampire(char, gamedata)
        ui.message(rep["message"], style="red")
        return None
    while True:
        disp = dialogue.disposition(char, gamedata, nid)
        ui.npc_panel(npc, disp, greeting=dialogue.greeting_for(char, state, gamedata, nid, ctx, att))
        opts = []
        for t in dialogue.topics_for(char, state, gamedata, nid, ctx, att):
            opts.append((f"topic:{t['id']}", t["label"], dialogue._topic_chips(t)))
        offered = dialogue.offered_quest(char, gamedata, nid)
        if offered and att != "hostile":                 # 敵陣營不託付委託
            opts.append(("quest", f"接受委託:{gamedata.quests[offered]['name']}"))
        rumor = dialogue.offered_rumor(char, gamedata, nid)   # R81:追問傳聞 → 線索任務 / 即時指路
        if rumor and att != "hostile":
            tag = {"quest": "線索", "trial": "試煉"}.get(rumor["kind"], "指路")
            opts.append(("rumor", f"追問傳聞·{tag}:「{npc.get('rumor', '')[:16]}…」"))
        pc = ui.pct(dialogue.persuade_chance(char, gamedata, nid))
        sp = gamedata.skills["speechcraft"]["practice"]   # 唯讀靜態價碼;勿呼叫 practice_cost(會扣體力)
        opts.append(("persuade", "說服(口才)",
                     [{"text": f"成功率 {pc}%", "tone": "gold"},
                      {"text": f"成功 +{dialogue.persuade_delta(char.skill('speechcraft'))} 好感", "tone": "green"},
                      {"text": f"耗 {sp['hours']}時·體力{sp['fatigue']}", "tone": "cyan"}]))
        opts.append(("bribe", f"賄賂({dialogue.BRIBE_COST} 金)"))
        if char.cover_knower == nid:                  # R100:此人正是識破你的知情者 → 限時滅口
            opts.append(("silence", "🔪 滅口(限時決鬥 —— 在他通風報信前了結他)"))
        # R109 B2 潛伏揭發層:違法身分目標(hit_covert)—— 未識破前隱於市井(可探查),
        # 識破後(接了合約 或 調查成功)出「揭發·動手 / 佯裝不知」。非潛伏目標走一般「暗殺此人」。
        _covert = gamedata.npcs.get(nid, {}).get("hit_covert")
        _known = _covert and (dialogue.hit_investigated(char, nid)
                              or quests.is_active_hit_target(char, gamedata, nid))
        if _covert and not _known:
            opts.append(("investigate", "🔍 此人形跡可疑 —— 探查底細"))
            opts.append(("murder", "🔪 暗殺此人"))     # 仍可貿然動手(但不知其為目標)
        elif _known:
            opts.append(("expose", "🔪 揭發身分,當場處決"))
            opts.append(("feign", "佯裝不知,悄然退開"))
        else:
            opts.append(("murder", "🔪 暗殺此人"))
        choice = ui.menu("對話", opts, allow_back=True)
        if choice is None:
            return None
        if choice.startswith("topic:"):
            tid = choice.split(":", 1)[1]
            td = dialogue._topic_def(gamedata, nid, tid)
            act = td.get("action") if td else None
            if act == "fence":                       # R98 盜賊同志:便攜銷贓門路
                action_fence(state, gamedata)
            elif act == "supply":                    # R98 神話黎明同志:禁術貨源
                _comrade_supply(state, gamedata)
            elif act == "contract":                  # R98 黑暗兄弟會同志:接私活(可能戰死)
                if _comrade_contract(state, gamedata) == "dead":
                    return "dead"
            elif td:
                _resolve_dialogue_topic(state, gamedata, nid, {"id": tid, **td}, ctx)
            att = dialogue.attitude(char, state, gamedata, nid, ctx)
        elif choice == "quest":
            _accept_and_brief(state, gamedata, offered)
            return None
        elif choice == "rumor":                              # R81:追問傳聞兌現
            if rumor["kind"] == "quest":
                _accept_and_brief(state, gamedata, rumor["id"])
                return None
            if rumor["kind"] == "trial":                     # R124:NPC 指向試煉地點(一次性·flavor 指路)
                ui.message("對方壓低聲音,給你指了條道:" + trials.site_pointer(gamedata, rumor["id"]), style="cyan")
                char.dialogue_done.setdefault(nid, []).append(dialogue._TRIAL_HEARD)
            else:
                res = landmarks.discover(state, gamedata, rumor["id"])   # 即時揭露同省地標 + 小獎勵
                ui.message("對方壓低聲音,給你指了條道。", style="grey70")
                if res:
                    ui.landmark_discovery(res)
                else:
                    ui.message("那地方你早已知曉了。", style="grey70")
            att = dialogue.attitude(char, state, gamedata, nid, ctx)
        elif choice == "persuade":
            r = dialogue.persuade(char, gamedata, nid, state.rng)
            state.time.advance(r["hours"])
            ui.message("對方頗為受用,好感提升。" if r["ok"] else "話不投機,對方有些不悅。",
                       style="green" if r["ok"] else "yellow")
            if r["tired"]:
                ui.message("舌乾口燥,話都說不利索了。", style="yellow")
            ui.show_events(r["skill_events"], gamedata)
            att = dialogue.attitude(char, state, gamedata, nid, ctx)   # 回暖可能改變態度
        elif choice == "bribe":
            r = dialogue.bribe(char, gamedata, nid)
            ui.message(r["message"], style="green" if r["ok"] else "red")
            att = dialogue.attitude(char, state, gamedata, nid, ctx)
        elif choice == "silence":
            if _undercover_silence(state, gamedata, nid) == "dead":
                return "dead"
            return None
        elif choice == "murder" or choice == "expose":
            return action_murder(state, gamedata, nid)   # expose=揭發身分動手(同暗殺路徑·授權則無罰)
        elif choice == "investigate":                     # R109 B2:探查潛伏目標身分
            r = dialogue.investigate_hit_target(char, gamedata, nid, state.rng)
            xp, hours, _t = progression.practice_cost(char, gamedata, "scout")
            state.time.advance(hours)
            ui.show_events(progression.use_skill(char, gamedata, "scout", xp), gamedata)
            ui.message(r or "你旁敲側擊了一番,卻看不出什麼破綻。", style="cyan" if r else "grey70")
        elif choice == "feign":                           # R109 B2:佯裝不知(識破狀態永久保留·下次仍可揭發)
            ui.message("你不動聲色地與他寒暄兩句,悄然退開 —— 他渾然不覺自己已被盯上。", style="grey70")
            return None


def action_murder(state: GameState, gamedata: GameData, nid: str) -> str | None:
    """暗殺一名具名 NPC(R109):
    - **授權暗殺**(反間肅清敵諜等·`quests.assassination_sanctioned`)→ 除害無罰(不走目擊)。
    - **謀殺**(無辜者/任務外)→ 目擊制:潛殺乾淨無罰、被撞見吃賞金+惡名(R109 決定 #4)。
    戰鬥對手用該 NPC 的 `combat_template`(缺則退回 townsperson);同案同夥已死逾 1 日的存活目標
    改用強化模板 `combat_template_alerted`(聞訊備戰·使用者拍板)。回傳 'dead' 或 None。"""
    char = state.player
    npc = gamedata.npcs[nid]
    name = npc["name"]
    today = state.time.absolute_hours() // 24
    sanctioned = quests.assassination_sanctioned(char, gamedata, nid)
    alerted = quests.hit_target_alerted(char, gamedata, nid, today)
    if sanctioned:
        prompt = f"了結目標「{name}」嗎?"
    else:
        ui.message("殺害手無寸鐵者是重罪 —— 若被目擊,全城都會與你為敵。", style="red")
        prompt = f"當真要取「{name}」的性命嗎?"
    if not ui.confirm(prompt):
        return None
    tpl = npc.get("combat_template", "townsperson")
    if alerted:
        tpl = npc.get("combat_template_alerted", tpl)
        ui.message(f"{name}早已聞得同夥橫死的風聲 —— 披甲執刃、嚴陣以待。", style="yellow")
    victim = combat.spawn_creature(gamedata, tpl, state.rng)
    victim.name = name
    night = state.time.hour < 6 or state.time.hour >= 21
    got_drop = combat.try_stealth_approach(char, [victim], state.rng, gamedata, night, False, False)
    if got_drop:
        ui.message(f"你自{name}背後欺近,寒光一閃 ——", style="magenta")
    pb, hurried = _approach_prep(char, gamedata, got_drop)   # 潛殺成功也享偵查備戰;R187 失敗則倉促備戰
    result = run_battle(state, gamedata, victim, alerted=not got_drop, prep_budget=pb, hurried_prep=hurried)
    if result == "dead":
        return "dead"
    if result == "fled":
        ui.message(f"你收手退去,{name}僥倖逃過一劫。", style="grey70")
        return None
    if result == "victory":
        if sanctioned:
            # 授權除害:不計謀殺賞金/惡名;僅抹去 NPC + 記血債(供任務結算與 DB 注意手藝)
            brotherhood.record_murder(state, gamedata, nid, witnessed=False)
            ui.message(f"目標{name}悄然倒下 —— 一樁份內的差事,乾淨俐落。", style="magenta")
        else:
            witnessed = state.rng.chance(crime.murder_witness_chance(char, gamedata, night=night))   # R109 目擊制
            res = brotherhood.record_murder(state, gamedata, nid, witnessed=witnessed)
            ui.rule("血債")
            if witnessed:
                ui.message(f"{name}倒在血泊之中 —— 有人目擊了這一幕。", style="bold red")
                ui.message(f"消息驚動全城,{res['province']}懸起 {res['bounty']} 金的賞金,惡名加身。",
                           style="yellow")
            else:
                ui.message(f"{name}無聲倒下,四下無人 —— 你抹去痕跡、悄然離去。官府一無所知。",
                           style="magenta")
            if not brotherhood.is_member(char):
                ui.message("……某雙眼睛,正從暗處注視著你的手藝。", style="magenta")
        quests.record_hit_day(char, gamedata, nid, today)   # 同夥仍存活 → 戳記,逾 1 日對方備戰
        _report_quests(state, gamedata)                     # 結算暗殺任務(全目標死 → 完成)
    return None


def _report_confiscated(gamedata: GameData, pairs: list) -> None:
    """R223 被捕後的沒收訊息:「金戒指 ×2、紅寶石」(pairs = crime.pay_fine / serve_sentence 回傳的 confiscated)。"""
    if pairs:
        names = "、".join(gamedata.item_name(i) + (f" ×{n}" if n > 1 else "") for i, n in pairs)
        ui.message(f"衛兵搜了你的身,沒收了贓物:{names}。", style="red")


def guard_confrontation(state: GameState, gamedata: GameData, context: str = "gate") -> str | None:
    """衛兵盤查。回 'dead'(反抗身亡)/ 'confronted'(真被攔下盤問並處置:
    繳金/服刑/反抗/說退 → R114D 長途據此中斷·不繞過處罰)/ None(隱形溜過 或 武士特權放行:
    未受懲罰,不中斷長途;自首時轉身離開也回 None)。

    context(R226):
      "gate"      城門盤查(帶賞金入城;預設,逐字同舊)
      "caught"    行竊當場失手 → 衛兵聞聲趕到(隱形者由呼叫端先擋:撲空;此處不再判隱形)
      "surrender" 玩家主動向衛兵自首 / 繳罰金:不被隱形跳過、不給「反抗」、可轉身離開"""
    char = state.player
    province = crime.province_of(char, gamedata)
    if context == "gate" and spellfx.is_invisible(char):   # R104 隱形:隱形時效內悄然穿過城門盤查(不消耗;3 小時窗自然收束)
        ui.message("你隱於無形,悄無聲息地穿過了城門的盤查。", style="grey70")
        return None
    # 武士特權:身為本省某城武士,小額賞金衛兵放行(大罪仍追緝)—— 特權放行=未受罰,不中斷長途
    if court.is_thane_in_province(char, gamedata, province) \
            and crime.bounty(char, province) <= court.THANE_BOUNTY_FORGIVE:
        ui.message(f"「武士閣下!」衛兵認出你的身分,躬身讓道 —— {province}的小額賞金一筆勾銷。",
                   style="green")
        crime.clear_bounty(char, province)
        return None
    if context == "caught":
        ui.message(f"衛兵聞聲趕到:「你在{province}的賞金是 {crime.bounty(char, province)} 金 —— 束手就擒!」", style="red")
    elif context == "surrender":
        ui.message(f"你走向街角的衛兵,報上名號:「我在{province}有案底,賞金 {crime.bounty(char, province)} 金。」",
                   style="grey70")
    else:
        ui.message(f"城門衛兵攔住了你:「你在{province}的賞金是 {crime.bounty(char, province)} 金 —— 束手就擒!」",
                   style="red")
    talked = False
    while crime.bounty(char, province) > 0:
        b = crime.bounty(char, province)
        # R223:被捕(繳罰金 / 入獄)會沒收身上的贓物 —— 選項上先講清楚(件數與實際沒收同一個出處)
        n_loot = sum(n for _iid, n in inventory.stolen_on_person_list(char))
        seize = f";身上 {n_loot} 件贓物會被沒收" if n_loot else ""
        opts = [
            ("pay", f"繳清罰金({b} 金{seize})"),
            ("jail", f"乖乖入獄服刑(關 {crime.jail_hours(b)} 小時,賞金一筆勾銷{seize})"),   # R202:刑期取自與 serve_sentence 同一個 jail_hours
        ]
        if context == "surrender":
            # R226 自首:你是自己走來的 → 沒有「反抗」,但可以反悔。🔴 說退失敗後不再給「轉身離開」:talked 只活在這次盤查內,
            # 若失敗後還能離開、再開一次自首,就能無限重試說退(零金幣、不沒收贓物);失敗即強制處置 = 與城門 / 當場被抓同規則
            if not talked:
                opts.append(("leave", "轉身離開(賞金不變)"))
        else:
            opts.append(("resist", "拔劍反抗(與衛兵開戰)"))
        talk_cap = dialogue.TALK_DOWN_MAX + mastery.talk_down_mod(char, gamedata).get("cap_bonus", 0)   # 里程碑「巧言脫罪」抬高可說退賞金上限
        if not talked and b <= talk_cap:                 # 小額賞金可試以口才說退(大罪說不過去;巧言脫罪可化解更大的事)
            tpct = ui.pct(dialogue.talk_down_chance(char, b, gamedata))
            opts.insert(0, ("talk", f"說服衛兵(口才,成功率 {tpct}%)"))
        choice = ui.menu("如何應對?", opts)
        if choice in (None, "leave"):     # None = 無選擇(腳本化 / 異常環境)→ 當作離開,絕不空轉(R226:盤查迴圈現在也在店內被呼叫)
            return None
        if choice == "talk":
            r = dialogue.talk_down_guard(char, gamedata, province, state.rng)
            state.time.advance(r["hours"])
            ui.show_events(r["skill_events"], gamedata)
            if r["ok"]:
                ui.message("你三言兩語,說得衛兵將信將疑、終於揮手放行 —— 賞金一筆勾銷。", style="green")
            else:
                ui.message("衛兵不為所動:「少廢話,束手就擒!」", style="yellow")
                talked = True       # 該次說服消耗:下一輪不再提供 talk,逼玩家繳金/服刑/反抗
            if r["tired"]:
                ui.message("口乾舌燥,話都說不利索了。", style="yellow")
        elif choice == "pay":
            r = crime.pay_fine(char, gamedata)
            if r["ok"]:
                ui.message(f"你繳清了 {r['paid']} 金罰金,衛兵讓開了路。", style="green")
                _report_confiscated(gamedata, r["confiscated"])
            else:
                ui.message(f"你付不起 {r['owed']} 金 —— 只能服刑或反抗。", style="yellow")
        elif choice == "jail":
            r = crime.serve_sentence(char, gamedata, state.time)
            ui.message(f"你被關押了 {r['hours']} 小時,{province}的賞金一筆勾銷。", style="grey70")
            _report_confiscated(gamedata, r["confiscated"])
        elif choice == "resist":
            # 賞金越高,出動的衛兵越多(1–3 名);省賞金達 T3 → 一名換成衛兵隊長(R84 城門升級)
            n = 1 + min(2, crime.bounty(char, province) // 80)
            guards = [combat.spawn_creature(gamedata, "city_guard", state.rng) for _ in range(n)]
            if crime.bounty(char, province) >= crime.ACTIVE_HEAT_THRESHOLDS[-1]:
                guards[0] = combat.spawn_creature(gamedata, "city_captain", state.rng)
            if run_battle(state, gamedata, guards) == "dead":
                return "dead"
            crime.add_bounty(char, province, 40)   # 拒捕罪加一等
            killed = sum(1 for g in guards if not combat.is_alive(g))   # R226 續:「打死」的才算殺官(逃走留下活的衛兵不算)
            if killed:
                added = crime.guard_kill_penalty(char, province, killed)
                ui.message(f"你殺出重圍逃進巷弄 —— 但倒下的 {killed} 名衛兵,讓你背上殺官重罪(賞金 +{added}、惡名 +{killed * crime.GUARD_KILL_INFAMY})。"
                           f"通緝令傳遍{province}。", style="bold red")
            else:
                ui.message("你擊退衛兵逃進巷弄 —— 但賞金又添了一筆,你仍是通緝犯。", style="red")
            return "confronted"
    return "confronted"


_BEAST_TOWN_MANHUNT_CHANCE = 0.85   # R50:獸形現於城中被衛兵圍捕的機率(主動入城=自找;高但非必中)
_KNOWER_CREATURE = "guild_enforcer"   # R100:知情者決鬥用的戰鬥替身(複用 R96 公會打手 bestiary)


def _undercover_detection(state: GameState, gamedata: GameData) -> None:
    """R100:臥底在城鎮被某現有具名 B NPC 起疑(rng·低 secrecy → 高機率)→ 指派知情者 + 限時追殺視窗。
    僅指派(不戰鬥);滅口走 action_talk 的「🔪 滅口」限時決鬥。"""
    char = state.player
    if not undercover.on_mission(char) or undercover.has_knower(char):
        return
    if not state.rng.chance(undercover.detection_chance(char)):
        return
    loc = world.current_location(char, gamedata)
    nid = undercover.pick_knower(char, gamedata, province=loc.get("province"))
    if not nid:
        return
    undercover.assign_knower(char, state, nid)
    name = gamedata.npcs[nid]["name"]
    where = gamedata.location(gamedata.npcs[nid]["location"])["name"]
    days_left = max(0, char.cover_knower_deadline - state.time.absolute_hours() // 24)
    ui.message(f"⚠ {name}起了疑心 —— 他察覺你的身分不對勁,正打算通風報信。"
               f"趕在他開口前讓他閉嘴(他人在{where};限 {days_left} 日內滅口,逾期即敗露)。", style="bold red")


def _undercover_silence(state: GameState, gamedata: GameData, nid: str) -> str | None:
    """R100 殺知情者滅口:限時決鬥(KNOWER_DUEL_ROUNDS 回合內擊殺)。
    擊殺→掩護保住(secrecy 回地板+惡名);脫逃(逾回合)→曝光。回傳 'dead'|None。"""
    char = state.player
    name = gamedata.npcs[nid]["name"]
    ui.message(f"你尾隨{name}至無人處 —— 必須在他喊出口前的電光石火間了結他。", style="magenta")
    foe = combat.spawn_creature(gamedata, _KNOWER_CREATURE, state.rng)
    foe.name = name
    res = run_battle(state, gamedata, foe, flee_after_rounds=undercover.KNOWER_DUEL_ROUNDS)
    if res == "dead":
        return "dead"
    if res == "victory":
        char.murdered_npcs.append(nid)               # 知情者已死 → 自世界移除(pick_knower 亦排除)
        undercover.silence_knower(char)
        ui.message(f"{name}癱軟在你臂彎裡,情報隨他一同沉默 —— 掩護保住了,但你手上又添一條人命。",
                   style="red")
    else:                                            # fled_enemy:沒能在限時內了結 → 對方脫逃回報
        ev = undercover.expose(char)
        bname = gamedata.factions.get(ev["cover_guild"], {}).get("name", ev["cover_guild"])
        ui.message(f"{name}掙脫你的手、奪路狂奔 —— 你的身分將傳遍{bname}。掩護就此瓦解。", style="bold red")
    return None


def _curse_manhunt(state: GameState, gamedata: GameData) -> str | None:
    """R50:詛咒被識破 → 衛兵實戰圍捕(把被動社交封鎖升為主動危險)。回傳 'dead' 或 None。

    只在城/鎮觸發、互斥兩源(吸血鬼/狼人不能同時):
      - 狼人獸形現於城中 → 高機率引衛兵+鎮民圍捕(鬧市現巨狼)。
      - 高階(shunned)吸血鬼 → `vampirism.detection_chance`(隨階/滿月升)被識破。
    進食壓階 / 變回人形即可規避(= 玩家可管理的詛咒 loop)。複用 guard resist 分支的 spawn 管線。"""
    char = state.player
    loc = world.current_location(char, gamedata)
    if loc["type"] not in ("city", "town"):
        return None
    province = crime.province_of(char, gamedata)
    if spellfx.is_invisible(char):   # R104 隱形:未被識破圍捕(隱形時效內)
        return None
    if lycanthropy.is_beast(char, state):
        if not state.rng.chance(_BEAST_TOWN_MANHUNT_CHANCE):
            return None
        n = 3 + min(2, lycanthropy.tier(char))
        bounty_add = 100
        ui.message("一頭巨狼現身鬧市 —— 鎮民驚逃、警鐘大作,衛兵舉刃自四面湧來圍捕你!", style="bold red")
    elif vampirism.is_shunned(char, state) and not vampirism.is_disguised(char, gamedata):   # 偽裝入城 → 不被識破圍捕(R56)
        if not state.rng.chance(vampirism.detection_chance(char, state)):
            return None
        n = 2 + min(2, vampirism.stage(char, state) - vampirism.SHUN_STAGE)
        bounty_add = vampirism.FEED_BOUNTY
        ui.message("人群中有人厲聲尖叫:「是吸血鬼!」—— 火把與刀刃霎時將你團團圍住!", style="bold red")
    else:
        return None
    crime.add_bounty(char, province, bounty_add)
    char.infamy += 1
    guards = [combat.spawn_creature(gamedata, "city_guard", state.rng) for _ in range(n)]
    if run_battle(state, gamedata, guards) == "dead":
        return "dead"
    ui.message("你殺退了圍捕的衛兵,趁亂遁入暗巷 —— 但通緝令已然加身。", style="red")
    return None


# R84:賞金獵人路途追殺 —— 城門有衛兵,路上有獵人。tier 隨「最高省賞金」(active_heat)升。
_BOUNTY_HUNT_BASE_CHANCE = 0.35   # active_heat=1 的基礎被攔機率;每升一階 +0.12 夾 0.75;騎馬另乘 (1−規避)
_BOUNTY_HUNT_TIER = {1: "bounty_hunter", 2: "mercenary_tracker", 3: "master_hunter"}


def _bounty_hunter_ambush(state: GameState, gamedata: GameData) -> str | None:
    """R84:被通緝者旅途中遭賞金獵人攔截(tier 隨 active_heat,1–3 名)。回傳 'dead' 或 None。

    與城門 guard_confrontation 互補(城門=地方治安·讀省賞金;路途=跨省獵人·讀全域最高賞金 active_heat)。
    存活**不**加賞金/惡名(自衛 → 保「付清即冷卻路途」的可清契約);無新冷卻欄(travel 本身節流)。
    複用 offer_battle → 玩家保有 偵查/潛行撤退 等路途遭遇選項(專業獵人不可威嚇)。"""
    char = state.player
    heat = crime.active_heat(char)
    if heat < 1:
        return None
    tid = _BOUNTY_HUNT_TIER[heat]
    hunters = [combat.spawn_creature(gamedata, tid, state.rng) for _ in range(heat)]   # T1→1 / T2→2 / T3→3
    ui.message("一夥賞金獵人攔住了去路 —— 你的人頭,正高價懸賞。", style="bold red")
    if offer_battle(state, gamedata, hunters, surprise=True, mounted=True) == "dead":
        return "dead"
    return None


# R96:公會宿敵打手路途伏擊(複用 R84 範式;優先序低於賞金獵人,見 _travel_to)
_GUILD_AMBUSH_BASE = 0.10          # 每敵意 tier 的基礎被攔機率(×tier,夾 0.35);騎馬另乘 (1−規避)
_GUILD_HOSTILITY_AMBUSH_MIN = 2    # 只「敵視」(tier≥2=在宿敵公會 rank≥1)才出鋼;tier1「冷待」止於對話態度


def _guild_enforcer_ambush(state: GameState, gamedata: GameData, fid: str, tier: int) -> str | None:
    """R96:鬧翻某公會宿敵 → 其打手途中伏擊(敵意 tier 越高越多越強)。回傳 'dead' 或 None。

    敵意純衍生自 char.factions(身屬其宿敵公會),零存檔欄。**永久後果·by-design**:本作無退會
    機制 → 加入一個公會即與其宿敵結怨一生(burn-your-bridges,加入公會的代價;與 R84 可清賞金不同)。
    緩衝靠騎馬降頻 + offer_battle 偵查/潛行撤退;存活**不**加賞金/惡名(自衛,不雪上加霜)。

    R148:公會可選 `enforcer_creature`/`avenger_creature` 覆寫打手種類(血族↔獵群宿仇 → 派吸血鬼/狼人
    而非通用打手),`ambush_msg` 覆寫伏擊白;無覆寫則沿用通用 guild_enforcer/guild_avenger →
    既有公會(戰士/盜賊/黑兄/神話黎明)逐位元組同。"""
    f = gamedata.factions[fid]
    if tier >= 4:
        creature = f.get("avenger_creature") or f.get("enforcer_creature") or "guild_avenger"
    else:
        creature = f.get("enforcer_creature") or "guild_enforcer"
    count = min(3, 1 + tier // 3)
    foes = [combat.spawn_creature(gamedata, creature, state.rng) for _ in range(count)]
    msg = f.get("ambush_msg") or f"{f['name']}的打手堵住了去路 —— 你壞了他們的事,該來算這筆帳了。"
    ui.message(msg, style="bold red")
    if offer_battle(state, gamedata, foes, surprise=True, mounted=True) == "dead":
        return "dead"
    return None


def action_character_sheet(state: GameState, gamedata: GameData) -> None:
    """互動式角色卡:渲染 overview,再提供唯讀檢視子選單(空/不適用項自動隱藏)。"""
    char = state.player
    ui.character_sheet(char, gamedata)
    while True:
        opts: list = [("resist", "元素抗性")]
        if char.active_effects:
            opts.append(("effects", "進行中效果"))
        if any(f in gamedata.factions for f in char.factions):
            opts.append(("factions", "公會與階級"))
        opts.append(("mastery", "技能里程碑"))
        opts.append(("achievements", "成就"))
        if powers.power_id(char, gamedata):
            opts.append(("power", "星座之力"))
        opts.append(("bounty", "聲望與通緝"))
        opts.append(("equip", "穿戴與套裝"))
        if any(b in gamedata.boons for b in (char.boons or [])) or getattr(char, "dagon_boon", False):
            opts.append(("boons", "永久誓福"))          # R45/R107/R115 戴德拉/九神誓福 + 達貢之力(閘對齊面板:排除陳舊 id)
        if char.spells:
            opts.append(("spellbook", "法術書"))
        if vampirism.is_vampire(char):
            opts.append(("vampire", "吸血鬼狀態"))
        if lycanthropy.is_werewolf(char):
            opts.append(("werewolf", "狼人狀態"))
        if skooma.has_touched_sugar(char):
            opts.append(("skooma", "斯庫瑪/月糖狀態"))
        if any(d.get("id") in gamedata.diseases for d in (char.diseases or [])):
            opts.append(("diseases", "疾病"))            # R53 普通病(惡化/DoT/懲罰;閘對齊面板:排除陳舊 id)
        opts += [("skill", "技能詳情"), ("resheet", "重看角色卡")]
        choice = ui.menu("角色資訊(檢視)", opts, allow_back=True)
        if choice is None:
            return
        if choice == "resist":
            ui.sheet_resistances(char, gamedata)
        elif choice == "effects":
            ui.sheet_effects(char, state, gamedata)
        elif choice == "factions":
            ui.sheet_factions(char, gamedata)
        elif choice == "mastery":
            ui.sheet_masteries(char, gamedata)
        elif choice == "achievements":
            ui.sheet_achievements(char, gamedata)
        elif choice == "power":
            ui.sheet_power(char, state, gamedata)
        elif choice == "bounty":
            ui.sheet_bounty(char, gamedata)
        elif choice == "equip":
            ui.sheet_equipment(char, gamedata)
        elif choice == "spellbook":
            ui.sheet_spellbook(char, gamedata)
        elif choice == "vampire":
            ui.sheet_vampirism(char, gamedata)
        elif choice == "werewolf":
            ui.sheet_lycanthropy(char, state, gamedata)
        elif choice == "skooma":
            ui.sheet_skooma(char, state, gamedata)
        elif choice == "boons":
            ui.sheet_boons(char, gamedata)
        elif choice == "diseases":
            ui.sheet_diseases(char, state, gamedata)
        elif choice == "skill":
            sk = ui.menu("檢視哪個技能?",
                         [(sid, f"{gamedata.skill_name(sid)} {char.skill(sid)}")
                          for sid in gamedata.skills], allow_back=True)
            if sk:
                ui.sheet_skill_detail(char, gamedata, sk)
        elif choice == "resheet":
            ui.character_sheet(char, gamedata)


def action_codex(state: GameState, gamedata: GameData) -> None:
    """遊戲內指南/圖鑑(唯讀、零存檔):選系統分類 → 渲染該條目 panel → 迴圈。

    比照 action_character_sheet;內容在 data/codex.json,渲染走 ui.codex_panel(R60)。"""
    index = ui.codex_index(gamedata)
    while True:
        choice = ui.menu("指南 / 圖鑑 📖", index, allow_back=True)
        if choice is None:
            return
        ui.codex_panel(gamedata.codex[choice], gamedata)


# ======================================================================
# 主迴圈
# ======================================================================
def _try_discover(state: GameState, gamedata: GameData, loc_id: str) -> None:
    """若當前地有未發現的具名地標 → 觸發一次性發現並呈現(純加性,不致死)。"""
    res = landmarks.discover(state, gamedata, loc_id)
    if res:
        ui.landmark_discovery(res)


def _announce_pulse(ev: dict, gamedata: GameData) -> None:
    """脈動廣播(「四方傳聞」橫幅 + 新聞);有行情的脈動順帶播報一句(R225 ③;商店入口也會再提醒)。"""
    ui.rule("四方傳聞")
    ui.message(ev["news"], style="cyan")
    _mn = world.pulse_market_news(gamedata, ev["id"])
    if _mn:
        ui.message(_mn, style="yellow")


def game_loop(state: GameState, gamedata: GameData) -> None:
    global _last_practice_skill, _onset_hinted
    _last_practice_skill = None   # 每趟冒險起(含同進程換角/讀檔)重置練習捷徑,免跨角殘留(審查 NIT)
    _onset_hinted = set()         # 啟用「系統開場指路」+ 每趟冒險重置(同進程換角/讀檔重新指路一次)
    last_hub_loc = None
    _ach_seen = achievements.seed_seen(state.player, gamedata)   # 成就首達通知:載入當下已達成 → 重載不重報(零存檔欄)
    _trial_hinted = trials.seed_hinted(state.player, gamedata)   # R124 試煉門檻觸發指引:載入當下已夠格 → 不重報(零存檔欄)
    _reinfest_seen: set = set()   # 地城重踞傳聞去重(R111;session 暫態,key=(地城,時間戳)→ 每輪滋擾至多一報)
    _garden_seen: set = set()     # 藥草園熟成提示去重(R114 F6;session 暫態,key=(房產,採收週期))
    _stay_district = None         # R114C:上圈剛逛的城區 key → 這圈直接回該區子選單(連逛,免回 hub 頂重進)
    while True:
        # 吸血鬼狀態先結算(潛伏轉化 / 階級升降),再呈現本回合
        for ev in vampirism.update(state, gamedata):
            if ev["kind"] == "turn":
                ui.rule("血色甦醒")
                ui.message("高燒退去,飢渴湧上 —— 你已不再是活人。從此夜行嗜血,直到詛咒解除或永滅。",
                           style="bold red")
                ui.message("……血脈深處浮起一個方位:高岩裂石郡的荒沼下,一座血族地窖正召喚同類前去。",
                           style="grey70")
            elif ev["kind"] == "stage" and ev.get("rising"):
                name = vampirism.STAGE_NAMES[ev["stage"]]
                ui.message(f"血之飢渴加深 —— 你進入「{name}」之境:力量更盛,卻更難見容於日光與世人。",
                           style="magenta")

        # 斯庫瑪成癮:亢奮退去 / 戒斷起或加深 / 脫離戒斷(掛在吸血鬼之後)
        for ev in skooma.update(state, gamedata):
            if ev["kind"] == "comedown":
                ui.message("月糖的甜膩自血脈退去,世界重歸灰暗而遲鈍 —— 亢奮已盡。", style="magenta")
            elif ev["kind"] == "withdrawal":
                ui.message("戒斷的顫慄攫住你 —— 四肢虛軟、心神渙散,只剩對那抹甜的渴求在啃噬。",
                           style="bold red")
            elif ev["kind"] == "clean":
                ui.message("你撐過了最深的渴求,身體漸漸清明 —— 月糖的枷鎖鬆開了。", style="green")

        # 雙面間諜(R100):secrecy 衰減 + 逾期/歸零 → 掩護曝光(掛在斯庫瑪之後)
        for ev in undercover.update(state, gamedata):
            if ev["kind"] == "exposed":
                bname = gamedata.factions.get(ev["cover_guild"], {}).get("name", ev["cover_guild"])
                ui.message(f"風聲走漏 —— 你在{bname}的掩護身分敗露,潛入任務功虧一簣,自此與他們不共戴天。",
                           style="bold red")

        # 疾病(R53):惡化 / DoT 扣血(掛在斯庫瑪之後)
        for ev in diseases.update(state, gamedata):
            if ev["kind"] == "dot":
                ui.message(f"病灶在你體內潰爛 —— 你流失了 {ev['total']} 點生命(病痛不止,該求治了)。",
                           style="red")
            elif ev["kind"] == "worsen":
                ui.message("拖著未治的病,你的身子一日壞過一日 —— 症狀加重了。", style="yellow")

        # 限時增益藥水(R30)→ 實用/幻術魔法限時自我增益(R104)到期:報「藥力散去 / 法術消退」(掛在斯庫瑪之後;休息時間線共用同一個 helper)
        _expire_timed_effects(state, gamedata)

        # 九神祝福(R107)+ 聖物戒律(R108):祝福到期 / 破戒自動卸下 / 邊緣警告(掛在 spellfx 之後)
        for ev in divines.update(state, gamedata):
            if ev["kind"] == "blessing_expire":
                ui.message(f"{ev['name']}的神恩餘暉散去 —— 祝福離你而去。", style="grey70")
            elif ev["kind"] == "relic_shed":
                if ev["reason"] == "curse":
                    ui.message("聖輝驟然灼燙 —— 十字軍聖物拒斥你被詛咒的血脈,自你身上褪落。"
                               "解除詛咒之前,它們不會再認你。", style="bold red")
                else:
                    ui.message("你的罪行玷污了聖物 —— 十字軍聖物黯然離你而去。"
                               "重走朝聖之路洗淨惡名,方能再披聖裝。", style="bold red")
            elif ev["kind"] == "relic_warning":
                ui.message("「當心!眾神已記下你的罪行 —— 莫再沉淪,否則你將不配執持十字軍聖物。」",
                           style="yellow")

        # 狼人化:潛伏轉化 / 獸形過期變回(掛在斯庫瑪之後)
        for ev in lycanthropy.update(state, gamedata):
            if ev["kind"] == "turn":
                ui.rule("獸血甦醒")
                ui.message("月升之夜,你的骨骼錯裂、皮肉迸張 —— 狼人之血自此在你體內奔流。"
                           "從今往後,你能化身嗜血巨狼,直到詛咒解除。", style="bold red")
                ui.message("……血液裡躁動著歸屬的渴望:瓦倫森林綠影林深處,一支獵群在血月下嚎叫,等你同窩。",
                           style="grey70")
            elif ev["kind"] == "revert":
                ui.message("獸形的狂暴退去,你重歸人形 —— 筋疲力盡,四肢仍因方才的撕咬而顫抖。",
                           style="magenta")

        # 房產「精神飽滿」:依到期刷新現行快取(progression.use_skill 讀;過期則本圈起 xp 回中性)
        housing.refresh_well_rested(state.player, state.time.absolute_hours())

        # 超重(R232):剛超過上限 / 容量被動下降(羽落術到期、下坐騎、疾病)時當下報一次(撿戰利品後的下一圈也會報)
        _warn_overload(state, gamedata)
        _warn_lapse(state, gamedata)   # 超重修正:限時負重加成(羽落術 / 飽食)快到期而到期後會超重 → 先預警

        # 陣營大事件(動態政局):authored 時間軸觸發城邦易幟,廣播天下大勢
        for ev in worldstate.update(state, gamedata):
            ui.rule("天下大勢")
            ui.message(ev["news"], style="bold magenta")

        # 常態世界脈動(動態新聞層):主線後世界不靜默,持續廣播在地新聞;部分聚光某省可重複委託一段時間。
        # 別於 worldstate「天下大勢」(政權劇變):脈動是常態餘響,以「四方傳聞」橫幅 + 別色區隔。
        for ev in worldpulse.update(state, gamedata):
            _announce_pulse(ev, gamedata)
        # 地城再滋擾傳聞(R111):本省已清地城被重踞 → 一次性播報(session 暫態去重,每輪至多一報)
        for msg in dungeon.reinfest_notices(state.player, gamedata, state.time.absolute_hours(), _reinfest_seen):
            ui.message(msg, style="cyan")
        # 藥草園熟成提示(R114 F6):身處自有房產且藥圃成熟 → 一次性提示(免進房產選單才知)
        _garden_msg = housing.garden_ready_notice(state.player, gamedata, state.time.absolute_hours(), _garden_seen)
        if _garden_msg:
            ui.message(_garden_msg, style="green")

        # 湮滅之門逐門開合:所在地若已不可見(如殺達貢、危機落幕後死亡之地崩合),拋回最近的城
        if not world.is_visible(state.player, gamedata, state.player.location_id):
            _dest = world.relocate_target(state.player, gamedata)
            state.player.location_id = _dest
            ui.message(f"身後的裂隙轟然崩合 —— 你被拋回{gamedata.location(_dest)['name']}。", style="yellow")

        # AI 陣營自走戰爭(階段五):NPC 互吞中立/互翻彼此城 + 反攻你的領地(在 tick_tax 前 → 本圈即結算失守)
        for ev in aiwar.update(state, gamedata):
            if ev["kind"] == "flip":
                ui.rule("天下大勢")
                ui.message(ev["news"], style="bold magenta")
            elif ev["kind"] == "raid":
                cname = gamedata.location(ev["loc"])["name"]
                ui.message(f"⚠ {politics.cause_name(ev['by'])}兵臨你的「{cname}」,守軍僅 {ev['garrison']} —— 速回防,"
                           f"否則城邦將失守!", style="bold red")

        # 軍餉結算(招兵買馬階段二):週期扣餉,付不出 → 逃兵
        for ev in warband.tick_upkeep(state):
            if ev["kind"] == "paid":
                ui.message(f"你發放了軍餉 —— 餉銀 {ev['wage']} 金,{ev['soldiers']} 名士兵士氣高昂。",
                           style="grey70")
            elif ev["kind"] == "desert":
                ui.message(f"軍餉短缺,{ev['deserters']} 名士兵憤而離營(餘 {ev['soldiers']} 名)。",
                           style="red")

        # 領地稅收結算(城戰階段三):居民稅 − 駐軍維護;民心浮動則稅斷、潰散則城叛
        for ev in politics.tick_tax(state, gamedata):
            cname = gamedata.location(ev["loc"])["name"]
            if ev["kind"] == "revolt":
                ui.message(f"⚠ 駐軍潰散,「{cname}」民變四起,城邦就此叛離你的掌握!", style="bold red")
            elif ev["kind"] == "tax":
                if ev["unrest"]:
                    ui.message(f"「{cname}」民心浮動,稅收中斷 —— 仍須付駐軍維護 {ev['maint']} 金"
                               f"(駐軍僅 {ev['garrison']},須回防!)。", style="red")
                else:
                    ui.message(f"領地稅收:「{cname}」入庫 {ev['tax']} 金(扣駐軍維護 {ev['maint']} → "
                               f"淨 {ev['net']:+d})。", style="grey70")

        # 具名地標:首次身處某地 → 一次性「發現」(統一在此觸發 → 起始城/旅行抵達/任意當前地皆涵蓋)
        _try_discover(state, gamedata, state.player.location_id)

        # 技能里程碑 v2:達門檻的待決二選一,在安全互動點(回城迴圈頂)呈現 —— 絕不在戰鬥中
        _drain_mastery_choices(state, gamedata)

        # 成就首達通知(R55):本圈新達成的成就 → 一次性「榮譽印記」(去重靠 session 暫態 _ach_seen)
        for ev in achievements.update(state, gamedata, _ach_seen):
            ui.rule("榮譽印記")
            ui.message(f"★ 成就達成:「{ev['name']}」—— {ev['desc']}", style="bold yellow")

        # R124 試煉門檻觸發指引:本圈新夠格的試煉族 → 一次性指路(去重靠 session 暫態 _trial_hinted)
        for ev in trials.update(state, gamedata, _trial_hinted):
            ui.rule("傳聞")
            ui.message(f"◈ {ev}", style="cyan")

        ui.rule()
        ui.status_line(state, gamedata)
        brief = state.player.location_id == last_hub_loc   # 同地點重複回合 → 麵包屑(不重畫整張地點卡)
        ui.location_panel(state.player, gamedata, brief=brief)
        last_hub_loc = state.player.location_id
        loc = world.current_location(state.player, gamedata)
        services = loc.get("services", [])

        player = state.player
        # 世人拒於門外:高階吸血鬼,或在城鎮中仍處獸形的狼人(獸形入城經計時 carryover)
        beast_in_town = lycanthropy.is_beast(player, state) and loc["type"] in ("town", "city")
        shunned = (vampirism.is_shunned(player, state)
                   and not vampirism.is_disguised(player, gamedata)) or beast_in_town   # 偽裝入城 → 不被拒於門外(R56)
        # --- 冒險 ---
        adventure: list = []
        if loc["type"] == "dungeon":
            adventure.append(("dungeon", "深入地城 ⚔"))
        if loc.get("danger", 0) > 0 and loc["type"] != "dungeon" and not loc.get("lair") and not loc.get("refuge"):
            adventure.append(("explore", "探索狩獵 ⚔"))
        # 戴德拉神殿:在此地祭壇供奉祈願,接取該親王的試煉任務(R45;達門檻才現任務)。
        if loc.get("shrine"):
            adventure.append(("shrine", "🕯 供奉祈願"))
        # 九神祭壇(R107):祈禱受福(單槽限時祝福·德行閘)+ 朝聖之路贖罪。
        if loc.get("divine"):
            adventure.append(("divine_altar", "⛪ 九神祭壇"))
        # R51:詛咒巢穴(吸血鬼隱穴 / 狼人巢穴)——唯對應詛咒者得入,凡人只見沉寂。
        if _player_is_lair_kin(player, loc):
            adventure.append(("lair", "🦇 進入血族地窖" if loc["lair"] == "vampire" else "🐺 進入獵群巢穴"))
        # R84:亡命徒藏身處 —— 唯通緝者/亡命徒得入(衛兵不擾的安全區),良民只見沉寂。
        if loc.get("refuge") and crime.is_outlaw(player):
            adventure.append(("refuge", "🗡 潛入藏身處"))
        # R229 商會網路(交易 100):非商店地點(野外 / 地城出口)可託腳夫就地賣貨;通緝中腳夫不接(同 R226 封店)
        if mastery.has_trade_network(player, gamedata) and not world.is_shop_location(gamedata, player.location_id):
            _refused = crime.shop_refuses(player, crime.province_of(player, gamedata))
            adventure.append(("porter", "託腳夫賣貨 🧳" + ("(通緝中,腳夫不接)" if _refused else "")))
        adventure.append(("travel", "旅行"))
        adventure.append(("map", "世界地圖"))
        # --- 城區(分區域:市集區 / 公會區 / 廣場)---
        if beast_in_town:
            ui.message("一頭嗜血巨狼闖入城中,人們驚恐奔逃、店門緊閉 —— 獸形之軀無從與人交易,"
                       "待變回人形再來吧。", style="red")
        elif shunned:
            ui.message("世人察覺了你的真面目,紛紛走避 —— 高階吸血鬼無法與人交易,先進食壓下飢渴吧。",
                       style="red")
        market: list = []     # 市集區:商業
        guilds: list = []     # 公會區:各公會分部 / 聖所
        plaza: list = []      # 廣場:旅店 / 訓練 / 告示 / 攀談 / 進食
        _wanted_here = crime.bounty(player, crime.province_of(player, gamedata))     # R226 通緝中的當地賞金
        if "merchant" in services and not shunned:
            market.append(("shop", "商店 🚫(通緝中,店家拒絕服務)" if crime.shop_refuses(player, crime.province_of(player, gamedata))
                           else "商店"))
        if "armorer" in services:
            market.append(("craft", "鍛造工坊 🛠"))
            market.append(("temper", "淬鍊強化 ⚒"))
            market.append(("meltdown", "回爐熔解 ♻(成品→材料)"))
        if gamedata.has_stable(player.location_id) and not shunned:
            market.append(("stable", "馬廄 🐎(坐騎 · 長槍)"))
        if "mages_guild" in services:
            guilds.append(("guild_mages", "法師公會"))   # 學習法術 + 入會/任務,進子選單
        if "fighters_guild" in services:
            guilds.append(("fg_hall", "戰士公會"))
        if "companions" in services:
            guilds.append(("cmp_hall", "戰友團 🐺"))
        if "thieves_guild" in services:
            guilds.append(("tg_hall", "盜賊公會"))
        # 黑暗兄弟會聖所:唯有入會者才知其所在(血債招募後解鎖)
        if "dark_brotherhood" in services and brotherhood.is_member(player):
            guilds.append(("db_hall", "黑暗兄弟會聖所 🗡"))
        # 神話黎明聖堂:唯有「凱瓦奇陷落」大事件後,信徒才自陰影中現身
        if ("mythic_dawn" in services
                and politics.DAEDRIC_UNLOCK_EVENT in getattr(player, "world_events_fired", [])):
            guilds.append(("md_hall", "神話黎明 🔥"))
        # 九聖小修道院:同一場湮滅危機後,沉寂的聖團於安維爾重新集結
        if ("knights_nine" in services
                and politics.DAEDRIC_UNLOCK_EVENT in getattr(player, "world_events_fired", [])):
            guilds.append(("kn_hall", "九神騎士團 ⚜"))
        if _wanted_here > 0 and loc["type"] in ("town", "city") and not beast_in_town:   # R226:就地清賞金的出口(沿用盤查選單)
            plaza.append(("surrender", f"⚖ 向衛兵自首 / 繳罰金(賞金 {_wanted_here})"))
        if player.is_vampire and loc["type"] in ("town", "city"):
            plaza.append(("feed", "🩸 吸血進食(獵取活人,重置飢餓)"))
        if skooma.is_addicted(player) and loc["type"] in ("town", "city") and not shunned:
            plaza.append(("skooma_cure", "🌙 尋訪療者,求解月糖之癮"))
        if lycanthropy.is_werewolf(player) and loc["type"] in ("town", "city") and not shunned:
            plaza.append(("werewolf_cure", "🐺 尋訪獵巫女巫,求解獸血之咒"))
        if (loc["type"] in ("town", "city") and not shunned
                and (diseases.has_any(player) or vampirism.is_infected(player)
                     or lycanthropy.is_infected(player))):
            plaza.append(("disease_cure", "🩹 尋訪神殿療者(淨化疾病)"))
        if (gamedata.house_at(player.location_id) or housing.owns(player, player.location_id)) and not shunned:
            owned = housing.owns(player, player.location_id)
            plaza.append(("house", "🏠 我的房產" if owned else "🏠 房產仲介(置產)"))
        if "inn" in services and not shunned:
            plaza.append(("inn_rest", f"🛏 宿一晚({INN_REST_FEE} 金,完全回復)"))   # R114C:過夜直達(9 成情境只過夜,免進旅店選單再退)
            plaza.append(("inn", "旅店(用餐 / 雇用 / 解散傭兵)"))
        if "trainer" in services and not shunned:
            plaza.append(("trainer", "訓練師"))
        if "task_board" in services:
            # R114 F7:告示板標可接委託數(含主線/在地聚光),免投機進退查看
            _bn = len(quests.available_quests(player, gamedata, "main")) + len(
                [q for q in quests.available_quests(player, gamedata, "board",
                                                    province=loc["province"], day=worldpulse.day_index(state),
                                                    now=state.time.absolute_hours())
                 if not q.startswith(("ucomm_", "scomm_", "cint_"))])
            plaza.append(("board", f"告示板（{_bn}）" if _bn else "告示板"))
        if _living_npcs_at(state, gamedata) and not shunned:
            plaza.append(("talk", "與人攀談"))
        court: list = []     # 領主區:謁見領主(Phase 1);後續加委託/效忠/外交
        if gamedata.ruler_at(player.location_id) and loc["type"] in ("city", "town") and not shunned:
            court.append(("court", "謁見領主"))
        # 只列出有內容的城區;頂層只顯示區域入口(進入後才見區內服務)
        districts = []
        if market:
            districts.append(("_market", "市集區 🛒", market))
        if guilds:
            districts.append(("_guilds", "公會區 ⚜", guilds))
        if plaza:
            districts.append(("_plaza", "廣場 🏛", plaza))
        if court:
            districts.append(("_court", "領主區 👑", court))
        city_group = [(k, lbl) for k, lbl, _ in districts]
        # --- 施法與製作 ---
        craft: list = []
        if player.spells:
            craft.append(("cast", "施法增益"))
        if powers.usable_in(player, state, gamedata, "utility"):
            _pid = powers.power_id(player, gamedata)
            if _pid == "beast_form":     # R50:狼人平時(野外/城鎮)可主動獸化(滿月免冷卻)
                craft.append(("power", "🐺 獸化變身(化身嗜血巨狼)"))
            else:
                craft.append(("power", f"星座之力({powers.power_def(_pid)['name']})"))
        if lycanthropy.is_beast(player, state):   # R50:獸形中可主動變回人形(力竭代價)
            craft.append(("revert_human", "🧍 變回人形(力竭)"))
        craft.append(("alchemy", "煉金"))
        if any(gamedata.item(s["id"]).get("kind") == "poison" for s in player.inventory):
            craft.append(("coat", "塗毒"))
        if enchanting.filled_soul_gems(player, gamedata):
            craft.append(("enchant", "附魔"))
            if enchanting.chargeable_weapons(player, gamedata):
                craft.append(("recharge", "附魔充能"))
        # --- 角色與物品 ---
        character: list = [("quests", "任務日誌"), ("inventory", "背包"),
                           ("practice", "練習技能"), ("rest", "原地休息"), ("sheet", "角色卡"),
                           ("guide", "指南/圖鑑 📖")]
        if mastery.has_trade_network(player, gamedata):  # R229 商會網路 → 行情簿(查十省行情,隨處可看)
            character.insert(2, ("market_book", "行情簿 📒"))
        if player.companions:                            # 有同伴 → 隊伍管理(檢視 HP/羈絆/解散)
            character.insert(0, ("party", "隊伍 ⚔"))
        if politics.held_tax_cities(player, gamedata):   # 有親手攻下的城 → 領地總覽(階段四)
            character.insert(0, ("territory", "領地總覽 🏰"))
        if warband.is_warlord(player, gamedata):     # 領主/首領 → 招兵買馬(整軍經武)
            character.insert(0, ("warband", "整軍經武 ⚑"))
        if player.can_level_up():
            character.insert(0, ("levelup", "★ 升級"))
        # --- 系統 ---
        system = [("save", "存檔"), ("retire", "隱退江湖"), ("quit", "回主選單")]
        goto_keys = ["go:" + dest for dest, _h in world.travel_options(player, gamedata)]   # 地點卡出口可點旅行

        # R114C:上圈剛在某城區辦完事且未死 → 這圈直接回該區子選單(連逛,免回 hub 頂重進);
        # 該區這圈已無服務(如變獸形/被排斥致市集消失)或按返回 → 回 hub 頂。
        if _stay_district is not None:
            _dist = next((d for d in districts if d[0] == _stay_district), None)
            _stay_district = None
            if _dist is None:
                continue
            choice = ui.menu(_dist[1], _dist[2], allow_back=True)
            if choice is None:
                continue
        else:
            choice = ui.grouped_menu("要做什麼?", [
                ("冒險", adventure), ("城區", city_group),
                ("製作", craft), ("人物", character), ("系統", system),
            ], extra_keys=goto_keys, cta_keys=["levelup"])
            # 選了某個城區 → 進入該區的子選單挑實際服務(返回則回到 hub)
            _dist = next((d for d in districts if d[0] == choice), None)
            if _dist:
                choice = ui.menu(_dist[1], _dist[2], allow_back=True)
                if choice is None:
                    continue
        died = None
        if choice.startswith("go:"):                 # 地點卡出口直接旅行(web 可點 chip)
            died = _travel_to(state, gamedata, choice[3:])
        elif choice == "map":
            died = action_map(state, gamedata)
        elif choice == "dungeon":
            died = action_dungeon(state, gamedata)
            state.player._dungeon_curse = {}         # R121 念力球反噬僅地城限:離場即清(暫態·不入檔·防滲出;唯一呼叫端)
            ui.status_line(state, gamedata)          # 出地城即重設 HUD(清掉召喚物列,免里程碑選擇彈窗殘留)
        elif choice == "explore":
            died = action_explore(state, gamedata)
        elif choice == "shrine":
            action_shrine(state, gamedata)
        elif choice == "divine_altar":
            action_divine_altar(state, gamedata)
        elif choice == "lair":
            died = action_lair(state, gamedata)
        elif choice == "refuge":
            action_refuge(state, gamedata)
        elif choice == "travel":
            died = action_travel(state, gamedata)
        elif choice == "porter":
            action_porter(state, gamedata)
        elif choice == "market_book":
            action_market_book(state, gamedata)
        elif choice == "shop":
            died = action_shop(state, gamedata)          # R226:行竊失手反抗衛兵可能身亡
        elif choice == "surrender":
            died = action_surrender(state, gamedata)
        elif choice == "inn":
            action_inn(state, gamedata)
        elif choice == "inn_rest":
            _inn_rest(state, gamedata)
        elif choice == "stable":
            action_stable(state, gamedata)
        elif choice == "house":
            action_house(state, gamedata)
        elif choice == "feed":
            action_feed(state, gamedata)
        elif choice == "skooma_cure":
            action_skooma_cure(state, gamedata)
        elif choice == "werewolf_cure":
            action_werewolf_cure(state, gamedata)
        elif choice == "disease_cure":
            action_disease_cure(state, gamedata)
        elif choice == "trainer":
            action_trainer(state, gamedata)
        elif choice == "court":
            died = action_court(state, gamedata)
        elif choice == "guild_mages":
            mg_opts = [("spells", "學習法術"), ("mg_hall", "公會事務(入會 / 任務)")]
            if loc.get("arcane_trials"):                 # R-arcane:奧術試煉引路人(終極法術試煉發起點)
                mg_opts.append(("arcane", "🔥 奧術試煉的引路人"))
            if loc.get("holy_trials"):                   # R122 聖騎士:破曉試煉引路人(終極聖光試煉發起點)
                mg_opts.append(("holy", "☀️ 破曉試煉的引路人"))
            if ("raise_thrall" in loc.get("spell_stock", [])       # R106C 召喚重鎮死靈祭壇(限死靈經濟已解鎖·召喚 25 里程碑)
                    and mastery.has_soul_economy(player, gamedata)):
                mg_opts.append(("necro", "💀 死靈祭壇(靈魂 token 升級)"))
            if player.is_vampire:
                mg_opts.append(("cure", "✦ 探詢血咒的解法"))
            sub = ui.menu("法師公會", mg_opts, allow_back=True)
            if sub == "spells":
                action_spell_vendor(state, gamedata)
            elif sub == "mg_hall":
                action_guild_hall(state, gamedata, "mages_guild")
            elif sub == "arcane":
                action_arcane_trials(state, gamedata)
            elif sub == "holy":
                action_holy_trials(state, gamedata)
            elif sub == "necro":
                action_necromancy_altar(state, gamedata)
            elif sub == "cure":
                action_vampire_cure(state, gamedata)
        elif choice == "fg_hall":
            action_guild_hall(state, gamedata, "fighters_guild")
        elif choice == "cmp_hall":
            action_guild_hall(state, gamedata, "companions")
        elif choice == "tg_hall":
            action_guild_hall(state, gamedata, "thieves_guild")
        elif choice == "db_hall":
            died = action_sanctuary(state, gamedata)
        elif choice == "md_hall":
            died = action_mythic_dawn(state, gamedata)
        elif choice == "kn_hall":
            died = action_knights_hall(state, gamedata)
        elif choice == "board":
            action_board(state, gamedata)
        elif choice == "talk":
            died = action_talk(state, gamedata)
        elif choice == "quests":
            action_quest_log(state, gamedata)
        elif choice == "craft":
            action_craft(state, gamedata)
        elif choice == "temper":
            action_temper(state, gamedata)
        elif choice == "meltdown":
            action_meltdown(state, gamedata)
        elif choice == "cast":
            action_cast_self(state, gamedata)
        elif choice == "power":
            action_use_power(state, gamedata)
            # R50:若剛在城鎮中主動獸化 → 鬧市現巨狼,衛兵圍捕
            if lycanthropy.is_beast(player, state):
                died = _curse_manhunt(state, gamedata)
        elif choice == "revert_human":
            lycanthropy.revert(player, state, gamedata)
            ui.message("你的骨骼重新歸位、獸性褪去 —— 你變回了人形,精疲力竭。", style="grey70")
        elif choice == "alchemy":
            action_alchemy(state, gamedata)
        elif choice == "coat":
            action_coat_weapon(state, gamedata)
        elif choice == "enchant":
            action_enchant(state, gamedata)
        elif choice == "recharge":
            action_recharge_enchant(state, gamedata)
        elif choice == "inventory":
            action_inventory(state, gamedata)
        elif choice == "practice":
            action_practice(state, gamedata)
        elif choice == "warband":
            action_warband(state, gamedata)
        elif choice == "party":
            action_party(state, gamedata)
        elif choice == "territory":
            action_territory(state, gamedata)
        elif choice == "rest":
            died = action_rest(state, gamedata)
        elif choice == "sheet":
            action_character_sheet(state, gamedata)
        elif choice == "guide":
            action_codex(state, gamedata)
        elif choice == "levelup":
            action_level_up(state, gamedata)
        elif choice == "save":
            action_save(state)
        elif choice == "retire":
            if ui.confirm("確定就此封劍隱退、結束這趟冒險?"):
                end_run(state, gamedata, "retire")
                return
        elif choice == "quit":
            if ui.confirm("離開這趟冒險、回到主選單?(未存檔的進度會遺失)"):
                if ui.confirm("離開前要存檔嗎?"):
                    action_save(state)
                return

        # R114C:剛辦完的是城區服務且未觸發死亡 → 記住該區,下圈直接回其子選單(連逛)
        if _dist is not None and not died:
            _stay_district = _dist[0]

        if died == "dead":
            end_run(state, gamedata, "death")
            return


def _rel_time(mtime: float) -> str:
    """存檔「上次遊玩」相對時間(名冊顯示用;純顯示·非遊戲狀態)。"""
    import time as _t
    if not mtime:
        return "—"
    d = _t.time() - mtime
    if d < 0:
        return "剛剛"
    if d < 60:
        return "剛剛"
    if d < 3600:
        return f"{int(d // 60)} 分鐘前"
    if d < 86400:
        return f"{int(d // 3600)} 小時前"
    if d < 86400 * 30:
        return f"{int(d // 86400)} 天前"
    return _t.strftime("%Y-%m-%d", _t.localtime(mtime))


def _slot_label(m: dict) -> str:
    if m.get("corrupt"):
        return f"⚠ 槽 {m['slot']} · (毀損存檔 —— 可刪除)"
    day = f" · 第{m['day']}日" if m.get("day") else ""
    return (f"▶ {m['name']} · Lv.{m['level']} · {m['province']} · {m['mode_cn']}"
            f"{day} · {_rel_time(m['mtime'])}")


def _create_new_game(gamedata: GameData):
    """新角色:選模式 / 世界種子 / 建角 → GameState;不動槽位(呼叫端配槽 + 初次存檔)。"""
    mode = ui.menu("選擇遊戲模式", [
        ("adventure", "冒險模式 —— 死亡可讀檔重來,適合悠閒探索"),
        ("legend", "傳奇模式 —— 永久死亡(roguelike),一條命定生死"),
    ])
    seed = make_seed(ui.ask_text("世界種子(留空=隨機;可輸入數字或任意文字)", default=""))
    char = create_character(gamedata, RNG(seed))
    state = GameState(player=char, rng=RNG(seed), game_mode=mode)
    ui.character_sheet(char, gamedata)
    ui.message(f"世界種子:{seed}（記下它,即可重玩同一個世界與命運)", style="grey70")
    # R125 新手指引:深沙盒(做什麼練什麼、22 技能、六大魔法),把指南入口講給第一次玩的人
    ui.message("💡 上手提示:做什麼就練什麼(learn-by-doing)。人物選單裡的「指南/圖鑑 📖」"
               "有各系統的玩法說明 —— 迷路或不確定下一步時,回城翻它。", style="cyan")
    return state


def _delete_save_flow(roster: list) -> None:
    """刪除存檔:列名冊挑一個 → 確認(不可恢復)→ 刪。"""
    opts = [(f"del:{m['slot']}",
             f"槽 {m['slot']} · " + ("(毀損存檔)" if m.get("corrupt") else f"{m['name']} Lv.{m['level']}"))
            for m in roster]
    pick = ui.menu("刪除哪個存檔?(不可恢復)", opts, allow_back=True)
    if pick is None:
        return
    n = int(pick.split(":")[1])
    m = next((x for x in roster if x["slot"] == n), {})
    who = "" if m.get("corrupt") else f"「{m.get('name', '')}」"
    if ui.confirm(f"確定永久刪除槽 {n} {who}?此操作不可恢復。"):
        saves.delete_slot(n)
        ui.message(f"已刪除槽 {n}。", style="grey70")


def main() -> None:
    global _onset_hinted, _active_save
    gamedata = get_gamedata()
    ui.banner()
    saves.migrate_legacy()        # 一次性:舊單一 save.json → 槽位1(既有玩家存檔自動入名冊)

    while True:   # 主選單迴圈:一趟冒險(死亡/隱退/離開)結束後回到這裡
        ui.clear_hud()            # web:回到主選單時清掉前一局殘留的常駐 HUD
        roster = saves.roster(gamedata)
        full = saves.next_free_slot() is None
        opts = [(f"slot:{m['slot']}", _slot_label(m)) for m in roster]
        if not full:
            opts.append(("new", "＋ 新角色"))          # 滿槽時不顯(免選了才彈回;審查 nit)
        if roster:
            opts.append(("delete", "🗑 刪除存檔(騰出空槽)" if full else "🗑 刪除存檔"))
        if hall.has_entries():
            opts.append(("hall", "🏛 名人堂 · 往昔英雄"))   # R160:走完一生的角色留名(依傳奇分數)
        opts.append(("quit", "離開遊戲"))
        choice = ui.menu("主選單 —— 角色名冊", opts)

        if choice == "quit":
            ui.message("再會,旅人。", style="yellow")
            return
        if choice == "delete":
            _delete_save_flow(roster)
            continue
        if choice == "hall":
            ui.hall_screen(hall.load_entries())
            ui.menu("名人堂", [("__back__", "返回主選單")])   # 唯讀面板 → 一鍵返回(比照 codex 面板流)
            continue
        if choice.startswith("slot:"):                # 繼續某角色
            n = int(choice.split(":")[1])
            try:
                state = GameState.load(saves.slot_path(n))
            except Exception:
                ui.message("這個存檔無法讀取(可能已毀損)。可用『刪除存檔』移除它。", style="red")
                continue
            _active_save = saves.slot_path(n)
            ui.message(f"歡迎回來,{state.player.name}。", style="green")
        else:                                          # new:建新角色進空槽(不覆蓋既有)
            n = saves.next_free_slot()
            if n is None:                              # 防呆(滿槽時「新角色」已不顯,理論上不達)
                ui.message("存檔槽位已滿 —— 請先刪除一個角色再建新角。", style="yellow")
                continue
            state = _create_new_game(gamedata)
            _active_save = saves.slot_path(n)
            state.save(_active_save)                   # 初次存檔 → 名冊立即可見·免未存即遺失新角
            _intro_quest_briefing(state, gamedata)     # 起手任務首入提示(我為何在這)

        try:
            game_loop(state, gamedata)
        finally:
            _onset_hinted = None   # 本趟冒險結束(死亡/隱退/離開/例外)→ 復位;維持「game_loop 外=None → _hint_once no-op」不變式


if __name__ == "__main__":
    main()
