"""R247 首領戰守衛:沒有單擊上限以後,用「平衡」守(非測試;手動跑:PYTHONPATH=. python3 sim_burst.py [n];約 20 秒)

使用者 2026-12-24:「單擊上限,通通取消。要做的該是平衡,而不是直接鎖」;「(秒殺)如果是後期構築就沒問題」。
所以守的不是單擊數字,而是四件事:
  1. 前中期(主技能 ≤ 80、屬性與等級相稱)就算拿到頂裝、頂階附魔又喝滿藥水,也不能一擊打死滿血首領。
  2. 後期的一擊死機率不比使用者看過並接受的數字高太多。
  3. 爆發型構築的首領戰整體表現(平均期望剩血),不得明顯超過準備程度相同的最強近戰(雙手戰斧)。
  4. 終王勝率不得高過接受值。
警示 = 平衡跑掉了:列給使用者,附解法,由他決定;不要自己加上限,也不要自己改 ACCEPTED。

另印一列「疊到滿」(資訊、不判定):屬性、公會階級、裝備、附魔、藥水全部練到頂的後期角色,秒殺是常態,這是使用者接受的。

構築:sim_builds 的刺客 / 弓手完全體,雙手戰斧選蓄力重擊(sim_blunt)。準備:平常 / 藥水(力量、潛行、武器技能各 +15)。
首領:45 隻一般單體首領(達貢三種形態另計)。種子:怪 RNG = s*9+1(整場)/ s+1(單擊),戰鬥 RNG = s / s*7+3。
⚠ 只印不擋。判定是純函式 judge(out)(tests/test_boss_burst_r247.py 以合成表守衛)。
"""
import sys
from multiprocessing import Pool

import sim_blunt as BL
import sim_builds as SB
from tesrpg import synth
from tesrpg.rng import RNG
from tesrpg.systems import combat, inventory, stats

gd = SB.gd
BOSSES = [k for k, d in gd.bestiary.items() if d.get("solo") and not k.startswith("mehrunes_dagon")]
WALLS = {"達貢": "mehrunes_dagon", "真身": "mehrunes_dagon_true"}
POTION = 15
BURST = {"刺客": "assassin", "弓手": "archer", "戰斧蓄力": BL.register("戰斧", "windup")}
PREPS = ("平常", "藥水")
BENCH = "戰斧蓄力"           # 最強的近戰構築 = 整場表現的標竿
# 使用者看過並接受的數字(%)。改這張表 = 重新問使用者。
ACCEPTED_ONESHOT = {("刺客", "平常"): 2, ("刺客", "藥水"): 7, ("弓手", "平常"): 2, ("弓手", "藥水"): 4,
                    ("戰斧蓄力", "平常"): 2, ("戰斧蓄力", "藥水"): 5}
ACCEPTED_WALL = {("刺客", "達貢"): 0, ("刺客", "真身"): 2, ("弓手", "達貢"): 1, ("弓手", "真身"): 12}     # 平常;蓄力由 sim_blunt 守
ONESHOT_SLACK, WALL_SLACK, EDGE = 5.0, 8.0, 4.0      # 百分點
EARLY_MAX = 5.0           # 45 隻平均;血最少的海精靈劫掠船長(96 血、等級 5 就會遇到)本來就容易被高等角色一擊打死
STAGES = {60: 10, 70: 12, 80: 13}                    # 主技能: 該階段釀得出的藥水
TOP_TEMPER, TOP_FIRE, TOP_POTION = 5, 24, 19          # 裝備 / 附魔 / 藥水練到頂
_last = {}


def _drink(c, amount):
    c.potion_attr_bonus = {"strength": amount}
    c.potion_skill_bonus = {k: amount for k in ("sneak", "blade", "marksman", "blunt")}
    stats.recompute_max_resources(c, gd)
    return c


def register(who, prep):
    name = f"burst|{who}|{prep}"
    if name not in SB.BUILDS:
        base = BURST[who]

        def make(build=SB.BUILDS[base]):
            _last["c"] = _drink(build(), POTION if prep == "藥水" else 0)
            return _last["c"]
        SB.BUILDS[name], SB._POLICY[name] = make, SB._POLICY[base]
        for names in (SB._MELEE_POT_BUILDS, SB._STANCE_BUILDS):
            if base in names:
                names.add(name)
    return name


def _top_gear(c, who):
    """魔族武器、淬鍊到頂、頂階火附魔(刺客雙持都附)。"""
    weapon = synth.enchant_weapon_id("daedric_dagger" if who == "刺客" else "daedric_bow", "fire", TOP_FIRE)
    inventory.add_item(c, weapon, 2)
    if who == "刺客":
        inventory.equip_offhand(c, gd, weapon)
    c.weapon, c.weapon_temper = weapon, {weapon: TOP_TEMPER}
    return c


def staged(who, skill):
    """練到一半、卻已經拿到頂裝的刺客 / 弓手:技能與屬性封在這個階段,低階里程碑才有,沒有公會階級,藥水喝滿。"""
    c = SB.BUILDS[BURST[who]]()
    for k in ("sneak", "blade", "marksman", "acrobatics", "light_armor"):
        c.skills[k] = min(c.skills.get(k, 5), skill)
    c.attributes.update({k: min(v, skill - 5) for k, v in c.attributes.items()})
    c.factions = {}
    c.mastery_choices = {k: v for k, v in c.mastery_choices.items() if int(k.rsplit("_", 1)[1]) <= skill}
    return _drink(_top_gear(c, who), STAGES[skill])


def maxed(who):
    """後期疊到滿:主技能 100、力量與幸運 100、兄弟會最高階、頂裝、最強藥水。"""
    c = SB.BUILDS[BURST[who]]()
    c.attributes.update(strength=100, luck=100)
    c.factions = {"dark_brotherhood": 6}
    return _drink(_top_gear(c, who), TOP_POTION)


def first_hit(task):
    """滿血首領被第一擊打死的比例(%)。prep = 準備程度、階段(主技能數字)或 "疊到滿"。"""
    who, prep, boss, n = task
    dead = 0
    for s in range(n):
        c = staged(who, prep) if isinstance(prep, int) else maxed(who) if prep == "疊到滿" else SB.BUILDS[register(who, prep)]()
        foe = combat.spawn_creature(gd, boss, RNG(s + 1))
        if who == BENCH:
            combat.windup_raise(c, gd)
            combat.windup_strike(c, foe, gd, RNG(s * 7 + 3))
        else:
            combat.resolve_attack(c, foe, gd, RNG(s * 7 + 3), sneak_attack=True, aimed=who == "弓手" and prep == "疊到滿")
        dead += foe.health <= 0
    return 100 * dead / n


def whole_fight(task):
    """(勝率 %, 期望剩血 %〔輸算 0〕)。"""
    who, prep, boss, seeds = task
    name, wins, left = register(who, prep), 0, 0.0
    for s in seeds:
        if SB.fight(name, boss, s) == "win":
            wins += 1
            left += _last["c"].health / _last["c"].max_health
    return 100 * wins / len(seeds), 100 * left / len(seeds)


def judge(out):
    """純函式 → ⚠ 清單。out 的鍵:("early", who, 技能)、("oneshot", who, prep)、("health", who, prep)、("wall", who, 終王)。"""
    flags = []
    for key, value in out.items():
        kind, who, what = key
        if kind == "early" and value > EARLY_MAX:
            flags.append(f"⚠前中期秒殺 {who} 主技能 {what}:一擊打死首領 {value:.0f}%(上限 {EARLY_MAX:.0f}%)")
        if kind == "oneshot" and value > ACCEPTED_ONESHOT[(who, what)] + ONESHOT_SLACK:
            flags.append(f"⚠爆發過頭 {who} {what}:一擊打死首領 {value:.0f}%(接受時 {ACCEPTED_ONESHOT[(who, what)]}%)")
        if kind == "health" and who != BENCH and value > out[("health", BENCH, what)] + EDGE:
            flags.append(f"⚠整場過強 {who} {what}:首領戰剩血 {value:.0f}%,最強近戰只有 {out[('health', BENCH, what)]:.0f}%")
        if kind == "wall" and value > ACCEPTED_WALL[(who, what)] + WALL_SLACK:
            flags.append(f"⚠破牆線 {who}@{what} {value:.0f}%(接受時 {ACCEPTED_WALL[(who, what)]}%)")
    return flags


def guard(n=20, n_wall=300):
    mean = lambda rows: sum(rows) / len(rows)                                                # noqa: E731
    for who in BURST:
        for prep in PREPS:
            register(who, prep)
    out = {}
    with Pool(8) as pool:
        for who in BURST:
            for skill in STAGES if who != BENCH else ():
                out[("early", who, skill)] = mean(pool.map(first_hit, [(who, skill, b, n) for b in BOSSES]))
            if who != BENCH:
                out[("maxed", who, "疊到滿")] = mean(pool.map(first_hit, [(who, "疊到滿", b, n) for b in BOSSES]))
            for prep in PREPS:
                out[("oneshot", who, prep)] = mean(pool.map(first_hit, [(who, prep, b, 2 * n) for b in BOSSES]))
                out[("health", who, prep)] = mean([r[1] for r in pool.map(whole_fight, [(who, prep, b, range(n)) for b in BOSSES])])
            for wall, boss in WALLS.items() if who != BENCH else ():
                out[("wall", who, wall)] = mean([r[0] for r in pool.map(whole_fight, [(who, "平常", boss, range(i, n_wall, 10)) for i in range(10)])])
    print(f"首領戰(45 隻一般首領,每隻 {n} 場;終王 {n_wall} 場)")
    for who in BURST:
        early = "、".join(f"{s}:{out[('early', who, s)]:.0f}%" for s in STAGES) if who != BENCH else "鈍器 100 才有"
        late = "  ".join(f"{p} 一擊死 {out[('oneshot', who, p)]:.0f}% 剩血 {out[('health', who, p)]:.0f}%" for p in PREPS)
        walls = "  ".join(f"{w} {out[('wall', who, w)]:.0f}%" for w in WALLS) if who != BENCH else "終王見 sim_blunt"
        most = f"|疊到滿(資訊)一擊死 {out[('maxed', who, '疊到滿')]:.0f}%" if who != BENCH else ""
        print(f"  {who:5s}|{late}|{walls}|中期拿到頂裝的一擊死({early}){most}")
    flags = judge(out)
    print("\n⚠ 守衛警示:\n  " + "\n  ".join(flags) if flags else "\n✓ 首領戰守衛全過(只有後期能秒殺、整場不超過最強近戰、終王沒有變好打)")
    return out


if __name__ == "__main__":
    guard(int(sys.argv[1]) if len(sys.argv) > 1 else 20)
