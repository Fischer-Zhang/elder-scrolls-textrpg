"""汲血爪擊改「物理 + 流血」、魅惑爪擊改「物理 + 削弱」、冰霜巨魔「雙爪猛擊」改名「霜爪猛擊」(2026-12-11,使用者「做,汲血爪擊(物理+流血)與魅惑爪擊(物理+削弱),
雙爪猛擊改霜爪猛擊」)。

緣起:承毒牙類改物理(見 test_poison_body_attacks_physical.py),使用者看「火 / 冰 / 電 / 魔法招裡名字像身體接觸的」17 條,裁示「元素化身的爪不算物理」
(維持元素),但追問「汲血爪擊為什麼是冰?」—— 查證:2026-06-06 吸血鬼宗主首次定義就是冰元素 + 冰 DoT,沒有記錄理由;宗主是不死的人、描述沒有冰、同組已有一條
物理爪「撕裂利爪」。同一把尺下拉米亞「魅惑爪擊」(電 + 電 DoT)也不符。

修:
  - 吸血鬼宗主「汲血爪擊」:去掉招式元素(frost)→ 物理傷害;命中後的 DoT 先改流血(element bleed;傷 4 × 3 回合 @50% 沿用原冰 DoT 的數字),
    ~~流血~~〔同日稍後使用者「汲血爪擊 改成吸血好了」→ 去掉 on_hit、改 `lifesteal` 0.30(回血 = 造成傷害 × 30%,= 武器吸血的預設比例;
    引擎規則見 `tests/test_natural_lifesteal.py`)〕。
  - 拉米亞「魅惑爪擊」:去掉招式元素(shock)→ 物理傷害;命中後改削弱(−25% 傷害 / 2 回合 —— 既有 weaken on_hit 最常見的組合;機率 40% 沿用原電 DoT)。
  - 冰霜巨魔「雙爪猛擊」(冰元素 22,無 on_hit)改名「霜爪猛擊」,元素不動(冰霜巨魔傷口結霜癒合 → 冰屬性的爪);另一隻怪的物理「雙爪猛擊」(23)不動,
    名字從此只指那條物理爪。
實測(每被打中 1200 次的平均傷害,汲血爪擊 / 魅惑爪擊;黑檀甲每刀全新角色):無甲 30.48 / 18.04 → 31.10 / 18.43(舊版冰 / 電元素招會被玩家意志換算的魔抗層
再減約 2%,物理招沒有這一層);黑檀甲 25.81 / 15.26(只靠套裝魔抗)→ 21.01 / 12.44(護甲);同元素抗 50%:15.20 / 9.01 → 31.10 / 18.43(冰 / 電抗不再縮爪傷);
同元素抗 100%:0 / 0 → 31.10 / 18.43(冰 / 電免疫仍吃爪傷;削弱不吃電抗)。(汲血爪擊的流血 DoT 數字為先前版本;現為吸血。)
"""
from tesrpg.gamedata import get_gamedata
from tesrpg.creation import build_character
from tesrpg.rng import RNG
from tesrpg.systems import combat, inventory, magic, stats

gd = get_gamedata()
EBONY = ("ebony_cuirass", "ebony_helmet", "ebony_gauntlets", "ebony_boots")
LIFESTEAL = 0.3
WEAKEN = {"status": "weaken", "magnitude": 0.25, "turns": 2, "chance": 0.4}


class _Always(RNG):
    def chance(self, p):
        return True


def _copies(tid, name):
    """怪物身上這條招的所有拷貝(後備單招 `attack` + 曲目 `attacks[]` 同名者)。"""
    m = gd.bestiary[tid]
    return [a for a in [m.get("attack")] + list(m.get("attacks") or []) if a and a["name"] == name]


def _player(armor=(), resist=None):
    c = build_character(gd, name="爪", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    for a in armor:
        inventory.add_item(c, a)
        inventory.equip_armor(c, gd, a)
    stats.recompute_equipment(c, gd)
    stats.recompute_max_resources(c, gd, restore_full=True)
    if resist:
        c.potion_resist = dict(resist)
    c.health = c.max_health = 10 ** 6
    return c


def _hit(tid, name, c, seed=0, foe_hp=None):
    foe = combat.spawn_creature(gd, tid, RNG(1))
    if foe_hp is not None:
        foe.health = foe_hp                                              # 先把怪打殘,吸血才補得進去(滿血補 0)
    atk = next(a for a in [foe.attack] + list(foe.attacks) if a["name"] == name)
    c.active_effects[:] = []
    r = combat.resolve_attack(foe, c, gd, _Always(seed), attack=atk)
    r["_foe"] = foe
    return r


def _has(c, kind, **kw):
    return any(e.get("kind") == kind and all(e.get(k) == v for k, v in kw.items()) for e in c.active_effects)


# --- 1 資料 ----------------------------------------------------------------------------------
def test_the_vampire_patriarchs_claw_is_physical_with_a_lifesteal():
    copies = _copies("vampire_patriarch", "汲血爪擊")
    assert len(copies) == 2, len(copies)                                  # 後備單招 + 曲目各一份,都要改
    for a in copies:
        assert not a.get("element"), a
        assert "on_hit" not in a, a                                       # 流血 / 冰 DoT 都拿掉了,只剩吸血
        assert a["lifesteal"] == LIFESTEAL, a
        assert a["damage"] == 25 and a["skill"] == 62, a
    names = {a["name"]: a for a in gd.bestiary["vampire_patriarch"]["attacks"]}
    assert not names["撕裂利爪"].get("element") and names["魅惑凝視"]["element"] == "magic"      # 同組其他招不動
    # 吸血招要真的留在曲目輪替裡(權重 0 = 永遠抽不到,等於把使用者要的吸血招拿掉;2026-12-11 對抗審查:權重被改成 0 的變異曾全綠)
    assert names["汲血爪擊"].get("weight", 1) >= 1, names["汲血爪擊"]


def test_the_lamias_claw_is_physical_with_a_weaken():
    copies = _copies("lamia", "魅惑爪擊")
    assert len(copies) == 2, len(copies)
    for a in copies:
        assert not a.get("element"), a
        assert a["on_hit"] == WEAKEN, a["on_hit"]
        assert a["damage"] == 16 and a["skill"] == 56, a
    names = {a["name"]: a for a in gd.bestiary["lamia"]["attacks"]}
    assert not names["蛇尾纏擊"].get("element") and names["攝魂凝視"]["element"] == "magic"


def test_the_frost_trolls_claw_is_renamed_and_still_frost():
    assert not _copies("frost_troll", "雙爪猛擊")
    copies = _copies("frost_troll", "霜爪猛擊")
    assert len(copies) == 2, len(copies)
    for a in copies:
        assert a["element"] == "frost" and a["damage"] == 22 and not a.get("on_hit"), a
    # 「雙爪猛擊」從此只指另一隻怪的物理爪:沒有任何元素招叫這個名字,且那條物理爪還在
    holders = [(t, a) for t, m in gd.bestiary.items() for a in [m.get("attack")] + list(m.get("attacks") or []) if a and a["name"] == "雙爪猛擊"]
    assert holders and all(not a.get("element") for _t, a in holders), holders


# --- 2 行為 ----------------------------------------------------------------------------------
def test_the_vampires_claw_hurts_through_frost_immunity_and_drains():
    plain = _hit("vampire_patriarch", "汲血爪擊", c0 := _player(), foe_hp=60)
    assert plain["hit"] and plain["damage"] > 0
    want = min(int(round(plain["damage"] * LIFESTEAL)), plain["damage"])
    assert plain["lifesteal"] == want > 0 and plain["lifesteal_innate"] is True, (plain["lifesteal"], want)
    assert plain["_foe"].health == 60 + want                                                      # 血真的補到怪身上
    assert not any(e.get("kind") == "dot" for e in c0.active_effects)                             # 沒有冰 DoT / 流血了
    c1 = _player(resist={"frost": 100})                                                           # 冰免疫:修前整招 0 傷
    r = _hit("vampire_patriarch", "汲血爪擊", c1, foe_hp=60)
    assert r["damage"] == plain["damage"] and r["lifesteal"] == want, (r["damage"], plain["damage"])
    assert not r["absorbed"]
    armored = _hit("vampire_patriarch", "汲血爪擊", _player(armor=EBONY), foe_hp=60)
    assert armored["damage"] < plain["damage"], (armored["damage"], plain["damage"])             # 護甲擋得住爪傷
    assert armored["lifesteal"] <= plain["lifesteal"]                                            # 傷害少 → 吸得也少


def test_the_lamias_claw_hurts_through_shock_immunity_and_weakens():
    plain = _hit("lamia", "魅惑爪擊", c0 := _player())
    assert plain["hit"] and plain["damage"] > 0
    assert _has(c0, "weaken", magnitude=0.25) and not _has(c0, "dot"), c0.active_effects        # 削弱,不再是電 DoT
    assert abs(magic.weaken_factor(c0) - 0.75) < 1e-9
    c1 = _player(resist={"shock": 100})
    r = _hit("lamia", "魅惑爪擊", c1)
    assert r["damage"] == plain["damage"] and _has(c1, "weaken", magnitude=0.25), (r["damage"], plain["damage"])
    armored = _hit("lamia", "魅惑爪擊", _player(armor=EBONY))
    assert armored["damage"] < plain["damage"], (armored["damage"], plain["damage"])


# --- 3 突變(資料層;行程內改 gd.bestiary 再還原)--------------------------------------------
def _mutate(tid, fn, probes):
    import copy
    old = gd.bestiary[tid]
    new = copy.deepcopy(old)
    fn(new)
    gd.bestiary[tid] = new
    try:
        for p in probes:
            p()
    except AssertionError:
        return False
    finally:
        gd.bestiary[tid] = old
    return True


def _each(m):
    yield m["attack"]
    yield from (m.get("attacks") or [])


def test_guards_fail_under_mutation():
    def vampire_frost_back(m):
        for a in _each(m):
            if a["name"] == "汲血爪擊":
                a["element"] = "frost"

    def lamia_shock_back(m):
        for a in _each(m):
            if a["name"] == "魅惑爪擊":
                a["element"] = "shock"

    def troll_old_name(m):
        for a in _each(m):
            if a["name"] == "霜爪猛擊":
                a["name"] = "雙爪猛擊"

    def vampire_bleed_back(m):
        for a in _each(m):
            if a["name"] == "汲血爪擊":
                a.pop("lifesteal", None)
                a["on_hit"] = {"status": "dot", "element": "bleed", "magnitude": 4, "turns": 3, "chance": 0.5}

    assert not _mutate("vampire_patriarch", vampire_frost_back, (test_the_vampire_patriarchs_claw_is_physical_with_a_lifesteal,)), "frost back"
    assert not _mutate("vampire_patriarch", vampire_frost_back, (test_the_vampires_claw_hurts_through_frost_immunity_and_drains,)), "frost back (behavior)"
    assert not _mutate("vampire_patriarch", vampire_bleed_back, (test_the_vampire_patriarchs_claw_is_physical_with_a_lifesteal,
                                                                 test_the_vampires_claw_hurts_through_frost_immunity_and_drains)), "bleed back"
    assert not _mutate("lamia", lamia_shock_back, (test_the_lamias_claw_is_physical_with_a_weaken,)), "shock back"
    assert not _mutate("lamia", lamia_shock_back, (test_the_lamias_claw_hurts_through_shock_immunity_and_weakens,)), "shock back (behavior)"
    assert not _mutate("frost_troll", troll_old_name, (test_the_frost_trolls_claw_is_renamed_and_still_frost,)), "old name"


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
