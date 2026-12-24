# 恢復 75 / 聖化領域重新設計 —— 進行中紀錄(2026-12-24)

> **狀態**:使用者 2026-12-24「評估恢復 75、聖化領域」→ 量完現況、粗量了第一輪點子 → 「先收尾,恢復 75、聖化領域 下次做」。
> **程式一律未動,沒有任何拍板**;還沒出紙面,顧問與 Fable 都還沒派。
> **接續**:`/design-node 恢復 75`,從第 3 步「出方案」開始。第 1、2 步(現況、量測)不必重做;附錄的腳本存回暫存目錄就能用。

## 1. 現況:兩側都等於沒選,聖化領域不值得放

| | 內容 | 為什麼沒感覺 |
|---|---|---|
| A 聖光·溢盾 | 溢出的治療 60% 變護盾(上限半條血,4 回合) | 給的是**護甲值**:重甲早已接近 85% 減傷上限,法術傷害又不吃護甲;重甲構築也幾乎不會溢出治療 |
| B 聖化壁壘 | 聖化領域的減傷 20% → 30% | 加強的是一道不值得放的法術 |
| 聖化領域(法術) | 花一回合,3 回合內受到的傷害 −20% | 一次省下 0.2 × 3 = 0.6 回合的傷害(壁壘 0.9),卻要花掉整整一回合;戰鬥拖長反而多挨打 |

**終局構築**(每格 40 場,期望剩血 %,每欄取最好的打法;差 5 個百分點內當誤差):

| 構築 · 敵人 | 不選 | 溢盾 | 壁壘 | 一直維持聖化領域(不選 / 壁壘) |
|---|---|---|---|---|
| 聖騎士(意志 80)· 融合法王 | 91 | 91 | 91 | 67 / 70 |
| 聖騎士(意志 100)· 上古龍 | 97 | 94 | 97 | 80 / 80 |
| 雙手戰士 · 上古龍 | 93 | 93 | 93 | 68 / 69 |
| 火法師 · 融合法王 | 86 | 86 | 86 | 68 / 81 |

開戰前先放好聖化領域(地城隔壁格,少一回合)也沒有比較好:聖騎士打融合法王 87 對 91。推測是先花掉 17 點法力(總共 80)、之後少補一次血,沒有驗證。

**中期構築**(恢復剛到 75、黑檀或鋼裝,真的有壓力;勝率 % / 期望剩血 %,每種敵人 10 場;誤差粗估:首領組約 ±10、成對約 ±5 個百分點):

| 構築 | 場面 | 不選 | 溢盾 | 壁壘 |
|---|---|---|---|---|
| 聖騎士(單人) | 12 隻活物首領 | 71 / 40 | 71 / 42 | 71 / 40 |
| | 5 隻不死首領 | 98 / 71 | 100 / 74 | 98 / 71 |
| | 一般怪成對 | 100 / 83 | 100 / 89 | 98 / 84 |
| 治療師 + 兩名同伴 | 12 隻活物首領 | 89 / 74 | 93 / 80 | 89 / 74 |
| | 5 隻不死首領 | 94 / 83 | 100 / 90 | 94 / 83 |
| | 一般怪成對 | 100 / 92 | 100 / 90 | 100 / 92 |

- 唯一看起來有作用的是「治療師 + 溢盾」(剩血 +6~7,接近誤差),而且是純數值。壁壘每一格都和不選一樣。
- 溢盾對治療師原本看起來有 +12~16,那是因為「定期補滿」的打法只給了溢盾那一欄;補公平後剩一半。

## 2. 查到的事實(下次不用再查)

- 能選這個節點的人:治療師職業(最早拿到)、聖騎士、順手把恢復練上來的法師與戰士。
- **恐懼 / 麻痺讓你少動 2~4% 的回合,同伴幾乎 0%**;持續傷害(中毒、流血、灼燒)只佔受到傷害的 0~4%。
- 治療溢出:火法師 62%、治療師 52~54%,重甲構築 0~1%。一般戰鬥一場補血不到一次,只有終王會補 2~5 次。
- 不死敵:164 種怪裡 20 種;72 座地城有 43 座會出現、13 座過半,72 個首領裡 12 個是不死。
- 終局構築打一般首領剩血都在 86% 以上,看不出點子的差別 → 比點子要用中期夾具,再補終王。
- 使用者沒有直接評論過這兩個選項或這道法術。拍板過的是聖騎士的身份:「反死靈聖光 + 守護庇佑」(R122),以及「治療永不傷活物」(R123)。

## 3. 第一輪粗量(終局構築,30~40 場,只看方向;還沒用中期夾具量)

期望剩血 %(達貢為勝率 %)。聖騎士只試了一套打法。

| 點子 | 聖騎士 融合法王 / 魔人×4 | 火法師 融合法王 | 治療師帶隊 融合法王 / 達貢 | 聖騎士帶兩名同伴 達貢 | 讀法 |
|---|---|---|---|---|---|
| 不選 | 90 / 95 | 86 | 77 / 90 | 22 | |
| 溢出的治療變成**吸收盾**(什麼傷害都擋,上限半條血) | 97 / 100 | 93 | 未量 | 未量 | 有感;重甲與對法術終於有用 |
| 同上,上限四分之一條血 | 96 / 96 | 88 | 未量 | 未量 | 較溫和 |
| **治療術順便鋪聖地**(不必另外花一回合) | 92 / 97 | 97 | 89 / 100(全隊版) | 32(全隊版) | 有感,而且改變補血時機 |
| **治療自己時全隊同享三成** | 沒有同伴,無效 | 無效 | 84 / 100 | 22 | 只有帶隊有感 |
| 聖地整場都在 | 聖騎士換了較差的打法,不能比 | 95 | 未量 | 未量 | 有感 |
| 聖地整場都在,而且罩住全隊 | — | — | 78 / 100 | 68(減傷 30% 時 90) | ⚠ 終王大幅變鬆 |

**由事實排除,可以不提**:聖地免恐懼(少動只有 2~4%)、治療順便解毒止血(持續傷害只佔 0~4%)。

**終局構築量不出差別,但終局本來就不靈敏,下次要用中期夾具重量才能下結論**:聖地每回合灼燒不死(每回合 12 點)、溢出的治療流向同伴、站在聖地上舉盾不減攻擊、替同伴承受三成傷害(聖騎士帶隊打達貢 22 → 30,在誤差內)、聖地延長成 6 回合。前兩個在中期各跑了 10 場不死首領,看起來有作用(灼燒:單人聖騎士剩血 71 → 79、回合 22 → 14;流向同伴:治療師 87 → 94),樣本太小,只當線索。

## 4. 下次要做的

1. 用附錄腳本的中期夾具把第 3 節的點子全部重量一次(每種敵人 10 場以上,最好拆成幾份同時跑),留下的再補終王(達貢、真身)與帶隊。
2. 想清楚一個決策題:**聖化領域這道法術本身要不要改**?改了,沒選節點的人也會受影響;不改,這道法術就仍然不值得放。
3. 每側留 2~3 個方案 → 顧問、Fable 各審一次 → 出紙面給使用者選。

## 5. 必守邊界

- 治療永不傷活物(R123);回復要付代價(R147);「不必付代價就能再上一次的護盾」否決過(R215);「聖化領域每回合燒法力維持」量過,每個場面都比不選差(R249)。
- 溢盾要夾「總量」並打來源標記(R21);聖化領域是刷新、不疊加,減傷設計上限 0.30(R122)。
- 聖化領域現在只作用於玩家(`combat._consecration_factor` 的 `_is_player` 閘,R122 寫「勿去」):全隊版要動它,得在紙面寫明。
- 任何新的治療路徑都要走 `magic.healing_received`(R250 灼傷)。
- 終王接受值見 `sim_resto.ACCEPTED`;變鬆就標 ⚠ 交給使用者決定,不自行淘汰。

## 附錄:量測腳本

存成暫存目錄的 `lab.py`,在倉庫根目錄執行,例如 `PYTHONPATH=. python3 lab.py mid_paladin 10 不選,溢盾,壁壘`(8 個行程,約 1 分鐘)。第 1 節的中期表就是這樣來的,種子固定,數字應該完全相同。

```python
# 恢復 75 / 聖化領域量測台:真實 main.run_battle + 掛鉤模擬還沒寫進遊戲的點子。每一欄(點子)試同一組打法、取最好的。
# 用法(倉庫根目錄):python3 lab.py <構築,…> <每種敵人幾場> <點子,…> [場面組,…]
# 構築:mid_paladin / mid_healer(恢復剛到 75、黑檀 / 鋼裝)、paladin / paladin100 / war2h / mage_fire / healer(終局);加 "+2" = 帶兩名同伴
import sys, time
from multiprocessing import Pool
sys.path.insert(0, ".")
import sim_builds as SB, sim_resto as R, tesrpg.main as M
from tesrpg import formulas
from tesrpg.creation import build_character
from tesrpg.rng import RNG
from tesrpg.state import GameState
from tesrpg.systems import combat, inventory, magic, party, stats
gd = R.gd
BEST100 = dict(paladin="rally_heal", paladin100="rally_heal", war2h="rally_heal", healer="rally_heal", mage_fire="wound_mend")
IDEAS = {                                          # node = 真正的節點;其餘鍵由掛鉤模擬
    "不選": {}, "溢盾": {"node": "overheal_ward"}, "壁壘": {"node": "sacred_bulwark", "r": .3},
    "整場聖地": {"turns": 99}, "整場聖地全隊": {"turns": 99, "party": 1}, "六回合全隊": {"turns": 6, "party": 1},
    "補血即聖地": {"lay": 1}, "補血即聖地全隊": {"lay": 1, "party": 1},          # 單體 / 群體治療、破曉之光都會鋪
    "灼燒不死": {"burn": 12}, "舉盾不減攻": {"guard_free": 1, "turns": 99}, "代受三成": {"martyr": .3, "party": 1, "turns": 6},
    "吸收盾50": {"absorb": .6, "cap": .5}, "吸收盾25": {"absorb": .6, "cap": .25}, "溢出給同伴": {"spill": 1.0}, "全隊同享三成": {"splash": .3}}
SETS = {
    "活物首領": [(x,) for x in ("knight_of_order", "twilight_sentinel", "wamasu", "grave_tyrant", "malacath_outcast_chief", "arch_mystic", "wish_eaten_sorcerer",
                              "blighted_matron", "ancient_dragon", "fire_archmage", "shock_archmage", "boethiah_champion")],
    "不死首領": [(x,) for x in ("molag_bloodlord", "malyn_varen", "deathless_king", "grief_shade", "time_forsaken")],
    "成對小怪": [(x,) * 2 for x in ("dremora", "draugr", "daedroth", "ogre")], "融合法王": [("fused_archmage",)],
    "達貢": [("mehrunes_dagon",)], "真身": [("mehrunes_dagon_true",)]}
SETS = {k: [t for t in v if t[0] in gd.bestiary] for k, v in SETS.items()}
WALL = ("達貢", "真身")
PLAYS = {(0, 0, 0): "照平常", (1, 0, 0): "維持聖地", (0, 1, 0): "每四回合補滿", (0, 0, 1): "開戰前先聖化"}   # (維持聖地, 固定補滿, 開戰前先放)
X, TAX = {}, formulas.GUARD_STANCE_DAMAGE_TAX      # X:目前這一場(c 玩家、al 同伴、en 敵人、i 點子、pool 吸收盾、pt 剩幾回合)


def allies(c, temper=5, mat="daedric", bond=30):
    c.companions = ["farkas", "shieldmaiden"]; c.companion_bond = dict.fromkeys(c.companions, bond)
    for cid, w in zip(c.companions, (f"{mat}_warhammer", f"{mat}_sword")):
        for iid in (w, f"{mat}_cuirass"):
            inventory.add_item(c, iid, 1); (c.weapon_temper if gd.item(iid).get("kind") == "weapon" else c.armor_temper)[iid] = temper
            party.equip_gear(c, gd, cid, iid)
    return c


def make(b, node):
    b, team = b.removesuffix("+2"), b.endswith("+2")
    if b == "mid_paladin":
        c = build_character(gd, name="聖", sex="male", race="nord", birthsign="lady", class_id="knight"); c.level = 22
        c.skills.update(blade=80, heavy_armor=75, block=75, restoration=75, alteration=35, athletics=50)
        c.attributes.update(strength=75, endurance=75, willpower=65, intelligence=40, agility=50, speed=45)
        for iid in [f"ebony_{s}" for s in ("cuirass", "greaves", "gauntlets", "boots", "helmet", "shield")]:
            if gd.item_or_none(iid): inventory.add_item(c, iid, 1); inventory.equip_armor(c, gd, iid); c.armor_temper[iid] = 2
        inventory.add_item(c, "ebony_sword", 1); c.weapon = "ebony_sword"; c.weapon_temper = {"ebony_sword": 2}
        c.spells = ["close_wounds", "heal", "minor_heal", "renewal"]; c.mastery_choices.update(restoration_25="resto_basics", restoration_50="holy_zeal")
        if team: allies(c, 0, "steel", 10)
    elif b == "mid_healer":
        c = build_character(gd, name="醫", sex="female", race="breton", birthsign="mage", class_id="healer"); c.level = 20
        c.skills.update(restoration=75, alteration=50, mysticism=45, destruction=45, illusion=35, alchemy=50, light_armor=35, acrobatics=30, athletics=35)
        c.attributes.update(willpower=80, intelligence=65, personality=50, endurance=50, agility=45, speed=45)
        SB._equip_set(c, "archmage", pieces=("robe",)); c._dmg_pool = ["arcane_bolt", "fireball", "lightning_bolt", "flames"]
        c.spells = c._dmg_pool + ["close_wounds", "heal", "heal_other", "healing_circle", "regen_aura", "renewal", "stoneflesh"]
        allies(c, 0, "steel", 10); c.mastery_choices.update(restoration_25="resto_basics", restoration_50="triage")
    else:
        c = R.make(b, "none"); c.mastery_choices["restoration_100"] = BEST100[b]
        if team: allies(c)
    c.mastery_choices.pop("restoration_75", None)
    if node: c.mastery_choices["restoration_75"] = node
    c.spells = [*c.spells, "consecration"]
    stats.recompute_max_resources(c, gd, restore_full=True)
    if b == "mid_paladin": inventory.add_item(c, "healing_potion", 3)
    return c


def zone(): return next((e for e in X["c"].active_effects if e.get("kind") == "consecration" and e.get("turns", 0) > 0), None)


def lay():                                         # 鋪 / 刷新聖地(單槽)
    c, i = X["c"], X["i"]; c.active_effects[:] = [e for e in c.active_effects if e.get("kind") != "consecration"]
    c.active_effects.append({"kind": "consecration", "magnitude": i.get("r", .2), "turns": i.get("turns", 3)})


_cast, _hit, _tick, _factor = magic.cast, combat.resolve_attack, magic.tick_effects, combat._consecration_factor
def cast(ch, g, sid, *a, **k):
    if ch is not X.get("c"): return _cast(ch, g, sid, *a, **k)
    i, sp, h0, tgt = X["i"], gd.spells[sid], ch.health, k.get("target", a[1] if len(a) > 1 else None)
    r = _cast(ch, g, sid, *a, **k)
    if not r.get("success", True): return r
    if sid == "consecration": lay()
    elif sp["school"] == "restoration" and sp["effect"]["kind"] in ("heal", "radiant") and not (tgt is not None and magic._is_undead(tgt, gd)):
        if i.get("lay"): lay()
        if sp["target"] == "self" and sp["effect"]["kind"] == "heal":
            amt = magic.heal_amount(ch, gd, sid, magic.cast_power(ch, gd, "restoration", magic.fatigue_ratio(ch))); over = h0 + amt - ch.max_health
            hurt = [x for x in X["al"] if 0 < x.health < x.max_health]
            if over > 0 and i.get("absorb"): X["pool"], X["pt"] = min(X["pool"] + over * i["absorb"], ch.max_health * i["cap"]), 4
            if over > 0 and i.get("spill") and hurt: x = min(hurt, key=lambda x: x.health / x.max_health); x.health = min(x.max_health, x.health + round(over * i["spill"]))
            for x in hurt if i.get("splash") else (): x.health = min(x.max_health, x.health + round(amt * i["splash"]))
    return r


def factor(d):                                     # 聖地減傷:全隊版也罩同伴與召喚物
    if d is not X.get("c") and X["i"].get("party") and any(d is a for a in X["al"]) and zone(): return 1 - zone()["magnitude"]
    return _factor(d)


def hit(att, d, *a, **k):
    h = d.health; ev = _hit(att, d, *a, **k); c, i = X["c"], X["i"]
    if d is c and ev.get("hit") and X["pool"] > 0 and ev["damage"] > 0:
        got = min(X["pool"], ev["damage"]); X["pool"] -= got; c.health = min(h, max(0, h - ev["damage"] + got))
    elif i.get("martyr") and ev.get("hit") and any(d is x for x in X["al"]) and zone():
        take = min(h, ev["damage"]) * i["martyr"]; d.health = min(h, max(0, h - ev["damage"] + take)); c.health = max(0, c.health - take * (1 - zone()["magnitude"]))
    return ev


def tick(e, g=None):
    r = _tick(e, g)
    if e is X.get("c"):
        X["pt"] -= 1
        if X["pt"] <= 0: X["pool"] = 0
        if X["i"].get("burn") and zone():
            for f in X["en"]:
                if f.health > 0 and magic._is_undead(f, gd): f.health = max(0, f.health - round(X["i"]["burn"] * magic.cast_power(e, gd, "restoration", 1)))
    return r


def cell(t):
    b, ids, idea, cfg, (keep, top, pre), seeds = t; R._quiet(); w, hp, tr = 0, 0.0, 0
    magic.cast, combat.resolve_attack, magic.tick_effects, combat._consecration_factor = cast, hit, tick, factor
    team = b.endswith(("healer", "+2")); pol = R.healer_policy if b.endswith("healer") else R.mage_policy if b.startswith("mage") else R.melee_policy
    for s in seeds:
        c = make(b, idea.get("node")); X.update(c=c, al=[], en=[], i=idea, pool=0.0, pt=0); base = pol(c, cfg); n = [0]

        def act(en, al, c=c, base=base, n=n):
            n[0] += 1; X["al"], X["en"] = al, en
            formulas.GUARD_STANCE_DAMAGE_TAX = 1.0 if idea.get("guard_free") and zone() else TAX
            if not (pol is R.melee_policy and cfg[0] and not combat.has_guard_stance(c)):
                if keep and not zone() and magic.can_cast(c, gd, "consecration"): return R._cast("consecration")
                if top and n[0] % 4 == 1 and magic.can_cast(c, gd, "close_wounds"): return R._cast("close_wounds")
            return base(en, al)
        c._policy = act; rng = RNG(s)
        if pre: magic.cast(c, gd, "consecration", rng); magic.tick_effects(c, gd)      # 地城隔壁格先放好(付法力),走進去少一回合
        foes = [combat.spawn_creature(gd, x, RNG(s * 9 + 1 + j)) for j, x in enumerate(ids)]
        if M.run_battle(GameState(player=c, rng=rng), gd, foes, companions=None if team else [], alerted=True, preserve_buffs=bool(pre)) == "victory":
            w += 1; hp += max(0.0, c.health / c.max_health); tr += n[0]
    return w, hp, tr


if __name__ == "__main__":
    builds, n, names = sys.argv[1].split(","), int(sys.argv[2]), sys.argv[3].split(","); sets = sys.argv[4].split(",") if len(sys.argv) > 4 else ["活物首領", "不死首領", "成對小怪"]
    t0, keys, tasks, acc = time.time(), [], [], {}
    for b in builds:
        for st in sets:
            cfgs = R.HEALER[:2] if b.endswith("healer") else R.MAGE["好手"][:2] if b.startswith("mage") else R.MELEE["終王"][1:2] + [(0, .4, 0, 1)] if st in WALL else R.MELEE["好手"][1:]
            for nm in names:
                for cfg in cfgs:
                    for pl in PLAYS:
                        for ids in SETS[st]: keys.append((b, st, nm, cfg, pl)); tasks.append((b, ids, IDEAS[nm], cfg, pl, range(n)))
    with Pool(8) as p:
        for k, r in zip(keys, p.imap(cell, tasks, chunksize=2)): acc[k] = tuple(x + y for x, y in zip(acc.get(k, (0, 0, 0)), r))
    for b in builds:
        print(f"{b}  (勝率% / 期望剩血% / 勝場回合 / 最好的打法)")
        for nm in names:
            row = []
            for st in sets:
                N = n * len(SETS[st]); k, v = max(((k, v) for k, v in acc.items() if k[:3] == (b, st, nm)), key=lambda kv: kv[1][:2] if st in WALL else (kv[1][1], kv[1][0]))
                row.append(f"{st}({N}) {100 * v[0] / N:.0f} / {100 * v[1] / N:.0f} / {v[2] / max(1, v[0]):.1f} {PLAYS[k[4]]}")
            print(f"  {nm:<8} " + " | ".join(row))
    print("秒", round(time.time() - t0))
```
