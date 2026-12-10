"""元素附帶狀態 × 元素免疫目標(2026-12-09 邏輯怪異第二輪 F3;修正記錄不編 R 號;2026-12-08 電免疫修法的同族)。

緣起:冰傷法術的凍麻、焰 / 冰 / 雷刃的 rider、burn / chill / jolt 附魔、火系 DoT 在施加附帶狀態時完全不看目標對該元素的抗性。
實測戰報:「霜寒命中冰魂,造成 0 點魔法傷害(完全免疫)! 冰魂被凍麻,命中下降(2 回合)!」;雷刃 / 雷附魔對雷暴元素 / 鬼火 /
瓦瑪蘇照樣踉蹌(雷附魔還燒魔力);冰附魔對冰魂減輸出;火系 DoT 掛在烈焰元素 / 矮人百夫長身上(傷害 0,但寫「陷入火焰侵蝕」)。
凍麻降命中、踉蹌讓敵人不動、削弱降輸出,都是真數值;且控場會留餘韻(R190),看破 / 獵手之眼這類讀狀態的加成也會對免疫目標成立。
決定(使用者 2026-12-09「F3 選 A、含 DoT、不含衝擊餘波」+ 顧問建議):對某元素完全免疫(傷害係數 ≤ 0)→ 該元素的附帶狀態一律不掛,
共用判斷式 `magic.element_immune`,用在所有施加點:單體 / 全體 damage_status、焰冰雷刃 rider(DoT / 凍麻 / 踉蹌)、burn / chill / jolt 附魔(DoT / 削弱 / 燒魔 / 踉蹌)。
**刻意不含**里程碑「衝擊餘波」(destruction_100 `impact`:毀滅法術命中 35% 踉蹌,依學派、非元素附帶)—— 第 9 項測試把「免疫目標仍會被它踉蹌」釘住,
日後若要納入須同時改這支測試(是使用者的決定,不是遺漏)。
守衛:
  1 前提不空轉  2 判斷式語意(免疫 / 部分抗性 / 弱點 / 魔抗層 / 傳入 mult / 非元素)
  3 單體法術 × 免疫:零傷害、零狀態、零餘韻、戰報不含狀態句;對一般目標與部分抗性目標照掛(迴歸)
  4 全體法術逐敵判定  5 三種刃 rider × 免疫  6 三種附魔 × 免疫(含燒魔 / 削弱 / 踉蹌)
  7 承重掃描:全怪物 × 全帶狀態法術,免疫 ⇒ 不新增任何效果  8 突變(判斷式失效)下 3~7 會紅
  9 衝擊餘波對免疫目標照舊(釘住使用者決定)
  10 (對抗審查補)共鳴一擊的 DoT、召喚物 on_hit(→ 敵人)也受閘;判定用的是「秘蝕降抗後的 mult」
     〔怪物 → 玩家本人的 on_hit 原先照舊,2026-12-10 起也受閘 —— 見 tests/test_monster_on_hit_vs_immune_player.py;本檔留的是「沒有完全免疫者照掛」的對照〕
"""
from tesrpg import formulas, synth
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.models import Creature
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import combat, inventory, magic, mastery, stats

gd = get_gamedata()
ELEMENTS = ("fire", "frost", "shock")

# 資料取得,不寫死 id:日後新增免疫怪自動納入
IMMUNE = {el: sorted(t for t, b in gd.bestiary.items() if b.get("resist", {}).get(el, 0) >= 100) for el in ELEMENTS}
STATUS_SPELLS = sorted(s for s, v in gd.spells.items() if v["effect"].get("kind") in ("damage_status", "damage_status_all"))
SINGLE_STATUS = sorted(s for s in STATUS_SPELLS if gd.spells[s]["effect"]["kind"] == "damage_status")
AOE_STATUS = sorted(s for s in STATUS_SPELLS if gd.spells[s]["effect"]["kind"] == "damage_status_all")
NORMAL = "bandit"                                   # 無任何元素抗性的對照目標


def _caster(skill=80):
    c = build_character(gd, name="t", sex="male", race="altmer", birthsign="mage", class_id="mage")
    c.skills.update(destruction=skill)
    c.spells = list(gd.spells)
    c.magicka = c.max_magicka = 10 ** 6
    c.fatigue = c.max_fatigue = 10 ** 6
    return c


def _foe(tid):
    f = combat.spawn_creature(gd, tid, RNG(7))
    f.health = f.max_health = 10 ** 6                # 高血:不被打死 → 「沒掛狀態」不會是因為死了
    return f


def _refill(c):
    c.active_effects[:] = []
    c.magicka = c.max_magicka
    c.fatigue = c.max_fatigue


def _cast(c, sid, foe, seed=5):
    return magic.cast(c, gd, sid, RNG(seed), target=foe, battle={"allies": []}, enemies=[foe], corpses=[foe], state=None)


def _element_of(sid):
    return gd.spells[sid]["effect"].get("element", "magic")


def _custom(**resist):
    """自訂抗性的靶(測部分抗性 / 弱點 / 魔抗層)。"""
    return Creature(template_id="t", name="靶", strength=40, agility=40, speed=40, max_health=10 ** 6, health=10 ** 6,
                    armor_rating=0, attack={"name": "揮擊", "damage": 10, "skill": 50}, resist=dict(resist))


# --- 1 前提 ---------------------------------------------------------------------------
def test_fixtures_are_not_vacuous():
    for el in ELEMENTS:
        assert IMMUNE[el], el                         # 每個元素都有免疫怪(冰魂 / 雷暴元素 / 烈焰元素 …)
    assert SINGLE_STATUS and AOE_STATUS               # 單體(霜寒 / 燒灼 …)與全體(寒霜爆)都有帶狀態的法術
    assert {_element_of(s) for s in STATUS_SPELLS} >= {"fire", "frost"}
    wild = [t for el in ELEMENTS for t in IMMUNE[el] if gd.bestiary[t]["weight"] > 0 and gd.bestiary[t]["min_level"] < 99]
    assert wild                                       # 野外就撞得到(否則玩家碰不到這個矛盾)


# --- 2 判斷式 -------------------------------------------------------------------------
def test_element_immune_semantics():
    ice = _foe(IMMUNE["frost"][0])
    assert magic.element_immune(ice, "frost", gd) is True
    assert magic.element_immune(ice, "fire", gd) is False          # 冰魂怕火,不是火免疫
    assert magic.element_immune(_foe(NORMAL), "frost", gd) is False
    assert magic.element_immune(ice, None, gd) is False and magic.element_immune(ice, "", gd) is False   # 非元素效果不受影響
    assert magic.element_immune(_custom(frost=90), "frost", gd) is False       # 部分抗性 ≠ 免疫(照掛)
    assert magic.element_immune(_custom(frost=100), "frost", gd) is True
    assert magic.element_immune(_custom(fire=-50), "fire", gd) is False        # 弱點
    assert magic.element_immune(_custom(magic=100), "fire", gd) is True        # 魔抗層 100 → 係數 0(R131 兩層相乘)= 與傷害同一個結論
    assert magic.element_immune(_custom(), "fire", gd, mult=0.0) is True and magic.element_immune(_custom(fire=100), "fire", gd, mult=0.5) is False   # 傳入的 mult 優先(與實際傷害同一個數)


# --- 3 單體法術 -----------------------------------------------------------------------
def test_single_target_status_spells_apply_nothing_to_an_immune_target():
    c, checked = _caster(), 0
    for sid in SINGLE_STATUS:
        el = _element_of(sid)
        for tid in IMMUNE.get(el, []):
            _refill(c)
            foe = _foe(tid)
            r = _cast(c, sid, foe)
            checked += 1
            verb = magic._status_verb(gd.spells[sid]["effect"]["status"])
            assert r["damage"] == 0 and foe.health == foe.max_health, (sid, tid)
            assert foe.active_effects == [], (sid, tid, foe.active_effects)          # 零狀態、零餘韻
            assert "完全免疫" in r["message"] and verb not in r["message"], r["message"]
    assert checked >= 4


def test_single_target_status_spells_still_apply_to_normal_and_partially_resistant_targets():
    c = _caster()
    for sid in SINGLE_STATUS:
        el = _element_of(sid)
        for foe in (_foe(NORMAL), _custom(**{el: 90})):
            _refill(c)
            r = _cast(c, sid, foe)
            st = gd.spells[sid]["effect"]["status"]["status"]
            assert r["damage"] > 0, (sid, r["message"])
            assert any(e["kind"] == st for e in foe.active_effects), (sid, foe.active_effects)
            assert magic._status_verb(gd.spells[sid]["effect"]["status"]) in r["message"], r["message"]


# --- 4 全體法術 -----------------------------------------------------------------------
def test_area_status_spell_decides_per_enemy():
    c = _caster()
    for sid in AOE_STATUS:
        el = _element_of(sid)
        immune, normal = _foe(IMMUNE[el][0]), _foe(NORMAL)
        _refill(c)
        magic.cast(c, gd, sid, RNG(5), target=None, battle={"allies": []}, enemies=[immune, normal], corpses=[], state=None)
        st = gd.spells[sid]["effect"]["status"]["status"]
        assert immune.active_effects == [], (sid, immune.active_effects)
        assert any(e["kind"] == st for e in normal.active_effects), (sid, normal.active_effects)


# --- 5 刃 rider -----------------------------------------------------------------------
IMBUES = sorted((s, v["effect"]["element"]) for s, v in gd.spells.items() if v["effect"].get("kind") == "weapon_imbue")


def _swordsman():
    c = build_character(gd, name="t", sex="male", race="nord", birthsign="warrior", class_id="warrior")
    c.skills.update(blade=100, block=60)
    c.attributes.update(strength=100, agility=100)
    c.spells = list(gd.spells)
    inventory.add_item(c, "steel_sword", 1)
    inventory.equip_weapon(c, gd, "steel_sword")
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.magicka = c.max_magicka = 10 ** 6              # 重算「之後」再灌滿(重算會把上限改回屬性推導值,魔力幾下就空 → 刃術施不出來 = 測試空轉)
    c.fatigue = c.max_fatigue = 10 ** 6
    return c


def _swing_many(c, foe, n=60, imbue=None):
    """連砍 n 次(每次補滿血、必要時重上刃術),回傳 n 次累積出現過的效果簽名集合。"""
    st = GameState(player=c, time=GameTime(), rng=RNG(3))
    seen = set()
    for t in range(n):
        foe.health = foe.max_health
        if imbue:
            c.active_effects[:] = []
            c.magicka = c.max_magicka
            r = magic.cast(c, gd, imbue, RNG(t), target=None, battle={"allies": []}, enemies=[foe], corpses=[], state=st)
            assert r["ok"] and any(e.get("kind") == "weapon_imbue" for e in c.active_effects), r   # 刃術確實上身(防空轉)
        c.fatigue = c.max_fatigue
        combat.resolve_attack(c, foe, gd, RNG(500 + t))
        for e in foe.active_effects:
            seen.add((e.get("kind"), e.get("element"), e.get("source")))
    return seen


def test_blade_riders_skip_immune_defenders_but_still_land_on_others():
    assert len(IMBUES) == 3
    for sid, el in IMBUES:
        c = _swordsman()
        for tid in IMMUNE[el]:
            assert _swing_many(c, _foe(tid), imbue=sid) == set(), (sid, tid)           # 免疫:一個狀態 / 餘韻都沒有
        seen = _swing_many(c, _foe(NORMAL), imbue=sid)
        rider = gd.spells[sid]["effect"]["rider"]["status"]
        assert any(k == ("dot" if rider == "dot" else rider) for k, _, _ in seen), (sid, seen)   # 一般目標:rider 照掛(迴歸)


# --- 6 附魔 ---------------------------------------------------------------------------
ENCH = (("burn", "fire"), ("chill", "frost"), ("jolt", "shock"))


def _enchanted(status):
    c = _swordsman()
    wid = synth.enchant_weapon_status_id("steel_sword", status, 20, 3)
    inventory.add_item(c, wid, 1)
    assert inventory.equip_weapon(c, gd, wid)
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def test_weapon_enchant_riders_skip_immune_defenders_including_the_mana_burn():
    for status, el in ENCH:
        c = _enchanted(status)
        for tid in IMMUNE[el]:
            foe = _foe(tid)
            foe.magicka = 300
            assert _swing_many(c, foe) == set(), (status, tid)                       # DoT / 削弱 / 踉蹌 / 餘韻 全沒有
            assert foe.magicka == 300, (status, tid, foe.magicka)                    # jolt 的燒魔也沒發生
        foe = _foe(NORMAL)
        foe.magicka = 300
        seen = _swing_many(c, foe)
        assert ("dot", el, "ench_dot") in seen, (status, seen)                       # 一般目標:DoT 照掛
        if status == "chill":
            assert any(k == "weaken" for k, _, _ in seen), seen
        if status == "jolt":
            assert foe.magicka < 300, foe.magicka                                    # 感電燒魔照舊


# --- 7 承重掃描 -----------------------------------------------------------------------
def test_no_status_spell_sticks_to_an_immune_target_scan():
    """全怪物 × 全帶狀態法術(單體 + 全體):元素係數 ≤ 0 ⇒ 不新增任何效果(狀態、餘韻)。日後新增元素 rider 忘了閘就會紅。"""
    c, immune_hits = _caster(), 0
    for tid in gd.bestiary:
        for sid in STATUS_SPELLS:
            _refill(c)
            foe = _foe(tid)
            before = [dict(e) for e in foe.active_effects]
            if sid in AOE_STATUS:
                magic.cast(c, gd, sid, RNG(5), target=None, battle={"allies": []}, enemies=[foe], corpses=[], state=None)
            else:
                _cast(c, sid, foe)
            mult = formulas.resist_multiplier(magic.entity_resist(foe, gd), _element_of(sid))
            if mult <= 0:
                immune_hits += 1
                assert foe.active_effects == before, (sid, tid, foe.active_effects)
    assert immune_hits >= 8                            # 掃描確實碰到了免疫組合


# --- 9 衝擊餘波:使用者決定不納入,照舊 ---------------------------------------------------
class _AlwaysRNG(RNG):
    def chance(self, p):
        return True


def test_impact_aftershock_still_staggers_an_immune_target_by_the_users_decision():
    """里程碑「衝擊餘波」(destruction_100 impact)是依學派觸發的 35% 踉蹌,不是元素附帶 —— 使用者 2026-12-09 決定不納入免疫閘。
    這支把現況釘住:火球打烈焰元素(0 傷害)仍可能踉蹌牠。日後要納入就改這裡與 magic.cast 的衝擊餘波段。"""
    c = _caster(skill=100)
    c.skills["destruction"] = 100
    assert mastery.choose(c, gd, "destruction_100", "impact") is not None
    foe = _foe(IMMUNE["fire"][0])
    magic.cast(c, gd, "fireball", _AlwaysRNG(5), target=foe, battle={"allies": []}, enemies=[foe], corpses=[], state=None)
    assert foe.health == foe.max_health
    assert magic.is_staggered(foe)



# --- 10 對抗審查補:共鳴一擊 DoT / 召喚物 on_hit / 秘蝕 mult ---------------------------------
def _resonance_swing(c, foe):
    """蓄好「共鳴一擊」(火)後砍一刀,直到共鳴被消耗(= 命中);回傳目標身上的效果簽名清單。"""
    for seed in range(60):
        foe.active_effects = []
        foe.health = foe.max_health
        c.active_effects[:] = [{"kind": "resonance", "element": "fire", "magnitude": 20, "dot_magnitude": 4, "dot_turns": 3, "turns": 2}]
        c.fatigue = c.max_fatigue
        combat.resolve_attack(c, foe, gd, RNG(100 + seed))
        if not any(e.get("kind") == "resonance" for e in c.active_effects):
            return [(e.get("kind"), e.get("element")) for e in foe.active_effects]
    raise AssertionError("60 刀都沒有命中(測試前提不成立)")


def test_resonance_strike_dot_skips_an_immune_target_but_still_ignites_others():
    c = _swordsman()
    for tid in IMMUNE["fire"]:
        assert _resonance_swing(c, _foe(tid)) == [], tid                       # 共鳴的元素傷害吃 em 變 0,DoT 也不該掛
    assert ("dot", "fire") in _resonance_swing(c, _foe(NORMAL))               # 一般目標:照樣引燃


class _Always(RNG):
    def chance(self, p):
        return True


def _summon_hits(summon_id, foe, n=6):
    s = combat.spawn_creature(gd, summon_id, RNG(1))
    s.summon_turns = 5                                                         # R105:召喚物標記
    s.strength = 200
    foe.health = foe.max_health = 10 ** 6
    foe.armor_rating = 0
    for i in range(n):
        atks = [a for a in (getattr(s, "attacks", None) or [s.attack]) if a.get("on_hit")]
        combat.resolve_attack(s, foe, gd, _Always(i), attack=atks[0] if atks else None)
    return [(e.get("kind"), e.get("element")) for e in foe.active_effects]


def test_summon_on_hit_skips_an_enemy_immune_to_its_element_but_lands_on_others():
    cases = (("summoned_flame_atronach", "fire", "dot"), ("summoned_atronach", "fire", "dot"),
             ("summoned_storm_atronach", "shock", "stagger"), ("summoned_frost_atronach", "frost", "benumb"))
    for summon, el, kind in cases:
        for tid in IMMUNE[el]:
            if tid.startswith("summoned_"):
                continue                                                       # 玩家自己的召喚物不當敵人
            assert _summon_hits(summon, _foe(tid)) == [], (summon, tid)
        assert any(k == kind for k, _ in _summon_hits(summon, _foe(NORMAL))), (summon, kind)   # 一般敵人:照掛


def test_monster_on_hit_still_lands_on_a_player_who_is_only_partly_resistant():
    """對照:怪物 → 玩家的 on_hit 對「沒有完全免疫」的玩家照掛(諾德天生冰抗 50 不是免疫)。完全免疫者不掛的守衛在
    tests/test_monster_on_hit_vs_immune_player.py(2026-12-10;原本這支叫 `..._is_unchanged`,釘的是「怪物 → 玩家不納入」,已被取代)。"""
    c = _swordsman()
    seen = False
    for i in range(10):
        foe = combat.spawn_creature(gd, "ice_wraith", RNG(3))
        c.active_effects[:] = []
        combat.resolve_attack(foe, c, gd, _Always(i))
        seen = seen or any(e.get("kind") == "dot" and e.get("element") == "frost" for e in c.active_effects)
    assert seen


def test_the_status_follows_the_erosion_lowered_multiplier_not_the_raw_resistance():
    """秘蝕把目標魔抗層從 100 降下來 → 傷害 > 0 → 附帶狀態也要掛:判定必須用 cast 算好的 mult(單體 / 全體各一),
    不能用原始抗性重算(那會把它當成免疫而漏掛)。"""
    assert magic.element_immune(_custom(magic=100), "frost", gd) is True       # 前提:沒有秘蝕時這個靶對冰免疫
    saved = mastery.has_arcane_erosion
    mastery.has_arcane_erosion = lambda char, gamedata: True
    try:
        for sid in ("frostbite", "frost_nova"):
            c, foe = _caster(), _custom(magic=100)
            for _ in range(3):
                magic.add_erosion(foe)
            assert magic.erosion_resist_reduction(foe) > 0
            _refill(c)
            if sid in AOE_STATUS:
                magic.cast(c, gd, sid, RNG(5), target=None, battle={"allies": []}, enemies=[foe], corpses=[], state=None)
            else:
                r = _cast(c, sid, foe)
                assert r["damage"] > 0, r["message"]
            assert any(e["kind"] == "benumb" for e in foe.active_effects), (sid, foe.active_effects)
    finally:
        mastery.has_arcane_erosion = saved


# --- 8 突變 ---------------------------------------------------------------------------
def _swap(obj, name, value, probes):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        for probe in probes:
            probe()
    except AssertionError:                     # 只認斷言失敗(吞任何例外會讓突變被意外錯誤「抓到」)
        return False
    finally:
        setattr(obj, name, old)
    return True


def test_guards_fail_under_mutation():
    never_immune = lambda *a, **k: False
    for probe in (test_single_target_status_spells_apply_nothing_to_an_immune_target,
                  test_area_status_spell_decides_per_enemy,
                  test_blade_riders_skip_immune_defenders_but_still_land_on_others,
                  test_weapon_enchant_riders_skip_immune_defenders_including_the_mana_burn,
                  test_no_status_spell_sticks_to_an_immune_target_scan):
        assert not _swap(magic, "element_immune", never_immune, (probe,)), probe.__name__       # 判斷式失效 = 修前行為
    assert not _swap(magic, "element_immune", never_immune, (test_resonance_strike_dot_skips_an_immune_target_but_still_ignites_others,
                                                            test_summon_on_hit_skips_an_enemy_immune_to_its_element_but_lands_on_others))
    # mult 傳遞被拿掉(判定改回用原始抗性重算)→ 秘蝕情境要紅
    real = magic.element_immune
    assert not _swap(magic, "element_immune", lambda target, element, gamedata, mult=None: real(target, element, gamedata),
                     (test_the_status_follows_the_erosion_lowered_multiplier_not_the_raw_resistance,))
    always_immune = lambda *a, **k: True                                                           # 過度閘(連一般目標也擋)→ 迴歸測試要紅
    for probe in (test_single_target_status_spells_still_apply_to_normal_and_partially_resistant_targets,
                  test_area_status_spell_decides_per_enemy,
                  test_blade_riders_skip_immune_defenders_but_still_land_on_others,
                  test_weapon_enchant_riders_skip_immune_defenders_including_the_mana_burn):
        assert not _swap(magic, "element_immune", always_immune, (probe,)), probe.__name__


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
