"""玩家「正穿的最後一件」被拿走時,裝備加成必須跟著收回(2026-12-09 邏輯怪異第二輪 F2;修正記錄不編 R 號)。

緣起:`inventory.remove_item` 移走最後一件時會自動卸下(weapon / offhand / equipped),但「改 equipped 後必重算」是呼叫端的責任。
兩條玩家路徑漏了 —— 贈同伴(`party.equip_gear`)與附魔(`enchanting.enchant_*` 會銷毀底材)—— 玩家留著已交出 / 已銷毀裝備的
「鬼加成」(套裝加成、技能 / 屬性 / 抗性層、最大生命 · 法力 · 體力),直到下次任何重算。實測:daedric 五件套最大生命 150,交出頭盔後仍
150(正解 90)。
決定(使用者 2026-12-09,顧問建議的拆法):
  ‧ 贈同伴 = 移轉:在 `party.equip_gear` 結尾重算(交出的若是正穿的唯一一件會自動脫下,確認句先講明);
  ‧ 附魔 = 銷毀底材:比照回爐(smithing.meltdown)與存倉(housing.deposit),**禁止**拿正穿 / 手持的唯一一件當底材;有多餘份則照常。
守衛:
  A 贈同伴後的加成層 / 資源上限 = 「從沒穿過那件」的角色(三種套裝;含技能層附魔)
  B 真流程(_equip_companion_gear,腳本化 ui):正穿唯一一件 → 確認句有提示;有多餘份 → 無提示、不脫、不動加成
  C 附魔:正穿 / 手持的唯一一件被拒(四種 enchant_*)—— 零成本、物品 / 魂石 / 穿戴都沒動;有多餘份照常
  D 選單:清單不列會被擋的、`worn_only_enchantables` 列得出來、action_enchant 明說原因
  E 單一出處:smithing.worn_count 與 inventory.worn_count 同值
  F 突變:不重算 / 守衛失效 → A~D 會紅
"""
import copy
import io

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

from tesrpg import main as M
from tesrpg import synth
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import enchanting, inventory, party, smithing, stats

gd = get_gamedata()
CID = "veteran"
GEM = "filled_petty_soul_gem"
LAYERS = ("equip_attr_bonus", "equip_skill_bonus", "equip_resist")
SLOTS = ("helmet", "cuirass", "gauntlets", "boots", "shield")


def _char():
    c = build_character(gd, name="穿", sex="male", race="nord", birthsign="warrior", class_id="warrior")
    c.companions.append(CID)
    return c


def _dressed(material, skip=None):
    """穿齊該材質五件(頭 / 胸 / 手 / 腳 / 盾);skip = 不穿的那一格(「從沒穿過」的對照組)。"""
    c = _char()
    for slot in SLOTS:
        if slot == skip:
            continue
        iid = f"{material}_{slot}"
        inventory.add_item(c, iid, 1)
        assert inventory.equip_armor(c, gd, iid), iid
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def _same_as_fresh_recompute(c):
    """c 目前的加成層與資源上限 = 對它做一次完整重算的結果(沒有鬼加成)。"""
    ref = copy.deepcopy(c)
    stats.recompute_max_resources(ref, gd)
    for name in LAYERS:
        assert getattr(c, name) == getattr(ref, name), (name, getattr(c, name), getattr(ref, name))
    assert (c.max_health, c.max_magicka, c.max_fatigue) == (ref.max_health, ref.max_magicka, ref.max_fatigue), \
        ((c.max_health, c.max_magicka, c.max_fatigue), (ref.max_health, ref.max_magicka, ref.max_fatigue))


# --- A 贈同伴 -------------------------------------------------------------------------
def test_gifting_the_only_worn_piece_takes_its_bonuses_with_it():
    for material in ("daedric", "steel", "ebony"):
        c = _dressed(material)
        assert party.equip_gear(c, gd, CID, f"{material}_helmet")
        assert "helmet" not in c.equipped and inventory.count_item(c, f"{material}_helmet") == 0
        _same_as_fresh_recompute(c)
        ref = _dressed(material, skip="helmet")               # 從沒穿過頭盔的同款角色
        assert (c.max_health, c.max_magicka, c.max_fatigue) == (ref.max_health, ref.max_magicka, ref.max_fatigue), material
        assert all(getattr(c, n) == getattr(ref, n) for n in LAYERS), material


def test_the_set_bonus_really_was_there_before_the_gift():
    """前提(防「兩邊本來就一樣」的空測):daedric 全套的最大生命高於少一件的版本 → 修前交出頭盔會留下這個差。"""
    assert _dressed("daedric").max_health > _dressed("daedric", skip="helmet").max_health


def test_a_skill_enchant_on_the_gifted_piece_is_taken_back_too():
    c = _char()
    helm = synth.enchant_armor_id("iron_helmet", "skill", "sneak", 11)
    inventory.add_item(c, helm, 1)
    assert inventory.equip_armor(c, gd, helm)
    stats.recompute_max_resources(c, gd, restore_full=True)
    assert c.skill("sneak") == c.base_skill("sneak") + 11
    assert party.equip_gear(c, gd, CID, helm)
    assert c.skill("sneak") == c.base_skill("sneak"), "技能層的鬼加成沒收回"
    _same_as_fresh_recompute(c)


def test_gifting_the_wielded_weapon_also_recomputes():
    c = _char()
    inventory.add_item(c, "iron_sword", 1)
    assert inventory.equip_weapon(c, gd, "iron_sword")
    assert party.equip_gear(c, gd, CID, "iron_sword")
    assert c.weapon == "fists"
    _same_as_fresh_recompute(c)


# --- B 真流程 -------------------------------------------------------------------------
class _Script:
    """腳本化 ui:第一個選單選 pick;含「確定把」的確認選單記下標題並回 yes。"""

    def __init__(self, pick):
        self.pick, self.titles, self.msgs = pick, [], []

    def menu(self, title, options, allow_back=False, **kw):
        self.titles.append(title)
        if title.startswith("確定把"):
            return "yes"
        return self.pick


def _run_gift(c, pick):
    st = GameState(player=c, time=GameTime(), rng=RNG(3))
    s = _Script(pick)
    saved = (ui.menu, ui.message)
    ui.menu, ui.message = s.menu, (lambda text, **k: s.msgs.append(text))
    try:
        M._equip_companion_gear(st, gd, CID, "armor")
    finally:
        ui.menu, ui.message = saved
    return s


def test_the_real_gift_flow_warns_and_recomputes_for_the_only_worn_piece():
    c = _dressed("daedric")
    s = _run_gift(c, "daedric_helmet")
    confirm = next(t for t in s.titles if t.startswith("確定把"))
    assert "(你正穿 / 手持著這件,交出後會自動脫下)" in confirm, confirm
    assert "helmet" not in c.equipped
    _same_as_fresh_recompute(c)


def test_with_a_spare_copy_nothing_is_taken_off_and_no_warning_is_shown():
    c = _dressed("steel")
    inventory.add_item(c, "steel_helmet", 1)                 # 多備一件
    before = (c.max_health, c.max_magicka, c.max_fatigue, dict(c.equip_resist))
    s = _run_gift(c, "steel_helmet")
    confirm = next(t for t in s.titles if t.startswith("確定把"))
    assert "正穿" not in confirm, confirm
    assert c.equipped.get("helmet") == "steel_helmet"        # 正穿那件還在
    assert (c.max_health, c.max_magicka, c.max_fatigue, dict(c.equip_resist)) == before   # 套裝仍齊 → 加成不變
    _same_as_fresh_recompute(c)


# --- C 附魔:正穿 / 手持的唯一一件被拒 ------------------------------------------------------
def _with_gem(c):
    inventory.add_item(c, GEM, 1)


def _untouched(c, item_id, slot):
    assert inventory.count_item(c, item_id) == 1 and inventory.count_item(c, GEM) == 1
    assert (c.equipped.get(slot) == item_id) if slot != "weapon" else (c.weapon == item_id)


def _assert_refused(res):
    assert res["ok"] is False and res["message"] == enchanting.WORN_ONLY_MESSAGE, res
    assert res["hours"] == 0 and res["skill_events"] == []


def test_enchant_refuses_the_only_worn_armor_and_costs_nothing():
    c = _char()
    inventory.add_item(c, "iron_helmet", 1)
    inventory.equip_armor(c, gd, "iron_helmet")
    _with_gem(c)
    _assert_refused(enchanting.enchant_armor(c, gd, "iron_helmet", "res", "health", GEM))
    _untouched(c, "iron_helmet", "helmet")


def test_enchant_refuses_the_only_wielded_weapon_for_both_weapon_paths():
    c = _char()
    inventory.add_item(c, "iron_sword", 1)
    inventory.equip_weapon(c, gd, "iron_sword")
    _with_gem(c)
    _assert_refused(enchanting.enchant_weapon(c, gd, "iron_sword", "fire", GEM))
    _assert_refused(enchanting.enchant_weapon_status(c, gd, "iron_sword", "vampiric", GEM))
    _untouched(c, "iron_sword", "weapon")


def test_enchant_refuses_the_only_worn_ring():
    c = _char()
    inventory.add_item(c, "silver_ring", 1)
    inventory.equip_jewelry(c, gd, "silver_ring")
    _with_gem(c)
    _assert_refused(enchanting.enchant_jewelry(c, gd, "silver_ring", "res", "health", GEM))
    assert inventory.count_item(c, "silver_ring") == 1 and "silver_ring" in c.equipped.values()
    assert inventory.count_item(c, GEM) == 1


def test_with_a_spare_copy_enchanting_works_and_the_worn_one_stays_worn():
    c = _char()
    inventory.add_item(c, "iron_helmet", 2)
    inventory.equip_armor(c, gd, "iron_helmet")
    _with_gem(c)
    res = enchanting.enchant_armor(c, gd, "iron_helmet", "res", "health", GEM)
    assert res["ok"], res
    assert c.equipped["helmet"] == "iron_helmet" and inventory.count_item(c, "iron_helmet") == 1
    assert inventory.count_item(c, res["item_id"]) == 1 and inventory.count_item(c, GEM) == 0
    _same_as_fresh_recompute(c)


# --- D 選單 ---------------------------------------------------------------------------
def test_the_menu_lists_only_what_enchanting_would_accept_and_says_why_the_rest_is_missing():
    c = _char()
    inventory.add_item(c, "iron_helmet", 1)
    inventory.equip_armor(c, gd, "iron_helmet")                 # 只剩正穿的一件 → 不列
    inventory.add_item(c, "leather_cuirass", 1)                  # 沒穿 → 列
    assert "leather_cuirass" in enchanting.enchantable_armor(c, gd)
    assert "iron_helmet" not in enchanting.enchantable_armor(c, gd)
    assert "iron_helmet" in enchanting.worn_only_enchantables(c, gd)
    assert "leather_cuirass" not in enchanting.worn_only_enchantables(c, gd)
    inventory.add_item(c, "iron_helmet", 1)                      # 多備一件 → 不再被擋
    assert "iron_helmet" in enchanting.enchantable_armor(c, gd)
    assert "iron_helmet" not in enchanting.worn_only_enchantables(c, gd)


def test_action_enchant_explains_the_missing_item():
    c = _char()
    inventory.add_item(c, "iron_helmet", 1)
    inventory.equip_armor(c, gd, "iron_helmet")
    _with_gem(c)
    st = GameState(player=c, time=GameTime(), rng=RNG(3))
    msgs = []
    saved = (ui.menu, ui.message)
    ui.menu, ui.message = (lambda *a, **k: None), (lambda text, **k: msgs.append(text))
    try:
        M.action_enchant(st, gd)
    finally:
        ui.menu, ui.message = saved
    text = "\n".join(msgs)
    assert "沒有可附魔" in text and "鐵盔" in text and "請先卸下" in text, text


def _enchant_hint_for(c):
    st = GameState(player=c, time=GameTime(), rng=RNG(3))
    msgs = []
    saved = (ui.menu, ui.message)
    ui.menu, ui.message = (lambda *a, **k: None), (lambda text, **k: msgs.append(text))
    try:
        M.action_enchant(st, gd)
    finally:
        ui.menu, ui.message = saved
    return "\n".join(msgs)


def test_the_hint_names_only_the_first_three_pieces_and_counts_the_rest():
    c = _dressed("steel")                                        # 全身披掛(頭 / 胸 / 手 / 腳 / 盾 + 起手武器)各 1 件的唯一穿戴
    _with_gem(c)
    hidden = enchanting.worn_only_enchantables(c, gd)
    assert len(hidden) >= 5, hidden
    text = _enchant_hint_for(c)
    assert f"等共 {len(hidden)} 件" in text, text
    assert all(gd.item_name(i) in text for i in hidden[:3]), text
    assert not any(gd.item_name(i) in text for i in hidden[3:]), text        # 只點名前三件,不洗版
    # 3 件以內不加「等共」
    c2 = _char()
    inventory.add_item(c2, "iron_helmet", 1)
    inventory.equip_armor(c2, gd, "iron_helmet")
    _with_gem(c2)
    assert "等共" not in _enchant_hint_for(c2)


# --- C2 同一把 / 同一枚佔兩格(雙持匕首、雙戒):份數要算滿 --------------------------------------
def _dual_dagger_char(qty):
    c = _char()
    inventory.add_item(c, "iron_dagger", qty)
    assert inventory.equip_weapon(c, gd, "iron_dagger")
    assert inventory.equip_offhand(c, gd, "iron_dagger")         # 同型雙持需 2 把
    return c


def test_a_dagger_held_in_both_hands_counts_twice_so_two_copies_leave_no_spare():
    c = _dual_dagger_char(2)
    assert inventory.worn_count(c, "iron_dagger") == 2 and inventory.spare_count(c, "iron_dagger") == 0
    _with_gem(c)
    assert "iron_dagger" not in enchanting.enchantable_weapons(c, gd)
    assert "iron_dagger" in enchanting.worn_only_enchantables(c, gd)
    _assert_refused(enchanting.enchant_weapon(c, gd, "iron_dagger", "fire", GEM))   # 否則會把一把正持的匕首銷毀、雙持還在
    assert inventory.count_item(c, "iron_dagger") == 2 and c.weapon == "iron_dagger" and c.offhand == "iron_dagger"
    c3 = _dual_dagger_char(3)                                    # 多備一把才准
    assert inventory.spare_count(c3, "iron_dagger") == 1 and "iron_dagger" in enchanting.enchantable_weapons(c3, gd)
    _with_gem(c3)
    assert enchanting.enchant_weapon(c3, gd, "iron_dagger", "fire", GEM)["ok"]
    assert inventory.is_dual_wielding(c3, gd)                    # 雙持沒被拆


def test_the_same_ring_on_both_fingers_counts_twice():
    c = _char()
    inventory.add_item(c, "silver_ring", 2)
    assert inventory.equip_jewelry(c, gd, "silver_ring") == "ring1"
    assert inventory.equip_jewelry(c, gd, "silver_ring") == "ring2"
    assert inventory.worn_count(c, "silver_ring") == 2 and inventory.spare_count(c, "silver_ring") == 0
    _with_gem(c)
    assert "silver_ring" not in enchanting.enchantable_jewelry(c, gd)
    _assert_refused(enchanting.enchant_jewelry(c, gd, "silver_ring", "res", "health", GEM))
    assert inventory.count_item(c, "silver_ring") == 2


# --- E 單一出處 -----------------------------------------------------------------------
def test_worn_count_has_a_single_source():
    c = _dressed("steel")
    inventory.add_item(c, "steel_helmet", 1)
    for iid in ("steel_helmet", "steel_cuirass", "iron_sword", "silver_ring"):
        assert smithing.worn_count(c, iid) == inventory.worn_count(c, iid)
    assert inventory.worn_count(c, "steel_helmet") == 1 and inventory.spare_count(c, "steel_helmet") == 1


# --- F 突變 ---------------------------------------------------------------------------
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


def _equip_gear_before_the_fix(char, gamedata, cid, item_id):
    """修前的 party.equip_gear(逐行同現行,只少了結尾的 stats.recompute_max_resources)—— 突變用,證明守衛真的在守那一行。"""
    slot = party._slot_for_item(gamedata, item_id)
    if slot is None or inventory.count_item(char, item_id) <= 0:
        return False
    old = char.companion_gear.get(cid, {}).get(slot)
    if old:
        party._return_gear(char, cid, slot, old)
    hot = inventory.stolen_on_person(char, item_id) > 0
    inventory.remove_item(char, item_id, 1, keep_temper=True)
    char.companion_gear.setdefault(cid, {})[slot] = item_id
    party._set_gear_stolen(char, cid, slot, hot)
    return True


def test_guards_fail_under_mutation():
    gift = (test_gifting_the_only_worn_piece_takes_its_bonuses_with_it,
            test_a_skill_enchant_on_the_gifted_piece_is_taken_back_too,
            test_the_real_gift_flow_warns_and_recomputes_for_the_only_worn_piece)   # (手持武器不餵加成層,測它分辨不出有沒有重算,不進突變清單)
    for probe in gift:                                           # 贈同伴不重算(修前行為:整個函式換回沒有結尾重算的舊版)
        assert not _swap(party, "equip_gear", _equip_gear_before_the_fix, (probe,)), probe.__name__
    refuse = (test_enchant_refuses_the_only_worn_armor_and_costs_nothing,
              test_enchant_refuses_the_only_wielded_weapon_for_both_weapon_paths,
              test_enchant_refuses_the_only_worn_ring)
    for probe in refuse:                                         # 守衛失效(把正穿的那份也當多餘份)
        assert not _swap(inventory, "spare_count", lambda char, item_id: 1, (probe,)), probe.__name__
    assert not _swap(inventory, "spare_count", lambda char, item_id: 1,
                     (test_the_menu_lists_only_what_enchanting_would_accept_and_says_why_the_rest_is_missing,))
    assert not _swap(inventory, "spare_count", lambda char, item_id: 1,
                     (test_the_real_gift_flow_warns_and_recomputes_for_the_only_worn_piece,))   # 確認句提示失效
    # 份數算不滿(雙持 / 雙戒佔兩格卻只扣 1):無論是 spare_count 只扣 1,或 worn_count 漏算副手 / 次要戒指槽
    dual = (test_a_dagger_held_in_both_hands_counts_twice_so_two_copies_leave_no_spare,
            test_the_same_ring_on_both_fingers_counts_twice)
    for probe in dual:
        assert not _swap(inventory, "spare_count",
                         lambda char, item_id: max(0, inventory.count_item(char, item_id) - min(1, inventory.worn_count(char, item_id))),
                         (probe,)), probe.__name__
    real_worn = inventory.worn_count
    no_offhand = lambda char, item_id: (1 if char.weapon == item_id else 0) + sum(1 for v in char.equipped.values() if v == item_id)
    assert not _swap(inventory, "worn_count", no_offhand, (test_a_dagger_held_in_both_hands_counts_twice_so_two_copies_leave_no_spare,))
    first_slot_only = lambda char, item_id: min(1, real_worn(char, item_id))
    assert not _swap(inventory, "worn_count", first_slot_only, dual)


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
