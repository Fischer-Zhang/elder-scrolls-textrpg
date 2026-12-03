"""入場潛行量測工具(2026-12-03 使用者「做,讓 sim 擲入場潛行」;對超重修正的後續,不編 R 號)。

背景:地城怪格在真實遊戲不擲入場潛行(`run_battle` 預設 `alerted=False` → `opening = True`),只有 `offer_battle`(野外遭遇 / 旅途伏擊 /
暗殺目標)才擲。所以只在「野外遭遇」路徑的 `sim_assassin.fight` 加了選用的 `approach` 參數,並新增手動工具 `sim_approach.py`;
地城 sim(sim_dungeon / sim_builds / sim_overload)維持假設先機在手 —— 那才是忠實的。

守衛:
  1. `fight(approach=None)`(預設)= 舊行為:不呼叫 try_stealth_approach、不多擲 rng,結果與凍結的 `_trace`(test_player_incapacity_sims)逐位元組同。
  2. `approach=dict`:開戰先擲**一次** `combat.try_stealth_approach(c, foes, rng, gd, **dict)`;成功 → 第一擊偷襲、失敗 → 第一擊沒有偷襲先機(之後低血隱遁成功可重獲,與真實遊戲同)。
  3. `sim_approach.task`:係數只在 task 內改、離開必還原(含例外);先機% 取自與選單預覽同一個 `combat.stealth_approach_chance`;配重真的到 o。
  4. 地城 sim 沒被改成擲入場潛行(原始碼守衛);工具裡標「現行」的變體 = 真實常數(改係數會逼你回來更新標籤)。
  5. 工具端到端能跑(極小樣本)。
"""
import contextlib
import io
from pathlib import Path

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

import sim_approach as A
import sim_assassin as S
import test_player_incapacity_sims as T
from tesrpg.gamedata import get_gamedata
from tesrpg.models.character import Character
from tesrpg.systems import combat, encumbrance as E

gd = get_gamedata()
ROOT = Path(__file__).resolve().parents[1]
MID = lambda: S.assassin()
APEX = A.BUILDS["apex 刺客(sneak 100·雙匕·魔晶)"]


def test_default_fight_never_rolls_the_approach_and_equals_the_frozen_trace():
    orig = combat.try_stealth_approach

    def boom(*a, **k):
        raise AssertionError("預設(approach=None)不該擲入場潛行")
    combat.try_stealth_approach = boom
    try:
        n = 0
        for mk in (MID, APEX):
            for ids in (["bandit"] * 3, ["frost_troll"]):
                for seed in range(8):
                    assert S.fight(mk, ids, seed) == T._trace(S._round, mk, ids, seed)[0], (ids, seed)
                    assert S.fight(mk, ids, seed, approach=None) == S.fight(mk, ids, seed)
                    n += 1
        assert n == 32
        assert S.rate(MID, ["bandit"], n=5) == S.rate(MID, ["bandit"], n=5, approach=None)
    finally:
        combat.try_stealth_approach = orig


def test_approach_dict_rolls_once_and_decides_the_opening():
    orig_try, orig_atk = combat.try_stealth_approach, combat.resolve_attack
    scen = {"night": False, "scouted": True, "surprise": False}
    for roll in (True, False):
        rolls, attacks = [], []

        def fake_try(player, enemies, rng, gamedata, night=False, scouted=False, surprise=False):
            rolls.append((night, scouted, surprise, len(enemies)))
            return roll

        def spy(attacker, defender, *a, **k):
            if isinstance(attacker, Character):
                attacks.append(k.get("sneak_attack"))
            return orig_atk(attacker, defender, *a, **k)
        combat.try_stealth_approach, combat.resolve_attack = fake_try, spy
        try:
            S.fight(MID, ["bandit", "bandit"], 3, approach=scen)
        finally:
            combat.try_stealth_approach, combat.resolve_attack = orig_try, orig_atk
        assert rolls == [(False, True, False, 2)], rolls                       # 只擲一次、帶著情境旗與敵數
        assert attacks and attacks[0] is roll, (roll, attacks[:3])             # 第一擊的偷襲 = 檢定結果(之後低血隱遁成功會重獲先機,不在此斷言)


def test_task_restores_the_coefficients_even_on_error_and_reports_the_menu_probability():
    saved = (E.APPROACH_MAX, E.SNEAK_DAMAGE_MAX)
    bname, gname = "中期刺客(sneak 70·單匕)", "2 bandit + wolf"
    args = (bname, gname, "plain", 0.50, "E 兩者.30", 6)
    r = A.task(args)
    assert (E.APPROACH_MAX, E.SNEAK_DAMAGE_MAX) == saved
    key, p, dead, win = r
    assert key == args[:5] and 0.0 <= dead <= 1.0 and 0.0 <= win <= 1.0
    c = A.make(bname, 0.50)()
    foes = [combat.spawn_creature(gd, t, A.RNG(1 + i)) for i, t in enumerate(dict(A.GROUPS)[gname])]
    saved_c = E.APPROACH_MAX
    try:
        E.APPROACH_MAX = 0.30                                                  # 變體 E 的係數
        assert p == combat.stealth_approach_chance(c, foes, gd, night=False, scouted=False, surprise=False)
    finally:
        E.APPROACH_MAX = saved_c
    orig = S.fight

    def boom(*a, **k):
        raise RuntimeError("x")
    S.fight = boom
    try:
        try:
            A.task((bname, gname, "plain", 0.25, "D 兩者.60(現行)", 2))
        except RuntimeError:
            pass
        else:
            raise AssertionError("應拋例外")
    finally:
        S.fight = orig
    assert (E.APPROACH_MAX, E.SNEAK_DAMAGE_MAX) == saved                        # 例外時也還原


def test_ballast_reaches_the_target_overweight_and_variants_are_labelled_honestly():
    for bname in A.BUILDS:
        for o in (0.25, 0.50, 1.0):
            assert abs(E.overload(A.make(bname, o)(), gd) - o) < 0.01, (bname, o)
    assert E.overload(A.make("中期刺客(sneak 70·單匕)", 0.0)(), gd) == 0.0
    names = [v for v, _, _ in A.VARIANTS]
    assert len(names) == len(set(names)) == 5
    assert ("D 兩者.60(現行)", E.APPROACH_MAX, E.SNEAK_DAMAGE_MAX) in A.VARIANTS, "「現行」變體必須等於真實常數(改係數請同步更新工具標籤)"
    assert ("A 無新管道", 0.0, 0.0) in A.VARIANTS


def test_dungeon_sims_were_not_changed_to_roll_the_approach():
    """忠實性守衛:真實遊戲的地城怪格不擲入場潛行(run_battle 預設 opening = True),地城 sim 就不該擲。"""
    for name in ("sim_dungeon.py", "sim_builds.py", "sim_overload.py"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "try_stealth_approach" not in text and "approach=" not in text, name
    main_src = (ROOT / "tesrpg/main.py").read_text(encoding="utf-8")
    assert "alerted: bool = False" in main_src and "opening = (not alerted) or entered_invisible" in main_src


def test_main_runs_end_to_end_on_a_tiny_sample():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        A.main(n=3, procs=2)
    out = buf.getvalue()
    assert "入場潛行 × 超重" in out and "三組平均" in out and out.count("情境 plain") == 2 and out.count("情境 scouted") == 2, out[:200]
    assert "D 兩者.60(現行)" in out and "現行淨增" in out


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
