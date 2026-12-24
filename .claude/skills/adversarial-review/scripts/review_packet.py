#!/usr/bin/env python3
"""把一次改動整理成審查包,讓審查員不必從頭找路。

    python3 review_packet.py R245 --out /tmp/xxx/review_R245
    python3 review_packet.py --out DIR            # 有未提交的改動就整理它,否則整理最近一個里程碑

在 --out 底下寫 packet.md(改了哪些函式、誰呼叫、哪些測試提到、資料舊值→新值、該查哪幾項)
和 old/(改動前的整份程式,供新舊比對)。畫面只印摘要與要先處理的警告。不動工作樹與 git 狀態。
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import changes as ch  # noqa: E402

CHECKS = Path(__file__).resolve().parents[1] / "references" / "checks.md"
SHOW = 6                # 每個函式最多列幾個呼叫處
MARK = "packet.md"      # 有這個檔的資料夾才是我們建的,才可以清掉重來


class Code:
    """新版所有 .py 的內容,以及「某一行在哪個函式裡」。"""

    def __init__(self, tree: Path):
        self.tree = tree
        self.texts = {str(p.relative_to(tree)): p.read_text(encoding="utf-8")
                      for p in sorted(tree.rglob("*.py")) if "__pycache__" not in p.parts}

    def inside(self, name: str, line: int) -> str:
        return (ch.innermost(self.tree / name, line) or ("",))[0]

    def mentions(self, word: str, group: str) -> list[tuple[str, int]]:
        """提到這個名稱的(檔案, 行號);定義那行和行尾註解不算,同一行只算一次。"""
        out, pattern = [], re.compile(rf"(?<!def )\b{re.escape(word)}\b")
        for name, text in self.texts.items():
            if ch.group_of(name) != group or word not in text:
                continue
            for m in pattern.finditer(text):
                start = text.rfind("\n", 0, m.start()) + 1
                spot = (name, text.count("\n", 0, start) + 1)
                if "#" not in text[start:m.start()] and spot not in out:
                    out.append(spot)
        return out


def pick_checks(text: str, files: list[str], added: dict[str, str]) -> tuple[list[str], list[str]]:
    """回傳(這次要查的整段文字, 沒列入的標題)。"""
    chosen, skipped = [], []
    for part in re.split(r"(?m)^(?=## \d+\. )", text)[1:]:
        m = re.match(r'(## \d+\. .+?) <!-- files="(.*?)" text="(.*?)" -->\n', part)
        if not m:
            raise SystemExit(f"✗ checks.md 的標題缺挑選條件:{part.splitlines()[0][:40]}")
        hit = any(re.search(m[2], f) and re.search(m[3], added.get(f, "") or " ", re.M) for f in files)
        (chosen if hit else skipped).append(m[1] + "\n" + part[m.end():].rstrip() if hit else m[1][3:])
    return chosen, skipped


def added_text(old: Path, new: Path, name: str) -> str:
    if not (new / name).exists():
        return ""
    rows = (new / name).read_text(encoding="utf-8", errors="replace").splitlines()
    lines, _, _ = ch.changed_lines(old, new, name)
    return "\n".join(rows[i - 1] for i in sorted(lines) if i <= len(rows))


def spans(numbers: set[int]) -> str:
    """{3,4,5,9} → 3–5、9"""
    out, run = [], []
    for n in sorted(numbers) + [None]:
        if run and n != run[-1] + 1 if n is not None else run:
            out.append(str(run[0]) if len(run) == 1 else f"{run[0]}–{run[-1]}")
            run = []
        if n is not None:
            run.append(n)
    return "、".join(out)


def _brief(value) -> str:
    if value is None:
        return "(無)"
    text = str(value) if not isinstance(value, str) else value
    return text if len(text) <= 60 else text[:59] + "…"


def rule_lines(tree: Path, tags: set[str]) -> list[str]:
    """handoff.md 裡這次里程碑的本體在第幾行(只給行號,不搬內文)。"""
    path = tree / "handoff.md"
    if not path.exists():
        return []
    rows, out = path.read_text(encoding="utf-8").splitlines(), []
    for tag in sorted(tags):
        start = next((i for i, r in enumerate(rows, 1) if re.match(rf"### {tag}\b", r)), None)
        if start:
            end = next((i for i, r in enumerate(rows[start:], start + 1) if re.match(r"#{1,3} ", r)), len(rows) + 1)
            out.append(f"`handoff.md` 第 {start}–{end - 1} 行({tag})")
    return out


def build(span: ch.Span, old: Path, new: Path, root: Path = ch.ROOT) -> tuple[str, list[str], dict]:
    files, code = ch.changed_files(old, new), Code(new)
    warnings, facts = [], {}
    groups, added, changed = defaultdict(list), {}, {}
    for name in files:
        lines, plus, minus = ch.changed_lines(old, new, name)
        added[name], changed[name] = added_text(old, new, name), lines
        where = f",改到第 {spans(lines)} 行" if name.endswith(".md") and len(lines) <= 60 and (new / name).exists() else ""
        groups[ch.group_of(name)].append(f"- `{name}` +{plus} −{minus}{where}")

    out = [f"# 審查包 {span.label()}", ""]
    out += [f"- 新版:`{span.head}`;舊版:`{span.base}`,整份程式在 `{old}`"]
    out += [f"- 提交:{s}" for s in span.subjects]
    out += [f"- 看差異:`git diff {span.base[:10]} {span.head[:10] if span.head != ch.WORK else ''} -- 檔名`".replace("  ", " "),
            "- 新舊比對:同一支腳本在兩個目錄各跑一次再 diff,兩邊都用 `PYTHONPATH=. python3 /tmp/你的腳本.py`"]
    rules = rule_lines(new, set(re.findall(r"\bR\d+[a-z]?\b", " ".join(span.subjects))))
    out += [f"- 規則原文:{'、'.join(rules)};只讀這幾行,不要通讀"] if rules else []

    out += ["", "## 改到的檔案"]
    for group in dict.fromkeys(g for g, _ in ch.GROUPS):
        out += [f"**{group}**", *groups[group]] if groups.get(group) else []

    rows, lost = [], []
    for name in (f for f in files if f.endswith(".py") and ch.group_of(f) == "遊戲程式" and (new / f).exists()):
        for p in ch.changed_places(old, new, name, ch.code_lines(old, new, name)):
            game = [(f, i) for f, i in code.mentions(p.name, "遊戲程式") if not (f == name and p.line <= i <= (p.end if p.is_constant else p.line))]
            tests = sorted({Path(f).stem for f, _ in code.mentions(p.name, "測試")})
            sims = sorted({Path(f).stem for f, _ in code.mentions(p.name, "模擬")})
            spots = [f"{Path(f).name}:{i} {code.inside(f, i)}".strip() for f, i in game]
            rows.append(f"- `{name}:{p.line}` **{p.name}**({'新' if p.is_new else '改'})"
                        f"\n  - 遊戲裡:{'、'.join(spots[:SHOW]) or '沒有人用'}{f' …共 {len(spots)} 處' if len(spots) > SHOW else ''}"
                        f"\n  - 測試:{'、'.join(tests[:SHOW]) or '沒有'}{f' …共 {len(tests)} 個' if len(tests) > SHOW else ''}"
                        + (f";模擬:{'、'.join(sims[:SHOW])}" if sims else ""))
            if not game:
                warnings.append(f"{Path(name).name}:{p.line} {p.name} 沒有任何遊戲程式使用(只有測試或模擬?漏接?)")
            elif not tests and p.is_new:
                warnings.append(f"{Path(name).name}:{p.line} {p.name} 是新的,但沒有測試直接提到")
    gone = {}
    for name in (f for f in files if f.endswith(".py") and ch.group_of(f) == "遊戲程式" and (old / f).exists()):
        before, after = ({word for word, _, _ in ch.outline(tree / name)[0]} for tree in (old, new))
        for word in sorted(before - after):
            left = [f"{f}:{i}" for g in ("遊戲程式", "測試", "模擬") for f, i in code.mentions(word, g)]
            gone[word] = left
            if left:
                lost.append(f"{word} 已拿掉,但還有 {len(left)} 處提到:{'、'.join(left[:SHOW])}")
    warnings += lost
    if rows:
        out += ["", "## 改到的函式與常數", *rows]
    if gone:
        out += ["", "拿掉的函式:" + "、".join(f"{w}(還有 {len(v)} 處提到)" if v else w for w, v in gone.items())]

    data = []
    for name in (f for f in files if ch.group_of(f) == "資料"):
        before, after = ch.load_json(old / name), ch.load_json(new / name)
        diffs = ch.json_changes(before, after) if before is not None and after is not None else [((), "(整份新增或刪除)", None, None)]
        data += [f"- `{Path(name).name}` {label}:{_brief(a)} → {_brief(b)}" for _p, label, a, b in diffs[:40]]
        data += [f"- `{Path(name).name}` …另有 {len(diffs) - 40} 處"] if len(diffs) > 40 else []
    if data:
        out += ["", "## 改到的資料(舊 → 新)", *data]

    checks, skipped = pick_checks(CHECKS.read_text(encoding="utf-8"), files, added)
    out += ["", f"# 這次要查的 {len(checks)} 項", ""] + ["\n\n".join(checks)]
    out += ["", f"沒列入:{'、'.join(skipped)}。覺得有關再讀 `{CHECKS}`。"] if skipped else []

    if span.head == ch.WORK:
        warnings.insert(0, "改動還沒提交:審查員的 worktree 從 origin/main 開,看不到")
    elif subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", span.head, "origin/main"],
                        capture_output=True).returncode:
        warnings.insert(0, "新版還沒推送到 origin/main:審查員的 worktree 看不到")
    facts.update(files=len(files), functions=len(rows), data=len(data),
                 checks=[c.splitlines()[0][3:] for c in checks])
    return "\n".join(out) + "\n", warnings, facts


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("span", nargs="?", default="", help="R245、提交碼或 a..b;省略 = 未提交的改動或最近一個里程碑")
    ap.add_argument("--out", required=True, help="放審查包的資料夾(用暫存目錄)")
    args = ap.parse_args(argv)
    out = Path(args.out).resolve()
    if out == ch.ROOT or ch.ROOT in out.parents:
        print("✗ --out 要放在專案外面(暫存目錄),免得被提交進去", file=sys.stderr)
        return 2
    if out.exists() and any(out.iterdir()) and not (out / MARK).exists():
        print(f"✗ {out} 已經有別的東西,換一個資料夾", file=sys.stderr)
        return 2
    try:
        span = ch.find_span(args.span)
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    shutil.rmtree(out, ignore_errors=True)
    old = ch.export(span.base, out / "old")
    with tempfile.TemporaryDirectory(prefix="review_") as tmp:
        text, warnings, facts = build(span, old, ch.export(span.head, Path(tmp)))
    (out / MARK).write_text(text, encoding="utf-8")
    print(f"審查包:{out / MARK}({len(text.splitlines())} 行);舊版程式:{old}")
    print(f"範圍 {span.label()}:{facts['files']} 個檔案、{facts['functions']} 個函式或常數、{facts['data']} 處資料")
    print("要查:" + "、".join(facts["checks"]))
    for w in warnings:
        print("⚠ " + w)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
