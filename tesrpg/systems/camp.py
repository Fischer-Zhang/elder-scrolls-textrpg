"""R231 A1 紮營風險:讓不安全的地方休息不安全(野外 / 地城門口)。

背景(Fable 審查 + sim_camp 基線量測):旅行出地城一跳遭遇率可達 85%,但在同一個門口睡 24 小時只有約一成遇上一頭野狼
(而且舊版 action_rest 先全部回復才結算)—— 免費滿血回復是現行最好的解,旅店 / 自宅 / 營地三種休息沒有差別。
A1:休息每 8 小時一段判定遭襲,機率 = K_AMBUSH × 旅行遭遇率(`world.encounter_chance`:隨所在地危險度、含夜間 +0.10),
再乘旅行同一組規避(坐騎 `encounter_evade` / 吸血鬼夜視 / 隱形)—— 不新增任何平衡槓桿;被襲 = `camp_ambush` 事件
(迎戰 / 潛行 / 運動 / 格擋 / 毀滅,檢定成功可避戰),敵人 = 在地遭遇(`combat.random_encounter`,上限 = 危險度 + 1,同 `world.travel`)。
只有野外與地城門口不安全;城鎮 / 旅店 / 自宅安全(沒有旅店的地點才需要這個風險)。

K_AMBUSH = 0.5 的依據(`sim_camp.py` 基線量測,handoff R231):中階戰士在危險度 3 清完地城後,門口睡 24 小時的死亡率 ≈ 走回旅店
(6.4% vs 5.2%),三條路(門口 / 走回旅店 / 旅店)各有理由;終局構築幾乎沒影響(過路費)。量測是保守上界(不含檢定避戰與逃跑)。

安頓期:在同一處紮營的前 SETTLE_HOURS 小時風險 ×SETTLE_MULT(剛出地城最脆弱)。以「累計紮營小時」計(`char.camp_*`),
所以把長休拆成很多段短休鑽不了漏洞;風險逐小時累積(hazard)→ 切段與否機率相同(切段中立)。

審查後補的三條(對抗審查 R231 A1):
  ‧ 玩家自己的軍營駐地(`char.camp`)視為安全 —— 駐軍守夜(R111 同款:軍營駐守的地城不會被重踞);`is_unsafe(..., char)`。
  ‧ 限時狀態逐小時看「那一刻還有沒有效」(`spellfx.invis_encounter_factor(char, at)`):3 小時的隱形不該罩住 24 小時的睡眠;
    切段中立因此對隱形也成立。限時藥水 / 法術效果則由 `main.action_rest` 在每次睡眠後補做到期處理(戰鬥看到的不是過期增益)。
  ‧ 襲擊戰鬥自己會多耗 1 小時(`run_battle` 結尾),後面各段的鐘點與記帳的結束時刻都以真實時鐘為準(`ambush_chance` 的 t0 由呼叫端平移、`record(end=)`)。
"""
from __future__ import annotations

import math
from types import SimpleNamespace

from tesrpg.systems import combat, mounts, spellfx, vampirism, world

K_AMBUSH = 0.5                  # 每 8 小時遭襲機率 = K × 旅行遭遇率(基線量測的中階「無差異點」)
SEGMENT_HOURS = 8               # 判定的段長(小時)
SETTLE_HOURS = 8                # 安頓期:同一處紮營的前幾個累計小時
SETTLE_MULT = 0.5               # 安頓期內的風險倍率
SETTLE_GAP_HOURS = 24           # 上次紮營結束後超過這麼久 → 安頓期重算
MAX_P8 = 0.95                   # 每 8 小時遭襲機率上限(遭遇率本身已封頂 0.85)
UNSAFE_TYPES = ("wilderness", "dungeon")
LOCAL_FOE = "@local"            # events.json 的 combat 效果用它代表「在地敵人」(main.run_event 解析)
AMBUSH_EVENT = "camp_ambush"    # 紮營襲擊事件 id(action_rest 叫它;它同時留在休息事件池當「權重佔位」,見 main.maybe_event)


def is_unsafe(gamedata, loc_id: str, char=None) -> bool:
    """野外與地城門口不安全;城鎮 / 旅店 / 自宅安全。給了 char:玩家自己的軍營駐地(`char.camp`)也安全(駐軍守夜)。"""
    if char is not None and loc_id and getattr(char, "camp", "") == loc_id:
        return False
    return gamedata.location(loc_id).get("type") in UNSAFE_TYPES


def segments(hours: int) -> list[tuple[int, int]]:
    """休息 hours 小時切成每 8 小時一段:[(段起點小時, 段長)];最後一段可以較短。"""
    return [(o, min(SEGMENT_HOURS, hours - o)) for o in range(0, hours, SEGMENT_HOURS)]


def checkpoint(seg: tuple[int, int]) -> int:
    """這一段的襲擊發生在「已睡幾小時」:段中點(睡 4 / 12 / 20 小時 —— sim_camp 量測的時點)。"""
    off, length = seg
    return off + length // 2


def settle_used(char, loc_id: str, now: int) -> int:
    """在 loc_id 已累計的紮營小時(換地方 / 超過 SETTLE_GAP_HOURS 沒紮營 → 0)。"""
    if getattr(char, "camp_loc", "") != loc_id or now - int(getattr(char, "camp_last", 0)) > SETTLE_GAP_HOURS:
        return 0
    return max(0, int(getattr(char, "camp_hours", 0)))


def record(char, loc_id: str, t0: int, hours: int, end: int | None = None) -> None:
    """休息(不安全地點)結束後記帳:累計紮營小時(睡了幾小時)與結束時刻。
    `end` = 真實結束時刻(襲擊戰鬥會多耗時間,呼叫端傳 state.time.absolute_hours());不給 = t0 + hours。"""
    if getattr(char, "camp_loc", "") != loc_id or t0 - int(getattr(char, "camp_last", 0)) > SETTLE_GAP_HOURS:
        char.camp_loc, char.camp_hours = loc_id, 0
    char.camp_hours = min(1000, int(char.camp_hours) + hours)
    char.camp_last = t0 + hours if end is None else max(int(end), t0 + hours)


def p8(char, gamedata, hour: int, at: int | None = None) -> float:
    """所在地、這個鐘點的「每 8 小時遭襲機率」(未計安頓期):K × 旅行遭遇率 × 旅行同一組規避。
    `at` = 那個小時的絕對時刻:限時隱形只算到期前的小時(不給 = 以目前狀態計)。"""
    loc = world.current_location(char, gamedata)
    enc = world.encounter_chance(int(loc.get("danger", 0)), hour)
    evade = ((1 - mounts.encounter_evade(char, gamedata))
             * (1 - vampirism.night_evade(char, SimpleNamespace(hour=hour)))
             * spellfx.invis_encounter_factor(char, at))
    return max(0.0, min(MAX_P8, K_AMBUSH * enc * evade))


def ambush_chance(char, gamedata, t0: int, offset: int, length: int, used0: int) -> float:
    """這一段(休息起點絕對小時 t0、第 offset 小時起、長 length 小時;休息前已累計紮營 used0 小時)被襲的機率。
    逐小時累積風險(每小時風險率 = −ln(1 − p8) / 8,安頓期內 ×SETTLE_MULT)→ 1 − exp(−總風險):切段與否機率相同。"""
    hazard = 0.0
    for i in range(length):
        p = p8(char, gamedata, (t0 + offset + i) % 24, at=t0 + offset + i)
        if p > 0:
            hazard += -math.log(1 - p) / SEGMENT_HOURS * (SETTLE_MULT if used0 + offset + i < SETTLE_HOURS else 1.0)
    return 1 - math.exp(-hazard)


def risk_line(char, gamedata, now: int) -> tuple[float, int] | None:
    """休息提示用:(接下來 8 小時遭襲機率, 安頓期還剩幾小時);此地安全 → None。與實擲同一個 ambush_chance(預覽 = 實擲)。"""
    if not is_unsafe(gamedata, char.location_id, char):
        return None
    used = settle_used(char, char.location_id, now)
    return ambush_chance(char, gamedata, now, 0, SEGMENT_HOURS, used), max(0, SETTLE_HOURS - used)


def local_ambusher(gamedata, state, rng):
    """在地敵人:`combat.random_encounter`,上限 = 所在地危險度 + 1、所在地生態(與 world.travel 同)。"""
    loc = world.current_location(state.player, gamedata)
    return combat.random_encounter(gamedata, state.player.level, rng, max_danger=int(loc.get("danger", 1)) + 1,
                                   biome=loc.get("biome"))
