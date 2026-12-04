"""R240 失衡疊層固定制(使用者 2026-12-04「失衡疊層 固定1、擒拿手額外+1」,取代 R102 的
「每 50 徒手技能多疊 1 層、×(1+poise_rate) 取整」)。

目的:拿掉技能 50 / 100 的疊層階梯 —— 原本技能 100 的擒拿手每擊 5 層、第一擊就過踉蹌門檻 4
(魔人×5 擒拿手領先點穴卸力:技能 75 +4pp → 技能 100 +20pp);疊層來源改成「擒拿手」而非「技能等級」。

守衛:
1. 每擊疊層固定:無擒拿手 1 層、擒拿手 2 層;與徒手技能等級、有效技能加成(藥水 / 地城詛咒)完全無關。
2. 踉蹌時機:無擒拿手第 4 次命中起、擒拿手第 2 次命中起,技能 25 / 50 / 75 / 100 全相同(沒有技能階梯跳變)。
3. 資料:擒拿手 poise_stacks = 1,舊 poise_rate 鍵全資料已無;公式 keyword-only(舊式 (skill, poise) 呼叫直接 TypeError)。
4. 靜態:所有呼叫端只准 keyword 呼叫、不得把技能值餵進疊層公式。
5. 玩家文字:擒拿手說明與徒手機制說明寫的是「每次命中疊 1 層、擒拿手多疊 1 層、不隨技能」,與機制一致。
"""

import ast
from pathlib import Path

from tesrpg import formulas
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, magic, mastery, stats


def _monk(skill=100, grapple=False):
    gd = get_gamedata()
    c = build_character(gd, name="僧", sex="m", race="khajiit", birthsign="warrior", class_id="warrior")
    c.skills["hand_to_hand"] = skill
    c.attributes["strength"] = 100
    c.weapon = "fists"
    if grapple:
        mastery.choose(c, gd, "hand_to_hand_50", "grapple")      # 里程碑門檻只認 base_skill:skill ≥ 50 才選得到
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.fatigue = c.max_fatigue
    return gd, c


def _trace(c, gd, n_hits, seed0=1000, max_swings=300):
    """對巨血假人連續揮拳直到命中 n_hits 次;回 (每次命中後的失衡層, 每次命中後是否已被失衡踉蹌)。落空不計。
    只追到 6 層以內(grapple 3 擊 = 6 層)→ 不碰滿層 8 的擊倒重置。"""
    foe = combat.spawn_creature(gd, "wolf", RNG(2))
    foe.health = foe.max_health = 10 ** 7
    foe.resist = {}
    stacks, staggered, swings = [], [], 0
    while len(stacks) < n_hits and swings < max_swings:
        c.fatigue = c.max_fatigue
        ev = combat.resolve_attack(c, foe, gd, RNG(seed0 + swings))
        swings += 1
        if ev.get("hit"):
            stacks.append(magic.offbalance_stacks(foe))
            staggered.append(any(e["kind"] == "stagger" and e.get("source") == "offbalance" and e.get("turns", 0) > 0
                                 for e in foe.active_effects))
    assert len(stacks) == n_hits, "測試夾具:命中次數不足"
    return stacks, staggered


# --- 1. 每擊疊層固定 ----------------------------------------------------------
def test_gain_fixed_per_hit_regardless_of_skill():
    for skill in (25, 49, 50, 75, 99, 100):
        gd, c = _monk(skill=skill)
        stacks, _ = _trace(c, gd, 3)
        assert stacks == [1, 2, 3], (skill, stacks)


def test_grapple_adds_exactly_one_stack_per_hit():
    for skill in (50, 75, 100):
        gd, c = _monk(skill=skill, grapple=True)
        stacks, _ = _trace(c, gd, 3)
        assert stacks == [2, 4, 6], (skill, stacks)


def test_effective_skill_boosts_do_not_change_gain():
    """熊爪 / 巨人腳趾藥水(+5)把基礎 95 推到有效 100、地城詛咒把有效值壓低,層數都不變。"""
    gd, c = _monk(skill=95)
    c.potion_skill_bonus = {"hand_to_hand": 5}
    assert c.base_skill("hand_to_hand") == 95 and c.skill("hand_to_hand") == 100
    assert _trace(c, gd, 3)[0] == [1, 2, 3]
    gd, c = _monk(skill=100)
    c._dungeon_curse = {"hand_to_hand": -60}
    assert c.skill("hand_to_hand") == 40
    assert _trace(c, gd, 3)[0] == [1, 2, 3]


# --- 2. 踉蹌時機與技能無關 ------------------------------------------------------
def test_first_stagger_hit_is_skill_independent():
    """無擒拿手第 4 次命中起踉蹌(1→4 層)、擒拿手第 2 次命中起(2→4 層);R240 前技能 100 的擒拿手第 1 擊就踉蹌。"""
    for skill in (25, 50, 75, 100):
        gd, c = _monk(skill=skill)
        assert _trace(c, gd, 4)[1] == [False, False, False, True], skill
    for skill in (50, 75, 100):
        gd, c = _monk(skill=skill, grapple=True)
        assert _trace(c, gd, 2)[1] == [False, True], skill


# --- 3. 資料與公式介面 ----------------------------------------------------------
def test_grapple_data_uses_poise_stacks_not_rate():
    gd = get_gamedata()
    opts = [o for n in mastery._nodes(gd) for o in n.get("options", [])]
    grapple = [o for o in opts if o.get("opt_id") == "grapple"]
    assert len(grapple) == 1 and grapple[0].get("poise_stacks") == 1
    assert not any("poise_rate" in o for o in opts)               # 全資料不再有舊倍率鍵


def test_gain_function_is_keyword_only():
    try:
        formulas.offbalance_stack_gain(100)
    except TypeError:
        return
    raise AssertionError("舊式 offbalance_stack_gain(skill) 應直接 TypeError(避免把技能值當成額外層)")


# --- 4. 靜態:呼叫端不餵技能 ---------------------------------------------------
def test_no_call_site_feeds_skill_into_gain():
    root = Path(__file__).resolve().parent.parent / "tesrpg"
    calls = 0
    for py in root.rglob("*.py"):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) == "offbalance_stack_gain":
                calls += 1
                assert not node.args, (py.name, "只准 keyword 呼叫")
                assert "skill" not in ast.dump(node), (py.name, "不得把技能值餵進疊層公式")
    assert calls >= 1


# --- 5. 玩家文字與機制一致 ------------------------------------------------------
def test_player_text_matches_rule():
    gd = get_gamedata()
    grapple = next(o for n in mastery._nodes(gd) for o in n.get("options", []) if o.get("opt_id") == "grapple")
    assert "1 層" in grapple["desc"] and "+60%" not in grapple["desc"]
    mech = gd.skills["hand_to_hand"]["mechanic"]
    assert "每次命中疊 1 層" in mech and "不隨技能等級" in mech


def run():
    for name in sorted(globals()):
        if name.startswith("test_"):
            globals()[name]()
