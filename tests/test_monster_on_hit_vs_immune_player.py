"""怪物招式附帶狀態 × 完全免疫的玩家(2026-12-10;F3「元素免疫不掛附帶狀態」的鏡像;修正記錄不編 R 號)。

緣起:F3(2026-12-09)只管「玩家方的施加點」(法術 / 刃 / 附魔 / 共鳴 / 召喚物 / 塗毒打向敵人)。反過來,怪物招式的 `on_hit`(→ 玩家本人)沒管:
火抗 100 的玩家被「炎爆衝擊」打,傷害 0 卻照樣踉蹌、被「灼炎詛咒」削弱;冰抗 100 被冰系招式凍麻;阿爾戈尼亞人(天生毒抗 100)被毒牙咬了照樣
掛上毒 DoT。實測 250 筆 on_hit 中 96 筆的元素是火 / 冰 / 雷 / 毒(DoT 73 筆掛上也每回合 0 傷害、只是狀態列雜訊;削弱 12、凍麻 5、踉蹌 5、
懼意 1 共 23 筆是真損失)。而且免疫不「極限」:阿爾戈尼亞毒抗 100 是種族天生;黑暗精靈火抗 75 + 達貢之力「烈焰之主」+60;諾德冰抗 50 + 一個抗冰附魔。
決定(使用者 2026-12-10「做,照你的建議」):怪物招式的元素(on_hit 自帶的、沒有就取這一招的)玩家完全免疫 → 該招的 on_hit 不掛。
玩家只認火 / 冰 / 雷 / 毒;**魔法類**(凝視 / 咒 / 尖嘯,防線是意志)與**沒有元素的招**(踉蹌 / 懼意 / 蛛網)、出血都不在此閘 —— 第 7 項把它釘住。
共用 `combat._on_hit_nullified`(玩家與敵人 / 盟友共用,敵人那邊仍是 `magic.element_immune` 的一般判準,F3 的測試守著)。
守衛:
  1 前提不空轉(資料驅動:火 / 冰 / 雷 / 毒各有招;「on_hit 自帶元素」與「只有招式元素」兩種來源都有)
  2 承重掃描:全部 96 招 × 對應元素抗性 100 的玩家 → 零狀態、`status_applied` 空
  3 對照:同一批招打沒抗性的玩家,狀態照掛(沒有過度閘)
  4 門檻:抗性 99 照掛、100 免疫;魔抗層 100 擋火 / 冰 / 雷、擋不了毒(毒不吃魔抗層)
  5 真實來源:阿爾戈尼亞(毒)/ 黑暗精靈 + 烈焰之主(火)/ 諾德 + 抗冰附魔(冰);只靠種族的 75 / 50 不夠 → 照掛
  6 別的元素不受影響(冰抗 100 擋不了火招)
  7 範圍釘住:魔法類、無元素、出血的 on_hit 即使玩家四種元素全免疫仍照掛
  8 突變:閘拿掉 / 恆擋 / 元素來源只讀一邊 / 清單加減元素 → 對應守衛變紅
"""
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, magic, stats

gd = get_gamedata()
ELEMENTS = ("fire", "frost", "shock", "poison")                    # 測試自己的一份:清單被誤改時別跟著一起變
SOFT = ("dot", "weaken", "slow", "benumb", "stagger")              # 一般玩家身上必定掛得上的種類(fear / paralyze 另吃意志抵抗,不納入)


class _Always(RNG):
    def chance(self, p):
        return True


def _on_hit_attacks():
    """(怪物 id, 招式索引, 招式 dict, on_hit, 附帶狀態的元素)—— 全資料,日後新增怪自動納入。"""
    out = []
    for tid, b in sorted(gd.bestiary.items()):
        for idx, a in enumerate(b.get("attacks") or []):
            oh = a.get("on_hit")
            if oh:
                out.append((tid, idx, a, oh, oh.get("element") or a.get("element")))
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


def _hit(tid, idx, c, tries=60):
    """怪物用這一招打玩家直到命中;回傳那一擊的結果(每刀前清空玩家狀態)。"""
    foe = combat.spawn_creature(gd, tid, RNG(1))
    atk = foe.attacks[idx]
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
        c = _player({el: 100})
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
        assert _lands(item, _player({el: 99}))[0], (tid, atk["name"], el, "99")
        assert not _lands(item, _player({el: 100}))[0], (tid, atk["name"], el, "100")


def test_the_magic_layer_blocks_fire_frost_shock_but_not_poison():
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


def test_a_nord_needs_one_resist_enchant_on_top_of_the_racial_50():
    for item in _of("frost"):
        assert _lands(item, _player(race="nord"))[0], (item[0], item[2]["name"])             # 50 不夠
        assert not _lands(item, _player({"frost": 50}, race="nord"))[0], (item[0], item[2]["name"])   # +50 → 100


# --- 6 別的元素不受影響 ----------------------------------------------------------------
def test_immunity_to_one_element_does_not_cover_another():
    for src, other in (("frost", "fire"), ("fire", "frost"), ("shock", "poison"), ("poison", "shock")):
        c = _player({src: 100})
        for item in _of(other):
            assert _lands(item, c)[0], (src, other, item[0], item[2]["name"])


# --- 7 範圍釘住(使用者決定,不是遺漏)------------------------------------------------------
def test_magic_class_attacks_are_outside_the_gate():
    items = [x for x in ALL if x[4] == "magic" and x[3]["status"] in SOFT]
    assert items
    for item in items:
        assert _lands(item, _player({"magic": 100}))[0], (item[0], item[2]["name"])     # 魔法類的防線是意志,不是元素抗性


def test_attacks_without_an_element_and_bleed_are_outside_the_gate():
    everything = {el: 100 for el in ELEMENTS}
    plain = [x for x in ALL if not x[4] and x[3]["status"] in SOFT]
    bleed = [x for x in ALL if x[4] == "bleed" and x[3]["status"] in SOFT]
    assert plain and bleed
    for item in plain + bleed:
        assert _lands(item, _player(everything))[0], (item[0], item[2]["name"], item[4])   # 四種元素全免疫也一樣掛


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
                          test_a_nord_needs_one_resist_enchant_on_top_of_the_racial_50,
                          test_the_magic_layer_blocks_fire_frost_shock_but_not_poison):
        assert not _swap(combat, "_on_hit_nullified", off, (probe,)), ("off", probe.__name__)
    # 恆擋 → 對照 / 6 / 7 要紅
    on = lambda *a, **k: True
    for probe in (test_the_same_attacks_still_land_on_a_player_without_resistance, test_immunity_to_one_element_does_not_cover_another,
                  test_magic_class_attacks_are_outside_the_gate, test_attacks_without_an_element_and_bleed_are_outside_the_gate):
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
    assert not _swap(combat, "_PLAYER_ON_HIT_IMMUNITY_ELEMENTS", ELEMENTS + ("magic", "bleed"),
                     (test_magic_class_attacks_are_outside_the_gate, test_attacks_without_an_element_and_bleed_are_outside_the_gate))


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
