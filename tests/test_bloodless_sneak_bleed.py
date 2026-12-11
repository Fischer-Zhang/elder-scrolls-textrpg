"""匕首偷襲殘響的流血 × 無血肉之軀(2026-12-09 邏輯怪異第二輪 F4;修正記錄不編 R 號)。

緣起:R242 割喉對無血肉之軀(`combat._bloodless`:白骨 / 幽魂 / 構造體 / 元素 / 植物 / 不死〔含吸血鬼系〕…;2026-12-11 起改讀 bestiary 的 `bloodless` 旗標,
~~原本 = 毒免疫(30 種)~~〔使用者「無血肉跟毒免疫是分開的」〕)依 R138b 補了閘
(「沒有喉嚨可割」),但同一把匕首偷襲沒殺死時留下的撕裂傷 DoT(暗殺殘響)沒擋 —— 骷髏、幽魂被偷襲後照樣流血,tick 時戰報寫
「骷髏戰士受到 4 點撕裂持續傷害」。決定(使用者 2026-12-09「F4 選 a」):沿用 `_bloodless` 同一份名單,偷襲殘響對牠們只留踉蹌、不留流血。
守衛:
  1 前提:名單 = bestiary 旗標(與割喉同一個判準;~~毒免疫~~ 已分開,見 `test_bloodless_flag.py`),且有無血肉與有血肉的對照組
  2 全部無血肉怪:匕首偷襲(沒殺死)→ 踉蹌照留、流血為 0、身上沒有任何 bleed DoT
  3 全部有血肉怪:流血照舊(迴歸)  4 突變(閘失效 / 過度閘)下 2、3 會紅
"""
from tesrpg import formulas
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, magic

gd = get_gamedata()


def _assassin():
    c = build_character(gd, name="刺", sex="male", race="khajiit", birthsign="shadow", class_id="assassin")
    c.skills.update(sneak=70, blade=50, alchemy=40)
    c.weapon = "iron_dagger"
    return c


def _foe(tid):
    f = combat.spawn_creature(gd, tid, RNG(7))
    f.health = f.max_health = 10 ** 7                # 高血:偷襲不會致死 → 才看得到「殘響」
    return f


def _sneak_hit(c, foe):
    """擲到一次『偷襲命中但沒殺死』的事件(偷襲命中率高,幾下內必中)。"""
    for i in range(60):
        foe.health = foe.max_health
        foe.active_effects = []
        ev = combat.resolve_attack(c, foe, gd, RNG(i), sneak_attack=True)
        if ev["hit"] and not ev["defender_dead"]:
            return ev
    raise AssertionError(f"{foe.template_id}:60 次偷襲都沒有命中(測試前提不成立)")


def _bloodless_ids():
    return sorted(t for t in gd.bestiary if combat._bloodless(_foe(t), gd))


BLOODLESS = _bloodless_ids()
FLESH = sorted(t for t in gd.bestiary if t not in BLOODLESS)


def _bleeds(foe):
    return [e for e in foe.active_effects if e.get("kind") == "dot" and e.get("element") == "bleed"]


# --- 1 前提 ---------------------------------------------------------------------------
def test_the_list_is_the_bestiary_flag_the_same_criterion_throat_cut_uses():
    flagged = sorted(t for t, b in gd.bestiary.items() if b.get("bloodless"))
    assert BLOODLESS == flagged
    assert {"skeleton", "ancestral_ghost", "lich", "flame_atronach", "gargoyle", "vampire_lord", "spriggan"} <= set(BLOODLESS)
    assert "bandit" in FLESH and "giant_spider" in FLESH and len(BLOODLESS) >= 20 and len(FLESH) >= 20       # 兩邊都有樣本(不空轉)


# --- 2 無血肉:踉蹌留、流血不留 ----------------------------------------------------------
def test_sneak_aftermath_staggers_but_never_bleeds_a_bloodless_monster():
    c = _assassin()
    for tid in BLOODLESS:
        foe = _foe(tid)
        ev = _sneak_hit(c, foe)
        assert ev["aftermath"] and ev["aftermath"]["staggered"] and ev["aftermath"]["bleed"] == 0, (tid, ev["aftermath"])
        assert _bleeds(foe) == [] and not magic.has_bleed(foe), (tid, foe.active_effects)
        assert combat.afflicted(foe, ("stagger",)), tid                           # 踉蹌照留(連同餘韻)


def test_a_bloodless_target_never_takes_bleed_damage_from_a_dagger_sneak():
    """端到端:骷髏被偷襲後 tick,不會再出現「撕裂持續傷害」。"""
    c = _assassin()
    foe = _foe("skeleton")
    _sneak_hit(c, foe)
    hp = foe.health
    lines = magic.tick_effects(foe, gd)
    assert foe.health == hp and not any("撕裂" in ln for ln in lines), lines


# --- 3 有血肉:流血照舊 ------------------------------------------------------------------
def test_flesh_monsters_still_bleed_after_a_dagger_sneak():
    c = _assassin()
    for tid in FLESH:
        foe = _foe(tid)
        ev = _sneak_hit(c, foe)
        assert ev["aftermath"]["bleed"] > 0 and len(_bleeds(foe)) == 1 and magic.has_bleed(foe), (tid, ev["aftermath"])


# --- 4 突變 ---------------------------------------------------------------------------
def _swap(obj, name, value, probes):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        for probe in probes:
            probe()
    except AssertionError:                     # 只認斷言失敗(吞任何例外會讓突變被意外錯誤「抓到」)
        return False
    finally:
        setattr(obj, name, old)
    return True


def test_guards_fail_under_mutation():
    assert not _swap(combat, "_bloodless", lambda target, gamedata: False,           # 閘失效 = 修前行為
                     (test_sneak_aftermath_staggers_but_never_bleeds_a_bloodless_monster,
                      test_a_bloodless_target_never_takes_bleed_damage_from_a_dagger_sneak))
    assert not _swap(combat, "_bloodless", lambda target, gamedata: True,            # 過度閘:連有血肉的也不流血
                     (test_flesh_monsters_still_bleed_after_a_dagger_sneak,))


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
