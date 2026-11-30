"""工具:`sim_builds.py` 並行化的守衛(非遊戲規則;手動 sim 的防腐壞測試,慣例同 test_sim_camp_r231 / test_sim_arrest)。

背景:816 格(48 首領 × 17 構築)× 300 場原本在同一個行程循序跑(約 35 分鐘);改成按「格」開行程池(`cell_rates`,最多 16 行程)。
正確性前提:每場種子固定(`RNG(seed)` / `RNG(seed * 9 + 1)`)、角色與怪都現生 → 每格結果與「在哪個行程、第幾個算」無關。
守衛:
  1. 同一批格子,`workers=1`(同進程循序)與 `workers=3`(行程池)逐格全等,且輸出順序 = 輸入順序(`imap` 保序,呼叫端靠 `next()` 依列取出)。
  2. 並行版真的走行程池(不是悄悄退回循序):各格在子行程算(回傳 pid 與父行程不同)。
  3. 格子之間確實有差異(不是全 0 / 全 1 的空轉比對)。
  4. 主流程的列優先取用:`cells` 以「首領為列、構築為欄」展開,`for bid in solo: next(rates) for n in names` 取到的恰是該列該欄。
"""
import os

import sim_builds as SB

gd = SB.gd
N = 12      # 每格場數(小:守衛只驗「與行程分配無關」,不驗勝率本身)


def _cells():
    names = list(SB.BUILDS)[:4]
    solo = sorted((b for b, v in gd.bestiary.items() if v.get("solo")), key=lambda b: gd.bestiary[b].get("max_health", 0))[-3:]    # 最強的 3 隻:勝率有高有低(弱首領全 100% = 空轉比對)
    return solo, names, [(n, b, N) for b in solo for n in names]


def test_parallel_cells_equal_the_sequential_run_in_the_same_order():
    solo, names, cells = _cells()
    seq = list(SB.cell_rates(cells, workers=1))
    par = list(SB.cell_rates(cells, workers=3))
    assert len(seq) == len(cells) == 12
    assert seq == par, [(c, a, b) for c, a, b in zip(cells, seq, par) if a != b]      # 逐格全等(含順序)
    assert all(0.0 <= r <= 1.0 and abs(r * N - round(r * N)) < 1e-9 for r in seq)     # 勝率 = k / N
    assert len(set(seq)) > 1, seq                                                     # 空轉守衛:格子之間有差異(否則全等比對什麼也證明不了)


def _pid_cell(args):
    """格子函式的樁:回傳算這格的行程 pid(模組層函式 → 行程池可序列化)。"""
    return os.getpid()


def test_parallel_path_really_uses_worker_processes():
    """把格子函式換成回傳 pid 的樁:循序版全在父行程算、並行版全在子行程算(證明 workers > 1 真的走行程池,不是悄悄退回循序)。"""
    saved = SB._cell
    try:
        SB._cell = _pid_cell
        parent = os.getpid()
        assert set(SB.cell_rates([("a", "b", 1)] * 4, workers=1)) == {parent}
        pids = set(SB.cell_rates([("a", "b", 1)] * 6, workers=3))
        assert pids and parent not in pids, (parent, pids)
    finally:
        SB._cell = saved


def _slow_first_cell(args):
    """越前面的格子越慢(第 i 格睡 (5 − i) × 0.05 秒)→ 若改成「完成順序」輸出,結果必然倒過來。"""
    import time
    time.sleep(0.05 * (5 - args[2]))
    return args[2]


def test_parallel_output_order_is_the_input_order_even_when_early_cells_finish_last():
    saved = SB._cell
    try:
        SB._cell = _slow_first_cell
        assert list(SB.cell_rates([("a", "b", i) for i in range(6)], workers=3)) == [0, 1, 2, 3, 4, 5]
    finally:
        SB._cell = saved


def test_row_major_consumption_matches_the_cell_layout():
    """主流程 `cells = [(n, bid) for bid in solo for n in names]`、逐列 `next()` 取 len(names) 格:第 i 列第 j 欄 = cells[i * len(names) + j]。"""
    solo, names, cells = _cells()
    saved = SB._cell
    try:
        SB._cell = lambda args: f"{args[1]}|{args[0]}"          # 回傳「首領|構築」標記,檢查取用位置
        it = SB.cell_rates(cells, workers=1)
        for bid in solo:
            row = [next(it) for _ in names]
            assert row == [f"{bid}|{n}" for n in names], (bid, row)
        assert next(it, None) is None                           # 剛好取完
    finally:
        SB._cell = saved


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_sim_builds_parallel OK")
