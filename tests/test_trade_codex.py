"""圖鑑「買賣、議價與行情」(trade_economy)的事實守衛 —— R227 後續(使用者「補」:圖鑑與 README 原本完全沒講議價 / 投資商店 / 行情 / 溢出折抵)。

R60 / R227 文字對帳的教訓:沒有數字守衛的策展文字會悄悄漂移。這個主題的每個數字都從真實常數 / 資料算出來比對,
里程碑名稱必須真的存在於 mastery.json;常數或資料變了、文字沒跟 → 紅燈。
"""
import json
import pathlib
import statistics as S

from tesrpg import formulas
from tesrpg.gamedata import get_gamedata
from tesrpg.systems import divines, housing, renown, world

import sim_economy as E

gd = get_gamedata()
ROOT = pathlib.Path(__file__).resolve().parent.parent


def _topic_text():
    entry = gd.codex["trade_economy"]
    return "\n".join(str(v) for sec in entry["sections"] for v in sec.values())


def _readme():
    return (ROOT / "README.md").read_text(encoding="utf-8")


def _pct(x):
    return f"{round(x * 100)}%"


def test_topic_exists_and_sits_between_crime_and_services_directory():
    e = gd.codex["trade_economy"]
    assert e["title"] == "買賣、議價與行情"
    assert gd.codex["crime_bounty"]["order"] < e["order"] < gd.codex["services_directory"]["order"]


def test_price_formula_numbers_equal_the_real_constants():
    t = _topic_text()
    b = world
    assert f"÷ {int(b.BARTER_SKILL_DIVISOR)}" in t and f"魅力 × {b.BARTER_ATTR_WEIGHT}" in t
    assert f"最高 {b.BARTER_CAP}" in t
    assert f"底價 × ({b.BUY_BASE_MULT} − 議價係數)" in t
    assert f"最低 {b.BUY_BASE_MULT - b.BARTER_CAP:.1f} 倍" in t
    assert f"底價 × ({b.SELL_BASE_MULT} + 議價係數 × {b.SELL_BARTER_MULT})" in t
    assert f"最高 {b.SELL_BASE_MULT + b.BARTER_CAP * b.SELL_BARTER_MULT:.1f} 倍" in t
    # 新手(交易 5 魅力 40)的實際倍率:文字寫「約 2.0 倍 / 約 0.4 倍」
    novice = E.make_char(mercantile=5, personality=40)
    d = world._disposition_factor(novice, gd)
    assert round(b.BUY_BASE_MULT - d, 1) == 2.0 and round(b.SELL_BASE_MULT + d * b.SELL_BARTER_MULT, 1) == 0.4
    assert "新手約 2.0 倍" in t and "新手約 0.4 倍" in t
    # 交易 100 + 魅力 100 真的頂到上限
    maxed = E.make_char(**E.MAXED)
    assert world._disposition_factor(maxed, gd) == b.BARTER_CAP


def test_milestone_names_and_values_exist_in_the_data():
    t = _topic_text()
    opts = {o["name"]: o for n in gd.mastery for o in n["options"]}
    for name in ("議價入門", "精算買賣", "行商人脈", "頂級議價", "商會網路", "口才入門", "魅惑交易", "懾心術"):
        assert name in opts and name in t, name
    node = {n["id"]: [o["name"] for o in n["options"]] for n in gd.mastery}          # 哪些是二選一、哪些自動取得
    assert len(node["mercantile_25"]) == 1 and len(node["speechcraft_25"]) == 1
    assert len(node["mercantile_50"]) == len(node["mercantile_100"]) == len(node["illusion_75"]) == 2
    assert f"魅力 +{opts['商會網路']['attr']['personality']}" in t and f"議價 +{opts['頂級議價']['disposition_bonus']:.2f}" in t
    assert f"議價 +{opts['精算買賣']['disposition_bonus']}" in t
    assert f"補貨量 ×{opts['行商人脈']['restock_mult']}" in t


def test_discount_and_markup_numbers_equal_the_real_constants():
    t = _topic_text()
    assert " / ".join(map(str, renown.FAME_THRESHOLDS)) in t and " / ".join(map(str, renown.INFAMY_SOCIAL_THRESHOLDS)) in t
    assert f"買價 −{_pct(renown.PRICE_FAME_DISCOUNT_PER_TIER)}" in t and f"最多 −{_pct(renown.PRICE_DISCOUNT_CAP)}" in t
    assert f"每階 +{_pct(renown.PRICE_INFAMY_MARKUP_PER_TIER)}" in t and f"最多 +{_pct(renown.PRICE_MARKUP_CAP)}" in t
    blessed = E.make_char(blessing=True)
    assert f"買價 −{_pct(1 - divines.buy_price_factor(blessed))}" in t                # 澤尼薩爾祝福
    assert f"買價 −{_pct(housing.TRADE_PACT_DISCOUNT)}" in t                           # 在地商誼
    assert f"貴 {int(world.LOCKPICK_OUTSIDER_MARKUP)} 倍" in t                         # 開鎖器非會員加價


def test_market_numbers_equal_the_real_constants_and_data():
    t = _topic_text()
    assert f"+{_pct(world.MARKET_FAVORED_MULT - 1)}" in t and f"−{_pct(1 - world.MARKET_GLUTTED_MULT)}" in t
    pulses = []

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("market"), dict) and "mult" in o["market"]:
                pulses.append(o["market"]["mult"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)
    walk(gd.world_pulse)
    assert pulses and set(pulses) == {1.3} and "目前一律 +30%" in t                  # 全部脈動行情都是 ×1.3(不是「通常」)
    windows = set()

    def walk_w(o):
        if isinstance(o, dict):
            if isinstance(o.get("market"), dict):
                windows.add(o.get("active_window_days"))
            for v in o.values():
                walk_w(v)
        elif isinstance(o, list):
            for x in o:
                walk_w(x)
    walk_w(gd.world_pulse)
    assert windows == {8} and "約 8 天" in t, windows                                  # 行情聚光視窗 8 天
    assert "四方傳聞" in t and "節慶" not in t and "戰事" not in t                      # 脈動資料裡沒有節慶 / 戰事類(R227 查證:曾寫錯)
    st_char = E.make_char(**E.MAXED)
    prov_with_pref = next(p for p, v in gd.market["provinces"].items() if v.get("favored"))
    loc = next(lid for lid, d in gd.world["locations"].items() if d.get("province") == prov_with_pref and d.get("merchant_stock"))
    assert world.market_line(st_char, gd, loc, 0).startswith("本地商人收購行情")      # 「進商店時第一行會寫本地行情」


def test_restock_and_investment_numbers_equal_the_real_constants():
    t = _topic_text()
    assert f"每 {world.RESTOCK_HOURS // 24} 天補一次貨" in t
    one, two = world.SHOP_INVEST_TIERS
    assert f"『{one['name']}』{one['price']:,} 金" in t and f"『{two['name']}』{two['price']:,} 金" in t
    assert world.SHOP_INVEST_RESTOCK_MULT == 2 and "補貨量加倍" in t and "至少補兩件" in t
    assert world.SHOP_ORDER_TIER == 2 and two["name"] == "商會門路"                    # R228:第二階 = 訂貨門路(不再擴大目錄)
    assert "大城貨源" not in t and "另賣大城" not in t and "不會多出新貨" not in t       # R228 之前的舊說法不得殘留
    # 「每樣貨至少補兩件」:第一階 tier 1 最少 2 件
    assert min(world.shop_qty(q, 1, 1.0) for q in range(0, 8)) >= 2


def test_commerce_order_text_equals_the_constants_and_the_data():
    """R228 商會訂貨的每個數字 / 條件都從常數與資料算出來比對:加價、張數上限、到貨時間、訂貨範圍、邊境例外。"""
    t = _topic_text()
    assert f"買價的 +{_pct(world.ORDER_MARKUP)}" in t and "向上取整" in t              # 加價 25%,訂貨價 = ceil
    assert f"最多同時 {world.ORDER_MAX_OPEN} 張未取貨訂單" in t and "到了還沒取的也算" in t
    assert f"約 {world.RESTOCK_HOURS // 24} 天內" in t and "下次補貨時到" in t         # 到貨 = 該店下次補貨
    for phrase in ("不可取消、不退款", "訂的貨不上架,別人偷不到", "回來選『取貨』免費領取", "背不下的留在單子上",
                   "同省其他商店賣的貨", "省城可以訂全國各店賣的貨", "本店本來就賣的不列",
                   ):
        assert phrase in t, phrase
    # 「不代訂」的清單逐項點名(R228 審查 nit:原寫「礦錠」過度概括,金錠其實可訂)—— 名稱取自資料,集合與 world._SUPPLY_RULE_GOODS 逐一對帳
    named = ("iron_ingot", "steel_ingot", "moonstone_ingot", "dwarven_ingot", "malachite_ingot", "ebony_ingot", "bolt_of_cloth", "wolf_pelt")
    gems = tuple(world._EMPTY_GEM_STOCK) + tuple(world._EMPTY_GEM_STOCK_MAJOR)
    assert set(named) | set(gems) == set(world._SUPPLY_RULE_GOODS) and len(gems) == 6          # 新增一種規則供應的貨 → 這裡與文字都要改
    assert f"{'、'.join(gd.item_name(i) for i in named)}與六級空魂石照城鎮規則供應,商會不代訂" in t
    assert "礦錠" not in t and "獸皮" not in t                                                  # 舊的過度概括說法不得殘留
    assert "gold_ingot" in {i for lid in gd.world["locations"] for i in world.orderable_items(gd, lid)}   # 其他錠(金錠)確實可訂 → 為什麼文字要逐項點名
    assert not set(world._SUPPLY_RULE_GOODS) & {i for lid in gd.world["locations"] for i in world.orderable_items(gd, lid)}   # 「商會不代訂」= 全國沒有任何店訂得到
    # 「同省沒有任何本店缺的貨時不賣第二階(邊境的四座鎮賣的貨完全相同)」—— 資料層守住這句話
    border = [lid for lid, d in gd.world["locations"].items() if d.get("province") == "邊境" and d.get("merchant_stock")]
    assert f"邊境的{'一二三四五六七八九'[len(border) - 1]}座鎮賣的貨完全相同" in t, len(border)
    assert len({tuple(sorted(gd.location(b)["merchant_stock"])) for b in border}) == 1          # 真的完全相同
    assert all(world.orderable_items(gd, b) == [] for b in border)                              # 所以沒東西可訂
    assert all(world.orderable_items(gd, city) for city in world.MAJOR_CITIES)                  # 省城(全國)一定有得訂
    other = [lid for lid in gd.world["locations"] if world.merchant_catalog(gd, lid) and lid not in border]
    assert all(world.orderable_items(gd, lid) for lid in other)                                  # 其餘店都有得訂 → 都賣第二階


def test_service_rebate_numbers_equal_the_real_constants():
    t = _topic_text()
    per_tenth = world.SERVICE_REBATE_PER_OVERFLOW * 0.1
    assert f"溢出每 0.1 折 {_pct(per_tenth)}" in t
    assert f"最高 −{_pct(world.SERVICE_REBATE_CAP)}" in t
    assert f"溢出 {world.SERVICE_REBATE_CAP / world.SERVICE_REBATE_PER_OVERFLOW:g} 即頂到" in t


def test_readme_trade_bullet_matches_the_constants():
    r = _readme()
    b = world
    assert f"{b.BUY_BASE_MULT} − 議價係數" in r and f"{b.SELL_BASE_MULT} + 議價係數 × {b.SELL_BARTER_MULT}" in r
    assert f"最高 −{_pct(b.SERVICE_REBATE_CAP)}" in r
    one, two = b.SHOP_INVEST_TIERS
    assert f"{one['price']:,} / {two['price']:,} 金" in r
    assert f"價錢加 {_pct(b.ORDER_MARKUP)}" in r and "可向商會訂貨" in r and "另賣大城貨" not in r   # R228
    assert f"+{_pct(b.MARKET_FAVORED_MULT - 1)} / −{_pct(1 - b.MARKET_GLUTTED_MULT)}" in r
    assert "買賣、議價與行情" in r
    assert "四方傳聞" in r and "脈動時另有" not in r                                    # 玩家看到的名稱是「四方傳聞」,不是「脈動」
    assert "偷來的贓物除外" in r                                                        # 贓物是明文例外(fence_stolen_price)


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
