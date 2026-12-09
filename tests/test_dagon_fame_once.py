"""殺達貢的名聲只發一次(2026-12-09 邏輯怪異第二輪「英雄結局名聲雙發」;修正記錄不編 R 號)。

緣起:死亡之地(`the_deadlands`)的首領就是梅魯尼斯·達貢。清掉它 = 主線 `main_oblivion` 最後階段完成 → 任務報酬名聲 +80
(結算畫面顯示「聲望 +80」);同一刻世界事件 `dagon_banished`(條件:擊殺達貢 ≥ 1)又靜默發了一次名聲 +80 → 同一件事兩筆同額名聲。
決定(使用者 2026-12-09「雙發 2 / 刪事件」,顧問傾向刪任務那筆 —— 使用者拍板刪事件那筆):事件只留「撤旗(光復各城)」與新聞,名聲只由任務報酬發。
英雄結局從 0 起:任務 80 + 兩道湮滅之門封閉事件 25 + 25 + 尾聲「救世之後」40 = 170(原 250)。已領過的舊檔不回收。
守衛:
  A 真流程(任務結算 → 世界事件 → 尾聲):名聲增量逐段 = 80 / 50 / 40,與起始名聲無關
  B 資料:`dagon_banished` 沒有名聲效果但仍撤旗、仍會觸發;main_oblivion 報酬名聲仍是 80
  C 通則:主線(source: main)最後階段的那件事,不得再由世界事件重發名聲(只掃主線 → 不誤傷「討伐任意督軍」之類的重複委託)
  D 突變:把事件的名聲加回去 → A、B、C 會紅
"""
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import quests, stats, worldstate

gd = get_gamedata()
GATES = ("kvatch_gate", "bravil_gate", "dagon_shrine", "the_deadlands")


def _hero_run(fame0):
    c = build_character(gd, name="探", sex="male", race="imperial", birthsign="warrior", class_id="mage")
    for sk in gd.skills:
        c.skills[sk] = 60
    c.world_events_fired.append("kvatch_falls")
    c.fame = fame0
    stats.recompute_max_resources(c, gd, restore_full=True)
    st = GameState(player=c, time=GameTime(), rng=RNG(1), start_time=GameTime())
    quests.accept_quest(c, gd, "main_oblivion")
    for d in GATES:
        quests.record_dungeon_clear(c, d)
    c.kill_counts["mehrunes_dagon"] = 1
    quests.check_completion(c, gd)                                   # 主線結算(任務報酬)
    after_quest = c.fame
    fired = [e["id"] for e in worldstate.update(st, gd)]            # 世界事件
    after_events = c.fame
    quests.accept_quest(c, gd, "epilogue_hero")                      # 尾聲
    for s in gd.quests["epilogue_hero"]["stages"]:
        c.location_id = s["objective"]["location"]
        quests.check_completion(c, gd)
    return after_quest - fame0, after_events - after_quest, c.fame - after_events, fired


# --- A 真流程 -------------------------------------------------------------------------
def test_the_hero_ending_pays_80_then_50_then_40_whatever_the_starting_fame():
    for fame0 in (0, 30, 200):
        quest, events, epilogue, fired = _hero_run(fame0)
        assert (quest, events, epilogue) == (80, 50, 40), (fame0, quest, events, epilogue)
        assert quest + events + epilogue == 170
        assert "dagon_banished" in fired                             # 事件照樣觸發(撤旗 / 新聞不變)


# --- B 資料 ---------------------------------------------------------------------------
def test_the_dagon_event_keeps_its_flips_but_pays_no_fame():
    eff = gd.world_events["dagon_banished"]["effects"]
    assert not any(e["type"] == "fame" for e in eff), eff
    assert [e["loc"] for e in eff if e["type"] == "clear_flip"] == ["bravil", "leyawiin", "kvatch"]
    assert gd.quests["main_oblivion"]["reward"]["fame"] == 80
    assert gd.world_events["dagon_banished"]["trigger"]["milestone"]["kills"] == {"mehrunes_dagon": 1}


# --- C 通則:主線最後一件事不被世界事件重發名聲 ------------------------------------------
def _deeds_of_event(e):
    boss = {d: s["boss"]["enemy"] for d, s in gd.dungeons.items()}
    ms = (e.get("trigger") or {}).get("milestone", {})
    out = {("kill", t) for t in ms.get("kills", {})}
    for d in ms.get("cleared", []):
        out |= {("clear", d), ("kill", boss.get(d))}
    return out


def _final_deeds_of_quest(q):
    boss = {d: s["boss"]["enemy"] for d, s in gd.dungeons.items()}
    last = ((q.get("stages") or [{"objective": q.get("objective")}])[-1].get("objective")) or {}
    if last.get("type") == "kill":
        return {("kill", last.get("creature"))}
    if last.get("type") == "clear_dungeon":
        return {("clear", last["dungeon"]), ("kill", boss.get(last["dungeon"]))}
    return set()


def _double_paid_main_deeds():
    """[(任務, 事件, 共同的事)]:主線任務(source main)報酬發名聲,其最後階段的那件事又被某個也發名聲的世界事件當觸發。"""
    out = []
    for qid, q in gd.quests.items():
        if q.get("source") != "main" or (q.get("reward") or {}).get("fame", 0) <= 0:
            continue
        deeds = _final_deeds_of_quest(q)
        for eid, e in gd.world_events.items():
            if any(x.get("type") == "fame" and x.get("amount", 0) > 0 for x in e.get("effects", [])) and deeds & _deeds_of_event(e):
                out.append((qid, eid, sorted(deeds & _deeds_of_event(e), key=str)))
    return out


def test_no_main_quest_final_deed_is_paid_fame_twice():
    assert _double_paid_main_deeds() == [], _double_paid_main_deeds()
    # 掃描器真的抓得到(用修前的資料形狀驗:把名聲加回事件 → 必須列出 main_oblivion × dagon_banished)
    ev = gd.world_events["dagon_banished"]["effects"]
    ev.append({"type": "fame", "amount": 80})
    try:
        assert any(q == "main_oblivion" and e == "dagon_banished" for q, e, _ in _double_paid_main_deeds())
    finally:
        ev.pop()


# --- D 突變 ---------------------------------------------------------------------------
def test_guards_fail_when_the_duplicate_award_is_put_back():
    ev = gd.world_events["dagon_banished"]["effects"]
    ev.append({"type": "fame", "amount": 80})
    try:
        for probe in (test_the_hero_ending_pays_80_then_50_then_40_whatever_the_starting_fame,
                      test_the_dagon_event_keeps_its_flips_but_pays_no_fame,
                      test_no_main_quest_final_deed_is_paid_fame_twice):
            caught = False
            try:
                probe()
            except AssertionError:
                caught = True
            assert caught, f"突變下 {probe.__name__} 沒有變紅"
    finally:
        ev.pop()


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
