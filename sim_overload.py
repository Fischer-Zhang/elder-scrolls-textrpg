"""R232 超重懲罰量測(手動工具;PYTHONPATH=. python3 sim_overload.py;約 30 秒;print-only,不接 check.sh)

問題:超重曲線(`encumbrance.POWER` / 各管道最大值)在整趟地城裡到底多痛?—— 這支工具走**真實管道**(把背包塞貨箱,
`encumbrance` 的五個掛點全部真的生效:耗體 / 命中 / 閃避 / …),不 patch 任何公式 → 也是整合驗證。
沿用 sim_dungeon 的整趟地城(全清 + boss;體力 / 生命跨戰鬥攜帶)與構築(sim_builds 的 warrior_1H / assassin / monk,運動 100 路線),
量「抵達 boss % / 通關 %」隨超重比例 o 的變化。旅行 / 逃跑 / 潛行撤退不在地城 sim 的路徑上(另有各自的單元守衛)。

讀法(出貨版基準,n=80 / 100,雜訊約 ±10pp):終局刺客(危險度 6)通關 75% → 75 → 51 → 20 → 6 → 0(o = 0 / .1 / .25 / .5 / .75 / 1),
徒手(危險度 5)98 → 98 → 92 → 62 → 11 → 0,戰士(危險度 5)100 → … → 98 → 76 =「10% 內幾乎無感、25% 有感、50% 痛、75% 起癱瘓」。
(曾用 patch 公式的版本量過:刺客高超重更慘 —— 那版把命中後減放在偷襲下限之後;出貨版放在之前,刺客開場先機不被吃掉,危險度 5 的 o=100% 通關 62% 而非 35%。)
R233 起招式的固定耗體也乘超重(`encumbrance.scaled_fatigue`),同一支腳本重跑:刺客危 6 通關 75 → 70 → 52 → 18 → 5 → 0,徒手(此 build 未選崩勁釋放)不變,戰士危 5 100 → … → 95 → 81;差異都在雜訊內(Fable 評估預期招式構築再掉 5~10pp,但證據僅 1.5~3 個標準誤)。
改曲線 / 最大值 / 掛法後跑這支,對照上面的梯度;sim 構築本身只佔容量 2%~20%(test_overload_r232 鎖死),所以其他 sim 基準不動。
注意:sim 政策的 `combat.player_vanish_cost(c, gd)` 已帶 gamedata(超重才吃得到隱遁耗體)。
"""
import statistics as S
from multiprocessing import Pool

import sim_builds as SB
import sim_dungeon as SD
from tesrpg.systems import encumbrance, inventory

gd = SB.gd
ORIG_MAKE = SD.make                    # 子行程會重用 → 一律從原版包起來(不可疊包)
BUILDS = ["warrior_1H", "assassin", "monk"]
OS = (0.0, 0.10, 0.25, 0.50, 0.75, 1.0)
DUNGEONS = [(SD.HARD, 80), (SD.EASY, 100)]
BALLAST, BALLAST_W = "freight_crate_light", 50          # 50 斤一件
FILLER = next(i for i, d in sorted(gd.items.items()) if d.get("kind") == "ingredient" and d.get("weight") == 0.1)   # 0.1 斤一件,微調用


def ballast(c, o: float) -> None:
    """把背包塞到超重比例 ≈ o(誤差 ≤ 0.1 斤);沒到上限的 o = 0 不動。"""
    if o <= 0:
        return
    need = inventory.max_weight(c, gd) * (1 + o) - inventory.total_weight(c, gd)
    if need <= 0:
        return
    n = int(need // BALLAST_W)
    if n:
        inventory.add_item(c, BALLAST, n)
    rest = need - n * BALLAST_W
    if rest >= 0.1:
        inventory.add_item(c, FILLER, round(rest / 0.1))


def task(args):
    build, o, dkey, n = args

    def make(b, variant):
        c = ORIG_MAKE(b, variant)
        ballast(c, o)
        assert abs(encumbrance.overload(c, gd) - o) < 0.01, (b, o, encumbrance.overload(c, gd))     # 對帳:真的超重到 o
        return c
    SD.make = make
    rs = [SD.one_run(build, dkey, "open_no100", s) for s in range(n)]
    reached = [r for r in rs if r[0]]
    return (build, o, dkey, len(reached) / n * 100, sum(1 for r in reached if r[1]) / n * 100,
            (S.mean(r[2] for r in reached) * 100) if reached else float("nan"))


def main():
    tasks = [(b, o, d, n) for b in BUILDS for o in OS for d, n in DUNGEONS]
    with Pool(20) as pool:
        res = pool.map(task, tasks, chunksize=1)
    by = {(r[0], r[1], r[2]): r for r in res}
    print(f"== 超重懲罰 × 整趟地城(真實管道:背包塞貨箱;u = min(o,1)^{encumbrance.POWER})==")
    print("列 = 超重比例 o(u、耗體倍率 / 命中 / 閃避倍率);格 = 抵達boss% / 通關%\n")
    print(f"{'o':>5}{'u':>7}{'耗體×':>7}{'命中':>7}{'閃避×':>7}")
    for o in OS:
        u = encumbrance.unit(o)
        print(f"{o:>5.2f}{u:>7.3f}{1 + encumbrance.FATIGUE_MAX * u:>7.2f}{-encumbrance.HIT_MAX * u:>7.3f}{1 - encumbrance.EVASION_MAX * u:>7.2f}")
    print()
    for dkey, n in DUNGEONS:
        print(f"[{dkey}](n={n})")
        print(f"{'構築':<12}" + "".join(f"{('o=' + format(o, '.2f')):>14}" for o in OS))
        for b in BUILDS:
            print(f"{b:<12}" + "".join(f"{by[(b, o, dkey)][3]:>8.0f}/{by[(b, o, dkey)][4]:>4.0f} " for o in OS))
        print()


if __name__ == "__main__":
    main()
