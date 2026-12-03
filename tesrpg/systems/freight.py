"""R229 行商押運(交易 100 二選一之一;opt_id `master_trader`,kind `freight_license`):押貨單。

為什麼這樣設計(R229 評估:counsel + Fable 獨立審查):價格側在 R223 全域鐵則下已無空間,所以這一側給「新的活動」。
貨是商會「發」的(不是買的)→ 沒有買價賣價的價差,不撞 R223 全域鐵則與 R225 ② 否決的理財商品;成本是真成本:
  ① 重量:貨箱 輕 50 / 中 150 / 重 300 斤。後期構築剩餘負重 340~490、法師只剩約 137 → 要靠力量 / 羽落術 / 坐騎鞍袋才接得了重貨;
     背著貨箱容易超重(R232:戰利品照樣入袋、但超重會拖慢旅行並削弱戰鬥)—— 機會成本。
  ② 遭遇:只出跨省且路程名目 ≥ MIN_ROUTE_HOURS(同省城鎮對中位僅 4 小時、幾乎無遭遇 = 沒有成本 → 不出);
     運費 =(路程名目時數 × FREIGHT_RATE_HOUR + 白天預期遭遇 × FREIGHT_RATE_ENCOUNTER)× 貨重乘數 ×(急件乘數)。
  ③ 期限(時間在「契約內」的價格;日常需求經 Fable 評估後不做,見 handoff R229):一般件期限寬、急件期限緊且運費高;
     逾期運費減半(LATE_FEE_FACTOR)。
定位 = 次要收入:每點擊收入遠低於地城(sim_economy 第 10 段守衛)。同時至多 1 張;存檔欄 `char.freight`(空 dict = 沒有)。

單一出處:`quote`(報價)/ `board_offers`(看板)/ `accept` / `deliver` / `abandon` / `reconcile`。
看板是**決定性**的(種子 = 出發地 + 三天視窗;不吃角色的亂數、不存檔):同一視窗內回來看還是同樣三張;
接單時把運費與期限寫進契約 → 之後的交貨只看契約(預覽 = 實領)。
"""
from __future__ import annotations

import math
import zlib

from tesrpg.rng import RNG

# --- 規則常數(改動後必跑 sim_economy.py 第 10 段守衛;測試寫死數字,常數被突變會紅)-------------------------------
FREIGHT_RATE_HOUR = 15          # 每「路程名目小時」運費(金);名目 = 各跳連線小時相加,不含運動 / 坐騎加速
FREIGHT_RATE_ENCOUNTER = 40     # 每次「白天預期遭遇」運費(金)
FREIGHT_RUSH_MULT = 1.4         # 急件運費乘數
FREIGHT_TIERS = (               # 貨箱階:id 對應 items.json 的 freight_crate_<id>(重量在那裡,單一出處)
    {"id": "light", "name": "輕", "mult": 1.0, "pick": 3},
    {"id": "medium", "name": "中", "mult": 1.2, "pick": 2},
    {"id": "heavy", "name": "重", "mult": 1.4, "pick": 1},
)
DEADLINE_MULT, DEADLINE_SLACK = 3.0, 24          # 一般件期限(小時)= ceil(名目時數 × 3) + 24
RUSH_DEADLINE_MULT, RUSH_DEADLINE_SLACK = 1.5, 6  # 急件期限(小時)= ceil(名目時數 × 1.5) + 6
LATE_FEE_FACTOR = 0.5           # 逾期交貨:運費 ×
MIN_ROUTE_HOURS = 9             # 只出路程名目 ≥ 此值的跨省單
OFFERS_PER_BOARD = 3            # 看板張數
BOARD_WINDOW_HOURS = 72         # 看板換貨視窗(= 商人補貨週期 world.RESTOCK_HOURS)
_DAYTIME = 12                   # 預期遭遇用白天的機率估(夜間 +0.10)

_TIER_IDS = tuple(t["id"] for t in FREIGHT_TIERS)


def tier_of(tier_id) -> dict | None:
    return next((t for t in FREIGHT_TIERS if t["id"] == tier_id), None)


def crate_id(tier_id: str) -> str:
    return f"freight_crate_{tier_id}"


def crate_weight(gamedata, tier_id: str) -> float:
    return gamedata.item(crate_id(tier_id))["weight"]


# --- 報價 ----------------------------------------------------------------------
def quote(hours: int, enc: float, tier_id: str, rush: bool) -> dict:
    """{fee 運費(金), deadline_hours 期限(小時)}。看板標籤、確認句、接單寫入契約、sim 守衛共用這一個函式。"""
    tier = tier_of(tier_id)
    fee = (FREIGHT_RATE_HOUR * hours + FREIGHT_RATE_ENCOUNTER * enc) * tier["mult"] * (FREIGHT_RUSH_MULT if rush else 1.0)
    if rush:
        deadline = math.ceil(hours * RUSH_DEADLINE_MULT) + RUSH_DEADLINE_SLACK
    else:
        deadline = math.ceil(hours * DEADLINE_MULT) + DEADLINE_SLACK
    return {"fee": max(1, round(fee)), "deadline_hours": deadline}


def route_profile(char, gamedata, dest_id: str) -> dict | None:
    """從目前所在地到 dest 的路線 {path, hours 名目, enc 白天預期遭遇(1 位小數)};到不了 → None。
    路線偏好不限(契約不隨玩家的避險設定而變;玩家可自行切偏好,到不了就是到不了)。
    enc = 沿途每個進入地點(含目的地)的白天遭遇率之和,是報價用的「定義數字」;`world.travel` 實際取每跳兩端較險(R144),
    所以真實遭遇略高於它(對每點擊守衛偏保守:enc 越高每點擊運費越低)。"""
    from tesrpg.systems import world
    path = world.route_to(char, gamedata, dest_id, caution="off")
    if not path:
        return None
    locs = gamedata.world["locations"]
    hours = world.route_hours(char, gamedata, path)
    enc = round(sum(world.encounter_chance(locs[n].get("danger", 0), _DAYTIME) for n in path), 1)
    return {"path": path, "hours": hours, "enc": enc}


def candidates(char, gamedata) -> list[str]:
    """從目前所在商店出發能接的目的地:有商店、不同省、路程名目 ≥ MIN_ROUTE_HOURS;依 id 排序(決定性)。"""
    from tesrpg.systems import world
    here = gamedata.location(char.location_id)
    out = []
    for lid, (_hops, hours) in world.routes_from(char, gamedata, caution="off").items():
        loc = gamedata.location(lid)
        if hours >= MIN_ROUTE_HOURS and loc.get("province") != here.get("province") and world.is_shop_location(gamedata, lid):
            out.append(lid)
    return sorted(out)


def board_offers(char, gamedata, now: int) -> list[dict]:
    """這家店此刻的押貨單(最多 OFFERS_PER_BOARD 張):[{to, tier, rush, hours, enc, fee, deadline_hours, est_hours}]。
    est_hours = 以你目前旅速估的路程小時(僅供顯示,不進契約)。非商店地點 → []。決定性:種子 = 出發地 + 視窗。"""
    from tesrpg.systems import world
    if not world.is_shop_location(gamedata, char.location_id):
        return []
    pool = candidates(char, gamedata)
    rng = RNG(seed=zlib.crc32(f"freight|{char.location_id}|{now // BOARD_WINDOW_HOURS}".encode("utf-8")))
    total_pick = sum(t["pick"] for t in FREIGHT_TIERS)
    offers: list[dict] = []
    for _ in range(min(OFFERS_PER_BOARD, len(pool))):
        dest = pool.pop(rng.randint(0, len(pool) - 1))
        roll = rng.randint(1, total_pick)
        rush = rng.randint(1, 3) == 1
        prof = route_profile(char, gamedata, dest)
        if not prof:
            continue
        tier = FREIGHT_TIERS[0]
        for t in FREIGHT_TIERS:
            if roll <= t["pick"]:
                tier = t
                break
            roll -= t["pick"]
        offers.append({"to": dest, "tier": tier["id"], "rush": rush, "hours": prof["hours"], "enc": prof["enc"],
                       "est_hours": world.route_hours_actual(char, gamedata, prof["path"]),
                       **quote(prof["hours"], prof["enc"], tier["id"], rush)})
    return offers


def capacity_gap(char, gamedata, tier_id: str) -> int:
    """接這階貨箱還差多少斤負重(夠 → 0)。看板標籤與 accept_block 共用。"""
    from tesrpg.systems import inventory
    room = inventory.max_weight(char, gamedata) - inventory.total_weight(char, gamedata)
    return max(0, math.ceil(crate_weight(gamedata, tier_id) - room))


# --- 契約 ----------------------------------------------------------------------
def active(char) -> dict | None:
    """進行中的押運契約;沒有 / 壞值 → None(不改存檔)。"""
    f = getattr(char, "freight", None)
    if not isinstance(f, dict) or not f or tier_of(f.get("tier")) is None:
        return None
    return f


def accept_block(char, gamedata, dest_id: str, now: int) -> str | None:
    """不能接這張單的原因代碼:'license' 沒選行商押運 / 'wanted' 通緝封店(R226)/ 'active' 已有一張 /
    'unlisted' 看板上沒有 / 'capacity' 負重不足;可以 → None。accept 與選單提示共用。"""
    from tesrpg.systems import crime, mastery
    if not mastery.has_freight_license(char, gamedata):
        return "license"
    if crime.shop_refuses(char, crime.province_of(char, gamedata)):
        return "wanted"
    if active(char):
        return "active"
    offer = next((o for o in board_offers(char, gamedata, now) if o["to"] == dest_id), None)
    if offer is None:
        return "unlisted"
    if capacity_gap(char, gamedata, offer["tier"]) > 0:
        return "capacity"
    return None


def accept(char, gamedata, dest_id: str, now: int) -> dict | None:
    """接單:貨箱入背包、契約寫進 char.freight(運費與期限在此固定)。回該張單;不能接 → None(不動任何狀態)。"""
    from tesrpg.systems import inventory
    if accept_block(char, gamedata, dest_id, now) is not None:
        return None
    offer = next(o for o in board_offers(char, gamedata, now) if o["to"] == dest_id)
    inventory.add_item(char, crate_id(offer["tier"]), 1)
    char.freight = {"from": char.location_id, "to": offer["to"], "tier": offer["tier"], "rush": bool(offer["rush"]),
                    "fee": int(offer["fee"]), "hours": int(offer["hours"]), "accepted_at": int(now),
                    "deadline_at": int(now) + int(offer["deadline_hours"])}
    return offer


def hours_left(contract: dict, now: int) -> int:
    """距期限幾小時(逾期為負)。"""
    return int(contract["deadline_at"]) - int(now)


def payout(contract: dict, now: int) -> tuple[int, bool]:
    """(實領運費, 是否逾期):準時全額,逾期 × LATE_FEE_FACTOR。"""
    late = now > int(contract["deadline_at"])
    return (round(int(contract["fee"]) * LATE_FEE_FACTOR) if late else int(contract["fee"])), late


def deliver_block(char, gamedata) -> str | None:
    """不能交貨的原因:'none' 沒有契約 / 'place' 不在目的地 / 'crate' 貨箱不在背包;可以 → None。"""
    from tesrpg.systems import inventory
    f = active(char)
    if not f:
        return "none"
    if char.location_id != f.get("to"):
        return "place"
    if inventory.count_item(char, crate_id(f["tier"])) < 1:
        return "crate"
    return None


def deliver(char, gamedata, now: int) -> dict | None:
    """交貨:收走貨箱、領運費、清契約。回 {fee 實領, full_fee, late, to};不能交 → None(不動任何狀態)。"""
    from tesrpg.systems import inventory
    if deliver_block(char, gamedata) is not None:
        return None
    f = active(char)
    fee, late = payout(f, now)
    inventory.remove_item(char, crate_id(f["tier"]), 1)
    char.gold += fee
    char.freight = {}
    return {"fee": fee, "full_fee": int(f["fee"]), "late": late, "to": f["to"]}


def _sweep_crates(char) -> int:
    """收走背包裡所有押運貨箱,回收走幾箱(abandon / reconcile 共用;貨箱沒有契約就毫無用處,不留孤兒)。"""
    from tesrpg.systems import inventory
    swept = 0
    for tier_id in _TIER_IDS:
        n = inventory.count_item(char, crate_id(tier_id))
        if n:
            inventory.remove_item(char, crate_id(tier_id), n)
            swept += n
    return swept


def abandon(char, gamedata) -> bool:
    """放棄押運(違約):貨箱作廢、契約清掉、沒有運費。連同背包裡任何殘留的押運貨箱一併收走。有東西被清 → True。"""
    did = bool(getattr(char, "freight", None))
    if _sweep_crates(char):
        did = True
    char.freight = {}
    return did


def reconcile(char, gamedata) -> str | None:
    """契約與貨箱對帳(進店 / 開看板時呼叫):三種壞狀態一律收乾淨並回說明,沒事 → None。
    ① 契約資料損毀(階別不認得 / 目的地不存在)→ 契約作廢、貨箱一併收走;② 有契約沒貨箱 → 契約作廢;
    ③ 有貨箱沒契約(壞檔把契約夾掉)→ 貨箱收走(沒有契約的貨箱無處可交,只會白佔負重)。
    (貨箱只能交貨或放棄,正常遊玩三種都不會發生;這是手改存檔 / 日後改資料〔刪地點、改階別〕的安全網,
    不讓契約卡死、也不讓商店標題拿不存在的地點出錯。)"""
    from tesrpg.systems import inventory
    if not getattr(char, "freight", None):
        return "你身上的押運貨箱沒有對應的契約,已作廢。" if _sweep_crates(char) else None
    f = active(char)
    to = f.get("to") if f else None
    if f is None or not isinstance(to, str) or to not in gamedata.world["locations"]:
        char.freight = {}
        _sweep_crates(char)
        return "押運契約的資料損毀,已作廢。"
    if inventory.count_item(char, crate_id(f["tier"])) < 1:
        char.freight = {}
        _sweep_crates(char)
        return "你的押運貨箱不見了 —— 契約視同違約,已作廢。"
    return None


def status_text(char, gamedata, now: int) -> str | None:
    """一句話狀態(商店標題 / HUD 用):「押運中:輕貨 → 夏暮 …(剩 N 小時)」或「已逾期 N 小時(運費減半)」;沒有契約 → None。"""
    f = active(char)
    if not f:
        return None
    tier = tier_of(f["tier"])
    left = hours_left(f, now)
    dest = gamedata.location(f["to"])["name"] if f.get("to") in gamedata.world["locations"] else f.get("to", "?")
    when = f"剩 {left} 小時" if left >= 0 else f"已逾期 {-left} 小時,運費減半"
    return f"押運中:{tier['name']}貨 → {dest}({when}{';急件' if f.get('rush') else ''})"


def flag_text(char, gamedata, now: int) -> str | None:
    """HUD 短標籤:「📦 押運→夏暮群島(剩 95 時)」/「📦 押運逾期」;沒有契約 → None。"""
    f = active(char)
    if not f:
        return None
    left = hours_left(f, now)
    dest = gamedata.location(f["to"])["name"] if f.get("to") in gamedata.world["locations"] else f.get("to", "?")
    return f"📦 押運→{dest}(剩 {left} 時)" if left >= 0 else f"📦 押運→{dest}(逾期)"
