"""R134 BOSS 召喚爪牙:summon 譜 schema + try_boss_summon 單一決策點 + 殺王潰散 +
勝利結算三重排除(戰利品/擒魂/擊殺計數·使用者定案)+ 死靈 token 排除。"""

import io

from rich.console import Console

import tesrpg.ui.console as ui

ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

_TGT_PICK = {"mode": "last"}   # "last"=優先打爪牙(append 在後)· "first"=只打 boss


def _menu(title, options, allow_back=False):
    keys = [k for k, _ in options]
    if "你的回合" in title:
        return "attack"
    if "攻擊哪個目標" in title:
        return keys[-1] if _TGT_PICK["mode"] == "last" else keys[0]
    return keys[0]


ui.menu = _menu

import tesrpg.main as main                            # noqa: E402
from tesrpg.creation import build_character            # noqa: E402
from tesrpg.gamedata import get_gamedata                # noqa: E402
from tesrpg.rng import RNG                               # noqa: E402
from tesrpg.state import GameState, GameTime              # noqa: E402
from tesrpg.systems import combat, inventory, mastery, stats   # noqa: E402

gd = get_gamedata()


# ---------- schema lint ----------
def test_summon_spec_schema():
    """summon 譜:爪牙存在且非 solo;召主是 solo 高危王;wave/cap/cooldown 合法;d4 早期王不配;
    R135 隨機表(ids)加「反樂透牆」:表內任一爪牙不得對玩家四大魔法元素帶 ≥100 免疫
    (固定 id 譜可帶=刻意自系牆;隨機表帶=1/N 機率鎖死某系法師的 feels-bad 樂透,禁用;
    2026-12-11 起 seq 確定性輪流表同固定 id 譜:每場編排相同、不靠運氣,可帶自系免疫)。"""
    n = 0
    for bid, b in gd.bestiary.items():
        spec = b.get("summon")
        if not spec:
            continue
        n += 1
        assert b.get("solo"), f"{bid}:召主須為 solo boss"
        assert b.get("danger", 0) >= 5, f"{bid}:召主須 danger≥5(d4 早期王不配·保逃跑機率)"
        assert len([k for k in ("id", "ids", "seq") if k in spec]) == 1, f"{bid}:id / ids / seq 恰取其一"
        assert spec.get("ids") or spec.get("seq") or "id" in spec, f"{bid}:ids / seq 不得為空表"
        if "seq" in spec:   # 確定性輪流表(2026-12-11 元素大法師):至少兩種;cap 須為表長倍數 → 滿編時每種出場次數相同,輪流才不偏
            assert len(spec["seq"]) >= 2 and int(spec.get("cap", 6)) % len(spec["seq"]) == 0, f"{bid}:seq 須 ≥2 種且 cap 為表長倍數"
        tids = spec.get("ids") or spec.get("seq") or [spec["id"]]
        for tid in tids:
            add = gd.bestiary.get(tid)
            assert add is not None, f"{bid}:爪牙 {tid} 不存在"
            assert not add.get("solo"), f"{bid}:爪牙不得為 solo"
            if "ids" in spec:   # 反樂透牆(僅隨機表)
                worst = max((add.get("resist") or {}).get(el, 0) for el in ("fire", "frost", "shock", "magic"))
                assert worst < 100, f"{bid}:隨機表爪牙 {tid} 對魔法元素免疫 → 樂透牆,禁用"
        assert 1 <= int(spec.get("wave", 2)) <= int(spec.get("cap", 6)) <= 6, f"{bid}:wave/cap 越界"
        assert int(spec.get("cooldown", 3)) >= 1, f"{bid}:cooldown 須 ≥1"
        if "msg" in spec:
            assert "{names}" in spec["msg"], f"{bid}:msg 模板須含 {{names}}"
            spec["msg"].format(name="x", names="y")   # 模板必須可安全 format(壞括號在測試期炸,非戰鬥中)
    assert n >= 24, f"名冊應有 ≥24 王配譜(現 {n})"
    # d4 早期王明確不配(vampire_lord/werewolf_alpha·中期玩家逃跑機率保護)
    for bid in ("vampire_lord", "werewolf_alpha"):
        assert not gd.bestiary[bid].get("summon"), f"{bid}(d4 早期王)不得配召喚"


# ---------- try_boss_summon 單一決策點 ----------
def test_try_boss_summon_wave_flag_and_no_resummon_while_alive():
    boss = combat.spawn_creature(gd, "grave_tyrant", RNG(1))
    enemies = [boss]
    msg = combat.try_boss_summon(boss, enemies, gd, RNG(2))
    assert msg and len(enemies) == 3                      # 召出 2 隻
    assert all(getattr(e, "summoned", False) for e in enemies[1:])
    assert boss._summon_total == 2
    assert combat.try_boss_summon(boss, enemies, gd, RNG(3)) is None   # 爪牙存活 → 不重召


def test_try_boss_summon_cooldown_and_cap():
    boss = combat.spawn_creature(gd, "wish_eaten_sorcerer", RNG(1))    # wave1 / cap2 / cd3
    enemies = [boss]
    assert combat.try_boss_summon(boss, enemies, gd, RNG(2))           # 第一波(total 1)
    enemies[1].health = 0                                              # 殺掉爪牙
    for _ in range(3):                                                 # 冷卻未到 → None
        assert combat.try_boss_summon(boss, enemies, gd, RNG(3)) is None
    assert combat.try_boss_summon(boss, enemies, gd, RNG(4))           # 冷卻到 → 第二波(total 2 = cap)
    for e in enemies[1:]:
        e.health = 0
    for _ in range(6):                                                 # 達總量上限 → 永不再召
        assert combat.try_boss_summon(boss, enemies, gd, RNG(5)) is None
    assert boss._summon_total == 2


def test_no_resummon_while_any_minion_lives_even_after_the_cooldown_has_passed():
    """「場上仍有存活爪牙 → 不重召」要單獨成立。2026-12-11 對抗審查:拿掉這條的變異曾全綠 —— 既有測試在召完的當下(冷卻中)就先被冷卻擋下,
    根本碰不到存活檢查;這裡讓冷卻早已過完、爪牙仍活著,再看會不會重召。"""
    boss = combat.spawn_creature(gd, "grave_tyrant", RNG(1))
    enemies = [boss]
    assert combat.try_boss_summon(boss, enemies, gd, RNG(2))
    cd = int(gd.bestiary["grave_tyrant"]["summon"].get("cooldown", 3))
    for rd in range(cd + 4):                                           # 冷卻過完後再多等幾回合,爪牙一直活著 → 一律不重召
        assert combat.try_boss_summon(boss, enemies, gd, RNG(3 + rd)) is None, rd
    assert boss._summon_total == 2 and len(enemies) == 3
    for e in enemies[1:]:
        e.health = 0                                                   # 打光這一波
    assert combat.try_boss_summon(boss, enemies, gd, RNG(9)), "冷卻過了 + 無存活爪牙 → 才有下一波"


def test_the_last_wave_is_cut_to_the_cap_and_a_seq_keeps_its_order_across_waves():
    """wave 不整除 cap 時,最後一波只召到上限(`wave = min(wave, cap - total)`);seq 的輪流順序跨波接續。
    2026-12-11 對抗審查:拿掉截斷的變異曾全綠(現行資料的 wave 都整除 cap,等價變異)—— 用暫時改的譜驗,測完還原。"""
    a, b = "summoned_flame_atronach", "summoned_frost_atronach"
    orig = gd.bestiary["fused_archmage"]["summon"]
    try:
        gd.bestiary["fused_archmage"]["summon"] = {"seq": [a, b], "wave": 4, "cap": 6, "cooldown": 3}      # 4 + 2(最後一波被截成 2)
        got, boss = _summon_all_waves("fused_archmage", 5)
        assert got == [a, b, a, b, a, b] and boss._summon_total == 6, (got, boss._summon_total)           # 輪流跨波接續、不超過上限
        gd.bestiary["fused_archmage"]["summon"] = {"id": a, "wave": 2, "cap": 5, "cooldown": 3}           # 2 + 2 + 1
        got, boss = _summon_all_waves("fused_archmage", 5)
        assert got == [a] * 5 and boss._summon_total == 5, (got, boss._summon_total)
    finally:
        gd.bestiary["fused_archmage"]["summon"] = orig


def test_try_boss_summon_none_for_non_summoner():
    wolf = combat.spawn_creature(gd, "wolf", RNG(1))
    enemies = [wolf]
    assert combat.try_boss_summon(wolf, enemies, gd, RNG(2)) is None
    assert len(enemies) == 1


def test_reinforcement_msg_template():
    """R135 增援風味:spec 可選 msg 模板(狼嚎/號角 ≠ 位面裂隙);未帶 msg → R134 原句。"""
    alpha = combat.spawn_creature(gd, "dire_alpha", RNG(1))
    enemies = [alpha]
    msg = combat.try_boss_summon(alpha, enemies, gd, RNG(2))
    assert "長嗥" in msg and "裂隙" not in msg          # 頭狼用自訂訊息
    tyrant = combat.spawn_creature(gd, "grave_tyrant", RNG(1))
    enemies2 = [tyrant]
    msg2 = combat.try_boss_summon(tyrant, enemies2, gd, RNG(2))
    assert "撕開一道裂隙" in msg2                       # 無 msg → 預設句逐字保留


def test_random_minion_table_madness_avatar():
    """R135 瘋神混沌:ids 隨機表 —— 每隻獨立抽、全部標 summoned、模板必在表內;多 seed 應出現多樣性。"""
    table = set(gd.bestiary["madness_avatar"]["summon"]["ids"])
    seen = set()
    for s in range(30):
        boss = combat.spawn_creature(gd, "madness_avatar", RNG(1))
        enemies = [boss]
        assert combat.try_boss_summon(boss, enemies, gd, RNG(s * 13 + 5))
        for a in enemies[1:]:
            assert getattr(a, "summoned", False) and a.template_id in table
            seen.add(a.template_id)
    assert len(seen) >= 3                                # 30 場抽樣應覆蓋表內多數(混沌成立)


def _summon_all_waves(boss_id, seed):
    """一路召到上限:每波召出後立刻打光,回傳全場依序出現的爪牙模板 id。"""
    boss = combat.spawn_creature(gd, boss_id, RNG(seed))
    enemies = [boss]
    got = []
    for rd in range(60):
        if combat.try_boss_summon(boss, enemies, gd, RNG(seed * 31 + rd)):
            got += [e.template_id for e in enemies if getattr(e, "summoned", False) and combat.is_alive(e)]
            for e in enemies[1:]:
                e.health = 0
    return got, boss


def test_fused_archmage_rotates_all_three_atronachs_deterministically_cap_six():
    """元素大法師「三種都會招」(2026-12-11,使用者):seq 輪流 烈焰 → 冰霜 → 雷暴,每波 2 隻、上限 6 → 滿編每種恰 2 隻;
    不擲亂數(換 seed 編排不變 = 不是樂透);之後不再召。"""
    flame, frost, storm = "summoned_flame_atronach", "summoned_frost_atronach", "summoned_storm_atronach"
    spec = gd.bestiary["fused_archmage"]["summon"]
    assert spec["seq"] == [flame, frost, storm] and spec["wave"] == 2 and spec["cap"] == 6
    runs = [_summon_all_waves("fused_archmage", seed) for seed in (1, 7, 99)]
    for got, boss in runs:
        assert got == [flame, frost, storm, flame, frost, storm], got        # 第 1 波 烈焰 + 冰霜、第 2 波 雷暴 + 烈焰、第 3 波 冰霜 + 雷暴
        assert boss._summon_total == 6
    boss = runs[0][1]
    assert combat.try_boss_summon(boss, [boss], gd, RNG(5)) is None           # 滿編 → 不再召


def test_the_other_archmages_keep_their_own_summons():
    """焚心 / 絕霜 / 轟雷 = 固定同系元素體(刻意自系牆),不受元素大法師改動影響。"""
    for bid, tid in (("fire_archmage", "summoned_flame_atronach"), ("frost_archmage", "summoned_frost_atronach"),
                     ("shock_archmage", "summoned_storm_atronach")):
        spec = gd.bestiary[bid]["summon"]
        assert spec == {"id": tid, "wave": 2, "cap": 6, "cooldown": 3}, (bid, spec)
        assert _summon_all_waves(bid, 3)[0] == [tid] * 6


def test_soul_archmage_summons_soul_bound_armor_two_per_wave_cap_six():
    """織魂大法師的爪牙 = 魂縛甲士(2026-12-11,使用者「E 方案,總 6,魔抗 60」):固定 id、每波 2 隻、三波共 6 隻;
    換 seed 編排不變;滿編不再召;每隻都標 summoned(戰利品 / 擒魂 / 擊殺計數的三重排除靠這個旗標)。"""
    spec = gd.bestiary["arch_mystic"]["summon"]
    assert spec == {"id": "soul_bound_armor", "wave": 2, "cap": 6, "cooldown": 3}, spec
    for seed in (1, 7, 99):
        got, boss = _summon_all_waves("arch_mystic", seed)
        assert got == ["soul_bound_armor"] * 6, got
        assert boss._summon_total == 6
        assert combat.try_boss_summon(boss, [boss], gd, RNG(5)) is None            # 滿編 → 不再召
    boss = combat.spawn_creature(gd, "arch_mystic", RNG(2))
    enemies = [boss]
    assert combat.try_boss_summon(boss, enemies, gd, RNG(3))
    assert len(enemies) == 3 and all(getattr(e, "summoned", False) for e in enemies[1:])   # 第 1 波 2 隻,都標 summoned


# ---------- 嘲諷招 fallback(玩家召喚模板被敵方使用)----------
def test_choose_enemy_attack_never_returns_taunt():
    """summoned_dremora 帶 R105 嘲諷招(無 damage 鍵)→ 敵方選招必退回基礎單招,絕不回無傷害招。"""
    for s in range(60):
        cre = combat.spawn_creature(gd, "summoned_dremora", RNG(s))
        atk = combat.choose_enemy_attack(cre, RNG(s * 7 + 1), None)
        assert atk and not atk.get("taunt") and "damage" in atk


# ---------- 殺王=爪牙潰散 ----------
def test_scatter_orphan_summons_unit():
    boss = combat.spawn_creature(gd, "grave_tyrant", RNG(1))
    enemies = [boss]
    combat.try_boss_summon(boss, enemies, gd, RNG(2))
    boss.health = 0                                       # 召主死
    assert combat.scatter_orphan_summons(enemies, gd) is True
    assert all(not getattr(e, "summoned", False) for e in enemies)     # 存活爪牙已移除
    assert combat.scatter_orphan_summons(enemies, gd) is False         # 冪等:無爪牙 → False


# ---------- run_battle 整合:三重排除 + token 排除 ----------
def _warrior():
    c = build_character(gd, name="戰", sex="m", race="orsimer", birthsign="warrior", class_id="warrior")
    c.skills.update(blade=100, heavy_armor=100, conjuration=25)
    c.attributes.update(strength=100, endurance=100)
    c.weapon = "daedric_sword"
    inventory.add_item(c, "daedric_sword", 1)
    # 重甲技能 100 的戰士要真的穿重甲。Bug 修正前這個夾具是全裸、靠「裸身技能後備公式」白拿 25 護甲才打得贏首領;
    # 裸身護甲歸零後改穿鐵甲整套(護甲 ≈ 34,最接近原本的 25),不是改戰鬥去遷就測試。
    for iid in ("iron_helmet", "iron_cuirass", "iron_gauntlets", "iron_boots"):
        inventory.add_item(c, iid, 1)
        inventory.equip_armor(c, gd, iid)
    mastery.choose(c, gd, "conjuration_25", "death_attunement")   # 開死靈經濟 → 驗 token 排除
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def test_run_battle_summon_triple_exclusion():
    """玩家親手殺掉召喚爪牙 → 不計擊殺、無戰利品、不積 token;召主照常結算。"""
    _TGT_PICK["mode"] = "last"                            # 優先打(後 append 的)爪牙
    c = _warrior()
    st = GameState(player=c, rng=RNG(7), time=GameTime())
    boss = combat.spawn_creature(gd, "grave_tyrant", RNG(1))
    enemies = [boss]
    looted = []
    orig_loot = combat.grant_loot
    combat.grant_loot = lambda p, e, g, r: (looted.append(e.template_id), orig_loot(p, e, g, r))[1]
    try:
        assert main.run_battle(st, gd, enemies) == "victory"
    finally:
        combat.grant_loot = orig_loot
    assert boss._summon_total >= 2                        # 戰鬥中確實召了
    assert any(getattr(e, "summoned", False) and not combat.is_alive(e)
               for e in enemies)                          # 玩家「確實親手殺過」爪牙(防斷言空洞化·審查建議)
    assert c.kill_counts.get("skeleton", 0) == 0          # 擊殺計數排除
    assert c.kill_counts.get("grave_tyrant", 0) == 1      # 召主照常計
    assert looted == ["grave_tyrant"]                     # 戰利品排除:只結算召主
    assert c.soul_tokens == 1                             # 死靈 token:只計召主(爪牙排除)


def test_run_battle_scatter_on_boss_death():
    """只打 boss(不理爪牙)→ 殺王後存活爪牙潰散,勝利;爪牙全程零結算。"""
    _TGT_PICK["mode"] = "first"                           # 永遠打第一個(= boss)
    c = _warrior()
    st = GameState(player=c, rng=RNG(11), time=GameTime())
    boss = combat.spawn_creature(gd, "grave_tyrant", RNG(2))
    enemies = [boss]
    assert main.run_battle(st, gd, enemies) == "victory"
    assert boss._summon_total >= 2
    assert all(not getattr(e, "summoned", False) for e in enemies)     # 潰散者已自清單移除
    assert c.kill_counts.get("skeleton", 0) == 0
    assert c.soul_tokens == 1


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
