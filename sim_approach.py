"""入場潛行 × 超重 量測(手動工具;PYTHONPATH=. python3 sim_approach.py;約 2 分鐘;print-only,不接 check.sh)

問題:超重修正新增的兩個潛行管道(入場潛行 `encumbrance.APPROACH_MAX` / 偷襲傷害 `SNEAK_DAMAGE_MAX`,u = 1 時各 0.60)到底有多痛?係數該多少?
(2026-12-03 使用者問「入場潛行與偷襲傷害的超重係數你有什麼依據?」→「做,讓 sim 擲入場潛行」。)

為什麼不是改 sim_overload / sim_dungeon:地城怪格在真實遊戲**不擲**入場潛行(`main` 直接 `run_battle(...)`,`alerted` 預設 False →
`opening = True`),所以地城 sim 假設先機在手是忠實的,那裡只量得到偷襲傷害(sim_overload)。入場潛行只出現在 `offer_battle`
(野外遭遇 / 旅途伏擊 / 暗殺目標)。本工具走「野外遭遇」路徑:`sim_assassin.fight(approach=...)` 開戰先擲
`combat.try_stealth_approach`(與選單預覽「接戰(偷襲先機 N%)」同一個機率)→ 成功 = 偷襲先機、失敗 = 敵人警覺(沒有先機)。

背包用 `sim_overload.ballast`(真實管道:塞貨箱)配到超重比例 o;R232 的其他五個管道在所有變體都照常作用,只有兩個新係數不同:
  A 無新管道(= R232 原樣) / B 只入場潛行 .60 / C 只偷襲傷害 .60 / D 兩者 .60(現行) / E 兩者 .30
情境:plain(夜間 / 偵查 / 被伏擊皆否 —— 玩家直接點「接戰」)與 scouted(先偵查 +0.25;機率常被 0.97 夾限頂住,後夾的減項最明顯)。
同一組種子配對比較(各變體、各 o 用同樣的種子 0..N-1);N = 400 時標準誤約 ±2.5pp。
⚠ 敵群是代表性的野外遭遇(2 bandit + wolf / 霜巨魔精英 / vampire_lord solo),不是遭遇表的加權平均;構築是 sim_assassin 的固定夾具。"""
import sys
from itertools import product
from multiprocessing import Pool

import sim_assassin as S
import sim_overload as SO
from tesrpg.rng import RNG
from tesrpg.systems import combat, encumbrance as E

gd = S.gd

BUILDS = {
    "中期刺客(sneak 70·單匕)": lambda: S.assassin(),
    "apex 刺客(sneak 100·雙匕·魔晶)": lambda: S.assassin(sneak=100, blade=100, dual=True, weapon="daedric_dagger"),
}
GROUPS = [("2 bandit + wolf", ["bandit", "bandit", "wolf"]), ("frost_troll(精英)", ["frost_troll"]),
          ("vampire_lord(solo)", ["vampire_lord"])]
SCENARIOS = [("plain", {"night": False, "scouted": False, "surprise": False}),
             ("scouted", {"night": False, "scouted": True, "surprise": False})]
OS = (0.0, 0.25, 0.50, 1.0)
VARIANTS = [("A 無新管道", 0.0, 0.0), ("B 只入場潛行", 0.60, 0.0), ("C 只偷襲傷害", 0.0, 0.60),
            ("D 兩者.60(現行)", 0.60, 0.60), ("E 兩者.30", 0.30, 0.30)]
N = 400


def make(bname, o):
    def mk():
        c = BUILDS[bname]()
        SO.ballast(c, o)                       # 真實管道:塞貨箱到超重比例 ≈ o
        return c
    return mk


def task(args):
    bname, gname, scen, o, vname, n = args
    a, d = next((x, y) for nm, x, y in VARIANTS if nm == vname)
    saved = (E.APPROACH_MAX, E.SNEAK_DAMAGE_MAX)
    E.APPROACH_MAX, E.SNEAK_DAMAGE_MAX = a, d      # 只在這個 task 內改係數,離開必還原
    try:
        ids, approach, mk = dict(GROUPS)[gname], dict(SCENARIOS)[scen], make(bname, o)
        outs = [S.fight(mk, ids, s, approach=approach) for s in range(n)]
        c = mk()
        foes = [combat.spawn_creature(gd, t, RNG(1 + i)) for i, t in enumerate(ids)]
        p = combat.stealth_approach_chance(c, foes, gd, **approach)
        return (args[:5], p, outs.count("dead") / n, outs.count("win") / n)
    finally:
        E.APPROACH_MAX, E.SNEAK_DAMAGE_MAX = saved


def main(n=N, procs=None):
    tasks = [(b, g, sc, o, v, n) for b, (g, _), (sc, _), o, (v, _, _) in
             product(BUILDS, GROUPS, SCENARIOS, OS, VARIANTS)]
    with Pool(procs or (int(sys.argv[1]) if len(sys.argv) > 1 else 6)) as pool:
        res = {r[0]: r[1:] for r in pool.map(task, tasks, chunksize=4)}
    names = [v for v, _, _ in VARIANTS]
    print(f"== 入場潛行 × 超重(野外遭遇路徑;死亡率↓;N={n};R232 其他五個管道都照常作用)==")
    print("先機% = 該情境下選單會顯示的「偷襲先機 N%」(A = 無新管道;D = 現行 .60)\n")
    for bname in BUILDS:
        for scen, _ in SCENARIOS:
            print(f"[{bname}]  情境 {scen}")
            print(f"  {'敵群':20}{'超重':>5}{'先機%A→D':>11}" + "".join(f"{v:>16}" for v in names) + "   現行淨增")
            mean = {o: {v: 0.0 for v in names} for o in OS}
            for gname, _ in GROUPS:
                for o in OS:
                    row = {v: res[(bname, gname, scen, o, v)] for v in names}
                    pa, pd = row[names[0]][0], row[names[3]][0]
                    cells = "".join(f"{row[v][1]:>15.1%} " for v in names)
                    inc = (row[names[3]][1] - row[names[0]][1]) * 100
                    print(f"  {gname:20}{o:>5.0%}{pa:>6.0%}→{pd:<4.0%}{cells}  {inc:+5.1f}pp")
                    for v in names:
                        mean[o][v] += row[v][1] / len(GROUPS)
            print(f"  {'三組平均':20}")
            for o in OS:
                cells = "".join(f"{mean[o][v]:>15.1%} " for v in names)
                print(f"  {'':20}{o:>5.0%}{'':>11}{cells}  {(mean[o][names[3]] - mean[o][names[0]]) * 100:+5.1f}pp")
            print()


if __name__ == "__main__":
    main()
