"""R231 階段 1b:休息事件發生在休息「中途」(使用者:「休息中途打的不該是完全恢復的英雄」)。

舊行為:`action_rest` 先把整段休息的回復套用完、時間推進完,才擲休息事件 → 營地襲擊打的是睡飽的英雄(今天門口睡 24 小時近乎零風險)。
新行為:休息是一條時間線,事件被擲出(`maybe_event(..., deferred=True)` 只擲不演)→ 排在第 hours // 2 小時 → 先只回復到中點 → 事件 → 活下來再睡完剩下的小時。
(R231 A1 起還有每 8 小時段的紮營襲擊 —— 見 test_camp_r231;這個檔的夾具把 `camp.ambush_chance` 設 0,只測休息事件的中點結算。)
沒有事件 = 與舊版逐位元組同(test_r202_visibility 的「預估 = 實際」守衛照舊)。

守衛:
  1. 事件看到的是半恢復的英雄:狀態 == rest_outcome(起點, hours // 2)(獨立推導)、時間只走了一半;結束時 == rest_outcome(事件後狀態, 剩下的小時)、時間走滿。
  2. 邊界:hours = 1(中點 0 → 事件看到起點狀態)、hours = 2;死亡 → 回 "dead"、不套用剩下的回復、時間只走到中點。
  3. 沒事件(機率 0 / 沒有可選事件):與單次 rest_outcome 逐位元組同、時間走滿、同伴康復只呼叫一次、訊息是舊訊息(沒有「重新躺下」)。
  4. `maybe_event` 契約:deferred=True 只擲「會不會發生、發生哪個」不呈現(回 ("pending", id) / None,run_event 不被呼叫);非 deferred 照舊。
  5. 同伴康復分兩段(t / 24 與 (hours − t) / 24)。
  6. 真事件:休息事件(夜半竊手)走真的 run_event,選單出現時英雄只有半恢復的狀態(紮營襲擊的真戰鬥路徑見 test_camp_r231)。
  7. 突變:回到舊順序(先全回復再擲事件)時 1、6 會紅(進程內 monkeypatch)。
"""
import io

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

from tesrpg import main as M
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState
from tesrpg.systems import camp, events, party

gd = get_gamedata()


def _state(frac=0.4, loc="whiterun"):
    c = build_character(gd, name="休", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    c.location_id = loc
    c.health, c.fatigue, c.magicka = c.max_health * frac, c.max_fatigue * frac, c.max_magicka * frac
    return GameState(player=c, rng=RNG(seed=11), game_mode="adventure")


class _Rig:
    """把 ask_int 固定成 hours、事件機率 / 選擇與 run_event 換成可控的記錄器;離開必還原。"""
    def __init__(self, hours, chance=1.0, eid="thief_in_night", verdict=None, real_event=False, ambush_p=0.0):
        self.hours, self.chance, self.eid, self.verdict, self.real_event = hours, chance, eid, verdict, real_event
        self.ambush_p = ambush_p                       # A1 紮營襲擊的機率(預設 0:這個檔只測休息事件的中點結算)
        self.log, self.messages, self.heals = [], [], []

    def __enter__(self):
        self.saved = (ui.ask_int, ui.message, M.run_event, events.pick_event, dict(events.CONTEXT_CHANCE), party.heal,
                      ui.event_panel, ui.menu, ui.combat_intro, M.run_battle, camp.ambush_chance)
        camp.ambush_chance = lambda *a, **k: self.ambush_p
        ui.ask_int = lambda prompt, default, lo, hi: self.hours
        ui.message = lambda text, *a, **k: self.messages.append(text)
        events.CONTEXT_CHANCE["rest"] = self.chance
        events.pick_event = (lambda *a, **k: self.eid)
        real_heal = party.heal
        party.heal = lambda char, gd_, frac: (self.heals.append(round(frac, 6)), real_heal(char, gd_, frac))[1]
        if not self.real_event:
            def fake_run_event(state, gamedata, eid):
                c = state.player
                self.log.append((c.health, c.fatigue, c.magicka, state.time.absolute_hours()))
                return self.verdict
            M.run_event = fake_run_event
        else:
            ui.event_panel = lambda e: None
            ui.menu = lambda title, options, **k: options[0][0]
            ui.combat_intro = lambda *a, **k: None

            def fake_battle(state, gamedata, foe):
                c = state.player
                self.log.append((c.health, c.fatigue, c.magicka, state.time.absolute_hours(), foe.template_id))
                return "win"
            M.run_battle = fake_battle
        return self

    def __exit__(self, *a):
        (ui.ask_int, ui.message, M.run_event, events.pick_event, saved_chance, party.heal,
         ui.event_panel, ui.menu, ui.combat_intro, M.run_battle, camp.ambush_chance) = self.saved
        events.CONTEXT_CHANCE.clear()
        events.CONTEXT_CHANCE.update(saved_chance)


def _start(st):
    c = st.player
    return (c.fatigue, c.health, c.magicka), st.time.absolute_hours()


def test_the_event_sees_a_half_recovered_hero_and_the_rest_is_finished_afterwards():
    st = _state()
    c = st.player
    snap = _start(st)[0]
    t0 = st.time.absolute_hours()
    expect_mid = M.rest_outcome(c, gd, 12)                                           # 獨立推導:從起點睡 12 小時
    with _Rig(24) as rig:
        assert M.action_rest(st, gd) is None
    health, fatigue, magicka, now = rig.log[0]
    assert (fatigue, health, magicka) == (expect_mid["fatigue"], expect_mid["health"], expect_mid["magicka"])
    assert now == t0 + 12                                                            # 時間只走了一半
    assert health < c.max_health                                                      # 生命只回了一半(睡 12 小時 = +50%);體力 8 小時 / 法力 12 小時就滿,到中點可能已滿
    assert st.time.absolute_hours() == t0 + 24                                       # 睡完全程
    assert any("重新躺下" in m and "12 小時" in m for m in rig.messages) and not any("你休息了 24 小時" in m for m in rig.messages)
    assert (c.fatigue, c.health, c.magicka) >= (expect_mid["fatigue"], expect_mid["health"], expect_mid["magicka"])   # 後半段只增不減(事件 stub 沒動數值)
    assert rig.heals == [round(12 / 24, 6), round(12 / 24, 6)]                       # 同伴康復分兩段
    assert snap != (c.fatigue, c.health, c.magicka)


def test_second_half_recovery_starts_from_whatever_the_event_left():
    """事件把英雄打殘(stub 把生命砍到 10%)→ 後半段從那個數字開始回復,不是從睡飽的數字。"""
    st = _state()
    c = st.player
    with _Rig(24) as rig:
        def hurt(state, gamedata, eid):
            state.player.health = state.player.max_health * 0.10
            rig.log.append(state.time.absolute_hours())
            return None
        M.run_event = hurt
        M.action_rest(st, gd)
    expect = min(c.max_health, c.max_health * 0.10 + c.max_health * 12 / 24)         # 24 小時回滿生命 → 12 小時回 50%
    assert abs(c.health - expect) < 1e-9, (c.health, expect)


def test_boundaries_one_hour_two_hours_and_death():
    st = _state()
    c = st.player
    start = (c.fatigue, c.health, c.magicka)
    t0 = st.time.absolute_hours()
    with _Rig(1) as rig:
        M.action_rest(st, gd)
    assert rig.log[0][:3] == (start[1], start[0], start[2])                          # hours=1:中點 0 → 事件看到起點(記錄順序 health, fatigue, magicka)
    assert rig.log[0][3] == t0 and st.time.absolute_hours() == t0 + 1
    st = _state()
    t0 = st.time.absolute_hours()
    with _Rig(2) as rig:
        M.action_rest(st, gd)
    assert rig.log[0][3] == t0 + 1 and st.time.absolute_hours() == t0 + 2
    st = _state()
    t0 = st.time.absolute_hours()
    hp0 = st.player.health
    with _Rig(24, verdict="dead") as rig:
        assert M.action_rest(st, gd) == "dead"                                       # 死亡:回 dead、不套用剩下的回復
    assert st.time.absolute_hours() == t0 + 12 and not any("重新躺下" in m or "你休息了" in m for m in rig.messages)
    assert st.player.health < st.player.max_health and st.player.health >= hp0       # 只回復到中點


def test_without_an_event_the_rest_is_byte_identical_to_a_single_step():
    for hours in (1, 8, 24):
        st = _state()
        c = st.player
        t0 = st.time.absolute_hours()
        expect = M.rest_outcome(c, gd, hours)
        with _Rig(hours, chance=0.0) as rig:
            M.action_rest(st, gd)
        assert (c.fatigue, c.health, c.magicka) == (expect["fatigue"], expect["health"], expect["magicka"]), hours
        assert st.time.absolute_hours() == t0 + hours and rig.heals == [round(hours / 24, 6)]
        assert any(f"你休息了 {hours} 小時" in m for m in rig.messages) and not any("重新躺下" in m for m in rig.messages)
    st = _state()
    with _Rig(8, chance=1.0, eid=None) as rig:                                       # 擲到事件但沒有可選事件 → 同樣視為沒事件
        M.action_rest(st, gd)
    assert any("你休息了 8 小時" in m for m in rig.messages) and rig.heals == [round(8 / 24, 6)]


def test_maybe_event_deferred_rolls_but_never_runs_and_the_plain_call_is_untouched():
    st = _state()
    ran = []
    real_run, real_pick, saved_chance = M.run_event, events.pick_event, dict(events.CONTEXT_CHANCE)
    try:
        M.run_event = lambda state, gamedata, eid: ran.append(eid) or None
        events.pick_event = lambda *a, **k: "thief_in_night"
        events.CONTEXT_CHANCE["rest"] = 1.0
        assert M.maybe_event(st, gd, "rest", deferred=True) == ("pending", "thief_in_night") and ran == []   # 只擲不演
        events.CONTEXT_CHANCE["rest"] = 0.0
        assert M.maybe_event(st, gd, "rest", deferred=True) is None and ran == []
        events.CONTEXT_CHANCE["rest"] = 1.0
        events.pick_event = lambda *a, **k: None
        assert M.maybe_event(st, gd, "rest", deferred=True) is None and ran == []                       # 擲到但沒有可選事件
        events.pick_event = lambda *a, **k: "thief_in_night"
        assert M.maybe_event(st, gd, "rest") == "fired" and ran == ["thief_in_night"]                     # 非 deferred:照舊直接演
        events.CONTEXT_CHANCE["travel"] = 1.0
        ran.clear()
        assert M.maybe_event(st, gd, "travel") == "fired" and ran == ["thief_in_night"]                   # 其他情境的呼叫端不受影響
    finally:
        M.run_event, events.pick_event = real_run, real_pick
        events.CONTEXT_CHANCE.clear()
        events.CONTEXT_CHANCE.update(saved_chance)


def test_a_real_event_sees_the_half_recovered_hero_not_the_rested_one():
    """走真的 run_event(休息池真實存在的「夜半竊手」):事件選單出現的那一刻(= 事件看到的英雄),只有半恢復的狀態。
    (R231 A1 起 camp_ambush 不再由休息池演,襲擊戰鬥的真流程在 test_camp_r231;這裡守休息中點事件的結算順序。)"""
    st = _state(frac=0.3, loc="frostwind_ruin")
    c = st.player
    t0 = st.time.absolute_hours()
    expect_mid = M.rest_outcome(c, gd, 12)
    seen = []
    with _Rig(24, real_event=True, eid="thief_in_night") as rig:
        menu_stub = ui.menu
        ui.menu = lambda title, options, **k: (seen.append((c.health, c.fatigue, c.magicka, st.time.absolute_hours())),
                                               menu_stub(title, options, **k))[1]
        M.action_rest(st, gd)
    assert len(seen) == 1, seen
    health, fatigue, magicka, now = seen[0]
    assert now == t0 + 12 and (fatigue, health, magicka) == (expect_mid["fatigue"], expect_mid["health"], expect_mid["magicka"])
    assert 0.75 * c.max_health < health < 0.85 * c.max_health, health / c.max_health   # 24 小時回滿生命 → 12 小時只回 50%:起點 30% → 約 80%,絕不是滿血
    assert st.time.absolute_hours() == t0 + 24


def test_the_old_order_would_fail_these_guards():
    """突變:回到舊順序(整段休息先全部回復,才擲事件)→ 第一條與真事件那條必須紅。"""
    real = M.action_rest

    def old_order(state, gamedata):
        char = state.player
        hours = ui.ask_int("", default=8, lo=1, hi=24)
        out = M.rest_outcome(char, gamedata, hours)
        char.fatigue, char.health, char.magicka = out["fatigue"], out["health"], out["magicka"]
        party.heal(char, gamedata, hours / 24)
        state.time.advance(hours)
        return "dead" if M.maybe_event(state, gamedata, "rest") == "dead" else None
    M.action_rest = old_order
    try:
        for guard in (test_the_event_sees_a_half_recovered_hero_and_the_rest_is_finished_afterwards,
                      test_a_real_event_sees_the_half_recovered_hero_not_the_rested_one):
            try:
                guard()
            except AssertionError:
                continue
            raise AssertionError(f"突變存活:{guard.__name__}")
    finally:
        M.action_rest = real
    assert M.action_rest is real


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_rest_midway_r231 OK")
