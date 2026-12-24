"""R238 續:`sim_monk` 守衛比照 `sim_reckless` 重校(使用者 2026-12-01「比照處理」;只動守衛、不動遊戲)。

R236 通則:里程碑不為單一職業改;單格「輸給皆不選」不是改節點的理由。→ `sim_monk` 的「群戰輸給皆不選(增益 < −3pp)」由 ⚠ 降為 ℹ
(仍印出供人看、不進「⚠ 守衛警示」行,check.sh 不會因它亮紅);紅線型(強度過頭 > +25pp、破牆線〔R248 起看絕對勝率:達貢 > 5%、真身 > 23%〕)照舊 ⚠;
對照 / 校準變體(REFERENCE_ONLY)照舊只印數字。**刻意不加「節點被支配」**:崩勁與鐵布衫群戰勝率幾乎打平、差別在回合數與剩餘生命,
拿勝率判會必然誤報(要判得準須先選度量 = 設計選擇,未裁示)。判定是純函式 `judge(out, variants)`。

守衛:
  1. 2026-12-01 現況實測表重放:0 ⚠ / 0 ℹ(重校前後都「全過」——這條守衛現況本來就沒亮)。
  2. 輸給 → ℹ 不是 ⚠;紅線型邊界(+25.0 / +5.0 恰好不警示、多 0.1 警示);3.0 的資訊門檻(−3.0 恰好不報、−3.1 報)。
  3. 對照變體不入任何清單;`none` 不產生摘要行;只判傳入的 variants。
  4. 資訊清單不含 ⚠ 字元;警示字串保留 ⚠ 前綴(guard 印「⚠ 守衛警示」行的格式不變)。
"""
import sim_monk as SM

GROUP_LABELS = [g for g, _ in SM.GROUPS]
WALL_LABELS = [g for g, _ in SM.WALLS]
NAN = float("nan")

# 2026-12-01 `sim_monk` 實測(n=300;勝率 / 平均回合 / 平均剩餘生命 皆為 0~1 或回合數):cell → {變體: (勝率%, 回合, 剩餘生命%)}
OBSERVED = {
    "魔人×3": {"none": (100, 17.2, 55), "rel5": (100, 14.1, 55), "rel8": (100, 14.5, 56), "shirt": (100, 17.1, 57), "shirt30": (100, 17.0, 58)},
    "魔人×4": {"none": (97, 26.1, 47), "rel5": (99, 21.8, 49), "rel8": (98, 22.1, 49), "shirt": (99, 25.5, 49), "shirt30": (99, 25.1, 51)},
    "魔人×5": {"none": (54, 33.9, 20), "rel5": (61, 28.8, 25), "rel8": (63, 29.3, 27), "shirt": (62, 33.3, 26), "shirt30": (68, 33.3, 30)},
    "魔人×6": {"none": (4, 39.3, 1), "rel5": (7, 35.1, 2), "rel8": (8, 34.1, 2), "shirt": (8, 39.7, 2), "shirt30": (10, 38.9, 4)},
    "2山賊+2狼": {"none": (100, 8.8, 92), "rel5": (100, 8.2, 92), "rel8": (100, 8.8, 92), "shirt": (100, 8.8, 93), "shirt30": (100, 8.8, 94)},
    "4山賊": {"none": (100, 9.8, 89), "rel5": (100, 8.4, 90), "rel8": (100, 9.8, 89), "shirt": (100, 9.8, 91), "shirt30": (100, 9.8, 92)},
    "風暴旋風(solo)": {"none": (100, 11.6, 82), "rel5": (100, 9.7, 72), "rel8": (100, 9.8, 77), "shirt": (100, 11.6, 84), "shirt30": (100, 11.6, 85)},
    "達貢": {"none": (0, NAN, 0), "rel5": (0, NAN, 0), "rel8": (0, NAN, 0), "shirt": (0, NAN, 0), "shirt30": (0, NAN, 0)},
    "真身": {"none": (0, 80.0, 2), "rel5": (0, NAN, 0), "rel8": (0, NAN, 0), "shirt": (0, 80.0, 2), "shirt30": (0, 80.0, 2)},
}
VARIANTS = ["none", "rel5", "rel8", "shirt", "shirt30"]


def _table(spec):
    """spec:{場景: {變體: (勝率%, 回合, 剩餘生命%)}} → judge 吃的 out。"""
    out = {}
    for label, d in spec.items():
        for v, (w, rd, hp) in d.items():
            out[(label, v)] = (label, v, w / 100.0, rd, hp / 100.0)
    return out


def _flat(win_none=50.0, win_v=50.0, variant="rel5", cell=None, base_cells=None):
    """群戰場景 none 與 variant 都是 50%、終王都是 0%,只在 `cell` 設 none / variant 的勝率(便於單格測邊界)。"""
    spec = {}
    for label in GROUP_LABELS + WALL_LABELS:
        rate = 0.0 if label in WALL_LABELS else 50.0
        spec[label] = {"none": (rate, 10.0, 50.0), variant: (rate, 10.0, 50.0)}
    if cell:
        spec[cell] = {"none": (win_none, 10.0, 50.0), variant: (win_v, 10.0, 50.0)}
    return _table(spec)


def _judge(out, variants=("none", "rel5")):
    return SM.judge(out, list(variants))


# ---- 1 現況實測表重放 ---------------------------------------------------------------------------
def test_replay_of_the_observed_table_has_no_warning_and_no_info():
    lines, flags, info = _judge(_table(OBSERVED), VARIANTS)
    assert flags == [] and info == [], (flags, info)                      # sim_monk 現況本來就「全過」
    assert len(lines) == 4 and not any(l.startswith("none") for l in lines)   # rel5 / rel8 / shirt / shirt30;none 不產生摘要行
    assert lines[3].endswith("(僅對照·不入旗標)") and not lines[0].endswith("(僅對照·不入旗標)")   # shirt30 是對照變體
    assert "nan" not in "\n".join(lines).lower()                           # 牆格的回合數是 NaN(沒贏過)→ 摘要行只用勝率與剩餘生命,不受影響


# ---- 2 輸給 → ℹ;紅線型邊界 ---------------------------------------------------------------------
def test_a_loss_to_none_is_info_not_a_warning():
    out = _flat(win_none=60.0, win_v=50.0, cell="魔人×5")                    # 增益 −10pp(舊門檻 −3.0 → 舊版這裡是 ⚠)
    _lines, flags, info = _judge(out)
    assert flags == [], flags
    assert info == ["rel5@魔人×5 -10.0pp(輸給皆不選)"], info


def test_info_threshold_sits_at_3pp_below_none():
    # 不測「恰 −3.0」:(0.50 − 0.53) × 100 在浮點是 −3.0000000000000027(舊守衛同樣的浮點比較),邊界測試會很脆;改兩側各留 0.1
    _l, flags, info = _judge(_flat(win_none=52.9, win_v=50.0, cell="魔人×5"))   # −2.9 → 不報
    assert flags == [] and info == [], (flags, info)
    _l, flags, info = _judge(_flat(win_none=53.1, win_v=50.0, cell="魔人×5"))   # −3.1 → ℹ
    assert flags == [] and len(info) == 1 and "魔人×5" in info[0], (flags, info)


def test_too_strong_threshold_is_exactly_25pp_over_none():
    _l, flags, info = _judge(_flat(win_none=50.0, win_v=75.0, cell="魔人×5"))   # 恰 +25.0 → 不警示
    assert flags == [] and info == [], (flags, info)
    _l, flags, info = _judge(_flat(win_none=40.0, win_v=65.1, cell="魔人×5"))   # +25.1 → ⚠
    assert len(flags) == 1 and flags[0].startswith("⚠強度過頭 rel5@魔人×5"), flags
    assert info == []


def test_wall_break_looks_at_the_absolute_win_rate():
    _l, flags, _i = _judge(_flat(win_none=0.0, win_v=5.0, cell="達貢"))        # 恰 +5.0 → 不警示
    assert flags == [], flags
    _l, flags, _i = _judge(_flat(win_none=0.0, win_v=5.1, cell="達貢"))
    assert len(flags) == 1 and flags[0].startswith("⚠破牆線 rel5@達貢"), flags
    _l, flags, _i = _judge(_flat(win_none=10.0, win_v=23.0, cell="真身"))      # 皆不選本來就有 10%:多 13 個百分點也還在接受範圍
    assert flags == [], flags
    _l, flags, _i = _judge(_flat(win_none=20.0, win_v=23.5, cell="真身"))      # 只多 3.5,但絕對值超過 → 警示
    assert len(flags) == 1 and flags[0].startswith("⚠破牆線 rel5@真身"), flags


def test_the_wall_limit_applies_to_the_baseline_too():
    """審查抓到(R248):改看絕對勝率後,「皆不選」這一欄仍被跳過 —— 基準本身太強也要響。"""
    _l, flags, _i = _judge(_flat(win_none=60.0, win_v=0.0, cell="真身"))
    assert len(flags) == 1 and flags[0].startswith("⚠破牆線 none@真身"), flags


def test_losing_to_the_baseline_on_a_wall_is_not_reported():
    _l, flags, info = _judge(_flat(win_none=4.0, win_v=0.0, cell="達貢"))      # 牆上輸給沒選:只有群戰有「輸給」,終王只看有沒有超過上限
    assert flags == [] and info == [], (flags, info)


# ---- 3 對照變體 / 只判傳入的 variants --------------------------------------------------------------
def test_reference_only_variants_never_enter_any_list_even_when_extreme():
    for v in sorted(SM.REFERENCE_ONLY):
        for none_w, v_w, cell in ((60.0, 10.0, "魔人×5"), (10.0, 90.0, "魔人×5"), (0.0, 40.0, "達貢")):
            lines, flags, info = SM.judge(_flat(none_w, v_w, variant=v, cell=cell), ["none", v])
            assert flags == [] and info == [], (v, cell, flags, info)
            assert len(lines) == 1 and lines[0].endswith("(僅對照·不入旗標)"), lines     # 仍印數字


def test_only_the_passed_variants_are_judged_and_none_has_no_line():
    out = _flat(win_none=60.0, win_v=50.0, cell="魔人×5")
    lines, _f, info = SM.judge(out, ["none"])                              # 只有 none → 什麼都不判
    assert lines == [] and info == []
    lines, _f, info = SM.judge(out, ["none", "rel5"])
    assert len(lines) == 1 and lines[0].startswith("rel5") and len(info) == 1


# ---- 4 輸出格式(check.sh 以 ⚠ 字元 / `⚠ 守衛警示` 判讀)-----------------------------------------
def test_info_strings_carry_no_warning_sign_and_flag_strings_keep_the_prefix():
    out = _flat(win_none=60.0, win_v=50.0, cell="魔人×5")
    _l, flags, info = _judge(out)
    assert info and all("⚠" not in i for i in info), info
    out = _flat(win_none=40.0, win_v=70.0, cell="魔人×5")
    _l, flags, info = _judge(out)
    assert flags and all(f.startswith("⚠") for f in flags), flags          # guard 以「⚠ 守衛警示:」+ 這些字串印出,格式不變
    assert _l and "群戰勝率增益中位" in _l[0] and "終王牆增益" in _l[0]        # 摘要行欄位照舊


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_sim_monk_guard_r238 OK")
