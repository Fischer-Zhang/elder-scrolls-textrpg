"""R231 階段 3:旅店用餐與「飽食」(`systems/meals.py` + `data/meals.json` + main.rest_outcome / action_inn 接線)。

規格(使用者「照建議」2026-11-30):旅店菜單(通用菜 + 本省名菜,共 24 道)→ 單槽「飽食」24 遊戲小時:休息回復 ×1.5(體力 / 生命 / 法力,
時間感知:只有落在窗口內的休息小時加成)+ 每道至多一個非戰鬥附帶(腳程 / 休息法力回復 / 抗疾病 / 負重〔2026-12-03 超重修正加回〕);不補血、不致死、只能在旅店點、
吸血鬼與獸形不能吃;**刻意不給屬性 / 技能**(魅力經 attr() 流進議價 / 幻術威力);負重 R231 當時刻意不給,R232 補上超重懲罰後由 2026-12-03 的超重修正加回
(使用者「②加」:負重菜在飽食期間 +N 上限,到期前預警見 test_r240_overweight_batch)。

守衛:
  1. 資料鎖:階層價 4 / 10 / 25、四類附帶的數值、24 道菜的結構與省份覆蓋、每間旅店的菜單 = 通用 + 本省(改數字會紅,逼你回去對 `sim_camp.py meal` 與文件)。
  2. 常數鎖:MEAL_HOURS / REST_MULT / EAT_HOURS。
  3. 槽位:點餐(扣金 · 耗時 · 窗口從吃完起算)/ 取代(同道刷新不算)/ 被擋下全不動 / 到期 / 壞值。
  4. 休息:沒吃逐位元組同舊(凍結舊公式 × 全種族 × 星座 × 24 時數 × 多血量)/ 時間感知(窗口剩 N 小時只加成 N 小時)/
     預覽 = 實擲 / 被休息事件切成兩段合計不變。
  5. 腳程 / 抗疾病:單一出處(獨立重建舊式)、下限 0.5、只動該動的鍵。
  6. 不洩漏:屬性 / 技能 / 最大資源不變(含原始碼守衛:加成層 getter 不認得 meal);負重上限只被負重菜動、且只動表上的數字。
  7. 顯示與選單:HUD 限時增益、效果文字(數字由常數算出)、旅店選單 key 帶 `meal:`、取代提示、金幣不足留在菜單、吸血鬼 / 獸形進不了菜單。
  8. 存檔:to_dict / from_dict 往返與夾限、舊檔無欄位、整份存檔載入遷移剔除過期 / 未知菜。
"""
import copy
import inspect
import io
import re
from collections import Counter

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

from tesrpg import formulas
from tesrpg import main as M
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.models.character import Character
from tesrpg.rng import RNG
from tesrpg.state import GameState
from tesrpg.systems import camp, events, inventory, magic, meals, race_ability, vampirism, world

gd = get_gamedata()
LOCS = gd.world["locations"]
INNS = sorted(lid for lid, v in LOCS.items() if "inn" in (v.get("services") or v.get("actions") or []))
CAT = gd.meals["meals"]

TIERS = {"ration": 4, "dish": 10, "signature": 25}
FLAVORS = {"travel": {"dish": 0.10, "signature": 0.15}, "magicka": {"dish": 0.25, "signature": 0.50},
           "disease": {"dish": 15, "signature": 30}, "carry": {"dish": 20}}
SIGNATURES = {"天際": 2, "晨風": 2, "賽羅迪爾": 2, "黑沼澤": 2, "漢默法爾": 2, "高岩": 2, "瓦倫森林": 2,
              "艾爾斯維爾": 2, "夏暮群島": 2, "邊境": 1}


def _inn(province):
    return next(lid for lid in INNS if LOCS[lid]["province"] == province)


def _char(race="imperial", sign="warrior", province="天際"):
    c = build_character(gd, name="食", sex="male", race=race, birthsign=sign, class_id="warrior")
    c.location_id = _inn(province)
    c.gold = 500
    return c


def _state(c=None, seed=7):
    return GameState(player=c or _char(), rng=RNG(seed=seed), game_mode="adventure")


class _Ui:
    """進程內換掉 ui 函式、離開必還原(別洩漏給同進程的其他測試模組)。"""
    def __init__(self, **kw):
        self.kw = kw

    def __enter__(self):
        self.saved = {k: getattr(ui, k) for k in self.kw}
        for k, v in self.kw.items():
            setattr(ui, k, v)
        return self

    def __exit__(self, *a):
        for k, v in self.saved.items():
            setattr(ui, k, v)


def _set_meal(c, state_or_now, mid, left):
    """把槽設成「還剩 left 小時」(left <= 0 = 已到期但沒清)。"""
    now = state_or_now if isinstance(state_or_now, int) else state_or_now.time.absolute_hours()
    c.meal = {"id": mid, "expires_at": now + left}
    return now


# --- 凍結的舊公式(沒吃必須逐位元組同它;飽食版只在 now 與窗口都在時才偏離)---------------------
def _rest(char, gamedata, h_fatigue_health, h_magicka):
    fatigue = min(char.max_fatigue, char.fatigue + char.max_fatigue * h_fatigue_health / 8)
    health = min(char.max_health, char.health
                 + char.max_health * h_fatigue_health / 24 * (1 + race_ability.histskin_factor(char, gamedata)))
    magicka = char.magicka
    if char.birthsign != "atronach":
        rate = (h_magicka / 12 * formulas.magicka_regen_rest_factor(char.attr("willpower"))
                * race_ability.magicka_regen_factor(char, gamedata))
        magicka = min(char.max_magicka, char.magicka + char.max_magicka * rate)
    return {"fatigue": fatigue, "health": health, "magicka": magicka}


def _old_rest_outcome(char, gamedata, hours):
    return _rest(char, gamedata, hours, hours)


def _close(a, b, eps=1e-9):
    return a.keys() == b.keys() and all(abs(a[k] - b[k]) <= eps for k in a)


# --- 1 資料鎖 --------------------------------------------------------------------------
def test_data_lock_tiers_flavors_and_roster():
    raw = gd.meals
    assert {k: v["price"] for k, v in raw["tiers"].items()} == TIERS
    assert {k: v["values"] for k, v in raw["flavors"].items()} == FLAVORS
    assert Counter(m["tier"] for m in CAT.values()) == {"ration": 1, "dish": 4, "signature": 19}
    assert Counter(m["province"] for m in CAT.values() if m["tier"] == "signature") == SIGNATURES
    assert len(CAT) == 24


def test_every_dish_is_well_formed_and_no_option_is_dominated_inside_one_menu():
    names = set()
    for mid, m in CAT.items():
        assert re.fullmatch(r"[a-z][a-z_]*", mid), mid
        assert m["tier"] in TIERS and m["name"] and m["name"] not in names and re.search(r"[一-鿿]", m["name"]), mid
        names.add(m["name"])
        assert m["desc"] and not any(ch.isdigit() for ch in m["desc"]), mid           # 敘述不寫數字(數字只出現在由資料算出的效果文字)
        if m["tier"] == "ration":
            assert "flavor" not in m and "province" not in m, mid
        elif m["tier"] == "dish":
            assert m["flavor"] in FLAVORS and "province" not in m, mid
        else:
            assert m["flavor"] in FLAVORS and m["province"] in {v["province"] for v in LOCS.values()}, mid
    common_dishes = [m for m in CAT.values() if m["tier"] == "dish"]
    assert {m["flavor"] for m in common_dishes} == set(FLAVORS)                         # 四道熟食四類附帶各一
    provs = {v["province"] for v in LOCS.values()}
    assert set(SIGNATURES) == provs                                                     # 所有省份都有名菜(含邊境)
    for lid in INNS:                                                                    # 同一份菜單內沒有 (階層, 附帶) 重複 → 沒有被完全支配的選項
        keys = [(CAT[m]["tier"], CAT[m].get("flavor")) for m in meals.menu(gd, lid)]
        assert len(keys) == len(set(keys)), lid


def test_meals_are_not_items_so_they_cannot_be_sold_or_carried():
    assert not (set(CAT) & set(gd.items))


def test_every_inn_menu_is_common_plus_local_signatures():
    common = [mid for mid, m in CAT.items() if "province" not in m]
    assert len(INNS) > 50                                                               # 空轉守衛
    for lid in INNS:
        prov = LOCS[lid]["province"]
        want = common + [mid for mid, m in CAT.items() if m.get("province") == prov]
        assert meals.menu(gd, lid) == want, lid
        assert len(want) == (6 if prov == "邊境" else 7), (lid, prov)


# --- 2 常數鎖 --------------------------------------------------------------------------
def test_constants_are_locked():
    assert (meals.MEAL_HOURS, meals.REST_MULT, meals.EAT_HOURS, meals.RESIST_CAP) == (24, 1.5, 1, 90)


# --- 3 槽位 ----------------------------------------------------------------------------
def test_eat_pays_advances_an_hour_and_the_window_starts_after_the_meal():
    st = _state()
    c = st.player
    t0, gold0 = st.time.absolute_hours(), c.gold
    r = meals.eat(c, st, gd, "horker_stew")
    assert r == {"ok": True, "meal": "horker_stew", "price": 25, "replaced": ""}
    assert c.gold == gold0 - 25 and st.time.absolute_hours() == t0 + 1
    assert c.meal == {"id": "horker_stew", "expires_at": t0 + 1 + 24}
    assert [meals.boost_left(c, gd, t0 + k) for k in (1, 10, 25, 26)] == [24, 15, 0, 0]
    for mid, price in (("hardtack", 4), ("veg_stew", 10)):
        assert meals.price(gd, mid) == price


def test_a_new_meal_replaces_the_old_one_but_the_same_one_only_refreshes():
    st = _state()
    c = st.player
    assert meals.eat(c, st, gd, "horker_stew")["replaced"] == ""
    assert meals.eat(c, st, gd, "skyrim_mead")["replaced"] == "horker_stew" and c.meal["id"] == "skyrim_mead"
    t = st.time.absolute_hours()
    r = meals.eat(c, st, gd, "skyrim_mead")
    assert r["replaced"] == "" and c.meal["expires_at"] == t + 1 + 24                   # 同道 = 刷新窗口,不算取代
    c.meal["expires_at"] = st.time.absolute_hours()                                      # 舊菜已過期 → 沒有東西可被取代
    assert meals.eat(c, st, gd, "hardtack")["replaced"] == ""


def test_a_refused_order_changes_nothing():
    for setup, needle in (
        (lambda c: setattr(c, "gold", 3), "付不起"),
        (lambda c: None, "這間旅店不賣"),                                                # 別省的名菜
        (lambda c: None, "沒有這道菜"),                                                  # 不存在的 id
        (lambda c: setattr(c, "is_vampire", True), "不是活人"),
        (lambda c: setattr(c, "beast_form", True), "獸形"),
    ):
        st = _state()
        c = st.player
        setup(c)
        mid = {"這間旅店不賣": "kwama_omelet", "沒有這道菜": "no_such_dish"}.get(needle, "horker_stew")
        snap = (c.gold, st.time.absolute_hours(), copy.deepcopy(c.meal))
        r = meals.eat(c, st, gd, mid)
        assert r["ok"] is False and needle in r["reason"], (needle, r)
        assert (c.gold, st.time.absolute_hours(), c.meal) == snap, needle


def test_latent_vampire_and_human_form_werewolf_can_still_eat():
    st = _state()
    c = st.player
    c.vampire_infected_day = 3                                                          # 吸血熱潛伏:還不是吸血鬼
    assert not vampirism.is_vampire(c) and meals.cannot_eat(c) is None
    c.is_werewolf = True                                                                # 狼人人形可以吃,獸形不行
    assert meals.cannot_eat(c) is None
    c.beast_form = True
    assert meals.cannot_eat(c) is not None


def test_update_expires_exactly_at_the_hour_and_cleans_bad_slots_silently():
    st = _state()
    c = st.player
    now = st.time.absolute_hours()
    _set_meal(c, now, "hardtack", 1)
    assert meals.update(st, gd) == [] and c.meal["id"] == "hardtack"                    # 還差 1 小時 → 留著
    c.meal = {"id": "hardtack", "expires_at": now}
    assert meals.update(st, gd) == [{"kind": "meal_expire", "id": "hardtack", "name": "硬麵餅"}] and c.meal == {}
    for bad in ([1], "x", {"id": 5, "expires_at": 9}, {"id": "hardtack"}, {"id": "ghost", "expires_at": now + 9},
                {"id": "hardtack", "expires_at": True}):
        c.meal = copy.deepcopy(bad)
        assert meals.update(st, gd) == [] and c.meal == {}, bad                         # 壞值靜默清掉、不報到期


def test_expire_hook_prints_the_fade_message_and_only_when_expired():
    st = _state()
    c = st.player
    msgs = []
    with _Ui(message=lambda t, *a, **k: msgs.append(t)):
        _set_meal(c, st, "horker_stew", 5)
        M._expire_timed_effects(st, gd)
        assert not any("飽食" in m for m in msgs) and c.meal
        _set_meal(c, st, "horker_stew", 0)
        M._expire_timed_effects(st, gd)
    assert any("霍克燉湯" in m and "飽食" in m for m in msgs) and c.meal == {}


# --- 4 休息 ----------------------------------------------------------------------------
def test_without_a_meal_rest_outcome_is_byte_identical_to_the_frozen_old_formula():
    signs = [s for s in ("warrior", "atronach", "mage") if s in gd.birthsigns]
    assert "atronach" in signs and len(gd.races) >= 5
    n = histskin = regen = 0
    for race in sorted(gd.races):
        for sign in signs:
            c = _char(race, sign)
            histskin += race_ability.histskin_factor(c, gd) > 0
            regen += race_ability.magicka_regen_factor(c, gd) != 1
            for frac in (0.1, 0.55, 1.0):
                c.health, c.fatigue, c.magicka = c.max_health * frac, c.max_fatigue * frac, c.max_magicka * frac
                for h in range(1, 25):
                    want = _old_rest_outcome(c, gd, h)
                    assert M.rest_outcome(c, gd, h) == want, (race, sign, frac, h)               # 沒給 now
                    assert M.rest_outcome(c, gd, h, 123456) == want, (race, sign, frac, h)       # 給了 now 但沒吃
                    c.meal = {"id": "hardtack", "expires_at": 123456}                            # 吃過但已到期(= now)
                    assert M.rest_outcome(c, gd, h, 123456) == want, (race, sign, frac, h)
                    c.meal = {}
                    n += 1
    assert n > 500 and histskin and regen                                                # 空轉守衛:癒膚種族與法力續航種族都走過
    assert [p for p in inspect.signature(M.rest_outcome).parameters] == ["char", "gamedata", "hours", "now"]


def test_a_meal_boosts_only_the_hours_inside_the_window():
    for mid in ("hardtack", "veg_stew", "meat_wrap", "honey_bread", "skyrim_mead"):
        extra = {"honey_bread": 0.25, "skyrim_mead": 0.5}.get(mid, 0.0)
        for hours, left in ((8, 24), (24, 24), (12, 5), (12, 0), (3, 100), (24, 1), (1, 1), (6, 2)):
            c = _char()
            c.health, c.fatigue, c.magicka = c.max_health * 0.05, c.max_fatigue * 0.05, c.max_magicka * 0.05
            now = _set_meal(c, 1000, mid, left)
            b = min(hours, left)
            want = _rest(c, gd, hours + 0.5 * b, hours + (0.5 + extra) * b)                     # 獨立推導:窗口內 ×1.5,法力再加料理附帶
            got = M.rest_outcome(c, gd, hours, now)
            assert _close(got, want), (mid, hours, left, got, want)
            if left > 0:
                assert got["health"] > _old_rest_outcome(c, gd, hours)["health"] or got["health"] >= c.max_health
    c = _char(sign="atronach")                                                          # 巨魔像座法力不回,飽食也救不了
    c.magicka = 0
    now = _set_meal(c, 1000, "skyrim_mead", 24)
    assert M.rest_outcome(c, gd, 12, now)["magicka"] == 0


class _Rig:
    """ask_int 固定成 hours;休息事件機率 / 選擇與 run_event 換成可控的記錄器;離開必還原。"""
    def __init__(self, hours, event=False):
        self.hours, self.event = hours, event
        self.log, self.messages = [], []

    def __enter__(self):
        self.saved = (ui.ask_int, ui.message, M.run_event, events.pick_event, dict(events.CONTEXT_CHANCE), camp.ambush_chance)
        ui.ask_int = lambda prompt, default, lo, hi: self.hours
        ui.message = lambda text, *a, **k: self.messages.append(text)
        events.CONTEXT_CHANCE["rest"] = 1.0 if self.event else 0.0
        events.pick_event = lambda *a, **k: "thief_in_night"
        camp.ambush_chance = lambda *a, **k: 0.0

        def fake_run_event(state, gamedata, eid):
            self.log.append((state.time.absolute_hours(), copy.deepcopy(state.player.meal)))   # 事件當下的鐘點與飽食槽
            return None
        M.run_event = fake_run_event
        return self

    def __exit__(self, *a):
        (ui.ask_int, ui.message, M.run_event, events.pick_event, saved, camp.ambush_chance) = self.saved
        events.CONTEXT_CHANCE.clear()
        events.CONTEXT_CHANCE.update(saved)


def test_preview_equals_the_actual_rest_with_a_meal_and_without():
    for eat in (False, True):
        st = _state()
        c = st.player
        c.health, c.fatigue, c.magicka = c.max_health * 0.1, c.max_fatigue * 0.1, c.max_magicka * 0.1
        if eat:
            meals.eat(c, st, gd, "skyrim_mead")                                                # 天際名菜(法力回復 +0.5 → 法力 ×2)
        t0 = st.time.absolute_hours()
        before = copy.deepcopy(c)
        exp = {h: (_rest(before, gd, h + 0.5 * h, h + (0.5 + 0.5) * h) if eat else _old_rest_outcome(before, gd, h))
               for h in M.REST_PREVIEW_HOURS if h <= 24}                                          # 窗口 24 小時 ≥ 預覽時數:全程加成
        prompt = M.rest_prompt(c, gd, t0)
        for h, out in exp.items():
            assert f"{h} 小時:{M._rest_gain_text(before, out)}" in prompt, (eat, h)               # 預覽字串 = 獨立算出的數字
        assert ("飽食加成中" in prompt) == eat
        assert ("飽食加成中(還剩 24 小時" in prompt) == eat
        with _Rig(8) as rig:
            assert M.action_rest(st, gd) is None
        assert _close({"fatigue": c.fatigue, "health": c.health, "magicka": c.magicka}, exp[8]), eat   # 實擲 = 預覽
        assert st.time.absolute_hours() == t0 + 8


def test_a_rest_split_by_an_event_totals_the_same_as_one_sleep():
    """窗口剩 2 小時、睡 6 小時:不論事件把睡眠切成 3 + 3 與否,合計等效都是 6 + 0.5 × 2 = 7 小時(窗口逐段消耗)。"""
    results = []
    for with_event in (False, True):
        st = _state()
        c = st.player
        c.health, c.fatigue, c.magicka = c.max_health * 0.05, c.max_fatigue * 0.05, c.max_magicka * 0.05
        _set_meal(c, st, "hardtack", 2)
        want = _rest(copy.deepcopy(c), gd, 7, 7)
        with _Rig(6, event=with_event) as rig:
            assert M.action_rest(st, gd) is None
        if with_event:
            assert len(rig.log) == 1                                                       # 事件真的發生了(非空轉)
        assert _close({"fatigue": c.fatigue, "health": c.health, "magicka": c.magicka}, want), with_event
        results.append((c.fatigue, c.health, c.magicka))
    assert all(abs(a - b) < 1e-9 for a, b in zip(results[0], results[1]))


def test_without_a_meal_action_rest_matches_the_frozen_old_formula_exactly():
    st = _state()
    c = st.player
    c.health, c.fatigue, c.magicka = c.max_health * 0.3, c.max_fatigue * 0.3, c.max_magicka * 0.3
    want = _old_rest_outcome(copy.deepcopy(c), gd, 9)
    with _Rig(9):
        M.action_rest(st, gd)
    assert (c.fatigue, c.health, c.magicka) == (want["fatigue"], want["health"], want["magicka"])


# --- 5 腳程 / 抗疾病 ------------------------------------------------------------------
def _raw_old_travel(c):
    from tesrpg.systems import birthsign_ability, divines, mastery, mounts, party
    return (formulas.athletics_travel_factor(c.skill("athletics"))
            - mastery.travel_factor_bonus(c, gd)
            - party.passive_capstone_factor(c, gd, "travel")
            - mounts.travel_factor_bonus(c, gd)
            - birthsign_ability.travel_factor_bonus(c, gd)
            - divines.travel_factor_bonus(c, gd))


def test_travel_factor_gets_exactly_the_travel_flavor_and_nothing_else():
    seen_effect = False
    for race in sorted(gd.races):
        for ath in (5, 40, 100):
            c = _char(race)
            c.skills["athletics"] = ath
            raw = _raw_old_travel(c)
            assert world.travel_factor(c, gd) == max(0.5, raw)                              # 沒吃:逐位元組同舊式
            for mid, m in CAT.items():
                _set_meal(c, 1000, mid, 10)
                v = FLAVORS["travel"].get(m["tier"], 0) if m.get("flavor") == "travel" else 0.0
                assert world.travel_factor(c, gd) == max(0.5, raw - v), (race, ath, mid)
                seen_effect |= v > 0 and raw - v > 0.5
    assert seen_effect                                                                    # 空轉守衛:至少有一組沒被下限吃掉
    c = _char()
    _set_meal(c, 1000, "trader_dumpling", 10)
    assert world.travel_hours(c, gd, 10) == max(1, round(10 * world.travel_factor(c, gd)))
    assert world.travel_hours(c, gd, 10) < world.travel_hours(_char(), gd, 10)               # 名菜真的讓長途變短


def test_travel_floor_still_holds_with_a_huge_flavor():
    saved = gd.meals["flavors"]["travel"]["values"]["signature"]
    gd.meals["flavors"]["travel"]["values"]["signature"] = 0.9
    try:
        c = _char()
        _set_meal(c, 1000, "trader_dumpling", 10)
        assert world.travel_factor(c, gd) == 0.5
    finally:
        gd.meals["flavors"]["travel"]["values"]["signature"] = saved


def test_disease_flavor_adds_only_the_disease_key_of_the_resist_table():
    c = _char()
    base = magic.entity_resist(c, gd)
    assert meals.resist(c, gd) == {}
    hit = 0
    for mid, m in CAT.items():
        _set_meal(c, 1000, mid, 10)
        got = magic.entity_resist(c, gd)
        if m.get("flavor") == "disease":
            v = FLAVORS["disease"][m["tier"]]
            assert got == {**base, "disease": base.get("disease", 0) + v}, mid
            assert formulas.resist_multiplier(got, "disease") < formulas.resist_multiplier(base, "disease")   # 真的降染病機率
            hit += 1
        else:
            assert got == base, mid
    assert hit == 7                                                                         # 1 道熟食 + 6 道名菜
    assert magic.entity_resist(c, None) is not None                                         # gamedata 為 None 的呼叫端不炸


def _old_entity_resist(entity, gamedata):
    """凍結的 R231 階段 3 之前的 `magic.entity_resist` 玩家分支(沒吃必須逐項同它,含鍵序)。"""
    merged = dict(gamedata.races[entity.race].get("resist", {}))
    for elem, val in gamedata.birthsigns.get(entity.birthsign, {}).get("resist", {}).items():
        merged[elem] = merged.get(elem, 0) + val
    for src in ("equip_resist", "vampire_resist", "mastery_resist", "werewolf_resist", "dagon_resist", "boon_resist",
                "potion_resist", "divine_resist"):
        for elem, val in getattr(entity, src, {}).items():
            merged[elem] = merged.get(elem, 0) + val
    merged["magic"] = merged.get("magic", 0) + formulas.willpower_magic_resist(entity.attr("willpower"))
    return merged


def test_without_a_disease_meal_entity_resist_is_identical_to_the_frozen_old_branch():
    n = 0
    for race in sorted(gd.races):
        for sign in [s for s in ("warrior", "atronach", "mage") if s in gd.birthsigns]:
            c = _char(race, sign)
            c.equip_resist, c.potion_resist, c.divine_resist = {"fire": 10, "disease": 5}, {"disease": 12, "frost": 3}, {"disease": 20}
            c.vampire_resist = {"disease": 100} if n % 2 else {}
            for mid in [None] + [m for m, d in CAT.items() if d.get("flavor") != "disease"]:        # 沒吃 / 吃了非疾病菜
                c.meal = {} if mid is None else {"id": mid, "expires_at": 1000}
                assert list(magic.entity_resist(c, gd).items()) == list(_old_entity_resist(c, gd).items()), (race, sign, mid)
                n += 1
    assert n > 500


def test_disease_flavor_stops_at_the_cap_and_never_pulls_a_higher_source_down():
    """審查後使用者拍板 (b):飽食只能把總疾病抗推到 90,不跨進免疫;原本就 ≥ 90 的來源(吸血鬼 / 狼人的免疫)不被往下拉。"""
    for base in range(-60, 161):                                                           # 純函式:任何原值 × 兩種附帶
        for v in (15, 30):
            out = meals._cap(base, v)
            assert out >= base and out <= max(base, 90), (base, v, out)
            assert out == (base + v if base + v <= 90 else max(base, 90)), (base, v, out)
    for race in ("altmer", "bosmer", "redguard", "argonian"):                              # 真流程:疾病抗本來 75 的四個種族
        c = _char(race)
        assert magic.entity_resist(c, gd)["disease"] == 75
        for mid in ("veg_stew", "horker_stew"):
            _set_meal(c, 1000, mid, 24)
            got = magic.entity_resist(c, gd)
            assert got["disease"] == 90 and formulas.resist_multiplier(got, "disease") > 0, (race, mid)   # 不免疫
    c = _char()                                                                            # 吸血鬼本身的免疫(100)不被拉到 90
    c.vampire_resist = {"disease": 100}
    _set_meal(c, 1000, "horker_stew", 24)
    assert magic.entity_resist(c, gd)["disease"] == 100
    c = _char()                                                                            # 上限是對「其餘來源的總和」算(飽食最後疊)
    c.equip_resist, c.potion_resist = {"disease": 60}, {"disease": 20}
    for mid in ("veg_stew", "horker_stew"):
        _set_meal(c, 1000, mid, 24)
        assert magic.entity_resist(c, gd)["disease"] == 90, mid
    c.equip_resist = {"disease": 20}                                                       # 沒碰到上限 → 名目增量
    _set_meal(c, 1000, "horker_stew", 24)
    assert magic.entity_resist(c, gd)["disease"] == 20 + 20 + 30


def test_effect_text_shows_the_real_gain_when_the_cap_bites():
    """預覽 = 實擲:疾病抗本來就高的玩家看到的是受上限影響後的「實際 +N」(選單 chip / HUD / 吃的訊息同一段文字)。"""
    nominal = "休息回復 ×1.5 · 抗疾病 +30"
    assert meals.effect_text(gd, "horker_stew") == nominal == meals.effect_text(gd, "horker_stew", _char())    # 不給角色 / 沒碰上限 = 名目數字
    for race in ("altmer", "bosmer", "redguard", "argonian"):
        c = _char(race)
        assert meals.effect_text(gd, "horker_stew", c) == nominal + "(上限 90,實際 +15)", race
        assert meals.effect_text(gd, "veg_stew", c) == "休息回復 ×1.5 · 抗疾病 +15", race            # +15 剛好到 90,不用補註
    c = _char()
    c.equip_resist = {"disease": 85}
    assert meals.effect_text(gd, "veg_stew", c).endswith("抗疾病 +15(上限 90,實際 +5)")
    c.equip_resist = {"disease": 95}
    assert meals.effect_text(gd, "veg_stew", c).endswith("(上限 90,實際 +0)")                    # 原值已超過上限:無加成,也不被拉低
    c = _char("argonian")
    assert meals.effect_text(gd, "skyrim_mead", c) == meals.effect_text(gd, "skyrim_mead")         # 非疾病菜不受影響
    st = _state(c)
    _set_meal(c, st, "horker_stew", 24)                                                            # 已經吃著:基準仍是「不含飽食」
    assert "實際 +15" in meals.buff_label(c, gd)
    assert any("實際 +15" in ch["text"] for ch in meals.chips(gd, "horker_stew", c))
    c.meal = {}
    seen, msgs, q = [], [], ["meal:horker_stew"]
    with _Ui(menu=lambda title, opts, allow_back=False: (seen.append(list(opts)), q.pop(0) if q else None)[1],
             message=lambda t, *a, **k: msgs.append(t)):
        M._inn_meal(st, gd)
    chips = next(o[2] for o in seen[0] if o[0] == "meal:horker_stew")
    assert any("實際 +15" in ch["text"] for ch in chips) and any("實際 +15" in m for m in msgs)    # 選單 chip 與吃完的訊息


# --- 6 不洩漏 --------------------------------------------------------------------------
def _snapshot(c):
    return ({a: c.attr(a) for a in c.attributes}, {s: c.skill(s) for s in c.skills},
            c.max_health, c.max_fatigue, c.max_magicka)


def test_no_meal_leaks_into_attributes_skills_or_max_resources():
    c = _char()
    base = _snapshot(c)
    assert "personality" in base[0]
    for mid in CAT:
        _set_meal(c, 1000, mid, 24)
        assert meals.active(c, gd, 1000), mid                                              # 空轉守衛:飽食真的在
        assert _snapshot(c) == base, mid
    for fn in (Character.attr, Character.skill, world._barter_parts):
        assert "meal" not in inspect.getsource(fn), fn.__qualname__                       # 加成層 / 議價 getter 不認得 meal


def test_only_carry_meals_move_the_weight_cap_and_only_by_the_table_value():
    """超重修正:負重上限只經 `max_weight_parts["meal"]` 一條路被飽食動 —— 負重菜 +表上的數字,其餘菜 / 沒吃 = 與舊式逐位元組同。"""
    c = _char()
    parts0, cap0 = inventory.max_weight_parts(c, gd), inventory.max_weight(c, gd)
    assert parts0["meal"] == 0
    for mid, m in CAT.items():
        _set_meal(c, 1000, mid, 24)
        want = FLAVORS["carry"][m["tier"]] if m.get("flavor") == "carry" else 0
        parts = inventory.max_weight_parts(c, gd)
        assert parts["meal"] == want, mid
        assert {k: v for k, v in parts.items() if k != "meal"} == {k: v for k, v in parts0.items() if k != "meal"}, mid
        assert inventory.max_weight(c, gd) == cap0 + want, mid
    assert any(m.get("flavor") == "carry" for m in CAT.values())                           # 空轉守衛:真的有負重菜


# --- 7 顯示與選單 ----------------------------------------------------------------------
def test_effect_text_numbers_come_from_the_tables():
    want = {"travel": {"dish": "腳程 −10%", "signature": "腳程 −15%"},
            "magicka": {"dish": "休息法力回復 ×1.75", "signature": "休息法力回復 ×2"},
            "disease": {"dish": "抗疾病 +15", "signature": "抗疾病 +30"},
            "carry": {"dish": "負重 +20"}}
    for mid, m in CAT.items():
        text = meals.effect_text(gd, mid)
        assert text.startswith("休息回復 ×1.5"), mid
        if m["tier"] == "ration":
            assert text == "休息回復 ×1.5", mid
        else:
            assert text == "休息回復 ×1.5 · " + want[m["flavor"]][m["tier"]], mid
        chips = meals.chips(gd, mid)
        assert chips[0] == {"text": "休息回復 ×1.5", "tone": "green"}
        assert [c["text"] for c in chips[1:]] == text.split(" · ")[1:] and all(c["tone"] == "cyan" for c in chips[1:])


def test_hud_shows_the_active_meal_and_only_while_it_lasts():
    c = _char()
    assert not any("飽食" in b["label"] for b in ui._timed_buffs(c, 1000, gd))
    _set_meal(c, 1000, "meat_wrap", 7)
    buffs = [b for b in ui._timed_buffs(c, 1000, gd) if "飽食" in b["label"]]
    assert len(buffs) == 1 and buffs[0]["remain"] == 7 and buffs[0]["cls"] == "good"
    assert "烤肉捲" in buffs[0]["label"] and "腳程 −10%" in buffs[0]["label"]
    assert not any("飽食" in b["label"] for b in ui._timed_buffs(c, 1007, gd))               # 到期那一刻不顯示
    c.meal = {"id": "ghost", "expires_at": 9999}
    assert not any("飽食" in b["label"] for b in ui._timed_buffs(c, 1000, gd))               # 已不存在的菜不顯示


def test_inn_menu_has_a_meal_entry_with_a_live_label():
    cap = []
    st = _state()
    with _Ui(menu=lambda title, opts, allow_back=False: (cap.append(list(opts)), None)[1], message=lambda *a, **k: None):
        M.action_inn(st, gd)
        meals.eat(st.player, st, gd, "horker_stew")
        M.action_inn(st, gd)
    assert [k for k, *_ in cap[0]][:3] == ["rest", "meal", "hire"]
    label = next(o[1] for o in cap[0] if o[0] == "meal")
    assert "用餐" in label and "24 小時" in label and "×1.5" in label and "目前" not in label
    label2 = next(o[1] for o in cap[1] if o[0] == "meal")
    assert "目前:霍克燉湯" in label2 and "餘 24 小時" in label2


def test_meal_menu_flow_lists_the_local_menu_and_eating_returns_to_the_inn():
    st = _state()
    c = st.player
    seen, msgs, q = [], [], ["meal:horker_stew"]
    with _Ui(menu=lambda title, opts, allow_back=False: (seen.append((title, list(opts))), q.pop(0) if q else None)[1],
             message=lambda t, *a, **k: msgs.append(t)):
        M._inn_meal(st, gd)
    assert len(seen) == 1                                                                  # 吃完就回上層,不留在菜單
    title, opts = seen[0]
    assert [o[0] for o in opts] == ["meal:" + m for m in meals.menu(gd, c.location_id)]    # key 帶 meal: 前綴(R201)
    assert all(len(o) == 3 and o[2] and f"{meals.price(gd, o[0][5:])} 金" in o[1] for o in opts)
    assert all(CAT[o[0][5:]]["desc"] in o[1] and f"({gd.meals['tiers'][CAT[o[0][5:]]['tier']]['label']})" in o[1] for o in opts)   # 描述與階層名玩家看得到
    assert "你有 500 金" in title and "耗 1 小時" in title and "飽食 24 小時" in title
    assert c.meal["id"] == "horker_stew" and c.gold == 475
    assert any("霍克燉湯" in m and "25 金" in m and "1 小時" in m and "抗疾病 +30" in m for m in msgs)
    assert not any("取代" in m for m in msgs)
    msgs.clear()
    q2 = ["meal:skyrim_mead"]
    with _Ui(menu=lambda title, opts, allow_back=False: (seen.append((title, list(opts))), q2.pop(0) if q2 else None)[1],
             message=lambda t, *a, **k: msgs.append(t)):
        M._inn_meal(st, gd)
    assert "目前:霍克燉湯" in seen[1][0]
    assert any("取代了原有的「霍克燉湯」" in m for m in msgs) and c.meal["id"] == "skyrim_mead"


def test_unaffordable_dish_keeps_you_in_the_menu_and_changes_nothing():
    st = _state()
    c = st.player
    c.gold = 3
    seen, msgs, q = [], [], ["meal:horker_stew", None]
    t0 = st.time.absolute_hours()
    with _Ui(menu=lambda title, opts, allow_back=False: (seen.append(list(opts)), q.pop(0))[1],
             message=lambda t, *a, **k: msgs.append(t)):
        M._inn_meal(st, gd)
    assert len(seen) == 2 and any("付不起" in m for m in msgs)
    assert c.gold == 3 and c.meal == {} and st.time.absolute_hours() == t0
    assert "(金幣不足)" in [o[1] for o in seen[0] if o[0] == "meal:horker_stew"][0]


def test_stray_menu_keys_are_ignored_quietly():
    """殘留面板 / 他處的 key(R201)送進菜單 → 忽略並重畫:不崩、不報「沒有這道菜」、什麼都不動。"""
    st = _state()
    c = st.player
    seen, msgs, q = [], [], ["rest", "go:somewhere", "", None]
    t0 = st.time.absolute_hours()
    with _Ui(menu=lambda title, opts, allow_back=False: (seen.append(1), q.pop(0))[1], message=lambda t, *a, **k: msgs.append(t)):
        M._inn_meal(st, gd)
    assert len(seen) == 4 and msgs == [] and c.meal == {} and c.gold == 500 and st.time.absolute_hours() == t0


def test_every_dish_description_and_tier_label_reaches_the_player_in_some_inn():
    """審查補:desc / tiers.label 原本是死資料(玩家永遠看不到)。每間旅店的選單都帶描述與階層名 → 24 道菜每道至少在一間旅店看得到。"""
    shown = set()
    for lid in INNS:
        st = _state()
        st.player.location_id = lid
        cap = []
        with _Ui(menu=lambda title, opts, allow_back=False: (cap.append(list(opts)), None)[1], message=lambda *a, **k: None):
            M._inn_meal(st, gd)
        for key, label, *_ in cap[0]:
            mid = key[5:]
            assert CAT[mid]["desc"] in label and f"({gd.meals['tiers'][CAT[mid]['tier']]['label']})" in label, (lid, mid)
            shown.add(mid)
    assert shown == set(CAT)


def test_hub_inn_entry_label_mentions_the_meal_menu():
    """審查補:hub 的旅店入口標籤原本只寫「雇用 / 解散傭兵」,玩家不知道裡面有菜單(R159 服務可發現性)。"""
    import ast
    from pathlib import Path
    tree = ast.parse(Path(M.__file__).read_text(encoding="utf-8"))
    labels = [n.elts[1].value for n in ast.walk(tree) if isinstance(n, ast.Tuple) and len(n.elts) == 2
              and isinstance(n.elts[0], ast.Constant) and n.elts[0].value == "inn" and isinstance(n.elts[1], ast.Constant)]
    assert labels and all("用餐" in s for s in labels), labels


def test_player_text_says_remaining_hours_not_the_dev_word_window():
    c = _char()
    st = _state(c)
    meals.eat(c, st, gd, "horker_stew")
    assert "窗口" not in M.rest_prompt(c, gd, st.time.absolute_hours())
    for heading in ("旅店用餐與飽食", "休息與紮營"):
        assert "窗口" not in _codex_text(heading), heading


def test_meal_expiry_is_processed_at_every_hop_of_a_long_route():
    """審查補:長途自動趕路逐跳之間沒有每圈 update → 飽食過期後後幾跳仍吃腳程。修法 = `_travel_hop` 起點先收到期的飽食(`_expire_meal`)。"""
    start = _inn("天際")
    c0 = _char()
    c0.location_id = start
    dest = next(d for d in sorted(LOCS) if d != start and len(world.route_to(c0, gd, d) or []) >= 3)

    def probe(left):
        c = _char()
        c.location_id = start
        c.skills["athletics"] = 5                                   # 低運動:腳程附帶不會被下限吃掉
        st = _state(c)
        if left is not None:
            c.meal = {"id": "trader_dumpling", "expires_at": st.time.absolute_hours() + left}
        rows, msgs = [], []
        orig = (world.travel, M.maybe_event, world.encounter_chance)

        def spy(char, gamedata, d, time, rng):                      # 每跳 world.travel 被呼叫的當下:槽還在嗎、係數是多少、沒飽食時係數是多少
            bare = copy.copy(char)
            bare.meal = {}
            rows.append((bool(char.meal), world.travel_factor(char, gamedata), world.travel_factor(bare, gamedata)))
            return orig[0](char, gamedata, d, time, rng)
        try:
            world.travel, M.maybe_event, world.encounter_chance = spy, (lambda *a, **k: None), (lambda *a, **k: 0.0)
            with _Ui(message=lambda t, *a, **k: msgs.append(t)):
                M._travel_route(st, gd, dest)
        finally:
            world.travel, M.maybe_event, world.encounter_chance = orig
        return rows, c.meal, msgs

    rows_long, meal_long, _ = probe(1000)
    assert len(rows_long) >= 3 and all(present and f < f0 for present, f, f0 in rows_long)      # 空轉守衛:窗口夠長 → 每跳都吃到加成
    assert meal_long != {}
    rows, meal, msgs = probe(1)                                      # 窗口只剩 1 小時:第一跳吃完就過期
    assert rows[0][0] and rows[0][1] < rows[0][2]                    # 第 1 跳起點窗口還在
    assert all((not present) and f == f0 for present, f, f0 in rows[1:]), rows       # 之後每跳起點槽已清、係數與沒吃一樣
    assert meal == {} and sum("飽足感過去了" in m for m in msgs) == 1


def test_a_rest_event_in_a_safe_place_sees_the_meal_already_expired():
    """審查補(同源):安全地點的休息事件(可能是戰鬥)看到的抗性也要是此刻的狀態 —— 休息每段結束收到期的飽食。"""
    st = _state()
    c = st.player
    c.health = c.max_health * 0.1
    t0 = st.time.absolute_hours()
    _set_meal(c, st, "veg_stew", 3)                                  # 第 3 小時到期;事件在第 6 小時
    with _Rig(12, event=True) as rig:
        M.action_rest(st, gd)
    assert len(rig.log) == 1 and rig.log[0] == (t0 + 6, {})          # 事件當下槽已清
    assert c.meal == {} and sum("飽足感過去了" in m for m in rig.messages) == 1


def test_vampires_and_beast_form_never_see_the_menu():
    for attr in ("is_vampire", "beast_form"):
        st = _state()
        c = st.player
        setattr(c, attr, True)
        calls, msgs = [], []
        with _Ui(menu=lambda *a, **k: calls.append(1), message=lambda t, *a, **k: msgs.append(t)):
            M._inn_meal(st, gd)
        assert calls == [] and msgs and c.meal == {}, attr


# --- 8 存檔 ----------------------------------------------------------------------------
def test_character_round_trip_and_clamping():
    c = _char()
    d = c.to_dict()
    assert d["meal"] == {}
    good = {"id": "horker_stew", "expires_at": 5000}
    e = dict(d, meal=dict(good))
    assert Character.from_dict(e).meal == good
    for bad in ("abc", [1], 7, {"id": 5, "expires_at": 3}, {"id": "x", "expires_at": True},
                {"id": "x", "expires_at": 10 ** 400}, {"id": "x", "expires_at": 1.5}, {"id": "x"}):
        assert Character.from_dict(dict(d, meal=copy.deepcopy(bad))).meal == {}, bad
    old = dict(d)
    old.pop("meal")                                                                       # 舊檔沒有這個欄位
    assert Character.from_dict(old).meal == {}


def test_full_save_load_keeps_a_live_meal_and_drops_expired_or_unknown_ones():
    st = _state()
    c = st.player
    now = st.time.absolute_hours()
    for meal, keep in (({"id": "horker_stew", "expires_at": now + 10}, True),
                       ({"id": "horker_stew", "expires_at": now}, False),                 # 已到期
                       ({"id": "removed_dish", "expires_at": now + 10}, False)):          # 菜已從資料移除
        c.meal = dict(meal)
        loaded = GameState.from_dict(copy.deepcopy(st.to_dict()))
        assert (loaded.player.meal == meal) == keep, meal
        assert loaded.player.meal == ({} if not keep else meal)


# --- 9 文件數字對帳(codex / README / BUFFS 的數字由常數與資料算出,改數字文件一起紅)--------------------
def _codex_text(heading):
    """所有 codex 分類中,從 `heading` 區塊起到下一個標題前的 p / li 文字(找不到 → 空字串)。"""
    out = []
    for cat in gd.codex.values():
        if not isinstance(cat, dict):
            continue
        on = False
        for b in cat.get("sections", []):
            if "h" in b:
                on = b["h"] == heading
            elif on:
                out.append(b.get("p") or b.get("li") or "")
    return "\n".join(out)


def test_docs_state_the_shipped_numbers():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    text = _codex_text("旅店用餐與飽食")
    assert text, "codex 缺「旅店用餐與飽食」"
    tiers = gd.meals["tiers"]
    fl = {k: v["values"] for k, v in gd.meals["flavors"].items()}
    must = [f"共 {len(CAT)} 道", f"{meals.MEAL_HOURS} 小時內休息回復 ×{meals.REST_MULT:g}", f"用餐耗 {meals.EAT_HOURS} 小時",
            *[f"{t['label']} {t['price']} 金" for t in tiers.values()],
            f"腳程(旅行時數 −{round(fl['travel']['dish'] * 100)}% / −{round(fl['travel']['signature'] * 100)}%)",
            f"法力 ×{meals.REST_MULT + fl['magicka']['dish']:g} / ×{meals.REST_MULT + fl['magicka']['signature']:g}",
            f"抗疾病(+{fl['disease']['dish']} / +{fl['disease']['signature']})",
            f"旅速係數減 {fl['travel']['dish']:.2f} / {fl['travel']['signature']:.2f}",           # 腳程的真義(審查補)
            "吸血熱 / 狼人熱的感染機率", f"最多只到 {meals.RESIST_CAP}"]                         # 抗疾病也擋詛咒感染、但有上限(審查發現 + 使用者裁示 (b))
    must += [f"負重(上限 +{fl['carry']['dish']}", "剩 2 小時"]                              # 超重修正:負重附帶 + 到期預警(數字由資料 / 常數算出)
    for s in must:
        assert s in text, s
    rest = _codex_text("休息與紮營")
    assert f"×{meals.REST_MULT:g}" in rest and f"{meals.MEAL_HOURS} 小時" in rest
    assert f"{meals.MEAL_HOURS} 小時縮到 {round(meals.MEAL_HOURS / meals.REST_MULT)} 小時" in rest
    readme = [ln for ln in (root / "README.md").read_text(encoding="utf-8").splitlines() if "飽食" in ln]
    assert readme and f"{meals.MEAL_HOURS} 小時" in readme[0] and f"×{meals.REST_MULT:g}" in readme[0]
    buffs = (root / "BUFFS.md").read_text(encoding="utf-8")
    assert "### 旅店飽食 meal" in buffs and "REST_MULT" in buffs and f"×{meals.REST_MULT:g}" in buffs


# --- 10 與 sim_camp 對帳 ---------------------------------------------------------------
def test_sim_camp_measures_the_shipped_multiplier():
    import sim_camp as SC
    assert meals.REST_MULT in SC.MEAL_FS                                                  # 改 REST_MULT 要回去重量(同 K_AMBUSH 的做法)
    assert SC.meal_segments(1.0, 24) == [(8.0, 4.0), (8.0, 12.0), (8.0, 20.0)]            # F = 1 = 今天的 A1 三段
    assert [round(x, 6) for seg in SC.meal_segments(1.5, 24) for x in seg] == [8.0, 6.0, 8.0, 18.0]
    assert [round(x, 6) for seg in SC.meal_segments(1.5, 12) for x in seg] == [8.0, 6.0, 8.0, 18.0, 2.0, 23.0]   # 窗口剩 12 小時:第三段已在窗口外(等效 = 12 × 1.5 + 5)


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_meals_r231 OK")
