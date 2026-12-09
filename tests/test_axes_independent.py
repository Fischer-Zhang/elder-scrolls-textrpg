"""名聲 / 惡名「兩軸各管各的」守衛(2026-12-09 修正,不編 R 號;使用者「確立兩軸各管各的」→「照甲做」;
同日對抗審查後補強:掃描器別名 / getattr / max 等繞法、公會路徑、問候、其他話題、社交機率、python 內負名聲)。

背景:名聲(功績 / 知名度)與惡名(污名)在儲存、來源、犯罪機制上本來就各自獨立,但 R101 把「名聲階 − 社交惡名階」相減後
位移 NPC 態度、宮廷接見文字用原始值互比,結果一邊的反應被另一邊吞掉(名聲 700 + 惡名 150 聽不到忌憚)。
本輪拆掉這兩處、刪掉 md7 的負名聲;本檔守住「不得再有讀數把兩軸相減 / 互比」。

只有兩個**有意的**共同結算點(明列、不算違反):
  ① 九神賜福閘 `divines.can_bless`(Oblivion 正典「惡名高於聲望就拒」,R107 德行閘;與本專案自己的名聲定義不一致,故標為原典例外)
  ② 商人買價 `renown.price_factor`(名聲折扣 − 惡名加價,同一個價格被兩個分量各自影響,可能相抵;只有 world._buy_chain 乘進買價、
     面板分列兩個分量)

守衛:
  ① 態度不隨名聲 / 惡名變(全 NPC〔含公會 / 秘密公會〕× 陣營 × 公會會籍 × 狀態格)
  ② 對話層(話題清單、問候、套話 / 說服機率)除了兩個反應話題外,完全不讀兩軸;兩個反應話題各看各的軸、都夠就都有(中立 / 友善)
  ③ 宮廷接見各軸各看各的
  ④ 靜態掃描(兩層):A. 任何函式把名聲族與惡名族「相減 / 互比」就紅(含同函式內的別名、getattr / dict 字串鍵、tuple 解包、
     -=、max / min、+(-x)、lambda),只放行賜福閘;B. 同一函式讀到兩軸者必須在白名單附理由(新增即要回頭審)。
     ⚠ 這是絆線不是證明:跨函式傳值與改名(例:`c.fame - pts` 而 pts 實為惡名)擋不住,真正的防線是審查。
  ⑤ 買價兩個分量只有 world 與面板在用(新增呼叫者要回頭審)
  ⑥ 資料(JSON)與 python 字面值都不得再有負名聲(惡行記在惡名)。
"""

import ast
import itertools
import json
from pathlib import Path

from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import dialogue, divines, politics, renown

gd = get_gamedata()
ROOT = Path(__file__).resolve().parent.parent
# 含 tier 邊界與中間區(150 ≤ 名聲 < 700 曾是只在中段位移的突變盲區)
GRID = [(0, 0), (700, 0), (0, 150), (700, 150), (100, 100), (50, 20), (49, 19), (150, 0), (350, 60), (0, 60), (0, 20)]
REACTION = {"renown_praise", "infamy_dread"}


def _char(fame=0, infamy=0, allegiance=None, factions=None):
    c = build_character(gd, name="測", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    c.fame, c.infamy, c.allegiance = fame, infamy, allegiance
    c.factions = dict(factions or {})
    return c


def _state(c):
    return GameState(player=c, time=GameTime(), rng=RNG(1))


def _generic_npcs():
    return [n for n, v in gd.npcs.items() if not v.get("guild") and not v.get("secret_guild")]


def _variants():
    """(大義 allegiance, 公會會籍)組合:無會籍 × 各大義;無大義 × 每個公會(會籍決定同袍 / 敵視覆寫,走 _guild_attitude)。"""
    return [(a, {}) for a in (None, *politics.CAUSES)] + [(None, {fid: 3}) for fid in gd.factions]


# ---------------------------------------------------------------- ① 態度不隨名聲 / 惡名變
def test_attitude_ignores_fame_and_infamy_for_every_npc():
    seen = set()
    for alleg, facs in _variants():
        base = _char(0, 0, alleg, facs)
        st0 = _state(base)
        for fame, infamy in (GRID[1:] if not facs else GRID[1:5]):
            c = _char(fame, infamy, alleg, facs)
            st = _state(c)
            for nid in gd.npcs:                                            # 含公會 / 秘密公會 NPC(_guild_attitude 路徑)
                ctx = dialogue.talk_ctx(st, gd, nid)
                want = dialogue.attitude(base, st0, gd, nid, ctx)
                assert dialogue.attitude(c, st, gd, nid, ctx) == want, (alleg, facs, fame, infamy, nid)
                seen.add(want)
    assert {"neutral", "friendly", "hostile", "comrade"} <= seen, seen   # 前提:格子真的涵蓋多種態度(空轉就是守衛失效)


def test_attitude_ignores_fame_and_infamy_for_a_cold_npc():
    nid = _generic_npcs()[0]
    for fame, infamy in GRID:
        c = _char(fame, infamy)
        c.npc_disposition[nid] = -200                                     # 好感壓到 0 → 冷淡
        assert dialogue.attitude(c, _state(c), gd, nid) == "cold", (fame, infamy)


# ---------------------------------------------------------------- ② 對話層只讀兩個反應話題各自的軸
def _reaction_ids(c, nid, att):
    st = _state(c)
    ctx = dialogue.talk_ctx(st, gd, nid)
    return {t["id"] for t in dialogue.topics_for(c, st, gd, nid, ctx, att)}


def test_conversation_layer_reads_neither_axis_except_the_two_reaction_topics():
    """話題清單(扣掉兩個反應話題)、問候、套話 / 說服機率,都與名聲 / 惡名無關(舊「態度位移」的效果與任何同類換形都會紅)。"""
    base0 = _char()
    sample = list(gd.npcs)[:25]
    for alleg, facs in _variants()[:len(politics.CAUSES) + 1]:
        base = _char(0, 0, alleg, facs)
        st0 = _state(base)
        for fame, infamy in GRID[1:]:
            c = _char(fame, infamy, alleg, facs)
            st = _state(c)
            for nid in gd.npcs:
                ctx0, ctx = dialogue.talk_ctx(st0, gd, nid), dialogue.talk_ctx(st, gd, nid)
                att = dialogue.attitude(c, st, gd, nid, ctx)
                ids0 = [t["id"] for t in dialogue.topics_for(base, st0, gd, nid, ctx0, att)]
                ids = [t["id"] for t in dialogue.topics_for(c, st, gd, nid, ctx, att)]
                assert [i for i in ids if i not in REACTION] == ids0, (alleg, fame, infamy, nid)
                assert dialogue.greeting_for(c, st, gd, nid, ctx, att) == dialogue.greeting_for(base, st0, gd, nid, ctx0, att), (fame, infamy, nid)
            for nid in sample:
                assert dialogue.persuade_chance(c, gd, nid) == dialogue.persuade_chance(base, gd, nid), (fame, infamy, nid)
    for fame, infamy in GRID[1:]:
        c = _char(fame, infamy)
        assert dialogue.pry_chance(c) == dialogue.pry_chance(base0), (fame, infamy)
        assert dialogue._persuade_p(c, 40) == dialogue._persuade_p(base0, 40), (fame, infamy)


def test_each_reaction_topic_follows_only_its_own_axis():
    at = gd.dialogue["attitude_topics"]
    nid = _generic_npcs()[0]
    fmin = gd.dialogue["topics"]["renown_praise"]["requires"]["min_fame"]
    imin = gd.dialogue["topics"]["infamy_dread"]["requires"]["min_infamy"]
    for att in ("comrade", "friendly", "neutral", "cold"):
        for fame, infamy in itertools.product([0, 49, 50, 700], [0, 19, 20, 150]):
            ids = _reaction_ids(_char(fame, infamy), nid, att)
            assert ("renown_praise" in ids) == ("renown_praise" in at[att] and fame >= fmin), (att, fame, infamy)
            assert ("infamy_dread" in ids) == ("infamy_dread" in at[att] and infamy >= imin), (att, fame, infamy)


def test_both_reactions_are_audible_when_both_axes_are_high_for_neutral_and_friendly():
    nid = _generic_npcs()[0]
    for att in ("neutral", "friendly"):
        for fame, infamy in ((700, 150), (100, 100), (50, 20)):
            assert {"renown_praise", "infamy_dread"} <= _reaction_ids(_char(fame, infamy), nid, att), (att, fame, infamy)


# ---------------------------------------------------------------- ③ 宮廷接見各軸各看各的
def test_court_reception_reads_each_axis_alone():
    import tesrpg.main as M
    n = M._COURT_NOTICE
    c = _char()
    for fame, infamy in itertools.product([0, 5, n - 1, n, 50, 700], [0, 5, n - 1, n, 50, 150]):
        c.fame, c.infamy = fame, infamy
        t = M._court_reception(c)
        known, feared = fame >= n, infamy >= n
        if known and feared:
            assert "威名" in t and "提防" in t and "聲名狼藉" not in t, (fame, infamy)
        elif feared:
            assert "聲名狼藉" in t and "威名" not in t, (fame, infamy)
        elif known:
            assert "威名" in t and "提防" not in t, (fame, infamy)
        elif fame == 0 and infamy == 0:
            assert "無名" in t, (fame, infamy)
        else:
            assert "例行" in t, (fame, infamy)
    for infamy in range(0, n):                                            # 惡名沒到門檻 → 名聲那句不受惡名影響(不互比誰大)
        c.fame, c.infamy = 700, infamy
        assert M._court_reception(c) == "領主起身相迎,對你赫赫威名禮遇有加,左右無不側目。"


# ---------------------------------------------------------------- ④ 靜態掃描:不得把兩軸相減 / 互比
FAME_NAMES = {"fame", "renown_tier"}
INFAMY_NAMES = {"infamy", "notoriety_social_tier", "outlaw_standing", "notoriety_tier"}
_LITERAL_KEYS = {"fame", "infamy"}
ALLOWED_COMPARES = {("tesrpg/systems/divines.py", "can_bless")}            # 原典例外(見檔頭 ①)
# 同一函式讀到兩軸者(新增就要回頭審:是兩個獨立讀取,還是又把它們相抵?)——每項附理由
ALLOWED_COMENTION = {
    ("tesrpg/main.py", "_court_reception"): "宮廷文字:名聲、惡名各自判斷(③ 守)",
    ("tesrpg/models/character.py", "to_dict"): "存檔序列化,兩個欄位並列",
    ("tesrpg/systems/achievements.py", "_eval"): "成就條件型別分派,fame / infamy 各自一種條件",
    ("tesrpg/systems/divines.py", "can_bless"): "原典例外:賜福閘互比(⑤ ALLOWED_COMPARES)",
    ("tesrpg/systems/events.py", "apply_effects"): "事件效果型別分派,兩軸各自加減",
    ("tesrpg/systems/events.py", "meets"): "兩個獨立的門檻閘(min_fame / min_infamy)",
    ("tesrpg/systems/legacy.py", "compute"): "傳奇分:名聲 ×6、惡名只記錄不計分",
    ("tesrpg/systems/quests.py", "_complete"): "任務獎勵欄兩軸各自加減",
    ("tesrpg/systems/quests.py", "available_quests"): "兩個獨立的任務門檻(requires_fame / requires_infamy)",
    ("tesrpg/systems/renown.py", "price_parts"): "買價兩個分量(共同結算點,見檔頭 ②)",
    ("tesrpg/ui/console.py", "_bounty_rows"): "面板並列顯示兩軸",
    ("tesrpg/ui/console.py", "_legacy_view"): "傳奇畫面並列顯示",
    ("tesrpg/ui/console.py", "_sheet_view"): "角色卡並列顯示",
    ("tesrpg/ui/console.py", "character_sheet"): "角色卡並列顯示(文字版)",
    ("tesrpg/ui/console.py", "legacy_screen"): "傳奇畫面並列顯示(文字版)",
}


def _names(node):
    out = set()
    for x in ast.walk(node):
        if isinstance(x, ast.Attribute):
            out.add(x.attr)
        elif isinstance(x, ast.Name):
            out.add(x.id)
        elif isinstance(x, ast.Constant) and isinstance(x.value, str) and x.value in _LITERAL_KEYS:
            out.add(x.value)                                              # getattr(c, "fame") / d["fame"] / .get("fame")
    return out


def _scopes(tree):
    return [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))]


def _aliases(scope):
    """同一函式內「由名聲族 / 惡名族單獨賦值而來」的區域變數(含 tuple 解包;跑兩輪處理連鎖別名)。"""
    fa, ia = set(), set()
    for _ in range(2):
        for n in ast.walk(scope):
            pairs = []
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Tuple) and isinstance(n.value, ast.Tuple) and len(t.elts) == len(n.value.elts):
                        pairs += list(zip(t.elts, n.value.elts))
                    else:
                        pairs.append((t, n.value))
            for t, v in pairs:
                if isinstance(t, ast.Name):
                    nm = _names(v)
                    f, i = bool(nm & (FAME_NAMES | fa)), bool(nm & (INFAMY_NAMES | ia))
                    if f and not i:
                        fa.add(t.id)
                    elif i and not f:
                        ia.add(t.id)
    return fa, ia


def _is_neg(o):
    return isinstance(o, ast.UnaryOp) and isinstance(o.op, ast.USub)


def _mixed(source: str) -> list[tuple[str, int]]:
    """回傳 [(函式名, 行號)]:有 Compare / 減法 / -= / max·min / +(-x),其運算元一邊只讀名聲族、另一邊只讀惡名族。"""
    hits = []
    for sc in _scopes(ast.parse(source)):
        fa, ia = _aliases(sc)
        fame_only = lambda o: bool(_names(o) & (FAME_NAMES | fa)) and not _names(o) & (INFAMY_NAMES | ia)   # noqa: E731
        infamy_only = lambda o: bool(_names(o) & (INFAMY_NAMES | ia)) and not _names(o) & (FAME_NAMES | fa)  # noqa: E731
        for n in ast.walk(sc):
            ops = None
            if isinstance(n, ast.Compare):
                ops = [n.left, *n.comparators]
            elif isinstance(n, ast.BinOp) and (isinstance(n.op, ast.Sub) or (isinstance(n.op, ast.Add) and (_is_neg(n.left) or _is_neg(n.right)))):
                ops = [n.left, n.right]
            elif isinstance(n, ast.AugAssign) and isinstance(n.op, ast.Sub):
                ops = [n.target, n.value]
            elif isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("max", "min") and len(n.args) >= 2:
                ops = list(n.args)
            if ops and any(fame_only(o) for o in ops) and any(infamy_only(o) for o in ops):
                hits.append((getattr(sc, "name", "<lambda>"), n.lineno))
    return hits


def _comention(source: str) -> set[str]:
    """同一函式(不含 lambda)的整段內容同時讀到名聲族與惡名族者。"""
    return {sc.name for sc in _scopes(ast.parse(source)) if not isinstance(sc, ast.Lambda)
            and _names(sc) & FAME_NAMES and _names(sc) & INFAMY_NAMES}


def test_scanner_bites_on_known_bad_shapes_and_spares_independent_reads():
    bad = ["def f(c):\n    return c.fame - c.infamy\n",
           "def f(c):\n    return c.infamy > c.fame\n",
           "def f(c):\n    return c.infamy >= 15 and c.infamy >= c.fame\n",
           "def f(c):\n    return renown_tier(c) - notoriety_social_tier(c)\n",
           "def f(c):\n    return renown.renown_tier(c) < crime.outlaw_standing(c)\n",
           # 2026-12-09 審查補:這些繞法原本全被放行
           "def f(c):\n    v = getattr(c, 'fame', 0)\n    w = getattr(c, 'infamy', 0)\n    return v - w\n",
           "def f(c):\n    return getattr(c, 'infamy', 0) > getattr(c, 'fame', 0)\n",
           "def f(c):\n    a, b = c.fame, c.infamy\n    return b >= a\n",
           "def f(c):\n    return max(c.fame, c.infamy)\n",
           "def f(c):\n    s = c.fame\n    s -= c.infamy\n    return s\n",
           "net = lambda c: c.fame - c.infamy\n",
           "def f(c):\n    return c.fame + (-c.infamy)\n",
           "def f(c):\n    return c.get('infamy', 0) < c['fame']\n"]
    for src in bad:
        assert _mixed(src), src
    good = ["def f(c):\n    return c.fame >= 15 and c.infamy >= 15\n",
            "def f(c):\n    if c.fame > 5:\n        return 1\n    return c.infamy - 3\n",
            "def f(c):\n    return renown_tier(c) + 1\n",
            "def f(c):\n    return max(0, c.fame + 5), min(10, c.infamy)\n",
            "def f(c):\n    v = getattr(c, 'fame', 0)\n    w = getattr(c, 'infamy', 0)\n    return v > 3, w > 4\n"]
    for src in good:
        assert not _mixed(src), src
    assert _comention("def f(c):\n    return c.fame, c.infamy\n") == {"f"}
    assert _comention("def f(c):\n    return getattr(c, 'fame', 0), getattr(c, 'infamy', 0)\n") == {"f"}
    assert _comention("def f(c):\n    return c.fame\ndef g(c):\n    return c.infamy\n") == set()


def _py_files():
    for p in sorted((ROOT / "tesrpg").rglob("*.py")):
        yield p.relative_to(ROOT).as_posix(), p.read_text(encoding="utf-8")


def test_no_function_compares_or_subtracts_fame_against_infamy():
    found = {(rel, fn) for rel, src in _py_files() for fn, _ in _mixed(src)}
    assert found == ALLOWED_COMPARES, (
        f"兩軸各管各的:不得把名聲與惡名相減 / 互比(例外只有賜福閘)。多出:{sorted(found - ALLOWED_COMPARES)};"
        f"例外已不存在:{sorted(ALLOWED_COMPARES - found)}")


def test_functions_reading_both_axes_are_all_reviewed():
    found = {(rel, fn) for rel, src in _py_files() for fn in _comention(src)}
    assert found == set(ALLOWED_COMENTION), (
        f"新增了同時讀名聲與惡名的函式,請回頭審它是否把兩軸相抵,再登錄進 ALLOWED_COMENTION 附理由。"
        f"多出:{sorted(found - set(ALLOWED_COMENTION))};已不存在:{sorted(set(ALLOWED_COMENTION) - found)}")


def test_the_blessing_gate_is_still_the_documented_exception():
    c = _char(10, 10)
    assert divines.can_bless(c, "賽羅迪爾") == (True, "")
    c.infamy = 11
    assert divines.can_bless(c, "賽羅迪爾") == (False, "infamy")
    assert "唯一把名聲與惡名互比" in divines.can_bless.__doc__
    codex = json.dumps(gd.codex["crime_bounty"], ensure_ascii=False)
    assert "唯一互相比較" in codex


# ---------------------------------------------------------------- ⑤ 買價兩個分量的呼叫者
def test_price_parts_and_price_factor_are_only_used_by_the_buy_chain_and_the_panel():
    callers = set()
    for rel, src in _py_files():
        if rel == "tesrpg/systems/renown.py":
            continue
        for fn in (n for n in ast.walk(ast.parse(src)) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            for n in ast.walk(fn):
                if isinstance(n, ast.Call):
                    f = n.func
                    name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
                    if name in ("price_parts", "price_factor"):
                        callers.add((rel, fn.name, name))
    assert callers == {("tesrpg/systems/world.py", "_buy_chain", "price_factor"),
                       ("tesrpg/ui/console.py", "_bounty_rows", "price_parts"),
                       ("tesrpg/ui/console.py", "_bounty_rows", "price_factor")}, (
        f"買價是兩軸的共同結算點,新增呼叫者要回頭審是否又把兩軸相抵:{sorted(callers)}")


# ---------------------------------------------------------------- ⑥ 資料 / 字面值不得再有負名聲
def _walk(o, path=""):
    if isinstance(o, dict):
        yield path, o
        for k, v in o.items():
            yield from _walk(v, f"{path}/{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from _walk(v, f"{path}[{i}]")


def _negative_fame_literals(source: str) -> list[int]:
    """python 內的 dict 字面值:{"fame": -N} 或 {"type": "fame", "amount": -N}(行號)。"""
    def neg(v):
        return (isinstance(v, ast.Constant) and isinstance(v.value, (int, float)) and v.value < 0) or _is_neg(v)
    out = []
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.Dict):
            d = {k.value: v for k, v in zip(n.keys, n.values) if isinstance(k, ast.Constant)}
            t = d.get("type")
            if ("fame" in d and neg(d["fame"])) or (isinstance(t, ast.Constant) and t.value == "fame" and "amount" in d and neg(d["amount"])):
                out.append(n.lineno)
    return out


def test_no_data_grants_negative_fame():
    """名聲是只增不減的功績;惡行記在惡名,不記負名聲(md7 教徒結局原有的「名聲 −30」是唯一一筆,且被夾在 0 而半失效)。"""
    bad = []
    for f in sorted((ROOT / "tesrpg" / "data").glob("*.json")):
        for path, d in _walk(json.loads(f.read_text(encoding="utf-8"))):
            if isinstance(d.get("fame"), (int, float)) and d["fame"] < 0:
                bad.append((f.name, path))
            if d.get("type") == "fame" and isinstance(d.get("amount"), (int, float)) and d["amount"] < 0:
                bad.append((f.name, path))
    assert not bad, bad
    reward = gd.quests["md7"]["reward"]
    assert reward.get("infamy") == 40 and "fame" not in reward


def test_no_python_literal_grants_negative_fame():
    """python 內定義的獎勵 / 效果(例:court.py 的領主委託)不在 JSON 掃描範圍,另掃字面值(審查補:court.py 改 fame -6 原本放行)。"""
    assert _negative_fame_literals('r = {"gold": 5, "fame": -6}\n') == [1]
    assert _negative_fame_literals('e = {"type": "fame", "amount": -3}\n') == [1]
    assert _negative_fame_literals('r = {"fame": 6}\ne = {"type": "fame", "amount": 3}\n') == []
    bad = [(rel, ln) for rel, src in _py_files() for ln in _negative_fame_literals(src)]
    assert not bad, bad


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("✓ test_axes_independent")
