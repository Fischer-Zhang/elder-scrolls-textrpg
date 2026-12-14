"""R243:敏捷差(攻方 − 守方)對命中的增減改「攻守對稱的軟上限」(使用者 2026-12-14 選 S4)的守衛。

背景:敏捷差項自初始提交是無上限的線性 `(攻 − 守) × 0.004`。敏捷 ≥100(誓福 / 飾品 / 藥水…可疊到 ~220)把怪的命中推到地板 0.03,
配點就能到的敏捷 100 已拆掉終局牆(劍士 65→100 對達貢 7%→58%)、R71 群戰紅線在敏捷 ~83 就破。
S4 = 差 ≤25 點(KNEE 0.10)照線性、之後 C1 平滑漸近 ±0.15(CEIL);攻守對稱;元素招與物理招同規則(使用者「元素招跟物理招應該一樣」)。

守衛:
  1. 拍板的常數值(改任一個 = 動戰鬥常數,須先問使用者 + 重跑 sim_assassin / sim_builds / sim_dungeon / sim_monk / sim_reckless)。
  2. 膝點內逐位元組同舊線性(敏捷差 ≤25 點的構築 / 怪 / 同伴,結局完全不變)。
  3. 對稱:反號逐位元相等;命中公式層面「攻守互換」= 兩倍的增減(遠離 0.03 / 0.95 夾限時)。
  4. 膝點之外:壓縮(< 線性)、嚴格遞增、永不抵達 CEIL(浮點下 |差| 超過約 475 點會恰等於 CEIL;遊戲內最大敏捷差約 220)、
     C1 平滑(膝點兩側斜率相接;右導數鎖到 1e-6)、黃金值鎖整條曲線形狀(含斜率)。
  5. 「不白費」下限:敏捷 100 以上仍有正的邊際(R63「每個屬性過 200 仍有意義」;S4 的邊際很小,但不得為 0 或反向)。
  6. hit_chance 確實走 agility_diff_adjust(單一出處;繞過它的重構會紅)。
  7. R71 兩段守衛:最壞夾具 4 bandit 死亡率在敏捷 55 與 100 皆 ≥ 15%(sim_assassin.r243_agility_rates;守衛本身有突變檢查:
     把軟上限換回舊線性,敏捷 100 的死亡率掉到 ~4%,守衛必須紅)。
"""
from tesrpg import formulas

F = formulas
COEF, KNEE, CEIL = F.AGILITY_DIFF_COEF, F.AGILITY_DIFF_KNEE, F.AGILITY_DIFF_CEIL
KNEE_POINTS = round(KNEE / COEF)                     # 25 點


def _old_linear_hit_chance(atk_skill, atk_agility, def_agility, fr, blocking=False, evasion=0.0,
                           block_penalty=F.BLOCK_HIT_PENALTY):
    """R243 前的 formulas.hit_chance:線性敏捷差(其餘各項照現行 —— 體力懲罰走 R235 曲線)。供膝點內逐位元組對帳。"""
    chance = 0.50 + (atk_skill - 25) * 0.006
    chance += (atk_agility - def_agility) * 0.004
    chance -= F.fatigue_hit_penalty(fr)
    if blocking:
        chance -= block_penalty
    chance -= min(F.EVASION_TOTAL_CAP, evasion)
    return max(F.HIT_CHANCE_FLOOR, min(F.HIT_CHANCE_CEIL, chance))


# --- 1. 常數 -------------------------------------------------------------
def test_constants_are_the_user_chosen_s4_values_and_well_formed():
    assert COEF == 0.004 and KNEE == 0.10 and CEIL == 0.15           # 使用者 2026-12-14 選 S4;改值 = 動戰鬥常數,須先問使用者 + 重跑 sim
    assert KNEE < CEIL                                               # 軟上限的前提(knee 之後才有「剩餘空間」可漸近)
    assert KNEE_POINTS == 25                                         # 敏捷差 25 點內照舊(文件與玩家說明都寫 25)
    assert CEIL < 0.25                                               # 刻意比「一般怪平均額度 0.25(命中 70% − 閃避上限 42% − 地板 3%)」更緊


# --- 2. 膝點內逐位元組同舊線性 ------------------------------------------------
def test_within_the_knee_it_is_byte_identical_to_the_old_linear_formula():
    n = 0
    for skill in (0, 25, 50, 75, 100, 130):
        for def_agi in (25, 40, 55, 100, 150):
            for d in range(-KNEE_POINTS, KNEE_POINTS + 1):           # 含兩個端點:恰 25 點仍是線性(value <= knee 原值回傳)
                for fr in (0.0, 0.3, 0.5, 1.0):
                    for blocking in (False, True):
                        for evasion in (0.0, 0.2, 0.6):
                            new = F.hit_chance(skill, def_agi + d, def_agi, fr, blocking, evasion)
                            old = _old_linear_hit_chance(skill, def_agi + d, def_agi, fr, blocking, evasion)
                            assert new == old, (skill, def_agi, d, fr, blocking, evasion, new, old)   # 逐位元組(==,不是近似)
                            n += 1
    assert n == 6 * 5 * (2 * KNEE_POINTS + 1) * 4 * 2 * 3          # 防空轉:格點數對得上


def test_adjust_itself_equals_the_old_linear_term_inside_the_knee():
    for def_agi in (0, 30, 77, 100):
        for d in range(-KNEE_POINTS, KNEE_POINTS + 1):
            assert F.agility_diff_adjust(def_agi + d, def_agi) == d * 0.004, (def_agi, d)


# --- 3. 對稱 --------------------------------------------------------------
def test_adjust_is_exactly_antisymmetric_and_zero_at_equal_agility():
    for a in (0, 10, 40, 100, 220):
        assert F.agility_diff_adjust(a, a) == 0.0
        for d in range(1, 301):
            assert F.agility_diff_adjust(a + d, a) == -F.agility_diff_adjust(a, a + d), (a, d)   # 逐位元相等:攻守兩側同一條曲線


def test_swapping_attacker_and_defender_doubles_the_adjustment_in_hit_chance():
    """公式層面的對稱:同一組技能 / 敏捷,攻守互換 → 命中率差 = 2 × 敏捷差調整(遠離 0.03 / 0.95 夾限,故取技能 60)。"""
    for hi, lo in ((100, 50), (130, 40), (75, 60), (220, 50)):
        a, b = F.hit_chance(60, hi, lo, 1.0), F.hit_chance(60, lo, hi, 1.0)
        assert F.HIT_CHANCE_FLOOR < b < a < F.HIT_CHANCE_CEIL, (hi, lo, a, b)     # 前提:兩者都沒被夾
        assert abs((a - b) - 2 * F.agility_diff_adjust(hi, lo)) < 1e-12, (hi, lo)


# --- 4. 膝點之外:壓縮 / 遞增 / 漸近 / C1 -------------------------------------
def test_beyond_the_knee_it_is_compressed_strictly_increasing_and_never_reaches_the_ceiling():
    prev = F.agility_diff_adjust(KNEE_POINTS, 0)
    assert prev == KNEE
    for d in range(KNEE_POINTS + 1, 301):
        cur = F.agility_diff_adjust(d, 0)
        assert cur > prev, d                                          # 嚴格遞增(沒有反向 / 平台)
        assert cur < d * COEF, d                                      # 壓縮:比舊線性小
        assert cur < CEIL, d                                          # 永不抵達上限
        prev = cur
    assert CEIL - F.agility_diff_adjust(300, 0) < 1e-6                # 漸近 CEIL(不是停在某個中間值)


def test_curve_is_c1_smooth_at_the_knee():
    before = F.agility_diff_adjust(KNEE_POINTS, 0) - F.agility_diff_adjust(KNEE_POINTS - 1, 0)
    after = F.agility_diff_adjust(KNEE_POINTS + 1, 0) - F.agility_diff_adjust(KNEE_POINTS, 0)
    assert abs(before - COEF) < 1e-12                                 # 膝點前斜率 = 舊係數
    assert 0.9 * COEF < after <= COEF                                 # 膝點後第一步斜率只略低(無折角)
    h = 1e-3                                                          # 右導數:膝點處斜率必為「斜率 1.0 × COEF」(審查員變異:斜率 0.95 在上面兩條下存活)
    right = (F.agility_diff_adjust(KNEE_POINTS + h, 0) - F.agility_diff_adjust(KNEE_POINTS, 0)) / h
    assert abs(right - COEF) < 1e-6, right                            # 斜率 0.95 → 0.0038,差 2e-4 ≫ 1e-6


def test_curve_golden_values_pin_the_exact_shape():
    """曲線的黃金值(連斜率一起鎖):任何對 knee / ceiling / 斜率 / 指數式的改動都會讓這幾個點動。
    值由 S4(KNEE .10 · CEIL .15 · 斜率 1.0)的實作算出;改常數 = 動戰鬥常數,須先問使用者 + 重跑 sim,再重算這裡。"""
    golden = {26: 0.10384418268066822, 30: 0.11648399769821803, 50: 0.14323323583816935,
              80: 0.14938613300484657, 100: 0.1498760623911667}
    for d, g in golden.items():
        assert abs(F.agility_diff_adjust(d, 0) - g) < 1e-12, (d, F.agility_diff_adjust(d, 0), g)


# --- 5. 「不白費」下限 --------------------------------------------------------
def test_agility_above_100_still_has_a_positive_marginal_value():
    """S4 已知取捨:敏捷 100→160 損血只縮小 ×1.14(原 ×7.3)—— 邊際很小但必為正(R63「過 200 仍有意義」的下限)。"""
    mon = 50                                                          # 一般怪的敏捷
    a100, a130, a160, a220 = (F.agility_diff_adjust(mon, p) for p in (100, 130, 160, 220))   # 怪打玩家:玩家越敏捷越負
    assert a100 > a130 > a160 > a220 > -CEIL, (a100, a130, a160, a220)
    assert a100 - a130 > 0.004, (a100, a130)                          # 100→130 至少還有 0.4pp 的命中差
    for p in (100, 130, 160):                                         # 怪打玩家的實際命中率:玩家敏捷越高越低(嚴格)
        assert F.hit_chance(60, mon, p + 30, 1.0) < F.hit_chance(60, mon, p, 1.0), p


# --- 6. 單一出處 ---------------------------------------------------------------
def test_hit_chance_goes_through_agility_diff_adjust():
    saved = F.agility_diff_adjust
    try:
        F.agility_diff_adjust = lambda a, d: 0.0                      # 換掉單一出處 → 命中率必須跟著變
        flat = F.hit_chance(60, 100, 50, 1.0)
    finally:
        F.agility_diff_adjust = saved
    assert flat == 0.50 + (60 - 25) * 0.006                          # 敏捷差完全不參與時的基底
    assert abs(F.hit_chance(60, 100, 50, 1.0) - (flat + saved(100, 50))) < 1e-12


# --- 7. R71 兩段守衛 -----------------------------------------------------------
def test_r71_two_point_guard_holds_at_agility_55_and_100():
    import sim_assassin as S
    assert S.R71_AGILITY_GUARD_POINTS == (55, 100)
    rates = S.r243_agility_rates(S.R71_AGILITY_GUARD_POINTS, n=500, workers=1)
    for pt in S.R71_AGILITY_GUARD_POINTS:
        assert rates[pt] >= S.R71_APEX_DEATH_FLOOR, f"敏捷 {pt} 的 4 bandit 最壞夾具死亡率 {rates[pt]:.1%} < {S.R71_APEX_DEATH_FLOOR:.0%}"
    assert rates[55] > 0.40                                           # 原守衛位置的量級(實測 53%):夾具沒被改歪
    assert rates[100] < rates[55]                                     # 敏捷越高越不容易死:方向正確


def test_r71_guard_goes_red_when_the_soft_cap_is_replaced_by_the_old_linear_term():
    """守衛的突變檢查:舊線性在敏捷 100 的死亡率只剩 ~4%(< 15%)→ 守衛必須抓得到;否則它只是裝飾。"""
    import sim_assassin as S
    saved = F.agility_diff_adjust
    try:
        F.agility_diff_adjust = lambda a, d: (a - d) * 0.004          # 突變:無上限線性(R243 前)
        mutated = S.r243_agility_rates((100,), n=300, workers=1)[100]
    finally:
        F.agility_diff_adjust = saved
    assert mutated < S.R71_APEX_DEATH_FLOOR, f"突變後敏捷 100 死亡率 {mutated:.1%} 仍 ≥ 15% → R71 的敏捷 100 守衛抓不到回歸"
    real = S.r243_agility_rates((100,), n=300, workers=1)[100]
    assert real >= S.R71_APEX_DEATH_FLOOR, real                       # 還原後恢復(不洩漏突變)


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_agility_diff_r243 OK")
