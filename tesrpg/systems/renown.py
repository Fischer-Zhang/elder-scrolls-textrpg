"""聲望/惡名 → 活的社交+經濟聲望軸(R101;2026-12-09 兩軸各管各的)。

fame(英雄 renown)/infamy(社交畏懼)純衍生地驅動:各自的反應話題、商人買價、聲望稱號。
**零存檔欄**(全讀 char.fame/infamy)。

🔴 兩軸各管各的(2026-12-09 使用者「照甲做」,取代 R101 原「位移 NPC 態度」):**不再有任何讀數把名聲階與惡名階
相減 / 互比**。NPC 態度只看交情、陣營與身分(好感 / 同陣營 / 敵對 / 公會 / 被看破的吸血鬼),不看名聲或惡名;兩軸各自多一個反應話題
(`renown_praise` 名聲 ≥ 50 / `infamy_dread` 惡名 ≥ 20,見 dialogue.json),兩者都夠就兩個都有。
只有兩個**有意的**共同結算點:買價(名聲折扣 − 惡名加價,同一個價格被兩個分量各自影響,面板分列兩個分量)與
九神賜福閘(`divines.can_bless`,Oblivion 正典「惡名高於聲望就拒」)。`tests/test_axes_independent.py` 守這條。
🔴 不重複 crime 的惡名→亡命系統(R84:outlaw_standing/notoriety_title/bounty/衛兵/亡命) ——
此處惡名只補「社交面」(忌憚話題 + 買價加價),與通緝/衛兵正交;惡名稱號仍用 crime.notoriety_title,
本模組只新增**聲望**稱號。
🔴 tier-0(fame<首階 ∧ infamy<首階):price_factor=1.0 → 物價/測試/sim 逐位元組同(關鍵相容性)。
"""

from __future__ import annotations

from tesrpg.models import Character

# fame → 聲望(renown)階 0..4 + 稱號(仿 crime._NOTORIETY_TITLES 階梯)
FAME_THRESHOLDS = (50, 150, 350, 700)
RENOWN_TITLES = ("", "嶄露頭角", "聲名遠播", "名動天下", "傳奇英雄")
# infamy → 社交畏懼階 0..3(刻意異於 crime.OUTLAW_THRESHOLDS;此為社交面,非亡命身份)
INFAMY_SOCIAL_THRESHOLDS = (20, 60, 150)

# 商人買價:每聲望階折扣 / 每惡名社交階加價(各夾 cap;by-design 旋鈕)
PRICE_FAME_DISCOUNT_PER_TIER = 0.03
PRICE_INFAMY_MARKUP_PER_TIER = 0.04
PRICE_DISCOUNT_CAP = 0.12
PRICE_MARKUP_CAP = 0.12


def renown_tier(char: Character) -> int:
    v = getattr(char, "fame", 0)
    return sum(1 for thr in FAME_THRESHOLDS if v >= thr)


def renown_title(char: Character) -> str:
    """聲望稱號(由 renown tier;tier0 → 空字串)。與 crime.notoriety_title 並列。"""
    return RENOWN_TITLES[renown_tier(char)]


def notoriety_social_tier(char: Character) -> int:
    v = getattr(char, "infamy", 0)
    return sum(1 for thr in INFAMY_SOCIAL_THRESHOLDS if v >= thr)


def _next_threshold(value: int, thresholds: tuple[int, ...]) -> int | None:
    """下一階門檻(已在頂階 → None)。與 `sum(1 for thr in thresholds if v >= thr)` 的階梯是同一把尺
    (2026-12-08 角色卡「聲望與通緝」顯示下一階用;預覽 = 實擲,不另寫一份門檻)。"""
    for thr in thresholds:
        if value < thr:
            return thr
    return None


def next_fame_threshold(char: Character) -> int | None:
    """聲望下一階的門檻(已達頂階 → None)。"""
    return _next_threshold(getattr(char, "fame", 0), FAME_THRESHOLDS)


def next_renown_title(char: Character) -> str | None:
    """聲望下一階的稱號(已達頂階 → None);與 next_fame_threshold 同階。"""
    tier = renown_tier(char)
    return RENOWN_TITLES[tier + 1] if tier < len(FAME_THRESHOLDS) else None


def next_social_threshold(char: Character) -> int | None:
    """惡名「令人忌憚」下一階的門檻(已達頂階 → None)。"""
    return _next_threshold(getattr(char, "infamy", 0), INFAMY_SOCIAL_THRESHOLDS)


def price_parts(char: Character) -> tuple[float, float]:
    """商人買價的兩個分量 (聲望折扣, 惡名加價),各自夾上限。price_factor 與角色卡「聲望與通緝」共用(預覽 = 實擲)。"""
    disc = min(PRICE_DISCOUNT_CAP, renown_tier(char) * PRICE_FAME_DISCOUNT_PER_TIER)
    markup = min(PRICE_MARKUP_CAP, notoriety_social_tier(char) * PRICE_INFAMY_MARKUP_PER_TIER)
    return disc, markup


def price_factor(char: Character) -> float:
    """商人**買價**乘數:聲望折扣 − 惡名加價(兩軸有意的共同結算點之一,見檔頭;兩個分量由 price_parts 分列)。
    tier-0 → 1.0(no-op);只動 buy_price(賣價不碰,免 faucet)。"""
    disc, markup = price_parts(char)
    return 1.0 - disc + markup
