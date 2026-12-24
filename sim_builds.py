"""各 build「完全體」對各 SOLO BOSS 的勝率模擬(非測試;手動跑:PYTHONPATH=. python3 sim_builds.py)。

並行:816 格(48 首領 × 17 構築)× 300 場,按「格」開行程池(`cell_rates`,最多 16 行程;約 2~3 分鐘,原循序版約 35 分鐘);
每場種子固定(`RNG(seed)` / `RNG(seed * 9 + 1)`)→ 每格結果與行程分配無關,輸出與循序版逐位元組同(`tests/test_sim_builds_parallel.py` 守衛)。

對標 sim_assassin.py 的方法論,但橫跨多個 build。每場 1v1:玩家 build vs solo boss(spawn_creature,
raw·只 ±15% HP 變異·不縮放),回合制直到一方死或逾時。每回合忠實鏡像 run_battle 的維護:
  - 玩家行動(per-build policy:偷襲/施法/攻擊;麻痺/恐懼則跳過 = is_incapacitated)
  - boss 反擊(choose_attack 多攻擊曲目)
  - 回合末:意志回魔 + tick_effects(雙方)+ clamp_resources

⚠ 已知保真度邊界(看數字時必記):
  - 此戰鬥模型「無距離/走位」→ 弓手的安全射程不存在(弓手 ≈ 偷襲較弱的近戰);牆/風箏無法表現。
  - per-build policy 是「合理」非「完美」:法師選最佳元素 + 低血治療;戰士純輸出不格擋(最大 DPS);
    刺客低血隱遁(同 sim_assassin)。
  - **刻意排除**:戴德拉誓福 + 玩家自附魔武器/防具(會一致拉高所有 build 的勝率;此處量「近完全體」相對強弱)。
  - 純輔助(聖騎/治療)與純龜(大盾)build 不入列:傷害太低 → 必逾時,非「勝率」問題。
"""
import os
from multiprocessing import Pool

from tesrpg.gamedata import get_gamedata
from tesrpg.creation import build_character
from tesrpg.systems import combat, magic, stats, inventory, mastery, race_ability
from tesrpg.synth import enchant_armor_id
from tesrpg import formulas
from tesrpg.rng import RNG

gd = get_gamedata()

# --- 通用構築工具 -------------------------------------------------------
def _equip_set(c, material, pieces=("helmet", "cuirass", "gauntlets", "boots")):
    for slot in pieces:
        iid = f"{material}_{slot}"
        if iid in gd.armor:
            inventory.add_item(c, iid, 1)
            inventory.equip_armor(c, gd, iid)


def _choices(c, choices):
    for nid, oid in choices.items():
        try:
            mastery.choose(c, gd, nid, oid)
        except Exception:
            pass


# --- 各 build 完全體 -----------------------------------------------------
def make_assassin():
    c = build_character(gd, name="刺", sex="male", race="khajiit", birthsign="shadow", class_id="assassin")
    c.skills.update(sneak=100, blade=100, acrobatics=100, alchemy=60, scout=100, light_armor=100)
    c.attributes.update(agility=100, speed=100, endurance=85, strength=60, luck=60)
    c.weapon = "glass_dagger"
    inventory.add_item(c, "glass_dagger", 2); inventory.equip_offhand(c, gd, "glass_dagger")
    c.weapon_temper = {"glass_dagger": 6}
    c.factions["dark_brotherhood"] = 6
    _equip_set(c, "leather")
    _choices(c, {"sneak_100": "shadowblade", "blade_100": "savage", "sneak_75": "relentless_shadow",   # R242:shadowblade = 割喉戰技(sim 政策不使用 → 偷襲傷害與皆不選相同;原 ×1.2 已移除)
                 "acrobatics_75": "evasion", "sneak_50": "deathmark", "smithing_75": "master_temper"})
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def make_archer():
    c = build_character(gd, name="弓", sex="male", race="bosmer", birthsign="shadow", class_id="archer")
    c.skills.update(marksman=100, sneak=100, acrobatics=100, scout=75, light_armor=100)
    c.attributes.update(agility=100, speed=100, endurance=85, strength=55)
    c.weapon = "daedric_bow"; inventory.add_item(c, "daedric_bow", 1)
    c.weapon_temper = {"daedric_bow": 6}
    c.factions["dark_brotherhood"] = 6
    _equip_set(c, "glass")
    _choices(c, {"marksman_100": "rapid_shot", "marksman_75": "aimed_shot", "marksman_50": "skirmish_shot",
                 "sneak_100": "shadowstep", "sneak_75": "relentless_shadow", "acrobatics_75": "evasion"})   # R136:penetrator(pen 已被終局物抗廢)→ 連珠箭;R242:弓不留流血 → 割喉用不了,弓手選踏影·潛伏(sim 政策不使用潛伏 → 與「皆不選」同)
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def make_warrior_sword():
    c = build_character(gd, name="劍", sex="male", race="orsimer", birthsign="warrior", class_id="warrior")
    c.skills.update(blade=100, heavy_armor=100, block=100, smithing=100, athletics=75)
    c.attributes.update(strength=100, endurance=100, agility=65)
    c.weapon = "daedric_sword"; inventory.add_item(c, "daedric_sword", 1)
    c.weapon_temper = {"daedric_sword": 6}
    _equip_set(c, "daedric")
    inventory.add_item(c, "daedric_shield", 1); inventory.equip_armor(c, gd, "daedric_shield")
    _choices(c, {"blade_100": "savage", "block_100": "perfect_block", "heavy_armor_100": "ironhide",
                 "heavy_armor_50": "armor_reflect", "smithing_75": "master_temper"})
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def make_warrior_2h():
    c = build_character(gd, name="斧", sex="male", race="orsimer", birthsign="warrior", class_id="warrior")
    c.skills.update(blunt=100, heavy_armor=100, smithing=100, athletics=75)
    c.attributes.update(strength=100, endurance=100, agility=60)
    c.weapon = "daedric_battleaxe"; inventory.add_item(c, "daedric_battleaxe", 1)
    c.weapon_temper = {"daedric_battleaxe": 6}
    _equip_set(c, "daedric")
    _choices(c, {"blunt_100": "sunder", "heavy_armor_100": "ironhide", "heavy_armor_75": "bulwark",
                 "smithing_75": "master_temper"})
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def make_monk(h100=None):
    """徒手「失衡」流(R##):純拳腳,連擊堆疊敵失衡層 → ramp 放大徒手傷害 + 門檻踉蹌/滿頂罕見真擊倒。
    無偷襲/無附魔/無淬鍊(徒手劣勢由 ramp + 里程碑補)→ 對標 warrior_1H/2H 的近戰下界。
    R193:h100 = hand_to_hand_100 的選擇(None=皆不選的基準線·"transcend_fist"=崩勁釋放·"iron_shirt"=鐵布衫)。
    舊版預設選 transcend_fist(+10% 傷害);R193 起該節點改主動戰技,monk 基準線改為「100 階皆不選」(誠實對照)。"""
    c = build_character(gd, name="僧", sex="male", race="khajiit", birthsign="warrior", class_id="warrior")
    c.skills.update(hand_to_hand=100, light_armor=100, acrobatics=100, athletics=75, block=50)
    c.attributes.update(strength=100, agility=90, speed=80, endurance=100)
    c.weapon = "fists"
    _equip_set(c, "leather")     # 輕甲(失衡是徒手獨餵軸·與護甲無關;輕甲給閃避、貼 monk 身份)
    picks = {"hand_to_hand_75": "iron_fists", "hand_to_hand_50": "grapple"}   # grapple = 失衡加速(R240:每擊 +1 層)
    if h100:
        picks["hand_to_hand_100"] = h100
    _choices(c, picks)
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


_MAGE_DMG = ["thunderbolt", "incinerate", "absolute_zero", "ice_spike",   # 終極/高級(R74)
             "lightning_bolt", "fireball", "ignite", "frostbite", "sparks", "flames"]


def make_mage():
    c = build_character(gd, name="法", sex="male", race="altmer", birthsign="mage", class_id="mage")
    c.skills.update(destruction=100, restoration=100, alteration=100, mysticism=100, conjuration=100, alchemy=75)
    c.attributes.update(intelligence=100, willpower=100, endurance=70)
    c.spells = _MAGE_DMG + ["close_wounds", "heal", "stoneflesh"]
    _equip_set(c, "archmage", pieces=("hood", "robe", "gloves", "slippers"))   # archmage 件名非 helmet/cuirass…
    _choices(c, {"destruction_100": "overload", "destruction_75": "efficient_destruction"})
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def make_arcanist():
    """秘術非元素魔法傷害法師(R119):mysticism 100 主攻,只放 magic 傷害線(arcane_bolt/blast/nova)。
    驗『一致性/破抗』身份 —— 傷害只吃通用 magic 抗性(永不被單一元素抗性歸零),但 mag 低於毀滅同階
    + 達貢 magic50 → 達貢 800 offense 牆仍守;對 fused/元素大法師(毀滅全被牆死)可靠可勝、非 trivial。"""
    c = make_mage()
    c.spells = ["arcane_annihilation", "arcane_blast", "arcane_nova", "arcane_bolt", "close_wounds", "heal", "stoneflesh"]
    c._dmg_pool = ["arcane_annihilation", "arcane_blast", "arcane_nova", "arcane_bolt"]   # R121 終極湮識(mag42+加深秘蝕)入池
    _choices(c, {"mysticism_75": "arcane_focus", "mysticism_50": "ward_focus",
                 "mysticism_100": "arcane_erosion"})   # R120 秘蝕頂點:削魔抗·輔助所有傷害魔法
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def _make_bound_knight(shield: bool):
    """R204 束縛騎士(Fable 構築規劃 + 使用者 2026-11-22 採方案 A):束縛兵刃的「對的構築」—— 刃傷只看**召喚 + 力量**
    (`formulas.attack_damage`:基礎 ×(0.5+召喚/100)×(0.75+力量/160)),智力 / 意志 / 法袍 / 法術威力 / 淬鍊 / 附魔都無效;
    所以走獸人(力量 +10、狂暴)+ 戰士座 + 魔族重甲(法袍 HP 140 / 護甲 3 vs 重甲 HP 260 / 護甲 198)。續航靠恢復 50(治療術)+ 8 瓶藥水。
    shield=False 雙手版(束縛巨劍;**不持盾**——巨劍 / 戰斧為雙手形,R204);shield=True 單手版(束縛長劍 + 盾 + 格擋姿態)。
    節點:召喚 25 死靈感應〔自動〕/ 50 不選(束縛騎士不召喚物;R205 起 50 為咒靈共鳴 vs 戰陣號令,皆不服務束縛兵刃)/ 75 瞬發契印(首道免回合凝刃);重甲 50 重甲反震 / 100 銅皮鐵骨;單手版另 格擋 100 完美格擋。"""
    c = build_character(gd, name="束", sex="male", race="orsimer", birthsign="warrior", class_id="battlemage")
    c.skills.update(conjuration=100, heavy_armor=100, block=100 if shield else 25, athletics=75, alteration=75, restoration=50, acrobatics=45)
    c.attributes.update(strength=100, endurance=100, intelligence=60, willpower=70, agility=60)
    c.spells = ["bound_sword" if shield else "bound_greatsword", "close_wounds", "heal", "stoneflesh", "bound_armor"]
    _equip_set(c, "daedric")
    if shield:
        inventory.add_item(c, "daedric_shield", 1)
        inventory.equip_armor(c, gd, "daedric_shield")
    ch = {"heavy_armor_50": "armor_reflect", "heavy_armor_100": "ironhide", "alteration_75": "stoneflesh",
          "conjuration_75": "conj_efficiency"}
    if shield:
        ch["block_100"] = "perfect_block"
    _choices(c, ch)
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def make_bound_knight():
    return _make_bound_knight(False)


def make_bound_knight_1h():
    return _make_bound_knight(True)


def make_paladin():
    """R132+ 現實派聖騎士(十字軍):恢復系對活人**零魔法輸出** → 真實 paladin 靠**近戰**打活人
    (daedric_sword+重甲+盾·knight 職業 str 主),restoration 100 保留聖光身份(smite 不死/自療/聖化領域)。
    int 僅 40(→restoration 威力 ×1.0 仍有效但魔力受限=真實十字軍);vs 活人 ≈ 戰士 tier,vs 不死更強(smite)。
    這取代舊「純施法」fixture(vs 活人恆 0% 是 fixture 失真,非真實弱 build)。"""
    c = build_character(gd, name="聖", sex="male", race="nord", birthsign="lady", class_id="knight")
    c.skills.update(blade=100, heavy_armor=100, block=100, restoration=100, alteration=75, athletics=75)
    c.attributes.update(strength=90, endurance=100, willpower=80, intelligence=40)
    c.weapon = "daedric_sword"; inventory.add_item(c, "daedric_sword", 1)
    c.weapon_temper = {"daedric_sword": 6}
    c.spells = ["dawn_judgment", "close_wounds", "heal", "minor_heal", "turn_undead", "consecration", "stoneflesh"]
    _equip_set(c, "daedric")
    inventory.add_item(c, "daedric_shield", 1); inventory.equip_armor(c, gd, "daedric_shield")
    _choices(c, {"restoration_50": "holy_zeal", "restoration_75": "sacred_bulwark", "restoration_100": "rally_heal",
                 "blade_100": "savage", "heavy_armor_100": "ironhide", "block_100": "perfect_block"})
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def make_summoner():
    """專精召喚(R105):conjuration 100·其他魔法 25·屬性/裝備比照頂級法師(int/will 100·大法師袍)。
    主力 = 召喚物(坦克魔人吸火力 + 元素 atronach 玻璃大砲),吃 conjuration 威力(_power)成長;
    召喚主本人只放弱破壞術(destruction 25)。用於驗『conj100 召喚師 ≈ 頂級法師·不 trivialize』。"""
    c = build_character(gd, name="召", sex="male", race="altmer", birthsign="mage", class_id="mage")
    c.skills.update(conjuration=100, destruction=25, restoration=25, alteration=25, mysticism=25, alchemy=25)
    c.attributes.update(intelligence=100, willpower=100, endurance=70)
    c.spells = ["conjure_dremora", "conjure_healer", "conjure_flame_atronach", "conjure_frost_atronach",
                "conjure_storm_atronach", "fireball", "flames", "close_wounds", "stoneflesh"]
    _equip_set(c, "archmage", pieces=("hood", "robe", "gloves", "slippers"))
    _choices(c, {"conjuration_100": "lasting_summon"})   # R203b 永契之僕:最先召出的戰鬥型召喚物成為不逾時的契僕(原 R106C 持久召喚 +1 回合)
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def make_necromancer():
    """死靈師(R106C):conjuration 100 + 亡者統御(真·亡者更強)/就地起屍〔舊亡者收集〕·主力 = token 召的骷髏奴僕
    (raise_thrall)+ 強化復生。種子充足 soul_tokens → 隔離『token 稀缺』,測『軍團上限 + 終王牆』本身
    (即使 token 無限,同場真·亡者受 undead_field_cap 夾 → 不得堆軍團越過 dagon 800HP 牆)。"""
    c = build_character(gd, name="靈", sex="male", race="altmer", birthsign="mage", class_id="mage")
    c.skills.update(conjuration=100, destruction=25, restoration=25, alteration=25, mysticism=25, alchemy=25)
    c.attributes.update(intelligence=100, willpower=100, endurance=70)
    c.spells = ["raise_thrall", "reanimate_thrall", "conjure_healer", "fireball", "flames", "close_wounds", "stoneflesh"]
    _equip_set(c, "archmage", pieces=("hood", "robe", "gloves", "slippers"))
    _choices(c, {"conjuration_100": "undead_dominion", "conjuration_75": "soul_harvest"})
    c.soul_tokens = 40   # 種子充足(隔離稀缺;實戰靠打怪+回收積累)
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def make_necromancer_maxed():
    """極致死靈師(R106C):滿升級(護甲/軍團上限5/省魔)——需 ~1500 token 陡增花費(數百擊殺)才達。
    使用者拍板:**可破終王牆但難以推疊到極致**;此 fixture 測「極致」上界(base 版守牆見 make_necromancer)。"""
    c = make_necromancer()
    c.necro_upgrades = {"undead_health": 5, "undead_armor": 5, "undead_cap": 2, "grave_thrift": 2}
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def make_battlemage():
    c = build_character(gd, name="戰法", sex="male", race="altmer", birthsign="mage", class_id="battlemage")
    c.skills.update(blade=100, destruction=100, alteration=75, heavy_armor=75, smithing=75)
    c.attributes.update(strength=85, intelligence=100, willpower=80, endurance=85)
    c.weapon = "daedric_sword"; inventory.add_item(c, "daedric_sword", 1)
    c.weapon_temper = {"daedric_sword": 6}
    c.spells = ["lightning_bolt", "fireball", "flames", "close_wounds"]
    _equip_set(c, "ebony")
    _choices(c, {"blade_100": "savage", "destruction_100": "overload"})
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def make_shield_reflect():
    """盾反坦(R42 反傷流):daedric_sword + 荊棘 daedric 全套(5×5%=25%)+ 重甲反震 + 盾反 shieldwall。
    被物理擊中 → 反彈 ~0.41 攻方 raw(thorns25 + armor_reflect6 + block_reflect10·力竭不計);**反傷物理限定**
    (元素 boss 完全不反=天然剋星)。perfect_block 反擊需主動格擋·此 policy 純攻不格擋故未用(by design 保守)。"""
    c = build_character(gd, name="盾反", sex="male", race="orsimer", birthsign="warrior", class_id="warrior")
    c.skills.update(blade=100, heavy_armor=100, block=100, smithing=100, athletics=75)
    c.attributes.update(strength=85, endurance=100, agility=60)
    c.weapon = "daedric_sword"; inventory.add_item(c, "daedric_sword", 1)
    c.weapon_temper = {"daedric_sword": 6}
    for slot in ("helmet", "cuirass", "gauntlets", "boots", "shield"):   # 荊棘 daedric 5 件(同材質→保套裝 health+60)
        iid = enchant_armor_id(f"daedric_{slot}", "thorns", "x", 5)
        inventory.add_item(c, iid, 1); inventory.equip_armor(c, gd, iid)
    _choices(c, {"block_50": "shieldwall", "heavy_armor_50": "armor_reflect", "block_100": "perfect_block",
                 "heavy_armor_100": "ironhide", "smithing_75": "master_temper"})
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def make_great_shield():
    """雙手重盾坦(R138 掩體):魔族重盾接管攻擊(盾擊 11·block 技·手持武器休眠)+ 荊棘 daedric 4 件
    + 重盾荊棘 —— 完全體=「站著讓打」:姿態常駐(元素掩體 0.70×block + 掩體回氣 +2)+ 反傷磨死來犯者。
    輸出墊底(盾擊≈劍 1/3)→ 拚的是耗不是殺;終王 800 靠 offense 牆天然守(啃不動)。"""
    c = build_character(gd, name="重盾", sex="male", race="orsimer", birthsign="warrior", class_id="warrior")
    c.skills.update(block=100, heavy_armor=100, smithing=100, athletics=75)
    c.attributes.update(strength=85, endurance=100, agility=60)
    c.weapon = "iron_dagger"   # 休眠(重盾接管攻擊)
    for slot in ("helmet", "cuirass", "gauntlets", "boots"):
        iid = enchant_armor_id(f"daedric_{slot}", "thorns", "x", 5)
        inventory.add_item(c, iid, 1); inventory.equip_armor(c, gd, iid)
    sid = enchant_armor_id("daedric_great_shield", "thorns", "x", 5)
    inventory.add_item(c, sid, 1); inventory.equip_armor(c, gd, sid)
    _choices(c, {"block_50": "shield_bash", "block_75": "shield_break", "block_100": "perfect_block",
                 "heavy_armor_50": "armor_reflect", "heavy_armor_100": "ironhide", "smithing_75": "master_temper"})
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


# 法師三系專精(各鎖單一元素 → 火 DoT / 冰凍麻控場 / 電感電 ramp 三身份分明;取代單一 greedy 法師)。
# 政策 `_mage_act` 讀 char._dmg_pool(缺省回 _MAGE_DMG)→ 各元素法師只挑自系最佳法術。
_MAGE_ELEMENTS = {
    "mage_fire":  ["incinerate", "fireball", "ignite", "flames", "fire_storm"],   # R134 修 fixture 漏列 AoE(1v1 EV 選不到 → 行為不變;爪牙成群時 AoE 分支用)
    "mage_frost": ["absolute_zero", "ice_spike", "frostbite", "frost_nova"],
    "mage_shock": ["thunderbolt", "lightning_bolt", "sparks", "chain_lightning"],
}


def _make_element_mage(pool):
    def mk():
        c = make_mage()
        c.spells = list(pool) + ["close_wounds", "heal", "stoneflesh"]
        c._dmg_pool = pool
        return c
    return mk


BUILDS = {"assassin": make_assassin, "archer": make_archer, "warrior_1H": make_warrior_sword,
          "warrior_2H": make_warrior_2h, "monk": make_monk,
          "monk_release": lambda: make_monk("transcend_fist"),    # R193 崩勁釋放(釋放政策 _release_act)
          "monk_shirt": lambda: make_monk("iron_shirt"),          # R193 鐵布衫(子提交 2 前=+12 護甲舊數值·之後=體力化傷)
          "shield_reflect": make_shield_reflect,
          "great_shield": make_great_shield,
          "bound_knight": make_bound_knight,           # R204 束縛騎士·雙手(束縛巨劍·無盾)
          "bound_knight_1h": make_bound_knight_1h,     # R204 束縛騎士·單手(束縛長劍 + 盾 + 格擋姿態)
          "mage_fire": _make_element_mage(_MAGE_ELEMENTS["mage_fire"]),
          "mage_frost": _make_element_mage(_MAGE_ELEMENTS["mage_frost"]),
          "mage_shock": _make_element_mage(_MAGE_ELEMENTS["mage_shock"]),
          "arcanist": make_arcanist,
          "paladin": make_paladin,
          "battlemage": make_battlemage}

# --- 現實派「完全體」:learn-by-doing 附帶技能(見 memory「combat-sim-must-model-complete-realistic-builds」)---
# 把核心技能練到 100 的過程中(數百場戰鬥),角色被打會練護甲、閃過會練雜技、旅行練運動、自療練恢復。
# 值取自進程數學中位估計(progression workflow A2:被攻擊者附帶 acro ~45、法袍 light_armor ~60、
# athletics ~45、恢復 ~40)。核心已含者不覆蓋(取 max)。monk 已核心含 acro/light/athletics/block。
_INCIDENTAL = {
    "assassin":       {"athletics": 45},
    "archer":         {"athletics": 45, "blade": 40},
    "warrior_1H":     {"acrobatics": 45},
    "warrior_2H":     {"acrobatics": 45},
    "shield_reflect": {"acrobatics": 45},
    "great_shield":   {"acrobatics": 45},
    "mage_fire":      {"light_armor": 60, "acrobatics": 45, "athletics": 45},
    "mage_frost":     {"light_armor": 60, "acrobatics": 45, "athletics": 45},
    "mage_shock":     {"light_armor": 60, "acrobatics": 45, "athletics": 45},
    "arcanist":       {"light_armor": 60, "acrobatics": 45, "athletics": 45},
    "paladin":        {"acrobatics": 45},   # 現實派十字軍穿重甲(heavy_armor 核心)→ 附帶只補閃避
    "battlemage":     {"acrobatics": 45, "athletics": 45, "restoration": 45},
}
_ARMOR_TEMPER_BUILDS = {"warrior_1H", "warrior_2H", "shield_reflect", "great_shield", "battlemage", "paladin",
                        "bound_knight", "bound_knight_1h"}


def _apply_realistic(name, c):
    """在核心構築上疊加 learn-by-doing 會練到的附帶技能 + 護甲淬鍊平價(裝備)。"""
    for sk, val in _INCIDENTAL.get(name, {}).items():
        c.skills[sk] = max(c.skills.get(sk, 0), val)
    if name in _ARMOR_TEMPER_BUILDS:                     # 護甲淬鍊(與已模型化的武器淬鍊平價)
        for iid in c.equipped.values():
            if iid and (gd.item(iid) or {}).get("armor_rating"):
                c.armor_temper[iid] = 6
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


BUILDS = {name: (lambda mk=mk, nm=name: _apply_realistic(nm, mk()))
          for name, mk in BUILDS.items()}

# --- per-build 戰鬥 policy ----------------------------------------------
def _regen(c):
    mr = formulas.magicka_regen_combat(c.attr("willpower"))
    mr *= race_ability.magicka_regen_factor(c, gd)   # R61 高精靈 ×1.5(對齊 main.py:1214;修審查:sim 原漏此因子低估 5 個 Altmer 法師 fixture 魔力)
    if mr and c.birthsign != "atronach" and c.magicka < c.max_magicka:
        c.magicka = min(c.max_magicka, c.magicka + mr)
    br = combat.bunker_fatigue_regen(c, gd)   # R138 重盾掩體回氣(對齊 main.py 回合末;非重盾/非姿態 → 0 = byte-identical)
    if br and c.fatigue < c.max_fatigue:
        c.fatigue = min(c.max_fatigue, c.fatigue + br)


def _mage_act(c, boss, rng, st):
    # 開場先上石肌護盾(物理減傷;maxed 法師會預 buff)
    if not st.get("buffed") and magic.can_cast(c, gd, "stoneflesh"):
        st["buffed"] = True
        free = combat.quick_ward_ready(c, gd, "stoneflesh")   # R215 變化 75 瞬發護體(與 main 同一個閘):開場護盾免耗回合 → 同回合照常行動
        res = magic.cast(c, gd, "stoneflesh", rng)
        if free and res.get("ok", True):
            combat.quick_ward_spend(c)
        else:
            return
    # 低血治療(撐得起就治)
    if c.health < c.max_health * 0.35:
        for h in ("close_wounds", "heal"):
            if magic.can_cast(c, gd, h):
                magic.cast(c, gd, h, rng); return
    enemies_list = st.get("enemies") or [boss]           # R134:含召喚爪牙(單王=[boss] 行為不變)
    # R134 爪牙成群(≥3 敵)→ 優先 AoE 清場(法師的群戰身份;1v1 恆跳過 → byte-identical)
    if len([e for e in enemies_list if combat.is_alive(e)]) >= 3:
        for sid in getattr(c, "_dmg_pool", _MAGE_DMG):
            if "all" in gd.spells[sid]["effect"].get("kind", "") and magic.can_cast(c, gd, sid):
                magic.cast(c, gd, sid, rng, target=boss, enemies=enemies_list, battle={"allies": []}); return
    # 選對目標最佳元素的可負擔傷害法術(magnitude×(1−resist));專精法師只挑自系池(_dmg_pool)
    best, best_ev = None, -1
    for sid in getattr(c, "_dmg_pool", _MAGE_DMG):
        if not magic.can_cast(c, gd, sid):
            continue
        eff = gd.spells[sid]["effect"]; el = eff.get("element"); mag = eff.get("magnitude", 0)
        res = boss.resist.get(el, 0) if hasattr(boss, "resist") else 0
        ev = mag * (1 - res / 100.0)
        if ev > best_ev:
            best, best_ev = sid, ev
    if best:
        magic.cast(c, gd, best, rng, target=boss, enemies=enemies_list, battle={"allies": []})
    else:                                   # 空藍 → 杖近戰(微傷)
        combat.player_attack_cost(c, gd); combat.resolve_attack(c, boss, gd, rng)


def cast_self_heal(c, spell_id, rng, foes, damage_mult=1.0):
    """對自己施一道直接治療;R249「聖療·振作」:補回夠多 → 立刻反擊(與 main.run_battle 共用同一組判定與出手;沒選 → 只是施法、零額外 rng)。"""
    before = c.health
    res = magic.cast(c, gd, spell_id, rng)
    if res.get("ok") and combat.heal_rally_ready(c, c, c.health - before, gd):
        combat.heal_rally_strike(c, c, foes, gd, rng, damage_mult=damage_mult)
    return res


def _paladin_act(c, boss, rng, st):
    # R123 聖騎士反死靈:維持聖化領域 → 低血自療 → 對不死 smite/radiant、對活物只能平砍(恢復系無魔法攻活物)。
    # ⚠ 這套打法偏弱(每三回合補一次聖化、不舉盾、不帶藥)→ 對終王量出 0% 是打法造成的;會玩的聖騎士要看 sim_resto.py(R249)。
    if not any(e.get("kind") == "consecration" and e.get("turns", 0) > 0 for e in c.active_effects) \
            and magic.can_cast(c, gd, "consecration"):
        magic.cast(c, gd, "consecration", rng); return
    if c.health < c.max_health * 0.35:                       # 低血自療(target=None → 自療,非 smite)
        for h in ("close_wounds", "heal"):
            if magic.can_cast(c, gd, h):
                cast_self_heal(c, h, rng, st.get("enemies") or [boss]); return
    if magic._is_undead(boss, gd):                           # 對不死:終極破曉之光(治+焚)優先,否則 smite
        enemies_list = st.get("enemies") or [boss]           # R134:radiant 灼燒全體不死(含爪牙;單王行為不變)
        if magic.can_cast(c, gd, "dawn_judgment"):
            magic.cast(c, gd, "dawn_judgment", rng, enemies=enemies_list, battle={"allies": []}); return
        for s in ("close_wounds", "heal", "minor_heal"):
            if magic.can_cast(c, gd, s):
                magic.cast(c, gd, s, rng, target=boss, enemies=enemies_list); return   # 治療指向不死 → 灼燒
    if _reckless_swing(c, boss, rng, st):                                       # R191 搏命連斬(paladin 選 savage)
        return
    combat.player_attack_cost(c, gd); combat.resolve_attack(c, boss, gd, rng)   # 對活物:恢復系無魔攻 → 平砍


_BM_DMG = ["lightning_bolt", "fireball", "flames"]


def _battlemage_act(c, boss, rng, st):
    if c.health < c.max_health * 0.35 and magic.can_cast(c, gd, "close_wounds"):
        magic.cast(c, gd, "close_wounds", rng); return
    # 選 boss 最佳元素法術,**含威力係數 power_factor**(修審查:原只用 base magnitude 低估 37%);
    # 只在「該元素核彈 ≥ 一記 daedric_sword 揮擊」時才放,否則近戰更划算(resist-aware)。
    pf = (0.7 + c.skill("destruction") / 150.0) * formulas.intelligence_spell_potency(c.attr("intelligence"))
    best, best_dmg = None, 0.0
    for sid in _BM_DMG:
        if not magic.can_cast(c, gd, sid):
            continue
        eff = gd.spells[sid]["effect"]
        d = eff.get("magnitude", 0) * pf * (1 - boss.resist.get(eff.get("element"), 0) / 100.0)
        if d > best_dmg:
            best, best_dmg = sid, d
    if best and best_dmg >= 45:                       # 強元素核彈(否則 daedric_sword 近戰更划算)
        magic.cast(c, gd, best, rng, target=boss, enemies=[boss], battle={"allies": []}); return
    if _reckless_swing(c, boss, rng, st):                                       # R191 搏命連斬(battlemage 選 savage)
        return
    combat.player_attack_cost(c, gd); combat.resolve_attack(c, boss, gd, rng)


# R126 戰鬥中用藥模型(fidelity):近戰/潛行 build 帶治療藥水,低血喝(耗一回合=不攻擊)。
# 反映遊戲新現實(近戰終於有中場續戰)→ 平衡工具不再低估近戰硬 boss 存活。法系另有治療術不靠藥。
_MELEE_POT_BUILDS = {"warrior_1H", "warrior_2H", "monk", "monk_release", "monk_shirt", "assassin", "archer",
                     "shield_reflect", "great_shield", "bound_knight", "bound_knight_1h"}
_COMBAT_POTIONS = 8   # 帶去硬仗的治療藥水疊(healing_potion·回50·固定不放大)


# R191 搏命連斬「熟練」政策(blade_100 savage 已改成主動戰技;量測政策取自使用者拍板的設計階段 smart2):
#   收頭(一刀不夠、兩刀夠)→ 用;目標被恐懼/麻痺(無還擊)→ 用,但長戰留體力底;
#   場上有「打得很痛」的強敵(粗估一擊 > 15% 血)→ 其餘一律省(長戰保體力);否則人多(≥3)且目標打不痛 → 趁早用(留 15% 體力底)。
# 未選 savage / 武器不符 / 體力不足 → combat.reckless_ready 假 → 回 False(零 rng、既有構築逐位元組不變)。
# 群戰規模與終王牆的守衛見 sim_reckless.py(本檔只有 solo 單敵+爪牙)。
RECKLESS_RESERVE = 0.15            # 一般用法的體力底(佔最大體力比例)
RECKLESS_HELPLESS_RESERVE = 0.55   # 目標失能窗口的體力底(長戰別貪用,否則燒光體力 → 命中 −25%/閃避減半)
RECKLESS_PAIN = 0.15               # 「打得很痛」門檻:敵人一擊粗估 > 此比例的最大血
RECKLESS_CROWD = 3                 # 人多門檻:場上存活敵人 ≥ 此數才趁早用


def _est_hit(c, tgt):
    """玩家對 tgt 一記普通命中的期望傷害(骰 1.0;玩家由戰報即可得知的量級)。"""
    wpn_dmg, wpn_skill, sid = combat._weapon_profile(c, gd)
    wmod = mastery.weapon_mod(c, gd, sid)
    raw = formulas.attack_damage(wpn_dmg, wpn_skill, combat._strength(c), 1.0, 1.0) * (1 + wmod.get("power", 0.0))
    off = inventory.dual_wield_bonus_damage(c, gd)
    if off:
        raw += formulas.attack_damage(off, wpn_skill, combat._strength(c), 1.0, 1.0)
    if combat.has_guard_stance(c) and c.fatigue > 0:
        raw *= formulas.GUARD_STANCE_DAMAGE_TAX
    wdef = gd.item(c.weapon)
    pen = min(0.85, formulas.archetype_armor_pen(wdef.get("archetype")) + wmod.get("pen", 0))
    dmg = formulas.damage_after_armor(raw, combat._armor_rating(tgt, gd), pen)
    dmg *= formulas.resist_multiplier({"physical": magic.entity_resist(tgt, gd).get("physical", 0)}, "physical")
    return dmg


def _est_foe_hit(c, foe):
    """foe 打中玩家一記的粗估傷害(基礎招;物理吃甲、元素不吃甲=保守高估)。玩家由戰報可得的量級。"""
    atk = foe.attack
    raw = formulas.attack_damage(atk.get("damage", 0), atk.get("skill", 50), combat._strength(foe), 1.0, 1.0)
    if atk.get("element"):
        return raw
    return formulas.damage_after_armor(raw, combat._armor_rating(c, gd), 0.0)


def _want_reckless(c, tgt, st):
    if not combat.reckless_ready(c, gd) or not hasattr(tgt, "attack"):
        return False                                             # 連斬的還擊走怪物招式表;sim_duel 的 Character 對手不適用(怪物恆有 attack)
    spec = combat.reckless_spec(c, gd)
    alive = st.get("enemies") or [tgt]
    one = _est_hit(c, tgt)
    two = one * (1 + spec["factor"])
    if tgt.health > one * 0.85 and tgt.health <= two * 0.9:      # 收頭:一刀不夠、兩刀夠
        return True
    after = c.fatigue - spec["fatigue"]
    if magic.is_incapacitated(tgt):                              # 失能窗口:免還擊,但長戰要留體力
        return after >= RECKLESS_HELPLESS_RESERVE * c.max_fatigue
    if max(_est_foe_hit(c, e) for e in alive) > c.max_health * RECKLESS_PAIN:
        return False                                             # 有打得很痛的強敵 → 其餘省著(長戰保體力)
    return len(alive) >= RECKLESS_CROWD and after >= RECKLESS_RESERVE * c.max_fatigue


def _reckless_swing(c, tgt, rng, st, damage_mult=1.0):
    """政策要用就出搏命連斬並回 True;否則 False(呼叫端照舊普攻)。偷襲先機在手時呼叫端不該呼叫(連斬不吃偷襲)。"""
    if not _want_reckless(c, tgt, st):
        return False
    for _ in combat.reckless_flurry(c, tgt, gd, rng, damage_mult=damage_mult):
        pass
    return True


def _drink_if_low(c):
    if c.health < c.max_health * 0.40 and inventory.count_item(c, "healing_potion") > 0:
        inventory.use_item(c, gd, "healing_potion")   # 耗一回合(不攻擊),鏡像 run_battle item 分支
        return True
    return False


def _melee_sneak_act(c, boss, rng, st):
    """刺客/弓手:低血喝藥(R126)→ 低血隱遁(重置偷襲),否則偷襲/攻擊。
    弓手不再每發都 aimed(原 bug:aimed 是偶發特殊動作非常駐 buff → 高估弓手);此處走純武器攻擊
    + 偷襲 + 隱遁(保守基準;偶發 aimed 蓄力會再添爆發,刻意不模型化以免高估)。"""
    if _drink_if_low(c):
        st["skip_boss"] = False; return
    if c.health < c.max_health * 0.45 and combat.can_vanish(c, gd) \
            and combat.try_vanish(c, 1, st["vanish"], rng, gd):
        # 保真:隱遁耗體力 + R71 隱遁不再無敵(對任何敵都不跳過攻擊)→ 純重置偷襲、照常挨打
        st["vanish"] += 1; combat.player_vanish_cost(c, gd); st["opening"] = True
        st["skip_boss"] = False; return
    if not st["opening"] and _reckless_swing(c, boss, rng, st):   # R191 搏命連斬(偷襲先機在手時不用:連斬不吃偷襲)
        return                                                    # 戰技是獨立動作,不接 R136 連珠箭追加
    combat.player_attack_cost(c, gd)
    _ev = combat.resolve_attack(c, boss, gd, rng, sneak_attack=st["opening"])
    st["opening"] = False
    # R136 連珠箭(marksman_100 rapid_shot):持弓**命中後**機率追加一箭(普通擊 sneak=False·鏡像 main.py)。
    # 🔴 assassin 無 marksman 里程碑 → xs=0 → 不擲 rng → byte-identical。
    if _ev.get("hit") and combat.is_alive(boss):
        xs = mastery.weapon_mod(c, gd, "marksman").get("extra_shot", 0.0) \
            if gd.item(c.weapon).get("archetype") == "bow" else 0.0
        if xs and rng.chance(xs):
            combat.resolve_attack(c, boss, gd, rng, sneak_attack=False)


WINDUP_RUSH_HITS = 8      # 蓄力政策:首領剩這麼多下以內就不理爪牙、直接打王(掃 5 / 8 / 12 取最好的)


def _blunt100_swing(c, tgt, rng, st, damage_mult=1.0):
    """R245 鈍器 100 的出手政策(兩側互斥;沒選 / 手上不是鈍器 → False、零 rng)。回是否已用掉這回合。
    橫掃:有兩名以上敵人就掃。蓄力重擊:首領撐不了幾下就直接打王(殺王爪牙即散),血厚的先清到只剩一隻爪牙;
    目標撐得過兩下普攻才值得舉。"""
    foes = [e for e in (st.get("enemies") or [tgt]) if combat.is_alive(e)]
    if combat.sweep_ready(c, foes, gd):
        for _ in combat.sweep_strike(c, tgt, foes, gd, rng, damage_mult=damage_mult):
            pass
        return True
    if not combat.windup_spec(c, gd):
        return False
    boss = next((e for e in foes if combat._is_solo(e, gd)), None)
    mark = boss if boss is not None and (len(foes) <= 2 or boss.health <= WINDUP_RUSH_HITS * _est_hit(c, boss)) else tgt
    if combat.is_winding(c, gd):
        combat.windup_strike(c, boss or tgt, gd, rng, damage_mult=damage_mult)
        return True
    if (mark is boss or len(foes) == 1) and mark.health > 2 * _est_hit(c, mark) and combat.windup_raise(c, gd):
        return True
    combat.player_attack_cost(c, gd)
    combat.resolve_attack(c, mark, gd, rng, damage_factor=damage_mult() if callable(damage_mult) else damage_mult)
    return True


def _attack_act(c, boss, rng, st):
    if _drink_if_low(c):   # R126 戰鬥中用藥(耗一回合)
        return
    # R137 格擋姿態(w1H/shield_reflect·st["use_stance"] 由 fight() 依 build 設):立姿態耗一回合,
    # 之後攻擊 ×TAX、來襲吃姿態卸力(resolve_attack 內自動套)。非盾 build 無旗標 → 行為不變。
    if st.get("use_stance") and not combat.has_guard_stance(c):
        c.active_effects.append({"kind": "guard_stance", "turns": combat.PERSISTENT_TURNS}); return   # R188 對齊 main
    tax = lambda: (formulas.GUARD_STANCE_DAMAGE_TAX                    # 耗體後才求姿態稅,同 main
                   if combat.has_guard_stance(c) and c.fatigue > 0 else 1.0)
    if _reckless_swing(c, boss, rng, st, damage_mult=tax):             # R191 搏命連斬
        return
    if _blunt100_swing(c, boss, rng, st, damage_mult=tax):             # R245 橫掃 / 蓄力重擊
        return
    combat.player_attack_cost(c, gd)
    combat.resolve_attack(c, boss, gd, rng, damage_factor=tax())


def _bound_knight_act(c, boss, rng, st):
    """R204 束縛騎士政策:血 <40% 先喝藥(耗一回合)→ close_wounds → 束縛兵刃失效就重施(束縛法術屬召喚系 → 回 "summon" 讓瞬發契印可免費施放;
    sim_conj_sides 的 player_phase 讀這個回傳)→ 單手版立格擋姿態(同 _attack_act)→ 其餘揮砍(姿態稅同 main)。"""
    if _drink_if_low(c):
        return None
    if c.health < c.max_health * 0.40 and magic.can_cast(c, gd, "close_wounds"):
        magic.cast(c, gd, "close_wounds", rng)
        return None
    spell = next(s for s in ("bound_sword", "bound_mace", "bound_axe", "bound_greatsword") if s in c.spells)   # 夾具擁有的那一把束縛兵刃
    if not any(e.get("kind") == "bound_weapon" and e.get("turns", 0) > 0 for e in c.active_effects) and magic.can_cast(c, gd, spell):
        magic.cast(c, gd, spell, rng, battle={"allies": []})
        return "summon"
    if st.get("use_stance") and not combat.has_guard_stance(c):
        c.active_effects.append({"kind": "guard_stance", "turns": combat.PERSISTENT_TURNS})
        return None
    combat.player_attack_cost(c, gd)
    combat.resolve_attack(c, boss, gd, rng,
                          damage_factor=(formulas.GUARD_STANCE_DAMAGE_TAX
                                         if combat.has_guard_stance(c) and c.fatigue > 0 else 1.0))
    return None


RELEASE_AT = 5   # R193 崩勁釋放政策:目標失衡達此層數就釋放。層數只會是 0/5/8(擒拿手每擊+5·滿層 8)→ 門檻 5 在
                 # 滿層 25% 擊倒清層「之前」釋放(sim_monk n=500:5 層 魔人×5 勝率 62% ≥ 8 層 61%,回合 14.0 < 14.6)
                 # 〔R239 註記:R239 起釋放那一擊也踉蹌 / 擊倒,上列量測是舊規則下的;新規則下 8 層才放在連戰較省體力
                 #  (評估期探針,連戰 HARD〔40 瓶體力藥〕:5 層 18% 對 8 層 53%),canonical 門檻維持 5、不重掃〔2026-12-04 使用者裁示〕→ sim 輸出可比)〕
                 # 〔R240 註記:疊層改固定制後(無擒拿手每擊 1 層、擒拿手每擊 2 層)層數為 0/2/4/6/8,門檻 5 等價於 6 層;R240 評估量測 6 層最佳(魔人×5 48%;門檻 4 = 不選 33%、門檻 8 = 34%;n=300)〕


def _release_act(c, boss, rng, st):
    """R193 徒手崩勁釋放政策:目標失衡層 ≥ RELEASE_AT 且 release_ready → 釋放(耗體+重擊+命中清層);否則普攻。
    與 main 同一個閘(combat.release_strike 內部走 release_ready);monk 不用格擋姿態,故無姿態稅。"""
    if _drink_if_low(c):
        return
    if magic.offbalance_stacks(boss) >= RELEASE_AT and combat.release_strike(c, boss, gd, rng) is not None:
        return
    combat.player_attack_cost(c, gd)
    combat.resolve_attack(c, boss, gd, rng)


_POLICY = {"bound_knight": _bound_knight_act, "bound_knight_1h": _bound_knight_act,
           "assassin": _melee_sneak_act, "archer": _melee_sneak_act,
           "warrior_1H": _attack_act, "warrior_2H": _attack_act, "monk": _attack_act,
           "monk_release": _release_act, "monk_shirt": _attack_act,
           "shield_reflect": _attack_act, "great_shield": _attack_act,
           "mage_fire": _mage_act, "mage_frost": _mage_act, "mage_shock": _mage_act,
           "arcanist": _mage_act,
           "paladin": _paladin_act,
           "battlemage": _battlemage_act}


_STANCE_BUILDS = {"warrior_1H", "great_shield", "bound_knight_1h"}   # R137/R138 格擋姿態 canonical policy(重盾=掩體常駐)。
# shield_reflect:設計上**相容**常駐姿態(不減命中 → 荊棘照觸發=使用者要求),但實測其續戰
# 姿態 17% < 不姿態 35%(輸出稅拖慢殺速 → 藥水經濟惡化)→ 理性 canonical policy 不常駐;
# 玩家仍可自選(對重物理 boss 情境有利)。


def fight(build_name, boss_id, seed, max_rounds=80):
    c = BUILDS[build_name]()
    if build_name in _MELEE_POT_BUILDS:                 # R126:近戰/潛行帶治療藥水疊(中場續戰)
        inventory.add_item(c, "healing_potion", _COMBAT_POTIONS)
    boss = combat.spawn_creature(gd, boss_id, RNG(seed * 9 + 1))
    foes = [boss]                                       # R134:boss+召喚爪牙(無召喚譜的王恆 [boss] → byte-identical)
    rng = RNG(seed)
    act = _POLICY[build_name]
    st = {"opening": True, "vanish": 0, "aimed": build_name == "archer", "skip_boss": False,
          "use_stance": build_name in _STANCE_BUILDS}   # R137
    for _ in range(max_rounds):
        if not combat.is_alive(boss):
            return "win"                                # R134 殺王=爪牙潰散 → 殺王即勝(對齊 run_battle scatter)
        if c.health <= 0:
            return "dead"
        st["skip_boss"] = False
        alive = [e for e in foes if combat.is_alive(e)]
        st["enemies"] = alive                           # 供法系 policy 的 AoE 目標清單(單王=[boss] 行為不變)
        tgt = min(alive, key=lambda e: e.health)        # 集火最低血=先清爪牙(單王時 tgt=boss,行為不變)
        if not magic.is_incapacitated(c):        # 麻痺/恐懼 → 跳過玩家行動
            act(c, tgt, rng, st)
        if not combat.is_alive(boss):
            return "win"
        # boss 召喚或反擊(R134 try_boss_summon=單一決策點·無譜在任何 rng 消耗前回 None → byte-identical;
        # 隱遁成功則撲空;麻痺/恐懼則跳過 = 鏡像 run_battle 敵階段 is_incapacitated 閘)。
        # R137 姿態=純減傷:在 resolve_attack 內自動套(_guard_stance_factor)→ 敵方側零改動。
        if not st["skip_boss"] and c.health > 0 and not magic.is_incapacitated(boss):
            if combat.try_boss_summon(boss, foes, gd, rng) is None:
                _atk = combat.choose_attack(boss, rng, c)
                _ev = combat.resolve_attack(boss, c, gd, rng, attack=_atk)
                combat.misdirect_redirect(c, boss, foes, gd, rng, _ev, _atk)   # R187 借風騰挪(沒選者零 rng)
        for a in foes[1:]:                              # R134 爪牙攻擊(嘲諷招對敵方退回基礎單招)
            if combat.is_alive(a) and c.health > 0 and not magic.is_incapacitated(a):
                _atk = combat.choose_enemy_attack(a, rng, c)
                _ev = combat.resolve_attack(a, c, gd, rng, attack=_atk)
                combat.misdirect_redirect(c, a, foes, gd, rng, _ev, _atk)      # R187 借風騰挪(爪牙攻擊同樣可被轉向)
        # R137 格擋姿態無回合上繳(代價=攻擊稅·鏡像 run_battle)
        _regen(c)
        magic.tick_effects(c, gd)
        for e in foes:
            if combat.is_alive(e):
                magic.tick_effects(e, gd)
        stats.clamp_resources(c)
    return "win" if not combat.is_alive(boss) else "timeout"


def winrate(build_name, boss_id, n=300):
    return sum(fight(build_name, boss_id, s) == "win" for s in range(n)) / n


def _cell(args):
    """一格(構築 × 首領)的勝率。模組層函式 → 行程池可序列化。"""
    name, boss_id, n = args
    return winrate(name, boss_id, n)


def cell_rates(cells, workers=None):
    """依序回傳每格 (構築, 首領, n) 的勝率;輸出順序 = 輸入順序,使呼叫端可邊算邊印(`imap` 保序)。
    workers=1 → 不開行程池、同進程循序(除錯 / 與並行版對照);預設 min(16, CPU 數)。
    正確性前提:每場種子固定、角色與怪都現生 → 每格結果與行程分配無關(`tests/test_sim_builds_parallel.py` 逐格對照循序版)。"""
    workers = workers or max(1, min(16, os.cpu_count() or 1))
    if workers == 1:
        yield from (_cell(c) for c in cells)
        return
    with Pool(workers) as pool:
        yield from pool.imap(_cell, cells, chunksize=1)


if __name__ == "__main__":
    solo = [bid for bid, b in gd.bestiary.items() if b.get("solo")]
    solo.sort(key=lambda b: gd.bestiary[b].get("max_health", 0))

    print("== 構築驗證(各 build 完全體的衍生數值)==")
    for name, mk in BUILDS.items():
        c = mk()
        print(f"  {name:11} HP {c.max_health:4}  MP {c.max_magicka:4}  FAT {c.max_fatigue:4}  "
              f"str{c.attr('strength')} agi{c.attr('agility')} int{c.attr('intelligence')}  weapon={c.weapon}")

    names = list(BUILDS)
    print("\n== 勝率矩陣(完全體 1v1·n=300·數字=擊殺 boss 的比率)==")
    print(f"  {'BOSS (HP·型)':28} " + " ".join(f"{n:>10}" for n in names))
    rates = cell_rates([(n, bid, 300) for bid in solo for n in names])       # 列優先、保序:一列的格子依序取出
    for bid in solo:
        b = gd.bestiary[bid]
        el = b.get("attack", {}).get("element") or "phys"
        tag = f"{bid}({b.get('max_health')}·{el})"
        row = " ".join(f"{next(rates):>9.0%} " for _ in names)
        print(f"  {tag:28} {row}")
