"""子代理分工守門(R171;R244 加 design-reviewer、R246 加 reviewer):frontmatter 結構、唯讀屬性、模型 class、omitClaudeMd,
以及 ops.md 與 CLAUDE.md「協作分工」段落存在。純檔案檢查,不呼叫模型。

為什麼守:scout / counsel 沒有 Bash、Write、Edit,「唯讀」完全靠工具白名單保證(本里程碑不做 hook 守衛);
omitClaudeMd 是 scout 便宜的關鍵(不載入 CLAUDE.md 量測差約 10 倍 token)。這兩點被改掉不會有任何報錯,所以用測試鎖住。"""

import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
AGENTS_DIR = os.path.join(ROOT, ".claude", "agents")
ROLES = ("scout", "counsel", "design-reviewer", "reviewer")
MAX_TURNS = {"scout": 20, "counsel": 20, "design-reviewer": 40, "reviewer": 70}   # 後兩者要自己重跑量測(審稿約 35 個工具呼叫、審查 80 個以上)
BUILTIN_AGENT_NAMES = {"Explore", "Plan", "general-purpose", "claude", "statusline-setup", "claude-code-guide"}
ALLOWED_MODELS = {"claude-haiku-5-5", "claude-opus-5-5", "claude-fable-5-2", "haiku", "opus", "sonnet", "fable", "inherit"}
READ_ONLY_TOOLS = {"Read", "Grep", "Glob"}


def _split_list(value):
    return {x.strip() for x in value.split(",") if x.strip()}


def _frontmatter(name):
    path = os.path.join(AGENTS_DIR, name + ".md")
    assert os.path.exists(path), f"缺少子代理檔 {path}"
    text = open(path, encoding="utf-8").read()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, f"{name}.md 缺 frontmatter(須以 --- 開頭並以 --- 結束)"
    fields = {}
    for line in m.group(1).splitlines():
        if not line.strip():
            continue
        key, sep, val = line.partition(":")
        assert sep, f"{name}.md frontmatter 行格式錯誤:{line!r}"
        fields[key.strip()] = val.strip()
    return fields


def _body(name):
    text = open(os.path.join(AGENTS_DIR, name + ".md"), encoding="utf-8").read()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, f"{name}.md 缺 frontmatter"
    return text[m.end():]


def test_agent_frontmatter_required_fields():
    for name in ROLES:
        fm = _frontmatter(name)
        assert fm.get("name") == name, f"{name}.md 的 name 欄須與檔名一致,實際 {fm.get('name')!r}"
        assert name not in BUILTIN_AGENT_NAMES, f"{name} 與內建子代理同名"
        assert fm.get("description"), f"{name} 缺 description"
        assert fm.get("model") in ALLOWED_MODELS, f"{name} model={fm.get('model')!r} 不在允許集合"
        turns = int(fm.get("maxTurns", "0"))
        assert 1 <= turns <= MAX_TURNS[name], f"{name} maxTurns={turns} 須在 1..{MAX_TURNS[name]}"


def test_omit_claude_md_stays_on():
    # 不載入 CLAUDE.md 是 scout 便宜的關鍵;counsel 也靠簡報自包含,不吃 CLAUDE.md
    for name in ROLES:
        assert _frontmatter(name).get("omitClaudeMd") == "true", f"{name} 須維持 omitClaudeMd: true"


def test_scout_and_counsel_are_read_only():
    for name in ("scout", "counsel"):
        fm = _frontmatter(name)
        tools = _split_list(fm.get("tools", ""))
        assert tools and tools <= READ_ONLY_TOOLS, f"{name} tools={sorted(tools)} 超出唯讀集合 {sorted(READ_ONLY_TOOLS)}"
        denied = _split_list(fm.get("disallowedTools", ""))
        for forbidden in ("Bash", "Write", "Edit", "Agent"):
            assert forbidden in denied, f"{name} 的 disallowedTools 缺 {forbidden}(雙保險)"


def test_design_reviewer_can_measure_but_not_edit_or_dispatch():
    """審稿員多一個 Bash(要能重跑模擬),其餘同唯讀角色;它不受派工閘詢問,所以工具面要先收緊。"""
    fm = _frontmatter("design-reviewer")
    assert _split_list(fm.get("tools", "")) == READ_ONLY_TOOLS | {"Bash"}
    assert {"Write", "Edit", "NotebookEdit", "Agent"} <= _split_list(fm.get("disallowedTools", ""))
    body = _body("design-reviewer")
    for needle in ("不改專案裡任何檔案", "git 狀態", "不要通讀", "不替使用者決定"):
        assert needle in body, f"design-reviewer.md 本文缺界線:{needle}"
    assert "design-node" in fm["description"] and "其他情況不要派" in fm["description"], "description 須寫明只在 design-node 流程派"


def test_reviewer_works_in_isolation_and_must_bring_evidence():
    """對抗審查員要自己寫重現腳本,所以有 Bash 與 Write;代價是界線得靠隔離的 worktree 和本文的規則守。"""
    fm = _frontmatter("reviewer")
    assert _split_list(fm.get("tools", "")) == READ_ONLY_TOOLS | {"Bash", "Write"}
    assert {"Edit", "NotebookEdit", "Agent"} <= _split_list(fm.get("disallowedTools", ""))
    assert fm.get("isolation") == "worktree", "沒有隔離 → 審查員會直接動到共享工作樹"
    assert "adversarial-review" in fm["description"]
    body = _body("reviewer")
    for needle in ("git rev-parse HEAD", "共享工作樹", "~/.tesrpg", "不 commit、push、stash", "不通讀", "重跑的指令和實際輸出",
                   "使用者已接受", "第 55 回合前必須交報告"):
        assert needle in body, f"reviewer.md 本文缺界線:{needle}"


def test_model_class_matches_role():
    assert "haiku" in _frontmatter("scout")["model"], "scout 應為 Haiku 級"
    assert "opus" in _frontmatter("counsel")["model"], "counsel 應為 Opus 級"
    assert "sonnet" in _frontmatter("reviewer")["model"], "reviewer 應為 Sonnet 級(ops.md §9)"
    assert "fable" in _frontmatter("design-reviewer")["model"], "design-reviewer 應為 Fable 級(使用者 2026-12-24 指定)"


def test_ops_guide_and_claude_section_present():
    ops_path = os.path.join(ROOT, "ops.md")
    assert os.path.exists(ops_path), "缺作業指南 ops.md"
    ops = open(ops_path, encoding="utf-8").read()
    for needle in ("共享工作樹", "每里程碑", "簡報模板", "升級 Opus", "scout", "counsel",
                   "讀量門檻", "代理檢查", "/advisor", "O5 全域機制",
                   # R175:H2/H3 收窄(自讀大文本只准「即將編輯的那一段」)與其偵測欄位
                   "大文本硬規則", "即將編輯的那一段", "大文本自讀"):
        assert needle in ops, f"ops.md 缺關鍵段落或詞:{needle}"
    claude = open(os.path.join(ROOT, "CLAUDE.md"), encoding="utf-8").read()
    assert "## 協作分工" in claude, "CLAUDE.md 缺『協作分工』段"
    assert "ops.md" in claude, "CLAUDE.md 須指向 ops.md"
    assert "全域機制" in claude, "CLAUDE.md 協作分工須列出 O5 全域機制"
    # ops.md §11:改 H1–H3 須同步 CLAUDE.md「協作分工」段 → 兩處都要有收窄後的措辭
    section = claude.split("## 協作分工", 1)[1].split("\n## ", 1)[0]
    for needle in ("即將編輯的那一段", "大文本"):
        assert needle in section, f"CLAUDE.md「協作分工」段缺 H2/H3 同步詞:{needle}"


def test_agent_bodies_keep_contracts():
    # scout 的輸出契約(引文、NOT FOUND、摘要題逐字短引文、不判斷)與 counsel 的角色邊界不可被改掉
    scout = _body("scout")
    for needle in ("路徑:行號", "NOT FOUND", "短引文", "不判斷"):
        assert needle in scout, f"scout.md 本文缺契約關鍵詞:{needle}"
    counsel = _body("counsel")
    for needle in ("最強反例", "拍板", "紅線"):
        assert needle in counsel, f"counsel.md 本文缺關鍵詞:{needle}"


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_agents OK")
