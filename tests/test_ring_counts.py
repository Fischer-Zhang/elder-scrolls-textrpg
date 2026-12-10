"""同一枚戒指只能戴在兩指「有兩枚」的時候(2026-12-10 對抗審查 F5;修正記錄不編 R 號)。

緣起:戒指有兩個槽(ring1 / ring2)。① `inventory.equip_jewelry` 只看「背包有 ≥ 1 枚」,同一枚戒指可同時戴在兩指(加成翻倍);選單用
`count > worn` 擋著所以點不到,但函式本身不守(`equip_offhand` 的同型雙持就有「需 2 把」的閘)。② 更要緊、**選單點得到**的一條:兩枚相同的戒指
兩指都戴著(合法),丟 / 賣 / 贈 / 回爐其中一枚 → `remove_item` 只在「最後一件離開」時才卸下,剩一枚卻兩指都還掛著它,加成照兩份算(實測
`silver_ring` 持有 1、ring1 / ring2 都是它;`ring_of_namira` 煉金 +25 變 +50)。
修:新增 `inventory.trim_surplus_rings`(戴著的槽數 > 持有份數 → 先卸 ring2),由 `remove_item` 結尾呼叫(所有讓份數減少的路徑一次補上,呼叫端本來
就會重算)+ 載入遷移(舊檔已留下鬼加成者:卸多的並重算,正常存檔 no-op);`equip_jewelry` 補「另一指已戴著的同 id 份數須 < 持有份數」。
守衛:
  1 一枚戒指戴不上第二指(原狀不變、加成不翻倍);兩枚才可以(合法翻倍)
  2 兩指都戴時丟一枚 → ring2 卸下、ring1 留著、加成回到一份、與重算一致;三枚戴兩指丟一枚 → 兩指仍在(份數夠)
  3 不同戒指不互相影響;全部戒指都戴滿時換戴
  4 真流程:選單丟棄 / 賣給商店(戒指不能贈同伴,`party._slot_for_item` 只收武器 / 護甲)
  5 載入遷移:舊檔鬼加成被收掉並重算;正常存檔逐位元組不動
  6 突變:修法拿掉 → 守衛變紅
"""
import copy
import io

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

from tesrpg import main as M
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import inventory, save_migrations, stats

gd = get_gamedata()
RING = "ring_of_namira"          # 帶附魔(煉金 +25),看得出加成翻倍
OTHER = "silver_ring"


def _char():
    c = build_character(gd, name="戒", sex="male", race="nord", birthsign="warrior", class_id="warrior")
    return c


def _alch(c):
    return c.equip_skill_bonus.get("alchemy", 0)


def _same_as_fresh_recompute(c):
    ref = copy.deepcopy(c)
    stats.recompute_max_resources(ref, gd)
    assert c.equip_skill_bonus == ref.equip_skill_bonus, (c.equip_skill_bonus, ref.equip_skill_bonus)


def _wear_both(qty):
    c = _char()
    inventory.add_item(c, RING, qty)
    assert inventory.equip_jewelry(c, gd, RING) == "ring1"
    assert inventory.equip_jewelry(c, gd, RING) == "ring2"
    stats.recompute_max_resources(c, gd)
    return c


# --- 1 equip_jewelry 的閘 -------------------------------------------------------------------
def test_one_ring_cannot_be_worn_on_both_fingers():
    c = _char()
    inventory.add_item(c, RING, 1)
    assert inventory.equip_jewelry(c, gd, RING) == "ring1"
    assert inventory.equip_jewelry(c, gd, RING) is None                  # 第二指:拒絕
    assert c.equipped == {"ring1": RING}                                  # 原狀不變
    stats.recompute_max_resources(c, gd)
    assert _alch(c) == 25


def test_two_copies_may_be_worn_on_both_fingers_and_really_count_twice():
    c = _wear_both(2)
    assert c.equipped == {"ring1": RING, "ring2": RING} and _alch(c) == 50


def test_wearing_the_ring_that_is_already_on_the_other_finger_is_refused_when_both_are_full():
    c = _char()
    inventory.add_item(c, RING, 1)
    inventory.add_item(c, OTHER, 1)
    inventory.equip_jewelry(c, gd, OTHER)                                 # ring1 = 銀戒
    inventory.equip_jewelry(c, gd, RING)                                  # ring2 = 納米拉
    before = dict(c.equipped)
    assert inventory.equip_jewelry(c, gd, RING) is None                   # 滿了會換 ring1,但納米拉只有一枚、已戴在 ring2
    assert c.equipped == before
    assert inventory.equip_jewelry(c, gd, OTHER) == "ring1"               # 自己換自己(no-op)仍可
    assert c.equipped == before


# --- 2 份數減少:鬼加成 ----------------------------------------------------------------------
def test_dropping_one_of_two_worn_identical_rings_takes_the_second_finger_off():
    c = _wear_both(2)
    assert inventory.remove_item(c, RING, 1)
    assert inventory.count_item(c, RING) == 1
    assert c.equipped == {"ring1": RING}, c.equipped                      # ring2 卸下、ring1 留著
    stats.recompute_max_resources(c, gd)
    assert _alch(c) == 25
    _same_as_fresh_recompute(c)


def test_three_copies_on_two_fingers_keep_both_after_one_leaves():
    c = _wear_both(3)
    inventory.remove_item(c, RING, 1)
    assert c.equipped == {"ring1": RING, "ring2": RING}                   # 還有 2 枚,兩指都夠
    inventory.remove_item(c, RING, 1)
    assert c.equipped == {"ring1": RING}                                  # 剩 1 枚 → 只留 ring1
    inventory.remove_item(c, RING, 1)
    assert c.equipped == {}                                               # 最後一枚離開 → 全卸(原行為)


def test_other_rings_are_untouched():
    c = _char()
    inventory.add_item(c, RING, 1)
    inventory.add_item(c, OTHER, 1)
    inventory.equip_jewelry(c, gd, RING)
    inventory.equip_jewelry(c, gd, OTHER)
    inventory.remove_item(c, RING, 1)
    assert c.equipped == {"ring2": OTHER}                                 # 只有被丟的那枚卸下,另一枚留在原指
    assert inventory.trim_surplus_rings(c) == []


# --- 4 真流程 ---------------------------------------------------------------------------------
def _scripted_menu(answer):
    saved = (ui.menu, ui.message, ui.confirm)
    seen = []
    ui.menu = lambda title, options, **k: (seen.append([a for a, _ in options]), answer)[1]
    ui.message = lambda *a, **k: None
    ui.confirm = lambda *a, **k: True
    return saved, seen


def test_the_real_drop_flow_leaves_one_ring_worn_and_the_layers_right():
    c = _wear_both(2)
    st = GameState(player=c, time=GameTime(), rng=RNG(3))
    saved, seen = _scripted_menu("drop")
    try:
        M._item_actions(st, gd, RING)
    finally:
        ui.menu, ui.message, ui.confirm = saved
    assert inventory.count_item(c, RING) == 1 and c.equipped == {"ring1": RING}
    assert _alch(c) == 25
    _same_as_fresh_recompute(c)


def test_selling_one_of_two_worn_rings_to_a_shop_leaves_one_worn():
    """商店 / 腳夫賣貨走 `remove_item(clean=True)` 後重算(main.action_shop / 銷贓 / 腳夫都是這個形狀)。"""
    c = _wear_both(2)
    assert inventory.remove_item(c, RING, 1, clean=True)
    stats.recompute_max_resources(c, gd)
    assert inventory.count_item(c, RING) == 1 and c.equipped == {"ring1": RING}
    assert _alch(c) == 25
    _same_as_fresh_recompute(c)


# --- 5 載入遷移 -------------------------------------------------------------------------------
def _ghost_char():
    c = _wear_both(2)
    c.inventory = [s for s in c.inventory if s["id"] != RING] + [{"id": RING, "qty": 1}]   # 舊檔:只剩一枚,兩指都還掛著
    assert c.equipped == {"ring1": RING, "ring2": RING} and _alch(c) == 50
    return c


def test_loading_an_old_save_with_a_ghost_second_ring_fixes_and_recomputes():
    c = _ghost_char()
    save_migrations.run_load_migrations(c, GameTime(), gd)
    assert c.equipped == {"ring1": RING} and _alch(c) == 25
    _same_as_fresh_recompute(c)
    save_migrations.run_load_migrations(c, GameTime(), gd)                 # 冪等
    assert c.equipped == {"ring1": RING} and _alch(c) == 25


def test_loading_a_normal_save_changes_nothing():
    c = _wear_both(2)
    before = (dict(c.equipped), dict(c.equip_skill_bonus), c.max_health, c.max_magicka, c.max_fatigue)
    save_migrations.run_load_migrations(c, GameTime(), gd)
    assert (dict(c.equipped), dict(c.equip_skill_bonus), c.max_health, c.max_magicka, c.max_fatigue) == before


# --- 6 突變 -----------------------------------------------------------------------------------
def _swap(obj, name, value, probes):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        for probe in probes:
            probe()
    except AssertionError:
        return False
    finally:
        setattr(obj, name, old)
    return True


def _equip_jewelry_before_the_fix(char, gamedata, item_id):
    """修前的 equip_jewelry(逐行同現行,少了「另一指已戴著同一枚」的閘)。"""
    d = gamedata.item(item_id)
    if (d.get("kind") != "jewelry" or inventory.count_item(char, item_id) <= 0
            or inventory._vampire_locked(char, gamedata, item_id) or inventory._virtue_locked(char, gamedata, item_id)):
        return None
    if d["slot"] == "ring":
        target = "ring1" if "ring1" not in char.equipped else ("ring2" if "ring2" not in char.equipped else "ring1")
    else:
        target = "amulet"
    char.equipped[target] = item_id
    return target


def test_guards_fail_under_mutation():
    gate = (test_one_ring_cannot_be_worn_on_both_fingers,
            test_wearing_the_ring_that_is_already_on_the_other_finger_is_refused_when_both_are_full)
    for probe in gate:
        assert not _swap(inventory, "equip_jewelry", _equip_jewelry_before_the_fix, (probe,)), probe.__name__
    nothing = lambda char: []                                              # 修法拿掉:份數減少不再卸多的那指
    trim = (test_dropping_one_of_two_worn_identical_rings_takes_the_second_finger_off,
            test_three_copies_on_two_fingers_keep_both_after_one_leaves,
            test_the_real_drop_flow_leaves_one_ring_worn_and_the_layers_right,
            test_selling_one_of_two_worn_rings_to_a_shop_leaves_one_worn,
            test_loading_an_old_save_with_a_ghost_second_ring_fixes_and_recomputes)
    for probe in trim:
        assert not _swap(inventory, "trim_surplus_rings", nothing, (probe,)), probe.__name__
    trim_all = lambda char: [char.equipped.pop(s) and s for s in ("ring1", "ring2") if s in char.equipped]   # 過度:不看份數全卸
    for probe in (test_three_copies_on_two_fingers_keep_both_after_one_leaves, test_loading_a_normal_save_changes_nothing):
        assert not _swap(inventory, "trim_surplus_rings", trim_all, (probe,)), probe.__name__


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
