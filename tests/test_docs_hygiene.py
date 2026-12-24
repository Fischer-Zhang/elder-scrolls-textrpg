"""[文件整理] 文件衛生守門 —— 承 R173 / R174 預告「仍待」的守門測試(R## 對帳 / BESTIARY 新鮮度 / 死引用)。

守什麼(全是機械可驗的事實,不判斷語意):
1. CLAUDE.md「子系統鐵律索引」每列:摘要 ≤ INDEX_ROW_MAX 字、不以「…」(機械截斷記號)結尾;
   R 編號嚴格遞增且唯一(新列接表尾)。
2. 索引 ↔ handoff.md 里程碑標題(### R##)雙向對帳:每個本體都有索引列、每個索引列都有本體。
3. 活文件(README / DESIGN / ops / BUFFS / build / CLAUDE.md,以及 handoff 的 §0–§2、§4–§8)不指向不存在的檔案(占位符走白名單、
   ~~刪除線~~ 內的舊檔名不算);handoff §3(規則簿本體)是歷史記載,不掃。
4. BESTIARY.md 與 tools/gen_bestiary.py 的輸出逐字相同(新鮮度)。

為什麼守:CLAUDE.md 11/09 瘦身到 38 KB 後,24 天內又長到 76.6 KB —— 「每列 ≤120 字」只靠自覺,
新列平均 460 B、108 列被機械截斷在句中、順序亂成 7 段。見 handoff「[文件整理] 第 3 層」。

本模組的檢查函式是純函式;另有 test_ 函式餵刻意造壞的資料,證明守衛真的會紅(內建突變)。
新增 / 改索引列時若紅:該列摘要請縮到 ≤120 字(完整條文寫進 handoff §3 本體),不要改這裡的常數。
"""

import importlib.util
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

INDEX_ROW_MAX = 120                  # CLAUDE.md「新增 R## 時:此表加一列 ≤120 字摘要」
TRUNCATION_MARK = "…"                # 舊的機械截斷(瘦身腳本)把摘要切在句中並補上它
LIVE_DOCS = ("README.md", "DESIGN.md", "ops.md", "BUFFS.md", "build.md", "CLAUDE.md",
             ".claude/skills/design-node/SKILL.md", ".claude/skills/design-node/references/measuring.md",
             ".claude/skills/design-node/references/rejected-ideas.md",
             ".claude/skills/adversarial-review/SKILL.md", ".claude/skills/adversarial-review/references/checks.md")

# 文字裡看起來像檔案、實際是占位符 / 家目錄路徑 / 環境變數路徑的,不當死引用
REF_ALLOW_EXACT = {"檔名.py", "JSON/BESTIARY.md", "settings.json", "settings.local.json", "hall.json", "save.json",
                   "factions.py/warband.py"}      # 後兩者:舊單一存檔路徑(runtime 檔)/ 兩個檔名的簡寫
REF_ALLOW_PREFIX = ("CLAUDE_PROJECT_DIR/",)
_SKIP_DIRS = {".git", "__pycache__", "node_modules", ".pytest_cache", "ledger"}


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


# ───────────────────────── 1. 索引列格式 ─────────────────────────

def parse_index_rows(text):
    """回傳 [(id, 摘要, 標籤)]。只認 `| R<數字>` 開頭的資料列(表頭 `| R## |` 不算);
    容忍標籤欄為空(寫成 ' |  |' 或 ' | |')與摘要內含 '|'(標籤欄不含 '|',取最後一個)。"""
    rows = []
    for line in text.splitlines():
        line = line.rstrip()
        if not re.match(r"^\| R\d+", line) or not line.endswith("|"):
            continue
        body = line[2:-1]
        if " | " not in body:
            continue
        rid, rest = body.split(" | ", 1)
        cut = rest.rfind("|")
        if cut < 0:
            continue
        rows.append((rid.strip(), rest[:cut].rstrip(), rest[cut + 1:].strip()))
    return rows


def id_key(rid):
    """R225 < R225 ④;R114 < R114C < R114D;R160 < R160b < R160c。"""
    m = re.match(r"R(\d+)\s*(.*)$", rid)
    return (int(m.group(1)), m.group(2).strip())


def base_id(rid):
    return re.match(r"R\d+[A-Za-z]?", rid).group(0)


def index_problems(rows, max_len=INDEX_ROW_MAX):
    problems = []
    seen = set()
    prev = None
    for rid, summ, _tags in rows:
        if len(summ) > max_len:
            problems.append(f"{rid}:摘要 {len(summ)} 字 > {max_len}")
        if summ.endswith(TRUNCATION_MARK):
            problems.append(f"{rid}:摘要以「{TRUNCATION_MARK}」結尾(被機械截斷)")
        if rid in seen:
            problems.append(f"{rid}:編號重複")
        seen.add(rid)
        key = id_key(rid)
        if prev is not None and key <= prev[0]:
            problems.append(f"{rid}:沒有接在 {prev[1]} 之後遞增")
        prev = (key, rid)
    return problems


# ───────────────────────── 2. 索引 ↔ handoff 對帳 ─────────────────────────

def handoff_heading_ids(text):
    ids = set()
    for line in text.splitlines():
        m = re.match(r"^#{2,4} (R\d+[A-Za-z]?)\b", line)
        if m:
            ids.add(m.group(1))
    return ids


def reconcile_problems(index_ids, heading_ids):
    problems = [f"{r}:索引有列,但 handoff 沒有 `### {r}` 本體" for r in sorted(index_ids - heading_ids, key=id_key)]
    problems += [f"{r}:handoff 有本體,但索引沒有列" for r in sorted(heading_ids - index_ids, key=id_key)]
    return problems


# ───────────────────────── 3. 死引用(檔案路徑)─────────────────────────

_FILE_RE = re.compile(r"(?<![\w/.\-~])((?:[\w.\-]+/)*[\w\-]+\.(?:py|json|md|sh|html|yml|yaml))(?![\w])")


def repo_files():
    rel, base = set(), set()
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for name in filenames:
            rel.add(os.path.relpath(os.path.join(dirpath, name), ROOT).replace(os.sep, "/"))
            base.add(name)
    return rel, base


def _ref_exists(tok, rel, base):
    tok = re.sub(r"^(\./)+", "", tok)        # `./check.sh` 與 `check.sh` 同一個檔
    if tok in rel:
        return True
    if "/" in tok:
        return any(p.endswith("/" + tok) for p in rel)
    return tok in base


_STRUCK = re.compile(r"~~.+?~~")


def dead_file_refs(text, rel, base):
    """{路徑 token: 首次出現行號};只列 repo 裡找不到的。
    ~~刪除線~~ 內的文字不掃:那是 R174 慣例標出的「已被取代 / 已移除」舊文字(旁邊附〔註記〕),舊檔名本來就不存在。"""
    dead = {}
    for ln, line in enumerate(text.splitlines(), 1):
        line = _STRUCK.sub("", line)
        for m in _FILE_RE.finditer(line):
            tok = m.group(1)
            if tok in REF_ALLOW_EXACT or tok.startswith(REF_ALLOW_PREFIX) or "N.json" in tok or "slot" in tok:
                continue
            if not _ref_exists(tok, rel, base):
                dead.setdefault(tok, ln)
    return dead


LIVE_HANDOFF_SECTIONS = ("## 0.", "## 1.", "## 2.", "## 4.", "## 5.", "## 6.", "## 7.", "## 8.")


def handoff_live_text(text):
    """只留 handoff 的活區(§0–§2、§4–§8),其餘行(§3 規則簿本體)換成空行(行號不變,報錯時對得上檔案)。"""
    out, live = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            live = line.startswith(LIVE_HANDOFF_SECTIONS)
        out.append(line if live else "")
    return "\n".join(out)


# ───────────────────────── 真實檔案的守門 ─────────────────────────

def test_claude_md_index_rows_are_within_spec():
    rows = parse_index_rows(_read("CLAUDE.md"))
    assert len(rows) > 100, f"索引表只解析到 {len(rows)} 列(解析壞了?防假綠)"
    problems = index_problems(rows)
    assert not problems, (f"CLAUDE.md 索引表 {len(problems)} 處違反規格(≤{INDEX_ROW_MAX} 字 / 不以「…」結尾 / 編號遞增):\n  "
                          + "\n  ".join(problems[:15]))


def test_index_rule_text_matches_the_constant():
    # 文件寫的門檻與測試常數對帳(R175 慣例:門檻由測試與常數對帳,不靠兩邊各記各的)
    text = _read("CLAUDE.md")
    assert f"≤{INDEX_ROW_MAX} 字" in text, f"CLAUDE.md 須寫明索引列門檻「≤{INDEX_ROW_MAX} 字」(與 INDEX_ROW_MAX 一致)"
    assert "test_docs_hygiene" in text, "CLAUDE.md 索引說明須指向本守門測試 tests/test_docs_hygiene.py"


def test_index_matches_handoff_milestone_headings():
    index_ids = {base_id(r[0]) for r in parse_index_rows(_read("CLAUDE.md"))}
    heading_ids = handoff_heading_ids(_read("handoff.md"))
    assert len(index_ids) > 100 and len(heading_ids) > 100, "對帳來源解析壞了(防假綠)"
    problems = reconcile_problems(index_ids, heading_ids)
    assert not problems, "索引與 handoff 里程碑標題對不上:\n  " + "\n  ".join(problems[:15])


def test_live_docs_have_no_dead_file_references():
    rel, base = repo_files()
    bad = []
    for doc in LIVE_DOCS:
        for tok, ln in dead_file_refs(_read(doc), rel, base).items():
            bad.append(f"{doc}:{ln} → {tok}")
    assert not bad, ("活文件指向不存在的檔案(改正路徑,或確為占位符就加進 REF_ALLOW_EXACT):\n  "
                     + "\n  ".join(bad[:15]))


def test_handoff_live_sections_have_no_dead_file_references():
    rel, base = repo_files()
    dead = dead_file_refs(handoff_live_text(_read("handoff.md")), rel, base)
    assert not dead, ("handoff 活區(§0–§2、§4–§8)指向不存在的檔案(改正路徑,或標註〔已更名 / 已移除〕後把確為占位符的加進 REF_ALLOW_EXACT):\n  "
                      + "\n  ".join(f"L{ln} → {tok}" for tok, ln in list(dead.items())[:15]))


def test_bestiary_md_is_fresh():
    path = os.path.join(ROOT, "tools", "gen_bestiary.py")
    spec = importlib.util.spec_from_file_location("gen_bestiary_for_test", path)
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    text, _summary = gen.render()
    assert _read("BESTIARY.md") == text, "BESTIARY.md 與 tools/gen_bestiary.py 輸出不一致 → 重跑 python3 tools/gen_bestiary.py"


# ───────────────────────── 內建突變:餵造壞的資料,守衛必須紅 ─────────────────────────

def _r(rid, summ, tags="re-sim"):
    return (rid, summ, tags)


def test_index_checker_accepts_good_and_flags_every_violation():
    good = [_r("R01", "短"), _r("R02", "字" * INDEX_ROW_MAX), _r("R114", "a"), _r("R114C", "b"), _r("R114D", "c"),
            _r("R225", "d"), _r("R225 ④", "e"), _r("R226", "f")]
    assert index_problems(good) == [], "良好資料(含剛好 120 字、字母 / ④ 後綴)不該被擋"
    assert any("121" in p for p in index_problems([_r("R01", "字" * (INDEX_ROW_MAX + 1))])), "突變1:121 字必須被擋"
    assert any("截斷" in p for p in index_problems([_r("R01", "被切在句中…")])), "突變2:以「…」結尾必須被擋"
    assert index_problems([_r("R05", "a"), _r("R04", "b")]), "突變3:倒序必須被擋"
    assert index_problems([_r("R05", "a"), _r("R05", "b")]), "突變4:編號重複必須被擋"
    assert index_problems([_r("R225 ④", "a"), _r("R225", "b")]), "突變5:R225 ④ 排在 R225 前必須被擋"
    assert index_problems([_r("R114D", "a"), _r("R114C", "b")]), "突變6:字母後綴倒序必須被擋"


def test_parse_index_rows_handles_empty_tag_cells_and_pipes():
    text = "\n".join([
        "| R## | 一行要旨 | 標籤 |",                 # 表頭不是資料列
        "|---|---|---|",
        "| R01 | 一般列 | re-sim, save |",
        "| R29 | 空標籤(兩個空格) |  |",
        "| R171 | 空標籤(一個空格) | |",
        r"| R54 | 摘要內含 brewcure\|1 的豎線 | save |",
        "不是列的文字 | R99 | x | y |",
    ])
    rows = parse_index_rows(text)
    assert [r[0] for r in rows] == ["R01", "R29", "R171", "R54"], rows
    assert rows[1][1] == "空標籤(兩個空格)" and rows[1][2] == ""
    assert rows[2][1] == "空標籤(一個空格)" and rows[2][2] == ""
    assert rows[3][1].endswith("的豎線") and rows[3][2] == "save"
    assert rows[0][2] == "re-sim, save"


def test_reconcile_checker_flags_a_missing_side_either_way():
    assert reconcile_problems({"R01", "R02"}, {"R01", "R02"}) == []
    miss_body = reconcile_problems({"R01", "R02"}, {"R01"})
    assert len(miss_body) == 1 and "R02" in miss_body[0] and "沒有" in miss_body[0], "突變:索引有列卻無本體必須被擋"
    miss_row = reconcile_problems({"R01"}, {"R01", "R160b"})
    assert len(miss_row) == 1 and "R160b" in miss_row[0], "突變:有本體卻無索引列必須被擋"
    assert handoff_heading_ids("### R225 · 商人玩法 ④\n### R227 續 · x\n#### R160b · y\n## 不是里程碑\n- R99 不是標題") \
        == {"R225", "R227", "R160b"}


def test_dead_ref_checker_flags_missing_files_and_honors_the_allowlist():
    rel = {"tesrpg/systems/combat.py", "README.md", "tests/test_x.py"}
    base = {"combat.py", "README.md", "test_x.py"}
    text = ("見 `tesrpg/systems/combat.py`、combat.py、tests/test_x.py、./README.md;"
            "壞的:ghost.py、systems/missing.py;占位符:檔名.py、~/.tesrpg/saves/slotN.json、"
            "CLAUDE_PROJECT_DIR/.claude/hooks/ops_ledger.py、JSON/BESTIARY.md")
    assert set(dead_file_refs(text, rel, base)) == {"ghost.py", "systems/missing.py"}, dead_file_refs(text, rel, base)
    # R174 慣例:刪除線內的舊檔名不算死引用;刪除線外的仍要被抓
    struck = "舊:~~新 `sim_conj100.py` 的紙面方案~~〔已被 R203 取代〕;但 ghost2.py 沒有被劃掉"
    assert set(dead_file_refs(struck, rel, base)) == {"ghost2.py"}, dead_file_refs(struck, rel, base)


def test_handoff_live_text_masks_history_and_keeps_live_sections():
    text = "\n".join(["# t", "## 0. 環境", "活區 ghost0.py", "## 1. 現況", "活區 ghost1.py",
                      "## 3. 規則簿", "### R01", "歷史 ghost3.py", "## 4. 開發節奏", "活區 ghost4.py",
                      "## 6. 下一步", "活區 ghost6.py"])
    masked = handoff_live_text(text)
    assert len(masked.splitlines()) == len(text.splitlines()), "行號必須保持不變"
    rel, base = {"README.md"}, {"README.md"}
    assert set(dead_file_refs(masked, rel, base)) == {"ghost0.py", "ghost1.py", "ghost4.py", "ghost6.py"}, \
        "§3 的歷史死引用不該被掃到,§0 / §1 / §4 / §6 的必須被掃到"


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_docs_hygiene OK")
