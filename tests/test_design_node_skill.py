"""design-node skill 守門(R244):SKILL.md 格式與長度、兩支腳本對真實資料可用、否決清單格式。

為什麼守:skill 是純文字加兩支腳本,改了 mastery.json 的結構、sim 的內部名稱或文件標題,平常沒有任何測試會紅,
要等下次設計節點才發現它壞了。檢查一律從現行資料推導,不寫死某個節點的選項(節點本來就會被重做)。
"""
import contextlib
import copy
import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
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
    nr = _load("node_report")
    for argv in (["不存在的技能", "100"], ["鈍器", "60"], ["60"]):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            assert nr.main(argv) == 2, argv
        assert err.getvalue().strip(), argv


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
    return subprocess.run([sys.executable, str(SCRIPTS / "compare_options.py"), *args],
                          cwd=ROOT, capture_output=True, text=True, timeout=timeout)


def test_compare_runs_end_to_end_with_one_column_per_choice():
    """子行程跑:登記構築會改 sim_builds 的全域名單,不能留在 run_all 的行程裡。"""
    node = _ctx().node("blade", 100)
    listing = _run_compare("刀劍", "100")
    assert listing.returncode == 0 and "warrior_1H" in listing.stdout, listing.stderr
    out = _run_compare("刀劍", "100", "--build", "warrior_1H", "--vs", "monk", "--foes", "bandit*2+wolf", "-n", "2")
    assert out.returncode == 0, out.stderr
    head, row = out.stdout.splitlines()[2:4]
    assert head.split() == ["none", *(o["opt_id"] for o in node["options"]), "monk"]
    assert row.startswith("bandit*2+wolf") and len(re.findall(r"\d+% / \d+% / [\d.]+", row)) == 4, row


def test_compare_rejects_bad_input_at_once_instead_of_hanging():
    """敵人名稱若等到行程池裡才發現是錯的,工作者會死掉、主程式永遠等下去(實作時真的發生過)。"""
    for bad in (["--foes", "nope*3"], ["--foes", "wolf*x"], ["--foes", "wolf", "--vs", "nope"], ["--foes", "wolf", "-n", "0"]):
        r = _run_compare("刀劍", "100", "--build", "warrior_1H", *bad, timeout=30)
        assert r.returncode == 2 and r.stderr.strip() and "Traceback" not in r.stderr, (bad, r.stderr[-300:])


def test_registered_variant_keeps_policy_potions_and_stance():
    """換構築名時漏登記任何一份名單,那一側就少帶藥水或不立姿態,比較不公平。"""
    co = _load("compare_options")
    sb, sr = co.sb, co.sr
    before = set(sb.BUILDS)
    try:
        for base in ("warrior_1H", "warrior_2H", "assassin"):
            name = co.register(base, "blade_100", None)
            assert name in sb.BUILDS and name in sb._POLICY and name in sr.POLICY
            for names in (sb._MELEE_POT_BUILDS, sb._STANCE_BUILDS):
                assert (name in names) == (base in names), (base, name)
        assert {b for b in ("warrior_1H", "warrior_2H", "assassin") if b in sb._STANCE_BUILDS} == {"warrior_1H"}, "空測前提"
    finally:
        for name in set(sb.BUILDS) - before:
            sb.BUILDS.pop(name)
            sb._POLICY.pop(name, None)
            sr.POLICY.pop(name, None)
            sb._MELEE_POT_BUILDS.discard(name)
            sb._STANCE_BUILDS.discard(name)


def test_compare_warns_when_a_side_is_identical_to_not_choosing():
    """逐場完全相同 = 政策沒用到那一招,不是「沒作用」;只有真的全同才提醒。"""
    co = _load("compare_options")
    node = {"id": "blade_100", "options": [{"opt_id": "same"}, {"opt_id": "differs"}]}
    original = co.cell
    co.cell = lambda t: (0.5, 0.4, 7.0) if t[2] != "differs" or t[3] == "wolf" else (0.6, 0.4, 7.0)
    try:
        text = co.compare("warrior_1H", node, [("wolf", ""), ("bandit", "")], 10, workers=1)
    finally:
        co.cell = original
    notes = [line for line in text.splitlines() if line.startswith("注意:")]
    assert len(notes) == 1 and "same" in notes[0], notes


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
