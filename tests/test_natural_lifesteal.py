"""怪物「天生吸血」招 —— 招式的 `lifesteal` 欄(2026-12-11,使用者「汲血爪擊 改成吸血好了」)。

緣起:吸血鬼宗主的「汲血爪擊」本是冰元素招(舊標籤,無記錄理由),先改成物理 + 流血,使用者再裁示「改成吸血好了」。遊戲原本只有**武器**吸血附魔
(回血 = 造成傷害 × 比例,預設 30%〔`formulas.WEAPON_VAMPIRIC_FRACTION`〕,夾在實傷內與血上限,`result["lifesteal"]` 回報、戰報「🩸 兵刃汲血」),
怪物沒有裝備武器所以沒有現成的 → 沿用同一條公式,做成資料驅動的招式欄位 `lifesteal`(比例)。宗主的汲血爪擊 = 物理 25 + `lifesteal` 0.30(等於武器預設比例)。

規則(測試釘住):
  ① 回血 = min(round(造成傷害 × 比例), 造成傷害),再夾血上限;`result["lifesteal"]` 回報、`result["lifesteal_innate"]` = True(戰報用字改「汲取了 X 的血」)。
  ② 無血肉之軀(資料標 bloodless:白骨 / 構造 / 元素 / 植物 / 不死…,`combat._bloodless`)沒有血可汲 → 不回;**玩家看身體**(已轉化的吸血鬼 = 不死 = 無血肉,汲不到;其餘玩家有血,含阿爾貢人:毒抗 100 是種族體質 ——
     ~~`_bloodless` 對玩家會誤判 → 玩家例外~~〔2026-12-11 無血肉改讀旗標、與毒免疫分開後,玩家改看身體〔`is_vampire`〕,不再需要例外〕)。
  ③ 傷害為 0(被吸收 / 完全免疫)不回;沒有 `lifesteal` 欄的招逐位元組不變。
  ④ 武器吸血附魔走原本那條路,不受影響(`tests/test_assassin.py` / `test_daedric.py` 守)。
  ⑤ 攻擊者已被同一擊的反傷(荊棘 / 重甲反震 / 盾反)打死 → 不回血(死者不被補活;2026-12-11 對抗審查 F1:原本 304 / 304 次復活)。
守衛靠來源副本突變驗(見 handoff):拿掉無血肉閘 / 拿掉傷害 > 0 閘 / 拿掉夾實傷 / 拿掉夾血上限 / 玩家例外被拿掉 / 戰報用字不分來源 / 拿掉「攻擊者仍活著」閘。
"""
import io

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=False, width=200)
import tesrpg.synth as synth
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, inventory, magic, stats

gd = get_gamedata()


class _Always(RNG):
    def chance(self, p):
        return True


def _player(race="imperial", sign="warrior", resist=None):
    c = build_character(gd, name="血", sex="male", race=race, birthsign=sign, class_id="warrior")
    stats.recompute_max_resources(c, gd, restore_full=True)
    if resist:
        c.potion_resist = dict(resist)
    c.health = c.max_health = 10 ** 6
    return c


def _drainer(frac, hp=None, max_hp=None, **extra):
    """拿強盜當吸血者:第一招換成帶 `lifesteal` 的(去掉 on_hit);hp / max_hp 設吸血者目前 / 上限血量。"""
    foe = combat.spawn_creature(gd, "bandit", RNG(1))
    atk = dict(foe.attacks[0], lifesteal=frac, **extra)
    atk.pop("on_hit", None)
    if max_hp is not None:
        foe.max_health = max_hp
    foe.health = hp if hp is not None else foe.max_health
    return foe, atk


def _hit(foe, atk, defender, seed=0):
    r = combat.resolve_attack(foe, defender, gd, _Always(seed), attack=atk)
    assert r["hit"], "測試前提:這一擊要命中"
    return r


# --- 1 公式 ----------------------------------------------------------------------------------
def test_the_drain_heals_the_attacker_by_the_fraction_of_damage_dealt():
    for frac in (0.3, 0.5, 1.0):
        foe, atk = _drainer(frac, hp=40, max_hp=100)
        r = _hit(foe, atk, _player())
        assert r["damage"] > 0
        want = min(int(round(r["damage"] * frac)), r["damage"])
        assert r["lifesteal"] == want and r["lifesteal_innate"] is True, (frac, r["lifesteal"], want)
        assert foe.health == 40 + want, (frac, foe.health)


def test_the_heal_is_capped_by_the_damage_dealt_and_by_max_health():
    foe, atk = _drainer(5.0, hp=500, max_hp=1000)                       # 比例 > 1:仍夾在本擊實傷內
    r = _hit(foe, atk, _player())
    assert r["lifesteal"] == r["damage"] and foe.health == 500 + r["damage"]
    foe, atk = _drainer(1.0, hp=99, max_hp=100)                         # 差 1 滿血:只補 1
    r = _hit(foe, atk, _player())
    assert foe.health == 100 and r["lifesteal"] == 1, (foe.health, r["lifesteal"])
    foe, atk = _drainer(1.0)                                            # 滿血:補 0,不回報
    r = _hit(foe, atk, _player())
    assert foe.health == foe.max_health and r["lifesteal"] == 0


def test_attacks_without_the_field_do_not_drain():
    foe = combat.spawn_creature(gd, "bandit", RNG(1))
    foe.max_health = 100
    foe.health = 40
    r = _hit(foe, foe.attacks[0], _player())
    assert r["lifesteal"] == 0 and r["lifesteal_innate"] is False and foe.health == 40


# --- 2 範圍:誰有血可汲 ---------------------------------------------------------------------
def test_bloodless_defenders_have_no_blood_to_drain_and_players_go_by_their_body():
    skeleton = combat.spawn_creature(gd, "skeleton", RNG(1))
    skeleton.health = skeleton.max_health = 10 ** 6
    assert combat._bloodless(skeleton, gd), "前提:白骨是無血肉之軀(旗標)"
    foe, atk = _drainer(0.5, hp=40, max_hp=100)
    r = _hit(foe, atk, skeleton)
    assert r["damage"] > 0 and r["lifesteal"] == 0 and foe.health == 40, (r["damage"], r["lifesteal"], foe.health)
    rat = combat.spawn_creature(gd, "giant_rat", RNG(1))                 # 對照:有血肉的生物(同伴 / 召喚物)照回
    rat.health = rat.max_health = 10 ** 6
    assert not combat._bloodless(rat, gd)
    foe, atk = _drainer(0.5, hp=40, max_hp=100)
    r = _hit(foe, atk, rat)
    assert r["lifesteal"] > 0 and foe.health == 40 + r["lifesteal"]
    arg = _player("argonian")                                            # 玩家看身體:阿爾貢人毒抗 100(毒免疫)≠ 無血肉
    assert magic.element_immune(arg, "poison", gd) and not combat._bloodless(arg, gd), "前提:毒免疫的阿爾貢人玩家仍有血"
    foe, atk = _drainer(0.5, hp=40, max_hp=100)
    r = _hit(foe, atk, arg)
    assert r["lifesteal"] > 0 and foe.health == 40 + r["lifesteal"]
    vamp = _player()                                                     # 已轉化的吸血鬼玩家 = 不死 = 無血肉:汲不到(使用者「玩家也要分類」)
    vamp.is_vampire = True
    foe, atk = _drainer(0.5, hp=40, max_hp=100)
    r = _hit(foe, atk, vamp)
    assert r["damage"] > 0 and r["lifesteal"] == 0 and foe.health == 40, (r["damage"], r["lifesteal"], foe.health)
    vamp.is_vampire = False                                              # 治好了 → 又汲得到
    foe, atk = _drainer(0.5, hp=40, max_hp=100)
    r = _hit(foe, atk, vamp)
    assert r["lifesteal"] > 0 and foe.health == 40 + r["lifesteal"]


def test_no_heal_when_the_hit_deals_no_damage():
    """元素招被完全免疫 / 被吸收 → 傷害 0 → 不回(吸血吸的是「造成的傷害」)。"""
    foe, atk = _drainer(0.5, hp=40, max_hp=100, element="fire", damage=20)
    r = _hit(foe, atk, _player(resist={"fire": 100}))
    assert r["damage"] == 0 and r["lifesteal"] == 0 and foe.health == 40 and r["lifesteal_innate"] is False
    foe, atk = _drainer(0.5, hp=40, max_hp=100, element="fire", damage=20)
    r = _hit(foe, atk, _player(sign="atronach"))                         # `_Always`:巨魔像座必吸收
    assert r["absorbed"] and r["damage"] == 0 and r["lifesteal"] == 0 and foe.health == 40 and r["lifesteal_innate"] is False


# --- 3 戰報 ----------------------------------------------------------------------------------
def test_the_combat_log_names_the_drained_blood():
    foe, atk = _drainer(0.5, hp=40, max_hp=100)
    r = _hit(foe, atk, _player())
    ui.console = Console(file=io.StringIO(), force_terminal=False, width=200)
    ui.combat_event(r, gd)
    out = ui.console.file.getvalue()
    assert "汲取了" in out and r["defender"] in out and str(r["lifesteal"]) in out and "兵刃汲血" not in out, out
    # 誰汲誰要對:「攻擊者 汲取了 防守者 的血」(2026-12-11 對抗審查:攻守兩個名字對調的變異曾全綠,因為兩個名字都還出現在戰報裡)
    assert f"{r['attacker']} 汲取了 {r['defender']} 的血,回復了 {r['lifesteal']} 點生命" in out, out
    weapon = dict(r, lifesteal_innate=False)                             # 武器吸血附魔:原本的用字不變
    ui.console = Console(file=io.StringIO(), force_terminal=False, width=200)
    ui.combat_event(weapon, gd)
    out = ui.console.file.getvalue()
    assert "兵刃汲血" in out and "汲取了" not in out, out


# --- 4 死者不被補活 -------------------------------------------------------------------------
def _thorny_player():
    """整套荊棘附魔重甲(`inventory.thorns_reflect` 0.25):被物理擊中 → 攻方完整物理輸出的 25% 反彈給攻擊者(R42)。"""
    c = build_character(gd, name="荊", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    for base in ("daedric_helmet", "daedric_cuirass", "daedric_gauntlets", "daedric_boots", "daedric_shield"):
        tid = synth.enchant_armor_id(base, "thorns", "", 5)
        inventory.add_item(c, tid, 1)
        inventory.equip_armor(c, gd, tid)
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.health = c.max_health = 10 ** 6
    return c


def test_an_attacker_killed_by_the_same_hits_thorns_is_not_healed_back_to_life():
    """對抗審查 F1(2026-12-11):天生吸血的回血區塊沒檢查攻擊者還活著 —— 有吸血招的怪被同一擊的反傷打到 0 血,`_set_hp` 把死者夾在 0,
    再加回血就「死而復活」(真實資料:吸血鬼宗主進場 1 血、汲血爪擊命中荊棘甲玩家,304 / 304 次事後仍活著;同怪無吸血的撕裂利爪 0 / 295)。
    走真實入口 `combat.resolve_attack` + 真實怪物 / 真實附魔。"""
    c = _thorny_player()
    assert inventory.thorns_reflect(c, gd) > 0, "前提:玩家有荊棘反傷"
    for seed in range(20):
        foe = combat.spawn_creature(gd, "vampire_patriarch", RNG(seed))
        foe.health = 1                                                   # 進場 1 血:任何反傷都會打死牠
        c.health = c.max_health
        atk = next(a for a in foe.attacks if a.get("lifesteal"))         # 汲血爪擊
        r = _hit(foe, atk, c, seed)
        assert r["damage"] > 0, "前提:這一擊要有傷害(反傷才會觸發)"
        assert foe.health == 0 and r["lifesteal"] == 0 and r["lifesteal_innate"] is False, (seed, foe.health, r["lifesteal"])
    # 對照:反傷打不死的(血夠多)照常回血,不是把吸血整個關掉
    foe = combat.spawn_creature(gd, "vampire_patriarch", RNG(1))
    foe.health = 100
    atk = next(a for a in foe.attacks if a.get("lifesteal"))
    r = _hit(foe, atk, c)
    assert foe.health > 0 and r["lifesteal"] > 0 and r["lifesteal_innate"] is True, (foe.health, r["lifesteal"])


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
