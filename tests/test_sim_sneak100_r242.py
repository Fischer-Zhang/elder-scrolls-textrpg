"""R242 守衛 sim(sim_assassin.fight_real / r242_guard_section)的行為守衛。

守衛本身的邏輯有錯,sim 就會對 N1 / M1 的強度與 R71 紅線說謊(R229 教訓:守衛把成本算多了同樣是錯)。這裡只測「機制接線」,
不測平衡數字(平衡數字由 sim 本身印出、人眼覆核):
  1. M1 在沒有安靜動作可做時,與基準逐場相同(進入潛伏本身不得改變結局;零 rng 新路徑);
  2. N1 政策確實會割喉(否則「割喉對精英的改善」永遠 0、守衛形同虛設);
  3. 並行與循序輸出逐位元組同(每格種子固定);
  4. 判定門檻接線:門檻壓到 0 → 必出 ⚠;預設門檻 → 紅線格(4 bandit)判定用的是 4 bandit 那一格而非別格;
  5. 資訊行不含 ⚠ 字元(check.sh 以 grep ⚠ 判讀,R238 教訓)。
"""
import contextlib
import io

import sim_assassin as S

IDS4 = ["bandit"] * 4


def test_lurk_without_a_quiet_action_equals_baseline_fight_for_fight():
    for seed in range(40):
        base = S.fight_real(S.guard_assassin(""), IDS4, seed, "", 0)
        lurk = S.fight_real(S.guard_assassin("m1"), IDS4, seed, "m1", 0)
        assert base[:2] == lurk[:2], (seed, base, lurk)         # 結果與損失血量逐場相同
        assert lurk[2]["quiet"] == 0 and base[2]["lurk"] == 0   # 沒藥 → 沒有安靜回合;基準不會進入潛伏
    assert any(S.fight_real(S.guard_assassin("m1"), IDS4, s, "m1", 0)[2]["lurk"] > 0 for s in range(40)), "夾具該有隱遁成功 → 進入潛伏"


def test_lurk_with_potions_actually_uses_quiet_rounds():
    quiet = found = 0
    for seed in range(60):
        st = S.fight_real(S.guard_assassin("m1"), ["bandit"] * 5, seed, "m1", 8)[2]
        quiet += st["quiet"]
        found += st["found"]
    assert quiet > 0, "帶藥水的潛伏應出現安靜回合(否則守衛量不到 M1)"
    assert 0 <= found <= quiet


def test_throat_cut_policy_executes_on_elites():
    cuts = sum(S.fight_real(S.guard_assassin("n1"), ["frost_troll"], s, "n1", 8)[2]["cut"] for s in range(60))
    assert cuts > 0, "N1 政策應在偷襲後的窗口割喉"
    assert sum(S.fight_real(S.guard_assassin(""), ["frost_troll"], s, "", 8)[2]["cut"] for s in range(60)) == 0


def test_elite_scenarios_are_all_cuttable_bodies():
    """守衛的精英清單必須全是「割得下去」的身軀(非 solo、非無血肉):否則 N1 的量測被稀釋、上限判定形同放水。"""
    for tid in S.R242_ELITES:
        assert tid in S.gd.bestiary, tid
        assert not S.gd.bestiary[tid].get("solo") and not S.combat._bloodless(S.combat.spawn_creature(S.gd, tid, S.RNG(1)), S.gd), tid


def test_parallel_cells_equal_sequential_cells():
    cells = [("", IDS4, 0, 12), ("n1", ["dremora"], 8, 12), ("m1", IDS4, 8, 12)]
    assert S.r242_cells(cells, workers=1) == S.r242_cells(cells, workers=2)


def test_delta_math():
    a = [dict(dead=0.5, n=100, hp=0.4), dict(dead=0.2, n=100, hp=0.3)]
    b = [dict(dead=0.4, n=100, hp=0.3), dict(dead=0.1, n=100, hp=0.2)]
    d, se = S.r242_delta(a, b)
    assert abs(d - (-10.0)) < 1e-9 and se > 0
    assert abs(S.r242_delta(a, b, "hp")[0] - (-10.0)) < 1e-9


def _run_section(**kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        flags = S.r242_guard_section(n_group=10, n_elite=5, workers=1, **kw)
    return flags, buf.getvalue()


def test_thresholds_are_wired_and_info_lines_carry_no_warning_glyph():
    flags, text = _run_section()
    assert isinstance(flags, list)
    for line in text.splitlines():
        if "⚠" in line:
            assert line.strip().startswith("⚠") or "⚠潛伏強度過頭" in line or "⚠割喉強度過頭" in line, line
    saved = (S.R242_LURK_GAIN_CAP, S.R242_CUT_GAIN_CAP, S.R71_APEX_DEATH_FLOOR)
    try:
        S.R242_LURK_GAIN_CAP = S.R242_CUT_GAIN_CAP = -100.0      # 任何改善都超標
        S.R71_APEX_DEATH_FLOOR = 2.0                              # 任何死亡率都低於下限
        flags, text = _run_section()
    finally:
        S.R242_LURK_GAIN_CAP, S.R242_CUT_GAIN_CAP, S.R71_APEX_DEATH_FLOOR = saved
    joined = "\n".join(flags)
    assert "潛伏強度過頭" in joined and "割喉強度過頭" in joined and joined.count("破 R71 紅線") == 3, flags
    assert "4 bandit" in joined, "紅線格判定的是 4 bandit 那一格"


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_sim_sneak100_r242 OK")
