"""Bug 修正:裸身護甲歸零(2026-12-01;非里程碑,不編 R 號)。

Bug:玩家沒穿任何有護甲值的件(穿戴值 0)時,`combat.armor_parts` 不用護甲物品的公式,改用 M2 時代(還沒有護甲物品)的技能後備公式
max(重甲技能, 輕甲技能)//4。後果:
  ① 全裸比低階護甲強:輕甲 100 的角色 全裸 25 > 皮甲整套 21 > 學徒布衣全套 2;
  ② 真實開局出現「穿起始裝備比不穿還差」:戰士 + 「戰士新兵」開局 裝備 4 < 裸身 8;
  ③ 重甲技能 100 的戰士不穿任何甲照拿 25 護甲。
違反 R138b(現實邏輯優先於平衡)。修法:護甲技能只「放大穿上去的護甲」:base = round(穿戴值 × (0.5 + 技能/100));穿戴值 0 → 恆 0。

守衛:
  1. 未穿甲:無論護甲技能多高,base 恆 0、總護甲恆 0;只穿護甲值 0 的件(學徒兜帽 / 手套 / 便鞋)同樣 0(舊 bug:這些件讓 worn == 0 → 仍拿技能後備)。
  2. 單調:穿任何一件甲 / 任何整套,護甲都不會比脫光低(舊 bug:輕甲 100 穿皮甲 21 < 裸身 25);穿戴值 > 0 的公式本身與修正前逐字相同。
  3. 技能仍然有用:同一套甲,技能越高護甲越高(技能放大穿上去的護甲,沒有被移除)。
  4. 真實開局:每個開局 × 數個職業,「穿著起始裝備」的護甲 ≥「脫光」的護甲(舊 bug:戰士新兵 4 < 8);且夾具非空轉(確實有開局給甲)。
  5. 其他護甲層不受影響:未穿甲 + 被動護甲 +N = N;角色卡顯示 = 戰鬥值;分解提示寫「未穿甲」(不再顯示「技能基礎」)。
"""
import io

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.systems import combat, inventory, mastery, stats

gd = get_gamedata()
BODY_SLOTS = ("helmet", "cuirass", "gauntlets", "boots")
SKILLS = ((0, 0), (35, 5), (100, 0), (0, 100), (100, 100))      # (重甲, 輕甲):含「重甲 100 戰士」與「輕甲 100 武僧」


def _char(heavy=0, light=0, cls="warrior", origin=None):
    c = build_character(gd, name="裸", sex="male", race="imperial", birthsign="warrior", class_id=cls, origin_id=origin)
    if origin is None:
        c.skills["heavy_armor"], c.skills["light_armor"] = heavy, light
        c.equipped = {}
    c.location_id = "bruma"
    return c


def _wear(c, *ids):
    for iid in ids:
        inventory.add_item(c, iid, 1)
        inventory.equip_armor(c, gd, iid)
        assert iid in c.equipped.values(), f"{iid} 沒穿上(有穿戴條件?)→ 後面的比較會變成對裸身恆真的空轉"
    stats.recompute_max_resources(c, gd, restore_full=True)      # 任何 equipped 變動後必 recompute(CLAUDE.md 紅線)
    return c


def _armor(c):
    return combat._armor_rating(c, gd)


def _pieces():
    """身體四個欄位、**任何角色都穿得上**的件(排除 requires_vampire / requires_virtue 等穿戴條件:穿不上就不是這裡要比的對象)。"""
    return [(k, v) for k, v in gd.armor.items()
            if v.get("slot") in BODY_SLOTS and not any(key.startswith("requires") for key in v)]


def _full_sets():
    """材質 + 重量級別相同且四件齊全的整套 → {(材質, 類別): [item id…]}。"""
    sets = {}
    for k, v in _pieces():
        if v.get("material") is not None:
            sets.setdefault((v["material"], v["weight_class"]), {})[v["slot"]] = k
    return {key: list(slots.values()) for key, slots in sets.items() if len(slots) == 4}


# ---- 1 未穿甲 = 0 ------------------------------------------------------------------------------
def test_unarmored_base_is_zero_whatever_the_armor_skill():
    for hv, lt in SKILLS:
        c = _char(hv, lt)
        assert not c.equipped, "夾具要真的未穿甲"
        p = combat.armor_parts(c, gd)
        assert p["worn"] == 0 and p["base"] == 0, (hv, lt, p)
        assert _armor(c) == p["passive"] + p["temper"] + p["shield"] + p["undead"] == 0, (hv, lt, p)   # 新建角色沒有其他護甲層


def test_pieces_worth_zero_armor_do_not_conjure_any_armor():
    zero = [k for k, v in _pieces() if v.get("armor_rating") == 0]
    assert len(zero) >= 3, zero                                       # 非空轉:學徒兜帽 / 手套 / 便鞋
    for iid in zero:
        c = _wear(_char(100, 100), iid)
        assert combat.armor_parts(c, gd)["worn"] == 0
        assert _armor(c) == 0, (iid, _armor(c))                       # 舊 bug:worn == 0 → 技能後備 25


# ---- 2 單調:穿甲不會比不穿差 -----------------------------------------------------------------------
def test_wearing_any_single_piece_is_never_worse_than_wearing_nothing():
    pieces = _pieces()
    assert len(pieces) >= 40, len(pieces)
    for hv, lt in SKILLS:
        naked = _armor(_char(hv, lt))
        for iid, v in pieces:
            got = _armor(_wear(_char(hv, lt), iid))
            assert got >= naked, (iid, hv, lt, got, naked)


def test_wearing_a_whole_set_is_never_worse_than_nothing_and_matches_the_formula():
    sets = _full_sets()
    assert len(sets) >= 10, sorted(sets)
    for (mat, wc), ids in sorted(sets.items()):
        worn = sum(gd.item(i)["armor_rating"] for i in ids)
        for hv, lt in SKILLS:
            c = _wear(_char(hv, lt), *ids)
            skill = hv if wc == "heavy" else lt
            expect = round(worn * (0.5 + skill / 100.0))            # 測試端獨立寫出的公式(穿戴值 > 0 的一支與修正前逐字相同)
            assert combat.armor_parts(c, gd)["base"] == expect, (mat, wc, hv, lt)
            assert _armor(c) >= _armor(_char(hv, lt)) == 0, (mat, wc, hv, lt)
            if worn and expect:
                assert _armor(c) > 0                                # 穿了有護甲值的整套 → 確實比裸身多


def test_the_original_inversion_cases_are_gone():
    leather = [k for (mat, wc), ids in _full_sets().items() if mat == "leather" for k in ids]
    cloth = [k for (mat, wc), ids in _full_sets().items() if mat == "cloth" for k in ids]
    assert leather and cloth
    naked = _armor(_char(0, 100))
    in_leather = _armor(_wear(_char(0, 100), *leather))
    in_cloth = _armor(_wear(_char(0, 100), *cloth))
    assert naked == 0 < in_cloth < in_leather, (naked, in_cloth, in_leather)    # 舊:裸身 25 > 皮甲 21 > 布衣 2(輕甲 100)


# ---- 3 技能仍然有用 -----------------------------------------------------------------------------
def test_armor_skill_still_scales_the_armor_you_wear():
    ids = next(ids for (mat, wc), ids in sorted(_full_sets().items()) if mat == "leather")
    got = [_armor(_wear(_char(0, lt), *ids)) for lt in (0, 25, 50, 75, 100)]
    assert got == sorted(got) and got[0] > 0 and got[-1] > got[0], got           # 技能越高護甲越高;技能 0 仍有半值


# ---- 4 真實開局 ---------------------------------------------------------------------------------
def test_starting_gear_is_never_worse_than_wearing_nothing_for_every_origin():
    with_gear = 0
    for oid in sorted(gd.origins):
        for cls in ("warrior", "assassin", "mage"):
            c = _char(cls=cls, origin=oid)
            dressed = _armor(c)
            if inventory.worn_armor_rating(c, gd) > 0:
                with_gear += 1
            c.equipped = {}
            assert dressed >= _armor(c) == 0, (oid, cls, dressed)            # 舊 bug:戰士 + 戰士新兵 4 < 8
    assert with_gear >= 20, with_gear                                          # 非空轉:確實有許多開局給甲(實況 14 個開局 × 3 職業)


# ---- 5 其他層與顯示 -----------------------------------------------------------------------------
def test_other_armor_layers_are_untouched_and_the_sheet_and_tip_follow():
    c = _char(100, 100)
    assert _armor(c) == ui._armor_display(c, gd) == 0                          # 角色卡顯示 = 戰鬥值
    assert ui._armor_tip(c, gd, short=True) == "未穿甲"                         # 不再寫「技能基礎 N」
    assert ui._armor_tip(c, gd) == "戰鬥護甲 0:未穿甲"
    saved = mastery.passive_armor_bonus
    mastery.passive_armor_bonus = lambda actor, gamedata: 4
    try:
        assert _armor(c) == 4                                                   # 被動護甲照疊:未穿甲 + 4 = 4(不是 25 + 4)
        assert ui._armor_tip(c, gd, short=True) == "未穿甲 · 被動護甲 +4"
    finally:
        mastery.passive_armor_bonus = saved


def test_the_old_fallback_formula_is_gone_from_the_code():
    from tesrpg import formulas
    assert not hasattr(formulas, "player_armor_rating"), "舊技能後備公式不該留成死碼(也不該再被呼叫)"


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_naked_armor_zero OK")
