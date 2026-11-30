"""R235 前置:`sim_dungeon.py` 體力分布量測(`tally`)的守衛(非遊戲規則;手動 sim 的防腐壞測試,慣例同 test_sim_builds_parallel)。

背景:體力曲線改版(門檻 + 凸曲線、閃避併入)前後要各量一次「機器人實際停在體力幾 %、調息回合被打幾次」。量測用 fight / one_run 的
選用參數 `tally` 記帳;**記帳必須是被動的**,否則量到的就不是原本的東西。
守衛:
  1. 分箱邊界:0 / 負值 / 無體力池 / 極小 / 剛好 10% 整數倍 / 剛超過 / 浮點誤差(0.3×10)/ 滿 / 超上限。
  2. 被動:同種子同怪同起手,tally=None 與 tally=記帳的結果字串與終態(生命 / 體力 / 法力 / 效果數)逐位元組全等
     (不多擲 rng、不改狀態);同一場戰鬥也證明參數沒遮蔽模組 `stats`(fight 結尾要用 stats.clamp_resources)。
  3. 記帳一致:出手 + 調息 ≤ 回合;命中 ≤ 被攻擊;調息回合內攻擊 ≤ 總被攻擊;從 0 體力起手一定走到調息分支、
     滿體力起手第一個出手回合落在最高箱;(非空轉)。
  4. 介面向後相容:fight / one_run 保留原位置參數,tally 預設 None(sim_overload 解包 one_run 的 3 元組、sim_camp / sim_flee 以位置呼叫 fight)。
  5. 報表:空 / 非空記帳都不除以零;dist() 的接線與數字(以樁取代行程池與每格模擬,不跑任何 sim)。
"""
import contextlib
import inspect
import io

import sim_dungeon as SD


class _C:
    def __init__(self, fatigue, max_fatigue):
        self.fatigue, self.max_fatigue = fatigue, max_fatigue


def test_fbin_boundaries():
    f = SD._fbin
    assert f(_C(0, 100)) == 0
    assert f(_C(-5, 100)) == 0                  # 負值視同歸零
    assert f(_C(50, 0)) == 0                    # 無體力池
    assert f(_C(1, 100)) == 1                   # (0,10%]
    assert f(_C(10, 100)) == 1                  # 剛好 10% 屬 ≤10 箱
    assert f(_C(10.001, 100)) == 2              # 剛超過 → 下一箱
    assert f(_C(30, 100)) == 3                  # 0.3*10 = 3.0000000000000004 的浮點誤差不得溢到第 4 箱
    assert f(_C(100, 100)) == 10
    assert f(_C(250, 100)) == 10                # 超過上限夾在最高箱
    assert [f(_C(i * 10, 100)) for i in range(11)] == list(range(11))
    assert len(SD.BIN_LABELS) == 11


def test_merge_tally_sums_scalars_and_bins():
    a, b = SD._new_tally(), SD._new_tally()
    a["rest"], a["act"][3], a["in"][0] = 2, 5, 1
    b["rest"], b["act"][3], b["in"][10] = 3, 7, 4
    SD._merge_tally(a, b)
    assert a["rest"] == 5 and a["act"][3] == 12 and a["in"][0] == 1 and a["in"][10] == 4
    assert all(len(a[k]) == 11 for k in ("act", "in", "hit"))


def test_tally_attack_counts_hits_and_rest_turns():
    t = SD._new_tally()
    SD._tally_attack(t, 3, {"hit": True}, False)
    SD._tally_attack(t, 3, {"hit": False}, True)
    SD._tally_attack(t, 0, {"hit": True}, True)
    SD._tally_attack(t, 10, None, False)                      # 無事件(防禦性)→ 算一次攻擊、不算命中
    assert t["in"][3] == 2 and t["hit"][3] == 1 and t["in"][0] == 1 and t["hit"][0] == 1
    assert t["in"][10] == 1 and t["hit"][10] == 0
    assert t["in_rest"] == 2 and t["hit_rest"] == 1           # 只有「調息回合內」的攻擊進 in_rest / hit_rest


def _fight_once(tally, start_fatigue=0.0, foe="mehrunes_dagon", rounds=60):
    """同 wall_cell 的起手(體力歸零 → 一定走得到調息分支;之後回到 ≥15% 即走一般出手分支)。每次現生角色與怪。"""
    c = SD.make("warrior_1H", "open_no100")
    if start_fatigue is not None:
        c.fatigue = start_fatigue
    res = SD.fight(c, "warrior_1H", [foe], 3, max_rounds=rounds, tally=tally)
    return res, round(c.health, 6), round(c.fatigue, 6), round(c.magicka, 6), len(c.active_effects)


def test_tally_is_passive_same_fight_same_result():
    base = _fight_once(None)
    t = SD._new_tally()
    with_tally = _fight_once(t)
    assert base == with_tally, (base, with_tally)            # 記帳不改結果(不多擲 rng、不改狀態)
    # 順帶:fight 內 `stats.clamp_resources` 仍可用(參數叫 tally 而非 stats;若遮蔽模組,上面那場戰鬥根本跑不完)
    assert hasattr(SD.stats, "clamp_resources") and SD.stats.__name__.endswith("systems.stats")


def test_tally_counts_are_consistent_and_not_vacuous():
    t = SD._new_tally()
    _fight_once(t)                                            # 歸零起手:第一回合必調息
    assert t["fights"] == 1 and t["rounds"] >= 1
    assert t["rest"] >= 1, t                                  # REST_THETA 政策真的走到調息分支
    assert sum(t["act"]) + t["rest"] <= t["rounds"]
    inn, hit = sum(t["in"]), sum(t["hit"])
    assert inn >= 1 and 0 <= hit <= inn
    assert t["in_rest"] <= inn and t["hit_rest"] <= t["in_rest"]
    # 歸零起手:第一回合先調息(補到約 20% 以上)才輪到敵方 → 被攻擊的紀錄落在低體力箱(≤50%),不會是滿體力
    assert sum(t["in"][:6]) >= 1 and t["in"][10] == 0, t["in"]
    assert all(h <= i for h, i in zip(t["hit"], t["in"]))
    # 滿體力起手 vs 弱怪:第一個出手回合在最高箱(出手取「回合開頭、一氣呵成之後」的體力)
    t2 = SD._new_tally()
    _fight_once(t2, start_fatigue=None, foe="bandit", rounds=30)
    assert t2["act"][10] >= 1 and sum(t2["act"]) >= 1, t2


def test_interfaces_stay_backward_compatible():
    fp = inspect.signature(SD.fight).parameters
    assert list(fp)[:5] == ["c", "build", "foes_in", "seed", "max_rounds"] and list(fp)[5] == "tally"
    assert fp["tally"].default is None and fp["max_rounds"].default == 80
    op = inspect.signature(SD.one_run).parameters
    assert list(op)[:4] == ["build", "dkey", "variant", "seed"] and list(op)[4] == "tally"
    assert op["tally"].default is None


def test_report_helpers_handle_empty_and_filled_tallies():
    t = SD._new_tally()
    assert SD._pct_row(t["act"]).split() == ["0.0"] * 11      # 空記帳不除以零
    assert SD._rate_row(t["hit"], t["in"]).split() == ["0.0"] * 11
    assert "無資料" in SD._summary("怪格戰", t, 0) and "無資料" in SD._summary("怪格戰", t, 5)
    t["rounds"], t["rest"], t["in_rest"], t["hit_rest"] = 10, 2, 3, 1
    t["act"][10], t["act"][5] = 4, 2
    t["in"][10], t["in"][0], t["hit"][10], t["hit"][0] = 5, 5, 2, 4
    assert SD._pct_row(t["act"]).split() == ["0.0", "0.0", "0.0", "0.0", "0.0", "33.3", "0.0", "0.0", "0.0", "0.0", "66.7"]
    assert SD._rate_row(t["hit"], t["in"]).split() == ["80.0"] + ["0.0"] * 9 + ["40.0"]
    s = SD._summary("怪格戰", t, 1)
    assert "出手 6.0 + 調息 2.0" in s and "被攻擊 10.0 次(每回合 1.00·命中 60%)" in s and "調息回合內被攻擊 3.0 次/趟(命中 33%)" in s, s


class _InlinePool:
    """行程池樁:同進程循序 map(測試不開行程、不跑任何 sim)。"""
    def __init__(self, *_a, **_k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def map(self, fn, tasks):
        return [fn(t) for t in tasks]


def test_dist_wiring_prints_every_build_variant_with_the_numbers():
    def stub(task):                                           # 取代每格模擬:回傳固定的合成記帳
        build, dkey, variant, n = task
        agg = {"mob": SD._new_tally(), "boss": SD._new_tally()}
        m = agg["mob"]
        m["rounds"], m["rest"], m["in_rest"], m["hit_rest"] = 10, 2, 3, 1
        m["act"][10], m["act"][5] = 4, 2
        m["in"][10], m["in"][0], m["hit"][10], m["hit"][0] = 5, 5, 2, 4
        return (build, dkey, variant, n, 1, 0, agg)

    saved = (SD.Pool, SD.dist_cell)
    SD.Pool, SD.dist_cell = _InlinePool, stub
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            res = SD.dist(1)
    finally:
        SD.Pool, SD.dist_cell = saved
    out = buf.getvalue()
    assert len(res) == len(SD.BUILDS) * len(SD.VARIANTS) == 12
    for b in SD.BUILDS:
        for v in SD.VARIANTS:
            assert f"== {b} / {v} ==" in out
    assert out.count("boss 戰:無資料") == 12                    # 樁的 boss 記帳為空
    assert "出手 6.0 + 調息 2.0 回合" in out and "50.0" in out and "80.0" in out and "40.0" in out
    assert SD.HARD in out and f"REST_THETA={SD.REST_THETA}" in out


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_sim_dungeon_dist OK")
