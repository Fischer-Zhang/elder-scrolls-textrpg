"""R249 恢復 100 守衛(非測試;手動跑:PYTHONPATH=. python3 sim_resto.py [n一般] [n終王];約 1 分鐘)

守什麼:① 終王(達貢 / 真身)不會比使用者 2026-12-24 接受時更好打;② 兩側各有主場(不會有一側變成必選):
聖騎士打難纏的首領 = 振作打得快(補血不丟節奏,剩血和生生不息差不多);血很低才補的法師 = 生生不息較好(被打當場癒合)。

為什麼另寫一支:別支模擬自己重寫戰鬥迴圈,沒有同伴階段,聖騎士的打法又很弱(每三回合補一次聖化、不舉盾、不帶藥)——
舊紀錄「聖騎士打達貢 0%」就是這樣來的,會玩的話是兩成到九成多(R250 灼傷之後才降到 0~4 成)。這支直接跑**真實的 main.run_battle**,只替換「玩家選什麼動作」,
每一格都試幾套會玩的打法、取最好的:
  - 一般場面先比期望剩血(勝率 × 剩血,輸算 0)、終王先比勝率。先比勝率會因為差 1% 就挑到剩血少很多的打法。
  - 法師與治療師的打法裡一定要有「攻擊法術留一筆法力」這一套。R249 設計時漏了它,治療師帶隊打達貢量成 50%,補上後是 93%。
  - 🔴 每一欄都要試同樣幾套打法。「傷夠重就補、不等到補血線」原本只給了振作那一欄,把它對生生不息的領先從 3 個百分點灌水成 10 個。
  - 「手滑」= 血剩兩成才補,量的是沒那麼小心的玩家。

想拿它量別的節點或新點子:import 後改 VARIANTS / 打法,或用 `table()`;參數寫在各函式開頭。
構築:paladin(意志 80)/ paladin100(意志 100)/ war2h(雙手戰士把恢復練到 100)/ mage_fire / mage_shock / healer(帶兩名同伴)。
種子:每格 seed = 0..n-1;怪 RNG = seed*9+1+i,戰鬥 RNG = seed → 各欄同一批戰鬥。
⚠ 只印不擋。判定是純函式 judge(out)(tests/test_restoration100_r249.py 以合成表守衛)。
"""
import sys
from multiprocessing import Pool

import sim_builds as SB
import tesrpg.main as M
from tesrpg.creation import build_character
from tesrpg.rng import RNG
from tesrpg.state import GameState
from tesrpg.systems import combat, inventory, magic, party, stats
from tesrpg.ui import console as ui

gd = SB.gd
VARIANTS = {"none": None, "rally": "rally_heal", "mend": "wound_mend"}
GROUPS = {"融合法王": ("fused_archmage",), "魔人×4": ("dremora",) * 4}
WALLS = {"達貢": ("mehrunes_dagon",), "真身": ("mehrunes_dagon_true",)}
# 使用者接受時的勝率(%)→ 警戒線 = 接受值 + WALL_SLACK(最高 WALL_TOP)。放鬆這張表 = 重新問使用者;遊戲沒變、只是打法改好而重填,寫進 handoff。
# R250 達貢灼傷之後的值(灼傷前:意志 100 的聖騎士打達貢 94 / 97 / 100,那正是加灼傷的理由)。
ACCEPTED = {("none", "達貢"): {"paladin": 0, "paladin100": 19, "war2h": 2}, ("none", "真身"): {"paladin": 9, "paladin100": 69, "war2h": 33},
            ("rally", "達貢"): {"paladin": 5, "paladin100": 41, "war2h": 1}, ("rally", "真身"): {"paladin": 27, "paladin100": 89, "war2h": 40},
            ("mend", "達貢"): {"paladin": 0, "paladin100": 22, "war2h": 2}, ("mend", "真身"): {"paladin": 9, "paladin100": 69, "war2h": 33}}
WALL_SLACK = 12.0         # n=150 時兩格勝率差的雜訊約 11 個百分點
WALL_TOP = 99.0           # 接受值接近滿分的格子:加上誤差會超過 100、永遠不會亮 → 夾在這裡(= 變成場場贏就亮)
MAX_TEMPO = 0.85          # 聖騎士打融合法王:振作的回合數至多是生生不息的這個比例(實測約 0.6)……
MAX_BOSS_COST = 6.0       # ……而且剩血不能少超過這麼多個百分點(實測多 2~3)
MIN_CARELESS_EDGE = 12.0  # 手滑的火法師打融合法王:生生不息的勝率至少要高這麼多

# 打法:近戰 = (舉盾, 補血線, 放生機的血線, 傷夠重就補〔不等到補血線〕);法師 = (補血線, 放生機的血線, 攻擊法術留幾次治療的法力)
# 🔴 拿雙手武器的打終王不舉盾明顯較好(真身 33% 對 10%);聖騎士相反。原本三套終王打法全部舉盾,把雙手戰士量低了(對抗審查抓到)。
MELEE = {"好手": [(1, .4, .9, 0), (0, .5, .9, 1), (1, .4, .9, 1)], "終王": [(1, .4, 0, 0), (1, .4, 0, 1), (1, .5, .9, 0)],
         "終王·雙手": [(1, .4, 0, 1), (0, .4, 0, 0), (0, .4, 0, 1), (0, .5, .9, 1)]}
MAGE = {"好手": [(.5, .95, 0), (.5, .95, 2), (.7, .95, 0)], "手滑": [(.2, 0, 0), (.2, .8, 0)]}
HEALER = [(.45, 0, 2), (.45, 0, 4), (.6, 1, 2)]                       # (自己與同伴的補血線, 給全隊放生機共鳴, 留幾次治療的法力)
_last = {}


def _quiet():
    """真實主迴圈會印很多東西:模擬時全部關掉(只在模擬行程裡改,不影響遊戲)。"""
    for name in ("message", "rule", "combat_event", "combat_tick", "show_events", "loot_report", "combat_status_group", "status_line"):
        setattr(ui, name, lambda *a, **k: None)
    M._hint_once = M._report_quests = lambda *a, **k: None
    M._choose_combat_action = lambda state, _gd, enemies, allies, *a, **k: state.player._policy(enemies, allies)


def _cast(spell, target=None):
    return {"type": "cast", "spell_id": spell, "target": target}


def _mark(foes):
    """首領在場就打首領(王一倒爪牙就散),否則打血最少的。"""
    alive = [e for e in foes if combat.is_alive(e)]
    return next((e for e in alive if combat._is_solo(e, gd)), None) or min(alive, key=lambda e: e.health), len(alive)


def _has_renewal(who):
    return any(e.get("kind") == "regen" and e.get("source") == magic.SPELL_REGEN_SOURCE for e in who.active_effects)


def melee_policy(c, cfg):
    stance, low, renew, early = cfg

    def act(enemies, allies):
        target, _n = _mark(enemies)
        if stance and not combat.has_guard_stance(c):
            return {"type": "guard"}
        if c.fatigue < 0.1 * c.max_fatigue:
            return {"type": "rest"}
        if early:                                     # 傷得夠重、這道治療幾乎不會溢掉 → 不等到補血線。振作的正確用法;
            for spell in ("close_wounds", "heal"):    # 每一欄都給這套(治療被打折時,早點補對誰都有利;只給振作會把差距灌水)
                gain = magic.heal_preview(c, gd, spell, c) if magic.can_cast(c, gd, spell) else 0
                if gain >= c.max_health / 4 and gain < c.max_health - c.health + 0.1 * gain:
                    return _cast(spell)
        if c.health < low * c.max_health:
            if magic.can_cast(c, gd, "close_wounds"):
                return _cast("close_wounds")
            if inventory.count_item(c, "healing_potion"):
                return {"type": "item", "item_id": "healing_potion"}
        if renew and not _has_renewal(c) and c.health < renew * c.max_health and magic.can_cast(c, gd, "renewal"):
            return _cast("renewal")
        kind = "reckless" if SB._want_reckless(c, target, {"enemies": enemies}) else "attack"
        return {"type": kind, "target": target}
    return act


def _nuke(c, enemies, keep):
    target, n = _mark(enemies)
    pool = [s for s in c._dmg_pool if c.magicka >= magic.effective_cost(c, gd, s) + keep]
    area = next((s for s in pool if n >= 3 and "all" in gd.spells[s]["effect"]["kind"]), None)

    def worth(s):
        e = gd.spells[s]["effect"]
        return e.get("magnitude", 0) * (1 - target.resist.get(e.get("element"), 0) / 100)
    return _cast(area or max(pool, key=worth), target) if pool else {"type": "attack", "target": target}


def mage_policy(c, cfg):
    low, renew, keep = cfg
    state = {}

    def act(enemies, allies):
        heal_cost = magic.effective_cost(c, gd, "close_wounds")
        if not state.get("shield"):
            state["shield"] = True
            return _cast("stoneflesh")
        if c.health < low * c.max_health and c.magicka >= heal_cost:
            return _cast("close_wounds")
        if renew and not _has_renewal(c) and c.health < renew * c.max_health and c.magicka >= magic.effective_cost(c, gd, "renewal") + keep * heal_cost:
            return _cast("renewal")
        return _nuke(c, enemies, keep * heal_cost)
    return act


def healer_policy(c, cfg):
    low, aura, keep = cfg

    def act(enemies, allies):
        reserve = keep * magic.effective_cost(c, gd, "close_wounds")
        living = [a for a in allies if combat.is_alive(a)]
        if c.health < low * c.max_health and magic.can_cast(c, gd, "close_wounds"):
            return _cast("close_wounds")
        rally = [a for a in living if combat.heal_rally_ready(c, a, magic.heal_preview(c, gd, "heal_other", a), gd)]
        hurt = rally or [a for a in living if a.health < low * a.max_health]
        if hurt and magic.can_cast(c, gd, "heal_other"):
            return _cast("heal_other", min(hurt, key=lambda a: a.health / a.max_health))
        if aura and living and not _has_renewal(living[0]) and c.magicka >= magic.effective_cost(c, gd, "regen_aura") + reserve:
            return _cast("regen_aura")
        return _nuke(c, enemies, reserve)
    return act


def _healer():
    c = build_character(gd, name="醫", sex="female", race="breton", birthsign="mage", class_id="healer")
    c.skills.update(restoration=100, alteration=75, mysticism=75, destruction=50, illusion=50, alchemy=75, speechcraft=50,
                    light_armor=60, acrobatics=45, athletics=45)
    c.attributes.update(willpower=100, intelligence=90, personality=70, endurance=70)
    c._dmg_pool = ["arcane_nova", "arcane_blast", "arcane_bolt", "fireball", "lightning_bolt"]
    c.spells = c._dmg_pool + ["close_wounds", "heal_other", "regen_aura", "renewal", "stoneflesh"]
    SB._equip_set(c, "archmage", pieces=("hood", "robe", "gloves", "slippers"))
    SB._choices(c, {"restoration_50": "triage", "mysticism_75": "arcane_focus"})
    c.companions = ["farkas", "shieldmaiden"]
    c.companion_bond = {"farkas": 30, "shieldmaiden": 30}
    for cid, weapon in (("farkas", "daedric_warhammer"), ("shieldmaiden", "daedric_sword")):
        for iid in (weapon, "daedric_cuirass"):
            inventory.add_item(c, iid, 1)
            (c.weapon_temper if gd.item(iid).get("kind") == "weapon" else c.armor_temper)[iid] = 5
            party.equip_gear(c, gd, cid, iid)
    return c


def make(build, variant):
    if build == "healer":
        c = _healer()
    elif build == "war2h":
        c = SB.BUILDS["warrior_2H"]()
        c.skills["restoration"] = 100
        c.spells = ["close_wounds", "heal", "renewal"]
    else:
        c = SB.BUILDS["paladin" if build == "paladin100" else build]()
        c.spells = list(c.spells) + ["renewal"]
        if build == "paladin100":
            c.attributes["willpower"] = 100
    c.mastery_choices.update(restoration_25="resto_basics", restoration_75="overheal_ward")
    c.mastery_choices.setdefault("restoration_50", "holy_zeal")
    c.mastery_choices.pop("restoration_100", None)
    if VARIANTS[variant]:
        c.mastery_choices["restoration_100"] = VARIANTS[variant]
    stats.recompute_max_resources(c, gd, restore_full=True)
    if not hasattr(c, "_dmg_pool"):
        inventory.add_item(c, "healing_potion", SB._COMBAT_POTIONS)
    return c


def cell(task):
    """一格(構築 × 變體 × 敵人 × 打法)→ (勝場數, 期望剩血總和, 勝場的行動次數總和)。"""
    build, variant, ids, cfg, seeds = task
    _quiet()
    wins, hp, turns = 0, 0.0, 0
    policy = healer_policy if build == "healer" else mage_policy if build.startswith(("mage", "arcanist")) else melee_policy
    for seed in seeds:
        c = make(build, variant)
        choose, count = policy(c, cfg), [0]

        def counted(enemies, allies, choose=choose, count=count):
            count[0] += 1
            return choose(enemies, allies)
        c._policy = counted
        foes = [combat.spawn_creature(gd, t, RNG(seed * 9 + 1 + i)) for i, t in enumerate(ids)]
        result = M.run_battle(GameState(player=c, rng=RNG(seed)), gd, foes, companions=None if build == "healer" else [], alerted=True)
        if result == "victory":
            wins += 1
            hp += max(0.0, c.health / c.max_health)
            turns += count[0]
    return wins, hp, turns


def table(rows, variants=tuple(VARIANTS), workers=8):
    """rows = [(構築, 打法名, 場面名, 敵人 id, 打法清單, 場數)] → {(構築, 打法名, 變體, 場面名): (勝率 %, 期望剩血 %, 勝場回合)};每格取最好的打法。"""
    tasks, keys = [], []
    for build, skill, scene, ids, cfgs, n in rows:
        for v in variants:
            for cfg in cfgs:
                keys.append((build, skill, v, scene, n))
                tasks.append((build, v, ids, cfg, range(n)))
    with Pool(workers) as pool:
        results = pool.map(cell, tasks, chunksize=1)
    out = {}
    for (build, skill, v, scene, n), (wins, hp, turns) in zip(keys, results):
        got, key = (100 * wins / n, 100 * hp / n, turns / max(1, wins)), (build, skill, v, scene)
        rank = (lambda r: r[:2]) if scene in WALLS else (lambda r: (r[1], r[0]))
        if key not in out or rank(got) > rank(out[key]):
            out[key] = got
    return out


def judge(out):
    """純函式:out = {(構築, 打法名, 變體, 場面): (勝率 %, 期望剩血 %, 勝場回合)} → ⚠ 清單。"""
    flags = []
    for (variant, wall), accepted in ACCEPTED.items():
        for build, limit in accepted.items():
            rate = out[(build, "終王", variant, wall)][0]
            if rate > min(limit + WALL_SLACK, WALL_TOP):
                flags.append(f"⚠破牆線 {build} {variant}@{wall} {rate:.0f}%(接受時 {limit}%)")
    rally, mend = (out[("paladin", "好手", v, "融合法王")] for v in ("rally", "mend"))
    if rally[2] > MAX_TEMPO * mend[2] or rally[1] < mend[1] - MAX_BOSS_COST:
        flags.append(f"⚠節點失衡:聖騎士打融合法王,振作 {rally[2]:.1f} 回合 / 剩血 {rally[1]:.0f}%、生生不息 {mend[2]:.1f} 回合 / {mend[1]:.0f}%,振作失去「打得快」的主場")
    careless = out[("mage_fire", "手滑", "mend", "融合法王")][0] - out[("mage_fire", "手滑", "rally", "融合法王")][0]
    if careless < MIN_CARELESS_EDGE:
        flags.append(f"⚠節點失衡:手滑的火法師打融合法王,生生不息只比振作多 {careless:+.1f} 個百分點勝率,失去主場")
    return flags


def guard(n_group=100, n_wall=150):
    rows = [("paladin", "好手", s, ids, MELEE["好手"], n_group) for s, ids in GROUPS.items()]
    rows += [("mage_fire", k, s, ids, MAGE[k], n_group) for k in MAGE for s, ids in GROUPS.items()]
    rows += [("healer", "帶兩名同伴", "達貢", WALLS["達貢"], HEALER, n_group)]
    rows += [(b, "終王", s, ids, MELEE["終王·雙手" if b == "war2h" else "終王"], n_wall) for b in ("paladin", "paladin100", "war2h") for s, ids in WALLS.items()]
    out = table(rows)
    print(f"恢復 100(每格 = 勝率% / 期望剩血% / 勝場回合,取最好的打法;一般 n={n_group}、終王 n={n_wall};none = 不選、rally = 振作、mend = 生生不息)")
    for build, skill, scene, *_ in rows:
        print(f"  {build:<11}{skill:<6}{scene:<6}" + "".join("{:>8} {:>3.0f} /{:>4.0f} /{:>5.1f}".format(v, *out[(build, skill, v, scene)]) for v in VARIANTS))
    flags = judge(out)
    print("\n⚠ 守衛警示:\n  " + "\n  ".join(flags) if flags else "\n✓ 恢復守衛全過(終王沒有比接受時更鬆、兩側各有主場)")
    return out


if __name__ == "__main__":
    guard(int(sys.argv[1]) if len(sys.argv) > 1 else 100, int(sys.argv[2]) if len(sys.argv) > 2 else 150)
