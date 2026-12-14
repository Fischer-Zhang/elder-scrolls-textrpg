"""R235:體力不足改「過半才開始 + 凸曲線」+ 閃避併入同一條曲線(E1)的守衛。

背景:R197 以前,體力懲罰從滿體力起算、線性;閃避則是「fatigue ≤ 0 → ×0.5」一步砍半的懸崖(R141)。使用者要:不累時能全力戰鬥、
體力越少越發揮不出全力(非線性)、閃避率不該進懸崖、目的是讓刺客更需要管理體力。→ 命中 / 法效 / 閃避共用 `formulas.fatigue_curve`
(KNEE 50% · EXP 1.5);空體終點與 R141 / R197 的「力竭」數值完全相同(歸零那一點不動);閃避算式收成 `combat.player_evasion` 單一出處。
守衛:
  1. 拍板的常數值(改任一個 = 動戰鬥常數,須先問使用者 + 重跑 sim)。
  2. 曲線形狀:過半 = 0、空體 = 1、單調、凸(非線性)、門檻處斜率 0(無折角)、指定點數值、夾 [0, 1]。
  3. 三條折減共用曲線,各自空體終點不變(命中 −0.25 / 法效 ×0.75 / 閃避 ×0.5);過半體力三者皆逐位元組 = 滿體力。
  4. 閃避單一出處:player_evasion 的次序 = 總和 → 體力曲線 → R191 歸零 → R232 超重(先夾再乘);
     邊界(無體力池 / 負值 / 超上限 / 非玩家);對真實 resolve_attack 的擲骰引數逐點對帳(跨構築 / 超重 / 頂上限)。
  5. 標籤預覽 = 實擲:view["evasion"] = 滿體力 vs 出招後體力的「真實敵方命中率差」;被上限吸收的損失不算;
     標籤 chip / tip / 紅字門檻。
"""
import copy
from contextlib import contextmanager

from tesrpg import formulas
from tesrpg.systems import combat, encumbrance, inventory
import tesrpg.ui.console as ui
from tests import test_r197_fatigue_breath as R      # 沿用其建構 / 預覽 / 記錄 RNG 輔助

gd = R.gd
CAP = formulas.EVASION_TOTAL_CAP


@contextmanager
def _over(o, cap=1000.0):
    """把容量與總重 patch 成「超重比例恰為 o」;離開必還原(其他測試模組同進程,不可洩漏)。"""
    saved = (inventory.total_weight, inventory.max_weight)
    inventory.max_weight = lambda c, g=None: cap
    inventory.total_weight = lambda c, g=None: cap * (1 + o)
    try:
        yield
    finally:
        inventory.total_weight, inventory.max_weight = saved


def _defender(extra_evasion=0.0):
    """高閃避玩家:雜技 100 + 敏捷 100(總和約 0.27,低於 0.42 夾限);extra_evasion 以騎射閃避效果疊上去。"""
    c = R._build("iron_dagger", {"blade": 80, "acrobatics": 100}, agility=100)
    c.fatigue = c.max_fatigue
    if extra_evasion:
        c.active_effects.append({"kind": "ride_evasion", "evasion": extra_evasion, "turns": 99})
    return c


def _weak_foe(skill, agility):
    """R243:合成弱敵(命中率本來就貼著下限)。取 mudcrab 模板,只把攻擊技能 / 敏捷改成指定值。"""
    f = R._foe("mudcrab")
    f.agility = agility
    f.attack = dict(f.attack, skill=skill)
    return f


def _enemy_hit_chance(player, fatigue, enemy="bandit"):
    """真實 resolve_attack(怪打玩家)擲命中時的機率:取第一個 rng.chance 的引數(= 實際命中率)。
    enemy 可為怪物 id,或已建好的 Creature(合成弱敵用)。"""
    p, foe = copy.deepcopy(player), (R._foe(enemy) if isinstance(enemy, str) else copy.deepcopy(enemy))
    p.fatigue = fatigue
    rng = R._RecRNG(result=False)
    combat.resolve_attack(foe, p, gd, rng)
    return rng.ps[0]


def _raw_evasion(p):
    """總和(未夾限、未計體力 / R191 / R232):與 player_evasion 第 1 步同式(規格重述,供次序守衛)。"""
    return (formulas.dodge_evasion(p.skill("acrobatics")) + combat.mastery.evasion_bonus(p, gd)
            + formulas.agility_evasion(combat._agility(p)) + combat._ride_evasion(p))


# --- 1. 拍板的常數 -----------------------------------------------------------
def test_constants_are_the_values_signed_off():
    assert formulas.FATIGUE_PENALTY_KNEE == 0.5 and formulas.FATIGUE_PENALTY_EXP == 1.5
    assert formulas.FATIGUE_HIT_PENALTY == 0.25 and formulas.CAST_FATIGUE_POWER_PENALTY == 0.25
    assert formulas.FATIGUE_EVASION_PENALTY == 0.5
    assert combat.FATIGUE_TAG_MIN == 0.01 and combat.FATIGUE_TAG_RED == 0.10


# --- 2. 曲線形狀 -------------------------------------------------------------
def test_curve_deadzone_endpoints_monotone_convex_and_smooth():
    c, k_ = formulas.fatigue_curve, formulas.FATIGUE_PENALTY_KNEE
    for r in (1.0, 0.9, 0.75, 0.5, k_, 2.0):
        assert c(r) == 0.0                                                 # 過半(含門檻)完全不受影響;超過 1 夾住
    assert c(0.0) == 1.0 and c(-3.0) == 1.0                                # 空體到頂;負值夾 0
    vals = [c(i / 400) for i in range(0, 401)]
    assert all(a >= b for a, b in zip(vals, vals[1:]))                     # 單調遞減(r 越低 c 越大)
    pts = [c(r) for r in (0.4, 0.3, 0.2, 0.1, 0.0)]
    steps = [b - a for a, b in zip(pts, pts[1:])]
    assert all(s2 > s1 for s1, s2 in zip(steps, steps[1:])), steps         # 凸:每多掉 10% 體力,多損失的越來越多(非線性)
    assert c(k_ / 2) < 0.5 - 0.1                                           # 線性的中點會是 0.5;這條明顯在線下
    eps = 1e-6
    assert (c(k_ - eps) - c(k_)) / eps < 1e-2                              # 門檻處斜率 ≈ 0 → 無折角
    for r, want in ((0.4, 0.0894427), (0.3, 0.2529822), (0.2, 0.4647580), (0.1, 0.7155418)):
        assert abs(c(r) - want) < 1e-6, (r, c(r))                          # 指定點(KNEE 0.5、EXP 1.5)獨立數值


# --- 3. 三條折減共用曲線、空體終點不變 ----------------------------------------
def test_three_penalties_share_the_curve_and_keep_their_empty_endpoints():
    for r in (0.0, 0.05, 0.1, 0.25, 0.4, 0.5, 0.8, 1.0):
        c = formulas.fatigue_curve(r)
        assert formulas.fatigue_hit_penalty(r) == c * formulas.FATIGUE_HIT_PENALTY
        assert formulas.cast_fatigue_power_factor(r) == 1.0 - c * formulas.CAST_FATIGUE_POWER_PENALTY
        assert formulas.fatigue_evasion_factor(r) == 1.0 - c * formulas.FATIGUE_EVASION_PENALTY
    assert formulas.fatigue_hit_penalty(0.0) == 0.25                       # 空體終點 = R141 / R197 的「力竭」數值(歸零那一點不動)
    assert formulas.cast_fatigue_power_factor(0.0) == 0.75
    assert formulas.fatigue_evasion_factor(0.0) == 0.5
    for r in (0.5, 0.75, 1.0):                                             # 過半體力:三者都逐位元組 = 滿體力
        assert formulas.fatigue_hit_penalty(r) == 0.0
        assert formulas.cast_fatigue_power_factor(r) == 1.0
        assert formulas.fatigue_evasion_factor(r) == 1.0


# --- 4. 閃避單一出處 ---------------------------------------------------------
def test_player_evasion_order_is_sum_then_fatigue_then_r191_then_r232():
    p = _defender()
    raw = _raw_evasion(p)
    assert 0.2 < raw < CAP                                                 # 前提:高閃避但未頂上限(否則看不出次序)
    for ratio in (1.0, 0.7, 0.5, 0.4, 0.2, 0.0):
        p.fatigue = ratio * p.max_fatigue
        assert combat.player_evasion(p, gd) == raw * formulas.fatigue_evasion_factor(ratio), ratio
        assert combat.player_evasion(p, gd, ratio) == combat.player_evasion(p, gd), ratio       # 預覽傳比例 = 實擲讀自身體力
    for ratio in (0.5, 0.7, 1.0):                                          # 過半 = 與舊行為(fatigue > 0)逐位元組同:不乘任何東西
        p.fatigue = ratio * p.max_fatigue
        assert combat.player_evasion(p, gd) == raw
    # R232 超重:體力折減在「夾限之前」、超重乘數在「夾限之後」(先夾再乘)
    big = _defender(extra_evasion=0.4)                                     # 總和 ≈ 0.67 → 超過上限,才分得出先夾後乘
    raw_big = _raw_evasion(big)
    assert raw_big > CAP
    with _over(0.3):
        em = encumbrance.evasion_mult(big, gd)
        assert em < 1.0
        for ratio in (1.0, 0.3, 0.0):
            big.fatigue = ratio * big.max_fatigue
            want = min(CAP, raw_big * formulas.fatigue_evasion_factor(ratio)) * em
            assert combat.player_evasion(big, gd) == want, ratio


def test_overextended_defender_has_no_evasion_whatever_the_fatigue():
    p = _defender()
    p.active_effects.append({"kind": "overextended", "turns": 1})          # R191 搏命連斬:還擊期間門戶大開
    for ratio in (0.0, 0.3, 1.0):
        p.fatigue = ratio * p.max_fatigue
        assert combat.player_evasion(p, gd) == 0.0
    R._set_swing_ratio(p, 0.2)
    v = combat.fatigue_penalty_view(p, gd, [R._foe("bandit")])
    assert v is None or v["evasion"] == 0.0                                # 預覽同(來不及閃 → 沒有「閃避損失」可言;命中飽和時整個標籤都不出現)


def test_evasion_boundaries_no_pool_negative_fatigue_over_cap_and_non_player():
    p = _defender()
    base = combat.player_evasion(p, gd, 1.0)
    assert base > 0.2
    p.max_fatigue, p.fatigue = 0, 0
    assert combat.player_evasion(p, gd) == base * 0.5                      # 無體力池 = 力竭(同舊 fatigue ≤ 0 → ×0.5);不沿用 _fatigue_ratio 的回退 1.0
    p.max_fatigue, p.fatigue = 100, -7
    assert combat.player_evasion(p, gd) == base * 0.5                      # 負值夾 0
    p.fatigue = 1e9
    assert combat.player_evasion(p, gd) == base                            # 超過上限夾 1
    assert combat.player_evasion(R._foe("bandit"), gd) == 0.0              # 非玩家恆 0
    zero = R._build("iron_sword", {"blade": 40}, agility=20)               # 沒有任何閃避來源 → 恆 0(不因體力曲線憑空生出)
    zero.skills["acrobatics"] = 0
    assert _raw_evasion(zero) == 0.0                                       # 前提(R235 審查 F2:原敏捷 40 → 0.02,斷言退化成「自己 ≤ 自己」→ 空轉)
    for r in (1.0, 0.5, 0.3, 0.0):
        assert combat.player_evasion(zero, gd, r) == 0.0, r


def test_player_evasion_is_what_resolve_attack_really_uses():
    """E1 核心對帳:敵方擲命中的機率,「滿體力 vs 各體力」的差 = player_evasion 的最終閃避差(經 EVASION_TOTAL_CAP);
    跨構築(高 / 低閃避、頂上限)× 超重(無 / 0.3)× 多個體力點;並確認擲骰機率沒落在命中上下限(否則差會被夾掉)。"""
    makers = {"高閃避": _defender, "低閃避": lambda: R._build("iron_sword", {"blade": 40}), "頂上限(騎射加持)": lambda: _defender(0.4)}
    foe = "arena_champion"      # 滿體力命中率對三種構築都落在 (0.08, 0.85)(bandit 對頂上限構築會被夾在地板 0.03 → 看不出差);換怪時下方前提斷言會提醒
    n = 0
    for label, make in makers.items():
        p = make()
        for over in (0.0, 0.3):
            with _over(over):
                full_p = _enemy_hit_chance(p, p.max_fatigue, foe)
                e_full = min(CAP, combat.player_evasion(p, gd, 1.0))
                assert formulas.HIT_CHANCE_FLOOR + 0.05 < full_p < formulas.HIT_CHANCE_CEIL - 0.1, (label, over, full_p)
                for ratio in (0.0, 0.05, 0.1, 0.25, 0.45, 0.5, 0.8):
                    p2 = copy.deepcopy(p)
                    p2.fatigue = ratio * p2.max_fatigue
                    got = _enemy_hit_chance(p, p2.fatigue, foe) - full_p       # 體力越低 → 閃避越少 → 敵人越容易打中(差為正)
                    want = e_full - min(CAP, combat.player_evasion(p2, gd))
                    assert abs(got - want) < 1e-12, (label, over, ratio, got, want)
                    n += 1
    assert n == 3 * 2 * 7
    # 空轉守衛:確實有「差 > 0」(體力曲線真的咬到)、也有「差 = 0」(過半體力 / 被上限吸收)
    p = _defender()
    assert _enemy_hit_chance(p, 0.1 * p.max_fatigue) - _enemy_hit_chance(p, p.max_fatigue) > 0.05
    assert _enemy_hit_chance(p, p.max_fatigue) == _enemy_hit_chance(p, 0.5 * p.max_fatigue)


# --- 5. 標籤預覽 = 實擲 ------------------------------------------------------
def test_view_evasion_equals_the_real_enemy_hit_chance_gap_after_my_swing():
    foe = R._foe("bandit")
    p = _defender()
    R._set_swing_ratio(p, 0.2)                                             # 出招後的體力比例 = 0.2
    v = combat.fatigue_penalty_view(p, gd, [foe])
    after = copy.deepcopy(p)
    combat.player_attack_cost(after, gd)                                   # 真實流程:先扣體,敵人才打
    got = _enemy_hit_chance(after, after.fatigue) - _enemy_hit_chance(p, p.max_fatigue)     # 出招後體力 vs 滿體力:敵人命中率多了多少
    assert v["evasion"] > 0.03 and abs(v["evasion"] - got) < 1e-12, (v["evasion"], got)
    assert abs(v["evasion_mult"] - formulas.fatigue_evasion_factor(0.2)) < 1e-9
    # 被上限吸收的損失不算:總和遠超上限 → 力竭也只是從「頂上限」掉到仍 ≥ 上限
    capped = _defender(extra_evasion=0.9)
    capped.fatigue = 0
    v = combat.fatigue_penalty_view(capped, gd, [foe])
    assert v["exhausted"] is True and v["evasion"] == 0.0
    [t] = R._fatigue_tags(R._view(capped, enemies=[foe])["me"]["tags"])
    assert "閃避" not in t["s"]                                            # 沒有實際損失 → 不亮「閃避−N%」


def test_view_evasion_is_an_upper_bound_of_the_real_gap_and_exact_for_strong_enemies():
    """R235 審查 F1:預覽「閃避−N%」不逐敵走命中鏈 → 對「命中率本來就貼著下限」的弱敵會高估(夾限只縮小差值),但永不低估;
    對強敵逐位元相等。顯示文字因此寫「最多 +N」。"""
    names = ("arena_champion", "mehrunes_dagon_true", "wild_boar", "giant_rat", "mudcrab")
    # R243:敏捷差改軟上限後,敏捷 100 的高閃避玩家對「真實怪」的敏捷減免最多 −0.15 → 對這個夾具(`_defender()`,總閃避約 0.27)
    # 沒有任何真實怪的命中率會貼到下限(審查實測:同夾具再加 0.1 閃避時 164 隻裡仍有 4 隻貼地板,加 0.2 時 22 隻);
    # 原「弱敵被命中下限吸收」的空轉守衛因此改用合成弱敵(技能 0 / 8 的 mudcrab 變體)證明吸收真的會發生。
    weak = {"合成弱敵 技能0": _weak_foe(0, 0), "合成弱敵 技能8": _weak_foe(8, 25)}
    p = _defender()
    R._set_swing_ratio(p, 0.1)
    foes = [R._foe(n) for n in names] + list(weak.values())
    v = combat.fatigue_penalty_view(p, gd, foes)
    after = copy.deepcopy(p)
    combat.player_attack_cost(after, gd)                                   # 真實流程:先扣體,敵人才打
    gaps = {n: _enemy_hit_chance(after, after.fatigue, n) - _enemy_hit_chance(p, p.max_fatigue, n) for n in names}
    gaps.update({k: _enemy_hit_chance(after, after.fatigue, f) - _enemy_hit_chance(p, p.max_fatigue, f) for k, f in weak.items()})
    for n, g in gaps.items():
        assert g <= v["evasion"] + 1e-12, (n, g, v["evasion"])             # 永不低估
    assert abs(gaps["arena_champion"] - v["evasion"]) < 1e-12 and abs(gaps["mehrunes_dagon_true"] - v["evasion"]) < 1e-12
    assert gaps["合成弱敵 技能0"] < v["evasion"] - 0.05 and gaps["合成弱敵 技能8"] < v["evasion"] - 0.01, gaps   # 空轉守衛:弱敵確實被命中下限吸收
    [t] = R._fatigue_tags(R._view(p, enemies=foes)["me"]["tags"])
    assert "最多 +" in t["tip"]                                            # 文字承認這是上界


def test_card_tag_evasion_chip_numbers_tip_and_red_threshold():
    foe = R._foe("bandit")
    p = _defender()
    R._set_swing_ratio(p, 0.3)
    v = combat.fatigue_penalty_view(p, gd, [foe])
    [t] = R._fatigue_tags(R._view(p, enemies=[foe])["me"]["tags"])
    assert ui.pct(v["evasion"]) >= 1 and f"閃避−{ui.pct(v['evasion'])}%" in t["s"]
    assert f"閃避值 ×{v['evasion_mult']:.2f}" in t["tip"] and "個百分點" in t["tip"] and "42% 閃避上限" in t["tip"]
    # 力竭:終點 ×0.50(與 R141 原值相同),且 tip 不再有「閃避減半」這個懸崖字樣
    p.fatigue = 0
    v = combat.fatigue_penalty_view(p, gd, [foe])
    [t] = R._fatigue_tags(R._view(p, enemies=[foe])["me"]["tags"])
    assert v["evasion_mult"] == 0.5 and t["s"].startswith("力竭") and "閃避值 ×0.50" in t["tip"] and "閃避減半" not in t["tip"]
    # 紅字:閃避損失 ≥ 10pp 就轉紅(即使命中 / 法效都不到門檻)—— 用命中本就飽和的高閃避構築
    sat = R._build("hunting_bow", {"marksman": 100, "acrobatics": 100}, agility=100)
    sat.active_effects.append({"kind": "ride_evasion", "evasion": 0.15, "turns": 99})
    R._set_swing_ratio(sat, 0.05)
    v = combat.fatigue_penalty_view(sat, gd, [foe])
    assert v["hit"] < combat.FATIGUE_TAG_RED and not v["caster"] and v["evasion"] >= combat.FATIGUE_TAG_RED, v
    [t] = R._fatigue_tags(R._view(sat, enemies=[foe])["me"]["tags"])
    assert t["good"] is False and "閃避−" in t["s"]
    # 對照:小損失 → 中性色
    R._set_swing_ratio(sat, 0.4)
    v = combat.fatigue_penalty_view(sat, gd, [foe])
    if v is not None and ui.pct(v["evasion"]) >= 1:
        [t] = R._fatigue_tags(R._view(sat, enemies=[foe])["me"]["tags"])
        assert v["evasion"] < combat.FATIGUE_TAG_RED and t["good"] is None


def test_chip_and_red_follow_the_displayed_rounded_numbers():
    """R235 審查 N4 / N5:各項 chip 的出現與紅字都看「畫面上顯示的整數百分比」(四捨五入 `ui.pct`):顯示 ≥1% 才出 chip(1% 邊界)、
    顯示 ≥10% 就紅(原用原始值 → 9.6% 顯示「命中−10%」卻不紅)。以替身 fatigue_penalty_view 精準控制原始值。"""
    p = _defender()
    saved = combat.fatigue_penalty_view

    def tag(**kw):
        view = {"hit": 0.05, "hit_nominal": 0.05, "power": 0.0, "caster": False, "exhausted": False,
                "evasion": 0.0, "evasion_mult": 0.9}
        view.update(kw)
        combat.fatigue_penalty_view = lambda *_a, **_k: view
        try:
            [t] = ui._player_state_tags(p, gd, [])
            return t
        finally:
            combat.fatigue_penalty_view = saved

    # 1% 邊界:原始 0.49% 顯示 0 → 不出閃避 chip;0.51% 顯示 1 → 出「閃避−1%」
    assert "閃避" not in tag(evasion=0.0049)["s"]
    assert "閃避−1%" in tag(evasion=0.0051)["s"]
    # 10% 邊界(三個來源各自):顯示 9% → 中性色;顯示 10% → 紅
    for key, label, extra in (("evasion", "閃避", {}), ("hit", "命中", {}), ("power", "法效", {"caster": True})):
        lo, hi = tag(**{key: 0.0949}, **extra), tag(**{key: 0.0951}, **extra)
        assert f"{label}−9%" in lo["s"] and lo["good"] is None, (key, lo)
        assert f"{label}−10%" in hi["s"] and hi["good"] is False, (key, hi)
    assert tag(exhausted=True, hit=0.0, hit_nominal=0.0)["good"] is False       # 力竭一律紅


def test_view_without_gamedata_has_no_evasion_part_and_does_not_crash():
    p = _defender()
    R._set_swing_ratio(p, 0.1)
    v = combat.fatigue_penalty_view(p, None)                               # HUD 尚未接上 gamedata:閃避算不出 → 0,不崩
    assert v["evasion"] == 0.0 and abs(v["evasion_mult"] - formulas.fatigue_evasion_factor(0.1)) < 0.05


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_fatigue_curve_r235 OK")
