"""R245 鈍器 100 重設計:橫掃(blunt_100 sunder)/ 蓄力重擊(blunt_100 concussion)。

使用者 2026-12-24 拍板:兩側都不限次數,並知情接受達貢 / 真身比以前好打(數字由 sim_blunt.py 守)。
🔴 守什麼:永不吃偷襲倍率;未選 / 不是鈍器 → 不開放且零 rng;選單、「↻ 再次」與實際分派用同一個判定;
蓄力不帶出這場戰鬥;舊存檔的 opt_id 不變。
"""
from tesrpg import formulas, main
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import combat, encumbrance, inventory, mastery, stats
from tesrpg.ui import console as ui

gd = get_gamedata()
SWEEP, WINDUP = "sunder", "concussion"
OPT = {o["opt_id"]: o for n in gd.mastery if n["id"] == "blunt_100" for o in n["options"]}
HEAVY = OPT[WINDUP]["windup"]["factor"]      # 重擊當下的倍率;其餘化成震傷(R247,細節見 test_boss_burst_r247)


def _hero(opt=None, weapon="steel_warhammer", blunt=100):
    c = build_character(gd, name="錘", sex="male", race="nord", birthsign="warrior", class_id="warrior")
    c.skills["blunt"] = blunt
    c.attributes.update(strength=100, endurance=100)
    inventory.add_item(c, weapon, 1)
    c.weapon = weapon
    if opt:
        assert mastery.choose(c, gd, "blunt_100", opt)
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.fatigue = c.max_fatigue
    return c


def _foe(hp=10 ** 6, name=None, tid="bandit"):
    f = combat.spawn_creature(gd, tid, RNG(1))
    f.max_health = max(hp, 1)
    f.health = hp
    f.name = name or f.name
    return f


class _Spy:
    """記下 resolve_attack 的呼叫參數(仍走真正的結算)。"""

    def __init__(self, on_call=None):
        self.calls, self.on_call = [], on_call

    def __enter__(self):
        self.real = combat.resolve_attack

        def spy(attacker, defender, *a, **k):
            call = {"by": attacker, "at": defender, "sneak": k.get("sneak_attack", False), "factor": k.get("damage_factor", 1.0)}
            self.calls.append(call)
            ev = call["event"] = self.real(attacker, defender, *a, **k)
            if self.on_call:
                self.on_call(len(self.calls), attacker)
            return ev
        combat.resolve_attack = spy
        return self

    def __exit__(self, *exc):
        combat.resolve_attack = self.real


class _NoRng:
    def __getattr__(self, name):
        raise AssertionError(f"不該擲骰:{name}")


# ── 資料與讀取 ────────────────────────────────────────────
def test_options_are_techniques_and_descriptions_state_the_real_numbers():
    sw, wu = OPT[SWEEP], OPT[WINDUP]
    assert set(sw) & {"pen", "on_hit_status"} == set() == set(wu) & {"pen", "on_hit_status"}, "舊的純數值效果應已移除"
    assert f"至多 {sw['sweep']['side']} 名" in sw["desc"] and f"{round(sw['sweep']['factor'] * 100)}%" in sw["desc"]
    assert f"{round(wu['windup']['factor'] * 100)}%" in wu["desc"] and f"{wu['windup']['fatigue']} 體力" in wu["desc"]
    assert f"{round(wu['windup']['trauma'] * 100)}% 化成震傷" in wu["desc"] and wu["windup"]["trauma_turns"] == 2 and "兩回合" in wu["desc"]
    for o in (sw, wu):
        assert "不限次數" in o["desc"] and "不吃偷襲" in o["desc"], o["name"]


def test_specs_need_the_choice_and_a_blunt_weapon_in_hand():
    for opt, spec in ((SWEEP, combat.sweep_spec), (WINDUP, combat.windup_spec)):
        assert spec(_hero(opt), gd), opt
        assert spec(_hero(opt, weapon="steel_mace"), gd), "單手鈍器也適用"
        assert spec(_hero(), gd) == {}, "未選"
        assert spec(_hero(opt, weapon="steel_sword"), gd) == {}, "手上不是鈍器"
        beast = _hero(opt)
        beast.beast_form = True
        assert spec(beast, gd) == {}, "獸形用爪子"
        assert spec(_foe(), gd) == {}, "怪物沒有里程碑"
    assert combat.windup_spec(_hero(SWEEP), gd) == {} == combat.sweep_spec(_hero(WINDUP), gd), "兩側互斥"


def test_unchosen_paths_are_free_of_side_effects_and_rng():
    c, foes = _hero(), [_foe(), _foe()]
    before = (c.fatigue, list(c.active_effects))
    assert not combat.sweep_ready(c, foes, gd) and not combat.windup_ready(c, gd) and not combat.is_winding(c, gd)
    assert list(combat.sweep_strike(c, foes[0], foes, gd, _NoRng())) == []
    assert combat.windup_raise(c, gd) is False and combat.windup_strike(c, foes[0], gd, _NoRng()) is None
    assert (c.fatigue, list(c.active_effects)) == before


def test_old_saves_keep_their_choice_and_get_the_new_technique():
    for opt, spec in ((SWEEP, combat.sweep_spec), (WINDUP, combat.windup_spec)):
        c = type(_hero(opt)).from_dict(_hero(opt).to_dict())
        mastery.ensure_mastery_choices(c, gd) if hasattr(mastery, "ensure_mastery_choices") else None
        assert c.mastery_choices["blunt_100"] == opt and spec(c, gd)


# ── 橫掃 ─────────────────────────────────────────────────
def test_sweep_picks_the_two_weakest_living_bystanders():
    c = _hero(SWEEP)
    a, b, d, e, dead = _foe(500), _foe(300), _foe(100), _foe(300), _foe(0)
    foes = [a, b, dead, d, e]
    assert [id(x) for x in combat.sweep_sides(c, a, foes, gd)] == [id(d), id(b)], "生命最低者優先,同血量依列序"
    assert [id(x) for x in combat.sweep_sides(c, d, foes, gd)] == [id(b), id(e)], "不會波及主目標自己"
    assert combat.sweep_ready(c, foes, gd) and not combat.sweep_ready(c, [a, dead], gd), "至少兩名存活敵人"


def test_sweep_hits_main_target_fully_and_bystanders_at_half_for_one_swing_of_fatigue():
    c = _hero(SWEEP)
    foes = [_foe(name=n) for n in "甲乙丙丁"]
    cost, start = combat.attack_fatigue_cost(c, gd), c.fatigue
    with _Spy() as spy:
        events = list(combat.sweep_strike(c, foes[1], foes, gd, RNG(3)))
    assert len(events) == 3 and [k["at"].name for k in spy.calls] == ["乙", "甲", "丙"]
    assert [k["factor"] for k in spy.calls] == [1.0, 0.5, 0.5]
    assert not any(k["sneak"] for k in spy.calls), "🔴 永不吃偷襲倍率"
    assert abs((start - c.fatigue) - cost) < 1e-9, "整個動作只耗一次揮擊的體力"


def test_sweep_stops_if_the_player_dies_midway():
    c, foes = _hero(SWEEP), [_foe(), _foe(), _foe()]
    with _Spy(on_call=lambda n, who: setattr(who, "health", 0) if n == 2 else None) as spy:   # 例:敵方反傷
        list(combat.sweep_strike(c, foes[0], foes, gd, RNG(3)))
    assert len(spy.calls) == 2


def test_sweep_stance_tax_applies_to_every_hit_and_is_read_after_paying():
    c, foes = _hero(SWEEP), [_foe(), _foe()]
    start, seen = c.fatigue, []
    with _Spy() as spy:
        list(combat.sweep_strike(c, foes[0], foes, gd, RNG(3), damage_mult=lambda: seen.append(c.fatigue) or 0.8))
    assert [round(k["factor"], 6) for k in spy.calls] == [0.8, 0.4] and seen and seen[0] < start


# ── 蓄力重擊 ──────────────────────────────────────────────
def test_windup_raise_then_strike_multiplies_once_and_is_spent():
    c, foe = _hero(WINDUP), _foe()
    spec, swing, start = combat.windup_spec(c, gd), combat.attack_fatigue_cost(c, gd), c.fatigue
    assert combat.windup_raise(c, gd) and combat.is_winding(c, gd)
    assert abs((start - c.fatigue) - spec["fatigue"]) < 1e-9
    assert not combat.windup_ready(c, gd) and not combat.windup_raise(c, gd), "舉起之後不能再疊"
    with _Spy() as spy:
        assert combat.windup_strike(c, foe, gd, RNG(3)) is not None
    assert [(k["factor"], k["sneak"]) for k in spy.calls] == [(OPT[WINDUP]["windup"]["factor"], False)]
    assert not combat.is_winding(c, gd) and abs((start - c.fatigue) - spec["fatigue"] - swing) < 1e-9
    assert combat.windup_strike(c, foe, gd, _NoRng()) is None, "沒舉起就沒有重擊"


def test_windup_is_spent_even_when_the_strike_misses():
    c = _hero(WINDUP)
    for seed in range(400):
        combat.windup_raise(c, gd)
        c.fatigue = c.max_fatigue
        if not combat.windup_strike(c, _foe(), gd, RNG(seed))["hit"]:
            assert not combat.is_winding(c, gd)
            return
    raise AssertionError("空測:400 次都沒有落空")


def test_windup_gate_needs_the_raise_cost_plus_one_swing_and_overload_raises_it():
    c = _hero(WINDUP)
    need = combat.windup_spec(c, gd)["fatigue"] + combat.attack_fatigue_cost(c, gd)
    c.fatigue = need
    assert combat.windup_ready(c, gd)
    c.fatigue = need - 0.5
    assert not combat.windup_ready(c, gd) and combat.windup_raise(c, gd) is False and c.fatigue == need - 0.5
    original = encumbrance.scaled_fatigue
    encumbrance.scaled_fatigue = lambda char, gamedata, cost: cost * 3
    try:
        assert combat.windup_spec(c, gd)["fatigue"] == OPT[WINDUP]["windup"]["fatigue"] * 3, "R233:固定耗體乘超重"
    finally:
        encumbrance.scaled_fatigue = original


def test_windup_waits_if_the_weapon_changes_and_never_leaves_the_battle():
    c = _hero(WINDUP)
    combat.windup_raise(c, gd)
    c.weapon = "steel_sword"
    assert not combat.is_winding(c, gd), "手上不是鈍器 → 這一擊不是重擊"
    c.weapon = "steel_warhammer"
    assert combat.is_winding(c, gd)
    assert combat.WINDUP_KIND in combat.BATTLE_LOCAL_KINDS, "地城連戰不能帶著蓄力走到下一場"


# ── 選單、↻ 再次、結算 ─────────────────────────────────────
def _menu(c, foes, mem=None):
    cap, original = {}, ui.menu
    ui.menu = lambda title, options, *a, **k: cap.setdefault("opts", list(options)) and "flee"
    try:
        main._choose_combat_action(GameState(player=c, rng=RNG(1), time=GameTime()), gd, foes, [], mem=mem)
    finally:
        ui.menu = original
    return dict(cap["opts"])


def _red_chips(c, foes, mem):
    """網頁版置頂那一項(「↻ 再次」)帶的紅色警示。"""
    seen, original = [], main._grouped_combat_menu
    main._grouped_combat_menu = lambda opts: seen.append(opts) or "flee"
    try:
        main._choose_combat_action(GameState(player=c, rng=RNG(1), time=GameTime()), gd, foes, [], mem=mem)
    finally:
        main._grouped_combat_menu = original
    key, _label, *meta = seen[0][0]
    assert key == "repeat", "「↻ 再次」必須置頂"
    return [chip["text"] for chip in (meta[0].get("chips", []) if meta else []) if chip.get("tone") == "red"]


def _pick(c, foes, choice, mem=None):
    original, target = ui.menu, main._choose_enemy_target
    ui.menu = lambda *a, **k: choice
    main._choose_enemy_target = lambda state, gamedata, enemies, allies, last=None: enemies[0]
    try:
        return main._choose_combat_action(GameState(player=c, rng=RNG(1), time=GameTime()), gd, foes, [], mem=mem)
    finally:
        ui.menu, main._choose_enemy_target = original, target


def test_menu_shows_each_technique_only_when_usable_with_true_numbers():
    foes = [_foe(), _foe()]
    c = _hero(SWEEP)
    label = _menu(c, foes)["sweep"]
    assert "50%" in label and "1 名" in label and "不吃偷襲" in label, label
    assert "2 名" in _menu(c, foes + [_foe(), _foe()])["sweep"], "波及人數以場上實際敵人數為準"
    assert "sweep" not in _menu(c, foes[:1])
    c = _hero(WINDUP)
    label = _menu(c, foes)["windup"]
    assert "150%" in label and "100% 化成震傷" in label and "10 體力" in label and "照樣挨打" in label, label
    c.fatigue = 1
    assert "windup" not in _menu(c, foes), "體力不夠就不出現"
    assert not {"sweep", "windup"} & set(_menu(_hero(), foes)), "未選 → 選單不變"


def test_attack_is_renamed_while_winding_and_the_raise_option_disappears():
    c, foe = _hero(WINDUP), _foe(name="山賊")
    mem = {"last": {"type": "attack"}, "target": foe}
    assert _menu(c, [foe], mem)["attack"].startswith("攻擊") and "再攻" in _menu(c, [foe], mem)["repeat"]
    combat.windup_raise(c, gd)
    opts = _menu(c, [foe], mem)
    assert opts["attack"].startswith("揮下重擊") and "150%" in opts["attack"] and "震傷" in opts["attack"] and "windup" not in opts
    assert "揮下重擊" in opts["repeat"] and "山賊" in opts["repeat"]


def test_repeat_sweeps_again_but_falls_back_to_attack_when_one_enemy_is_left():
    c, foes = _hero(SWEEP), [_foe(name="甲"), _foe(name="乙")]
    mem = {"last": {"type": "sweep"}, "target": foes[1]}
    assert "再掃" in _menu(c, foes, mem)["repeat"]
    assert _pick(c, foes, "repeat", mem) == {"type": "sweep", "target": foes[1]}
    swung = {**mem, "last": {"type": "attack"}}           # 上回合是普攻 → 重複普攻,不擅自改成橫掃
    assert "再攻" in _menu(c, foes, swung)["repeat"]
    assert _pick(c, foes, "repeat", swung) == {"type": "attack", "target": foes[1]}
    foes[0].health = 0
    assert "再攻" in _menu(c, foes, mem)["repeat"]
    assert _pick(c, foes, "repeat", mem) == {"type": "attack", "target": foes[1]}


def test_choosing_from_the_menu_returns_the_right_action():
    foes = [_foe(), _foe()]
    assert _pick(_hero(SWEEP), foes, "sweep") == {"type": "sweep", "target": foes[0]}
    assert _pick(_hero(WINDUP), foes, "windup") == {"type": "windup"}


def test_losing_the_sneak_opening_is_flagged_only_when_there_is_one():
    for opt, key in ((SWEEP, "sweep"), (WINDUP, "windup")):
        c, foes = _hero(opt), [_foe(), _foe()]
        assert "放掉" in _menu(c, foes, {"last": None, "opening": True})[key]
        assert "放掉" not in _menu(c, foes, {"last": None, "opening": False})[key]
    c, foes = _hero(WINDUP), [_foe()]                     # 蓄力後隱遁成功:手上同時有重擊和偷襲先機
    combat.windup_raise(c, gd)
    assert "放掉" in _menu(c, foes, {"last": None, "opening": True})["attack"]
    assert "放掉" not in _menu(c, foes, {"last": None, "opening": False})["attack"]
    option = main._combat_option("sweep", "橫掃（測試)", "測試")
    assert main._flag_lost_opening(option, True)[2]["chips"][-1]["tone"] == "red"


def test_repeat_warns_about_the_opening_exactly_when_it_would_waste_it():
    """審查抓到:「橫掃」有警示,置頂的「↻ 再掃」卻沒有;「↻ 揮下重擊」同樣漏了。「↻ 再攻」吃得到先機,不該警示。"""
    foes = [_foe(name="甲"), _foe(name="乙")]
    raised = _hero(WINDUP)
    combat.windup_raise(raised, gd)
    for c, last, verb, wastes in ((_hero(SWEEP), "sweep", "再掃", True), (raised, "attack", "揮下重擊", True),
                                  (_hero(SWEEP), "attack", "再攻", False), (_hero(WINDUP), "attack", "再攻", False)):
        for opening in (True, False):
            mem = {"last": {"type": last}, "target": foes[0], "opening": opening}
            label = _menu(c, foes, mem)["repeat"]
            assert verb in label and "甲" in label and ("放掉" in label) == (wastes and opening), (label, opening)
            assert _red_chips(c, foes, mem) == (["⚠放掉偷襲先機"] if wastes and opening else []), (label, opening)
    raised.spells, raised.magicka = [*raised.spells, "bound_axe"], 500
    mem = {"last": {"type": "cast", "spell_id": "bound_axe"}, "target": foes[0], "opening": True}
    assert "再施" in _menu(raised, foes, mem)["repeat"] and _red_chips(raised, foes, mem) == [], "重複施法不是重擊"


def _battle(c, foes, script):
    """用腳本驅動真正的 run_battle;腳本用完就逃跑(必成功)。順帶確認玩家的每一擊都印進戰報。"""
    st, step = GameState(player=c, rng=RNG(5), time=GameTime()), iter(script)
    original, flee, show = main._choose_combat_action, combat.try_flee, ui.combat_event
    log, shown = [], []

    def choose(*a, **k):
        log.append({"fatigue": c.fatigue, "winding": combat.is_winding(c, gd), "mem": dict(k["mem"])})
        c.health = c.max_health                       # 只驗玩家的行動,不讓他中途倒下
        return next(step, {"type": "flee"})
    main._choose_combat_action, combat.try_flee = choose, lambda *a, **k: True
    ui.combat_event = lambda ev, gamedata: shown.append(ev)
    try:
        with _Spy() as spy:
            main.run_battle(st, gd, foes, alerted=True)
    finally:
        main._choose_combat_action, combat.try_flee, ui.combat_event = original, flee, show
    mine = [k for k in spy.calls if k["by"] is c]
    assert all(any(ev is k["event"] for ev in shown) for k in mine), "玩家打了卻沒印戰報"
    return mine, log


def test_run_battle_sweeps_everyone_and_remembers_it_for_repeat():
    c, foes = _hero(SWEEP), [_foe(name=n) for n in "甲乙丙"]
    mine, log = _battle(c, foes, [{"type": "sweep", "target": foes[2]}])
    assert [(k["at"].name, k["factor"]) for k in mine] == [("丙", 1.0), ("甲", 0.5), ("乙", 0.5)]
    assert log[1]["mem"]["last"] == {"type": "sweep"}


def test_run_battle_windup_costs_a_turn_then_the_next_attack_is_the_heavy_one():
    c, foe = _hero(WINDUP), _foe()
    hit = {"type": "attack", "target": foe}
    mine, log = _battle(c, [foe], [{"type": "windup"}, hit, hit])
    assert [k["winding"] for k in log] == [False, True, False, False]
    assert [k["factor"] for k in mine[:1]] == [HEAVY] and all(k["factor"] == 1.0 for k in mine[1:]) and len(mine) >= 2
    assert not any(e["kind"] == combat.WINDUP_KIND for e in c.active_effects), "離戰後不殘留"


def test_run_battle_charges_the_guard_stance_tax_on_both_techniques():
    tax = formulas.GUARD_STANCE_DAMAGE_TAX
    for opt, moves, want in ((SWEEP, ["sweep"], [1.0, 0.5]), (WINDUP, ["windup", "attack"], [HEAVY])):
        c, foes = _hero(opt), [_foe(), _foe()]
        mine, _ = _battle(c, foes, [{"type": t, "target": foes[0]} for t in ("guard", *moves)])
        assert [round(k["factor"], 6) for k in mine[:len(want)]] == [round(f * tax, 6) for f in want], opt


def test_resting_lowers_the_raised_weapon():
    c = _hero(WINDUP)
    _, log = _battle(c, [_foe()], [{"type": "windup"}, {"type": "rest"}])
    assert [k["winding"] for k in log] == [False, True, False]


def test_losing_the_blunt_weapon_drops_the_raised_one():
    """審查抓到:舉著時凝出束縛兵刃,「蓄力」標籤還在,攻擊卻不是重擊,而且束縛到期後又自己變回重擊。"""
    c = _hero(WINDUP)
    c.skills["conjuration"], c.max_magicka, c.magicka = 100, 500, 500
    c.spells = [*c.spells, "bound_axe"]
    foe = _foe()
    mine, log = _battle(c, [foe], [{"type": "windup"}, {"type": "cast", "spell_id": "bound_axe", "target": c},
                                   {"type": "attack", "target": foe}])
    assert c.magicka < 500, "空測:束縛兵刃沒有施放成功"
    assert [k["winding"] for k in log[:3]] == [False, True, False] and [k["factor"] for k in mine] == [1.0]
    for lose in (lambda h: h.active_effects.append({"kind": "bound_weapon", "turns": 2, "magnitude": 20}),
                 lambda h: setattr(h, "beast_form", True), lambda h: setattr(h, "weapon", "steel_sword")):
        h = _hero(WINDUP)
        combat.windup_raise(h, gd)
        assert not combat.windup_lapse(h, gd) and combat.is_winding(h, gd), "還握著鈍器 → 不散"
        lose(h)
        assert combat.windup_lapse(h, gd) and not combat.windup_lapse(h, gd), "散一次就好,不重複報"
        assert not any(e["kind"] == combat.WINDUP_KIND for e in h.active_effects)


def test_status_card_names_the_raised_weapon_without_a_countdown():
    c = _hero(WINDUP)
    combat.windup_raise(c, gd)
    assert ui._status_tags(c) == "蓄力"


# ── 模擬政策與守衛 ─────────────────────────────────────────
def test_sim_policy_uses_both_techniques_and_leaves_other_builds_alone():
    import sim_builds as SB
    c, foes = _hero(SWEEP), [_foe(), _foe()]
    with _Spy() as spy:
        assert SB._blunt100_swing(c, foes[0], RNG(1), {"enemies": foes}) and len(spy.calls) == 2
    c, foe = _hero(WINDUP), _foe()
    with _Spy() as spy:
        assert SB._blunt100_swing(c, foe, RNG(1), {"enemies": [foe]}) and not spy.calls and combat.is_winding(c, gd)
        assert SB._blunt100_swing(c, foe, RNG(1), {"enemies": [foe]}) and spy.calls[0]["factor"] == HEAVY
    assert SB._blunt100_swing(_hero(), foe, _NoRng(), {"enemies": [foe]}) is False


def test_guard_flags_a_looser_wall_and_a_side_that_lost_its_home():
    import sim_blunt as B
    base = {}
    for b in B.BUILDS:
        for (v, wall), accepted in B.ACCEPTED.items():
            base[(b, v, wall)] = (accepted[b], 5.0)
        base[(b, "sweep", "魔人×4")], base[(b, "windup", "魔人×4")] = (100, 76.0), (100, 66.0)
    assert B.judge(base) == []
    looser = {**base, ("戰斧", "windup", "真身"): (B.ACCEPTED[("windup", "真身")]["戰斧"] + B.WALL_SLACK + 1, 5.0)}
    assert len(B.judge(looser)) == 1 and "破牆線 戰斧" in B.judge(looser)[0]
    no_home = {**base, ("戰錘", "sweep", "魔人×4"): (100, 67.0)}
    assert len(B.judge(no_home)) == 1 and "節點失衡 戰錘" in B.judge(no_home)[0]
    weak = {**base, ("釘錘盾", "windup", "真身"): (B.ACCEPTED[("sweep", "真身")]["釘錘盾"], 5.0)}
    assert len(B.judge(weak)) == 1 and "蓄力對真身" in B.judge(weak)[0]


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_blunt100_r245 OK")
