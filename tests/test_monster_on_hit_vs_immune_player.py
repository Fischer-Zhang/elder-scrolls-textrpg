"""怪物招式附帶狀態 × 完全免疫的玩家(2026-12-10;F3「元素免疫不掛附帶狀態」的鏡像;修正記錄不編 R 號)。

緣起:F3(2026-12-09)只管「玩家方的施加點」(法術 / 刃 / 附魔 / 共鳴 / 召喚物 / 塗毒打向敵人)。反過來,怪物招式的 `on_hit`(→ 玩家本人)沒管:
火抗 100 的玩家被「炎爆衝擊」打,傷害 0 卻照樣踉蹌、被「灼炎詛咒」削弱;冰抗 100 被冰系招式凍麻;阿爾戈尼亞人(天生毒抗 100)被毒牙咬了照樣掛上毒 DoT;
魔抗 100 的玩家被凝視 / 咒 / 尖嘯照樣掛上恐懼 / 削弱 / 踉蹌 / 麻痺。實測 250 筆 on_hit 中 118 筆的元素是火 / 冰 / 雷 / 毒 / 魔法
(DoT 73 筆掛上也每回合 0 傷害、只是狀態列雜訊;其餘 45 筆是真損失:削弱 17、恐懼 15、踉蹌 7、凍麻 5、麻痺 1)。
免疫的難度因元素而異:阿爾戈尼亞毒抗 100 是種族天生;黑暗精靈火抗 75 + 一個來源(烈焰之主 +60 / 十字軍護心 +50);諾德冰抗 50 要再補 50 點(單件抗元素附魔至多
12 / 18、藥水至多約 22 …至少 3 個來源);魔抗層靠任務神器 —— 救主之皮 50 + 靈破者 45(或十字軍聖壁 30,再加布萊頓 25)兩件就破百,火 / 冰 / 雷 / 魔法全免。
決定(使用者 2026-12-10「做,照你的建議」;同日對抗審查後「納入,順便改 R65」追加魔法類):怪物招式的元素(on_hit 自帶的、沒有就取這一招的)玩家完全免疫 →
該招的 on_hit 不掛。玩家認火 / 冰 / 雷 / 毒 / 魔法(魔抗 ≥ 100);**沒有元素的招**(踉蹌 / 懼意 / 蛛網)、出血、物理不在此閘 —— 第 7 項把它釘住。
魔法類最初不納入(理由「魔抗 100 幾乎做不到」),對抗審查查證該前提不成立(兩件神器就破百;現況下 1,946 次擊中有 526 次掛上狀態、傷害全 0),使用者改為納入。
共用 `combat._on_hit_nullified`(玩家與敵人 / 盟友共用,敵人那邊仍是 `magic.element_immune` 的一般判準,F3 的測試守著)。
〔2026-12-10 對抗審查後續:上面的 250 / 118 / 45 / 73 是只掃 `attacks` 陣列的口徑;掃描現已改用 `_bestiary_attacks.all_attacks`(加上 25 隻單招怪與 11 隻
不同的後備單招:on_hit 261 條、元素 + on_hit 116 條、81 隻怪),各項守衛涵蓋的招式隨之增加。〕
守衛:
  1 前提不空轉(資料驅動:火 / 冰 / 雷 / 毒 / 魔法各有招;「on_hit 自帶元素」與「只有招式元素」兩種來源都有)
  2 承重掃描:全部 118 招 × 對應元素總抗性剛好 100 的玩家 → 零狀態、`status_applied` 空
  3 對照:同一批招打沒抗性的玩家,狀態照掛(沒有過度閘)
  4 門檻:總抗性剛好 99 照掛、剛好 100 免疫(魔法類要扣掉意志的魔抗加成,見 `_player_at`);魔抗層 100 擋火 / 冰 / 雷 / 魔法、擋不了毒(毒不吃魔抗層)
  5 真實來源:阿爾戈尼亞(毒)/ 黑暗精靈 + 烈焰之主(火)/ 諾德 + 50 點裝備抗性(冰);只靠種族的 75 / 50 不夠 → 照掛;
    布萊頓 + 救主之皮 + 十字軍聖壁 = 魔抗 109 → 火 / 冰 / 雷 / 魔法全免、毒不受影響
  6 別的元素不受影響(冰抗 100 擋不了火招;火 / 冰 / 雷 / 毒抗 100 擋不了魔法類;魔抗 100 擋火冰雷魔法但擋不了毒)
  7 魔法類跟著魔抗走(使用者「納入」);範圍釘住:無元素、出血的 on_hit 即使玩家五種元素全免疫仍照掛
  8 突變:閘拿掉 / 恆擋 / 元素來源只讀一邊 / 清單加減元素 → 對應守衛變紅
  9 (對抗審查補)免疫時不擲 on_hit 機率(哨兵機率:免疫者 0 次、對照 1 次);元素優先序(on_hit 自帶 > 招式)用合成招式釘住
    〔資料裡兩者從不衝突,只有合成招式分辨得出〕;敵方 / 盟友判準維持一般式(任何元素,不套玩家清單);物理元素不入閘
    (玩家物抗實際被 R127 夾在 25%,`element_immune` 卻會說免疫)
  10 閘門的判準和實際傷害同一個數:免疫者那一擊傷害 0、只差 1 點(剛好 99)的玩家傷害 ≥ 1
"""
from _bestiary_attacks import all_attacks, live
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, inventory, magic, race_ability, stats

gd = get_gamedata()
ELEMENTS = ("fire", "frost", "shock", "poison", "magic")           # 測試自己的一份:清單被誤改時別跟著一起變
SOFT = ("dot", "weaken", "slow", "benumb", "stagger")              # 一般玩家身上必定掛得上的種類(fear / paralyze 另吃意志抵抗,不納入)


class _Always(RNG):
    def chance(self, p):
        return True


def _on_hit_attacks():
    """(怪物 id, where, 招式 dict, on_hit, 附帶狀態的元素)—— 遊戲會用到的每一招(曲目 + 單招怪 / 後備單招,見 `_bestiary_attacks`),日後新增怪自動納入。
    where = 曲目索引,或字串 "attack"(對抗審查 D2:原版只掃 `attacks` 陣列,漏掉 25 隻只有單招的怪與 11 隻不同的後備單招)。"""
    out = []
    for tid, where, a in all_attacks(gd):
        oh = a.get("on_hit")
        if oh:
            out.append((tid, where, a, oh, oh.get("element") or a.get("element")))
    return out


ALL = _on_hit_attacks()
ELEMENTAL = [x for x in ALL if x[4] in ELEMENTS]


def _player(resist=None, race="imperial", **layers):
    c = build_character(gd, name="免", sex="male", race=race, birthsign="warrior", class_id="warrior")
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.health = c.max_health = 10 ** 6                              # 不被打死:「沒掛上」不會是因為倒下了
    c.equip_resist = dict(resist or {})
    for name, val in layers.items():
        setattr(c, name, val)
    return c


def _player_at(el, total, **kw):
    """`el` 的**總**抗性(種族 / 星座 / 意志的魔抗加成 / 裝備…一切來源加總)剛好 = total 的玩家:先量裸身基底,再用裝備層補差。
    魔法類要這樣算 —— 意志會往 magic 鍵加點(R65),直接塞 {"magic": 99} 實際已經 ≥ 100。"""
    c = _player(**kw)
    bare = magic.entity_resist(c, gd).get(el, 0)
    c.equip_resist = {el: total - bare}
    assert magic.entity_resist(c, gd)[el] == total, (el, total)
    return c


def _hit(tid, idx, c, tries=60):
    """怪物用這一招打玩家直到命中;回傳那一擊的結果(每刀前清空玩家狀態)。"""
    foe = combat.spawn_creature(gd, tid, RNG(1))
    atk = live(foe, idx)
    for i in range(tries):
        c.active_effects[:] = []
        c.health = c.max_health
        r = combat.resolve_attack(foe, c, gd, _Always(i), attack=atk)
        if r["hit"]:
            return r
    raise AssertionError(f"{tid}[{idx}] {tries} 刀都沒命中(測試前提不成立)")


def _lands(item, c):
    """這一招的 on_hit 有沒有掛到玩家身上(狀態種類要對得上)。"""
    tid, idx, atk, oh, _el = item
    r = _hit(tid, idx, c)
    kinds = {e.get("kind") for e in c.active_effects}
    return oh["status"] in kinds, r


# --- 1 前提 ---------------------------------------------------------------------------
def test_the_premise_has_every_element_and_both_element_sources():
    assert len(ELEMENTAL) >= 60, len(ELEMENTAL)
    for el in ELEMENTS:
        assert sum(1 for x in ELEMENTAL if x[4] == el) >= 3, el
    own = [x for x in ELEMENTAL if x[3].get("element")]                         # on_hit 自帶元素(DoT、衰弱 / 凍麻)
    only_atk = [x for x in ELEMENTAL if not x[3].get("element")]                 # 只有招式元素(踉蹌等控場沒有自己的元素欄)
    assert own and only_atk, (len(own), len(only_atk))
    assert any(x[3]["status"] == "dot" and not x[2].get("element") for x in own)     # 毒牙類:招式本身無元素、on_hit 才是毒
    assert any(x[3]["status"] in ("stagger", "weaken") for x in only_atk + own)      # 有真損失的種類


# --- 2 承重掃描:免疫 → 零狀態 ---------------------------------------------------------------
def test_no_elemental_on_hit_lands_on_a_player_fully_immune_to_its_element():
    for item in ELEMENTAL:
        tid, idx, atk, oh, el = item
        c = _player_at(el, 100)
        assert magic.element_immune(c, el, gd), (tid, el)                          # 前提:這個玩家真的免疫
        r = _hit(tid, idx, c)
        assert c.active_effects == [], (tid, atk["name"], el, c.active_effects)    # 零狀態、零餘韻
        assert r["status_applied"] is None, (tid, atk["name"], r["status_applied"])


# --- 3 對照 ---------------------------------------------------------------------------
def test_the_same_attacks_still_land_on_a_player_without_resistance():
    landed = 0
    for item in ELEMENTAL:
        tid, idx, atk, oh, el = item
        if oh["status"] not in SOFT:
            continue
        ok, r = _lands(item, _player())
        assert ok, (tid, atk["name"], oh["status"])
        assert r["status_applied"], (tid, atk["name"])
        landed += 1
    assert landed >= 50, landed


# --- 4 門檻 ---------------------------------------------------------------------------
def test_ninety_nine_still_lands_and_one_hundred_does_not():
    for item in ELEMENTAL:
        tid, idx, atk, oh, el = item
        if oh["status"] not in SOFT:
            continue
        assert _lands(item, _player_at(el, 99))[0], (tid, atk["name"], el, "99")
        assert not _lands(item, _player_at(el, 100))[0], (tid, atk["name"], el, "100")


def test_the_magic_layer_blocks_fire_frost_shock_and_magic_but_not_poison():
    for item in ELEMENTAL:
        tid, idx, atk, oh, el = item
        if oh["status"] not in SOFT:
            continue
        landed = _lands(item, _player({"magic": 100}))[0]
        assert landed == (el == "poison"), (tid, atk["name"], el, landed)         # 毒不吃魔抗層(R131)


# --- 5 真實來源 -----------------------------------------------------------------------
def _of(el):
    return [x for x in ELEMENTAL if x[4] == el and x[3]["status"] in SOFT]


def test_argonians_are_born_immune_to_poison_on_hit():
    c = _player(race="argonian")
    assert magic.element_immune(c, "poison", gd)
    for item in _of("poison"):
        assert not _lands(item, c)[0], (item[0], item[2]["name"])
    assert _lands(_of("frost")[0], c)[0]                                            # 別的元素照常


def test_a_dunmer_needs_the_flame_lords_boon_on_top_of_the_racial_75():
    for item in _of("fire"):
        assert _lands(item, _player(race="dunmer"))[0], (item[0], item[2]["name"])           # 75 不夠
        assert not _lands(item, _player(race="dunmer", dagon_resist={"fire": 60}))[0], (item[0], item[2]["name"])   # 135 → 免疫


def test_a_nord_needs_another_50_points_of_gear_on_top_of_the_racial_50():   # 50 點 = 至少 3 個來源(附魔護甲每件 ≤ 12、飾品 ≤ 18、藥水 ≤ 22、神殿 25)
    for item in _of("frost"):
        assert _lands(item, _player(race="nord"))[0], (item[0], item[2]["name"])             # 50 不夠
        assert not _lands(item, _player({"frost": 50}, race="nord"))[0], (item[0], item[2]["name"])   # +50 → 100


# --- 6 別的元素不受影響 ----------------------------------------------------------------
def test_immunity_to_one_element_does_not_cover_another():
    for src, other in (("frost", "fire"), ("fire", "frost"), ("shock", "poison"), ("poison", "shock"),
                       ("fire", "magic"), ("frost", "magic"), ("shock", "magic"), ("poison", "magic"),
                       ("magic", "poison")):                                      # 魔抗層只蓋火 / 冰 / 雷與魔法;毒不在內
        c = _player_at(src, 100)
        for item in _of(other):
            assert _lands(item, c)[0], (src, other, item[0], item[2]["name"])


# --- 7 魔法類(使用者 2026-12-10「納入」)與範圍釘住 ------------------------------------------------
def test_magic_class_attacks_follow_the_magic_resist():
    items = _of("magic")
    assert len(items) >= 5, len(items)                                              # 削弱 / 踉蹌(軟控);恐懼 / 麻痺另受意志抵抗,不在 SOFT
    for item in items:
        assert _lands(item, _player_at("magic", 99))[0], (item[0], item[2]["name"], "99")
        assert not _lands(item, _player_at("magic", 100))[0], (item[0], item[2]["name"], "100")


def test_attacks_without_an_element_and_bleed_are_outside_the_gate():
    everything = {el: 100 for el in ELEMENTS}
    plain = [x for x in ALL if not x[4] and x[3]["status"] in SOFT]
    bleed = [x for x in ALL if x[4] == "bleed" and x[3]["status"] in SOFT]
    assert plain and bleed
    for item in plain + bleed:
        assert _lands(item, _player(everything))[0], (item[0], item[2]["name"], item[4])   # 五種元素全免疫也一樣掛


# --- 9 對抗審查補(2026-12-10)-----------------------------------------------------------------
SENTINEL = 0.123456                                                # 別處不會出現的機率,用來認出「on_hit 的機率判定」


class _Spy(RNG):
    """一律回 True(同 _Always),並記下每次 chance(p) 的 p。"""

    def __init__(self, seed):
        super().__init__(seed)
        self.rolls = []

    def chance(self, p):
        self.rolls.append(p)
        return True


def _bandit_with(element, on_hit):
    """合成招式:拿強盜的第一招,換掉元素與 on_hit(資料裡 on_hit 元素與招式元素從不衝突,要分辨優先序只能合成)。"""
    foe = combat.spawn_creature(gd, "bandit", RNG(1))
    foe.health = foe.max_health = 10 ** 6
    atk = dict(foe.attacks[0])
    for k in ("infect", "infect_kind", "disease"):
        atk.pop(k, None)
    atk["element"] = element
    atk["on_hit"] = on_hit
    return foe, atk


def _swing_until_hit(foe, atk, c, rng_factory=_Always, tries=60):
    for i in range(tries):
        c.active_effects[:] = []
        c.health = c.max_health
        rng = rng_factory(i)
        r = combat.resolve_attack(foe, c, gd, rng, attack=atk)
        if r["hit"]:
            return r, rng
    raise AssertionError("沒命中(測試前提不成立)")


def _has(c, kind):
    return any(e["kind"] == kind for e in c.active_effects)


def test_an_immune_player_does_not_roll_the_on_hit_chance():
    """「免疫時不擲 on_hit 機率」(combat 註解與 handoff 的宣稱;只改變免疫玩家的 rng 流,非免疫者逐位元組不變)。
    哨兵機率 SENTINEL 只會出現在 on_hit 的機率判定:免疫者 0 次、對照(沒抗性)恰 1 次。"""
    tid, idx, atk, oh, el = next(x for x in ELEMENTAL if x[3]["status"] in SOFT)
    foe = combat.spawn_creature(gd, tid, RNG(1))
    foe.health = foe.max_health = 10 ** 6
    probe = dict(live(foe, idx), on_hit=dict(oh, chance=SENTINEL))
    for c, expected in ((_player_at(el, 100), 0), (_player(), 1)):
        _r, spy = _swing_until_hit(foe, probe, c, _Spy)
        assert spy.rolls.count(SENTINEL) == expected, (expected, spy.rolls)
        assert _has(c, oh["status"]) == (expected == 1), (expected, c.active_effects)   # 哨兵確實就是那次判定


def test_the_status_element_wins_over_the_attack_element():
    on_hit = {"status": "weaken", "element": "frost", "magnitude": 0.25, "turns": 2, "chance": 1.0}
    foe, atk = _bandit_with("fire", on_hit)                       # 招式是火、附帶狀態自帶冰
    for resist, lands in (({"frost": 100}, False), ({"fire": 100}, True)):
        c = _player(resist)
        _swing_until_hit(foe, atk, c)
        assert _has(c, "weaken") == lands, ("on_hit 自帶元素優先", resist, c.active_effects)
    foe, atk = _bandit_with("fire", {"status": "weaken", "magnitude": 0.25, "turns": 2, "chance": 1.0})   # 沒有自帶元素 → 取招式元素
    for resist, lands in (({"fire": 100}, False), ({"frost": 100}, True)):
        c = _player(resist)
        _swing_until_hit(foe, atk, c)
        assert _has(c, "weaken") == lands, ("退而取招式元素", resist, c.active_effects)


def test_the_enemy_side_keeps_the_generic_rule_beyond_the_player_list():
    """敵人 / 盟友防守方:判準是一般的 `magic.element_immune`(任何元素,F3 的既定行為);玩家那邊的五元素清單不套用到敵人身上。
    用 physical 分辨(不在玩家清單內;幽體 / 構造類怪物物抗 100):敵人物抗 100 → 物理招的 on_hit 不掛,沒抗性 → 掛。"""
    summ = combat.spawn_creature(gd, "summoned_atronach", RNG(1))
    summ.summon_turns = 5                                         # R105:召喚物標記 → 打敵人時也施加自己的 on_hit
    atk = dict(summ.attacks[0], element="physical", on_hit={"status": "weaken", "magnitude": 0.25, "turns": 2, "chance": 1.0})
    for resist, lands in (({"physical": 100}, False), ({}, True)):
        foe = combat.spawn_creature(gd, "bandit", RNG(2))
        foe.health = foe.max_health = 10 ** 6
        foe.resist = dict(resist)
        assert magic.element_immune(foe, "physical", gd) == (not lands)
        for i in range(60):
            foe.active_effects[:] = []
            r = combat.resolve_attack(summ, foe, gd, _Always(i), attack=atk)
            if r["hit"]:
                break
        assert r["hit"]
        assert _has(foe, "weaken") == lands, (resist, foe.active_effects)


def test_a_physical_element_attack_is_outside_the_gate_even_at_physical_100():
    """玩家物抗在傷害端另被 R127 夾在 25%;`element_immune` 卻會對 physical 100 說免疫 → 閘不能把 physical 算進來。(資料裡沒有 physical 的 on_hit,只能合成)"""
    foe, atk = _bandit_with("physical", {"status": "stagger", "turns": 1, "chance": 1.0})
    c = _player({"physical": 100})
    assert magic.element_immune(c, "physical", gd)                 # 前提:判斷式本身確實會說免疫
    _swing_until_hit(foe, atk, c)
    assert _has(c, "stagger"), c.active_effects


def test_immune_means_zero_damage_and_one_point_short_means_real_damage():
    """閘門的判準(`element_immune`:係數 ≤ 0)和實際傷害是同一個數:免疫者那一擊傷害 0;只差 1 點(總抗性剛好 99)的玩家傷害 ≥ 1。
    這是「傷害 0 卻照掛狀態」這個缺陷的另一面 —— 閘門不能在傷害 > 0 時擋,也不能在傷害 = 0 的真因是免疫時漏擋。
    只比「招式元素 = 附帶狀態元素」的招(同一個元素既決定傷害也決定狀態);毒牙類(物理刀傷 + 毒 DoT)兩者本來就不同。"""
    n = 0
    for tid, idx, atk, oh, el in ELEMENTAL:
        if atk.get("element") != el or not atk.get("damage"):
            continue        # 毒牙類(招式本身是物理、on_hit 才是毒)的刀傷與毒免疫無關;純控場招(基礎傷害 0)也無從比較
        n += 1
        assert _hit(tid, idx, _player_at(el, 100))["damage"] == 0, (tid, atk["name"], el, "100")
        assert _hit(tid, idx, _player_at(el, 99))["damage"] >= 1, (tid, atk["name"], el, "99")
    assert n >= 60, n


def test_two_quest_artifacts_give_a_breton_full_magic_resist_and_fire_frost_shock_magic_immunity():
    """真實來源(對抗審查 F2 補):魔抗 100 並不難 —— 布萊頓 25 + 救主之皮 50 + 十字軍聖壁 30 = 109 → 火 / 冰 / 雷 / 魔法全免(魔抗層為 0)、毒不受影響。
    (布萊頓龍皮另會吸收:`_Always` 下 100% 吸收、整招沒作用,毒系的狀態也不掛 —— 見 test_monster_on_hit_vs_absorbing_player。
    這裡只驗魔抗層,所以暫時關掉龍皮,免得吸收把「毒不受影響」這個對照蓋掉。)"""
    c = build_character(gd, name="神", sex="male", race="breton", birthsign="warrior", class_id="warrior")
    for iid in ("saviors_hide", "crusaders_ward"):
        inventory.add_item(c, iid, 1)
        assert inventory.equip_armor(c, gd, iid), iid
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.health = c.max_health = 10 ** 6
    assert magic.entity_resist(c, gd)["magic"] >= 100, magic.entity_resist(c, gd)
    old_skin = race_ability.dragonskin_chance
    race_ability.dragonskin_chance = lambda *a, **k: 0.0
    try:
        for item in ELEMENTAL:
            if item[3]["status"] not in SOFT:
                continue
            assert _lands(item, c)[0] == (item[4] == "poison"), (item[0], item[2]["name"], item[4])
    finally:
        race_ability.dragonskin_chance = old_skin


# --- 8 突變 ---------------------------------------------------------------------------
def _swap(obj, name, value, probes):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        for probe in probes:
            probe()
    except AssertionError:                                          # 只認斷言失敗(吞任何例外會讓突變被意外錯誤「抓到」)
        return False
    finally:
        setattr(obj, name, old)
    return True


def test_guards_fail_under_mutation():
    sweep = (test_no_elemental_on_hit_lands_on_a_player_fully_immune_to_its_element,)
    # 閘拿掉(= 修前行為)→ 免疫掃描 / 門檻 / 真實來源 / 魔抗層全要紅
    off = lambda *a, **k: False
    for probe in sweep + (test_ninety_nine_still_lands_and_one_hundred_does_not, test_argonians_are_born_immune_to_poison_on_hit,
                          test_a_dunmer_needs_the_flame_lords_boon_on_top_of_the_racial_75,
                          test_a_nord_needs_another_50_points_of_gear_on_top_of_the_racial_50,
                          test_the_magic_layer_blocks_fire_frost_shock_and_magic_but_not_poison):
        assert not _swap(combat, "_on_hit_nullified", off, (probe,)), ("off", probe.__name__)
    # 恆擋 → 對照 / 6 / 7 要紅
    on = lambda *a, **k: True
    for probe in (test_the_same_attacks_still_land_on_a_player_without_resistance, test_immunity_to_one_element_does_not_cover_another,
                  test_magic_class_attacks_follow_the_magic_resist, test_attacks_without_an_element_and_bleed_are_outside_the_gate):
        assert not _swap(combat, "_on_hit_nullified", on, (probe,)), ("on", probe.__name__)
    # 判斷式本身:不看免疫 / 恆免疫 → 掃描 / 對照要紅
    assert not _swap(magic, "element_immune", lambda *a, **k: False, sweep)
    assert not _swap(magic, "element_immune", lambda *a, **k: True, (test_the_same_attacks_still_land_on_a_player_without_resistance,))
    # 元素來源只讀一邊 → 毒牙(on_hit 才有元素)/ 炎爆衝擊(只有招式元素)各自漏掛
    assert not _swap(combat, "_on_hit_element", lambda atk, oh: atk.get("element"), sweep + (test_argonians_are_born_immune_to_poison_on_hit,))
    assert not _swap(combat, "_on_hit_element", lambda atk, oh: oh.get("element"), sweep)
    # 清單加減元素:少一個 → 該元素漏擋;多「魔法」→ 範圍釘住要紅
    for gone in ELEMENTS:
        narrowed = tuple(e for e in ELEMENTS if e != gone)
        assert not _swap(combat, "_PLAYER_ON_HIT_IMMUNITY_ELEMENTS", narrowed, sweep), ("narrow", gone)
    # (對抗審查補)元素優先序對調 → 優先序測試要紅;清單多 physical → 物理釘住要紅。
    # 「先擲機率再判免疫」「四元素清單也套到敵人身上」改的是呼叫端 / 分支而非可替換的函式,在修改原始碼的副本上驗(見 handoff)。
    assert not _swap(combat, "_on_hit_element", lambda atk, oh: atk.get("element") or oh.get("element"),
                     (test_the_status_element_wins_over_the_attack_element,))
    assert not _swap(combat, "_PLAYER_ON_HIT_IMMUNITY_ELEMENTS", ELEMENTS + ("physical",),
                     (test_a_physical_element_attack_is_outside_the_gate_even_at_physical_100,))


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
