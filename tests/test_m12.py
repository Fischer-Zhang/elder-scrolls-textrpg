"""M12:多敵戰鬥 + 團隊戰鬥(傭兵同伴 / 召喚物)。

run_battle 是互動式的,故此處先把 UI 換成無輸出 + 自動選「攻擊最前目標」。
"""

import io

from rich.console import Console

import tesrpg.ui.console as ui

ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)


def _auto_menu(title, options, allow_back=False):
    if "你的回合" in title:
        return "attack"
    return options[0][0]      # 目標/法術等一律選第一個


ui.menu = _auto_menu

import tesrpg.main as main          # noqa: E402  (UI 須先 patch)
from tesrpg.creation import build_character   # noqa: E402
from tesrpg.gamedata import get_gamedata      # noqa: E402
from tesrpg.rng import RNG                     # noqa: E402
from tesrpg.state import GameState, GameTime   # noqa: E402
from tesrpg.systems import combat              # noqa: E402


def _strong(party=None):
    gd = get_gamedata()
    c = build_character(gd, name="H", sex="m", race="redguard", birthsign="warrior", class_id="warrior")
    c.skills["blade"] = 90
    c.attributes["strength"] = 95
    c.max_health = 400
    c.health = 400
    c.max_fatigue = 500
    c.fatigue = 500
    c.weapon = "steel_sword"
    if party:
        c.companions = party
    return gd, c


def _state(c, seed=1):
    return GameState(player=c, rng=RNG(seed), time=GameTime())


# --- 群體生成 -----------------------------------------------------------
def test_spawn_companion_is_creature_ally():
    gd = get_gamedata()
    a = combat.spawn_companion(gd, "sellsword", RNG(0))
    assert a.health == a.max_health > 0 and a.summon_turns is None
    assert a.attack["damage"] > 0


def test_pick_player_side_target():
    gd, c = _strong()
    ally = combat.spawn_companion(gd, "shieldmaiden", RNG(0))
    seen = set()
    for i in range(50):
        seen.add(combat.pick_player_side_target(c, [ally], RNG(i)) is c)
    assert seen == {True, False}            # 有時打玩家、有時打同伴
    # 無存活同伴 → 一定打玩家
    ally.health = 0
    assert combat.pick_player_side_target(c, [ally], RNG(0)) is c


# --- 多敵戰鬥 -----------------------------------------------------------
def test_group_victory_loots_and_records_all():
    gd, c = _strong()
    st = _state(c, 2)
    enemies = [combat.spawn_creature(gd, "bandit", RNG(1)),
               combat.spawn_creature(gd, "wolf", RNG(2)),
               combat.spawn_creature(gd, "giant_rat", RNG(3))]
    assert main.run_battle(st, gd, enemies) == "victory"
    assert all(not combat.is_alive(e) for e in enemies)
    assert c.kill_counts.get("bandit") == 1 and c.kill_counts.get("wolf") == 1
    assert c.kill_counts.get("giant_rat") == 1


def test_single_enemy_still_works():
    gd, c = _strong()
    st = _state(c, 1)
    assert main.run_battle(st, gd, combat.spawn_creature(gd, "giant_rat", RNG(1))) == "victory"


def test_player_dies_to_overwhelming_group():
    gd = get_gamedata()
    c = build_character(gd, name="W", sex="m", race="breton", birthsign="mage", class_id="mage")
    c.max_health = 10
    c.health = 10
    c.weapon = "iron_dagger"
    st = _state(c, 7)
    enemies = [combat.spawn_creature(gd, "bandit", RNG(i)) for i in range(3)]
    assert main.run_battle(st, gd, enemies) == "dead"


def test_combat_regen_does_not_revive_dead_player():
    """回歸(對抗審查):生生不息(restoration_100 everflow)不得回血復活本回合被擊殺的玩家
    (run_battle 回合末自癒須 is_alive 守,對齊 auto_resolve;否則每回合 0→8 復活 = 無限不死)。"""
    from tesrpg.systems import mastery
    gd = get_gamedata()
    c = build_character(gd, name="V", sex="m", race="breton", birthsign="mage", class_id="mage")
    c.skills["restoration"] = 100
    mastery.choose(c, gd, "restoration_100", "everflow")
    c.max_health = 10; c.health = 10
    c.weapon = "iron_dagger"
    st = _state(c, 7)
    enemies = [combat.spawn_creature(gd, "bandit", RNG(i)) for i in range(3)]
    assert main.run_battle(st, gd, enemies) == "dead"


def test_regen_does_not_revive_dead_player():
    """同型漏洞的另一半(恢復 100 設計時實測發現):上面那條只補了里程碑的自癒,`magic.tick_effects` 的「再生」照樣把死人補活 ——
    玩家在敵人階段被打死,回合末再生 0 → N,戰鬥繼續。法師只要不讓「生機」斷掉就打不死(修前雷法師打達貢 85%、一場補活兩百多次)。
    真實 run_battle:每回合掛著法術再生,被打死的那一回合就要結束。"""
    from tesrpg.systems import magic
    gd = get_gamedata()
    c = build_character(gd, name="V", sex="m", race="breton", birthsign="mage", class_id="mage")
    c.spells = ["renewal"]
    c.max_health = c.health = 10
    c.max_magicka = c.magicka = 9999
    calls = []
    old_choose = main._choose_combat_action

    def keep_renewal(state, gamedata, enemies, allies, *a, **k):
        calls.append(state.player.health)
        return {"type": "cast", "spell_id": "renewal", "target": None}

    main._choose_combat_action = keep_renewal
    try:
        foes = [combat.spawn_creature(gd, "dremora", RNG(i)) for i in range(4)]
        assert main.run_battle(_state(c, 7), gd, foes) == "dead"
    finally:
        main._choose_combat_action = old_choose
    assert len(calls) <= 3, f"十點血挨四隻魔人卻行動了 {len(calls)} 次 —— 又被再生補活了"
    # 單一出處的語意:死者(玩家 / 同伴 / 怪都一樣)不吃再生,來源不拘;活著照常回
    for src in (magic.SPELL_REGEN_SOURCE, "ench_regen", "steadfast", None):
        for hp, want in ((0, 0), (3, 8)):
            c.health = hp
            c.active_effects[:] = [{"kind": "regen", "magnitude": 5, "turns": 3, "source": src}]
            magic.tick_effects(c, gd)
            assert c.health == want, (src, hp, c.health)
    foe = combat.spawn_creature(gd, "bandit", RNG(1))
    foe.health = 0
    foe.active_effects.append({"kind": "regen", "magnitude": 5, "turns": 3})
    magic.tick_effects(foe, gd)
    assert foe.health == 0


def test_dot_kill_then_regen_same_tick_stays_dead():
    """同一個回合末:持續傷害先把人毒死,排在後面的再生不得把他補回來;反過來(先回血再受傷)撐得住就活著。"""
    from tesrpg.systems import magic
    gd, c = _strong()
    dot = {"kind": "dot", "element": "bleed", "magnitude": 6, "turns": 3}
    regen = {"kind": "regen", "magnitude": 9, "turns": 3}
    c.health = 5
    c.active_effects[:] = [dict(dot), dict(regen)]
    magic.tick_effects(c, gd)
    assert c.health == 0
    c.health = 5
    c.active_effects[:] = [dict(regen), dict(dot)]
    magic.tick_effects(c, gd)
    assert c.health == 8


# --- 團隊 ---------------------------------------------------------------
def test_companion_party_survives_and_persists():
    gd, c = _strong(["sellsword", "shieldmaiden"])
    st = _state(c, 3)
    enemies = [combat.spawn_creature(gd, "bandit", RNG(i)) for i in range(3)]
    assert main.run_battle(st, gd, enemies) == "victory"
    assert c.companions == ["sellsword", "shieldmaiden"]      # 同伴留在隊伍


def test_unknown_companion_id_skipped_not_crash():
    """回歸審查 [2]:存檔殘留的、已不存在的同伴 id 不該讓戰鬥崩潰。"""
    gd, c = _strong(["sellsword", "ghost_that_was_removed"])
    st = _state(c, 1)
    assert main.run_battle(st, gd, combat.spawn_creature(gd, "giant_rat", RNG(1))) == "victory"


def test_hire_dismiss():
    gd, c = _strong()
    c.gold = 1000
    q = ["hire", "sellsword", "hire", "shieldmaiden", None]
    ui.menu = lambda title, options, allow_back=False: q.pop(0)
    try:
        main.action_inn(_state(c), gd)
        assert c.companions == ["sellsword", "shieldmaiden"] and c.gold == 1000 - 200 - 240
        q2 = ["dismiss", "sellsword", None]
        ui.menu = lambda title, options, allow_back=False: q2.pop(0)
        main.action_inn(_state(c), gd)
        assert c.companions == ["shieldmaiden"]
    finally:
        ui.menu = _auto_menu


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_m12 OK")
