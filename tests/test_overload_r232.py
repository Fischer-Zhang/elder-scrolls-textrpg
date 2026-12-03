"""R232 超重懲罰(`systems/encumbrance.py` + world / combat / magic / main / console / index.html 接線)。

規格(使用者:「負重後續需要有超重懲罰」·「評估非線性,為了強化負重管理必須」·「應該影響命中與閃避」;「照建議」):
o = (總重 − 上限) ÷ 上限;非線性 u = min(o, 1) ** 1.5;u = 1 時的最大值:旅行 +100% / 耗體 ×3 / 逃跑與潛行撤退 −0.60 / 命中 −0.30 / 閃避 ×0.40。
全部「後夾」:不被各自既有的上限遮蔽,也不改任何上限;沒超重 = 每個讀取端恆等值 → 呼叫端逐位元組同舊。

守衛:
  1. 常數鎖 / 曲線(凸、單調、封頂)/ 階段名 / 黃金值(10 / 25 / 50 / 75 / 100%)/ 效果文字(四捨五入為 0 的項目不顯示)。
  2. 沒超重:所有存取函式回恆等值(全種族 × 星座 × 職業;sim 構築全部 ≤ 容量,守住「sim 基準不動」)。
  3. 各管道(用精確的 o,patch 容量與總重):旅行(夾 floor 之後再乘,floor 吃掉的人也變慢)/ 耗體(攻擊 · 隱遁 · 施法,獨立推導)/
     逃跑與潛行撤退(夾限之後再減、不低於既有下限、快手也被減)/ 命中(後減 · 夾 0.05 · 偷襲下限仍在 · 被推到 0.95 的人也吃得到 ·
     預覽 = 實擲〔recording rng 對真實 resolve_attack〕)/ 閃避(先夾 EVASION_TOTAL_CAP 再乘 · 力竭 ×0.5 疊加 · 超過上限的人也被減)。
  4. 真實背包(貨箱)整合:overload() = (總重 − 上限) ÷ 上限;HUD / 背包 / 商店 / 角色卡徽記與提示;超重提示訊息只報一次、回上限內重置。
  5. 玩家文字統一「超重」(2026-12-03 定名;無「超載」,以免與毀滅 100 里程碑「過載」混淆);隱遁耗體的呼叫端都帶 gamedata(AST);codex / README / BUFFS 數字對帳;貨箱說明不再說「撿不了戰利品」。
"""
import ast
import copy
import io
from contextlib import contextmanager
from pathlib import Path

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

from tesrpg import formulas
from tesrpg import main as M
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState
from tesrpg.systems import combat, encumbrance as E, inventory, magic, mastery, meals, world

ROOT = Path(__file__).resolve().parents[1]
gd = get_gamedata()
CAP = 250       # patch 容量(力量 50)


def _char(race="imperial", sign="warrior", cls="warrior"):
    return build_character(gd, name="載", sex="male", race=race, birthsign=sign, class_id=cls)


def _state(c=None):
    return GameState(player=c or _char(), rng=RNG(seed=9), game_mode="adventure")


def _foe(cid="bandit", seed=1):
    return combat.spawn_creature(gd, cid, RNG(seed))


def _u(o):
    return min(o, 1.0) ** 1.5          # 獨立推導(不讀 encumbrance.unit)


@contextmanager
def _over(o, cap=CAP):
    """把容量與總重 patch 成「超重比例恰為 o」;離開必還原(其他測試模組同進程,不可洩漏)。"""
    saved = (inventory.total_weight, inventory.max_weight)
    inventory.max_weight = lambda c, g=None: cap
    inventory.total_weight = lambda c, g=None: cap * (1 + o)
    try:
        yield
    finally:
        inventory.total_weight, inventory.max_weight = saved


class _RecRNG(RNG):
    """記下 chance() 的機率並一律判失手:第一個記錄 = 命中擲骰的機率(玩家攻擊 / 怪打玩家皆然)。"""
    def __init__(self, seed=3):
        super().__init__(seed=seed)
        self.calls = []

    def chance(self, p):
        self.calls.append(p)
        return False


OS = (0.05, 0.10, 0.25, 0.50, 0.75, 1.0, 2.5)


# --- 1 常數 / 曲線 / 黃金值 / 文字 -----------------------------------------------------
def test_constants_are_locked():
    assert (E.POWER, E.O_CAP, E.TRAVEL_MAX, E.FATIGUE_MAX, E.FLEE_MAX, E.HIT_MAX, E.EVASION_MAX) == (1.5, 1.0, 1.0, 2.0, 0.60, 0.30, 0.60)
    assert (E.HIT_FLOOR, E.RETREAT_FLOOR) == (0.05, 0.10)
    assert [(lim, name) for lim, name in E.STAGES][:2] == [(0.25, "吃力"), (0.60, "沉重")] and E.STAGES[2][1] == "不堪重負"
    assert formulas.stealth_retreat_chance(0, 0, 999, 12) == E.RETREAT_FLOOR          # 與 formulas 既有的潛行撤退下限一致
    assert formulas.FLEE_FLOOR == 0.10
    smallest = min(gd.item(i)["weight"] for i in gd.items if gd.item(i)["weight"] > 0)
    assert smallest == 0.1 and 1e-13 < E.EPS < smallest / 1000, (smallest, E.EPS)   # 容差要吃得掉浮點誤差、又不能蓋過任何真實物品的重量


def test_the_curve_is_convex_monotone_capped_and_stages_are_named():
    assert E.unit(0) == 0.0 and E.unit(-3) == 0.0 and E.unit(1.0) == 1.0 and E.unit(7.0) == 1.0
    prev, prev_slope = 0.0, -1.0
    for i in range(1, 101):                                                        # o = 0.01 … 1.00:單調上升、斜率遞增(凸)
        o = i / 100
        u = E.unit(o)
        assert abs(u - o ** 1.5) < 1e-12 and u > prev
        slope = u - prev
        assert slope >= prev_slope - 1e-12, o
        prev, prev_slope = u, slope
    assert E.unit(0.10) < 0.10 * 0.5 and E.unit(0.50) < 0.50                      # 凸:小超重比線性輕,中度仍低於線性,封頂處才追平
    for o, name in ((0, ""), (0.01, "吃力"), (0.25, "吃力"), (0.2501, "沉重"), (0.60, "沉重"), (0.6001, "不堪重負"), (9, "不堪重負")):
        assert E.stage(o) == name, o


def test_golden_table_of_every_channel():
    want = {0.10: (0.0316228, 1.0632456, 0.0189737, 0.0094868, 0.9810263),
            0.25: (0.125, 1.25, 0.075, 0.0375, 0.925),
            0.50: (0.3535534, 1.7071068, 0.2121320, 0.1060660, 0.7878680),
            0.75: (0.6495191, 2.2990381, 0.3897114, 0.1948557, 0.6102886),
            1.00: (1.0, 3.0, 0.6, 0.3, 0.4)}
    for o, (travel, fat, flee, hit, evas) in want.items():
        with _over(o):
            e = E.effects(None, gd)
        assert abs(e["o"] - o) < 1e-9 and abs(e["u"] - o ** 1.5) < 1e-9, o
        for key, v in (("travel", travel), ("fatigue", fat), ("flee", flee), ("hit", hit), ("evasion", evas)):
            assert abs(e[key] - v) < 1e-6, (o, key, e[key])


def test_effect_text_rounds_and_hides_zero_segments():
    with _over(0.5):
        assert E.effect_text(E.effects(None, gd)) == "旅行時間 ×1.35 · 耗體 ×1.71 · 命中 −11 點 · 閃避 ×0.79 · 逃跑 −21 點 · 入場潛行 −21 點 · 偷襲傷害 ×0.79"
    with _over(1.0):
        assert E.effect_text(E.effects(None, gd)) == "旅行時間 ×2.00 · 耗體 ×3.00 · 命中 −30 點 · 閃避 ×0.40 · 逃跑 −60 點 · 入場潛行 −60 點 · 偷襲傷害 ×0.40"
    with _over(1e-4):
        assert E.effect_text(E.effects(None, gd)) == "影響輕微"                      # 全部四捨五入成中性值 → 不印「命中 −0 點」「閃避 ×1.00」之類
        b = E.badge(None, gd)
        assert b["pct"] == 1 and b["stage"] == "吃力" and b["text"] == "超重 1%·吃力"       # 超重就不顯示「0%」
    with _over(0):
        assert E.badge(None, gd) is None


# --- 2 沒超重 = 恆等 --------------------------------------------------------------------
def test_without_overload_every_accessor_is_the_identity_and_sim_fixtures_stay_unloaded():
    n = 0
    for race in sorted(gd.races):
        for sign in [s for s in ("warrior", "atronach", "mage") if s in gd.birthsigns]:
            for cls in ("warrior", "mage", "thief"):
                if cls not in gd.classes:
                    continue
                c = _char(race, sign, cls)
                assert E.overload(c, gd) == 0.0 and E.effects(c, gd) == {"o": 0.0, "u": 0.0, "stage": "", "travel": 0.0, "fatigue": 1.0,
                                                                         "flee": 0.0, "hit": 0.0, "evasion": 1.0, "approach": 0.0, "sneak": 1.0}
                assert (E.travel_mult(c, gd), E.fatigue_mult(c, gd), E.flee_penalty(c, gd), E.hit_penalty(c, gd), E.evasion_mult(c, gd),
                        E.approach_penalty(c, gd), E.sneak_damage_mult(c, gd)) == (1.0, 1.0, 0.0, 0.0, 1.0, 0.0, 1.0)
                assert E.badge(c, gd) is None
                n += 1
    assert n > 50
    assert E.overload(_char(), None) == 0.0                                         # 舊呼叫端 / 測試不帶 gamedata → 0
    import sim_builds as SB
    assert len(SB.BUILDS) > 10
    for name in sorted(SB.BUILDS):                                                  # sim 基準守衛:所有構築固定在容量內(超重會讓 sim 基準偏離)
        assert E.overload(SB.BUILDS[name](), gd) == 0.0, name


# --- 3 各管道 ---------------------------------------------------------------------------
def _raw_old_travel(c):
    from tesrpg.systems import birthsign_ability, divines, mounts, party
    return (formulas.athletics_travel_factor(c.skill("athletics")) - mastery.travel_factor_bonus(c, gd)
            - party.passive_capstone_factor(c, gd, "travel") - mounts.travel_factor_bonus(c, gd)
            - birthsign_ability.travel_factor_bonus(c, gd) - divines.travel_factor_bonus(c, gd))


def test_travel_is_floored_first_then_multiplied():
    c = _char()
    base = max(0.5, _raw_old_travel(c) - meals.travel_bonus(c, gd))
    assert world.travel_factor(c, gd) == base                                      # 沒超重:逐位元組同舊式
    for o in OS:
        with _over(o):
            assert world.travel_factor(c, gd) == base * (1.0 + 1.0 * _u(o)), o
            assert world.travel_hours(c, gd, 10) == max(1, round(10 * base * (1.0 + _u(o)))), o       # 預覽 = 實擲(同一個 travel_factor)
    fast = _char()                                                                  # floor 吃掉的人(運動 100 + 腳程餐)超重也變慢
    fast.skills["athletics"] = 100
    fast.meal = {"id": "trader_dumpling", "expires_at": 10 ** 6}
    assert world.travel_factor(fast, gd) == 0.5
    with _over(0.5):
        assert world.travel_factor(fast, gd) == 0.5 * (1.0 + _u(0.5))


def test_fatigue_costs_scale_for_attack_vanish_and_cast_but_not_without_gamedata():
    c = _char()
    base = combat.attack_fatigue_cost(c, gd)
    bare = combat.attack_fatigue_cost(c)
    c.fatigue = c.max_fatigue
    combat.player_vanish_cost(c, gd)
    vanish0 = c.max_fatigue - c.fatigue
    sid = next(iter(gd.spells))
    ec = magic.effective_cost(c, gd, sid)

    def spell_raw():                                                                # 獨立推導(不含超重乘數)
        raw = formulas.CAST_FATIGUE_BASE + formulas.CAST_FATIGUE_PER_MAGICKA * ec
        raw *= formulas.fatigue_cost_factor(c.skill("athletics"))
        raw *= inventory.cast_fatigue_factor(c, gd)
        raw *= mastery.cascade_fatigue_factor(c, gd)
        return raw
    assert magic.spell_fatigue_cost(c, gd, sid) == max(1, round(spell_raw()))      # 沒超重同舊
    for o in OS:
        m = 1.0 + 2.0 * _u(o)
        with _over(o):
            assert combat.attack_fatigue_cost(c, gd) == base * m, o
            assert combat.attack_fatigue_cost(c) == bare, o                         # 舊呼叫端不帶 gamedata → 不動
            c.fatigue = c.max_fatigue
            combat.player_vanish_cost(c, gd)
            assert abs((c.max_fatigue - c.fatigue) - vanish0 * m) < 1e-9, o
            c.fatigue = c.max_fatigue
            combat.player_vanish_cost(c)
            assert abs((c.max_fatigue - c.fatigue) - vanish0) < 1e-9, o
            assert magic.spell_fatigue_cost(c, gd, sid) == max(1, round(spell_raw() * m)), o
    assert combat.attack_fatigue_cost(c, gd) == base                                # 還原後回到原值(沒有殘留)


def test_flee_and_stealth_retreat_are_cut_after_their_caps_and_never_below_the_old_floors():
    foe = _foe()
    c = _char()
    p0, r0 = combat.flee_probability(c, foe, gd), combat.stealth_retreat_chance(c, [foe], gd)
    for o in OS:
        pen = 0.6 * _u(o)
        with _over(o):
            assert combat.flee_probability(c, foe, gd) == max(formulas.FLEE_FLOOR, p0 - pen), o
            assert combat.stealth_retreat_chance(c, [foe], gd) == max(0.10, r0 - pen), o
            assert combat.flee_probability(c, foe) == p0 and combat.stealth_retreat_chance(c, [foe]) == r0   # 不帶 gamedata → 不動
    fast = _char()                                                                  # 快手貼 0.95 緩肩 → 超重照樣被減(不被遮蔽)
    fast.attributes["speed"], fast.attributes["agility"] = 200, 100
    pf = combat.flee_probability(fast, foe, gd)
    assert pf > 0.9
    with _over(0.25):
        assert combat.flee_probability(fast, foe, gd) == pf - 0.6 * _u(0.25)
    with _over(1.0):                                                                # 封頂:恰回到既有下限
        slow = _char()
        slow.attributes["speed"] = 5
        assert combat.flee_probability(slow, _foe("bandit"), gd) >= formulas.FLEE_FLOOR


def _maxed_hitter():
    c = _char()
    for s in c.skills:
        c.skills[s] = 100
    c.attributes["agility"] = 100
    return c


def test_hit_penalty_is_after_the_cap_keeps_the_sneak_floor_and_preview_equals_the_roll():
    foe = _foe()
    c = _char()
    p0 = combat.plain_attack_hit_chance(c, foe, gd, 1.0)
    for o in OS:
        with _over(o):
            assert combat.plain_attack_hit_chance(c, foe, gd, 1.0) == max(0.05, p0 - 0.3 * _u(o)), o
    hero = _maxed_hitter()                                                          # 被推到 0.95 上限的人:小超重也扣得到(後減,不被上限遮蔽)
    top = combat.plain_attack_hit_chance(hero, foe, gd, 1.0)
    assert top == formulas.HIT_CHANCE_CEIL
    for o in (0.05, 0.25, 1.0):
        with _over(o):
            assert combat.plain_attack_hit_chance(hero, foe, gd, 1.0) == max(0.05, top - 0.3 * _u(o)), o
    with _over(1.0):                                                                # 下限 0.05:封頂時也不會被扣到 0
        weak = _char()
        weak.skills = {k: 0 for k in weak.skills}
        weak.attributes["agility"] = 1
        assert combat.plain_attack_hit_chance(weak, _foe("bandit"), gd, 0.0) >= 0.05
    low = lambda **kw: combat._hit_chain(foe, c, 0, 1.0, {}, 0.0, False, 5.0, formulas.BLOCK_HIT_PENALTY, **kw)
    assert low() == formulas.HIT_CHANCE_FLOOR < E.HIT_FLOOR                 # 前提:本來就在 0.05 以下(非玩家攻擊方沒有玩家端的 ≥ 0.05 夾限)
    assert low(overload_hit=0.30) == low()                                          # 只減不增(審查 C):地板 0.05 不可把更低的命中「抬」上去
    chain = lambda **kw: combat._hit_chain(c, foe, 100, 1.0, {}, 1.0, False, 0.0, formulas.BLOCK_HIT_PENALTY, **kw)
    assert chain(sneaking=True, overload_hit=0.30) >= formulas.SNEAK_ATTACK_HIT_FLOOR      # 偷襲先機不被吃掉(後減放在偷襲下限之前)
    assert chain(overload_hit=0.0) == chain()                                       # 0.0 不進分支
    for o in (0.0, 0.25, 1.0):                                                      # 預覽 = 實擲:recording rng 對真實 resolve_attack
        with _over(o):
            rng = _RecRNG()
            combat.resolve_attack(copy.deepcopy(c), _foe(), gd, rng)
            assert rng.calls[0] == combat.plain_attack_hit_chance(c, _foe(), gd, combat._fatigue_ratio(c)), o


def _foe_hit_chance(foe, hero):
    rng = _RecRNG()
    combat.resolve_attack(copy.deepcopy(foe), copy.deepcopy(hero), gd, rng)      # 對深拷貝打:失手也可能訓練閃避 → 不污染本尊
    return rng.calls[0]


def _hero_evasion(hero):
    return (formulas.dodge_evasion(hero.skill("acrobatics")) + mastery.evasion_bonus(hero, gd)
            + formulas.agility_evasion(combat._agility(hero)) + combat._ride_evasion(hero))


def _mid_foe(hero):
    """挑一隻對該英雄的命中率落在 (0.2, 0.8) 的怪 → 後面的差值不會被 0.03 / 0.95 夾限吃掉。"""
    for cid in sorted(gd.bestiary):
        foe = _foe(cid)
        p = _foe_hit_chance(foe, hero)
        if 0.2 < p < 0.8:
            return foe
    raise AssertionError("找不到命中率落在 (0.2, 0.8) 的怪")


def test_evasion_is_clamped_then_multiplied_so_the_total_cap_cannot_mask_it():
    hero = _char()
    hero.skills["acrobatics"], hero.attributes["agility"] = 60, 70
    foe = _mid_foe(hero)
    e0 = _hero_evasion(hero)
    assert 0.05 < e0 < formulas.EVASION_TOTAL_CAP                                  # 前提:沒碰上限
    p0 = _foe_hit_chance(foe, hero)
    for o in OS:
        mult = 1.0 - 0.6 * _u(o)
        with _over(o):
            p = _foe_hit_chance(foe, hero)
        assert abs((p - p0) - e0 * (1 - mult)) < 1e-9 or p >= 0.95, o              # 被打中的機率上升 = 閃避減少量
    hero.active_effects.append({"kind": "ride_evasion", "evasion": 0.5, "turns": 99})   # 閃避總和衝過 0.42 上限的人
    e1 = _hero_evasion(hero)
    assert e1 > formulas.EVASION_TOTAL_CAP
    foe2 = _mid_foe(hero)
    q0 = _foe_hit_chance(foe2, hero)
    for o in (0.05, 0.25, 1.0):
        mult = 1.0 - 0.6 * _u(o)
        with _over(o):
            q = _foe_hit_chance(foe2, hero)
        assert abs((q - q0) - formulas.EVASION_TOTAL_CAP * (1 - mult)) < 1e-9, o   # 後夾:從「已夾到 0.42」的值起算,小超重也看得到
    hero.fatigue = 0                                                                # 力竭 ×0.5(先)+ 超重(後夾再乘):疊加
    qe = _foe_hit_chance(foe2, hero)
    with _over(0.5):
        qo = _foe_hit_chance(foe2, hero)
    assert abs((qo - qe) - min(formulas.EVASION_TOTAL_CAP, e1 * 0.5) * (1 - (1.0 - 0.6 * _u(0.5)))) < 1e-9
    with _over(1.0):                                                                # 沒有閃避的人:無從再減,不變成負值
        naked = _char()
        naked.skills["acrobatics"], naked.attributes["agility"] = 0, 1
        assert 0.0 <= _foe_hit_chance(_foe(), naked) <= 0.95


# --- 4 真實背包整合 / UI / 訊息 --------------------------------------------------------
def _overloaded_char(extra=0.25):
    c = _char()
    cap = inventory.max_weight(c, gd)
    while inventory.total_weight(c, gd) < cap * (1 + extra):
        inventory.add_item(c, "freight_crate_light", 1)
    return c


def test_real_inventory_overload_matches_the_formula_and_every_view_shows_it():
    c = _char()
    st = _state(c)
    cap, w0 = inventory.max_weight(c, gd), inventory.total_weight(c, gd)
    assert w0 < cap and E.overload(c, gd) == 0.0
    ui._hud_state, ui._hud_gamedata, ui._hud_allies = st, gd, []
    try:
        assert ui._hud_view()["overload"] is None and ui._inventory_view(c, gd)["overload"] is None
        assert ui._shop_view(c, gd, "whiterun", ["iron_sword"])["overload"] is None
        assert ui._sheet_view(c, gd)["overload"] is None and "超重" not in ui._sheet_view(c, gd)["encumbrance_tip"]
        while inventory.total_weight(c, gd) <= cap * 1.25:
            inventory.add_item(c, "freight_crate_light", 1)
        w = inventory.total_weight(c, gd)
        o = (w - cap) / cap
        assert abs(E.overload(c, gd) - o) < 1e-12 and o > 0.25
        e = E.effects(c, gd)
        assert abs(e["u"] - o ** 1.5) < 1e-12 and e["stage"] == E.stage(o) == "沉重"        # 0.25 < o ≤ 0.60
        badge = E.badge(c, gd)
        assert badge["pct"] == round(o * 100) and badge["text"] == f"超重 {round(o * 100)}%·{E.stage(o)}" and badge["tip"] == E.effect_text(e)
        assert ui._hud_view()["overload"] == badge and ui._inventory_view(c, gd)["overload"] == badge
        assert ui._shop_view(c, gd, "whiterun", ["iron_sword"])["overload"] == badge and ui._sheet_view(c, gd)["overload"] == badge
        assert ui._inventory_view(c, gd)["over"] is True                           # 既有欄位不動(test_infohud 依賴)
        tip = ui._sheet_view(c, gd)["encumbrance_tip"]
        assert "超重" in tip and badge["tip"] in tip and f"目前負重 {w:g}" in tip
    finally:
        ui._hud_state = ui._hud_gamedata = ui._hud_allies = None


def test_zero_capacity_counts_as_full_overload_and_game_loop_really_calls_the_warning():
    saved = (inventory.total_weight, inventory.max_weight)
    try:
        inventory.max_weight = lambda c, g=None: 0
        inventory.total_weight = lambda c, g=None: 10
        assert E.overload(None, gd) == E.O_CAP                                      # 容量 ≤ 0 而身上有東西 → 視為滿載超重(不除以 0)
        inventory.total_weight = lambda c, g=None: 0
        assert E.overload(None, gd) == 0.0
    finally:
        inventory.total_weight, inventory.max_weight = saved
    tree = ast.parse((ROOT / "tesrpg/main.py").read_text(encoding="utf-8"))
    loop = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "game_loop")
    assert any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "_warn_overload" for n in ast.walk(loop))   # 每圈真的會報(撿戰利品 / 羽落術到期的下一圈)
    import inspect
    sig = inspect.signature(combat.player_vanish_cost)
    assert list(sig.parameters) == ["player", "gamedata"] and sig.parameters["gamedata"].default is None   # 舊呼叫端 / sim 不帶 → 不動


def test_the_overload_message_fires_once_and_resets_when_back_under_the_cap():
    c = _char()
    st = _state(c)
    msgs = []
    saved = ui.message
    ui.message = lambda t, *a, **k: msgs.append(t)
    try:
        M._warn_overload(st, gd)
        assert msgs == []                                                           # 沒超重:零訊息
        with _over(0.3):
            M._warn_overload(st, gd)
            M._warn_overload(st, gd)
            assert len(msgs) == 1 and "超重 30%·沉重" in msgs[0] and "負重 325/250" in msgs[0] and E.effect_text(E.effects(None, gd)) in msgs[0]
            assert "丟棄" in msgs[0] and "房產倉庫" in msgs[0] and "同伴" in msgs[0]
        M._warn_overload(st, gd)                                                    # 回到上限內 → 重置
        with _over(0.3):
            M._warn_overload(st, gd)
        assert len(msgs) == 2                                                       # 再次超重 → 再報一次
    finally:
        ui.message = saved


def _bare_char(stacks):
    c = _char()
    c.inventory = [{"id": i, "qty": q} for i, q in stacks]
    return c


# 審查(C)發現:十進位恰好等於上限的背包,浮點加總得 250.00000000000003 → 舊判斷 `w <= cap` 為假 → 誤報「超重 1%·吃力 · 影響輕微」。
# 夾具須與 Python 版本無關:舊組(…ruby 8 / amulet 2 / ring 3)只在 3.12 得 250.00000000000003(3.12 的 sum() 對浮點項補償、整數項直接加),
# 3.10 逐項相加得 250.0 → 前提斷言失敗。下面這組在兩種加總法下都得 250.00000000000003(逐項相加 / 3.12 補償加總皆超出上限一點)。
_EDGE_STACKS = [("minor_healing_potion", 2), ("cloth_hood", 48), ("ruby", 3), ("freight_crate_light", 4), ("silver_ring", 2), ("silver_amulet", 1)]


def test_a_pack_exactly_at_the_cap_is_not_overloaded_despite_float_sums():
    from fractions import Fraction
    c = _bare_char(_EDGE_STACKS)
    exact = sum(Fraction(str(gd.item(i)["weight"])) * q for i, q in _EDGE_STACKS)
    cap = inventory.max_weight(c, gd)
    assert exact == cap == 250                                                       # 十進位上正好等於上限
    assert inventory.total_weight(c, gd) > cap, "前提:浮點加總確實比上限多一點(否則這個測試是空轉)"
    assert E.overload(c, gd) == 0.0 and E.badge(c, gd) is None and not inventory.is_overencumbered(c, gd)
    assert ui._inventory_view(c, gd)["over"] is False and ui._inventory_view(c, gd)["overload"] is None
    assert ui._shop_view(c, gd, "whiterun", ["iron_sword"])["over"] is False and ui._shop_view(c, gd, "whiterun", ["iron_sword"])["overload"] is None
    assert "超重!" not in _rich_inventory_text(c)                                    # Rich 退路面板同判
    st = _state(c)
    ui._hud_state, ui._hud_gamedata, ui._hud_allies = st, gd, []
    try:
        assert ui._hud_view()["overload"] is None
    finally:
        ui._hud_state = ui._hud_gamedata = ui._hud_allies = None
    msgs = []
    saved = ui.message
    ui.message = lambda t, *a, **k: msgs.append(t)
    try:
        M._warn_overload(st, gd)
    finally:
        ui.message = saved
    assert msgs == []                                                                # 剛好滿載不提醒
    inventory.add_item(c, "cloth_hood", 1)                                           # 多 1 斤(= 0.4%)就是超重
    assert E.overload(c, gd) > 0 and inventory.is_overencumbered(c, gd)
    assert E.badge(c, gd)["pct"] == 1 and E.badge(c, gd)["stage"] == "吃力"
    inventory.remove_item(c, "cloth_hood", 1)                                        # 容差的上界:多一顆最輕的物品(紅寶石 0.1 斤)也必須算超重
    assert not inventory.is_overencumbered(c, gd)
    inventory.add_item(c, "ruby", 1)
    assert inventory.is_overencumbered(c, gd) and E.overload(c, gd) > 0 and E.badge(c, gd)["pct"] == 1


def test_is_overencumbered_is_the_single_source_for_every_over_flag():
    for o in (0.0, 1e-12, 1e-6, 0.004, 0.3, 1.0, 3.0):
        with _over(o):
            want = E.overload(None, gd) > 0
            assert inventory.is_overencumbered(None, gd) is want, o
    c = _bare_char([("freight_crate_light", 5)])                                    # 250 = 上限 → 沒超重
    assert not inventory.is_overencumbered(c, gd) and ui._inventory_view(c, gd)["over"] is False
    inventory.add_item(c, "cloth_hood", 2)
    assert inventory.is_overencumbered(c, gd) and ui._inventory_view(c, gd)["over"] is True
    assert ui._shop_view(c, gd, "whiterun", ["iron_sword"])["over"] is True            # 商店 / 背包 / Rich 面板 / HUD 共用同一個判斷
    assert "超重!" in _rich_inventory_text(c)
    inventory.remove_item(c, "cloth_hood", 2)
    assert not inventory.is_overencumbered(c, gd) and "超重!" not in _rich_inventory_text(c)


def _rich_inventory_text(c):
    buf = io.StringIO()
    saved, ui.console = ui.console, Console(file=buf, force_terminal=False, width=100)
    web, ui._web = ui._web, None                                                     # 走 Rich 退路(無 web backend)
    try:
        ui.inventory_panel(c, gd)
    finally:
        ui.console, ui._web = saved, web
    return buf.getvalue()


def _long_route_dest(c, hops=3):
    return next(d for d in sorted(gd.world["locations"]) if d != c.location_id and len(world.route_to(c, gd, d) or []) >= hops)


def test_timed_effects_expire_at_every_hop_of_a_long_route_like_manual_travel():
    """審查(C):羽落術 +50 負重是限時效果;長途自動趕路逐跳之間沒有 game_loop 的每圈 update → 到期後後幾跳仍吃舊容量(不超重),
    與手動逐跳不等價。修法 = `_travel_hop` 起點收「所有」到期限時效果(`_expire_timed_effects`,不只飽食)。"""
    dest = _long_route_dest(_char())
    base_cap = inventory.max_weight_parts(_char(), gd)["base"]

    def probe(left):
        c = _char()
        c.skills["athletics"] = 5
        c.inventory = [{"id": "freight_crate_light", "qty": (base_cap + 30) // 50}, {"id": "cloth_hood", "qty": (base_cap + 30) % 50}]
        st = _state(c)
        c.spell_effects = [{"kind": "feather", "expires_at": st.time.absolute_hours() + left}]
        rows = []
        orig = (world.travel, M.maybe_event, world.encounter_chance)

        def spy(char, gamedata, d, time, rng):                   # 每跳 world.travel 被呼叫的當下:羽落術還在嗎、超重多少
            rows.append((E.overload(char, gamedata), world.travel_factor(char, gamedata)))
            return orig[0](char, gamedata, d, time, rng)
        saved = ui.message
        try:
            world.travel, M.maybe_event, world.encounter_chance = spy, (lambda *a, **k: None), (lambda *a, **k: 0.0)
            ui.message = lambda *a, **k: None
            M._travel_route(st, gd, dest)
        finally:
            world.travel, M.maybe_event, world.encounter_chance = orig
            ui.message = saved
        return rows

    long = probe(1000)
    assert len(long) >= 3 and all(o == 0.0 for o, _ in long)                         # 空轉守衛:羽落術夠久 → 每跳都不超重
    short = probe(1)                                                                  # 只剩 1 小時:第一跳吃完就到期
    assert short[0][0] == 0.0                                                         # 第 1 跳起點羽落術還在
    assert all(o > 0 for o, _ in short[1:]), short                                    # 之後每跳起點已收掉 → 超重(30 ÷ 250)
    assert all(abs(o - 30 / base_cap) < 1e-9 for o, _ in short[1:])
    assert all(f > long[0][1] for _, f in short[1:])                                  # 旅速係數真的變慢了


def test_a_long_route_warns_the_moment_loot_makes_you_overloaded():
    """審查(C):長途趕路中途沒有 game_loop 圈,途中撿戰利品超重的提醒原本要等到抵達才出現。修法 = `_travel_route` 每跳後 `_warn_overload`。"""
    c = _char()
    c.inventory = []
    dest = _long_route_dest(c)
    st = _state(c)
    hops, msgs = [], []

    def fake_hop(state, gamedata, hop):
        hops.append(hop)
        if len(hops) == 1:
            state.player.inventory.append({"id": "freight_crate_light", "qty": 10})   # 第一跳途中撿到 500 斤 → 超重
        return "ok"
    orig, saved = M._travel_hop, ui.message
    try:
        M._travel_hop = fake_hop
        ui.message = lambda t, *a, **k: msgs.append((len(hops), t))
        M._travel_route(st, gd, dest)
    finally:
        M._travel_hop, ui.message = orig, saved
    warns = [(n, t) for n, t in msgs if "超重" in t and "負重" in t]
    assert len(hops) >= 3 and len(warns) == 1 and warns[0][0] == 1, (len(hops), warns)   # 第 1 跳之後就報、整段只報一次


def test_player_text_says_overweight_not_overload_and_vanish_callers_pass_gamedata():
    # 2026-12-03 改名:玩家文字一律「超重」;「超載」不得再出現在玩家看得到的字串(AST 掃字串常數,不掃註解)。
    # 例外:bestiary.json 的怪物招式「蒸汽超載」是另一個意思(蒸汽魔像的過熱),不在掃描範圍。
    for rel in ("tesrpg/ui/console.py", "tesrpg/main.py", "tesrpg/systems/encumbrance.py", "tesrpg/systems/meals.py",
                "tesrpg/systems/combat.py", "tesrpg/systems/world.py", "tesrpg/systems/inventory.py"):
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
        bad = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and "超載" in n.value]
        assert not bad, (rel, bad)
    assert "超載" not in (ROOT / "tesrpg/web/static/index.html").read_text(encoding="utf-8")
    assert "超載" not in (ROOT / "tesrpg/data/codex.json").read_text(encoding="utf-8")
    calls = [n for n in ast.walk(ast.parse((ROOT / "tesrpg/main.py").read_text(encoding="utf-8")))
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "player_vanish_cost"]
    assert len(calls) == 2 and all(len(n.args) == 2 for n in calls)                # 正式呼叫端都帶 gamedata,超重才吃得到


# --- 5 文件數字對帳 ---------------------------------------------------------------------
def _codex_text(heading):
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


def test_docs_state_the_shipped_numbers_and_the_crate_text_is_corrected():
    text = _codex_text("負重與超重")
    assert text, "codex 缺「負重與超重」"
    must = ["力量 ×5", "羽落術", "鞍袋", f"到超重 {round(E.O_CAP * 100)}%", "凸曲線", "沒有上限", "攻擊、隱遁、施法與招式的固定耗體", "盾反", "名目係數", "大多是武器護甲"]
    for name, o in (("10%", 0.10), ("25%", 0.25), ("50%", 0.50), ("100%", 1.0)):         # 表格每一列都由常數算出
        with _over(o):
            must.append(f"{name}:{E.effect_text(E.effects(None, gd))}")
    for s in must:
        assert s in text, s
    for s in ("吃力", "沉重", "不堪重負", "命中", "閃避", "逃跑", "旅行", "體力"):
        assert s in text, s
    assert "九成" not in text and "封頂" not in text, "舊措辭(九成是武器護甲 / 超重比例封頂)已改"      # 審查:實測約 80%;「封頂」會被讀成「最多只能背兩倍」
    assert "超重 N%" in _codex_text("頂部狀態列") or any("超重 N%" in str(b) for cat in gd.codex.values() if isinstance(cat, dict)
                                                       for b in cat.get("sections", []) if "頂部狀態列" in str(b)), "HUD 說明要提到超重徽章"
    market = _codex_text("行情")
    assert "撿不了戰利品" not in market and "貨箱" in market                            # 舊說明與程式不符(戰利品根本不檢查負重)
    readme = [ln for ln in (ROOT / "README.md").read_text(encoding="utf-8").splitlines() if "超重" in ln]
    assert readme and "命中" in readme[0] and "閃避" in readme[0]
    buffs = (ROOT / "BUFFS.md").read_text(encoding="utf-8")
    assert "### 超重懲罰" in buffs and "encumbrance" in buffs and "u = min(o, 1)^1.5" in buffs


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_overload_r232 OK")
