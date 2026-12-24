"""adversarial-review skill 守門(R246):SKILL.md 格式與長度、必查清單的挑選條件、兩支腳本的行為。

為什麼守:審查員只看得到審查包和「改壞了測試沒抓到」的清單。腳本漏掉一個函式、把舊版當新版、
或把沒生效的改壞當成「測試沒抓到」,都不會報錯,只會讓整次審查白做。
用一個小型假專案驗腳本,不依賴這個 repo 的歷史。
"""
import contextlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".claude" / "skills" / "adversarial-review"
SCRIPTS = SKILL / "scripts"
CHECKS = SKILL / "references" / "checks.md"
LISTING_MAX = 1536          # Claude Code:description 在技能清單裡的字數上限
KEEP_AFTER_COMPACT = 5000   # Claude Code:對話壓縮後,每個 skill 只保留前 5,000 tokens

_cache = {}


def _load(name):
    """兩支腳本都 import changes;用固定名稱放進 sys.modules,讓大家拿到同一份。"""
    if name not in _cache:
        if name != "changes":
            sys.modules["changes"] = _load("changes")
        spec = importlib.util.spec_from_file_location(name if name == "changes" else f"adversarial_{name}", SCRIPTS / f"{name}.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod          # dataclass 要查得到自己的模組
        path = list(sys.path)
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.path[:] = path                # 腳本會把自己的資料夾加進 sys.path,別留給其他測試
        _cache[name] = mod
    return _cache[name]


def _skill_text():
    return (SKILL / "SKILL.md").read_text(encoding="utf-8")


# ── SKILL.md 與必查清單 ─────────────────────────────────────
def test_frontmatter_names_the_skill_and_fits_the_listing():
    m = re.match(r"---\n(.*?)\n---\n", _skill_text(), re.S)
    assert m, "SKILL.md 第一行必須是 ---,否則欄位全部失效"
    fields = dict(line.split(": ", 1) for line in m.group(1).splitlines())
    assert fields["name"] == SKILL.name
    assert 0 < len(fields["description"]) <= LISTING_MAX
    for script in ("review_packet.py", "mutate.py"):
        assert script in fields["allowed-tools"], f"{script} 沒預先允許,每次跑都會跳詢問"


def test_body_survives_context_compaction():
    text = _skill_text()
    cjk = len(re.findall(r"[\u3000-\u9fff\uff00-\uffef]", text))
    estimate = cjk * 1.2 + (len(text) - cjk) / 3.5
    assert estimate < KEEP_AFTER_COMPACT, f"SKILL.md 估計 {estimate:.0f} tokens;把細節搬到 references/"


def test_skill_keeps_the_rules_that_fail_silently():
    text = _skill_text()
    assert "提交並推送" in text and "遠端的 main" in text, "沒推送就派 → 審查員審到舊版而且不報錯"
    assert "重現不了就不修" in text and "worktree" in text


def _picked(files, added):
    chosen, skipped = _load("review_packet").pick_checks(CHECKS.read_text(encoding="utf-8"), files, added)
    titles = [re.match(r"## (\d+)\.", c).group(1) for c in chosen]
    return set(titles), len(chosen) + len(skipped)


def test_checks_are_numbered_and_picked_by_what_changed():
    numbers = [int(n) for n in re.findall(r"(?m)^## (\d+)\. ", CHECKS.read_text(encoding="utf-8"))]
    assert numbers == list(range(1, len(numbers) + 1))
    docs, total = _picked(["BUFFS.md"], {"BUFFS.md": "命中 +5%"})
    assert docs == {"12"} and total == len(numbers), "只改文件 → 只查文件那一項"
    combat, _ = _picked(["tesrpg/systems/combat.py"], {"tesrpg/systems/combat.py": "player.active_effects.append(x)"})
    assert {"1", "2", "4", "6", "8"} <= combat and not {"9", "10", "12"} & combat
    assert "10" in _picked(["sim_blunt.py"], {"sim_blunt.py": "N = 5"})[0]
    assert "9" in _picked(["tests/test_x.py"], {"tests/test_x.py": "assert 1"})[0]
    assert {"7", "12", "13"} <= _picked(["tesrpg/data/mastery.json"], {"tesrpg/data/mastery.json": '"pen": 1'})[0]


# ── 假專案 ────────────────────────────────────────────────
OLD = '''def damage(base):
    return base


def retired():
    return 1
'''
NEW = '''LIMIT = 3


def damage(base, armor=0):
    if armor > 5:          # 測試有守
        base = base - 2
    if base > 40:          # 測試沒守
        base = 41
    return base


def orphan():
    return LIMIT
'''
TEST = '''from tesrpg import toy


def run():
    assert toy.damage(10) == 10 and toy.damage(10, 6) == 8 and toy.damage(10, 5) == 10
'''


def _git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                   check=True, capture_output=True)


@contextlib.contextmanager
def _project():
    """兩個提交:R900 把 toy.py 改成 NEW、資料 power 1 → 2;caller.py 仍提到拿掉的函式。"""
    with tempfile.TemporaryDirectory(prefix="review_test_") as tmp:
        root = Path(tmp)
        files = {"tesrpg/__init__.py": "", "tesrpg/toy.py": OLD, "tests/test_toy.py": TEST.replace(", 6) == 8", ") == 10").replace(", 5)", ")"),
                 "tesrpg/caller.py": "from tesrpg.toy import damage, retired\n\n\ndef go():\n    return damage(retired())\n",
                 "tesrpg/data/toy.json": json.dumps([{"id": "axe", "power": 1, "name": "斧"}, {"id": "bow", "power": 5}]),
                 "handoff.md": "## 3\n\n### R899 · 舊\n內文\n"}
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        _git(root, "init", "-q", "-b", "main")
        _git(root, "add", "-A")
        _git(root, "commit", "-qm", "[R899] 起點")
        (root / "tesrpg/toy.py").write_text(NEW, encoding="utf-8")
        (root / "tests/test_toy.py").write_text(TEST, encoding="utf-8")
        (root / "tesrpg/data/toy.json").write_text(json.dumps([{"id": "axe", "power": 2, "name": "斧"}, {"id": "bow", "power": 5}]))
        (root / "handoff.md").write_text("## 3\n\n### R899 · 舊\n內文\n\n### R900 · 新\n內文\n內文\n\n## 4\n", encoding="utf-8")
        _git(root, "add", "-A")
        _git(root, "commit", "-qm", "[R900] 改 toy")
        yield root


def _trees(root, text="", into=None):
    ch = _load("changes")
    span = ch.find_span(text, root)
    return span, ch.export(span.base, into / "old", root), ch.export(span.head, into / "new", root)


def _snapshot(root):
    return {str(p): p.read_bytes() for p in root.rglob("*") if p.is_file() and ".git" not in p.parts}


def test_span_accepts_the_ways_people_name_a_change():
    ch = _load("changes")
    with _project() as root:
        head = ch.git("rev-parse", "HEAD", root=root).strip()
        first = ch.git("rev-parse", "HEAD^", root=root).strip()
        for text in ("", "R900", "r900", head, head[:8], f"{first}..{head}", "HEAD^..HEAD", "R900.."):
            span = ch.find_span(text, root)
            assert (span.base, span.head) == (first, head), text
        (root / "note.txt").write_text("x")
        assert ch.find_span("", root).head == ch.WORK, "有未提交的檔案(含新檔)→ 審現在的工作樹"
        span = ch.find_span("R900..", root)
        assert (span.base, span.head) == (first, ch.WORK), "R900.. = 從里程碑開始到現在"
        assert ch.find_span("R900", root).head == head, "明講里程碑就只看提交過的內容"
        for bad in ("R123", "nope"):
            try:
                ch.find_span(bad, root)
            except SystemExit:
                continue
            raise AssertionError(f"{bad} 應該明確報錯")


def test_export_copies_uncommitted_and_new_files_but_not_ignored_ones():
    with _project() as root, tempfile.TemporaryDirectory() as tmp:
        (root / ".gitignore").write_text("*.log\n")
        (root / "a.log").write_text("x")
        (root / "new.py").write_text("x = 1\n")
        (root / "tesrpg/caller.py").unlink()
        tree = _load("changes").export("工作樹", Path(tmp) / "t", root)
        assert (tree / "new.py").exists() and not (tree / "a.log").exists() and not (tree / "tesrpg/caller.py").exists()


def test_mutations_find_exactly_what_the_tests_miss_and_leave_the_project_alone():
    mu = _load("mutate")
    with _project() as root, tempfile.TemporaryDirectory() as tmp:
        before = _snapshot(root)
        _, old, new = _trees(root, "R900", Path(tmp))
        files = _load("changes").changed_files(old, new)
        mutants, names = mu.collect(old, new, files)
        tests = mu.pick_tests(new, files, names)
        assert tests == ["test_toy"]
        # 只用一個工作台:連續改同一個檔案、大小又相同,最容易誤用上一版的 .pyc
        alive, used, unused = mu.hunt(new, mutants, tests, jobs=1)
        assert used == ["test_toy"] and not unused
        missed = {(m.where, m.before, m.after) for m in alive}
        caught = {(m.where, m.before, m.after) for m in mutants} - missed
        assert {("damage", "armor > 5", "armor >= 5"), ("damage", "base - 2", "base + 2"), ("damage", "2", "3")} <= caught
        assert {("damage", "base > 40", "base >= 40"), ("damage", "41", "42"), ("LIMIT", "3", "4"), ("axe.power", "2", "3")} <= {
            (w if w != "(模組層級)" else "LIMIT", b, a) for w, b, a in missed}
        text = mu.report(_load("changes").Span("a" * 40, "b" * 40), len(mutants), mutants, alive, used, unused)
        assert "toy.json:axe.power" in text.split("怎麼改壞都沒人發現")[1] and "toy.py:damage" not in text.split("怎麼改壞都沒人發現")[1]
        assert _snapshot(root) == before, "不可動到專案本身"


def test_each_mutation_is_judged_alone():
    """改壞的內容真的有被跑到,而且不受前一次影響:大小相同、又在同一秒寫入時,Python 會誤用上一版的 .pyc;
    前一個檔案沒還原,會把後面無辜的改動也判成「抓到了」。"""
    mu = _load("mutate")
    with _project() as root, tempfile.TemporaryDirectory() as tmp:
        _, old, new = _trees(root, "R900", Path(tmp))
        source = (new / "tesrpg/toy.py").read_text(encoding="utf-8")
        caught = mu.Mutant("tesrpg/toy.py", 5, "damage", "", "抓得到", source.replace("armor > 5", "armor > 6").encode(), 0)
        missed = mu.Mutant("tesrpg/toy.py", 7, "damage", "", "抓不到", source.replace("base > 40", "base > 41").encode(), 0)
        power = next(m for m in mu.json_mutants(old, new, "tesrpg/data/toy.json"))
        assert json.loads(power.content)[0]["power"] == 3 and power.after == "3", "資料真的改到了"
        alive, _, _ = mu.hunt(new, [caught, missed, caught, power, caught, missed, caught, missed], ["test_toy"], jobs=1)
        assert alive == [missed, power, missed, missed]
        slow, mu.SLOW = mu.SLOW, 0
        try:
            assert mu.hunt(new, [caught], ["test_toy"], jobs=1)[:2] == ([], ["test_toy"]), "唯一的測試再慢也要用"
        finally:
            mu.SLOW = slow


def test_nested_functions_are_attributed_to_the_inner_one():
    ch = _load("changes")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "n.py"
        path.write_text("A = 1\n\n\ndef outer():\n    if A:\n        def inner():\n            return 1\n    return 2\n")
        assert [ch.innermost(path, n) and ch.innermost(path, n)[0] for n in (1, 4, 7, 8)] == [None, "outer", "inner", "outer"]


def test_mutations_skip_comments_text_and_defaults():
    mu, ch = _load("mutate"), _load("changes")
    with tempfile.TemporaryDirectory() as tmp:
        old, new = Path(tmp) / "old", Path(tmp) / "new"
        for tree, body in ((old, "def f(d):\n    x = d['a'] + 1\n    return x\n"),
                           (new, "def f(d):\n    x = d['a'] + 1  # 只加註解\n    say('只印一句', style='red')\n"
                                 "    y = d.get('b', 7)\n    log(f'{x + 1} 點')\n    return x\n")):
            (tree / "tesrpg").mkdir(parents=True)
            (tree / "tesrpg/f.py").write_text(body, encoding="utf-8")
        assert ch.code_lines(old, new, "tesrpg/f.py") == {3, 4, 5}
        mutants, _ = mu.collect(old, new, ["tesrpg/f.py"])
        assert mutants == [], [(m.before, m.after) for m in mutants]


def test_long_expressions_show_the_part_that_changed():
    before = "call(" + ", ".join(f"argument_{i}" for i in range(12)) + ")"
    a, b = _load("mutate")._window(before, before.replace("argument_6", "argument_X"))
    assert "argument_6" in a and "argument_X" in b and len(a) <= 70 and a != b


def test_limit_is_shared_between_functions():
    mu = _load("mutate")
    many = [mu.Mutant("a.py", i, "big", "x", "y", b"%d" % i, 0) for i in range(20)] + [mu.Mutant("a.py", 99, "small", "x", "y", b"z", 2)]
    assert [len(mu.spread(many, limit)) for limit in (1, 4, 99)] == [1, 4, 21]
    assert "small" in {m.where for m in mu.spread(many, 4)}, "小函式不能被大函式擠掉"


# ── 審查包 ────────────────────────────────────────────────
def test_packet_maps_functions_data_rules_and_warns_about_loose_ends():
    rp = _load("review_packet")
    with _project() as root, tempfile.TemporaryDirectory() as tmp:
        span, old, new = _trees(root, "R900", Path(tmp))
        text, warnings, facts = rp.build(span, old, new, root)
        assert f"`{span.head}`" in text and f"`{old}`" in text and "[R900] 改 toy" in text
        assert re.search(r"toy\.py:4` \*\*damage\*\*\(改\)\n  - 遊戲裡:.*caller\.py:5 go\n  - 測試:test_toy", text), text
        assert "`toy.json` axe.power:1 → 2" in text and "bow" not in text
        assert "`handoff.md` 第 6–9 行(R900)" in text, "只給這次里程碑的行號"
        assert "**測試**" in text and "`tests/test_toy.py`" in text
        joined = "\n".join(warnings)
        assert "還沒推送" in joined and "orphan 沒有任何遊戲程式使用" in joined and "retired 已拿掉,但還有" in joined
        assert facts["files"] == 4 and "9. 測試空轉" in facts["checks"]


def test_packet_refuses_places_it_should_not_touch():
    rp = _load("review_packet")
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "別人的檔案.txt").write_text("x")
        for out in (str(ROOT / "review_out"), tmp):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                assert rp.main(["HEAD", "--out", out]) == 2
            assert "✗" in err.getvalue()
        assert (Path(tmp) / "別人的檔案.txt").exists() and not (ROOT / "review_out").exists()


def test_packet_runs_on_the_real_repository():
    rp = _load("review_packet")
    with tempfile.TemporaryDirectory() as tmp:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert rp.main(["HEAD", "--out", str(Path(tmp) / "p")]) == 0
        assert "審查包:" in out.getvalue() and (Path(tmp) / "p" / "old" / "tesrpg" / "main.py").exists()
        with contextlib.redirect_stdout(io.StringIO()):
            assert rp.main(["HEAD", "--out", str(Path(tmp) / "p")]) == 0, "同一個資料夾可以重跑"


def test_json_lists_are_matched_by_id_or_content_not_position():
    ch = _load("changes")
    assert ch.json_changes([{"id": "a", "n": 1}, {"id": "b", "n": 2}], [{"id": "b", "n": 2}, {"id": "a", "n": 3}]) == [((1, "n"), "a.n", 1, 3)]
    assert ch.json_changes(["甲", "乙", "丙"], ["甲", "新", "乙", "丙"]) == [((1,), "#1", None, "新")]
    assert ch.json_changes({"x": {"y": 1}}, {"x": {}}) == [(("x", "y"), "x.y", 1, None)]


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_adversarial_review_skill OK")
