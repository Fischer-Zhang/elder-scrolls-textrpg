"""R241 安全技能「高危鎖加難(S1)」守衛。

背景:安全 75 以上,地城鎖(最高 72)相對技能太容易 → 75 / 100 階的下限節點(撬鎖名家 0.30、神偷之手 0.50)量到幾乎沒作用。
S1 = `data/dungeons.json` 的 danger 5 `loot_locked` 上下界 +15、danger 6 +20(danger ≤ 4 不動,保留練功緩坡)。
只改資料:同寬度平移 → `generate()` 的亂數流不變(寬度決定 randint 的消耗),所以怪 / 箱 / 陷阱的位置與內容逐格相同,
`sim_dungeon / sim_flee / sim_camp` 不讀鎖 → 輸出逐位元組同(實測對照見 handoff R241)。

守:①各危險度鎖範圍的釘值(改了要回頭重算 handoff R241 與 security_redesign.md 的成功率表)②下限節點確實在 danger 6 生效、
頂級技能仍有出路 ③平移鎖範圍不擾動生成亂數流(日後再用 JSON 調鎖難度的前提)④幾支 sim 不讀鎖(讀了就推翻「sim 不受影響」)。
"""

from pathlib import Path

from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import dungeoncrawl as DC
from tesrpg.systems import dungeon

ROOT = Path(__file__).resolve().parent.parent

# 各危險度 loot_locked 的 (最小 lo, 最大 lo, 最小 hi, 最大 hi)。danger ≤ 4 為 S1 之前的原值;5 / 6 = 原值 + 15 / + 20。
EXPECTED = {
    1: (8, 8, 14, 14),
    2: (12, 12, 18, 18),
    3: (14, 18, 24, 27),
    4: (24, 24, 36, 36),
    5: (53, 55, 65, 73),
    6: (62, 74, 80, 92),
}


def _by_danger(gd):
    out = {}
    for spec in gd.dungeons.values():
        out.setdefault(int(spec["danger"]), []).append(tuple(spec["loot_locked"]))
    return out


def test_s1_lock_ranges_pinned_by_danger():
    by = _by_danger(get_gamedata())
    assert set(by) == set(EXPECTED), set(by)
    for d, v in by.items():
        got = (min(x[0] for x in v), max(x[0] for x in v), min(x[1] for x in v), max(x[1] for x in v))
        assert got == EXPECTED[d], (d, got, EXPECTED[d])


def test_every_dungeon_has_a_valid_lock_range():
    for did, spec in get_gamedata().dungeons.items():
        lo, hi = spec["loot_locked"]
        assert 8 <= lo <= hi, (did, lo, hi)               # 下限最低 8(danger 1 的底)


def test_floor_nodes_bind_on_danger_six_but_top_skill_still_has_a_way():
    """撬鎖名家(floor 0.30)要鎖 > 安全 + (0.30 − 0.10)/0.03 ≈ 6.67 才比基礎成功率高:安全 75 就要有 ≥ 82 的鎖。
    S1 之前全遊戲最高鎖 72 → 這個下限從不生效。同時安全 100 對最難的鎖不能低於 0.30(不靠節點也要有出路)。"""
    by = _by_danger(get_gamedata())
    top = max(x[1] for x in by[6])
    assert top >= 75 + 7, top                              # 撬鎖名家在 danger 6 有鎖可作用
    assert dungeon.pick_lock_chance(75, top) < 0.30        # 該鎖在安全 75 的基礎成功率確實低於下限 → 名家真的抬高它
    assert dungeon.pick_lock_chance(100, top) >= 0.30, top # 頂級技能對最難的鎖仍有像樣的成功率
    assert max(x[1] for x in by[5]) < top                  # 危險度越高鎖越難(上界)


def test_shifting_lock_range_keeps_generation_stream():
    """同寬平移 loot_locked(JSON 調鎖難度的前提):除鎖之外,格型 / 怪 / 箱內容逐格相同,鎖恰好平移 → 亂數流沒被擾動。"""
    gd = get_gamedata()
    for did in ("cedernoc_cave", "crystal_tower", "kvatch_gate", "bravil_gate"):
        spec = gd.dungeons[did]
        lo, hi = spec["loot_locked"]
        shifted = dict(spec, loot_locked=[lo + 20, hi + 20])
        for seed in (1, 2, 3):
            g1, g2 = DC.generate(spec, gd, RNG(seed)), DC.generate(shifted, gd, RNG(seed))
            assert g1["m"] == g2["m"] and g1["n"] == g2["n"]
            for z in range(g1["m"]):
                for y in range(g1["n"]):
                    for x in range(g1["n"]):
                        c1, c2 = g1["layers"][z][y][x], g2["layers"][z][y][x]
                        assert c1["type"] == c2["type"], (did, seed, z, y, x)
                        assert c1.get("enemies") == c2.get("enemies"), (did, seed, z, y, x)
                        assert c1.get("trap") == c2.get("trap"), (did, seed, z, y, x)
                        if c1["type"] == DC.CONTAINER:
                            assert c1["container"]["loot"] == c2["container"]["loot"], (did, seed, z, y, x)
                            assert c2["container"]["locked"] == c1["container"]["locked"] + 20, (did, seed, z, y, x)


def test_balance_sims_do_not_read_locks():
    """R241 的「sim 輸出不受影響」建立在這幾支 sim 不讀鎖難度 / 撬鎖;日後有人把撬鎖接進 sim,就要回來重量 S1。"""
    for name in ("sim_dungeon.py", "sim_flee.py", "sim_camp.py", "sim_economy.py"):
        text = (ROOT / name).read_text(encoding="utf-8")
        for token in ("loot_locked", "pick_lock", "pick_lock_chance"):
            assert token not in text, (name, token)


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
