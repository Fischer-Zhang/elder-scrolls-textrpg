#!/usr/bin/env python3
"""節點選項的對照實驗台 —— design-node skill 第 2、3 步用。只在記憶體內量測,不改任何檔案。

一、量現有選項(指令列)
  compare_options.py 鈍器 100                        哪些現成構築夠格、各選了哪一側
  compare_options.py 鈍器 100 --build warrior_2H     「不選 / A / B」打一輪真實場面(約半分鐘)
     --vs warrior_1H   同場加一個別的構築       --foes dremora*4   自訂敵人(可重複)
     --bosses          全部單體首領的總表       --walls            終王牆
     --dungeons        危險度 5–6 的整趟地城    -n 600             每格場數
     --pick blunt_50=heavy_swing                補上這個構築漏選的低階節點(可重複;漏了會提醒)

二、粗量新點子(在暫存目錄寫一支腳本)
    import sys; sys.path.insert(0, "<專案>/.claude/skills/design-node/scripts")
    import compare_options as co

    def cleave(c, tgt, rng, st, cost=25):            # 一個回合的打法;喝藥與舉盾由實驗台處理
        side = co.others(st, tgt)[:2]                # 其餘活著的敵人,血少的在前
        if side and co.can_pay(c, cost):
            co.pay(c, cost); co.swing(c, tgt, rng)
            for e in side: co.swing(c, e, rng, 0.5)
        else:
            co.attack(c, tgt, rng)

    lab = co.Lab("warrior_2H", "blunt_100", ideas={"橫掃": cleave}, picks={"blunt_50": "heavy_swing"})
    lab.fights(); lab.bosses(); lab.walls(); lab.dungeons()
  每場限用幾次之類的狀態放在 st(每場一份)。同一點子試多組數字用 functools.partial,不要用全域變數:
  工作行程會重複使用,全域參數會漏到別的格子。要改敵人的行為,就替換 combat 的函式並用標記控制。

三、每一格都取「最好的打法」
  會玩的人不會照固定規則打:首領在場時可以直接打王(王一死爪牙就散),不划算的招也可以不用。所以每一欄都把
  「先打血少的」和「專打首領」各打一遍取較好的;新點子另外和「不用這招」比,也可以給一串打法:
    ideas={"蓄力": [只在單挑時蓄, 有爪牙也蓄]}
  鈍器 100 那輪只用一種打法,把蓄力重擊低估、把橫掃對首領的效果高估,差點選錯(R245)。

為什麼有這支:現成的守衛 sim 各只涵蓋一個節點,以前每次重做都要重寫一份對照工具。換構築名時,出招政策、藥水、
姿態三份名單要一起登記,漏一份兩側就不公平 —— 這裡統一處理。只看得到戰鬥;附魔、價格、撬鎖等見 references/measuring.md。
"""
from __future__ import annotations

import argparse
import math
import os
import sys
import unicodedata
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
from tesrpg import formulas  # noqa: E402
from tesrpg.systems import combat, stats  # noqa: E402

gd = sb.gd

# 敵人數照真實遊戲:地城怪格只有 1–2 隻、野外最多 4 隻、首領一波召 2 隻(2026-12-24 實測)。
# 五隻、八隻的壓力場面平常遇不到,會讓群戰效果看起來比實際重要。
SCENARIOS = [
    ("bandit*3", "野外低危"), ("dremora*2", "地城常見"), ("dremora*3", "野外高危"), ("dremora*4", "野外上限"),
    ("bog_troll*2", "厚血一對"), ("bog_troll*3", "厚血三隻"), ("dwarven_centurion*2", "高物抗一對"),
    ("malacath_outcast_chief", "會召喚的首領"), ("fused_archmage", "會召喚的首領"), ("ancient_dragon", "不召喚的首領"),
    ("mehrunes_dagon", "終王"), ("mehrunes_dagon_true", "終王真身"),
]
WALLS = ("mehrunes_dagon", "mehrunes_dagon_true")
AS_IS = "現況"         # --vs 的構築:照它原本的選擇打,不動任何節點
BOSS_FIRST = "|打王"   # 同一欄的另一種打法:首領在場就只打首領


# ── 寫新點子用的積木 ─────────────────────────────────────────
def alive(st, tgt) -> list:
    return [e for e in (st.get("enemies") or [tgt]) if combat.is_alive(e)]


def others(st, tgt) -> list:
    """目標以外還活著的敵人,血少的在前。"""
    return sorted((e for e in alive(st, tgt) if e is not tgt), key=lambda e: e.health)


def is_boss(e) -> bool:
    return bool(gd.bestiary.get(getattr(e, "template_id", ""), {}).get("solo"))


def can_pay(c, extra: float) -> bool:
    """付得起「額外耗體 + 這一揮」才算可用,口徑同 combat.reckless_ready。"""
    return c.fatigue >= extra + combat.attack_fatigue_cost(c, gd)


def pay(c, extra: float = 0) -> None:
    combat.player_attack_cost(c, gd)
    c.fatigue = max(0, c.fatigue - extra)


def swing(c, tgt, rng, factor: float = 1.0) -> dict:
    """打一下(不扣體力、不吃偷襲倍率;格擋姿態的攻擊稅照算)。"""
    tax = formulas.GUARD_STANCE_DAMAGE_TAX if combat.has_guard_stance(c) and c.fatigue > 0 else 1.0
    return combat.resolve_attack(c, tgt, gd, rng, sneak_attack=False, damage_factor=factor * tax) or {}


def attack(c, tgt, rng) -> dict:
    """一次普通攻擊。"""
    pay(c)
    return swing(c, tgt, rng)


def _upkeep(c, st) -> bool:
    """喝藥與舉盾,規則同 sim_builds._attack_act。回 True = 這回合已用掉。"""
    if sb._drink_if_low(c):
        return True
    if st.get("use_stance") and not combat.has_guard_stance(c):
        c.active_effects.append({"kind": "guard_stance", "turns": combat.PERSISTENT_TURNS})
        return True
    return False


# ── 登記構築與單格量測 ───────────────────────────────────────
class _Last:
    """最近一場的角色與出手次數(sim 的 fight 只回傳勝負,其餘要自己記)。"""
    char = None
    turns = 0


def register(build: str, node_id: str, opt_id: str | None, label: str | None = None, act=None,
             picks: dict | None = None, boss_first: bool = False) -> str:
    """把「build,但 node_id 改選 opt_id」登記成新構築名;None = 不選,AS_IS = 照原樣。
    給 act 就用它當出招政策(新點子),否則沿用該構築原本的。picks = 其他節點補選。
    boss_first = 首領在場時一律把牠當目標(預設照 sim 的規則:打血最少的)。"""
    name = f"{build}|{node_id}|{label or opt_id or 'none'}{BOSS_FIRST if boss_first else ''}"
    if name in sb.BUILDS:
        return name
    make_base = sb.BUILDS[build]

    def make():
        c = make_base()
        if opt_id != AS_IS:
            c.mastery_choices.update(picks or {})
            c.mastery_choices.pop(node_id, None)
            if opt_id:
                c.mastery_choices[node_id] = opt_id
            stats.recompute_max_resources(c, gd, restore_full=True)
        _Last.char, _Last.turns = c, 0
        return c

    def counted(policy):
        def turn(c, tgt, rng, st):
            _Last.turns += 1
            st.setdefault("aimed", build == "archer")      # 群戰迴圈沒有這兩欄,弓手政策會讀
            st.setdefault("skip_boss", False)
            if boss_first:
                tgt = next((e for e in alive(st, tgt) if is_boss(e)), tgt)
            if act is None:
                return policy(c, tgt, rng, st)
            return None if _upkeep(c, st) else act(c, tgt, rng, st)
        return turn

    sb.BUILDS[name] = make
    sb._POLICY[name] = counted(sb._POLICY[build])
    sr.POLICY[name] = counted(sr.POLICY.get(build, sb._POLICY[build]))
    for names in (sb._MELEE_POT_BUILDS, sb._STANCE_BUILDS):
        if build in names:
            names.add(name)
    return name


def parse_foes(text: str) -> list[str]:
    """`dremora*4` → 四隻;`bandit*2+wolf*2` → 混編。認不得就 raise LookupError。
    開行程池之前一定要先驗:工作行程若中途死掉,pool.map 會永遠等下去。"""
    out = []
    for part in text.split("+"):
        mob, _, k = part.strip().partition("*")
        if mob not in gd.bestiary or not (k or "1").isdigit():
            raise LookupError(f"看不懂的敵人「{part}」(寫法:dremora*4、bandit*2+wolf*2)")
        out += [mob] * int(k or 1)
    return out


def cell(task) -> tuple[float, float, float, float]:
    """一格 → (勝率, 勝場剩血, 勝場回合, 勝場剩體力)。"""
    name, foes, n = task
    ids = parse_foes(foes)
    solo = len(ids) == 1 and gd.bestiary[ids[0]].get("solo")
    original, sr.make = sr.make, lambda b, _variant: sb.BUILDS[b]()     # 群戰借用 sim_reckless 的迴圈
    wins, total = 0, [0.0, 0.0, 0.0]
    try:
        for seed in range(n):
            if (sb.fight(name, ids[0], seed) if solo else sr.fight(name, None, ids, seed)) == "win":
                wins += 1
                c = _Last.char
                for i, v in enumerate((c.health / c.max_health, _Last.turns, c.fatigue / c.max_fatigue)):
                    total[i] += v
    finally:
        sr.make = original
    return (wins / n, *(v / wins if wins else 0.0 for v in total))


def _expedition(task) -> int:
    """整趟地城(不休息、連戰到首領)在這批種子裡通關幾次。"""
    name, dungeon, seeds = task
    import sim_dungeon
    return sum(sim_dungeon.one_run(name, dungeon, "open_no100", s)[1] for s in seeds)


def margin(n: int) -> float:
    """兩格勝率差的雜訊邊界(百分點),口徑同 sim_reckless.noise_margin。"""
    return 1.4 * 98 / math.sqrt(n)


def _worth(c) -> tuple:
    """兩種打法誰比較好:先看期望剩血(勝率 × 剩血),再看勝率。"""
    return c[0] * c[1], c[0]


def _has_minions(foes: str) -> bool:
    """場上有首領、又不只牠一個(會召喚,或本來就混編)—— 只有這時「專打首領」和「先打血少的」才不同。"""
    ids = parse_foes(foes)
    boss = next((gd.bestiary[i] for i in ids if gd.bestiary[i].get("solo")), None)
    return boss is not None and (len(ids) > 1 or bool(boss.get("summon")))


def _pad(text: str, width: int) -> str:
    return text + " " * max(1, width - sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text))


class Lab:
    """一個構築、一個節點、若干欄:不選 / 現有兩側 / 新點子 / 別的構築。每個方法印一張表並回傳文字。"""

    def __init__(self, build: str, node_id: str, ideas: dict | None = None, vs: tuple[str, ...] = (),
                 picks: dict | None = None, keep: dict | None = None, workers: int | None = None):
        """ideas = {欄名: 打法};keep = {欄名: opt_id},新點子要兼帶某個現有選項的舊效果時用。"""
        node = next(n for n in gd.mastery if n["id"] == node_id)
        self.build, self.node_id = build, node_id
        both = lambda *a, **k: [register(*a, **k), register(*a, **k, boss_first=True)]
        # 每欄 = (欄名, 候選打法);一格取其中最好的
        self.columns = [("不選", both(build, node_id, None, picks=picks))]
        self.columns += [(o["opt_id"], both(build, node_id, o["opt_id"], picks=picks)) for o in node["options"]]
        for label, acts in (ideas or {}).items():
            kept = (keep or {}).get(label)
            names = both(build, node_id, kept, f"{label}(不用)", picks=picks)         # 不划算時可以不用這招
            for i, act in enumerate(acts if isinstance(acts, (list, tuple)) else [acts]):
                names += both(build, node_id, kept, f"{label}#{i}", act, picks)
            self.columns.append((label, names))
        self.columns += [(b, both(b, node_id, AS_IS)) for b in vs]
        self.workers = workers or max(1, min(16, os.cpu_count() or 1))

    def _map(self, fn, tasks) -> list:
        if self.workers == 1:
            return [fn(t) for t in tasks]
        with Pool(self.workers) as pool:                 # Linux 預設 fork:上面登記的構築與點子子行程都看得到
            return pool.map(fn, tasks, chunksize=1)

    def _grid(self, fn, rows, make_task, better, boss_matters=lambda r: True) -> list[list]:
        """rows × 欄 → 該格最好的打法的結果(better = 比較鍵)。沒有「首領帶爪牙」的列,專打首領和預設相同,不重跑。"""
        plan = [(r, c, name) for r in rows for c, (_, names) in enumerate(self.columns) for name in names
                if boss_matters(r) or not name.endswith(BOSS_FIRST)]
        best: dict = {}
        for (r, c, _), result in zip(plan, self._map(fn, [make_task(name, r) for r, _, name in plan])):
            if (r, c) not in best or better(result) > better(best[(r, c)]):
                best[(r, c)] = result
        return [[best[(r, c)] for c in range(len(self.columns))] for r in rows]

    def _table(self, title: str, rows, grid, show, note=lambda r: "", first=26, width=21) -> str:
        out = [title, _pad("", first) + "".join(_pad(label, width) for label, _ in self.columns)]
        for r, cells in zip(rows, grid):
            out.append(_pad(str(r), first) + "".join(_pad(show(c), width) for c in cells) + note(r))
        return "\n".join(out)

    def fights(self, n: int = 300, foes: list[tuple[str, str]] | None = None) -> str:
        foes = foes or SCENARIOS
        for f, _ in foes:
            parse_foes(f)
        notes = dict(foes)
        grid = self._grid(cell, [f for f, _ in foes], lambda name, f: (name, f, n), _worth, _has_minions)
        text = self._table(f"{self.build} / {self.node_id},每格 {n} 場;勝率差小於 {margin(n):.1f} 個百分點算雜訊\n"
                           "每格 = 勝率 / 剩血 / 回合 / 剩體力(後三項只算勝場);取最好的打法", [f for f, _ in foes], grid,
                           lambda c: f"{c[0]:.0%} / {c[1]:.0%} / {c[2]:.1f} / {c[3]:.0%}", notes.get, width=27)
        for i, (label, names) in enumerate(self.columns):
            if i and names[0].startswith(f"{self.build}|") and all(row[i] == row[0] for row in grid):
                text += (f"\n注意:{label} 和「不選」逐場完全相同。多半是出招政策不會用它,或這些場面碰不到它的條件,"
                         "不能當成「沒作用」;要寫會用它的政策再量。")
        print(text)
        return text

    def bosses(self, n: int = 60) -> str:
        """全部單體首領的期望剩血(勝率 × 剩血,輸算 0)。比勝率靈敏:終局構築對多數首領都贏,差別在剩多少血。"""
        solo = [i for i, x in gd.bestiary.items() if x.get("solo")]
        grid = self._grid(cell, solo, lambda name, f: (name, f, n), _worth, _has_minions)
        eff = [[c[0] * c[1] for c in row] for row in grid]
        groups = {"全部": solo, "會召喚": [s for s in solo if gd.bestiary[s].get("summon")],
                  "不召喚": [s for s in solo if not gd.bestiary[s].get("summon")]}
        rows = [f"{k} {len(v)} 隻" for k, v in groups.items()]
        means = [[sum(eff[solo.index(s)][i] for s in v) / len(v) for i in range(len(self.columns))] for v in groups.values()]
        text = self._table(f"{self.build} / {self.node_id},單體首領平均期望剩血(每隻 {n} 場)", rows, means, lambda x: f"{x:.1%}")
        for i, (label, names) in enumerate(self.columns):
            if i and names[0].startswith(f"{self.build}|"):
                gain = sorted(((eff[j][i] - eff[j][0], s) for j, s in enumerate(solo)), reverse=True)[:4]
                text += f"\n{label} 比「不選」多最多:" + "、".join(f"{s} {g:+.0%}" for g, s in gain)
        print(text)
        return text

    def walls(self, n: int = 600) -> str:
        """終王牆。基準是「今天大家會選的那一側」,不是「不選」。"""
        grid = self._grid(cell, WALLS, lambda name, f: (name, f, n), lambda c: c[0], _has_minions)
        text = self._table(f"{self.build} 終王牆勝率,每格 {n} 場,雜訊 {margin(n):.1f} 個百分點", WALLS, grid, lambda c: f"{c[0]:.1%}")
        print(text)
        return text

    def dungeons(self, n: int = 60) -> str:
        """危險度 6 全部 + 危險度 5 抽六座:不休息連戰到首領的通關率。體力壓力只有這張表看得到。"""
        os.chdir(ROOT)                                   # sim_dungeon 匯入時用相對路徑讀資料
        import sim_dungeon
        spec = {d: s for d, s in sim_dungeon.SPECS.items()
                if isinstance(s, dict) and s.get("danger", 0) >= 5 and s.get("boss", {}).get("enemy") in gd.bestiary}
        five = [d for d in spec if spec[d]["danger"] == 5]
        rows = [d for d in spec if spec[d]["danger"] == 6] + five[:: max(1, len(five) // 6)][:6]
        grid = self._grid(_expedition, rows, lambda name, d: (name, d, range(n)), lambda k: k)
        text = self._table(f"{self.build} 整趟地城通關率,每格 {n} 趟,雜訊 {margin(n):.0f} 個百分點", rows, grid,
                           lambda k: f"{k / n:.0%}", lambda d: f"危險度 {spec[d]['danger']} · {spec[d]['boss']['enemy']}")
        print(text)
        return text


# ── 指令列 ───────────────────────────────────────────────────
def unpicked(build: str, skill: str, tier: int, picks: dict) -> list[str]:
    """這個構築在同一條樹、更低階裡漏選的節點。sim_builds 的構築多半只選了高階,漏掉的會讓角色比真人弱。"""
    chosen = {**sb.BUILDS[build]().mastery_choices, **picks}
    return [n["id"] for n in gd.mastery if n["skill"] == skill and n["threshold"] < tier and n["id"] not in chosen]


def eligible(skill: str, tier: int, node_id: str) -> dict[str, str | None]:
    """{構築: 目前選的選項};只列這個技能已達門檻的現成構築。"""
    out = {}
    for name in [b for b in sb.BUILDS if "|" not in b]:
        c = sb.BUILDS[name]()
        if c.base_skill(skill) >= tier:
            out[name] = c.mastery_choices.get(node_id)
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="同一個構築只換一個節點的選項,比勝率、剩血、回合數、剩體力")
    ap.add_argument("node", nargs="+", help="例如 鈍器 100")
    ap.add_argument("--build", help="sim_builds 的構築名;省略則列出夠格的構築")
    ap.add_argument("--vs", action="append", default=[], help="同場比較的其他構築(照它原本的選擇);可重複")
    ap.add_argument("--pick", action="append", default=[], help="補選其他節點,例如 blunt_50=heavy_swing;可重複")
    ap.add_argument("--foes", action="append", help="例如 dremora*4 或 bandit*2+wolf*2;可重複,省略用真實場面")
    ap.add_argument("--bosses", action="store_true", help="改列全部單體首領的總表")
    ap.add_argument("--walls", action="store_true", help="改列終王牆")
    ap.add_argument("--dungeons", action="store_true", help="改列整趟地城")
    ap.add_argument("-n", type=int, help="每格場數(預設 300;首領總表與地城 60;終王牆 600)")
    args = ap.parse_args(argv)

    ctx = node_report.Context()
    try:
        skill, tier = node_report.parse_args(ctx, args.node)
        node = ctx.node(skill, tier) if skill and tier else None
        if node is None:
            raise LookupError("要指定一個存在的節點,例如 鈍器 100")
        foes = [(f, "") for f in args.foes] if args.foes else None
        for f, _ in foes or []:
            parse_foes(f)
        unknown = [b for b in args.vs if b not in sb.BUILDS]
        if unknown:
            raise LookupError(f"沒有這個構築:{'、'.join(unknown)};可用:{'、'.join(sb.BUILDS)}")
        picks = dict(p.split("=", 1) for p in args.pick if "=" in p)
        options = {n["id"]: [o["opt_id"] for o in n["options"]] for n in gd.mastery}
        bad = [p for p in args.pick if "=" not in p or picks[p.split("=")[0]] not in options.get(p.split("=")[0], [])]
        if bad:
            raise LookupError(f"看不懂的 --pick:{'、'.join(bad)}(寫法:節點=選項,例如 blunt_50=heavy_swing)")
        if args.n is not None and args.n < 1:
            raise LookupError("-n 至少要 1")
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
    missing = unpicked(args.build, skill, tier, picks)
    if missing:
        print("注意:這個構築漏選了 " + "、".join(f"{m}({' / '.join(options[m])})" for m in missing) + ",可用 --pick 補上。")
    lab = Lab(args.build, node["id"], vs=tuple(args.vs), picks=picks)
    n = {"n": args.n} if args.n else {}
    picked = [m for m, on in ((lab.bosses, args.bosses), (lab.walls, args.walls), (lab.dungeons, args.dungeons)) if on]
    if not picked or foes:
        lab.fights(foes=foes, **n)
    for m in picked:
        m(**n)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
