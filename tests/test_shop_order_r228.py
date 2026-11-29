"""R228 商會門路:投資商店第二階改為「向商會訂貨」(不再擴大目錄)。

規則(使用者 2026-11-29「照建議」):
  ① 訂貨範圍:一般店 = 同省其他店明列的特產;省城(MAJOR_CITIES)= 全國各店明列的特產;本店目錄已有的不列。
  ② 價錢 = 下單當下買價 × 1.25(向上取整),下單時付清;不可取消、不退款。
  ③ 到貨 = 該店下次補貨時;回該店「取貨」免費;訂的貨不上架(別人偷不到)。
  ④ 每家店最多 5 張未取貨訂單(到貨了沒取也算)。
  ⑤ 同省沒有任何本店缺的貨的店(邊境四鎮)不賣第二階。

守衛:
  1. 範圍:獨立推導(不呼叫 world.orderable_items 的演算法)+ 逐項事實:只在別省才有的貨一般店訂不到、省城訂得到;
     不含本店目錄、不含規則注入的材料 / 空魂石、不重複。
  2. 價錢:== ceil(買價 × 5/4)(寫死 25%,常數被突變就紅)、永遠高於買價 / 賣價 / 銷贓價;預覽 = 實扣。
  3. 下單:即時扣款、單子的到貨時間 == 下單當下該店的補貨時點、貨架不動(偷不到);各種不能下單的原因都不動任何狀態。
  4. 張數:每店 5 張、到了沒取也算、各店各記、取貨後空出額度。
  5. 取貨:免費、只拿到貨的、背不下的留著、補貨後舊單仍在原時點到貨、補貨時點缺失 / 已過 / 壞值 → 絕不即時到貨。
  6. 存檔:往返(含 JSON)、舊檔缺欄 → 空、壞型別 / 壞項目丟棄;讀取端對壞單防禦。
  7. 真流程(action_shop):選項與標題、確認句價 == 選單價 == 實扣、key 命名空間 `order:`、取貨選項只在有到貨時出現、
     拒絕 / 金幣不足 / 單滿 / 階 0·1 / 邊境鎮。
  8. 突變下會紅(加價 / 張數 / 階數 / 範圍 / 取整 / 即時到貨 / 提早取貨 / 不扣款 / 單子存檔)。
"""
import io
import json
import math

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

import sim_economy as E
from tesrpg import main as M
from tesrpg.models.character import Character
from tesrpg.rng import RNG
from tesrpg.state import GameState
from tesrpg.systems import crime, inventory, world

gd = E.gd
_CITY = "bruma"               # 賽羅迪爾的一般城(法師公會);省城是 imperial_city
_TOWN = "dragon_bridge"       # 天際的鎮
_MAJOR = "imperial_city"      # 賽羅迪爾省城
_BORDER = "pale_garrison"     # 邊境鎮(四鎮賣的貨完全相同 → 沒東西可訂)
_ALL_SHOPS = [lid for lid in gd.world["locations"] if world.merchant_catalog(gd, lid)]


def _explicit(lid):
    return list(gd.location(lid).get("merchant_stock", []))


def _rule_goods():
    """由城鎮規則供應的貨(一般材料 / 高級材料 / 各級空魂石),獨立列舉自既有的規則常數。"""
    return (set(world._COMMON_MATERIALS) | set(world._HIGH_MATERIALS)
            | set(world._EMPTY_GEM_STOCK) | set(world._EMPTY_GEM_STOCK_MAJOR))


def _char(gold=500000, tier=2, loc=_CITY, **kw):
    c = E.make_char(**kw) if kw else E.make_char(5, 40)
    c.gold = gold
    c.location_id = loc
    if tier:
        c.shop_invest[loc] = tier
    return c


def _state(c, seed=3):
    st = GameState(player=c, rng=RNG(seed=seed), game_mode="adventure")
    world.ensure_stock(c, gd, c.location_id, st.time, st.rng)
    return st


def _now(st):
    return st.time.absolute_hours()


def _ceil_quarter(buy):
    """獨立的取整:buy × 5/4 向上取整(純整數運算,不碰常數與浮點)。"""
    return -(-buy * 5 // 4)


# --- 1 訂貨範圍 ---------------------------------------------------------------
def test_regular_shop_orders_only_from_its_own_province():
    """獨立推導:集合運算(同省其他店明列特產的聯集 − 本店目錄);再逐項檢查「只在別省賣」的貨一般店訂不到。"""
    for lid in _ALL_SHOPS:
        if lid in world.MAJOR_CITIES:
            continue
        prov = gd.location(lid)["province"]
        theirs = {i for o in _ALL_SHOPS if o != lid and gd.location(o)["province"] == prov for i in _explicit(o)}
        assert set(world.orderable_items(gd, lid)) == theirs - set(world.merchant_catalog(gd, lid)) - _rule_goods(), lid
    # 非空轉:找一件「只在某一省賣」的貨 → 該省其他一般店(本店沒有時)訂得到、別省一般店訂不到
    found = 0
    for item in {i for lid in _ALL_SHOPS for i in _explicit(lid)} - _rule_goods():
        sellers = [lid for lid in _ALL_SHOPS if item in _explicit(lid)]
        provs = {gd.location(s)["province"] for s in sellers}
        if len(provs) != 1:
            continue
        prov = provs.pop()
        for lid in _ALL_SHOPS:
            if lid in world.MAJOR_CITIES or item in world.merchant_catalog(gd, lid):
                continue
            got = item in world.orderable_items(gd, lid)
            assert got == (gd.location(lid)["province"] == prov), (item, lid)
            found += 1
    assert found > 200                                                                  # 掃了足夠多的(貨 × 店)組合


def test_province_capital_orders_from_the_whole_country():
    every = {i for lid in _ALL_SHOPS for i in _explicit(lid)}
    for city in world.MAJOR_CITIES:
        got = set(world.orderable_items(gd, city))
        assert got == every - set(world.merchant_catalog(gd, city)) - _rule_goods(), city
        same_province = {i for o in _ALL_SHOPS if o != city and gd.location(o)["province"] == gd.location(city)["province"]
                         for i in _explicit(o)}
        assert got > same_province - set(world.merchant_catalog(gd, city)) - _rule_goods(), city   # 嚴格多於「只看同省」:真的跨省
    # 具體:只在天際賣的貨,賽羅迪爾省城訂得到,賽羅迪爾一般城訂不到
    sky_only = [i for i in every - _rule_goods()
                if {gd.location(s)["province"] for s in _ALL_SHOPS if i in _explicit(s)} == {"天際"}
                and i not in world.merchant_catalog(gd, _MAJOR) and i not in world.merchant_catalog(gd, _CITY)]
    assert sky_only
    for i in sky_only:
        assert i in world.orderable_items(gd, _MAJOR) and i not in world.orderable_items(gd, _CITY), i


def test_scope_excludes_own_catalog_injected_materials_and_duplicates():
    for lid in _ALL_SHOPS:
        got = world.orderable_items(gd, lid)
        assert len(got) == len(set(got)), lid                                           # 不重複
        assert not set(got) & set(world.merchant_catalog(gd, lid)), lid                 # 不含本店目錄(本來就買得到)
        assert all(gd.item_or_none(i) for i in got), lid                                # 全是真實物品
    rule = _rule_goods()
    for lid in _ALL_SHOPS:
        assert not rule & set(world.orderable_items(gd, lid)), lid                      # 訂貨不得成為取得材料 / 魂石的後門
    # 資料事實(非空轉):帝都、馬卡斯在 merchant_stock 裡「碰巧明列」了高級錠材 → 同省一般店仍訂不到(高級材料只在大城)
    assert set(world._HIGH_MATERIALS) <= set(_explicit("imperial_city")) and "ebony_ingot" in _explicit("markarth")
    assert gd.location(_CITY)["province"] == gd.location("imperial_city")["province"] and "ebony_ingot" not in world.orderable_items(gd, _CITY)
    assert gd.location(_TOWN)["province"] == gd.location("markarth")["province"] and "ebony_ingot" not in world.orderable_items(gd, _TOWN)
    assert "moonstone_ingot" in _explicit("tava_oasis") and "moonstone_ingot" not in world.orderable_items(gd, "tava_oasis")
    for city in world.MAJOR_CITIES:
        assert set(world._HIGH_MATERIALS) <= set(world.merchant_catalog(gd, city))      # 省城本來就由規則供應(沒有損失)
    assert world.orderable_items(gd, "nowhere_at_all") == []                            # 不存在的地點 → 空


# --- 2 價錢 -------------------------------------------------------------------
def test_price_is_buy_price_plus_a_quarter_rounded_up_and_never_cheaper():
    assert world.ORDER_MARKUP == 0.25 and world.ORDER_MAX_OPEN == 5                      # 寫死:規則數字(被突變就紅)
    for label, kw in E.PROFILES:
        c = E.make_char(**kw)
        for iid in world.orderable_items(gd, _MAJOR):
            buy = world.buy_price(c, gd, iid)
            price = world.order_price(c, gd, iid)
            assert price == _ceil_quarter(buy), (label, iid, buy, price)
            assert price > buy, (label, iid)                                             # 訂貨永遠比現買貴(至少 1 金)
            assert price > world.sell_price(c, gd, iid) and price > world.fence_sell_price(c, gd, iid), (label, iid)
    c = E.make_char(5, 40)
    assert [world.order_price(c, gd, i) for i in ("healing_potion",)] == [_ceil_quarter(world.buy_price(c, gd, "healing_potion"))]


def test_price_does_not_depend_on_investment_or_orders_already_placed():
    c = _char(tier=0)
    iid = world.orderable_items(gd, _CITY)[0]
    p0 = world.order_price(c, gd, iid)
    c.shop_invest[_CITY] = 2
    st = _state(c)
    assert world.order_price(c, gd, iid) == p0
    for _ in range(3):
        assert world.place_order(c, gd, _CITY, iid, _now(st)) == p0                       # 下了幾張之後單價不變(不累進)


# --- 3 下單 -------------------------------------------------------------------
def test_place_order_pays_now_and_files_a_slip_due_at_the_next_restock_without_touching_the_shelf():
    c = _char()
    st = _state(c)
    shelf = {k: dict(v) if isinstance(v, dict) else v for k, v in c.shop_stock.items()}
    iid = world.orderable_items(gd, _CITY)[0]
    preview = world.order_price(c, gd, iid)
    g0, restock = c.gold, c.shop_restock_at[_CITY]
    assert restock == _now(st) + world.RESTOCK_HOURS                                      # 進店剛補貨 → 下次補貨 = 72 小時後
    assert world.place_order(c, gd, _CITY, iid, _now(st)) == preview and g0 - c.gold == preview   # 預覽 = 實扣
    assert c.shop_orders == {_CITY: [{"id": iid, "ready_at": restock}]}                  # 到貨 = 下次補貨時
    assert c.shop_stock == shelf and iid not in world.in_stock_items(c, gd, _CITY)       # 訂的貨不上架 → 偷不到
    assert world.stock_qty(c, _CITY, iid) == 0
    assert world.order_status(c, _CITY, _now(st)) == {"open": 1, "arrived": 0, "pending": 1, "next_in": world.RESTOCK_HOURS}
    assert world.order_lines(c, gd, _CITY, _now(st)) == [f"{gd.item_name(iid)} —— 還要 {world.RESTOCK_HOURS} 小時"]


def test_every_block_reason_leaves_state_untouched():
    iid = world.orderable_items(gd, _CITY)[0]
    own = world.merchant_catalog(gd, _CITY)[0]

    def snap(c):
        return (c.gold, json.dumps(c.shop_orders, sort_keys=True), json.dumps(c.shop_stock, sort_keys=True))
    cases = []
    c = _char(tier=1)                                                                     # 沒買商會門路
    st = _state(c)
    cases.append((c, st, iid, "tier"))
    c = _char(tier=0)
    st = _state(c)
    cases.append((c, st, iid, "tier"))
    c = _char()
    st = _state(c)
    cases.append((c, st, own, "unlisted"))                                                # 本店本來就賣
    cases.append((c, st, "ebony_ingot", "unlisted"))                                      # 規則注入的高級錠材(賽羅迪爾一般城不賣也不能訂)
    cases.append((c, st, "no_such_item", "unlisted"))
    c = _char()
    st = _state(c)
    for _ in range(world.ORDER_MAX_OPEN):
        assert world.place_order(c, gd, _CITY, iid, _now(st)) is not None
    cases.append((c, st, iid, "full"))
    c = _char(gold=0)
    st = _state(c)
    cases.append((c, st, iid, "gold"))
    c = _char(gold=world.order_price(_char(), gd, iid) - 1)
    st = _state(c)
    cases.append((c, st, iid, "gold"))
    for c, st, item, reason in cases:
        before = snap(c)
        assert world.order_block(c, gd, c.location_id, item) == reason, (item, reason)
        assert world.place_order(c, gd, c.location_id, item, _now(st)) is None, (item, reason)
        assert snap(c) == before, (item, reason)
    ok = _char(gold=world.order_price(_char(), gd, iid))                                   # 剛好夠 → 可以下
    assert world.order_block(ok, gd, _CITY, iid) is None and world.place_order(ok, gd, _CITY, iid, _now(_state(ok))) is not None
    assert ok.gold == 0


# --- 4 張數上限 ---------------------------------------------------------------
def test_five_open_slips_per_shop_arrived_ones_count_and_collecting_frees_room():
    c = _char()
    st = _state(c)
    items = world.orderable_items(gd, _CITY)
    for k in range(world.ORDER_MAX_OPEN):
        assert world.order_block(c, gd, _CITY, items[k]) is None, k
        assert world.place_order(c, gd, _CITY, items[k], _now(st)) is not None
    assert world.order_block(c, gd, _CITY, items[5]) == "full"
    st.time.advance(world.RESTOCK_HOURS)                                                   # 全部到貨了,但還沒取
    assert world.order_status(c, _CITY, _now(st))["arrived"] == world.ORDER_MAX_OPEN
    assert world.order_block(c, gd, _CITY, items[5]) == "full"                             # 到了沒取也算
    c.shop_invest[_TOWN] = 2                                                               # 各店各記:別家店額度獨立
    c.location_id = _TOWN
    assert world.order_block(c, gd, _TOWN, world.orderable_items(gd, _TOWN)[0]) is None
    c.location_id = _CITY
    taken = world.collect_orders(c, gd, _CITY, _now(st))
    assert len(taken) == world.ORDER_MAX_OPEN and world.order_block(c, gd, _CITY, items[5]) is None   # 取貨後空出


# --- 5 取貨 / 到貨 -------------------------------------------------------------
def test_collect_is_free_and_takes_only_arrived_slips():
    c = _char()
    st = _state(c)
    a, b = world.orderable_items(gd, _CITY)[:2]
    t0 = _now(st)
    assert world.place_order(c, gd, _CITY, a, t0) is not None
    st.time.advance(10)
    world.ensure_stock(c, gd, _CITY, st.time, st.rng)                                      # 還沒到補貨時點 → 補貨時點不變
    assert world.place_order(c, gd, _CITY, b, _now(st)) is not None
    assert [o["ready_at"] for o in c.shop_orders[_CITY]] == [t0 + 72, t0 + 72]
    g0, have_a, have_b = c.gold, inventory.count_item(c, a), inventory.count_item(c, b)
    assert world.collect_orders(c, gd, _CITY, t0 + 71) == []                               # 差一小時:什麼都不給
    assert len(c.shop_orders[_CITY]) == 2
    got = world.collect_orders(c, gd, _CITY, t0 + 72)                                      # 剛好到貨那一刻
    assert got == [a, b] and c.gold == g0                                                  # 免費
    assert inventory.count_item(c, a) == have_a + 1 and inventory.count_item(c, b) == have_b + 1
    assert _CITY not in c.shop_orders                                                      # 領完單子清掉
    assert world.collect_orders(c, gd, _CITY, t0 + 999) == []                              # 不會重複領


def test_collect_mixes_arrived_and_pending_and_drops_slips_for_unknown_items():
    c = _char()
    iid = world.orderable_items(gd, _CITY)[0]
    c.shop_orders = {_CITY: [{"id": iid, "ready_at": 100}, {"id": iid, "ready_at": 500},
                             {"id": "item_removed_from_data", "ready_at": 50}]}
    assert world.collect_orders(c, gd, _CITY, 200) == [iid]                                # 只領到貨的;資料裡沒有的舊單直接丟
    assert c.shop_orders == {_CITY: [{"id": iid, "ready_at": 500}]}


def test_collect_leaves_what_the_pack_cannot_carry():
    c = _char()
    items = [i for i in world.orderable_items(gd, _CITY) if gd.item(i)["weight"] > 0]
    light = min(items, key=lambda i: gd.item(i)["weight"])
    heavy = max(items, key=lambda i: gd.item(i)["weight"])
    assert gd.item(heavy)["weight"] >= 2 * gd.item(light)["weight"]
    while inventory.can_carry(c, gd, heavy):                                               # 塞到只剩放不下重貨的空間
        inventory.add_item(c, light, 1)
    if not inventory.can_carry(c, gd, light):
        inventory.remove_item(c, light, 1)
    assert inventory.can_carry(c, gd, light) and not inventory.can_carry(c, gd, heavy)
    c.shop_orders = {_CITY: [{"id": heavy, "ready_at": 0}, {"id": light, "ready_at": 0}]}
    assert world.collect_orders(c, gd, _CITY, 1) == [light]                                # 重的背不下 → 留著;輕的照領(不因前一件失敗而停)
    assert c.shop_orders == {_CITY: [{"id": heavy, "ready_at": 0}]}
    while not inventory.can_carry(c, gd, heavy):                                           # 騰出空間
        inventory.remove_item(c, light, 1)
    assert world.collect_orders(c, gd, _CITY, 1) == [heavy] and _CITY not in c.shop_orders


def test_old_slips_still_arrive_at_their_own_time_after_later_restocks():
    c = _char()
    st = _state(c)
    iid = world.orderable_items(gd, _CITY)[0]
    r1 = c.shop_restock_at[_CITY]
    world.place_order(c, gd, _CITY, iid, _now(st))
    st.time.advance(200)                                                                   # 過了好幾輪補貨
    world.ensure_stock(c, gd, _CITY, st.time, st.rng)
    assert c.shop_restock_at[_CITY] > r1                                                   # 店補過貨了
    assert world.order_status(c, _CITY, _now(st))["arrived"] == 1                          # 舊單照原時點到貨,沒被新補貨時點推遲
    assert world.place_order(c, gd, _CITY, iid, _now(st)) is not None
    assert [o["ready_at"] for o in c.shop_orders[_CITY]] == [r1, c.shop_restock_at[_CITY]]  # 新單用新的補貨時點
    st.time.advance(25)                                                                    # 週期中途再下一張:到貨 = 當期補貨時點,不是再等一整輪
    assert world.place_order(c, gd, _CITY, iid, _now(st)) is not None
    assert c.shop_orders[_CITY][-1]["ready_at"] == c.shop_restock_at[_CITY] < _now(st) + world.RESTOCK_HOURS


def test_a_missing_stale_or_corrupt_restock_clock_never_makes_an_order_arrive_instantly():
    c = _char()
    now = 5000
    for clock in (None, "missing", now, now - 5, 0, -1, float("nan"), float("inf"), "x", True, [1]):
        c.shop_restock_at = {} if clock == "missing" else {_CITY: clock}
        assert world.order_eta(c, _CITY, now) == now + world.RESTOCK_HOURS, clock
    c.shop_restock_at = {_CITY: now + 7}
    assert world.order_eta(c, _CITY, now) == now + 7
    c.shop_restock_at = {_CITY: now + 7.9}
    assert world.order_eta(c, _CITY, now) == now + 7                                       # 浮點壞值 → 整數小時
    c.shop_restock_at = {}
    iid = world.orderable_items(gd, _CITY)[0]
    assert world.place_order(c, gd, _CITY, iid, now) is not None                           # 沒補貨時點也能下單,一輪後到貨
    assert c.shop_orders[_CITY][0]["ready_at"] == now + world.RESTOCK_HOURS


def test_orders_are_kept_per_shop():
    c = _char()
    c.shop_invest[_TOWN] = 2
    st = _state(c)
    a = world.orderable_items(gd, _CITY)[0]
    world.place_order(c, gd, _CITY, a, _now(st))
    b = world.orderable_items(gd, _TOWN)[0]
    c.location_id = _TOWN
    world.ensure_stock(c, gd, _TOWN, st.time, st.rng)
    world.place_order(c, gd, _TOWN, b, _now(st))
    assert [o["id"] for o in c.shop_orders[_CITY]] == [a] and [o["id"] for o in c.shop_orders[_TOWN]] == [b]
    st.time.advance(100)
    assert world.collect_orders(c, gd, _TOWN, _now(st)) == [b] and [o["id"] for o in c.shop_orders[_CITY]] == [a]   # 在 A 取貨不影響 B 的單


# --- 6 存檔 -------------------------------------------------------------------
def test_save_round_trip_through_json_old_saves_and_bad_values():
    c = _char()
    iid = world.orderable_items(gd, _CITY)[0]
    c.shop_orders = {_CITY: [{"id": iid, "ready_at": 123}, {"id": iid, "ready_at": 456}]}
    d = json.loads(json.dumps(c.to_dict()))                                                # 真的走 JSON(存檔路徑)
    assert d["shop_orders"] == c.shop_orders
    assert Character.from_dict(dict(d)).shop_orders == c.shop_orders
    old = dict(d)
    old.pop("shop_orders")
    assert Character.from_dict(old).shop_orders == {}                                      # 舊存檔缺欄 → 空
    for junk in ([], ["x"], "x", None, 5, True, [[_CITY, []]]):
        bad = dict(d)
        bad["shop_orders"] = junk
        assert Character.from_dict(bad).shop_orders == {}, junk                            # 壞型別 → 空
    inf, nan = float("inf"), float("nan")
    messy = dict(d)
    messy["shop_orders"] = {
        _CITY: [{"id": iid, "ready_at": 7.9},                    # 浮點 → 7
                {"id": iid, "ready_at": True}, {"id": iid, "ready_at": "5"}, {"id": iid, "ready_at": None},
                {"id": iid, "ready_at": nan}, {"id": iid, "ready_at": inf}, {"id": iid, "ready_at": -inf},
                {"id": iid}, {"ready_at": 5}, {"id": 3, "ready_at": 5}, {"id": None, "ready_at": 5},
                "junk", 7, None, ["id", 5]],
        _TOWN: "not a list", "empty": [], "allbad": [{"id": iid}], 3: [{"id": iid, "ready_at": 1}],
    }
    kept = Character.from_dict(messy).shop_orders
    assert kept == {_CITY: [{"id": iid, "ready_at": 7}]}, kept                             # 只留一張好單;空店不留;非字串店 id 丟
    first_bad = dict(d)                                                                    # 壞店 / 壞單排在好的「前面」也不影響後面(審查:continue→break 曾存活)
    first_bad["shop_orders"] = {3: [{"id": iid, "ready_at": 1}], "nolist": "x", "empty": [],
                                _CITY: ["junk", {"id": iid}, {"id": iid, "ready_at": 5}]}
    assert Character.from_dict(first_bad).shop_orders == {_CITY: [{"id": iid, "ready_at": 5}]}


def test_read_side_ignores_corrupt_slips_even_if_they_slip_past_loading():
    c = _char()
    iid = world.orderable_items(gd, _CITY)[0]
    c.shop_orders = {_CITY: ["junk", {"id": iid}, {"id": 3, "ready_at": 1}, {"id": iid, "ready_at": float("nan")},
                             {"id": iid, "ready_at": True}, {"id": iid, "ready_at": 5.0}]}
    assert world.order_status(c, _CITY, 10) == {"open": 1, "arrived": 1, "pending": 0, "next_in": None}
    assert world.order_status(c, _TOWN, 10)["open"] == 0
    c.shop_orders = ["not a dict"]
    assert world.order_status(c, _CITY, 10) == {"open": 0, "arrived": 0, "pending": 0, "next_in": None}   # 不崩


def test_order_status_counts_arrived_at_the_boundary_and_reports_the_earliest_pending_slip():
    """審查:order_status 的 min(pending)→max(pending) 曾存活(測試只有 1 張未到貨單)。"""
    c = _char()
    a, b = world.orderable_items(gd, _CITY)[:2]
    c.shop_orders = {_CITY: [{"id": a, "ready_at": 150}, {"id": b, "ready_at": 120},
                             {"id": a, "ready_at": 100}, {"id": b, "ready_at": 90}]}
    assert world.order_status(c, _CITY, 100) == {"open": 4, "arrived": 2, "pending": 2, "next_in": 20}   # ready_at == now 算已到貨;最近一張 = 較小者
    assert world.order_status(c, _CITY, 120) == {"open": 4, "arrived": 3, "pending": 1, "next_in": 30}
    assert world.order_status(c, _CITY, 150) == {"open": 4, "arrived": 4, "pending": 0, "next_in": None}
    st = _state(c)
    now = _now(st)
    c.shop_orders = {_CITY: [{"id": a, "ready_at": now + 50}, {"id": b, "ready_at": now + 20}]}
    script = _shop(st, [None])
    assert "訂單 2 張未到貨(最近一張約 20 小時後)" in script.menus[0][0]                  # 真流程標題也取較小者


def test_order_lines_mark_arrived_and_pending_slips_exactly():
    c = _char()
    a, b = world.orderable_items(gd, _CITY)[:2]
    c.shop_orders = {_CITY: [{"id": a, "ready_at": 100}, {"id": b, "ready_at": 101}, {"id": a, "ready_at": 200}]}
    na, nb = gd.item_name(a), gd.item_name(b)
    assert world.order_lines(c, gd, _CITY, 100) == [f"{na} —— 已到貨", f"{nb} —— 還要 1 小時", f"{na} —— 還要 100 小時"]   # 邊界 == now 算已到貨
    assert world.order_lines(c, gd, _TOWN, 100) == []


def test_collect_keeps_going_past_a_slip_for_a_removed_item_in_the_middle():
    """審查:collect_orders 的 continue→break 曾存活(不明物品單排在清單最後)—— 這裡把它放在中間,後面的好單不得被弄丟。"""
    c = _char()
    a, b = world.orderable_items(gd, _CITY)[:2]
    c.shop_orders = {_CITY: [{"id": a, "ready_at": 0}, {"id": "item_removed_from_data", "ready_at": 0}, {"id": b, "ready_at": 0}]}
    assert world.collect_orders(c, gd, _CITY, 1) == [a, b] and _CITY not in c.shop_orders


def test_a_non_dict_order_book_is_reset_before_any_gold_is_taken():
    """審查 nit:書本欄位壞型別時,place_order 原本先扣錢才在寫單時炸(金幣 100000 → 99953)。"""
    c = _char()
    st = _state(c)
    iid = world.orderable_items(gd, _CITY)[0]
    c.shop_orders = ["x"]
    g0 = c.gold
    price = world.place_order(c, gd, _CITY, iid, _now(st))
    assert price is not None and g0 - c.gold == price
    assert c.shop_orders == {_CITY: [{"id": iid, "ready_at": c.shop_restock_at[_CITY]}]}
    c.shop_orders = ["y"]
    assert world.collect_orders(c, gd, _CITY, 10 ** 12) == [] and c.shop_orders == {}


# --- 7 真流程 -----------------------------------------------------------------
class _Script:
    def __init__(self, picks, confirm_to=True):
        self.picks, self.confirm_to = list(picks), confirm_to
        self.menus, self.confirms, self.messages, self.backs = [], [], [], []

    def menu(self, title, options, allow_back=False, **kw):
        self.menus.append((title, [tuple(o) for o in options]))
        self.backs.append(allow_back)
        return self.picks.pop(0) if self.picks else None

    def confirm(self, prompt, *a, **kw):
        self.confirms.append(prompt)
        return self.confirm_to

    def message(self, text, *a, **kw):
        self.messages.append(text)


def _shop(state, picks, confirm_to=True):
    script = _Script(picks, confirm_to)
    real = (ui.menu, ui.confirm, ui.message)
    ui.menu, ui.confirm, ui.message = script.menu, script.confirm, script.message
    try:
        M.action_shop(state, gd)
    finally:
        ui.menu, ui.confirm, ui.message = real
    return script


def _keys(menu):
    return [o[0] for o in menu[1]]


def test_real_flow_order_round_trip_prices_titles_and_slips():
    c = _char()
    st = _state(c)
    iid = world.orderable_items(gd, _CITY)[0]
    price = world.order_price(c, gd, iid)
    g0, ready = c.gold, c.shop_restock_at[_CITY]
    script = _shop(st, ["order", f"{M._ORDER_KEY}{iid}", None, None])
    main0, order0, order1, main1 = script.menus
    assert "order" in _keys(main0) and "collect" not in _keys(main0)                       # 沒到貨 → 不出現取貨
    assert "invest" not in _keys(main0) and "店面:商會門路" in main0[0] and "訂單" not in main0[0]
    assert _keys(order0) == [f"{M._ORDER_KEY}{i}" for i in world.orderable_items(gd, _CITY)]   # 選單 = 可訂清單(同順序)
    label = next(o[1] for o in order0[1] if o[0] == f"{M._ORDER_KEY}{iid}")
    assert f"— {price} 金" in label and gd.item_name(iid) in label                         # 標籤價 = order_price
    assert "本店未取貨 0/5 張" in order0[0] and "+25%" in order0[0] and f"約 {world.RESTOCK_HOURS} 小時後到貨" in order0[0]
    assert len(script.confirms) == 1 and f"{price} 金" in script.confirms[0] and "不可取消、不退款" in script.confirms[0]
    assert g0 - c.gold == price                                                            # 確認句價 = 標籤價 = 實扣
    assert c.shop_orders == {_CITY: [{"id": iid, "ready_at": ready}]}
    assert "本店未取貨 1/5 張" in order1[0]                                                 # 連續下單:額度即時更新
    assert f"訂單 1 張未到貨(最近一張約 {world.RESTOCK_HOURS} 小時後)" in main1[0]          # 標題顯示未到貨張數與等候時數
    assert any("你向商會訂了" in m and str(price) in m for m in script.messages)
    assert script.backs == [True, True, True, True]                                        # 商店 / 訂貨選單都要有返回鍵(審查:allow_back 改 False 曾存活)


def test_real_flow_collect_option_exists_only_when_something_arrived():
    c = _char()
    st = _state(c)
    iid = world.orderable_items(gd, _CITY)[0]
    world.place_order(c, gd, _CITY, iid, _now(st))
    st.time.advance(world.RESTOCK_HOURS)                                                    # 剛好到貨;進店會順便補貨
    have, g0 = inventory.count_item(c, iid), c.gold
    script = _shop(st, ["collect", None])
    main0, main1 = script.menus
    assert ("collect", "取貨(1 件已到)") in main0[1]
    assert "訂單" not in main0[0]                                                           # 已到貨的不再算「未到貨」
    assert inventory.count_item(c, iid) == have + 1 and c.gold == g0                       # 免費入包
    assert "collect" not in _keys(main1) and _CITY not in c.shop_orders                     # 領完選項消失
    assert any("取回了訂的貨" in m and gd.item_name(iid) in m for m in script.messages)


def test_real_flow_collect_message_counts_duplicates_and_an_empty_collect_says_so():
    c = _char()
    st = _state(c)
    iid = world.orderable_items(gd, _CITY)[0]
    c.shop_orders = {_CITY: [{"id": iid, "ready_at": 0}, {"id": iid, "ready_at": 0}]}
    script = _shop(st, ["collect", None])
    assert any("取回了訂的貨" in m and f"{gd.item_name(iid)} ×2" in m for m in script.messages)   # 同一件兩張 → ×2
    msgs, real = [], ui.message
    ui.message = lambda text, *a, **k: msgs.append(text)
    try:
        M._shop_collect(st, gd)                                                             # 什麼都沒到貨(直接呼叫;選單在沒到貨時不給取貨)
    finally:
        ui.message = real
    assert msgs == ["目前沒有已到貨的訂單。"]


def test_real_flow_lists_existing_slips_once_when_opening_the_order_menu():
    c = _char()
    st = _state(c)
    items = world.orderable_items(gd, _CITY)
    world.place_order(c, gd, _CITY, items[0], _now(st))                                     # 已下 1 張
    script = _shop(st, ["order", f"{M._ORDER_KEY}{items[1]}", f"{M._ORDER_KEY}{items[2]}", None, None])
    intro = [m for m in script.messages if m.startswith("已下的訂單:")]
    assert len(intro) == 1 and gd.item_name(items[0]) in intro[0] and f"還要 {world.RESTOCK_HOURS} 小時" in intro[0]   # 只講一次(連下兩張也一樣)
    assert len(c.shop_orders[_CITY]) == 3
    fresh = _char()
    script = _shop(_state(fresh), ["order", None, None])
    assert not [m for m in script.messages if m.startswith("已下的訂單:")]                   # 沒有舊單就不講


def test_order_menu_labels_carry_no_ownership_tags():
    """審查:訂貨清單沿用 ui.item_label,玩家持有同款贓物時會顯示「(贓物)」,讓人誤以為訂來的也是贓物。"""
    c = _char()
    st = _state(c)
    iid = next(i for i in world.orderable_items(gd, _CITY) if gd.item(i)["kind"] == "weapon")
    inventory.add_item(c, iid, 2)
    inventory.mark_stolen(c, iid, 1)
    c.weapon = iid
    default = ui.item_label(gd, c, iid)
    assert "手持" in default and "贓物" in default                                           # 預設行為不變(非空轉)
    script = _shop(st, ["order", None, None])
    label = next(o[1] for o in script.menus[1][1] if o[0] == f"{M._ORDER_KEY}{iid}")
    assert gd.item_name(iid) in label and not any(t in label for t in ("手持", "穿戴", "贓物"))


def test_wanted_players_cannot_collect_until_the_bounty_is_cleared():
    """與 R226 一致:賞金 ≥ 封店線 → 進不了店,已付款、已到貨的單暫時領不到(單仍在);洗清賞金後可取。審查員指出此互動不在原決定清單 → 以測試記錄。"""
    c = _char()
    st = _state(c)
    iid = world.orderable_items(gd, _CITY)[0]
    c.shop_orders = {_CITY: [{"id": iid, "ready_at": 0}]}
    prov = crime.province_of(c, gd)
    c.bounties[prov] = crime.SHOP_REFUSE_BOUNTY
    script = _shop(st, ["collect"])
    assert script.menus == [] and any("不做你的生意" in m for m in script.messages)
    assert c.shop_orders == {_CITY: [{"id": iid, "ready_at": 0}]}
    crime.clear_bounty(c, prov)
    script = _shop(st, ["collect", None])
    assert ("collect", "取貨(1 件已到)") in script.menus[0][1] and _CITY not in c.shop_orders


def test_real_flow_pending_slips_are_shown_in_the_title_but_have_no_collect_option():
    c = _char()
    st = _state(c)
    items = world.orderable_items(gd, _CITY)
    world.place_order(c, gd, _CITY, items[0], _now(st))
    st.time.advance(30)
    script = _shop(st, [None])
    assert "collect" not in _keys(script.menus[0])
    assert f"訂單 1 張未到貨(最近一張約 {world.RESTOCK_HOURS - 30} 小時後)" in script.menus[0][0]


def test_real_flow_leftover_message_when_the_pack_is_full():
    c = _char()
    st = _state(c)
    light = min((i for i in world.orderable_items(gd, _CITY) if gd.item(i)["weight"] > 0), key=lambda i: gd.item(i)["weight"])
    while inventory.can_carry(c, gd, light):                                               # 塞滿
        inventory.add_item(c, light, 1)
    c.shop_orders = {_CITY: [{"id": light, "ready_at": 0}]}
    script = _shop(st, ["collect", None])
    assert any("背負不下" in m for m in script.messages) and c.shop_orders == {_CITY: [{"id": light, "ready_at": 0}]}
    assert ("collect", "取貨(1 件已到)") in script.menus[0][1] and ("collect", "取貨(1 件已到)") in script.menus[1][1]   # 沒領掉 → 選項還在


def test_real_flow_order_menu_keys_never_collide_with_item_panels():
    """R199 / R201 教訓:裸物品 id 當選單 key 會被畫面上殘留的買 / 賣貨面板列接管。訂貨選單一律 `order:` 前綴。"""
    assert M._ORDER_KEY == "order:" and M._ORDER_KEY != M._STEAL_KEY
    for loc in (_CITY, _MAJOR, _TOWN):
        c = _char(loc=loc)
        st = _state(c)
        script = _shop(st, ["order", None, None])
        order_menu = script.menus[1]
        assert order_menu[1] and all(k.startswith(M._ORDER_KEY) for k in _keys(order_menu)), loc
        assert not set(_keys(order_menu)) & set(gd.items), loc                               # 沒有任何 key 等於裸物品 id
        assert not set(_keys(order_menu)) & {"buy", "sell", "steal", "invest", "order", "collect"}, loc


def test_real_flow_declined_poor_and_full_change_nothing():
    c = _char()
    st = _state(c)
    iid = world.orderable_items(gd, _CITY)[0]
    before = (c.gold, dict(c.shop_orders))
    script = _shop(st, ["order", f"{M._ORDER_KEY}{iid}", None, None], confirm_to=False)    # 在確認句說不
    assert (c.gold, c.shop_orders) == before and len(script.confirms) == 1
    assert len(script.menus) == 4 and script.menus[2][0].startswith("向商會訂哪樣貨")        # 說不之後回到訂貨選單(不是被踢出去)
    price = world.order_price(c, gd, iid)
    poor = _char(gold=price - 1)
    st2 = _state(poor)
    script = _shop(st2, ["order", f"{M._ORDER_KEY}{iid}", None, None])
    assert poor.gold == price - 1 and not poor.shop_orders and not script.confirms           # 錢不夠:不問確認、不動狀態
    assert any("金幣不足" in m for m in script.messages)
    assert len(script.menus) == 4 and script.menus[2][0].startswith("向商會訂哪樣貨")        # 錢不夠之後也回到訂貨選單
    full = _char()
    st3 = _state(full)
    for _ in range(world.ORDER_MAX_OPEN):
        world.place_order(full, gd, _CITY, iid, _now(st3))
    g_full = full.gold
    script = _shop(st3, ["order", None])
    assert len(script.menus) == 2 and script.menus[1][0].startswith("商店")                  # 單滿:根本不開訂貨選單,直接回商店
    assert any("訂單已滿" in m for m in script.messages) and full.gold == g_full
    assert f"本店未取貨 {world.ORDER_MAX_OPEN}/{world.ORDER_MAX_OPEN} 張" in dict(script.menus[0][1])["order"]


def test_real_flow_state_changed_between_menu_and_confirm_is_refused_gracefully():
    """防禦分支:選單畫出後、確認前狀態被改(模擬 order_block 改回不可下)→ 訊息 + 回訂貨選單,不問確認、不扣款。"""
    c = _char()
    st = _state(c)
    iid = world.orderable_items(gd, _CITY)[0]
    real, before = world.order_block, c.gold
    world.order_block = lambda *a, **k: "unlisted"
    try:
        script = _shop(st, ["order", f"{M._ORDER_KEY}{iid}", None, None])
    finally:
        world.order_block = real
    assert any("現在下不了" in m for m in script.messages) and not script.confirms
    assert len(script.menus) == 4 and script.menus[2][0].startswith("向商會訂哪樣貨")
    assert c.gold == before and not c.shop_orders


def test_real_flow_shops_without_the_second_tier_offer_no_order_or_collect():
    for tier in (0, 1):
        c = _char(tier=tier)
        st = _state(c)
        script = _shop(st, [None])
        assert not {"order", "collect"} & set(_keys(script.menus[0])), tier
        assert "訂單" not in script.menus[0][0]
    barren = _char(tier=2, loc=_BORDER)                                                     # 舊檔:邊境鎮已買第 2 階(不退錢)→ 沒東西可訂就不出選項
    st = _state(barren)
    script = _shop(st, [None])
    assert not {"order", "collect", "invest"} & set(_keys(script.menus[0]))
    b1 = _char(tier=1, loc=_BORDER)
    script = _shop(_state(b1), [None])
    assert "invest" not in _keys(script.menus[0])                                           # 買到第 1 階就到頂(第 2 階不賣)
    b0 = _char(tier=0, loc=_BORDER)
    script = _shop(_state(b0), [None])
    assert dict(script.menus[0][1])["invest"].startswith("投資這家店:擴充貨架")               # 第 1 階照賣


def test_ordered_goods_cannot_be_stolen_in_the_real_steal_menu():
    c = _char()
    st = _state(c)
    iid = world.orderable_items(gd, _CITY)[0]
    world.place_order(c, gd, _CITY, iid, _now(st))
    script = _shop(st, ["steal", None, None])
    steal_menu = script.menus[1]
    assert steal_menu[1] and all(k.startswith(M._STEAL_KEY) for k in _keys(steal_menu))
    assert f"{M._STEAL_KEY}{iid}" not in _keys(steal_menu)                                  # 訂的貨不在貨架上 → 行竊選單沒有它
    st.time.advance(500)
    world.ensure_stock(c, gd, _CITY, st.time, st.rng)                                       # 重新補貨後也不會因為有單就上架
    assert iid not in c.shop_stock[_CITY]


# --- 8 突變 -------------------------------------------------------------------
def _swap(obj, attr, value, probes):
    """把 obj.attr 換成壞的 value 後跑 probes;回 True = 突變存活(所有探針都沒紅 = 守衛有洞)。"""
    old = getattr(obj, attr)
    setattr(obj, attr, value)
    try:
        for probe in probes:
            probe()
    except AssertionError:
        return False
    finally:
        setattr(obj, attr, old)
    return True


def test_guards_fail_under_mutation():
    price_probes = (test_price_is_buy_price_plus_a_quarter_rounded_up_and_never_cheaper,
                    test_place_order_pays_now_and_files_a_slip_due_at_the_next_restock_without_touching_the_shelf)
    assert not _swap(world, "ORDER_MARKUP", 0.0, price_probes)
    assert not _swap(world, "ORDER_MARKUP", 0.5, price_probes)
    assert not _swap(world, "ORDER_MAX_OPEN", 3, (test_five_open_slips_per_shop_arrived_ones_count_and_collecting_frees_room,
                                                  test_price_is_buy_price_plus_a_quarter_rounded_up_and_never_cheaper))
    assert not _swap(world, "ORDER_MAX_OPEN", 9, (test_five_open_slips_per_shop_arrived_ones_count_and_collecting_frees_room,
                                                  test_price_is_buy_price_plus_a_quarter_rounded_up_and_never_cheaper))
    tier_probes = (test_every_block_reason_leaves_state_untouched, test_real_flow_shops_without_the_second_tier_offer_no_order_or_collect)
    assert not _swap(world, "SHOP_ORDER_TIER", 1, tier_probes)
    assert not _swap(world, "SHOP_ORDER_TIER", 3, (test_every_block_reason_leaves_state_untouched, test_real_flow_order_round_trip_prices_titles_and_slips))

    real_buy = world.buy_price                                                              # 價錢:沒加價 / 無條件捨去 / 四捨五入
    assert not _swap(world, "order_price", lambda ch, g, i: real_buy(ch, g, i), price_probes)
    assert not _swap(world, "order_price", lambda ch, g, i: int(real_buy(ch, g, i) * 1.25), (test_price_is_buy_price_plus_a_quarter_rounded_up_and_never_cheaper,))
    assert not _swap(world, "order_price", lambda ch, g, i: round(real_buy(ch, g, i) * 1.25), (test_price_is_buy_price_plus_a_quarter_rounded_up_and_never_cheaper,))

    real_scope = world.orderable_items                                                      # 範圍:忽略省界 / 含本店目錄 / 省城也只看同省
    everywhere = lambda g, lid: [i for o, d in g.world["locations"].items() if o != lid for i in d.get("merchant_stock", [])]   # noqa: E731
    assert not _swap(world, "orderable_items", everywhere, (test_regular_shop_orders_only_from_its_own_province,))
    assert not _swap(world, "orderable_items", lambda g, lid: list(real_scope(g, lid)) + list(g.world["locations"][lid].get("merchant_stock", [])),
                     (test_scope_excludes_own_catalog_injected_materials_and_duplicates,))
    assert not _swap(world, "orderable_items", lambda g, lid: list(real_scope(g, lid)) + ["ebony_ingot"],
                     (test_scope_excludes_own_catalog_injected_materials_and_duplicates, test_every_block_reason_leaves_state_untouched))
    assert not _swap(world, "MAJOR_CITIES", frozenset(), (test_province_capital_orders_from_the_whole_country,))
    assert not _swap(world, "_SUPPLY_RULE_GOODS", frozenset(), (test_scope_excludes_own_catalog_injected_materials_and_duplicates,
                                                               test_regular_shop_orders_only_from_its_own_province))   # 沒扣掉規則供應的貨 → 高級錠材從後門流出

    real_eta = world.order_eta                                                              # 到貨:即時到貨 / 一律下個補貨週期
    assert not _swap(world, "order_eta", lambda ch, lid, now: now, (test_place_order_pays_now_and_files_a_slip_due_at_the_next_restock_without_touching_the_shelf,
                                                                    test_a_missing_stale_or_corrupt_restock_clock_never_makes_an_order_arrive_instantly))
    assert not _swap(world, "order_eta", lambda ch, lid, now: now + world.RESTOCK_HOURS,
                     (test_old_slips_still_arrive_at_their_own_time_after_later_restocks, test_collect_is_free_and_takes_only_arrived_slips))

    real_collect, real_place = world.collect_orders, world.place_order
    def early(ch, g, lid, now):                                                            # noqa: E306  取貨不看到貨時間
        return real_collect(ch, g, lid, 10 ** 12)
    assert not _swap(world, "collect_orders", early, (test_collect_is_free_and_takes_only_arrived_slips,))

    def charges_for_pickup(ch, g, lid, now):                                               # noqa: E306  取貨要錢
        got = real_collect(ch, g, lid, now)
        ch.gold -= 1 if got else 0
        return got
    assert not _swap(world, "collect_orders", charges_for_pickup, (test_collect_is_free_and_takes_only_arrived_slips,))

    def free_order(ch, g, lid, iid, now):                                                  # noqa: E306  下單不扣款
        gold = ch.gold
        r = real_place(ch, g, lid, iid, now)
        ch.gold = gold
        return r
    assert not _swap(world, "place_order", free_order, (test_place_order_pays_now_and_files_a_slip_due_at_the_next_restock_without_touching_the_shelf,))

    def on_shelf(ch, g, lid, iid, now):                                                    # noqa: E306  訂的貨偷偷上架(偷得到)
        r = real_place(ch, g, lid, iid, now)
        if r is not None:
            ch.shop_stock.setdefault(lid, {})[iid] = ch.shop_stock.get(lid, {}).get(iid, 0) + 1
        return r
    assert not _swap(world, "place_order", on_shelf, (test_place_order_pays_now_and_files_a_slip_due_at_the_next_restock_without_touching_the_shelf,))

    import tesrpg.models.character as CM                                                    # 存檔:載入不夾限
    assert not _swap(CM, "_clean_shop_orders", lambda raw: raw if isinstance(raw, dict) else {},
                     (test_save_round_trip_through_json_old_saves_and_bad_values,))
    assert not _swap(CM, "_clean_shop_orders", lambda raw: {}, (test_save_round_trip_through_json_old_saves_and_bad_values,))   # 全丟 → 往返紅
    assert math.isclose(world.ORDER_MARKUP, 0.25)                                           # 各突變後常數確實還原


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_shop_order_r228 OK")
