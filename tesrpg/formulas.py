"""集中所有數值規則:屬性基準、衍生數值、技能成長門檻、升級加成。

把公式放一處,平衡時只改這裡。所有函式都是純函式(不改傳入物件)。
"""

from __future__ import annotations

import math

# --- 基準 ---------------------------------------------------------------
BASE_ATTRIBUTE = 40          # 所有屬性的起始基準(再加種族/星座修正)
ATTRIBUTE_CAP = 100
SKILL_CAP = 100
TRAINER_CAP = 75             # 一般訓練師付費指點的上限;招牌城「宗師」對其招牌技可破此線(見 systems/world.trainer_cap)
PRACTICE_CAP = 50            # R224 練習(免費、只花時間)只能把技能練到這裡;再上去靠訓練師(TRAINER_CAP)、宗師或實戰
                            # 76–SKILL_CAP 一律靠 learn-by-doing 或宗師,杜絕「就近一站買滿」(城鎮服務專精化,handoff R29)
TRAININGS_PER_LEVEL = 5       # R227 訓練師每個角色等級最多買幾個技能等級(每次 +1 級算 1 次;升級時歸零)——限制「金幣換實力」:
                            # R227 前置量測(sim_arrest 第 4 段)不限次時『玩 + 賺錢買訓練』比純親自玩快 4.4~5.5 倍,5 次/級壓到約 1.4~1.6 倍
SKILL_BASE = 5               # 角色創建時每個技能的底值
SKILL_MAJOR_BONUS = 20       # 主修技能額外起始值(→ 25)
SKILL_SPEC_BONUS = 5         # 與職業專精同類的技能額外起始值
FAVORED_ATTR_BONUS = 5       # 職業偏好屬性的創角加值(正典 TES「偏好屬性」;每個偏好 +5)

# --- 升級(混合 Skyrim 式:技能成長餵養等級 XP 池) ---------------------
LEVELUP_XP_BASE = 12         # Lv1→2 所需等級經驗
LEVELUP_XP_STEP = 1          # 每級遞增的門檻(平緩曲線,避免高等過於肝)
MAJOR_SKILL_XP_MULT = 1.5    # 主修技能升點給的等級經驗倍率(保留職業認同)
SPEC_SKILL_XP_MULT = 1.2     # 職業專精同系技能的技能 XP 加速(跑時 learn-by-doing 身份;非專精=×1)
LEVELUP_ATTRIBUTE_POINTS = 5  # 每級可自由分配的屬性點(R64:4→5,吸收原「資源三選一」價值;資源改全屬性驅動)
# R64:移除升級資源三選一(R63 後三資源皆屬性驅動 → 三選一變對稱 no-brainer)。
# 資源改純靠屬性(endurance→生命·int→法力·str/wil/agi/end→體力)+ 創角/裝備。
# `char.resource_levels` 仍由 stats 讀(舊存檔已累積的加成續生效),只是不再新增。

ATTRIBUTES = [
    "strength", "intelligence", "willpower", "agility",
    "speed", "endurance", "personality", "luck",
]

ATTRIBUTE_NAMES = {
    "strength": "力量", "intelligence": "智力", "willpower": "意志",
    "agility": "敏捷", "speed": "速度", "endurance": "耐力",
    "personality": "魅力", "luck": "幸運",
}

# 每屬性的機制作用(供升級分配/角色卡顯示,讓玩家知道每點的意義)
ATTRIBUTE_FUNCTION = {
    "strength": "近戰傷害·負重·體力",
    "intelligence": "法力上限·毀滅/召喚法術威力",
    "willpower": "施法續航(回魔)·恢復/變化/神秘法術威力·抗恐懼麻痺·體力",
    "agility": "命中/閃避·體力",
    "speed": "追擊(過 100 後)·逃跑·潛行撤退",
    "endurance": "生命上限·體力",
    "personality": "說服/好感/喝退·幻術法術威力",
    "luck": "戰利豐厚·撬鎖/逃跑/事件運氣",
}

SPEC_NAMES = {"combat": "戰鬥", "magic": "魔法", "stealth": "潛行"}


# --- 衍生數值 -----------------------------------------------------------
def base_max_health(endurance: int) -> int:
    """創建時的生命上限基底(耐力×2)。R63 後此值已冗餘(生命改由 endurance_health 跑時推導);
    保留供舊存檔/創角結算相容,不再是有效上限的權威。"""
    return endurance * 2


ENDURANCE_HEALTH_PER = 2           # 每點耐力的生命(≤ ATTRIBUTE_CAP)
ENDURANCE_HEALTH_SOFT_PER = 1      # 過 cap 後每點耐力的生命(遞減但無上限 → 耐力過 200 仍持續加血,R63)


def endurance_health(endurance: int) -> int:
    """生命上限基底隨『當前 effective 耐力』(R63 逆轉舊解耦設計):
    ≤ ATTRIBUTE_CAP 每點 ×2(== 舊 base_max_health,capped 角色逐位元組不變、sim 零位移);
    過 cap 每點 ×1(遞減但無上限,耐力過 200 仍有意義)。live 耦合 → 早投晚投同耐力同血,
    無「每級累加」舊時機陷阱。"""
    if endurance <= ATTRIBUTE_CAP:
        return endurance * ENDURANCE_HEALTH_PER
    return (ATTRIBUTE_CAP * ENDURANCE_HEALTH_PER
            + (endurance - ATTRIBUTE_CAP) * ENDURANCE_HEALTH_SOFT_PER)


def max_magicka(intelligence: int, magicka_bonus: int) -> int:
    """法力上限 = 智力×2 + 種族/星座固定加成。"""
    return intelligence * 2 + magicka_bonus


def max_fatigue(strength: int, willpower: int, agility: int, endurance: int) -> int:
    return strength + willpower + agility + endurance


def max_encumbrance(strength: int) -> int:
    """負重上限(物品重量總和不可超過)。"""
    return strength * 5


# --- 屬性曲線 helper:硬上限 → 漸進漸近(R63)--------------------------------
# 把舊「夾 CAP」改成「趨近但永不抵達 ceiling」的衰減曲線:knee(=舊 CAP)以下原值回傳
# (與改前逐位元組相同 → base-40 / sim 零位移),過 knee 才彎。讓高屬性(effective 200+)
# 每點永遠有邊際,同時 100% 命中/完全免控/必逃等紅線永遠到不了。
def _soft_cap(value: float, knee: float, slope: float, ceiling: float) -> float:
    """純量曲線:value<=knee 原值;過 knee 以斜率相接(C1 平滑)漸近 ceiling、永不抵達。
    (亦用於『0 起點漸近至 cap』的第二段效果:傳 knee=0、value=max(0,attr-閾))。"""
    if value <= knee:
        return value
    gap = ceiling - knee
    return ceiling - gap * math.exp(-(slope / gap) * (value - knee))


def _soft_ceiling(value: float, knee: float, width: float, ceiling: float) -> float:
    """整體機率曲線:value<=knee 原值;過 knee 以 width 緩肩漸近 ceiling、永不抵達。"""
    if value <= knee:
        return value
    return ceiling - (ceiling - knee) * math.exp(-(value - knee) / width)


# --- 意志 willpower:施法續航 + 精神韌性 / 幸運 luck:天命 -----------------
# 補屬性功能缺口:讓「治理魔法卻無施法價值」的意志、「近乎死屬性」的幸運名實相符。
# 鐵律:所有係數在屬性 = BASE_ATTRIBUTE(40)時回中性值(=改前行為)→ base-40 角色與
# sim_assassin 零位移;唯有投資到 40 以上才生效。刻意不碰玩家近戰傷害 → 與偷襲紅線解耦。
# R63:抗控/休息回魔/戰利/命運的舊硬上限改漸進(knee=舊 CAP → 趨近 ASYMPTOTE);
#      戰鬥每回合回魔維持整數硬頂(意志過此靠 cost-reduction + 休息回魔續航)。
MAGICKA_REGEN_COMBAT_PER = 15     # 每 N 點意志(>40)→ 戰鬥每回合 +1 回魔
MAGICKA_REGEN_COMBAT_CAP = 5      # 整數硬頂(per-turn 被動回魔;不漸進,避免分數法力)
MAGICKA_REGEN_REST_PER = 0.0167   # 休息回魔倍率:每點意志(>40)
MAGICKA_REGEN_REST_KNEE = 2.5     # 舊夾 → 漸進拐點
MAGICKA_REGEN_REST_ASYMPTOTE = 3.2  # 趨近、永不抵達
MAGICKA_REGEN_REST_WIDTH = 1.0    # 漸近寬度(輸出單位;愈小愈快趨近)
MIND_RESIST_PER = 0.0083          # 抗恐懼/麻痺機率:每點意志(>40)
MIND_RESIST_KNEE = 0.75           # 舊夾 → 漸進拐點
MIND_RESIST_ASYMPTOTE = 0.90      # 趨近、永不完全免控(solo 另有 SOLO_CONTROL_RESIST_CHANCE)
MIND_RESIST_WIDTH = 0.5
SOLO_CONTROL_RESIST_CHANCE = 0.65  # solo BOSS 抵抗硬控(fear/paralyze)機率(R44:取代 100% 免疫;生效率=1-此值)
LUCK_LOOT_PER = 0.005             # 戰利掉落/金幣倍率:每點幸運(>40)
LUCK_LOOT_KNEE = 1.5              # 舊夾 → 漸進拐點
LUCK_LOOT_ASYMPTOTE = 1.75        # 趨近、永不抵達
LUCK_LOOT_WIDTH = 0.4
LUCK_FORTUNE_PER = 0.0017         # 命運加性(撬鎖/逃跑/事件):每點幸運(>40)
LUCK_FORTUNE_KNEE = 0.20          # 舊夾 → 漸進拐點
LUCK_FORTUNE_ASYMPTOTE = 0.30     # 趨近、永不抵達
LUCK_FORTUNE_WIDTH = 0.15
# 幸運進戰鬥(R116):天命=①傷害骰下界抬升(少壞骰·不抬單擊天花板)②瓦巴賈克回火化險。
# 皆 base-40 中性(luck≤40 → 0)→ 低幸運 build 與 sim_assassin(fixture luck=40)逐位元組不變。
LUCK_DAMAGE_FLOOR_PER = 0.0017    # 傷害骰下界抬升:每點幸運(>40)
LUCK_DAMAGE_FLOOR_KNEE = 0.07     # 舊夾 → 漸進拐點
LUCK_DAMAGE_FLOOR_ASYMPTOTE = 0.10  # 下界最多抬 +0.10(roll 下界趨近 0.95·永留 0.20 變異、上界 HI=1.15 永不動)
LUCK_DAMAGE_FLOOR_WIDTH = 0.05
LUCK_WAB_SAVE_PER = 0.005         # 瓦巴賈克回火「化險為夷」機率:每點幸運(>40)
LUCK_WAB_SAVE_KNEE = 0.30         # 舊夾 → 漸進拐點
LUCK_WAB_SAVE_ASYMPTOTE = 0.40    # 回火 save 漸近上限(高幸運 ~40% 改抽好效果)
LUCK_WAB_SAVE_WIDTH = 0.10

# --- 屬性第二段效果(R63):主效果封頂後仍給新收益 ---------------------------
# 意志/敏捷/速度:皆「閾值以下中性(0 或 ×1.0)→ 過閾漸近至 cap」,base-40 與 sim(刺客相關屬性皆 ≤閾)零位移。
# 智力(R67 升級):不再純第二段 —— ≤50 中性、50→100 線性至 +30%(法術威力主貢獻)、>100 才漸近(總 +45%);刺客 int≤50 仍零位移。
INTELLIGENCE_POTENCY_KNEE = 50    # 智力 → 法術威力:此值以下 ×1.0(低智力中性;非施法/分流/刺客 build 不受擾)
INTELLIGENCE_POTENCY_AT_CAP = 0.30   # int=100 的法術威力加成(+30%;knee→100 線性爬升)
INTELLIGENCE_POTENCY_OVER_SLOPE = 0.006  # >100 softcap 初始斜率(= 線性段 0.30/50,C1 平滑接續)
INTELLIGENCE_POTENCY_OVER_CAP = 0.15     # >100 額外漸近上限(總漸近 +45%;壓制深層誓福堆疊膨脹)
WILLPOWER_COST_KNEE = 115         # 意志 → 法術省魔:回魔飽和點(=combat regen 飽和)以下不折(=改前)
WILLPOWER_COST_PER = 0.0015       # 每點意志(>knee)
WILLPOWER_COST_CAP = 0.15         # 法術省魔漸近上限(-15%;與技能折扣相乘,仍受 effective_cost 的 max(1) 地板防免費施法)
WILLPOWER_MAGIC_RESIST_KNEE = 40  # 意志=精神壁壘(R65):此值以下 0 魔抗(中性·sim 不位移)
WILLPOWER_MAGIC_RESIST_PER = 0.38  # 每點意志(>40)
WILLPOWER_MAGIC_RESIST_CAP = 25   # 魔抗漸近上限(點數·減 fire/frost/shock,R14;effective 200+ 趨近)
AGILITY_EVASION_KNEE = 30         # 敏捷=通用反射(R132):此門檻以上開始給閃避(人人適用,非只 >100 專職 build)
AGILITY_EVASION_PER = 0.0022      # 每點敏捷(>knee)的單一投入斜率
AGILITY_EVASION_CAP = 0.15        # 敏捷閃避漸近上限(單一投入遞減;agi65≈0.06、agi100≈0.096、漸近 0.15)
SPEED_EXTRA_ACTION_KNEE = 100     # 速度 → 追擊:此值以下 0
SPEED_EXTRA_ACTION_PER = 0.003    # 每點速度(>knee)
SPEED_EXTRA_ACTION_CAP = 0.30     # 追擊機率漸近上限(30%;追擊=普通擊·非偷襲·耗體力 → 不破 solo 秒殺紅線)


# --- 中庸職業功能性區分:弓手散兵武技(瞄準射/牽制射)常數 ---------------
# (戰法師 imbue / 治療師援護 / 騎士 empower 的數值走 spells.json 資料;此處僅弓手武技=程式)
AIMED_SHOT_HIT = 0.15          # 瞄準射:命中加成
AIMED_SHOT_PEN = 0.25          # 瞄準射:額外破甲
AIMED_SHOT_POWER = 0.40       # 瞄準射:強擊補傷(不吃偷襲倍率)
CRIPPLING_WEAKEN = 0.40       # 牽制射:目標攻擊削弱比例
CRIPPLING_TURNS = 3
VOLLEY_DAMAGE_FACTOR = 0.6    # R136 箭雨:齊射覆蓋全體,每箭傷害係數(倍耗體;🔴 永不吃偷襲倍率 → 守紅線)

# R137 格擋姿態(取代整回合「格擋」動作·使用者兩拍板:w1H=續戰>2H·傷害<2H;**姿態不得產生落空**
# 〔荊棘反傷流預期常駐姿態·敵須打得中〕):姿態中照常攻擊但傷害×TAX;來襲**物理**傷害吃純減傷
# (乘性·隨 block 技能縮放·同盾牆/重盾車道·**物理全額·元素折半**·**不碰命中**);**物理**被命中觸發
# block 反擊樹(元素不觸發=鏡像 R42 荊棘;反擊傷套 resist_multiplier(physical) 守 R127 牆)+ block XP。
# **無回合上繳**(代價=攻擊稅;上繳實測誘發力竭螺旋+落架重立死迴圈 → sim 0% 全滅);
# 力竭時姿態效果由 fatigue>0 閘整組暫停。
# 調參 sim 釘住(含立架耗一回合·反擊套物抗後):tax0.75×M0.38(物理全額·元素折半)→
# w1H gauntlet 86.8%(n=500·>w2H 84·基準 20)·true_dagon ~11%·720 達貢 8.0%(n=1000·R134 包絡邊界)。
# 動任一值 → 必跑 sim_builds+sim_assassin。
GUARD_STANCE_DAMAGE_TAX = 0.75    # 姿態中攻擊傷害係數(走 damage_factor 車道·在偷襲倍率前)
GUARD_STANCE_MITIGATION = 0.38    # 姿態卸力上限(block100 全額·隨 block/100 縮放)
GUARD_STANCE_ELEMENTAL_FACTOR = 0.5   # 元素來襲卸力折扣(盾卸不全火焰;動之=平衡取捨·必跑 sim)
# R138 重盾「掩體」(使用者拍板:重盾攻擊手段少 → 防禦端補償;兩者皆僅 姿態中+持重盾 生效):
# ① 元素卸力係數 ×0.70(一般盾 ×0.5):**R138b 使用者鐵令「現實邏輯優先——格擋不可能防元素
#    比物理多」**,推翻初版獨立 0.70×block 車道(元素卸 70% > 物理 38% 字面反轉)→ 改為
#    姿態卸力公式 ×0.70(block100 → 元素卸 ~26.6%·物理 38% 恆較高)。知情代價:重盾對
#    元素消耗戰回落(gauntlet 100→0%·火法王 100→36%·真身 44→0%)= 現實邏輯 > 平衡身份。
# ② 掩體回氣每回合 +2 體力:🔴 2 < 攻擊成本 ~4.2(雜技75)→ 邊打邊回不可能=力竭煞車仍咬合;
#    刻意不 gate fatigue>0(力竭時掩體喘息正是脫困路);站樁不打可無限回=零輸出雕像,自費時間。
GREAT_SHIELD_ELEMENTAL_FACTOR = 0.70  # 重盾姿態元素卸力係數(乘在姿態卸力上·一般盾 0.5)
GREAT_SHIELD_BUNKER_FATIGUE = 2       # 重盾姿態掩體回氣(每回合體力;必 < 攻擊成本)


def magicka_regen_combat(willpower: int) -> int:
    """戰鬥每回合玩家被動回魔(意志=施法續航):≤40 → 0;隨意志增,夾 CAP。
    僅影響「能放幾發」非單發威力 → 與偷襲紅線解耦。"""
    return max(0, min(MAGICKA_REGEN_COMBAT_CAP, (willpower - BASE_ATTRIBUTE) // MAGICKA_REGEN_COMBAT_PER))


def magicka_regen_rest_factor(willpower: int) -> float:
    """休息回魔速率倍率(意志):40 → 1.0(中性),投資越多回藍越快;過舊夾 2.5 漸近 3.2(R63)。"""
    raw = 1.0 + max(0, willpower - BASE_ATTRIBUTE) * MAGICKA_REGEN_REST_PER
    return _soft_ceiling(raw, MAGICKA_REGEN_REST_KNEE, MAGICKA_REGEN_REST_WIDTH, MAGICKA_REGEN_REST_ASYMPTOTE)


def mind_resist_chance(willpower: int) -> float:
    """抵抗恐懼/麻痺的機率(意志=精神韌性):40 → 0(中性);過舊夾 0.75 漸近 0.90、永不完全免控(R63)。"""
    raw = max(0.0, (willpower - BASE_ATTRIBUTE) * MIND_RESIST_PER)
    return _soft_ceiling(raw, MIND_RESIST_KNEE, MIND_RESIST_WIDTH, MIND_RESIST_ASYMPTOTE)


def luck_loot_factor(luck: int) -> float:
    """戰利掉落機率/金幣倍率(幸運=天命):40 → 1.0(中性);過舊夾 1.5 漸近 1.75(R63)。"""
    raw = 1.0 + max(0, luck - BASE_ATTRIBUTE) * LUCK_LOOT_PER
    return _soft_ceiling(raw, LUCK_LOOT_KNEE, LUCK_LOOT_WIDTH, LUCK_LOOT_ASYMPTOTE)


def luck_fortune(luck: int) -> float:
    """命運加性微調(撬鎖/逃跑/事件擲骰):40 → 0(中性);過舊夾 0.20 漸近 0.30(R63)。"""
    raw = max(0.0, (luck - BASE_ATTRIBUTE) * LUCK_FORTUNE_PER)
    return _soft_ceiling(raw, LUCK_FORTUNE_KNEE, LUCK_FORTUNE_WIDTH, LUCK_FORTUNE_ASYMPTOTE)


def luck_damage_floor(luck: int) -> float:
    """幸運 → 玩家傷害骰**下界**抬升(天命=少壞骰/更可靠·R116):40 → 0(中性·roll 仍 0.85-1.15);
    投資幸運 >40 → 下界上抬(漸近 +0.10 → roll 0.95-1.15),**上界 HI=1.15 不動 → 不抬單擊天花板、
    精英秒殺門檻不變**;骰在偷襲倍率之前(R247 起對首領也沒有單擊上限)。"""
    raw = max(0.0, (luck - BASE_ATTRIBUTE) * LUCK_DAMAGE_FLOOR_PER)
    return _soft_ceiling(raw, LUCK_DAMAGE_FLOOR_KNEE, LUCK_DAMAGE_FLOOR_WIDTH, LUCK_DAMAGE_FLOOR_ASYMPTOTE)


def luck_wabbajack_save(luck: int) -> float:
    """幸運 → 瓦巴賈克回火「化險為夷」機率(天命偏轉混沌·R116):40 → 0(中性·byte-identical);
    投資幸運 >40 → 抽到回火(自傷/治敵)時有此機率改抽好效果(漸近 0.40)。玩家專屬法杖·不碰刺客。"""
    raw = max(0.0, (luck - BASE_ATTRIBUTE) * LUCK_WAB_SAVE_PER)
    return _soft_ceiling(raw, LUCK_WAB_SAVE_KNEE, LUCK_WAB_SAVE_WIDTH, LUCK_WAB_SAVE_ASYMPTOTE)


# --- 屬性第二段效果函式(R63):皆「閾以下中性 → 過閾漸近 cap」(_soft_cap knee=0) -------
def intelligence_spell_potency(intelligence: int) -> float:
    """智力 → 法術威力倍率(R67):≤50 → ×1.0(低智力中性);50→100 線性爬升至 +30%;>100 才套 softcap 漸近(總漸近 +45%)。
    乘進 magic._power(R214:輸入改為「該學派的威力屬性」——skills.json 的 attr:毀滅/召喚=智力、恢復/變化/神秘=意志、幻術=魅力,
    見 magic.power_attribute;函式名沿用、曲線不變)→ 同步抬升傷害/治療/護盾/結界(召喚與束縛兵刃 HP 不吃 power → 不受影響);
    只有投資智力 >50 的施法者受惠,刺客等低智力 build(≤50)零位移。"""
    if intelligence <= INTELLIGENCE_POTENCY_KNEE:
        return 1.0
    if intelligence <= 100:
        return 1.0 + INTELLIGENCE_POTENCY_AT_CAP * (intelligence - INTELLIGENCE_POTENCY_KNEE) / (100 - INTELLIGENCE_POTENCY_KNEE)
    return (1.0 + INTELLIGENCE_POTENCY_AT_CAP
            + _soft_cap(intelligence - 100, 0, INTELLIGENCE_POTENCY_OVER_SLOPE, INTELLIGENCE_POTENCY_OVER_CAP))


def willpower_cost_factor(willpower: int) -> float:
    """意志 → 法術省魔倍率(續航):≤115 → ×1.0;過 115 漸近 −15%(過 200 仍省)。"""
    over = max(0, willpower - WILLPOWER_COST_KNEE)
    return 1.0 - _soft_cap(over, 0, WILLPOWER_COST_PER, WILLPOWER_COST_CAP)


def willpower_magic_resist(willpower: int) -> int:
    """意志=精神壁壘(R65):過 40 漸近至 +25 魔抗點數(減 fire/frost/shock,R14);≤40 → 0(中性)。
    走 entity_resist 的 magic 抗性聚合;讀 effective 意志 → 誓福/附魔抬意志亦增魔抗。"""
    over = max(0, willpower - WILLPOWER_MAGIC_RESIST_KNEE)
    return int(round(_soft_cap(over, 0, WILLPOWER_MAGIC_RESIST_PER, WILLPOWER_MAGIC_RESIST_CAP)))


def agility_evasion(agility: int) -> float:
    """敏捷 → 閃避(R132 通用反射·單一投入遞減):過門檻 30 起給,agi65≈0.06、agi100≈0.096、漸近 0.15。
    與雜技並列為兩大主閃避軸(各自遞減);敏捷是通用屬性 → 戰士/法師也獲少量閃避(刻意·換取「人人略耐打」)。"""
    over = max(0, agility - AGILITY_EVASION_KNEE)
    return _soft_cap(over, 0, AGILITY_EVASION_PER, AGILITY_EVASION_CAP)


def speed_extra_action_chance(speed: int) -> float:
    """速度 → 追擊機率:≤100 → 0;過 100 漸近 0.30(過 200 仍漲)。追擊為普通擊(非偷襲)。"""
    over = max(0, speed - SPEED_EXTRA_ACTION_KNEE)
    return _soft_cap(over, 0, SPEED_EXTRA_ACTION_PER, SPEED_EXTRA_ACTION_CAP)


# --- 技能成長 (learn-by-doing) -----------------------------------------
def skill_threshold(skill_level: int) -> float:
    """從 skill_level 升到 skill_level+1 所需累積的 xp。

    隨技能等級線性遞增 → 越高越難練,呈現上古卷軸的成長曲線。
    skill 0→1 需 1.0;skill 50→51 需 5.0;skill 99→100 需 ~8.92。
    """
    return 1.0 + skill_level * 0.08


# --- 等級 XP 池 ---------------------------------------------------------
def levelup_xp_for_skillup(skill_level: int, is_major: bool) -> float:
    """一次技能 +1 餵給「等級 XP 池」的量。所有技能都計入(無 major-only 套利);
    主修技能 ×MAJOR_SKILL_XP_MULT 以保留職業認同。"""
    return MAJOR_SKILL_XP_MULT if is_major else 1.0


def levelup_xp_threshold(level: int) -> float:
    """從 level 升到 level+1 所需的等級經驗(隨等級遞增)。"""
    return LEVELUP_XP_BASE + (level - 1) * LEVELUP_XP_STEP


# --- 戰鬥 ---------------------------------------------------------------
WEAPON_SKILL_IDS = ["blade", "blunt", "marksman", "hand_to_hand"]
ARMOR_SKILL_IDS = ["heavy_armor", "light_armor"]

ATTACK_FATIGUE_COST = 6      # 每次近戰攻擊消耗體力
BLOCK_FATIGUE_COST = 4
VANISH_FATIGUE_COST = 18     # 隱遁翻滾耗體力(高;連續隱遁會耗竭 → 後續攻擊命中下降)
# 武器命中觸發附魔(weapon_status)
WEAPON_VAMPIRIC_FRACTION = 0.30   # 吸血:回血 = 造成傷害 × 此比例(夾實傷、夾血上限;每擊觸發故不可大)。武器可用 enchant.magnitude(%)覆寫(如悲傷之刃 50)。
WEAPON_PARALYZE_PROC = 0.10       # 武器麻痺觸發機率(1 回合、不重複套;solo BOSS 高機率抵抗 R44 → 反鎖王)
# 武器命中效果擴充(R29-附魔深化):DoT(burn/chill/jolt)+ 元素 rider、命中吸取、充能(soul_trap/paralyze)
WEAPON_DOT_FACTOR = 1.2           # 元素 DoT 每回合傷害係數(低於即時 enchw 的 3.0,因保證多回合)
WEAPON_DOT_TURNS = 3              # 元素 DoT 持續回合(命中刷新取 max)
WEAPON_CHILL_WEAKEN = 0.15        # 霜 DoT「凍緩」rider:敵輸出 ×(1-此值),2 回合
WEAPON_JOLT_MAGICKA = 8           # 電 DoT「感電」rider:每觸發扣目標法力
WEAPON_JOLT_STAGGER = 0.20        # 電 DoT「感電」rider:踉蹌機率
WEAPON_ABSORB_FACTOR = 1.5        # 命中吸取(生命/法力/體力)每擊回攻擊者量的係數
WEAPON_ABSORB_SOLO_FACTOR = 0.5   # 吸取生命對 solo BOSS 減半(杜絕無限回血泵)
# Wabbajack(瘋神謝歐格拉斯神器)命中隨機混沌效果(R46)——常數放此讓紅線一眼可見
WABBAJACK_ELEMENT_BURST = 14      # 隨機元素爆發:命中後追加傷(吃元素抗性;非偷襲傷,solo 另受夾)
WABBAJACK_BURST_SOLO_FACTOR = 0.5 # solo BOSS 爆發受夾(鏡像 WEAPON_ABSORB_SOLO_FACTOR 紅線)
WABBAJACK_SELF_RESTORE = 12       # 回施術者資源(生命/法力/體力之一,clamp max)
WABBAJACK_WEAKEN_MAG = 0.20       # 軟控 weaken 幅度(≤0.30 內容紀律)
WABBAJACK_BACKFIRE_SELF = 8       # 回火:自傷(max(1,…) 永不致死)
WABBAJACK_BACKFIRE_TARGET_HEAL = 6  # 回火:小幅治敵(自限 → 瘋神不可靠,神器永不嚴格最優)
WABBAJACK_TABLE = [(5, "burst"), (4, "control"), (4, "self_restore"),
                   (3, "weaken"), (2, "backfire_self"), (1, "backfire_enemy")]  # (權重, 效果) 累加和抽選
CHARGE_PER_SOUL = 5              # 充能電池容量 = round(soul × 此 × (0.6+祕術/100));soul_trap/paralyze 用,魂石等級=電池大小
WEAPON_SOULTRAP_TURNS = 3        # 命中擒魂掛在目標的 soul_trap 效果回合
DOT_STACK_CAP = 3                # 同元素 DoT 在玩家身上的疊加上限(防多次被擊疊毒暴斃;攻擊側不限,法術/塗毒照疊)


def berserk_factor(attacker, magnitude) -> float:
    """嗜血怒擊(維蘇拉德 enchant.kind=berserk):依攻方已損生命比例放大物理傷害,封頂 magnitude%。
    🔴 滿血 → ×1.0(開場偷襲/全血一擊不放大);殘血時照乘(R247 起沒有單擊上限)。"""
    mh = getattr(attacker, "max_health", 0) or 1
    missing = max(0.0, 1.0 - getattr(attacker, "health", mh) / mh)
    return 1.0 + missing * (max(0, magnitude) / 100.0)


def vampiric_fraction(ench: dict | None) -> float:
    """武器吸血回血比例:enchant.magnitude(%)優先(如悲傷之刃 50 → 0.5),缺省回 WEAPON_VAMPIRIC_FRACTION(30%)。"""
    if ench and ench.get("magnitude"):
        return ench["magnitude"] / 100.0
    return WEAPON_VAMPIRIC_FRACTION
COMBAT_HIT_XP = 0.5          # 成功命中 → 武器技能 xp
COMBAT_ARMOR_XP = 0.4        # 被擊中 → 護甲技能 xp
COMBAT_BLOCK_XP = 0.5        # 成功格擋 → 格擋技能 xp
COMBAT_SNEAK_XP = 0.6        # 開場偷襲命中 → 潛行技能 xp(讓 sneak 也能戰鬥中成長)
COMBAT_DODGE_XP = 0.4        # 成功閃避(敵人攻擊落空)→ 雜技技能 xp
DUNGEON_REVEAL_SCOUT_XP = 0.12  # 地城每探明一格(踏入/偵查揭示)→ 偵查技能 xp(被動探索成長,低於 COMBAT 系)
SECURITY_FAIL_XP_FRAC = 0.3      # 撬鎖/解陷阱「失敗」給的 security xp 比例(learn-by-doing 也學失敗;小到讓故意失敗刷功不划算 + lockpick 金幣閘仍在)

# R70:偷襲基倍效益遞減(原線性 1+sneak×0.03 讓潛行+誓福堆疊無限放大)。改 _soft_cap:
# 解出使 sneak100→+2.0(×3.0)、200→+3.0(×4.0),漸近加成 4.0(總倍率漸近 ×5)。
SNEAK_MULT_SOFT_SLOPE = 0.0277   # 初始斜率(解 100→+2.0、200→+3.0)
SNEAK_MULT_SOFT_CEIL = 4.0       # 加成漸近上限(總偷襲基倍漸近 ×5)
SNEAK_ATTACK_HIT_FLOOR = 0.90  # 偷襲命中率下限(伏擊不察之敵,極少落空)
DODGE_EVASION_SLOPE = 0.00295  # 雜技閃避(R132 單一投入遞減)初始斜率
DODGE_EVASION_CEIL = 0.26      # 雜技閃避漸近上限(acro100≈0.176、acro200≈0.233、漸近 0.26)

# --- 暗殺殘響(偷襲命中但沒秒殺 → alpha strike 仍留下實質後果)------------
STAGGER_HIT_PENALTY = 0.30   # 陣腳大亂的單位攻擊命中減成(命中-0.30,給刺客喘息窗)
SLOW_HIT_PENALTY = 0.15      # 遲緩(R31)命中減成**地板**;R118 改 magnitude 縮放(見 slow_hit_penalty),≤0.3 slow 恆等此值
SLOW_HIT_PENALTY_CAP = 0.30  # 縮放上限(高 magnitude 負重術)
SLOW_HIT_PENALTY_PER = 0.5   # 每點 slow_factor → 命中減成係數(0.3×0.5=0.15=地板;負重 0.40→0.20)
SNEAK_BLEED_BASE = 2         # 撕裂傷每回合基礎傷害
SNEAK_BLEED_PER_SNEAK = 25   # 每 25 點潛行 → 撕裂傷 +1
SNEAK_BLEED_PER_ALCHEMY = 40  # 每 40 點煉金 → 撕裂傷 +1(刺客主修,learn-by-doing)
SNEAK_BLEED_TURNS = 3        # 撕裂傷持續回合
# 各武器流派偷襲未殺時的殘響:匕首=踉蹌+撕裂、弓=踉蹌(射倒拖節奏);劍/鈍器無(守住刺客身份)
_ARCHETYPE_SNEAK_AFTERMATH = {"dagger": {"stagger": True, "bleed": True},
                              "bow": {"stagger": True}}


def sneak_aftermath(archetype: str | None) -> dict:
    """該武器流派『偷襲未殺』時施加的殘響效果(無則空 dict)。"""
    return _ARCHETYPE_SNEAK_AFTERMATH.get(archetype, {})


def sneak_bleed_magnitude(sneak_skill: int, alchemy_skill: int) -> int:
    """撕裂傷每回合傷害,隨潛行與煉金成長(技巧驅動而非無腦數值)。"""
    return (SNEAK_BLEED_BASE + sneak_skill // SNEAK_BLEED_PER_SNEAK
            + alchemy_skill // SNEAK_BLEED_PER_ALCHEMY)


def slow_hit_penalty(slow_factor: float) -> float:
    """遲緩/負重命中減成(R118):由 slow_factor(遲緩比例)magnitude 縮放,夾 [地板, 上限]。
    🔴 校準:slow_factor ≤ 0.3 → 恆等舊 flat 0.15(既有毒/蛛網/蔓藤 slow byte-identical);
    唯變化「負重術」(0.40)逾地板 → −0.20 命中,讓高 magnitude 對戰況真有感。"""
    return min(SLOW_HIT_PENALTY_CAP, max(SLOW_HIT_PENALTY, slow_factor * SLOW_HIT_PENALTY_PER))


def sneak_attack_multiplier(sneak_skill: int) -> float:
    """開場偷襲傷害倍率(R70 效益遞減):sneak 0→×1.0、50→×2.17、100→×3.0、200→×4.0(漸近 ×5)。
    原線性(1+sneak×0.03→100=×4)讓潛行+誓福深堆無限放大;改遞減杜絕深堆暴衝、≤100 仍順暢成長。
    有效潛行 < 0 夾 0 → ×1.0(2026-12-08 修正):疾病「共濟失調」(潛行 −8)會把底值 5 的非潛行職業壓到 −3,而 `_soft_cap` 在值 ≤ knee
    時原樣回傳(負側斜率是正側的 36 倍;呼叫端須自行 max(0, …),見其 docstring)→ 不夾是 ×−2.0、偷襲只打 1 點。≥ 0 的輸入逐位元組不變。"""
    return 1.0 + _soft_cap(max(0, sneak_skill), 0, SNEAK_MULT_SOFT_SLOPE, SNEAK_MULT_SOFT_CEIL)


NIGHT_MOTHER_SNEAK_PER_RANK = 0.0167   # 黑暗兄弟會每階偷襲倍率加成(R70:0.03→0.0167·聆聽者6階×1.10,原×1.18)
# 首領戒心(R247;使用者 2026-12-24「單擊上限,通通取消。要做的該是平衡,而不是直接鎖」):單體首領對暗算有戒心 →
# 偷襲倍率超過 ×1 的部分打 (1 − 戒心) 折。取代舊的單擊上限(偷襲 0.40 / 坐騎衝鋒 0.45,兩者都已刪除):
# 這是折扣、不是上限 —— 打得越痛還是越痛。個別首領可在 bestiary 用 `wary` 覆寫(達貢三形態 = 0:牠們的防線是高物理抗性)。
# 調這個值 → 跑 sim_burst.py(守「首領戰整體表現」與「一擊死機率」,不守單擊數字)。
SOLO_WARINESS = 0.30


def wary_sneak_mult(mult: float, wary: float) -> float:
    """首領戒心後的偷襲倍率。只折超過 ×1 的部分 → 潛行再低、護甲再重,開場也不會因為戒心而比普通攻擊更弱。"""
    return 1.0 + (mult - 1.0) * (1.0 - wary) if mult > 1.0 else mult

# 召喚師深化(R105):召喚物 HP + 傷害隨召喚主的 conjuration 學派威力(_power:技能+法術威力+智力)
# ×(1+達貢之佑)× 力竭 成長,夾此上限防 apex spell-power 堆疊暴衝(「初始弱」靠 bestiary 基礎下修)。
# 召喚物傷害仍走 resolve_attack(非玩家路徑·不吃偷襲);調此值或召喚基礎務必重跑 sim_party.py。
SUMMON_POWER_CAP = 2.0
# R203 非亡者召喚物同場名額(元素 / 魔人 / 魔靈伴 / 治療精靈 / 祖靈…;使用者拍板 2026-11-22,與亡者軍團 BASE_UNDEAD_CAP=3 對稱)。
# 此前只有真·亡者受名額限制(magic.cast 的 undead 判定),非亡者無上限 → 貪婪 + 地城預召喚下召喚師可破終王牆(sim 政策鎖 3 隻遮住了)。
# 調此值務必重跑 sim_conj.py(召喚師 / base 死靈師 vs 達貢應守牆;政策上限必須引用本常數,不可寫死數字)。
SUMMON_FIELD_CAP = 3

# 徒手「失衡 off-balance」warfare(R##:落實 skills.json 招牌「耗損對手體力」死機制)。
# 鏡像 R75 conduct 疊層:玩家徒手命中堆疊敵失衡層(暫態 active_effects·不入檔),層數放大
# 後續徒手傷害(疊加提升傷害);跨門檻踉蹌、滿頂罕見真擊倒。🔴 只玩家徒手路徑讀寫 → sim 持
# 匕首 byte-identical。調任一值(尤其 DMG_PER_STACK)務必跑 sim_builds.py(monk)守 solo 不被
# trivialize、群戰守 R71。
OFFBALANCE_BASE_STACK         = 1     # 每次徒手命中的疊層(R240:固定、不隨徒手技能;擒拿手另 +1,見 mastery.json grapple 的 poise_stacks)
# R240 拆除 OFFBALANCE_STACK_PER_SKILL:原「每 50 徒手技能多疊 1 層/擊」階梯,使技能 100 的擒拿手每擊 5 層、第一擊就過踉蹌門檻 4
#   (魔人×5 擒拿手領先點穴卸力:技能 75 +4pp → 技能 100 +20pp)。
OFFBALANCE_TURNS              = 3     # 刷新窗口(鏡像 CONDUCT_TURNS;無徒手命中 3 回合 → 整組清)
OFFBALANCE_MAX_STACKS         = 8     # ramp 上限(=滿頂·真擊倒只在此層數機率觸發)
OFFBALANCE_STAGGER_THRESHOLD  = 4     # 軟控踉蹌門檻(常見·來源去重·不重置 ramp)
OFFBALANCE_KNOCKDOWN_CHANCE   = 0.25  # 滿頂時每擊觸發真擊倒(硬控 paralyze)的機率 → 兩段「罕見」頂payoff;觸發即重置
OFFBALANCE_DMG_PER_STACK      = 0.04  # 每層 +4% 徒手傷害(cap 8 → +32%);ramp 核心,sim 調


def offbalance_stack_gain(*, bonus: int = 0) -> int:
    """單次徒手命中疊加的失衡層數(R240):固定 OFFBALANCE_BASE_STACK,加上里程碑額外層 bonus(擒拿手 +1)。
    🔴 與徒手技能無關:有效技能被藥水 / 地城詛咒推高壓低,層數都不變(原 (1+技能//50)×(1+poise) 取整階梯已拆)。
    🔴 keyword-only:舊呼叫 offbalance_stack_gain(skill, poise_rate) 直接 TypeError,不會默默把技能值當成額外層。"""
    return OFFBALANCE_BASE_STACK + max(0, int(bonus))


def offbalance_damage_multiplier(stacks: int) -> float:
    """徒手對已失衡之敵的傷害放大倍率(1 + 每層 0.04,夾 OFFBALANCE_MAX_STACKS 層)。徒手傷害路徑專讀。"""
    return 1.0 + OFFBALANCE_DMG_PER_STACK * min(stacks, OFFBALANCE_MAX_STACKS)


def night_mother_sneak_bonus(db_rank: int) -> float:
    """夜母祝福:黑暗兄弟會階級越高,潛殺越致命(乘進偷襲倍率)。

    每階 +0.0167(聆聽者滿階 ×1.10;新血階 0 不加成)。單體首領另有「首領戒心」折扣(`SOLO_WARINESS`,R247);
    精英(非 solo)可被 apex 一擊秒(刻意)。非會員(rank<0)回 1.0。
    """
    return 1.0 + max(0, db_rank) * NIGHT_MOTHER_SNEAK_PER_RANK


# 偷襲倍率的「穿戴重量折扣」:鏗鏘重甲就算偷到、爆發也打折(輕甲對重甲的潛行優勢之二)。
# R70:從 W=0 起罰、無 0.45 下限、僅夾 ≥0(W9→×0.892、W18→×0.784、W59→×0.292、極重歸 0)。
#      改此值踩偷襲倍率紅線 → 必跑 sim_assassin.py。
# R72:里程碑「無聲披掛」(armor_relief)現在『也』抵此倍率折扣(對稱命中端,不再如 R07/R25 各自獨立)。
#      relief=1.0 → 等效重量歸 0 → factor=1.0(穿龍鱗也滿偷襲)。上界=無甲 apex(sim 已涵蓋)→ 不破既有紅線;
#      非里程碑 relief=0.0 → 與 R70 逐位元組同(sim 無此里程碑亦無甲 → byte-identical)。
SNEAK_MULT_WEIGHT_PER = 0.012     # 每點護甲重 → 偷襲倍率 ×(1−此值)


def armor_sneak_mult_factor(armor_weight: float, relief: float = 0.0) -> float:
    """穿戴護甲總重 → 偷襲傷害倍率折扣係數(R70:從 W=0 起罰、無 0.45 下限,僅夾 ≥0)。
    輕甲也吃小罰(W9→×0.892),重甲偷襲爆發大減(W59→×0.292);極重可歸 0。

    relief(R72,里程碑「無聲披掛」0~1,1=全免):縮放等效重量 → 對稱命中端 armor_relief。
    relief=1.0 時 factor=1.0(穿龍鱗偷襲零損失);relief=0.0(預設/非里程碑)逐位元組同 R70。"""
    return max(0.0, 1.0 - armor_weight * (1.0 - relief) * SNEAK_MULT_WEIGHT_PER)


UNARMED_GROWTH = 8.0              # 徒手技能 100 時拳頭多出的基礎傷害(R248;使用者 2026-12-24 從 +4 / +8 選 +8)


def unarmed_growth(skill: int) -> float:
    """拳頭隨徒手技能變硬:每 12.5 點技能 +1,技能 100 時 +8(封在 100,藥水 / 附魔推高的部分不再加)。
    刀劍靠換材質成長(鐵 → 魔族),拳頭沒有材質可換,所以長在技能上。獸爪、束縛兵刃不走這條。"""
    return UNARMED_GROWTH * max(0, min(100, skill)) / 100


def dodge_evasion(acrobatics_skill: int) -> float:
    """雜技帶來的閃避量(R132 單一投入遞減):acro50≈0.113、acro100≈0.176、漸近 0.26。
    改前為線性 acro×0.0025(無自身 cap,靠全域遞減兜底);改後自我封頂 → 與敏捷並列兩大主軸。
    有效雜技 < 0 夾 0(2026-12-08 防禦性修正,同 `sneak_attack_multiplier`):`_soft_cap` 對負值原樣回傳,不夾會得到 ≤ −1 的負閃避
    → 對手命中被加成;目前沒有任何負雜技來源。≥ 0 的輸入逐位元組不變。"""
    return _soft_cap(max(0, acrobatics_skill), 0, DODGE_EVASION_SLOPE, DODGE_EVASION_CEIL)


ATHLETICS_TRAVEL_SCALE = 0.004   # 運動旅行加速係數
ATHLETICS_TRAVEL_XP = 0.5        # 每次旅行 → 運動 xp(讓運動靠移動成長)


def athletics_travel_factor(athletics_skill: int) -> float:
    """運動帶來的旅行耗時倍率(越高越快):運動 0→×1.0、100→×0.6(最多省 40%)。"""
    return max(0.5, 1.0 - athletics_skill * ATHLETICS_TRAVEL_SCALE)


# --- 房產:最佳休息「精神飽滿」增益(learn-by-doing 加速;不寫 base、不碰戰鬥)----------
WELL_RESTED_HOURS = 24            # 在家最佳休息後,精神飽滿持續的遊戲小時
WELL_RESTED_XP_MULT = 1.25        # 精神飽滿期間技能 xp 倍率(progression.use_skill 讀 char.well_rested)


ATHLETICS_FATIGUE_SCALE = 0.004  # 運動降低戰鬥體力消耗的係數


def fatigue_cost_factor(athletics_skill: int) -> float:
    """運動降低戰鬥(攻擊/隱遁/施法)體力消耗:運動 0→×1.0、100→×0.6(最多省 40%)。
    〔R195 查證:格擋的 `combat.player_block_cost` 無正式呼叫端(R137 格擋姿態取代整回合格擋),實際吃此係數者為攻擊/隱遁/施法。〕"""
    return max(0.6, 1.0 - athletics_skill * ATHLETICS_FATIGUE_SCALE)


# R147 運動「調息」:戰中花一回合喘息換回體(主動動作·耗一回合=不攻擊·自動解除姿態 → 結構性防無限)。
# base 刻意低(續戰=運動投資的回報·非人人白給):非運動者只回 8·運動 100 → 23·+開源里程碑 → 59。
REST_FATIGUE_BASE = 8            # 調息基礎回體(人人可用·刻意低)
REST_FATIGUE_PER_SKILL = 0.15    # 每點運動額外回體(learn-by-doing·運動 100 → +15)


def rest_fatigue_amount(athletics_skill: int) -> int:
    """調息回體量:base + 運動縮放(里程碑 rest_bonus 由呼叫端另加)。零輸出 → 傷害不變·上限只是 tempo 取捨。"""
    return int(REST_FATIGUE_BASE + max(0, athletics_skill) * REST_FATIGUE_PER_SKILL)


# --- R235 體力不足的共用曲線(命中 / 法效 / 閃避三者共用)--------------------------------------------
# 取代 R197 以前「從滿體力起算、線性」的減成:體力比例 r ≥ KNEE 完全不受影響(不累時能全力戰鬥);低於 KNEE 才開始變差,
# 且非線性 —— c(r) = ((KNEE − r) / KNEE) ** EXP,EXP > 1:剛過門檻幾乎無感、越接近見底掉得越快(KNEE 處斜率 0,無折角)。
# r = 0 時 c = 1 → 三條折減各到「空體終點」:命中 −FATIGUE_HIT_PENALTY、法效 ×(1 − CAST_FATIGUE_POWER_PENALTY)、
# 閃避 ×(1 − FATIGUE_EVASION_PENALTY)。終點與 R141 / R197 的「力竭」數值完全相同(歸零那一點的數字不動),只改「走向歸零」的路。
# 調 KNEE / EXP = 動戰鬥常數 → 必跑 sim_assassin + sim_dungeon(含 `dist`)(見 handoff R235);兩常數各自獨立,量完不對只改常數。
FATIGUE_PENALTY_KNEE = 0.5
FATIGUE_PENALTY_EXP = 1.5


def fatigue_curve(fatigue_ratio: float) -> float:
    """體力不足的共用曲線 c(r) ∈ [0, 1]:r ≥ KNEE → 0;r = 0 → 1;之間單調遞減。r 夾在 [0, 1]。"""
    r = max(0.0, min(1.0, fatigue_ratio))
    if r >= FATIGUE_PENALTY_KNEE:
        return 0.0
    return ((FATIGUE_PENALTY_KNEE - r) / FATIGUE_PENALTY_KNEE) ** FATIGUE_PENALTY_EXP


# --- 施法體力(法師三系資源對稱:施法也耗體力、力竭則法效降)---------------
CAST_FATIGUE_BASE = 3              # 固定底耗(低於近戰 6:便宜法術不該比揮劍更累)
CAST_FATIGUE_PER_MAGICKA = 0.15   # 隨有效魔耗線性 → 大法術/過載更累
CAST_FATIGUE_POWER_PENALTY = 0.25 # 力竭法效折減的空體終點(鏡像近戰命中 −0.25:空體×0.75;過半體力 ×1.0,中間走 fatigue_curve)


def cast_fatigue_power_factor(fatigue_ratio: float) -> float:
    """低體力削弱法效(damage/heal/shield/summon 一致):體力過半 ×1.0、空體 ×0.75,中間走 fatigue_curve(R235;原線性)
    (近戰低體力降命中、法術不擲命中,故改削威力 → 跨系統對稱)。"""
    return 1.0 - fatigue_curve(fatigue_ratio) * CAST_FATIGUE_POWER_PENALTY


BLOCK_HIT_PENALTY = 0.15        # 對方格擋時攻擊命中率的基礎扣減
EMPOWER_STACK_RATIO = 0.7       # 盟友增傷(empower)多源遞減疊加比率:最強×1 + 次強×0.7 + 第三×0.49…(上限 1/(1−r)≈3.33×最強;防暴衝又獎勵指揮官疊旗)

# R132 閃避總量硬夾:雜技/敏捷各自「單一投入遞減」(dodge_evasion/agility_evasion 各自漸近自身 cap)後,
# 總 evasion(雜技 + 敏捷 + 里程碑 + 騎射)相加,再硬夾此上限才從命中扣除。
# 取代 R69 全域 soft-diminish:遞減已移到「每個來源自身」→ 此處只需一道總量安全夾。
# 夾 0.42 給里程碑閃避「有感」空間(線性相加不再被全域遞減吞;閃避 build acro+agi≈0.27 → 里程碑 0.15 幾近全額生效)。
# 🔴 這是刻意放寬 R71 群戰紅線(使用者拍板「通用反射+接受更耐打」):apex 4-bandit 死亡 60.6%→~49%。〔R243:敏捷差項改對稱軟上限,部分收回此放寬〕
#    調此值 → 必跑 sim_assassin(群戰死亡)+ sim_builds(硬 boss 生存),且 solo 一擊秒殺紅線與閃避正交(恆 0%)。
EVASION_TOTAL_CAP = 0.42
HIT_CHANCE_FLOOR = 0.03   # 命中下限(R71:0.05→0.03·提高閃避上限·配「隱遁不再無敵」純靠 evasion)
HIT_CHANCE_CEIL = 0.95    # 命中上限

# R243:敏捷差(攻方 − 守方)對命中的增減,由「無上限線性 ×0.004」改成「攻守對稱的軟上限」(使用者 2026-12-14 選 S4)。
#   病因:敏捷差項自初始提交無上限,敏捷 ≥100(誓福 / 飾品 / 藥水…實測可疊到 ~220)把怪的命中推到下限 0.03:
#   配點就能到的敏捷 100 已拆掉終局牆(劍士 65→100 對達貢 7%→58%)、R71 群戰紅線約在敏捷 83 就破、其他閃避加成被地板吞掉。
#   新式:|差|×COEF 在 KNEE 內照舊(= 差 ≤25 點,逐位元組同舊式),之後以 C1 平滑漸近 ±CEIL;攻守同一條曲線(兩個方向對稱,
#   故怪比玩家敏捷高、玩家比怪敏捷高、怪打怪 / 同伴同規則)。元素招與物理招同規則(使用者「元素招跟物理招應該一樣」;依招式屬性分流的備案已否決)。
#   取捨(使用者知情接受):敏捷 100→160 損血只縮小 ×1.14(原 ×7.3)、預設刺客 / 射手多吃約 28% / 33% 傷害、敏捷 100 的山賊紅線 18%。
#   CEIL=0.15 刻意比「一般怪平均額度 0.25(= 怪命中 70% − 閃避上限 42% − 地板 3%)」更緊;KNEE<CEIL 是軟上限的前提。
#   🔴 調任一常數 → 必跑 sim_assassin(R71 兩段守衛:敏捷 55 / 100)+ sim_builds + sim_dungeon / sim_monk / sim_reckless(群戰 / 整趟地城);
#      數據見 handoff R243。〔R132 曾刻意放寬 R71,本案部分收回。〕
AGILITY_DIFF_COEF = 0.004   # 敏捷差每點的命中增減(= 原內嵌係數,值不變)
AGILITY_DIFF_KNEE = 0.10    # 差 ≤ KNEE/COEF = 25 點照線性
AGILITY_DIFF_CEIL = 0.15    # 之後漸近 ±0.15、永不抵達

# R197:低體力懲罰的單一出處。`hit_chance`(命中判定)與戰鬥卡片「體力不足 / 力竭」標籤共用 → 預覽 = 實擲。
# (原 hit_chance 內寫死的 0.25;值不變。與 CAST_FATIGUE_POWER_PENALTY 鏡像:空體終點 −0.25;R235:過半體力 0,中間走 fatigue_curve。)
FATIGUE_HIT_PENALTY = 0.25


def fatigue_hit_penalty(fatigue_ratio: float) -> float:
    """低體力造成的命中折減(百分點 / 100):體力過半 0、空體 FATIGUE_HIT_PENALTY,中間走 fatigue_curve(R235;原線性)。"""
    return fatigue_curve(fatigue_ratio) * FATIGUE_HIT_PENALTY


# R235:閃避併入體力曲線。R141 原為「fatigue ≤ 0 → 閃避 ×0.5」一步砍半的懸崖(使用者:閃避率不該進懸崖)→ 改成同一條曲線:
# 過半體力不受影響、空體終點仍 ×0.5(= 原值,歸零那一點的數字不動)、中間走 fatigue_curve。乘在閃避總和上、夾限 EVASION_TOTAL_CAP 之前
# (與 R141 同位置;R232 超重乘數在夾限之後)。單一出處:combat.player_evasion(resolve_attack 與標籤預覽共用)。
FATIGUE_EVASION_PENALTY = 0.5


def fatigue_evasion_factor(fatigue_ratio: float) -> float:
    """低體力造成的閃避倍率:體力過半 ×1.0、空體 ×(1 − FATIGUE_EVASION_PENALTY) = ×0.5,中間走 fatigue_curve。"""
    return 1.0 - fatigue_curve(fatigue_ratio) * FATIGUE_EVASION_PENALTY


def fatigue_power_penalty(fatigue_ratio: float) -> float:
    """低體力造成的法效折減比例(= 1 − cast_fatigue_power_factor):過半體力 0(R235 門檻)、空體 CAST_FATIGUE_POWER_PENALTY,
    其間走 fatigue_curve 的凸曲線。"""
    return 1.0 - cast_fatigue_power_factor(fatigue_ratio)


def agility_diff_adjust(atk_agility: int, def_agility: int) -> float:
    """敏捷差對命中的增減(R243):攻守對稱的軟上限。攻方較敏捷 → 正、守方較敏捷 → 負、同值 → 0。

    |差| ≤ AGILITY_DIFF_KNEE / AGILITY_DIFF_COEF(25)點時回傳值與舊線性 `(差) × 0.004` 逐位元組相同
    (`_soft_cap` 在 knee 內原值回傳;IEEE 乘法對正負對稱);超過後 C1 平滑漸近 ±AGILITY_DIFF_CEIL
    (浮點下 |差| 超過約 475 點時回傳恰為 CEIL;遊戲內最大敏捷差約 220,不影響)。
    單一出處:hit_chance 與測試共用;戰鬥卡片預覽走同一條命中鏈,不另算一份。"""
    d = atk_agility - def_agility
    adj = _soft_cap(abs(d) * AGILITY_DIFF_COEF, AGILITY_DIFF_KNEE, 1.0, AGILITY_DIFF_CEIL)
    return adj if d >= 0 else -adj


def hit_chance(atk_skill: int, atk_agility: int, def_agility: int,
               attacker_fatigue_ratio: float, defender_blocking: bool = False,
               defender_evasion: float = 0.0, block_penalty: float = BLOCK_HIT_PENALTY) -> float:
    """命中率。武器技能為主、敏捷差為輔(R243:對稱軟上限)、低體力受罰、對方格擋/閃避更難打中。

    block_penalty 由呼叫端帶入(預設 BLOCK_HIT_PENALTY;里程碑「盾陣」會傳更深的值)。
    """
    chance = 0.50 + (atk_skill - 25) * 0.006        # 技能 25→0.5、75→0.8、100→0.95
    chance += agility_diff_adjust(atk_agility, def_agility)
    chance -= fatigue_hit_penalty(attacker_fatigue_ratio)
    if defender_blocking:
        chance -= block_penalty
    # 閃避(僅玩家防守時):各來源已「單一投入遞減」(R132)→ 此處總量硬夾 EVASION_TOTAL_CAP 才扣命中
    chance -= min(EVASION_TOTAL_CAP, defender_evasion)
    return max(HIT_CHANCE_FLOOR, min(HIT_CHANCE_CEIL, chance))


DAMAGE_ROLL_LO = 0.85            # 傷害隨機下界
DAMAGE_ROLL_HI = 1.15           # 傷害隨機上界(秩序之劍 order 附魔=永遠取此值,移除變異;R48)


def attack_damage(weapon_damage: float, weapon_skill: int, strength: int,
                  roll: float, block_factor: float = 1.0) -> float:
    """傷害 = 武器基礎 × 技能倍率 × 力量倍率 × 隨機 × 格擋減傷倍率。

    roll 由呼叫端用 rng.roll(DAMAGE_ROLL_LO, DAMAGE_ROLL_HI) 取得(保持本函式為純函式、可測)。
    block_factor 由呼叫端用 block_damage_factor(防守方格擋技能) 算出(無格擋=1.0)。
    """
    skill_mult = 0.5 + weapon_skill / 100.0         # 0.5 .. 1.5
    str_mult = 0.75 + strength / 160.0              # 40→1.0、100→1.375
    return weapon_damage * skill_mult * str_mult * roll * block_factor


# --- 格擋(隨格擋技能成長:消除「格擋等級空轉」)----------------------------
BLOCK_DAMAGE_FACTOR_LOW = 0.9    # 格擋技能 0   → 傷害僅降到 90%(生手幾乎擋不住)
BLOCK_DAMAGE_FACTOR_HIGH = 0.4   # 格擋技能 100 → 傷害降到 40%(原本寫死的值,現為高技能上限)


def block_damage_factor(block_skill: int) -> float:
    """格擋成功時的傷害倍率:隨格擋技能由 0.9(低)線性降到 0.4(高)。

    過去格擋減傷是寫死 ×0.4 與技能無關 → 格擋等級空轉(技能健檢唯一未過項)。
    現在練格擋會讓格擋真的更有用,與雜技閃避/護甲值隨等級成長一致。
    """
    t = max(0, min(100, block_skill)) / 100.0
    return BLOCK_DAMAGE_FACTOR_LOW + (BLOCK_DAMAGE_FACTOR_HIGH - BLOCK_DAMAGE_FACTOR_LOW) * t


PLAYER_PHYSICAL_RESIST_CAP = 25   # R127 玩家物理抗性上限(%):附魔/藥可堆但夾此值 → 守 R71 群戰須具真實風險(boss 物抗不受此夾)


def damage_after_armor(damage: float, armor_rating: int, armor_pen: float = 0.0) -> float:
    """護甲減傷:遞減收益,最多擋 85%,至少造成 1 點。

    armor_pen(0..1):破甲 —— 視同對方護甲先被無視掉這個比例(鈍器專長)。
    """
    eff = armor_rating * max(0.0, 1.0 - armor_pen)
    reduction = min(0.85, eff / (eff + 100.0))
    return max(1.0, damage * (1.0 - reduction))


def shield_elemental_multiplier(shield: float, factor: float) -> float:
    """R215 變化 100「元素護膚」:作用中護盾對火/霜/電的額外減傷 → 傷害係數(1.0 = 無減傷)。

    把護盾值的 `factor`(0.3)當作「對元素的護甲」,套同一條護甲曲線 `eff/(eff+100)`:
    **只算護盾本身**(不含穿戴護甲 / 被動護甲),所以一般情況小於同盾的物理減傷(R138b:元素 ≤ 物理;R217 精確化:邊際比較只在護甲 ≤233 成立——極重甲疊盾時物理邊際遞減、元素邊際可反超 <1pp;魔抗另計,見 handoff R216 A2)。
    乘在元素抗性 × 魔抗兩層之後(獨立第三層,不與魔抗相加);無盾 / 未選(factor ≤ 0)→ 1.0,不產生任何浮點差。
    """
    if shield <= 0 or factor <= 0:
        return 1.0
    eff = shield * factor
    return 1.0 - eff / (eff + 100.0)


# --- 武器流派(B:讓武器選擇是 build 而非純傷害數字)--------------------
WEAPON_SPEED_DEFAULT = 1.0
_ARCHETYPE_ARMOR_PEN = {"axe": 0.30}            # 斧破甲:無視 30% 護甲(鈍器分流:斧=破甲流,釘錘=控制流)
_ARCHETYPE_SNEAK_BONUS = {"dagger": 1.5, "bow": 1.3}   # 潛襲倍率額外加成(R70:匕首 1.6→1.5)
# 武器原型「內建命中附狀態」:釘錘/戰錘=控制流(命中機率擊暈,與斧的破甲對位);斧/其餘無。
_ARCHETYPE_BUILTIN_STATUS = {"mace": {"kind": "stagger", "chance": 0.20, "turns": 1}}


OFFHAND_DAMAGE_FACTOR = 0.6   # 雙持時副手匕首傷害折入每一擊的比例(大幅增傷,代價=不能格擋)


def weapon_speed_hit(speed: float) -> float:
    """武器速度對命中的修正:快武器多揮幾下→更易命中,慢武器較難。"""
    return (speed - WEAPON_SPEED_DEFAULT) * 0.10


def weapon_attack_fatigue_factor(speed: float) -> float:
    """一擊的體力消耗倍率:慢重武器更耗、輕快武器更省(2 - speed,夾限)。"""
    return max(0.5, min(1.6, 2.0 - speed))


def archetype_armor_pen(archetype: str | None) -> float:
    return _ARCHETYPE_ARMOR_PEN.get(archetype, 0.0)


def archetype_builtin_status(archetype: str | None) -> dict | None:
    """武器原型內建命中附狀態(釘錘/戰錘=擊暈 stagger,控制流);無 → None。"""
    return _ARCHETYPE_BUILTIN_STATUS.get(archetype)


def archetype_sneak_bonus(archetype: str | None) -> float:
    return _ARCHETYPE_SNEAK_BONUS.get(archetype, 1.0)


def worn_armor_base(worn_rating: int, armor_skill: int) -> int:
    """穿戴護甲值經護甲技能卸力(玩家/同伴共用·純函式):round(worn × (0.5 + skill/100))。

    抽自 combat._armor_rating 的玩家分支(同序同 round → 玩家路徑逐位元組同);
    同伴深化(Tier 2)在生成時以同一函式導出「屬性+技能+裝備」護甲值,不再是凍結模板數。
    """
    return round(worn_rating * (0.5 + armor_skill / 100.0))


FLEE_FLOOR = 0.10
FLEE_KNEE = 0.90              # 舊上夾 → 漸進拐點(R63)
FLEE_WIDTH = 0.30            # 緩肩寬度(獨立於 ceiling-knee → 過 200 速度仍緩漲)
FLEE_ASYMPTOTE = 0.95        # 趨近、永不抵達


def flee_chance(player_speed: int, player_agility: int, foe_speed: int, bonus: float = 0.0) -> float:
    """逃跑成功率。bonus = 運動 50 里程碑「健步如飛」(R195)的加成,加在緩肩(軟夾)**之前**:
    慢手收益大、快手自然遞減(不硬頂)。預設 0.0 → 未選者逐位元組同舊版(x + 0.0 == x)。"""
    chance = 0.45 + (player_speed + player_agility * 0.5 - foe_speed) * 0.006 + bonus
    return max(FLEE_FLOOR, _soft_ceiling(chance, FLEE_KNEE, FLEE_WIDTH, FLEE_ASYMPTOTE))


PERSUADE_FLOOR = 0.10
PERSUADE_KNEE = 0.90         # 舊上夾 → 漸進拐點(R63)
PERSUADE_WIDTH = 0.30
PERSUADE_ASYMPTOTE = 0.95    # 趨近、永不抵達


def persuade_curve(raw_chance: float) -> float:
    """說服率上界漸進(R63):raw<=0.90 原值(下夾 0.10);過 0.90 漸近 0.95、永不抵達。
    供 dialogue.persuade/persuade_chance 共用(recruit/talk_down 各有獨立天花板,本輪不套)。"""
    return max(PERSUADE_FLOOR, _soft_ceiling(raw_chance, PERSUADE_KNEE, PERSUADE_WIDTH, PERSUADE_ASYMPTOTE))


# --- 隱遁再襲(戰鬥中重新潛入陰影:成功則跳過本回合挨打 + 重置偷襲)---------
VANISH_MIN_SNEAK = 25         # 隱遁解鎖門檻(=潛行 25 里程碑「隱遁之術」;此常數為無 gamedata 時的 fallback,須與該節點門檻一致)
MAX_VANISHES_PER_BATTLE = 3   # 每場最多嘗試隱遁次數(硬上限:隱遁是有限脫離手段,非無限風箏)
RESTEALTH_BASE = 0.55
RESTEALTH_SKILL_SCALE = 0.0035    # (sneak + acrobatics×0.5) × 此係數
RESTEALTH_CROWD_PENALTY = 0.18    # 每多一個存活敵人,隱遁更難
RESTEALTH_REUSE_PENALTY = 0.25    # 同場每用過一次,下次隱遁更難(防無限風箏;里程碑「連環踏影」可免)
RESTEALTH_HORDE_PENALTY = 0.40    # >3 敵:每超出一個額外大減(刺客 apex 的群體規模反制骨幹)

# R242 潛行 100「踏影·潛伏」:隱遁成功後的持續狀態。維持檢定直接用 `restealth_chance`(used = 已潛伏回合數、不吃連環踏影 / 翻滾),
# 所以「>3 敵陡降」的群體反制天然成立(4 敵以上維持機率 ≈ 5%);以下兩個常數只管「維持成功」時的好處。
LURK_HIT_PENALTY = STAGGER_HIT_PENALTY   # 維持成功:本回合敵人攻擊你的命中減成(沿用踉蹌的 −0.30;命中鏈防守方側,combat._hit_chain)
LURK_PLAYER_AGGRO = 0.15                 # 維持成功且有友方可打:敵人選到玩家的機率(平時 0.55;combat.pick_player_side_target)


def restealth_chance(sneak: int, acrobatics: int, n_alive: int, used: int,
                     relentless: bool = False, floor: float = 0.0) -> float:
    """隱遁成功率:吃潛行+雜技,敵人越多越難、同場重複用遞減、**>3 敵大減**。夾限 [max(0.05,floor), 0.90]。

    relentless(里程碑「連環踏影」)→ 免除同場重複使用遞減 —— **但僅在面對敵群(>1)時**;
    對『單一強敵(1 對 1)』仍逐次遞減(敵會死咬盯防 → 防 apex 對 solo boss 無限風箏抹平風險)。
    floor(里程碑「翻滾脫離」;R242 起踏影改為「潛伏」、不再有保底)→ 保底下限。"""
    waive_reuse = relentless and n_alive > 1    # 連環踏影只在敵群中免遞減;一對一仍被盯防、再三遁形漸難
    chance = (RESTEALTH_BASE + (sneak + acrobatics * 0.5) * RESTEALTH_SKILL_SCALE
              - max(0, n_alive - 1) * RESTEALTH_CROWD_PENALTY
              - max(0, n_alive - 3) * RESTEALTH_HORDE_PENALTY            # >3 敵:大減(反制 apex 群戰風箏)
              - (0.0 if waive_reuse else max(0, used) * RESTEALTH_REUSE_PENALTY))
    return max(floor, max(0.05, min(0.90, chance)))


# --- 戰前潛行撤退(偵查到不利 → 體面退場;吃潛行+速度,群越大越難)----------
STEALTH_RETREAT_BASE = 0.55
RETREAT_GROUP_PENALTY = 0.10      # 每多一個敵人,撤退更難


def stealth_retreat_chance(sneak: int, speed: int, foe_speed: int, group_size: int, bonus: float = 0.0) -> float:
    """潛行撤退成功率:吃潛行與速度差,敵群越大越難。夾限 [0.10, 0.92](保留失敗率)。
    bonus = 運動 50 里程碑「健步如飛」(R195)的加成,加在夾限之前(大群時也能從底部抬起;已貼 0.92 者無感)。
    預設 0.0 → 未選者逐位元組同舊版。"""
    chance = (STEALTH_RETREAT_BASE + sneak * 0.004 + (speed - foe_speed) * 0.004
              - max(0, group_size - 1) * RETREAT_GROUP_PENALTY) + bonus
    return max(0.10, min(0.92, chance))


# --- 入場潛行檢定(接戰時:能否搶到開場偷襲先機)----------------------------
STEALTH_APPROACH_BASE = 0.55
STEALTH_APPROACH_SNEAK = 0.0045       # 每點潛行
STEALTH_APPROACH_PERCEPT = 0.003      # 敵方最高敏捷(警覺)扣減
STEALTH_APPROACH_CROWD = 0.08         # 每多一個敵人(更多眼睛)
STEALTH_APPROACH_HORDE = 0.30         # >3 敵:每超出一個額外大減(群體規模反制 apex)
STEALTH_APPROACH_NIGHT = 0.10         # 夜間(黑暗掩護)
STEALTH_APPROACH_SCOUT = 0.25         # 先成功偵查 → 知道動線(B:偵查解博弈)
STEALTH_APPROACH_SURPRISE = 0.45      # 被伏擊(C:受害者難以反偷襲加害者)
# E:護甲噪音 —— 改依「實際穿戴總重」連續計(鏗鏘重甲難潛、輕量法袍幾乎無礙;里程碑「無聲披掛」relief 可抵消)。
# 取代舊的二元 weight_class 扁平懲罰:同為輕甲,法袍(W5)幾乎無罰、龍鱗(W18)中等;重甲隨重量遞增到封頂。
STEALTH_WEIGHT_FLOOR = 4           # 穿戴總重 ≤ 此值幾乎無噪音(近裸/輕法袍)
STEALTH_WEIGHT_PENALTY_PER = 0.017  # 每超出 floor 一點重量 → 入場潛行機率 −此值
STEALTH_WEIGHT_PENALTY_CAP = 0.75   # 命中端重量懲罰上限(再重也封頂)


def stealth_weight_penalty(armor_weight: float) -> float:
    """穿戴護甲總重 → 入場潛行的命中懲罰(連續;封頂 0.75)。供 stealth_approach_chance 用。"""
    return min(STEALTH_WEIGHT_PENALTY_CAP,
               max(0.0, (armor_weight - STEALTH_WEIGHT_FLOOR) * STEALTH_WEIGHT_PENALTY_PER))


def stealth_approach_chance(sneak: int, foe_agility: int, group_size: int,
                            armor_weight: float, night: bool = False,
                            scouted: bool = False, surprise: bool = False,
                            approach_bonus: float = 0.0, armor_relief: float = 0.0) -> float:
    """接戰時搶到開場偷襲的機率。吃潛行/敵警覺/敵數/**護甲總重噪音**/夜間/偵查/是否被伏擊/**>3 敵大減**。
    夾限 [0.05, 0.97](高潛行可靠、但永不保證;重甲莽夫幾乎偷不到;大群幾乎偷不到)。"""
    armor_pen = stealth_weight_penalty(armor_weight) * (1 - armor_relief)
    chance = (STEALTH_APPROACH_BASE + sneak * STEALTH_APPROACH_SNEAK
              - foe_agility * STEALTH_APPROACH_PERCEPT
              - max(0, group_size - 1) * STEALTH_APPROACH_CROWD
              - max(0, group_size - 3) * STEALTH_APPROACH_HORDE         # >3 敵:大減
              - armor_pen + approach_bonus)
    if night:
        chance += STEALTH_APPROACH_NIGHT
    if scouted:
        chance += STEALTH_APPROACH_SCOUT
    if surprise:
        chance -= STEALTH_APPROACH_SURPRISE
    return max(0.05, min(0.97, chance))


# --- 幻術「安撫 calm」成功率(R104:只對雜兵、solo boss 免疫;隨敵數非線性遞減)------
# 鏡像入場潛行的人群/人海懲罰結構:單體高、大群陡降 → 安撫脫戰對零星敵可靠、對圍毆難。
# 使用者拍板曲線(參考技能 illusion+personality−50≈60):1敵≈85%→2≈67%→3≈49%→4≈21%(隨技能上抬)。
CALM_BASE = 0.55
CALM_SKILL = 0.005        # 每點(illusion + personality − 50)
CALM_CROWD = 0.18         # 每多一個敵人
CALM_HORDE = 0.10         # >3 敵:每超出一個再額外遞減(非線性陡降)
CALM_FLOOR = 0.05
CALM_CEIL = 0.95


def calm_chance(illusion: int, personality: int, group_size: int) -> float:
    """幻術安撫的每敵成功率(隨敵數非線性遞減;夾 [0.05, 0.95])。solo boss 由 magic.apply_control 直接免疫。"""
    chance = (CALM_BASE + (illusion + personality - 50) * CALM_SKILL
              - max(0, group_size - 1) * CALM_CROWD
              - max(0, group_size - 3) * CALM_HORDE)
    return max(CALM_FLOOR, min(CALM_CEIL, chance))


# --- 偵查掙得的開戰前備戰空間(scout → 準備動作數)--------------------------
PREP_SCOUT_T1 = 20        # 偵查達此 → 備戰 1 個動作(對齊 _scout_report 第一道資訊牆)
PREP_SCOUT_T2 = 50        # → 2 個動作(且解鎖「召喚」這類高價值準備)
PREP_SCOUT_T3 = 75        # → 3 個動作(封頂)
PREP_SUMMON_MIN_SCOUT = PREP_SCOUT_T2   # 備戰階段施放召喚的技能門檻(鎖高 scout)


def prep_budget(scout_skill: int) -> int:
    """搶得先機(潛近成功)時,偵查技能換得的開戰前備戰動作數(0/1/2/3)。

    分級門檻沿用偵查揭露的 20/50/75,讓技能高低有質的差異;封頂 3 防無限前載。
    只給「時序主動權」(先做幾個準備),不縮放數值、不送永久強度。"""
    if scout_skill >= PREP_SCOUT_T3:
        return 3
    if scout_skill >= PREP_SCOUT_T2:
        return 2
    if scout_skill >= PREP_SCOUT_T1:
        return 1
    return 0


# --- 抗性與元素 ---------------------------------------------------------
MAGIC_ELEMENTS = ("fire", "frost", "shock")   # 受「magic」總抗性影響的學派元素
# 「魔抗能抵抗的全部傷害類型」= 火 / 冰 / 電(元素層 × 魔抗層)+ 魔法(只吃魔抗層)= 法術類;毒 / 疾病只吃自己的抗性、魔抗對它們無效 → 不是法術類。
# 使用者 2026-12-11 的定義:「火 / 冰 / 電 會被元素抗、魔抗抵抗;毒與疾病只吃自己的抗性;魔法只吃魔抗層」。
# 巨魔像座 / 布萊頓龍皮的吸收與神秘結界(`combat.resolve_attack` 元素分支)只認這個集合 —— 由 MAGIC_ELEMENTS 推得、不另列一份,
# `resist_multiplier` 改了哪些元素吃魔抗,吸收範圍自動跟著走(`tests/test_monster_on_hit_vs_absorbing_player.py` 用行為對帳)。
MAGIC_RESISTED_ELEMENTS = MAGIC_ELEMENTS + ("magic",)

# R123 聖騎士反死靈改制:治療能量對不死是烈焰(正典 —— 治療 = 生命能量,療活物、焚亡者)。
# 治療法術(minor_heal/heal/close_wounds·smite_undead)指向不死敵 → 造傷 = 回復量 × 此係數 × 威力(element magic)。
# 取 0.5 對齊原聖光線強度(close_wounds 95×0.5×威力 ≈ 原 sun_flare)。🔴 只對不死;對活物治療法術零傷害
# → 恢復系對活人零遠程輸出(靠近戰);達貢=非不死 → 治療對他完全無傷 → 終王牆最硬(聖騎士對達貢零魔法輸出)。
HEAL_SMITE_FACTOR = 0.5


def resist_multiplier(resist: dict, element: str) -> float:
    """元素傷害的傷害係數(R131 分兩段:元素抗性層 × 通用魔抗層,**相乘不相加**)。

    火/冰/雷 = 元素層(1−元素抗/100)× 魔抗層(1−magic/100),各層夾 ≥0(單層抗性 ≥100 → 該層 0 → 完全免疫;
    保留「專職單元素抗性 build 的免疫回報」)。**兩層相乘 → 元素抗+魔抗永不『疊過 100 硬歸零』**——高抗
    boss(達貢火85+魔50=舊 0)現讓元素法師仍打得動(0.15×0.50=0.075),修「元素法師撞高抗 boss 傷害歸零」硬牆。
    negative 抗性 = 弱點(該層 >1 放大);非魔法元素(poison/disease)不吃 magic 層。範圍夾 [0, 2.0]。
    🔴 元素抗=0 時 元素層=1 → 與舊加法 `1−magic/100` 恆等(刺客/低抗實體 byte-identical)。
    """
    r = (resist or {}).get(element, 0)
    if element in MAGIC_ELEMENTS:
        elem_layer = max(0.0, 1.0 - r / 100.0)
        magic_layer = max(0.0, 1.0 - (resist or {}).get("magic", 0) / 100.0)
        return min(2.0, elem_layer * magic_layer)
    return max(0.0, min(2.0, 1.0 - r / 100.0))
