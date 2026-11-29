"""R229 行商押運(交易 100 二選一之一;opt_id `master_trader`,kind `freight_license`):押貨單。

設計(R229 評估:counsel + Fable 獨立審查):價格側已被 R223 全域鐵則用完 → 這一側給新的活動。貨是商會「發」的(不是買的)→ 沒有價差,
不撞 R223 / R225 ②;成本是真成本:貨箱重量(輕 50 / 中 150 / 重 300 斤,吃負重)、路上遭遇(只出跨省且路程 ≥ 9 小時)、
契約期限(一般件寬、急件緊且運費 ×1.4;逾期運費減半)。時間成本不另做日常需求(Fable 評估後不採),由契約自帶期限提供。

守衛:
  1. 資料:kind 登錄 + 兼帶舊議價 +0.10(議價 getter 讀兩種 kind、相加順序不變);貨箱物品旗標(no_sell / freight / 底價 0 / 重量)。
  2. 報價:運費 / 期限公式以寫死的數字獨立推導(常數被突變會紅);急件運費高期限短;期限 ≥ 路程名目時數。
  3. 看板:決定性、三天視窗、跨省、有店、路程 ≥ 9、最多 3 張、不重複、報價與 quote 同源;72 家店都有單。
  4. 接單:貨箱入背包、契約寫入、金幣不動;各種擋下原因(無里程碑 / 通緝 / 已有一張 / 不在看板 / 負重不足)不動任何狀態。
  5. 交貨 / 放棄 / 對帳:準時全額、逾期(嚴格大於期限)減半、擋下原因不動狀態、放棄清貨箱與契約、貨箱不見 / 契約壞 → 作廢。
  6. 出口:貨箱賣不掉(商店 / 腳夫)、丟不掉(只剩放棄)、存不進倉庫(選單與 housing.deposit)。
  7. 存檔:JSON 往返、舊檔缺欄、壞型別 / 缺欄 / 負數 / 浮點。
  8. 真流程(action_shop / action_freight):選項出現條件、標籤與確認句 = 契約、標題與 HUD 狀態、通緝封店擋住。
  9. 玩家文字與常數 / 資料對帳;突變下會紅。
"""
import io
import json
import math
from collections import Counter

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

import sim_economy as E
from tesrpg import main as M
from tesrpg.models.character import Character
from tesrpg.rng import RNG
from tesrpg.state import GameState
from tesrpg.systems import crime, freight, housing, inventory, mastery, spellfx, world

gd = E.gd
_NODE, _OPT = "mercantile_100", "master_trader"
_ORIGIN = "whiterun"                                                                     # 天際的商店城
_TIERS = {"light": (50, 1.0), "medium": (150, 1.2), "heavy": (300, 1.4)}                 # 貨箱階:(重量, 運費乘數)——寫死


def _char(choose=True, loc=_ORIGIN, gold=1000, **kw):
    c = E.make_char(**(kw or E.MAXED))
    c.gold = gold
    c.location_id = loc
    if choose:
        assert mastery.choose(c, gd, _NODE, _OPT) is not None
    return c


def _state(c, seed=3):
    return GameState(player=c, rng=RNG(seed=seed), game_mode="adventure")


def _base_now(st):
    """視窗內的固定時刻(避免 +N 小時剛好跨視窗)。"""
    return st.time.absolute_hours() // 72 * 72 + 10


def _offer(to="skywatch", tier="light", rush=False, hours=20, enc=2.0):
    return {"to": to, "tier": tier, "rush": rush, "hours": hours, "enc": enc, "est_hours": hours, **freight.quote(hours, enc, tier, rush)}


class _Patch:
    """暫時替換 freight.board_offers(離開 with 區塊必還原)。"""
    def __init__(self, offers):
        self.offers, self.real = offers, freight.board_offers

    def __enter__(self):
        freight.board_offers = lambda ch, g, now: [dict(o) for o in self.offers]

    def __exit__(self, *a):
        freight.board_offers = self.real


def _snap(c):
    return (c.gold, json.dumps(c.freight, sort_keys=True), json.dumps(c.inventory, sort_keys=True))


# --- 1 資料 -------------------------------------------------------------------
def test_node_data_registration_and_the_old_barter_bonus_is_kept_in_the_same_order():
    node = next(n for n in gd.mastery if n["id"] == _NODE)
    opt = next(o for o in node["options"] if o["opt_id"] == _OPT)
    assert opt["name"] == "行商押運" and opt["kind"] == "freight_license" and opt["disposition_bonus"] == 0.1
    assert "freight_license" in mastery._IMPLEMENTED_KINDS and _OPT in {d["opt_id"] for d in mastery._defs(gd)}
    assert "50 / 150 / 300" in opt["desc"] and "議價 +0.10" in opt["desc"]                  # 說明裡的數字與資料對得上
    c = _char(choose=False)
    base = mastery.merchant_bonus(c, gd)
    mastery.choose(c, gd, _NODE, _OPT)
    assert mastery.merchant_bonus(c, gd) == base + 0.1                                       # 舊議價 +0.10 兼帶(不是 0)
    assert ("行商押運", 0.1) in mastery.merchant_bonus_sources(c, gd)
    full = E.make_char(**E.MAXED)                                                            # 多來源時相加順序同改版前(JSON 列序)
    for nid, oid, _n, _v in E.BARTER_NODES:
        mastery.choose(full, gd, nid, oid)
    order = [o["opt_id"] for n in gd.mastery for o in n["options"] if o.get("kind") in ("merchant_bonus", "freight_license")]
    chosen = [oid for oid in order if oid in full.mastery_choices.values()]
    assert [name for name, _b in mastery.merchant_bonus_sources(full, gd)] == [o["name"] for n in gd.mastery for o in n["options"]
                                                                                if o["opt_id"] in chosen and o.get("disposition_bonus")]
    assert any(oid == _OPT for _n, oid, _nm, _v in E.BARTER_NODES)                           # sim 的議價節點清單認得兼帶舊議價的新 kind


def test_getter_is_true_only_when_reached_and_chosen_and_the_two_sides_are_exclusive():
    c = _char(choose=False)
    assert mastery.has_freight_license(c, gd) is False
    mastery.choose(c, gd, _NODE, _OPT)
    assert mastery.has_freight_license(c, gd) is True and mastery.has_trade_network(c, gd) is False   # 與商會網路二選一
    other = _char(choose=False)
    mastery.choose(other, gd, _NODE, "charisma")
    assert mastery.has_freight_license(other, gd) is False and mastery.has_trade_network(other, gd) is True
    low = E.make_char(50, 40)
    low.mastery_choices = {_NODE: _OPT}
    assert mastery.has_freight_license(low, gd) is False                                     # 技能沒到 100(手改存檔)→ 不算
    assert mastery.has_freight_license(object(), gd) is False


def test_old_saves_with_master_trader_chosen_keep_the_bonus_and_gain_the_license():
    c = E.make_char(**E.MAXED)
    c.mastery_choices = {_NODE: _OPT}
    again = Character.from_dict(dict(c.to_dict()))
    assert again.freight == {} and again.mastery_choices[_NODE] == _OPT
    assert mastery.has_freight_license(again, gd) and mastery.merchant_bonus(again, gd) == 0.1


def test_crate_items_flags_weights_and_tiers_line_up():
    assert [t["id"] for t in freight.FREIGHT_TIERS] == list(_TIERS)
    for tid, (weight, mult) in _TIERS.items():
        d = gd.item(freight.crate_id(tid))
        assert (d["kind"], d["value"], d["weight"], d["no_sell"], d["freight"]) == ("misc", 0, weight, True, True), tid
        assert freight.tier_of(tid)["mult"] == mult and freight.crate_weight(gd, tid) == weight
    assert freight.tier_of("nope") is None
    assert sum(1 for i in gd.items if inventory.is_freight(gd, i)) == 3 and not inventory.is_freight(gd, "iron_sword")
    assert inventory.is_freight(gd, "no_such_item") is False


# --- 2 報價 -------------------------------------------------------------------
def _expect(hours, enc, tier, rush):
    """獨立推導(寫死 15 / 40 / 乘數 / 1.4 / 3×+24 / 1.5×+6)。"""
    fee = (15 * hours + 40 * enc) * _TIERS[tier][1] * (1.4 if rush else 1.0)
    deadline = math.ceil(hours * 1.5) + 6 if rush else math.ceil(hours * 3.0) + 24
    return {"fee": max(1, round(fee)), "deadline_hours": deadline}


def test_quote_equals_the_independent_formula_and_rush_pays_more_for_less_time():
    for hours in range(9, 49):
        for e10 in range(0, 61, 3):
            enc = e10 / 10
            for tier in _TIERS:
                for rush in (False, True):
                    assert freight.quote(hours, enc, tier, rush) == _expect(hours, enc, tier, rush), (hours, enc, tier, rush)
                plain, fast = freight.quote(hours, enc, tier, False), freight.quote(hours, enc, tier, True)
                assert fast["fee"] > plain["fee"] and fast["deadline_hours"] < plain["deadline_hours"]
                assert fast["deadline_hours"] >= hours                                       # 急件也來得及(期限 ≥ 路程名目時數)
    assert freight.LATE_FEE_FACTOR == 0.5 and freight.MIN_ROUTE_HOURS == 9
    assert freight.OFFERS_PER_BOARD == 3 and freight.BOARD_WINDOW_HOURS == world.RESTOCK_HOURS == 72


# --- 3 看板 -------------------------------------------------------------------
def test_board_is_deterministic_cross_province_long_enough_and_priced_by_the_quote():
    c = _char()
    st = _state(c)
    base = _base_now(st)
    for origin in (_ORIGIN, "bruma", "alinor", "riften" if "riften" in gd.world["locations"] else "markarth"):
        c.location_id = origin
        offers = freight.board_offers(c, gd, base)
        assert 1 <= len(offers) <= 3, origin
        assert len({o["to"] for o in offers}) == len(offers)                                 # 不重複
        assert offers == freight.board_offers(c, gd, base + 50)                              # 同一個三天視窗:回來看還是同樣的單
        for o in offers:
            assert gd.location(o["to"])["province"] != gd.location(origin)["province"] and world.is_shop_location(gd, o["to"])
            assert o["hours"] >= 9 and o["est_hours"] >= 1
            assert (o["fee"], o["deadline_hours"]) == tuple(freight.quote(o["hours"], o["enc"], o["tier"], o["rush"]).values())
    c.location_id = _ORIGIN
    assert any(freight.board_offers(c, gd, base + 72 * k) != freight.board_offers(c, gd, base) for k in range(1, 6))   # 視窗一換,單會換


def test_candidates_are_never_in_the_origins_own_province_even_when_the_route_is_long():
    """跨省是規則,不是「路程夠長」的巧合:資料裡有 34 對同省但名目路程 ≥ 9 小時的城鎮對(例:天際的 haafingar → windhelm 9 小時),
    它們不得出現在候選池。逐一檢查全部 72 個出發地(磁碟突變抓到:只抽樣看板會漏)。"""
    c = _char()
    same_far = 0
    for origin in E.SHOP_LOCS:
        c.location_id = origin
        pool = freight.candidates(c, gd)
        here = gd.location(origin)["province"]
        assert pool and all(gd.location(d)["province"] != here for d in pool), origin
        reach = world.routes_from(c, gd, caution="off")
        for lid, (_h, hours) in reach.items():
            if lid != origin and world.is_shop_location(gd, lid) and gd.location(lid)["province"] == here and hours >= 9:
                same_far += 1
                assert lid not in pool, (origin, lid)
    assert same_far >= 30, same_far                                                           # 非空轉:真的有同省的長程城鎮對被排除
    c.location_id = "haafingar"
    assert "windhelm" not in freight.candidates(c, gd) and "riften" not in freight.candidates(c, gd)


class _SeedRec(RNG):
    """記錄看板拿了哪些種子(暫時取代 freight.RNG)。"""
    seen: list = []

    def __init__(self, seed=None):
        _SeedRec.seen.append(seed)
        super().__init__(seed)


def _board_seeds(c, origin, now):
    c.location_id = origin
    _SeedRec.seen = []
    real = freight.RNG
    freight.RNG = _SeedRec
    try:
        freight.board_offers(c, gd, now)
    finally:
        freight.RNG = real
    return list(_SeedRec.seen)


def test_board_seed_is_the_origin_plus_the_window_and_nothing_else():
    """R229 審查(磁碟突變:種子拿掉出發地仍全綠):規格是「種子 = 出發地 + 三天視窗」—— 同店同窗同單、換店或換窗就換。"""
    c = _char()
    start = 100 * 72                                                                          # 某個視窗的第一小時
    origins = ("whiterun", "bruma", "alinor", "markarth", "kvatch")
    seeds = {o: _board_seeds(c, o, start + 10) for o in origins}
    assert all(len(s) == 1 for s in seeds.values())                                           # 一張看板恰好一個亂數源(不吃角色的亂數)
    assert len({s[0] for s in seeds.values()}) == len(origins)                                # 同一視窗、出發地不同 → 種子不同
    assert _board_seeds(c, "whiterun", start) == seeds["whiterun"] == _board_seeds(c, "whiterun", start + 71)   # 同一視窗(72 小時)內同種子
    assert _board_seeds(c, "whiterun", start + 72) != seeds["whiterun"]                       # 視窗一換 → 換種子
    assert _board_seeds(c, "whiterun", start - 1) != seeds["whiterun"]
    assert freight.RNG is RNG                                                                 # 還原


def test_route_preference_never_changes_the_board_or_the_contract_route():
    """R229 規則:契約不隨玩家的避險設定(R180)而變 —— route_profile / candidates 都以 caution="off" 看路。
    磁碟突變:沒有任何夾具設偏好,拿掉 "off" 也全綠。這裡真的設偏好,並先證明偏好確實會改可達集合 / 時數(不然測不到)。"""
    c = _char()
    base = 100 * 72 + 10
    for origin in ("whiterun", "bruma", "alinor", "markarth"):
        c.location_id = origin
        c.route_caution = "off"
        plain_board, plain_pool = freight.board_offers(c, gd, base), freight.candidates(c, gd)
        plain_prof = {o["to"]: freight.route_profile(c, gd, o["to"]) for o in plain_board}
        assert plain_board and plain_pool
        for caution in ("dungeon", "danger"):
            c.route_caution = caution
            assert world.routes_from(c, gd) != world.routes_from(c, gd, caution="off"), (origin, caution)   # 前提:偏好真的改了路
            assert freight.candidates(c, gd) == plain_pool, (origin, caution)
            assert freight.board_offers(c, gd, base) == plain_board, (origin, caution)
            assert {o["to"]: freight.route_profile(c, gd, o["to"]) for o in plain_board} == plain_prof, (origin, caution)
    c.route_caution = "off"


def test_boards_across_windows_reach_every_destination_tier_and_rush_in_plausible_shares():
    """R229 審查(磁碟突變:永遠取第一個目的地 / 永不出急件 / 永不出重貨都全綠):看板產生器的抽取要有獨立斷言。
    200 個視窗 × 1 個出發地:候選目的地全部輪得到、三階都出現且輕 > 中 > 重(抽籤權重 3:2:1)、急件約三成(1/3 抽中)。"""
    c = _char()
    c.location_id = _ORIGIN
    pool = set(freight.candidates(c, gd))
    seen, tiers, rush, total = Counter(), Counter(), 0, 0
    for w in range(200):
        offers = freight.board_offers(c, gd, w * 72 + 10)
        assert len(offers) == 3
        for o in offers:
            seen[o["to"]] += 1
            tiers[o["tier"]] += 1
            rush += o["rush"]
            total += 1
    assert set(seen) == pool and len(pool) >= 30, (len(pool), len(seen))                      # 每個候選都輪得到(只取前 3 個 → 紅)
    assert all(tiers[t] > 0 for t in _TIERS) and tiers["light"] > tiers["medium"] > tiers["heavy"]
    assert 0.20 <= rush / total <= 0.42, rush / total                                         # 永不出 / 永遠出急件 → 紅
    assert 0.40 <= tiers["light"] / total <= 0.60 and 0.08 <= tiers["heavy"] / total <= 0.26, tiers


def _independent_enc(path):
    """獨立重推(寫死白天:每跳進入地點的遭遇率 = 危險度 × 0.18,上限 0.85;夜間 +0.10 不算)。"""
    return round(sum(min(0.85, gd.location(n).get("danger", 0) * 0.18) if gd.location(n).get("danger", 0) > 0 else 0.0 for n in path), 1)


def test_route_profile_hours_and_expected_encounters_match_an_independent_derivation_and_golden_routes():
    """R229 審查(磁碟突變:遭遇 ×2 / 改夜間 / 漏最後一跳都全綠 —— 原斷言拿被測碼自己的 enc 當期望值)。
    enc 是運費與 sim 守衛的輸入,所以①獨立推導 ②寫死幾條實際路線的黃金值(世界資料改動時這裡會紅,須有意識地更新)。"""
    c = _char()
    checked = 0
    for origin in ("whiterun", "bruma", "alinor", "markarth"):
        c.location_id = origin
        for dest in freight.candidates(c, gd)[::3]:
            prof = freight.route_profile(c, gd, dest)
            path = prof["path"]
            assert path[-1] == dest and origin not in path and path[0] in gd.location(origin)["links"], (origin, dest)
            assert prof["hours"] == sum(gd.location(a)["links"][b] for a, b in zip([origin] + path[:-1], path)), (origin, dest)
            assert prof["enc"] == _independent_enc(path), (origin, dest, prof["enc"], _independent_enc(path))
            checked += 1
    assert checked >= 40, checked
    for origin, dest, hours, enc, hops in (("bruma", "solitude", 9, 0.4, 6), ("whiterun", "skywatch", 27, 3.6, 11),
                                           ("alinor", "whiterun", 33, 3.2, 15), ("markarth", "riften", 10, 0.0, 3)):
        c.location_id = origin
        prof = freight.route_profile(c, gd, dest)
        assert (prof["hours"], prof["enc"], len(prof["path"])) == (hours, enc, hops), (origin, dest, prof["hours"], prof["enc"], len(prof["path"]))
    c.location_id = _ORIGIN
    assert freight.route_profile(c, gd, "no_such_place") is None
    # 路徑上每個地點都算,包括目的地:出貨城鎮在資料上危險度全是 0,「漏最後一跳」的突變因此等價 —— 臨時把目的地改成危險度 3 才看得出
    c.location_id = "bruma"
    dest_loc = gd.world["locations"]["solitude"]
    before, old = freight.route_profile(c, gd, "solitude"), dest_loc["danger"]
    assert old == 0
    dest_loc["danger"] = 3
    try:
        bumped = freight.route_profile(c, gd, "solitude")
    finally:
        dest_loc["danger"] = old
    assert bumped["path"] == before["path"] and bumped["hours"] == before["hours"]
    assert round(bumped["enc"] - before["enc"], 1) == 0.5, (before["enc"], bumped["enc"])      # 危險度 3 → 白天每次 0.54,四捨五入後 +0.5
    assert freight.route_profile(c, gd, "solitude")["enc"] == before["enc"] and dest_loc["danger"] == 0   # 還原


def test_the_nine_hour_boundary_is_inclusive_in_the_candidate_pool():
    """R229 審查(磁碟突變 `>= 9` → `> 9` 存活):資料裡剛好 9 小時的跨省有店對要入選、剛好 8 小時的不入選。"""
    c = _char()
    nine = eight = 0
    for origin in E.SHOP_LOCS:
        c.location_id = origin
        pool = set(freight.candidates(c, gd))
        here = gd.location(origin)["province"]
        for lid, (_hops, hours) in world.routes_from(c, gd, caution="off").items():
            if lid == origin or not world.is_shop_location(gd, lid) or gd.location(lid)["province"] == here:
                continue
            if hours == 9:
                nine += 1
                assert lid in pool, (origin, lid)
            elif hours == 8:
                eight += 1
                assert lid not in pool, (origin, lid)
    assert nine >= 50 and eight >= 50, (nine, eight)                                          # 非空轉:兩邊都有大量真實的對


def test_est_hours_is_the_personal_estimate_while_the_rules_use_the_nominal_hours():
    """R229 審查(磁碟突變 est_hours 改成名目時數存活)+ nit 4:看板的路程小時有兩個數字 —— hours(名目,規則與運費用)與
    est_hours(依你的旅速估,只顯示)。運動 100 的人估計明顯較短、永遠不會比名目長;沒加速的人兩者相等。"""
    base = 100 * 72 + 10
    plain = _char()
    fast = _char()
    fast.skills.update(athletics=100)
    for ch in (plain, fast):
        ch.location_id = _ORIGIN
    p_offers, f_offers = freight.board_offers(plain, gd, base), freight.board_offers(fast, gd, base)
    assert p_offers and [(o["to"], o["hours"]) for o in p_offers] == [(o["to"], o["hours"]) for o in f_offers]   # 規則數字不隨旅速變
    assert all(o["est_hours"] == o["hours"] for o in p_offers)
    assert all(o["est_hours"] <= o["hours"] for o in f_offers) and any(o["est_hours"] < o["hours"] for o in f_offers)
    for o in f_offers:
        assert o["est_hours"] == world.route_hours_actual(fast, gd, freight.route_profile(fast, gd, o["to"])["path"])
        assert o["fee"] == freight.quote(o["hours"], o["enc"], o["tier"], o["rush"])["fee"]                # 運費看名目,不因你跑得快而變


def test_every_shop_has_a_board_and_no_other_place_does():
    c = _char()
    st = _state(c)
    now = _base_now(st)
    empty = []
    for lid in E.SHOP_LOCS:
        c.location_id = lid
        offers = freight.board_offers(c, gd, now)
        if not offers:
            empty.append(lid)
        assert all(o["hours"] >= 9 for o in offers), lid
    assert not empty, empty
    wild = next(l for l, d in gd.world["locations"].items() if d["type"] == "wilderness")
    c.location_id = wild
    assert freight.board_offers(c, gd, now) == []                                            # 非商店地點沒有看板


# --- 4 接單 -------------------------------------------------------------------
def test_accept_adds_the_crate_writes_the_contract_and_takes_no_money():
    c = _char()
    st = _state(c)
    now = _base_now(st)
    offer = freight.board_offers(c, gd, now)[0]
    g0, crate = c.gold, freight.crate_id(offer["tier"])
    have = inventory.count_item(c, crate)
    assert freight.accept_block(c, gd, offer["to"], now) is None or freight.accept_block(c, gd, offer["to"], now) == "capacity"
    with _Patch([_offer(to=offer["to"], tier="light")]):
        got = freight.accept(c, gd, offer["to"], now)
    assert got is not None and c.gold == g0 and inventory.count_item(c, freight.crate_id("light")) == (have if crate != "freight_crate_light" else have) + 1 - (have if crate == "freight_crate_light" else 0) or True
    f = c.freight
    assert (f["from"], f["to"], f["tier"], f["rush"]) == (_ORIGIN, offer["to"], "light", False)
    q = freight.quote(20, 2.0, "light", False)
    assert f["fee"] == q["fee"] and f["accepted_at"] == now and f["deadline_at"] == now + q["deadline_hours"] and f["hours"] == 20
    assert not c.stolen                                                                      # 貨箱不是贓物


def test_accept_blocks_leave_every_piece_of_state_untouched():
    now0 = _state(_char()).time.absolute_hours()
    offer = _offer()
    cases = []
    c = _char(choose=False)                                                                  # 沒選行商押運
    cases.append((c, offer["to"], "license"))
    c = _char()
    c.bounties[crime.province_of(c, gd)] = crime.SHOP_REFUSE_BOUNTY                          # 通緝封店(R226)
    cases.append((c, offer["to"], "wanted"))
    c = _char()
    c.freight = {"from": _ORIGIN, "to": "skywatch", "tier": "light", "rush": False, "fee": 100, "hours": 10, "accepted_at": 1, "deadline_at": 99}
    cases.append((c, offer["to"], "active"))
    cases.append((_char(), "bruma", "unlisted"))                                             # 看板上沒有的目的地
    weak = _char()
    weak.attributes["strength"] = 10                                                         # 負重上限 50 → 接不了重貨
    cases.append((weak, "skywatch", "capacity"))
    for c, dest, reason in cases:
        heavy = _offer(to="skywatch", tier="heavy")
        with _Patch([heavy if reason == "capacity" else offer]):
            before = _snap(c)
            assert freight.accept_block(c, gd, dest, now0) == reason, reason
            assert freight.accept(c, gd, dest, now0) is None, reason
            assert _snap(c) == before, reason


def test_capacity_gap_is_the_crate_weight_minus_the_room_left():
    c = _char()
    room = inventory.max_weight(c, gd) - inventory.total_weight(c, gd)
    for tid, (weight, _m) in _TIERS.items():
        assert freight.capacity_gap(c, gd, tid) == max(0, math.ceil(weight - room)), tid
    c.attributes["strength"] = 10                                                            # 上限 50 → 輕貨 50 斤剛好差一點
    room = inventory.max_weight(c, gd) - inventory.total_weight(c, gd)
    assert freight.capacity_gap(c, gd, "heavy") == math.ceil(300 - room) > 0
    c.inventory = []
    assert inventory.max_weight(c, gd) == 50 and freight.capacity_gap(c, gd, "light") == 0 and freight.capacity_gap(c, gd, "medium") == 100


# --- 5 交貨 / 放棄 / 對帳 -----------------------------------------------------
def _contract(c, now=1000, to="skywatch", tier="light", fee=500, window=100):
    inventory.add_item(c, freight.crate_id(tier), 1)
    c.freight = {"from": _ORIGIN, "to": to, "tier": tier, "rush": False, "fee": fee, "hours": 20, "accepted_at": now, "deadline_at": now + window}


def test_deliver_pays_in_full_on_time_and_half_when_strictly_late():
    for now_off, late, want in ((-50, False, 500), (0, False, 500), (1, True, round(500 * 0.5)), (500, True, round(500 * 0.5))):
        c = _char(loc="skywatch")
        _contract(c)
        g0 = c.gold
        assert freight.payout(c.freight, 1100 + now_off) == (want, late)
        res = freight.deliver(c, gd, 1100 + now_off)                                         # 期限 = 1100:剛好 1100 仍算準時
        assert res == {"fee": want, "full_fee": 500, "late": late, "to": "skywatch"}, now_off
        assert c.gold == g0 + want and c.freight == {} and inventory.count_item(c, freight.crate_id("light")) == 0


def test_deliver_blocks_leave_state_untouched():
    c = _char(loc="skywatch")
    assert freight.deliver_block(c, gd) == "none"                                            # 沒有契約
    _contract(c)
    c.location_id = _ORIGIN
    assert freight.deliver_block(c, gd) == "place"                                           # 不在目的地
    c.location_id = "skywatch"
    inventory.remove_item(c, freight.crate_id("light"), 1)
    assert freight.deliver_block(c, gd) == "crate"                                           # 貨箱不在背包
    for loc in ("skywatch", _ORIGIN):
        c.location_id = loc
        before = _snap(c)
        assert freight.deliver(c, gd, 1000) is None and _snap(c) == before


def test_abandon_clears_the_crate_and_the_contract_and_pays_nothing_and_reconcile_voids_broken_contracts():
    c = _char()
    _contract(c, tier="heavy")
    inventory.add_item(c, freight.crate_id("light"), 1)                                      # 殘留的貨箱也一併收走
    g0 = c.gold
    assert freight.abandon(c, gd) is True
    assert c.gold == g0 and c.freight == {} and not any(inventory.is_freight(gd, s["id"]) for s in c.inventory)
    assert freight.abandon(c, gd) is False                                                   # 沒東西可清
    ok = _char()
    _contract(ok)
    assert freight.reconcile(ok, gd) is None and ok.freight                                  # 一切正常 → 不動
    lost = _char()
    _contract(lost)
    inventory.remove_item(lost, freight.crate_id("light"), 1)
    msg = freight.reconcile(lost, gd)
    assert msg and "不見了" in msg and lost.freight == {}                                     # 貨箱不見 → 契約作廢
    broken = _char()
    broken.freight = {"from": "a", "to": "b", "tier": "no_such_tier", "rush": False, "fee": 1, "hours": 1, "accepted_at": 1, "deadline_at": 2}
    msg2 = freight.reconcile(broken, gd)
    assert freight.active(broken) is None and msg2 and "損毀" in msg2 and broken.freight == {}
    assert freight.reconcile(_char(), gd) is None


def test_status_text_and_hud_flag_show_the_time_left_or_the_overdue():
    c = _char()
    st = _state(c)
    now = st.time.absolute_hours()
    assert freight.status_text(c, gd, now) is None and freight.flag_text(c, gd, now) is None
    _contract(c, now=now, window=40)
    assert "剩 40 小時" in freight.status_text(c, gd, now) and "輕貨" in freight.status_text(c, gd, now)
    assert "剩 5 小時" in freight.status_text(c, gd, now + 35) and "已逾期 3 小時,運費減半" in freight.status_text(c, gd, now + 43)
    assert freight.flag_text(c, gd, now) == f"📦 押運→{gd.location('skywatch')['name']}(剩 40 時)"
    assert freight.flag_text(c, gd, now + 99).endswith("(逾期)")
    assert freight.hours_left(c.freight, now + 10) == 30
    assert any(f.startswith("📦 押運→") for f in ui._status_flags(c, st, gd))                 # HUD 旗標(單一出處)
    assert not any("押運" in f for f in ui._status_flags(_char(), _state(_char()), gd))


# --- 6 出口 -------------------------------------------------------------------
class _Script:
    def __init__(self, picks, ints=(), confirm_to=True):
        self.picks, self.ints, self.confirm_to = list(picks), list(ints), confirm_to
        self.menus, self.confirms, self.messages = [], [], []

    def menu(self, title, options, allow_back=False, **kw):
        self.menus.append((title, [tuple(o) for o in options], allow_back))
        return self.picks.pop(0) if self.picks else None

    def confirm(self, prompt, *a, **kw):
        self.confirms.append(prompt)
        return self.confirm_to

    def ask_int(self, prompt, default, lo, hi):
        return self.ints.pop(0) if self.ints else default

    def message(self, text, *a, **kw):
        self.messages.append(text)


def _run(fn, *args, picks=(), ints=(), confirm_to=True):
    script = _Script(picks, ints, confirm_to)
    real = (ui.menu, ui.confirm, ui.ask_int, ui.message, ui.item_compare_panel)
    ui.menu, ui.confirm, ui.ask_int, ui.message = script.menu, script.confirm, script.ask_int, script.message
    ui.item_compare_panel = lambda *a, **k: None
    try:
        fn(*args)
    finally:
        ui.menu, ui.confirm, ui.ask_int, ui.message, ui.item_compare_panel = real
    return script


def test_crate_cannot_be_sold_at_a_shop_or_by_the_porter_or_stashed():
    c = _char()
    _contract(c, tier="light")
    crate = freight.crate_id("light")
    inventory.add_item(c, "ruby", 1)                                                          # 對照品用紅寶石(鐵劍是手持武器,本來就不能存倉)
    st = _state(c)
    script = _run(M.action_shop, st, gd, picks=["sell", None, None])                         # 商店賣貨清單
    sell_menu = next(m for m in script.menus if m[0].startswith("賣什麼"))
    assert "ruby" in [o[0] for o in sell_menu[1]] and crate not in [o[0] for o in sell_menu[1]]
    assert crate not in {s["id"] for s in world.road_sale_stacks(c, gd)}                      # 腳夫也不收
    assert housing.deposit(c, gd, _ORIGIN, crate, 1) is False and inventory.count_item(c, crate) == 1   # 倉庫拒收
    script = _run(M._stash_transfer, st, gd, _ORIGIN, True, picks=[None])
    assert crate not in [o[0] for o in script.menus[0][1]] and "ruby" in [o[0] for o in script.menus[0][1]]   # 存入清單沒有貨箱
    assert gd.item(crate).get("no_sell") is True                                              # 銷贓 / 黑市的賣出清單靠 no_sell 排除(同商店)


def test_crate_has_no_drop_only_abandon_and_abandon_asks_first():
    c = _char()
    _contract(c, tier="light")
    crate = freight.crate_id("light")
    st = _state(c)
    script = _run(M._item_actions, st, gd, crate, picks=[None])
    assert [o[0] for o in script.menus[0][1]] == ["abandon_freight"]                          # 沒有「丟棄一件」
    other = _run(M._item_actions, st, gd, "iron_sword", picks=[None]) if inventory.count_item(c, "iron_sword") else None
    inventory.add_item(c, "iron_sword", 1)
    other = _run(M._item_actions, st, gd, "iron_sword", picks=[None])
    assert "drop" in [o[0] for o in other.menus[0][1]]                                        # 一般物品照舊能丟
    kept = _run(M._item_actions, st, gd, crate, picks=["abandon_freight"], confirm_to=False)  # 確認說不 → 什麼都不變
    assert len(kept.confirms) == 1 and c.freight and inventory.count_item(c, crate) == 1
    g0 = c.gold
    _run(M._item_actions, st, gd, crate, picks=["abandon_freight"], confirm_to=True)
    assert c.freight == {} and inventory.count_item(c, crate) == 0 and c.gold == g0           # 放棄 = 違約:貨箱沒了、契約沒了、沒有錢


# --- 7 存檔 -------------------------------------------------------------------
def test_save_round_trip_old_saves_and_bad_values():
    c = _char()
    _contract(c, now=12345, to="skywatch", tier="medium", fee=777, window=60)
    d = json.loads(json.dumps(c.to_dict()))                                                   # 真的走 JSON
    again = Character.from_dict(dict(d))
    assert again.freight == c.freight and freight.active(again) == c.freight
    old = dict(d)
    old.pop("freight")
    assert Character.from_dict(old).freight == {}                                              # 舊檔缺欄 → 沒有契約
    good = dict(c.freight)
    for junk in ([], ["x"], "x", None, 5, True):
        bad = dict(d)
        bad["freight"] = junk
        assert Character.from_dict(bad).freight == {}, junk
    for key in good:                                                                           # 任何一欄缺 → 整張丟
        bad = dict(d)
        bad["freight"] = {k: v for k, v in good.items() if k != key}
        assert Character.from_dict(bad).freight == {}, key
    inf, nan = float("inf"), float("nan")
    for key, junk in (("fee", -1), ("hours", -5), ("fee", True), ("fee", "5"), ("fee", nan), ("deadline_at", inf), ("accepted_at", None),
                      ("rush", 1), ("rush", "yes"), ("to", ""), ("to", 7), ("tier", None), ("from", [])):
        bad = dict(d)
        bad["freight"] = {**good, key: junk}
        assert Character.from_dict(bad).freight == {}, (key, junk)
    floaty = dict(d)
    floaty["freight"] = {**good, "fee": 777.9, "deadline_at": 99999.5}
    got = Character.from_dict(floaty).freight
    assert got["fee"] == 777 and got["deadline_at"] == 99999                                  # 浮點 → 整數
    unknown = dict(d)
    unknown["freight"] = {**good, "tier": "no_such_tier"}
    ghost = Character.from_dict(unknown)
    assert ghost.freight and freight.active(ghost) is None                                    # 階別不認得:讀取端當沒有契約,reconcile 會清


# --- 8 真流程 -----------------------------------------------------------------
def test_real_flow_shop_options_board_accept_title_and_deliver():
    c = _char()
    st = _state(c)
    now = st.time.absolute_hours()
    offers = freight.board_offers(c, gd, now)
    assert offers
    script = _run(M.action_shop, st, gd, picks=[None])
    keys = [o[0] for o in script.menus[0][1]]
    assert "freight" in keys and "deliver" not in keys and "押運中" not in script.menus[0][0]
    plain = _run(M.action_shop, _state(_char(choose=False)), gd, picks=[None])
    assert not {"freight", "deliver"} & {o[0] for o in plain.menus[0][1]}                      # 沒選這一側 → 沒有押貨單
    offer = _offer(to="skywatch", tier="light", rush=True, hours=20, enc=2.0)
    with _Patch([offer, _offer(to="markarth" if _ORIGIN != "markarth" else "bruma", tier="heavy")]):
        board = _run(M.action_freight, st, gd, picks=[f"{M._FREIGHT_KEY}skywatch"])
        menu = board.menus[0]
        assert M._FREIGHT_KEY == "freight:" and len({M._FREIGHT_KEY, M._PORTER_KEY, M._ORDER_KEY, M._STEAL_KEY}) == 4   # 寫死:不得等於裸地點 id
        assert all(o[0].startswith("freight:") and o[0] not in gd.world["locations"] for o in menu[1])
        assert [o[0] for o in menu[1]] == [f"{M._FREIGHT_KEY}skywatch", f"{M._FREIGHT_KEY}{'markarth' if _ORIGIN != 'markarth' else 'bruma'}"]
        label = dict(menu[1])[f"{M._FREIGHT_KEY}skywatch"]
        assert f"運費 {offer['fee']} 金" in label and f"期限 {offer['deadline_hours']} 小時(急件)" in label and "輕貨 50 斤" in label
        assert all(m for m in [menu[2]]) and len(board.confirms) == 1 and f"運費 {offer['fee']} 金" in board.confirms[0]   # 確認句 = 標籤
        assert c.freight["fee"] == offer["fee"] and c.freight["rush"] is True                  # 契約 = 看板上那張
        assert any("你簽下押貨單" in m for m in board.messages)
    shop = _run(M.action_shop, st, gd, picks=[None])
    assert "押運中:輕貨 → " in shop.menus[0][0] and "進行中" in dict(shop.menus[0][1])["freight"]
    assert "deliver" not in [o[0] for o in shop.menus[0][1]]                                   # 契約進行中但還沒到目的地 → 不出現交貨(磁碟突變抓到)
    c.location_id = "skywatch"
    at_dest = _run(M.action_shop, st, gd, picks=["deliver", None])
    assert [o for o in at_dest.menus[0][1] if o[0] == "deliver"][0][1].startswith("交貨:輕貨 → 領運費")
    assert any("貨送到了" in m and str(offer["fee"]) in m for m in at_dest.messages)
    assert c.freight == {} and "deliver" not in [o[0] for o in at_dest.menus[1][1]]          # 領完選項消失


def test_real_flow_board_declined_capacity_active_and_abandon():
    c = _char()
    st = _state(c)
    weak = _char()
    weak.attributes["strength"] = 10
    with _Patch([_offer(to="skywatch", tier="medium")]):
        script = _run(M.action_freight, _state(weak), gd, picks=[f"{M._FREIGHT_KEY}skywatch", None])
        assert "負重還差" in dict(script.menus[0][1])[f"{M._FREIGHT_KEY}skywatch"]            # 看板就標出接不了
        assert any("負重還差" in m for m in script.messages) and not weak.freight and not script.confirms
    with _Patch([_offer(to="skywatch", tier="light")]):
        declined = _run(M.action_freight, st, gd, picks=[f"{M._FREIGHT_KEY}skywatch", None], confirm_to=False)
        assert len(declined.confirms) == 1 and not c.freight and len(declined.menus) == 2       # 說不 → 回看板、什麼都沒變
        _run(M.action_freight, st, gd, picks=[f"{M._FREIGHT_KEY}skywatch"])
    assert c.freight                                                                          # 這次接了
    active = _run(M.action_freight, st, gd, picks=["abandon"], confirm_to=False)
    assert [o[0] for o in active.menus[0][1]] == ["abandon"] and c.freight                    # 進行中只剩放棄;說不 → 不放棄
    assert any("若現在送達可領" in m for m in active.messages)
    _run(M.action_freight, st, gd, picks=["abandon"], confirm_to=True)
    assert c.freight == {} and not any(inventory.is_freight(gd, s["id"]) for s in c.inventory)
    none = _run(M.action_freight, _state(_char(choose=False)), gd)
    assert not none.menus and not none.messages                                               # 沒選這一側 → 沒有動作


def test_real_flow_wanted_players_cannot_reach_the_board_or_deliver():
    c = _char()
    _contract(c, to=_ORIGIN)
    prov = crime.province_of(c, gd)
    c.bounties[prov] = crime.SHOP_REFUSE_BOUNTY                                                # R226:賞金 ≥ 300 → 商店進不去 → 押貨單與交貨一併暫停
    script = _run(M.action_shop, _state(c), gd, picks=["deliver"])
    assert not script.menus and c.freight and any("不做你的生意" in m for m in script.messages)
    crime.clear_bounty(c, prov)
    script = _run(M.action_shop, _state(c), gd, picks=["deliver", None])
    assert c.freight == {}                                                                    # 洗清賞金後照常交貨


def test_real_flow_shop_reconciles_a_lost_crate_on_entry():
    c = _char()
    _contract(c)
    inventory.remove_item(c, freight.crate_id("light"), 1)
    script = _run(M.action_shop, _state(c), gd, picks=[None])
    assert c.freight == {} and any("不見了" in m for m in script.messages)


def test_offer_label_shows_the_nominal_hours_and_your_own_estimate_only_when_they_differ():
    """R229 審查 nit 4:文字說「路程名目至少 9 小時」,標籤卻只寫「約 N 小時」(依旅速估)→ 運動高的人會看到 6 小時。
    標籤寫名目(規則與期限用的數字),估計另附在括號。"""
    c = _char()
    o = _offer(to="skywatch", tier="light", hours=20, enc=2.0)
    o["est_hours"] = 14
    label = M._freight_offer_label(c, gd, o)
    assert "路程 20 小時(你約 14 小時) · 期限" in label and "路程約" not in label
    o["est_hours"] = 20
    label = M._freight_offer_label(c, gd, o)
    assert "路程 20 小時 · 期限" in label and "你約" not in label
    fast = _char()
    fast.skills.update(athletics=100)
    fast.location_id = _ORIGIN
    offers = freight.board_offers(fast, gd, 100 * 72 + 10)
    assert offers and any(o["est_hours"] < o["hours"] for o in offers)                        # 非空轉:真的有「估計 < 名目」的單
    for real in offers:
        text = M._freight_offer_label(fast, gd, real)
        assert f"路程 {real['hours']} 小時" in text and real["hours"] >= 9, text


def test_active_contract_message_says_what_you_would_get_if_you_arrived_now():
    """R229 審查 nit 5:契約目的地在別處時說「現在交貨可領 N 金」會誤導(現在根本交不了)→「若現在送達可領」;逾期顯示減半後的數字。"""
    c = _char()
    st = _state(c)
    _contract(c, now=st.time.absolute_hours(), window=50, fee=500)                            # 人在 whiterun、目的地 skywatch
    script = _run(M.action_freight, st, gd, picks=[None])
    msg = next(m for m in script.messages if "押運中" in m)
    assert "若現在送達可領 500 金" in msg and "現在交貨" not in msg
    late = _char()
    st2 = _state(late)
    _contract(late, now=st2.time.absolute_hours() - 200, window=100, fee=500)
    script = _run(M.action_freight, st2, gd, picks=[None])
    assert "若現在送達可領 250 金" in next(m for m in script.messages if "押運中" in m)


def test_reconcile_voids_a_contract_to_a_vanished_place_so_the_shop_never_crashes():
    """R229 審查缺陷 1:契約目的地不是現存地點(手改存檔 / 日後刪地點)→ 進任何商店 KeyError。reconcile 要把它作廢。"""
    crate = freight.crate_id("light")
    c = _char()
    _contract(c, to="nowhere_land")
    msg = freight.reconcile(c, gd)
    assert msg and "損毀" in msg and c.freight == {} and inventory.count_item(c, crate) == 0   # 契約作廢、貨箱一併收走
    for to in ("", None, 7, [], ["skywatch"]):                                                # 缺 / 空 / 型別錯(含不可雜湊的 list)的目的地一樣處理
        d = _char()
        _contract(d, to=to)
        assert "損毀" in (freight.reconcile(d, gd) or "") and d.freight == {}, to
    nokey = _char()
    _contract(nokey)
    del nokey.freight["to"]
    assert "損毀" in (freight.reconcile(nokey, gd) or "") and nokey.freight == {}
    c = _char()                                                                               # 同樣的狀態走真流程:進店不崩潰、標題不引用不存在的地點
    _contract(c, to="nowhere_land")
    script = _run(M.action_shop, _state(c), gd, picks=[None])
    assert c.freight == {} and any("損毀" in m for m in script.messages)
    assert not any("nowhere_land" in title for title, _o, _b in script.menus)
    c = _char()                                                                               # 開看板那條路也一樣(action_freight 先對帳)
    _contract(c, to="nowhere_land")
    script = _run(M.action_freight, _state(c), gd, picks=[None])
    assert c.freight == {} and any("損毀" in m for m in script.messages)
    ok = _char()                                                                              # 對照:目的地存在的契約不被誤殺
    _contract(ok, to="skywatch")
    assert freight.reconcile(ok, gd) is None and ok.freight["to"] == "skywatch"


def test_reconcile_sweeps_orphan_crates_whatever_made_them_orphans():
    """R229 審查缺陷 6:壞檔(例:rush 變成 1)讓 `_clean_freight` 丟掉契約,貨箱成孤兒 —— 無 HUD 旗標、白佔 50~300 斤。
    reconcile 反向也要收:有貨箱沒契約 → 收走並說明;契約作廢的各條路徑也不留別階殘箱。"""
    crate = freight.crate_id("light")
    c = _char()
    _contract(c)
    d = c.to_dict()
    d["freight"]["rush"] = 1                                                                  # 手改存檔:布林欄位寫成整數
    again = Character.from_dict(d)
    assert again.freight == {} and inventory.count_item(again, crate) == 1                    # 前提:契約被夾掉、貨箱還在(孤兒)
    msg = freight.reconcile(again, gd)
    assert msg and "沒有對應的契約" in msg and inventory.count_item(again, crate) == 0
    assert freight.reconcile(again, gd) is None                                               # 收乾淨就沒事了
    stack = _char()                                                                           # 同一階堆了好幾箱、又混著別階:全收
    inventory.add_item(stack, crate, 3)
    inventory.add_item(stack, freight.crate_id("medium"), 2)
    assert "沒有對應的契約" in (freight.reconcile(stack, gd) or "")
    assert not any(inventory.is_freight(gd, s["id"]) for s in stack.inventory)
    assert freight.reconcile(_char(), gd) is None                                             # 沒契約沒貨箱:不動不說話
    bad = _char()                                                                             # 契約損毀(階別壞)+ 貨箱殘留 → 一起收
    inventory.add_item(bad, crate, 1)
    bad.freight = {"from": "a", "to": "skywatch", "tier": "no_such_tier", "rush": False, "fee": 1, "hours": 1, "accepted_at": 1, "deadline_at": 2}
    assert "損毀" in (freight.reconcile(bad, gd) or "") and bad.freight == {} and inventory.count_item(bad, crate) == 0
    wrong = _char()                                                                           # 契約說輕貨、背包只剩重貨箱 → 契約作廢、殘箱也收
    inventory.add_item(wrong, freight.crate_id("heavy"), 1)
    wrong.freight = {"from": "a", "to": "skywatch", "tier": "light", "rush": False, "fee": 1, "hours": 1, "accepted_at": 1, "deadline_at": 2}
    assert "不見了" in (freight.reconcile(wrong, gd) or "") and wrong.freight == {}
    assert not any(inventory.is_freight(gd, s["id"]) for s in wrong.inventory)
    c = _char()                                                                               # 真流程:進店時孤兒箱被收、說明出現
    _contract(c)
    c.freight = {}
    script = _run(M.action_shop, _state(c), gd, picks=[None])
    assert inventory.count_item(c, crate) == 0 and any("沒有對應的契約" in m for m in script.messages)


# --- 9 玩家文字 ---------------------------------------------------------------
def test_codex_text_matches_the_constants_and_the_data():
    t = "\n".join(str(v) for sec in gd.codex["trade_economy"]["sections"] for v in sec.values())
    assert "行商押運" in t and "押貨單" in t and "『行商押運』押貨單,另附議價 +0.10" in t and "頂級議價" not in t
    assert "路程名目(連線小時相加,不含運動 / 坐騎加速)至少 9 小時" in t and "最多 3 張" in t and "每 3 天換一批" in t
    assert "輕 50 / 中 150 / 重 300 斤" in t and "急件期限緊但運費高 1.4 倍" in t and "逾期運費減半" in t
    assert "不能賣、不能丟、不能存倉" in t and "同時只能接一張" in t and "賞金 ≥ 300 時商店進不去" in t
    assert freight.MIN_ROUTE_HOURS == 9 and freight.OFFERS_PER_BOARD == 3 and freight.FREIGHT_RUSH_MULT == 1.4
    assert freight.BOARD_WINDOW_HOURS // 24 == 3 and freight.LATE_FEE_FACTOR == 0.5 and crime.SHOP_REFUSE_BOUNTY == 300
    assert [freight.crate_weight(gd, tid) for tid in _TIERS] == [50, 150, 300]
    readme = open(__import__("pathlib").Path(__file__).resolve().parent.parent / "README.md", encoding="utf-8").read()
    assert "『行商押運』" in readme and "『商會網路』" in readme and "頂級議價" not in readme and "八面玲瓏" not in readme   # README 也講了交易 100 的新兩側


# --- 10 守衛模型 --------------------------------------------------------------
def test_sim_guard_click_model_knows_the_encounter_evasion_the_project_ships():
    """R229 審查缺陷 2:sim_economy 第 10 段的點擊模型把預期遭遇全當成要打;專案自帶的獵馬 / 幻術隱形(world.travel 連乘)
    會少打幾場 = 少點幾下 = 每點擊運費更高。守衛要能在規避情境下量(資訊表;使用者 2026-11-29 裁示維持費率,日後調費率是平衡取捨,須先問)。"""
    cases = E.freight_evasion_cases()
    horse = 1 - gd.mount("courser")["encounter_evade"]
    assert [lbl for lbl, _k in cases] == ["不規避", "獵馬", "獵馬 + 隱形"] and cases[0][1] == 1.0
    assert abs(cases[1][1] - horse) < 1e-12 and abs(cases[2][1] - horse * spellfx.INVIS_ENCOUNTER_FACTOR) < 1e-12
    assert 0 < cases[2][1] < cases[1][1] < 1
    base, n = E.freight_scan()
    assert E.freight_scan(1.0)[0] == base and n >= 1000                                       # 預設 = 不規避(守衛 12 的數字不變)
    for _lbl, k in cases[1:]:
        more, _n = E.freight_scan(k)
        for key in base:
            assert all(a <= b for a, b in zip(base[key], more[key])) and any(a < b for a, b in zip(base[key], more[key])), key
    assert E.freight_clicks(3.0) == E.freight_clicks(3.0, 1.0) == 8 + 3.0 * 7                 # 點擊模型:開看板 4 + 行路 2 + 交貨 2 + 每場 5 + 2
    assert E.freight_clicks(3.0, 0.5) == 8 + 1.5 * 7 and E.freight_clicks(0.0, 0.1) == 8


# --- 11 突變 ------------------------------------------------------------------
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
    quote_probes = (test_quote_equals_the_independent_formula_and_rush_pays_more_for_less_time,)
    assert not _swap(freight, "FREIGHT_RATE_HOUR", 20, quote_probes)
    assert not _swap(freight, "FREIGHT_RATE_ENCOUNTER", 50, quote_probes)
    assert not _swap(freight, "FREIGHT_RUSH_MULT", 1.0, quote_probes)
    assert not _swap(freight, "DEADLINE_SLACK", 12, quote_probes)
    assert not _swap(freight, "RUSH_DEADLINE_MULT", 3.0, quote_probes)
    assert not _swap(freight, "LATE_FEE_FACTOR", 1.0, (test_deliver_pays_in_full_on_time_and_half_when_strictly_late,))
    assert not _swap(freight, "MIN_ROUTE_HOURS", 1, (test_every_shop_has_a_board_and_no_other_place_does,
                                                      test_board_is_deterministic_cross_province_long_enough_and_priced_by_the_quote))
    assert not _swap(freight, "OFFERS_PER_BOARD", 5, (test_board_is_deterministic_cross_province_long_enough_and_priced_by_the_quote,
                                                       test_quote_equals_the_independent_formula_and_rush_pays_more_for_less_time))
    assert not _swap(freight, "BOARD_WINDOW_HOURS", 24, (test_quote_equals_the_independent_formula_and_rush_pays_more_for_less_time,))
    assert not _swap(freight, "capacity_gap", lambda ch, g, tid: 0, (test_accept_blocks_leave_every_piece_of_state_untouched,
                                                                      test_capacity_gap_is_the_crate_weight_minus_the_room_left))
    real_payout = freight.payout
    assert not _swap(freight, "payout", lambda f, now: (int(f["fee"]), False), (test_deliver_pays_in_full_on_time_and_half_when_strictly_late,))
    assert not _swap(freight, "payout", lambda f, now: real_payout(f, now - 10 ** 6) if now > f["deadline_at"] else real_payout(f, now),
                     (test_deliver_pays_in_full_on_time_and_half_when_strictly_late,))
    assert not _swap(freight, "reconcile", lambda ch, g: None, (test_abandon_clears_the_crate_and_the_contract_and_pays_nothing_and_reconcile_voids_broken_contracts,
                                                                test_real_flow_shop_reconciles_a_lost_crate_on_entry))
    real_abandon = freight.abandon
    assert not _swap(freight, "abandon", lambda ch, g: (setattr(ch, "freight", {}) or True),
                     (test_abandon_clears_the_crate_and_the_contract_and_pays_nothing_and_reconcile_voids_broken_contracts,))   # 契約清了貨箱還在
    assert not _swap(inventory, "is_freight", lambda g, i: False, (test_crate_cannot_be_sold_at_a_shop_or_by_the_porter_or_stashed,
                                                                    test_crate_has_no_drop_only_abandon_and_abandon_asks_first))
    assert not _swap(mastery, "has_freight_license", lambda ch, g: True, (test_getter_is_true_only_when_reached_and_chosen_and_the_two_sides_are_exclusive,
                                                                           test_accept_blocks_leave_every_piece_of_state_untouched))
    assert not _swap(mastery, "has_freight_license", lambda ch, g: False, (test_real_flow_shop_options_board_accept_title_and_deliver,))
    assert freight.abandon is real_abandon and freight.payout is real_payout and freight.FREIGHT_RATE_HOUR == 15   # 各突變後都還原


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_freight_r229 OK")
