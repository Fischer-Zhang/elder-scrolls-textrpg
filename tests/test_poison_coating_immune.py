"""武器塗毒 × 毒免疫(無血肉)目標(2026-12-10 對抗審查 F6;修正記錄不編 R 號;2026-12-09 元素免疫 F3 的同族)。

緣起:`combat.resolve_attack` 的玩家塗毒分支只看控場去重 / solo 機率,不看目標對毒的抗性。對 30 種無血肉怪(白骨 / 幽魂 / 構造體 /
元素 / 蛛類 / 樹靈 …,毒抗 100,即 R139「無血肉之軀不可被下毒」)實測:麻痺毒讓骷髏 / 暴雷元素 / 矮人百夫長動彈不得,衰毒 / 遲緩毒照樣
降牠們的輸出與速度(都是真數值,且留餘韻),DoT 掛上去只是傷害 0(`resist_multiplier` 為 0);懼毒只因心智閘(R140)才沒掛上、但沒有任何說明。
修:塗毒施加前先問共用判斷式 `magic.element_immune(defender, "poison", gamedata)`(與 `combat._bloodless` 同一個判準)—— 免疫 → 五種毒一律不掛;
塗層仍耗一次(沿用「毒在接觸即耗」),並多回傳 `poison_wasted` 讓戰報說明「毒液白費了」,免得塗層無故消失。
守衛:
  1 前提不空轉(無血肉怪 / 有血肉怪都有)
  2 全 30 種無血肉怪 × 五種毒:零效果、零餘韻、`poison_applied` 空、`poison_wasted` 有值、塗層耗 1
  3 對照組:有血肉怪 × 五種毒照掛(沒有過度閘);部分毒抗(50%)照掛
  4 塗層耗盡後清空;戰報說明句只在白費時出現
  5 突變:判斷式失效 → 2 紅;判斷式恆真 → 3 紅
"""
import io

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, inventory, magic, stats

gd = get_gamedata()

POISONS = {
    "dot": {"status": "dot", "element": "poison", "magnitude": 6, "turns": 4},
    "weaken": {"status": "weaken", "magnitude": 0.3, "turns": 3},
    "slow": {"status": "slow", "magnitude": 0.3, "turns": 3},
    "fear": {"status": "fear", "turns": 2},
    "paralyze": {"status": "paralyze", "turns": 2},
}


class _Always(RNG):
    def chance(self, p):
        return True


def _foe(tid):
    f = combat.spawn_creature(gd, tid, RNG(1))
    f.health = f.max_health = 10 ** 6
    return f


BLOODLESS = sorted(t for t in gd.bestiary if magic.element_immune(_foe(t), "poison", gd))        # 名稱沿用:實際是「毒免疫」(2026-12-11 起與無血肉分開)
FLESH = sorted(t for t in gd.bestiary if not magic.element_immune(_foe(t), "poison", gd))


def _poisoner(kind, charges=3):
    c = build_character(gd, name="毒", sex="male", race="nord", birthsign="warrior", class_id="warrior")
    inventory.add_item(c, "iron_dagger", 1)
    inventory.equip_weapon(c, gd, "iron_dagger")
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.weapon_poison = {"status": dict(POISONS[kind]), "charges": charges, "name": kind}
    return c


def _swing(c, foe, seed=0):
    """砍到命中為止(最多 30 刀),回傳那一刀的結果;塗層在命中那刀才耗。"""
    for i in range(30):
        r = combat.resolve_attack(c, foe, gd, _Always(seed + i))
        if r["hit"]:
            return r
    raise AssertionError("30 刀都沒命中(測試前提不成立)")


def _kinds(foe):
    return sorted(e.get("kind") for e in foe.active_effects if e.get("kind") not in ("dot_free",))


# --- 1 前提 ---------------------------------------------------------------------------
def test_the_premise_has_bloodless_and_fleshy_monsters():
    assert len(BLOODLESS) >= 20 and len(FLESH) >= 20, (len(BLOODLESS), len(FLESH))
    assert all(magic.element_immune(_foe(t), "poison", gd) for t in BLOODLESS)      # 毒免疫(~~與 _bloodless 同一個判準~~ 已分開:毒蛛有血卻毒免疫)
    assert not any(magic.element_immune(_foe(t), "poison", gd) for t in FLESH)


# --- 2 免疫目標:五種毒一律白費 ----------------------------------------------------------------
def test_no_poison_lands_on_a_bloodless_monster_but_the_charge_is_still_spent():
    for tid in BLOODLESS:
        for kind in POISONS:
            c, foe = _poisoner(kind), _foe(tid)
            r = _swing(c, foe)
            assert foe.active_effects == [], (tid, kind, foe.active_effects)          # 零效果、零餘韻
            assert not r["poison_applied"], (tid, kind)
            assert r["poison_wasted"] == kind, (tid, kind, r["poison_wasted"])
            assert c.weapon_poison["charges"] == 2, (tid, kind, c.weapon_poison)       # 接觸即耗,一刀 −1


def test_the_coat_runs_out_and_clears_even_when_every_contact_was_wasted():
    c, foe = _poisoner("paralyze", charges=2), _foe(BLOODLESS[0])
    _swing(c, foe)
    assert c.weapon_poison["charges"] == 1
    _swing(c, foe)
    assert c.weapon_poison is None and foe.active_effects == []


# --- 3 對照組 ---------------------------------------------------------------------------
def test_fleshy_monsters_still_take_every_poison():
    landed = {k: 0 for k in POISONS}
    for tid in FLESH:
        for kind in POISONS:
            c, foe = _poisoner(kind), _foe(tid)
            r = _swing(c, foe)
            assert not r["poison_wasted"], (tid, kind)
            if r["poison_applied"]:
                landed[kind] += 1
                assert any(e.get("kind") == POISONS[kind]["status"] for e in foe.active_effects), (tid, kind)
    for kind, n in landed.items():
        assert n >= len(FLESH) // 3, (kind, n, len(FLESH))       # 控場毒仍受 solo 機率 / 心智閘擋(R44 / R140),但一般目標大多照掛


def test_a_partly_poison_resistant_target_is_still_poisoned():
    for kind in POISONS:
        c, foe = _poisoner(kind), _foe("bandit")
        foe.resist = dict(getattr(foe, "resist", {}) or {}, poison=50)
        assert not magic.element_immune(foe, "poison", gd)
        r = _swing(c, foe)
        assert not r["poison_wasted"] and r["poison_applied"] == kind, (kind, r["poison_applied"], r["poison_wasted"])


# --- 4 戰報說明 -----------------------------------------------------------------------------
def _rendered(ev):
    buf = io.StringIO()
    ui.console = Console(file=buf, force_terminal=False, width=200)
    ui.combat_event(ev, gd)
    return buf.getvalue()


def test_the_combat_report_explains_a_wasted_coat_and_only_then():
    c, foe = _poisoner("weaken"), _foe("skeleton")
    text = _rendered(_swing(c, foe))
    assert "對" in text and "無效" in text and "毒液白費" in text, text
    c2, foe2 = _poisoner("dot"), _foe("bandit")
    text2 = _rendered(_swing(c2, foe2))
    assert "毒液白費" not in text2 and "滲入" in text2, text2


# --- 5 突變 ---------------------------------------------------------------------------------
def _swap(obj, name, value, probes):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        for probe in probes:
            probe()
    except AssertionError:
        return False
    finally:
        setattr(obj, name, old)
    return True


def test_guards_fail_under_mutation():
    never = lambda *a, **k: False
    always = lambda *a, **k: True
    assert not _swap(magic, "element_immune", never, (test_no_poison_lands_on_a_bloodless_monster_but_the_charge_is_still_spent,
                                                      test_the_coat_runs_out_and_clears_even_when_every_contact_was_wasted,
                                                      test_the_combat_report_explains_a_wasted_coat_and_only_then))
    for probe in (test_fleshy_monsters_still_take_every_poison, test_a_partly_poison_resistant_target_is_still_poisoned,
                  test_the_combat_report_explains_a_wasted_coat_and_only_then):
        assert not _swap(magic, "element_immune", always, (probe,)), probe.__name__


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
