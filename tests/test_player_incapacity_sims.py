"""玩家失能補檢查(使用者 2026-12-03 裁示「補檢查」;對 R181 回合照字面後續 ④ 的後續修正,不編 R 號)。

背景:`main.run_battle` 在玩家被恐懼 / 麻痺時整個回合跳過行動(`magic.is_incapacitated(player)` → action = incapacitated),敵方階段也跳過
失能的敵人。但 `combat.auto_resolve`(單元測試 / 平衡用的固定攻擊自動戰)兩邊都沒檢查、`sim_assassin._round` 沒檢查玩家
(sim_monk / sim_reckless / sim_conj / sim_duel / sim_builds 本來就有)→ sim_assassin 的 16 種怪有 4 種會施恐懼,那幾組勝率偏樂觀。

守衛:
  1. auto_resolve:玩家被恐懼 / 麻痺 → 該回合不出手(不耗體、不攻擊);敵人被恐懼 / 麻痺 / 安撫 → 不出手;失能 N 回合 = 少出手 N 次;
     沒有失能狀態時與凍結的舊版逐位元組同(結果 / 雙方血量 / rng 狀態)。
  2. sim_assassin._round:玩家失能 → 普攻 / 隱遁 / 殘影連襲都不做、敵人照常攻擊;沒失能 → 與凍結的舊 _round 逐位元組同
     (多個構築 × 多個不會施恐懼的敵群 × 多個種子,比 結果 / 玩家血量 / 敵人血量 / rng 狀態)。
  3. 空轉守衛:sim_assassin 裡真的有會施恐懼的怪(否則本修正對 sim 沒有任何效果)。
⚠ 凍結的舊版 `_round_old` / `_auto_resolve_old` 是「2026-12-03 之前」的行為對照;日後有意改 `_round` / `auto_resolve` 的非失能行為,請同步更新。
"""
import io

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

import sim_assassin as S
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, magic, stats

gd = get_gamedata()


def _hero():
    c = build_character(gd, name="戰", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    c.health = c.max_health = 10 ** 6                      # 不死(只驗誰出手,不測存活)
    return c


def _foe(cid="bandit", seed=1, hp=10 ** 6):
    f = combat.spawn_creature(gd, cid, RNG(seed))
    f.health = f.max_health = hp
    return f


def _record(player, fn):
    """記下 combat.resolve_attack 的攻擊者(「player」/「foe」);仍呼叫真函式(結果與沒攔截逐位元組同);離開必還原。"""
    orig = combat.resolve_attack
    calls = []

    def spy(attacker, defender, *a, **k):
        calls.append("player" if attacker is player else "foe")
        return orig(attacker, defender, *a, **k)
    combat.resolve_attack = spy
    try:
        fn()
    finally:
        combat.resolve_attack = orig
    return calls


# ---------------------------------------------------------------- 1 auto_resolve
def test_auto_resolve_skips_an_incapacitated_player_for_exactly_the_turns_it_lasts():
    for kind in ("fear", "paralyze"):
        for turns in (1, 2):
            c, foe = _hero(), _foe()
            c.active_effects.append({"kind": kind, "turns": turns})
            calls = _record(c, lambda: combat.auto_resolve(c, foe, gd, RNG(5), max_rounds=3))
            assert calls.count("player") == 3 - turns and calls.count("foe") == 3, (kind, turns, calls)


def test_auto_resolve_skips_an_incapacitated_creature():
    for kind in ("fear", "paralyze", "calm"):
        c, foe = _hero(), _foe()
        foe.active_effects.append({"kind": kind, "turns": 1})
        calls = _record(c, lambda: combat.auto_resolve(c, foe, gd, RNG(5), max_rounds=3))
        assert calls.count("foe") == 2 and calls.count("player") == 3, (kind, calls)


def test_auto_resolve_without_status_acts_every_round_and_players_fatigue_is_not_spent_while_incapacitated():
    c, foe = _hero(), _foe()
    calls = _record(c, lambda: combat.auto_resolve(c, foe, gd, RNG(5), max_rounds=3))
    assert calls.count("player") == 3 and calls.count("foe") == 3, calls
    c2, foe2 = _hero(), _foe()
    c2.active_effects.append({"kind": "paralyze", "turns": 1})
    f0 = c2.fatigue
    combat.auto_resolve(c2, foe2, gd, RNG(5), max_rounds=1)                  # 只有被麻痺的那一回合
    assert c2.fatigue >= f0 - 1e-9, "被麻痺不出手 = 不耗體(原本照樣扣攻擊體力)"


def _auto_resolve_old(player, creature, gamedata, rng, max_rounds=100):
    """凍結 2026-12-03 之前的 auto_resolve(沒有任何失能檢查)。"""
    rounds = 0
    while combat.is_alive(player) and combat.is_alive(creature) and rounds < max_rounds:
        rounds += 1
        for actor in combat.initiative_order(player, creature):
            if not (combat.is_alive(player) and combat.is_alive(creature)):
                break
            if combat._is_player(actor):
                combat.player_attack_cost(player, gamedata)
                combat.resolve_attack(player, creature, gamedata, rng)
            else:
                combat.resolve_attack(creature, player, gamedata, rng, attack=combat.choose_attack(creature, rng, player))
        hregen = combat.mastery.combat_regen(player, gamedata)
        if hregen and combat.is_alive(player) and player.health < player.max_health:
            player.health = min(player.max_health, player.health + hregen)
        magic.tick_effects(player, gamedata)
        magic.tick_effects(creature, gamedata)
    winner = "player" if combat.is_alive(player) and not combat.is_alive(creature) else (
        "creature" if not combat.is_alive(player) else "draw")
    return {"winner": winner, "rounds": rounds, "player_hp": player.health, "creature_hp": creature.health}


def test_auto_resolve_is_byte_identical_to_the_old_one_when_nobody_is_incapacitated():
    n = 0
    for cid in ("giant_rat", "bear", "bandit", "wolf"):                        # 都不會施恐懼 / 麻痺
        for seed in range(12):
            res = []
            for fn in (combat.auto_resolve, _auto_resolve_old):
                c = build_character(gd, name="戰", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
                foe = combat.spawn_creature(gd, cid, RNG(seed))
                rng = RNG(seed + 100)
                out = fn(c, foe, gd, rng, max_rounds=40)
                res.append((out, rng.random()))
            assert res[0] == res[1], (cid, seed)
            n += 1
    assert n == 48


# ---------------------------------------------------------------- 2 sim_assassin._round
def test_sim_assassin_round_skips_an_incapacitated_player_but_the_foes_still_attack():
    for kind in ("fear", "paralyze"):
        c = S.assassin()
        c.health = c.max_health = 10 ** 6
        foes = [_foe("bandit", 1), _foe("bandit", 2)]
        c.active_effects.append({"kind": kind, "turns": 1})
        calls = _record(c, lambda: S._round(c, foes, RNG(3), True, [0]))
        assert calls == ["foe", "foe"], (kind, calls)                        # 玩家沒出手,兩個敵人照常
    c = S.assassin()
    c.health = c.max_health = 10 ** 6
    foes = [_foe("bandit", 1), _foe("bandit", 2)]
    calls = _record(c, lambda: S._round(c, foes, RNG(3), True, [0]))
    assert calls == ["player", "foe", "foe"], calls                          # 基準:沒失能就照打


def test_sim_assassin_fight_lets_the_incapacity_wear_off():
    """被麻痺 1 回合 → 第 2 回合起恢復行動(`fight` 每回合末 tick 玩家狀態)。"""
    c = S.assassin()
    c.health = c.max_health = 10 ** 6
    foes = [_foe("bandit", 1)]
    c.active_effects.append({"kind": "paralyze", "turns": 1})
    rng, opening, used = RNG(3), True, [0]
    seen = []
    for _ in range(2):
        box = {}

        def one_round():
            box["opening"] = S._round(c, foes, rng, opening, used)
        seen.append(_record(c, one_round))
        opening = box["opening"]
        magic.tick_effects(c, gd)
        stats.clamp_resources(c)
    assert seen == [["foe"], ["player", "foe"]], seen


def _round_old(c, foes, rng, opening, used, stam=False):
    """凍結 2026-12-03 之前的 sim_assassin._round(玩家永遠出手)。"""
    alive = [e for e in foes if combat.is_alive(e)]
    vanished = False
    if not opening and combat.afterimage_ready(c, S.gd, len(alive)):
        for _ in combat.phantom_flurry(c, foes, S.gd, rng):
            pass
    elif c.health < c.max_health * 0.45 and combat.can_vanish(c, S.gd) \
            and combat.try_vanish(c, len(alive), used[0], rng):
        used[0] += 1
        combat.player_vanish_cost(c, S.gd)
        vanished = True
    else:
        tgt = min(alive, key=lambda e: e.health)
        if stam:
            combat.player_attack_cost(c, S.gd)
        combat.resolve_attack(c, tgt, S.gd, rng, sneak_attack=opening)
    for e in foes:
        if combat.is_alive(e) and c.health > 0 and not magic.is_incapacitated(e):
            _atk = combat.choose_attack(e, rng, c)
            _ev = combat.resolve_attack(e, c, S.gd, rng, attack=_atk)
            combat.misdirect_redirect(c, e, foes, S.gd, rng, _ev, _atk)
    return vanished


def _trace(round_fn, maker, ids, seed):
    c = maker()
    foes = [combat.spawn_creature(S.gd, t, RNG(seed * 9 + i)) for i, t in enumerate(ids)]
    rng = RNG(seed)
    opening, used = True, [0]
    out = "timeout"
    for _ in range(50):
        if not any(combat.is_alive(e) for e in foes):
            out = "win"
            break
        if c.health <= 0:
            out = "dead"
            break
        opening = round_fn(c, foes, rng, opening, used, False)
        magic.tick_effects(c, S.gd)
        for e in foes:
            if combat.is_alive(e):
                magic.tick_effects(e, S.gd)
        stats.clamp_resources(c)
    return (out, round(c.health, 6), tuple(round(e.health, 6) for e in foes), rng.random())


def test_sim_assassin_round_is_byte_identical_to_the_old_one_when_the_player_is_never_incapacitated():
    makers = {
        "預設刺客": lambda: S.assassin(),
        "風暴之舞": lambda: S.assassin(light_armor=100, acrobatics=100,
                                      mastery_choices={"light_armor_50": "lithe_evasion", "light_armor_100": "storm_dance"}),
        "幻影步": lambda: S.assassin(light_armor=100, acrobatics=100,
                                    mastery_choices={"light_armor_50": "lithe_evasion", "light_armor_100": "phantom_step"}),
    }
    groups = (["bandit"] * 3, ["bandit", "bandit", "wolf", "wolf"], ["frost_troll"], ["moor_witch"] * 2)   # 都不會施恐懼 / 麻痺
    n = 0
    for name, mk in makers.items():
        for ids in groups:
            for seed in range(10):
                assert _trace(S._round, mk, ids, seed) == _trace(_round_old, mk, ids, seed), (name, ids, seed)
                n += 1
    assert n == 120


def test_sim_assassin_really_faces_fear_casters_so_the_fix_is_not_a_no_op():
    """空轉守衛:本 sim 的對手裡有會對玩家施恐懼的怪(原文:4 種);且它們的確會把玩家弄到失能。"""
    src = open(S.__file__, encoding="utf-8").read()
    casters = [cid for cid, c in gd.bestiary.items()
               if any((a.get("on_hit") or {}).get("status") in ("fear", "paralyze") for a in c.get("attacks", []))
               and f'"{cid}"' in src]
    assert "dremora_lord" in casters and len(casters) >= 3, casters           # R247:「首領必須 0%」的段落移除後,對手少了宗主與達貢
    hit = 0
    for seed in range(40):                                                   # 打 dremora_lord 時玩家至少有一次真的被控
        c = S.assassin()
        c.health = c.max_health = 10 ** 6
        foes = [combat.spawn_creature(gd, "dremora_lord", RNG(seed))]
        rng, opening, used = RNG(seed), True, [0]
        for _ in range(8):
            opening = S._round(c, foes, rng, opening, used)
            hit += magic.is_incapacitated(c)
            magic.tick_effects(c, gd)
    assert hit > 0, "dremora_lord 從不讓玩家失能 → 這個修正對 sim 沒有效果(檢查 on_hit 資料)"


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
