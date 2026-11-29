"""R230 經濟介面摩擦 tripwire(R229 整體評估落地:價格夾限 R223 / R225 ③ 是對「介面摩擦」的保險)。

背景:評估「經濟規則是否因把中間成本當 0 而設計過頭」發現 —— 去掉夾限後,R110「商店買 → 銷贓賣」迴圈在現行介面下每點擊只有個位數到十幾金
(地城樂觀基準 89),但那是靠買賣介面的摩擦(每型貨 2~4 次點擊、沒有一鍵全買全賣)。一旦加了批次交易,同一個迴圈每點擊衝到 46~290,
夾限就是承重牆。這個模組把「摩擦」變成會紅的守衛:任何 QoL 讓買賣更省點擊或加了批次入口,這裡就紅,逼著重評夾限
(handoff R230;sim_economy 第 11 段印數字)。

守衛:
  1. 買貨:清單連續停留(模式選單不重出現);每型貨 = 選單 1 次 +(庫存 ≥ 2 才有的)數量提示 1 次;庫存 1 件只有選單。
  2. 賣給商店:同上;賣出只有 1 件且底價 ≥ SELL_CONFIRM_VALUE 的多 1 次確認;數量提示預設「全部」但仍要過這一關。
  3. 銷贓:同賣給商店。
  4. 沒有批次入口:各選單的 key 只能是物品 id(或已知的模式白名單),標籤沒有「一鍵 / 全部賣 / 全買 / 批次」。
  5. sim_economy 的點擊模型常數 = 這裡量到的真實摩擦(對帳);現行介面下去夾限迴圈仍在守衛線以下。
"""
import io

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

import sim_economy as E
from tesrpg import main as M
from tesrpg.rng import RNG
from tesrpg.state import GameState
from tesrpg.systems import inventory, world

gd = E.gd
_LOC = "whiterun"
_SHOP_MODE_KEYS = {"buy", "sell", "steal", "invest", "order", "collect", "freight", "deliver"}   # action_shop 模式選單的全部 key(寫死白名單)
_FENCE_MODE_KEYS = {"sell", "buy"}
_BULK_WORDS = ("一鍵", "全部賣", "全部買", "全部銷", "全賣", "全買", "批次", "一次賣", "一次買")


class _Script:
    def __init__(self, picks, ints=()):
        self.picks, self.ints = list(picks), list(ints)
        self.menus, self.asks, self.confirms, self.messages = [], [], [], []

    def menu(self, title, options, allow_back=False, **kw):
        self.menus.append((title, [tuple(o) for o in options], allow_back))
        return self.picks.pop(0) if self.picks else None

    def confirm(self, prompt, *a, **kw):
        self.confirms.append(prompt)
        return True

    def ask_int(self, prompt, default, lo, hi):
        self.asks.append((prompt, default, lo, hi))
        return self.ints.pop(0) if self.ints else default

    def message(self, text, *a, **kw):
        self.messages.append(text)


def _run(fn, *args, picks=(), ints=()):
    script = _Script(picks, ints)
    real = (ui.menu, ui.confirm, ui.ask_int, ui.message, ui.item_compare_panel)
    ui.menu, ui.confirm, ui.ask_int, ui.message = script.menu, script.confirm, script.ask_int, script.message
    ui.item_compare_panel = lambda *a, **k: None
    try:
        fn(*args)
    finally:
        ui.menu, ui.confirm, ui.ask_int, ui.message, ui.item_compare_panel = real
    return script


def _state():
    c = E.make_char(mercantile=5, personality=40)
    c.gold, c.location_id = 100000, _LOC
    return GameState(player=c, rng=RNG(seed=3), game_mode="adventure")


def _cheap_ids(n):
    """whiterun 目錄裡底價 < SELL_CONFIRM_VALUE、很輕、不是起手背包已有的物品 id(排序後取前 n 個,決定性)。
    買貨清單只列目錄裡的貨,所以買 / 賣 / 銷三組測試都用這一批。"""
    owned = {s["id"] for s in _state().player.inventory}
    out = []
    for iid in sorted(world.merchant_catalog(gd, _LOC)):
        d = gd.items[iid]
        if iid in owned or d.get("no_sell") or d.get("freight") or not (0 < d.get("value", 0) < M.SELL_CONFIRM_VALUE):
            continue
        if d.get("weight", 1) <= 1 and d.get("kind") not in ("weapon", "armor", "shield"):
            out.append(iid)
        if len(out) == n:
            break
    assert len(out) == n
    return out


def _dear_id():
    """whiterun 目錄裡底價 ≥ SELL_CONFIRM_VALUE 的貨(目前是鋼製胸甲);買 / 賣都用它。"""
    dear = [i for i in sorted(world.merchant_catalog(gd, _LOC)) if gd.items[i].get("value", 0) >= M.SELL_CONFIRM_VALUE]
    assert dear, "whiterun 目錄沒有高價貨 → 換一家有高價貨的店"
    return dear[0]


def _shelf(st, stock: dict):
    """把店裡的架上庫存換成指定的(先讓 ensure_stock 跑過一次,補貨時點在未來 → 進店不會重抽)。"""
    c = st.player
    world.ensure_stock(c, gd, _LOC, st.time, st.rng)
    c.shop_stock[_LOC] = dict(stock)


def _buy_run(shelf: dict, buy=None):
    """shelf = 架上庫存;buy = 要逐型買的物品 id(預設全買)。買空的最後一型會讓清單自己關閉(貨架空了),
    所以要看「清單連續停留」的測試,架上得留一型不買的墊底貨。"""
    st = _state()
    _shelf(st, shelf)
    picks = ["buy", *(list(shelf) if buy is None else buy), None, None]        # 進買貨 → 逐型買 → 離開清單 → 離開商店
    return _run(M.action_shop, st, gd, picks=picks), st


def _tally(script, list_prefix, ask_prefix):
    """(清單選單被呼叫幾次〔含最後的返回〕, 數量提示幾次, 確認幾次, 模式選單幾次)。"""
    lists = [m for m in script.menus if m[0].startswith(list_prefix)]
    asks = [a for a in script.asks if a[0].startswith(ask_prefix)]
    modes = [m for m in script.menus if m[0].startswith("商店(") or m[0].startswith("銷贓窩點")]
    return lists, asks, script.confirms, modes


# --- 1 買貨 -------------------------------------------------------------------
def test_buying_costs_one_pick_plus_one_quantity_prompt_per_type_and_the_list_stays_open():
    ids = _cheap_ids(4)
    totals = {}
    for k in (1, 3):
        script, _st = _buy_run({iid: 3 for iid in ids[:k]})
        lists, asks, _conf, modes = _tally(script, "買什麼", "買幾個")
        assert len(lists) == k + 1 and len(asks) == k, (k, len(lists), len(asks))   # k 次挑選 + 1 次返回;每型一次數量提示
        assert len(modes) == 2, len(modes)                                          # 進店模式選單只出現 2 次(選購買、離開):清單連續停留
        totals[k] = (len(lists) - 1) + len(asks)
    assert totals[3] - totals[1] == 2 * 2                                           # 多買 2 型 = 多 4 次互動 = 每型 2 次
    single, _st = _buy_run({ids[3]: 1, ids[2]: 3}, buy=[ids[3]])
    lists, asks, _conf, _modes = _tally(single, "買什麼", "買幾個")
    assert len(lists) == 2 and not asks                                             # 庫存只有 1 件:只有挑選、沒有數量提示(每型 1 次)
    dear, _st = _buy_run({_dear_id(): 1, ids[2]: 3}, buy=[_dear_id()])
    lists, asks, conf, _modes = _tally(dear, "買什麼", "買幾個")
    assert len(lists) == 2 and not asks and not conf                                # 買高價單件也沒有確認(確認只在賣出)


# --- 2 賣給商店 ---------------------------------------------------------------
def _sell_run(fn, mode_key, stacks: dict):
    st = _state()
    c = st.player
    for iid, qty in stacks.items():
        inventory.add_item(c, iid, qty)
    picks = [mode_key, *stacks, None, None]
    return _run(fn, st, gd, picks=picks), st


def test_selling_to_the_shop_costs_one_pick_plus_one_prompt_per_type_with_a_default_of_all():
    ids = _cheap_ids(4)
    totals = {}
    for k in (1, 3):
        script, _st = _sell_run(M.action_shop, "sell", {iid: 3 for iid in ids[:k]})
        lists, asks, conf, modes = _tally(script, "賣什麼", "賣幾個")
        assert len(lists) == k + 1 and len(asks) == k and not conf, (k, len(lists), len(asks))
        assert len(modes) == 2, len(modes)
        assert all(default == 3 for _p, default, _lo, _hi in asks)                  # R114C:預設賣「全部」,但提示仍要過一次(摩擦在這裡)
        totals[k] = (len(lists) - 1) + len(asks)
    assert totals[3] - totals[1] == 2 * 2
    one, _st = _sell_run(M.action_shop, "sell", {ids[3]: 1})
    lists, asks, conf, _modes = _tally(one, "賣什麼", "賣幾個")
    assert len(lists) == 2 and not asks and not conf                                # 便宜的單件:只有挑選
    dear, _st = _sell_run(M.action_shop, "sell", {_dear_id(): 1})
    lists, asks, conf, _modes = _tally(dear, "賣什麼", "賣幾個")
    assert len(lists) == 2 and not asks and len(conf) == 1                          # 高價單件:挑選 + 1 次確認(防誤賣精品)


# --- 3 銷贓 -------------------------------------------------------------------
def test_fencing_costs_the_same_per_type_as_selling_to_the_shop():
    ids = _cheap_ids(4)
    totals = {}
    for k in (1, 3):
        script, _st = _sell_run(M.action_fence, "sell", {iid: 3 for iid in ids[:k]})
        lists, asks, conf, modes = _tally(script, "銷什麼", "銷幾個")
        assert len(lists) == k + 1 and len(asks) == k and not conf, (k, len(lists), len(asks))
        assert len(modes) == 2, len(modes)                                          # 銷贓窩點模式選單:進(選銷贓)+ 離開
        assert all(default == 3 for _p, default, _lo, _hi in asks)
        totals[k] = (len(lists) - 1) + len(asks)
    assert totals[3] - totals[1] == 2 * 2
    one, _st = _sell_run(M.action_fence, "sell", {ids[3]: 1})
    lists, asks, conf, _modes = _tally(one, "銷什麼", "銷幾個")
    assert len(lists) == 2 and not asks and not conf
    dear, _st = _sell_run(M.action_fence, "sell", {_dear_id(): 1})
    lists, asks, conf, _modes = _tally(dear, "銷什麼", "銷幾個")
    assert len(lists) == 2 and not asks and len(conf) == 1


# --- 4 沒有批次入口 -----------------------------------------------------------
def test_no_trade_menu_offers_a_bulk_path():
    ids = _cheap_ids(2)
    st = _state()
    _shelf(st, {ids[0]: 3})
    inventory.add_item(st.player, ids[1], 3)
    seen_shop = _run(M.action_shop, st, gd, picks=["buy", None, "sell", None, None])
    seen_fence = _run(M.action_fence, st, gd, picks=["sell", None, "buy", None, None])
    item_menus = ("買什麼", "賣什麼", "銷什麼", "購入什麼")
    checked = 0
    for script, mode_prefixes, mode_keys in ((seen_shop, ("商店(",), _SHOP_MODE_KEYS), (seen_fence, ("銷贓窩點",), _FENCE_MODE_KEYS)):
        for title, options, _back in script.menus:
            keys = [k for k, _label in options]
            if title.startswith(mode_prefixes):
                assert set(keys) <= mode_keys, (title, set(keys) - mode_keys)         # 新的模式選項 → 先確認它不是批次買賣,再更新白名單
            elif title.startswith(item_menus):
                assert all(k in gd.items for k in keys), (title, [k for k in keys if k not in gd.items])   # 清單的 key 只能是物品 id
                checked += 1
            for _k, label in options:
                assert not any(w in label for w in _BULK_WORDS), (title, label)
    assert checked >= 4, checked                                                       # 非空轉:買 / 賣 / 銷 / 購入四種清單都真的檢查到了


# --- 5 sim 模型對帳 + 現行介面下去夾限迴圈仍在守衛線以下 ---------------------------
def test_sim_click_model_equals_the_measured_friction():
    ids = _cheap_ids(4)
    k = E.TRADE_CLICKS
    # 量到的:多件庫存每型 = 挑選 1 + 數量提示 1;單件 = 挑選 1;賣出單件高價 = 挑選 1 + 確認 1;進出一個模式(買 / 賣)= 選模式 1 + 清單返回 1
    buy3, _st = _buy_run({iid: 3 for iid in ids[:3]})
    lists, asks, _c, _m = _tally(buy3, "買什麼", "買幾個")
    per_type_multi = ((len(lists) - 1) + len(asks)) / 3
    assert per_type_multi == k["pick"] + k["qty_prompt"] == 2
    assert k["mode_pair"] == 2                                                         # 選「購買」+ 離開清單 = 各 1 次
    buy1, _st = _buy_run({ids[3]: 1, ids[2]: 3}, buy=[ids[3]])
    lists, asks, _c, _m = _tally(buy1, "買什麼", "買幾個")
    assert (len(lists) - 1) + len(asks) == k["pick"] == 1
    dear, _st = _sell_run(M.action_shop, "sell", {_dear_id(): 1})
    lists, asks, conf, _m = _tally(dear, "賣什麼", "賣幾個")
    assert (len(lists) - 1) + len(asks) + len(conf) == k["pick"] + k["confirm"] == 2
    assert E.SELL_CONFIRM_VALUE == M.SELL_CONFIRM_VALUE == 150
    assert k["bulk_action"] == 1 and k["wait"] == 3 and k["travel"] == 2 and k["per_encounter"] == 7   # 其餘常數寫死(沿用 sim_arrest / 押貨單口徑)


def test_unclamped_loops_stay_under_the_guard_lines_at_todays_friction_and_the_bulk_variant_is_much_higher():
    """去夾限的假想收入(sim_economy 第 11 段):現行介面下兩種迴圈、兩個極端情境都在押貨單守衛線以下(中位 ≤ 25、P90 ≤ 45)。
    若這裡紅了 = 夾限已經是承重牆(或經濟資料改了)→ 不要放寬夾限,先重評(handoff R230)。同時鎖住「一鍵全買全賣」變體確實高得多,
    讓第 11 段的對照有意義。"""
    q = lambda xs, p: xs[int(p * (len(xs) - 1))]
    med = lambda xs: q(xs, .5)
    golden = (((7.3, 8.6), (13.8, 16.3)), ((15.5, 18.0), (27.0, 31.2)))     # 店買 → 銷贓賣、現行介面:(中位區間, P90 區間);實測 7.9 / 15.0 與 16.7 / 29.0(黃金值 ±8%,資料改了要有意識地更新)
    route_golden = {(0, 1.2): (0.8, 1.5), (0, 1.56): (7.5, 11.5), (1, 1.2): (8.3, 12.5), (1, 1.56): (15.0, 22.5)}   # 跨省跑商 P90(實測 1.1 / 9.3 / 10.4 / 18.7)
    for idx, ((label, kw), (g_med, g_p90)) in enumerate(zip(E.TRADE_PROFILES, golden)):
        fence, routes = E.trade_loops(kw)
        now, bulk = E.trade_per_click(fence, "now"), E.trade_per_click(fence, "bulk")
        assert len(fence) == 72, (label, len(fence))                                   # 72 家店都有得賺的型(夾限若拿掉)
        assert med(now) <= E.FREIGHT_MEDIAN_CAP_PLAIN and q(now, .9) <= E.FREIGHT_CLICK_CAP, (label, med(now), q(now, .9))
        assert g_med[0] <= med(now) <= g_med[1] and g_p90[0] <= q(now, .9) <= g_p90[1], (label, med(now), q(now, .9))   # 點擊模型被改輕 / 改重會紅
        assert med(bulk) > 3 * med(now) and q(bulk, .9) > E.FREIGHT_CLICK_CAP, (label, med(bulk), q(bulk, .9))   # 一鍵版:同一迴圈衝過線
        for mult, rows in routes.items():
            assert len(rows) > 400, (label, mult, len(rows))
            r_now = E.trade_per_click(rows, "now")
            assert q(r_now, .9) <= E.FREIGHT_CLICK_CAP, (label, mult, q(r_now, .9))
            lo, hi = route_golden[(idx, mult)]
            assert lo <= q(r_now, .9) <= hi, (label, mult, q(r_now, .9))                      # 遭遇 / 行路被少算會紅
            r_bulk = E.trade_per_click(rows, "bulk")
            assert med(r_bulk) >= med(r_now) and q(r_bulk, .9) >= q(r_now, .9) and r_bulk[-1] >= r_now[-1]   # 一鍵只會更高,不會更低


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_trade_friction_r230 OK")
