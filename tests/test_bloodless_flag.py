"""無血肉 = bestiary 的 `bloodless` 旗標,與毒免疫分開;玩家吸血也受這道閘(2026-12-11,使用者「無血肉跟毒免疫是分開的」→「做,玩家吸血也加閘」)。

緣起:`combat._bloodless` 原本直接讀毒抗(毒抗 100 = 無血肉),資料裡已經對不上:蛛類 3 隻只有叢林巨蛛毒免疫、植物 5 隻只有遠古樹靈、
吸血鬼系毒抗 50~75;對玩家會把阿爾貢人(毒抗 100)誤判成沒血肉(怪物天生吸血那一輪還得加「玩家例外」補洞)。改成資料明確標旗標。

分類(使用者逐項過目):
  - 無血肉(49 隻):白骨 / 幽魂 / 構造體 / 元素體 / 魔神 / 哨衛 / 不死屍體(原本毒免疫的 29 隻,去掉叢林巨蛛)+ 植物(樹靈、絞殺藤蔓、糖晶藤、枯萎的林母)
    + 吸血鬼系 7 隻(新血、貴族、宗主、血族夜刃 / 夜爵 / 血主級、莫拉格血裔領主;使用者「吸血鬼系改無血肉」)+ 冰魂 / 恐懼幽靈(幽魂類)。
    所有 `undead` / `mindless` 的怪都在內。
    **續(使用者「治療精靈、魔靈伴、各完全體大法師、噬夢者、亞波克里法求知者、瘋癲化身、言靈所噬的術士、玩家 也要分類」,逐隻看描述後裁示)再收 6 隻**:
    召喚來的靈體 2(魔靈伴〔靈狼〕、治療精靈〔輝光〕)、魔神的造物 / 化身 3(亞波克里法求知者〔墨與書頁〕、噬夢者〔夢霧〕、瘋癲化身〔幻光〕)、
    被言靈啃噬殆盡的軀殼 1(言靈所噬的術士)。
    **續二(2026-12-11,使用者「E 方案,總 6,魔抗 60」)新增 1 隻**:織魂大法師的爪牙「魂縛甲士」(以活人靈魂為梭縫進的空甲 → 無血肉)。
    **五位大法師(織魂 / 焚心 / 絕霜 / 轟雷 / 元素)仍是有血肉的人**(使用者裁示):名稱改只用稱號、描述不再寫成非血肉 / 吸收元素,
    守衛在 `test_arcane_trials`。
  - 有血:蛛類(叢林巨蛛毒免疫但有血)、狼人系、人形、動物、有肉身的戴德拉(魔人 / 魔蜥…);血奴(血僕妮拉)是同伴、不在怪物表,旗標只標在怪物資料上 → 自動有血。
  - 玩家(`combat._bloodless` 的玩家分支,**看身體、不看毒抗**):已轉化的吸血鬼(`is_vampire`)= 不死 = 無血肉,與吸血鬼系怪物同一條標準;
    吸血熱潛伏期(尚未轉化的活人,同血奴)、狼人 / 獸形、其餘種族(含毒抗 100 的阿爾貢人)有血。
  - 毒抗 / 毒免疫**一概不動**(R139 毒抗由各怪資料自己配,與無血肉無關):吸血鬼與植物無血肉卻只是毒抗、叢林巨蛛有血卻毒免疫。
受影響的機制:割喉 / 匕首偷襲流血(R242)、怪物天生吸血(`attack.lifesteal`)、**怪物 on_hit 撕裂傷**(`combat._on_hit_nullified` ③:無血肉的防守方掛不上,
含已轉化的吸血鬼玩家)、**玩家吸血**:武器吸血附魔(vampiric)、吸取生命附魔(absorb_health)、吸血鬼玩家的汲血擁抱(`vampiric_drain`,戰鬥選單只列有血的目標)
—— 對無血肉者都吸不到血。吸取法力 / 體力不受影響。
"""
import io

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=False, width=200)
from tesrpg import formulas, synth
from tesrpg.creation import build_character
import tesrpg.main as main
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import combat, magic, powers, stats

gd = get_gamedata()
VAMPIRES = ("vampire_fledgling", "vampire_lord", "vampire_patriarch", "coven_enforcer", "coven_avenger", "coven_patriarch", "molag_bloodlord")
PLANTS = ("spriggan", "spriggan_matriarch", "strangler_vine", "sugar_vine", "blighted_matron")
SPIDERS = ("giant_spider", "frostbite_spider", "mephala_webspinner")
SPIRITS = ("summoned_familiar", "summoned_healer")                                               # 召喚來的靈體
DAEDRIC_SERVANTS = ("apocrypha_seeker", "dream_devourer", "madness_avatar")                       # 魔神的造物 / 化身
ARCHMAGES = ("arch_mystic", "fire_archmage", "frost_archmage", "shock_archmage", "fused_archmage")   # 五位大法師:有血肉的人(使用者裁示)
HUSK = "wish_eaten_sorcerer"                                                                      # 被言靈啃噬殆盡的軀殼
SOULBOUND = ("soul_bound_armor",)                                                                 # 織魂大法師的爪牙:以活人靈魂為梭縫進的空甲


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
    assert len(flagged) == 49, len(flagged)
    assert all(_flag(t) for t in VAMPIRES), [t for t in VAMPIRES if not _flag(t)]                 # 吸血鬼系 7 隻
    assert all(_flag(t) for t in PLANTS), [t for t in PLANTS if not _flag(t)]                     # 植物 5 隻
    assert _flag("ice_wraith") and _flag("summoned_terror")                                       # 幽魂類
    for group in (SPIRITS, DAEDRIC_SERVANTS, (HUSK,), SOULBOUND):                                 # 續:逐隻看描述後裁示收進的 6 隻 + 織魂的空甲爪牙
        assert all(_flag(t) for t in group), [t for t in group if not _flag(t)]
    assert not any(_flag(t) for t in ARCHMAGES), [t for t in ARCHMAGES if _flag(t)]               # 五位大法師仍有血肉
    assert not _flag("summoned_dremora")                              # 有肉身的召喚魔人(戴德拉)不在此列,照有血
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


def test_players_have_blood_whatever_their_poison_resist():
    for race, sign in (("argonian", "warrior"), ("bosmer", "warrior"), ("redguard", "warrior"), ("imperial", "warrior")):
        c = build_character(gd, name="人", sex="male", race=race, birthsign=sign, class_id="warrior")
        stats.recompute_max_resources(c, gd, restore_full=True)
        assert not combat._bloodless(c, gd), race
        c.potion_resist = {"poison": 100}                                # 疊到毒免疫也一樣
        assert magic.element_immune(c, "poison", gd) and not combat._bloodless(c, gd), race
    assert combat.has_blood(c, gd) is True


def _person(vampire=False, race="imperial", origin=None):
    c = build_character(gd, name="人", sex="male", race=race, birthsign="warrior", class_id="warrior", origin_id=origin)
    if vampire:
        c.is_vampire = True
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.health = c.max_health = 10 ** 6
    return c


def test_only_a_transformed_vampire_player_is_bloodless():
    """玩家看身體(使用者「玩家也要分類」):已轉化的吸血鬼 = 不死 = 無血肉;潛伏期 / 狼人 / 獸形 / 任何種族 = 有血。"""
    for race in gd.races:                                                # 每個種族預設都有血
        assert combat.has_blood(_person(race=race), gd), race
    v = _person(vampire=True)
    assert combat._bloodless(v, gd) and not combat.has_blood(v, gd)
    v.is_vampire = False                                                 # 治好了 → 又有血
    assert combat.has_blood(v, gd)
    inc = _person()
    inc.vampire_infected_day = 3                                         # 染吸血熱、潛伏期還沒轉化:尚未轉化的活人(同血奴)
    assert not inc.is_vampire and combat.has_blood(inc, gd)
    wolf = _person()
    wolf.is_werewolf = True
    assert combat.has_blood(wolf, gd)                                    # 狼人是活的
    wolf.beast_form = True
    assert combat.has_blood(wolf, gd)                                    # 獸形也是
    nightborn = _person(origin="nightborn")                              # 開局即吸血鬼(夜之裔)
    assert nightborn.is_vampire and combat._bloodless(nightborn, gd)
    blooded = _person(origin="beast_blooded")                            # 開局即狼人(獸血之裔)
    assert blooded.is_werewolf and combat.has_blood(blooded, gd)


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


class _Stop(Exception):
    pass


def _drain_menu(enemies):
    """吸血鬼玩家在戰鬥選單選「汲血擁抱」(走真實入口 `main._choose_combat_action`,只把 ui.menu / ui.message 換成記錄器):
    回 (行動結果, 提示訊息, 目標選單〔title, keys〕)。行動選單第一次選 power、被退回後第二次就停(免得無限迴圈);目標選單一出現就停。"""
    vamp = build_character(gd, name="吸", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    vamp.is_vampire = True
    stats.recompute_max_resources(vamp, gd, restore_full=True)
    st = GameState(player=vamp, rng=RNG(3), time=GameTime())
    assert powers.power_id(vamp, gd) == "vampiric_drain" and powers.usable_in(vamp, st, gd, "combat"), "前提:汲血擁抱可用"
    seen, msgs, n = [], [], {"power": 0}

    def fake_menu(title, opts, *a, **k):
        keys = [o[0] if isinstance(o, (tuple, list)) else o for o in opts]
        seen.append((title, keys))
        if "power" in keys:
            n["power"] += 1
            if n["power"] > 1:
                raise _Stop("退回行動選單")
            return "power"
        raise _Stop("目標選單已出現")

    real_menu, real_msg = ui.menu, ui.message
    ui.menu = fake_menu
    ui.message = lambda text, *a, **k: msgs.append(text)
    try:
        res = main._choose_combat_action(st, gd, enemies, [])
    except _Stop as e:
        res = str(e)
    finally:
        ui.menu, ui.message = real_menu, real_msg
    return res, msgs, [(t, k) for t, k in seen if "power" not in k]


def _corpse(tid):
    f = combat.spawn_creature(gd, tid, RNG(1))
    f.health = 0                                                         # 屍體仍留在敵人清單裡(戰鬥中死去的敵人不會自清單移除)
    return f


def test_the_drain_menu_skips_corpses_and_says_so_when_nothing_can_be_drained():
    """對抗審查 F2 / F3(2026-12-11):目標池原本只濾無血肉、沒濾已死 —— 「只剩無血肉的活敵 + 已死的有血敵」時清單非空、跳過「沒有可汲血的敵人」
    提示,目標選單卻變成只剩「返回」的空選單。接線本身(選單過濾 / 提示)原本一個測試都沒有:拿掉過濾、拿掉提示的變異都全綠。"""
    hint = "場上沒有可汲血的敵人"
    for label, enemies in (("只有白骨", [_foe("skeleton")]),
                           ("白骨活著 + 狼的屍體(F2)", [_foe("skeleton"), _corpse("wolf")]),
                           ("全是屍體 + 白骨", [_corpse("wolf"), _corpse("bandit"), _foe("skeleton")])):
        res, msgs, menus = _drain_menu(enemies)
        assert res == "退回行動選單" and any(hint in m for m in msgs) and menus == [], (label, res, msgs, menus)
    skel, w1, w2 = _foe("skeleton"), _foe("wolf"), _foe("wolf")          # 白骨 + 兩隻活狼:選單只列兩隻狼(不列白骨),沒有「沒有可汲血」提示
    res, msgs, menus = _drain_menu([skel, w1, w2])
    assert res == "目標選單已出現" and not msgs and menus == [("攻擊哪個目標?", ["0", "1"])], (res, msgs, menus)
    wolf, dead = _foe("wolf"), _corpse("wolf")                           # 只剩一隻活的有血敵(旁邊有白骨 + 屍體)→ 自動選牠,不跳選單
    res, msgs, menus = _drain_menu([_foe("skeleton"), dead, wolf])
    assert isinstance(res, dict) and res["type"] == "power" and res["target"] is wolf and not msgs and menus == [], (res, msgs, menus)


class _DrainState:
    class time:
        @staticmethod
        def absolute_hours():
            return 24 * 5
    rng = RNG(1)


def test_the_vampire_power_drains_no_more_than_the_target_has_left():
    """汲血擁抱的回血夾在目標剩餘血量內(撕咬一個只剩 5 血的人,最多汲 5,不是 40);2026-12-11 對抗審查:拿掉這個夾限的變異曾全綠。"""
    vamp = build_character(gd, name="吸", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    vamp.is_vampire = True
    stats.recompute_max_resources(vamp, gd, restore_full=True)
    vamp.max_health = 500
    vamp.health = 100
    bandit = _foe("bandit", hp=5)
    res = powers.use(vamp, _DrainState, gd, target=bandit)
    assert bandit.health == 0 and vamp.health == 105 and any("汲取了 5 點生命" in m for m in res["messages"]), (bandit.health, vamp.health, res)


def test_a_player_killed_by_a_reflecting_monster_is_not_healed_back_to_life():
    """對抗審查 F1 同型(2026-12-11):怪物反傷(R117 `reflect`)可致死;打死玩家後,武器吸血 / 吸取生命不得把死者補活。
    資料裡唯一的反傷怪(秩序騎士)是無血肉 → 真實遊戲碰不到(吸不到血),所以用一隻合成的「有血肉、會反傷」的怪來守這條不變式,免得日後新增有血肉的反傷怪才爆。"""
    gd.bestiary["_reflect_flesh_probe"] = dict(gd.bestiary["bandit"], reflect=5.0)
    try:
        for kind, mag in (("vampiric", 50), ("absorb_health", 12)):
            c = _fighter("steel_sword", kind, mag)
            c.health = 1                                                 # 進場 1 血:反傷必致死
            foe = _foe("_reflect_flesh_probe", hp=10 ** 6)
            assert not combat._bloodless(foe, gd), "前提:有血肉(否則吸血本來就不觸發)"
            r = combat.resolve_attack(c, foe, gd, _Always(0))
            assert r["hit"] and r["damage"] > 0, (kind, r["hit"], r["damage"])
            assert c.health == 0 and not combat.is_alive(c) and r["lifesteal"] == 0, (kind, c.health, r["lifesteal"])
    finally:
        del gd.bestiary["_reflect_flesh_probe"]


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


# --- 4 撕裂傷(流血)要有血才流:怪物 on_hit 打到無血肉的防守方掛不上 ------------------------------------
def _bleed_atk(foe, element="bleed"):
    """拿這隻怪自己的第一招(帶技能欄位等)換上必中的 DoT on_hit —— 只改「附帶什麼狀態」,其餘維持真實招式。"""
    atk = dict((foe.attacks or [foe.attack])[0])
    atk["on_hit"] = {"status": "dot", "element": element, "magnitude": 3, "turns": 3, "chance": 1.0}
    atk.pop("element", None)
    atk.pop("lifesteal", None)
    return atk


def _dot_of(who, element):
    return any(e.get("kind") == "dot" and e.get("element") == element and e.get("turns", 0) > 0 for e in who.active_effects)


def test_a_bleeding_hit_makes_the_living_bleed_but_not_a_transformed_vampire_player():
    foe = _foe("bear")
    living = _person()
    r = combat.resolve_attack(foe, living, gd, _Always(0), attack=_bleed_atk(foe))
    assert r["hit"] and _dot_of(living, "bleed") and r["status_applied"] == "bleed", (living.active_effects, r["status_applied"])
    vamp = _person(vampire=True)
    r = combat.resolve_attack(foe, vamp, gd, _Always(0), attack=_bleed_atk(foe))
    assert r["hit"] and not _dot_of(vamp, "bleed") and not r["status_applied"], (vamp.active_effects, r["status_applied"])
    # 閘只管流血:同一隻吸血鬼玩家照樣中毒 / 其他 DoT
    vamp2 = _person(vampire=True)
    r = combat.resolve_attack(foe, vamp2, gd, _Always(0), attack=_bleed_atk(foe, "poison"))
    assert r["hit"] and _dot_of(vamp2, "poison"), vamp2.active_effects


def test_every_real_bleeding_monster_attack_is_nullified_for_the_vampire_and_lands_on_the_living():
    import sys
    sys.path.insert(0, "tests")
    import _bestiary_attacks as ba
    seen = set()
    for tid, where, atk in ba.all_attacks(gd):
        if (atk.get("on_hit") or {}).get("element") != "bleed":
            continue
        seen.add(tid)
        foe = _foe(tid)
        living, vamp = _person(), _person(vampire=True)
        real = ba.live(foe, where)
        r1 = combat.resolve_attack(foe, living, gd, _Always(0), attack=real)
        r2 = combat.resolve_attack(foe, vamp, gd, _Always(0), attack=real)
        assert r1["hit"] and _dot_of(living, "bleed"), (tid, atk["name"])
        assert r2["hit"] and not _dot_of(vamp, "bleed"), (tid, atk["name"])
    assert {"bear", "swamp_crocodile", "blade_agent", "mercenary_tracker"} <= seen, seen


def test_a_summons_bleeding_hit_does_not_bleed_a_bloodless_enemy():
    """召喚物攻擊敵人會施加自身 on_hit(R105):流血對有血的敵人照掛、對無血肉的敵人不掛(同一道閘,不只玩家)。"""
    wolf = _foe("wolf")
    wolf.summon_turns = 3
    for tid, expect in (("bandit", True), ("skeleton", False), ("dream_devourer", False), ("fire_archmage", True), ("giant_spider", True)):
        target = _foe(tid)
        r = combat.resolve_attack(wolf, target, gd, _Always(0), attack=_bleed_atk(wolf))
        assert r["hit"] and _dot_of(target, "bleed") is expect, (tid, target.active_effects)


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
