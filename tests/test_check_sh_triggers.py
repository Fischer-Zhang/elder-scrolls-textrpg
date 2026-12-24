"""check.sh「改到哪些檔 → 自動跑哪些戰鬥 sim」守衛。

CLAUDE.md 紅線:改戰鬥 / 施法 / 刺客 / 附魔常數必跑 sim_assassin.py。原本只有 formulas.py /
combat.py 會自動觸發,magic.py 要靠人記得加 --sim(2026-12-05 盤點後補上,使用者「照建議」)。
enchanting.py 刻意不觸發:cProfile 量到 sim_assassin 完全不載入它,跑了也量不到。

做法:把 check.sh 的第 3 ~ 3c 段(所有條件式 sim)抽出來,用假的 python3 函式記錄實際會叫起哪些
sim(不真的跑模擬),所以量到的是腳本的行為,不是正則字串長相。
"""
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent

# 依 check.sh 的執行順序
ALL_SIMS = ["sim_assassin.py", "sim_reckless.py", "sim_monk.py", "sim_blunt.py", "sim_burst.py", "sim_dungeon.py", "sim_flee.py",
            "sim_conj.py", "sim_resto.py", "sim_worldwar.py", "sim_economy.py"]


def _sim_sections(text):
    start = text.index("\nchanged_matches() {")
    end = text.index("\n# 4)", start)                   # 只認行首的段標頭(註解內文提到它不算)
    return text[start:end]


def sims_started(changed, run_sim=0, text=None):
    """回傳:在「變更檔清單 = changed、--sim 旗標 = run_sim」下,依序被叫起的 sim。"""
    if text is None:
        text = (ROOT / "check.sh").read_text(encoding="utf-8")
    script = ("set -uo pipefail\n"
              "step() { :; }\n"
              "fail() { echo FAIL; exit 1; }\n"
              'python3() { echo "STARTED $1"; }\n'
              f"RUN_SIM={run_sim}\n"
              f"CHANGED='{changed}'\n"
              + _sim_sections(text))
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True)
    return [ln.split()[1] for ln in done.stdout.splitlines() if ln.startswith("STARTED ")]


def test_magic_change_runs_the_assassin_sim_and_the_summon_guard():
    got = sims_started("tesrpg/systems/magic.py")
    assert got == ["sim_assassin.py", "sim_conj.py", "sim_resto.py"], got


def test_healing_and_monster_data_run_the_restoration_guard():
    """R249:終王的難度也寫在怪物資料裡(血量、灼傷),只改 JSON 也要量。"""
    assert sims_started("sim_resto.py") == ["sim_resto.py"]
    for path in ("tesrpg/data/bestiary.json", "tesrpg/data/mastery.json", "tesrpg/data/spells.json"):
        assert "sim_resto.py" in sims_started(path), path


def test_formulas_or_combat_change_still_runs_every_sim():
    for path in ("tesrpg/formulas.py", "tesrpg/systems/combat.py"):
        got = sims_started(path)
        assert got == ALL_SIMS, (path, got)                       # 觸發會設 RUN_SIM=1,3a ~ 3c 一起跑


def test_mixed_change_runs_the_assassin_sim_once():
    got = sims_started("tesrpg/systems/magic.py\ntesrpg/formulas.py")
    assert got == ALL_SIMS, got


def test_sim_flag_forces_every_sim():
    assert sims_started("", run_sim=1) == ALL_SIMS, sims_started("", run_sim=1)


def test_summon_only_change_does_not_pull_in_the_assassin_sim():
    got = sims_started("tesrpg/systems/necromancy.py")
    assert got == ["sim_conj.py"], got


def test_unrelated_change_starts_no_sim():
    got = sims_started("README.md\ntests/test_magic.py\ntesrpg/systems/enchanting.py")
    assert got == [], got


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_check_sh_triggers OK")
