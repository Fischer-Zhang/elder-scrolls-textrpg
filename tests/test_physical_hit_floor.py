"""玩家被物理命中至少 1 點(2026-12-11,使用者「做,至少 1 點」)。

緣起:毒牙類改成「物理傷害 + 毒 DoT」後,使用者問「物理傷害的部分可能降到 0 嗎」。實測:`formulas.damage_after_armor` 有「至少造成 1 點」,
護甲 + 重盾 + 護盾術 + 物抗上限疊滿最小仍 1;但**乘在護甲之後**的格擋姿態 / 聖化領域 / 盾牆 / 壁壘會把 1 點再乘小,最後 `int(round)` 成 0
(6 點的毒牙突咬,依序累加〔護甲 + 重盾 + 鐵膚 → 物抗 25 → 格擋姿態 → 聖化領域 → 盾牆 → 壁壘〕:+聖化領域起 24% 的命中為 0、疊滿 100%;順序不同比例不同
〔壁壘一開始就有的話 +姿態 6%、+聖化 81%〕;0 傷害那一擊毒 DoT / 疾病照掛)。元素分支一般情況沒有這個洞(`_scaled_damage` 有 max(1),後面的乘數
〔聖化 0.8 × 重盾姿態元素 0.664〕最多把 1 乘到 0.53 → 仍四捨五入成 1)。~~最多把 1 乘到 0.53~~〔對抗審查 F1 更正:有「聖化壁壘」(聖化領域 0.3)+ 斯丹達爾之佑
(姿態 +0.10)+ 重盾姿態 + 近乎免疫的元素抗(讓 `_scaled_damage` 剛好是 1)時乘積是 0.465 → 非免疫者的元素命中也會是 0。這是「近乎免疫」的角落,
刻意不補(元素分支另有結界零頭 / 完全免疫的 0,不屬這次範圍)。〕
修:`combat.resolve_attack` 結算傷害處,「大於 0 卻四捨五入成 0」的物理命中補成 1。範圍(測試釘住):
  ① 只管**玩家被物理命中** —— 元素分支不補(結界吃掉一段後的零頭、元素完全免疫的 0 都是設計);
  ② 怪被打不補:怪的物抗是設計出來的減傷(`test_monsters_hit_by_the_player_keep_their_designed_resist`;若要對稱是新決定,不是修這個測試);
  ③ 恰為 0(完全免疫)不補 —— 玩家物抗夾 25 沒有物理免疫,元素免疫另有測試。
守衛靠來源副本突變驗(見 handoff):拿掉補 1 → 疊滿測試要紅;元素也補 → 結界零頭測試要紅;怪也補 → 怪物抗邊界測試要紅。
"""
from _bestiary_attacks import all_attacks, live
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, inventory, mastery, stats

gd = get_gamedata()
HEAVY = ("daedric_cuirass", "daedric_helmet", "daedric_gauntlets", "daedric_boots", "daedric_great_shield")
BODY = {("daedroth", "巨顎撕咬"), ("dark_moon_senche", "腐毒巨口"), ("giant_spider", "劇毒撕咬"), ("marsh_zombie", "腐爛撕抓"),
        ("mephala_webspinner", "撕咬注毒"), ("sand_adder", "毒牙突咬"), ("sand_scorpion", "毒尾突刺"), ("sea_serpent", "毒牙噬咬"),
        ("senche_tiger", "撲擊毒爪"), ("snakeskin_leviathan", "巨口噬咬"), ("spriggan", "荊棘毒刺"), ("spriggan_matriarch", "萬藤絞殺"),
        ("strangler_vine", "纏絞毒鞭"), ("sugar_addled_senche", "瘋狂撕咬"), ("sugar_vine", "糖蜜纏絞"), ("swamp_lizard", "突咬")}


class _Always(RNG):
    def chance(self, p):
        return True


def _stacked_player():
    """能疊的減傷都疊上:重甲全套 + 重盾 + 重甲 / 格擋 100 + 壁壘 + 物抗上限 25(護盾術 / 姿態 / 聖化 / 盾牆是效果,見 `_effects`)。"""
    c = build_character(gd, name="龜", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    c.skills["heavy_armor"] = 100
    c.skills["block"] = 100
    for a in HEAVY:
        inventory.add_item(c, a)
        inventory.equip_armor(c, gd, a)
    mastery.choose(c, gd, "heavy_armor_75", "bulwark")
    stats.recompute_equipment(c, gd)
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.equip_resist = dict(c.equip_resist, physical=25)
    c.health = c.max_health = 10 ** 6
    return c


def _effects():
    return [{"kind": "shield", "magnitude": 75, "turns": 99},                       # 鐵膚
            {"kind": "guard_stance", "turns": 10 ** 6},                             # 格擋姿態
            {"kind": "consecration", "magnitude": 0.2, "turns": 99},                # 聖化領域
            {"kind": "shield_wall", "mitigation": 0.30, "turns": 10 ** 6}]          # 盾牆


def _damages(tid, where, c, n=60, effects=None):
    out = []
    for i in range(n):
        foe = combat.spawn_creature(gd, tid, RNG(1))
        c.active_effects[:] = list(_effects() if effects is None else effects)
        c.health = c.max_health
        c.fatigue = c.max_fatigue
        hp0 = c.health
        r = combat.resolve_attack(foe, c, gd, RNG(i), attack=live(foe, where))
        if r["hit"]:
            # 回報的傷害真的扣到血量上(對抗審查 F2:把補 1 放在扣血之後,會「回報 1 但沒扣」,只看 r["damage"] 的測試全綠)
            assert hp0 - c.health == r["damage"], (tid, where, i, hp0 - c.health, r["damage"])
            out.append(r["damage"])
    return out


def _weak_physical(n=30):
    """資料裡傷害最低的 n 條物理招(沒有招式元素)+ 16 條身體接觸的毒招 —— 最容易被減到 0 的那一批。"""
    seen, rows = set(), []
    for t, w, a in sorted(all_attacks(gd), key=lambda x: (x[2].get("damage", 10 ** 6), x[0], x[2]["name"])):
        if a.get("element") or "damage" not in a or (t, a["name"]) in seen:      # 沒有 damage 欄的招(沿用怪物預設)不在這批
            continue
        seen.add((t, a["name"]))
        rows.append((t, w, a))
        if len(rows) >= n:
            break
    body = [(t, w, a) for t, w, a in all_attacks(gd) if (t, a["name"]) in BODY]
    return rows + [r for r in body if (r[0], r[2]["name"]) not in {(t, a["name"]) for t, _w, a in rows}]


# --- 1 疊滿的玩家:每一次物理命中都至少 1 點 ------------------------------------------------
def test_a_fully_stacked_defender_takes_at_least_one_point_from_every_physical_hit():
    c = _stacked_player()
    c.active_effects[:] = _effects()
    assert combat._armor_rating(c, gd) >= 200, combat._armor_rating(c, gd)            # 前提:真的疊滿(護甲 147 + 鐵膚 75 = 222)
    rows = _weak_physical()
    assert len(rows) >= 40, len(rows)
    for t, w, a in rows:
        dm = _damages(t, w, c)
        assert len(dm) >= 15, (t, a["name"], len(dm))                                  # 前提:有打中,不是空轉
        assert min(dm) >= 1, (t, a["name"], min(dm))
    # 補 1 真的在幹活:疊滿時 6 點的毒牙突咬修前每一次都是 0(平均 0.00),現在每一次剛好 1
    dm = _damages("sand_adder", "attack", c, 200)
    assert dm and set(dm) == {1}, (len(dm), sorted(set(dm)))


def test_without_the_stack_nothing_changes():
    """一般的玩家:傷害照舊(補 1 只救「大於 0 卻四捨五入成 0」的那一小撮)—— 毒牙突咬 無甲 4~6、黑檀甲整套約 3~3.5(護甲技能會隨被打次數成長,同一個角色被打越多次越低;不是全被壓成 1)。"""
    plain = build_character(gd, name="素", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    stats.recompute_max_resources(plain, gd, restore_full=True)
    plain.health = plain.max_health = 10 ** 6
    dm = _damages("sand_adder", "attack", plain, 200, effects=[])
    assert dm and 4 <= min(dm) and max(dm) <= 7, (min(dm), max(dm))
    ebony = build_character(gd, name="黑", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    for a in ("ebony_cuirass", "ebony_helmet", "ebony_gauntlets", "ebony_boots"):
        inventory.add_item(ebony, a)
        inventory.equip_armor(ebony, gd, a)
    stats.recompute_equipment(ebony, gd)
    stats.recompute_max_resources(ebony, gd, restore_full=True)
    ebony.health = ebony.max_health = 10 ** 6
    dm = _damages("sand_adder", "attack", ebony, 200, effects=[])
    assert dm and min(dm) >= 2 and 2.5 < sum(dm) / len(dm) < 3.6, (min(dm), sum(dm) / len(dm))


# --- 2 範圍:元素不補 ------------------------------------------------------------------------
def test_elemental_hits_are_outside_the_floor():
    """結界吃掉一段後剩下的零頭(< 0.5)四捨五入成 0 是設計,不補成 1;元素完全免疫的 0 也不補。"""
    c = build_character(gd, name="素", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.health = c.max_health = 10 ** 6

    def fire_hit(ward_mag):
        foe = combat.spawn_creature(gd, "bandit", RNG(1))
        atk = dict(foe.attacks[0], element="fire", damage=20)
        atk.pop("on_hit", None)
        c.active_effects[:] = [{"kind": "ward", "magnitude": ward_mag, "turns": 5}] if ward_mag else []
        c.health = c.max_health
        return combat.resolve_attack(foe, c, gd, _Always(0), attack=atk)

    full = fire_hit(0)["damage"]
    assert full >= 5, full                                                              # 前提:這一擊本來有幾點傷害
    assert fire_hit(full - 0.3)["damage"] == 0                                          # 結界吃到只剩 0.3 → 0,不補成 1
    arg = build_character(gd, name="阿", sex="male", race="argonian", birthsign="warrior", class_id="warrior")
    stats.recompute_max_resources(arg, gd, restore_full=True)
    arg.health = arg.max_health = 10 ** 6
    foe = combat.spawn_creature(gd, "jungle_toad", RNG(1))
    r = combat.resolve_attack(foe, arg, gd, _Always(0), attack=foe.attack)             # 毒蛙的毒液噴吐 = 整筆毒元素;毒抗 100 → 0
    assert r["hit"] and r["damage"] == 0, r["damage"]


# --- 2 範圍:怪被打不補 ----------------------------------------------------------------------
def test_monsters_hit_by_the_player_keep_their_designed_resist():
    """怪的物抗是設計出來的減傷(R127 / R128):物抗 99 的怪被弱擊打中可以是 0 —— 刻意的邊界。要對稱(玩家的命中對怪也至少 1)是新決定。"""
    c = build_character(gd, name="拳", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    c.weapon = "fists"
    stats.recompute_max_resources(c, gd, restore_full=True)
    got = []
    for resist in (0, 99):
        dm = []
        for i in range(40):
            foe = combat.spawn_creature(gd, "giant_rat", RNG(1))
            foe.resist = dict(foe.resist, physical=resist)
            foe.armor_rating = 0
            foe.health = foe.max_health = 10 ** 6
            r = combat.resolve_attack(c, foe, gd, _Always(i))
            if r["hit"]:
                dm.append(r["damage"])
        got.append(dm)
    assert got[0] and min(got[0]) >= 1, got[0][:5]                                      # 前提:沒物抗時這一拳有傷害
    assert got[1] and set(got[1]) == {0}, sorted(set(got[1]))                           # 物抗 99:一次都是 0,不被補成 1


# --- 2 範圍:防守者不是玩家(同伴 / 召喚物被怪打)不補 ----------------------------------------
def test_creatures_hit_by_monsters_are_outside_the_floor():
    """對抗審查 F2:閘改成「攻擊者非玩家」(同伴 / 召喚物被怪物理命中也補)的突變原本存活 —— 怪打怪(防守者是物抗 99 的生物)可以是 0,不補成 1。"""
    got = []
    for resist in (0, 99):
        dm = []
        for i in range(40):
            att = combat.spawn_creature(gd, "bandit", RNG(1))
            dfd = combat.spawn_creature(gd, "giant_rat", RNG(1))
            dfd.resist = dict(dfd.resist, physical=resist)
            dfd.armor_rating = 0
            dfd.health = dfd.max_health = 10 ** 6
            r = combat.resolve_attack(att, dfd, gd, _Always(i), attack=att.attacks[0])
            if r["hit"]:
                dm.append(r["damage"])
        got.append(dm)
    assert got[0] and min(got[0]) >= 1, got[0][:5]                                      # 前提:沒物抗時這一擊有傷害
    assert got[1] and set(got[1]) == {0}, sorted(set(got[1]))                           # 物抗 99:一次都是 0,不被補成 1


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
