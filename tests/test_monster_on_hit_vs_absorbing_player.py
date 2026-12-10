"""怪物招式附帶狀態(on_hit)× 玩家的「吸收」(2026-12-10 續三;使用者「做,照你的建議」)。

「吸收」= 巨魔像座星座(50%)與布萊頓種族龍皮(25%):被元素 / 魔法招式命中時,把那一擊吸收成法力,傷害 0。
修前:傷害 0、回了法力,招式附帶的狀態(燃燒 / 恐懼 / 削弱 / 踉蹌…)卻照原機率掛上 —— 實測古龍「烈焰吐息」打巨魔像座:被吸收的
1,397 擊中燃燒掛上 713 次(51%),沒被吸收的 703 / 1,363(52%),吸不吸收對狀態毫無影響;而「完全免疫」(抗性 100)是傷害 0 **且**
狀態不掛(見 test_monster_on_hit_vs_immune_player.py),兩者不一致,戰報同一擊還先寫「吸收了來襲的魔法,化為法力!」再寫「中了火焰!」。
修後:被吸收的那一擊整招沒作用 —— `combat._on_hit_nullified(..., absorbed=True)`:附帶狀態不掛,也不擲 on_hit 機率;沒被吸收的命中照舊。

範圍(使用者決定,測試釘住):
  1. 只有「被吸收」的那一擊。吸魔結界(神秘法術)是「池子先吃一段傷害、吃不完照扣」,不是整招被吸走 → 不動,狀態照掛。
  2. 吸收分支只看「招式本身的元素」:招式沒元素(物理牙咬 + 毒…)不會被吸收 → 狀態照掛。
  3. 目前有元素的招式只帶 on_hit 一種附帶效果(0 / 166 帶 infect / disease);日後若有,吸收閘要一併處理 —— 資料守衛擋著。
"""
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, race_ability, stats

gd = get_gamedata()
ELEMENTS = ("fire", "frost", "shock", "poison", "magic")           # 測試自己的一份:清單被誤改時別跟著一起變
SOFT = ("dot", "weaken", "slow", "benumb", "stagger")              # 一般玩家身上必定掛得上的種類(fear / paralyze 另吃意志抵抗,不納入)
SENTINEL = 0.123456                                                # 別處不會出現的機率,用來認出「on_hit 的機率判定」


class _Always(RNG):
    """每個機率判定都過:命中、吸收、附帶狀態的機率全成立(軟控 / DoT 不吃意志抵抗)。"""

    def chance(self, p):
        return True


class _Spy(RNG):
    """一律回 True(同 _Always),並記下每次 chance(p) 的 p。"""

    def __init__(self, seed):
        super().__init__(seed)
        self.rolls = []

    def chance(self, p):
        self.rolls.append(p)
        return True


def _attacks(pred):
    """(怪物 id, 招式索引, 招式 dict, on_hit)—— 全資料,日後新增怪自動納入。"""
    out = []
    for tid, b in sorted(gd.bestiary.items()):
        for idx, a in enumerate(b.get("attacks") or []):
            oh = a.get("on_hit")
            if oh and pred(a, oh):
                out.append((tid, idx, a, oh))
    return out


ABSORBABLE = _attacks(lambda a, oh: a.get("element"))              # 招式本身有元素 → 走吸收分支
NO_ELEMENT = _attacks(lambda a, oh: not a.get("element") and oh["status"] in SOFT)


def _player(race="imperial", sign="warrior"):
    c = build_character(gd, name="吸", sex="male", race=race, birthsign=sign, class_id="warrior")
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.health = c.max_health = 10 ** 6                              # 不被打死:「沒掛上」不會是因為倒下了
    return c


ABSORBERS = (("巨魔像座", lambda: _player(sign="atronach")),
             ("布萊頓龍皮", lambda: _player(race="breton")))


def _swing(foe, atk, c, rng_factory=_Always, tries=60):
    """怪物用這一招打玩家直到命中;每刀前清空玩家狀態與法力(「回了法力」要從 0 起算)。回傳 (結果, 那一刀用的 rng)。"""
    for i in range(tries):
        c.active_effects[:] = []
        c.health = c.max_health
        c.magicka = 0
        rng = rng_factory(i)
        r = combat.resolve_attack(foe, c, gd, rng, attack=atk)
        if r["hit"]:
            return r, rng
    raise AssertionError(f"{tries} 刀都沒命中(測試前提不成立)")


def _has(c, kind):
    return any(e.get("kind") == kind for e in c.active_effects)


def _bandit_with(element, on_hit):
    """合成招式:拿強盜的第一招,換掉元素與 on_hit(element=None → 沒有元素的招)。"""
    foe = combat.spawn_creature(gd, "bandit", RNG(1))
    foe.health = foe.max_health = 10 ** 6
    atk = dict(foe.attacks[0])
    for k in ("infect", "infect_kind", "disease", "element"):
        atk.pop(k, None)
    if element:
        atk["element"] = element
    atk["on_hit"] = on_hit
    return foe, atk


def _real_on_hit(status, chance):
    """資料裡第一條附帶這種狀態的元素招式:回 (招式元素, 把機率改成 chance 的 on_hit 副本)—— 形狀照真實資料,不自己猜欄位。"""
    for _tid, _idx, a, oh in ABSORBABLE:
        if oh["status"] == status:
            return a["element"], dict(oh, chance=chance)
    raise AssertionError(f"資料裡沒有附帶 {status} 的元素招式")


# --- 1 前提 ---------------------------------------------------------------------------
def test_the_premise_both_absorbers_exist_and_the_attack_set_is_broad():
    assert _player(sign="atronach").birthsign == "atronach"
    assert race_ability.dragonskin_chance(_player(race="breton"), gd) > 0       # 布萊頓龍皮存在
    assert race_ability.dragonskin_chance(_player(), gd) == 0                   # 對照:一般玩家沒有
    els = {a["element"] for _t, _i, a, _o in ABSORBABLE}
    sts = {oh["status"] for _t, _i, _a, oh in ABSORBABLE}
    assert set(ELEMENTS) <= els, els
    assert {"dot", "weaken", "fear", "stagger"} <= sts, sts
    assert len(ABSORBABLE) >= 50, len(ABSORBABLE)
    assert len(NO_ELEMENT) >= 30, len(NO_ELEMENT)


# --- 2 被吸收的那一擊 -----------------------------------------------------------------
def test_an_absorbed_hit_deals_nothing_and_carries_no_status():
    """兩個吸收來源 × 全部「元素招式 + on_hit」:rng 一律過 → 一定吸收 → 傷害 0、回了法力、狀態不掛(連 on_hit 的種類都不在身上)。"""
    gained = checked = 0
    for label, mk in ABSORBERS:
        c = mk()
        for tid, idx, _a, oh in ABSORBABLE:
            foe = combat.spawn_creature(gd, tid, RNG(1))
            atk = foe.attacks[idx]
            r, _rng = _swing(foe, atk, c)
            where = (label, tid, atk["name"], oh["status"])
            assert r["absorbed"], where                           # 前提:這一擊確實被吸收了
            assert r["damage"] == 0, where
            assert r["status_applied"] is None, where
            assert not _has(c, oh["status"]), where
            gained += c.magicka
            checked += 1
    assert checked == len(ABSORBERS) * len(ABSORBABLE)
    assert gained > 0                                             # 被吸收的確實化成了法力(不是被別的東西擋掉)


def test_an_absorbed_hit_does_not_roll_the_on_hit_chance():
    """被吸收就整段略過:不擲 on_hit 的機率(哨兵機率沒出現在擲骰紀錄);對照一般玩家同一招有擲、也掛上。"""
    oh = {"status": "dot", "element": "fire", "magnitude": 3, "turns": 3, "chance": SENTINEL}
    for label, mk in ABSORBERS:
        foe, atk = _bandit_with("fire", oh)
        r, rng = _swing(foe, atk, mk(), _Spy)
        assert r["absorbed"], label
        assert SENTINEL not in rng.rolls, label
    foe, atk = _bandit_with("fire", oh)
    plain = _player()
    r, rng = _swing(foe, atk, plain, _Spy)
    assert not r["absorbed"] and SENTINEL in rng.rolls and _has(plain, "dot")


# --- 3 沒被吸收的命中照舊 -------------------------------------------------------------
def test_a_hit_that_is_not_absorbed_still_lands_its_status():
    """on_hit 機率調成 1.0、用真 RNG 讓「吸收 / 沒吸收」兩種都出現:被吸收的不掛,沒被吸收的**必**掛。"""
    for label, mk in ABSORBERS:
        c = mk()
        for status in ("dot", "weaken", "stagger", "benumb"):
            el, oh = _real_on_hit(status, 1.0)
            foe, atk = _bandit_with(el, oh)
            absorbed_n = plain_n = 0
            for i in range(300):
                c.active_effects[:] = []
                c.health = c.max_health
                r = combat.resolve_attack(foe, c, gd, RNG(i), attack=atk)
                if not r["hit"]:
                    continue
                where = (label, status, el, i)
                if r["absorbed"]:
                    absorbed_n += 1
                    assert r["status_applied"] is None and not _has(c, status), where
                else:
                    plain_n += 1
                    assert _has(c, status), where
            assert absorbed_n >= 20 and plain_n >= 20, (label, status, absorbed_n, plain_n)


def test_attacks_without_an_element_are_never_absorbed_and_still_land():
    """吸收分支只在「招式本身有元素」時走:物理牙咬 + 毒、踉蹌、懼意…根本不會被吸收,附帶狀態照掛。"""
    for label, mk in ABSORBERS:
        c = mk()
        for tid, idx, _a, oh in NO_ELEMENT:
            foe = combat.spawn_creature(gd, tid, RNG(1))
            atk = foe.attacks[idx]
            r, _rng = _swing(foe, atk, c)
            where = (label, tid, atk["name"], oh["status"])
            assert not r["absorbed"], where
            assert _has(c, oh["status"]), where


# --- 4 範圍釘住:吸魔結界不動 ----------------------------------------------------------
def test_the_absorb_ward_still_lets_the_status_through():
    """使用者決定:吸魔結界不動 —— 它是「池子先吃一段傷害、吃不完照扣」,不是整招被吸走。池子夠大、傷害全吃光時狀態仍照掛。
    (這是刻意的邊界;日後若要連結界一起處理,是新的決定,不是修這個測試。)"""
    c = _player()
    n = 0
    for tid, idx, _a, oh in ABSORBABLE:
        if oh["status"] not in SOFT:
            continue
        foe = combat.spawn_creature(gd, tid, RNG(1))
        atk = foe.attacks[idx]
        for i in range(60):
            c.active_effects[:] = [{"kind": "ward", "magnitude": 10 ** 6, "turns": 5, "absorb": 0.5}]
            c.health = c.max_health
            r = combat.resolve_attack(foe, c, gd, _Always(i), attack=atk)
            if r["hit"]:
                break
        else:
            raise AssertionError((tid, atk["name"], "沒命中(測試前提不成立)"))
        where = (tid, atk["name"], oh["status"])
        assert r["damage"] == 0 and not r["absorbed"], where     # 前提:結界把傷害吃光了,且不是被動吸收
        assert _has(c, oh["status"]), where
        n += 1
    assert n >= 50, n


# --- 5 資料守衛 -----------------------------------------------------------------------
def test_elemental_attacks_carry_no_riders_the_absorb_gate_does_not_cover():
    """吸收閘只擋 on_hit。有元素的招式若日後帶 infect / disease(感染 / 疾病走自己的抗性判定,不經 `_on_hit_nullified`),
    被吸收的那一擊會照樣感染 —— 屆時要把閘擴到那一段,再改這個守衛。"""
    bad = [(tid, a["name"]) for tid, b in sorted(gd.bestiary.items()) for a in b.get("attacks") or []
           if a.get("element") and (a.get("infect") or a.get("disease"))]
    assert not bad, bad


# --- 6 突變 ---------------------------------------------------------------------------
def _swap(obj, name, value, probes):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        for probe in probes:
            probe()
    except AssertionError:                                          # 只認斷言失敗(吞任何例外會讓突變被意外錯誤「抓到」)
        return False
    finally:
        setattr(obj, name, old)
    return True


def test_guards_fail_under_mutation():
    orig = combat._on_hit_nullified
    # 不看 absorbed(= 修前行為)→ 吸收掃描 / 不擲機率 / 沒吸收照掛(它也驗被吸收的不掛)全要紅
    ignore = lambda d, a, o, g, absorbed=False: orig(d, a, o, g)
    for probe in (test_an_absorbed_hit_deals_nothing_and_carries_no_status,
                  test_an_absorbed_hit_does_not_roll_the_on_hit_chance,
                  test_a_hit_that_is_not_absorbed_still_lands_its_status):
        assert not _swap(combat, "_on_hit_nullified", ignore, (probe,)), ("ignore", probe.__name__)
    # 恆擋(連沒被吸收的 / 無元素的 / 結界下的也擋)→ 照舊釘住的測試要紅
    always = lambda *a, **k: True
    for probe in (test_a_hit_that_is_not_absorbed_still_lands_its_status,
                  test_attacks_without_an_element_are_never_absorbed_and_still_land,
                  test_the_absorb_ward_still_lets_the_status_through):
        assert not _swap(combat, "_on_hit_nullified", always, (probe,)), ("always", probe.__name__)
    # 布萊頓龍皮失效 → 掃描的前提(確實被吸收)要紅:證明掃描真的走到龍皮這個來源
    assert not _swap(race_ability, "dragonskin_chance", lambda c, g: 0.0,
                     (test_an_absorbed_hit_deals_nothing_and_carries_no_status,)), "dragonskin off"


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
