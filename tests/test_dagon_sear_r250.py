"""R250 達貢「灼傷」:被達貢(800 血的本尊與真身)打中 → 你接下來兩次行動受到的治療法術減半。

由來(使用者 2026-12-24 選「做灼傷」「兩次行動」):意志 100 的聖騎士什麼里程碑都不選,舉盾加治療術就有九成多打贏達貢
(其他近戰 3~24%);灼傷之後約兩成。只蓋一次行動的話,會玩的打法還有五成多。不靠治療法術的構築不受影響。

守衛:
  1. 只有那兩隻有;只作用在玩家;要真的受傷才掛;一直挨打只會刷新、不會疊
  2. 時間:敵人階段掛上 → 蓋住你接下來兩次行動,之後就沒了(真實 run_battle 驗)
  3. 五條治療法術路徑都減半(治療自己 / 破曉之光 / 同伴對你施的治療 / 生機每回合 / 生生不息當場癒合);
     漏一條,那一條就會變成繞過灼傷的正解(生機不減半時,當場癒合打達貢有 99%)
  4. 不是法術的回復不受影響:藥水、武器吸血、武器再生附魔、種族威能
  5. 沒有灼傷時,每一條路的數字和以前完全一樣
  6. 看得到:達貢登場的說明、戰報(只在新掛上時)、狀態標籤、施法選單與「↻ 再施」、怪物圖鑑
  7. 選單上的實際數字(補 N 血、當場癒合至多 N)是打折後的,而且等於真的發生的
"""
import io

from rich.console import Console

import tesrpg.ui.console as ui

ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

import tesrpg.main as main          # noqa: E402
from tesrpg.creation import build_character   # noqa: E402
from tesrpg.gamedata import get_gamedata      # noqa: E402
from tesrpg.rng import RNG                    # noqa: E402
from tesrpg.state import GameState, GameTime  # noqa: E402
from tesrpg.systems import combat, inventory, magic, powers, stats   # noqa: E402

GD = get_gamedata()
SEARING = ("mehrunes_dagon", "mehrunes_dagon_true")


def _char(option=None, max_health=9999, **attrs):
    c = build_character(GD, name="聖", sex="male", race="nord", birthsign="lady", class_id="knight")
    c.skills.update(restoration=100, blade=80, mysticism=60)
    c.attributes.update(willpower=80, **attrs)
    c.spells = ["minor_heal", "heal", "close_wounds", "renewal", "dawn_judgment", "dispel"]
    c.weapon = "steel_sword"
    if option:
        c.mastery_choices["restoration_100"] = option
    stats.recompute_max_resources(c, GD, restore_full=True)
    c.max_health = max_health
    c.health = max_health // 2
    c.max_magicka = c.magicka = 5000
    c.max_fatigue = c.fatigue = 500
    return c


def _hit_by(tid, defender, tries=60):
    """讓 tid 一直打到真的打中並造成傷害,回傳那一擊的事件。"""
    foe = combat.spawn_creature(GD, tid, RNG(1))
    for seed in range(tries):
        ev = combat.resolve_attack(foe, defender, GD, RNG(seed))
        if ev["hit"] and ev["damage"] > 0:
            return ev
    raise AssertionError(f"{tid} 打了 {tries} 次都沒打中")


def _seared(e):
    return [x for x in e.active_effects if x["kind"] == magic.SEAR_KIND]


def test_only_the_two_dagons_sear_and_only_you():
    assert {k for k, v in GD.bestiary.items() if v.get("sear")} == set(SEARING), "削弱版達貢沒量過,不加"
    assert all(combat.spawn_creature(GD, k, RNG(1)).sear == GD.bestiary[k]["sear"] == 0.5 for k in SEARING)
    assert combat.spawn_boss(GD, "mehrunes_dagon", RNG(1)).sear == 0.5, "地城首領版也有"
    assert combat.spawn_creature(GD, "bandit", RNG(1)).sear == combat.spawn_companion(GD, "farkas", RNG(1)).sear == 0.0
    for tid in SEARING:
        c = _char()
        assert _hit_by(tid, c)["seared"] and len(_seared(c)) == 1
        assert not _hit_by(tid, c)["seared"] and len(_seared(c)) == 1, "再被打中 = 刷新同一道"
        ally = combat.spawn_companion(GD, "farkas", RNG(1))
        ally.max_health = ally.health = 9999
        assert not _hit_by(tid, ally)["seared"] and not _seared(ally)
    for tid in ("mehrunes_dagon_diminished", "dremora"):
        c = _char()
        assert not _hit_by(tid, c)["seared"] and not _seared(c), tid
    c = _char()
    c.birthsign = "atronach"                                      # 整擊被吸收(傷害 0)→ 沒燒到
    foe, absorbed = combat.spawn_creature(GD, "mehrunes_dagon_true", RNG(1)), 0
    for seed in range(80):
        c.active_effects.clear()
        ev = combat.resolve_attack(foe, c, GD, RNG(seed))
        assert bool(_seared(c)) == ev["seared"] == (ev["hit"] and ev["damage"] > 0), (seed, ev)
        absorbed += ev["absorbed"]
    assert absorbed >= 5, "夾具要真的出現過整擊被吸收"


def test_it_covers_your_next_two_actions_and_then_fades():
    """真實 run_battle:第一回合被打中 → 第二、三回合你行動時還在(治療減半);第四回合恢復正常。"""
    c = _char()
    foe = combat.spawn_creature(GD, "mehrunes_dagon", RNG(1))
    foe.max_health = foe.health = 99999
    seen, healed, todo = [], [], ["rest", "heal", "heal", "heal", "flee"]
    old = (main._choose_combat_action, combat.resolve_attack, combat.try_flee, combat.try_boss_summon, main._cmsg)
    real, rounds = old[1], [0]

    def choose(state, *a, **k):
        seen.append([e["turns"] for e in _seared(c)])
        act = todo.pop(0)
        if act == "heal":
            healed.append(c.health)
            return {"type": "cast", "spell_id": "close_wounds", "target": None}
        return {"type": act}

    def attack(attacker, defender, gamedata, rng, **k):
        rounds[0] += 1
        if rounds[0] > 1:                                         # 只有第一回合真的打中
            return {"hit": False, "attacker": "", "defender": "", "damage": 0, "blocked": False, "skill_events": []}
        return next(ev for s in range(80) if (ev := real(attacker, defender, gamedata, RNG(s), **k))["hit"] and ev["damage"] > 0)

    msgs = []
    main._choose_combat_action, combat.resolve_attack = choose, attack
    combat.try_flee, combat.try_boss_summon = lambda *a, **k: True, lambda *a, **k: None
    main._cmsg = lambda t, *a, **k: msgs.append(t)
    try:
        main.run_battle(GameState(player=c, rng=RNG(5), time=GameTime()), GD, [foe], companions=[])
    finally:
        main._choose_combat_action, combat.resolve_attack, combat.try_flee, combat.try_boss_summon, main._cmsg = old
    assert seen == [[], [2], [1], [], []], seen
    full = magic.heal_preview(_fresh(c), GD, "close_wounds", c)
    amounts = [int(t.split("回復了 ")[1].split(" ")[0]) for t in msgs if "回復了" in t]
    assert amounts == [round(full * 0.5)] * 2 + [full], (amounts, full)


def _fresh(c):
    c.active_effects.clear()
    c.fatigue = c.max_fatigue
    c.health = c.max_health // 2
    return c


def _gain(c, act):
    before = c.health
    act()
    return c.health - before


def test_every_healing_spell_path_is_halved():
    """五條路各量一次:有灼傷 = 沒灼傷的一半(四捨五入);沒有灼傷 = 原本的數字。"""
    mage = combat.spawn_companion(GD, "hedge_mage", RNG(1))
    c = _char("wound_mend")

    def renewal_tick():
        c.active_effects.append({"kind": "regen", "magnitude": 18, "turns": 9, "source": magic.SPELL_REGEN_SOURCE})
        magic.tick_effects(c, GD)

    def mend():
        c.active_effects.append({"kind": "regen", "magnitude": 18, "turns": 9, "source": magic.SPELL_REGEN_SOURCE, "mend": 10})
        magic.mend_wound(c, 50)

    def from_ally():
        c.health = c.max_health // 5                              # 低於支援 AI 的門檻才會補你
        before = c.health
        assert magic.companion_support_act(mage, c, [mage], GD) is not None
        c.health = c.max_health // 2 + (c.health - before)
        mage.active_effects.clear()

    paths = {"治療自己": lambda: magic.cast(c, GD, "close_wounds", RNG(1)),
             "破曉之光": lambda: magic.cast(c, GD, "dawn_judgment", RNG(1), battle={"allies": []}),
             "同伴對你施的治療": from_ally, "生機每回合": renewal_tick, "當場癒合": mend}
    want = {"同伴對你施的治療": 50, "生機每回合": 18, "當場癒合": 10}
    for name, act in paths.items():
        normal = _gain(_fresh(c), act)
        assert normal > 0 and want.get(name, normal) == normal, (name, normal)
        _fresh(c)
        magic.apply_sear(c, 0.5)
        assert _gain(c, act) == round(normal * 0.5), (name, normal)
    _fresh(c)
    magic.apply_sear(c, 0.5)
    c.active_effects.append({"kind": "regen", "magnitude": 18, "turns": 9, "source": magic.SPELL_REGEN_SOURCE, "mend": 10})
    assert _gain(c, lambda: magic.mend_wound(c, 3)) == 3, "癒合先打折(10 → 5)、再看這一下的傷害(3),不是傷害先夾再打折"


def test_other_healing_is_untouched():
    """藥水、武器吸血、武器再生附魔、堅毅、種族威能:不是治療法術 → 有沒有灼傷都一樣。"""
    c = _char()
    vamp = {"kind": "weapon_status", "status": "vampiric", "magnitude": 50}
    item = GD.item("steel_sword")
    foe = combat.spawn_creature(GD, "bandit", RNG(1))

    def potion():
        inventory.add_item(c, "healing_potion", 1)
        inventory.use_item(c, GD, "healing_potion")

    def regen(source):
        def go():
            c.active_effects.append({"kind": "regen", "magnitude": 18, "turns": 9, "source": source})
            magic.tick_effects(c, GD)
        return go

    def lifesteal():
        foe.health = foe.max_health = 9999
        old, item["enchant"] = item.get("enchant"), vamp
        try:
            next(ev for s in range(40) if (ev := combat.resolve_attack(c, foe, GD, RNG(s)))["lifesteal"])
        finally:
            item["enchant"] = old
            if old is None:
                item.pop("enchant")

    for name, act in (("藥水", potion), ("武器再生", regen("ench_regen")), ("堅毅", regen("steadfast")), ("吸血", lifesteal)):
        normal = _gain(_fresh(c), act)
        _fresh(c)
        magic.apply_sear(c, 0.5)
        assert normal > 0 and _gain(c, act) == normal, name


def test_rally_preview_and_dispel_see_the_sear():
    """灼傷中:振作的門檻看實際補到的量(預覽也跟著變);選單明說打幾折;驅散可以解除。"""
    c = _char("rally_heal", max_health=400)
    c.health = 100
    full = magic.heal_preview(c, GD, "close_wounds", c)
    assert full >= 100 and "會反擊" == main._heal_rally_note(c, c, GD, "close_wounds")[-3:]
    assert main._sear_suffix(c, GD, "close_wounds") == ""
    magic.apply_sear(c, 0.5)
    assert magic.heal_preview(c, GD, "close_wounds", c) == round(full * 0.5) < 100
    assert "不會反擊" in main._heal_rally_note(c, c, GD, "close_wounds")
    tagged = {s for s in GD.spells if main._sear_suffix(c, GD, s)}
    assert tagged == {"minor_heal", "heal", "close_wounds", "renewal", "dawn_judgment"}, tagged
    assert main._sear_suffix(c, GD, "renewal") == " · 灼傷中,治療 −50%"
    skel = combat.spawn_creature(GD, "skeleton", RNG(1))

    def again(spell, target=None):
        return main._repeat_option(c, GD, [skel], [], {"last": {"type": "cast", "spell_id": spell, "target": target}, "ally": None, "target": None})

    assert "→自己（灼傷中,治療 −50%·補 " in again("close_wounds") and "（灼傷中,治療 −50%)" in again("renewal"), "「↻ 再施」也要標"
    assert "灼傷" not in again("close_wounds", skel) and "灼傷" not in again("dispel"), "灼燒不死、不是治療的法術不標"
    magic.cast(c, GD, "dispel", RNG(1))
    assert not _seared(c) and magic.heal_preview(c, GD, "close_wounds", c) == full


def test_menu_numbers_are_the_seared_ones():
    """施法選單:基礎值 → 「灼傷中,治療 −50%」→ 打折後的實際數字。當場癒合的上限也要打折(原本仍標沒打折的,實際只有一半);
    生機共鳴補的是同伴,不受你身上的灼傷影響。"""
    c = _char("wound_mend")
    c.spells = ["close_wounds", "renewal", "regen_aura"]
    normal = {s: magic.mend_preview(c, GD, s) for s in ("renewal", "regen_aura")}
    assert normal["renewal"] >= 8 and normal["regen_aura"] >= 6
    magic.apply_sear(c, 0.5)
    assert magic.mend_preview(c, GD, "renewal") == round(normal["renewal"] * 0.5)
    assert magic.mend_preview(c, GD, "regen_aura") == normal["regen_aura"]
    ally = combat.spawn_companion(GD, "farkas", RNG(1))
    ally.max_health, ally.health = 9999, 500
    c.health = 500
    magic.cast(c, GD, "renewal", RNG(1))
    magic.cast(c, GD, "regen_aura", RNG(1), battle={"allies": [ally]})
    assert magic.mend_wound(c, 99) == magic.mend_preview(c, GD, "renewal"), "預覽 = 真的癒合的量"
    assert magic.mend_wound(ally, 99) == normal["regen_aura"]

    def rows(option):
        c.mastery_choices["restoration_100"] = option
        seen = {}
        old = ui.menu, main._grouped_combat_menu

        def menu(title, opts, **k):
            if "施放哪道" in title:
                seen.update(opts)
                return "close_wounds"
            return opts[0][0]

        ui.menu, main._grouped_combat_menu = menu, lambda opts: "cast"
        try:
            main._choose_combat_action(GameState(player=c, rng=RNG(1), time=GameTime()), GD, [combat.spawn_creature(GD, "bandit", RNG(1))],
                                       [ally], mem={"last": None})
        finally:
            ui.menu, main._grouped_combat_menu = old
        return seen

    text = rows("wound_mend")
    assert text["renewal"].endswith(f" · 灼傷中,治療 −50% · 受擊當場癒合至多 {magic.mend_preview(c, GD, 'renewal')}"), text["renewal"]
    assert "灼傷" not in text["regen_aura"] and text["regen_aura"].endswith(f"受擊當場癒合至多 {normal['regen_aura']}")
    text = rows("rally_heal")
    assert f" · 灼傷中,治療 −50% · 補 {magic.heal_preview(c, GD, 'close_wounds', c)} 血·" in text["close_wounds"], text["close_wounds"]


def test_players_can_see_it_coming():
    bosses = [d["boss"] for d in GD.dungeons.values() if d.get("boss")]
    searing = [b for b in bosses if GD.bestiary[b["enemy"]].get("sear")]
    assert {b["enemy"] for b in searing} == set(SEARING), "兩隻達貢都只當地城首領(不經過偵查),所以要寫在登場說明裡"
    assert all("治療法術只剩一半的效力" in b["desc"] for b in searing)
    assert all("治療法術只剩" not in (b.get("desc") or "") for b in bosses if b not in searing)
    out = io.StringIO()
    old, ui.console = ui.console, Console(file=out, width=140)
    try:
        ev = {"attacker": "達貢", "defender": "你", "hit": True, "damage": 40, "blocked": False, "skill_events": [], "seared": True}
        ui.combat_event(ev, GD)
        ui.combat_event({**ev, "seared": False}, GD)
    finally:
        ui.console = old
    assert out.getvalue().count("治療法術減半") == 1, "只在新掛上時說一次"
    c = _char()
    magic.apply_sear(c, 0.5)
    assert "灼傷3" in ui._status_tags(c) and "sear" not in ui._BUFF_KINDS
    done = [m for _ in range(magic.SEAR_TURNS) for m in magic.tick_effects(c, GD)]
    assert not _seared(c) and any("不再打折" in m for m in done)


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_dagon_sear_r250 OK")
