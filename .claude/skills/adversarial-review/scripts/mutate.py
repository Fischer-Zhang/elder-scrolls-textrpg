#!/usr/bin/env python3
"""把這次改到的程式和資料逐一故意改壞,看現有測試抓不抓得到。

    python3 mutate.py                      # 有未提交的改動就測它,否則測最近一個里程碑
    python3 mutate.py R245                 # 也收提交碼、a..b;R245.. = 那個里程碑到現在,含未提交的改動
    python3 mutate.py R245 --only sweep_strike,windup_raise --max 200
    python3 mutate.py R245 --tests test_mastery,test_combat

列出的每一行都是「改壞了,測試還是綠」:可能是測試缺口,也可能改了其實沒差,要人判斷。
只在暫存副本上改,不動工作樹;只印結果、離開碼恆為 0(範圍打錯才是 2)。
"""
from __future__ import annotations

import argparse
import ast
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from queue import Queue

sys.path.insert(0, str(Path(__file__).resolve().parent))
import changes as ch  # noqa: E402

RUN_ONE = "import importlib,sys; sys.path[:0]=['.','tests']; importlib.import_module(sys.argv[1]).run()"
MAX_TESTS = 14          # 最多用幾個測試模組(改到的優先,其餘照提到幾個相關名稱排)
SLOW, BUDGET = 3.0, 8.0  # 單一測試、全部測試最多幾秒:沒被抓到的那幾處,每一處都要把測試全部跑完
COMMON = 0.25           # 名稱出現在超過這個比例的測試裡 = 太普通,不拿來挑測試
SWAP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq,
        ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is,
        ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult}


@dataclass
class Mutant:
    file: str
    line: int
    where: str      # 所在函式或資料路徑
    before: str
    after: str
    content: bytes  # 整個檔案改壞後的內容
    rank: int       # 小的先跑:狀態寫入與條件最值得測


def _code(node: ast.AST) -> str:
    return " ".join(ast.unparse(node).split())


def _window(before: str, after: str, width: int = 70) -> tuple[str, str]:
    """長句只留不一樣的那一段,前後各帶一點上下文。"""
    if max(len(before), len(after)) <= width:
        return before, after
    head = len(os.path.commonprefix([before, after]))
    tail = min(len(os.path.commonprefix([before[::-1], after[::-1]])), min(len(before), len(after)) - head)
    a = max(0, head - 24)
    cut = [t[a:len(t) - max(0, tail - 16)] for t in (before, after)]
    return tuple(("…" if a else "") + (t if len(t) <= width else t[:width - 1] + "…") for t in cut)


def _is_text(node: ast.AST) -> bool:
    return isinstance(node, ast.JoinedStr) or isinstance(node, ast.Constant) and isinstance(node.value, str)


def _only_prints(node: ast.Call) -> bool:
    """只印一句固定文字的呼叫(戰報旁白):拿掉也只少一句話,不值得佔名額。"""
    return bool(node.args) and all(_is_text(a) for a in node.args)


def _variants(node: ast.AST):
    """一個語法節點的改壞法:(優先序, 換上去的節點;None = 整句拿掉)。"""
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        if not _only_prints(node.value):
            yield 0, None
    elif isinstance(node, (ast.Assign, ast.AugAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if isinstance(node, ast.AugAssign) or any(isinstance(t, (ast.Attribute, ast.Subscript)) for t in targets):
            yield 0, None
    elif isinstance(node, (ast.Continue, ast.Break)):
        yield 0, None
    elif isinstance(node, ast.BoolOp):
        for i in range(len(node.values)):
            rest = node.values[:i] + node.values[i + 1:]
            yield 1, rest[0] if len(rest) == 1 else ast.BoolOp(node.op, rest)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        yield 1, node.operand
    elif isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in SWAP:
        yield 1, ast.Compare(node.left, [SWAP[type(node.ops[0])]()], node.comparators)
    elif isinstance(node, ast.IfExp):
        yield 1, node.body
        yield 1, node.orelse
    elif isinstance(node, ast.Call):
        for i, kw in enumerate(node.keywords):
            if kw.arg and not isinstance(kw.value, ast.Constant):
                yield 2, ast.Call(node.func, node.args, node.keywords[:i] + node.keywords[i + 1:])
    elif isinstance(node, ast.BinOp) and type(node.op) in SWAP and not (_is_text(node.left) or _is_text(node.right)):
        yield 2, ast.BinOp(node.left, SWAP[type(node.op)](), node.right)
    elif isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            yield 1, ast.Constant(not node.value)
        elif isinstance(node.value, int):
            yield 2, ast.Constant(node.value + 1)
        elif isinstance(node.value, float):
            yield 2, ast.Constant(node.value * 1.5 if node.value else 0.5)


def _walk_code(node: ast.AST):
    """走訪會影響行為的節點:跳過 f-string 內部(顯示文字)、型別註記,以及 .get(鍵, 預設) 的預設值
    (資料裡一定有那個鍵,改了永遠沒差)。"""
    default = isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get"
    for name, value in ast.iter_fields(node):
        if name in ("annotation", "returns", "decorator_list", "type_comment"):
            continue
        if default and name == "args":
            value = value[:1]
        for child in value if isinstance(value, list) else [value]:
            if isinstance(child, ast.AST) and not isinstance(child, ast.JoinedStr):
                yield child
                yield from _walk_code(child)


def python_mutants(tree: Path, name: str, lines: set[int], places: list[ch.Place]):
    raw = (tree / name).read_bytes()
    starts = [0]
    for row in raw.splitlines(keepends=True):
        starts.append(starts[-1] + len(row))
    for node in _walk_code(ast.parse(raw)):
        if not hasattr(node, "lineno") or node.lineno not in lines:
            continue
        a, b = starts[node.lineno - 1] + node.col_offset, starts[node.end_lineno - 1] + node.end_col_offset
        inside = [p for p in places if p.line <= node.lineno <= p.end]
        where = max(inside, key=lambda p: p.line).name if inside else "(模組層級)"
        for rank, new in _variants(node):
            text = "pass" if new is None else f"({ast.unparse(ast.fix_missing_locations(new))})"
            before, after = (_code(node)[:70], "(拿掉)") if new is None else _window(_code(node), _code(new))
            yield Mutant(name, node.lineno, where, before, after, raw[:a] + text.encode() + raw[b:], rank)


def json_mutants(old: Path, new: Path, name: str):
    data, before = ch.load_json(new / name), ch.load_json(old / name)
    if data is None or before is None:
        return

    def leaves(path, label, value):
        if isinstance(value, dict):
            for k, v in value.items():
                yield from leaves(path + (k,), f"{label}.{k}", v)
        elif isinstance(value, (bool, int, float)):
            yield path, label, value

    for path, label, _was, now in ch.json_changes(before, data):
        for leaf, where, value in leaves(path, label, now):
            worse = (not value) if isinstance(value, bool) else value + 1 if isinstance(value, int) else round(value * 1.5, 4)
            broken = copy.deepcopy(data)
            spot = broken
            for step in leaf[:-1]:
                spot = spot[step]
            spot[leaf[-1]] = worse
            yield Mutant(name, 0, where, str(value), str(worse),
                         json.dumps(broken, ensure_ascii=False, indent=1).encode(), 1)


def collect(old: Path, new: Path, files: list[str], only: set[str] | None = None) -> tuple[list[Mutant], set[str]]:
    """全部可改壞的地方,以及拿來挑測試的名稱。"""
    mutants, names = [], set()
    for name in files:
        if not (new / name).exists() or ch.group_of(name) not in ("遊戲程式", "資料"):
            continue
        if name.endswith(".py"):
            lines = ch.code_lines(old, new, name)
            places = ch.changed_places(old, new, name, lines)
            names |= {p.name for p in places}
            mutants += python_mutants(new, name, lines, places)
        else:
            found = list(json_mutants(old, new, name))
            names |= {part for m in found for part in m.where.split(".") if re.fullmatch(r"[a-z]\w{3,}", part)}
            mutants += found
    seen, unique = set(), []
    for m in mutants:
        key = (m.file, m.content)
        if key not in seen and (only is None or m.where in only or m.where.split(".")[-1] in only):
            seen.add(key)
            unique.append(m)
    return unique, names


def spread(mutants: list[Mutant], limit: int) -> list[Mutant]:
    """超過上限時每個函式輪流取,免得一個大函式吃光名額。"""
    lanes: dict[tuple[str, str], list[Mutant]] = {}
    for m in sorted(mutants, key=lambda m: (m.rank, m.line)):
        lanes.setdefault((m.file, m.where), []).append(m)
    out = []
    while lanes and len(out) < limit:
        for key in list(lanes):
            out.append(lanes[key].pop(0))
            if not lanes[key]:
                del lanes[key]
            if len(out) == limit:
                break
    return out


def pick_tests(tree: Path, files: list[str], names: set[str]) -> list[str]:
    """挑「提到這次改到的名稱」的測試:這次也改到的排前面,其餘照提到幾個排;太普通的名稱不算。"""
    texts = {p.stem: p.read_text(encoding="utf-8") for p in (tree / "tests").glob("test_*.py")}
    hits = {n: {t for t, body in texts.items() if re.search(rf"\b{re.escape(n)}\b", body)} for n in names}
    telling = {n: found for n, found in hits.items() if 0 < len(found) <= max(3, COMMON * len(texts))}
    score = {t: sum(t in found for found in telling.values()) for t in texts}
    touched = {Path(f).stem for f in files if f.startswith("tests/")}
    return sorted((t for t in texts if score[t]), key=lambda t: (t not in touched, -score[t], t))[:MAX_TESTS]


def run_test(tree: Path, test: str, timeout: float) -> bool:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "", "PYTHONHASHSEED": "0"}
    try:
        return subprocess.run([sys.executable, "-c", RUN_ONE, test], cwd=tree, env=env, timeout=timeout,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def hunt(new: Path, mutants: list[Mutant], tests: list[str], jobs: int,
         touched: set[str] = frozenset()) -> tuple[list[Mutant], list[str], list[str]]:
    """回傳(測試沒抓到的, 實際用的測試, 沒用到的測試與原因)。"""
    texts = {t: (new / "tests" / f"{t}.py").read_text(encoding="utf-8") for t in tests}
    with tempfile.TemporaryDirectory(prefix="mutate_") as tmp, ThreadPoolExecutor(jobs) as pool:
        desks: Queue[Path] = Queue()
        for i in range(jobs):
            desks.put(Path(shutil.copytree(new, Path(tmp) / str(i))))

        def healthy(test: str) -> tuple[str, bool, float]:
            desk, t0 = desks.get(), time.time()
            try:
                return test, run_test(desk, test, 120), time.time() - t0
            finally:
                desks.put(desk)

        usable, unused, spent = [], [], 0.0
        for test, ok, took in pool.map(healthy, tests):       # 依相關程度排好的,預算用完就不再加
            if ok and (not usable or took <= SLOW and spent + took <= BUDGET):
                usable.append((test, took))
                spent += took
            else:
                unused.append(f"{test}({'原本就不過' if not ok else '太慢' if took > SLOW else '時間用完'})")
        stamps = count(1)

        def survives(m: Mutant) -> bool:
            # 最可能抓到的先跑(這次也改到的、提到這個函式的、跑得快的),早點抓到就早點停
            order = sorted(usable, key=lambda x: (x[0] not in touched, m.where.split(".")[-1] not in texts[x[0]], x[1]))
            desk = desks.get()
            spot = desk / m.file
            original = spot.read_bytes()
            try:
                spot.write_bytes(m.content)
                # .pyc 用「秒 + 檔案大小」判斷過期;同一秒內改兩次會拿到上一版,所以每次給不同的時間
                os.utime(spot, (2_000_000_000 + next(stamps),) * 2)
                return all(run_test(desk, t, took * 6 + 15) for t, took in order)
            finally:
                spot.write_bytes(original)
                os.utime(spot, (2_000_000_000 + next(stamps),) * 2)
                desks.put(desk)

        alive = list(pool.map(survives, mutants)) if usable else [True] * len(mutants)
    return [m for m, a in zip(mutants, alive) if a], [t for t, _ in usable], unused


def report(span: ch.Span, total: int, ran: list[Mutant], alive: list[Mutant], used: list[str], unused: list[str]) -> str:
    out = [f"故意改壞 {len(ran)} 處(共可改 {total} 處),測試沒抓到 {len(alive)} 處。範圍 {span.label()}"]
    out.append(f"用的測試({len(used)}):{' '.join(used) or '沒有任何測試提到這次的改動'}")
    if unused:
        out.append(f"沒拿來用:{' '.join(unused)};需要時用 --tests 指定")
    for m in sorted(alive, key=lambda m: (m.file, m.line, m.where)):
        spot = f"{m.file}:{m.line} {m.where}" if m.line else f"{m.file} {m.where}"
        out.append(f"  {spot}\n      {m.before}  →  {m.after}")
    missing = sorted({(m.file, m.where) for m in ran} - {(m.file, m.where) for m in ran if m not in alive})
    if missing:
        out.append("整段都沒被測到(怎麼改壞都沒人發現):" + "、".join(f"{Path(f).name}:{w}" for f, w in missing))
    return "\n".join(out)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("span", nargs="?", default="", help="R245、提交碼或 a..b;省略 = 未提交的改動或最近一個里程碑")
    ap.add_argument("--only", help="只改這些函式或資料鍵,逗號分隔")
    ap.add_argument("--tests", help="指定測試模組,逗號分隔(預設自動挑)")
    ap.add_argument("--max", type=int, default=90, help="最多改壞幾處(預設 90)")
    ap.add_argument("--jobs", type=int, default=max(2, min(12, (os.cpu_count() or 4) // 2 + 1)))
    args = ap.parse_args(argv)
    try:
        span = ch.find_span(args.span)
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="mutate_src_") as tmp:
        old, new = ch.export(span.base, Path(tmp) / "old"), ch.export(span.head, Path(tmp) / "new")
        files = ch.changed_files(old, new)
        everything, names = collect(old, new, files, set(args.only.split(",")) if args.only else None)
        chosen = spread(everything, args.max)
        if not chosen:
            print(f"沒有可以改壞的遊戲程式或數值。範圍 {span.label()}")
            return 0
        tests = args.tests.split(",") if args.tests else pick_tests(new, files, names)
        alive, used, unused = hunt(new, chosen, tests, args.jobs, {Path(f).stem for f in files})
        print(report(span, len(everything), chosen, alive, used, unused))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
