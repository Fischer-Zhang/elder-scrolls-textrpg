"""名聲 / 惡名「兩軸各管各的」守衛(2026-12-09 修正,不編 R 號;使用者「確立兩軸各管各的」→「照甲做」)。

背景:名聲(功績 / 知名度)與惡名(污名)在儲存、來源、犯罪機制上本來就各自獨立,但 R101 把「名聲階 − 社交惡名階」相減後
位移 NPC 態度、宮廷接見文字用原始值互比,結果一邊的反應被另一邊吞掉(名聲 700 + 惡名 150 聽不到忌憚)。
本輪拆掉這兩處、刪掉 md7 的負名聲;本檔守住「不得再有讀數把兩軸相減 / 互比」。

只有兩個**有意的**共同結算點(明列、不算違反):
  ① 九神賜福閘 `divines.can_bless`(Oblivion 正典「惡名高於聲望就拒」,R107 德行閘;與本專案自己的名聲定義不一致,故標為原典例外)
  ② 商人買價 `renown.price_factor`(名聲折扣 − 惡名加價,同一個價格被兩個分量各自影響;只有 world._buy_chain 乘進買價、
     面板分列兩個分量)

守衛:
  ① 態度不隨名聲 / 惡名變(全 NPC × 陣營 × 狀態格)② 兩個反應話題各看各的軸、都夠就都有(中立 / 友善)
  ③ 宮廷接見各軸各看各的 ④ 靜態掃描:程式裡任何函式把名聲族與惡名族「相減 / 互比」就紅,只放行賜福閘(附掃描器自我驗證)
  ⑤ 買價兩個分量只有 world 與面板在用(新增呼叫者要回頭審)⑥ 資料不得再有負名聲(惡行記在惡名)。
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
GRID = [(0, 0), (700, 0), (0, 150), (700, 150), (100, 100), (50, 20), (49, 19)]


def _char(fame=0, infamy=0, allegiance=None):
    c = build_character(gd, name="測", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    c.fame, c.infamy, c.allegiance = fame, infamy, allegiance
    return c


def _state(c):
    return GameState(player=c, time=GameTime(), rng=RNG(1))


def _generic_npcs():
    return [n for n, v in gd.npcs.items() if not v.get("guild") and not v.get("secret_guild")]


# ---------------------------------------------------------------- ① 態度不隨名聲 / 惡名變
def test_attitude_ignores_fame_and_infamy_for_every_npc():
    seen = set()
    for alleg in [None, *politics.CAUSES]:
        base = _char(0, 0, alleg)
        st0 = _state(base)
        for fame, infamy in GRID[1:]:
            c = _char(fame, infamy, alleg)
            st = _state(c)
            for nid in _generic_npcs():
                ctx = dialogue.talk_ctx(st, gd, nid)
                want = dialogue.attitude(base, st0, gd, nid, ctx)
                assert dialogue.attitude(c, st, gd, nid, ctx) == want, (alleg, fame, infamy, nid)
                seen.add(want)
    assert {"neutral", "friendly", "hostile"} <= seen, seen            # 前提:格子真的涵蓋多種態度(空轉就是守衛失效)


def test_attitude_ignores_fame_and_infamy_for_a_cold_npc():
    nid = _generic_npcs()[0]
    for fame, infamy in GRID:
        c = _char(fame, infamy)
        c.npc_disposition[nid] = -200                                     # 好感壓到 0 → 冷淡
        assert dialogue.attitude(c, _state(c), gd, nid) == "cold", (fame, infamy)


# ---------------------------------------------------------------- ② 兩個反應話題各看各的軸
def _reaction_ids(c, nid, att):
    st = _state(c)
    ctx = dialogue.talk_ctx(st, gd, nid)
    return {t["id"] for t in dialogue.topics_for(c, st, gd, nid, ctx, att)}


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
ALLOWED_COMPARES = {("tesrpg/systems/divines.py", "can_bless")}            # 原典例外(見檔頭 ①)


def _names(node):
    out = set()
    for x in ast.walk(node):
        if isinstance(x, ast.Attribute):
            out.add(x.attr)
        elif isinstance(x, ast.Name):
            out.add(x.id)
    return out


def _mixed(source: str) -> list[tuple[str, int]]:
    """回傳 [(函式名, 行號)]:該函式內有 Compare / 減法,其運算元一邊只讀名聲族、另一邊只讀惡名族。"""
    hits = []
    tree = ast.parse(source)
    for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        for n in ast.walk(fn):
            if isinstance(n, ast.Compare):
                ops = [n.left, *n.comparators]
            elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Sub):
                ops = [n.left, n.right]
            else:
                continue
            fo = [o for o in ops if _names(o) & FAME_NAMES and not _names(o) & INFAMY_NAMES]
            io = [o for o in ops if _names(o) & INFAMY_NAMES and not _names(o) & FAME_NAMES]
            if fo and io:
                hits.append((fn.name, n.lineno))
    return hits


def test_scanner_bites_on_known_bad_shapes_and_spares_independent_reads():
    bad = ["def f(c):\n    return c.fame - c.infamy\n",
           "def f(c):\n    return c.infamy > c.fame\n",
           "def f(c):\n    return c.infamy >= 15 and c.infamy >= c.fame\n",
           "def f(c):\n    return renown_tier(c) - notoriety_social_tier(c)\n",
           "def f(c):\n    return renown.renown_tier(c) < crime.outlaw_standing(c)\n"]
    for src in bad:
        assert _mixed(src), src
    good = ["def f(c):\n    return c.fame >= 15 and c.infamy >= 15\n",
            "def f(c):\n    if c.fame > 5:\n        return 1\n    return c.infamy - 3\n",
            "def f(c):\n    return renown_tier(c) + 1\n"]
    for src in good:
        assert not _mixed(src), src


def test_no_function_compares_or_subtracts_fame_against_infamy():
    found = set()
    for p in sorted((ROOT / "tesrpg").rglob("*.py")):
        rel = p.relative_to(ROOT).as_posix()
        for fn, _ in _mixed(p.read_text(encoding="utf-8")):
            found.add((rel, fn))
    assert found == ALLOWED_COMPARES, (
        f"兩軸各管各的:不得把名聲與惡名相減 / 互比(例外只有賜福閘)。多出:{sorted(found - ALLOWED_COMPARES)};"
        f"例外已不存在:{sorted(ALLOWED_COMPARES - found)}")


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
    for p in sorted((ROOT / "tesrpg").rglob("*.py")):
        rel = p.relative_to(ROOT).as_posix()
        if rel == "tesrpg/systems/renown.py":
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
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


# ---------------------------------------------------------------- ⑥ 資料不得再有負名聲
def _walk(o, path=""):
    if isinstance(o, dict):
        yield path, o
        for k, v in o.items():
            yield from _walk(v, f"{path}/{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from _walk(v, f"{path}[{i}]")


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


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("✓ test_axes_independent")
