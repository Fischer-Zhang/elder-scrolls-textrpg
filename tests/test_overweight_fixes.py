"""超重修正(使用者 2026-12-03 裁示:2.B / 3②④⑧;不算里程碑,不編 R 號,比照裸身護甲 c443faf)。

  1. 搏命連斬的偷襲先機警示(R191 待決 ③ 選 B):握有偷襲先機時選單項加警示(標籤 + 紅色 chip),仍可選;沒有先機時逐字同舊。
     先機旗由 run_battle 每回合寫進戰鬥記憶 `cmem["opening"]`(不改 `_choose_combat_action` 簽名 → 既有測試替身不受影響)。
  2. 飽食加回「負重 +N」(R231 刻意拿掉、R232 補超重懲罰後加回):`meals.carry_bonus` → `inventory.max_weight_parts["meal"]`;
     只有負重菜動上限、數字取自資料表;其他菜與沒吃都不動(舊式逐位元組同)。
  3. 限時負重加成(羽落術 / 飽食)到期前預警:`encumbrance.lapse_outlook`(純讀展望)→ `main._warn_lapse`(剩 ≤ EXPIRY_WARN_HOURS 小時
     預警一次,不入檔旗)、HUD 限時增益標籤加註、休息提示加一行;不超重 / 沒有限時加成 = 零訊息。
  4. 玩家文字統一「超重」(取代「超載」,與毀滅 100 里程碑「過載」區隔):守衛在 test_overload_r232 的字串掃描。
  5. 入場潛行吃超重(使用者「選甲」):`combat.stealth_approach_chance` 在 [0.05, 0.97] 夾限之後再減 0.60 × u,不低於 0.05;沒超重逐位元組同舊;
     選單預覽與 `try_stealth_approach` 實擲同一個機率。
  6. 偷襲傷害吃超重(使用者追問「為什麼偷襲傷害不動?」):`resolve_attack` 的偷襲命中與 `estimate_sneak_damage` 在 solo 偷襲夾**之後**才乘
     (1 − 0.60 × u);只乘偷襲命中、不碰普攻;守衛用「夾限確實咬住」的組合(daedric 匕首 × vampire_lord)分辨先乘 / 後乘。
"""
import io

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

import sim_assassin as S
from tesrpg import formulas, main
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import combat, encumbrance as E, inventory, mastery, meals, spellfx, stats

gd = get_gamedata()
CAP = 250       # 力量 50 → 基礎負重上限


class _Patch:
    """暫時換掉 module 屬性(測完還原;同進程的其他測試模組不可受影響)。"""
    def __init__(self, *triples):
        self.triples = triples

    def __enter__(self):
        self.saved = [(o, n, getattr(o, n)) for o, n, _ in self.triples]
        for o, n, v in self.triples:
            setattr(o, n, v)

    def __exit__(self, *a):
        for o, n, v in self.saved:
            setattr(o, n, v)


def _swordsman(choose=True):
    c = build_character(gd, name="劍", sex="male", race="orsimer", birthsign="warrior", class_id="warrior")
    c.skills.update(blade=100)
    c.weapon = "steel_sword"
    if choose:
        mastery.choose(c, gd, "blade_100", "savage")
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.health = c.max_health = 10 ** 5
    return c


def _bandit(i=0, hp=10 ** 6):
    f = combat.spawn_creature(gd, "bandit", RNG(i))
    f.health = f.max_health = hp
    return f


def _char():
    c = build_character(gd, name="重", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    assert inventory.max_weight_parts(c, gd)["base"] == CAP, "力量 50 → 基礎上限 250(測試假設)"
    return c


def _state(c=None, seed=9):
    return GameState(player=c or _char(), rng=RNG(seed), time=GameTime())


# ---------------------------------------------------------------- 1 搏命連斬的先機警示
def _reckless_opt(c, foes, mem=None):
    """攔在 `_grouped_combat_menu` 之前,拿到未攤平的選項(含 chips / note 的 3-tuple)。"""
    captured = {}

    def _fake(opts):
        captured["opts"] = list(opts)
        return "flee"
    st = GameState(player=c, rng=RNG(1), time=GameTime())
    with _Patch((main, "_grouped_combat_menu", _fake)):
        main._choose_combat_action(st, gd, foes, [], mem=mem)
    opts = {o[0]: o for o in captured["opts"]}
    return opts.get("reckless"), opts


def test_reckless_menu_item_is_unchanged_without_the_sneak_opening():
    foes = [_bandit(1), _bandit(2)]
    base, _ = _reckless_opt(_swordsman(), foes)                       # 直接呼叫沒給 mem
    assert base is not None and len(base) == 3
    for mem in ({}, {"opening": False}, {"last": None, "target": None, "ally": None, "opening": False}):
        opt, _ = _reckless_opt(_swordsman(), foes, mem)
        assert opt == base, mem                                       # 沒有先機:逐字同舊(標籤 / chips / note)
    assert "先機" not in base[2]["note"] and all(ch.get("tone") != "red" for ch in base[2]["chips"])
    assert "不吃偷襲" in base[2]["note"]                              # 原本就有的說明還在


def test_reckless_menu_item_warns_when_holding_the_opening_but_stays_selectable():
    foes = [_bandit(1), _bandit(2)]
    base, _ = _reckless_opt(_swordsman(), foes)
    opt, opts = _reckless_opt(_swordsman(), foes, {"opening": True})
    assert opt is not None, "仍可選(警示不是封鎖)"
    key, verb, meta = opt
    assert (key, verb) == (base[0], base[1])
    assert "你握有偷襲先機" in meta["note"] and "放掉" in meta["note"] and "不吃偷襲" in meta["note"], meta["note"]
    assert meta["chips"][:len(base[2]["chips"])] == base[2]["chips"], "原本的可見 chip 不動"
    assert meta["chips"][-1] == {"text": "⚠放掉偷襲先機", "tone": "red"}, meta["chips"]
    assert len(meta["chips"]) == len(base[2]["chips"]) + 1
    note_wo = meta["note"].replace("〔你握有偷襲先機,選這招會白白放掉〕", "")
    assert note_wo == base[2]["note"], "警示只是插進一段文字,其餘標籤逐字不變"
    atk = opts["attack"]                                               # 普攻不受影響(沒有任何警示)
    assert "先機" not in str(atk)


def test_reckless_is_not_listed_without_the_node_even_when_holding_the_opening():
    opt, _ = _reckless_opt(_swordsman(choose=False), [_bandit(1)], {"opening": True})
    assert opt is None


def test_run_battle_writes_the_opening_flag_into_the_battle_memory_each_round():
    """run_battle 每回合把「是否握有偷襲先機」寫進 cmem["opening"]:開場(沒被警覺)True;行動後(沒隱遁成功)False。"""
    def drive(alerted):
        c = _swordsman()
        seen = []
        n = {"i": 0}

        def _act(*a, **k):
            n["i"] += 1
            seen.append(dict(k["mem"]).get("opening"))
            return {"type": "rest"} if n["i"] == 1 else {"type": "flee"}
        with _Patch((main, "_choose_combat_action", _act)):
            main.run_battle(GameState(player=c, rng=RNG(3), time=GameTime()), gd, [_bandit(7, 9999)], alerted=alerted)
        return seen
    assert drive(False)[:2] == [True, False], "沒被警覺:第 1 回合握有先機,做完任何行動後就沒了"
    assert drive(True)[0] is False, "敵人已警覺 → 開場就沒有先機"


# ---------------------------------------------------------------- 2 飽食的負重附帶
def test_carry_flavor_data_and_the_dish_is_a_common_stew():
    assert gd.meals["flavors"]["carry"] == {"label": "負重", "values": {"dish": 20}}      # 只有熟食階(沒有名菜用到 → 不留死資料)
    m = gd.meals["meals"]["beef_stew"]
    assert m["tier"] == "dish" and m["flavor"] == "carry" and "province" not in m
    assert not any(ch.isdigit() for ch in m["desc"])
    for lid in {v["province"]: k for k, v in gd.world["locations"].items() if "inn" in (v.get("services") or v.get("actions") or [])}.values():
        assert "beef_stew" in meals.menu(gd, lid), lid                 # 通用菜:每間旅店都有
    assert meals.effect_text(gd, "beef_stew") == "休息回復 ×1.5 · 負重 +20"


def test_only_the_carry_meal_moves_the_cap_and_only_by_the_table_value():
    c = _char()
    parts0, cap0 = inventory.max_weight_parts(c, gd), inventory.max_weight(c, gd)
    assert parts0["meal"] == 0 and cap0 == sum(parts0.values())
    assert inventory.max_weight_parts(c)["meal"] == 0                  # 沒給 gamedata → 0(舊呼叫端)
    for mid, m in gd.meals["meals"].items():
        c.meal = {"id": mid, "expires_at": 10 ** 6}
        want = gd.meals["flavors"]["carry"]["values"][m["tier"]] if m.get("flavor") == "carry" else 0
        parts = inventory.max_weight_parts(c, gd)
        assert parts["meal"] == want == meals.carry_bonus(c, gd), mid
        assert {k: v for k, v in parts.items() if k != "meal"} == {k: v for k, v in parts0.items() if k != "meal"}, mid
        assert inventory.max_weight(c, gd) == cap0 + want == sum(parts.values()), mid
    c.meal = {}
    assert inventory.max_weight(c, gd) == cap0 and meals.carry_bonus(c, gd) == 0


def test_carry_meal_shows_in_the_cap_tooltip_and_the_hud_label():
    c = _char()
    c.meal = {"id": "beef_stew", "expires_at": 1000 + 24}
    assert "飽食 +20" in ui._carry_tip(c, gd)
    buffs = [b for b in ui._timed_buffs(c, 1000, gd) if "飽食" in b["label"]]
    assert len(buffs) == 1 and "負重 +20" in buffs[0]["label"] and buffs[0]["remain"] == 24
    c.meal = {"id": "veg_stew", "expires_at": 1000 + 24}
    assert "飽食 +" not in ui._carry_tip(c, gd)


# ---------------------------------------------------------------- 3 到期展望 / 預警
def _feathered(c, now, hours):
    c.spell_effects = [{"kind": "feather", "magnitude": 1.0, "expires_at": now + hours}]


def _weigh(w):
    return _Patch((inventory, "total_weight", lambda c, g=None: w))


def test_lapse_outlook_numbers_for_the_feather():
    c = _char()
    now = 500
    _feathered(c, now, 5)
    assert inventory.max_weight(c, gd) == CAP + spellfx.FEATHER_CARRY_BONUS
    with _weigh(280):                                                   # 上限 300 內,但羽落術退了上限 250 → 超重 12%
        out = E.lapse_outlook(c, gd, now)
    assert len(out) == 1
    x = out[0]
    assert (x["key"], x["name"], x["hours"], x["expires_at"], x["bonus"]) == ("feather", "羽落術", 5, now + 5, 50)
    assert (x["w"], x["cap"]) == (280, CAP) and abs(x["o"] - 30 / 250) < 1e-12
    assert x["effects"] == E.effects_at(x["o"]) and x["effects"]["stage"] == "吃力"
    with _weigh(250):                                                   # 剛好等於退後的上限 → 不超重 → 不預警
        assert E.lapse_outlook(c, gd, now) == []
    with _weigh(250 + 1e-12):                                           # 浮點容差同 overload()
        assert E.lapse_outlook(c, gd, now) == []
    with _weigh(251):
        assert len(E.lapse_outlook(c, gd, now)) == 1


def test_lapse_outlook_is_empty_without_a_timed_bonus_or_after_it_ended_or_without_gamedata():
    c = _char()
    with _weigh(10 ** 4):
        assert E.lapse_outlook(c, gd, 500) == []                        # 沒有任何限時負重加成
        assert E.lapse_outlook(c, None, 500) == []
        _feathered(c, 500, 5)
        assert E.lapse_outlook(c, gd, 505) == [] and E.lapse_outlook(c, gd, 600) == []   # 已到期(update 還沒剔除)也不報
        c.meal = {"id": "veg_stew", "expires_at": 600}                  # 吃的不是負重菜 → 沒有 meal 項
        assert [x["key"] for x in E.lapse_outlook(c, gd, 500)] == ["feather"]


def test_lapse_outlook_lists_each_timed_bonus_as_if_it_alone_vanished():
    c = _char()
    now = 500
    _feathered(c, now, 3)
    c.meal = {"id": "beef_stew", "expires_at": now + 20}
    assert inventory.max_weight(c, gd) == CAP + 50 + 20
    with _weigh(300):                                                   # 上限 320:羽落術單獨退 → 270(超重);飽食單獨退 → 300(剛好,不超)
        out = {x["key"]: x for x in E.lapse_outlook(c, gd, now)}
    assert set(out) == {"feather"} and out["feather"]["cap"] == CAP + 20
    with _weigh(310):                                                   # 兩個都會超
        out = {x["key"]: x for x in E.lapse_outlook(c, gd, now)}
    assert set(out) == {"feather", "meal"} and out["meal"]["cap"] == CAP + 50 and out["meal"]["hours"] == 20
    assert out["meal"]["name"] == "飽食的負重加成"


def _capture_warn(st, gd_=gd):
    msgs = []
    with _Patch((ui, "message", lambda t, *a, **k: msgs.append(t))):
        main._warn_lapse(st, gd_)
    return msgs


def test_warn_lapse_speaks_once_inside_the_window_and_resets():
    st = _state()
    c = st.player
    now = st.time.absolute_hours()
    _feathered(c, now, E.EXPIRY_WARN_HOURS + 3)
    with _weigh(280):
        assert _capture_warn(st) == [], "還沒進預警窗口(剩 > EXPIRY_WARN_HOURS)"
        st.time.advance(3)                                              # 剩 EXPIRY_WARN_HOURS 小時
        m = _capture_warn(st)
        assert len(m) == 1 and "羽落術還剩 2 小時" in m[0] and "超重 12%" in m[0] and "吃力" in m[0] and "280" in m[0] and "250" in m[0], m
        assert _capture_warn(st) == [], "同一次到期只報一次"
        st.time.advance(1)
        assert _capture_warn(st) == [], "剩 1 小時也不重報"
        _feathered(c, st.time.absolute_hours(), 2)                      # 重施(到期時刻改變)→ 再報一次
        assert len(_capture_warn(st)) == 1
    with _weigh(200):                                                   # 丟了東西:到期後不超重 → 旗重置、不報
        assert _capture_warn(st) == []
        assert c._lapse_warned == {}
    with _weigh(280):
        assert len(_capture_warn(st)) == 1, "旗已重置:再次超過就再報"


def test_warn_lapse_is_silent_when_nothing_applies_and_never_saved():
    st = _state()
    c = st.player
    with _weigh(10 ** 4):
        assert _capture_warn(st) == []                                  # 沒有限時負重加成:零訊息(再重的包也一樣)
    _feathered(c, st.time.absolute_hours(), 1)
    with _weigh(280):
        assert len(_capture_warn(st)) == 1
    assert "_lapse_warned" not in c.to_dict() and "lapse" not in str(c.to_dict().keys())
    c2 = type(c).from_dict(c.to_dict())
    assert getattr(c2, "_lapse_warned", None) is None                    # 暫態旗:讀檔後再報一次(比照 _overload_warned)


def test_warn_lapse_covers_the_meal_and_names_it():
    st = _state()
    c = st.player
    c.meal = {"id": "beef_stew", "expires_at": st.time.absolute_hours() + 2}
    with _weigh(CAP + 10):                                              # 上限 270 內,飽食一退 250 → 超重 4%
        m = _capture_warn(st)
    assert len(m) == 1 and "飽食的負重加成還剩 2 小時" in m[0] and "超重 4%" in m[0], m


def test_hud_label_and_rest_prompt_mention_the_lapse_only_when_it_applies():
    c = _char()
    now = 700
    _feathered(c, now, 6)
    with _weigh(100):
        assert [b["label"] for b in ui._timed_buffs(c, now, gd)] == ["羽落術"], "不會超重 → 標籤不加註"
        assert "消退後會超重" not in main.rest_prompt(c, gd, now)
    with _weigh(280):
        labels = [b["label"] for b in ui._timed_buffs(c, now, gd)]
        assert labels == ["羽落術(⚠到期後超重)"], labels
        p = main.rest_prompt(c, gd, now)
        assert "羽落術還剩 6 小時消退,消退後會超重 12%" in p, p
        assert "消退後會超重" not in main.rest_prompt(c, gd)             # 沒給 now(舊呼叫端)→ 不加這行


def test_hud_meal_label_carries_the_lapse_tag_only_when_it_applies():
    """變異自審抓到的缺口:飽食的 HUD 標籤加註原本沒有測試(只測了羽落術)。"""
    c = _char()
    now = 700
    c.meal = {"id": "beef_stew", "expires_at": now + 10}
    with _weigh(CAP + 10):                                              # 上限 270 內,飽食一退 250 → 超重
        b = [x for x in ui._timed_buffs(c, now, gd) if "飽食" in x["label"]]
        assert len(b) == 1 and b[0]["label"].endswith("(⚠到期後超重)") and "負重 +20" in b[0]["label"], b
    with _weigh(100):                                                   # 退了也不超重 → 不加註
        b = [x for x in ui._timed_buffs(c, now, gd) if "飽食" in x["label"]]
        assert len(b) == 1 and "到期後超重" not in b[0]["label"], b
    c.meal = {"id": "veg_stew", "expires_at": now + 10}                 # 吃的不是負重菜 → 再重的包也不加註
    with _weigh(10 ** 4):
        b = [x for x in ui._timed_buffs(c, now, gd) if "飽食" in x["label"]]
        assert len(b) == 1 and "到期後超重" not in b[0]["label"], b


def _codex_text(heading):
    out = []
    for cat in gd.codex.values():
        if not isinstance(cat, dict):
            continue
        on = False
        for b in cat.get("sections", []):
            if "h" in b:
                on = b["h"] == heading
            elif on:
                out.append(b.get("p") or b.get("li") or "")
    return "\n".join(out)


def test_codex_states_the_cap_sources_and_the_lapse_warning_with_numbers_from_the_tables():
    text = _codex_text("負重與超重")
    assert text, "codex 缺「負重與超重」"
    carry = gd.meals["flavors"]["carry"]["values"]["dish"]
    for s in ("力量 ×5", f"羽落術(限時 +{spellfx.FEATHER_CARRY_BONUS})", f"飽食的燉牛肉(限時 +{carry})", "鞍袋",
              f"消退前 {E.EXPIRY_WARN_HOURS} 小時", "到期後超重"):
        assert s in text, s
    assert gd.meals["meals"]["beef_stew"]["name"] == "燉牛肉"            # 文字裡的菜名與資料一致


def test_effects_at_is_the_pure_core_of_effects():
    assert E.effects_at(0.0) == E.effects_at(-1.0) == {"o": 0.0, "u": 0.0, "stage": "", "travel": 0.0, "fatigue": 1.0,
                                                       "flee": 0.0, "hit": 0.0, "evasion": 1.0, "approach": 0.0, "sneak": 1.0}
    c = _char()
    for o in (0.05, 0.25, 0.6, 1.0, 1.7):
        with _Patch((inventory, "total_weight", lambda ch, g=None, o=o: CAP * (1 + o))):
            assert E.effects(c, gd) == E.effects_at(E.overload(c, gd))
    assert E.EXPIRY_WARN_HOURS == 2


# ---------------------------------------------------------------- 5 入場潛行吃超重(甲)
def _sneaker():
    c = S.assassin(sneak=100, blade=100, dual=True, weapon="daedric_dagger")
    c.health = c.max_health = 10 ** 6
    return c


def _u(o):
    return min(o, 1.0) ** 1.5                                    # 獨立推導(不讀 E.unit)


def test_approach_chance_eats_overweight_after_the_clamp_and_never_below_the_floor():
    c = _sneaker()
    cap = inventory.max_weight(c, gd)
    foes = [_bandit(1)]
    p0 = combat.stealth_approach_chance(c, foes, gd, True, True, False)          # 夜間 + 偵查:原始值 > 1 → 夾在 0.97
    assert p0 == 0.97
    for o in (0.10, 0.25, 0.50, 1.0, 1.7):
        with _weigh(cap * (1 + o)):
            p = combat.stealth_approach_chance(c, foes, gd, True, True, False)
        assert abs(p - (0.97 - 0.60 * _u(o))) < 1e-12, (o, p)                    # 後夾:從夾限後的 0.97 往下扣(先扣會被 0.97 吞掉)
    many = [_bandit(i) for i in range(6)]
    f0 = combat.stealth_approach_chance(c, many, gd, False, False, True)         # 6 敵 + 被伏擊 → 夾在下限 0.05
    assert f0 == 0.05
    with _weigh(cap * 3):
        assert combat.stealth_approach_chance(c, many, gd, False, False, True) == 0.05   # 不低於既有下限
    assert E.APPROACH_FLOOR == 0.05 and E.APPROACH_MAX == 0.60


def test_approach_chance_without_overweight_is_the_old_formula_exactly():
    c = _sneaker()
    for n in (1, 2, 3, 5):
        foes = [_bandit(i) for i in range(n)]
        for scouted in (False, True):
            for surprise in (False, True):
                want = formulas.stealth_approach_chance(
                    c.skill("sneak"), max(e.agility for e in foes), len(foes), inventory.armor_worn_weight(c, gd), False,
                    scouted, surprise, approach_bonus=mastery.approach_bonus(c, gd), armor_relief=mastery.armor_sneak_relief(c, gd))
                assert combat.stealth_approach_chance(c, foes, gd, False, scouted, surprise) == want, (n, scouted, surprise)


def test_try_stealth_approach_rolls_the_same_probability_the_menu_previews():
    class _Rec(RNG):
        def __init__(self, seed=3):
            super().__init__(seed)
            self.ps = []

        def chance(self, p):
            self.ps.append(p)
            return False
    c = _sneaker()
    foes = [_bandit(1), _bandit(2)]
    for w in (50.0, inventory.max_weight(c, gd) * 1.4):
        with _weigh(w):
            rec = _Rec()
            combat.try_stealth_approach(c, foes, rec, gd, False, False, False)
            assert rec.ps == [combat.stealth_approach_chance(c, foes, gd, False, False, False)], w
    with _weigh(50.0):
        p_light = combat.stealth_approach_chance(c, foes, gd)
    with _weigh(inventory.max_weight(c, gd) * 1.4):
        assert combat.stealth_approach_chance(c, foes, gd) < p_light                     # 超重確實讓機率變低(空轉守衛)


# ---------------------------------------------------------------- 6 偷襲傷害吃超重(後乘)
def _solo():
    return combat.spawn_creature(gd, "vampire_lord", RNG(1))


def test_sneak_damage_estimate_eats_overweight_after_the_solo_cap():
    c = _sneaker()
    cap_w = inventory.max_weight(c, gd)
    foe = _solo()
    cap = foe.max_health * formulas.SOLO_SNEAK_DAMAGE_CAP_RATIO
    est0 = combat.estimate_sneak_damage(c, gd, foe)
    assert est0 == int(round(cap)), (est0, cap)                                         # 夾限咬住
    formulas_cap = formulas.SOLO_SNEAK_DAMAGE_CAP_RATIO
    try:
        formulas.SOLO_SNEAK_DAMAGE_CAP_RATIO = 50.0
        unc = combat.estimate_sneak_damage(c, gd, foe)                                  # 沒有夾限時的估傷
    finally:
        formulas.SOLO_SNEAK_DAMAGE_CAP_RATIO = formulas_cap
    assert unc > 1.4 * cap, (unc, cap)                                                  # 夾限咬得很深:先乘 / 後乘會得到不同結果
    for o in (0.10, 0.25, 0.50, 1.0):
        f = 1.0 - 0.60 * _u(o)
        with _weigh(cap_w * (1 + o)):
            assert combat.estimate_sneak_damage(c, gd, foe) == int(round(cap * f)), o   # 後乘:cap × f(先乘會被夾限吞成 cap)
    with _weigh(cap_w * 1.5):                                                           # 非 solo:同樣 × f(誤差 ≤ 1 = 取整)
        elite = combat.spawn_creature(gd, "bandit", RNG(1))
        e_over = combat.estimate_sneak_damage(c, gd, elite)
    e0 = combat.estimate_sneak_damage(c, gd, elite)
    assert abs(e_over - e0 * (1.0 - 0.60 * _u(0.5))) <= 1.0, (e0, e_over)


def test_real_sneak_hit_matches_the_estimate_and_normal_hits_are_untouched():
    c = _sneaker()
    cap_w = inventory.max_weight(c, gd)
    f = 1.0 - 0.60 * _u(0.25)
    cap = _solo().max_health * formulas.SOLO_SNEAK_DAMAGE_CAP_RATIO
    both = 0
    for seed in range(1, 60):
        evs = []
        for w in (10.0, cap_w * 1.25):                                                  # 沒超重 / 超重 25%
            with _weigh(w):
                evs.append(combat.resolve_attack(c, _solo(), gd, RNG(seed), sneak_attack=True))
        if all(e["hit"] for e in evs):
            both += 1
            assert evs[0]["damage"] == int(round(cap)), (seed, evs[0]["damage"])         # 基準:夾限咬住
            assert evs[1]["damage"] == int(round(cap * f)), (seed, evs[1]["damage"])     # 超重:夾限之後才乘
    assert both >= 20, both
    same = 0
    for seed in range(1, 60):
        evs = []
        for w in (10.0, cap_w * 1.5):
            with _weigh(w):
                evs.append(combat.resolve_attack(c, _bandit(seed), gd, RNG(seed), sneak_attack=False))
        if all(e["hit"] for e in evs):
            same += 1
            assert evs[0]["damage"] == evs[1]["damage"], (seed, evs[0]["damage"], evs[1]["damage"])   # 普攻不受影響
    assert same >= 20, same


def test_overweight_tip_lists_the_approach_and_sneak_channels():
    c = _char()
    with _weigh(CAP * 1.5):
        b = E.badge(c, gd)
    assert b is not None and "入場潛行 −21 點" in b["tip"] and "偷襲傷害 ×0.79" in b["tip"], b
    e = E.effects_at(0.5)
    assert abs(e["approach"] - 0.60 * _u(0.5)) < 1e-12 and abs(e["sneak"] - (1.0 - 0.60 * _u(0.5))) < 1e-12


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
