"""R238 `sim_reckless` 守衛重校(承 R236 使用者通則;只動守衛、不動遊戲)。

使用者 2026-12-01 通則:**里程碑不為單一職業改;同節點兩邊只要各在某職業情境勝過對方就有意義(有取捨)**。
→ 單格「輸給皆不選」與 parity 比值(相當性)不再是警示(改標 ℹ、不進「⚠ 守衛警示」行,check.sh 不會因它們亮紅);
  紅線型(強度過頭 > 25pp、牆破線 > 5pp)照舊 ⚠;新增「節點被支配」:搏命 vs 看破任一邊在所有格都沒贏過對方(差距 > 雜訊邊界)才警示。
判定是純函式 `judge(t, n_group, n_wall)`(零 rng、不跑戰鬥)→ 這裡用合成表驗每條規則 + 重放 R235 現況實測表(2026-12-01 的 `sim_reckless` 輸出)。

守衛:
  1. 雜訊邊界公式與兩個 n 的數值;勝出判定嚴格大於(邊界內 = 雜訊 = 不算贏)。
  2. R235 現況實測表重放:無 ⚠;ℹ 剛好兩項(刺客×魔人×8 輸給皆不選、相當性 2.83×);雙邊各有勝出格;輸出不含任何 ⚠ 字元(check.sh 以 ⚠ 字元判讀)。
  3. 資訊型降級:單格輸給 −10pp、相當性極端 → 只 ℹ、不 ⚠。
  4. 紅線型照舊:強度過頭 / 破牆線的邊界(恰等於門檻不警示、多 0.1 警示)。
  5. 節點被支配:搏命 / 看破各自「從不贏」→ 各自 ⚠;兩邊都不贏 → 兩條;各贏一格 → 無。
"""
import math

import sim_reckless as SR

NG, NW = 1000, 2000
MG, MW = SR.noise_margin(NG), SR.noise_margin(NW)


def _t(groups, walls):
    """groups / walls:{(格名, 構築): (none, prec, savage)} → judge 吃的表。"""
    t = {}
    for (name, b), (no, pr, sv) in groups.items():
        t[(f"G|{name}", b)] = {"none": no, "prec": pr, "savage": sv}
    for (name, b), (no, pr, sv) in walls.items():
        t[(f"W|{name}", b)] = {"none": no, "prec": pr, "savage": sv}
    return t


# 兩邊各有一格勝出的最小骨架:群戰一格搏命勝看破、牆一格看破勝搏命(其餘守衛都不觸發)
def _base_groups():
    return {("群", "甲"): (50.0, 50.0, 60.0)}              # 搏命 +10 · 看破 0 → 搏命勝看破 10(> 4.3)


def _base_walls():
    return {("牆", "乙"): (20.0, 26.0, 20.0)}              # 看破 +6 · 搏命 0 → 看破勝搏命 6(> 3.1)


def _judge(groups, walls):
    return SR.judge(_t(groups, walls), NG, NW)


# ---- 1 雜訊邊界 --------------------------------------------------------------------------------
def test_noise_margin_formula_and_documented_values():
    assert math.isclose(SR.noise_margin(1000), 1.4 * 98.0 / math.sqrt(1000))
    assert 4.2 < MG < 4.4 and 3.0 < MW < 3.2                  # 文件寫的「群戰 ≈ 4.3pp / 牆 ≈ 3.1pp」
    assert SR.noise_margin(4000) < MW < MG                    # n 越大邊界越小(單調)


def test_a_win_needs_a_gap_strictly_above_the_margin():
    walls = _base_walls()
    for gap, expect_win in ((MG + 0.01, True), (MG - 0.01, False)):
        groups = {("群", "甲"): (50.0, 50.0, 50.0 + gap)}
        _out, flags, _info = _judge(groups, walls)
        dominated = [f for f in flags if f.startswith("節點被支配:搏命")]
        assert bool(dominated) is (not expect_win), (gap, flags)          # 邊界內:搏命沒贏任何格 → 被支配;邊界外:有一格贏
    groups = _base_groups()
    for gap, expect_win in ((MW + 0.01, True), (MW - 0.01, False)):
        walls = {("牆", "乙"): (20.0, 20.0 + gap, 20.0)}
        _out, flags, _info = _judge(groups, walls)
        dominated = [f for f in flags if f.startswith("節點被支配:看破")]
        assert bool(dominated) is (not expect_win), (gap, flags)


# ---- 2 R235 現況實測表重放(2026-12-01 `sim_reckless` 輸出;群戰 n=1000、牆 n=2000;格內 = (沒選, 看破, 搏命)%)----------------
R235_GROUPS = {
    ("魔人×8", "assassin"): (69.1, 69.4, 63.1), ("魔人×8", "warrior_1H"): (90.1, 90.6, 96.6), ("魔人×5", "paladin"): (87.5, 90.6, 99.5),
    ("2山賊+2狼", "lite_assassin"): (55.1, 55.2, 67.4), ("4山賊", "lite_assassin"): (27.9, 28.1, 39.7), ("魔人×3", "mid_warrior"): (58.9, 63.5, 75.3),
}
R235_WALLS = {
    ("達貢", "warrior_1H"): (18.6, 23.1, 19.4), ("真身", "warrior_1H"): (16.6, 20.8, 17.4),
    ("達貢", "assassin"): (8.6, 8.6, 5.7), ("真身", "assassin"): (27.5, 29.3, 27.9),
    ("達貢", "warrior_1H+fear"): (36.8, 41.7, 35.5), ("真身", "warrior_1H+fear"): (49.2, 53.4, 50.4),
    ("達貢", "assassin+fear"): (12.2, 13.0, 7.7), ("真身", "assassin+fear"): (39.6, 41.1, 41.6),
    ("達貢", "warrior_1H+vamp"): (74.2, 79.3, 73.7), ("真身", "warrior_1H+vamp"): (30.2, 35.4, 30.9),
    ("達貢", "assassin+vamp"): (45.5, 45.1, 39.5), ("真身", "assassin+vamp"): (43.1, 44.9, 43.5),
    ("真身", "battlemage"): (36.0, 48.6, 34.5),
}


def test_replay_of_the_observed_r235_table_has_no_warning_and_two_info_items():
    out, flags, info = _judge(R235_GROUPS, R235_WALLS)
    assert flags == [], flags                                          # 重校前這張表有 2 個 ⚠(輸給皆不選 / 相當性 2.83×)
    assert len(info) == 2 and "輸給皆不選" in info[0] and "魔人×8·assassin" in info[0] and "-6.0" in info[0], info
    assert info[1].startswith("相當性 2.83×"), info                    # 群戰增益中位 +11.9 ÷ 看破牆增益中位 +4.2
    text = "\n".join(out)
    assert "搏命勝看破 5 格" in text                                   # 群戰:戰士 / 聖騎 / 輕刺客 ×2 / 中期戰士
    assert "看破勝搏命 " in text and "看破勝搏命 0 格" not in text      # 牆與刺客群戰:看破勝
    assert "ℹ輸給皆不選" in text and "ℹ量級差距大" in text
    assert "⚠" not in text, "資訊項與雙邊表都不得含 ⚠ 字元(check.sh 以 ⚠ 字元判讀)"


def test_replay_keeps_every_original_row_and_the_cells_that_decide_the_sides():
    out, _flags, _info = _judge(R235_GROUPS, R235_WALLS)
    rows = [l for l in out if l.startswith("  ") and " 無 " in l]       # 原格列都有「無 / 看破 / 搏命」三欄;勝出格摘要列沒有「 無 」
    assert len(rows) == len(R235_GROUPS) + len(R235_WALLS) == 19       # 19 個原格一列不少
    text = "\n".join(out)
    for cell in ("魔人×8·warrior_1H(+6.0)", "魔人×3·mid_warrior(+11.8)"):   # 搏命勝看破的格,差距 = 搏命 − 看破
        assert cell in text, cell
    for cell in ("魔人×8·assassin(+6.3)", "真身·battlemage(+14.1)"):       # 看破勝搏命的格(刺客群戰、法師牆)
        assert cell in text, cell


# ---- 3 資訊型降級 ------------------------------------------------------------------------------
def test_a_single_cell_loss_to_none_is_info_not_a_warning():
    groups = {**_base_groups(), ("群2", "丙"): (60.0, 60.0, 50.0)}      # 搏命比沒選低 10pp(> 舊 −3.0 門檻)
    out, flags, info = _judge(groups, _base_walls())
    assert flags == [], flags
    assert any("群2·丙" in i and "輸給皆不選" in i for i in info), info
    assert any("ℹ輸給皆不選" in l for l in out) and not any("⚠" in l for l in out)


def test_parity_is_info_only_even_when_extreme():
    groups = {("群", "甲"): (30.0, 30.0, 55.0)}                         # 群戰增益 +25(恰在強度過頭線上,不警示)
    walls = {("牆", "乙"): (20.0, 24.0, 20.0)}                         # 牆增益 +4 → 6.25×
    out, flags, info = _judge(groups, walls)
    assert flags == [], flags
    assert any(i.startswith("相當性 6.25×") for i in info), info
    walls = {("牆", "乙"): (20.0, 20.0, 20.0)}                         # 看破牆增益 0 → ratio = inf:仍只標 ℹ(被支配由另一條守衛管)
    _out, flags, info = _judge(groups, walls)
    assert not any("相當性" in f for f in flags)
    assert any(i.startswith("相當性 inf×") for i in info), info


# ---- 4 紅線型照舊 ------------------------------------------------------------------------------
def test_too_strong_threshold_is_exactly_25pp_over_none():
    walls = _base_walls()
    _o, flags, _i = _judge({("群", "甲"): (50.0, 50.0, 75.0)}, walls)   # 恰 +25.0 → 不警示(嚴格大於)
    assert not any("強度過頭" in f for f in flags), flags
    _o, flags, _i = _judge({("群", "甲"): (50.0, 50.0, 75.1)}, walls)
    assert sum("強度過頭" in f for f in flags) == 1 and any(f.startswith("群戰 群·甲") for f in flags), flags


def test_wall_break_threshold_is_exactly_5pp_over_the_better_of_none_and_prec():
    groups = _base_groups()
    _o, flags, _i = _judge(groups, {("牆", "乙"): (20.0, 20.0, 25.0)})   # 搏命 − max(無, 看破) = +5.0 → 不警示
    assert not any("破牆線" in f for f in flags), flags
    _o, flags, _i = _judge(groups, {("牆", "乙"): (20.0, 20.0, 25.1)})
    assert any("破牆線" in f for f in flags), flags
    _o, flags, _i = _judge(groups, {("牆", "乙"): (20.0, 30.0, 34.0)})   # 對 max(無, 看破)=30 只 +4 → 不警示(基準是較強的那個)
    assert not any("破牆線" in f for f in flags), flags


# ---- 5 節點被支配 ------------------------------------------------------------------------------
def test_each_side_needs_at_least_one_winning_cell_or_it_is_flagged():
    _o, flags, _i = _judge(_base_groups(), _base_walls())                 # 搏命勝 1 格、看破勝 1 格 → 無警示
    assert flags == [], flags
    _o, flags, _i = _judge({("群", "甲"): (50.0, 50.0, 50.0)}, _base_walls())   # 搏命從不贏看破
    assert len(flags) == 1 and flags[0].startswith("節點被支配:搏命在所有格都沒贏過看破"), flags
    _o, flags, _i = _judge(_base_groups(), {("牆", "乙"): (20.0, 20.0, 20.0)})   # 看破從不贏搏命
    assert len(flags) == 1 and flags[0].startswith("節點被支配:看破在所有格都沒贏過搏命"), flags
    _o, flags, _i = _judge({("群", "甲"): (50.0, 50.0, 50.0)}, {("牆", "乙"): (20.0, 20.0, 20.0)})
    assert len(flags) == 2, flags                                          # 兩邊都不贏(節點完全沒差別)


def test_tiny_n_skips_the_dominance_verdict_and_says_so_instead_of_crying_wolf():
    groups, walls = {("群", "甲"): (50.0, 50.0, 50.0)}, {("牆", "乙"): (20.0, 20.0, 20.0)}   # 兩邊都「從不贏」
    t = _t(groups, walls)
    _o, flags, info = SR.judge(t, 24, 24)                                  # 邊界 ≈ 28pp > 10pp → 略過(n=24 的實跑曾因此誤報兩條)
    assert flags == [] and any("略過" in i and "n 太小" in i for i in info), (flags, info)
    _o, flags, info = SR.judge(t, 190, 190)                                # 邊界 ≈ 9.95pp ≤ 10:還判
    assert SR.noise_margin(190) <= SR.SKIP_DOMINANCE_ABOVE and len(flags) == 2 and not any("略過" in i for i in info), (flags, info)
    _o, flags, info = SR.judge(t, 188, 188)                                # 邊界 ≈ 10.006pp > 10 → 略過(分界約 n = 188)
    assert SR.noise_margin(188) > SR.SKIP_DOMINANCE_ABOVE and flags == [] and any("略過" in i for i in info), (flags, info)
    # 紅線型不因小 n 被略過(只有「被支配」依賴雜訊邊界)
    _o, flags, _i = SR.judge(_t({("群", "甲"): (20.0, 20.0, 60.0)}, walls), 24, 24)
    assert any("強度過頭" in f for f in flags), flags


def test_cells_decide_by_their_own_n_the_group_margin_is_wider_than_the_wall_margin():
    gap = (MG + MW) / 2                                                    # 介於兩個邊界之間:牆算贏、群戰算雜訊
    assert MW < gap < MG
    _o, flags, _i = _judge({("群", "甲"): (50.0, 50.0, 50.0 + gap)}, {("牆", "乙"): (20.0, 20.0 + gap, 20.0)})
    assert [f.split("在")[0] for f in flags] == ["節點被支配:搏命"], flags     # 群戰那格不算搏命贏;牆那格算看破贏
    _o, flags, _i = _judge({("群", "甲"): (50.0, 50.0 + gap, 50.0)}, {("牆", "乙"): (20.0, 20.0, 20.0 + gap)})
    assert [f.split("在")[0] for f in flags] == ["節點被支配:看破"], flags     # 反向:群戰上看破只贏了雜訊內、牆上搏命贏


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_sim_reckless_guard_r238 OK")
