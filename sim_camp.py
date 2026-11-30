"""R231 階段 1:紮營風險基線量測(零機制;手動跑:PYTHONPATH=. python3 sim_camp.py [n=40];約 1 分鐘;print-only,不接 check.sh)
R231 階段 3:`PYTHONPATH=. python3 sim_camp.py meal`(約 1 分鐘)= 旅店「飽食」×F 對 A1 門口紮營的影響表(見檔尾 meal_main;改 meals.REST_MULT / MEAL_HOURS 後跑)。

問題(Fable 審查提案 A1「讓不安全的地方休息不安全」):野外 / 地城門口休息,每 8 小時一段判定遭襲 p = k × world.encounter_chance,
k 該取多少、遭襲要有多痛?沒量過不能拍 k —— 這支工具只量,不改任何規則。

狀態(階段 2):A1 已實作為 `tesrpg/systems/camp.py`(K_AMBUSH = 0.5 = 本檔量到的中階戰士「無差異點」;單隻在地敵人;安頓期前 8 個累計紮營小時風險 ×0.5)。
本檔仍是獨立量測工具(公式在 `cell` / `chain`,不呼叫 camp.py);改 K_AMBUSH / 安頓期 / 段長後,要重跑本檔對照「中階三條路是否仍各有理由」。
`tests/test_camp_r231.py` 鎖死:本檔的段中點 SLEEP_MID == camp.checkpoint、白天 camp.p8 == 0.5 × encounter_chance 且 0.5 在 K_VALUES(改 K_AMBUSH 會紅,逼你回來對照)。

量什麼:整趟地城(沿用 sim_dungeon:所有怪格 + boss;生命 / 體力 / 法力跨戰鬥攜帶;玩家政策同 sim_builds)清完後,英雄還剩多少資源;
在那個狀態遭襲(單隻在地敵人 = 與 world.travel 同一個 combat.random_encounter、地點生態、max_danger = 該處危險度 + 1)的後果,
依「已睡幾小時」恢復後的狀態(rest_outcome 單一出處):死亡率、每次遭襲的損血(占最大生命 %)與耗藥(治療藥水件數)。
比較(清完地城後怎麼回復):
  今天   門口睡 24 小時:休息事件擲一次(camp_ambush 野狼);R231 階段 1b 起事件發生在休息中途(第 hours // 2 小時)→ 打的是睡了 12 小時的英雄
         (階段 1b 之前是先全部回復才擲事件 → 打的是睡飽的英雄,這個基線曾是 0%;使用者:「休息中途打的不該是完全恢復的英雄」)
  A1     門口睡 24 小時:三個 8 小時段各擲 p = k × encounter_chance(危險度);被襲只結算已睡時數(取段中 4 / 12 / 20 小時)
  走回   走回最近的旅店:每跳 p = encounter_chance(取兩端較險,R144),敵人上限 = 該跳「目的地」危險度 + 1(world.travel 實際行為);跳間不休息
  鄰地   先走一跳到最近的鄰地再紮營 24 小時(A1 的空間繞法;鄰地若是聚落 = 等於走回旅店)
  群     敏感度:A1 改用敵群(combat.random_encounter_group;main.action_explore 同款,危險度越高越成群)
  旅店   零風險(對照)

已知限制(讀數時要記得):
  ‧ sim_builds 的構築 fixture 都是終局構築(level 1 但技能 / 裝備 / 里程碑齊全;抽敵等級取 30)。為了看「伏擊真正會痛的人」,本檔另加一個中階戰士
    (level 15、技能 40~45、屬性 50~60、鋼裝、3 瓶治療藥水;抽敵等級 15;清危險度 2~4 地城)—— 只有這一個中階樣本,不是全部中階構築,讀數要保守;沒有中階法師 / 潛行。
  ‧ 只算白天(夜間遭遇率 +0.10);不含坐騎 / 隱形 / 同伴守夜等減免;被襲後的戰鬥沿用 sim_dungeon.fight 的政策(含調息、治療藥水),不模擬逃跑。
  ‧ 耗藥只有帶治療藥水的構築(近戰 / 潛行 / 徒手 / 聖騎等,sim_builds._MELEE_POT_BUILDS)會有;法師沒帶藥水,代價體現在損血與法力。
"""
import copy
import statistics as S
import sys
from multiprocessing import Pool

import sim_builds as SB
import sim_dungeon as SD
from tesrpg import main as M
from tesrpg.rng import RNG
from tesrpg.systems import combat, dungeoncrawl, inventory, stats, world

gd = SB.gd
SPECS = SD.SPECS
BUILDS_END = ["warrior_1H", "monk", "assassin", "mage_fire", "paladin"]   # 近戰前排 / 徒手 / 潛行 / 法師 / 聖騎(皆為 sim_builds 完整構築 = 終局)
BUILDS_MID = ["mid_warrior"]                                                # 中階戰士(本檔自建,見 make_mid_warrior)
DANGERS_END = (3, 4, 5, 6)
DANGERS_MID = (2, 3, 4)
PER_DANGER = 3                    # 終局構築:每個危險度取幾座地城(等距取樣,決定性)
PER_DANGER_MID, RUNS_MID = 5, 150  # 中階戰士清完率低(危險度 3 約三到七成)→ 多取地城、多跑幾組,才湊得到 STATES 組終態
def enc_level(build):
    """抽敵用的玩家等級:終局 fixture 是 level 1 但構築是終局(抽怪吃 min_level)→ 取 30;中階戰士 level 15。"""
    return 15 if build.startswith("mid_") else 30

SLEEP_MID = (4, 12, 20)           # 三個 8 小時段的中點(已睡小時)
K_VALUES = (0.25, 0.5, 1.0)
STATES = 24                       # 每格取前幾組「清完地城」的終態做遭襲實驗
DRAWS = 6                         # 每個終態、每個時點抽幾次敵人
HOUR = 12                         # 白天(夜間遭遇率 +0.10)
POTION = "healing_potion"
CAMP_AMBUSH_PER_REST = 0.10       # 今天:地城門口每次休息動作遭 camp_ambush 的機率(0.25 × 權重 4 / 10;野外約 7.7%,見 handoff R231)


def make_mid_warrior():
    """中階鋼裝戰士:level 15、技能 40~45、屬性 50~60、鋼劍 + 鋼甲 + 鋼盾(本檔自建的樣本;政策借 warrior_1H 的 _attack_act)。"""
    c = SB.build_character(gd, name="鋼", sex="male", race="nord", birthsign="warrior", class_id="warrior")
    c.level = 15
    c.skills.update(blade=45, heavy_armor=40, block=40, smithing=30, athletics=35)
    c.attributes.update(strength=60, endurance=60, agility=50)
    c.weapon = "steel_sword"
    inventory.add_item(c, "steel_sword", 1)
    SB._equip_set(c, "steel")
    inventory.add_item(c, "steel_shield", 1)
    inventory.equip_armor(c, gd, "steel_shield")
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


SB._POLICY["mid_warrior"] = SB._POLICY["warrior_1H"]        # 借用既有政策(fork 的子行程繼承)
SB._MELEE_POT_BUILDS.add("mid_warrior")


def make_build(build):
    if build == "mid_warrior":
        c = make_mid_warrior()
        inventory.add_item(c, POTION, 3)
        stats.recompute_max_resources(c, gd, restore_full=True)
        c.fatigue = c.max_fatigue
        return c
    c = SB.BUILDS[build]()
    if build in SB._MELEE_POT_BUILDS:
        inventory.add_item(c, POTION, SB._COMBAT_POTIONS)
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.fatigue = c.max_fatigue
    return c


def run_dungeon(build, dkey, seed):
    """整趟地城(同 sim_dungeon.one_run):清完回傳角色,沒清完回 None。"""
    spec = SPECS[dkey]
    grid = dungeoncrawl.generate(spec, gd, RNG(seed * 7 + 3))
    mobs = [cell["enemies"] for layer in grid["layers"] for row in layer for cell in row
            if cell["type"] == dungeoncrawl.MONSTER]
    c = make_build(build)
    for i, ids in enumerate(mobs):
        if SD.fight(c, build, ids, seed * 1009 + i) != "win" or c.health <= 0:
            return None
    won = SD.fight(c, build, [SD.spawn_boss(spec, RNG(seed * 13 + 5))], seed * 1009 + 999, max_rounds=120) == "win"
    return c if won and c.health > 0 else None


def slept(c, hours):
    """睡了 hours 小時後的角色複本(rest_outcome 是 main.action_rest 的單一出處)。"""
    c2 = copy.deepcopy(c)
    if hours:
        out = M.rest_outcome(c2, gd, hours)
        c2.fatigue, c2.health, c2.magicka = out["fatigue"], out["health"], out["magicka"]
    return c2


def ambush(c, build, hours, cap, biome, seed, group=False):
    """在睡了 hours 小時的狀態遭襲。回 (死亡?, 損血占最大生命, 耗藥件數)。"""
    c2 = slept(c, hours)
    rng = RNG(seed)
    lvl = enc_level(build)
    foes = (combat.random_encounter_group(gd, lvl, rng, max_danger=cap, biome=biome) if group
            else [combat.random_encounter(gd, lvl, rng, max_danger=cap, biome=biome)])
    hp0, pot0 = c2.health, inventory.count_item(c2, POTION)
    res = SD.fight(c2, build, foes, seed * 31 + 7)
    return (res == "dead", (hp0 - max(0.0, c2.health)) / c2.max_health, pot0 - inventory.count_item(c2, POTION))


def lethality(states, build, hours, cap, biome, seed0, group=False):
    """跨終態與抽敵的平均 (死亡率, 損血, 耗藥)。"""
    rows = [ambush(c, build, hours, cap, biome, seed0 + si * 101 + d, group)
            for si, c in enumerate(states) for d in range(DRAWS)]
    return tuple(S.mean(r[i] for r in rows) for i in range(3))


def chain(p_and_l):
    """多個獨立的 (遭襲機率, 遭襲時死亡率) 依序發生:至少死一次的機率。"""
    alive = 1.0
    for p, l in p_and_l:
        alive *= 1 - p * l
    return 1 - alive


def cell(task):
    build, dkey, n_runs, path, nbr = task        # path = [(節點, 危險度, 生態)...] 走回旅店;nbr = 最近的鄰地
    spec = SPECS[dkey]
    loc = gd.world["locations"][dkey]
    d, biome = int(loc.get("danger", spec["danger"])), loc.get("biome")
    states = []
    for s in range(n_runs):
        c = run_dungeon(build, dkey, s)
        if c is not None:
            states.append(c)
        if len(states) >= STATES:
            break
    if not states:
        return {"build": build, "dkey": dkey, "danger": d, "n": n_runs, "clears": 0}
    st = lambda f: S.mean(f(c) for c in states) * 100
    out = {"build": build, "dkey": dkey, "danger": d, "n": n_runs, "clears": len(states),
           "hp": st(lambda c: c.health / c.max_health), "fat": st(lambda c: c.fatigue / max(1, c.max_fatigue)),
           "mag": st(lambda c: c.magicka / max(1, c.max_magicka))}
    # 今天(R231 階段 1b 起):休息事件發生在休息中途 → 打的是睡了 12 小時(24 // 2)的英雄;敵人固定一頭野狼(camp_ambush)
    wolf = [SD.fight(slept(c, 12), build, ["wolf"], 5000 + si * 7 + dd) == "dead" for si, c in enumerate(states) for dd in range(DRAWS)]
    out["today"] = S.mean(wolf) * CAMP_AMBUSH_PER_REST
    # A1:門口睡 24 小時,三個 8 小時段(單隻 / 敵群)
    p_enc, cap = world.encounter_chance(d, HOUR), d + 1
    single = [lethality(states, build, h, cap, biome, 1000 + h) for h in SLEEP_MID]
    group = [lethality(states, build, h, cap, biome, 1500 + h, group=True) for h in SLEEP_MID]
    for k in K_VALUES:
        out[f"a1_{k}"] = chain([(k * p_enc, l[0]) for l in single])
    out["grp_0.5"] = chain([(0.5 * p_enc, l[0]) for l in group])
    out["hit_0.5"] = 1 - (1 - 0.5 * p_enc) ** 3
    out["amb_per_24h_0.5"] = 3 * 0.5 * p_enc                              # 每 24 小時的期望遭襲次數
    out["loss"] = S.mean(l[1] for l in single) * 100                       # 每次遭襲平均損血(占最大生命 %)
    out["pots"] = S.mean(l[2] for l in single)                             # 每次遭襲平均耗藥
    out["grp_loss"] = S.mean(l[1] for l in group) * 100
    out["grp_pots"] = S.mean(l[2] for l in group)
    # 走回最近的旅店:每跳 p = encounter_chance(max(前一點, 這一點)),敵人上限 = 這一點危險度 + 1,跳間不休息(保守)
    hops, prev = [], d
    for node, nd, nb in path:
        hops.append((world.encounter_chance(max(prev, nd), HOUR), lethality(states, build, 0, nd + 1, nb, 2000 + len(hops) * 17)))
        prev = nd
    out["walk"] = chain([(p, l[0]) for p, l in hops])
    quiet = 1.0
    for p, _l in hops:
        quiet *= 1 - p
    out["walk_hit"] = 1 - quiet                                            # 走回途中至少遭遇一次的機率
    # 鄰地紮營:先走一跳到最近的鄰地,再在那裡睡 24 小時(A1,k = 0.5)
    node, nd, nb = nbr
    hop = (world.encounter_chance(max(d, nd), HOUR), lethality(states, build, 0, nd + 1, nb, 3000)[0])
    p2 = world.encounter_chance(nd, HOUR)
    camp = [(0.5 * p2, lethality(states, build, h, nd + 1, nb, 3100 + h)[0]) for h in SLEEP_MID]
    out["nbr"] = chain([hop] + camp)
    out["nbr_danger"] = nd
    return out


def plan(dkey, probe):
    """該地城到最近旅店的路徑 [(節點, 危險度, 生態)...] 與最近的鄰地(危險度最低、同危險度取最近)。"""
    locs = gd.world["locations"]
    inns = {lid for lid, dd in locs.items() if "inn" in (dd.get("services") or dd.get("actions") or [])}
    probe.location_id = dkey
    reach = world.routes_from(probe, gd, caution="off")
    cand = [(h, lid) for lid, (_hops, h) in reach.items() if lid in inns]
    _h, inn = min(cand)
    path = world.route_to(probe, gd, inn, caution="off")
    node = lambda n: (n, int(locs[n].get("danger", 0)), locs[n].get("biome"))
    nbrs = [n for n in locs[dkey].get("links", {}) if n in locs]
    best = min(nbrs, key=lambda n: (int(locs[n].get("danger", 0)), locs[dkey]["links"][n]))
    return [node(n) for n in path], node(best)


def _has_inn_route(dkey, probe):
    """從該地城走得到旅店(奧布利維翁位面這類只能經傳送門離開的地方不算)。"""
    locs = gd.world["locations"]
    probe.location_id = dkey
    reach = world.routes_from(probe, gd, caution="off")
    return any("inn" in (locs[lid].get("services") or locs[lid].get("actions") or []) for lid in reach)


def pick_dungeons(probe, dangers, per_danger=PER_DANGER):
    out = []
    for d in dangers:
        ids = sorted(k for k, s in SPECS.items() if int(s["danger"]) == d and k in gd.world["locations"]
                     and _has_inn_route(k, probe))
        idx = sorted({round(i * (len(ids) - 1) / max(1, per_danger - 1)) for i in range(per_danger)})
        out += [ids[i] for i in idx]
    return out


def main(n_runs=40):
    probe = SB.BUILDS["warrior_1H"]()
    groups = [("終局構築", BUILDS_END, DANGERS_END, PER_DANGER, n_runs), ("中階戰士", BUILDS_MID, DANGERS_MID, PER_DANGER_MID, RUNS_MID)]
    picks = {name: pick_dungeons(probe, dangers, per) for name, _b, dangers, per, _n in groups}
    plans = {dk: plan(dk, probe) for dks in picks.values() for dk in dks}
    tasks = [(b, dk, runs, *plans[dk]) for name, builds, _d, _p, runs in groups for dk in picks[name] for b in builds]
    with Pool(min(20, len(tasks))) as pool:
        res = pool.map(cell, tasks, chunksize=1)
    hops = [len(plans[dk][0]) for dk in plans]
    print(f"== R231 紮營風險基線(清完整趟地城後;每格 ≤ {STATES} 組終態 × {DRAWS} 次抽敵;只算白天)==")
    print(f"取樣地城 {len(plans)} 座(終局構築:危險度 {'/'.join(map(str, DANGERS_END))} 各 {PER_DANGER} 座;中階戰士:{'/'.join(map(str, DANGERS_MID))} 各 {PER_DANGER_MID} 座);"
          f"到最近旅店 {min(hops)}~{max(hops)} 跳。抽敵等級:終局 30 / 中階 15。")
    agg = {}                                              # (群, 危險度) -> [line...]
    print("\n[表一] 清完地城的狀態與死亡率(%)")
    print(f"{'群':>6}{'危險度':>5}{'構築':>12}{'清完 n':>8}{'剩 生命/體力/法力 %':>22}{'今天':>7}{'A1 k=.25':>10}{'k=.5':>7}{'k=1':>7}{'群 k=.5':>9}{'走回':>7}{'鄰地.5':>8}")
    for name, builds, dangers, _p, _n in groups:
        for d in dangers:
            for b in builds:
                rows = [r for r in res if r["danger"] == d and r["build"] == b]
                if not rows:
                    continue
                got = [r for r in rows if r["clears"]]
                if not got:
                    print(f"{name:>6}{d:>5}{b:>12}{'0':>8}   (清不完:此構築打不過這個危險度,不列)")
                    continue
                tot = sum(r["clears"] for r in got)
                w = lambda key: sum(r[key] * r["clears"] for r in got) / tot
                line = {k: w(k) for k in ("hp", "fat", "mag", "hit_0.5", "amb_per_24h_0.5", "today", "a1_0.25", "a1_0.5", "a1_1.0", "grp_0.5",
                                          "walk", "walk_hit", "nbr", "loss", "pots", "grp_loss", "grp_pots")}
                line["b"], line["n"] = b, tot
                agg.setdefault((name, d), []).append(line)
                print(f"{name:>6}{d:>5}{b:>12}{tot:>8}{line['hp']:>8.0f}/{line['fat']:>3.0f}/{line['mag']:>3.0f}{line['today'] * 100:>10.1f}{line['a1_0.25'] * 100:>10.1f}"
                      f"{line['a1_0.5'] * 100:>7.1f}{line['a1_1.0'] * 100:>7.1f}{line['grp_0.5'] * 100:>9.1f}{line['walk'] * 100:>7.1f}{line['nbr'] * 100:>8.1f}")
    print("\n[表二] 遭襲有多痛(門口睡 24 小時,A1 k=.5)")
    print(f"{'群':>6}{'危險度':>5}{'構築':>12}{'遭襲率%':>9}{'每 24h 期望襲':>14}{'每襲損血%':>10}{'每襲耗藥':>9}{'敵群:損血%':>12}{'耗藥':>6}")
    for name, _b, dangers, _p, _n in groups:
        for d in dangers:
            for line in agg.get((name, d), []):
                print(f"{name:>6}{d:>5}{line['b']:>12}{line['hit_0.5'] * 100:>9.0f}{line['amb_per_24h_0.5']:>14.2f}{line['loss']:>10.1f}{line['pots']:>9.2f}{line['grp_loss']:>12.1f}{line['grp_pots']:>6.2f}")
    print("\n[各群各危險度,構築平均]")
    for name, _b, dangers, _p, _n in groups:
        for d in dangers:
            lines = agg.get((name, d))
            if not lines:
                continue
            m = lambda key: S.mean(x[key] for x in lines)
            print(f"  {name} 危險度 {d}:死亡率 今天 {m('today') * 100:.1f} · A1 k=.25 {m('a1_0.25') * 100:.1f} / .5 {m('a1_0.5') * 100:.1f} / 1 {m('a1_1.0') * 100:.1f} · 敵群 k=.5 {m('grp_0.5') * 100:.1f}"
                  f" · 走回旅店 {m('walk') * 100:.1f}(至少遭遇一次 {m('walk_hit') * 100:.0f}%)· 鄰地紮營 {m('nbr') * 100:.1f}"
                  f" ‖ 遭襲率 k=.5 {m('hit_0.5') * 100:.0f}% · 每襲損血 {m('loss'):.1f}% / 耗藥 {m('pots'):.2f} · 清完後剩生命 {m('hp'):.0f}%")
    print("\n讀法:死亡率看「A1 有沒有把門口睡變成危險」;損血 / 耗藥看「遭襲是不是一筆真的成本」(耗藥 × 治療藥水價 = 金幣約當,拿去和旅店 10 金比;損血為負 = 聖騎自癒蓋過傷害);"
          "走回旅店的敵人強度被目的地危險度封頂(world.travel 取兩端較險算機率、但以目的地算敵人上限),所以走回通常比門口睡安全。")


# --- R231 階段 3:飽食 ×F 對 A1 的影響(`sim_camp.py meal`)-----------------------------------------------------------------
# 做法:沿用中階戰士終態 + lethality + chain;飽食 ×F = 休息「等效時數」×F(窗口內)。睡到全滿所需的實際時數 = 24 / F(窗口不夠長則更久),
# 風險逐小時累積(段長 / 8 的冪),每段遭襲時的狀態 = 睡了(段中點 + 窗口內加成)等效小時。F = 1.0 必須等於上面 A1 k=.5 的鏈(同 DRAWS 時逐位數對上)。
# 不含安頓期 ×0.5 與旅行同組規避(與本檔其餘表同口徑,偏保守)。
MEAL_SCEN = [(1.0, 24), (1.25, 24), (1.5, 24), (2.0, 24), (1.5, 12), (1.5, 6), (2.0, 12)]   # (飽食倍率 F, 開始睡時窗口剩幾小時 L);L = 24 = 剛吃完
MEAL_FS = tuple(sorted({f for f, _ in MEAL_SCEN}))      # 出貨值 meals.REST_MULT 必須在內(tests/test_meals_r231 鎖;改它要回來重量,同 K_AMBUSH 的做法)
MEAL_K = 0.5                                            # 同出貨的 camp.K_AMBUSH
MEAL_DRAWS = 40                                         # 每終態抽敵次數(基線的 6 次對小機率太吵)


def meal_eff(t, F, L):
    """實際睡了 t 小時、窗口剩 L 小時 → 等效已睡小時(只有窗口內的部分 ×F)。"""
    return t + (F - 1) * min(t, L)


def meal_real_needed(F, L, H=24.0):
    return H / F if L >= H / F else H - (F - 1) * L


def meal_segments(F, L, H=24.0):
    """(段長小時, 該段中點的等效已睡小時)。F = 1 時等於 SLEEP_MID 的三段 (8, 4) (8, 12) (8, 20)。"""
    real, start, out = meal_real_needed(F, L, H), 0.0, []
    while start < real - 1e-9:
        end = min(start + 8.0, real)
        out.append((end - start, meal_eff((start + end) / 2, F, L)))
        start = end
    return out


def meal_cell(task):
    build, dkey, n_runs, path, nbr = task
    spec = SPECS[dkey]
    loc = gd.world["locations"][dkey]
    d, biome = int(loc.get("danger", spec["danger"])), loc.get("biome")
    states = []
    for s in range(n_runs):
        c = run_dungeon(build, dkey, s)
        if c is not None:
            states.append(c)
        if len(states) >= STATES:
            break
    if not states:
        return {"danger": d, "clears": 0, "dkey": dkey}
    p_enc, cap = world.encounter_chance(d, HOUR), d + 1
    out = {"danger": d, "clears": len(states), "dkey": dkey}
    for F, L in MEAL_SCEN:
        pl, quiet = [], 1.0
        for ln, ef in meal_segments(F, L):
            lethal = lethality(states, build, ef, cap, biome, 1000 + int(round(ef)))[0]
            p = 1 - (1 - MEAL_K * p_enc) ** (ln / 8.0)
            pl.append((p, lethal))
            quiet *= 1 - p
        out[f"a1_{F}_{L}"] = chain(pl)
        out[f"hit_{F}_{L}"] = 1 - quiet
        out[f"hrs_{F}_{L}"] = meal_real_needed(F, L)
    hops, prev = [], d
    for node, nd, nb in path:
        hops.append((world.encounter_chance(max(prev, nd), HOUR), lethality(states, build, 0, nd + 1, nb, 2000 + len(hops) * 17)))
        prev = nd
    out["walk"] = chain([(p, l[0]) for p, l in hops])
    return out


def meal_main():
    global DRAWS
    DRAWS = MEAL_DRAWS                                   # fork 前設定,子行程繼承
    probe = SB.BUILDS["warrior_1H"]()
    picks = pick_dungeons(probe, DANGERS_MID, PER_DANGER_MID)
    plans = {dk: plan(dk, probe) for dk in picks}
    tasks = [("mid_warrior", dk, RUNS_MID, *plans[dk]) for dk in picks]
    with Pool(min(20, len(tasks))) as pool:
        res = pool.map(meal_cell, tasks, chunksize=1)
    print(f"== 飽食 ×F × A1(k={MEAL_K},中階戰士,清完地城後門口睡到全滿)==")
    print(f"取樣地城 {len(tasks)} 座;每座 ≤ {STATES} 組終態 × {DRAWS} 次抽敵;段長 8 小時、風險逐小時累積;L = 開始睡時飽食剩餘小時(24 = 剛吃完)\n")
    keys = [f"{F}/{L}" for F, L in MEAL_SCEN]
    for title, pre, fmt, mul in (("死亡率 %", "a1", "{:>9.2f}", 100), ("至少遭襲一次的機率 %", "hit", "{:>9.1f}", 100),
                                 ("睡到全滿所需實際小時", "hrs", "{:>9.1f}", 1)):
        print(f"[{title}](欄 = F/L;1.0/24 = 今天的 A1)")
        print(f"{'危險度':>5}{'清完 n':>8}" + "".join(f"{k:>9}" for k in keys) + (f"{'走回旅店':>10}" if pre == "a1" else ""))
        for d in DANGERS_MID:
            got = [r for r in res if r["danger"] == d and r["clears"]]
            if not got:
                print(f"{d:>5}  (清不完)")
                continue
            tot = sum(r["clears"] for r in got)
            w = lambda key: sum(r[key] * r["clears"] for r in got) / tot
            row = f"{d:>5}{tot:>8}" + "".join(fmt.format(w(f"{pre}_{F}_{L}") * mul) for F, L in MEAL_SCEN)
            if pre == "a1":
                row += f"{w('walk') * 100:>10.2f}"
            print(row)
        print()
    print("[相對今天(1.0/24)的死亡率比]")
    print(f"{'危險度':>5}" + "".join(f"{k:>9}" for k in keys))
    for d in DANGERS_MID:
        got = [r for r in res if r["danger"] == d and r["clears"]]
        if not got:
            continue
        tot = sum(r["clears"] for r in got)
        w = lambda key: sum(r[key] * r["clears"] for r in got) / tot
        base = w("a1_1.0_24")
        print(f"{d:>5}" + "".join(f"{w(f'a1_{F}_{L}') / base:>9.2f}" for F, L in MEAL_SCEN))
    print("\n讀法:死亡率比 = 飽食讓門口紮營的死亡風險降到今天的幾成;對照「走回旅店」欄看紮營是否變得比走回去更安全(有飽食時是設計內的備戰回報,旅店仍是 0%)。"
          "樣本限制同本檔其餘表(只有一個中階戰士樣本;危險度 3 只有 1 座地城;危險度 4 清不完)——量級可信,小數點不可信。")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "meal":
        meal_main()
    else:
        main(int(sys.argv[1]) if len(sys.argv) > 1 else 40)
