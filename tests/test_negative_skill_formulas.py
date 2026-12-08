"""負的有效技能不得讓公式反向(2026-12-08 修正,不編 R 號):

盤點抓到:疾病「共濟失調」ataxia(潛行 −8、開鎖 −10)由沙地響尾蛇(danger 1 / L1 / 沙漠,每次命中 20% 傳染)傳染;
戰士 / 法師 / 騎士的潛行底值只有 5 → 有效潛行 −3。`formulas.sneak_attack_multiplier` 把潛行值直接餵 `_soft_cap(…, knee=0)`,
而 `_soft_cap` 在值 ≤ knee 時原樣回傳(負側斜率是正側的 36 倍;其他呼叫端都先 `max(0, …)`)→ 潛行 −1 → ×0.0、−3 → ×−2.0,
戰報「致命一擊造成 1 傷害(×-2.0)」(騎士偷襲命中平均 12.66 → 1.00,盜賊只少 11%)。
`dodge_evasion` 同型(雜技為負時回傳 ≤ −1 的負閃避 → 對手命中被加成),目前沒有負雜技來源,防禦性一併修。
修法:兩處都先把有效技能夾 0 → 潛行 ≤ 0 恆為 ×1.0(R70「潛行 0 → ×1.0」)、雜技 ≤ 0 恆為 0 閃避;≥ 0 的輸入逐位元組不變。
刻意沒動 `Character.skill()`:有效技能仍可為負(命中 / 撬鎖 / 隱遁等公式照舊線性吃負值),只是「技能換來的加成」不會低於零加成。"""

from tesrpg import formulas
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import combat, diseases, stats

gd = get_gamedata()


# --- 純公式 ---------------------------------------------------------------
def test_sneak_multiplier_is_flat_one_below_zero():
    """修前:f(−1) = 0.0、f(−3) = −2.0、f(−30) = −29.0。"""
    for x in range(-300, 1):
        assert formulas.sneak_attack_multiplier(x) == 1.0, x


def test_sneak_multiplier_is_monotone_and_never_below_one():
    prev = None
    for x in range(-300, 401):
        m = formulas.sneak_attack_multiplier(x)
        assert m >= 1.0, (x, m)
        assert prev is None or m >= prev, (x, prev, m)
        prev = m


def test_sneak_multiplier_unchanged_for_non_negative_skill():
    """≥ 0 逐位元組不變:對照修前公式(1 + _soft_cap(x, 0, …))+ R70 錨點(50→×2.17、100→×3.0、200→×4.0)。"""
    for x in range(0, 401):
        old = 1.0 + formulas._soft_cap(x, 0, formulas.SNEAK_MULT_SOFT_SLOPE, formulas.SNEAK_MULT_SOFT_CEIL)
        assert formulas.sneak_attack_multiplier(x) == old, x
    assert abs(formulas.sneak_attack_multiplier(50) - 2.17) < 0.01
    assert abs(formulas.sneak_attack_multiplier(100) - 3.0) < 0.01
    assert abs(formulas.sneak_attack_multiplier(200) - 4.0) < 0.01


def test_dodge_evasion_is_zero_below_zero_and_never_boosts_the_attacker():
    """修前:f(−1) = −1.0、f(−3) = −3.0 → hit_chance 的 `chance -= min(cap, evasion)` 變成加上 3.0(必中)。"""
    for x in range(-300, 1):
        assert formulas.dodge_evasion(x) == 0, x
    plain = formulas.hit_chance(60, 40, 40, 1.0)
    for x in (-1, -3, -50):
        assert formulas.hit_chance(60, 40, 40, 1.0, defender_evasion=formulas.dodge_evasion(x)) == plain, x


def test_dodge_evasion_is_monotone_and_unchanged_for_non_negative_skill():
    prev = None
    for x in range(-300, 401):
        e = formulas.dodge_evasion(x)
        assert prev is None or e >= prev, (x, prev, e)
        prev = e
    for x in range(0, 401):
        old = formulas._soft_cap(x, 0, formulas.DODGE_EVASION_SLOPE, formulas.DODGE_EVASION_CEIL)
        assert formulas.dodge_evasion(x) == old, x
    assert 0 < formulas.dodge_evasion(100) < formulas.DODGE_EVASION_CEIL


# --- 整合:共濟失調的非潛行職業(真 resolve_attack / 預覽)-----------------------
def _knight(ataxia: bool):
    c = build_character(gd, name="t", sex="male", race="nord", birthsign="warrior", class_id="knight")
    stats.recompute_max_resources(c, gd, restore_full=True)
    if ataxia:
        st = GameState(player=c, rng=RNG(1), time=GameTime())
        assert diseases.contract(c, st, gd, "ataxia")
    return c


def _foe(seed: int):
    f = combat.spawn_creature(gd, "bandit", RNG(seed))
    f.agility = 1               # 命中穩定:只看倍率
    f.armor_rating = 0
    return f


def _sneak_hits(c, n: int = 150):
    dmg, mults = [], []
    for seed in range(n):
        ev = combat.resolve_attack(c, _foe(seed), gd, RNG(seed), sneak_attack=True)
        if ev["hit"]:
            dmg.append(ev["damage"])
            mults.append(ev["sneak"])
    assert len(dmg) >= n // 2, len(dmg)
    return dmg, mults


def test_ataxia_knight_sneak_attack_is_not_a_one_damage_strike():
    healthy, sick = _knight(False), _knight(True)
    assert healthy.base_skill("sneak") == sick.base_skill("sneak") < 8          # 非潛行職業:底值 < ataxia 的 8
    assert sick.skill("sneak") < 0                                               # 前提:確實走到負值(不是空轉)
    assert healthy.skill("sneak") == sick.skill("sneak") + 8
    dh, mh = _sneak_hits(healthy)
    ds, ms = _sneak_hits(sick)
    assert min(ms) >= 1.0, sorted(set(ms))                                       # 修前:−2.0
    assert min(ds) > 1 and sum(ds) / len(ds) >= 0.8 * (sum(dh) / len(dh)), (sum(ds) / len(ds), sum(dh) / len(dh))
    #   修前:平均 1.00(= 健康者的 0.08 倍);修後 ×1.0 對 ×1.14 ≈ 0.88 倍 —— 少 −8 潛行該有的代價,不是崩盤


def test_sneak_damage_preview_matches_the_real_strike_for_ataxia_knight():
    """預覽 = 實擲:偵查用的偷襲傷害估算走同一個倍率函式,不得再估成 1。"""
    healthy, sick = _knight(False), _knight(True)
    foe = _foe(3)
    est_h = combat.estimate_sneak_damage(healthy, gd, foe)
    est_s = combat.estimate_sneak_damage(sick, gd, foe)
    assert est_s >= 0.8 * est_h > 1, (est_s, est_h)


def test_effective_skill_itself_is_still_allowed_to_go_negative():
    """修法在公式、不在 Character.skill():有效技能仍是 base + 各層(含疾病負層),其他公式照舊線性吃負值。"""
    sick = _knight(True)
    assert sick.skill("sneak") == sick.base_skill("sneak") - 8 < 0
    assert sick.skill("security") == sick.base_skill("security") - 10 < 0


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_negative_skill_formulas OK")
