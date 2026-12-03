"""R231 階段 3:旅店用餐與「飽食」—— 單槽限時增益(只管休息品質;不補血、不致死、戰鬥中不能吃)。

規格(使用者「照建議」2026-11-30;數字依據 = `sim_camp.py meal` 量測):
  ‧ 只在旅店點餐。菜單 = 通用菜 + 本省名菜(資料 `data/meals.json`)。菜不是物品 → 不進商店目錄、不能賣、不佔負重、不能丟。
  ‧ 單槽:`char.meal = {"id", "expires_at"}`(絕對遊戲小時;{} = 無)。新菜整包取代舊菜(同一道 = 刷新,不算取代)。
  ‧ 飽食 = 吃完 MEAL_HOURS 小時內,休息回復 ×REST_MULT(體力 / 生命 / 法力)。**時間感知**:休息的小時只有落在窗口內的部分才加成
    (`boosted_hours`);預覽與實擲同走 `main.rest_outcome(..., now)`。旅店過夜本來就完全回復 → 飽食只在野外 / 短休有感。
  ‧ 附帶(每道至多一個,全在非戰鬥路徑):腳程(`world.travel_factor`)/ 休息法力回復(`main.rest_outcome`)/ 抗疾病(`magic.entity_resist` 的 disease 鍵;疊到總疾病抗 RESIST_CAP = 90 為止,不跨進免疫)/
    負重(超重修正;`inventory.max_weight_parts` 的 meal 項,飽食期間負重上限 +N)。
    ⚠ 刻意不給屬性 / 技能 —— 屬性 personality(魅力)經 `attr()` 會同時流進議價 / 幻術威力 / 安撫。
    負重:R231 當時沒有超重懲罰,所以刻意不給;R232 補上超重懲罰後,2026-12-03 的超重修正(使用者「②加」)加回。限時加成到期後可能讓人突然超重 →
    到期前 `encumbrance.EXPIRY_WARN_HOURS` 小時內由 `encumbrance.lapse_outlook` / `main._warn_lapse` 預警(與羽落術同一套)。
  ‧ 吸血鬼與獸形不能吃(`cannot_eat`);其餘職業 / 種族不限。

讀取端(`travel_bonus` / `resist` / `rest_magicka_extra` / `carry_bonus`)與 divines 同模式:不查到期,剔除交每圈的 `update`(`main._expire_timed_effects`);
只有休息這個「長動作」自己用 `now` 做時間感知。無飽食 = 全部回 0 / {} → 呼叫端逐位元組同舊。
零依賴其他系統(模組頂端不 import 任何 systems,免循環);吸血鬼判斷在函式內區域 import。
"""
from __future__ import annotations

MEAL_HOURS = 24      # 飽食持續遊戲小時(吃完那一刻起算)
REST_MULT = 1.5      # 飽食期間休息回復倍率(體力 / 生命 / 法力一起)
EAT_HOURS = 1        # 用餐耗時(遊戲小時)
RESIST_CAP = 90      # 抗性附帶「最多把該鍵推到這裡」(對抗審查後使用者拍板 (b):疾病抗本來 75 的種族吃了不跨進免疫;原本就 ≥ 此值的來源不被拉低)


# --- 資料存取 -----------------------------------------------------------------------
def _data(gamedata) -> dict:
    d = getattr(gamedata, "meals", None)
    return d if isinstance(d, dict) else {}


def catalog(gamedata) -> dict:
    """{meal_id: {name, tier, flavor?, province?, desc}}(JSON 順序 = 菜單順序:乾糧 → 熟食 → 名菜)。"""
    return _data(gamedata).get("meals", {})


def name(gamedata, meal_id: str) -> str:
    return catalog(gamedata)[meal_id]["name"]


def desc(gamedata, meal_id: str) -> str:
    return catalog(gamedata)[meal_id]["desc"]


def tier_label(gamedata, meal_id: str) -> str:
    """乾糧 / 熟食 / 名菜(JSON `tiers[階層].label`;選單標籤用)。"""
    return _data(gamedata)["tiers"][catalog(gamedata)[meal_id]["tier"]]["label"]


def price(gamedata, meal_id: str) -> int:
    """單一出處:選單標籤、扣款、可負擔判斷共用。價 = 階層價(JSON `tiers`)。"""
    return int(_data(gamedata)["tiers"][catalog(gamedata)[meal_id]["tier"]]["price"])


def flavor(gamedata, meal_id: str):
    """(種類, 數值) 或 None(乾糧沒有附帶)。數值 = JSON `flavors[種類].values[階層]`。"""
    m = catalog(gamedata).get(meal_id)
    if not m or not m.get("flavor"):
        return None
    return m["flavor"], _data(gamedata)["flavors"][m["flavor"]]["values"][m["tier"]]


def menu(gamedata, location_id: str) -> list[str]:
    """該地旅店的菜單:通用菜(不限省)+ 本省名菜。非旅店地點不呼叫(選單只在旅店出現)。"""
    prov = (gamedata.world["locations"].get(location_id) or {}).get("province")
    return [mid for mid, m in catalog(gamedata).items() if m.get("province") in (None, prov)]


# --- 槽位 ---------------------------------------------------------------------------
def _valid(m) -> bool:
    return (isinstance(m, dict) and isinstance(m.get("id"), str)
            and isinstance(m.get("expires_at"), int) and not isinstance(m.get("expires_at"), bool))


def current(char, gamedata):
    """槽內的菜(不查到期;壞值 / 已不存在的菜 → None)。讀取端用。"""
    m = getattr(char, "meal", None)
    if not _valid(m) or m["id"] not in catalog(gamedata):
        return None
    return m


def active(char, gamedata, now: int):
    """槽內的菜且尚未到期;否則 None。"""
    m = current(char, gamedata)
    return m if m is not None and m["expires_at"] > now else None


def boost_left(char, gamedata, now: int) -> int:
    """飽食窗口還剩幾小時(沒吃 / 已過期 = 0)。"""
    m = active(char, gamedata, now)
    return m["expires_at"] - now if m else 0


# --- 效果 ---------------------------------------------------------------------------
def boosted_hours(hours, boost, extra: float = 0.0):
    """休息「等效時數」:窗口內的小時 ×(REST_MULT + extra),窗口外 ×1。extra = 法力回復附帶(只給法力用)。"""
    return hours + (REST_MULT - 1 + extra) * min(hours, boost)


def _current_flavor(char, gamedata):
    """槽內那道菜的 (種類, 數值);沒吃 / 乾糧 = None。三個讀取端共用(不查到期:剔除交每圈 update)。"""
    m = current(char, gamedata)
    return flavor(gamedata, m["id"]) if m else None


def rest_magicka_extra(char, gamedata) -> float:
    """法力回復附帶:休息法力的倍率在 REST_MULT 之上再加這個數(無 = 0.0)。"""
    fl = _current_flavor(char, gamedata)
    return float(fl[1]) if fl and fl[0] == "magicka" else 0.0


def travel_bonus(char, gamedata) -> float:
    """旅行耗時係數的減項(`world.travel_factor` 最後一項;無 = 0.0,減 0.0 逐位元組同舊)。"""
    fl = _current_flavor(char, gamedata)
    return float(fl[1]) if fl and fl[0] == "travel" else 0.0


def resist(char, gamedata) -> dict:
    """`magic.entity_resist` 玩家分支疊加的一層(只有 disease 鍵;無 = {})。"""
    fl = _current_flavor(char, gamedata)
    return {"disease": fl[1]} if fl and fl[0] == "disease" else {}


def carry_bonus(char, gamedata) -> int:
    """負重上限附帶(超重修正;`inventory.max_weight_parts` 的 meal 項):飽食期間負重上限 +N,無 = 0(加 0 → 逐位元組同舊)。
    與其他讀取端同模式:不查到期(剔除交每圈 `update`)。"""
    fl = _current_flavor(char, gamedata)
    return int(fl[1]) if fl and fl[0] == "carry" else 0


def _cap(base, val):
    """疊上抗性附帶後的值 = max(原值, min(原值 + 附帶, RESIST_CAP)):附帶只能把該鍵推到上限,
    原本就 ≥ 上限的來源(吸血鬼 / 狼人的免疫)不被往下拉。"""
    return max(base, min(base + val, RESIST_CAP))


def apply_resist(merged: dict, char, gamedata) -> None:
    """`magic.entity_resist` 玩家分支最後一個疾病來源:把飽食的抗性附帶疊進 `merged`(就地,受 RESIST_CAP 限制)。無飽食 = 不動。
    ⚠ 必須放在其他抗性來源之後,上限才是對「其餘來源的總和」算。"""
    for elem, val in resist(char, gamedata).items():
        merged[elem] = _cap(merged.get(elem, 0), val)


def base_disease_resist(char, gamedata):
    """玩家**不含飽食**的疾病抗性(選單 / HUD 顯示「實際增量」用;複製角色清掉飽食再問 entity_resist,不動本尊)。"""
    import copy
    from tesrpg.systems import magic
    bare = copy.copy(char)
    bare.meal = {}
    return magic.entity_resist(bare, gamedata).get("disease", 0)


# --- 顯示 ---------------------------------------------------------------------------
def effect_text(gamedata, meal_id: str, char=None) -> str:
    """一道菜的效果文字(選單 chip / HUD / 戰報共用;數字一律由常數與資料算出,不手寫)。
    給了 `char` → 抗疾病會顯示受 RESIST_CAP 影響後的「實際 +N」(預覽 = 實擲);不給 = 名目數字。"""
    parts = [f"休息回復 ×{REST_MULT:g}"]
    fl = flavor(gamedata, meal_id)
    if fl:
        kind, v = fl
        label = _data(gamedata)["flavors"][kind]["label"]      # 附帶名稱的單一出處(JSON `flavors[種類].label`)
        if kind == "travel":
            parts.append(f"{label} −{round(v * 100)}%")
        elif kind == "magicka":
            parts.append(f"{label} ×{REST_MULT + v:g}")
        elif kind == "carry":
            parts.append(f"{label} +{round(v)}")
        elif kind == "disease":
            text = f"{label} +{round(v)}"
            if char is not None:
                base = base_disease_resist(char, gamedata)
                gain = _cap(base, v) - base
                if gain < v:
                    text += f"(上限 {RESIST_CAP},實際 +{round(gain)})"
            parts.append(text)
    return " · ".join(parts)


def chips(gamedata, meal_id: str, char=None) -> list[dict]:
    """ui.menu 選項下的數值小標(R164 決策數字 chip);給了 `char` → 抗疾病顯示實際增量。"""
    out = [{"text": f"休息回復 ×{REST_MULT:g}", "tone": "green"}]
    text = effect_text(gamedata, meal_id, char).split(" · ")[1:]
    out += [{"text": t, "tone": "cyan"} for t in text]
    return out


def buff_label(char, gamedata):
    """HUD 限時增益標籤;槽內無菜 → None。"""
    m = current(char, gamedata)
    if m is None:
        return None
    return f"🍲 飽食·{name(gamedata, m['id'])}({effect_text(gamedata, m['id'], char)})"


# --- 吃 / 每圈 / 載入 ----------------------------------------------------------------
def cannot_eat(char):
    """吸血鬼與獸形不能吃(回原因文字);其餘 None。"""
    from tesrpg.systems import vampirism
    if vampirism.is_vampire(char):
        return "你已不是活人,人類的食物對你毫無意義。"
    if getattr(char, "beast_form", False):
        return "獸形中的你只想撕咬獵物,吃不了人類的食物。"
    return None


def blocked(char, gamedata, meal_id: str):
    """點這道菜被擋下的原因(沒擋 → None):不在這間旅店的菜單 / 吸血鬼·獸形 / 金幣不足。"""
    cat = catalog(gamedata)
    if meal_id not in cat:
        return "菜單上沒有這道菜。"
    if meal_id not in menu(gamedata, char.location_id):
        return "這間旅店不賣這道菜。"
    why = cannot_eat(char)
    if why:
        return why
    p = price(gamedata, meal_id)
    if char.gold < p:
        return f"{cat[meal_id]['name']}要 {p} 金,你付不起。"
    return None


def eat(char, state, gamedata, meal_id: str) -> dict:
    """點餐:扣金 → 推進 EAT_HOURS → 槽內整包覆寫(窗口從吃完那一刻起算 MEAL_HOURS)。
    回 {"ok", "reason"} 或 {"ok", "meal", "price", "replaced"}(replaced = 被取代的舊菜 id;同道刷新 / 原本沒吃 = "")。
    被擋下 = 金幣 / 時間 / 槽位全不動。"""
    why = blocked(char, gamedata, meal_id)
    if why:
        return {"ok": False, "reason": why}
    prev = active(char, gamedata, state.time.absolute_hours())
    p = price(gamedata, meal_id)
    char.gold -= p
    state.time.advance(EAT_HOURS)
    char.meal = {"id": meal_id, "expires_at": state.time.absolute_hours() + MEAL_HOURS}
    return {"ok": True, "meal": meal_id, "price": p,
            "replaced": prev["id"] if prev and prev["id"] != meal_id else ""}


def update(state, gamedata) -> list[dict]:
    """每圈(`main._expire_timed_effects`):到期 → 清槽 + 回事件;壞值 / 已不存在的菜 → 靜默清掉。"""
    char = state.player
    m = getattr(char, "meal", None)
    if m is None or m == {}:
        return []
    if not _valid(m) or m["id"] not in catalog(gamedata):
        char.meal = {}
        return []
    if m["expires_at"] <= state.time.absolute_hours():
        char.meal = {}
        return [{"kind": "meal_expire", "id": m["id"], "name": name(gamedata, m["id"])}]
    return []


def ensure_meal_fields(char, time, gamedata) -> None:
    """舊存檔遷移(save_migrations 接線):補欄 + 載入即剔除壞值 / 已不存在的菜 / 已過期(冪等)。"""
    m = getattr(char, "meal", None)
    if not _valid(m) or m["id"] not in catalog(gamedata) or m["expires_at"] <= time.absolute_hours():
        char.meal = {}
