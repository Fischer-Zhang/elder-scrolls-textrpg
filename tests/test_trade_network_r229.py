"""R229 商會網路(交易 100 二選一之一;opt_id `charisma`,原「八面玲瓏」魅力 +5)—— 腳夫寄賣 + 行情簿。

為什麼這樣設計(R229 評估:counsel + Fable 獨立審查):價格側在全域鐵則(R223)下已無空間,所以這一側給「便利與情報」,
且一律不碰賣價上限:腳夫只給「基準賣價」(議價決定,不含公會銷貨加成、不吃行情)→ 永遠 ≤ 商店中性價 < 最低買價。

守衛:
  1. 資料與登錄:kind `trade_network` 在 `_IMPLEMENTED_KINDS`;兼帶舊魅力 +5(`fortify_rider`,仍走持久 fortify 層、不寫 base);
     opt_id 不變 → 舊檔選過 charisma 者零遷移、自動獲得新能力。
  2. getter:`has_trade_network` 只在「達 100 且選了這一側」為真。
  3. 價格:腳夫價 = 基準賣價、≤ 商店中性價、< 最低買價(9 情境 × 全部可賣物品);盜賊公會加成不進腳夫價;滯銷省比商店好(證明不吃行情是雙向的)。
  4. 清單:贓物只賣乾淨件數、不收 no_sell / 底價 0;商店地點 = 有商品目錄的地點(全部城鎮),野外 / 地城不是。
  5. 真流程(action_porter):收款 = 標籤價 × 件數、整場只耗 PORTER_HOURS 一次、沒賣出不耗時、key 帶 `porter:`、
     通緝封店(R226)擋下、無里程碑 / 商店地點不動作、賣掉裝備中的最後一件會卸下並重算。
  6. hub:porter 只在「有此里程碑 + 非商店地點」出現(通緝時標註仍可點);行情簿只在有此里程碑時出現。
  7. 行情簿:十省逐行與 market.json 逐項相符;脈動行;背包各類最賺的省(與資料獨立推導);戰士公會頂階的武器 / 護甲被夾成 0 會明說;
     全折扣疊滿四類全夾;小額貨取整不得造成「假夾限」(R229 實作時抓到的 bug)。
  8. 玩家文字與常數 / 資料對帳;突變下會紅。
"""
import io

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

import sim_economy as E
from tesrpg import main as M
from tesrpg.models.character import Character
from tesrpg.rng import RNG
from tesrpg.state import GameState
from tesrpg.systems import crime, inventory, mastery, progression, stats, world, worldpulse

gd = E.gd
_WILD = "imperial_road"                                                                  # 野外(非商店)
_DUNGEON = next(lid for lid, d in gd.world["locations"].items() if d["type"] == "dungeon")
_TOWN = "bruma"
_NODE, _OPT = "mercantile_100", "charisma"


def _char(choose=True, loc=_WILD, gold=100, **kw):
    c = E.make_char(**(kw or E.MAXED))
    c.gold = gold
    c.location_id = loc
    if choose:
        assert mastery.choose(c, gd, _NODE, _OPT) is not None
    return c


def _state(c, seed=3):
    return GameState(player=c, rng=RNG(seed=seed), game_mode="adventure")


def _sellable_ids():
    return [i for i, d in gd.items.items() if d.get("value", 0) > 0 and not d.get("no_sell")]


# --- 1 資料與登錄 -------------------------------------------------------------
def test_node_data_registration_and_the_old_personality_bonus_is_kept():
    node = next(n for n in gd.mastery if n["id"] == _NODE)
    opt = next(o for o in node["options"] if o["opt_id"] == _OPT)
    assert opt["name"] == "商會網路" and opt["kind"] == "trade_network" and opt.get("fortify_rider") is True
    assert opt["attr"] == {"personality": 5} and "魅力 +5" in opt["desc"]                  # 舊數值兼帶,說明裡有寫
    assert "trade_network" in mastery._IMPLEMENTED_KINDS
    assert opt["opt_id"] in {d["opt_id"] for d in mastery._defs(gd)}                       # 不是死 perk
    assert len(node["options"]) == 2


def test_getter_is_true_only_when_reached_and_chosen():
    c = _char(choose=False)
    assert mastery.has_trade_network(c, gd) is False                                       # 達門檻但未選 → 中性
    mastery.choose(c, gd, _NODE, _OPT)
    assert mastery.has_trade_network(c, gd) is True
    other = _char(choose=False)
    other_opt = next(o["opt_id"] for o in next(n for n in gd.mastery if n["id"] == _NODE)["options"] if o["opt_id"] != _OPT)
    mastery.choose(other, gd, _NODE, other_opt)
    assert mastery.has_trade_network(other, gd) is False                                   # 選了另一側 → 沒有
    low = E.make_char(50, 40)
    low.mastery_choices = {_NODE: _OPT}                                                    # 技能沒到 100(手改存檔)→ 不算
    assert mastery.has_trade_network(low, gd) is False
    assert mastery.has_trade_network(object(), gd) is False                                # 怪物 / 同伴沒有技能里程碑 → 不崩


def test_fortify_rider_gives_plus_five_charm_without_touching_base():
    plain = E.make_char(**E.MAXED)
    plain.attributes["personality"] = 40
    before_attr, before_base = plain.attr("personality"), plain.base_attr("personality")
    mastery.choose(plain, gd, _NODE, _OPT)
    assert plain.attr("personality") == before_attr + 5 and plain.base_attr("personality") == before_base   # 疊加層,不寫回 base
    assert plain.mastery_attr_bonus.get("personality") == 5
    stats.recompute_max_resources(plain, gd)
    assert plain.attr("personality") == before_attr + 5
    other = E.make_char(**E.MAXED)
    other.attributes["personality"] = 40
    mastery.choose(other, gd, _NODE, "master_trader")
    assert other.attr("personality") == before_attr and not other.mastery_attr_bonus.get("personality")   # 另一側沒有魅力加成


def test_old_saves_with_charisma_chosen_load_with_the_new_capability():
    c = E.make_char(**E.MAXED)
    c.mastery_choices = {_NODE: _OPT, "mercantile_50": "haggler"}
    d = c.to_dict()
    again = Character.from_dict(dict(d))
    progression.ensure_mastery_choices(again, gd)
    assert again.mastery_choices[_NODE] == _OPT                                            # opt_id 不變 → 選擇不被清掉
    assert mastery.has_trade_network(again, gd) is True
    stats.recompute_max_resources(again, gd)
    assert again.mastery_attr_bonus.get("personality") == 5


# --- 3 價格 -------------------------------------------------------------------
def test_road_price_is_the_base_sell_price_never_above_the_shop_neutral_price_or_the_min_buy_price():
    ids = _sellable_ids()
    assert len(ids) > 200                                                                  # 掃了全部可賣物品(非空轉)
    for label, kw in E.PROFILES:
        c = E.make_char(**kw)
        for iid in ids:
            p = world.road_sale_price(c, gd, iid)
            assert p == max(1, world.base_sell_price(c, gd, iid)), (label, iid)
            assert p <= world.sell_price(c, gd, iid), (label, iid)                         # 不高於商店中性價
            assert p < world.min_buy_price(c, gd, iid), (label, iid)                       # 全域鐵則


def test_road_price_ignores_the_thieves_guild_bonus_and_is_better_than_a_glutted_market():
    thief = E.make_char(**dict(E.MAXED, thieves=E.TOP_THIEF))
    iid = next(i for i in _sellable_ids() if gd.item(i)["value"] >= 150 and gd.item(i).get("kind") == "weapon")
    assert world.sell_price(thief, gd, iid) > world.road_sale_price(thief, gd, iid)       # 非空轉:盜賊商店價真的有加成,腳夫沒有
    c = E.make_char(**E.MAXED)
    cat = world.item_market_category(gd, iid)
    glutted = [p for p, v in gd.market["provinces"].items() if v.get("glutted") == cat]
    assert glutted
    loc = next(l for l, d in gd.world["locations"].items() if d.get("merchant_stock") and d["province"] == glutted[0])
    assert world.shop_sell_price(c, gd, iid, loc, 0) < world.road_sale_price(c, gd, iid)   # 滯銷省的商店比腳夫差:不吃行情是雙向的


# --- 4 清單 / 地點 ------------------------------------------------------------
def test_stacks_exclude_stolen_no_sell_and_worthless_and_report_clean_counts():
    c = _char()
    c.inventory = []
    c.stolen = {}
    weapon = next(i for i in _sellable_ids() if gd.item(i).get("kind") == "weapon")
    inventory.add_item(c, weapon, 3)
    inventory.mark_stolen(c, weapon, 1)
    nosell = next((i for i, d in gd.items.items() if d.get("no_sell")), None)
    assert nosell, "資料裡要有 no_sell 物品(聖物)才能驗證排除"
    inventory.add_item(c, nosell, 1)
    free = next((i for i, d in gd.items.items() if d.get("value", 0) <= 0), None)
    if free:
        inventory.add_item(c, free, 1)
    inventory.add_item(c, "ruby", 2)
    inventory.mark_stolen(c, "ruby", 2)                                                    # 整疊都是贓物 → 整疊不收
    got = {s["id"]: s for s in world.road_sale_stacks(c, gd)}
    assert set(got) == {weapon}, set(got)
    assert got[weapon]["qty"] == 2 and got[weapon]["price"] == world.road_sale_price(c, gd, weapon)   # 三件裡一件贓物 → 只收 2 件


def test_shop_locations_are_exactly_the_places_with_a_catalog():
    for lid, d in gd.world["locations"].items():
        assert world.is_shop_location(gd, lid) == bool(world.merchant_catalog(gd, lid)), lid
        if d["type"] in ("city", "town"):
            assert world.is_shop_location(gd, lid), lid                                    # 全部城鎮都有店
        else:
            assert not world.is_shop_location(gd, lid), lid                                # 野外 / 地城都沒有


# --- 5 真流程 -----------------------------------------------------------------
class _Script:
    def __init__(self, picks, ints=(), confirm_to=True):
        self.picks, self.ints, self.confirm_to = list(picks), list(ints), confirm_to
        self.menus, self.confirms, self.messages, self.asked = [], [], [], []

    def menu(self, title, options, allow_back=False, **kw):
        self.menus.append((title, [tuple(o) for o in options], allow_back))
        return self.picks.pop(0) if self.picks else None

    def confirm(self, prompt, *a, **kw):
        self.confirms.append(prompt)
        return self.confirm_to

    def ask_int(self, prompt, default, lo, hi):
        self.asked.append((prompt, default, lo, hi))
        return self.ints.pop(0) if self.ints else default

    def message(self, text, *a, **kw):
        self.messages.append(text)


def _run(fn, state, picks=(), ints=(), confirm_to=True):
    script = _Script(picks, ints, confirm_to)
    real = (ui.menu, ui.confirm, ui.ask_int, ui.message)
    ui.menu, ui.confirm, ui.ask_int, ui.message = script.menu, script.confirm, script.ask_int, script.message
    try:
        fn(state, gd)
    finally:
        ui.menu, ui.confirm, ui.ask_int, ui.message = real
    return script


def _stocked(loc=_WILD, **kw):
    c = _char(loc=loc, **kw)
    c.inventory = []
    c.stolen = {}
    c.weapon = None
    c.equipped = {}
    return c


def test_real_flow_sells_pays_the_label_price_for_clean_counts_and_charges_one_session_hour():
    c = _stocked()
    sword, ruby = "iron_sword", "ruby"
    inventory.add_item(c, sword, 3)
    inventory.mark_stolen(c, sword, 1)
    inventory.add_item(c, ruby, 4)
    st = _state(c)
    t0, g0 = st.time.absolute_hours(), c.gold
    p_sword, p_ruby = world.road_sale_price(c, gd, sword), world.road_sale_price(c, gd, ruby)
    script = _run(M.action_porter, st, picks=[f"{M._PORTER_KEY}{sword}", f"{M._PORTER_KEY}{ruby}", None], ints=[2, 3])
    assert c.gold == g0 + 2 * p_sword + 3 * p_ruby                                          # 收款 = 標籤價 × 件數
    assert inventory.count_item(c, sword) == 1 and c.stolen.get(sword) == 1                # 賣掉的是乾淨的 2 件;贓物那件還在
    assert inventory.count_item(c, ruby) == 1
    assert world.PORTER_HOURS == 1 and st.time.absolute_hours() == t0 + 1                   # 整場只耗一次(寫死 1:常數被突變就紅)
    label = next(o[1] for o in script.menus[0][1] if o[0] == f"{M._PORTER_KEY}{sword}")
    assert f"每件 {p_sword} 金" in label and "×2" in label                                  # 清單顯示乾淨件數與每件價(= 實收)
    assert script.asked[0][3] == 2 and script.asked[1][3] == 4                              # 數量上限 = 乾淨件數
    assert all(m[2] for m in script.menus)                                                  # 每個選單都有返回鍵
    assert any("腳夫來回跑了一趟" in m for m in script.messages)


def test_real_flow_never_sells_stolen_goods_even_if_the_ui_hands_back_too_many():
    """`inventory.remove_item(clean=True)` 只檢查總件數、不檢查乾淨件數 —— 數量夾在乾淨件數是擋住「超量數字把贓物當乾淨貨賣掉」的唯一防線
    (R229 磁碟突變抓到:拿掉那行測試仍全綠)。ask_int 理論上夾在 [1, 乾淨件數],這裡模擬 UI 回傳超量。"""
    c = _stocked()
    sword = "iron_sword"
    inventory.add_item(c, sword, 3)
    inventory.mark_stolen(c, sword, 1)
    g0, p = c.gold, world.road_sale_price(c, gd, sword)
    _run(M.action_porter, _state(c), picks=[f"{M._PORTER_KEY}{sword}", None], ints=[3])    # 乾淨只有 2 件,UI 卻回 3
    assert c.gold == g0 + 2 * p                                                             # 只收 2 件的錢
    assert inventory.count_item(c, sword) == 1 and c.stolen.get(sword) == 1                # 那 1 件贓物沒被賣掉、贓物記錄不動


def test_real_flow_nothing_sold_means_no_time_and_nothing_to_sell_says_so():
    c = _stocked()
    inventory.add_item(c, "iron_sword", 1)
    st = _state(c)
    t0 = st.time.absolute_hours()
    _run(M.action_porter, st, picks=[None])                                                  # 進去又返回
    assert st.time.absolute_hours() == t0 and inventory.count_item(c, "iron_sword") == 1
    empty = _stocked()
    st2 = _state(empty)
    script = _run(M.action_porter, st2, picks=[])
    assert st2.time.absolute_hours() == st2.time.absolute_hours() and not script.menus
    assert any("腳夫肯收" in m for m in script.messages)
    declined = _stocked()
    inventory.add_item(declined, "ebony_sword" if "ebony_sword" in gd.items else "iron_sword", 1)
    iid = declined.inventory[0]["id"]
    st3 = _state(declined)
    big = gd.item(iid)["value"] >= M.SELL_CONFIRM_VALUE
    script = _run(M.action_porter, st3, picks=[f"{M._PORTER_KEY}{iid}", None], confirm_to=False)
    if big:
        assert len(script.confirms) == 1 and inventory.count_item(declined, iid) == 1 and declined.gold == 100   # 單件高價品要確認,說不就不賣


def test_real_flow_guards_no_node_shop_location_and_wanted():
    for kwargs, why in ((dict(choose=False), "沒有里程碑"), (dict(loc=_TOWN), "商店地點")):
        c = _stocked(**kwargs)
        inventory.add_item(c, "iron_sword", 1)
        script = _run(M.action_porter, _state(c))
        assert not script.menus and not script.messages and inventory.count_item(c, "iron_sword") == 1, why
    c = _stocked()
    inventory.add_item(c, "iron_sword", 1)
    prov = crime.province_of(c, gd)
    c.bounties[prov] = crime.SHOP_REFUSE_BOUNTY                                             # R226:賞金達封店線 → 腳夫不接
    st = _state(c)
    t0 = st.time.absolute_hours()
    script = _run(M.action_porter, st)
    assert not script.menus and inventory.count_item(c, "iron_sword") == 1 and st.time.absolute_hours() == t0
    assert any("不接" in m and str(crime.SHOP_REFUSE_BOUNTY) in m for m in script.messages)
    c.bounties[prov] = crime.SHOP_REFUSE_BOUNTY - 1                                         # 差 1 點就照常
    script = _run(M.action_porter, _state(c), picks=[None])
    assert script.menus


def test_real_flow_menu_keys_are_namespaced_and_never_equal_item_ids():
    assert M._PORTER_KEY == "porter:" and len({M._PORTER_KEY, M._ORDER_KEY, M._STEAL_KEY}) == 3
    c = _stocked()
    for iid in ("iron_sword", "ruby", "healing_potion"):
        if iid in gd.items:
            inventory.add_item(c, iid, 1)
    script = _run(M.action_porter, _state(c), picks=[None])
    keys = [o[0] for o in script.menus[0][1]]
    assert keys and all(k.startswith(M._PORTER_KEY) for k in keys) and not set(keys) & set(gd.items)


def test_real_flow_selling_the_equipped_last_copy_unequips_and_recomputes():
    c = _stocked()
    sword = "iron_sword"
    inventory.add_item(c, sword, 1)
    c.weapon = sword
    st = _state(c)
    calls, real = [], stats.recompute_max_resources
    stats.recompute_max_resources = lambda *a, **k: (calls.append(1), real(*a, **k))[1]
    try:
        _run(M.action_porter, st, picks=[f"{M._PORTER_KEY}{sword}", None], confirm_to=True)
    finally:
        stats.recompute_max_resources = real
    assert inventory.count_item(c, sword) == 0 and c.weapon != sword                       # 手持的最後一件賣掉 → 自動卸下
    assert calls, "賣掉(可能是裝備中的)貨後必須重算資源上限(R25 鐵律;同 action_shop)"
    nothing = _stocked()
    inventory.add_item(nothing, sword, 1)
    calls.clear()
    stats.recompute_max_resources = lambda *a, **k: (calls.append(1), real(*a, **k))[1]
    try:
        _run(M.action_porter, _state(nothing), picks=[None])                                # 沒賣就不必重算
    finally:
        stats.recompute_max_resources = real
    assert not calls


# --- 6 hub --------------------------------------------------------------------
class _Stop(Exception):
    pass


def _hub(c, seed=3):
    """跑一圈真 game_loop,攔下首次 grouped_menu 的各組選項 {組名: [key...]} 與 {key: 標籤}。"""
    st = _state(c, seed)
    saved = (ui.grouped_menu, ui.menu, ui.confirm, ui.message, ui.rule, ui.status_line, ui.location_panel, ui.show_events)
    ui.message = ui.rule = ui.status_line = ui.location_panel = ui.show_events = lambda *a, **k: None
    ui.menu = lambda *a, **k: None
    ui.confirm = lambda *a, **k: True
    grabbed = {}

    def _grouped(title, groups, **k):
        grabbed["groups"] = {name: [o[0] for o in opts] for name, opts in groups}
        grabbed["labels"] = {o[0]: o[1] for _n, opts in groups for o in opts}
        raise _Stop()
    ui.grouped_menu = _grouped
    onset = M._onset_hinted
    try:
        M.game_loop(st, gd)
    except _Stop:
        pass
    finally:
        (ui.grouped_menu, ui.menu, ui.confirm, ui.message, ui.rule, ui.status_line, ui.location_panel, ui.show_events) = saved
        M._onset_hinted = onset
    return grabbed


def test_hub_offers_porter_only_with_the_node_at_non_shop_places_and_the_book_only_with_the_node():
    for loc in (_WILD, _DUNGEON):
        g = _hub(_char(loc=loc))
        assert "porter" in g["groups"]["冒險"] and "market_book" in g["groups"]["人物"], loc
        assert g["labels"]["porter"] == "託腳夫賣貨 🧳"
    town = _hub(_char(loc=_TOWN))
    assert "porter" not in sum(town["groups"].values(), []) and "market_book" in town["groups"]["人物"]   # 商店地點用商店;行情簿隨處可看
    plain = _hub(_char(choose=False, loc=_WILD))
    assert "porter" not in sum(plain["groups"].values(), []) and "market_book" not in sum(plain["groups"].values(), [])
    c = _char(loc=_WILD)
    c.bounties[crime.province_of(c, gd)] = crime.SHOP_REFUSE_BOUNTY
    wanted = _hub(c)
    assert "porter" in wanted["groups"]["冒險"] and "通緝中" in wanted["labels"]["porter"]    # 仍可點(點了才看到理由),不是憑空消失


def _hub_pick(c, key, seed=3):
    """跑真 game_loop:首次 grouped_menu 回傳 key,第二次(下一圈)中止;回傳動作期間的 (ui.message 文字, ui.menu 標題)。"""
    st = _state(c, seed)
    saved = (ui.grouped_menu, ui.menu, ui.confirm, ui.message, ui.rule, ui.status_line, ui.location_panel, ui.show_events)
    msgs, titles = [], []
    ui.rule = ui.status_line = ui.location_panel = ui.show_events = lambda *a, **k: None
    ui.message = lambda text, *a, **k: msgs.append(text)

    def _menu(title, options, allow_back=False, **k):
        titles.append(title)
        return None
    n = [0]

    def _grouped(title, groups, **k):
        n[0] += 1
        if n[0] == 1:
            return key
        raise _Stop()
    ui.grouped_menu, ui.menu, ui.confirm = _grouped, _menu, (lambda *a, **k: True)
    onset = M._onset_hinted
    try:
        M.game_loop(st, gd)
    except _Stop:
        pass
    finally:
        (ui.grouped_menu, ui.menu, ui.confirm, ui.message, ui.rule, ui.status_line, ui.location_panel, ui.show_events) = saved
        M._onset_hinted = onset
    return msgs, titles


def test_hub_dispatch_really_runs_the_two_actions():
    c = _char(loc=_WILD)
    inventory.add_item(c, "iron_sword", 1)
    msgs, titles = _hub_pick(c, "porter")
    assert any(t.startswith("託腳夫賣貨") for t in titles), titles                          # 選了 porter → 真的進腳夫選單
    msgs, titles = _hub_pick(_char(loc=_WILD), "market_book")
    assert any(m.startswith("📒 行情簿") for m in msgs), msgs[:3]                           # 選了 market_book → 真的印行情簿


# --- 7 行情簿 -----------------------------------------------------------------
def _book_char(**kw):
    c = E.make_char(**(kw or E.MAXED))
    for iid, q in (("iron_sword", 1), ("ruby", 2), ("healing_potion", 2), ("blue_mountain_flower", 2)):
        if iid in gd.items:
            inventory.add_item(c, iid, q)
    return c


def test_market_book_province_lines_match_market_json_one_to_one():
    c = _book_char()
    lines = world.market_book_lines(c, gd, 0)
    cats = gd.market["categories"]
    provs = gd.market["provinces"]
    assert len(provs) == 10
    for prov, pref in provs.items():
        line = next(l for l in lines if l.startswith(f"{prov}:"))
        assert f"偏好 {cats[pref['favored']]['name']} +20%" in line and f"滯銷 {cats[pref['glutted']]['name']} −10%" in line, prov
    assert len([l for l in lines if not l.startswith("  ") and "偏好" in l]) == len(provs)


def test_market_book_pack_lines_show_the_best_provinces_derived_independently():
    c = _book_char()
    lines = "\n".join(world.market_book_lines(c, gd, 0))
    cats = gd.market["categories"]
    for cid, label in (("weapon", "武器"), ("jewelry", "珠寶"), ("herb", "藥材")):
        best = "、".join(p for p, v in gd.market["provinces"].items() if v["favored"] == cid)
        assert f"  {cats[cid]['name']}:最賺 {best} +20%" in lines, (label, best)            # 獨立由 market.json 推導,順序同省份順序


def test_market_book_says_so_when_the_guild_discount_zeroes_the_market_and_cheap_goods_do_not_fake_it():
    fighter = _book_char(**dict(E.MAXED, fighters=E.TOP_FIGHTER))
    lines = "\n".join(world.market_book_lines(fighter, gd, 0))
    assert "  武器:各省都沒有行情加成" in lines and "  珠寶:最賺" in lines                    # 戰士公會頂階:武器被夾成 0;珠寶不受影響(F2)
    stacked = _book_char(**dict(E.MAXED, thieves=E.TOP_THIEF, fighters=E.TOP_FIGHTER, infamy=50, fame=700, blessing=True, pact=True))
    sl = "\n".join(world.market_book_lines(stacked, gd, 0))
    n_cats = len(world.market_book(stacked, gd, 0)["pack"])
    assert n_cats >= 3 and sl.count("各省都沒有行情加成") == n_cats                           # 全折扣疊滿:背包裡每一類都夾掉(F2:六類全 1.000)
    cheap = E.make_char(**E.MAXED)
    inventory.add_item(cheap, "blue_mountain_flower", 3)                                    # 2 金的草藥:×1.2 取整還是 2 金 —— 不得被誤報成「被夾掉」
    cl = "\n".join(world.market_book_lines(cheap, gd, 0))
    assert "  藥材:最賺 漢默法爾 +20%" in cl and "各省都沒有行情加成" not in cl


def test_market_book_lists_active_pulses_with_days_left():
    c = _book_char()
    real = worldpulse.active_markets
    worldpulse.active_markets = lambda ch, g, prov, today: ({"weapon": {"mult": 1.3, "days_left": 5, "note": "x"}} if prov == "天際" else {})
    try:
        lines = world.market_book_lines(c, gd, 0)
    finally:
        worldpulse.active_markets = real
    sky = next(l for l in lines if l.startswith("天際:"))
    assert "短期 武器 +30%(餘 5 天)" in sky and "+56%" not in sky, sky      # 只顯示脈動本身的 +30%(與 pulse_market_news 同口徑);
    # 固定偏好 +20% 已另列在同一行,相乘值 +56%(1.2 × 1.3)會把固定偏好重複計入(R229 審查:原斷言兩種都收,顯示相乘值的突變存活)
    assert not any("短期" in l for l in lines if not l.startswith("天際:"))


def test_market_book_action_is_read_only():
    c = _book_char()
    st = _state(c)
    snap = (c.gold, c.location_id, st.time.absolute_hours(), [dict(s) for s in c.inventory])
    script = _run(M.action_market_book, st)
    assert (c.gold, c.location_id, st.time.absolute_hours(), [dict(s) for s in c.inventory]) == snap
    assert script.messages[0].startswith("📒 行情簿") and len(script.messages) == 1 + len(world.market_book_lines(c, gd, worldpulse.day_index(st)))
    assert not script.menus and not script.confirms


# --- 8 玩家文字 ---------------------------------------------------------------
def test_codex_text_matches_the_constants_and_the_data():
    entry = gd.codex["trade_economy"]
    t = "\n".join(str(v) for sec in entry["sections"] for v in sec.values())
    assert "商會網路" in t and "託腳夫賣貨" in t and "行情簿" in t
    assert f"賞金 ≥ {crime.SHOP_REFUSE_BOUNTY} 時腳夫不接" in t and f"來回約 {world.PORTER_HOURS} 小時" in t
    assert "不吃行情" in t and "不高於商店的中性價" in t and "贓物與不可賣的東西不收" in t
    assert "戰士公會頂階的武器與護甲行情加成會被夾成 0" in t
    f = E.make_char(**dict(E.MAXED, fighters=E.TOP_FIGHTER))                                # 文字所言為真:武器與護甲都被夾成 0
    for cid, pred in (("weapon", lambda d: d.get("kind") == "weapon"), ("armor", lambda d: d.get("kind") == "armor")):
        iid = max((i for i, d in gd.items.items() if pred(d) and d.get("value", 0) > 0 and not d.get("no_sell")), key=lambda i: gd.item(i)["value"])
        favored = next(p for p, v in gd.market["provinces"].items() if v["favored"] == cid)
        loc = next(l for l, d in gd.world["locations"].items() if d.get("merchant_stock") and d["province"] == favored)
        assert world.shop_sell_price(f, gd, iid, loc, 0) == world.sell_price(f, gd, iid), cid
    assert "八面玲瓏" not in t                                                               # 舊名不得殘留(現在這個選項叫商會網路)


# --- 9 突變 -------------------------------------------------------------------
def _swap(obj, attr, value, probes):
    """把 obj.attr 換成壞的 value 後跑 probes;回 True = 突變存活(守衛有洞)。"""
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
    price_probes = (test_road_price_is_the_base_sell_price_never_above_the_shop_neutral_price_or_the_min_buy_price,
                    test_road_price_ignores_the_thieves_guild_bonus_and_is_better_than_a_glutted_market)
    assert not _swap(world, "road_sale_price", lambda ch, g, i: world.sell_price(ch, g, i), price_probes)        # 吃到公會加成
    assert not _swap(world, "road_sale_price", lambda ch, g, i: world.min_buy_price(ch, g, i), price_probes)    # 破全域鐵則
    assert not _swap(world, "road_sale_price", lambda ch, g, i: world.base_sell_price(ch, g, i) + 1, price_probes)
    real_stacks = world.road_sale_stacks

    def with_stolen(ch, g):
        out = real_stacks(ch, g)
        for s in ch.inventory:
            if s["qty"] > inventory.clean_count(ch, s["id"]) and all(o["id"] != s["id"] for o in out):
                out.append({"id": s["id"], "qty": s["qty"], "price": world.road_sale_price(ch, g, s["id"])})
        for o in out:
            o["qty"] = next(s["qty"] for s in ch.inventory if s["id"] == o["id"])                                # 贓物也算進可賣件數
        return out
    assert not _swap(world, "road_sale_stacks", with_stolen, (test_stacks_exclude_stolen_no_sell_and_worthless_and_report_clean_counts,
                                                              test_real_flow_sells_pays_the_label_price_for_clean_counts_and_charges_one_session_hour))
    assert not _swap(world, "is_shop_location", lambda g, l: False, (test_shop_locations_are_exactly_the_places_with_a_catalog,))
    assert not _swap(world, "is_shop_location", lambda g, l: True, (test_shop_locations_are_exactly_the_places_with_a_catalog,))
    assert not _swap(mastery, "has_trade_network", lambda ch, g: True, (test_real_flow_guards_no_node_shop_location_and_wanted,
                                                                        test_getter_is_true_only_when_reached_and_chosen))
    assert not _swap(mastery, "has_trade_network", lambda ch, g: False, (test_hub_offers_porter_only_with_the_node_at_non_shop_places_and_the_book_only_with_the_node,))
    assert not _swap(world, "PORTER_HOURS", 0, (test_real_flow_sells_pays_the_label_price_for_clean_counts_and_charges_one_session_hour,))
    assert not _swap(world, "PORTER_HOURS", 5, (test_codex_text_matches_the_constants_and_the_data,))
    assert not _swap(world, "_market_reference_item", lambda g, sample: sample,
                     (test_market_book_says_so_when_the_guild_discount_zeroes_the_market_and_cheap_goods_do_not_fake_it,))   # 小額取整誤報(實作時抓到的 bug)
    assert not _swap(world, "MARKET_FAVORED_MULT", 1.5, (test_market_book_province_lines_match_market_json_one_to_one,))


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_trade_network_r229 OK")
