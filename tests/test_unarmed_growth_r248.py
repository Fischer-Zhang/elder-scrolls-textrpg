"""R248 兩項平衡調整(使用者 2026-12-24 從五個平衡問題裡選「做1、4」):
  1. 徒手隨技能成長:技能 100 時拳頭基礎傷害 +8(刀劍靠換材質成長,拳頭沒有材質可換)。
  4. 主線終王達貢血量 720 → 800(喝藥水後太好打)。
🔴 守什麼:只有拳頭會成長(獸爪、束縛兵刃、重盾盾擊、其他武器不動);封在技能 100;角色卡與戰鬥同一個數字;每個階段都仍比同階的劍輕。
"""
from tesrpg import formulas
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, inventory, stats
from tesrpg.ui import console as ui

gd = get_gamedata()


def _hero(weapon="fists", skill=100, race="nord"):
    c = build_character(gd, name="拳", sex="male", race=race, birthsign="warrior", class_id="warrior")
    c.skills.update(hand_to_hand=skill, blade=skill)
    c.attributes["strength"] = 40 + skill // 2
    if weapon != "fists":
        inventory.add_item(c, weapon, 1)
    c.weapon = weapon
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def test_growth_is_the_chosen_number_and_is_capped():
    g = formulas.unarmed_growth
    assert formulas.UNARMED_GROWTH == 8.0, "使用者選的數值;要改先問"
    assert [g(s) for s in (0, 50, 100)] == [0.0, 4.0, 8.0] and g(160) == 8.0 and g(-8) == 0.0
    assert [g(s) for s in range(101)] == sorted(g(s) for s in range(101))


def test_only_fists_grow():
    base = gd.item("fists")["damage"]
    assert combat._weapon_profile(_hero(), gd) == (base + 8.0, 100, "hand_to_hand")
    claws = [combat._weapon_profile(c, gd)[0] for c in (_wolf(5), _wolf(100))]
    assert claws[0] == claws[1], "獸爪不隨徒手技能成長"
    bound = _hero()
    bound.active_effects.append({"kind": "bound_weapon", "turns": 3, "magnitude": 20})
    assert combat._weapon_profile(bound, gd)[0] == 20
    for weapon in ("iron_sword", "daedric_sword"):
        assert combat._weapon_profile(_hero(weapon), gd)[0] == gd.item(weapon)["damage"]
    shield = next(i for i, d in gd.armor.items() if d.get("great_shield"))
    basher = _hero()
    basher.equipped["shield"] = shield
    assert combat._weapon_profile(basher, gd)[0] == gd.item(shield)["bash_damage"]


def _wolf(skill):
    c = _hero(skill=skill)
    c.beast_form = True
    return c


def test_potions_count_only_up_to_the_cap():
    c = _hero(skill=90)
    before = combat.fist_damage(c, gd)
    c.potion_skill_bonus = {"hand_to_hand": 30}
    assert c.skill("hand_to_hand") >= 120 and abs(combat.fist_damage(c, gd) - before - 0.8) < 1e-9


def test_character_card_shows_the_number_combat_uses():
    for race, skill in (("nord", 0), ("nord", 63), ("khajiit", 100)):
        c = _hero(skill=skill, race=race)
        assert f"傷害 {combat._weapon_profile(c, gd)[0]:.0f} · " in ui.weapon_line(c, gd), ui.weapon_line(c, gd)


def _compare_rows(c, item):
    """網頁版「換裝對比」面板的內容。"""
    seen, web, emit = [], ui._web, ui._emit_panel
    ui._web, ui._emit_panel = object(), lambda title, rows: seen.append(rows)
    try:
        ui.item_compare_panel(c, gd, item)
    finally:
        ui._web, ui._emit_panel = web, emit
    return {r["k"]: r["v"] for r in seen[0] if r.get("t") == "kv"}


def test_swapping_a_fist_for_a_weapon_compares_the_real_fist():
    """審查抓到:角色卡寫 12,換裝對比卻說「手持 4」→ 玩家會被引導換上更弱的武器。"""
    for race, skill in (("nord", 100), ("khajiit", 100), ("nord", 0)):
        c = _hero(skill=skill, race=race)
        inventory.add_item(c, "iron_sword", 1)
        held, sword = round(combat.fist_damage(c, gd)), gd.item("iron_sword")["damage"]
        rows = _compare_rows(c, "iron_sword")
        assert f"手持 {held} " in rows["傷害"] and rows["傷害"].startswith(str(sword)), rows
        assert ("(-" in rows["傷害"]) == (sword < held) and "含淬鍊傷害" not in rows, rows
    c.weapon_temper = {"iron_sword": 3}
    assert f"手持 {round(combat.fist_damage(c, gd))} → 換上" in _compare_rows(c, "iron_sword")["含淬鍊傷害"]
    armed = _hero("steel_sword")
    inventory.add_item(armed, "iron_sword", 1)
    assert f"手持 {gd.item('steel_sword')['damage']} " in _compare_rows(armed, "iron_sword")["傷害"], "手上有武器時不變"


def test_beast_form_card_shows_the_claws():
    """審查抓到:獸形以獸爪作戰,角色卡卻顯示拳頭(或收起來的武器)的傷害。"""
    for weapon in ("fists", "daedric_sword"):
        c = _hero(weapon)
        c.beast_form = True
        line = ui.weapon_line(c, gd)
        assert "獸爪" in line and f"傷害 {combat._weapon_profile(c, gd)[0]:.0f} · " in line, line


def test_fists_stay_lighter_than_the_sword_of_the_same_stage():
    def mean(weapon, skill, race="nord"):
        total = 0
        for seed in range(150):
            foe = combat.spawn_creature(gd, "bandit", RNG(1))
            foe.health = foe.max_health = 10 ** 6
            total += combat.resolve_attack(_hero(weapon, skill, race), foe, gd, RNG(seed))["damage"]     # 每擊都用新角色:重複使用會邊打邊升技能
        return total / 150
    for skill, sword in ((15, "iron_sword"), (40, "steel_sword"), (70, "elven_sword"), (100, "daedric_sword")):
        fist, blade = mean("fists", skill), mean(sword, skill)
        assert 0 < fist < blade * 0.75, (skill, fist, blade)
    # 虎人有利爪:前中期和同階的劍差不多(圖鑑有寫),練滿後仍然比較輕
    assert mean("fists", 40, "khajiit") < mean("steel_sword", 40, "khajiit") * 1.15
    assert mean("fists", 100, "khajiit") < mean("daedric_sword", 100, "khajiit") * 0.9


def test_growth_reaches_the_counter_punch_too():
    novice, master = (combat._player_counter_damage(_hero(skill=s), gd, RNG(1)) for s in (0, 100))
    assert master > novice * 2


def test_final_boss_has_the_chosen_health():
    assert gd.bestiary["mehrunes_dagon"]["max_health"] == 800, "使用者選的數值;要改先問"
    assert {gd.bestiary[k]["max_health"] for k in ("mehrunes_dagon_true", "mehrunes_dagon_diminished")} == {380}


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_unarmed_growth_r248 OK")
