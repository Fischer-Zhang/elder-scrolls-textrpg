"""R245 鈍器 100 守衛(非測試;手動跑:PYTHONPATH=. python3 sim_blunt.py [n群戰] [n牆];約 1 分鐘)

守什麼:使用者 2026-12-24 知情接受「兩側都不限次數、終王比以前好打」。這支確保日後改傷害 / 護甲 / 體力公式時,
終王不會再比當時接受的更鬆,而且兩側仍各有勝場(不會有一側變成必選)。

構築:雙手戰斧 / 雙手戰錘 / 釘錘加盾(sim_builds 的完全體,補齊鈍器 25 / 50 / 75 的選擇)。
變體:none = 100 階不選(基準)、sweep = 橫掃(sunder)、windup = 蓄力重擊(concussion)。
政策:sim_builds._blunt100_swing(與 main 共用同一組閘)。敵人數照真實遊戲:野外最多 4 隻。
種子:每格 seed = 0..n-1;怪 RNG = seed*9+1+i,戰鬥 RNG = seed。
⚠ 只印不擋。判定是純函式 judge(out)(tests/test_blunt100_r245.py 以合成表守衛)。
"""
import sys
from multiprocessing import Pool

import sim_builds as SB
import sim_reckless as RK
from tesrpg.systems import combat, inventory, stats

gd = SB.gd
LOWER = {"blunt_25": "blunt_basics", "blunt_50": "heavy_swing", "blunt_75": "mighty_arm"}
VARIANTS = {"none": None, "sweep": "sunder", "windup": "concussion"}
_last = {}                                       # 最近一場的角色:sim 的 fight 只回傳勝負,剩血要自己記


def _wield(c, weapon):
    inventory.add_item(c, weapon, 1)
    c.weapon, c.weapon_temper = weapon, {weapon: 6}
    return c


def _axe():
    return SB.BUILDS["warrior_2H"]()


def _hammer():
    return _wield(SB.BUILDS["warrior_2H"](), "daedric_warhammer")


def _mace_shield():
    """單手劍盾戰士原樣,把劍術換成鈍器。"""
    c = SB.BUILDS["warrior_1H"]()
    c.skills.update(blunt=100, blade=25)
    for node in [k for k in c.mastery_choices if k.startswith("blade_")]:
        c.mastery_choices.pop(node)
    return _wield(c, "daedric_mace")


BUILDS = {"戰斧": (_axe, "warrior_2H"), "戰錘": (_hammer, "warrior_2H"), "釘錘盾": (_mace_shield, "warrior_1H")}
GROUPS = {"魔人×3": ("dremora",) * 3, "魔人×4": ("dremora",) * 4, "巨魔×3": ("bog_troll",) * 3}
WALLS = {"達貢": ("mehrunes_dagon",), "真身": ("mehrunes_dagon_true",)}
# 使用者接受時的勝率(%,n=600)→ 警戒線 = 接受值 + WALL_SLACK。改這張表 = 重新問使用者。
# 達貢三欄是 R248 把牠的血量 720 → 800 之後的值(原本 20/24/35、22/23/28)。
ACCEPTED = {("sweep", "達貢"): {"戰斧": 12, "戰錘": 15, "釘錘盾": 24}, ("windup", "達貢"): {"戰斧": 11, "戰錘": 15, "釘錘盾": 16},
            ("sweep", "真身"): {"戰斧": 19, "戰錘": 20, "釘錘盾": 16}, ("windup", "真身"): {"戰斧": 47, "戰錘": 40, "釘錘盾": 35}}
WALL_SLACK = 8.0          # n=300 時單格雜訊約 8 個百分點
MIN_EDGE = 3.0            # 自己的主場至少要比另一側好這麼多(魔人×4 看剩血、真身看勝率)


def register(build, variant):
    """登記成 sim_builds 的構築;政策、藥水、姿態三份名單一起登記(漏一份,兩側就不公平)。"""
    name = f"blunt|{build}|{variant}"
    if name in SB.BUILDS:
        return name
    make_base, like = BUILDS[build]

    def make():
        c = make_base()
        c.mastery_choices.update(LOWER)
        c.mastery_choices.pop("blunt_100", None)
        if VARIANTS[variant]:
            c.mastery_choices["blunt_100"] = VARIANTS[variant]
        stats.recompute_max_resources(c, gd, restore_full=True)
        _last["c"] = c
        return c

    SB.BUILDS[name] = make
    SB._POLICY[name] = RK.POLICY[name] = SB._attack_act
    for names in (SB._MELEE_POT_BUILDS, SB._STANCE_BUILDS):
        if like in names:
            names.add(name)
    return name


def cell(task):
    """一格 → (勝率 %, 期望剩血 %〔輸算 0〕)。"""
    build, variant, ids, n = task
    name, wins, hp = register(build, variant), 0, 0.0
    for seed in range(n):
        result = SB.fight(name, ids[0], seed) if len(ids) == 1 else RK.fight(name, "none", list(ids), seed)
        if result == "win":
            wins += 1
            hp += max(0.0, _last["c"].health / _last["c"].max_health)
    return 100 * wins / n, 100 * hp / n


def judge(out):
    """純函式:out = {(構築, 變體, 場景): (勝率 %, 期望剩血 %)} → ⚠ 清單。"""
    flags = []
    for b in BUILDS:
        for (variant, wall), accepted in ACCEPTED.items():
            rate = out[(b, variant, wall)][0]
            if rate > accepted[b] + WALL_SLACK:
                flags.append(f"⚠破牆線 {b} {variant}@{wall} {rate:.0f}%(接受時 {accepted[b]}%)")
        group = out[(b, "sweep", "魔人×4")][1] - out[(b, "windup", "魔人×4")][1]
        if group < MIN_EDGE:
            flags.append(f"⚠節點失衡 {b}:橫掃在魔人×4 只比蓄力多剩 {group:+.1f} 個百分點的血,失去主場")
        boss = out[(b, "windup", "真身")][0] - out[(b, "sweep", "真身")][0]
        if boss < MIN_EDGE:
            flags.append(f"⚠節點失衡 {b}:蓄力對真身只比橫掃多 {boss:+.1f} 個百分點勝率,失去主場")
    return flags


def guard(n_group=200, n_wall=300):
    tasks = [((b, v, s), (b, v, ids, n_group if s in GROUPS else n_wall))
             for b in BUILDS for v in VARIANTS for s, ids in {**GROUPS, **WALLS}.items()]
    with Pool(8) as pool:
        out = dict(zip([k for k, _ in tasks], pool.map(cell, [t for _, t in tasks], chunksize=1)))
    print(f"鈍器 100(每格 = 勝率% / 期望剩血%;群戰 n={n_group}、終王 n={n_wall})")
    for b in BUILDS:
        print(f"{b}: " + "".join(f"{s:>14}" for s in {**GROUPS, **WALLS}))
        for v in VARIANTS:
            print(f"  {v:8}" + "".join(f"{out[(b, v, s)][0]:>9.0f} /{out[(b, v, s)][1]:>4.0f}" for s in {**GROUPS, **WALLS}))
    flags = judge(out)
    print("\n⚠ 守衛警示:\n  " + "\n  ".join(flags) if flags else "\n✓ 鈍器守衛全過(終王沒有比接受時更鬆、兩側各有主場)")
    return out


if __name__ == "__main__":
    guard(int(sys.argv[1]) if len(sys.argv) > 1 else 200, int(sys.argv[2]) if len(sys.argv) > 2 else 300)
