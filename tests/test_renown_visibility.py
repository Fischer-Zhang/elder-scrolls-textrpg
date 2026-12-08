"""名聲 / 惡名「看得見」(2026-12-08 修正,不編 R 號;使用者「A」)。

盤點抓到三個缺口(都不是數值問題):角色卡「聲望與通緝」只印兩個原始數字,看不出階級 / 下一階 / 實際作用;圖鑑沒寫態度與
話題、三個告示板門檻、聖物戒律,還有一句「惡名=終身」與「只有朝聖洗得掉」互相矛盾;成就系統認 fame / infamy 條件,資料卻 0 筆。
本輪**不動任何數值**:面板補階級 / 下一階 / 目前作用(走與結算同一出處 → 預覽 = 實擲)、圖鑑補寫、補 3 個成就。

守衛:
  ① 抽出的單一出處(price_parts / attitude_delta)與舊內嵌算式逐位元組同(買價、態度皆然)
  ② 「下一階」與階梯一致(到門檻恰升一階、頂階回 None)
  ③ 面板數字 = 實擲(買價對 world.barter_breakdown 的實際連乘;態度對 dialogue.attitude 端到端)
  ④ 圖鑑文字綁常數 / 資料(改門檻、改話題表、新增聲望 / 惡名門檻任務,測試會逼著回頭改圖鑑)
  ⑤ 成就門檻綁稱號階梯。
"""

import io
import itertools

from rich.console import Console

from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import achievements, crime, dialogue, divines, inventory, legacy, quests, renown, world
from tesrpg.ui import console as ui

gd = get_gamedata()

FAME_GRID = [0, 1, 49, 50, 149, 150, 349, 350, 699, 700, 5000]
INFAMY_GRID = [0, 1, 4, 5, 19, 20, 49, 50, 59, 60, 149, 150, 5000]
CIVIL = ("cold", "neutral", "friendly")


def _char(fame=0, infamy=0, **kw):
    c = build_character(gd, name="測", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    c.fame, c.infamy = fame, infamy
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def _state(c):
    return GameState(player=c, time=GameTime(), rng=RNG(1))


def _tier(v, thresholds):
    return sum(1 for thr in thresholds if v >= thr)


def _kvs(rows):
    return [(r["k"], r["v"]) for r in rows if r["t"] == "kv"]


def _val(rows, key, nth=0):
    vals = [v for k, v in _kvs(rows) if k == key]
    return vals[nth] if len(vals) > nth else None


def _leaves(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from _leaves(v)
    elif isinstance(o, list):
        for v in o:
            yield from _leaves(v)


def _crime_codex():
    return "\n".join(_leaves(gd.codex["crime_bounty"]["sections"]))


# ---------------------------------------------------------------- ① 單一出處 = 舊內嵌算式(逐位元組)
def test_price_and_attitude_single_sources_equal_the_old_inline_formulas():
    c = _char()
    for f, i in itertools.product(FAME_GRID, INFAMY_GRID):
        c.fame, c.infamy = f, i
        ft, st = _tier(f, renown.FAME_THRESHOLDS), _tier(i, renown.INFAMY_SOCIAL_THRESHOLDS)
        disc = min(renown.PRICE_DISCOUNT_CAP, ft * renown.PRICE_FAME_DISCOUNT_PER_TIER)
        markup = min(renown.PRICE_MARKUP_CAP, st * renown.PRICE_INFAMY_MARKUP_PER_TIER)
        assert renown.price_parts(c) == (disc, markup), (f, i)
        assert renown.price_factor(c) == 1.0 - disc + markup, (f, i)          # 逐位元組(== 不是 approx)
        assert renown.attitude_delta(c) == ft - st, (f, i)
        for base in (*CIVIL, "comrade", "hostile", "vampire_seen"):
            expect = base
            if base in CIVIL and ft - st:
                expect = CIVIL[max(0, min(len(CIVIL) - 1, CIVIL.index(base) + ft - st))]
            assert renown.attitude_shift(c, base) == expect, (f, i, base)     # 非 civil(敵視 / 同志 / 識破)原樣


# ---------------------------------------------------------------- ② 下一階與階梯一致
def _check_ladder(c, attr, values, tier_fn, next_fn, thresholds, title_fn=None, titles=None):
    for v in values:
        setattr(c, attr, v)
        tier, nxt = tier_fn(c), next_fn(c)
        if tier < len(thresholds):
            assert nxt == thresholds[tier] and nxt > v, (attr, v)
            if title_fn:
                assert title_fn(c) == titles[tier + 1], (attr, v)
            setattr(c, attr, nxt)                                             # 到門檻 → 恰升一階
            assert tier_fn(c) == tier + 1, (attr, v)
            setattr(c, attr, nxt - 1)                                         # 差 1 點 → 仍在原階
            assert tier_fn(c) == tier, (attr, v)
        else:
            assert nxt is None, (attr, v)
            if title_fn:
                assert title_fn(c) is None, (attr, v)


def test_next_thresholds_follow_the_ladders():
    c = _char()
    _check_ladder(c, "fame", range(0, 800), renown.renown_tier, renown.next_fame_threshold,
                  renown.FAME_THRESHOLDS, renown.next_renown_title, renown.RENOWN_TITLES)
    _check_ladder(c, "infamy", range(0, 220), renown.notoriety_social_tier, renown.next_social_threshold,
                  renown.INFAMY_SOCIAL_THRESHOLDS)
    _check_ladder(c, "infamy", range(0, 80), crime.outlaw_standing, crime.next_outlaw_threshold,
                  crime.OUTLAW_THRESHOLDS, crime.next_notoriety_title, crime._NOTORIETY_TITLES)


# ---------------------------------------------------------------- ③ 面板數字 = 實擲
def test_panel_for_a_new_character_shows_the_first_rung_and_no_effects():
    rows = ui._bounty_rows(_char(), gd)
    f0, o0, s0 = renown.FAME_THRESHOLDS[0], crime.OUTLAW_THRESHOLDS[0], renown.INFAMY_SOCIAL_THRESHOLDS[0]
    assert _val(rows, "聲望") == "0" and _val(rows, "稱號") == "尚無稱號"
    assert _val(rows, "下一階", 0) == f"{renown.RENOWN_TITLES[1]} · {f0}(還差 {f0} 點)"
    assert _val(rows, "惡名") == "0" and _val(rows, "地下身份") == "尚無"
    assert _val(rows, "下一階", 1) == f"{crime._NOTORIETY_TITLES[1]} · {o0}(還差 {o0} 點)"
    assert _val(rows, "令人忌憚") == "尚無" and _val(rows, "下一階", 2) == f"{s0}(還差 {s0} 點)"
    for key in ("商人買價", "人們的態度", "銷贓加價", "地下世界"):
        assert _val(rows, key) is None, key                                   # 沒有任何加減 → 不列
    assert any(r["t"] == "line" and "沒有任何加減" in r["s"] and str(f0) in r["s"] and str(o0) in r["s"] for r in rows)
    assert any(r["t"] == "line" and r.get("c") == "green" and "無通緝" in r["s"] for r in rows)


def test_panel_for_a_mid_career_character():
    c = _char(235, 24, guard_kills=1, bounties={"賽羅迪爾": 700})
    rows = ui._bounty_rows(c, gd)
    ft, st, ot = _tier(235, renown.FAME_THRESHOLDS), _tier(24, renown.INFAMY_SOCIAL_THRESHOLDS), _tier(24, crime.OUTLAW_THRESHOLDS)
    assert (ft, st, ot) == (2, 1, 2)                                          # 前提:本案例落在這幾階(門檻改了會先在這裡紅)
    assert _val(rows, "稱號") == f"{renown.RENOWN_TITLES[ft]}(第 {ft} 階 / 共 {len(renown.FAME_THRESHOLDS)} 階)"
    nf = renown.FAME_THRESHOLDS[ft]
    assert _val(rows, "下一階", 0) == f"{renown.RENOWN_TITLES[ft + 1]} · {nf}(還差 {nf - 235} 點)"
    assert _val(rows, "地下身份") == f"{crime._NOTORIETY_TITLES[ot]}(第 {ot} 階 / 共 {len(crime.OUTLAW_THRESHOLDS)} 階)"
    no = crime.OUTLAW_THRESHOLDS[ot]
    assert _val(rows, "下一階", 1) == f"{crime._NOTORIETY_TITLES[ot + 1]} · {no}(還差 {no - 24} 點)"
    assert _val(rows, "令人忌憚") == f"第 {st} 階 / 共 {len(renown.INFAMY_SOCIAL_THRESHOLDS)} 階"
    ns = renown.INFAMY_SOCIAL_THRESHOLDS[st]
    assert _val(rows, "下一階", 2) == f"{ns}(還差 {ns - 24} 點)"
    d, m = renown.price_parts(c)
    assert _val(rows, "商人買價") == f"{ui._signed_pct_text(ui.pct(renown.price_factor(c) - 1.0))}(聲望 −{ui.pct(d)}%、惡名 +{ui.pct(m)}%)"
    assert _val(rows, "銷贓加價") == f"+{ui.pct(crime.fence_bonus(c))}%"
    assert "惡名已成地下身份" in _val(rows, "地下世界")
    assert _val(rows, "殺官") == "1 名" and any(r["t"] == "line" and r.get("c") == "red" for r in rows)


def test_panel_at_the_top_of_both_ladders():
    c = _char(900, 200)
    rows = ui._bounty_rows(c, gd)
    assert [v for k, v in _kvs(rows) if k == "下一階"] == ["已達頂階"] * 3
    top_d, top_m = ui.pct(renown.PRICE_DISCOUNT_CAP), ui.pct(renown.PRICE_MARKUP_CAP)
    assert renown.price_factor(c) == 1.0 - renown.PRICE_DISCOUNT_CAP + renown.PRICE_MARKUP_CAP    # 前提:兩邊頂階 = 兩個上限
    assert _val(rows, "商人買價") == (f"相抵(聲望 −{top_d}%、惡名 +{top_m}%)" if top_d == top_m
                                      else f"{ui._signed_pct_text(top_m - top_d)}(聲望 −{top_d}%、惡名 +{top_m}%)")
    assert _val(rows, "銷贓加價") == f"+{ui.pct(max(crime.FENCE_BONUS_BY_TIER))}%"


def test_panel_underworld_door_opened_only_by_a_bounty_says_so():
    """惡名不到地下身份、只因賞金而開門(crime.is_outlaw 的第二條):面板要說「賞金清掉就關上」,免得玩家以為是惡名夠了。"""
    c = _char(10, 0, bounties={"天際": 40})
    assert crime.is_outlaw(c) and crime.outlaw_standing(c) == 0
    assert "只因身上有賞金" in _val(ui._bounty_rows(c, gd), "地下世界")
    c.bounties = {}
    assert not crime.is_outlaw(c) and _val(ui._bounty_rows(c, gd), "地下世界") is None


def test_panel_price_row_equals_the_real_buy_chain():
    """面板的買價百分比 = world 真實買價連乘裡聲望 / 惡名那一項(兩個角色只差 fame / infamy,其餘連乘因子相同)。"""
    c = _char()
    base = world.barter_breakdown(c, gd)["buy_goods"]
    for f, i in itertools.product(FAME_GRID, INFAMY_GRID):
        c.fame, c.infamy = f, i
        real = world.barter_breakdown(c, gd)["buy_goods"] / base
        assert abs(real - renown.price_factor(c)) < 1e-12, (f, i)
        row = _val(ui._bounty_rows(c, gd), "商人買價")
        disc, markup = renown.price_parts(c)
        if not (disc or markup):
            assert row is None and real == 1.0, (f, i)
            continue
        net = ui.pct(real - 1.0)
        assert row.startswith("相抵" if net == 0 else ui._signed_pct_text(net)), (f, i, row)
        assert (f"聲望 −{ui.pct(disc)}%" in row) == bool(disc) and (f"惡名 +{ui.pct(markup)}%" in row) == bool(markup), (f, i, row)


def test_panel_attitude_row_equals_the_real_dialogue_attitude():
    """面板「原本中立的變 X」= 一般 NPC(基線中立)實際對你的態度(dialogue.attitude 端到端,不是只呼叫 attitude_shift)。"""
    nid = next(n for n, v in gd.npcs.items() if not v.get("guild") and not v.get("secret_guild"))
    c0 = _char()
    assert dialogue.attitude(c0, _state(c0), gd, nid) == "neutral"            # 前提:基線中立
    for f, i in itertools.product(FAME_GRID, INFAMY_GRID):
        c = _char(f, i)
        row = _val(ui._bounty_rows(c, gd), "人們的態度")
        real = dialogue.attitude(c, _state(c), gd, nid)
        if not (renown.renown_tier(c) or renown.notoriety_social_tier(c)):
            assert row is None and real == "neutral", (f, i)
            continue
        if real == "neutral":
            assert "原本中立的變" not in row, (f, i, row)
        else:
            assert f"原本中立的變{ui._ATTITUDE_CN[real]}" in row, (f, i, row, real)
        for b in CIVIL:                                                       # 每一格都與 attitude_shift 一致(含被三格梯子夾住的情況)
            to = renown.attitude_shift(c, b)
            assert (f"原本{ui._ATTITUDE_CN[b]}的變{ui._ATTITUDE_CN[to]}" in row) == (to != b), (f, i, b, row)


def test_sheet_bounty_web_and_text_render_the_same_rows():
    c = _char(235, 24, bounties={"天際": 40}, guard_kills=2)
    rows = ui._bounty_rows(c, gd)
    seen = []
    real = (ui._web, ui._emit_panel)
    ui._web, ui._emit_panel = object(), (lambda title, r: seen.append((title, r)))
    try:
        ui.sheet_bounty(c, gd)
    finally:
        ui._web, ui._emit_panel = real
    assert seen == [("聲望與通緝", rows)]                                       # web:同一份列,原樣送出
    saved = (ui.console, ui._web)
    buf = io.StringIO()
    ui.console, ui._web = Console(file=buf, force_terminal=False, width=400), None
    try:
        ui.sheet_bounty(c, gd)
    finally:
        ui.console, ui._web = saved
    text = buf.getvalue()
    for r in rows:                                                            # 文字版:每一列都在(kv 以「鍵 值」呈現)
        assert (f"{r['k']} {r['v']}" if r["t"] == "kv" else r["s"]) in text, r
    assert "殺官 2 名" in text


def test_panel_points_to_the_codex_entry_by_its_real_title():
    rows = ui._bounty_rows(_char(), gd)
    title = gd.codex["crime_bounty"]["title"]
    assert any(r["t"] == "line" and f"〈{title}〉" in r["s"] for r in rows)


# ---------------------------------------------------------------- ④ 圖鑑文字綁常數 / 資料
def test_codex_ladders_and_per_tier_numbers_follow_the_constants():
    t = _crime_codex()
    for i, thr in enumerate(renown.FAME_THRESHOLDS):
        assert f"{renown.RENOWN_TITLES[i + 1]}({thr})" in t, (i, thr)
    assert " / ".join(map(str, renown.INFAMY_SOCIAL_THRESHOLDS)) in t
    for title, thr in zip(crime._NOTORIETY_TITLES[1:], crime.OUTLAW_THRESHOLDS):
        assert f"{title}({thr})" in t, (title, thr)
    assert " / ".join(f"+{ui.pct(b)}%" for b in crime.FENCE_BONUS_BY_TIER[1:]) in t
    assert f"每過一階 −{ui.pct(renown.PRICE_FAME_DISCOUNT_PER_TIER)}%" in t
    assert f"每過一階 +{ui.pct(renown.PRICE_INFAMY_MARKUP_PER_TIER)}%" in t
    title = gd.codex["trade_economy"]["title"]
    assert f"「{title}」" in t                                                 # 圖鑑互相指路:指的條目要真的存在、標題對得上


def test_codex_attitude_claims_match_the_dialogue_tables():
    t = _crime_codex()
    at, topics = gd.dialogue["attitude_topics"], gd.dialogue["topics"]
    # 「冷淡的人只肯被你套話,不再聊本地時局;友善的人才肯表態支持當權者、賣你內線消息」
    assert "local_politics" in at["neutral"] and "local_politics" not in at["cold"]
    assert set(at["cold"]) - {"infamy_dread"} == {"pump_for_info"}
    friendly_only = {"pledge_support", "buy_intel"}
    assert friendly_only <= set(at["friendly"]) and not friendly_only & (set(at["neutral"]) | set(at["cold"]))
    # 「聲望 N 起,友善或中立的人多一個『聽聽旁人怎麼說你』;惡名 M 起,中立或冷淡的人多一個『探其口風』」
    praise, dread = topics["renown_praise"], topics["infamy_dread"]
    assert praise["requires"] == {"min_fame": renown.FAME_THRESHOLDS[0]}
    assert dread["requires"] == {"min_infamy": renown.INFAMY_SOCIAL_THRESHOLDS[0]}
    assert "renown_praise" in at["friendly"] and "renown_praise" in at["neutral"] and "renown_praise" not in at["cold"]
    assert "infamy_dread" in at["neutral"] and "infamy_dread" in at["cold"] and "infamy_dread" not in at["friendly"]
    assert "聽聽旁人怎麼說你" in praise["label"] and "探其口風" in dread["label"]
    assert f"聲望 {renown.FAME_THRESHOLDS[0]} 起" in t and f"惡名 {renown.INFAMY_SOCIAL_THRESHOLDS[0]} 起" in t
    assert "聽聽旁人怎麼說你" in t and "探其口風" in t
    # 「敵視、同志相認、被看破吸血鬼身分,都不受聲望左右」
    c = _char(900, 200)
    for base in ("hostile", "comrade", "vampire_seen"):
        assert renown.attitude_shift(c, base) == base


def test_codex_names_every_fame_or_infamy_gated_board_quest():
    """告示板的聲望 / 惡名門檻任務沒達標就被濾掉(玩家看不到),圖鑑是唯一的發現管道 —— 資料裡每個這種任務都得在圖鑑出現。"""
    t = _crime_codex()
    gated = {qid: q for qid, q in gd.quests.items() if q.get("requires_fame") or q.get("requires_infamy")}
    assert len(gated) >= 3, "前提:資料裡有聲望 / 惡名門檻任務(空轉就是守衛失效)"
    for qid, q in gated.items():
        assert q.get("source") == "board", (qid, "非告示板的門檻任務要另想怎麼讓玩家發現")
        thr = q.get("requires_fame") or q.get("requires_infamy")
        short = q["name"].split(":")[0]
        assert f"{thr} 起有『{short}』" in t, (qid, thr, short)
        kind = "聲望" if q.get("requires_fame") else "惡名"
        field = "fame" if kind == "聲望" else "infamy"
        low, high = _char(**{field: thr - 1}), _char(**{field: thr})            # 端到端:差 1 點看不到、到了才出現
        assert qid not in quests.available_quests(low, gd, "board", province="賽羅迪爾", day=0), qid
        assert qid in quests.available_quests(high, gd, "board", province="賽羅迪爾", day=0), qid


def test_codex_virtue_rulers_match_the_real_checks():
    t = _crime_codex()
    # 相對尺:神的祝福 —— 惡名高於聲望才拒(等於仍可)
    assert divines.can_bless(_char(10, 10), "賽羅迪爾") == (True, "")
    assert divines.can_bless(_char(10, 11), "賽羅迪爾") == (False, "infamy")
    # 絕對尺:十字軍聖物 —— 惡名超過上限才違戒(上限本身仍可);吸血鬼 / 狼人詛咒也違戒
    lim = inventory.VIRTUE_INFAMY_LIMIT
    assert not inventory.virtue_violated(_char(0, lim)) and inventory.virtue_violated(_char(0, lim + 1))
    assert f"惡名超過 {lim} 點" in t
    assert "惡名高於聲望" in t and "朝聖" in t and "狼人詛咒" in t
    # 違戒的後果「自動卸下、物品留在背包」(完整行為見 test_relics;這裡只守圖鑑這一句)
    relic = "sword_of_the_crusader"
    assert gd.items[relic].get("requires_virtue")
    c = _char(0, 0)
    inventory.add_item(c, relic, 1)
    assert inventory.equip_weapon(c, gd, relic)
    c.infamy = lim + 1
    evs = divines.update(_state(c), gd)
    assert any(e["kind"] == "relic_shed" and e["reason"] == "infamy" for e in evs)
    assert c.weapon == "fists" and inventory.count_item(c, relic) == 1
    assert "自動卸下、物品留在背包" in t


def test_codex_legacy_score_claim_matches_the_real_scoring():
    t = _crime_codex()
    s0 = legacy.compute(_state(_char(0, 0)), gd)["score"]
    per_fame = (legacy.compute(_state(_char(10, 0)), gd)["score"] - s0) / 10
    assert per_fame == 6 and f"聲望每點算 {int(per_fame)} 分" in t
    assert legacy.compute(_state(_char(0, 500)), gd)["score"] == s0 and "惡名不扣分" in t


def test_codex_no_longer_calls_infamy_lifelong_since_pilgrimage_washes_it():
    """R107 刻意讓朝聖洗得掉惡名;圖鑑原有一句「惡名=終身的身分」與同條目另一句「只有九神朝聖能洗去」互相矛盾。"""
    t = _crime_codex()
    assert "終身" not in t and "朝聖" in t
    assert any(q.get("reward", {}).get("clear_infamy") for q in gd.quests.values())     # 前提:真的有洗惡名的獎勵(端到端見 test_divines)
    c = _char(0, 60)
    assert crime.outlaw_standing(c) == 3
    c.infamy = 0                                                              # 朝聖完成後的狀態
    assert crime.outlaw_standing(c) == 0                                      # 地下身份是由 infamy 衍生,沒有「終身」殘留


# ---------------------------------------------------------------- ⑤ 成就綁稱號階梯
def test_fame_and_infamy_achievements_follow_the_title_ladders():
    by_id = {a["id"]: a for a in gd.achievements}
    famed, legend, ghost = by_id["renown_famed"], by_id["renown_legend"], by_id["underworld_ghost"]
    assert famed["cond"] == {"type": "fame", "amount": renown.FAME_THRESHOLDS[2]} and famed["name"] == renown.RENOWN_TITLES[3]
    assert legend["cond"] == {"type": "fame", "amount": renown.FAME_THRESHOLDS[3]} and legend["name"] == renown.RENOWN_TITLES[4]
    assert ghost["cond"] == {"type": "infamy", "amount": crime.OUTLAW_THRESHOLDS[2]} and ghost["name"] == crime._NOTORIETY_TITLES[3]
    for a in (famed, legend, ghost):                                           # 說明文字的數字與名稱跟條件一致
        assert str(a["cond"]["amount"]) in a["desc"] and a["name"] in a["desc"], a["id"]
    assert {"fame", "infamy"} <= {a["cond"]["type"] for a in achievements._defs(gd)}   # 沒有被「未實作 type」濾掉


def _earned(c):
    return {a["id"] for a in achievements.earned(c, gd)}


def test_fame_and_infamy_achievements_trigger_exactly_at_the_threshold():
    f2, f3, o3 = renown.FAME_THRESHOLDS[2], renown.FAME_THRESHOLDS[3], crime.OUTLAW_THRESHOLDS[2]
    assert not _earned(_char(f2 - 1, 0)) & {"renown_famed", "renown_legend"}
    assert _earned(_char(f2, 0)) & {"renown_famed", "renown_legend"} == {"renown_famed"}
    assert _earned(_char(f3 - 1, 0)) & {"renown_famed", "renown_legend"} == {"renown_famed"}
    assert _earned(_char(f3, 0)) & {"renown_famed", "renown_legend"} == {"renown_famed", "renown_legend"}
    assert "underworld_ghost" not in _earned(_char(0, o3 - 1)) and "underworld_ghost" in _earned(_char(0, o3))
    assert not _earned(_char(0, 0)) & {"renown_famed", "renown_legend", "underworld_ghost"}     # 新角不會一開局就拿


def test_infamy_achievement_is_a_snapshot_like_the_other_state_derived_ones():
    """成就由角色「當前狀態」推導(同 magnate 金幣、soul_collector 魂石):朝聖洗掉惡名後,地下身份連同成就一起放下。
    首達通知只在跨過門檻那一圈響一次(session 暫態集合)。"""
    c = _char(0, 60)
    assert "underworld_ghost" in _earned(c)
    c.infamy = 0
    assert "underworld_ghost" not in _earned(c)
    st = _state(_char(0, 0))
    seen = achievements.seed_seen(st.player, gd)
    st.player.infamy = 50
    assert [e["id"] for e in achievements.update(st, gd, seen)] == ["underworld_ghost"]
    assert achievements.update(st, gd, seen) == []


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("✓ test_renown_visibility")
