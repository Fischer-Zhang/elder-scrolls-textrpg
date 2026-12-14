"""刺客流派平衡回歸模擬(非測試;手動跑:PYTHONPATH=. python3 sim_assassin.py)。

量化「偷襲先攻沒殺死 → 困境」的改善幅度與是否過強。改了 formulas 的刺客常數
(SNEAK_BLEED_*/STAGGER_HIT_PENALTY/OFFHAND_DAMAGE_FACTOR/RESTEALTH_*/
STEALTH_RETREAT_*)後重跑,對照下列指標確認:
  - 失手後群戰死亡率明顯下降(殘響/隱遁救得了失手)
  - 三敵硬闖仍偏致命(難度靠內容,沒被無腦碾壓)
  - 高血/高甲精英仍擋得住一擊(雙持沒讓偷襲萬能)
"""
import math
import os
from multiprocessing import Pool

from tesrpg.gamedata import get_gamedata
from tesrpg.creation import build_character
from tesrpg.systems import combat, magic, stats, inventory
from tesrpg.rng import RNG

gd = get_gamedata()


def assassin(sneak=70, blade=50, alchemy=40, scout=40, weapon="steel_dagger", dual=False,
             mastery_choices=None, **extra_skills):
    c = build_character(gd, name="刺", sex="male", race="khajiit",
                        birthsign="shadow", class_id="assassin")
    c.skills.update(sneak=sneak, blade=blade, alchemy=alchemy, scout=scout, **extra_skills)
    c.weapon = weapon
    if dual:
        inventory.add_item(c, weapon, 2)
        inventory.equip_offhand(c, gd, weapon)
    if mastery_choices:                        # {node_id: opt_id};須先把 base skill 設到門檻
        from tesrpg.systems import mastery
        for nid, oid in mastery_choices.items():
            mastery.choose(c, gd, nid, oid)
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def _round(c, foes, rng, opening, used, stam=False):
    """打一個回合:低血(<45%)且能隱遁就嘗試隱遁,否則攻最低血敵人。回傳新的 opening。
    R71:隱遁不再無敵 —— 成功只重置偷襲,敵人照常攻擊(防禦純靠 evasion)。"""
    alive = [e for e in foes if combat.is_alive(e)]
    vanished = False
    if magic.is_incapacitated(c):
        # 修正(2026-12-03 使用者「補檢查」;不編 R 號):玩家被恐懼 / 麻痺 → 本回合無法行動(對齊 main.run_battle 的 incapacitated 閘)。
        # 原本玩家照打:本 sim 的 16 種怪有 4 種會施恐懼(dremora_lord / mehrunes_dagon / mehrunes_dagon_diminished / vampire_lord)
        # → 那幾組勝率偏樂觀。沒被控的回合逐位元組同舊(此分支在所有 rng 之前,tests/test_player_incapacity_sims.py 凍結舊版對照)。
        pass
    elif not opening and combat.afterimage_ready(c, gd, len(alive)):
        # R186 幻影步:殘影達門檻 → 殘影連襲(偷襲先機在手時先偷襲;與 main.run_battle 共用 afterimage_ready 閘)。
        # 沒選此里程碑的構築 afterimage_ready 恆 False 且不擲 rng → 既有輸出逐位元組不變。
        for _ in combat.phantom_flurry(c, foes, gd, rng):
            pass
    elif c.health < c.max_health * 0.45 and combat.can_vanish(c, gd) \
            and combat.try_vanish(c, len(alive), used[0], rng):
        used[0] += 1
        combat.player_vanish_cost(c, gd)     # 保真:隱遁耗體力(連續隱遁會耗竭→後續命中下降),對齊 main.py(R232:帶 gamedata → 超重才吃得到;沒超重逐位元組同舊)
        vanished = True                      # R71:只重獲偷襲先機,不再讓敵人撲空
    else:
        tgt = min(alive, key=lambda e: e.health)
        if stam:                             # R187:普攻也耗體(借風騰挪的核心代價是體力;fixture 預設普攻不耗體會失真)
            combat.player_attack_cost(c, gd)
        combat.resolve_attack(c, tgt, gd, rng, sneak_attack=opening)
    for e in foes:                           # R71:敵人照常攻擊(隱遁不再無敵)
        if combat.is_alive(e) and c.health > 0 and not magic.is_incapacitated(e):
            _atk = combat.choose_attack(e, rng, c)   # 多攻擊模式選招
            _ev = combat.resolve_attack(e, c, gd, rng, attack=_atk)
            combat.misdirect_redirect(c, e, foes, gd, rng, _ev, _atk)   # R187 借風騰挪(沒選此節點者在任何 rng 之前返回 → 既有輸出逐位元組不變)
    return vanished


def fight(maker, enemy_ids, seed, stam=False, approach=None):
    """approach:None(預設)= 開場偷襲先機必在手(舊行為,不多擲 rng → 逐位元組同舊);dict = 模擬「野外遭遇」的入場潛行檢定
    (`main.offer_battle` 的 `combat.try_stealth_approach`,與選單預覽同一個機率;鍵 night / scouted / surprise):成功 = 偷襲先機、
    失敗 = 敵人警覺(沒有先機)。⚠ 地城怪格在真實遊戲不擲(`run_battle` 預設 opening = True),不要拿 dict 模式量地城;見 sim_approach.py。"""
    c = maker()
    foes = [combat.spawn_creature(gd, t, RNG(seed * 9 + i)) for i, t in enumerate(enemy_ids)]
    rng = RNG(seed)
    opening, used = True, [0]
    if approach is not None:
        opening = combat.try_stealth_approach(c, foes, rng, gd, **approach)
    for _ in range(50):
        if not any(combat.is_alive(e) for e in foes):
            return "win"
        if c.health <= 0:
            return "dead"
        opening = _round(c, foes, rng, opening, used, stam)
        magic.tick_effects(c, gd)
        for e in foes:
            if combat.is_alive(e):
                magic.tick_effects(e, gd)
        stats.clamp_resources(c)
    return "win" if not any(combat.is_alive(e) for e in foes) else "timeout"


def rate(maker, ids, outcome="dead", n=2000, stam=False, approach=None):
    return sum(fight(maker, ids, s, stam, approach) == outcome for s in range(n)) / n


def oneshot(maker, tid, n=2500):
    k = 0
    for i in range(n):
        ev = combat.resolve_attack(maker(), combat.spawn_creature(gd, tid, RNG(i + 1)),
                                   gd, RNG(i * 7 + 3), sneak_attack=True)
        k += ev["defender_dead"]
    return k / n


def oneshot_with_followup(maker, tid, n=2500):
    """R63 速度追擊紅線:首擊偷襲(受 SOLO_SNEAK 夾)+ 一記『必中』普通追擊(sneak_attack=False)。
    模擬高速度玩家一回合內偷襲+追擊是否秒殺 solo boss(追擊為普通擊 → boss 偷襲後 ≥60% HP,
    普通擊遠不足補刀 → 應仍 0%)。刻意每次都追擊(略過機率)以驗最壞情形。"""
    k = 0
    for i in range(n):
        atk = maker()
        boss = combat.spawn_creature(gd, tid, RNG(i + 1))
        rng = RNG(i * 7 + 3)
        combat.resolve_attack(atk, boss, gd, rng, sneak_attack=True)
        if combat.is_alive(boss):
            combat.resolve_attack(atk, boss, gd, rng, sneak_attack=False)   # 追擊=普通擊(非偷襲)
        k += not combat.is_alive(boss)
    return k / n


def reckless_oneaction(maker, tid, n=800):
    """R191 搏命連斬紅線:**不靠偷襲**、單一「搏命連斬」動作擊殺目標的比例(戰技 = 兩記普通擊,第 2 記 ×0.6,
    每記 sneak_attack=False → 不吃偷襲倍率、不碰 SOLO_SNEAK 夾)。solo 王須 0%;精英僅供參考。
    選了 savage 但戰技不可用(reckless_ready 假)→ 等同沒出手(回 0)。"""
    k = 0
    for i in range(n):
        atk = maker()
        boss = combat.spawn_creature(gd, tid, RNG(i + 1))
        rng = RNG(i * 7 + 3)
        if combat.reckless_ready(atk, gd):
            for _ in combat.reckless_flurry(atk, boss, gd, rng):
                pass
        k += not combat.is_alive(boss)
    return k / n


# ---- R242 真實規則守衛:影刃·割喉(N1)/ 踏影·潛伏(M1)----------------------------------------------------------------
# 上方 fight/_round 的政策是「低血(<45%)就隱遁,即使手握偷襲先機也再隱遁」;真實戰鬥握有先機會直接出手,舊政策會高估群戰死亡率
# (4 bandit apex:舊政策 71.6% 對合理政策 55.1%),也沒有喝藥 → 量不到「潛伏中喝藥」。故 R242 另立 fight_real:
#   真實隱遁規則(耗體力 + 用掉回合 + 每次嘗試計次 + 群戰 / 強敵遞減,全走 combat 的真實函式)+ 合理政策 + 與 main.run_battle
#   同一組 N1 / M1 helper(throat_cut_mode / throat_cut / lurk_*)。既有各段輸出不動(它們沿用舊政策,仍是 R71 紅線基準);本段只新增。
# 政策:握有先機就出手;體力夠且有可處決目標 → 割喉(N1);低血(<40%)喝藥;低血(<45%)且能隱遁才隱遁;
#       M1:隱遁成功且場上無 solo → 進入潛伏;潛伏中血量 <55% 且有藥 → 喝藥(安靜動作,維持檢定),否則從潛伏出手(偷襲)。
GUARD_FIXTURE_KW = dict(sneak=100, blade=100, alchemy=60, scout=75, dual=True)   # R71 最壞情形夾具(HP 70、無甲、鋼匕雙持、無淬鍊 / 夜母)
_R242_PICK = {"": None, "n1": "shadowblade", "m1": "shadowstep"}
R242_DRINK_BELOW = 0.40          # 一般情況:血量低於此才喝藥
R242_LURK_DRINK_BELOW = 0.55     # 潛伏中:較早喝藥(潛伏的用途就是安靜地補給)


def guard_assassin(mode=""):
    pick = _R242_PICK[mode]
    return assassin(mastery_choices={"sneak_100": pick} if pick else None, **GUARD_FIXTURE_KW)


def fight_real(c, enemy_ids, seed, mode="", potions=0, max_rounds=50):
    """回傳 (結果 'win'/'dead'/'timeout', 損失血量比例, 統計 dict)。mode:'' 基準 / 'n1' 影刃·割喉 / 'm1' 踏影·潛伏
    (角色須已選對應節點,見 guard_assassin;mode 只決定政策是否動用該機制)。"""
    foes = [combat.spawn_creature(gd, t, RNG(seed * 9 + i)) for i, t in enumerate(enemy_ids)]
    rng = RNG(seed)
    if potions:
        inventory.add_item(c, "healing_potion", potions)
    opening, attempts = True, 0
    cap = combat.vanish_cap(c, gd)
    st = dict(cut=0, lurk=0, quiet=0, found=0, drinks=0)
    res = "timeout"
    for _ in range(max_rounds):
        alive = [e for e in foes if combat.is_alive(e)]
        if not alive:
            res = "win"
            break
        if c.health <= 0:
            res = "dead"
            break
        was_lurk = combat.has_lurk(c)
        vanished = quiet_act = False
        if magic.is_incapacitated(c):
            pass                                             # 無法行動(同 _round);潛伏中被控 → 下面當作非安靜動作、潛伏結束
        else:
            frac = c.health / c.max_health
            has_potion = inventory.count_item(c, "healing_potion") > 0
            lowest = min(alive, key=lambda e: e.health)
            cuttable = [e for e in alive if combat.throat_cut_mode(c, e, gd) == "execute"] if mode == "n1" else []
            if cuttable:                                     # N1:窗口內處決(目標已 ≤ 門檻血量、帶踉蹌 + 流血)
                combat.throat_cut(c, min(cuttable, key=lambda e: e.health), gd, rng)
                st["cut"] += 1
            elif was_lurk and frac < R242_LURK_DRINK_BELOW and has_potion:
                inventory.use_item(c, gd, "healing_potion")  # M1:潛伏中的安靜動作
                quiet_act = True
                st["drinks"] += 1
            elif was_lurk:
                combat.resolve_attack(c, lowest, gd, rng, sneak_attack=True)   # 從潛伏出手 = 偷襲(吃先機;潛伏隨之結束)
            elif opening:
                combat.resolve_attack(c, lowest, gd, rng, sneak_attack=True)
            elif frac < R242_DRINK_BELOW and has_potion:
                inventory.use_item(c, gd, "healing_potion")
                st["drinks"] += 1
            elif frac < 0.45 and combat.can_vanish(c, gd) and attempts < cap:
                combat.player_vanish_cost(c, gd)
                ok = combat.try_vanish(c, len(alive), attempts, rng, gd)
                attempts += 1                                # 每次「嘗試」即遞增(同 main.run_battle)
                if ok:
                    vanished = True
                    if combat.lurk_can_enter(c, foes, gd):
                        combat.lurk_enter(c)
                        st["lurk"] += 1
            else:
                combat.resolve_attack(c, lowest, gd, rng, sneak_attack=opening)
        quiet = False
        if was_lurk:                                         # 與 main.run_battle 的潛伏區塊同序
            if vanished:
                pass
            elif c.health > 0 and quiet_act:
                quiet = True
                if not combat.lurk_pay_upkeep(c, gd):
                    combat.lurk_end(c)
                    quiet = False
            else:
                combat.lurk_end(c)
        opening = vanished or combat.has_lurk(c)
        ambush = None
        if quiet and c.health > 0:
            st["quiet"] += 1
            if combat.lurk_resolve_round(c, foes, rng) == "found":
                st["found"] += 1
                opening = False
                ambush = {"kind": "overextended", "turns": 1}
                c.active_effects.append(ambush)              # 被搜出:這一輪敵人攻擊視為突襲(閃避 / 格擋不計)
        for e in foes:
            if combat.is_alive(e) and c.health > 0 and not magic.is_incapacitated(e):
                _atk = combat.choose_attack(e, rng, c)
                _ev = combat.resolve_attack(e, c, gd, rng, attack=_atk)
                combat.misdirect_redirect(c, e, foes, gd, rng, _ev, _atk)
        combat.lurk_clear_held(c)
        if ambush is not None and ambush in c.active_effects:
            c.active_effects.remove(ambush)
        magic.tick_effects(c, gd)
        for e in foes:
            if combat.is_alive(e):
                magic.tick_effects(e, gd)
        stats.clamp_resources(c)
    return res, (c.max_health - max(0, c.health)) / c.max_health, st


def _r242_cell(args):
    mode, ids, potions, n = args
    dead = win = 0
    lost = 0.0
    agg = dict(cut=0, lurk=0, quiet=0, found=0, drinks=0)
    for s in range(n):
        res, hp, st = fight_real(guard_assassin(mode), ids, s, mode, potions)
        dead += res == "dead"
        win += res == "win"
        lost += hp
        for k in agg:
            agg[k] += st[k]
    return dict(dead=dead / n, win=win / n, hp=lost / n, n=n, **{k: v / n for k, v in agg.items()})


def r242_cells(cells, workers=None):
    """逐格並行(每格的種子固定 → 並行與循序輸出逐位元組同)。workers=1 → 循序(單元測試用)。"""
    workers = workers or max(1, min(8, os.cpu_count() or 1))
    if workers == 1:
        return [_r242_cell(c) for c in cells]
    with Pool(workers) as pool:
        return pool.map(_r242_cell, cells, chunksize=1)


def r242_delta(base, other, key="dead"):
    """逐場景配對的平均差(百分點)與其標準誤:other 減 base;負 = other 較好。"""
    ds = [(o[key] - b[key]) * 100 for b, o in zip(base, other)]
    ses = [math.sqrt(b[key] * (1 - b[key]) / b["n"] + o[key] * (1 - o[key]) / o["n"]) * 100 for b, o in zip(base, other)]
    return sum(ds) / len(ds), math.sqrt(sum(x * x for x in ses)) / len(ds)


R242_GUARD_GROUPS = [["bandit"] * 3, ["bandit"] * 4, ["bandit"] * 5, ["wolf"] * 5]    # R71 守衛群戰(4 bandit 是紅線格)
R242_ELITES = ["land_dreugh", "daedric_champion", "dark_speaker", "daedroth", "frost_troll", "dremora", "bog_troll",
               "knight_paladin", "hag_matriarch", "arena_champion", "mythic_apostate", "defiled_crusader"]    # 單隻 danger 5 精英(非 solo、有血有喉:無血肉之軀割不了喉,放進來只會稀釋量測)
R242_LURK_GAIN_CAP = 3.0         # 潛伏帶藥水的死亡率改善上限(pp;使用者 2026-12-07 接受的帶:≥ −3pp)
R242_CUT_GAIN_CAP = 10.0         # 割喉對單隻精英(弱夾具)的死亡率改善上限(pp;計畫帶:≤ ~10pp,τ=0.6 實測 −6.3pp)
R71_APEX_DEATH_FLOOR = 0.15      # R71 紅線:4 bandit apex 死亡率下限(tests/test_physical_resist.py 同線)
# R243:R71 紅線拆成兩段 —— 夾具敏捷 55(原守衛位置:守衛夾具的敏捷差 ≤25 點、不受敏捷差軟上限影響,故看不到敏捷拉高的退化)
# 與敏捷 100(配點上限:使用者 2026-12-14 選 S4 的目的就是讓這一點守住,實測 18.0%);兩段都須 ≥ R71_APEX_DEATH_FLOOR。
# 100 以上不再保證(敏捷 115 / 130 實測 13.6% / 12.0%,屬 S4 知情接受的代價)。
R71_AGILITY_GUARD_POINTS = (55, 100)           # 判定點(⚠ 旗標只看這兩點)
R71_AGILITY_INFO_POINTS = (85, 115, 130)       # 資訊點(只印、不判定)


def r242_guard_section(n_group=1000, n_elite=600, workers=None):
    """印 R242 守衛段;回傳 ⚠ 旗標清單(測試與人眼覆核共用)。"""
    flags = []
    groups = R242_GUARD_GROUPS
    elites = [[t] for t in R242_ELITES if t in gd.bestiary]
    cells = ([("", g, 0, n_group) for g in groups] + [("n1", g, 0, n_group) for g in groups] + [("m1", g, 0, n_group) for g in groups]
             + [("", g, 8, n_group) for g in groups] + [("m1", g, 8, n_group) for g in groups]
             + [("", e, 8, n_elite) for e in elites] + [("n1", e, 8, n_elite) for e in elites])
    out = r242_cells(cells, workers)
    k = len(groups)
    b0, n1_0, m1_0 = out[0:k], out[k:2 * k], out[2 * k:3 * k]
    bp, m1p = out[3 * k:4 * k], out[4 * k:5 * k]
    be, ne = out[5 * k:5 * k + len(elites)], out[5 * k + len(elites):]

    print("\n== R242 真實規則守衛:影刃·割喉(N1)/ 踏影·潛伏(M1)(真實隱遁規則 + 合理政策;不改上方既有輸出)==")
    print(f"   夾具:R71 最壞情形(HP 70、無甲、鋼匕雙持 sneak100/blade100);n={n_group}/格(群戰)、{n_elite}/格(單隻精英);種子固定 → 輸出可重現")
    print("   政策:握先機就出手;有可處決目標就割喉(N1);低血喝藥;低血才隱遁;M1 隱遁成功且無 solo → 潛伏、潛伏中血量<55% 喝藥、否則出手")
    print("   死亡率(無藥水)        | " + " | ".join(f"{'+'.join(sorted(set(g)))}×{len(g)}".rjust(9) for g in groups))
    for label, rows in (("基準(未選)       ", b0), ("N1 割喉          ", n1_0), ("M1 潛伏(無藥水)  ", m1_0)):
        print(f"   {label}  | " + " | ".join(f"{r['dead']:8.1%}" for r in rows))
    i4 = groups.index(["bandit"] * 4)
    for label, rows in (("基準", b0), ("N1", n1_0), ("M1", m1_0)):
        if rows[i4]["dead"] < R71_APEX_DEATH_FLOOR:
            flags.append(f"⚠破 R71 紅線:{label} 的 4 bandit apex 死亡率 {rows[i4]['dead']:.1%} < {R71_APEX_DEATH_FLOOR:.0%}(群戰須仍有真實風險)")
    same = all((a["dead"], a["win"], a["hp"]) == (b["dead"], b["win"], b["hp"]) for a, b in zip(m1_0, b0))
    if not same:
        flags.append("⚠M1 在沒有安靜動作時應與基準逐格相同(進入潛伏本身不得改變結局),但數字不同")
    d_n1, se_n1 = r242_delta(b0, n1_0)
    print(f"   → N1 對群戰(無藥水)死亡 Δ {d_n1:+.1f}±{se_n1:.1f}pp;割喉 {sum(r['cut'] for r in n1_0) / k:.2f} 次/場(資訊;群戰窗口被其餘敵人吃掉,量級小)")
    print(f"   → M1 無藥水(沒有安靜動作可做):{'與基準逐格相同 ✓' if same else '與基準不同'}")
    print("   死亡率(帶 8 瓶藥)     | " + " | ".join(f"{'+'.join(sorted(set(g)))}×{len(g)}".rjust(9) for g in groups))
    for label, rows in (("基準(未選)       ", bp), ("M1 潛伏          ", m1p)):
        print(f"   {label}  | " + " | ".join(f"{r['dead']:8.1%}" for r in rows))
    d_m1, se_m1 = r242_delta(bp, m1p)
    h_m1, _ = r242_delta(bp, m1p, "hp")
    gain = -d_m1
    flag = f" ⚠潛伏強度過頭(改善 {gain:.1f}pp > {R242_LURK_GAIN_CAP:.0f}pp)" if gain > R242_LURK_GAIN_CAP else f" ✓在帶內(改善 ≤ {R242_LURK_GAIN_CAP:.0f}pp)"
    print(f"   → M1 帶藥水:死亡 Δ {d_m1:+.1f}±{se_m1:.1f}pp;血量損失 Δ {h_m1:+.1f}pp;潛伏進入 {sum(r['lurk'] for r in m1p) / k:.2f}、"
          f"安靜回合 {sum(r['quiet'] for r in m1p) / k:.2f}、被搜出 {sum(r['found'] for r in m1p) / k:.2f}(每場){flag}")
    if gain > R242_LURK_GAIN_CAP:
        flags.append(flag.strip())
    print(f"   單隻精英(弱夾具、帶 8 瓶藥;{len(elites)} 種)  基準 {sum(r['dead'] for r in be) / len(be):5.1%}   N1 {sum(r['dead'] for r in ne) / len(ne):5.1%}")
    d_e, se_e = r242_delta(be, ne)
    h_e, _ = r242_delta(be, ne, "hp")
    gain = -d_e
    flag = f" ⚠割喉強度過頭(改善 {gain:.1f}pp > {R242_CUT_GAIN_CAP:.0f}pp)" if gain > R242_CUT_GAIN_CAP else f" ✓在帶內(改善 ≤ {R242_CUT_GAIN_CAP:.0f}pp)"
    print(f"   → N1 對單隻精英:死亡 Δ {d_e:+.1f}±{se_e:.1f}pp;血量損失 Δ {h_e:+.1f}pp;割喉 {sum(r['cut'] for r in ne) / len(ne):.2f} 次/場{flag}")
    if gain > R242_CUT_GAIN_CAP:
        flags.append(flag.strip())
    # 大群反制:潛伏維持機率在 ≥4 敵須陡降(純公式,不擲 rng)
    c = guard_assassin("m1")
    c.active_effects.append({"kind": "lurk", "turns": combat.PERSISTENT_TURNS, "rounds": 0, "held": False})
    hold = {n: combat.lurk_hold_chance(c, n) for n in (1, 2, 3, 4, 5)}
    print("   潛伏維持機率(sneak100、已潛伏 0 回合):" + "、".join(f"{n} 敵 {p:.0%}" for n, p in hold.items()))
    if hold[4] > 0.10 or hold[5] > 0.10:
        flags.append(f"⚠大群反制失效:≥4 敵潛伏維持機率 {hold[4]:.0%} / {hold[5]:.0%} > 10%")
    for f in flags:
        print("  " + f)
    if not flags:
        print("  ✓ R242 守衛全過(無 R71 破線 / 強度在帶內 / 大群反制成立)")
    return flags


def _r243_cell(args):
    """R71 最壞夾具(guard_assassin,基準政策)在指定敏捷下對 ids 的死亡率;種子 0..n-1 固定 → 可重現。"""
    target, ids, n = args
    dead = 0
    for s in range(n):
        c = guard_assassin("")
        c.attributes["agility"] = c.attributes.get("agility", 40) + (target - c.attr("agility"))
        stats.recompute_max_resources(c, gd, restore_full=True)           # 敏捷流進體力 / 閃避衍生值
        res, _hp, _st = fight_real(c, ids, s, "", 0)
        dead += res == "dead"
    return dead / n


def r243_agility_rates(points, ids=("bandit",) * 4, n=500, workers=None):
    """{敏捷: 死亡率}。workers=1 → 循序(單元測試用);每格種子固定 → 並行與循序逐位元組同。"""
    cells = [(t, list(ids), n) for t in points]
    workers = workers or max(1, min(8, os.cpu_count() or 1))
    if workers == 1:
        out = [_r243_cell(c) for c in cells]
    else:
        with Pool(workers) as pool:
            out = pool.map(_r243_cell, cells, chunksize=1)
    return dict(zip(points, out))


def r243_agility_guard_section(n=500, workers=None):
    """R243 守衛段:R71 兩段(敏捷 55 / 100)。回傳 ⚠ 旗標清單(測試與人眼覆核共用)。"""
    flags = []
    pts = sorted(set(R71_AGILITY_GUARD_POINTS) | set(R71_AGILITY_INFO_POINTS))
    rates = r243_agility_rates(pts, n=n, workers=workers)
    print("\n== R243 敏捷差軟上限守衛:R71 兩段(4 bandit 最壞夾具;敏捷 55 = 原守衛位置、100 = 配點上限)==")
    print(f"   夾具:同 R242 守衛夾具(HP 70、無甲、鋼匕雙持 sneak100/blade100)+ 敏捷改成指定值;基準政策;n={n}/格;種子固定 → 可重現")
    for t in pts:
        judged = t in R71_AGILITY_GUARD_POINTS
        tag = ("  ← 判定點" if judged else "  (資訊·不判定)")
        mark = ""
        if judged and rates[t] < R71_APEX_DEATH_FLOOR:
            flags.append(f"⚠破 R71 紅線:敏捷 {t} 的 4 bandit 最壞夾具死亡率 {rates[t]:.1%} < {R71_APEX_DEATH_FLOOR:.0%}(群戰須仍有真實風險)")
            mark = " ⚠"
        print(f"   敏捷 {t:>3}:死亡率 {rates[t]:6.1%}{mark}{tag}")
    for f in flags:
        print("  " + f)
    if not flags:
        print("  ✓ R243 守衛全過(敏捷 55 / 100 的 R71 群戰紅線皆成立)")
    return flags


if __name__ == "__main__":
    mid = lambda: assassin()
    mid_dual = lambda: assassin(dual=True)

    print("== 偷襲一擊秒殺率(中階 sneak70)單持 vs 雙持 ==")
    for t in ["bandit", "skeleton", "vampire_fledgling", "dremora", "frost_troll"]:
        single = oneshot(lambda: assassin(), t)
        twin = oneshot(lambda: assassin(dual=True), t)
        print(f"  {t:18} 單持 {single:5.1%}   雙持 {twin:5.1%}")

    print("\n== 群戰死亡率(含殘響/隱遁/低血自動隱遁策略)==")
    for name, ids in [("1 bandit", ["bandit"]), ("2 bandit", ["bandit", "bandit"]),
                      ("2 bandit+wolf", ["bandit", "bandit", "wolf"]),
                      ("1 vampire_fledgling", ["vampire_fledgling"])]:
        print(f"  {name:20} 單持 {rate(mid, ids):6.1%}   雙持 {rate(mid_dual, ids):6.1%}")

    # P2 里程碑:非潛行 weapon_mod 在偷襲倍率「之前」套 → 對精英秒殺率衝擊應極小
    # R191:savage 已改成主動戰技「搏命連斬」(無 power/recoil)→ 這段現在守「已選 savage 時偷襲路徑不得被連動」;
    # 戰技本身的紅線見下方「R191 搏命連斬紅線」,群戰規模/終王牆守衛見 sim_reckless.py。
    print("\n== P2 里程碑覆核:blade 搏命連斬(已選;主動戰技·不改偷襲傷害)==")
    apex_blade = lambda: assassin(sneak=70, blade=100,
                                  mastery_choices={"blade_100": "savage"})
    for t in ["dremora", "frost_troll"]:
        base = oneshot(lambda: assassin(blade=100), t)
        mod = oneshot(apex_blade, t)
        flag = " ⚠破1.5%" if mod > 0.015 else ""
        print(f"  {t:18} 無里程碑 {base:5.1%} → 搏命連斬 {mod:5.1%}{flag}")

    # P4 刺客 apex:(R242 起 sneak_100 影刃 = 割喉戰技,不再有偷襲倍率 ×1.2;本 sim 政策不使用割喉 → 夾具只是少了那個 ×1.2)。
    # 對小遭遇可無傷清場(刻意);反制=「>3 敵潛匿大減 + 隱遁耗體」
    import tesrpg.systems.combat as C

    def apex_max(temper=5):
        """最壞情形『可達成』apex:玻璃匕首雙持 + 黑兄聆聽者(夜母×1.18)+ 淬鍊 +5 + 影刃。
        對 solo boss 的單擊秒殺率即『solo boss 仍存活』契約的真實檢驗(覆核審查抓到的 sim 覆蓋缺口)。"""
        c = assassin(sneak=100, blade=100, alchemy=60, scout=100, weapon="glass_dagger", dual=True,
                     smithing=100, acrobatics=100, mastery_choices={"sneak_100": "shadowblade"})
        c.factions["dark_brotherhood"] = 6              # 聆聽者(夜母祝福滿階 ×1.18)
        c.weapon_temper = {"glass_dagger": temper}      # smithing 100 的合法淬鍊上限
        return c

    print("\n== P4 apex 覆核(契約①):sneak100 雙持 → 小遭遇/精英秒殺(R242 起影刃=割喉戰技、不再放大偷襲;下列「影刃」= 已選該節點、無倍率)==")
    base100 = lambda: assassin(sneak=100, dual=True)
    apex = lambda: assassin(sneak=100, blade=100, alchemy=60, scout=75, dual=True,
                            mastery_choices={"sneak_100": "shadowblade"})
    for t in ["bandit", "skeleton", "dremora", "frost_troll"]:
        print(f"  {t:16} 無里程碑 {oneshot(base100, t):5.1%} → 影刃 {oneshot(apex, t):5.1%}")

    print("\n== solo BOSS 單擊秒殺率(最壞 apex:玻璃雙持 + 聆聽者 + 淬鍊5 + 影刃)==")
    print("   紅線:approved plan『solo boss 仍存活』→ SOLO_SNEAK_DAMAGE_CAP_RATIO 夾限應使其全為 0%:")
    for t in ["dremora_lord", "vampire_lord", "wamasu", "frost_giant", "ancient_dragon",
              "mehrunes_dagon", "mehrunes_dagon_diminished"]:
        hp = gd.bestiary[t].get("max_health", "?")
        rate_max = oneshot(apex_max, t)
        flag = " ⚠破紅線(應為 0%)" if rate_max > 0.0 else " ✓存活"
        print(f"  {t:16} (HP {hp})  最壞 apex 秒殺 {rate_max:5.1%}{flag}")

    print("\n== R63 速度追擊紅線:apex 偷襲 + 一記普通追擊一回合內是否秒殺 solo boss(應 0%)==")
    print("   追擊強制 sneak_attack=False(普通擊) → 不碰 SOLO_SNEAK 夾;偷襲後 boss ≥60% HP 普通擊補不掉:")
    for t in ["dremora_lord", "vampire_lord", "ancient_dragon", "mehrunes_dagon"]:
        r = oneshot_with_followup(apex_max, t)
        flag = " ⚠破紅線(應為 0%)" if r > 0.0 else " ✓存活"
        print(f"  {t:16} 偷襲+追擊秒殺 {r:5.1%}{flag}")

    print("\n== R191 搏命連斬紅線:已選 savage 的最壞 apex(戰技每記 sneak_attack=False·第 2 記 ×0.6)==")
    print("   ① 不靠偷襲、單一搏命動作擊殺 solo 王(應 0%);② 已選 savage 下偷襲+追擊(R63)仍 0%:")
    # 已知限制(R191 對抗審查實測):夾具無自附魔(與本檔其他紅線段、sim_builds 同「刻意排除自附魔」)。加火附魔 24(主手+副手)後,
    # flat 的附魔/副手補刀傷不吃 damage_factor、兩記各吃一次 → 單一搏命動作擊殺 maormer_captain(96 血)87.9%、vampire_lord 8.5%;
    # 但同夾具「一回合兩記普通攻擊」(R63 追擊最壞)是 91.5% / 60.5% → 搏命沒有超出既有最壞上限。附魔流的 solo 秒殺面另案。
    def apex_savage():
        c = apex_max()
        c.mastery_choices["blade_100"] = "savage"
        return c
    solo_ids = [bid for bid, b in gd.bestiary.items() if b.get("solo")]
    rows = [(t, reckless_oneaction(apex_savage, t, 400)) for t in solo_ids]
    bad = [(t, r) for t, r in rows if r > 0.0]
    print(f"  solo 王 {len(rows)} 隻:單一搏命動作擊殺最大 {max(r for _, r in rows):5.1%}"
          + (f" ⚠破紅線(應為 0%) {bad}" if bad else " ✓全 0%"))
    for t in ["dremora_lord", "vampire_lord", "ancient_dragon", "mehrunes_dagon"]:
        r = oneshot_with_followup(apex_savage, t, 800)
        flag = " ⚠破紅線(應為 0%)" if r > 0.0 else " ✓存活"
        print(f"  {t:16} 已選 savage:偷襲+追擊秒殺 {r:5.1%}{flag}")
    for t in ["dremora", "frost_troll"]:
        print(f"  精英 {t:14} 單一搏命動作擊殺 {reckless_oneaction(apex_savage, t, 400):5.1%}(資訊·非紅線)")

    print("\n== R37 鋒銳覆核:temper_power apex(全鋒銳 50/75/100 → cap6+power0.25 → 武器淬鍊 +15 vs apex_max +10)==")
    def apex_temper():
        """R37 最壞鋒銳:apex_max + smithing 全鋒銳側(temper_edge 0.10 + master_temper cap6 + temper_mastery 0.15)。
        武器淬鍊 flat = 6×2×1.25 = 15(較 apex_max temper5 的 +10 更高)→ 驗 temper_power 不破 solo cap/精英 oneshot。"""
        c = apex_max(temper=6)
        c.mastery_choices.update({"smithing_50": "temper_edge", "smithing_75": "master_temper",
                                  "smithing_100": "temper_mastery"})
        return c
    for t in ["dremora_lord", "ancient_dragon", "mehrunes_dagon"]:   # ① solo boss 仍須 0%(cap 保護 flat 加傷)
        srate = oneshot(apex_temper, t)
        flag = " ⚠破紅線(應為 0%)" if srate > 0.0 else " ✓存活"
        print(f"  solo {t:16} temper_power apex 秒殺 {srate:5.1%}{flag}")
    # ② 精英 oneshot 增幅(資訊列·**非紅線**·R128b 由 ⚠守衛降級):
    #    此增幅只在「低HP飽和 fixture」上才 ≤2pp —— 探針證實任何脫飽和精英(lich 等 0-物抗高HP·gap +29pp)
    #    都讓 temper flat(+5)有感,是「飽和函數」而非 temper_power 本質變強。R128 給 dremora/frost_troll
    #    物抗使其脫飽和,同理浮現。對「精英(非 boss·無 cap·可秒)」oneshot 有感=by-design(武器投資對硬敵本該有用);
    #    **真紅線 = temper flat 不破 solo cap → 由 ① 直接守**(且物抗只讓偷襲傷更小 → ① 更穩)。故此列僅印、不 ⚠。
    for t in ["dremora", "frost_troll"]:
        base = oneshot(apex_max, t)
        mod = oneshot(apex_temper, t)
        print(f"  精英 {t:18} apex_max {base:5.1%} → temper_power {mod:5.1%}(Δ{mod - base:+.1%}·資訊非紅線)")
    # ③ 群戰死亡率(對抗審查補):隔離 temper_power 邊際效應 —— 同淬鍊6 build,有/無 power。
    #    註:tempered glass_dagger apex 本就把 4-bandit 死亡率壓到 ~0.4%(既有 tempering+裝備,**非本輪引入**;
    #    舊 26.2% 紅線量的是「無淬鍊」apex,非真實最壞)。此處只驗 temper_power 的邊際不再壓垮。
    dr_notemper = rate(lambda: apex_max(temper=6), ['bandit'] * 4)   # 淬鍊6,factor 0
    dr_power = rate(apex_temper, ['bandit'] * 4)                     # 淬鍊6 + temper_power 0.25
    flag = " ⚠temper_power 邊際壓垮(>10pp)" if (dr_notemper - dr_power) > 0.10 else ""
    print(f"  4 bandit 死亡率(淬鍊6)  無power {dr_notemper:.1%} → +temper_power {dr_power:.1%}(Δ{dr_power - dr_notemper:+.1%}){flag}")

    print("\n== R92 fortify-dosed 覆核:攻擊向 fortify 藥(單瓶最強·potion_buff 取最強非疊加 R30)不破紅線 ==")
    print("   依 R30『放開→必過 sim』:強化力量/武器/潛行藥開放可釀;同 kind+param 取最強非相加(apply_buff)")
    print("   → 單瓶上限 strength~+15/skill~+19(含 fortify-alchemy 抬 brew factor);取 +20 為保守上界驗 solo 0% + 精英不增:")
    def apex_dosed():
        c = apex_max()
        c.potion_attr_bonus = {"strength": 20}              # 單瓶最強~+15(含 fortify-alchemy 增 brew factor);取 +20 保守上界
        c.potion_skill_bonus = {"sneak": 20, "blade": 20}   # 單瓶最強~+19;取 +20 保守上界
        stats.recompute_max_resources(c, gd)
        return c
    for t in ["dremora_lord", "vampire_lord", "ancient_dragon", "mehrunes_dagon"]:   # solo 仍須 0%(SOLO_SNEAK cap 夾 fortify)
        srate = oneshot(apex_dosed, t)
        flag = " ⚠破紅線(應為 0%)" if srate > 0.0 else " ✓存活"
        print(f"  solo {t:16} fortify-dosed 秒殺 {srate:5.1%}{flag}")
    # 精英 oneshot 增幅(資訊列·**非紅線**·R128b 同 R37 part② 降級):同理 —— 脫飽和精英(frost_troll 物抗20)
    #    上 fortify 加傷把 oneshot 補回是「飽和函數」非紅線;真紅線=fortify 不破 solo cap → 上方 solo 列直接守(仍 ⚠)。
    for t in ["dremora", "frost_troll"]:
        base = oneshot(apex_max, t)
        mod = oneshot(apex_dosed, t)
        print(f"  精英 {t:18} apex_max {base:5.1%} → fortify-dosed {mod:5.1%}(Δ{mod - base:+.1%}·資訊非紅線)")

    print("\n== P4 反制覆核(契約②):群體規模 → 潛近/隱遁機率陡降(>3 敵大減)==")
    relent = lambda: assassin(sneak=100, acrobatics=100, dual=True,
                              mastery_choices={"sneak_75": "relentless_shadow"})
    for n in (1, 2, 3, 4, 5):
        a = apex()
        foes = [combat.spawn_creature(gd, "bandit", RNG(i)) for i in range(n)]
        appr = C.stealth_approach_chance(a, foes, gd)
        van = C.vanish_chance(relent(), n, 2, gd)   # 連環踏影(免遞減)在 n 敵、已用 2 次
        print(f"  {n} 敵:潛近 {appr:5.1%}   連環踏影隱遁(used=2) {van:5.1%}")

    print("\n== P4 反制覆核(契約②):4 敵群戰死亡率(apex 仍須承受真實風險)==")
    print(f"  4 bandit       apex 死亡率 {rate(apex, ['bandit'] * 4):5.1%}")
    print(f"  2 bandit+2wolf apex 死亡率 {rate(apex, ['bandit', 'bandit', 'wolf', 'wolf']):5.1%}")

    # R186 守衛:輕甲 100 同層「風暴之舞 vs 幻影步(殘影連襲)」。R185 曾想削弱風暴之舞,被使用者否決;R186 改補強幻影步。
    # 設計共識:風暴之舞=物理近戰群王者(反擊限物理近戰·R145);幻影步=閃過任何敵攻(含元素/法術)凝殘影 → 連襲。
    # ⚠ 如實性:首版(傷害 0.8·無 +0.06)幻影步只在「純元素群」勝出;使用者拍板「兩者都做」(傷害 1.0+保留 +0.06)後,
    #    本守衛構築:物理近戰/弩手群風暴之舞仍優,遠程3/純元素/冰魂/混合群幻影步勝。判定列仍只守兩端
    #    (物理近戰→風暴之舞、純元素→幻影步),其餘列只印數字不下判定(資訊,供之後調旋鈕時對照)。
    # 本 sim 的 apex 刺客不選輕甲里程碑 → 固定量一次;守衛構築(輕甲100+雜技100,無裝甲)比完整寫實構築脆。
    print("\n== R186 守衛:輕甲100 風暴之舞 vs 幻影步(判定:物理近戰→風暴之舞、純元素群→幻影步;資訊列不判定)==")
    _lithe = {"light_armor_50": "lithe_evasion"}
    _storm = lambda: assassin(light_armor=100, acrobatics=100, mastery_choices={**_lithe, "light_armor_100": "storm_dance"})
    _phant = lambda: assassin(light_armor=100, acrobatics=100, mastery_choices={**_lithe, "light_armor_100": "phantom_step"})
    for gname, gids, home, n in (("4 bandit(物理近戰)", ["bandit"] * 4, "storm", 500),
                                 ("2 bandit+2 wolf(物理近戰)", ["bandit", "bandit", "wolf", "wolf"], "storm", 500),
                                 ("4 moor_witch(純元素)", ["moor_witch"] * 4, "phantom", 500),
                                 ("4 maormer_raider(遠程)", ["maormer_raider"] * 4, None, 300),
                                 ("4 ice_wraith(冰)", ["ice_wraith"] * 4, None, 300),
                                 ("2 moor_witch+2 bandit(混合)", ["moor_witch", "moor_witch", "bandit", "bandit"], None, 300)):
        rs, rp = rate(_storm, gids, n=n), rate(_phant, gids, n=n)
        if home == "storm":      # 物理近戰:風暴之舞須不劣於幻影步(否則幻影步搶了它的招牌地盤)
            flag = " ✓各擅勝場" if rs <= rp else " ⚠幻影步搶了風暴之舞的物理近戰地盤"
        elif home == "phantom":  # 純元素群:幻影步須贏風暴之舞(否則幻影步退回「被上限遮蔽的死選項」)
            flag = " ✓各擅勝場" if rp < rs else " ⚠幻影步贏不了純元素群(淪為死選項)"
        else:
            flag = "  (資訊·不判定)"
        print(f"  {gname:26} 風暴之舞 {rs:5.1%}   幻影步 {rp:5.1%}{flag}")

    # R187 守衛:雜技 100「借風騰挪」(wind_step)vs 未選 vs 凌空奇襲(aerial_ambush)——閃避加成已撐滿的雜技閃避線構築
    # (改前凌風身法 +0.06 被 EVASION_BONUS_CAP 遮蔽成 0;改後借風騰挪的 +0.06 仍被 cap 擋→不繞上限,效果來自「誤中另一名敵人」)。
    # stam=True:普攻也耗體(借風騰挪每次耗 6 體力,長戰多敵會吃光體力;無此建模會高估)。判定:借風騰挪不得比「未選」更差超過 3pp
    # (回歸守衛);凌空奇襲在輕構築只有約 2~3pp、完整構築惰性(R187 設計代理實測)——僅供對照。
    # ⚠ 已知(設計代理量測):完整武僧打鬼火×8 借風騰挪比改前凌風身法差(體力稅);輕構築此守衛看不到,屬資訊,見 handoff R187。
    print("\n== R187 守衛:雜技100 借風騰挪 vs 未選 vs 凌空奇襲(閃避已撐滿的雜技線構築·普攻耗體;判定:借風騰挪不得比未選更差>3pp)==")
    _acro = {"acrobatics_25": "tumble_basics", "acrobatics_50": "tumbler", "acrobatics_75": "evasion", "light_armor_50": "lithe_evasion"}
    _mk = lambda opt: (lambda: assassin(light_armor=100, acrobatics=100,
                                        mastery_choices={**_acro, **({"acrobatics_100": opt} if opt else {})}))
    for gname, gids in (("4 bandit", ["bandit"] * 4), ("2 bandit+2 wolf", ["bandit", "bandit", "wolf", "wolf"]),
                        ("5 wolf(圍攻)", ["wolf"] * 5), ("4 moor_witch(純元素)", ["moor_witch"] * 4),
                        ("4 ice_wraith(冰)", ["ice_wraith"] * 4), ("4 maormer_raider(遠程)", ["maormer_raider"] * 4),
                        ("2 moor_witch+2 bandit(混合)", ["moor_witch", "moor_witch", "bandit", "bandit"]),
                        ("1 dremora_lord(solo)", ["dremora_lord"])):
        r0, ra, rm = (rate(_mk(o), gids, n=500, stam=True) for o in (None, "aerial_ambush", "wind_step"))
        flag = " ✓不劣於未選" if rm <= r0 + 0.03 else " ⚠借風騰挪反比未選更差"
        print(f"  {gname:28} 未選 {r0:5.1%}   凌空奇襲 {ra:5.1%}   借風騰挪 {rm:5.1%}{flag}")

    r242_guard_section()
    r243_agility_guard_section()
