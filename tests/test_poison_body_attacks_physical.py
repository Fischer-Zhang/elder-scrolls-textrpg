"""毒牙 / 毒刺 / 毒爪 / 纏絞這類「身體接觸」的毒招 = 物理傷害 + 毒 DoT(2026-12-11,使用者「改成 物理傷害 + 毒 DoT」)。

緣起:這 16 條招原本是整筆毒元素(`element: "poison"`)—— 整筆傷害只吃毒抗、無視護甲,**沒有物理部分**。後果(實測,毒牙突咬 / 劇毒撕咬 / 撕咬注毒):
  - 毒抗 100%(阿爾貢人)被咬中傷害 0(咬中卻連 1 點傷都沒有);毒抗 75(波斯默 / 紅衛)的咬傷只剩約 25%;
  - 黑檀甲整套(護甲值 48)擋不住咬傷:5.09 / 21.43 / 44.39 全額照吃。
修後:招式本身去掉 `element: "poison"`(傷害、技能、毒 DoT、疾病都不動)→ 走物理分支:吃護甲 / 物抗 / 格擋 / 反傷;毒抗只擋後面的毒 DoT。
  黑檀甲(護甲 48,每刀全新角色):3.41 / 14.50 / 29.91(約 −33%;~~原寫 3.01 / 12.65 / 26.20〔−41%〕~~ 是同一個角色連續被打、重甲技能練到 100 的量測污染,對抗審查 F5 更正);
  波斯默:5.10 / 21.38 / 44.26(= 一般玩家);阿爾貢人:5.10 / 21.40 / 44.29(毒 DoT 仍被擋、0%)。
留在毒元素招的是沒有身體接觸的 11 招(13 條 / 9 隻怪):噴吐 / 吐息 / 孢子 / 黏液 / 咒擊 / 爆發 —— 整筆是毒(無視護甲、吃毒抗),照舊。

分類依據:招名與怪物描述(使用者逐項過目後裁示「改成 物理傷害 + 毒 DoT」)。邊界判斷:沼澤腐屍「腐爛撕抓」歸身體接觸(爪撕);
毒蛙「毒液噴吐」、幽魂「虛無低吟」、遠古樹靈「萬藤爆發」歸純毒(遠古樹靈的「萬藤絞殺」歸身體接觸)。

守衛:① 兩份名單釘住資料(16 條物理 + 毒 DoT / 11 招毒元素);② 名稱規則:毒元素招的招名不得含身體接觸字樣;③ 行為:毒抗 100% 仍吃咬傷、
毒抗不縮咬傷、護甲縮咬傷;④ 護甲 + 重盾 + 護盾術 + 物抗上限疊滿仍至少 1 點(`formulas.damage_after_armor`「至少造成 1 點」)。
~~刻意不釘:再疊格擋姿態 / 聖化領域 / 盾牆 / 壁壘這些「乘在護甲之後」的減傷,6 點的毒牙突咬會被減到 0(實測 +聖化領域起 24%、疊滿 100%),
且 0 傷害的那一擊毒 DoT / 疾病仍照機率掛上 —— 這是物理管線既有的行為(與這 16 條無關),是否要加「至少 1 點」另議,不在此測試裡定案。~~
〔2026-12-11 稍後已補:使用者「做,至少 1 點」→ 玩家被物理命中至少 1 點,疊滿也不再有 0,見 `tests/test_physical_hit_floor.py`。〕
"""
import copy

from _bestiary_attacks import all_attacks, live
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, inventory, stats

gd = get_gamedata()

BODY = {("daedroth", "巨顎撕咬"), ("dark_moon_senche", "腐毒巨口"), ("giant_spider", "劇毒撕咬"), ("marsh_zombie", "腐爛撕抓"),
        ("mephala_webspinner", "撕咬注毒"), ("sand_adder", "毒牙突咬"), ("sand_scorpion", "毒尾突刺"), ("sea_serpent", "毒牙噬咬"),
        ("senche_tiger", "撲擊毒爪"), ("snakeskin_leviathan", "巨口噬咬"), ("spriggan", "荊棘毒刺"), ("spriggan_matriarch", "萬藤絞殺"),
        ("strangler_vine", "纏絞毒鞭"), ("sugar_addled_senche", "瘋狂撕咬"), ("sugar_vine", "糖蜜纏絞"), ("swamp_lizard", "突咬")}
PURE = {("alfiq_sorcerer", "糖癮咒擊"), ("blighted_matron", "枯萎孢子"), ("dro_mathra_shade", "虛無低吟"), ("grave_tyrant", "腐疫吐息"),
        ("jungle_toad", "毒液噴吐"), ("plague_renegade", "疫病爆發"), ("plague_renegade", "瘟疫法擊"), ("plague_renegade", "腐疫吐息"),
        ("sea_sload", "腐蝕黏液"), ("sload_prelate", "腐蝕黏液"), ("spriggan_matriarch", "萬藤爆發")}
BODY_WORDS = ("咬", "牙", "爪", "刺", "撕", "噬", "纏絞", "鞭")        # 身體接觸的招名字樣(測試自己的一份)
HEAVY = ("daedric_cuirass", "daedric_helmet", "daedric_gauntlets", "daedric_boots", "daedric_great_shield")
EBONY = ("ebony_cuirass", "ebony_helmet", "ebony_gauntlets", "ebony_boots")


class _Always(RNG):
    """每個機率判定都過:命中、附帶狀態、傳染都成立(軟控 / DoT 不吃意志抵抗)。"""

    def chance(self, p):
        return True


def _rows(pairs):
    return [(t, w, a) for t, w, a in all_attacks(gd) if (t, a["name"]) in pairs]


def _player(race="imperial", armor=(), full=False):
    c = build_character(gd, name="咬", sex="male", race=race, birthsign="warrior", class_id="warrior")
    if full:
        c.skills["heavy_armor"] = 100
        c.skills["block"] = 100
    for a in armor:
        inventory.add_item(c, a)
        inventory.equip_armor(c, gd, a)
    stats.recompute_equipment(c, gd)
    stats.recompute_max_resources(c, gd, restore_full=True)
    if full:
        c.equip_resist = dict(c.equip_resist, physical=25)              # 玩家物抗上限(R127)
    c.health = c.max_health = 10 ** 6                                    # 不被打死
    return c


def _hit(tid, where, c, rng, effects=()):
    foe = combat.spawn_creature(gd, tid, RNG(1))
    c.active_effects[:] = list(effects)
    c.health = c.max_health
    return combat.resolve_attack(foe, c, gd, rng, attack=live(foe, where))


def _has(c, kind):
    return any(e.get("kind") == kind for e in c.active_effects)


# --- 1 資料:兩份名單釘住分類 ------------------------------------------------------------
def test_the_sixteen_body_contact_attacks_are_physical_plus_poison_dot():
    rows = _rows(BODY)
    assert {(t, a["name"]) for t, _w, a in rows} == BODY, "有身體接觸的招不見了 / 改名了"
    assert len(rows) == 16, len(rows)                                    # 16 招各一條(曲目與後備單招同名同內容只算一條)
    for t, _w, a in rows:
        assert not a.get("element"), (t, a["name"], a.get("element"))   # 沒有招式元素 → 物理分支
        oh = a.get("on_hit") or {}
        assert oh.get("status") == "dot" and oh.get("element") == "poison", (t, a["name"], oh)   # 毒只在 DoT 這一段


def test_the_remaining_poison_element_attacks_are_pure_venom_breath_or_spell():
    el = {(t, a["name"]) for t, _w, a in all_attacks(gd) if a.get("element") == "poison"}
    assert el == PURE, (sorted(el - PURE), sorted(PURE - el))


def test_no_poison_element_attack_is_named_like_a_body_contact_attack():
    """規則版守衛(比名單更早抓到新增的招):毒元素招的招名不含牙 / 爪 / 刺 / 咬 / 撕 / 噬 / 纏絞 / 鞭;
    反過來,招名有身體接觸字樣又帶毒 DoT 的招一律是物理招(沒有招式元素)。"""
    bad = sorted((t, a["name"]) for t, _w, a in all_attacks(gd)
                 if a.get("element") == "poison" and any(w in a["name"] for w in BODY_WORDS))
    assert not bad, bad
    bad2 = sorted((t, a["name"]) for t, _w, a in all_attacks(gd)
                  if (a.get("on_hit") or {}).get("element") == "poison" and any(w in a["name"] for w in BODY_WORDS) and a.get("element"))
    assert not bad2, bad2


# --- 2 行為:咬傷是物理 ---------------------------------------------------------------------
def test_a_poison_immune_player_still_takes_the_bite_but_not_the_venom():
    """阿爾貢人(毒抗 100%、疾病抗 75%):咬傷照吃(修前 0)、毒 DoT 被免疫擋掉、疾病走自己的抗性(仍可能染病)。對照:一般玩家同一招 DoT 必掛、傷害相同(無甲)。"""
    plain = _player()
    arg = _player("argonian")
    diseased = 0
    for t, w, a in _rows(BODY):
        want = _hit(t, w, plain, _Always(0))
        assert _has(plain, "dot"), (t, a["name"], "對照:一般玩家應中毒")
        r = _hit(t, w, arg, _Always(0))
        here = (t, a["name"])
        assert r["hit"] and r["damage"] >= 1, (here, r["damage"])
        assert r["damage"] == want["damage"], (here, r["damage"], want["damage"])      # 無甲 → 與一般玩家相同
        assert not _has(arg, "dot") and r["status_applied"] is None, here
        diseased += int(bool(r["infected"]))
    assert diseased == 1, diseased                                       # 響尾蛇的共濟失調:毒免疫不擋疾病(各吃各的抗性)


def test_poison_resist_does_not_shrink_the_bite_but_armor_does():
    plain, bosmer, armored = _player(), _player("bosmer"), _player(armor=EBONY)
    tot_plain = tot_armored = 0
    for t, w, a in _rows(BODY):
        p = _hit(t, w, plain, _Always(0))["damage"]
        b = _hit(t, w, bosmer, _Always(0))["damage"]
        r = _hit(t, w, armored, _Always(0))["damage"]
        assert b == p, (t, a["name"], "毒抗 75 不該縮咬傷", b, p)
        assert r <= p, (t, a["name"], "護甲不該讓咬傷變大", r, p)
        tot_plain += p
        tot_armored += r
    assert tot_armored < tot_plain * 0.8, (tot_armored, tot_plain)       # 黑檀甲整套(護甲值 48)確實擋下可觀的一段


def test_armor_and_physical_resist_alone_never_reduce_the_bite_to_zero():
    """重甲全套 + 重盾 + 重甲 100 + 鐵膚(護盾 75)+ 物抗上限 25:每條咬傷、每次命中都至少 1 點。
    (`damage_after_armor`「至少造成 1 點」× 物抗上限 ×0.75 → 四捨五入仍是 1;再疊乘在護甲之後的姿態 / 聖化 / 盾牆 / 壁壘才會到 0,見模組說明。)"""
    c = _player(armor=HEAVY, full=True)
    ward = [{"kind": "shield", "magnitude": 75, "turns": 99}]
    assert combat._armor_rating(c, gd) > 100, combat._armor_rating(c, gd)            # 前提:真的是重甲 build
    for t, w, a in _rows(BODY):
        hits = 0
        for i in range(80):
            r = _hit(t, w, c, RNG(i), ward)
            if r["hit"]:
                hits += 1
                assert r["damage"] >= 1, (t, a["name"], i, r["damage"])
        assert hits >= 20, (t, a["name"], hits)                          # 前提:有打中,不是空轉


# --- 3 突變(資料層;行程內改 gd.bestiary 再還原)--------------------------------------------
def _mutate(tid, fn, probes):
    """對 gd.bestiary[tid] 的深拷貝套 fn 後放回,跑 probes,一律還原。只認斷言失敗(吞任何例外會讓突變被意外錯誤「抓到」)。回傳 True = 突變存活。"""
    old = gd.bestiary[tid]
    new = copy.deepcopy(old)
    fn(new)
    gd.bestiary[tid] = new
    try:
        for probe in probes:
            probe()
    except AssertionError:
        return False
    finally:
        gd.bestiary[tid] = old
    return True


def _each_attack(m):
    yield m["attack"]
    yield from (m.get("attacks") or [])


def test_guards_fail_under_mutation():
    def put_element_back(m):
        for a in _each_attack(m):
            if a["name"] == "毒牙突咬":
                a["element"] = "poison"

    def drop_dot(m):
        for a in _each_attack(m):
            if a["name"] == "毒牙突咬":
                a.pop("on_hit", None)

    def venom_loses_element(m):
        for a in _each_attack(m):
            if a["name"] == "毒液噴吐":
                a.pop("element", None)

    # 咬傷被改回毒元素 → 名單 / 規則 / 毒抗 100 仍吃咬傷 都要紅
    for probe in (test_the_sixteen_body_contact_attacks_are_physical_plus_poison_dot,
                  test_the_remaining_poison_element_attacks_are_pure_venom_breath_or_spell,
                  test_no_poison_element_attack_is_named_like_a_body_contact_attack,
                  test_a_poison_immune_player_still_takes_the_bite_but_not_the_venom):
        assert not _mutate("sand_adder", put_element_back, (probe,)), ("element back", probe.__name__)
    # 毒 DoT 被拿掉 → 16 條名單要紅
    assert not _mutate("sand_adder", drop_dot, (test_the_sixteen_body_contact_attacks_are_physical_plus_poison_dot,)), "dot dropped"
    # 純毒的招被拿掉元素(變成物理)→ 11 招名單要紅
    assert not _mutate("jungle_toad", venom_loses_element, (test_the_remaining_poison_element_attacks_are_pure_venom_breath_or_spell,)), "venom lost element"


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
