"""犯罪與賞金:行竊、各行省賞金、衛兵盤查。

賞金按「行省 (province)」累計;帶著賞金進城會被衛兵攔下。
"""

from __future__ import annotations

from tesrpg.gamedata import GameData
from tesrpg.models import Character
from tesrpg.rng import RNG
from tesrpg.systems import progression, world

JAIL_DAYS_PER_BOUNTY = 0.02   # 每點賞金折算坐牢時數的係數

# R109 謀殺目擊/偵測:被撞見才吃賞金(潛殺乾淨無罰)。基礎目擊率依「城守密度」——
# 大城衛兵密佈最難脫身、小鎮次之、野外幾無耳目;再由潛行(背後了結)、夜色掩護遞減。
_MURDER_WITNESS_BASE = {"city": 0.75, "town": 0.55, "wilderness": 0.15, "dungeon": 0.10}
_MURDER_WITNESS_DEFAULT = 0.55            # 未知地點型別的保守值
MURDER_SNEAK_FACTOR = 0.006               # 每點潛行降低目擊率(sneak 100 → −0.60)
MURDER_NIGHT_BONUS = 0.15                 # 夜間(夜色掩護)額外降低目擊率
MURDER_WITNESS_FLOOR = 0.02               # 目擊率下限(再高明也可能倒楣被瞧見)
MURDER_WITNESS_CEIL = 0.95                # 目擊率上限


def province_of(char: Character, gamedata: GameData) -> str:
    return world.current_location(char, gamedata)["province"]


def murder_witness_chance(char: Character, gamedata: GameData, *, night: bool) -> float:
    """一樁謀殺被目擊(→ 追加賞金/惡名)的機率。城守密度(地點型別)為底,潛行+夜色遞減。
    授權獵殺(反間/聖戰)不走此路 → 由呼叫端以 sanctioned 略過。"""
    loc = world.current_location(char, gamedata)
    base = _MURDER_WITNESS_BASE.get(loc.get("type"), _MURDER_WITNESS_DEFAULT)
    chance = base - char.skill("sneak") * MURDER_SNEAK_FACTOR - (MURDER_NIGHT_BONUS if night else 0.0)
    return max(MURDER_WITNESS_FLOOR, min(MURDER_WITNESS_CEIL, chance))


def bounty(char: Character, province: str) -> int:
    return char.bounties.get(province, 0)


def add_bounty(char: Character, province: str, amount: int) -> None:
    char.bounties[province] = char.bounties.get(province, 0) + amount


def clear_bounty(char: Character, province: str) -> None:
    char.bounties[province] = 0


# --- 行竊 ---------------------------------------------------------------
# R225 ④ 行竊衰減:同一家店、同一個補貨期內,你下手越多次,店家越提防 —— 得手率每次 ×SHOP_THEFT_DECAY。
# 🔴 失手也計次(`shop_thefts` = 本補貨期行竊「次數」,含失手):只計得手的話,賞金可規避(隱形 / 武士特權 / 口才說退)的小偷
#    失手不痛不癢、可一直重試到得手,衰減就不是上限(量測:只計得手 → 一個補貨期偷 63 件、1.2 萬金;計每次嘗試 → 上限約 13 件)。
#    期望得手上限 = 得手率 /(1 − 衰減)(0.95 / 0.07 ≈ 13.6 件)。店家重新補貨(含投資落成)時歸零。
SHOP_THEFT_DECAY = 0.93
THEFT_COUNT_MAX = 1000          # 讀取端夾限(壞存檔 / 手改);0.93 ** 1000 早已 ≈ 0


def theft_count(char: Character, loc_id: str | None) -> int:
    """這家店本補貨期內的行竊次數(含失手;存檔裡的壞值一律夾成 0 ~ THEFT_COUNT_MAX 的整數)。"""
    raw = getattr(char, "shop_thefts", None)
    if not isinstance(raw, dict) or loc_id is None:
        return 0
    try:
        n = int(raw.get(loc_id, 0))
    except (TypeError, ValueError, OverflowError):
        return 0
    return max(0, min(THEFT_COUNT_MAX, n))


def steal_chance(char: Character, gamedata: GameData, item_id: str | None = None) -> float:
    """得手機率:潛行 + 安全為主 + 里程碑「順手牽羊」加成(theft_skill)。基礎值夾 [0.05, 0.95];
    R225 ④:再乘「本補貨期在這家店已下手次數」的衰減 SHOP_THEFT_DECAY ** n(n > 0 時結果可低於 0.05)。
    R144 現實邏輯:贓物越大越重越難藏(順走雙手戰斧 ≠ 摸走戒指)—— 帶 item_id 時
    依重量扣減(0.015/重·夾 0.35);item_id=None(舊呼叫端)→ 原公式 byte-identical。"""
    from tesrpg.systems import mastery, spellfx
    base = (0.25 + char.skill("sneak") * 0.005 + char.skill("security") * 0.003
            + mastery.theft_bonus(char, gamedata).get("steal_bonus", 0.0)
            + spellfx.charm_steal_bonus(char))   # R104 幻術魅惑術:降低偷竊風險(提高得手率)
    if item_id is not None:
        base -= min(0.35, (gamedata.item(item_id).get("weight", 0) or 0) * 0.015)
    p = max(0.05, min(0.95, base))
    n = theft_count(char, getattr(char, "location_id", None))
    if n:                                           # R225 ④:本補貨期在這家店下手越多次越難(n = 0 → 不做任何運算,逐位元組同舊)
        p *= SHOP_THEFT_DECAY ** n
    return p


def steal_fine(char: Character, gamedata: GameData, item_id: str) -> int:
    """R202 行竊失手的賞金增量(單一出處:選單預覽「失手賞金 +N」與實擲 `steal_item` 共用)。
    max(20, 價值×2) × 「順手牽羊」失風賞金減免(mastery.theft_bonus)× 幻術魅惑術失風賞金 ×0.7(R104)。"""
    from tesrpg.systems import mastery, spellfx
    value = gamedata.item(item_id)["value"]
    bf = mastery.theft_bonus(char, gamedata).get("bounty_factor", 1.0)   # 「順手牽羊」失風賞金減免
    return int(round(max(20, value * 2) * bf * spellfx.charm_bounty_factor(char)))   # R104 幻術魅惑術:失風賞金 ×0.7


def steal_item(char: Character, gamedata: GameData, item_id: str, rng: RNG) -> dict:
    """嘗試從商店順手牽羊。回傳 {ok, caught, bounty_added, hours, tired, skill_events}。

    每次嘗試付出潛行 practice 的體力 + 時間成本(由呼叫端推進時間),
    讓行竊不再繞過正規訓練的代價;且**得手才學到手藝**(被抓不給潛行 xp →
    杜絕「故意被抓刷潛行」)。
    """
    from tesrpg.systems import inventory
    province = province_of(char, gamedata)
    xp, hours, tired = progression.practice_cost(char, gamedata, "sneak")
    success = rng.chance(steal_chance(char, gamedata, item_id))            # 擲骰順序與機率函式同舊(先擲、後記次數)
    if isinstance(getattr(char, "shop_thefts", None), dict) and getattr(char, "location_id", None):
        char.shop_thefts[char.location_id] = theft_count(char, char.location_id) + 1   # R225 ④:不論得手與否都記一次
    if success:
        inventory.add_item(char, item_id, 1)
        inventory.mark_stolen(char, item_id, 1)      # R223:偷來的是贓物(一般商店不收、被捕會沒收)
        events = progression.use_skill(char, gamedata, "sneak", xp)
        return {"ok": True, "caught": False, "bounty_added": 0,
                "hours": hours, "tired": tired, "skill_events": events}
    fine = steal_fine(char, gamedata, item_id)
    add_bounty(char, province, fine)
    return {"ok": False, "caught": True, "bounty_added": fine,
            "hours": hours, "tired": tired, "skill_events": []}


# --- 衛兵盤查 -----------------------------------------------------------
def jail_hours(amount: int) -> int:
    return max(6, int(amount * JAIL_DAYS_PER_BOUNTY * 24))


def serve_sentence(char: Character, gamedata: GameData, time) -> dict:
    """入獄服刑:清空當地賞金、推進時間。R223:被捕 → 身上的贓物一併沒收(`confiscated` = [(item_id, 件數)])。"""
    from tesrpg.systems import inventory
    province = province_of(char, gamedata)
    amt = bounty(char, province)
    hours = jail_hours(amt)
    time.advance(hours)
    clear_bounty(char, province)
    return {"hours": hours, "cleared": amt, "confiscated": inventory.confiscate_stolen(char, gamedata)}


def pay_fine(char: Character, gamedata: GameData) -> dict:
    """繳清當地罰金。付不起 → ok False、什麼都不動。R223:繳了罰金也算被捕 → 身上的贓物一併沒收。"""
    from tesrpg.systems import inventory
    province = province_of(char, gamedata)
    amt = bounty(char, province)
    if char.gold < amt:
        return {"ok": False, "owed": amt}
    char.gold -= amt
    clear_bounty(char, province)
    return {"ok": True, "paid": amt, "confiscated": inventory.confiscate_stolen(char, gamedata)}


# --- 通緝身份(純衍生·零存檔欄)------------------------------------------------
#   雙軸刻意不耦合:威脅側讀 active_heat(由賞金衍生·付清/坐牢即降溫=可管理的脫身閥);
#   地下側讀 outlaw_standing(由累積惡名 infamy 衍生·終身·清賞金不抹去)。
#   階梯複用 lycanthropy.tier 的 `sum(1 for thr in THRESHOLDS if v>=thr)` 慣用法。
#   全為只吃 char 的純函式(無 gamedata/rng/state)→ sim/測試/威脅側/地下側共用同一真相源。
ACTIVE_HEAT_THRESHOLDS = (80, 300, 700)      # 最高省賞金 → 路途獵殺 tier 0..3(可清)
OUTLAW_THRESHOLDS = (5, 20, 50)              # 累積惡名 → 地下身份 tier 0..3(終身)
_NOTORIETY_TITLES = ("", "通緝犯", "惡名昭彰", "江湖鬼影")   # outlaw_standing 對應稱號
FENCE_BONUS_BY_TIER = (0.0, 0.15, 0.30, 0.45)   # 銷贓加價(對標盜賊公會 0.40·上限 0.45)

# R226 賞金封店:該省賞金 ≥ 此值 → 一般商店(action_shop:買 / 賣 / 行竊 / 投資)不讓你進;銷贓 / 黑市 / 旅店 / 訓練等不受影響。
# 沿用路途獵殺 tier 2 的門檻(= 不新增常數;高於說退上限 TALK_DOWN_MAX 與武士放行線 → 小額賞金仍可由說退 / 武士化解,不會一碰就封店)。
# 只看賞金,不看戰鬥力 / 隱形 / 倉庫 → 補上「當場被抓」(衛兵來抓)會被打得過衛兵者、隱形者繞過的缺口(R226 量測)。
# 解除 = 清賞金:入城被捕 / 向衛兵自首(廣場動作)/ 武士放行 / 兄弟會洗白;說退只有「說退上限夠高」的構築才夠得到封店線
# (一般 120;里程碑「巧言脫罪」+80、灰狐面具 +120,最高 320 —— 失敗即強制處置)。單一判斷點 = 這個函式。
SHOP_REFUSE_BOUNTY = ACTIVE_HEAT_THRESHOLDS[1]


def shop_refuses(char: Character, province: str) -> bool:
    """該省的一般商店是否拒絕為你服務(通緝中:賞金 ≥ SHOP_REFUSE_BOUNTY)。"""
    return bounty(char, province) >= SHOP_REFUSE_BOUNTY


# R226 續:拔劍反抗、打死衛兵 = 殺官重罪 —— 每「打死」一名衛兵 +GUARD_KILL_BOUNTY 賞金、+GUARD_KILL_INFAMY 惡名
# (使用者拍板 700;對照:當眾謀殺一名平民 500 / +2,見 brotherhood.MURDER_BOUNTY)。700 = 路途獵殺 tier 3 門檻 → 打死一名就直達
# 最高獵殺階,並越過封店線。只計打死的(逃走留下活的衛兵不算);隊長算一名。
# 🔴 不計 char.murders:那個欄位是「謀殺無辜者」—— 血債招募(BLOOD_DEBT_THRESHOLD = 1)、成就「血債累累」、一生傳奇標籤都讀它,
#    計入會讓贏一場拒捕戰就觸發夜母使者招募。使用者拍板(b):另記 char.guard_kills(殺官數),顯示在角色卡與一生傳奇,不影響上述三處。
GUARD_KILL_BOUNTY = 700
GUARD_KILL_INFAMY = 2


def guard_kill_penalty(char: Character, province: str, killed: int) -> int:
    """拒捕戰後依「打死的衛兵數」加賞金與惡名;回實際加的賞金(0 = 沒打死任何一名,什麼都不動)。"""
    if killed <= 0:
        return 0
    amount = killed * GUARD_KILL_BOUNTY
    add_bounty(char, province, amount)
    char.infamy += killed * GUARD_KILL_INFAMY
    char.guard_kills += killed            # 殺官數:另記一欄(使用者拍板 b),不碰 murders → 不觸發兄弟會招募 / 不計成就「血債累累」
    return amount


def legacy_label(char: Character) -> str | None:
    """一生傳奇「血業」的殺官事蹟(與兄弟會的謀殺標籤併列;沒打死過衛兵 → None)。"""
    n = getattr(char, "guard_kills", 0)
    return f"殺官重犯(打死衛兵 {n} 名)" if n > 0 else None


def max_bounty(char: Character) -> int:
    """玩家當前最高的「單一行省」賞金(取最大·非加總)。無賞金 → 0。"""
    return max(getattr(char, "bounties", {}).values(), default=0)


def active_heat(char: Character) -> int:
    """路途獵殺強度 tier(0..3),由最高省賞金衍生 —— 威脅軸·可清(付清/坐牢該省即降溫)。"""
    v = max_bounty(char)
    return sum(1 for thr in ACTIVE_HEAT_THRESHOLDS if v >= thr)


def outlaw_standing(char: Character) -> int:
    """地下身份 tier(0..3),由累積惡名 infamy 衍生 —— 身份軸·終身(清賞金不降)。"""
    v = getattr(char, "infamy", 0)
    return sum(1 for thr in OUTLAW_THRESHOLDS if v >= thr)


def next_outlaw_threshold(char: Character) -> int | None:
    """地下身份下一階的惡名門檻(已達頂階 → None);與 outlaw_standing 同一把尺(角色卡「聲望與通緝」用)。"""
    v = getattr(char, "infamy", 0)
    return next((thr for thr in OUTLAW_THRESHOLDS if v < thr), None)


def next_notoriety_title(char: Character) -> str | None:
    """地下身份下一階的稱號(已達頂階 → None);與 next_outlaw_threshold 同階。"""
    tier = outlaw_standing(char)
    return _NOTORIETY_TITLES[tier + 1] if tier < len(OUTLAW_THRESHOLDS) else None


def notoriety_tier(char: Character) -> int:
    """惡名總評(UI/世界脈動·取兩軸最大);**不**用於閘戰鬥(戰鬥只讀 active_heat)。"""
    return max(active_heat(char), outlaw_standing(char))


def is_outlaw(char: Character) -> bool:
    """是否亡命徒(可見地下世界):地下身份達 tier1 **或** 當前有賞金在身
    (雙軸:有賞金即開門·累積惡名讓門常開)。"""
    return outlaw_standing(char) >= 1 or max_bounty(char) > 0


def notoriety_title(char: Character) -> str:
    """亡命徒身分稱號(由地下身份 tier;tier0 → 空字串)。"""
    return _NOTORIETY_TITLES[outlaw_standing(char)]


def fence_bonus(char: Character) -> float:
    """銷贓加價倍率(由地下身份 tier;上限 0.45)。"""
    return FENCE_BONUS_BY_TIER[outlaw_standing(char)]
