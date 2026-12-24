#!/usr/bin/env python3
"""同一個構築只換一個節點的選項,比勝率、剩血、回合數 —— design-node skill 第 2 步用。只量測,不改檔。

  compare_options.py 鈍器 100                       列出哪些現成構築夠格、各選了哪一側
  compare_options.py 鈍器 100 --build warrior_2H    兩側與「不選」各打一輪預設場面
  compare_options.py 鈍器 100 --build warrior_2H --vs warrior_1H --foes dremora*8 -n 1000

為什麼有這支:現成的守衛 sim 各自只涵蓋一個節點,100 階選項有一半沒有任何 sim 提到,以前每次重做都重寫一份
對照工具。換構築名時,政策、藥水、姿態三份名單要一起登記,漏一份兩側就不公平 —— 這裡統一處理。

只看得到戰鬥內的效果。整趟地城的體力、附魔、價格、撬鎖等要用別的工具,見 references/measuring.md。
"""
from __future__ import annotations

import argparse
import math
import os
import sys
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
for p in (str(HERE), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import node_report  # noqa: E402
import sim_builds as sb  # noqa: E402
import sim_reckless as sr  # noqa: E402
from tesrpg.systems import stats  # noqa: E402

# 預設場面刻意包含「對這個選項不利」的:只挑擅長的打,量不出取捨。
SCENARIOS = [
    ("bandit*4", "雜兵:一兩下就死"),
    ("dremora*5", "精英群"),
    ("dremora*8", "精英大群"),
    ("knight_paladin*5", "高護甲群"),
    ("bog_troll*5", "厚血低甲群"),
    ("dwarven_centurion*3", "高物抗群"),
    ("malacath_outcast_chief", "高護甲首領"),
    ("ancient_dragon", "厚血首領"),
    ("mehrunes_dagon", "終王牆"),
    ("mehrunes_dagon_true", "終王牆(真身)"),
]


AS_IS = "現況"         # --vs 的構築:照它原本的選擇打,不動任何節點


class _Last:
    """最近一場的角色與出手次數(sim 的 fight 只回傳勝負,剩血與回合要自己記)。"""
    char = None
    turns = 0


def register(build: str, node_id: str, opt_id: str | None) -> str:
    """把「build,但 node_id 改選 opt_id」登記成新構築名;None = 不選,AS_IS = 照原樣。"""
    name = f"{build}|{node_id}|{opt_id or 'none'}"
    if name in sb.BUILDS:
        return name
    make_base = sb.BUILDS[build]

    def make():
        c = make_base()
        if opt_id != AS_IS:
            c.mastery_choices.pop(node_id, None)
            if opt_id:
                c.mastery_choices[node_id] = opt_id
            stats.recompute_max_resources(c, sb.gd, restore_full=True)
        _Last.char, _Last.turns = c, 0
        return c

    def counted(policy):
        def act(c, tgt, rng, st):
            _Last.turns += 1
            st.setdefault("aimed", build == "archer")      # 群戰迴圈沒有這兩欄,弓手政策會讀
            st.setdefault("skip_boss", False)
            return policy(c, tgt, rng, st)
        return act

    sb.BUILDS[name] = make
    sb._POLICY[name] = counted(sb._POLICY[build])
    sr.POLICY[name] = counted(sr.POLICY.get(build, sb._POLICY[build]))
    for names in (sb._MELEE_POT_BUILDS, sb._STANCE_BUILDS):
        if build in names:
            names.add(name)
    return name


def parse_foes(text: str) -> list[str]:
    """`dremora*8` → 八隻;`bandit*2+wolf*2` → 混編。認不得就 raise LookupError。
    main 會在開行程池之前先驗一次:行程池裡的工作者若中途死掉,pool.map 會永遠等下去。"""
    out = []
    for part in text.split("+"):
        mob, _, k = part.strip().partition("*")
        if mob not in sb.gd.bestiary or not (k or "1").isdigit():
            raise LookupError(f"看不懂的敵人「{part}」(寫法:dremora*8、bandit*2+wolf*2)")
        out += [mob] * int(k or 1)
    return out


def cell(task) -> tuple[float, float, float]:
    """一格 → (勝率, 勝場平均剩血比例, 勝場平均回合)。自己登記構築,任何行程啟動方式都可用。"""
    build, node_id, opt_id, foes, n = task
    name, ids = register(build, node_id, opt_id), parse_foes(foes)
    solo = len(ids) == 1 and sb.gd.bestiary[ids[0]].get("solo")
    original, sr.make = sr.make, lambda b, _variant: sb.BUILDS[b]()     # 群戰借用 sim_reckless 的迴圈
    wins, hp, turns = 0, 0.0, 0
    try:
        for seed in range(n):
            res = sb.fight(name, ids[0], seed) if solo else sr.fight(name, None, ids, seed)
            if res == "win":
                wins += 1
                hp += _Last.char.health / _Last.char.max_health
                turns += _Last.turns
    finally:
        sr.make = original
    return wins / n, hp / wins if wins else 0.0, turns / wins if wins else 0.0


def eligible(skill: str, tier: int, node_id: str) -> dict[str, str | None]:
    """{構築: 目前選的選項};只列這個技能已達門檻的現成構築。"""
    out = {}
    for name in [b for b in sb.BUILDS if "|" not in b]:
        c = sb.BUILDS[name]()
        if c.base_skill(skill) >= tier:
            out[name] = c.mastery_choices.get(node_id)
    return out


def compare(build: str, node: dict, foes: list[tuple[str, str]], n: int,
            vs: tuple[str, ...] = (), workers: int | None = None) -> str:
    opts = [None] + [o["opt_id"] for o in node["options"]]
    columns = [(build, o) for o in opts] + [(b, AS_IS) for b in vs]
    tasks = [(b, node["id"], o, f, n) for f, _ in foes for b, o in columns]
    workers = workers or max(1, min(16, os.cpu_count() or 1))
    if workers == 1:
        flat = [cell(t) for t in tasks]
    else:
        with Pool(workers) as pool:
            flat = pool.map(cell, tasks, chunksize=1)
    rows = [flat[i:i + len(columns)] for i in range(0, len(flat), len(columns))]
    margin = 1.4 * 98 / math.sqrt(n)        # 兩格勝率差的雜訊邊界,口徑同 sim_reckless.noise_margin
    heads = [o or "none" for o in opts] + list(vs)
    out = [f"{build} / {node['id']},每格 {n} 場;勝率差小於 {margin:.1f} 個百分點算雜訊",
           "每格 = 勝率 / 勝場剩血 / 勝場回合",
           f"{'':<26}" + "".join(f"{h:<22}" for h in heads)]
    for (f, note), row in zip(foes, rows):
        cells = "".join(f"{f'{w:.0%} / {hp:.0%} / {t:.1f}':<22}" for w, hp, t in row)
        out.append(f"{f:<26}{cells}{note}")
    for i, o in enumerate(opts[1:], 1):
        if all(row[i] == row[0] for row in rows):
            out.append(f"注意:{o} 和「不選」逐場完全相同。多半是出招政策不會用它,或這些場面碰不到它的條件,"
                       "不能當成「沒作用」;要寫會用它的政策再量。")
    return "\n".join(out)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="同一個構築只換一個節點的選項,比勝率、剩血、回合數")
    ap.add_argument("node", nargs="+", help="例如 鈍器 100")
    ap.add_argument("--build", help="sim_builds 的構築名;省略則列出夠格的構築")
    ap.add_argument("--vs", action="append", default=[], help="同場比較的其他構築(照它原本的選擇);可重複")
    ap.add_argument("--foes", action="append", help="例如 dremora*8 或 bandit*2+wolf*2;可重複,省略用預設場面")
    ap.add_argument("-n", type=int, default=300, help="每格場數(預設 300;拍板用的數字別低於它)")
    args = ap.parse_args(argv)

    ctx = node_report.Context()
    try:
        skill, tier = node_report.parse_args(ctx, args.node)
        node = ctx.node(skill, tier) if skill and tier else None
        if node is None:
            raise LookupError("要指定一個存在的節點,例如 鈍器 100")
    except LookupError as e:
        print(e.args[0], file=sys.stderr)
        return 2
    builds = eligible(skill, tier, node["id"])
    if args.build not in builds:
        if args.build:
            print(f"{args.build} 不存在,或這個技能沒到 {tier},換選項不會有差別。", file=sys.stderr)
        print("夠格的現成構築(目前選的那側):" if builds else "沒有現成構築練到這個技能;要自己建角色才量得到。")
        print("\n".join(f"  {b:<18}{o or '沒選'}" for b, o in builds.items()))
        return 2 if args.build else 0
    foes = [(f, "") for f in args.foes] if args.foes else SCENARIOS
    try:
        unknown = [b for b in args.vs if b not in sb.BUILDS]
        if unknown:
            raise LookupError(f"沒有這個構築:{'、'.join(unknown)};可用:{'、'.join(sb.BUILDS)}")
        for f, _ in foes:
            parse_foes(f)
        if args.n < 1:
            raise LookupError("-n 至少要 1")
    except LookupError as e:
        print(e.args[0], file=sys.stderr)
        return 2
    print(compare(args.build, node, foes, args.n, vs=tuple(args.vs)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
