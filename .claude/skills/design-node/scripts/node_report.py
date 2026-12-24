#!/usr/bin/env python3
"""里程碑節點現況報告 —— design-node skill 的第一步。純讀檔,不寫任何東西。

  node_report.py 鈍器 100     一個節點的完整現況(鈍器100 / blunt 100 / blunt_100 也可以)
  node_report.py 鈍器         該技能四階一覽
  node_report.py              全部 100 階選項一覽

為什麼有這支:每次重做節點都要重查同一批事實(選項參數、誰讀它、哪支 sim 選到它、handoff 哪裡提過它),
以前每輪派兩三位 scout,這支約一秒列完。
handoff 只列行號與所屬 R##,不印內文(ops.md H2);要逐字引文時,把行號交給 scout。
"""
from __future__ import annotations

import ast
import bisect
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
MASTERY = "tesrpg/systems/mastery.py"
DOCS = ("BUFFS.md", "build.md", "README.md", "DESIGN.md", "tesrpg/data/codex.json")
META = {"opt_id", "name", "kind", "desc", "target", "school"}   # 不是效果參數的欄位
SINGLE_SLOT = {"on_hit_status", "on_hit"}   # R184:同一條樹只有一格,後解鎖的蓋掉先前的
GENERIC_REFS = 8        # 參數名在程式裡出現超過這個次數 = 太通用(chance、turns…),列位置只是雜訊
WRAP = 36               # 說明文字換行寬度


class Text:
    """一份文字檔:可由字元位移查行號。"""

    def __init__(self, path: Path):
        self.text = path.read_text(encoding="utf-8")
        self.starts = [0] + [m.end() for m in re.finditer("\n", self.text)]

    def line_of(self, offset: int) -> int:
        return bisect.bisect_right(self.starts, offset)

    def hits(self, tokens) -> list[tuple[int, str]]:
        """[(行號, 命中的字)];同一行同一個字只算一次。
        英文 id 要整個詞相符(sunder 不吃 sundered),中文名稱直接比對。
        用 str.find 而不是正規式:handoff 有 1.7 MB,全部節點掃一遍差約十倍時間。"""
        found = set()
        for tok in set(tokens):
            i = self.text.find(tok)
            while i >= 0:
                end = i + len(tok)
                if not tok.isascii() or not (_wordish(self.text[i - 1:i]) or _wordish(self.text[end:end + 1])):
                    found.add((self.line_of(i), tok))
                i = self.text.find(tok, end)
        return sorted(found)


def _wordish(ch: str) -> bool:
    return ch.isascii() and (ch.isalnum() or ch == "_")


class Context:
    """一次載入全部來源,供一個或多個節點的報告共用。"""

    def __init__(self, root: Path = ROOT):
        data = root / "tesrpg" / "data"
        self.skills = json.loads((data / "skills.json").read_text(encoding="utf-8"))
        self.nodes = json.loads((data / "mastery.json").read_text(encoding="utf-8"))
        rel = lambda p: p.relative_to(root).as_posix()
        self.game = {rel(p): Text(p) for p in sorted((root / "tesrpg").rglob("*.py"))}
        self.sims = {rel(p): Text(p) for p in sorted(root.glob("sim_*.py"))}
        self.tests = {rel(p): Text(p) for p in sorted((root / "tests").glob("test_*.py"))}
        self.docs = {d: Text(root / d) for d in DOCS if (root / d).exists()}
        self.handoff = Text(root / "handoff.md")
        self._index_code()
        self._index_handoff()

    # ── 索引 ──────────────────────────────────────────────
    def _index_code(self):
        trees = {f: ast.parse(t.text) for f, t in self.game.items()}
        self.funcs = {n.name: n.lineno for n in trees[MASTERY].body if isinstance(n, ast.FunctionDef)}
        self.func_strings, self.used_by = {}, defaultdict(set)
        self.fortify_kinds: set[str] = set()
        for n in trees[MASTERY].body:
            if isinstance(n, ast.FunctionDef):
                inside = list(ast.walk(n))
                self.func_strings[n.name] = {c.value for c in inside
                                             if isinstance(c, ast.Constant) and isinstance(c.value, str)}
                for x in inside:
                    if isinstance(x, ast.Name) and x.id in self.funcs and x.id != n.name:
                        self.used_by[x.id].add(n.name)
            elif isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "_FORTIFY_KINDS" for t in n.targets):
                self.fortify_kinds = set(ast.literal_eval(n.value))

        self.calls, self.strings = defaultdict(list), defaultdict(list)
        for f, tree in trees.items():
            if f == MASTERY:
                continue
            nodes = list(ast.walk(tree))
            modules, direct = set(), {}
            for n in nodes:
                if isinstance(n, ast.ImportFrom) and n.module == "tesrpg.systems":
                    modules |= {a.asname or a.name for a in n.names if a.name == "mastery"}
                elif isinstance(n, ast.ImportFrom) and n.module == "tesrpg.systems.mastery":
                    direct |= {a.asname or a.name: a.name for a in n.names}
            for n in nodes:
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in modules:
                    self.calls[n.attr].append((f, n.lineno))
                elif isinstance(n, ast.Name) and n.id in direct:
                    self.calls[direct[n.id]].append((f, n.lineno))
                elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                    self.strings[n.value].append((f, n.lineno))

    def _index_handoff(self):
        """每個標題的起始行 → 所屬區段(R## / §n / 修正 MM-DD)。"""
        self.sec_starts, self.sec_labels, chapter = [], [], "§?"
        for ln, line in enumerate(self.handoff.text.split("\n"), 1):
            m = re.match(r"#{2,4} (.*)", line)
            if not m:
                continue
            title = m.group(1)
            if r := re.match(r"R\d+\w*", title):
                label = r.group(0)
            elif c := re.match(r"(\d+)\.", title):
                label = chapter = f"§{c.group(1)}"
            elif "修正記錄" in title and (d := re.search(r"\d{4}-(\d\d-\d\d)", title)):
                label = f"修正{d.group(1)}"
            else:
                label = chapter
            self.sec_starts.append(ln)
            self.sec_labels.append(label)

    def section(self, line: int) -> str:
        i = bisect.bisect_right(self.sec_starts, line) - 1
        return self.sec_labels[i] if i >= 0 else "§?"

    # ── 查詢 ──────────────────────────────────────────────
    def node(self, skill: str, tier: int) -> dict | None:
        return next((n for n in self.nodes if n["skill"] == skill and n["threshold"] == tier), None)

    def readers(self, opt: dict) -> tuple[list[str], list[str]]:
        """(直接讀這個選項的 mastery 函式, 其中對外有呼叫點的〔含 mastery 內部往上追到的〕)。"""
        kind, params = opt["kind"], set(opt) - META
        if kind in self.fortify_kinds:
            direct = {"chosen_fortify_options"}
        else:
            direct = {f for f, s in self.func_strings.items() if kind in s}
            # 一個 kind 常有多支讀取函式(weapon_mod、release、reckless…):只留真的讀到這個選項參數的
            direct = {f for f in direct if self.func_strings[f] & params} or direct
        if opt.get("fortify_rider"):
            direct = direct | {"chosen_fortify_options"}
        seen, todo = set(direct), list(direct)
        while todo:
            for g in self.used_by.get(todo.pop(), ()):
                if g not in seen:
                    seen.add(g)
                    todo.append(g)
        order = lambda fs: sorted(fs, key=lambda f: self.funcs.get(f, 0))
        return order(direct), order(f for f in seen if f in self.calls)

    def same_slot(self, node: dict, opt: dict) -> list[str]:
        """同一條樹其他階、會搶同一個單槽的選項。"""
        out = []
        for key in SINGLE_SLOT & set(opt):
            for n in self.nodes:
                if n["skill"] == node["skill"] and n["id"] != node["id"]:
                    out += [f"{key} <-> {n['id']} {o['opt_id']}" for o in n["options"]
                            if o["kind"] == opt["kind"] and key in o]
        return out

    def handoff_lines(self, node: dict) -> dict[str, tuple[list[int], set[str]]]:
        """{區段: (行號, 命中的字)},依檔案順序。"""
        cn = self.skills[node["skill"]]["name"]
        keys = {node["id"], f"{cn} {node['threshold']}", f"{cn}{node['threshold']}"}
        for o in node["options"]:
            keys |= {o["opt_id"], o["name"]} | {p for p in o["name"].split("·") if len(p) >= 2}
        out: dict[str, tuple[list[int], set[str]]] = {}
        for ln, word in self.handoff.hits(keys):
            lines, words = out.setdefault(self.section(ln), ([], set()))
            words.add(word)
            if ln not in lines:
                lines.append(ln)
        # 「影刃·割喉」已命中就不必再列「割喉」
        return {sec: (lines, {w for w in words if not any(w != x and w in x for x in words)})
                for sec, (lines, words) in out.items()}


# ── 輸出 ──────────────────────────────────────────────────
def _params(opt: dict) -> str:
    return json.dumps({k: v for k, v in opt.items() if k not in META - {"school"}}, ensure_ascii=False)


def _group(places) -> str:
    """[(檔, 行)] → `combat.py:10,20 main.py:5`。"""
    by = defaultdict(list)
    for f, ln in places:
        by[f.removeprefix("tesrpg/")].append(ln)
    return "  ".join(f"{f}:{','.join(map(str, sorted(set(ls))))}" for f, ls in by.items())


def _refs(files: dict[str, Text], tokens) -> str:
    return _group((f, ln) for f, t in files.items() for ln, _ in t.hits(tokens))


def _wrap(text: str) -> list[str]:
    """中文可任意斷行,但數字與英文詞不切開。"""
    lines, cur = [], ""
    for tok in re.findall(r"[A-Za-z0-9.%+\-]+|.", text):
        if cur and len(cur) + len(tok) > WRAP:
            lines.append(cur.strip())
            cur = ""
        cur += tok
    return lines + ([cur.strip()] if cur.strip() else [])


def ladder(ctx: Context, skill: str, mark: int | None = None) -> str:
    """同一條樹的四階(看會不會搶同一格、低階已經給了什麼)。"""
    rows = []
    for n in sorted((n for n in ctx.nodes if n["skill"] == skill), key=lambda n: n["threshold"]):
        for o in n["options"]:
            star = "*" if n["threshold"] == mark else " "
            rows.append(f"{star}{n['threshold']:>4} {o['opt_id']:<18} {o['kind']:<18} {_params(o)}")
    return "\n".join(rows)


def report(ctx: Context, skill: str, tier: int) -> str:
    node = ctx.node(skill, tier)
    meta = ctx.skills[skill]
    if node is None:
        tiers = " / ".join(str(t) for t in sorted(n["threshold"] for n in ctx.nodes if n["skill"] == skill))
        raise LookupError(f"{meta['name']}沒有 {tier} 階節點,可用的階數:{tiers}")
    out = [f"# {meta['name']} {tier}({node['id']})", f"屬性 {meta.get('attr')}", "",
           "## 同一條樹(* = 這個節點)", ladder(ctx, skill, tier)]
    for label, opt in zip("AB", node["options"]):
        direct, public = ctx.readers(opt)
        out += ["", f"## {label} {opt['name']}({opt['opt_id']})", *_wrap(opt.get("desc", ""))]
        out.append("讀取  " + ("  ".join(f"mastery.{f}:{ctx.funcs[f]}" for f in direct) or "找不到讀取它的函式"))
        out.append("呼叫  " + (_group(c for f in public for c in ctx.calls[f]) or "mastery 以外沒有呼叫點"))
        for p in sorted(set(opt) - META - {"fortify_rider"}):
            places = ctx.strings.get(p, [])
            if 0 < len(places) <= GENERIC_REFS:
                out.append(f"參數  {p} -> {_group(places)}")
        out += [f"同槽  {s}(後解鎖的蓋掉先前的)" for s in ctx.same_slot(node, opt)]
        out.append("sim   " + (_refs(ctx.sims, [opt["opt_id"]]) or "找不到這個選項;要量它得先補夾具"))
        out.append("測試  " + (_refs(ctx.tests, [opt["opt_id"]]) or "找不到"))
        out.append("文件  " + (_refs(ctx.docs, [opt["opt_id"], opt["name"]]) or "找不到"))
    out += ["", "## handoff 提到它的行", "(行號交給 scout 取逐字引文)"]
    found = ctx.handoff_lines(node)
    out += [f"{sec:<8}{' '.join(map(str, lines))}  [{' / '.join(sorted(words))}]"
            for sec, (lines, words) in found.items()] or ["找不到"]
    return "\n".join(out)


def overview(ctx: Context, tier: int = 100) -> str:
    """某一階的全部選項;只列事實,是不是「純數值」由讀的人判斷。"""
    out = [f"# 全部 {tier} 階選項", "(sim 0 = 沒有模擬提到)"]
    for skill, meta in ctx.skills.items():
        node = ctx.node(skill, tier)
        if not node:
            continue
        out.append(f"{meta['name']} {node['id']}")
        for o in node["options"]:
            n = sum(bool(t.hits([o["opt_id"]])) for t in ctx.sims.values())
            out.append(f"   sim {n}  {o['opt_id']:<18} {o['kind']:<20} {_params(o)}")
    return "\n".join(out)


def parse_args(ctx: Context, argv: list[str]) -> tuple[str | None, int | None]:
    """接受「鈍器 100」「鈍器100」「blunt_100」「100」「鈍器」;認不得就 raise LookupError。"""
    text = " ".join(argv).strip()
    m = re.search(r"(\d+)\s*階?\s*$", text)
    tier = int(m.group(1)) if m else None
    name = (text[:m.start()] if m else text).strip().strip("_").strip()
    if not name:
        return None, tier
    by_name = {meta["name"]: sid for sid, meta in ctx.skills.items()}
    skill = name if name in ctx.skills else by_name.get(name)
    if skill is None:
        names = "、".join(meta["name"] for meta in ctx.skills.values())
        raise LookupError(f"認不得技能「{name}」,可用的技能:{names}")
    return skill, tier


def main(argv: list[str]) -> int:
    ctx = Context()
    try:
        skill, tier = parse_args(ctx, argv)
        if skill and tier:
            print(report(ctx, skill, tier))
        elif skill:
            print(f"# {ctx.skills[skill]['name']}({skill})\n{ladder(ctx, skill)}")
        elif tier in (None, 25, 50, 75, 100):
            print(overview(ctx, tier or 100))
        else:
            raise LookupError(f"沒有 {tier} 階")
    except LookupError as e:
        print(f"{e.args[0]}\n用法:node_report.py 鈍器 100", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
