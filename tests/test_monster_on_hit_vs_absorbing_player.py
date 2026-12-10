"""怪物招式附帶狀態(on_hit)與感染 / 疾病 × 玩家的「吸收」(2026-12-10 續三;使用者「做,照你的建議」;對抗審查後續見 handoff 同節)。

「吸收」= 巨魔像座星座(50%)與布萊頓種族龍皮(25%):被元素 / 魔法招式命中時,把那一擊吸收成法力,傷害 0。
修前:傷害 0、回了法力,招式附帶的狀態(燃燒 / 恐懼 / 削弱 / 踉蹌…)卻照原機率掛上 —— 實測古龍「烈焰吐息」打巨魔像座:被吸收的
1,397 擊中燃燒掛上 713 次(51%),沒被吸收的 703 / 1,363(52%),吸不吸收對狀態毫無影響;而「完全免疫」(抗性 100)是傷害 0 **且**
狀態不掛(見 test_monster_on_hit_vs_immune_player.py),兩者不一致,戰報同一擊還先寫「吸收了來襲的魔法,化為法力!」再寫「中了火焰!」。
修後:被吸收的那一擊整招沒作用 —— `combat._on_hit_nullified(..., absorbed=True)`:附帶狀態不掛、不擲 on_hit 機率;`resolve_attack` 的感染 / 疾病
傳染也一併略過(對抗審查 D1:jungle_toad / moor_witch / sand_adder 的單招帶 disease,原版漏擋);沒被吸收的命中照舊。

範圍(使用者決定,測試釘住):
  1. 只有「被吸收」的那一擊。吸魔結界(神秘法術)是「池子先吃一段傷害、吃不完照扣」,不是整招被吸走 → 不動,狀態照掛。
     護盾 / 鐵布衫 / 格擋只是減傷,也不算吸收,狀態照掛(對抗審查資訊項;`test_other_damage_reductions_are_not_absorption`)。
  2. 吸收分支只看「招式本身的元素」:招式沒元素(物理牙咬 + 毒…)不會被吸收 → 狀態照掛。
  3. 「元素招帶哪些命中後附帶」用白名單守住(`test_elemental_attacks_carry_only_riders_the_absorb_gate_knows`):日後新增欄位要先決定被吸收時作不作廢。

掃描口徑:**一律用 `_bestiary_attacks.all_attacks`**(曲目每一招 + 單招怪 / 與曲目不同的後備單招)。原版只掃 `attacks` 陣列,漏掉 25 隻只有單招
`attack` 的怪 —— 「0 / 166 帶 infect / disease」「250 條 on_hit」都是那個漏掃口徑的數字(對抗審查 D1 / D2)。
"""
from _bestiary_attacks import all_attacks, live
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, mastery, race_ability, stats

gd = get_gamedata()
ELEMENTS = ("fire", "frost", "shock", "poison", "magic")           # 測試自己的一份:清單被誤改時別跟著一起變
SOFT = ("dot", "weaken", "slow", "benumb", "stagger")              # 一般玩家身上必定掛得上的種類
HARD = ("fear", "paralyze")                                        # 另吃意志抵抗:沒被吸收也不一定掛得上
SENTINEL = 0.123456                                                # 別處不會出現的機率,用來認出「on_hit / 傳染的機率判定」
# 元素招允許出現的鍵。on_hit / infect / infect_kind / disease 是「命中後附帶」(吸收閘都要管);其餘是選招 / 傷害 / 呈現用。
KNOWN_ELEMENTAL_KEYS = {"name", "damage", "skill", "element", "weight", "cooldown", "when", "ranged",
                        "on_hit", "infect", "infect_kind", "disease"}


class _Always(RNG):
    """每個機率判定都過:命中、吸收、附帶狀態的機率全成立(軟控 / DoT 不吃意志抵抗;硬控會被意志抵抗吞掉,見 HARD)。"""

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


ALL = all_attacks(gd)                                              # (怪物 id, where, 招式)
ABSORBABLE = [(t, w, a, a["on_hit"]) for t, w, a in ALL if a.get("element") and a.get("on_hit")]       # 招式本身有元素 → 走吸收分支
NO_ELEMENT = [(t, w, a, a["on_hit"]) for t, w, a in ALL
              if not a.get("element") and a.get("on_hit") and a["on_hit"]["status"] in SOFT]
CARRIES_DISEASE = [(t, w, a) for t, w, a in ALL if a.get("element") and (a.get("infect") or a.get("disease"))]
STATUSES = sorted({oh["status"] for _t, _w, _a, oh in ABSORBABLE})


def _player(race="imperial", sign="warrior"):
    c = build_character(gd, name="吸", sex="male", race=race, birthsign=sign, class_id="warrior")
    stats.recompute_max_resources(c, gd, restore_full=True)
    c.health = c.max_health = 10 ** 6                              # 不被打死:「沒掛上」不會是因為倒下了
    return c


ABSORBERS = (("巨魔像座", lambda: _player(sign="atronach")),
             ("布萊頓龍皮", lambda: _player(race="breton")))


def _foe(tid, where):
    foe = combat.spawn_creature(gd, tid, RNG(1))
    return foe, live(foe, where)


def _swing(foe, atk, c, rng_factory=_Always, tries=60, **kw):
    """怪物用這一招打玩家直到命中;每刀前清空玩家狀態與法力(「回了法力」要從 0 起算)。回傳 (結果, 那一刀用的 rng)。"""
    for i in range(tries):
        c.active_effects[:] = list(kw.get("effects", []))
        c.health = c.max_health
        c.magicka = 0
        rng = rng_factory(i)
        r = combat.resolve_attack(foe, c, gd, rng, attack=atk)
        if r["hit"]:
            return r, rng
    raise AssertionError(f"{tries} 刀都沒命中(測試前提不成立)")


def _has(c, kind):
    return any(e.get("kind") == kind for e in c.active_effects)


def _bandit_with(element, on_hit, **extra):
    """合成招式:拿強盜的第一招,換掉元素與 on_hit(element / on_hit 為 None → 去掉);extra 直接加進招式(例:infect、disease、damage)。"""
    foe = combat.spawn_creature(gd, "bandit", RNG(1))
    foe.health = foe.max_health = 10 ** 6
    atk = dict(foe.attacks[0])
    for k in ("infect", "infect_kind", "disease", "element", "on_hit"):
        atk.pop(k, None)
    if element:
        atk["element"] = element
    if on_hit:
        atk["on_hit"] = on_hit
    atk.update(extra)
    return foe, atk


def _real_on_hit(status, chance):
    """資料裡第一條附帶這種狀態的元素招:回 (招式元素, 把機率改成 chance 的 on_hit 副本)—— 形狀照真實資料,不自己猜欄位。"""
    for _tid, _w, a, oh in ABSORBABLE:
        if oh["status"] == status:
            return a["element"], dict(oh, chance=chance)
    raise AssertionError(f"資料裡沒有附帶 {status} 的元素招")


# --- 1 前提 ---------------------------------------------------------------------------
def test_the_premise_both_absorbers_exist_and_the_attack_set_is_broad():
    assert _player(sign="atronach").birthsign == "atronach"
    assert race_ability.dragonskin_chance(_player(race="breton"), gd) > 0       # 布萊頓龍皮存在
    assert race_ability.dragonskin_chance(_player(), gd) == 0                   # 對照:一般玩家沒有
    els = {a["element"] for _t, _w, a, _o in ABSORBABLE}
    assert set(ELEMENTS) <= els, els
    assert {"dot", "weaken", "stagger", "benumb", "fear", "paralyze"} <= set(STATUSES), STATUSES   # 軟控 + 兩種硬控都在資料裡
    assert len(ABSORBABLE) >= 100, len(ABSORBABLE)
    assert len(NO_ELEMENT) >= 30, len(NO_ELEMENT)
    assert any(w == "attack" for _t, w, _a, _o in ABSORBABLE)                  # 單招怪(只有 `attack`)也在掃描範圍內(對抗審查 D2)
    assert CARRIES_DISEASE, "資料裡沒有『元素招 + 疾病』了:`test_an_absorbed_hit_does_not_infect…` 靠它,要改成合成招"


# --- 2 被吸收的那一擊 -----------------------------------------------------------------
def test_an_absorbed_hit_deals_nothing_and_carries_no_status():
    """兩個吸收來源 × 全部「元素招 + on_hit」:rng 一律過 → 一定吸收 → 傷害 0、狀態不掛(連 on_hit 的種類都不在身上)、回了法力(逐來源)。
    注意 `_Always` 讓意志抵抗也恆成立 → 恐懼 / 麻痺在這裡本來就掛不上,它們由 `test_every_status_kind_…` 用真 RNG 守。"""
    for label, mk in ABSORBERS:
        c = mk()
        gained = 0
        for tid, where, _a, oh in ABSORBABLE:
            foe, atk = _foe(tid, where)
            r, _rng = _swing(foe, atk, c)
            here = (label, tid, where, atk["name"], oh["status"])
            assert r["absorbed"], here                            # 前提:這一擊確實被吸收了
            assert r["damage"] == 0, here
            assert r["status_applied"] is None, here
            assert not _has(c, oh["status"]), here
            gained += c.magicka
        assert gained > 0, label                                  # 被吸收的確實化成了法力(逐來源:兩個來源各自要回)


def test_an_absorbed_hit_does_not_infect():
    """對抗審查 D1:jungle_toad / moor_witch / sand_adder 的單招是元素招 + 疾病(witbane / brain_rot / ataxia)。被吸收的那一擊不傳病;
    對照:同一招打一般玩家(`_Always`)必染病 —— 證明上面的「沒染」是吸收擋下的,不是這一招本來就傳不了。"""
    for label, mk in ABSORBERS:
        c = mk()
        for tid, where, _a in CARRIES_DISEASE:
            foe, atk = _foe(tid, where)
            r, _rng = _swing(foe, atk, c)
            here = (label, tid, atk["name"])
            assert r["absorbed"], here
            assert not r["infected"] and r["infect_kind"] is None and r["disease_id"] is None, here
    plain = _player()
    for tid, where, a in CARRIES_DISEASE:
        foe, atk = _foe(tid, where)
        r, _rng = _swing(foe, atk, plain)
        assert not r["absorbed"] and r["infected"] and r["infect_kind"] == "disease", (tid, atk["name"])
        assert r["disease_id"] == a["disease"]["id"], (tid, atk["name"])


def test_an_absorbed_hit_does_not_pass_on_a_curse_either():
    """合成招(資料裡沒有元素招帶吸血 / 狼人感染):`infect` 走另一段程式,吸收閘也要管。對照一般玩家必染。"""
    for kind in ("vampire", "werewolf"):
        for label, mk in ABSORBERS:
            foe, atk = _bandit_with("fire", None, infect=1.0, infect_kind=kind)
            r, _rng = _swing(foe, atk, mk())
            assert r["absorbed"] and not r["infected"] and r["infect_kind"] is None, (label, kind)
        foe, atk = _bandit_with("fire", None, infect=1.0, infect_kind=kind)
        r, _rng = _swing(foe, atk, _player())
        assert not r["absorbed"] and r["infected"] and r["infect_kind"] == kind, kind


def test_an_absorbed_hit_does_not_roll_the_on_hit_or_infection_chance():
    """被吸收就整段略過:不擲 on_hit 的機率、不擲傳染機率(哨兵機率沒出現在擲骰紀錄);每一種狀態都驗(對抗審查 D4:原版只驗 DoT)。
    對照一般玩家同一招有擲 —— 證明哨兵看得到那一擲。"""
    for status in STATUSES:
        el, oh = _real_on_hit(status, SENTINEL)
        for label, mk in ABSORBERS:
            foe, atk = _bandit_with(el, oh)
            r, rng = _swing(foe, atk, mk(), _Spy)
            assert r["absorbed"], (label, status)
            assert SENTINEL not in rng.rolls, (label, status)
        foe, atk = _bandit_with(el, oh)
        _r, rng = _swing(foe, atk, _player(), _Spy)
        assert SENTINEL in rng.rolls, status
    dis = {"id": "witbane", "chance": SENTINEL}
    for label, mk in ABSORBERS:
        foe, atk = _bandit_with("poison", None, disease=dis)
        r, rng = _swing(foe, atk, mk(), _Spy)
        assert r["absorbed"] and SENTINEL not in rng.rolls, label
    foe, atk = _bandit_with("poison", None, disease=dis)
    _r, rng = _swing(foe, atk, _player(), _Spy)
    assert SENTINEL in rng.rolls
    for label, mk in ABSORBERS:                                    # 吸血 / 狼人感染(`infect`)走另一段,同樣不擲
        foe, atk = _bandit_with("fire", None, infect=SENTINEL, infect_kind="vampire")
        r, rng = _swing(foe, atk, mk(), _Spy)
        assert r["absorbed"] and SENTINEL not in rng.rolls, (label, "infect")
    foe, atk = _bandit_with("fire", None, infect=SENTINEL, infect_kind="vampire")
    _r, rng = _swing(foe, atk, _player(), _Spy)
    assert SENTINEL in rng.rolls


# --- 3 沒被吸收的命中照舊(每一種狀態都驗,含恐懼 / 麻痺)-------------------------------
def _batch(mk, el, oh, n=300):
    """on_hit 機率 1.0 的合成招 × 真 RNG 揮 n 刀,讓「吸收 / 沒吸收」兩種都出現。回 (吸收數, 吸收且掛上, 沒吸收數, 沒吸收且掛上)。"""
    c = mk()
    foe, atk = _bandit_with(el, oh)
    ab = ab_on = pl = pl_on = 0
    for i in range(n):
        c.active_effects[:] = []
        c.health = c.max_health
        r = combat.resolve_attack(foe, c, gd, RNG(i), attack=atk)
        if not r["hit"]:
            continue
        on = _has(c, oh["status"]) or r["status_applied"] is not None
        if r["absorbed"]:
            ab += 1
            ab_on += int(on)
        else:
            pl += 1
            pl_on += int(on)
    return ab, ab_on, pl, pl_on


def test_every_status_kind_is_blocked_when_absorbed_and_lands_when_not():
    """資料裡每一種附帶狀態(dot / weaken / stagger / benumb / fear / paralyze)× 兩個來源,真 RNG 300 刀、on_hit 機率 1.0:
    被吸收的**一次都不掛**;沒被吸收的軟控 / DoT **必掛**、硬控(吃意志抵抗)至少掛上一次 —— 證明閘擋的是「被吸收」而不是整個狀態。
    (對抗審查 D3:原版用 `_Always`,硬控恆被意志抵抗吞掉,閘漏擋恐懼 / 麻痺時全綠。)"""
    for label, mk in ABSORBERS:
        for status in STATUSES:
            el, oh = _real_on_hit(status, 1.0)
            ab, ab_on, pl, pl_on = _batch(mk, el, oh)
            here = (label, status, el, ab, ab_on, pl, pl_on)
            assert ab >= 20 and pl >= 20, here
            assert ab_on == 0, here
            if status in HARD:
                assert pl_on >= 1, here
            else:
                assert pl_on == pl, here


def test_attacks_without_an_element_are_never_absorbed_and_still_land():
    """吸收分支只在「招式本身有元素」時走:物理牙咬 + 毒、踉蹌、懼意…根本不會被吸收,附帶狀態照掛(含單招怪,對抗審查 D2)。"""
    for label, mk in ABSORBERS:
        c = mk()
        for tid, where, _a, oh in NO_ELEMENT:
            foe, atk = _foe(tid, where)
            r, _rng = _swing(foe, atk, c)
            here = (label, tid, atk["name"], oh["status"])
            assert not r["absorbed"], here
            assert _has(c, oh["status"]), here


# --- 4 範圍釘住:這些「不算吸收」 -------------------------------------------------------
def test_the_absorb_ward_still_lets_the_status_through():
    """使用者決定:吸魔結界不動 —— 它是「池子先吃一段傷害、吃不完照扣」,不是整招被吸走。池子夠大、傷害全吃光時狀態仍照掛。
    (這是刻意的邊界;日後若要連結界一起處理,是新的決定,不是修這個測試。)"""
    ward = [{"kind": "ward", "magnitude": 10 ** 6, "turns": 5, "absorb": 0.5}]
    c = _player()
    n = 0
    for tid, where, _a, oh in ABSORBABLE:
        if oh["status"] not in SOFT:
            continue
        foe, atk = _foe(tid, where)
        r, _rng = _swing(foe, atk, c, effects=ward)
        here = (tid, atk["name"], oh["status"])
        assert r["damage"] == 0 and not r["absorbed"], here     # 前提:結界把傷害吃光了,且不是被動吸收
        assert _has(c, oh["status"]), here
        n += 1
    assert n >= 50, n


def test_other_damage_reductions_are_not_absorption():
    """護盾、鐵布衫只是減傷,不是「整招被吸走」:被打到時 on_hit 照掛(對抗審查資訊項 + D4 的 MU7:有人把 iron_absorbed 當 absorbed 就會紅)。"""
    _el, oh = _real_on_hit("stagger", 1.0)
    foe, atk = _bandit_with(None, oh, damage=40)                 # 沒元素的物理招,踉蹌必掛
    c = _player()
    r, _rng = _swing(foe, atk, c, effects=[{"kind": "shield", "magnitude": 10 ** 6, "turns": 9}])
    assert not r["absorbed"] and _has(c, "stagger"), "護盾"

    m = build_character(gd, name="僧", sex="male", race="khajiit", birthsign="warrior", class_id="warrior")
    m.skills["hand_to_hand"] = 100
    m.weapon = "fists"
    mastery.choose(m, gd, "hand_to_hand_50", "grapple")
    mastery.choose(m, gd, "hand_to_hand_100", "iron_shirt")
    stats.recompute_max_resources(m, gd, restore_full=True)
    m.health = m.max_health = 5000
    m.fatigue = m.max_fatigue
    r, _rng = _swing(foe, atk, m)
    assert r["iron_absorbed"] > 0, "前提:鐵布衫真的代扣了一部分傷害"
    assert not r["absorbed"] and _has(m, "stagger"), "鐵布衫"


# --- 5 資料守衛 -----------------------------------------------------------------------
def test_elemental_attacks_carry_only_riders_the_absorb_gate_knows():
    """吸收閘管的「命中後附帶」只有 on_hit(`_on_hit_nullified(absorbed=)`)與 infect / disease(`resolve_attack` 的傳染兩段)。元素招若日後出現
    名單以外的鍵,被吸收的那一擊就可能照樣生效 —— 先決定被吸收時作不作廢,再把鍵加進 `KNOWN_ELEMENTAL_KEYS`。
    (原版守衛只掃 `attacks` 陣列,說「0 / 166 帶 infect / disease」,漏了單招怪 → 對抗審查 D1。)"""
    odd = sorted({(t, k) for t, _w, a in ALL if a.get("element") for k in a if k not in KNOWN_ELEMENTAL_KEYS})
    assert not odd, odd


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

    def blind_to(*kinds):
        """吸收閘對這幾種狀態失靈(= 被吸收時仍交給原本的免疫判斷):不看 absorbed 的突變。"""
        return lambda d, a, o, g, absorbed=False: (True if (absorbed and o.get("status") not in kinds) else orig(d, a, o, g))

    every = tuple(STATUSES)
    # 完全不看 absorbed(= 修前行為)→ 吸收掃描 / 不擲機率 / 每種狀態都要紅
    for probe in (test_an_absorbed_hit_deals_nothing_and_carries_no_status,
                  test_an_absorbed_hit_does_not_roll_the_on_hit_or_infection_chance,
                  test_every_status_kind_is_blocked_when_absorbed_and_lands_when_not):
        assert not _swap(combat, "_on_hit_nullified", blind_to(*every), (probe,)), ("blind to all", probe.__name__)
    # 漏擋恐懼 + 麻痺 / 只漏麻痺 / 只漏 DoT:硬控只有「真 RNG 每種狀態」那支守得住(`_Always` 下硬控恆被抵抗);DoT 由吸收掃描抓
    assert not _swap(combat, "_on_hit_nullified", blind_to(*HARD), (test_every_status_kind_is_blocked_when_absorbed_and_lands_when_not,)), "blind to fear+paralyze"
    assert not _swap(combat, "_on_hit_nullified", blind_to("paralyze"), (test_every_status_kind_is_blocked_when_absorbed_and_lands_when_not,)), "blind to paralyze"
    assert not _swap(combat, "_on_hit_nullified", blind_to("dot"), (test_an_absorbed_hit_deals_nothing_and_carries_no_status,)), "blind to dot"
    # 恆擋(連沒被吸收的 / 無元素的 / 結界下的 / 護盾鐵布衫也擋)→ 照舊釘住的測試要紅
    always = lambda *a, **k: True
    for probe in (test_every_status_kind_is_blocked_when_absorbed_and_lands_when_not,
                  test_attacks_without_an_element_are_never_absorbed_and_still_land,
                  test_the_absorb_ward_still_lets_the_status_through,
                  test_other_damage_reductions_are_not_absorption):
        assert not _swap(combat, "_on_hit_nullified", always, (probe,)), ("always", probe.__name__)
    # 布萊頓龍皮失效 → 掃描的前提(確實被吸收)要紅:證明掃描真的走到龍皮這個來源
    assert not _swap(race_ability, "dragonskin_chance", lambda c, g: 0.0,
                     (test_an_absorbed_hit_deals_nothing_and_carries_no_status,)), "dragonskin off"
    # 感染 / 疾病的傳染閘、護盾鐵布衫當吸收、吸收不回法力改的是呼叫端 / 分支而非可替換的函式,在修改原始碼的副本上驗(見 handoff)。


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
