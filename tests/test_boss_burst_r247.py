"""R247 取消單擊上限,改用平衡:首領戒心(偷襲)、震傷(蓄力重擊)、偵查預覽走真正的結算。

使用者 2026-12-24:「單擊上限,通通取消。要做的該是平衡,而不是直接鎖」。
🔴 守什麼:程式裡沒有任何單擊上限;首領戒心是折扣、只折倍率超過 ×1 的部分;各種加傷不會被偷襲倍率放大(以前靠上限蓋住,
現在全靠這條);重擊總傷不變、只是分攤;預覽 = 實擲。整場強度與一擊死的機率由 sim_burst.py 守。
"""
import copy
import re
from pathlib import Path

from tesrpg import formulas, main, synth
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import combat, inventory, magic, mastery, stats
from tesrpg.ui import console as ui

gd = get_gamedata()
ROOT = Path(__file__).resolve().parents[1]
SOLO = [t for t, d in gd.bestiary.items() if d.get("solo")]
DAGON = {"mehrunes_dagon", "mehrunes_dagon_true", "mehrunes_dagon_diminished"}
OPT = {o["opt_id"]: o for n in gd.mastery if n["id"] == "blunt_100" for o in n["options"]}["concussion"]["windup"]


def _hero(cls="assassin", weapon="glass_dagger", sneak=100, **skills):
    c = build_character(gd, name="影", sex="male", race="khajiit", birthsign="shadow", class_id=cls)
    c.skills.update(sneak=sneak, blade=100, **skills)
    inventory.add_item(c, weapon, 1)
    c.weapon = weapon
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.fatigue = c.max_fatigue
    return c


def _smith(**kw):
    """已選蓄力重擊的戰錘手。"""
    c = _hero("warrior", "steel_warhammer", blunt=100, **kw)
    c.attributes.update(strength=100, endurance=100)
    assert mastery.choose(c, gd, "blunt_100", "concussion")
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.fatigue = c.max_fatigue
    return c


def _foe(tid="bandit", hp=10 ** 6, **attrs):
    f = combat.spawn_creature(gd, tid, RNG(1))
    f.health = f.max_health = hp
    for k, v in attrs.items():
        setattr(f, k, v)
    return f


def _heavy(c, foe, seed=3):
    c.active_effects.append({"kind": combat.WINDUP_KIND, "turns": combat.PERSISTENT_TURNS})
    c.fatigue = c.max_fatigue
    return combat.windup_strike(c, foe, gd, RNG(seed))


def _landed(c, make_foe, **kwargs):
    """第一個命中的種子打出來的事件(偷襲)。"""
    for seed in range(50):
        ev = combat.resolve_attack(c, make_foe(), gd, RNG(seed), sneak_attack=True, **kwargs)
        if ev["hit"]:
            return ev
    raise AssertionError("空測:50 次都沒有命中")


def _trauma(foe):
    return [e for e in foe.active_effects if e.get("element") == combat.TRAUMA_ELEMENT]


# ── 沒有上限 ───────────────────────────────────────────────
def test_no_single_hit_cap_is_left_in_the_code():
    hits = [f"{p.relative_to(ROOT)}" for p in (ROOT / "tesrpg").rglob("*.py") if re.search(r"DAMAGE_CAP_RATIO", p.read_text(encoding="utf-8"))]
    assert not hits, f"單擊上限應已全部移除:{hits}"


def test_a_strong_enough_hit_can_kill_a_boss_outright():
    ev = _landed(_hero(), lambda: _foe("vampire_lord", hp=20, armor_rating=0, resist={}))
    assert ev["defender_dead"] and ev["damage"] > 20, "打得夠重就會死,沒有隱藏的保底血量"


# ── 首領戒心 ───────────────────────────────────────────────
def test_wariness_is_for_ordinary_bosses_only():
    for tid in SOLO:
        assert combat.wariness(combat.spawn_creature(gd, tid, RNG(1)), gd) == (0.0 if tid in DAGON else formulas.SOLO_WARINESS), tid
    assert DAGON <= set(SOLO) and formulas.SOLO_WARINESS == 0.30, "使用者選的數值(另一個選項是 40%);要改先問"
    assert combat.wariness(_foe("bandit"), gd) == 0.0 and combat.wariness(_hero(), gd) == 0.0


def test_wariness_discounts_only_the_bonus_part():
    f = formulas.wary_sneak_mult
    assert abs(f(3.0, 0.30) - 2.4) < 1e-9 and f(3.0, 0.0) == 3.0
    assert f(1.0, 0.30) == 1.0 and f(0.4, 0.30) == 0.4, "潛行低或穿重甲的人,開場不會因為戒心更弱"
    grid = [f(m / 10, 0.30) for m in range(0, 60)]
    assert grid == sorted(grid) and min(g for g in grid[10:]) >= 1.0, "打得越痛還是越痛(折扣,不是上限)"


def test_reported_multiplier_is_the_one_really_used():
    c = _hero()
    on = {tid: _landed(c, lambda: _foe(tid, armor_rating=0, resist={}, agility=1)) for tid in ("bandit", "vampire_lord", "mehrunes_dagon")}
    full, wary = on["bandit"]["sneak"], on["vampire_lord"]["sneak"]
    assert abs(wary - (1 + (full - 1) * (1 - formulas.SOLO_WARINESS))) < 1e-9 and on["mehrunes_dagon"]["sneak"] == full
    assert abs(on["vampire_lord"]["damage"] / on["bandit"]["damage"] - wary / full) < 0.03


# ── 加傷不被偷襲倍率放大(以前靠上限蓋住)─────────────────────
def _add_ons():
    """每一種加在武器傷害之外的來源:(名稱, 作用在角色 / 目標上的函式, 額外參數)。"""
    fire = synth.enchant_weapon_id("glass_dagger", "fire", 24)

    def enchanted(c, _f):
        inventory.add_item(c, fire, 1)
        c.weapon = fire

    def offhand(c, _f):
        inventory.add_item(c, "steel_dagger", 1)
        assert inventory.equip_offhand(c, gd, "steel_dagger")
    return [("火焰附魔", enchanted, {}), ("副手補刀", offhand, {}),
            ("兵刃灌注", lambda c, f: c.active_effects.append({"kind": "weapon_imbue", "element": "fire", "magnitude": 30, "turns": 5}), {}),
            ("共鳴", lambda c, f: c.active_effects.append({"kind": "resonance", "element": "fire", "magnitude": 30, "turns": 5}), {}),
            ("自身增傷", lambda c, f: c.active_effects.append({"kind": "berserk_buff", "magnitude": 0.40, "turns": 5}), {}),
            ("里程碑威力", lambda c, f: mastery.choose(c, gd, "blade_75", next(o["opt_id"] for n in gd.mastery if n["id"] == "blade_75"
                                                                          for o in n["options"] if o.get("power"))), {}),
            ("看破", lambda c, f: (mastery.choose(c, gd, "blade_100", "precision"), f.active_effects.append({"kind": "stagger", "turns": 5})), {}),
            ("瞄準", lambda c, f: None, {"aimed": True})]


def test_bonuses_are_never_multiplied_by_sneak():
    def extra(setup, kwargs, sneak):
        out = []
        for on in (False, True):
            total = 0
            for seed in range(10):
                c, f = _hero(), _foe("vampire_lord", armor_rating=0, resist={}, agility=1)
                if on:
                    setup(c, f)
                total += combat.resolve_attack(c, f, gd, RNG(seed), sneak_attack=sneak, **(kwargs if on else {}))["damage"]
            out.append(total / 10)
        return out[1] - out[0]
    checked = 0
    for name, setup, kwargs in _add_ons():
        try:
            plain = extra(setup, kwargs, False)
        except StopIteration:      # 這一階沒有純威力選項 → 換資料時不必改測試
            continue
        assert plain > 1, f"{name}:空測,加傷沒有作用"
        assert abs(extra(setup, kwargs, True) - plain) <= max(1.5, plain * 0.12), f"{name}:被偷襲倍率放大了"
        checked += 1
    assert checked >= 7, checked


# ── 預覽 = 實擲 ────────────────────────────────────────────
def test_scouting_preview_covers_every_real_hit_with_every_bonus_on():
    c = _hero()
    vid = synth.enchant_weapon_id("glass_dagger", "fire", 24)
    inventory.add_item(c, vid, 2)
    c.weapon = vid
    inventory.equip_offhand(c, gd, vid)
    c.attributes["luck"], c.potion_attr_bonus, c.potion_skill_bonus = 90, {"strength": 15}, {"sneak": 15}
    mastery.choose(c, gd, "blade_100", "precision")
    c.active_effects += [{"kind": "weapon_imbue", "element": "frost", "magnitude": 12, "turns": 5}, {"kind": "berserk_buff", "magnitude": 0.2, "turns": 5}]
    for tid in ("vampire_lord", "bandit", "mehrunes_dagon"):
        foe = combat.spawn_creature(gd, tid, RNG(1))
        foe.active_effects.append({"kind": "stagger", "turns": 5})
        low, mid, high = combat.sneak_damage_range(c, gd, foe)
        real = [ev["damage"] for ev in (combat.resolve_attack(copy.deepcopy(c), copy.deepcopy(foe), gd, RNG(s), sneak_attack=True) for s in range(150)) if ev["hit"]]
        assert low <= min(real) and max(real) <= high and low < mid < high, (tid, low, mid, high, min(real), max(real))
        assert abs(sum(real) / len(real) - mid) <= mid * 0.04, "中位估計要貼近實際平均"
        assert min(real) - low <= mid * 0.04 and high - max(real) <= mid * 0.04, "上下界要貼著實際範圍,不能只是夠寬"
        assert combat.estimate_sneak_damage(c, gd, foe) == mid


def test_preview_dice_land_the_hit_and_nothing_else():
    dice = combat._FixedRoll(0.25)
    assert [dice.chance(0.01), dice.chance(0.99), dice.chance(0.99)] == [True, False, False], "只有命中必過,附帶效果都不觸發"
    assert abs(dice.roll(0.8, 1.2) - 0.9) < 1e-9


def test_preview_leaves_no_trace():
    c, foe = _hero(), _foe("vampire_lord", hp=300)
    c.active_effects.append({"kind": "resonance", "element": "fire", "magnitude": 30, "turns": 2})   # 單次用後移除的狀態
    before = (copy.deepcopy(c.to_dict()), foe.health, copy.deepcopy(foe.active_effects))
    combat.sneak_damage_range(c, gd, foe)
    assert (c.to_dict(), foe.health, foe.active_effects) == before


def test_scouting_verdict_tells_maybe_from_certain():
    c = _hero(scout=100)
    low, _, high = combat.sneak_damage_range(c, gd, _foe("bandit"))
    said, original = [], ui.message
    ui.message = lambda text, *a, **k: said.append(text)
    try:
        foes = [_foe("bandit", hp=hp) for hp in (low, high, high + 1)]
        main._scout_report(GameState(player=c, rng=RNG(1), time=GameTime()), gd, foes)
    finally:
        ui.message = original
    text = "\n".join(said)
    assert text.count("→ 可一擊斃命") == 1 and text.count("→ 有機會一擊斃命") == 1 and text.count("→ 重傷但秒不掉") == 1, text


# ── 震傷 ─────────────────────────────────────────────────
def test_heavy_strike_total_is_unchanged_but_spread():
    assert OPT["factor"] == 1.5 and OPT["factor"] + OPT["trauma"] == 2.5, "總共 250%(使用者選的倍率)"
    c, foe = _smith(), _foe(armor_rating=0, resist={})
    swing = combat.resolve_attack(_smith(), _foe(armor_rating=0, resist={}), gd, RNG(3))["damage"]      # 同一顆骰子的普通一擊
    ev = _heavy(c, foe)
    assert abs(ev["damage"] - swing * OPT["factor"]) <= 1.5 and abs(ev["trauma"] - swing * OPT["trauma"]) <= 1.5
    pulses = []
    for _ in range(4):
        hp = foe.health
        magic.tick_effects(foe, gd)
        pulses.append(hp - foe.health)
    assert pulses[2:] == [0, 0] and abs(pulses[0] - pulses[1]) <= 1 and abs(sum(pulses) - ev["trauma"]) <= 2, pulses
    assert len([p for p in pulses if p]) == OPT["trauma_turns"]


def test_trauma_follows_the_data():
    """份量與回合數都來自里程碑資料:換成 150% + 60% 分 3 回合,結算就照那樣。"""
    original = combat.windup_spec
    combat.windup_spec = lambda p, g: {**spec, "trauma": 0.6, "trauma_turns": 3} if (spec := original(p, g)) else {}
    try:
        foe = _foe(armor_rating=0, resist={})
        ev = _heavy(_smith(), foe)
    finally:
        combat.windup_spec = original
    assert abs(ev["trauma"] - ev["weapon_damage"] / OPT["factor"] * 0.6) <= 1 and _trauma(foe)[0]["turns"] == 3


def test_trauma_needs_a_hit_and_a_living_target():
    c = _smith()
    for seed in range(400):
        foe = _foe()
        ev = _heavy(c, foe, seed)
        if not ev["hit"]:
            assert not _trauma(foe) and "trauma" not in ev and ev["weapon_damage"] == 0
            break
    else:
        raise AssertionError("空測:400 次都沒有落空")
    weak = _foe(hp=1)
    assert _heavy(c, weak)["defender_dead"] and not _trauma(weak)


def test_trauma_respects_armor_once_and_is_not_bleeding_or_poison():
    """用實際打進去的傷害換算:護甲、物抗只算一次。骷髏、傀儡、毒免疫的怪同樣有效,而且不會變成割喉要的「流血」。"""
    soft, hard = _foe(armor_rating=0, resist={}), _foe(armor_rating=0, resist={"physical": 50, "magic": 50, "poison": 100})
    a, b = _heavy(_smith(), soft), _heavy(_smith(), hard)
    assert abs(b["trauma"] / a["trauma"] - 0.5) < 0.03 and abs(b["damage"] / a["damage"] - 0.5) < 0.03
    hp = hard.health
    magic.tick_effects(hard, gd)
    assert abs((hp - hard.health) * OPT["trauma_turns"] - b["trauma"]) <= 2, "發作時不再吃一次抗性"
    assert not magic.has_bleed(hard)
    skeleton = combat.spawn_creature(gd, "skeleton", RNG(1))
    skeleton.health = skeleton.max_health = 10 ** 6
    assert _heavy(_smith(), skeleton)["trauma"] > 0


def test_enchantment_is_not_amplified_by_the_heavy_strike():
    vid = synth.enchant_weapon_id("steel_warhammer", "fire", 40)

    def strike(enchanted):
        c = _smith()
        if enchanted:
            inventory.add_item(c, vid, 1)
            c.weapon = vid
        return _heavy(c, _foe(armor_rating=0, resist={}))
    plain, burning = strike(False), strike(True)
    assert abs(burning["damage"] - plain["damage"] - 40) <= 1 and burning["trauma"] == plain["trauma"]


def test_recoil_is_paid_on_the_whole_blow():
    """沉勁揮擊的反作用力照總傷害付:傷害分攤了,代價沒有打折。"""
    def lost(recoil):
        c = _smith()
        if recoil:
            assert mastery.choose(c, gd, "blunt_50", "heavy_swing")
        ratio = mastery.weapon_mod(c, gd, "blunt").get("recoil", 0.0)
        c.health = c.max_health = 10 ** 6
        ev = _heavy(c, _foe(armor_rating=0, resist={}))
        return 10 ** 6 - c.health, (ev["damage"] + ev["trauma"]) * ratio
    hurt = _smith()
    assert mastery.choose(hurt, gd, "blunt_50", "heavy_swing")
    hurt.health = 1
    assert _heavy(hurt, _foe())["trauma"] > 0 and hurt.health == 1, "反作用力不致死,也不會倒過來補血"
    assert lost(False) == (0, 0.0)
    paid, due = lost(True)
    assert due > 5 and abs(paid - due) <= 2, (paid, due)


def _reflector():
    return next(t for t, d in gd.bestiary.items() if d.get("reflect"))


def test_a_player_killed_by_reflection_stays_dead():
    """審查抓到:反傷先把玩家打到 0,震傷的反作用力再用「至少留 1 點」把他救活。"""
    c = _smith()
    assert mastery.choose(c, gd, "blunt_50", "heavy_swing")
    c.health = 3
    ev = _heavy(c, _foe(_reflector()))
    assert ev["hit"] and ev["trauma"] > 0 and c.health == 0


def test_reflection_also_answers_the_whole_blow():
    """審查抓到:反傷只算當下 150% → 蓄力重擊對會反傷的敵人便宜了四成。分攤傷害不等於代價打折。"""
    def paid(strike):
        c = _smith()
        c.health = c.max_health = 10 ** 6
        assert strike(c, _foe(_reflector(), armor_rating=0, resist={}))["hit"]
        return 10 ** 6 - c.health
    plain = paid(lambda c, f: combat.resolve_attack(c, f, gd, RNG(3)))
    assert plain > 5 and abs(paid(_heavy) - plain * (OPT["factor"] + OPT["trauma"])) <= 2
    c, dying = _smith(), _foe(_reflector(), hp=1, armor_rating=0, resist={})
    c.health = c.max_health = 10 ** 6
    _heavy(c, dying)
    assert abs((10 ** 6 - c.health) - plain * OPT["factor"]) <= 2, "當下就打死 → 沒有震傷,也不補算"


def test_trauma_kill_is_the_players_own_kill():
    """審查抓到:震傷收掉的敵人不給「親手擊殺」的回報(運動 100 殺勢回體、輕甲 100 氣勢)。毒或火自己燒死的不算,維持原狀。"""
    opt = next(o["opt_id"] for n in gd.mastery if n["id"] == "athletics_100" for o in n["options"] if "on_kill" in str(o) or "kill" in str(o.get("kind", "")))
    c = _smith(athletics=100)
    assert mastery.choose(c, gd, "athletics_100", opt)
    stats.recompute_max_resources(c, gd)

    momentum, original = [], combat.momentum_on_kill
    combat.momentum_on_kill = lambda player, foe, gamedata: momentum.append(foe)

    def gained(element, hp=5, turns=2):
        c.fatigue = 50
        foe = _foe(hp=hp)
        foe.active_effects.append({"kind": "dot", "element": element, "magnitude": 20, "turns": turns})
        assert combat.tick_foe(c, foe, gd)
        return round(c.fatigue - 50, 3)
    try:
        reward = round(mastery.fatigue_on_kill(c, gd) * c.max_fatigue, 3)
        assert gained(combat.TRAUMA_ELEMENT) == gained(combat.TRAUMA_ELEMENT, turns=1) == reward > 0, "最後一次發作收掉的也算"
        assert len(momentum) == 2
        assert gained("poison") == 0 and gained(combat.TRAUMA_ELEMENT, hp=500) == 0 and len(momentum) == 2, "沒死、或死於毒 → 沒有"
    finally:
        combat.momentum_on_kill = original


def test_buttons_show_both_halves_of_the_blow():
    """網頁按鈕上直接可見的短字(不是滑鼠提示)也要寫出震傷,免得看起來像被砍成 150%。"""
    c, foe = _smith(), _foe()
    seen, original = [], main._grouped_combat_menu
    main._grouped_combat_menu = lambda opts: seen.append({o[0]: o[2] if len(o) > 2 else {} for o in opts}) or "flee"
    try:
        for raised in (False, True):
            if raised:
                combat.windup_raise(c, gd)
            main._choose_combat_action(GameState(player=c, rng=RNG(1), time=GameTime()), gd, [foe], [])
    finally:
        main._grouped_combat_menu = original
    for meta in (seen[0]["windup"], seen[1]["attack"]):
        text = "".join(chip["text"] for chip in meta["chips"])
        assert "150%" in text and "震傷100%" in text and len(text) <= 30, text


def test_card_and_log_name_the_trauma():
    foe = _foe()
    ev = _heavy(_smith(), foe)
    assert "震傷2" in ui._status_tags(foe) and {"s": "震傷2", "good": False} in ui._status_tags_list(foe)
    said, original = [], ui.console.print
    ui.console.print = lambda *a, **k: said.append(" ".join(map(str, a)))
    try:
        ui.combat_event(ev, gd)
    finally:
        ui.console.print = original
    assert any("震傷" in t and str(ev["trauma"]) in t for t in said), said
    assert any("震傷發作" in m for m in magic.tick_effects(foe, gd))
    poisoned = _foe()
    poisoned.active_effects.append({"kind": "dot", "element": "poison", "magnitude": 3, "turns": 2})
    assert ui._status_tags(poisoned) == "蝕2", "其他持續傷害的標籤不變"
    assert not any("震傷" in m for m in magic.tick_effects(poisoned, gd))


def test_dying_of_trauma_counts_as_the_players_kill():
    c, foe = _smith(), _foe(hp=10 ** 6)
    ev = _heavy(copy.deepcopy(c), copy.deepcopy(foe))
    foe.health = foe.max_health = ev["damage"] + 1                      # 當下剩一點血,回合末死於震傷
    script = iter([{"type": "windup"}, {"type": "attack", "target": foe}])
    originals = main._choose_combat_action, combat.choose_enemy_attack
    main._choose_combat_action = lambda *a, **k: next(script)
    st = GameState(player=c, rng=RNG(3), time=GameTime())
    real, combat.resolve_attack = combat.resolve_attack, lambda a, d, g, rng, *x, **k: real(a, d, g, RNG(3) if a is c else rng, *x, **k)
    try:
        assert main.run_battle(st, gd, [foe], alerted=True) == "victory"
    finally:
        main._choose_combat_action, combat.choose_enemy_attack = originals
        combat.resolve_attack = real
    assert c.kill_counts.get("bandit") == 1


# ── 守衛 sim_burst:判定是純函式,用合成表驗 ───────────────────────
def _table():
    import sim_burst as B
    out = {("oneshot", w, p): v for (w, p), v in B.ACCEPTED_ONESHOT.items()}
    out.update({("wall", w, x): v for (w, x), v in B.ACCEPTED_WALL.items()})
    out.update({("health", w, p): 80.0 for w in B.BURST for p in B.PREPS})
    out.update({("early", w, s): 0.0 for w in ("刺客", "弓手") for s in B.STAGES})
    return B, out


def test_guard_is_quiet_at_the_accepted_numbers_and_loud_past_them():
    B, base = _table()
    assert B.judge(base) == []
    for key, jump, word in ((("early", "刺客", 80), B.EARLY_MAX + 1, "前中期秒殺"),
                            (("oneshot", "弓手", "藥水"), B.ACCEPTED_ONESHOT[("弓手", "藥水")] + B.ONESHOT_SLACK + 1, "爆發過頭"),
                            (("health", "刺客", "平常"), 80 + B.EDGE + 1, "整場過強"),
                            (("wall", "弓手", "真身"), B.ACCEPTED_WALL[("弓手", "真身")] + B.WALL_SLACK + 1, "破牆線")):
        flags = B.judge({**base, key: jump})
        assert len(flags) == 1 and word in flags[0] and flags[0].startswith("⚠"), (key, flags)
        assert B.judge({**base, key: jump - 1.5}) == [], key


def test_guard_fixtures_are_what_they_claim():
    B, _ = _table()
    assert len(B.BOSSES) == len(SOLO) - len(DAGON)
    early, late = B.staged("刺客", 80), B.maxed("刺客")
    assert early.base_skill("sneak") == 80 < late.base_skill("sneak") == 100 and max(early.attributes.values()) <= 75
    assert not [k for k in early.mastery_choices if k.endswith("_100")] and not early.factions
    for c in (early, late):     # 審查抓到:原本的「頂裝」漏算材質、附魔與公會階級,把機率低估了一半
        w = gd.item(c.weapon)
        assert w["enchant"]["magnitude"] == B.TOP_FIRE and w["damage"] == gd.weapons["daedric_dagger"]["damage"] and c.offhand == c.weapon
        assert list(c.weapon_temper.values()) == [B.TOP_TEMPER] and c.potion_skill_bonus["sneak"] >= 13
    assert late.attributes["strength"] == 100 and late.factions["dark_brotherhood"] == 6 and late.potion_skill_bonus["sneak"] == B.TOP_POTION
    plain, dosed = (B.SB.BUILDS[B.register("弓手", p)]() for p in B.PREPS)
    assert dosed.skill("sneak") - plain.skill("sneak") == B.POTION


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_boss_burst_r247 OK")
