"""無血肉 = bestiary 的 `bloodless` 旗標,與毒免疫分開;玩家吸血也受這道閘(2026-12-11,使用者「無血肉跟毒免疫是分開的」→「做,玩家吸血也加閘」)。

緣起:`combat._bloodless` 原本直接讀毒抗(毒抗 100 = 無血肉),資料裡已經對不上:蛛類 3 隻只有叢林巨蛛毒免疫、植物 5 隻只有遠古樹靈、
吸血鬼系毒抗 50~75;對玩家會把阿爾貢人(毒抗 100)誤判成沒血肉(怪物天生吸血那一輪還得加「玩家例外」補洞)。改成資料明確標旗標。

分類(使用者逐項過目):
  - 無血肉(42 隻):白骨 / 幽魂 / 構造體 / 元素體 / 魔神 / 哨衛 / 不死屍體(原本毒免疫的 29 隻,去掉叢林巨蛛)+ 植物(樹靈、絞殺藤蔓、糖晶藤、枯萎的林母)
    + 吸血鬼系 7 隻(新血、貴族、宗主、血族夜刃 / 夜爵 / 血主級、莫拉格血裔領主;使用者「吸血鬼系改無血肉」)+ 冰魂 / 恐懼幽靈(幽魂類)。
    所有 `undead` / `mindless` 的怪都在內。
  - 有血:蛛類(叢林巨蛛毒免疫但有血)、狼人系、人形、動物…;血奴(血僕妮拉)是同伴、不在怪物表,旗標只標在怪物資料上 → 自動有血。
  - 毒抗 / 毒免疫**一概不動**(R139 毒抗由各怪資料自己配,與無血肉無關):吸血鬼與植物無血肉卻只是毒抗、叢林巨蛛有血卻毒免疫。
受影響的機制:割喉 / 匕首偷襲流血(R242)、怪物天生吸血(`attack.lifesteal`)、**玩家吸血**:武器吸血附魔(vampiric)、吸取生命附魔(absorb_health)、
吸血鬼玩家的汲血擁抱(`vampiric_drain`,戰鬥選單只列有血的目標)—— 對無血肉者都吸不到血。吸取法力 / 體力不受影響。
"""
import io

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=False, width=200)
from tesrpg import formulas, synth
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, magic, powers, stats

gd = get_gamedata()
VAMPIRES = ("vampire_fledgling", "vampire_lord", "vampire_patriarch", "coven_enforcer", "coven_avenger", "coven_patriarch", "molag_bloodlord")
PLANTS = ("spriggan", "spriggan_matriarch", "strangler_vine", "sugar_vine", "blighted_matron")
SPIDERS = ("giant_spider", "frostbite_spider", "mephala_webspinner")


class _Always(RNG):
    def chance(self, p):
        return True


def _foe(tid, hp=10 ** 6):
    f = combat.spawn_creature(gd, tid, RNG(1))
    f.health = f.max_health = hp
    return f


def _flag(tid):
    return bool(gd.bestiary[tid].get("bloodless"))


# --- 1 分類 ----------------------------------------------------------------------------------
def test_the_flag_covers_the_agreed_categories():
    flagged = {t for t in gd.bestiary if _flag(t)}
    assert len(flagged) == 42, len(flagged)
    assert all(_flag(t) for t in VAMPIRES), [t for t in VAMPIRES if not _flag(t)]                 # 吸血鬼系 7 隻
    assert all(_flag(t) for t in PLANTS), [t for t in PLANTS if not _flag(t)]                     # 植物 5 隻
    assert _flag("ice_wraith") and _flag("summoned_terror")                                       # 幽魂類
    assert all(_flag(t) for t, m in gd.bestiary.items() if m.get("undead") or m.get("mindless")), \
        [t for t, m in gd.bestiary.items() if (m.get("undead") or m.get("mindless")) and not _flag(t)]   # 不死 / 無心智一律無血肉
    for t in ("skeleton", "ancestral_ghost", "lich", "flame_atronach", "gargoyle", "dwarven_centurion", "mehrunes_dagon", "twilight_sentinel"):
        assert _flag(t), t
    for t in SPIDERS + ("bandit", "wolf", "werewolf", "dremora", "bear", "swamp_leech", "lamia"):   # 蛛類與一般生物有血
        assert not _flag(t), t


def test_the_thrall_exception_stays_with_blood():
    """血奴(血僕妮拉)是同伴、不在怪物表 → 不會被標無血肉;旗標只標在怪物資料上。"""
    import json
    comps = json.load(open("tesrpg/data/companions.json", encoding="utf-8"))
    assert "blood_thrall" in comps and "blood_thrall" not in gd.bestiary
    thrall = combat.spawn_companion(gd, "blood_thrall", RNG(1)) if hasattr(combat, "spawn_companion") else None
    if thrall is not None:
        assert not combat._bloodless(thrall, gd)


# --- 2 與毒免疫分開 -------------------------------------------------------------------------
def test_bloodless_and_poison_immunity_are_independent_in_both_directions():
    immune = {t for t in gd.bestiary if magic.element_immune(_foe(t), "poison", gd)}
    flagged = {t for t in gd.bestiary if _flag(t)}
    assert "giant_spider" in immune - flagged                           # 毒免疫但有血:毒蛛
    assert {"vampire_lord", "spriggan", "strangler_vine", "ice_wraith"} <= flagged - immune        # 無血肉但不毒免疫:吸血鬼 / 植物 / 冰魂
    assert len(immune & flagged) >= 20 and len(flagged - immune) >= 10                              # 兩邊的樣本都夠
    # 毒抗是各怪資料自己配的,旗標不連動:吸血鬼毒抗沒被改成 100
    for t in VAMPIRES:
        assert gd.bestiary[t].get("resist", {}).get("poison", 0) < 100, t


def test_players_always_have_blood_whatever_their_poison_resist():
    for race, sign in (("argonian", "warrior"), ("bosmer", "warrior"), ("redguard", "warrior"), ("imperial", "warrior")):
        c = build_character(gd, name="人", sex="male", race=race, birthsign=sign, class_id="warrior")
        stats.recompute_max_resources(c, gd, restore_full=True)
        assert not combat._bloodless(c, gd), race
        c.potion_resist = {"poison": 100}                                # 疊到毒免疫也一樣
        assert magic.element_immune(c, "poison", gd) and not combat._bloodless(c, gd), race
    assert combat.has_blood(c, gd) is True


def test_changing_poison_resist_does_not_change_blood():
    flesh = _foe("bandit")
    flesh.resist = {**(flesh.resist or {}), "poison": 100}              # 毒免疫的有血者(像毒蛛)
    assert not combat._bloodless(flesh, gd)
    ghost = _foe("ancestral_ghost")
    ghost.resist = {**(ghost.resist or {}), "poison": 0}                # 毒抗歸零的無血肉者(像吸血鬼)
    assert combat._bloodless(ghost, gd)


# --- 3 玩家吸血:無血肉吸不到 -----------------------------------------------------------------
def _fighter(weapon, ench_kind=None, magnitude=0):
    c = build_character(gd, name="吸", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    c.weapon = synth.enchant_weapon_status_id(weapon, ench_kind, magnitude, 0) if ench_kind else weapon
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.max_health = 500
    c.health = 100
    return c


def _swing(c, foe, seed=0):
    r = combat.resolve_attack(c, foe, gd, _Always(seed))
    assert r["hit"] and r["damage"] > 0, "測試前提:要命中且有傷害"
    return r


def test_a_vampiric_weapon_drinks_from_flesh_but_not_from_the_bloodless():
    for tid in ("bandit", "giant_spider", "bog_troll"):                  # 有血(含毒免疫的叢林巨蛛)→ 吸得到
        c = _fighter("steel_sword", "vampiric", 50)
        r = _swing(c, _foe(tid))
        assert r["lifesteal"] > 0 and c.health == 100 + r["lifesteal"] and not r["lifesteal_wasted"], (tid, r["lifesteal"])
    for tid in ("skeleton", "ancestral_ghost", "vampire_lord", "spriggan", "flame_atronach", "ice_wraith"):   # 無血肉 → 吸不到
        c = _fighter("steel_sword", "vampiric", 50)
        r = _swing(c, _foe(tid))
        assert r["lifesteal"] == 0 and c.health == 100 and r["lifesteal_wasted"] is True, (tid, r["lifesteal"], c.health)


def test_absorb_health_drains_the_flesh_only_and_absorb_magicka_still_works_on_everything():
    c = _fighter("steel_sword", "absorb_health", 12)
    foe = _foe("bandit", hp=1000)
    r = _swing(c, foe)
    assert c.health > 100 and foe.health < 1000 - r["damage"] + 1, (c.health, foe.health)        # 有血:扣目標、回我
    hp_before = None
    c = _fighter("steel_sword", "absorb_health", 12)
    foe = _foe("skeleton", hp=1000)
    r = _swing(c, foe)
    assert c.health == 100 and foe.health == 1000 - r["damage"] and r["lifesteal_wasted"] is True, (c.health, foe.health)
    c = _fighter("steel_sword", "absorb_magicka", 12)                    # 吸取法力不看血:白骨照吸(它不是吸血)
    c.magicka = 0
    r = _swing(c, _foe("skeleton"))
    assert c.magicka > 0 and not r["lifesteal_wasted"], c.magicka


def test_the_vampire_power_cannot_drain_the_bloodless_and_the_menu_filters_them_out():
    pool = [_foe("skeleton"), _foe("bandit"), _foe("vampire_lord"), _foe("giant_spider"), _foe("spriggan")]
    got = [e.template_id for e in powers.drain_targets(pool, gd)]
    assert got == ["bandit", "giant_spider"], got                        # 白骨 / 吸血鬼 / 植物濾掉;毒蛛有血留下
    assert powers.drain_targets([_foe("skeleton"), _foe("lich")], gd) == []
    # 防呆(別條路徑打到無血肉):不扣牠、不回血
    vamp = build_character(gd, name="吸", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    vamp.is_vampire = True
    stats.recompute_max_resources(vamp, gd, restore_full=True)
    vamp.max_health = 500
    vamp.health = 100

    class _State:
        class time:
            @staticmethod
            def absolute_hours():
                return 24 * 5
        rng = RNG(1)

    assert powers.power_id(vamp, gd) == "vampiric_drain", powers.power_id(vamp, gd)
    skel = _foe("skeleton", hp=300)
    res = powers.use(vamp, _State, gd, target=skel)
    assert skel.health == 300 and vamp.health == 100 and any("沒有血肉可汲" in m for m in res["messages"]), res
    vamp.power_last_day.clear()
    bandit = _foe("bandit", hp=300)
    res = powers.use(vamp, _State, gd, target=bandit)
    assert bandit.health == 300 - 40 and vamp.health == 140, (bandit.health, vamp.health)


def test_the_combat_log_says_why_the_weapon_drank_nothing():
    c = _fighter("steel_sword", "vampiric", 50)
    r = _swing(c, _foe("skeleton"))
    ui.console = Console(file=io.StringIO(), force_terminal=False, width=200)
    ui.combat_event(r, gd)
    out = ui.console.file.getvalue()
    assert "沒有血肉" in out and "汲不到血" in out, out
    c2 = _fighter("steel_sword", "vampiric", 50)
    r2 = _swing(c2, _foe("bandit"))
    ui.console = Console(file=io.StringIO(), force_terminal=False, width=200)
    ui.combat_event(r2, gd)
    assert "汲不到血" not in ui.console.file.getvalue()


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
