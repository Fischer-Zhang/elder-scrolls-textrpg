"""這次改動動到哪些函式、哪些資料值(review_packet.py 與 mutate.py 共用)。

只讀 git 物件與檔案:版本內容一律展開到暫存目錄再讀,不碰工作樹,也不改任何 git 狀態。
"""
from __future__ import annotations

import ast
import contextlib
import difflib
import functools
import io
import json
import re
import shutil
import subprocess
import tarfile
import tokenize
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
WORK = "工作樹"          # 還沒提交的改動,當成「新版」

GROUPS = (                # 檔案分類:由上往下第一個符合的為準
    ("測試", r"tests/"),
    ("資料", r"tesrpg/data/.*\.json"),
    ("前端", r"tesrpg/web/static/"),
    ("遊戲程式", r"tesrpg/.*\.py"),
    ("模擬", r"sim_\w+\.py"),
    ("文件", r".*\.md"),
    ("工具", r".*"),
)


def git(*args: str, root: Path = ROOT, binary: bool = False):
    run = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if run.returncode:
        raise SystemExit(f"✗ git {' '.join(args[:3])}:{run.stderr.decode(errors='replace').strip()[:200]}")
    return run.stdout if binary else run.stdout.decode("utf-8", errors="replace")


def group_of(path: str) -> str:
    return next(name for name, pattern in GROUPS if re.fullmatch(pattern + (".*" if pattern.endswith("/") else ""), path))


@dataclass
class Span:
    """要審的範圍:base 是舊版提交,head 是新版提交(或 WORK)。"""
    base: str
    head: str
    subjects: list[str] = field(default_factory=list)

    def label(self) -> str:
        return f"{self.base[:7]} → {self.head if self.head == WORK else self.head[:7]}"


def _tag(subject: str) -> str | None:
    m = re.match(r"\[?(R\d+[a-z]?)\b", subject)
    return m and m.group(1)


def find_span(text: str = "", root: Path = ROOT) -> Span:
    """'' = 有未提交的改動就審它,否則審最近一個里程碑;也收 R245、提交碼、a..b。
    R245.. 或 提交碼.. = 從那裡的舊版一直到現在(含未提交的改動)。"""
    dirty = bool(git("status", "--porcelain", "--untracked-files=normal", root=root).strip())
    if not text:
        if dirty:
            return Span(git("rev-parse", "HEAD", root=root).strip(), WORK, ["(還沒提交的改動)"])
        text = _tag(git("log", "-1", "--format=%s", root=root)) or "HEAD"
    if text.endswith("..") and text != "..":
        since = find_span(text[:-2], root)
        head = WORK if dirty else git("rev-parse", "HEAD", root=root).strip()
        return Span(since.base, head, since.subjects + ["(之後到現在的改動)"])
    if ".." in text:
        base, head = re.split(r"\.{2,3}", text, maxsplit=1)
        base, head = (git("rev-parse", "--verify", f"{x or 'HEAD'}^{{commit}}", root=root).strip() for x in (base, head))
    elif re.fullmatch(r"[Rr]\d+[a-z]?", text):
        tag = "R" + text[1:]
        own = [line.split("\t", 1) for line in git("log", "-400", "--format=%H%x09%s", root=root).splitlines()]
        own = [sha for sha, subject in own if _tag(subject) == tag]
        if not own:
            raise SystemExit(f"✗ 最近 400 個提交裡沒有 {tag};請改給提交碼或 a..b")
        base, head = git("rev-parse", f"{own[-1]}^", root=root).strip(), own[0]
    else:
        head = git("rev-parse", "--verify", f"{text}^{{commit}}", root=root).strip()
        base = git("rev-parse", f"{head}^", root=root).strip()
    return Span(base, head, git("log", "--format=%h %s", f"{base}..{head}", root=root).splitlines())


def export(version: str, dest: Path, root: Path = ROOT) -> Path:
    """把一個版本展開到 dest(工作樹 = 複製已追蹤與未忽略的檔案)。"""
    dest.mkdir(parents=True, exist_ok=True)
    if version != WORK:
        with tarfile.open(fileobj=io.BytesIO(git("archive", version, root=root, binary=True))) as tar:
            tar.extractall(dest, filter="data")
        return dest
    for name in git("ls-files", "-coz", "--exclude-standard", root=root).split("\0"):
        src = root / name
        if name and src.is_file():
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest / name)
    return dest


def changed_files(old: Path, new: Path) -> list[str]:
    def listing(tree: Path) -> dict[str, bytes]:
        return {str(p.relative_to(tree)): p.read_bytes() for p in tree.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts}
    a, b = listing(old), listing(new)
    return sorted(name for name in a.keys() | b.keys() if a.get(name) != b.get(name))


def _diff(old: Path, new: Path, name: str) -> str:
    a, b = old / name, new / name
    return subprocess.run(["git", "diff", "--no-index", "--no-color", "-U0",
                           str(a if a.exists() else "/dev/null"), str(b if b.exists() else "/dev/null")],
                          capture_output=True).stdout.decode("utf-8", errors="replace")


def changed_lines(old: Path, new: Path, name: str) -> tuple[set[int], int, int]:
    """回傳(新版裡改到的行號, 新增行數, 刪除行數);純刪除算在它前一行。"""
    lines, plus, minus = set(), 0, 0
    for m in re.finditer(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", _diff(old, new, name), re.M):
        gone, start, count = int(m[1] or 1), int(m[2]), int(m[3] or 1)
        plus, minus = plus + count, minus + gone
        lines |= set(range(start, start + count)) if count else {max(start, 1)}
    return lines, plus, minus


def _bare(row: str) -> str:
    """去掉行尾註解後的程式(字串裡的 # 照留:先試著當成程式解析,最短能解析的那段就是)。"""
    for m in re.finditer(r"#", row):
        with contextlib.suppress(tokenize.TokenError, SyntaxError, IndentationError):
            tokens = list(tokenize.generate_tokens(io.StringIO(row.strip()).readline))
            start = next((t.start[1] for t in tokens if t.type == tokenize.COMMENT), None)
            return row.strip()[:start].strip() if start is not None else row.strip()
        return row[:m.start()].strip()
    return row.strip()


def code_lines(old: Path, new: Path, name: str) -> set[int]:
    """Python 檔裡真的改到程式的行;只動註解或空白的不算。"""
    rows = (new / name).read_text(encoding="utf-8").splitlines()
    before = {_bare(line[1:]) for line in _diff(old, new, name).splitlines() if line.startswith("-") and not line.startswith("---")}
    return {i for i in changed_lines(old, new, name)[0] if i <= len(rows) and _bare(rows[i - 1]) not in before | {""}}


@dataclass
class Place:
    """新版裡一個被改到的函式,或模組層級的常數。"""
    file: str
    name: str
    line: int
    end: int
    is_new: bool
    is_constant: bool = False


@functools.lru_cache(maxsize=256)
def _outline(path: Path, _stamp: tuple) -> tuple[list[tuple[str, int, int]], list[tuple[str, int, int]]]:
    """(所有函式, 模組層級的常數),各是(名稱, 起始行, 結束行)。只走語句、不走進運算式,大檔才快。"""
    tree = ast.parse(path.read_bytes())
    defs, constants, stack = [], [], [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defs.append((node.name, node.lineno, node.end_lineno))
        for part in ("body", "orelse", "finalbody", "handlers", "cases"):
            below = getattr(node, part, None)
            stack += below if isinstance(below, list) else []
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        constants += [(t.id, node.lineno, node.end_lineno) for t in targets if isinstance(t, ast.Name)]
    return sorted(defs, key=lambda d: d[1]), constants


def outline(path: Path) -> tuple[list[tuple[str, int, int]], list[tuple[str, int, int]]]:
    if not path.exists():
        return [], []
    stat = path.stat()
    return _outline(path, (stat.st_mtime_ns, stat.st_size))


def innermost(path: Path, line: int) -> tuple[str, int, int] | None:
    return max((d for d in outline(path)[0] if d[1] <= line <= d[2]), key=lambda d: d[1], default=None)


def changed_places(old: Path, new: Path, name: str, lines: set[int]) -> list[Place]:
    """改到的行 → 最內層的函式;不在函式裡的 → 模組層級的常數。"""
    known = {word for part in outline(old / name) for word, _, _ in part}
    found: dict[tuple[str, int], Place] = {}
    for line in sorted(lines):
        inner = innermost(new / name, line)
        for word, start, end in [inner] if inner else [c for c in outline(new / name)[1] if c[1] <= line <= c[2]]:
            found[(word, start)] = Place(name, word, start, end, word not in known, not inner)
    return list(found.values())


def _pairs(old: list, new: list) -> list[tuple[int, str, object, object]]:
    """兩個清單的對位:(新版位置, 名稱, 舊元素, 新元素)。有 id 的照 id;沒有的照內容,
    免得中間插一筆就讓後面全部看起來都改了。"""
    def name(v) -> str | None:
        return next((str(v[k]) for k in ("id", "opt_id", "key") if isinstance(v, dict) and k in v), None)

    if old and new and all(name(v) for v in old + new):
        was = {name(v): v for v in old}
        now = {name(v): (i, v) for i, v in enumerate(new)}
        return ([(i, n, was.get(n), v) for n, (i, v) in now.items()]
                + [(0, n, v, None) for n, v in was.items() if n not in now])
    text = [[json.dumps(v, ensure_ascii=False, sort_keys=True) for v in rows] for rows in (old, new)]
    out = []
    for op, a, a_end, b, b_end in difflib.SequenceMatcher(None, *text, autojunk=False).get_opcodes():
        for k in range(max(a_end - a, b_end - b) if op != "equal" else 0):
            out.append((b + k, f"#{b + k}", old[a + k] if a + k < a_end else None, new[b + k] if b + k < b_end else None))
    return out


def json_changes(old, new, path: tuple = (), label: str = "") -> list[tuple[tuple, str, object, object]]:
    """兩份 JSON 的差異:(新版裡的真實路徑, 給人看的路徑, 舊值, 新值);缺的一邊是 None。"""
    if old == new:
        return []
    if isinstance(old, dict) and isinstance(new, dict):
        pairs = [(k, str(k), old.get(k), new.get(k)) for k in [*new, *(k for k in old if k not in new)]]
    elif isinstance(old, list) and isinstance(new, list):
        pairs = _pairs(old, new)
    else:
        return [(path, label, old, new)]
    return [change for real, name, was, now in pairs
            for change in json_changes(was, now, path + (real,), f"{label}.{name}".lstrip("."))]


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
