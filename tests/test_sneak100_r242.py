"""R242 潛行 100 重設計:影刃·割喉(N1,opt_id shadowblade)/ 踏影·潛伏(M1,opt_id shadowstep)。

緣起(使用者 2026-12-07「N1、M1 … 2.給踉蹌+流血 / 8.接受 / 其他按照預設」):舊影刃(偷襲倍率 ×1.2)與舊踏影(隱遁成功率保底 0.15)
實測對結局的影響都 ≈ 0 —— 影刃對首領被 40% 夾限吞掉、對非首領怪本來就多被秒殺;踏影的保底只在 ≥4 敵或第 3 次嘗試才起作用。
兩者都換成「改變玩法的戰技 / 狀態」(R189 / R193 通則:100 階選項要有行為差異),opt_id 不變 → 舊檔零遷移。

  N1 影刃·割喉:偷襲沒殺掉時匕首留下踉蹌 + 流血 → 下一個行動可「割喉」(耗 20 體力):對帶著踉蹌與流血的目標,
      非首領且血量 ≤ 60% → 當場處決(零 rng、無視護甲與物抗);solo 首領 → 不處決,改為再劃一刀(重新施加踉蹌 + 流血)。
      只有匕首的偷襲會留下流血(弓只留踉蹌 → 弓手用不了割喉)。
  M1 踏影·潛伏:隱遁成功後進入「潛伏」(戰鬥內常駐狀態):喝藥 / 塗毒 / 自身或友方目標的非敵對法術是「安靜動作」,不丟偷襲先機;
      每個安靜動作之後付維持體力 8、擲維持檢定(= `restealth_chance`,used = 已潛伏回合數;≥4 敵 ≈ 5%);
      維持 → 敵人命中你 −0.30、有友方時更常打友方(0.55 → 0.15);失守 → 先機消失、那一輪敵人攻擊視為突襲(閃避 / 格擋不計)。
      場上有 solo 首領時無法進入;沒有「純等待」動作。

🔴 紅線:兩者對 solo 首領都不改變任何傷害數字(割喉對首領只重施軟控 + 流血;潛伏在首領存活時進不去);未選 → getter 回 {}、
   零 rng、選單 / 命中鏈 / 目標挑選逐位元組同舊(除了被取代的偷襲 ×1.2 與隱遁保底 0.15 本身)。
"""
import io
import re

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

from contextlib import contextmanager

from tesrpg import formulas, main, synth
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import combat, inventory, magic, mastery, stats

gd = get_gamedata()
CUT = {"hp_frac": 0.6, "fatigue": 20}
LURK = {"upkeep": 8}
POISON = synth.poison_id("dot", 8, 3)      # 毒藥是合成 id(煉金 / 掉落產生;資料裡沒有靜態毒藥)


# ---------------------------------------------------------------- 夾具 / 工具
class _Bomb:
    """任何 rng 呼叫都炸 —— 證明該路徑零 rng(處決 / 未選構築)。"""
    def __getattr__(self, name):
        raise AssertionError(f"這條路徑不該擲 rng(呼叫了 {name})")


class _Seq:
    """腳本化 rng:chance() 依序回傳 outs 並記錄機率引數。"""
    def __init__(self, *outs):
        self.outs, self.calls = list(outs), []

    def chance(self, p):
        self.calls.append(p)
        return self.outs.pop(0)


class _Patch:
    """暫時換掉 module 屬性(測完還原)。"""
    def __init__(self, *triples):
        self.triples = triples

    def __enter__(self):
        self.saved = [(o, n, getattr(o, n)) for o, n, _ in self.triples]
        for o, n, v in self.triples:
            setattr(o, n, v)

    def __exit__(self, *a):
        for o, n, v in self.saved:
            setattr(o, n, v)


@contextmanager
def _over(o, cap=250):
    """把容量與總重 patch 成「超重比例恰為 o」(同 R233 測試的夾具;離開必還原)。"""
    saved = (inventory.total_weight, inventory.max_weight)
    inventory.max_weight = lambda c, g=None: cap
    inventory.total_weight = lambda c, g=None: cap * (1 + o)
    try:
        yield
    finally:
        inventory.total_weight, inventory.max_weight = saved


def _want(base, o):
    """獨立推導超重耗體(不讀 encumbrance):o = 0 → 原值;否則 round(base × (1 + 2 × min(o,1)^1.5))。"""
    return base if o == 0 else round(base * (1 + 2 * min(o, 1.0) ** 1.5))


def _assassin(choice=None, weapon="steel_dagger", hp=10 ** 5, **skills):
    c = build_character(gd, name="影", sex="male", race="khajiit", birthsign="shadow", class_id="assassin")
    c.skills.update(sneak=100, blade=100, **skills)
    c.weapon = weapon
    if choice:
        mastery.choose(c, gd, "sneak_100", choice)
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.health = c.max_health = hp
    return c


def _foe(cid="bandit", hp=100, seed=1):
    f = combat.spawn_creature(gd, cid, RNG(seed))
    f.health = f.max_health = hp
    return f


def _mark(foe, stagger=True, bleed=True):
    """複製偷襲殘響(resolve_attack 在匕首偷襲沒殺掉時留下的):踉蹌 t1 + 餘韻 2 回合 + 流血 3 回合。"""
    if stagger:
        magic.apply_control(foe, "stagger", gd, RNG(1), turns=1)
    if bleed:
        magic.refresh_bleed(foe, 6, formulas.SNEAK_BLEED_TURNS)
    return foe


def _bleeds(foe):
    return [e for e in foe.active_effects if e.get("kind") == "dot" and e.get("element") == "bleed"]


def _menu_keys(c, foes, allies=None):
    st = GameState(player=c, rng=RNG(1), time=GameTime())
    captured = {}
    orig = ui.menu

    def _fake(title, options, *a, **k):
        captured["opts"] = list(options)
        return "flee"
    ui.menu = _fake
    try:
        main._choose_combat_action(st, gd, foes, allies or [])
    finally:
        ui.menu = orig
    return dict(captured["opts"])


def _drive(c, script, foes, alerted=True, rng_seed=3):
    """真實 run_battle:每回合由 script(i, foes) 回行動(None → 逃跑);回 (結果, 回合序號)。"""
    st = GameState(player=c, rng=RNG(rng_seed), time=GameTime())
    n = {"i": 0}

    def _act(*a, **k):
        n["i"] += 1
        return script(n["i"], foes) or {"type": "flee"}
    orig = main._choose_combat_action
    main._choose_combat_action = _act
    try:
        res = main.run_battle(st, gd, foes, alerted=alerted)
    finally:
        main._choose_combat_action = orig
    return res, n["i"]


# ================================================================ 資料 / getter / 存檔相容
def test_nodes_are_active_skills_with_stable_opt_ids():
    node = next(n for n in gd.mastery if n["id"] == "sneak_100")
    opts = {o["opt_id"]: o for o in node["options"]}
    assert set(opts) == {"shadowblade", "shadowstep"}, "opt_id 不變(存檔零遷移)"
    cut, lurk = opts["shadowblade"], opts["shadowstep"]
    assert cut["kind"] == "throat_cut" and cut["name"] == "影刃·割喉"
    assert cut["hp_frac"] == CUT["hp_frac"] and cut["fatigue"] == CUT["fatigue"]
    assert lurk["kind"] == "lurk" and lurk["name"] == "踏影·潛伏" and lurk["upkeep"] == LURK["upkeep"]
    for o in (cut, lurk):                       # 舊的純數值鍵不得殘留
        assert "mult_bonus" not in o and "floor" not in o, o
    assert not any(o.get("kind") == "sneak_mult_bonus" for n in gd.mastery for o in n["options"]), "舊 kind 已整個移除"


def test_getters_are_neutral_when_unchosen_and_old_saves_load():
    c = _assassin()
    assert mastery.throat_cut(c, gd) == {} and mastery.lurk_spec(c, gd) == {}
    assert combat.throat_cut_spec(c, gd) == {} and combat.lurk_spec(c, gd) == {}
    for oid, getter, want in (("shadowblade", mastery.throat_cut, CUT), ("shadowstep", mastery.lurk_spec, LURK)):
        c = _assassin(oid)
        assert getter(c, gd) == want
        c2 = type(c).from_dict(c.to_dict())          # 舊檔已選 opt_id(沒換)→ 讀進來即得到新戰技,不需遷移
        assert c2.mastery_choices.get("sneak_100") == oid and getter(c2, gd) == want
    # 兩個節點互斥(同一節點只能選一個)→ 選割喉者沒有潛伏、反之亦然
    assert mastery.lurk_spec(_assassin("shadowblade"), gd) == {} and mastery.throat_cut(_assassin("shadowstep"), gd) == {}


def test_beast_form_and_non_player_get_nothing():
    c = _assassin("shadowblade")
    c.beast_form = True
    assert combat.throat_cut_spec(c, gd) == {}
    c = _assassin("shadowstep")
    c.beast_form = True
    assert combat.lurk_spec(c, gd) == {} and not combat.lurk_can_enter(c, [_foe()], gd)
    assert combat.throat_cut_spec(_foe(), gd) == {} and combat.lurk_spec(_foe(), gd) == {}


def test_codex_lines_state_the_real_numbers():
    """遊戲內圖鑑的兩條說明寫的是真數字(60% / 20 體力 / 8 體力 / −30%),跟資料與常數對得上。"""
    texts = [b["li"] for sec in gd.codex.values() if isinstance(sec, dict) for b in sec.get("body", []) if "li" in b] \
        if isinstance(gd.codex, dict) else []
    if not texts:                                              # 圖鑑資料結構若為清單型,退回掃全部字串
        import json
        texts = re.findall(r'"li": "([^"]*)"', json.dumps(gd.codex, ensure_ascii=False))
    cut = next(t for t in texts if "影刃·割喉" in t)
    lurk = next(t for t in texts if "踏影·潛伏" in t)
    assert f"{round(CUT['hp_frac'] * 100)}%" in cut and f"耗 {CUT['fatigue']} 體力" in cut, cut
    assert f"耗 {LURK['upkeep']} 體力" in lurk and f"{round(formulas.LURK_HIT_PENALTY * 100)}%" in lurk, lurk


def test_stale_neighbour_descriptions_match_r71_rules():
    """順手修的過期說明:隱遁不閃避(R71)、連環踏影只在群戰(2 敵以上)免遞減。"""
    descs = {o["opt_id"]: o["desc"] for n in gd.mastery for o in n["options"]}
    assert "不閃避" in descs["vanish_art"] and "敵人照常攻擊" in descs["vanish_art"]
    assert "2 敵以上" in descs["relentless_shadow"] and "一對一" in descs["relentless_shadow"]


# ================================================================ N1 割喉:資格矩陣
def test_throat_cut_mode_matrix():
    c = _assassin("shadowblade")
    foe = _mark(_foe(hp=100))
    foe.health = 60                                          # 恰 = 60% → 處決(≤)
    assert combat.throat_cut_mode(c, foe, gd) == "execute"
    foe.health = 61
    assert combat.throat_cut_mode(c, foe, gd) is None, "血量門檻 60%:61% 不可處決"
    foe.health = 1
    assert combat.throat_cut_mode(c, foe, gd) == "execute"
    # 缺踉蹌 / 缺流血 → 不可用(弓只留踉蹌、匕首兩者皆留)
    assert combat.throat_cut_mode(c, _mark(_foe(hp=100), bleed=False), gd) is None
    nofoe = _mark(_foe(hp=100), stagger=False)
    nofoe.health = 10
    assert combat.throat_cut_mode(c, nofoe, gd) is None
    # 體力不足 / 未選 / 死者
    c.fatigue = CUT["fatigue"] - 1
    foe.health = 10
    assert combat.throat_cut_mode(c, foe, gd) is None
    c.fatigue = CUT["fatigue"]
    assert combat.throat_cut_mode(c, foe, gd) == "execute"
    assert combat.throat_cut_mode(_assassin(), foe, gd) is None
    dead = _mark(_foe(hp=100))
    dead.health = 0
    assert combat.throat_cut_mode(c, dead, gd) is None


def test_solo_boss_is_never_executed_only_rewounded():
    c = _assassin("shadowblade")
    for tid in ("werewolf_alpha", "dremora_lord", "ancient_dragon", "boethiah_champion", "fire_archmage"):   # 都是有血的 solo 首領(瘋癲化身 2026-12-11 起標無血肉,換成確定有血肉的焚心大法師)
        boss = combat.spawn_creature(gd, tid, RNG(1))
        assert combat._is_solo(boss, gd) and not combat._bloodless(boss, gd), tid
        _mark(boss)
        for hp in (boss.max_health, boss.max_health // 2, 1):    # 任何血量:都是「再劃一刀」、不是處決
            boss.health = hp
            assert combat.throat_cut_mode(c, boss, gd) == "wound", (tid, hp)
        boss.health = 1
        before = boss.health
        c.fatigue = c.max_fatigue
        res = combat.throat_cut(c, boss, gd, RNG(5))
        assert res["mode"] == "wound" and not res["killed"], res
        assert boss.health == before, "再劃一刀本身不造成直接傷害(傷害全在流血 DoT)→ 不碰任何傷害數字 / solo 夾限"
        assert c.fatigue == c.max_fatigue - CUT["fatigue"]


def test_bloodless_bodies_have_no_throat_to_cut():
    """R138b 現實邏輯:白骨 / 幽魂 / 構造體 / 元素 / 植物 / 不死〔含吸血鬼系〕(資料標 `bloodless`;~~= R139 rubric 的毒免疫之軀~~〔2026-12-11 與毒免疫分開:蛛類有血、吸血鬼與植物無血肉〕)無喉可割 ——
    即使帶著踉蹌與流血(本測試直接標記狀態;~~匕首偷襲殘響本身不分身軀~~〔2026-12-09 起殘響對這些身軀本來就不留流血,見 test_bloodless_sneak_bleed.py;這裡仍直接標記是為了驗割喉自己的閘〕)、血量再低、是不是首領,都不開放。"""
    c = _assassin("shadowblade")
    for tid in ("skeleton", "flame_atronach", "storm_atronach", "lich", "draugr", "dwarven_centurion", "spriggan",
                "mehrunes_dagon", "deathless_king", "grief_shade", "vampire_fledgling", "coven_patriarch"):
        foe = _mark(combat.spawn_creature(gd, tid, RNG(1)))
        foe.health = 1
        assert combat._bloodless(foe, gd), tid
        assert combat.throat_cut_mode(c, foe, gd) is None, tid
        f0 = c.fatigue
        assert combat.throat_cut(c, foe, gd, _Bomb()) == {"mode": None, "killed": False} and c.fatigue == f0, tid
    for tid in ("bandit", "dremora", "frost_troll", "werewolf_alpha", "bog_troll", "ogre"):    # 有血有喉(含部分毒抗的魔族 / 沼澤巨魔 / 狼人首領;吸血鬼系 2026-12-11 起改無血肉,不再當有血首領)
        foe = _mark(combat.spawn_creature(gd, tid, RNG(1)))
        foe.health = 1
        assert not combat._bloodless(foe, gd), tid
        assert combat.throat_cut_mode(c, foe, gd) in ("execute", "wound"), tid
    # ~~判準與毒傷害同源:在記憶體內把毒抗改成 100 → 立刻沒有喉嚨~~〔2026-12-11 更正:無血肉與毒免疫分開 —— 讀的是 bestiary 的 `bloodless` 旗標,
    # 毒抗改成 100 不影響有沒有喉嚨(毒蛛有血卻毒免疫);反過來標了旗標的才沒有喉嚨,見 test_bloodless_flag.py〕
    foe = _mark(_foe("bandit", hp=100))
    foe.health = 10
    assert combat.throat_cut_mode(c, foe, gd) == "execute"
    foe.resist = {**(foe.resist or {}), "poison": 100}
    assert combat.throat_cut_mode(c, foe, gd) == "execute"            # 毒免疫 ≠ 無血肉:照樣可割喉


def test_wound_reapplies_stagger_and_refreshes_the_same_bleed():
    c = _assassin("shadowblade", alchemy=80)
    boss = combat.spawn_creature(gd, "werewolf_alpha", RNG(1))
    magic.refresh_bleed(boss, 2, 1)                          # 一道快燒完的舊傷口
    magic.apply_control(boss, "stagger", gd, RNG(1), turns=1)
    # 踉蹌過期(只剩餘韻 → 仍可割),模擬「下一個行動」
    boss.active_effects[:] = [e for e in boss.active_effects if e["kind"] != "stagger"]
    assert not magic.is_staggered(boss) and combat.afflicted(boss, ("stagger",))
    res = combat.throat_cut(c, boss, gd, RNG(5))
    mag = formulas.sneak_bleed_magnitude(c.skill("sneak"), c.skill("alchemy"))
    assert res["mode"] == "wound" and res["bleed"] == mag
    assert magic.is_staggered(boss), "再劃一刀 = 重新施加踉蹌(軟控,solo 無免疫)"
    wounds = _bleeds(boss)
    assert len(wounds) == 1, "同一道傷口刷新、不疊第二道"
    assert wounds[0]["magnitude"] == mag and wounds[0]["turns"] == formulas.SNEAK_BLEED_TURNS
    magic.refresh_bleed(boss, 1, 1)                          # 刷新取較大值(不會被較弱的覆蓋)
    assert _bleeds(boss)[0]["magnitude"] == mag and _bleeds(boss)[0]["turns"] == formulas.SNEAK_BLEED_TURNS


# ================================================================ N1 割喉:實擲
def test_execute_is_certain_ignores_armor_and_credits_the_kill():
    c = _assassin("shadowblade")
    foe = _mark(_foe("dremora", hp=100))
    foe.armor_rating = 10 ** 4                               # 無視護甲與物抗
    foe.resist = {"physical": 0.9}
    foe.health = 55
    spy = []
    real_m, real_f = combat.momentum_on_kill, combat.fatigue_on_kill
    with _Patch((combat, "momentum_on_kill", lambda *a, **k: (spy.append("m"), real_m(*a, **k))[1]),
                (combat, "fatigue_on_kill", lambda *a, **k: (spy.append("f"), real_f(*a, **k))[1])):
        f0 = c.fatigue
        res = combat.throat_cut(c, foe, gd, _Bomb())         # 零 rng:任何 rng 呼叫都會炸
    assert res == {"mode": "execute", "killed": True}
    assert foe.health == 0 and not combat.is_alive(foe)
    assert c.fatigue == f0 - CUT["fatigue"]
    assert spy == ["m", "f"], "親手擊殺 → 氣勢 / 殺勢回體照算(與 resolve_attack 同一組呼叫)"


def test_unavailable_throat_cut_costs_nothing():
    c = _assassin("shadowblade")
    foe = _foe(hp=100)                                       # 沒踉蹌沒流血
    f0 = c.fatigue
    assert combat.throat_cut(c, foe, gd, _Bomb()) == {"mode": None, "killed": False}
    assert c.fatigue == f0 and foe.health == 100 and foe.active_effects == []


def test_window_is_the_next_action_only():
    """匕首偷襲沒殺掉 → 踉蹌 + 流血;經一個回合 tick(敵人階段後)窗口仍開 = 「下一個行動」;再 tick 一次就關。"""
    c = _assassin("shadowblade")
    for s in range(1, 12):
        foe = _foe(hp=10 ** 6, seed=s)
        ev = combat.resolve_attack(c, foe, gd, RNG(s), sneak_attack=True)
        if ev["hit"]:
            break
    else:
        raise AssertionError("找不到命中的種子")
    assert not ev["defender_dead"] and magic.has_bleed(foe) and combat.afflicted(foe, ("stagger",))
    foe.health = int(foe.max_health * 0.5)                   # 偷襲後血量已 ≤ 60%(模擬較脆的精英)
    assert combat.throat_cut_mode(c, foe, gd) == "execute"   # 偷襲同一回合內
    magic.tick_effects(foe, gd)                              # 回合末 tick 一次 = 輪到玩家的「下一個行動」
    assert combat.throat_cut_mode(c, foe, gd) == "execute", "窗口 = 偷襲後的下一個行動"
    magic.tick_effects(foe, gd)
    assert combat.throat_cut_mode(c, foe, gd) is None, "再過一個回合 → 餘韻消失、窗口關閉"


def test_bow_sneak_leaves_no_bleed_so_archers_cannot_cut():
    c = _assassin("shadowblade", weapon="long_bow")
    for s in range(1, 12):
        foe = _foe(hp=10 ** 6, seed=s)
        ev = combat.resolve_attack(c, foe, gd, RNG(s), sneak_attack=True)
        if ev["hit"]:
            break
    assert ev["hit"] and combat.afflicted(foe, ("stagger",)) and not magic.has_bleed(foe)
    foe.health = 10
    assert combat.throat_cut_mode(c, foe, gd) is None, "弓的偷襲只留踉蹌 → 沒有流血、割不了喉(弓手走踏影·潛伏)"


# ================================================================ N1 割喉:選單 / 戰鬥接線 / 超重
def test_menu_offers_throat_cut_only_when_some_enemy_is_cuttable_and_says_the_numbers():
    c = _assassin("shadowblade")
    weak = _mark(_foe(hp=100, seed=1))
    weak.health = 50
    full = _mark(_foe(hp=100, seed=2))
    opts = _menu_keys(c, [weak, full])
    label = opts["throat_cut"]
    assert "割喉" in label and "60%" in label and "20" in label and "處決" in label and "再劃一刀" in label, label
    assert main._COMBAT_BUCKETS["throat_cut"] == "攻擊"
    assert "throat_cut" not in _menu_keys(c, [full]), "沒有任何敵人割得下去 → 不列(預覽 = 實擲:同 throat_cut_mode)"
    assert "throat_cut" not in _menu_keys(_assassin(), [weak]), "未選 → 不列"
    c.fatigue = 5
    assert "throat_cut" not in _menu_keys(c, [weak]), "體力不足 → 不列"
    boss = _mark(combat.spawn_creature(gd, "werewolf_alpha", RNG(1)))
    assert "throat_cut" in _menu_keys(_assassin("shadowblade"), [boss]), "solo 首領也列(動作 = 再劃一刀)"


def test_choose_action_offers_only_cuttable_targets():
    c = _assassin("shadowblade")
    weak = _mark(_foe(hp=100, seed=1))
    weak.health = 50
    full = _mark(_foe(hp=100, seed=2))
    st = GameState(player=c, rng=RNG(1), time=GameTime())
    picks = iter(["throat_cut"])
    orig = ui.menu

    def _fake(title, options, *a, **k):
        try:
            return next(picks)
        except StopIteration:
            return options[0][0]
    ui.menu = _fake
    try:
        act = main._choose_combat_action(st, gd, [full, weak], [])
    finally:
        ui.menu = orig
    assert act["type"] == "throat_cut" and act["target"] is weak, act


def test_cost_scales_with_overweight_and_label_gate_and_deduction_agree():
    foe = _mark(_foe(hp=100))
    foe.health = 40
    for o in (0.0, 0.5, 1.0):
        with _over(o):
            c = _assassin("shadowblade")
            want = _want(CUT["fatigue"], o)
            assert combat.throat_cut_spec(c, gd)["fatigue"] == want
            assert f"耗 {want} 體力" in _menu_keys(c, [foe])["throat_cut"]            # 標籤
            c.fatigue = want - 1
            assert combat.throat_cut_mode(c, foe, gd) is None                         # 閘:差 1 點就不開
            c.fatigue = want + 3
            f = _mark(_foe(hp=100))
            f.health = 40
            combat.throat_cut(c, f, gd, _Bomb())
            assert c.fatigue == 3, (o, c.fatigue)                                      # 扣除 = 標籤


def test_run_battle_throat_cut_executes_and_wins():
    c = _assassin("shadowblade")
    foe = _mark(_foe(hp=100))
    foe.health = 50
    seen = {}

    def script(i, foes):
        if i == 1:
            seen["f0"] = c.fatigue
            return {"type": "throat_cut", "target": foes[0]}
    res, rounds = _drive(c, script, [foe], alerted=False)
    assert res == "victory" and rounds == 1 and foe.health == 0, (res, rounds, foe.health)
    assert not any(e.get("kind") == "lurk" for e in c.active_effects)


def test_run_battle_throat_cut_on_solo_boss_rewounds_and_keeps_fighting():
    c = _assassin("shadowblade")
    boss = _mark(combat.spawn_creature(gd, "werewolf_alpha", RNG(2)))
    hp0 = boss.health
    seen = {}

    def script(i, foes):
        if i == 1:
            return {"type": "throat_cut", "target": foes[0]}
        if i == 2:
            seen["alive"] = combat.is_alive(foes[0])
            seen["bleed"] = list(_bleeds(foes[0]))
    res, rounds = _drive(c, script, [boss], alerted=False)
    assert seen["alive"] and len(seen["bleed"]) == 1, seen
    assert boss.health >= hp0 - 3 * 20 and combat.is_alive(boss), "首領沒被處決,只多挨流血"


# ================================================================ M1 潛伏:getter / 閘 / 分類 / 檢定
def test_lurk_cost_scales_with_overweight():
    for o in (0.0, 0.5, 1.0):
        with _over(o):
            assert combat.lurk_spec(_assassin("shadowstep"), gd)["upkeep"] == _want(LURK["upkeep"], o)


def test_cannot_enter_lurk_with_a_solo_boss_alive():
    c = _assassin("shadowstep")
    grunts = [_foe(seed=1), _foe(seed=2)]
    boss = combat.spawn_creature(gd, "werewolf_alpha", RNG(1))
    assert combat.lurk_can_enter(c, grunts, gd)
    assert not combat.lurk_can_enter(c, grunts + [boss], gd), "首領死咬,躲不了"
    boss.health = 0
    assert combat.lurk_can_enter(c, grunts + [boss], gd), "首領已死 → 不再擋"
    assert not combat.lurk_can_enter(_assassin("shadowblade"), grunts, gd) and not combat.lurk_can_enter(_assassin(), grunts, gd)


def test_quiet_action_classification():
    foes = [_foe(seed=1), _foe(seed=2)]
    q = lambda act: combat.lurk_quiet_action(act, gd, foes)
    # 安靜動作:喝藥 / 塗毒 / 自身·友方目標的非敵對法術
    assert q({"type": "item", "item_id": "healing_potion"}) and q({"type": "coat", "item_id": POISON})
    assert q({"type": "cast", "spell_id": "oakflesh"}) and q({"type": "cast", "spell_id": "heal", "target": None})
    assert q({"type": "cast", "spell_id": "conjure_familiar"}), "召喚也是自身目標 → 安靜"
    ally = _foe(seed=9)
    assert q({"type": "cast", "spell_id": "heal_other", "target": ally}) and q({"type": "cast", "spell_id": "healing_circle"})
    for sid in ("renewal", "ironflesh", "flame_blade", "bound_sword", "conjure_dremora", "ward", "restore_mind", "rally",
                "regen_aura", "ward_ally", "consecration"):
        assert q({"type": "cast", "spell_id": sid, "cast_ok": True}), f"{sid}:有戰鬥效果的自身 / 友方法術 → 安靜"
    # 審查 F2:沒有戰鬥效果的自身法術、只在身上有東西可除時才有效的驅散 / 淨疫、失敗的施法 —— 一律現身(沒有專門的等待動作)
    for sid in ("feather", "telekinesis", "detect_life", "charm", "invisibility", "dispel", "cure_disease"):
        assert not q({"type": "cast", "spell_id": sid}), f"{sid}:沒有戰鬥效果 → 不算安靜動作"
    assert not q({"type": "cast", "spell_id": "oakflesh", "cast_ok": False}), "失敗的施法(無屍體 / 靈魂不足…)沒有效果 → 現身"
    # 現身動作:對敵法術 / 範圍法術 / 自身目標卻實際指向敵人 / 其餘一律現身
    assert not q({"type": "cast", "spell_id": "flames", "target": foes[0]})
    assert not q({"type": "cast", "spell_id": "fire_storm"}), "target=all 是敵對範圍"
    assert not q({"type": "cast", "spell_id": "oakflesh", "target": foes[0]}), "法術目標欄是自身、行動卻指向敵人 → 敵對"
    for t in ("attack", "aimed", "crippling", "skirmish", "volley", "vanish", "guard", "rest", "flee", "power",
              "racial_power", "reckless", "release", "throat_cut", "incapacitated", "standard", "rally"):
        assert not q({"type": t}), t


def test_hold_chance_is_the_vanish_formula_with_rounds_as_used_and_a_horde_cliff():
    c = _assassin("shadowstep", acrobatics=40)
    for n in (1, 2, 3, 4, 5):
        for rounds in (0, 1, 2, 3):
            e = {"kind": "lurk", "turns": combat.PERSISTENT_TURNS, "rounds": rounds, "held": False}
            c.active_effects[:] = [e]
            want = formulas.restealth_chance(100, c.skill("acrobatics"), n, rounds, False, 0.0)
            assert combat.lurk_hold_chance(c, n) == want, (n, rounds)
    c.active_effects[:] = [{"kind": "lurk", "turns": combat.PERSISTENT_TURNS, "rounds": 0, "held": False}]
    assert combat.lurk_hold_chance(c, 4) <= 0.10 and combat.lurk_hold_chance(c, 5) <= 0.10, "≥4 敵幾乎撐不住(大群反制)"
    assert combat.lurk_hold_chance(c, 1) > 0.80 > combat.lurk_hold_chance(c, 3)
    # 不與連環踏影 / 翻滾綁死:同一個檢定不吃 relentless 與 vanish_floor
    r = _assassin("shadowstep", acrobatics=100)
    mastery.choose(r, gd, "sneak_75", "relentless_shadow")
    mastery.choose(r, gd, "acrobatics_75", "tumble")
    r.active_effects[:] = [{"kind": "lurk", "turns": combat.PERSISTENT_TURNS, "rounds": 3, "held": False}]
    assert combat.lurk_hold_chance(r, 5) == formulas.restealth_chance(100, 100, 5, 3, False, 0.0) <= 0.05 + 1e-9


def test_resolve_round_held_found_none():
    c = _assassin("shadowstep")
    foes = [_foe(seed=1)]
    assert combat.lurk_resolve_round(c, foes, _Bomb()) == "none", "不在潛伏 → 不擲 rng"
    combat.lurk_enter(c)
    assert combat.has_lurk(c) and not combat.lurk_held(c) and combat.lurk_rounds(c) == 0
    combat.lurk_enter(c)
    assert len([e for e in c.active_effects if e["kind"] == "lurk"]) == 1, "冪等:不疊第二份"
    seq = _Seq(True, True, False)
    assert combat.lurk_resolve_round(c, foes, seq) == "held"
    assert combat.lurk_held(c) and combat.lurk_rounds(c) == 1
    combat.lurk_clear_held(c)
    assert not combat.lurk_held(c) and combat.has_lurk(c) and combat.lurk_rounds(c) == 1
    assert combat.lurk_resolve_round(c, foes, seq) == "held" and combat.lurk_rounds(c) == 2
    assert len(seq.calls) == 2 and seq.calls[1] < seq.calls[0], "每多潛伏一回合,維持機率遞減(used = 已潛伏回合數)"
    assert combat.lurk_resolve_round(c, foes, seq) == "found"
    assert not combat.has_lurk(c), "失守 → 潛伏結束"


def test_upkeep_payment_reports_unaffordable():
    c = _assassin("shadowstep")
    c.fatigue = 20
    assert combat.lurk_pay_upkeep(c, gd) and c.fatigue == 12
    c.fatigue = 7
    assert not combat.lurk_pay_upkeep(c, gd) and c.fatigue == 7, "付不起 → 回 False(呼叫端結束潛伏)、且不扣剩餘體力(審查 F3)"
    c.fatigue = LURK["upkeep"]
    assert combat.lurk_pay_upkeep(c, gd) and c.fatigue == 0, "邊界:體力恰等於維持費 = 付得起,付完剩 0(審查變異 N12)"
    c.fatigue = LURK["upkeep"] - 1
    assert not combat.lurk_pay_upkeep(c, gd) and c.fatigue == LURK["upkeep"] - 1
    assert not combat.lurk_pay_upkeep(_assassin(), gd), "未選 → False"


def test_lurk_is_battle_local():
    assert combat.LURK_KIND == "lurk" and combat.LURK_KIND in combat.BATTLE_LOCAL_KINDS
    assert "lurk" in ui._STATUS_TAG and "lurk" in ui._BUFF_KINDS, "HUD 看得到潛伏狀態"


# ================================================================ M1 潛伏:命中鏈 / 目標挑選
def _chain(attacker, defender, base):
    with _Patch((formulas, "hit_chance", lambda *a, **k: base)):
        return combat._hit_chain(attacker, defender, 50, 1.0, {}, 1.0, False, 0.0, 0.0)


def test_held_lurk_cuts_enemy_hit_chance_by_exactly_the_stagger_amount_and_floors_at_five_percent():
    c = _assassin("shadowstep")
    foe = _foe()
    assert formulas.LURK_HIT_PENALTY == formulas.STAGGER_HIT_PENALTY == 0.30
    base = _chain(foe, c, 0.8)
    combat.lurk_enter(c)
    assert _chain(foe, c, 0.8) == base, "進入潛伏但本輪還沒維持(held=False)→ 不減"
    c.active_effects[-1]["held"] = True
    assert abs(_chain(foe, c, 0.8) - (base - 0.30)) < 1e-9
    assert _chain(foe, c, 0.2) == 0.05, "夾 0.05 地板(同踉蹌 / 遲緩 / 凍麻)"
    other = _foe(seed=7)
    assert _chain(foe, other, 0.8) == base, "只動玩家的防守側;怪對怪不受影響"
    assert _chain(c, foe, 0.8) == _chain(c, foe, 0.8), "玩家出手不受潛伏影響(潛伏只管被打)"


def test_held_lurk_shifts_enemy_aggro_to_allies_but_not_otherwise():
    c = _assassin("shadowstep")
    allies = [_foe(seed=5)]

    def player_share(held):
        c.active_effects[:] = []
        if held is not None:
            combat.lurk_enter(c)
            c.active_effects[-1]["held"] = held
        return sum(combat.pick_player_side_target(c, allies, RNG(s)) is c for s in range(4000)) / 4000
    assert abs(player_share(None) - 0.55) < 0.03
    assert abs(player_share(False) - 0.55) < 0.03, "潛伏中但本輪沒維持成功 → 不變"
    assert abs(player_share(True) - formulas.LURK_PLAYER_AGGRO) < 0.03 and formulas.LURK_PLAYER_AGGRO == 0.15
    c.active_effects[:] = []
    combat.lurk_enter(c)
    c.active_effects[-1]["held"] = True
    assert all(combat.pick_player_side_target(c, [], RNG(s)) is c for s in range(50)), "沒有友方 → 一律打你"
    seq = _Seq(True)
    combat.pick_player_side_target(c, allies, seq)
    assert seq.calls == [0.15], "rng 呼叫順序不變,只換機率"
    c.active_effects[:] = []
    seq = _Seq(True)
    combat.pick_player_side_target(c, allies, seq)
    assert seq.calls == [0.55], "未潛伏 → 與舊版逐位元組同"


# ================================================================ M1 潛伏:選單
def test_menu_chips_only_while_lurking_and_vanish_label_promises_lurk_only_when_it_applies():
    foes = [_foe(seed=1), _foe(seed=2)]
    base = _assassin("shadowstep")
    inventory.add_item(base, "healing_potion", 2)
    inventory.add_item(base, POISON, 1)
    off = _menu_keys(base, foes)
    assert all("潛伏" not in label for label in off.values() if label != off["vanish"]), "沒進潛伏 → 其餘選項零變化"
    assert "成功可潛伏" in off["vanish"]
    assert "coat" not in off, "塗毒只在潛伏中開放"
    # 其他構築:沒有任何潛伏字樣
    other = _assassin("shadowblade")
    inventory.add_item(other, "healing_potion", 1)
    assert all("潛伏" not in label for label in _menu_keys(other, foes).values())
    # 首領在場 → 不承諾潛伏
    boss = combat.spawn_creature(gd, "werewolf_alpha", RNG(1))
    assert "成功可潛伏" not in _menu_keys(base, foes + [boss])["vanish"]
    # 潛伏中:喝藥 / 塗毒標維持機率與維持費(預覽 = 實擲:機率走 lurk_hold_chance、維持費走 lurk_spec)
    combat.lurk_enter(base)
    on = _menu_keys(base, foes)
    pct = ui.pct(combat.lurk_hold_chance(base, 2))
    assert f"潛伏維持{pct}%" in on["item"] and "耗8體" in on["item"], on["item"]
    assert "coat" in on and f"潛伏維持{pct}%" in on["coat"] and main._COMBAT_BUCKETS["coat"] == "應變"
    fists = _assassin("shadowstep")
    fists.weapon = "fists"
    inventory.add_item(fists, POISON, 1)
    combat.lurk_enter(fists)
    assert "coat" not in _menu_keys(fists, foes), "徒手沒有刃口可塗"


def test_archer_skirmish_label_promises_lurk_only_when_it_applies():
    """弓手散兵走位成功的隱遁也能進潛伏 → 標籤與隱遁選項同口徑(預覽 = 實擲);沒選踏影 / 首領在場 → 標籤與舊版逐字相同。"""
    foes = [_foe(seed=1), _foe(seed=2)]

    def label(choice, extra=()):
        c = _assassin(choice, weapon="long_bow", marksman=50)
        mastery.choose(c, gd, "marksman_50", "skirmish_shot")
        return _menu_keys(c, list(foes) + list(extra))["skirmish"]
    assert label("shadowstep") == "散兵走位（射一箭後遁走·成功可潛伏)"
    assert label("shadowblade") == "散兵走位（射一箭後遁走)" == label(None), "沒選踏影 → 與舊標籤逐字相同"
    boss = combat.spawn_creature(gd, "werewolf_alpha", RNG(1))
    assert label("shadowstep", [boss]) == "散兵走位（射一箭後遁走)", "首領在場 → 進不了潛伏,不承諾"


def test_cast_option_warns_when_lurking():
    c = _assassin("shadowstep")
    c.spells = ["flames", "oakflesh"]
    c.magicka = c.max_magicka = 200
    foes = [_foe(seed=1)]
    assert "潛伏" not in _menu_keys(c, foes)["cast"]
    combat.lurk_enter(c)
    label = _menu_keys(c, foes)["cast"]
    assert "潛伏維持" in label and "僅療傷 / 護盾 / 增益 / 召喚類法術不現身" in label, label


# ================================================================ M1 潛伏:真實 run_battle
def _lurk_battle(script, foes=None, patch_hold=None, fatigue=None, extra=None, seed=3, setup=None):
    """alerted 開場(無先機)→ 腳本。try_vanish 打樁成必成功(進入潛伏);patch_hold 打樁維持機率(1.0 / 0.0)。"""
    c = _assassin("shadowstep")
    inventory.add_item(c, "healing_potion", 3)
    if setup:
        setup(c)
    foes = foes or [_foe("bandit", hp=10 ** 6, seed=4)]
    patches = [(combat, "try_vanish", lambda *a, **k: True)]
    if patch_hold is not None:
        patches.append((combat, "lurk_hold_chance", lambda *a, **k: patch_hold))
    log = {"attacks": [], "foe_swings": [], "calls": []}
    real = combat.resolve_attack

    def spy(att, dfn, gamedata, rng, *a, **k):
        if att is c:
            log["attacks"].append(bool(k.get("sneak_attack")))
        elif dfn is c:
            log["foe_swings"].append({"held": combat.lurk_held(c), "ovx": combat._overextended(c)})
        return real(att, dfn, gamedata, rng, *a, **k)
    real_pay = combat.lurk_pay_upkeep
    patches += [(combat, "resolve_attack", spy),
                (combat, "lurk_pay_upkeep", lambda *a, **k: (log["calls"].append("pay"), real_pay(*a, **k))[1])]
    if fatigue is not None:
        c.fatigue = fatigue
    with _Patch(*patches):
        res, rounds = _drive(c, lambda i, f: script(i, f, c, log), foes, alerted=True, rng_seed=seed)
    return c, foes, log, res


def test_vanish_success_enters_lurk_quiet_action_keeps_the_opening_and_attack_is_a_sneak_hit():
    state = {}

    def script(i, foes, c, log):
        state[i] = {"lurk": combat.has_lurk(c), "rounds": combat.lurk_rounds(c), "pays": len(log["calls"]),
                    "fat": c.fatigue}
        if i == 1:
            return {"type": "vanish"}
        if i == 2:
            return {"type": "item", "item_id": "healing_potion"}
        if i == 3:
            return {"type": "attack", "target": foes[0]}
    c, foes, log, res = _lurk_battle(script, patch_hold=1.0)
    assert state[2] == {"lurk": True, "rounds": 0, "pays": 0, "fat": state[2]["fat"]}, "隱遁成功 → 下一個行動開始時已在潛伏"
    assert state[3]["lurk"] and state[3]["rounds"] == 1 and state[3]["pays"] == 1, "安靜動作:維持成功、付維持費、潛伏延續"
    assert log["attacks"] and log["attacks"][0] is True, "潛伏中出手 = 偷襲(先機沒因喝藥而消失)"
    assert state[4]["lurk"] is False, "出手 → 潛伏結束(現身)"
    held_swings = [s for s in log["foe_swings"] if s["held"]]
    assert held_swings, "維持成功的那一輪,敵人出手時 held 旗標為真(命中 −0.30 / 打友方機率換算都讀它)"
    assert not any(e.get("kind") == "lurk" for e in c.active_effects), "離戰整包清、不殘留"


def test_found_ends_lurk_loses_the_opening_and_the_enemy_phase_is_an_ambush():
    state = {}

    def script(i, foes, c, log):
        state[i] = {"lurk": combat.has_lurk(c)}
        if i == 1:
            return {"type": "vanish"}
        if i == 2:
            return {"type": "item", "item_id": "healing_potion"}
        if i == 3:
            return {"type": "attack", "target": foes[0]}
    c, foes, log, res = _lurk_battle(script, patch_hold=0.0)
    assert state[3]["lurk"] is False, "失守 → 潛伏結束"
    assert log["foe_swings"][1]["ovx"] is True, "這一輪敵人攻擊視為突襲(閃避 / 格擋不計;沿用 R191 的 overextended)"
    assert log["foe_swings"][0]["ovx"] is False and log["foe_swings"][2]["ovx"] is False, "只有那一輪;不跨回合"
    assert log["attacks"] and log["attacks"][0] is False, "先機消失:下一擊是普通攻擊"
    assert not any(e.get("kind") == "overextended" for e in c.active_effects)


def test_unaffordable_upkeep_ends_lurk_without_an_ambush_or_a_hold_roll():
    rolled = []

    def script(i, foes, c, log):
        if i == 1:
            return {"type": "vanish"}
        if i == 2:
            c.fatigue = 3                                   # 付不起維持費
            return {"type": "item", "item_id": "healing_potion"}
        if i == 3:
            return {"type": "attack", "target": foes[0]}
    with _Patch((combat, "lurk_resolve_round", lambda *a, **k: rolled.append(1) or "held")):
        c, foes, log, res = _lurk_battle(script)
    assert not rolled, "付不起 → 不擲維持檢定"
    assert all(not s["ovx"] for s in log["foe_swings"]), "體力不繼不算被搜出 → 沒有突襲"
    assert log["attacks"] and log["attacks"][0] is False, "潛伏結束 → 先機隨之消失(同舊規則:喝藥後先機本來就沒了)"


def test_solo_boss_present_means_no_lurk_after_a_successful_vanish():
    boss = combat.spawn_creature(gd, "werewolf_alpha", RNG(2))
    state = {}

    def script(i, foes, c, log):
        state[i] = combat.has_lurk(c)
        if i == 1:
            return {"type": "vanish"}
    _lurk_battle(script, foes=[boss], patch_hold=1.0)
    assert state[2] is False, "首領在場 → 隱遁照舊(只重得先機),不進潛伏"


def test_revanish_while_lurking_keeps_the_lurk_and_is_not_a_quiet_round():
    state = {}

    def script(i, foes, c, log):
        state[i] = {"lurk": combat.has_lurk(c), "rounds": combat.lurk_rounds(c), "pays": len(log["calls"])}
        if i in (1, 3):
            return {"type": "vanish"}
        if i == 2:
            return {"type": "item", "item_id": "healing_potion"}
    c, foes, log, res = _lurk_battle(script, patch_hold=1.0)
    assert state[3] == {"lurk": True, "rounds": 1, "pays": 1}
    assert state[4]["lurk"] is True and state[4]["rounds"] == 1 and state[4]["pays"] == 1, \
        "潛伏中再度隱遁成功 = 重新藏好:潛伏延續、已潛伏回合不重置、這一輪不算安靜動作(不付維持費)"


def test_archer_skirmish_success_enters_lurk_and_a_successful_skirmish_while_lurking_keeps_it():
    c = _assassin("shadowstep", weapon="long_bow", marksman=50)
    mastery.choose(c, gd, "marksman_50", "skirmish_shot")
    foes = [_foe(hp=10 ** 6, seed=4), _foe(hp=10 ** 6, seed=5)]
    state = {}

    def script(i, fs):
        state[i] = {"lurk": combat.has_lurk(c), "rounds": combat.lurk_rounds(c)}
        if i in (1, 3):
            return {"type": "skirmish", "target": fs[0]}
        if i == 2:
            return {"type": "item", "item_id": "healing_potion"}
    inventory.add_item(c, "healing_potion", 2)
    with _Patch((combat, "try_vanish", lambda *a, **k: True), (combat, "lurk_hold_chance", lambda *a, **k: 1.0)):
        _drive(c, script, foes, alerted=True)
    assert state[2]["lurk"] is True, "散兵走位的隱遁成功 → 進入潛伏"
    assert state[3] == {"lurk": True, "rounds": 1}, "潛伏中喝藥維持(已潛伏 1 回合)"
    assert state[4] == {"lurk": True, "rounds": 1}, "潛伏中再度散兵走位成功 = 延續(不被『非安靜動作』清掉、回合數不重置)"


def test_hostile_or_loud_actions_end_the_lurk():
    for act in ({"type": "guard"}, {"type": "rest"}):
        state = {}

        def script(i, foes, c, log, act=act):
            state[i] = combat.has_lurk(c)
            if i == 1:
                return {"type": "vanish"}
            if i == 2:
                return dict(act)
        _lurk_battle(script, patch_hold=1.0)
        assert state[2] is True and state[3] is False, act


def test_self_buff_spell_is_quiet_but_attack_spell_is_not():
    def setup(c):
        c.spells = ["flames", "oakflesh"]
        c.magicka = c.max_magicka = 300
    for spell, target, still in (("oakflesh", None, True), ("flames", "foe", False)):
        state = {}

        def script(i, foes, c, log, spell=spell, target=target):
            state[i] = combat.has_lurk(c)
            if i == 1:
                return {"type": "vanish"}
            if i == 2:
                return {"type": "cast", "spell_id": spell, "target": foes[0] if target else None}
        _lurk_battle(script, patch_hold=1.0, setup=setup)
        assert state[2] is True and state[3] is still, (spell, state)


def test_coat_action_applies_poison_and_counts_as_a_quiet_round():
    state = {}

    def setup(c):
        inventory.add_item(c, POISON, 1)

    def script(i, foes, c, log):
        state[i] = {"lurk": combat.has_lurk(c), "pays": len(log["calls"]), "coat": getattr(c, "weapon_poison", None)}
        if i == 1:
            return {"type": "vanish"}
        if i == 2:
            return {"type": "coat", "item_id": POISON}
    c, foes, log, res = _lurk_battle(script, patch_hold=1.0, setup=setup)
    assert state[2]["coat"] is None and state[3]["coat"] is not None, "塗毒成功:刃口上有毒(複用備戰階段的 inventory.coat_weapon)"
    assert state[3]["lurk"] and state[3]["pays"] == 1, "塗毒 = 安靜動作:維持成功、付維持費"
    assert inventory.count_item(c, POISON) == 0, "毒藥被消耗"


# ================================================================ 走真實選單的整合(不繞過 _choose_combat_action)
def _menu_driven_battle(picks, foes, setup=None, patch_hold=1.0, carry_allies=None, on_menu=None, rng_seed=3):
    """真實 `_choose_combat_action` + 真實 `run_battle`:fake `ui.menu` 依 picks 每個回合給一串答案(一個主選單 key,
    其後若彈出子選單〔藥水 / 毒藥 / 目標〕就取第一項);同時記下每個回合主選單看到的 {key: 標籤}。"""
    c = _assassin("shadowstep")
    inventory.add_item(c, "healing_potion", 3)
    inventory.add_item(c, POISON, 1)
    if setup:
        setup(c)
    st = GameState(player=c, rng=RNG(rng_seed), time=GameTime())
    seen, rounds, sneak_flags, poisoned = [], iter(picks), [], []
    state = {"main": True}
    orig_menu, real = ui.menu, combat.resolve_attack

    def fake(title, options, *a, **k):
        keys = [o[0] for o in options]
        if state["main"] and "flee" in keys:                     # 主選單(一定有逃跑)
            seen.append({o[0]: o[1] for o in options})
            want = next(rounds, "flee")
            state["main"] = False
            return want if want in keys else "flee"
        return options[0][0]                                    # 子選單:第一項
    def spy(att, dfn, gamedata, rng, *a, **k):
        if att is c:
            sneak_flags.append(bool(k.get("sneak_attack")))
            poisoned.append(getattr(c, "weapon_poison", None) is not None)   # 出手當下刃口上有沒有毒
        return real(att, dfn, gamedata, rng, *a, **k)
    real_choose = main._choose_combat_action     # 每回合重新呼叫選單 → 在 choose 包裝裡重設「主選單」旗標

    def choose(*a, **k):
        state["main"] = True
        if on_menu is not None:
            on_menu(c, foes)              # 選單呼叫當下(玩家出手前)的觀察點
        return real_choose(*a, **k)
    ui.menu, main._choose_combat_action, combat.resolve_attack = fake, choose, spy
    patches = [(combat, "try_vanish", lambda *a, **k: True), (combat, "try_flee", lambda *a, **k: True)]
    if patch_hold is not None:
        patches.append((combat, "lurk_hold_chance", lambda *a, **k: patch_hold))
    try:
        with _Patch(*patches):
            res = main.run_battle(st, gd, foes, alerted=True, carry_allies=carry_allies)
    finally:
        ui.menu, main._choose_combat_action, combat.resolve_attack = orig_menu, real_choose, real
    return c, res, seen, sneak_flags, poisoned


def test_real_menu_path_vanish_then_quiet_potion_then_sneak_attack_then_flee():
    foe = _foe("bandit", hp=10 ** 6, seed=4)
    c, res, seen, sneak, _p = _menu_driven_battle(["vanish", "item", "attack", "flee"], [foe])
    assert res == "fled", res
    assert "成功可潛伏" in seen[0]["vanish"], "進入潛伏前,隱遁選項就說明成功可潛伏"
    assert "潛伏" not in seen[0].get("item", ""), "還沒進潛伏 → 用藥選項是平常樣子"
    assert "潛伏維持" in seen[1]["item"] and "耗8體" in seen[1]["item"], seen[1]["item"]
    assert "coat" in seen[1] and "潛伏維持" in seen[1]["coat"], "潛伏中且身上有毒藥 → 列出塗毒(戰鬥內的新入口)"
    assert sneak and sneak[0] is True, "潛伏中喝完藥再出手 = 偷襲(先機沒丟)"
    assert "coat" in seen[2], "出手那一回合的選單仍在潛伏中(出手 = 偷襲,然後才現身)"
    assert "coat" not in seen[3], "出手後潛伏結束 → 塗毒入口跟著收起來"
    assert "潛伏維持" not in "".join(seen[3].values()), "潛伏結束後,用藥 / 施法選項回到平常樣子(隱遁選項的「成功可潛伏」說明照舊)"
    assert not any(e.get("kind") == "lurk" for e in c.active_effects)


def test_real_menu_path_coat_during_lurk_applies_the_poison():
    foe = _foe("bandit", hp=10 ** 6, seed=4)
    c, res, seen, sneak, poisoned = _menu_driven_battle(["vanish", "coat", "attack", "flee"], [foe])
    assert res == "fled" and sneak and sneak[0] is True, (res, sneak)
    assert poisoned[0] is True, "塗毒走真實選單 → 子選單挑到毒藥 → 戰鬥內塗上刃口,出手時刃上有毒(且仍是偷襲)"
    assert inventory.count_item(c, POISON) == 0


def test_real_menu_path_throat_cut_executes_through_the_menu():
    c0 = _assassin("shadowblade")
    foe = _mark(_foe("bandit", hp=100))
    foe.health = 40
    st = GameState(player=c0, rng=RNG(3), time=GameTime())
    picks = iter(["throat_cut"])
    orig_menu = ui.menu
    ui.menu = lambda title, options, *a, **k: next(picks, None) if "flee" in [o[0] for o in options] else options[0][0]
    try:
        res = main.run_battle(st, gd, [foe], alerted=False)
    finally:
        ui.menu = orig_menu
    assert res == "victory" and foe.health == 0, (res, foe.health)


# ================================================================ 對抗審查(2026-12-07,Sonnet 獨立審查員)回報的缺口 —— 修正後的回歸守衛
def test_every_self_or_ally_spell_kind_is_classified_exactly_once():
    """審查 F2 的分類守衛:spells.json 所有自身 / 友方目標法術的 effect.kind 必須明確歸入「安靜」或「現身」其一(不重疊、不漏、
    集合內無孤兒);新增法術類別時強迫在 combat.LURK_QUIET_SPELL_KINDS / LURK_LOUD_SPELL_KINDS 擇一,不會默默落入某一邊。"""
    kinds = {(sp.get("effect") or {}).get("kind") for sp in gd.spells.values() if sp.get("target") in ("self", "ally", "allies")}
    quiet, loud = combat.LURK_QUIET_SPELL_KINDS, combat.LURK_LOUD_SPELL_KINDS
    assert not (quiet & loud), quiet & loud
    assert kinds <= (quiet | loud), f"未分類的法術類別:{sorted(kinds - (quiet | loud))}"
    assert (quiet | loud) <= kinds, f"集合內有已不存在的類別:{sorted((quiet | loud) - kinds)}"
    for sid, sp in gd.spells.items():     # 對敵 / 範圍法術永遠現身
        if sp.get("target") in ("enemy", "all"):
            assert not combat.lurk_quiet_action({"type": "cast", "spell_id": sid, "cast_ok": True}, gd, []), sid


def _spell_battle(spell_id, picks_spell_target=False):
    """潛伏中施放 spell_id 一次,回傳 (施放後潛伏還在嗎, 該施法是否成功)。"""
    state = {}

    def setup(c):
        c.spells = [spell_id]
        c.magicka = c.max_magicka = 400

    def script(i, foes, c, log):
        state[i] = combat.has_lurk(c)
        if i == 1:
            return {"type": "vanish"}
        if i == 2:
            return {"type": "cast", "spell_id": spell_id, "target": foes[0] if picks_spell_target else None}
    _lurk_battle(script, patch_hold=1.0, setup=setup)
    return state[3]


def test_battle_level_no_wait_action_utility_spells_and_failed_casts_end_the_lurk():
    assert _spell_battle("oakflesh") is True, "有戰鬥效果的自身法術 = 安靜動作,潛伏延續"
    assert _spell_battle("conjure_dremora") is True
    for sid in ("feather", "invisibility", "telekinesis", "charm", "detect_life"):
        assert _spell_battle(sid) is False, f"{sid}:沒有戰鬥效果的法術不能拿來空等"
    assert _spell_battle("reanimate_corpse") is False, "失敗的施法(周圍沒有屍體,免法力)不能拿來空等"


def test_menu_tells_the_truth_when_fatigue_cannot_pay_the_upkeep():
    """審查 F3:付不起維持費 → 選了不擲維持、潛伏直接結束;標籤必須如實說,不再標一個不會發生的機率與耗體。"""
    foes = [_foe(seed=1), _foe(seed=2)]
    c = _assassin("shadowstep")
    inventory.add_item(c, "healing_potion", 1)
    inventory.add_item(c, POISON, 1)
    c.spells = ["oakflesh"]
    c.magicka = c.max_magicka = 100
    combat.lurk_enter(c)
    up = LURK["upkeep"]
    c.fatigue = up                                       # 邊界:恰付得起 → 照常標維持機率
    on = _menu_keys(c, foes)
    for key in ("item", "cast", "coat"):
        assert "潛伏維持" in on[key] and f"耗{up}體" in on[key] and "體力不足" not in on[key], (key, on[key])
    c.fatigue = up - 1                                   # 差 1 點 → 如實說潛伏將結束
    low = _menu_keys(c, foes)
    for key in ("item", "cast", "coat"):
        assert "體力不足" in low[key] and "潛伏將結束" in low[key] and "潛伏維持" not in low[key], (key, low[key])


def test_vanish_label_while_lurking_warns_that_failure_loses_lurk_and_opening():
    foes = [_foe(seed=1), _foe(seed=2)]
    c = _assassin("shadowstep")
    assert "成功可潛伏" in _menu_keys(c, foes)["vanish"]
    combat.lurk_enter(c)
    label = _menu_keys(c, foes)["vanish"]
    assert "潛伏中" in label and "失去潛伏與先機" in label and "成功可潛伏" not in label, label


def test_hold_roll_uses_the_menu_preview_enemy_count_even_when_allies_kill_first():
    """審查 F1:維持檢定擲在同伴階段「之前」—— 敵數 = 玩家出手前選單標的那個數字。1 血的敵人會被同伴一擊殺掉;
    若檢定擲在同伴階段之後,實擲的敵數會比預覽少、機率偏高(預覽 ≠ 實擲)。逐種子對帳,且要求至少一個種子真的讓同伴在潛伏回合殺了敵
    (否則這條守衛量不到順序;突變:把檢定挪回同伴階段之後 → 這條必紅)。"""
    ally_kill_seeds = 0
    for seed in range(1, 13):
        foes = [_foe("bandit", hp=1, seed=10 + i) for i in range(3)]
        ally = combat.spawn_creature(gd, "summoned_dremora", RNG(5))
        ally.summon_turns = 8
        log = {"menu": [], "roll": []}
        real_resolve = combat.lurk_resolve_round

        def on_menu(c, fs, log=log):
            if combat.has_lurk(c):
                n = len([e for e in fs if combat.is_alive(e)])
                log["menu"].append((n, combat.lurk_hold_chance(c, n)))

        def resolve(player, enemies, rng, log=log, real_resolve=real_resolve):
            n = len([e for e in enemies if combat.is_alive(e)])
            log["roll"].append((n, combat.lurk_hold_chance(player, n)))
            return real_resolve(player, enemies, rng)
        with _Patch((combat, "lurk_resolve_round", resolve)):
            _menu_driven_battle(["vanish", "item", "flee"], foes, patch_hold=None, carry_allies=[ally],
                                on_menu=on_menu, rng_seed=seed)
        if not log["roll"]:
            continue                                         # 這個種子沒進潛伏 / 沒做安靜動作
        assert log["roll"][0] == log["menu"][0], f"seed {seed}:預覽 {log['menu'][0]} ≠ 實擲 {log['roll'][0]}"
        if len([e for e in foes if combat.is_alive(e)]) < log["menu"][0][0]:
            ally_kill_seeds += 1
    assert ally_kill_seeds > 0, "夾具要真的讓同伴在潛伏回合殺敵,否則量不到順序"


def test_held_flag_does_not_leak_into_the_next_round():
    """審查變異 M18(不呼叫 lurk_clear_held):維持成功那一輪之後接一個沒擲維持的回合(再度隱遁成功),
    敵人不得在沒擲維持時就吃 −30% 命中與 0.15 的目標偏移。"""
    def script(i, foes, c, log):
        if i in (1, 3):
            return {"type": "vanish"}
        if i == 2:
            return {"type": "item", "item_id": "healing_potion"}
    c, foes, log, res = _lurk_battle(script, patch_hold=1.0)
    held = [s["held"] for s in log["foe_swings"][:3]]
    assert held == [False, True, False], held
    combat.lurk_enter(c)
    c.active_effects[-1]["held"] = True
    combat.lurk_clear_held(c)
    assert not combat.lurk_held(c)


def test_only_living_enemies_count_for_the_preview_and_for_the_roll():
    """審查變異 N03 / N04:選單預覽與實擲的敵數都只算活著的(屍體不算)。"""
    c = _assassin("shadowstep")
    alive_a, alive_b, corpse = _foe(seed=1), _foe(seed=2), _foe(seed=3)
    corpse.health = 0
    inventory.add_item(c, "healing_potion", 1)
    combat.lurk_enter(c)
    pct2 = ui.pct(combat.lurk_hold_chance(c, 2))
    pct3 = ui.pct(combat.lurk_hold_chance(c, 3))
    assert pct2 != pct3
    label = _menu_keys(c, [alive_a, corpse, alive_b])["item"]
    assert f"潛伏維持{pct2}%" in label and f"潛伏維持{pct3}%" not in label, label
    want = combat.lurk_hold_chance(c, 2)              # 先算(擲完維持成功會 +1 已潛伏回合,數字會變)
    seq = _Seq(True)
    combat.lurk_resolve_round(c, [alive_a, corpse, alive_b], seq)
    assert seq.calls == [want], seq.calls


def test_throat_cut_trains_sneak_in_battle_for_both_modes():
    """審查變異 N07:割喉(處決與再劃一刀)都要練潛行 —— 做什麼練什麼。"""
    for foe, who in ((_mark(_foe(hp=100)), "execute"), (_mark(combat.spawn_creature(gd, "werewolf_alpha", RNG(2))), "wound")):
        if who == "execute":
            foe.health = 40
        c = _assassin("shadowblade")
        calls = []
        real = main.progression.use_skill

        def spy(char, gamedata, skill, xp, *a, **k):
            calls.append((skill, xp))
            return real(char, gamedata, skill, xp, *a, **k)
        with _Patch((main.progression, "use_skill", spy)):
            _drive(c, lambda i, fs: {"type": "throat_cut", "target": fs[0]} if i == 1 else None, [foe], alerted=False)
        assert calls.count(("sneak", formulas.COMBAT_SNEAK_XP)) == 1, (who, calls)


# ================================================================ 零回歸:未選構築與 R242 前 HEAD 逐位元組同
# 黃金值取自 R242 前 HEAD(8929750,git archive 乾淨副本)同一夾具:khajiit 刺客·潛行 100·刀劍 100·鋼匕首 vs 5000 血 bandit·RNG(21)·
# 1 記偷襲 + 7 記普攻 + 8 記敵方反擊。HEAD 上:未選 / 踏影 的開場偷襲 54;選影刃 65(= 54 × 1.2)。
# R242 之後影刃不再放大偷襲傷害 → 三種選擇與未選完全相同(命中序列、每擊傷害、rng 末態都同 HEAD 的「未選」值)。
GOLDEN_HITS = "HHHHHHHHmHmmmHmH"
GOLDEN_DMG = [54, 11, 12, 11, 11, 11, 10, 11, 0, 12, 0, 0, 0, 10, 0, 12]
GOLDEN_RNG = "0.3684466408433329"
PRE_R242_SHADOWBLADE_OPENER = 65


def _golden_run(choice):
    c = _assassin(choice)
    f = _foe("bandit", hp=5000, seed=4)
    rng = RNG(21)
    evs = [combat.resolve_attack(c, f, gd, rng, sneak_attack=(i == 0)) for i in range(8)] \
        + [combat.resolve_attack(f, c, gd, rng) for _ in range(8)]
    return "".join("H" if e["hit"] else "m" for e in evs), [e["damage"] for e in evs], repr(rng.random())


def test_unchosen_build_matches_the_pre_r242_head_golden():
    assert _golden_run(None) == (GOLDEN_HITS, GOLDEN_DMG, GOLDEN_RNG), "未選構築須與 R242 前 HEAD 逐位元組相同(零 rng 新路徑)"


def test_chosen_but_unused_nodes_no_longer_change_ordinary_combat():
    for choice in ("shadowblade", "shadowstep"):
        got = _golden_run(choice)
        assert got == (GOLDEN_HITS, GOLDEN_DMG, GOLDEN_RNG), (choice, got)
    assert round(GOLDEN_DMG[0] * 1.2) == PRE_R242_SHADOWBLADE_OPENER, "備註:舊影刃開場 65 = 54 × 1.2(已被取代;留此行記錄被拿掉的數字)"


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_sneak100_r242 OK")
