"""design-node skill 守門(R244):SKILL.md 格式與長度、兩支腳本對真實資料可用、否決清單格式。

為什麼守:skill 是純文字加兩支腳本,改了 mastery.json 的結構、sim 的內部名稱或文件標題,平常沒有任何測試會紅,
要等下次設計節點才發現它壞了。檢查一律從現行資料推導,不寫死某個節點的選項(節點本來就會被重做)。
"""
import contextlib
import copy
import importlib.util
import io
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".claude" / "skills" / "design-node"
SCRIPTS = SKILL / "scripts"
LISTING_MAX = 1536          # Claude Code:description 在技能清單裡的字數上限
KEEP_AFTER_COMPACT = 5000   # Claude Code:對話壓縮後,每個 skill 只保留前 5,000 tokens

_cache = {}


def _load(name):
    if name not in _cache:
        spec = importlib.util.spec_from_file_location(f"design_node_{name}", SCRIPTS / f"{name}.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _cache[name] = mod
    return _cache[name]


def _ctx():
    if "ctx" not in _cache:
        _cache["ctx"] = _load("node_report").Context()
    return _cache["ctx"]


def _skill_text():
    return (SKILL / "SKILL.md").read_text(encoding="utf-8")


# ── SKILL.md ─────────────────────────────────────────────
def test_frontmatter_names_the_skill_and_fits_the_listing():
    m = re.match(r"---\n(.*?)\n---\n", _skill_text(), re.S)
    assert m, "SKILL.md 第一行必須是 ---,否則欄位全部失效"
    fields = dict(line.split(": ", 1) for line in m.group(1).splitlines())
    assert fields["name"] == SKILL.name
    assert 0 < len(fields["description"]) <= LISTING_MAX
    for script in ("node_report.py", "compare_options.py"):
        assert script in fields["allowed-tools"], f"{script} 沒預先允許,每次跑都會跳詢問"


def test_body_survives_context_compaction():
    """估法刻意偏高(中文一字 1.2 token):超過就把細節搬到 references/,別讓後半段在壓縮後消失。"""
    text = _skill_text()
    cjk = len(re.findall(r"[\u3000-\u9fff\uff00-\uffef]", text))
    estimate = cjk * 1.2 + (len(text) - cjk) / 3.5
    assert estimate <= KEEP_AFTER_COMPACT, f"SKILL.md 估計 {estimate:.0f} tokens,超過 {KEEP_AFTER_COMPACT}"


# ── node_report.py ───────────────────────────────────────
def test_report_works_for_every_node_and_every_option_has_a_reader():
    nr, ctx = _load("node_report"), _ctx()
    assert ctx.nodes, "空測:沒有任何節點"
    for node in ctx.nodes:
        text = nr.report(ctx, node["skill"], node["threshold"])
        for opt in node["options"]:
            where = f"{node['id']} {opt['opt_id']}"
            assert f"({opt['opt_id']})" in text, f"{where} 沒出現在報告裡"
            direct, public = ctx.readers(opt)
            assert direct, f"{where}:mastery.py 沒有函式讀 kind={opt['kind']}(死選項,或腳本追丟了)"
            assert any(ctx.calls[f] for f in public), f"{where}:{direct} 在 mastery.py 以外沒有呼叫點"


def test_overview_lists_every_option_of_the_tier():
    nr, ctx = _load("node_report"), _ctx()
    for tier in (50, 100):
        text = nr.overview(ctx, tier)
        want = [o["opt_id"] for n in ctx.nodes if n["threshold"] == tier for o in n["options"]]
        assert want and all(re.search(rf"\b{o}\b", text) for o in want)


def test_parse_args_accepts_the_ways_people_type_it():
    nr, ctx = _load("node_report"), _ctx()
    for argv in (["鈍器", "100"], ["鈍器100"], ["鈍器 100 階"], ["blunt", "100"], ["blunt_100"]):
        assert nr.parse_args(ctx, argv) == ("blunt", 100), argv
    assert nr.parse_args(ctx, ["鈍器"]) == ("blunt", None)
    assert nr.parse_args(ctx, []) == (None, None)
    try:
        nr.parse_args(ctx, ["不存在的技能", "100"])
    except LookupError as e:
        assert "鈍器" in e.args[0], "錯誤訊息要列出可用的技能"
    else:
        raise AssertionError("認不得的技能應該報錯")


def test_bad_input_exits_2_with_a_message_instead_of_a_traceback():
    nr, ctx = _load("node_report"), _ctx()
    original, nr.Context = nr.Context, lambda: ctx           # 共用已載入的資料,不必每次重讀整個專案
    try:
        for argv in (["不存在的技能", "100"], ["鈍器", "60"], ["60"]):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                assert nr.main(argv) == 2, argv
            assert err.getvalue().strip(), argv
    finally:
        nr.Context = original


def test_text_hits_match_whole_ids_and_report_lines():
    nr = _load("node_report")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x.txt"
        # 用假字:寫真實的 opt_id 會讓節點報告把這支測試也列進「提到它的測試」
        p.write_text("zzperked\nuse zzperk here, zzperk\n某某假招式\nzzperk_x\n", encoding="utf-8")
        assert nr.Text(p).hits(["zzperk", "假招"]) == [(2, "zzperk"), (3, "假招")]


def test_handoff_lines_are_attributed_to_the_right_section():
    ctx = _ctx()
    checked = 0
    for ln, line in enumerate(ctx.handoff.text.split("\n"), 1):
        if m := re.match(r"### (R\d+\w*)", line):
            assert ctx.section(ln) == m.group(1), f"handoff 第 {ln} 行"
            checked += 1
    assert checked > 100, f"空測:只對到 {checked} 個 R## 標題"


def test_same_slot_flags_only_options_that_really_compete():
    ctx = copy.copy(_ctx())
    status = {"kind": "weaken", "chance": 0.3}
    low = {"id": "x_50", "skill": "x", "threshold": 50, "options": [
        {"opt_id": "low", "kind": "weapon_mod", "on_hit_status": status}, {"opt_id": "plain", "kind": "weapon_mod", "pen": 0.1}]}
    high = {"id": "x_100", "skill": "x", "threshold": 100, "options": [
        {"opt_id": "high", "kind": "weapon_mod", "on_hit_status": status}, {"opt_id": "pen", "kind": "weapon_mod", "pen": 0.2}]}
    other = {"id": "y_50", "skill": "y", "threshold": 50, "options": [
        {"opt_id": "other", "kind": "weapon_mod", "on_hit_status": status}]}
    ctx.nodes = [low, high, other]
    assert ctx.same_slot(high, high["options"][0]) == ["on_hit_status <-> x_50 low"]
    assert ctx.same_slot(high, high["options"][1]) == [], "相加型參數(pen)不搶單槽"


# ── compare_options.py ───────────────────────────────────
def _run_compare(*args, timeout=90):
    """子行程跑:登記構築會改 sim_builds 的全域名單,不能留在 run_all 的行程裡。"""
    return subprocess.run([sys.executable, str(SCRIPTS / "compare_options.py"), *args],
                          cwd=ROOT, capture_output=True, text=True, timeout=timeout)


@contextlib.contextmanager
def _lab_module():
    """在本行程用實驗台;離開時把登記過的構築清乾淨,不影響同一個 run_all 行程裡的其他測試。"""
    co = _load("compare_options")
    sb, sr, before, cell = co.sb, co.sr, set(co.sb.BUILDS), co.cell
    try:
        yield co
    finally:
        co.cell = cell
        for name in set(sb.BUILDS) - before:
            for book in (sb.BUILDS, sb._POLICY, sr.POLICY):
                book.pop(name, None)
            for names in (sb._MELEE_POT_BUILDS, sb._STANCE_BUILDS):
                names.discard(name)


def test_compare_runs_end_to_end_with_one_column_per_choice():
    node = _ctx().node("blade", 100)
    listing = _run_compare("刀劍", "100")
    assert listing.returncode == 0 and "warrior_1H" in listing.stdout, listing.stderr
    out = _run_compare("刀劍", "100", "--build", "warrior_1H", "--vs", "monk", "--foes", "bandit*2+wolf", "-n", "2")
    assert out.returncode == 0, out.stderr
    lines = [line for line in out.stdout.splitlines() if not line.startswith("注意")]
    head, row = lines[2:4]
    assert head.split() == ["不選", *(o["opt_id"] for o in node["options"]), "monk"]
    assert row.startswith("bandit*2+wolf") and len(re.findall(r"\d+% / \d+% / [\d.]+ / \d+%", row)) == 4, row


def test_compare_boss_wall_and_dungeon_tables_still_run():
    """這三張表借用 sim_builds / sim_dungeon 的內部介面;那邊改名時這裡要第一個知道。"""
    out = _run_compare("刀劍", "100", "--build", "warrior_1H", "--bosses", "--walls", "--dungeons", "-n", "1", timeout=120)
    assert out.returncode == 0, out.stderr[-600:]
    for needle in ("平均期望剩血", "會召喚", "終王牆勝率", "mehrunes_dagon_true", "整趟地城通關率", "危險度 6"):
        assert needle in out.stdout, f"缺 {needle}"


def test_compare_rejects_bad_input_at_once_instead_of_hanging():
    """敵人名稱若等到行程池裡才發現是錯的,工作者會死掉、主程式永遠等下去(實作時真的發生過)。"""
    cases = (["--foes", "nope*3"], ["--foes", "wolf*x"], ["--foes", "wolf", "--vs", "nope"], ["--foes", "wolf", "-n", "0"],
             ["--foes", "wolf", "--pick", "blade_50=nope"])
    with ThreadPoolExecutor(len(cases)) as pool:
        results = pool.map(lambda bad: _run_compare("刀劍", "100", "--build", "warrior_1H", *bad, timeout=60), cases)
    for bad, r in zip(cases, results):
        assert r.returncode == 2 and r.stderr.strip() and "Traceback" not in r.stderr, (bad, r.stderr[-300:])


def test_default_fights_use_enemy_counts_the_game_really_has():
    """野外遭遇最多 4 隻(combat.random_encounter_group);用五隻八隻當預設,會讓群戰效果看起來比實際重要。"""
    with _lab_module() as co:
        for foes, _ in co.SCENARIOS:
            assert len(co.parse_foes(foes)) <= 4, foes
        assert set(co.WALLS) <= {f for f, _ in co.SCENARIOS}


def test_registered_variant_keeps_policy_potions_and_stance():
    """換構築名時漏登記任何一份名單,那一側就少帶藥水或不立姿態,比較不公平。"""
    bases = ("warrior_1H", "warrior_2H", "assassin")
    with _lab_module() as co:
        sb, sr = co.sb, co.sr
        assert {b for b in bases if b in sb._STANCE_BUILDS} == {"warrior_1H"}, "空測前提"
        for base in bases:
            name = co.register(base, "blade_100", None)
            assert name in sb.BUILDS and name in sb._POLICY and name in sr.POLICY
            for names in (sb._MELEE_POT_BUILDS, sb._STANCE_BUILDS):
                assert (name in names) == (base in names), (base, name)


def test_register_changes_only_the_node_and_the_picks():
    with _lab_module() as co:
        base = co.sb.BUILDS["warrior_1H"]().mastery_choices
        assert base.get("blade_100"), "空測前提:這個構築本來就選了 blade_100"
        made = lambda *a, **k: co.sb.BUILDS[co.register("warrior_1H", "blade_100", *a, **k)]().mastery_choices
        assert made(None) == {k: v for k, v in base.items() if k != "blade_100"}
        assert made("precision", picks={"blade_50": "riposte_blade"}) == {**base, "blade_100": "precision", "blade_50": "riposte_blade"}
        assert made(co.AS_IS) == base


def test_idea_policy_runs_each_turn_but_shared_upkeep_comes_first():
    """新點子只寫打法;喝藥與舉盾由實驗台處理,否則每個點子要各寫一次、漏寫的那欄就吃虧。"""
    seen = []
    with _lab_module() as co:
        def idea(c, tgt, rng, st):
            seen.append(co.combat.has_guard_stance(c))
            co.attack(c, tgt, rng)
        name = co.register("warrior_1H", "blade_100", None, "點子", idea)
        win, hp, turns, fatigue = co.cell((name, "bandit*3", 1))
        assert win == 1.0 and 0 < hp <= 1 and 0 < fatigue < 1
        assert seen and all(seen), "劍盾戰士應該先立好姿態才輪到點子出手"
        assert turns == len(seen) + 1, "立姿態那一回合要算進回合數"


def test_compare_warns_when_a_side_is_identical_to_not_choosing():
    """逐場完全相同 = 政策沒用到那一招,不是「沒作用」;只有真的全同才提醒。"""
    with _lab_module() as co:
        same, differs = (o["opt_id"] for o in _ctx().node("blade", 100)["options"])
        co.cell = lambda t: (0.6 if t[0].endswith(differs) and t[1] == "bandit" else 0.5, 0.4, 7.0, 0.5)
        lab = co.Lab("warrior_1H", "blade_100", workers=1)
        with contextlib.redirect_stdout(io.StringIO()):
            text = lab.fights(10, foes=[("wolf", ""), ("bandit", "")])
    notes = [line for line in text.splitlines() if line.startswith("注意:")]
    assert len(notes) == 1 and same in notes[0], notes


def test_every_cell_takes_the_best_of_the_available_plays():
    """首領帶爪牙時「專打首領」常比「先打血少的」好;新點子不划算時可以不用。只用一種打法會低估或高估(R245 真的發生過)。"""
    ran = []
    with _lab_module() as co:
        boss = next(i for i, x in co.gd.bestiary.items() if x.get("solo") and x.get("summon"))

        def fake(task):
            name, foes, _n = task
            ran.append((name, foes))
            hp = 0.9 if name.endswith(co.BOSS_FIRST) else 0.2 if "#0" in name else 0.5      # 點子本身很差、打王很好
            return 1.0, hp, 5.0, 0.5
        co.cell = fake
        lab = co.Lab("warrior_1H", "blade_100", ideas={"爛點子": lambda c, tgt, rng, st: None}, workers=1)
        with contextlib.redirect_stdout(io.StringIO()):
            text = lab.fights(1, foes=[(boss, ""), ("wolf", "")])
    rows = {line.split()[0]: re.findall(r"100% / (\d+)%", line) for line in text.splitlines()}
    assert rows[boss] == ["90"] * 4, "帶爪牙的首領:每一欄都該取「專打首領」"
    assert rows["wolf"] == ["50"] * 4, "點子比不用還差時,取「不用」"
    assert not any(name.endswith("|打王") for name, foes in ran if foes == "wolf"), "沒有爪牙的場面兩種打法相同,不必重跑"


def test_boss_first_is_tried_whenever_the_boss_is_not_alone():
    """混編場面也要試「專打首領」:漏了它,「不選」那欄會被低估,新點子看起來比實際好。"""
    co = _load("compare_options")
    boss = next(i for i, x in co.gd.bestiary.items() if x.get("solo") and not x.get("summon"))
    caller = next(i for i, x in co.gd.bestiary.items() if x.get("solo") and x.get("summon"))
    assert [co._has_minions(f) for f in (boss, caller, f"{boss}+bandit*2", f"bandit*2+{boss}", "bandit*3")] == [False, True, True, True, False]


def test_boss_first_really_changes_the_target():
    with _lab_module() as co:
        boss = next(i for i, x in co.gd.bestiary.items() if x.get("solo"))
        king, minion = (co.combat.spawn_creature(co.gd, t, co.sr.RNG(1)) for t in (boss, "wolf"))
        for boss_first, want in ((False, minion), (True, king)):
            seen = []
            name = co.register("monk", "blade_100", None, "看目標", lambda c, tgt, rng, st: seen.append(tgt), boss_first=boss_first)
            c = co.sb.BUILDS[name]()
            co.sb._POLICY[name](c, minion, co.sr.RNG(1), {"enemies": [king, minion]})
            assert seen and seen[0] is want, boss_first


def test_boss_table_averages_expected_health_with_losses_as_zero():
    with _lab_module() as co:
        summoners = {i for i, x in co.gd.bestiary.items() if x.get("solo") and x.get("summon")}
        co.cell = lambda t: (0.5, 0.8, 9.0, 0.5) if t[1] in summoners else (1.0, 0.6, 9.0, 0.5)
        lab = co.Lab("warrior_1H", "blade_100", workers=1)
        with contextlib.redirect_stdout(io.StringIO()):
            text = lab.bosses(1)
    row = {line.split()[0]: line for line in text.splitlines()}
    assert "40.0%" in row["會召喚"] and "60.0%" in row["不召喚"], text


# ── 否決清單 ─────────────────────────────────────────────
def test_rejected_ideas_rows_have_a_reason_and_a_known_source():
    index = set(re.findall(r"^\| (R\d+)", (ROOT / "CLAUDE.md").read_text(encoding="utf-8"), re.M))
    ctx = _ctx()
    tiers = {(ctx.skills[n["skill"]]["name"], str(n["threshold"])) for n in ctx.nodes}
    rows = [line for line in (SKILL / "references" / "rejected-ideas.md").read_text(encoding="utf-8").splitlines()
            if line.startswith("| ") and "出處" not in line]
    assert len(rows) >= 20, f"空測:只讀到 {len(rows)} 列"
    for row in rows:
        cells = [c.strip() for c in row.strip("|").split("|")]
        assert len(cells) in (3, 4) and all(cells), f"欄位不齊:{row}"
        assert set(re.findall(r"R\d+", cells[-1])) and set(re.findall(r"R\d+", cells[-1])) <= index, f"出處不在索引:{row}"
        if len(cells) == 4 and (m := re.fullmatch(r"(\S+) (\d+)", cells[0])):
            assert m.groups() in tiers, f"沒有這個節點:{cells[0]}"


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("ok")
