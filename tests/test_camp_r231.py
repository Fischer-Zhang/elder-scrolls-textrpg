"""R231 A1 紮營風險(`systems/camp.py` + `main.action_rest` 時間線 + `events.json` 的 camp_ambush)。

規格(使用者「照建議」:A1、k = 0.5、單隻敵人、第一段較安全):
  ‧ 只有野外與地城門口(= 沒有旅店的地點)不安全;休息每 8 小時一段,機率 = K × 旅行遭遇率 × 旅行同一組規避(坐騎 / 吸血鬼夜視 / 隱形);
  ‧ 在同一處紮營的前 8 個累計小時風險減半(`char.camp_*` 累計制;逐小時累積風險 → 切段與否機率相同,拆成短休鑽不了漏洞);
  ‧ 襲擊發生在各段中點(睡 4 / 12 / 20 小時),只結算已睡時數(半恢復的英雄);活下來繼續睡完;事件 = camp_ambush(在地敵人 @local)。

守衛:
  1. 常數與地點:常數寫死;不安全 ⟺ 沒有旅店(wilderness + dungeon);segments / checkpoint 邊界。
  2. 機率(獨立推導):p8 = K × encounter_chance × 規避(白天 / 夜間 / 坐騎 / 隱形);安頓期 = 1 − (1 − p8)^0.5;切段中立(1 × 8 小時 = 8 小時 = 16 小時兩段)。
  3. 安頓期記帳:換地方 / 超過 24 小時沒紮營 → 重算;`record` 累計;存檔往返與壞值夾限。
  4. action_rest 流程(把機率與事件換成可控的):安全地點永遠不呼叫、與單次 rest_outcome 逐位元組同;不安全地點在 4 / 12 / 20 小時各一襲,
     每襲看到的是該時點的半恢復狀態;死亡中止;與休息事件依時間排序;帶入累計紮營小時;沒事件也記帳。
  5. 真事件:camp_ambush 走真的 run_event(只把戰鬥 stub 成記錄),敵人是在地遭遇(危險度上限 = 地點 + 1、min_level ≤ 角色等級)。
  6. 預覽 = 實擲:休息提示的「約 X% 遭襲」與 camp.ambush_chance 同一個函式;安全地點沒有那一行。
  7. 資料:camp_ambush 留在休息事件池當「權重佔位」(weight 4 = 原值,保住其他休息事件的相對機率)、抽中不演也不多耗擲骰;
     地點類型 = UNSAFE_TYPES、所有 combat 效果都是 @local、文字沒有野狼。
  8. 與 sim_camp 對帳:白天整段的 p8 = sim 的 K × 遭遇率。
  9. 對抗審查後補(R231 A1):玩家軍營駐地安全 / 限時隱形只算到期前的小時 / 長休中途收掉到期的藥水與法術效果 / 襲擊戰鬥多耗的小時算進鐘點與記帳 /
     跨黃昏黎明的鐘點對齊(獨立逐小時推導)/ 預覽用真實時鐘 / 安頓期殘值文字 / `@local` 用遊戲 RNG / 真提示接線 / 超大數字不讓讀檔崩潰 / 事件時點恆 < 休息時數。
"""
import copy
import io
import math

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

import sim_camp as SC
from tesrpg import main as M
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.models.character import Character
from tesrpg.rng import RNG
from tesrpg.state import GameState
from types import SimpleNamespace

from tesrpg.systems import camp, events, party, potion_buff, spellfx, vampirism, warband, world

gd = get_gamedata()
LOCS = gd.world["locations"]


def _loc(kind, danger):
    return next(lid for lid in sorted(LOCS) if LOCS[lid]["type"] == kind and int(LOCS[lid].get("danger", 0)) == danger)


WILD3, DUNGEON5, CITY = _loc("wilderness", 3), _loc("dungeon", 5), _loc("city", 0)


def _char(loc=WILD3, frac=0.4):
    c = build_character(gd, name="營", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    c.location_id = loc
    c.health, c.fatigue, c.magicka = c.max_health * frac, c.max_fatigue * frac, c.max_magicka * frac
    return c


def _state(loc=WILD3, frac=0.4):
    return GameState(player=_char(loc, frac), rng=RNG(seed=5), game_mode="adventure")


# --- 1 常數與地點 ---------------------------------------------------------------
def test_constants_and_the_unsafe_places_are_exactly_the_ones_without_an_inn():
    assert (camp.K_AMBUSH, camp.SEGMENT_HOURS, camp.SETTLE_HOURS, camp.SETTLE_MULT, camp.SETTLE_GAP_HOURS, camp.MAX_P8) == (0.5, 8, 8, 0.5, 24, 0.95)
    assert camp.UNSAFE_TYPES == ("wilderness", "dungeon") and camp.LOCAL_FOE == "@local" and camp.AMBUSH_EVENT == "camp_ambush"
    unsafe = [lid for lid in LOCS if camp.is_unsafe(gd, lid)]
    for lid, loc in LOCS.items():
        has_inn = "inn" in (loc.get("services") or loc.get("actions") or [])
        assert camp.is_unsafe(gd, lid) == (not has_inn), (lid, loc["type"])          # 不安全 ⟺ 沒有旅店(= 野外與地城門口)
    no_inn = [lid for lid, loc in LOCS.items() if "inn" not in (loc.get("services") or loc.get("actions") or [])]
    assert unsafe == no_inn and len(unsafe) > 100 and not camp.is_unsafe(gd, CITY)    # 數量不寫死(世界擴充會變),只鎖等價與「不是空集合」


def test_segments_and_checkpoints():
    assert camp.segments(1) == [(0, 1)] and camp.segments(8) == [(0, 8)] and camp.segments(9) == [(0, 8), (8, 1)]
    assert camp.segments(24) == [(0, 8), (8, 8), (16, 8)] and camp.segments(20) == [(0, 8), (8, 8), (16, 4)]
    assert [camp.checkpoint(s) for s in camp.segments(24)] == [4, 12, 20]                # sim_camp 量測的三個時點
    assert [camp.checkpoint(s) for s in camp.segments(9)] == [4, 8] and camp.checkpoint((0, 1)) == 0 and camp.checkpoint((16, 4)) == 18
    for h in range(1, 25):
        segs = camp.segments(h)
        assert sum(n for _o, n in segs) == h and all(0 < n <= 8 for _o, n in segs) and [o for o, _n in segs] == list(range(0, h, 8))
        assert all(camp.checkpoint(s) < h for s in segs)                                  # 襲擊時點永遠在休息結束之前


# --- 2 機率(獨立推導)-----------------------------------------------------------
def test_p8_is_k_times_the_travel_encounter_chance_times_the_same_evasion_as_travel():
    c = _char(WILD3)
    for hour in (3, 12, 23):                                                              # 夜間 +0.10 由遭遇率本身帶
        enc = min(0.85, 3 * 0.18 + (0.10 if hour < 6 or hour >= 21 else 0.0))
        assert abs(camp.p8(c, gd, hour) - 0.5 * enc) < 1e-12, hour
    c.active_mount = "courser"                                                            # 獵馬 encounter_evade 0.35
    assert abs(camp.p8(c, gd, 12) - 0.5 * 0.54 * (1 - 0.35)) < 1e-12
    c.spell_effects = [{"kind": "invisibility", "magnitude": 1.0, "expires_at": 10 ** 9}]  # 隱形 ×0.4
    assert abs(camp.p8(c, gd, 12) - 0.5 * 0.54 * (1 - 0.35) * 0.4) < 1e-12
    v = _char(WILD3)
    v.is_vampire, v.vampire_stage = True, 2                                               # 吸血鬼夜視:只在夜間、隨階級,上限 0.5
    from tesrpg.systems import vampirism
    assert abs(camp.p8(v, gd, 12) - 0.5 * 0.54) < 1e-12
    assert abs(camp.p8(v, gd, 23) - 0.5 * 0.64 * (1 - vampirism.night_evade(v, type("T", (), {"hour": 23})()))) < 1e-12
    safe = _char(CITY)
    assert camp.p8(safe, gd, 12) == 0.0                                                   # 危險度 0:零
    deadly = _char(DUNGEON5)
    assert camp.p8(deadly, gd, 12) <= camp.MAX_P8


def test_ambush_chance_settle_window_and_split_neutrality():
    c = _char(WILD3)
    day = 24 * 100 + 9                                                                    # 這一天 9 點起 8 小時全在白天 → p8 恆為 0.27
    p = 0.5 * 0.54
    assert abs(camp.ambush_chance(c, gd, day, 0, 8, used0=8) - p) < 1e-12                 # 無安頓期:8 小時 = p8
    assert abs(camp.ambush_chance(c, gd, day, 0, 8, used0=0) - (1 - (1 - p) ** 0.5)) < 1e-12   # 安頓期:風險減半 = 1 − (1 − p)^0.5
    assert camp.ambush_chance(c, gd, day, 0, 8, used0=0) < p
    assert abs(camp.ambush_chance(c, gd, day, 0, 8, used0=4) - (1 - (1 - p) ** (0.5 * 0.5 + 0.5))) < 1e-12   # 前 4 小時在安頓期
    assert camp.ambush_chance(c, gd, day, 0, 0, used0=0) == 0.0
    # 切段中立:一段 16 小時 = 兩段 8 小時 = 十六段 1 小時(同一個起點、同一個累計)
    for used0 in (0, 5, 8):
        whole = camp.ambush_chance(c, gd, day, 0, 16, used0)
        two = 1 - (1 - camp.ambush_chance(c, gd, day, 0, 8, used0)) * (1 - camp.ambush_chance(c, gd, day, 8, 8, used0))
        sixteen = 1 - math.prod(1 - camp.ambush_chance(c, gd, day, i, 1, used0) for i in range(16))
        assert abs(whole - two) < 1e-12 and abs(whole - sixteen) < 1e-12, used0
    assert camp.ambush_chance(_char(CITY), gd, day, 0, 24, 0) == 0.0                      # 安全地點(危險度 0)沒有風險


def test_night_hours_are_riskier_than_day_hours():
    c = _char(WILD3)
    night, day = 24 * 100 + 22, 24 * 100 + 10
    assert camp.ambush_chance(c, gd, night, 0, 8, 8) > camp.ambush_chance(c, gd, day, 0, 8, 8)


# --- 3 安頓期記帳 -----------------------------------------------------------------
def test_settle_counter_resets_on_moving_or_a_long_gap_and_accumulates_otherwise():
    c = _char(WILD3)
    assert camp.settle_used(c, WILD3, 1000) == 0
    camp.record(c, WILD3, 1000, 5)
    assert (c.camp_loc, c.camp_hours, c.camp_last) == (WILD3, 5, 1005)
    assert camp.settle_used(c, WILD3, 1005) == 5 and camp.settle_used(c, WILD3, 1005 + 24) == 5      # 剛好 24 小時:還算
    assert camp.settle_used(c, WILD3, 1005 + 25) == 0 and camp.settle_used(c, DUNGEON5, 1005) == 0    # 超過 24 小時 / 換地方
    camp.record(c, WILD3, 1010, 4)                                                         # 累計
    assert (c.camp_hours, c.camp_last) == (9, 1014)
    camp.record(c, DUNGEON5, 1014, 3)                                                      # 換地方 → 重算
    assert (c.camp_loc, c.camp_hours, c.camp_last) == (DUNGEON5, 3, 1017)
    camp.record(c, DUNGEON5, 1017 + 30, 2)                                                 # 隔太久 → 重算
    assert (c.camp_hours, c.camp_last) == (2, 1049)
    camp.record(c, DUNGEON5, 1049, 5000)
    assert c.camp_hours == 1000                                                            # 有上限(不會無限長大)
    edge = _char(WILD3)
    camp.record(edge, WILD3, 100, 5)                                                       # 上次結束於 105
    camp.record(edge, WILD3, 105 + 24, 3)                                                  # 剛好隔 24 小時:累計(與 settle_used 同一條邊界)
    assert (edge.camp_hours, edge.camp_last) == (8, 132)
    camp.record(edge, WILD3, 132 + 25, 2)                                                  # 隔 25 小時:重算
    assert (edge.camp_hours, edge.camp_last) == (2, 159)


def test_camp_fields_round_trip_and_bad_values_are_clamped_on_load():
    c = _char()
    camp.record(c, WILD3, 2000, 7)
    d = c.to_dict()
    again = Character.from_dict(dict(d))
    assert (again.camp_loc, again.camp_hours, again.camp_last) == (WILD3, 7, 2007)
    for bad in ({"camp_loc": 5, "camp_hours": -3, "camp_last": "x"}, {"camp_loc": None, "camp_hours": True, "camp_last": float("nan")},
                {"camp_loc": ["a"], "camp_hours": [1], "camp_last": -1}):
        e = dict(d)
        e.update(bad)
        loaded = Character.from_dict(e)
        assert (loaded.camp_loc, loaded.camp_hours, loaded.camp_last) == ("", 0, 0), bad
    old = dict(d)
    for k in ("camp_loc", "camp_hours", "camp_last"):
        old.pop(k)
    assert (Character.from_dict(old).camp_loc, Character.from_dict(old).camp_hours) == ("", 0)    # 舊檔缺欄 = 沒有記錄


# --- 4 action_rest 流程 ------------------------------------------------------------
class _Rig:
    """ask_int 固定成 hours、機率 / 休息事件 / run_event 換成可控的記錄器;離開必還原。"""
    def __init__(self, hours, p=1.0, rest_event=None, verdict=None, real_event=False, battle_hours=0):
        self.hours, self.p, self.rest_event, self.verdict, self.real_event = hours, p, rest_event, verdict, real_event
        self.battle_hours = battle_hours               # 戰鬥 stub 自己推進的小時(真 run_battle 結尾恆 +1 小時)
        self.log, self.calls, self.messages, self.strength = [], [], [], []

    def __enter__(self):
        self.saved = (ui.ask_int, ui.message, M.run_event, events.pick_event, dict(events.CONTEXT_CHANCE), camp.ambush_chance,
                      ui.event_panel, ui.menu, ui.combat_intro, M.run_battle, M.rest_prompt)
        M.rest_prompt = lambda char, gamedata, now=None: "休息幾小時?"        # 提示會呼叫一次 camp.risk_line(→ ambush_chance);提示本身另有測試(第 6 條),這裡不讓它混進呼叫記錄
        ui.ask_int = lambda prompt, default, lo, hi: self.hours
        ui.message = lambda text, *a, **k: self.messages.append(text)

        def fake_p(char, gamedata, t0, offset, length, used0):
            self.calls.append((t0, offset, length, used0))
            return self.p[len(self.calls) - 1] if isinstance(self.p, (list, tuple)) else self.p
        camp.ambush_chance = fake_p
        events.CONTEXT_CHANCE["rest"] = 1.0 if self.rest_event else 0.0
        events.pick_event = lambda *a, **k: self.rest_event
        if not self.real_event:
            def fake_run_event(state, gamedata, eid):
                c = state.player
                self.log.append((eid, c.health, c.fatigue, c.magicka, state.time.absolute_hours()))
                return self.verdict(len(self.log)) if callable(self.verdict) else self.verdict
            M.run_event = fake_run_event
        else:
            ui.event_panel = lambda e: None
            ui.menu = lambda title, options, **k: options[0][0]
            ui.combat_intro = lambda *a, **k: None

            def fake_battle(state, gamedata, foe):
                c = state.player
                self.log.append((foe.template_id, c.health, c.fatigue, c.magicka, state.time.absolute_hours()))
                self.strength.append(c.attr("strength"))
                if self.battle_hours:
                    state.time.advance(self.battle_hours)
                return "win"
            M.run_battle = fake_battle
        return self

    def __exit__(self, *a):
        (ui.ask_int, ui.message, M.run_event, events.pick_event, saved, camp.ambush_chance,
         ui.event_panel, ui.menu, ui.combat_intro, M.run_battle, M.rest_prompt) = self.saved
        events.CONTEXT_CHANCE.clear()
        events.CONTEXT_CHANCE.update(saved)


def test_a_safe_place_never_checks_for_ambushes_and_rests_in_one_byte_identical_step():
    for hours in (1, 8, 24):
        st = _state(CITY)
        c = st.player
        t0 = st.time.absolute_hours()
        expect = M.rest_outcome(c, gd, hours)
        with _Rig(hours, p=1.0) as rig:
            assert M.action_rest(st, gd) is None
        assert rig.calls == [] and rig.log == [], hours                                    # 根本不問機率,也沒有事件
        assert (c.fatigue, c.health, c.magicka) == (expect["fatigue"], expect["health"], expect["magicka"])
        assert st.time.absolute_hours() == t0 + hours and (c.camp_loc, c.camp_hours, c.camp_last) == ("", 0, 0)


def test_unsafe_rest_ambushes_at_4_12_20_hours_each_against_the_half_recovered_hero():
    st = _state(WILD3, frac=0.3)
    c = st.player
    t0 = st.time.absolute_hours()
    c0 = copy.deepcopy(c)                                                                  # 起點備份,用來獨立推導「一路睡到各時點」的數值
    with _Rig(24, p=1.0) as rig:
        assert M.action_rest(st, gd) is None
    assert [e[0] for e in rig.log] == ["camp_ambush"] * 3 and [e[4] for e in rig.log] == [t0 + 4, t0 + 12, t0 + 20]
    cur, slept = c0, 0
    for (eid, health, fatigue, magicka, now) in rig.log:                                   # 獨立推導:stub 不改數值 → 就是從上一個時點接著睡
        out = M.rest_outcome(cur, gd, (now - t0) - slept)
        cur.fatigue, cur.health, cur.magicka = out["fatigue"], out["health"], out["magicka"]
        slept = now - t0
        assert (fatigue, health, magicka) == (cur.fatigue, cur.health, cur.magicka), (now - t0)
    hp = [e[1] for e in rig.log]
    assert hp[0] < hp[1] < hp[2] <= c.max_health                                           # 越晚遭襲越接近滿血(1b 的原則:半恢復的英雄)
    assert abs(hp[0] - (c0.max_health * 0.3 + c0.max_health * 4 / 24)) < 1e-9             # 第一襲:起點 30% + 睡 4 小時
    assert st.time.absolute_hours() == t0 + 24 and rig.calls == [(t0, 0, 8, 0), (t0, 8, 8, 0), (t0, 16, 8, 0)]
    assert any("重新躺下" in m for m in rig.messages)
    assert (c.camp_loc, c.camp_hours, c.camp_last) == (WILD3, 24, t0 + 24)                # 記帳


def test_a_quiet_night_rests_in_one_step_and_still_records_the_camp():
    st = _state(WILD3)
    c = st.player
    t0 = st.time.absolute_hours()
    expect = M.rest_outcome(c, gd, 24)
    with _Rig(24, p=0.0) as rig:
        M.action_rest(st, gd)
    assert len(rig.calls) == 3 and rig.log == []                                           # 三段都擲了、都平安
    assert (c.fatigue, c.health, c.magicka) == (expect["fatigue"], expect["health"], expect["magicka"])   # 沒有襲擊 = 一次睡完(逐位元組同)
    assert any("你休息了 24 小時" in m for m in rig.messages) and not any("重新躺下" in m for m in rig.messages)
    assert (c.camp_loc, c.camp_hours, c.camp_last) == (WILD3, 24, t0 + 24)


def test_death_in_an_ambush_stops_the_rest_and_one_hour_rests_get_checked_at_the_start():
    st = _state(WILD3)
    t0 = st.time.absolute_hours()
    with _Rig(24, p=1.0, verdict="dead") as rig:
        assert M.action_rest(st, gd) == "dead"
    assert len(rig.log) == 1 and st.time.absolute_hours() == t0 + 4                        # 第一襲就死:只睡了 4 小時
    assert not any("你休息了" in m or "重新躺下" in m for m in rig.messages) and st.player.camp_hours == 0
    st = _state(WILD3)
    t0 = st.time.absolute_hours()
    h0 = st.player.health
    with _Rig(1, p=1.0) as rig:
        M.action_rest(st, gd)
    assert len(rig.log) == 1 and rig.log[0][1] == h0 and rig.log[0][4] == t0 and st.time.absolute_hours() == t0 + 1   # 1 小時:中點 0 → 起點狀態遭襲


def test_the_settle_hours_already_camped_are_fed_into_every_segment_check():
    st = _state(WILD3)
    c = st.player
    t0 = st.time.absolute_hours()
    c.camp_loc, c.camp_hours, c.camp_last = WILD3, 5, t0 - 2
    with _Rig(24, p=0.0) as rig:
        M.action_rest(st, gd)
    assert rig.calls == [(t0, 0, 8, 5), (t0, 8, 8, 5), (t0, 16, 8, 5)]
    assert (c.camp_hours, c.camp_last) == (29, t0 + 24)
    st = _state(WILD3)
    c = st.player
    t0 = st.time.absolute_hours()
    c.camp_loc, c.camp_hours, c.camp_last = WILD3, 5, t0 - 40                              # 隔太久 → 重算
    with _Rig(8, p=0.0) as rig:
        M.action_rest(st, gd)
    assert rig.calls == [(t0, 0, 8, 0)] and (c.camp_hours, c.camp_last) == (8, t0 + 8)


def test_ambushes_and_the_rest_event_are_ordered_on_one_timeline():
    st = _state(WILD3)
    t0 = st.time.absolute_hours()
    with _Rig(24, p=1.0, rest_event="thief_in_night") as rig:
        M.action_rest(st, gd)
    assert [(e[0], e[4] - t0) for e in rig.log] == [("camp_ambush", 4), ("camp_ambush", 12), ("thief_in_night", 12), ("camp_ambush", 20)]
    st = _state(WILD3)
    t0 = st.time.absolute_hours()
    with _Rig(24, p=[0.0, 1.0, 0.0], rest_event="thief_in_night") as rig:                 # 只有中間那段遭襲
        M.action_rest(st, gd)
    assert [(e[0], e[4] - t0) for e in rig.log] == [("camp_ambush", 12), ("thief_in_night", 12)]


# --- 5 真事件 ---------------------------------------------------------------------
def test_the_real_camp_ambush_event_spawns_a_local_creature_and_fights_the_half_recovered_hero():
    st = _state(DUNGEON5, frac=0.3)
    c = st.player
    c.level = 12
    t0 = st.time.absolute_hours()
    loc = LOCS[DUNGEON5]
    with _Rig(24, p=[1.0, 0.0, 0.0], real_event=True) as rig:
        M.action_rest(st, gd)
    foe, health, fatigue, magicka, now = rig.log[0]
    assert len(rig.log) == 1 and now == t0 + 4
    assert foe in gd.bestiary and gd.bestiary[foe]["danger"] <= int(loc["danger"]) + 1 and gd.bestiary[foe].get("min_level", 1) <= c.level
    assert not gd.bestiary[foe].get("biomes") or loc["biome"] in gd.bestiary[foe]["biomes"]            # 在地生態(同旅行)
    assert health < c.max_health * 0.5                                                      # 起點 30% + 睡 4 小時 = 約 47%:不是睡飽的
    assert abs(health - (c.max_health * 0.3 + c.max_health * 4 / 24)) < 1e-9


def test_local_ambusher_asks_for_the_same_creature_pool_as_travel():
    """在地敵人 = `combat.random_encounter(角色等級, 上限 = 地點危險度 + 1, 地點生態)`,與 world.travel 同一組參數(用 spy 鎖死參數)。"""
    seen = []
    real = camp.combat.random_encounter
    camp.combat.random_encounter = lambda gamedata, level, rng, max_danger=None, biome=None: seen.append((level, max_danger, biome)) or "FOE"
    try:
        for lid in (WILD3, DUNGEON5):
            st = _state(lid)
            st.player.level = 17
            assert camp.local_ambusher(gd, st, st.rng) == "FOE"
    finally:
        camp.combat.random_encounter = real
    assert camp.combat.random_encounter is real
    assert seen == [(17, int(LOCS[WILD3]["danger"]) + 1, LOCS[WILD3]["biome"]), (17, int(LOCS[DUNGEON5]["danger"]) + 1, LOCS[DUNGEON5]["biome"])]


# --- 6 預覽 = 實擲 -----------------------------------------------------------------
def test_the_rest_prompt_shows_the_same_risk_the_roll_uses():
    st = _state(WILD3)
    c = st.player
    now = st.time.absolute_hours()
    text = M.rest_prompt(c, gd, now)
    p, settle = camp.risk_line(c, gd, now)
    assert p == camp.ambush_chance(c, gd, now, 0, 8, 0) and settle == 8
    assert f"約 {ui.pct(p)}% 遭襲" in text and "安頓期還剩 8 小時" in text and "沒有旅店" in text
    assert "\n" not in text and "　⚠ 此地沒有旅店" in text                                    # 網頁提示標題會把換行折成空白 → 明確用全形空格分隔
    camp.record(c, WILD3, now, 8)
    text2 = M.rest_prompt(c, gd, now + 8)
    assert "安頓期" not in text2 and camp.risk_line(c, gd, now + 8)[1] == 0                 # 累計滿 8 小時 → 沒有安頓期
    safe = M.rest_prompt(_char(CITY), gd, now)
    assert "遭襲" not in safe and safe == M.rest_prompt(_char(CITY), gd)                    # 安全地點沒有那一行;不給 now 也一樣(舊呼叫端不變)
    assert camp.risk_line(_char(CITY), gd, now) is None


# --- 7 資料 -----------------------------------------------------------------------
def test_camp_ambush_data_is_a_rest_pool_weight_holder_with_local_foes():
    e = gd.events["camp_ambush"]
    assert e["trigger"]["contexts"] == ["rest"] and tuple(e["trigger"]["location_types"]) == camp.UNSAFE_TYPES
    assert e["weight"] == 4                                                                  # 權重佔位 = HEAD 原值:改它就改了其他休息事件的相對機率
    blob, foes = [], []

    def walk(o):
        if isinstance(o, dict):
            if o.get("type") == "combat":
                foes.append(o["creature"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str):
            blob.append(o)
    walk(e)
    assert foes and set(foes) == {camp.LOCAL_FOE} and len(e["options"]) == 5, (foes, len(e["options"]))
    assert not any("野狼" in t or "wolf" in t for t in blob), "文字不得再寫死野狼(敵人是在地遭遇)"
    for ctx in ("travel", "explore", "arrive"):                                             # 不會混進其他情境的隨機事件池
        assert all("camp_ambush" not in events.eligible_events(GameState(player=_char(lid), rng=RNG(1)), gd, ctx) for lid in (WILD3, DUNGEON5))
    for lid in (WILD3, DUNGEON5):                                                           # 休息池:不安全地點有佔位,城市沒有
        assert "camp_ambush" in events.eligible_events(GameState(player=_char(lid), rng=RNG(1)), gd, "rest")
    assert "camp_ambush" not in events.eligible_events(GameState(player=_char(CITY), rng=RNG(1)), gd, "rest")


class _ScriptedRng:
    """chance 永遠 True、roll 回傳指定值;數抽取次數(maybe_event 只該抽「會不會發生」與「選哪個」兩次)。"""
    def __init__(self, r):
        self.r, self.draws = r, 0

    def chance(self, p):
        self.draws += 1
        return True

    def roll(self, lo, hi):
        self.draws += 1
        return self.r


def test_picking_the_weight_holder_in_the_rest_pool_runs_nothing_and_costs_no_extra_draw():
    """A1 把襲擊移到 action_rest 的時間線後,camp_ambush 只剩「權重佔位」:抽中不演(deferred 與否都是),擲骰次數與抽中其他事件相同;
    其他事件照抽 —— 休息池每個事件的相對機率與 A1 之前逐一相同(夜半竊手不會因為襲擊搬走而翻倍)。"""
    st = _state(WILD3)
    pool = events.eligible_events(st, gd, "rest")
    weights = [gd.events[eid].get("weight", 1) for eid in pool]
    assert "camp_ambush" in pool and len(pool) >= 2
    acc, ran = 0.0, []
    real_run = M.run_event
    M.run_event = lambda state, gamedata, eid: ran.append(eid) or None
    try:
        for eid, w in zip(pool, weights):
            acc += w
            r = acc - w / 2                                                                   # 落在這個事件的權重區間正中
            st.rng = _ScriptedRng(r)
            got = M.maybe_event(st, gd, "rest", deferred=True)
            assert got == (None if eid == "camp_ambush" else ("pending", eid)), eid
            assert st.rng.draws == 2, (eid, st.rng.draws)
            st.rng = _ScriptedRng(r)
            got = M.maybe_event(st, gd, "rest")
            assert got == (None if eid == "camp_ambush" else "fired"), eid
    finally:
        M.run_event = real_run
    assert M.run_event is real_run and "camp_ambush" not in ran and sorted(ran) == sorted(e for e in pool if e != "camp_ambush")


# --- 8 與 sim_camp 對帳 -------------------------------------------------------------
def test_sim_camp_assumptions_match_the_real_formula():
    c = _char(DUNGEON5)
    d = int(LOCS[DUNGEON5]["danger"])
    assert SC.SLEEP_MID == tuple(camp.checkpoint(s) for s in camp.segments(24)) == (4, 12, 20)
    assert abs(camp.p8(c, gd, SC.HOUR) - 0.5 * world.encounter_chance(d, SC.HOUR)) < 1e-12 and 0.5 in SC.K_VALUES   # sim 的 A1 每段機率 = K × 遭遇率
    day = 24 * 50 + 9
    assert abs(camp.ambush_chance(c, gd, day, 0, 8, 8) - 0.5 * world.encounter_chance(d, 12)) < 1e-12                # 整段白天:一段 = p8


# --- 9 對抗審查後補 ----------------------------------------------------------------
def _hazard_p(c, start, offset, length, used0, invisible_until=None):
    """獨立推導一段的遭襲機率:逐小時 hazard(K × 旅行遭遇率 × 規避;限時隱形只算到期前;累計紮營小時 < 8 內減半)。"""
    h = 0.0
    for i in range(length):
        at = start + offset + i
        enc = world.encounter_chance(int(LOCS[c.location_id]["danger"]), at % 24)
        night = vampirism.night_evade(c, SimpleNamespace(hour=at % 24))
        inv = 0.4 if (invisible_until is not None and at < invisible_until) else 1.0
        p = 0.5 * enc * (1 - night) * inv
        h += -math.log(1 - p) / 8 * (0.5 if used0 + offset + i < 8 else 1.0)
    return 1 - math.exp(-h)


def test_hour_by_hour_clock_alignment_across_dusk_and_dawn_matches_an_independent_derivation():
    """每個測試窗橫跨 06 / 21 點的不同相位:鐘點若平移一小時(含吸血鬼夜視用的那個鐘點)就對不上獨立推導。"""
    plain = _char(WILD3)
    vamp = _char(WILD3)
    vamp.is_vampire, vamp.vampire_stage = True, 3
    for who in (plain, vamp):
        for start_hour in (0, 4, 5, 6, 17, 18, 20, 21, 22):
            t0 = 24 * 200 + start_hour
            for off, ln, used0 in ((0, 8, 0), (0, 8, 8), (8, 8, 3), (16, 8, 8), (3, 5, 6), (0, 1, 0), (0, 24, 2)):
                got = camp.ambush_chance(who, gd, t0, off, ln, used0)
                want = _hazard_p(who, t0, off, ln, used0)
                assert abs(got - want) < 1e-12, (who is vamp, start_hour, off, ln, used0, got, want)


def test_the_preview_reads_the_real_clock_not_an_offset_one():
    c = _char(WILD3)
    for hour in (20, 21, 5):
        now = 24 * 300 + hour
        p, settle = camp.risk_line(c, gd, now)
        assert abs(p - _hazard_p(c, now, 0, 8, 0)) < 1e-12 and settle == 8, hour
        assert f"約 {ui.pct(p)}% 遭襲" in M.rest_prompt(c, gd, now)


def test_settle_hours_left_and_the_prompt_text_at_partial_and_overfull_counters():
    c = _char(WILD3)
    now = 24 * 400 + 9
    for used, left in ((0, 8), (3, 5), (5, 3), (7, 1), (8, 0), (24, 0), (1000, 0)):
        c.camp_loc, c.camp_hours, c.camp_last = WILD3, used, now - 1
        p, settle = camp.risk_line(c, gd, now)
        assert settle == left and abs(p - _hazard_p(c, now, 0, 8, used)) < 1e-12, (used, settle)
        text = M.rest_prompt(c, gd, now)
        assert (f"安頓期還剩 {left} 小時" in text) == (left > 0), (used, text[-30:])


def test_the_players_own_army_camp_is_safe_ground_like_the_garrisoned_dungeon_precedent():
    c = _char(WILD3)
    now = 24 * 500 + 9
    assert camp.is_unsafe(gd, WILD3, c) and camp.risk_line(c, gd, now) is not None
    warband.make_camp(c, WILD3)                                                           # 真 API:整軍經武 → 在此建立營地
    assert c.camp == WILD3
    assert not camp.is_unsafe(gd, WILD3, c) and camp.is_unsafe(gd, WILD3)                 # 不給 char = 純型別規則
    assert camp.risk_line(c, gd, now) is None and "遭襲" not in M.rest_prompt(c, gd, now)
    elsewhere = _char(DUNGEON5)
    elsewhere.camp = WILD3
    assert camp.is_unsafe(gd, DUNGEON5, elsewhere)                                        # 軍營在別處:這裡照舊不安全
    st = GameState(player=c, rng=RNG(seed=5), game_mode="adventure")
    with _Rig(24, p=1.0) as rig:
        M.action_rest(st, gd)
    assert rig.calls == [] and rig.log == [] and (c.camp_loc, c.camp_hours, c.camp_last) == ("", 0, 0)   # 不擲襲擊、不記帳


def test_a_short_invisibility_only_covers_the_hours_before_it_expires():
    t0 = 24 * 100 + 9
    c = _char(WILD3)
    c.spell_effects = [{"kind": "invisibility", "magnitude": 1.0, "expires_at": t0 + 3}]
    plain = _char(WILD3)
    always = _char(WILD3)
    always.spell_effects = [{"kind": "invisibility", "magnitude": 1.0, "expires_at": t0 + 99}]
    seg1 = camp.ambush_chance(c, gd, t0, 0, 8, 8)
    assert abs(seg1 - _hazard_p(c, t0, 0, 8, 8, invisible_until=t0 + 3)) < 1e-12
    assert camp.ambush_chance(always, gd, t0, 0, 8, 8) < seg1 < camp.ambush_chance(plain, gd, t0, 0, 8, 8)
    for off in (8, 16):                                                                   # 到期後的各段 = 沒有隱形
        assert abs(camp.ambush_chance(c, gd, t0, off, 8, 8) - camp.ambush_chance(plain, gd, t0, off, 8, 8)) < 1e-12, off
    whole = camp.ambush_chance(c, gd, t0, 0, 24, 8)                                       # 切段中立對限時隱形也成立
    parts = 1 - ((1 - camp.ambush_chance(c, gd, t0, 0, 5, 8)) * (1 - camp.ambush_chance(c, gd, t0, 5, 11, 8))
                 * (1 - camp.ambush_chance(c, gd, t0, 16, 8, 8)))
    assert abs(whole - parts) < 1e-12
    assert spellfx.is_invisible(c) and spellfx.is_invisible(c, t0 + 2)                    # spellfx 的讀取:at 之前有效、之後無效;不給 at = 原行為
    assert not spellfx.is_invisible(c, t0 + 3) and not spellfx.is_invisible(c, t0 + 50)
    assert spellfx.invis_encounter_factor(c) == spellfx.INVIS_ENCOUNTER_FACTOR and spellfx.invis_encounter_factor(c, t0 + 3) == 1.0


def test_a_long_unsafe_rest_collects_expired_buffs_so_ambush_fights_do_not_see_them():
    st = _state(WILD3)
    c = st.player
    t0 = st.time.absolute_hours()
    base = c.attr("strength")
    potion_buff.apply_buff(c, st, gd, "fortify_attribute", "strength", 30, 1)             # 1 小時的藥
    assert c.attr("strength") == base + 30
    c.spell_effects = [{"kind": "invisibility", "magnitude": 1.0, "expires_at": t0 + 3}]
    with _Rig(24, p=1.0, real_event=True) as rig:
        M.action_rest(st, gd)
    assert rig.strength == [base, base, base], rig.strength                               # 三場襲擊戰(+4 / +13 / +22 小時):藥力早已散去
    assert not c.potion_buffs and not spellfx.is_invisible(c) and c.attr("strength") == base
    assert sum("藥力散去" in m for m in rig.messages) == 1 and sum("法術的餘韻散去" in m for m in rig.messages) == 1
    # 安全地點:休息不另做到期處理(與舊版逐位元組同,到期留給下一圈迴圈頂端)
    st = _state(CITY)
    c = st.player
    t0 = st.time.absolute_hours()
    potion_buff.apply_buff(c, st, gd, "fortify_attribute", "strength", 30, 1)
    c.spell_effects = [{"kind": "invisibility", "magnitude": 1.0, "expires_at": t0 + 3}]
    with _Rig(24, p=1.0) as rig:
        M.action_rest(st, gd)
    assert c.potion_buffs and spellfx.is_invisible(c) and not any("藥力散去" in m for m in rig.messages)


def test_the_loop_top_and_the_rest_timeline_share_one_expiry_helper():
    import inspect
    src = inspect.getsource(M.game_loop)
    assert "_expire_timed_effects(state, gamedata)" in src
    assert "你體內方才的增益逐漸消退" not in src and "你身上的幻術/變換效果消退了" not in src                      # 訊息全文只在 helper 裡(沒有被重新內聯)
    st = _state(CITY)
    c = st.player
    t0 = st.time.absolute_hours()
    potion_buff.apply_buff(c, st, gd, "fortify_attribute", "strength", 30, 1)
    c.spell_effects = [{"kind": "invisibility", "magnitude": 1.0, "expires_at": t0 + 1}]
    msgs = []
    saved = ui.message
    ui.message = lambda text, *a, **k: msgs.append(text)
    try:
        st.time.advance(5)
        M._expire_timed_effects(st, gd)
    finally:
        ui.message = saved
    assert [m[:4] for m in msgs] == ["藥力散去", "法術的餘"] and not c.potion_buffs and not c.spell_effects      # 同一順序:藥水 → 法術


def test_ambush_battles_cost_real_hours_and_later_checks_and_the_record_follow_the_real_clock():
    st = _state(WILD3)
    c = st.player
    t0 = st.time.absolute_hours()
    with _Rig(24, p=1.0, real_event=True, battle_hours=1) as rig:
        M.action_rest(st, gd)
    assert len(rig.log) == 3
    assert rig.calls == [(t0, 0, 8, 0), (t0 + 1, 8, 8, 0), (t0 + 2, 16, 8, 0)]            # 第 k 段的鐘點平移「先前 k − 1 場戰鬥」耗掉的小時
    assert st.time.absolute_hours() == t0 + 27                                            # 24 小時睡眠 + 3 場戰鬥各 1 小時
    assert (c.camp_hours, c.camp_last) == (24, t0 + 27)                                   # 累計「睡了幾小時」;結束時刻 = 真實時鐘
    st = _state(WILD3)
    t0 = st.time.absolute_hours()
    with _Rig(24, p=0.0, real_event=True, battle_hours=1) as rig:                         # 沒有襲擊:舊口徑(結束 = t0 + hours)
        M.action_rest(st, gd)
    assert rig.calls == [(t0, 0, 8, 0), (t0, 8, 8, 0), (t0, 16, 8, 0)] and st.player.camp_last == t0 + 24
    rec = _char(WILD3)
    camp.record(rec, WILD3, 1000, 5, end=1009)                                            # 傳入真實結束時刻
    assert (rec.camp_hours, rec.camp_last) == (5, 1009)
    camp.record(rec, WILD3, 1009, 5, end=1000)                                            # 結束時刻不會早於 t0 + hours
    assert rec.camp_last == 1014


def test_the_ambush_foe_is_drawn_from_the_game_rng_not_a_fresh_one():
    real = camp.local_ambusher
    seen = []
    camp.local_ambusher = lambda gamedata, state, rng: (seen.append(rng is state.rng), real(gamedata, state, rng))[1]
    saved = (ui.event_panel, ui.menu, ui.combat_intro, M.run_battle, ui.message)
    ui.event_panel = lambda e: None
    ui.menu = lambda title, options, **k: options[0][0]
    ui.combat_intro = lambda *a, **k: None
    ui.message = lambda *a, **k: None
    M.run_battle = lambda state, gamedata, foe: "win"
    try:
        for seed in range(20):
            M.run_event(GameState(player=_char(WILD3), rng=RNG(seed), game_mode="adventure"), gd, "camp_ambush")
    finally:
        camp.local_ambusher = real
        ui.event_panel, ui.menu, ui.combat_intro, M.run_battle, ui.message = saved
    assert seen and all(seen), seen                                                       # 抽敵用的是 state.rng(遊戲 RNG 隨之推進),不是臨時開的


def test_action_rest_really_shows_the_risk_line_in_the_prompt_it_asks():
    prompts = []
    saved = (ui.ask_int, ui.message, events.CONTEXT_CHANCE["rest"])
    ui.ask_int = lambda prompt, default, lo, hi: (prompts.append(prompt), 8)[1]
    ui.message = lambda *a, **k: None
    events.CONTEXT_CHANCE["rest"] = 0.0
    try:
        wild = _state(WILD3)
        wild.rng.chance = lambda p: False                                                 # 襲擊都不發生(提示接線才是這裡要看的)
        M.action_rest(wild, gd)
        city = _state(CITY)
        M.action_rest(city, gd)
    finally:
        ui.ask_int, ui.message, events.CONTEXT_CHANCE["rest"] = saved
    p, _settle = camp.risk_line(_char(WILD3), gd, wild.time.absolute_hours() - 8)
    assert "沒有旅店" in prompts[0] and f"約 {ui.pct(p)}% 遭襲" in prompts[0] and "遭襲" not in prompts[1]


def test_event_checkpoints_always_leave_at_least_one_hour_of_sleep_for_the_final_step():
    """收尾那段睡眠恆 ≥ 1 小時(襲擊檢查點與休息事件時點都 < 休息時數)→ 沒有「睡不著了」的死分支;每個時數都走一遍全部事件都發生的最壞情形。"""
    for hours in range(1, 25):
        st = _state(WILD3)
        t0 = st.time.absolute_hours()
        with _Rig(hours, p=1.0, rest_event="thief_in_night") as rig:
            assert M.action_rest(st, gd) is None
        tail = [m for m in rig.messages if "重新躺下" in m]
        assert len(tail) == 1 and "剩下的 0 小時" not in tail[0] and not any("睡不著" in m for m in rig.messages), (hours, tail)
        assert st.time.absolute_hours() == t0 + hours, hours


def test_absurd_numbers_in_a_save_never_crash_the_loader_and_are_dropped():
    d = _char().to_dict()
    for v in (10 ** 400, -10 ** 400, 2 ** 1024, 10 ** 13, 1e300, float("inf"), float("-inf")):
        e = dict(d)
        e.update(camp_hours=v, camp_last=v)
        loaded = Character.from_dict(e)
        assert (loaded.camp_hours, loaded.camp_last) == (0, 0), v
    e = dict(d)
    e.update(camp_hours=5000, camp_last=77)
    loaded = Character.from_dict(e)
    assert (loaded.camp_hours, loaded.camp_last) == (1000, 77)                            # 讀檔夾到與 camp.record 同一個上限
    e = dict(d)                                                                           # 同型的 R228 商會訂單 / R229 押運契約夾限
    e["shop_orders"] = {"a": [{"id": "x", "ready_at": 10 ** 400}, {"id": "y", "ready_at": 5}, {"id": "z", "ready_at": float("inf")}]}
    assert Character.from_dict(e).shop_orders == {"a": [{"id": "y", "ready_at": 5}]}
    fr = {"from": "a", "to": "b", "tier": "t", "rush": False, "fee": 10, "hours": 3, "accepted_at": 100, "deadline_at": 200}
    e = dict(d)
    e["freight"] = dict(fr)
    assert Character.from_dict(e).freight == fr
    for key in ("fee", "hours", "accepted_at", "deadline_at"):
        e["freight"] = dict(fr, **{key: 10 ** 400})
        assert Character.from_dict(e).freight == {}, key
    from tesrpg.models import character as chmod
    assert chmod._sane_number(10 ** 12) and not chmod._sane_number(10 ** 12 + 1) and not chmod._sane_number(True) and chmod._sane_number(2.5)


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_camp_r231 OK")
