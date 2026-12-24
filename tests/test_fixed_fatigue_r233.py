"""R233 固定耗體乘超重(承 R232 · Fable 評估 + 使用者「照建議」)。

R232 只把超重的耗體乘數接在三個「通用耗體函式」(攻擊 / 隱遁 / 施法);招式與指揮類的**固定耗體**(各招寫死的額外耗體)沒盤點,
HUD 寫「耗體 ×N」卻不含最大的幾筆。R233 把 9 個固定耗體接上同一個乘數:
  體力型:搏命連斬 30(`combat.reckless_spec`)· 崩勁釋放 20(`combat.release_spec`)· 借風騰挪 6(`combat.misdirect_redirect`)·
          盾牆維持 6/回合(`main.run_battle`)
  指揮 / 心智型:致命烙印 15 · 戰旗 10 · 號令 12 · 吸血鬼魅惑 10(皆 `main.run_battle`)· 恫嚇之嚎 25(`lycanthropy.howl`)
單一出處 `encumbrance.scaled_fatigue(char, gamedata, base)`:乘在**成本計算端**,閘(`fatigue >= 成本`)/ 標籤 / 扣除同一個整數
(預覽 = 實擲;乘在扣除端會讓閘與標籤用舊值、短付被 `max(0)` 吞掉 —— R193 審查抓過同型)。沒超重原樣回傳 → 逐位元組同舊。
刻意不乘:盾反耗體(被動、玩家無法拒絕,高超重變負資產 → 另案)· 變回人形(力竭後遺症)· 非戰鬥(撬鎖 / 練習 / 圍城方略 / 嚐一口)·
          鐵布衫體力化傷(傷害轉換)· 死碼 `player_block_cost`。

守衛:
  1. `scaled_fatigue`:沒超重恆等(連型別)· 公式獨立推導(含 round 平手取偶的黃金值)· gamedata=None 不乘 · 單調。
  2. 每個固定耗體:選單標籤數字 = 閘的門檻 = 實際扣除量(逐個驅動真實選單與真實 `run_battle`,超重 0 / 0.5 / 1.0)。
  3. 兩支 AST 守衛:(a)全專案每個「扣體力」賦值都登記為「已乘」或「豁免 + 理由」(新增扣除沒登記 → 紅燈);
     (b)main.py 內五個固定耗體常數不可「裸用」(標籤 / 閘必須包在 `_fx(...)` / `scaled_fatigue(...)` 裡)。
"""
import ast
import io
from contextlib import contextmanager
from pathlib import Path

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

from tesrpg import main as M
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import combat, encumbrance as E, inventory, lycanthropy, magic, mastery, stats

ROOT = Path(__file__).resolve().parents[1]
gd = get_gamedata()
CAP = 250
OS = (0.05, 0.1, 0.25, 0.5, 0.75, 1.0, 3.0)
OS_SHOWN = (0.0, 0.5, 1.0)


def _want(base, o):
    """獨立推導(不讀 encumbrance):o = 0 → 原值;否則 round(base × (1 + 2 × min(o,1)^1.5))。"""
    return base if o == 0 else round(base * (1 + 2 * min(o, 1.0) ** 1.5))


@contextmanager
def _over(o, cap=CAP):
    """把容量與總重 patch 成「超重比例恰為 o」(o = 0 → 剛好滿載不超);離開必還原(其他測試模組同進程)。"""
    saved = (inventory.total_weight, inventory.max_weight)
    inventory.max_weight = lambda c, g=None: cap
    inventory.total_weight = lambda c, g=None: cap * (1 + o)
    try:
        yield
    finally:
        inventory.total_weight, inventory.max_weight = saved


@contextmanager
def _patched(obj, **attrs):
    saved = {k: getattr(obj, k) for k in attrs}
    for k, v in attrs.items():
        setattr(obj, k, v)
    try:
        yield
    finally:
        for k, v in saved.items():
            setattr(obj, k, v)


def _char(cls="warrior", sign="warrior", race="imperial"):
    return build_character(gd, name="耗", sex="male", race=race, birthsign=sign, class_id=cls)


def _foe(cid="bandit", hp=10 ** 6, seed=1):
    f = combat.spawn_creature(gd, cid, RNG(seed))
    f.health = f.max_health = hp
    return f


MISS = {"hit": False, "damage": 0, "defender_dead": False}


def _stub_attacks():
    return _patched(combat, resolve_attack=lambda *a, **k: dict(MISS))


# ---- 1 scaled_fatigue -------------------------------------------------------------------
def test_scaled_fatigue_is_identity_without_overload_and_follows_the_curve_with_it():
    c = _char()
    bases = (0, 6, 10, 12, 15, 20, 25, 30)
    for base in bases:
        r = E.scaled_fatigue(c, gd, base)
        assert r == base and type(r) is type(base), base                # 沒超重:原樣回傳(連型別都不變 → 逐位元組同舊)
        with _over(0.0):                                                # 剛好滿載也不算超重
            assert E.scaled_fatigue(c, gd, base) == base
        prev = base
        for o in OS:
            with _over(o):
                got = E.scaled_fatigue(c, gd, base)
                assert got == _want(base, o) and isinstance(got, int), (base, o, got)
                assert got >= prev, (base, o)                           # 單調:超重越多成本不減
                assert E.scaled_fatigue(c, None, base) == base          # 舊呼叫端不帶 gamedata → 不乘
                prev = got
    golden = {(30, 1.0): 90, (6, 1.0): 18, (30, 0.5): 51, (20, 0.25): 25, (12, 0.5): 20, (10, 3.0): 30, (10, 0.25): 12}
    for (base, o), want in golden.items():                              # 獨立算好的(10 × 1.25 = 12.5 → round 平手取偶 = 12;標籤與扣除共用同一個函式 → 一致)
        with _over(o):
            assert E.scaled_fatigue(c, gd, base) == want, (base, o)


# ---- 2 體力型:combat 層(搏命連斬 / 崩勁釋放 / 借風騰挪)---------------------------------
def _swordsman():
    c = _char("warrior", "warrior", "orsimer")
    c.skills.update(blade=100)
    c.weapon = "steel_sword"
    mastery.choose(c, gd, "blade_100", "savage")
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.health = c.max_health = 10 ** 5
    return c


def test_reckless_spec_gate_and_deduction_share_one_scaled_cost():
    c = _swordsman()
    wid = combat._weapon_profile(c, gd)[2]
    base = mastery.reckless(c, gd, wid)
    assert base and combat.reckless_spec(c, gd) == base                 # 沒超重:與 mastery getter 的字典完全相等
    for o in OS_SHOWN[1:]:
        with _over(o):
            spec = combat.reckless_spec(c, gd)
            want = _want(base["fatigue"], o)
            assert spec["fatigue"] == want > base["fatigue"]
            assert {k: v for k, v in spec.items() if k != "fatigue"} == {k: v for k, v in base.items() if k != "fatigue"}
            gate_swing = combat.attack_fatigue_cost(c, gd)                # R237:閘 = 乘過的額外耗體 + 這一揮(同 release_ready)
            c.fatigue = want + gate_swing
            assert combat.reckless_ready(c, gd)                          # 恰好付得起
            c.fatigue = want + gate_swing - 0.5
            assert not combat.reckless_ready(c, gd)                      # 少一點點就不行(閘用的是乘過的值)
            c.fatigue = want
            assert not combat.reckless_ready(c, gd)                      # R237:只夠額外耗體、不夠這一揮 → 不開放(原閘在此開放,實扣短付被 max(0) 吞掉)
            c.fatigue = c.max_fatigue
            before, swing = c.fatigue, combat.attack_fatigue_cost(c, gd)
            with _stub_attacks():
                list(combat.reckless_flurry(c, _foe(), gd, RNG(1)))
            assert abs((before - c.fatigue) - (swing + want)) < 1e-9, o  # 扣除 = 這一揮 + 乘過的額外耗體


def _monk():
    c = _char("warrior", "warrior", "khajiit")
    c.skills["hand_to_hand"] = 100
    c.attributes["strength"] = 100
    c.weapon = "fists"
    mastery.choose(c, gd, "hand_to_hand_50", "grapple")
    mastery.choose(c, gd, "hand_to_hand_100", "transcend_fist")
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.fatigue = c.max_fatigue
    return c


def _dummy(stacks=5):
    f = _foe(hp=10 ** 7)
    f.resist = {}
    magic.add_offbalance(f, stacks)
    return f


def test_release_spec_gate_and_deduction_share_one_scaled_cost():
    c = _monk()
    wid = combat._weapon_profile(c, gd)[2]
    base = mastery.release(c, gd, wid)
    assert base and combat.release_spec(c, gd) == base
    for o in OS_SHOWN[1:]:
        with _over(o):
            spec = combat.release_spec(c, gd)
            want = _want(base["fatigue"], o)
            assert spec["fatigue"] == want > base["fatigue"]
            assert {k: v for k, v in spec.items() if k != "fatigue"} == {k: v for k, v in base.items() if k != "fatigue"}
            swing = combat.attack_fatigue_cost(c, gd)
            foe = _dummy()
            c.fatigue = want + swing
            assert combat.release_ready(c, foe, gd)                      # 閘 = 乘過的額外耗體 + 這一揮(同樣乘過)
            c.fatigue = want + swing - 0.5
            assert not combat.release_ready(c, foe, gd)
            c.fatigue = c.max_fatigue
            before = c.fatigue
            with _stub_attacks():
                assert combat.release_strike(c, foe, gd, RNG(1)) is not None
            assert abs((before - c.fatigue) - (swing + want)) < 1e-9, o


class _YesRNG(RNG):
    """chance 一律中、記下 chance 被問幾次(閘擋下時必須是 0 次 → 守『體力不足於任何 rng 之前返回』)。"""
    def __init__(self, seed=1):
        super().__init__(seed=seed)
        self.asked = 0

    def chance(self, p):
        self.asked += 1
        return True


def test_misdirect_gate_and_deduction_share_one_scaled_cost():
    c = _char("assassin", "shadow", "khajiit")
    c.skills.update(acrobatics=100, blade=60, sneak=70)
    mastery.choose(c, gd, "acrobatics_100", "wind_step")
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.health = c.max_health = 10 ** 5
    base = mastery.misdirect(c, gd)["fatigue_cost"]
    foes = [_foe(seed=0), _foe(seed=1)]
    for o in OS_SHOWN:
        with _over(o):
            want = _want(base, o)
            with _stub_attacks():
                c.fatigue = want - 0.5
                rng = _YesRNG()
                assert combat.misdirect_redirect(c, foes[0], foes, gd, rng, dict(MISS), None) is None
                assert rng.asked == 0 and c.fatigue == want - 0.5        # 付不起:於任何 rng 之前返回、不扣體力
                c.fatigue = want
                rng = _YesRNG()
                assert combat.misdirect_redirect(c, foes[0], foes, gd, rng, dict(MISS), None) is not None
                assert rng.asked >= 1 and c.fatigue == 0                 # 恰好付得起也要發動(`<` 不是 `<=`)、扣到 0
                c.fatigue = want + 10
                rng = _YesRNG()
                assert combat.misdirect_redirect(c, foes[0], foes, gd, rng, dict(MISS), None) is not None
                assert rng.asked >= 1 and c.fatigue == 10                # 扣除 = 乘過的成本(整數)


# ---- 3 指揮 / 心智 / 盾牆:選單標籤 = 閘 = 實際扣除 ----------------------------------------
def _menu(c, foes, st=None, charm_used=False):
    """驅動真實的 `_choose_combat_action`(非 web 路徑),回 {key: 選項};3-tuple 的 chip 文字在 opt[2]["chips"][0]["text"]。"""
    st = st or GameState(player=c, rng=RNG(1), time=GameTime())
    seen = {}
    with _patched(M, _grouped_combat_menu=lambda opts: seen.__setitem__("opts", list(opts)) or "flee"), \
            _patched(M.ui, menu=lambda title, options, *a, **k: seen.__setitem__("opts", list(options)) or "flee",
                     combat_status_group=lambda *a, **k: None):
        M._choose_combat_action(st, gd, foes, [], charm_used=charm_used)
    return {o[0]: o for o in seen["opts"]}


def _chip(opt):
    return opt[2]["chips"][0]["text"] if len(opt) > 2 else opt[1]


def _shield_warrior():
    c = _char("warrior", "warrior")
    c.weapon = "steel_sword"
    c.equipped["shield"] = "iron_shield"
    c.skills["block"] = 60
    c.fatigue = c.max_fatigue
    return c


def _knight():
    c = _char("warrior", "warrior")
    c.skills["illusion"] = 60
    c.magicka = c.max_magicka = 200
    c.fatigue = c.max_fatigue
    return c


def _speaker():
    c = _char("thief", "thief", "breton")
    c.skills["speechcraft"] = 100
    assert mastery.choose(c, gd, "speechcraft_100", "rally")
    c.fatigue = c.max_fatigue
    return c


def _vampire():
    c = _char("thief", "thief", "breton")
    c.is_vampire = True
    c.fatigue = c.max_fatigue
    return c


def _assassin_with_mark():
    c = _char("assassin", "shadow", "khajiit")
    c.skills["sneak"] = 70
    assert mastery.choose(c, gd, "sneak_50", "deathmark")
    c.fatigue = c.max_fatigue
    return c


# (名稱, 建構角色, 選單 key, 基礎成本, 標籤含的字串模板 f(cost), 是否有體力閘(門檻判斷 'gt' = 嚴格大於 / 'ge' = 大於等於 / None = 無體力閘))
_MENU_CASES = (
    ("盾牆維持", _shield_warrior, "wall", M.SHIELD_WALL_UPKEEP, lambda n: f"每回合耗{n}體", "gt"),
    ("戰旗", _knight, "standard", M.STANDARD_COST_FATIGUE, lambda n: f"/{n}體", "ge"),      # R237:補體力閘(原只閘法力;標籤與實扣都耗體力 → 預覽 = 實擲)
    ("號令", _speaker, "rally", M.RALLY_FATIGUE, lambda n: f"耗{n}體", "ge"),
    ("吸血鬼魅惑", _vampire, "vampire_charm", M.VAMPIRE_CHARM_FATIGUE, lambda n: f"耗{n}體", "ge"),
    ("致命烙印", _assassin_with_mark, "deathmark", 15, lambda n: f"耗{n}體", "ge"),
)


def test_menu_labels_and_gates_use_the_scaled_fixed_costs():
    for name, build, key, base, text, gate in _MENU_CASES:
        c = build()
        foes = [_foe("wolf")]
        for o in OS_SHOWN:
            with _over(o):
                want = _want(base, o)
                c.fatigue = c.max_fatigue
                opts = _menu(c, foes)
                assert key in opts, (name, o)
                assert text(want) in _chip(opts[key]), (name, o, want, _chip(opts[key]))   # 標籤數字 = 乘過的成本
                if gate:
                    c.fatigue = want if gate == "gt" else want - 1
                    assert key not in _menu(c, foes), (name, o, "體力剛好不夠 → 不提供")
                    c.fatigue = want + 1 if gate == "gt" else want
                    assert key in _menu(c, foes), (name, o, "體力剛好夠 → 提供")


def test_reckless_and_release_menu_labels_and_gates_use_the_scaled_cost():
    """搏命連斬與崩勁的閘都 = 額外耗體 + 這一揮(崩勁 R193;搏命 R237 補齊,原只比額外耗體 → 見 handoff R233⑤)。"""
    c = _swordsman()
    foes = [_foe("wolf")]
    base = mastery.reckless(c, gd, combat._weapon_profile(c, gd)[2])["fatigue"]
    for o in OS_SHOWN:
        with _over(o):
            want, rk_swing = _want(base, o), combat.attack_fatigue_cost(c, gd)
            c.fatigue = c.max_fatigue
            opts = _menu(c, foes)
            assert "reckless" in opts and f"耗{want}體" in _chip(opts["reckless"]), (o, _chip(opts["reckless"]))   # 標籤 = 乘過的額外耗體
            c.fatigue = want + rk_swing - 0.5
            assert "reckless" not in _menu(c, foes), o                   # 閘 = 乘過的額外耗體 + 乘過的這一揮
            c.fatigue = want
            assert "reckless" not in _menu(c, foes), o                   # R237:只夠額外耗體不夠這一揮 → 不開放
            c.fatigue = want + rk_swing
            assert "reckless" in _menu(c, foes), o
    m = _monk()
    dummy = _dummy()
    base = mastery.release(m, gd, combat._weapon_profile(m, gd)[2])["fatigue"]
    for o in OS_SHOWN:
        with _over(o):
            want, swing = _want(base, o), combat.attack_fatigue_cost(m, gd)
            m.fatigue = m.max_fatigue
            opts = _menu(m, [dummy])
            assert "release" in opts and f"耗{want}體" in _chip(opts["release"]), (o, _chip(opts["release"]))
            m.fatigue = want + swing - 0.5
            assert "release" not in _menu(m, [dummy]), o                 # 閘 = 乘過的額外耗體 + 乘過的這一揮
            m.fatigue = want + swing
            assert "release" in _menu(m, [dummy]), o


def test_howl_menu_label_gate_and_function_share_one_scaled_cost():
    gate_state = GameState(player=_char("warrior", "warrior", "nord"), rng=RNG(1), time=GameTime(hour=12))
    c = gate_state.player
    c.attributes["endurance"] = 90
    assert lycanthropy.contract(c, gate_state, gd)
    c.werewolf_total_feeds = lycanthropy.FEED_TIERS[1]
    lycanthropy.transform(c, gate_state, gd)
    assert lycanthropy.can_howl(c, gate_state)
    foes = [_foe()]
    for o in OS_SHOWN:
        with _over(o):
            want = _want(lycanthropy.HOWL_FATIGUE, o)
            c.fatigue = c.max_fatigue
            opts = _menu(c, foes, st=gate_state)
            assert "howl" in opts and f"耗 {want} 體力" in opts["howl"][1], (o, opts.get("howl"))
            c.fatigue = want - 1
            assert "howl" not in _menu(c, foes, st=gate_state)
            assert lycanthropy.howl(c, gate_state, gd, foes)["ok"] is False and c.fatigue == want - 1   # 函式自己的閘同值、不扣
            c.fatigue = want
            assert "howl" in _menu(c, foes, st=gate_state)
            assert lycanthropy.howl(c, gate_state, gd, foes)["ok"] is True and c.fatigue == 0            # 扣除 = 乘過的成本


def _battle_loss(c, make_action, foe=None, rounds_before_flee=1):
    """跑真實 `run_battle`:第 1 回合執行 make_action(foe),第 2 回合逃跑(`try_flee` 打樁成必成功)→ 回整場戰鬥損失的體力。"""
    st = GameState(player=c, rng=RNG(3), time=GameTime())
    foe = foe or _foe("mudcrab", hp=9999, seed=2)
    calls = {"n": 0}

    def _act(*a, **k):
        calls["n"] += 1
        return make_action(foe) if calls["n"] <= rounds_before_flee else {"type": "flee"}
    c.fatigue = c.max_fatigue
    before = c.fatigue
    with _patched(M, _choose_combat_action=_act), _patched(combat, try_flee=lambda *a, **k: True):
        M.run_battle(st, gd, [foe])
    return before - c.fatigue


def test_shield_wall_drops_exactly_when_the_scaled_upkeep_drains_fatigue_to_zero():
    """立盾牆後第 1 個回合末:體力 = 乘過的維持量 → 扣到 0 → 落陣;多 1 點 → 剩 1、盾牆續撐。(round 2 的選單呼叫讀的是第 1 回合末的狀態。)"""
    for o in OS_SHOWN:
        for extra, wall_up in ((0, False), (1, True)):
            c = _shield_warrior()
            st = GameState(player=c, rng=RNG(3), time=GameTime())
            foe = _foe("mudcrab", hp=9999, seed=2)
            seen, calls = {}, {"n": 0}

            def _act(*a, **k):
                calls["n"] += 1
                if calls["n"] == 1:
                    return {"type": "wall"}
                seen["wall"], seen["fat"] = combat.has_shield_wall(c), c.fatigue
                return {"type": "flee"}
            with _over(o):
                c.fatigue = _want(M.SHIELD_WALL_UPKEEP, o) + extra
                with _patched(M, _choose_combat_action=_act), _patched(combat, try_flee=lambda *a, **k: True):
                    M.run_battle(st, gd, [foe])
            assert seen == {"wall": wall_up, "fat": extra}, (o, extra, seen)


_BATTLE_CASES = (
    ("盾牆維持", _shield_warrior, lambda foe: {"type": "wall"}, M.SHIELD_WALL_UPKEEP),
    ("戰旗", _knight, lambda foe: {"type": "standard"}, M.STANDARD_COST_FATIGUE),
    ("號令", _speaker, lambda foe: {"type": "rally"}, M.RALLY_FATIGUE),
    ("吸血鬼魅惑", _vampire, lambda foe: {"type": "vampire_charm", "target": foe}, M.VAMPIRE_CHARM_FATIGUE),
    ("致命烙印", _assassin_with_mark, lambda foe: {"type": "deathmark", "target": foe}, 15),
    ("恫嚇之嚎", lambda: _howler(), lambda foe: {"type": "howl"}, lycanthropy.HOWL_FATIGUE),
)


def _howler():
    c = _char("warrior", "warrior", "nord")
    c.fatigue = c.max_fatigue
    return c


def test_real_run_battle_deducts_exactly_the_scaled_fixed_cost():
    for name, build, make_action, base in _BATTLE_CASES:
        for o in OS_SHOWN:
            c = build()
            with _over(o):
                loss = _battle_loss(c, make_action)
            assert loss == _want(base, o), (name, o, loss, _want(base, o))        # 實際扣除 = 乘過的成本(整場只有這一筆體力變動)


# ---- 4 AST 守衛 -------------------------------------------------------------------------
def _deduction_sites():
    """全專案「扣體力」賦值:`<x>.fatigue = <含減號 / 加負數的式子>`、`-=` `//=` `*=` `/=`、`+= -x`、tuple 目標、`setattr(x, "fatigue", …)`;
    回 {(相對路徑, 函式): [(行, 該句原始碼)]}。**盡力而為、不是窮舉保證**(審查實測抓不到:先存暫存變數再賦值;專案內目前沒有這種寫法 ——
    新增扣體力的位置請走 `encumbrance.scaled_fatigue` 並回來登記)。"""
    def has_sub(node):
        """含減號,或 `+ (-x)`(加負數)。"""
        for n in ast.walk(node):
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Sub):
                return True
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add) and any(
                    isinstance(o, ast.UnaryOp) and isinstance(o.op, ast.USub) for o in (n.left, n.right)):
                return True
        return False

    def is_fat(t):
        if isinstance(t, (ast.Tuple, ast.List)):                           # a.fatigue, b = …
            return any(is_fat(e) for e in t.elts)
        return isinstance(t, ast.Attribute) and t.attr == "fatigue"

    def is_setattr_fat(n):
        return (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "setattr" and len(n.args) >= 3
                and isinstance(n.args[1], ast.Constant) and n.args[1].value == "fatigue")
    out = {}
    for path in sorted((ROOT / "tesrpg").rglob("*.py")):
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src)

        def visit(node, fn):
            for ch in ast.iter_child_nodes(node):
                f = ch.name if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)) else fn
                hit = ((isinstance(ch, ast.Assign) and any(is_fat(t) for t in ch.targets) and has_sub(ch.value))
                       or (isinstance(ch, ast.AugAssign) and is_fat(ch.target)
                           and (isinstance(ch.op, (ast.Sub, ast.FloorDiv, ast.Mult, ast.Div))
                                or (isinstance(ch.op, ast.Add) and (has_sub(ast.Expression(ch.value))
                                                 or any(isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub)
                                                        for n in ast.walk(ch.value))))))
                       or (isinstance(ch, ast.Expr) and is_setattr_fat(ch.value)))
                if hit:
                    out.setdefault((str(path.relative_to(ROOT)), f), []).append((ch.lineno, ast.get_source_segment(src, ch)))
                visit(ch, f)
        visit(tree, "<module>")
    return out


# (路徑, 函式) → (已乘 / 豁免, 站點數, 已乘的證據字串或豁免理由)
# 「已乘」:該函式原始碼(run_battle 則逐句)必須含證據字串;「豁免」:理由必填。新增扣體力的位置必須回到這裡登記。
_S, _X = "scaled", "exempt"
REGISTRY = {
    ("tesrpg/systems/combat.py", "misdirect_redirect"): (_S, 1, "scaled_fatigue"),
    ("tesrpg/systems/combat.py", "reckless_flurry"): (_S, 1, "reckless_spec("),
    ("tesrpg/systems/combat.py", "release_strike"): (_S, 1, "release_spec("),
    ("tesrpg/systems/combat.py", "windup_raise"): (_S, 1, "windup_spec("),                    # R245:蓄力重擊(舉起時乘超重;揮下那一擊走 player_attack_cost)
    ("tesrpg/systems/combat.py", "throat_cut"): (_S, 1, "throat_cut_spec("),                  # R242:影刃·割喉(耗體乘超重)
    ("tesrpg/systems/combat.py", "lurk_pay_upkeep"): (_S, 1, "lurk_spec("),                   # R242:踏影·潛伏(每回合維持乘超重)
    ("tesrpg/systems/combat.py", "player_attack_cost"): (_S, 1, "attack_fatigue_cost("),      # R232:通用(`fatigue_mult`)
    ("tesrpg/systems/combat.py", "player_vanish_cost"): (_S, 1, "fatigue_mult("),             # R232:通用
    ("tesrpg/systems/magic.py", "cast"): (_S, 1, "spell_fatigue_cost("),                      # R232:通用
    ("tesrpg/systems/lycanthropy.py", "howl"): (_S, 1, "scaled_fatigue"),
    ("tesrpg/main.py", "run_battle"): (_S, 5, "scaled_fatigue"),                              # 魅惑 / 戰旗 / 號令 / 烙印 / 盾牆維持
    ("tesrpg/systems/combat.py", "resolve_attack"): (_X, 2, "盾反耗體(被動、玩家無法拒絕;Fable 評估:高超重變負資產 → 另案)+ 鐵布衫體力化傷(傷害轉換,不是出力成本)"),
    ("tesrpg/systems/combat.py", "player_block_cost"): (_X, 1, "死碼:R137 格擋姿態取代整回合格擋、R195 已註記無正式呼叫端"),
    ("tesrpg/systems/lycanthropy.py", "revert"): (_X, 1, "力竭後遺症,不是出力成本"),
    ("tesrpg/main.py", "action_alchemy"): (_X, 1, "非戰鬥:煉金嚐一口"),
    ("tesrpg/systems/dungeon.py", "pick_lock"): (_X, 1, "非戰鬥:撬鎖"),
    ("tesrpg/systems/politics.py", "resolve_op"): (_X, 1, "非戰鬥:圍城方略"),
    ("tesrpg/main.py", "_action_dungeon"): (_X, 1, "敘事:黎明聖所入場被抽乾(逆轉法陣的反噬,體力砍至三分;不是出力成本)"),
    ("tesrpg/systems/progression.py", "practice_cost"): (_X, 1, "非戰鬥:練習(留給時間成本里程碑)"),
}


def test_every_fatigue_deduction_is_registered_as_scaled_or_exempt_with_a_reason():
    sites = _deduction_sites()
    assert set(sites) == set(REGISTRY), (sorted(set(sites) - set(REGISTRY)), sorted(set(REGISTRY) - set(sites)))   # 新增 / 刪除都要回來登記
    for key, (kind, n, why) in REGISTRY.items():
        got = sites[key]
        assert len(got) == n, (key, len(got), n)
        if kind == _X:
            assert why.strip() and len(why) >= 6, key                     # 豁免必須有理由
            continue
        path, fn = key
        if fn == "run_battle":
            for ln, seg in got:                                           # 這個函式有多個站點:逐句都要含證據(不能一句乘了、其餘漏掉)
                assert why in seg, (key, ln, seg)
        else:
            tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
            src = (ROOT / path).read_text(encoding="utf-8")
            node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == fn)
            assert why in ast.get_source_segment(src, node), (key, why)


_FIXED_CONSTS = {"SHIELD_WALL_UPKEEP", "STANDARD_COST_FATIGUE", "RALLY_FATIGUE", "VAMPIRE_CHARM_FATIGUE", "HOWL_FATIGUE"}


def test_fixed_cost_constants_are_never_used_bare_in_main():
    """main.py 內五個固定耗體常數(與致命烙印的 `fatigue_cost`)只准出現在 `_fx(...)` / `encumbrance.scaled_fatigue(...)` 裡:
    標籤與閘忘了乘就會和扣除不同值(預覽 ≠ 實擲)。常數定義本身(Store)除外。"""
    src = (ROOT / "tesrpg/main.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    parents = {}
    for p in ast.walk(tree):
        for ch in ast.iter_child_nodes(p):
            parents[ch] = p

    def wrapped(node):
        cur = node
        while cur in parents:
            cur = parents[cur]
            if isinstance(cur, ast.Call):
                f = cur.func
                name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
                if name in ("_fx", "scaled_fatigue"):
                    return True
        return False
    bare, uses = [], 0
    for n in ast.walk(tree):
        nm = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else None
        if nm in _FIXED_CONSTS and not (isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)):
            uses += 1
            if not wrapped(n):
                bare.append((n.lineno, nm))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args \
                and isinstance(n.args[0], ast.Constant) and n.args[0].value == "fatigue_cost":      # 致命烙印
            uses += 1
            if not wrapped(n):
                bare.append((n.lineno, "fatigue_cost"))
    assert uses >= 15, uses                                               # 空轉守衛:確實掃到了那些用處(5 個常數的標籤 / 閘 / 扣除 + 烙印)
    assert not bare, bare


def test_fixed_costs_stay_out_of_the_athletics_discount_and_dead_code_is_untouched():
    """審查事實:固定耗體不吃運動折扣(`fatigue_cost_factor` 只在三個通用函式裡);R233 乘超重 = 只吃罰不吃減(維持「固定就是固定」)。
    死碼 `player_block_cost` 不改(沒有正式呼叫端,乘了也沒有玩家看得到)。"""
    import inspect
    for fn in (combat.misdirect_redirect, combat.reckless_flurry, combat.release_strike, lycanthropy.howl):
        assert "fatigue_cost_factor" not in inspect.getsource(fn), fn.__name__
    assert "fatigue_mult" not in inspect.getsource(combat.player_block_cost)
    c = _char()
    c.skills["athletics"] = 100
    with _over(1.0):
        assert E.scaled_fatigue(c, gd, 30) == 90                          # 運動 100 也不打折


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_fixed_fatigue_r233 OK")
