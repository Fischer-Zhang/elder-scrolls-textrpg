"""奧術試煉(R-arcane:終極法術改任務取得 + 三系大法師 + 合體王頂點〔元素大法師〕)回歸測試:
- 終極法術已從所有商店 spell_stock 移除;
- requires_skill 門檻以 base_skill 判定(R21:臨時加成蒙混無效);
- requires_level 門檻;requires_quests 複數前置(合體王需三系試煉皆畢);
- reward.spells 直接授法術(去重);source="arcane" 完成不誤觸公會晉升;
- 四位大法師內容完整(solo、高抗自身元素、硬控節制 ≤0.30/turns1);
- 五位大法師都是有血肉的人(2026-12-11 使用者裁示),名稱 / 描述不再稱「完全體」「三元合體」,也不再寫成「吸收」元素(抗性 70~80 ≠ 免疫),
  織魂大法師的提示不再說「元素」能勝過牠(魔抗層同樣擋元素)。
"""
from tesrpg import formulas
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import boons, combat, magic, quests

_ULTIMATES = ("incinerate", "thunderbolt", "absolute_zero")
_TRIALS = {
    "trial_fire": ("fire_archmage", "pyre_sanctum", "fire", "incinerate"),
    "trial_frost": ("frost_archmage", "rime_sanctum", "frost", "absolute_zero"),
    "trial_shock": ("shock_archmage", "tempest_sanctum", "shock", "thunderbolt"),
    "trial_soul": ("arch_mystic", "soul_sanctum", "magic", "arcane_annihilation"),   # R121 神秘終極試煉:抗魔法師 boss(resist magic≥70)· 湮識真言
}


def _gd_char(level: int = 18, destruction: int = 75):
    gd = get_gamedata()
    c = build_character(gd, name="術", sex="male", race="breton",
                        birthsign="mage", class_id="battlemage")
    c.level = level
    c.skills["destruction"] = destruction
    return gd, c


# --- 商店移除 ----------------------------------------------------------
def test_ultimates_removed_from_all_shops():
    gd = get_gamedata()
    for lid, loc in gd.world["locations"].items():
        for sid in _ULTIMATES:
            assert sid not in loc.get("spell_stock", []), f"{sid} 仍在 {lid} 販售"


def test_ultimates_only_reachable_via_quest_rewards():
    gd = get_gamedata()
    # 三終極唯一取得途徑 = 三條 trial 的 reward.spells
    quest_granted = set()
    for q in gd.quests.values():
        quest_granted |= set(q.get("reward", {}).get("spells", []))
    for sid in _ULTIMATES:
        assert sid in quest_granted, f"{sid} 無任務授予途徑"


# --- requires_skill:以 base_skill 判定(R21)-------------------------
def test_requires_skill_gates_on_base_skill():
    gd, c = _gd_char(level=18, destruction=74)
    assert "trial_fire" not in quests.available_quests(c, gd, "arcane")
    c.skills["destruction"] = 75
    assert "trial_fire" in quests.available_quests(c, gd, "arcane")


def test_requires_skill_ignores_effective_bonus():
    """R21:臨時加成(誓福層)抬高 effective 仍不開放 —— 門檻只認 base_skill。"""
    gd, c = _gd_char(level=18, destruction=70)
    boons.grant(c, gd, "vaermina_nightmare")          # +10 destruction(effective 80)
    assert c.skill("destruction") >= 75 and c.base_skill("destruction") == 70
    assert "trial_fire" not in quests.available_quests(c, gd, "arcane")


# --- requires_level -----------------------------------------------------
def test_requires_level_gate():
    gd, c = _gd_char(level=17, destruction=75)
    assert "trial_fire" not in quests.available_quests(c, gd, "arcane")
    c.level = 18
    assert "trial_fire" in quests.available_quests(c, gd, "arcane")


# --- requires_quests:合體王頂點 ---------------------------------------
def test_capstone_requires_three_trials():
    gd, c = _gd_char()
    avail = quests.available_quests(c, gd, "arcane")
    assert "trial_fused" not in avail
    c.completed_quests = ["trial_fire", "trial_frost"]          # 只兩條 → 仍鎖
    assert "trial_fused" not in quests.available_quests(c, gd, "arcane")
    c.completed_quests = ["trial_fire", "trial_frost", "trial_shock"]
    assert "trial_fused" in quests.available_quests(c, gd, "arcane")


# --- reward.spells:直接授法術 + 去重 ----------------------------------
def test_reward_spells_grants_and_dedups():
    gd, c = _gd_char()
    assert "incinerate" not in c.spells
    quests._complete(c, gd, "trial_fire")
    assert "incinerate" in c.spells
    quests._complete(c, gd, "trial_fire")                      # 再次結算不應重複
    assert c.spells.count("incinerate") == 1


def test_arcane_completion_does_not_promote_guild():
    """source='arcane'、faction=null → _complete 的公會晉升區塊不應觸發。"""
    gd, c = _gd_char()
    c.factions = {"mages_guild": 2}
    quests._complete(c, gd, "trial_shock")
    assert c.factions["mages_guild"] == 2                      # 階級不變


# --- 內容完整性:三系大法師 + 地城 ----------------------------------
def test_archmage_bosses_content_valid():
    gd = get_gamedata()
    for trial, (boss, dungeon, element, spell) in _TRIALS.items():
        assert trial in gd.quests, f"缺任務 {trial}"
        assert spell in gd.spells, f"缺法術 {spell}"
        b = gd.bestiary[boss]
        assert b.get("solo") is True, f"{boss} 應為 solo BOSS"
        assert b["resist"].get(element, 0) >= 70, f"{boss} 應高抗自身元素 {element}"
        d = gd.dungeons[dungeon]
        assert d["boss"]["enemy"] == boss and d["boss"].get("raw") is True
        # 硬控節制(R44):fear/paralyze chance<=0.30、turns<=1
        for atk in [b["attack"]] + b.get("attacks", []):
            oh = atk.get("on_hit") or {}
            if oh.get("status") in ("fear", "paralyze"):
                assert oh.get("chance", 1.0) <= 0.30 and oh.get("turns", 1) <= 1, \
                    f"{boss} 硬控過強:{oh}"


def test_fused_capstone_boss_valid():
    gd = get_gamedata()
    b = gd.bestiary["fused_archmage"]
    assert b.get("solo") is True
    # 三系皆高抗(任何單系終極法術都無法 trivialize),但 HP 明顯低於終王達貢(720)
    for el in ("fire", "frost", "shock"):
        assert b["resist"].get(el, 0) >= 70
    assert b["max_health"] < gd.bestiary["mehrunes_dagon"]["max_health"]
    assert gd.quests["trial_fused"]["requires_quests"] == ["trial_fire", "trial_frost", "trial_shock"]
    assert "spells" not in gd.quests["trial_fused"].get("reward", {})   # 頂點無第 4 法術


# --- 五位大法師:有血肉的人、稱號、描述與機制一致(2026-12-11 使用者裁示) ---------------------
_MAGES = ("arch_mystic", "fire_archmage", "frost_archmage", "shock_archmage", "fused_archmage")


def _mage_texts(gd):
    """所有描述這五位大法師的玩家可見文字:(出處, 文字)。"""
    out = [(f"bestiary/{m}/flavor", gd.bestiary[m]["flavor"]) for m in _MAGES]
    for dungeon in ("soul_sanctum", "pyre_sanctum", "rime_sanctum", "tempest_sanctum", "convergence_sanctum"):
        out.append((f"dungeons/{dungeon}/boss", gd.dungeons[dungeon]["boss"]["desc"]))
        out.append((f"world/{dungeon}", gd.world["locations"][dungeon]["desc"]))
    for trial in ("trial_soul", "trial_fire", "trial_frost", "trial_shock", "trial_fused"):
        q = gd.quests[trial]
        out.append((f"quests/{trial}", q["text"]))
        out += [(f"quests/{trial}/stage{i}", st["text"]) for i, st in enumerate(q["stages"])]
    ach = next(a for a in gd.achievements if a["id"] == "archmage_transcendent")
    out.append(("achievements/archmage_transcendent", ach["desc"]))
    return out


def test_the_five_archmages_are_flesh_and_blood_with_titles_not_complete_forms():
    gd = get_gamedata()
    for m in _MAGES:
        assert not gd.bestiary[m].get("bloodless"), f"{m} 是有血肉的人,不該標無血肉"
    for m in _MAGES:                                            # 織魂 / 焚心 / 絕霜 / 轟雷 / 元素大法師:名稱只用稱號
        name = gd.bestiary[m]["name"]
        assert name.endswith("大法師") and "完全體" not in name and "合體" not in name and "·" not in name, name
    assert [gd.bestiary[m]["name"] for m in _MAGES] == ["織魂大法師", "焚心大法師", "絕霜大法師", "轟雷大法師", "元素大法師"]
    for where, text in _mage_texts(gd):
        for bad in ("完全體", "三元合體"):
            assert bad not in text, (where, bad)


def test_archmage_texts_do_not_claim_absorption_or_being_the_element():
    """四位元素大法師只是高抗(70~80),不是免疫更不會吸收;描述不得寫成吸收 / 本身即元素(那是元素體的設定)。"""
    gd = get_gamedata()
    for where, text in _mage_texts(gd):
        if "soul" in where or "arch_mystic" in where:
            continue
        for bad in ("吸納", "盡數吸入", "匯入", "本身即是", "形同助燃", "毫無作用"):
            assert bad not in text, (where, bad)
    for m, el in (("fire_archmage", "fire"), ("frost_archmage", "frost"), ("shock_archmage", "shock")):
        assert 70 <= gd.bestiary[m]["resist"][el] < 100, m      # 高抗、不免疫:描述才能寫「收效甚微」而不是「無效 / 吸收」


def test_the_soul_archmage_hint_is_steel_only_because_magic_resist_also_blocks_elements():
    """R131 兩層抗性:火 / 冰 / 電 = 元素層 × 魔抗層。織魂大法師魔抗 75 → 元素打在牠身上同樣被削到 ~19%,只有沒有物抗的鋼鐵暢行無阻,
    所以提示(描述 / 地城 / 任務)只能寫鋼鐵,不能再寫「元素與鋼鐵」(2026-12-11 使用者指出)。"""
    gd = get_gamedata()
    foe = combat.spawn_creature(gd, "arch_mystic", RNG(1))
    res = magic.entity_resist(foe, gd)
    for el in ("fire", "frost", "shock", "magic"):
        assert formulas.resist_multiplier(res, el) < 0.3, el
    assert gd.bestiary["arch_mystic"]["resist"].get("physical", 0) == 0          # 鋼鐵不被抗
    for where, text in _mage_texts(gd):
        assert "元素與鋼鐵" not in text and "鋼鐵與元素" not in text, where


def test_the_soul_archmage_minion_is_a_spell_wall_that_steel_breaks():
    """織魂的爪牙「魂縛甲士」(2026-12-11,使用者「E 方案,總 6,魔抗 60」):專剋施法者、鋼鐵幾下就破 ——
    法術(火 / 冰 / 電 / 純魔法)打上去剩 40%(魔抗 60,低於主人的 75:爪牙比主人好打)、物理只減 15%(物抗 15)、HP 70;
    無血肉的空甲、毒免疫;爪牙專用(不進野外池、無戰利品)。穿透率走遊戲自己的公式;描述的說法要對得上數字(現實邏輯優先)。"""
    gd = get_gamedata()
    t = gd.bestiary["soul_bound_armor"]
    assert t["name"] == "魂縛甲士" and t["max_health"] == 70 and t["armor_rating"] == 20
    assert t["resist"] == {"magic": 60, "physical": 15, "poison": 100}
    assert t["resist"]["magic"] < gd.bestiary["arch_mystic"]["resist"]["magic"]               # 魔抗低於主人(75)
    cre = combat.spawn_creature(gd, "soul_bound_armor", RNG(1))
    res = magic.entity_resist(cre, gd)
    for el in ("fire", "frost", "shock", "magic"):
        assert abs(formulas.resist_multiplier(res, el) - 0.40) < 1e-9, el                      # 法術剩 40%
    assert abs(formulas.resist_multiplier(res, "physical") - 0.85) < 1e-9                      # 物理只減 15%
    assert t.get("bloodless") is True                                                          # 空甲,沒有血
    assert t["weight"] == 0 and t["min_level"] >= 99 and not t.get("solo")                     # 爪牙專用:不進野外池
    assert t["loot_gold"] == [0, 0] and t["loot"] == []
    # 力量 / 敏捷 / 速度與招式(評估時量的就是這組;2026-12-11 對抗審查:這些欄位被改掉的變異只有圖鑑新鮮度測試會抓,語意沒測試)
    assert (t["strength"], t["agility"], t["speed"]) == (45, 40, 40)
    assert t["attack"] == {"name": "纏魂劍擊", "damage": 17, "skill": 62}
    assert [(a["name"], a["damage"], a["skill"], a["weight"]) for a in t["attacks"]] == [("纏魂劍擊", 17, 62, 3), ("縛魂重擊", 21, 62, 2)]
    assert not t["attacks"][0].get("on_hit") and not any(a.get("element") for a in t["attacks"])   # 兩招都是物理
    assert t["attacks"][1]["on_hit"] == {"status": "stagger", "turns": 1, "chance": 0.3}           # 重擊 30% 踉蹌 1 回合
    assert not t.get("undead") and not t.get("mindless")        # 沒標不死 / 無心智:聖光不剋、恐懼 / 安撫對牠有效(使用者看過的規格)
    assert gd.bestiary["arch_mystic"]["summon"]["id"] == "soul_bound_armor"
    # 描述的說法對得上數字:「大半法術滑開」= 魔抗過半;「擋不住鋼鐵」= 物抗低
    assert "大半法術" in t["flavor"] and t["resist"]["magic"] > 50
    assert "鋼鐵" in t["flavor"] and t["resist"]["physical"] < 25
    assert "完全體" not in t["flavor"] and "完全體" not in t["name"]


def test_the_archmage_achievement_names_the_trial_that_actually_ends_with_that_boss():
    """成就「淩越大法師」(擊敗元素大法師)的描述要寫對試煉名(2026-12-11 統一成就描述:原本寫「神秘終極試煉」,那是 R121 織魂試煉的舊稱;
    擊敗元素大法師的是「三元歸一試煉」)。從資料推,不寫死名字:成就擊敗的首領 → 守著牠的地城 → 以清空該地城為關卡的奧術試煉 → 任務名須出現在成就描述裡,
    日後改任務名或描述不同步就會紅。"""
    gd = get_gamedata()
    ach = next(a for a in gd.achievements if a["id"] == "archmage_transcendent")
    boss = ach["cond"]["creature"]
    sanctums = [d for d, v in gd.dungeons.items() if v.get("boss", {}).get("enemy") == boss]
    assert sanctums, "前提:該首領守著某座地城"
    trials = [q for q in gd.quests.values()
              if q.get("source") == "arcane"
              and any(s.get("objective", {}).get("type") == "clear_dungeon" and s["objective"].get("dungeon") in sanctums
                      for s in q.get("stages", []))]
    assert len(trials) == 1, [q["name"] for q in trials]
    assert trials[0]["name"] in ach["desc"], (trials[0]["name"], ach["desc"])
    assert "神秘終極試煉" not in ach["desc"]


# --- 分散發起點:地點 arcane_trials 標籤配對任務 arcane_site(各省法師城) ----------
_SITES = {"fire": "blacklight", "frost": "winterhold", "shock": "gideon", "fused": "imperial_city",
          "soul": "sadrith_mora", "true_dagon": "skingrad"}   # R121 神秘試煉;R127 真身試煉(史金格拉德)


def test_arcane_site_tags_pair_quest_and_location():
    gd = get_gamedata()
    w = gd.world["locations"]
    assert gd.quests["trial_fire"]["arcane_site"] == "fire"
    assert gd.quests["trial_frost"]["arcane_site"] == "frost"
    assert gd.quests["trial_shock"]["arcane_site"] == "shock"
    assert gd.quests["trial_fused"]["arcane_site"] == "fused"
    assert gd.quests["trial_soul"]["arcane_site"] == "soul"
    assert gd.quests["trial_true_dagon"]["arcane_site"] == "true_dagon"   # R127 真身試煉
    for site, city in _SITES.items():
        assert w[city].get("arcane_trials") == site, f"{city} 應掛 arcane_trials={site}"
        assert "mages_guild" in w[city].get("services", []), f"{city} 需有法師公會發起點"
    # 僅這四座掛旗(無孤兒標籤)
    assert {k for k, v in w.items() if v.get("arcane_trials")} == set(_SITES.values())


def test_per_site_pickup_filters_correctly():
    """模擬 action_arcane_trials 的地點配對:每座引路人只給該系試煉,頂點僅在帝都且需三系皆畢。"""
    gd, c = _gd_char()

    def at_site(site):
        return [q for q in quests.available_quests(c, gd, "arcane")
                if gd.quests[q].get("arcane_site") == site]
    assert at_site("fire") == ["trial_fire"]
    assert at_site("frost") == ["trial_frost"]
    assert at_site("shock") == ["trial_shock"]
    assert at_site("fused") == []                       # 未完成三系 → 帝都頂點未現
    c.completed_quests = ["trial_fire", "trial_frost", "trial_shock"]
    assert at_site("fused") == ["trial_fused"]
    assert at_site("fire") == []                        # 已完成 → 該系不再現(is_done 過濾)


# --- 大法師通悟誓福:+10% 法術威力層(R78b·法師公會 mg5 改授) ----------------
def test_archmage_insight_boon_raises_spell_power():
    gd, c = _gd_char()
    c.equipped = {}; c.weapon = "iron_dagger"        # 中性化裝備:set/staff 威力層歸 0,孤立誓福層
    before = magic._power(c, gd, "destruction")
    boons.grant(c, gd, "archmage_insight")
    assert abs(c.boon_spell_power - 0.10) < 1e-9
    after = magic._power(c, gd, "destruction")
    # 誓福層與套裝/法杖相加(此處皆 0)→ _power 應整體 ×1.10
    assert abs(after - before * 1.10) < 1e-6, (before, after)
    # 🔴 不寫 base、不碰技能
    assert c.base_skill("destruction") == c.skill("destruction")


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
