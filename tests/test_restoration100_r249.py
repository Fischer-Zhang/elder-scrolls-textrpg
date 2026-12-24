"""R249 恢復 100:聖療·振作(單體治療補回夠多 → 被補的人立刻反擊)/ 生生不息(生機在身,受擊當場癒合)。

使用者 2026-12-24 從紙面選定兩側。舊兩側:治療 +20%(法師全溢掉、量不出作用)、每回合白送 8 血(純被動、又讓終王變簡單)。

守衛:
  振作
    1. 門檻 = 受術者血量上限的四分之一(上下界、換哪一道治療術都同一把尺);沒選 → 什麼都不發生
    2. 自己:打上一次的目標(已倒 → 血最少的)、付一次揮擊的體力、不吃偷襲、吃格擋姿態的攻擊稅
    3. 同伴 / 召喚物:會嘲諷的召喚物也是真的打一下;被恐懼 / 麻痺的不動
    4. 不觸發:補不夠、治療之環、生機、破曉之光、灼燒不死、備戰與戰鬥外施法、潛伏中、已蓄力
    5. 選單 / ↻ 標籤說的「補多少、會不會反擊」= 實際結果
  生生不息
    6. 當場癒合 ≤ 每回合回復量的一半、≤ 這一下的傷害、≤ 缺的血;死者不癒合;沒打中不癒合
    7. 自己與同伴都有;同伴 / 敵方自己施放的回復沒有;單槽規則不變
  共通
    8. 舊存檔選過舊兩側 → 讀檔清掉、重新二選一
    9. 「↻ 再施」記得上次是灼燒不死(原本漏記 → 變成補自己),標籤說清楚這次會打誰 / 補誰,而且和按下去的結果一致
   10. 只有一名同伴時援護術直接施放、不開選單 → 法術清單上就要看得到會不會反擊
每條測試走真實的 main.run_battle / combat / magic,不重寫一份規則。
"""
import io

from rich.console import Console

import tesrpg.ui.console as ui

ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

import tesrpg.main as main          # noqa: E402
from tesrpg import formulas         # noqa: E402
from tesrpg.creation import build_character   # noqa: E402
from tesrpg.gamedata import get_gamedata      # noqa: E402
from tesrpg.models import Character           # noqa: E402
from tesrpg.rng import RNG                    # noqa: E402
from tesrpg.state import GameState, GameTime  # noqa: E402
from tesrpg.systems import combat, inventory, magic, mastery, progression, stats   # noqa: E402

GD = get_gamedata()
HEALS = ["minor_heal", "heal", "close_wounds", "heal_other", "healing_circle", "renewal", "regen_aura", "dawn_judgment"]


def _char(option=None, max_health=200, weapon="steel_sword", **skills):
    c = build_character(GD, name="醫", sex="male", race="nord", birthsign="lady", class_id="knight")
    c.skills.update(restoration=100, blade=80, **skills)
    c.attributes["willpower"] = 80
    c.spells = list(HEALS)
    c.weapon = weapon
    if option:
        c.mastery_choices["restoration_100"] = option
    stats.recompute_max_resources(c, GD, restore_full=True)
    c.max_health = c.health = max_health
    c.max_magicka = c.magicka = 5000
    c.max_fatigue = c.fatigue = 500
    return c


def _foe(tid="bandit", seed=1, health=5000):
    e = combat.spawn_creature(GD, tid, RNG(seed))
    e.max_health = e.health = health
    return e


def _battle(c, foes, actions, companions=(), allies=None, **kw):
    """真實 run_battle:依序做 actions(每項可以是 dict 或 fn(enemies, allies) → dict),做完就逃離戰場;
    敵人不出手(只量玩家這一側)。回 (每次 resolve_attack 的紀錄, 戰報文字)。"""
    log, text, todo = [], [], list(actions)
    old = (main._choose_combat_action, combat.resolve_attack, combat.try_flee, ui.message, main._cmsg, ui.combat_event)
    real = old[1]
    foe_ids = {id(f) for f in foes}

    def choose(state, gamedata, enemies, battle_allies, *a, **k):
        if not todo:
            return {"type": "flee"}
        act = todo.pop(0)
        return act(enemies, battle_allies) if callable(act) else act

    def attack(attacker, defender, gamedata, rng, **k):
        if id(attacker) in foe_ids:
            return {"hit": False, "attacker": "", "defender": "", "damage": 0, "blocked": False, "skill_events": []}
        ev = real(attacker, defender, gamedata, rng, **k)
        log.append({"who": attacker, "target": defender, "kw": k, "ev": ev})
        return ev

    main._choose_combat_action, combat.resolve_attack, combat.try_flee = choose, attack, lambda *a, **k: True
    ui.message = lambda t, *a, **k: text.append(t)
    main._cmsg = lambda t, *a, **k: text.append(t)
    ui.combat_event = lambda ev, *a, **k: [x.__setitem__("shown", True) for x in log if x["ev"] is ev]
    st = GameState(player=c, rng=RNG(5), time=GameTime())
    try:
        if allies is not None:
            main.run_battle(st, GD, foes, companions=[], carry_allies=allies, **kw)
        else:
            main.run_battle(st, GD, foes, companions=list(companions), **kw)
    finally:
        (main._choose_combat_action, combat.resolve_attack, combat.try_flee, ui.message, main._cmsg, ui.combat_event) = old
    return log, "\n".join(text)


def _cast(spell, target=None):
    return {"type": "cast", "spell_id": spell, "target": target}


# ── 振作 ─────────────────────────────────────────────────────
def test_threshold_is_a_quarter_of_the_patients_health():
    """門檻以受術者血量上限為準:正好四分之一 → 反擊;少 1 點 → 不反擊;沒選 → 從不。"""
    c = _char("rally_heal", max_health=202)                       # 202 / 4 = 50.5 → 需要 51
    assert combat.heal_rally_need(c, c, GD) == 51
    for missing, expect in ((51, 1), (50, 0)):
        c.health = c.max_health - missing
        log, _ = _battle(c, [_foe()], [_cast("close_wounds")])
        assert c.health == c.max_health and len(log) == expect, (missing, len(log))
    c.health = 60                                                 # 傷得很重,但小治療一次補不到四分之一
    small = magic.heal_preview(c, GD, "minor_heal", c)
    assert small < 51
    assert not _battle(c, [_foe()], [_cast("minor_heal")])[0]
    for option in (None, "wound_mend"):
        c = _char(option)
        c.health = 20
        assert not _battle(c, [_foe()], [_cast("close_wounds")])[0], option


def test_self_strike_is_a_plain_attack_on_the_last_target():
    """自己的反擊 = 一次普通攻擊:打上一次的目標、付一次揮擊的體力、不吃偷襲(就算還握有先機)、吃格擋姿態的攻擊稅。"""
    c = _char("rally_heal")
    c.health = 50
    a, b = _foe(seed=1, health=4000), _foe(seed=2, health=5000)
    cost_cast = magic.spell_fatigue_cost(c, GD, "close_wounds")
    swing = combat.attack_fatigue_cost(c, GD)
    f0 = c.fatigue
    log, text = _battle(c, [a, b], [_cast("close_wounds")])       # 第一回合就補:還握有偷襲先機、也還沒有上一個目標
    assert [x["target"] for x in log] == [a], "沒有上一個目標 → 打血最少的"
    assert log[0]["kw"]["sneak_attack"] is False and log[0]["ev"]["sneak"] is None
    assert abs((f0 - c.fatigue) - (cost_cast + swing)) < 1e-6, "只多付一次揮擊"
    assert "順勢反擊" in text and log[0].get("shown"), "那一下要印進戰報"
    c.health = 50
    log, _ = _battle(c, [a, b], [{"type": "attack", "target": b}, _cast("close_wounds")])
    assert [x["target"] for x in log] == [b, b], "打上一次的目標(即使別人血比較少)"
    dead = _foe(seed=3, health=1)
    c.health = 50
    c.skills["blade"] = 100
    c.attributes["agility"] = 100
    log, _ = _battle(c, [dead, a, b], [{"type": "attack", "target": dead}] * 6 + [_cast("close_wounds")])
    assert not combat.is_alive(dead) and log[-1]["target"] is a, "上一個目標倒了 → 血最少的"
    inventory.add_item(c, "steel_shield", 1)
    inventory.equip_armor(c, GD, "steel_shield")
    c.health = 50
    log, _ = _battle(c, [a], [{"type": "guard"}, _cast("close_wounds")])
    assert log[-1]["kw"]["damage_factor"] == formulas.GUARD_STANCE_DAMAGE_TAX, "舉著盾打,攻擊稅照算"
    seen = []
    real, combat.resolve_attack = combat.resolve_attack, lambda *a, **k: seen.append(k["damage_factor"]) or {}
    try:
        combat.heal_rally_strike(c, c, [a], GD, RNG(1))
        combat.heal_rally_strike(c, c, [a], GD, RNG(1), damage_mult=0.5)          # sim 直接給數字
        assert combat.heal_rally_strike(c, c, [], GD, RNG(1)) is None, "場上沒有活著的敵人 → 沒得打"
    finally:
        combat.resolve_attack = real
    assert seen == [1.0, 0.5]


def test_ally_and_summon_strike_back_with_a_real_attack():
    """援護術補同伴 / 召喚物 → 由牠反擊;招式表裡有嘲諷的召喚物也必須是真的打一下;動彈不得的不動;玩家不多付體力。"""
    c = _char("rally_heal")
    ally = combat.spawn_companion(GD, "farkas", RNG(1))
    tank = combat.spawn_creature(GD, "summoned_dremora", RNG(2))
    tank.summon_turns = 9
    assert any(a.get("taunt") for a in tank.attacks), "夾具前提:魔人召喚物會嘲諷"
    foe = _foe()
    for who in (ally, tank):
        for seed in range(12):                                    # 嘲諷是隨機抽到的 → 多跑幾次才驗得到
            who.health = 1
            who.active_effects.clear()
            before = c.fatigue
            st, ev = combat.heal_rally_strike(c, who, [foe], GD, RNG(seed))
            assert st is foe and ev["attacker"] == who.name and c.fatigue == before
    for status, expect in ((None, 1), ("fear", 0), ("paralyze", 0)):
        ally = combat.spawn_companion(GD, "farkas", RNG(1))
        ally.health = 1

        def heal(enemies, allies, ally=ally, status=status):
            if status:
                ally.active_effects.append({"kind": status, "turns": 9})
            return _cast("heal_other", ally)

        log, text = _battle(c, [foe], [heal], allies=[ally])
        mine = [x for x in log if x["who"] is ally and "sneak_attack" not in x["kw"]]
        extra = len(mine) - (0 if status else 1)                  # 沒被控住的話,同伴階段本來就會打一次
        assert extra == expect, (status, len(mine))
        assert ("立刻反擊" in text) == bool(expect)


def test_ally_strike_follows_its_usual_targeting():
    """反擊照牠平常的挑目標方式:游擊型同伴集火(先點治療者);召喚物只有玩家選了戰陣號令(召喚 50)才集火;其餘隨機。"""
    c = _char("rally_heal", conjuration=100)
    healer_foe, bandit = _foe("moor_witch", seed=1), _foe(seed=2, health=1000)
    foes = [bandit, _foe(seed=3), _foe(seed=4), healer_foe]
    hunter = combat.spawn_companion(GD, "farkas", RNG(1))
    tank = combat.spawn_creature(GD, "summoned_dremora", RNG(2))
    tank.summon_turns = 9

    def targets(who):
        return {id(combat.heal_rally_strike(c, who, foes, GD, RNG(s))[0]) for s in range(25)}

    assert len(targets(hunter)) > 1 and len(targets(tank)) > 1, "沒有集火傾向 → 隨機"
    c.companion_build["farkas"] = "skirmisher"
    assert targets(hunter) == {id(healer_foe)}, "游擊型:先點治療者"
    assert len(targets(tank)) > 1, "同伴的傾向不影響召喚物"
    c.mastery_choices["conjuration_50"] = next(o["opt_id"] for n in GD.mastery if n["id"] == "conjuration_50"
                                               for o in n["options"] if o["kind"] == "summon_focus")
    assert targets(tank) == {id(healer_foe)}, "戰陣號令:召喚物也集火"


def test_what_does_not_trigger_a_rally():
    """群體治療、生機、破曉之光、灼燒不死、備戰 / 戰鬥外施法、潛伏中、已舉起重兵 —— 都不反擊;那兩個狀態也不會被吃掉。"""
    skel = _foe("skeleton")
    c = _char("rally_heal")
    for spell, target in (("renewal", None), ("dawn_judgment", None), ("close_wounds", skel)):
        c.health = 20
        assert not _battle(c, [skel], [_cast(spell, target)])[0], spell
    ally = combat.spawn_companion(GD, "farkas", RNG(1))
    ally.health = 1
    log, _ = _battle(c, [_foe()], [_cast("healing_circle")], allies=[ally])
    assert sum(x["who"] is ally for x in log) == 1, "治療之環:只有同伴階段本來那一下"
    c.health = 20
    log = []
    real, combat.resolve_attack = combat.resolve_attack, lambda *a, **k: log.append(a) or {}
    try:
        magic.cast(c, GD, "close_wounds", RNG(1))                 # 備戰 / 地城探索 / 城鎮施法直接走 magic.cast
    finally:
        combat.resolve_attack = real
    assert c.health > 100 and not log
    c = _char("rally_heal", weapon="steel_warhammer", blunt=100)
    c.mastery_choices["blunt_100"] = "concussion"
    c.health = 20
    log, _ = _battle(c, [_foe()], [{"type": "windup"}, _cast("close_wounds"), lambda es, al: {"type": "attack", "target": es[0]}])
    assert len(log) == 1 and log[0]["kw"]["damage_factor"] > 1, "蓄好的重擊留到真正攻擊時才揮"
    c = _char("rally_heal")
    c.active_effects.append({"kind": combat.LURK_KIND, "turns": combat.PERSISTENT_TURNS})
    assert combat.has_lurk(c) and not combat.heal_rally_ready(c, c, c.max_health, GD)
    assert combat.heal_rally_ready(c, combat.spawn_companion(GD, "farkas", RNG(1)), 9999, GD), "你潛伏著,同伴照樣可以反擊"


def test_menu_says_exactly_what_will_happen():
    """選單與 ↻ 的「補 N 血·會反擊 / 不會反擊(需補 M)」對上真實施法的補量與有沒有出手(各種血量、體力、每道單體治療)。"""
    for spell in ("minor_heal", "heal", "close_wounds"):
        for health in (10, 90, 130, 150, 199, 200):
            for fatigue in (500, 120, 0):
                c = _char("rally_heal")
                c.health, c.fatigue = health, fatigue
                note = main._heal_rally_note(c, c, GD, spell)
                assert note and note in main._repeat_cast_hint(c, GD, spell, c)
                log, _ = _battle(c, [_foe()], [_cast(spell)])
                assert note.startswith(f"補 {int(c.health - health)} 血·"), (spell, health, fatigue, note, c.health)
                assert ("不會反擊" in note) == (not log), (spell, health, fatigue, note, len(log))
    c = _char("rally_heal")
    ally = combat.spawn_companion(GD, "farkas", RNG(1))
    for health in (1, ally.max_health - 30, ally.max_health):
        ally.health = health
        note = main._heal_rally_note(c, ally, GD, "heal_other")
        magic.cast(c, GD, "heal_other", RNG(1), target=ally, battle={"allies": [ally]})
        assert note.startswith(f"補 {int(ally.health - health)} 血·")
        assert ("不會反擊" in note) == (not combat.heal_rally_ready(c, ally, ally.health - health, GD))
    for option, spell in ((None, "heal"), ("wound_mend", "heal"), ("rally_heal", "renewal"), ("rally_heal", "healing_circle"),
                          ("rally_heal", "dawn_judgment")):
        c = _char(option)
        c.health = 20
        assert main._heal_rally_note(c, c, GD, spell) == "" == main._heal_rally_suffix(c, c, GD, spell), (option, spell)
    c = _char("rally_heal")
    c.health = 20
    assert "反擊" not in main._repeat_cast_hint(c, GD, "consecration"), "不是治療 → 不標"
    c.active_effects.append({"kind": combat.LURK_KIND, "turns": combat.PERSISTENT_TURNS})
    c.health = c.max_health - combat.heal_rally_need(c, c, GD)
    assert main._heal_rally_note(c, c, GD, "close_wounds").endswith("·不會反擊(潛伏中)"), "補得夠多,只是現在出不了手 → 說出原因"
    c = _char("rally_heal", weapon="steel_warhammer", blunt=100)
    c.mastery_choices["blunt_100"] = "concussion"
    c.health = 20
    c.active_effects.append({"kind": combat.WINDUP_KIND, "turns": combat.PERSISTENT_TURNS})
    assert combat.is_winding(c, GD) and main._heal_rally_note(c, c, GD, "close_wounds").endswith("·不會反擊(重擊蓄勢中)")
    ally.health = 1
    ally.active_effects = [{"kind": "fear", "turns": 2}]
    assert main._heal_rally_note(c, ally, GD, "heal_other").endswith("·不會反擊(動彈不得)"), "你在蓄力不影響同伴,是牠自己動不了"


def test_labels_follow_the_steed():
    """騎著法駒打(野外)治療較強:施法選單、選同伴、↻ 標的補量都跟著變;沒騎著打就不變。真的走一次 _choose_combat_action。"""
    c = _char("rally_heal")
    c.active_mount = "magesteed"
    c.max_health, c.health = 9999, 1
    allies = [combat.spawn_companion(GD, i, RNG(1)) for i in ("farkas", "shieldmaiden")]
    for a in allies:
        a.max_health, a.health = 9999, 1
    st, foe, seen = GameState(player=c, rng=RNG(1), time=GameTime()), _foe(), {}
    old = ui.menu, main._grouped_combat_menu

    for mounted in (False, True):
        labels = []

        def menu(title, opts, **k):
            labels.extend(opts)
            return "heal_other" if "施放哪道" in title else "0"

        def grouped(opts):
            labels.extend((o[0], str(o[1])) for o in opts)
            return "cast"

        ui.menu, main._grouped_combat_menu = menu, grouped
        try:
            mem = {"last": {"type": "cast", "spell_id": "close_wounds", "target": None}, "ally": None, "target": None}
            main._choose_combat_action(st, GD, [foe], allies, mounted=mounted, mem=mem)
        finally:
            ui.menu, main._grouped_combat_menu = old
        text = dict((k, v) for k, v in labels)
        mine, theirs = (magic.heal_preview(c, GD, s, w, mounted) for s, w in (("close_wounds", c), ("heal_other", allies[0])))
        assert f"補 {mine} 血·" in text["close_wounds"] and f"補 {mine} 血·" in text["repeat"], (mounted, mine)
        assert f"補 {theirs} 血·" in text["0"], (mounted, theirs)
        assert "反擊" not in text["renewal"] and "反擊" not in text["healing_circle"]
        seen[mounted] = mine
        assert main._heal_rally_suffix(c, c, GD, "close_wounds") == f" · 補 {seen[False]} 血·不會反擊(需補 2500)", "沒說騎著就是沒騎"
    assert seen[True] > seen[False]
    plain = _char()
    plain.health = 20
    labels = []
    ui.menu, main._grouped_combat_menu = lambda title, opts, **k: labels.extend(opts), lambda opts: "cast"
    try:
        main._choose_combat_action(GameState(player=plain, rng=RNG(1), time=GameTime()), GD, [foe], [], mem={"last": None})
    except RecursionError:
        pass                                                      # 「返回」會退回行動選單,這裡只要標籤
    finally:
        ui.menu, main._grouped_combat_menu = old
    assert labels and all(not v.rstrip().endswith("·") and "反擊" not in v and "癒合至多" not in v for _k, v in labels), "沒選節點 → 標籤和以前一樣"


def test_repeat_label_names_who_it_will_heal():
    """「↻ 再施:援護術」標的是上次援護的那位(還站在場上才標);對自己的治療標自己。"""
    c = _char("rally_heal")
    a, b = (combat.spawn_companion(GD, i, RNG(1)) for i in ("farkas", "shieldmaiden"))
    a.health = 1
    foe = _foe()

    def label(mem_ally, allies, spell="heal_other"):
        mem = {"last": {"type": "cast", "spell_id": spell, "target": mem_ally}, "ally": mem_ally, "target": None}
        return main._repeat_option(c, GD, [foe], allies, mem) or ""

    assert f"→{a.name}（" in label(a, [a, b]) and "·會反擊" in label(a, [a, b])
    assert f"→{b.name}（" in label(b, [a, b]) and "不會反擊" in label(b, [a, b])
    fallen = combat.spawn_companion(GD, "farkas", RNG(1))
    fallen.health = 0
    for gone, field in ((a, [b]), (fallen, [fallen, b])):         # 上次那位不在了,只剩一名 → 按下去就是補牠,標籤也要說牠
        assert f"→{b.name}（" in label(gone, field) and "不會反擊" in label(gone, field)
    assert label(None, [a, b]).endswith("（重選同伴)") and label(None, []) == "" and "重選" not in label(a, [a, b])
    c.health = 20
    mem = {"last": {"type": "cast", "spell_id": "close_wounds", "target": None}, "ally": a, "target": None}
    assert f"補 {int(magic.heal_preview(c, GD, 'close_wounds', c))} 血·會反擊" in main._repeat_option(c, GD, [foe], [a], mem)


def test_heal_amount_has_one_source():
    """治療量的單一出處(選單預覽與實際施法共用)—— 用算得出來的數字釘住,不只是「兩邊一樣」:
    空體力 ×0.75、法駒 ×1.2、騎士團眷顧與瑪拉之佑只加在治療自己。"""
    c = _char()
    c.max_health, c.health = 9999, 1
    power = magic._power(c, GD, "restoration")
    ally = combat.spawn_companion(GD, "farkas", RNG(1))
    ally.max_health, ally.health = 9999, 1
    assert magic.heal_preview(c, GD, "close_wounds", c) == round(95 * power)
    c.fatigue = 0
    assert magic.heal_preview(c, GD, "close_wounds", c) == round(95 * power * 0.75)
    c.fatigue = 125                                               # 體力剩四分之一:折減走曲線中段
    assert magic.fatigue_ratio(c) == 0.25 and 0.75 < formulas.cast_fatigue_power_factor(0.25) < 1.0
    assert magic.heal_preview(c, GD, "close_wounds", c) == round(95 * (power * formulas.cast_fatigue_power_factor(0.25)))
    c.max_fatigue = 0
    assert magic.fatigue_ratio(c) == 0.0
    c.max_fatigue = c.fatigue = 500
    c.active_mount = "magesteed"
    assert magic.heal_preview(c, GD, "close_wounds", c, True) == round(95 * (power * 1.2)) > magic.heal_preview(c, GD, "close_wounds", c)
    assert magic.cast_power(c, GD, "restoration", 1.0) == power, "有法駒但沒騎著打 → 沒有加成"
    old = (magic.factions.restoration_boon, None)
    from tesrpg.systems import divines
    mara, divines.heal_power_bonus = divines.heal_power_bonus, lambda ch: 0.1
    magic.factions.restoration_boon = lambda ch, g: 0.2
    try:
        assert magic.heal_preview(c, GD, "close_wounds", c) == round(95 * power * 1.3)
        assert magic.heal_preview(c, GD, "heal_other", ally) == round(50 * power)
        for spell, who in (("close_wounds", c), ("heal_other", ally)):
            for mounted in (False, True):
                who.health = 1
                want = magic.heal_preview(c, GD, spell, who, mounted)
                magic.cast(c, GD, spell, RNG(1), target=who if who is ally else None, battle={"allies": [ally]}, mounted=mounted)
                assert who.health == 1 + want, (spell, mounted)
    finally:
        magic.factions.restoration_boon, divines.heal_power_bonus = old[0], mara


def test_who_counts_as_the_patient():
    """單體治療補的是誰:對自己 / 對著活人放(照樣補自己)→ 自己;援護 → 那位同伴;對不死放是灼燒 → 沒有;群體與非治療 → 沒有。"""
    c = _char("rally_heal")
    skel, man = _foe("skeleton"), _foe()
    ally = combat.spawn_companion(GD, "farkas", RNG(1))
    who = lambda spell, target=None: magic.single_heal_target(c, GD, spell, target)
    assert who("close_wounds") is c and who("close_wounds", man) is c and who("close_wounds", skel) is None
    assert who("heal_other", ally) is ally
    assert all(who(s) is None for s in ("healing_circle", "renewal", "regen_aura", "dawn_judgment", "consecration"))
    titles = []
    menu, ui.menu = ui.menu, lambda title, opts, **k: titles.append((title, opts)) or "0"
    try:
        allies = [combat.spawn_companion(GD, i, RNG(1)) for i in ("farkas", "shieldmaiden")]
        allies[0].health = 1
        assert main._choose_ally_target(GameState(player=c), GD, allies, "heal_other") is allies[0]
        assert main._choose_ally_target(GameState(player=c), GD, allies) is allies[0]
    finally:
        ui.menu = menu
    assert "·會反擊" in titles[0][1][0][1] and "不會反擊" in titles[0][1][1][1] and "反擊" not in titles[1][1][0][1]


# ── 生生不息 ──────────────────────────────────────────────────
def _hit(defender, damage_seed, foe=None):
    foe = foe or _foe("dremora")
    before = defender.health
    ev = combat.resolve_attack(foe, defender, GD, RNG(damage_seed))
    return before, ev


def test_wound_mends_on_the_spot_but_never_more_than_the_hit():
    """每次被打中:癒合 = min(每回合回復量的一半, 這一下的傷害, 缺的血);沒打中 / 沒有生機 / 沒選 → 0。"""
    seen = {"上限": 0, "小傷": 0, "落空": 0}
    for foe in (_foe("dremora"), _foe("giant_rat"), _foe("wolf")):
        for seed in range(60):
            c = _char("wound_mend", max_health=400)
            c.health = 300
            magic.cast(c, GD, "renewal", RNG(1))
            entry = next(e for e in c.active_effects if e["kind"] == "regen")
            cap = round(entry["magnitude"] * 0.5)
            assert entry["mend"] == cap == magic.mend_preview(c, GD, "renewal") > 0
            before, ev = _hit(c, seed, foe)
            want = min(cap, ev["damage"]) if ev["hit"] else 0
            assert ev["mended"] == want and c.health == before - ev["damage"] + want, (foe.template_id, seed, ev)
            seen["落空" if not ev["hit"] else "上限" if ev["damage"] > cap else "小傷"] += 1
    assert min(seen.values()) >= 3, f"三種情況都要真的出現過:{seen}"
    c = _char("wound_mend")
    before, ev = _hit(c, 3)
    assert ev["hit"] and ev["mended"] == 0, "身上沒有生機"
    c.active_effects.append({"kind": "regen", "magnitude": 20, "turns": 0, "mend": 10})
    assert _hit(c, 3)[1]["mended"] == 0, "已到期的不算"
    c.active_effects[-1]["turns"] = 1
    c.health, dmg = 200, _hit(c, 3)[1]["damage"]
    c.health = dmg + 1                                            # 挨完剛好剩 1 滴:還站著 → 照樣癒合;最後一回合也算
    assert _hit(c, 3)[1]["mended"] == min(10, dmg) and c.health == 1 + min(10, dmg)
    for option in (None, "rally_heal"):
        c = _char(option)
        magic.cast(c, GD, "renewal", RNG(1))
        assert magic.mend_preview(c, GD, "renewal") == 0
        assert _hit(c, 3)[1]["mended"] == 0, option


def test_the_dead_do_not_mend():
    """致命的那一下不會被「當場癒合」拉回來;真實戰鬥裡掛著生機照樣會死。"""
    c = _char("wound_mend", max_health=30)
    c.health = 3
    magic.cast(c, GD, "renewal", RNG(1))
    c.health = 3
    killed = 0
    for seed in range(20):
        c.health = 3
        ev = combat.resolve_attack(_foe("dremora"), c, GD, RNG(seed))
        if ev["hit"] and ev["damage"] >= 3:
            killed += 1
            assert c.health == 0 and ev["mended"] == 0 and ev["defender_dead"]
    assert killed >= 5


def test_allies_mend_only_from_the_players_spell():
    """生機共鳴讓同伴 / 召喚物也當場癒合;同伴自己施的回復(支援 AI)與敵方祭司的不帶;單槽取代時換成新的那一道。"""
    c = _char("wound_mend")
    ally = combat.spawn_companion(GD, "farkas", RNG(1))
    tank = combat.spawn_creature(GD, "summoned_dremora", RNG(2))
    magic.cast(c, GD, "regen_aura", RNG(1), battle={"allies": [ally, tank]})
    for who in (ally, tank):
        who.health = who.max_health
        hits = [combat.resolve_attack(_foe("dremora", seed=s), who, GD, RNG(s)) for s in range(12)]
        assert any(h["mended"] > 0 for h in hits) and all(h["mended"] <= h["damage"] for h in hits)
    mage = combat.spawn_companion(GD, "drelas", RNG(1))
    c.health = 10
    c.active_effects.clear()
    assert magic.companion_support_act(mage, c, [mage], GD) is not None
    regen = [e for e in c.active_effects if e["kind"] == "regen"]
    assert regen and "mend" not in regen[0], "同伴施的生機共鳴不吃你的里程碑"
    magic.cast(c, GD, "renewal", RNG(1))
    regen = [e for e in c.active_effects if e["kind"] == "regen"]
    assert len(regen) == 1 and regen[0]["mend"] > 0, "單槽:你的生機取代同伴那一道"


def test_mend_shows_in_menu_and_battle_log():
    c = _char("wound_mend")
    for fatigue in (500, 0):                                       # 體力見底時生機比較弱,標示也跟著變
        c.fatigue = fatigue
        for spell in ("renewal", "regen_aura"):
            ally = combat.spawn_companion(GD, "farkas", RNG(1))
            want = magic.mend_preview(c, GD, spell)
            f0 = c.fatigue
            magic.cast(c, GD, spell, RNG(1), battle={"allies": [ally]})
            c.fatigue = f0
            who = c if spell == "renewal" else ally
            assert want == next(e["mend"] for e in who.active_effects if e["kind"] == "regen") > 0, (spell, fatigue)
    c.fatigue = 500
    assert magic.mend_preview(c, GD, "consecration") == 0, "聖化領域也是狀態法術,但不是回復"
    assert f"受擊當場癒合至多 {magic.mend_preview(c, GD, 'renewal')}" in main._regen_mend_suffix(c, GD, "renewal")
    assert main._regen_mend_suffix(c, GD, "heal") == "" and main._regen_mend_suffix(_char(), GD, "renewal") == ""
    out = io.StringIO()
    old, ui.console = ui.console, Console(file=out, width=100)
    try:
        ev = {"attacker": "盜匪", "defender": "你", "hit": True, "damage": 20, "blocked": False, "skill_events": [], "mended": 8}
        ui.combat_event(ev, GD)
        ui.combat_event({**ev, "mended": 0}, GD)
    finally:
        ui.console = old
    assert out.getvalue().count("傷口當場癒合") == 1 and "回復了 8 點生命" in out.getvalue()


# ── 共通 ─────────────────────────────────────────────────────
def test_old_saves_choose_again():
    """舊兩側的代號都不在了 → 讀檔清掉、變成待選;新選項照存照讀;其他節點不受影響。"""
    node = next(n for n in GD.mastery if n["id"] == "restoration_100")
    assert {o["opt_id"] for o in node["options"]} == {"rally_heal", "wound_mend"}
    for old in ("divine_grace", "everflow"):
        c = _char()
        c.mastery_choices.update(restoration_100=old, restoration_50="holy_zeal")
        c2 = Character.from_dict(c.to_dict())
        progression.ensure_mastery_choices(c2, GD)
        assert "restoration_100" not in c2.mastery_choices and c2.mastery_choices["restoration_50"] == "holy_zeal"
        assert any(n["id"] == "restoration_100" for n in mastery.pending_choices(c2, GD))
        assert mastery.heal_rally(c2, GD) == 0 and mastery.regen_mend(c2, GD) == 0
        assert mastery.choose(c2, GD, "restoration_100", "rally_heal") and mastery.heal_rally(c2, GD) == 0.25
    c = _char("wound_mend")
    progression.ensure_mastery_choices(c, GD)
    assert c.mastery_choices["restoration_100"] == "wound_mend"


def test_repeat_remembers_it_was_a_smite():
    """真實主迴圈:用治療術灼燒不死後,↻ 再施要繼續灼燒同一隻,不是變成補自己(原本主迴圈沒把目標記進「上次動作」)。"""
    c = _char("rally_heal")
    skel = _foe("skeleton")
    mems = []

    def smite(enemies, allies):
        return _cast("close_wounds", skel)

    old = main._choose_combat_action
    st = GameState(player=c, rng=RNG(5), time=GameTime())
    todo = [smite]

    def choose(state, gamedata, enemies, allies, *a, mem=None, **k):
        mems.append(mem)
        return todo.pop(0)(enemies, allies) if todo else {"type": "flee"}

    flee = combat.try_flee
    main._choose_combat_action, combat.try_flee = choose, lambda *a, **k: True
    try:
        main.run_battle(st, GD, [skel], companions=[])
    finally:
        main._choose_combat_action, combat.try_flee = old, flee
    assert mems[-1]["last"] == {"type": "cast", "spell_id": "close_wounds", "target": skel}
    c.health = 20
    label = main._repeat_option(c, GD, [skel], [], mems[-1])
    assert label == f"↻ 再施:癒合創傷→{skel.name}（灼燒不死)", "上次是灼燒 → 低血時要一眼看出這次不是補自己"
    menu, ui.menu = ui.menu, lambda title, opts, **k: "repeat"
    try:
        act = main._choose_combat_action(st, GD, [skel], [], mem=mems[-1])
    finally:
        ui.menu = menu
    assert act == _cast("close_wounds", skel)


def test_repeat_heal_label_matches_what_pressing_it_does():
    """治療術的 ↻:每一種場面都把標籤和真正按下去的結果對一次(打誰 / 補自己 / 要重選),有沒有選振作都一樣。
    修前標籤一律是裸的「↻ 再施:癒合創傷」—— 低血時按下去以為補血,其實是去灼燒敵人;目標死光時又反過來。"""
    dead, s1, s2, man = _foe("skeleton"), _foe("skeleton", 2), _foe("skeleton", 3), _foe("bandit")
    dead.health = 0
    s2.name = "另一具骷髏"
    name = GD.spells["close_wounds"]["name"]
    old = ui.menu
    for option in (None, "rally_heal"):
        c = _char(option)
        c.health = 20
        rally = f"補 {magic.heal_preview(c, GD, 'close_wounds', c)} 血·會反擊" if option else ""

        note = f"（{rally})" if rally else ""
        for last, foes, want, target in (
                (s1, [s1, man], f"→{s1.name}（灼燒不死)", s1),          # 原目標還在
                (s1, [s2, s1], f"→{s1.name}（灼燒不死)", s1),           # 還在,旁邊多一隻不死 → 仍是原目標,不必重選
                (dead, [dead, s2, man], f"→{s2.name}（灼燒不死)", s2),   # 倒了,只剩一隻不死 → 直接換牠
                (dead, [dead, s1, s2], "→不死（重選目標)", s2),          # 倒了,還有好幾隻 → 重選(只列不死)
                (dead, [dead, man], "→自己" + note, None),              # 沒有不死可灼 → 這次是補自己
                (None, [s1, man], "→自己" + note, None),                # 上次補自己、場上有不死 → 明說是補自己
                (None, [man], note, None)):                            # 沒有歧義 → 沒選節點時標籤和以前一樣
            mem = {"last": {"type": "cast", "spell_id": "close_wounds", "target": last}, "ally": None, "target": last}
            label = main._repeat_option(c, GD, foes, [], mem)
            assert label == f"↻ 再施:{name}{want}", (option, want, label)
            assert ("→" in main._split_combat_label(label)[0]) == ("→" in want), "打誰 / 補誰要露在按鈕上,不能收進提示"
            menus = []

            def menu(title, opts, **k):
                menus.append((title, opts))
                return "repeat" if len(menus) == 1 else opts[-1][0]

            ui.menu = menu
            try:
                act = main._choose_combat_action(GameState(player=c, rng=RNG(1), time=GameTime()), GD, foes, [], mem=mem)
            finally:
                ui.menu = old
            assert act == _cast("close_wounds", target), (want, act)
            assert len(menus) == (2 if "重選目標" in want else 1), "只有標「重選目標」時才會再開選單"
            if "重選目標" in want:
                assert len(menus[1][1]) == 2, "只列不死"
    c.active_effects.clear()
    mem = {"last": {"type": "cast", "spell_id": "renewal", "target": None}, "ally": None, "target": None}
    assert "→" not in main._repeat_option(c, GD, [s1], [], mem), "不能灼燒不死的法術沒有歧義 → 不寫對象"


def test_spell_list_shows_the_rally_when_only_one_ally_stands():
    """只有一名同伴時,選了援護術就直接施放(不開選同伴的選單)→ 法術清單上就要標;好幾名 → 留給下一層選單標。"""
    c = _char("rally_heal")
    a, b, fallen = (combat.spawn_companion(GD, i, RNG(1)) for i in ("farkas", "shieldmaiden", "farkas"))
    a.health, fallen.health = 1, 0
    old = ui.menu, main._grouped_combat_menu

    def spell_list(allies):
        rows = {}

        def menu(title, opts, **k):
            if "施放哪道" in title:
                rows.update(opts)
                return "heal_other"
            return opts[0][0]

        ui.menu, main._grouped_combat_menu = menu, lambda opts: "cast"
        try:
            act = main._choose_combat_action(GameState(player=c, rng=RNG(1), time=GameTime()), GD, [_foe()], allies, mem={"last": None})
        finally:
            ui.menu, main._grouped_combat_menu = old
        return rows["heal_other"], act["target"]

    for allies in ([a], [fallen, a]):
        text, target = spell_list(allies)
        assert target is a and text.endswith(f" · 補 {magic.heal_preview(c, GD, 'heal_other', a)} 血·會反擊"), text
    b.health = b.max_health - 5
    text, target = spell_list([b])
    assert target is b and "·不會反擊(需補" in text, text
    text, _ = spell_list([a, b])
    assert "反擊" not in text, "還要再選一次同伴 → 由那一層標"
    c.mastery_choices.pop("restoration_100")
    assert "反擊" not in spell_list([a])[0]


def test_sim_guard_flags_a_softer_final_boss_and_a_dead_side():
    """`sim_resto.judge`:全部照接受值 → 無警示;終王勝率超過接受值一截、或某一側失去主場 → 點名是哪一格。"""
    import sim_resto as sim
    ok = {(b, "終王", v, w): (float(limit), 0.0, 40.0) for (v, w), row in sim.ACCEPTED.items() for b, limit in row.items()}
    rally, mend = (("paladin", "好手", v, "融合法王") for v in ("rally", "mend"))
    ok.update({rally: (100.0, 90.0, 8.0), mend: (100.0, 88.0, 13.0),
               ("mage_fire", "手滑", "rally", "融合法王"): (34.0, 0.0, 9.0), ("mage_fire", "手滑", "mend", "融合法王"): (90.0, 0.0, 9.0)})
    assert sim.judge(ok) == []
    limit = sim.ACCEPTED[("rally", "真身")]["war2h"]
    edge = dict(ok)
    edge[("war2h", "終王", "rally", "真身")] = (limit + sim.WALL_SLACK, 0.0, 40.0)
    assert sim.judge(edge) == [], "剛好在誤差內不吵"
    edge[("war2h", "終王", "rally", "真身")] = (limit + sim.WALL_SLACK + 1, 0.0, 40.0)
    assert len(sim.judge(edge)) == 1 and "war2h rally@真身" in sim.judge(edge)[0]
    near_full = [(b, v, w) for (v, w), row in sim.ACCEPTED.items() for b, x in row.items() if x + sim.WALL_SLACK > 100]
    assert near_full, "夾具:要有接近滿分的格子"
    for b, v, w in near_full:                                     # 加上誤差超過 100 → 夾住,變成場場贏照樣會亮
        assert len(sim.judge({**ok, (b, "終王", v, w): (100.0, 0.0, 40.0)})) == 1, (b, v, w)
    assert any(not cfg[0] for cfg in sim.MELEE["終王·雙手"]) and any(cfg[0] for cfg in sim.MELEE["終王·雙手"]), "雙手戰士:舉盾與不舉盾都要試"
    for broken in ({rally: (100.0, 90.0, 12.0)}, {rally: (100.0, 80.0, 8.0)}):       # 沒有比較快 / 快但剩血少太多
        got = sim.judge({**ok, **broken})
        assert len(got) == 1 and "振作失去" in got[0], broken
    got = sim.judge({**ok, ("mage_fire", "手滑", "mend", "融合法王"): (40.0, 0.0, 9.0)})
    assert len(got) == 1 and "生生不息只比振作多" in got[0]
    assert {o for o in sim.VARIANTS.values() if o} == {o["opt_id"] for n in GD.mastery if n["id"] == "restoration_100" for o in n["options"]}


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_restoration100_r249 OK")
