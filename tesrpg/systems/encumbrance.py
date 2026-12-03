"""R232 超重懲罰 —— 負重超過上限後,身體「很難正常發揮」。

使用者 2026-11-30:「負重後續需要有超重懲罰」·「評估非線性,為了強化負重管理必須」·「應該影響命中與閃避(身背重物身體很難正常發揮)」;
曲線與各管道最大值由 `sim_overload.py` / 評估量測定案(使用者「照建議」)。

規格:
  ‧ o = 超重比例 = (總重 − 上限) ÷ 上限(沒超 = 0)。上限 = `inventory.max_weight`(力量 ×5 + 羽落術 + 飽食的負重附帶〔超重修正〕+ 騎乘鞍袋)。
  ‧ **非線性**:u = min(o, O_CAP) ** POWER(POWER = 1.5)。10% 內幾乎無感、25% 有感、50% 痛、75% 起癱瘓、100% 封頂。
    (線性每多一斤代價固定 → 玩家只會「多囤一點、多忍一點」,沒有整理的壓力;凸函數讓輕微超重可容忍、重度超重是真的痛。)
  ‧ 七個管道(u = 1 時的最大值):旅行時間 +100% / 戰鬥與施法體力消耗 ×3 / 逃跑與潛行撤退成功率 −0.60 / 命中 −0.30 / 閃避 ×0.40 /
    入場潛行(接戰時搶偷襲先機的檢定)成功率 −0.60 / 偷襲傷害 ×0.40(後兩項:2026-12-03 使用者「入場潛行選甲」,並追問「為什麼偷襲傷害不動?」
    → 一起吃超重;係數對照逃跑 / 閃避)。
  ‧ 掛法 —— 全部「後夾」:不被各自既有的上限遮蔽,也不改任何上限(使用者:命中 / 閃避夾限整體重議留待之後):
      旅行   `world.travel_factor` 夾 floor 0.5 之後再 ×(1 + 旅行項);
      耗體   `combat.attack_fatigue_cost` / `combat.player_vanish_cost` / `magic.spell_fatigue_cost` 乘上去;
             R233:招式的固定耗體(搏命連斬 / 崩勁釋放 / 借風騰挪 / 盾牆維持 / 致命烙印 / 戰旗 / 號令 / 魅惑凝視 / 恫嚇之嚎)走 `scaled_fatigue`
             (閘 / 標籤 / 扣除同一個整數);盾反耗體 / 變回人形 / 非戰鬥耗體不乘(`tests/test_fixed_fatigue_r233.py` 登記表有理由);
      逃跑 / 撤退   `combat.flee_probability` / `combat.stealth_retreat_chance` 在各自夾限之後再減,不低於既有下限;
      命中   `combat._hit_chain` 後減(同踉蹌 / 遲緩 / 凍麻的先例:夾 0.05,放在偷襲下限之前 → 偷襲先機不被吃掉);
      閃避   `combat.player_evasion`(R235 起單一出處,resolve_attack 取用)的閃避總和先夾 EVASION_TOTAL_CAP 再乘 (1 − 閃避項)
             (體力折減〔原 R141 力竭 ×0.5,R235 併入凸曲線〕是同型先例,但那個先乘後夾;超重是先夾後乘);
      入場潛行   `combat.stealth_approach_chance`(選單預覽與 `try_stealth_approach` 實擲共用)在 `formulas.stealth_approach_chance` 的
             [0.05, 0.97] 夾限之後再減,不低於 0.05;
      偷襲傷害   `combat.resolve_attack` 的偷襲命中在 solo 偷襲夾(`SOLO_SNEAK_DAMAGE_CAP_RATIO`)**之後**才乘 (1 − 偷襲項)(打首領時夾限本來就咬住,
             先乘會被吞掉);`combat.estimate_sneak_damage`(偵查預估)同位置同乘數 → 預覽 = 實擲。只乘偷襲命中、不碰普攻;獨立於穿戴護甲重量折扣
             (`formulas.armor_sneak_mult_factor`,「無聲披掛」只免護甲噪音,不免背包超重)。
  ‧ 沒超重 = 每個讀取端拿到恆等值(×1.0 / −0.0)→ 呼叫端逐位元組同舊。sim 構築只佔容量 2%~20% → 所有 sim 基準不動。
  ‧ 只有玩家;戰利品仍無上限入袋(靠懲罰自限);房產倉庫與同伴裝備不計重(玩家的減重出口)。
  ‧ 到期預警(超重修正):限時負重加成(羽落術 / 飽食的負重附帶)到期後可能讓人突然超重 → `lapse_outlook` 是純讀展望(假設該加成單獨消失),
    `main._warn_lapse` 在剩 `EXPIRY_WARN_HOURS` 小時內預警一次,HUD 限時增益標籤與休息提示同源;不改任何數值、零 rng。

零頂層依賴(`inventory` 在函式內區域匯入,免循環)。讀取端一律用本檔的存取函式,不要自己算 o / u。
"""
from __future__ import annotations

POWER = 1.5          # 凸曲線指數
O_CAP = 1.0          # 超重比例封頂(負重 = 2 × 上限 → u = 1)
TRAVEL_MAX = 1.0     # u = 1:旅行時間 +100%
FATIGUE_MAX = 2.0    # u = 1:戰鬥 / 施法體力消耗 ×(1 + 2) = ×3
FLEE_MAX = 0.60      # u = 1:逃跑 / 潛行撤退成功率 −0.60(夾回既有下限)
APPROACH_MAX = 0.60  # u = 1:入場潛行成功率 −0.60(後減,夾回既有下限 APPROACH_FLOOR;2026-12-03 使用者「入場潛行選甲」)
SNEAK_DAMAGE_MAX = 0.60  # u = 1:偷襲傷害 ×(1 − 0.60) = ×0.40(solo 偷襲夾之後才乘;同日使用者追問「為什麼偷襲傷害不動?」→ 一起吃超重)
HIT_MAX = 0.30       # u = 1:命中 −0.30(後減,夾 HIT_FLOOR)
EVASION_MAX = 0.60   # u = 1:閃避 ×(1 − 0.60) = ×0.40
HIT_FLOOR = 0.05     # 與 `_hit_chain` 的踉蹌 / 遲緩 / 凍麻同一個後減下限
RETREAT_FLOOR = 0.10 # 與 `formulas.stealth_retreat_chance` 的既有下限一致(test 鎖死)
APPROACH_FLOOR = 0.05 # 與 `formulas.stealth_approach_chance` 的既有下限一致(test 鎖死)
EPS = 1e-9           # 總重 ≤ 上限 + EPS 視為沒超重(浮點加總誤差:多種小件重量〔0.1 / 0.2 / 0.3 / 0.5〕混著加,十進位恰為上限時浮點可能得 250.00000000000003 → 不可誤判超重 1%;實例見 tests/test_overload_r232.py 的 _EDGE_STACKS;注意單一重量重複加不一定出事,`sum([0.1] * 2500)` 就恰為 250.0;審查發現)
STAGES = ((0.25, "吃力"), (0.60, "沉重"), (float("inf"), "不堪重負"))   # 顯示用階段名(超重 ≤25% / ≤60% / 以上)
EXPIRY_WARN_HOURS = 2   # 超重修正:限時負重加成剩這麼多小時內、且到期後會超重 → 預警一次(`main._warn_lapse`;羽落術 6 小時、飽食 24 小時)


def overload(char, gamedata) -> float:
    """超重比例 o ≥ 0(沒超 = 0.0;容量 ≤ 0 而身上有東西 → 視為 O_CAP)。gamedata 為 None → 0.0(舊呼叫端 / 測試)。"""
    if gamedata is None:
        return 0.0
    from tesrpg.systems import inventory
    w = inventory.total_weight(char, gamedata)
    cap = inventory.max_weight(char, gamedata)
    if w <= cap + EPS:
        return 0.0
    if cap <= 0:
        return O_CAP
    return (w - cap) / cap


def unit(o: float) -> float:
    """非線性單位懲罰 u ∈ [0, 1]:min(o, O_CAP) ** POWER;o ≤ 0 → 0.0。"""
    return min(o, O_CAP) ** POWER if o > 0 else 0.0


def stage(o: float) -> str:
    """階段名(吃力 / 沉重 / 不堪重負);沒超重 → ""。"""
    if o <= 0:
        return ""
    return next(name for limit, name in STAGES if o <= limit)


def effects_at(o: float) -> dict:
    """給定超重比例 o 的七個管道(`effects` 的純函式核心;超重修正的到期預警等「假設情境」用)。"""
    u = unit(o)
    if not u:
        return {"o": 0.0, "u": 0.0, "stage": "", "travel": 0.0, "fatigue": 1.0, "flee": 0.0, "hit": 0.0, "evasion": 1.0,
                "approach": 0.0, "sneak": 1.0}
    return {"o": o, "u": u, "stage": stage(o), "travel": TRAVEL_MAX * u, "fatigue": 1.0 + FATIGUE_MAX * u,
            "flee": FLEE_MAX * u, "hit": HIT_MAX * u, "evasion": 1.0 - EVASION_MAX * u, "approach": APPROACH_MAX * u,
            "sneak": 1.0 - SNEAK_DAMAGE_MAX * u}


def effects(char, gamedata) -> dict:
    """七個管道一次給齊(顯示與一次要多個值的呼叫端用):{o, u, stage, travel, fatigue, flee, hit, evasion, approach, sneak}。
    沒超重 = 恆等值(travel 0.0 / fatigue 1.0 / flee 0.0 / hit 0.0 / evasion 1.0 / approach 0.0 / sneak 1.0)。"""
    return effects_at(overload(char, gamedata))


# --- 單值存取(熱路徑:沒超重就回恆等值,不建 dict)-----------------------------------------
def travel_mult(char, gamedata) -> float:
    """旅行耗時係數的乘數(`world.travel_factor` 夾 floor 之後再乘):沒超重 1.0。"""
    u = unit(overload(char, gamedata))
    return 1.0 + TRAVEL_MAX * u if u else 1.0


def fatigue_mult(char, gamedata) -> float:
    """戰鬥 / 施法體力消耗乘數:沒超重 1.0。"""
    u = unit(overload(char, gamedata))
    return 1.0 + FATIGUE_MAX * u if u else 1.0


def scaled_fatigue(char, gamedata, base):
    """R233 固定耗體(招式額外耗體 / 盾牆維持 / 戰旗 / 號令 / 凝視 / 烙印 / 狼嚎…)乘超重的**單一出處**。
    閘(`fatigue >= 成本`)、扣除、選單標籤一律用這同一個整數 → 預覽 = 實擲。
    乘在**成本計算端**、不乘在扣除端:否則閘與標籤仍用舊值,短付被 `max(0, …)` 吞掉(R193 審查抓過同型)。
    沒超重(乘數恰為 1.0)原樣回傳 base → 逐位元組同舊;超重 → `round(base × fatigue_mult)`(≥ base);
    gamedata=None(舊呼叫端)→ 不乘。刻意不吃運動折扣(固定耗體本來就不吃,R233 評估:乘超重 = 只吃罰不吃減,維持「固定就是固定」)。
    ⚠ 新增任何「扣體力」的位置都要在 `tests/test_fixed_fatigue_r233.py` 的登記表裡決定「已乘」或「豁免 + 理由」(AST 守衛會擋)。"""
    m = fatigue_mult(char, gamedata)
    return base if m == 1.0 else round(base * m)


def flee_penalty(char, gamedata) -> float:
    """逃跑 / 潛行撤退成功率的減項(各自夾限之後再減,不低於既有下限):沒超重 0.0。"""
    u = unit(overload(char, gamedata))
    return FLEE_MAX * u if u else 0.0


def hit_penalty(char, gamedata) -> float:
    """玩家攻擊命中的後減項(`combat._hit_chain`):沒超重 0.0。"""
    u = unit(overload(char, gamedata))
    return HIT_MAX * u if u else 0.0


def approach_penalty(char, gamedata) -> float:
    """入場潛行成功率的減項(`combat.stealth_approach_chance` 在 [0.05, 0.97] 夾限之後再減,不低於 APPROACH_FLOOR):沒超重 0.0。"""
    u = unit(overload(char, gamedata))
    return APPROACH_MAX * u if u else 0.0


def sneak_damage_mult(char, gamedata) -> float:
    """偷襲傷害乘數(`combat.resolve_attack` 偷襲命中在 solo 偷襲夾之後乘;`estimate_sneak_damage` 同):沒超重 1.0。"""
    u = unit(overload(char, gamedata))
    return 1.0 - SNEAK_DAMAGE_MAX * u if u else 1.0


def evasion_mult(char, gamedata) -> float:
    """玩家閃避乘數(先夾 EVASION_TOTAL_CAP 再乘):沒超重 1.0。"""
    u = unit(overload(char, gamedata))
    return 1.0 - EVASION_MAX * u if u else 1.0


# --- 顯示 ----------------------------------------------------------------------------
def effect_text(e: dict) -> str:
    """一組 effects 的效果文字(HUD / 背包 / 角色卡 / 訊息共用;數字一律由常數算出,四捨五入)。
    單位統一(審查發現原本混用):相對變化一律「×倍率」(旅行時間 / 耗體 / 閃避 / 偷襲傷害),絕對百分點一律「N 點」(命中 / 逃跑 / 入場潛行)。
    ⚠ 旅行時間是**名目係數**:實際旅行是逐跳取整的整數小時(1 小時的短程要超重到六成以上才會變長),旅行選單顯示的才是實際時數。"""
    segs = [("旅行時間 ×{:.2f}", round(1.0 + e["travel"], 2), 1.0), ("耗體 ×{:.2f}", round(e["fatigue"], 2), 1.0),
            ("命中 −{} 點", round(e["hit"] * 100), 0), ("閃避 ×{:.2f}", round(e["evasion"], 2), 1.0),
            ("逃跑 −{} 點", round(e["flee"] * 100), 0), ("入場潛行 −{} 點", round(e["approach"] * 100), 0),
            ("偷襲傷害 ×{:.2f}", round(e["sneak"], 2), 1.0)]
    parts = [fmt.format(v) for fmt, v, neutral in segs if v != neutral]   # 顯示值等於中性(×1.00 / −0 點)的項目不顯示;全中性 → 影響輕微
    return " · ".join(parts) if parts else "影響輕微"


def badge(char, gamedata):
    """UI 用:超重 → {pct, stage, text, tip};沒超重 → None。pct 至少 1(超重就不顯示「0%」)。"""
    e = effects(char, gamedata)
    if not e["u"]:
        return None
    pct = max(1, round(e["o"] * 100))
    return {"pct": pct, "stage": e["stage"], "text": f"超重 {pct}%·{e['stage']}", "tip": effect_text(e)}


# --- 限時負重加成的到期展望(超重修正)-------------------------------------------------------
def lapse_outlook(char, gamedata, now: int) -> list[dict]:
    """限時負重加成(羽落術 / 飽食的負重附帶)**到期後**的超重展望 —— 純讀、零 rng、不動 char。
    對每個仍在作用、有實際加成量的限時項,假設它單獨消失:上限變 cap − bonus;現在的總重若超過那個上限(同 `overload` 的 EPS 容差)
    → 回一筆 {key, name, hours, expires_at, bonus, w, cap, o, effects}:hours = 剩幾小時、cap = 消退後的上限、o = 消退後的超重比例、
    effects = `effects_at(o)`。key ∈ {"feather", "meal"}。沒有限時加成 / 消退後也不超重 / gamedata 為 None → []。
    預警訊息(`main._warn_lapse`)、HUD 限時增益標籤、休息提示共用這一個出處。"""
    if gamedata is None:
        return []
    from tesrpg.systems import inventory, spellfx, meals
    parts = inventory.max_weight_parts(char, gamedata)
    w = inventory.total_weight(char, gamedata)
    cap_now = inventory.max_weight(char, gamedata)
    m = meals.active(char, gamedata, now)
    timed = (("feather", "羽落術", spellfx.feather_expiry(char, now)),
             ("meal", "飽食的負重加成", m["expires_at"] if m else None))
    out = []
    for key, name, expires_at in timed:
        bonus = parts.get(key, 0)
        if not bonus or expires_at is None:
            continue
        cap = cap_now - bonus
        if w <= cap + EPS:
            continue
        o = O_CAP if cap <= 0 else (w - cap) / cap
        out.append({"key": key, "name": name, "hours": expires_at - now, "expires_at": expires_at, "bonus": bonus,
                    "w": w, "cap": cap, "o": o, "effects": effects_at(o)})
    return out
