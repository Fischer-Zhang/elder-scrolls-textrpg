"""R231 階段 1:紮營風險基線量測工具 `sim_camp.py` 的防腐壞守衛(工具本身是手動、print-only;測試鎖「還能跑、口徑沒悄悄變」)。

守衛:
  1. 中階戰士 fixture:level 15、鋼劍 + 鋼甲 + 鋼盾、生命在合理範圍、政策已註冊(借 warrior_1H)、抽敵等級終局 30 / 中階 15。
  2. 路徑規劃:到最近旅店的路徑終點真的是旅店;奧布利維翁位面(the_deadlands,只能經傳送門離開)被排除、仍湊滿每危險度 3 座。
  3. 公式(確定性,不吃模擬雜訊):把 run_dungeon / lethality 換成常數,逐項對照獨立推導 —— A1 各 k 的死亡率、遭襲率、每 24 小時期望襲擊數、
     走回旅店的連乘(含「機率取兩端較險」)、鄰地紮營;常數(三個 8 小時段中點 4/12/20、k 值、白天 12 時、今天的 camp_ambush 10%)寫死。
  4. 真模擬的方向性:k 越大中階戰士越危險(嚴格)、睡越久遭襲越安全(0 小時 ≥ 20 小時)。
  5. 突變:`chain` 忽略機率、k 沒乘進去時,第 3 條會紅(進程內 monkeypatch,離開必還原)。
"""
import sim_camp as C
from tesrpg.systems import world

gd = C.gd


def test_mid_warrior_fixture_is_a_real_mid_level_build():
    c = C.make_build("mid_warrior")
    assert c.level == 15 and c.weapon == "steel_sword" and c.skills["blade"] == 45
    assert {"helmet", "cuirass", "gauntlets", "boots", "shield"} <= {k for k, v in c.equipped.items() if v}
    assert 100 <= c.max_health <= 220, c.max_health                                  # 中階:生命比終局 fixture(技能 100)低
    assert c.fatigue == c.max_fatigue and c.health == c.max_health
    assert "mid_warrior" in C.SB._POLICY and "mid_warrior" in C.SB._MELEE_POT_BUILDS
    assert C.enc_level("mid_warrior") == 15 and C.enc_level("warrior_1H") == 30
    assert C.SB.BUILDS["warrior_1H"]().max_health > c.max_health                     # 終局構築確實更耐打(對照)


def test_plan_ends_at_an_inn_and_excludes_planes_without_a_walkable_exit():
    probe = C.SB.BUILDS["warrior_1H"]()
    picks = C.pick_dungeons(probe, C.DANGERS_END)
    assert "the_deadlands" not in picks and len(picks) == 3 * len(C.DANGERS_END)      # 危險度 6 要換掉不可走出的位面,仍湊滿 3 座
    locs = gd.world["locations"]
    for dk in picks:
        path, nbr = C.plan(dk, probe)
        assert path, dk
        assert "inn" in (locs[path[-1][0]].get("services") or locs[path[-1][0]].get("actions") or []), (dk, path[-1])
        assert nbr[0] in locs[dk]["links"]
        inns = {lid for lid, dd in locs.items() if "inn" in (dd.get("services") or dd.get("actions") or [])}
        probe.location_id = dk
        nearest = min(h for lid, (_hops, h) in world.routes_from(probe, gd, caution="off").items() if lid in inns)
        assert world.route_hours(probe, gd, [n for n, _d, _b in path]) == nearest, dk   # 走的是「最近」的旅店,不是隨便一家


def test_formulas_match_an_independent_derivation_with_the_simulation_stubbed_out():
    """常數 + 公式的黃金測試:run_dungeon / lethality 換成常數(死亡率 0.2、損血 0.1、耗藥 0),cell 的輸出必須等於獨立推導。"""
    assert C.SLEEP_MID == (4, 12, 20) and C.K_VALUES == (0.25, 0.5, 1.0) and C.HOUR == 12 and C.CAMP_AMBUSH_PER_REST == 0.10
    probe = C.SB.BUILDS["warrior_1H"]()
    dk = C.pick_dungeons(probe, (5,))[0]
    path, nbr = C.plan(dk, probe)
    real_run, real_leth, real_slept, seen = C.run_dungeon, C.lethality, C.slept, []
    C.run_dungeon = lambda build, dkey, seed: C.make_build(build)
    C.lethality = lambda states, build, hours, cap, biome, seed0, group=False: (0.2, 0.1, 0.0)
    C.slept = lambda c, hours: (seen.append(hours), real_slept(c, hours))[1]          # lethality 已換成常數 → 剩下的 slept 呼叫都來自「今天」那段
    try:
        r = C.cell(("warrior_1H", dk, 2, path, nbr))
    finally:
        C.run_dungeon, C.lethality, C.slept = real_run, real_leth, real_slept
    assert C.run_dungeon is real_run and C.lethality is real_leth and C.slept is real_slept
    assert seen and set(seen) == {12}, set(seen)                                      # 今天(階段 1b 起):事件在休息中途(24 // 2 = 12 小時)→ 打的是睡了 12 小時的英雄,不是睡飽的
    L = 0.2
    d = int(gd.world["locations"][dk]["danger"])
    p = world.encounter_chance(d, 12)
    quiet = lambda pairs: 1 - __import__("math").prod(1 - a * b for a, b in pairs)    # 至少死一次
    for k in (0.25, 0.5, 1.0):
        assert abs(r[f"a1_{k}"] - quiet([(k * p, L)] * 3)) < 1e-12, k
    assert abs(r["grp_0.5"] - quiet([(0.5 * p, L)] * 3)) < 1e-12
    assert abs(r["hit_0.5"] - (1 - (1 - 0.5 * p) ** 3)) < 1e-12 and abs(r["amb_per_24h_0.5"] - 1.5 * p) < 1e-12
    hops, prev = [], d
    for _node, nd, _b in path:                                                        # 走回旅店:機率取兩端較險(R144),敵人另算
        hops.append((world.encounter_chance(max(prev, nd), 12), L))
        prev = nd
    assert abs(r["walk"] - quiet(hops)) < 1e-12
    assert abs(r["walk_hit"] - (1 - __import__("math").prod(1 - a for a, _l in hops))) < 1e-12
    _n, nd, _b = nbr
    camp = [(0.5 * world.encounter_chance(nd, 12), L)] * 3
    assert abs(r["nbr"] - quiet([(world.encounter_chance(max(d, nd), 12), L)] + camp)) < 1e-12
    assert r["loss"] == 10.0 and r["pots"] == 0.0 and r["grp_loss"] == 10.0            # 損血以 % 計
    # 突變:chain 忽略機率 / k 沒乘進去 → 上面的獨立推導必須對不上
    real_chain = C.chain
    try:
        C.chain = lambda pl: real_chain([(1.0, l) for _p, l in pl])
        C.run_dungeon = lambda build, dkey, seed: C.make_build(build)
        C.lethality = lambda *a, **k: (0.2, 0.1, 0.0)
        bad = C.cell(("warrior_1H", dk, 2, path, nbr))
    finally:
        C.chain, C.run_dungeon, C.lethality = real_chain, real_run, real_leth
    assert abs(bad["a1_0.25"] - quiet([(0.25 * p, L)] * 3)) > 1e-6 and bad["a1_0.25"] == bad["a1_1.0"]
    assert C.chain is real_chain


def test_real_simulation_is_directional_k_up_is_riskier_and_sleeping_longer_is_safer():
    probe = C.SB.BUILDS["warrior_1H"]()
    dk = C.pick_dungeons(probe, (2,), 1)[0]
    path, nbr = C.plan(dk, probe)
    r = C.cell(("mid_warrior", dk, 80, path, nbr))
    assert r["clears"] >= 8, r["clears"]
    assert r["a1_0.25"] < r["a1_1.0"], (r["a1_0.25"], r["a1_1.0"])                    # 中階戰士:k 越大越危險(嚴格)
    assert r["today"] <= 0.01                                                         # 今天:只有一頭野狼(danger 2)× 約一成機率,近乎零
    states = [c for c in (C.run_dungeon("mid_warrior", dk, s) for s in range(40)) if c is not None][:10]
    loc = gd.world["locations"][dk]
    d0 = C.lethality(states, "mid_warrior", 0, int(loc["danger"]) + 1, loc.get("biome"), 77)[0]
    d20 = C.lethality(states, "mid_warrior", 20, int(loc["danger"]) + 1, loc.get("biome"), 77)[0]
    assert d0 >= d20, (d0, d20)                                                       # 剛出地城 ≥ 睡了 20 小時後遭襲的死亡率


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_sim_camp_r231 OK")
