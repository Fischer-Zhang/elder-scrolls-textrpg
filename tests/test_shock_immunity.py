"""電系法術 × 電免疫目標(2026-12-08 修正,不編 R 號):

盤點(真 game_loop 隨機走訪 + 法術 × 怪物 × 里程碑矩陣 189 萬次施放)抓到的兩個**同根因**實錯:
  ① 電系分支 `max(1, round(dmg × 導電倍率))`(R75 感電易傷)把免疫目標的 0 傷害抬成 1 →
     戰報寫「造成 1 點魔法傷害(完全免疫)!」、實際扣 1 血並疊導電層。火 / 冰與各元素 DoT 對免疫怪都正確是 0,
     獨電系不一致。單體(電花 / 閃電束 / 雷霆)與全體(連鎖閃電)兩處同型。
  ② 戰法師「共鳴一擊」(destruction_50)存 `damage / mult`;免疫目標 mult == 0 而 damage == 1(來自 ①)
     → ZeroDivisionError,遊戲該局中止。野外就有電免疫怪(雷暴元素 / 鬼火 / 瓦瑪蘇),電系戰法師很容易撞上。
修法:導電放大只作用於「真有傷害」;導電層只在真有傷害時疊;共鳴一擊多一道 `mult > 0` 守衛。
非免疫目標逐位元組不變(dmg ≥ 1 時原本的 max(1, …) 就是 no-op)。

本檔的承重測試是最後那支「全怪物 × 全傷害法術」掃描:任何元素日後再出現「免疫卻吃傷害 / 崩潰」都會紅。"""

from tesrpg import formulas
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.systems import combat, magic, mastery

gd = get_gamedata()

# 取自資料而非寫死 id:日後新增電免疫怪自動納入;空集合 = 測試空轉(見各測試開頭的 assert)
SHOCK_IMMUNE = sorted(t for t, b in gd.bestiary.items() if b.get("resist", {}).get("shock", 0) >= 100)
SHOCK_SINGLE = sorted(s for s, v in gd.spells.items()
                      if v["effect"].get("kind") in ("damage", "damage_status") and v["effect"].get("element") == "shock")
SHOCK_AOE = sorted(s for s, v in gd.spells.items()
                   if v["effect"].get("kind") in ("damage_all", "damage_status_all") and v["effect"].get("element") == "shock")
DAMAGING = sorted((s, v["effect"].get("element", "magic")) for s, v in gd.spells.items()
                  if v["effect"].get("kind") in ("damage", "damage_status", "damage_all", "damage_status_all"))


def _caster(resonant: bool = False):
    """全法術 + 大魔力池的施法者;resonant=True → 戰法師選毀滅 50「共鳴一擊」(崩潰路徑的前提)。"""
    c = build_character(gd, name="t", sex="male", race="altmer", birthsign="mage",
                        class_id="battlemage" if resonant else "mage")
    c.skills.update(destruction=80, blade=60)
    c.spells = list(gd.spells)
    if resonant:
        assert mastery.choose(c, gd, "destruction_50", "resonant_strike") is not None
        assert mastery.resonant_strike(c, gd) is not None
    c.magicka = c.max_magicka = 10 ** 6          # choose 會重算資源 → 之後再補滿
    c.fatigue = c.max_fatigue = 10 ** 6
    return c


def _foe(tid: str):
    f = combat.spawn_creature(gd, tid, RNG(7))
    f.health = f.max_health = 10 ** 6            # 高血:不被秒殺 → 「沒疊導電」不會是因為死了
    return f


def _refill(c) -> None:
    c.active_effects[:] = []
    c.magicka = c.max_magicka
    c.fatigue = c.max_fatigue


def test_fixtures_are_not_vacuous():
    assert SHOCK_IMMUNE and SHOCK_SINGLE and SHOCK_AOE and DAMAGING
    # 野外池就有電免疫怪(否則這個 bug 不會被玩家撞到)
    wild = [t for t in SHOCK_IMMUNE if gd.bestiary[t]["weight"] > 0 and gd.bestiary[t]["min_level"] < 99]
    assert wild, SHOCK_IMMUNE


def test_single_target_shock_deals_zero_to_shock_immune_and_does_not_conduct():
    c = _caster()
    for tid in SHOCK_IMMUNE:
        for sid in SHOCK_SINGLE:
            _refill(c)
            foe = _foe(tid)
            hp0 = foe.health
            r = magic.cast(c, gd, sid, RNG(3), target=foe)
            assert r["ok"], (tid, sid, r)
            assert r["damage"] == 0 and foe.health == hp0, (tid, sid, r["damage"], r["message"])   # 修前:扣 1 血
            assert magic.conduct_stacks(foe) == 0, (tid, sid)                                       # 修前:疊 1 層
            assert "完全免疫" in r["message"] and "造成 0 點" in r["message"], r["message"]        # 文字與數值一致


def test_chain_lightning_spares_the_immune_but_still_conducts_the_others():
    assert SHOCK_AOE
    c = _caster()
    for sid in SHOCK_AOE:
        for tid in SHOCK_IMMUNE:
            _refill(c)
            imm, normal = _foe(tid), _foe("bandit")            # bandit 無電抗
            hp_i, hp_n = imm.health, normal.health
            r = magic.cast(c, gd, sid, RNG(3), target=normal, battle={"allies": []}, enemies=[imm, normal])
            assert r["ok"], (sid, tid, r)
            assert imm.health == hp_i and magic.conduct_stacks(imm) == 0, (sid, tid)
            assert f"{imm.name} 0(完全免疫)" in r["message"], r["message"]
            assert normal.health < hp_n and magic.conduct_stacks(normal) == 1, (sid, tid)   # 非免疫者照舊


def test_resonant_strike_vs_shock_immune_neither_crashes_nor_arms():
    """修前:ZeroDivisionError(magic.py `damage / mult`,mult == 0)。免疫 = 沒傷害 = 沒有可灌注的法力。"""
    c = _caster(resonant=True)
    for tid in SHOCK_IMMUNE:
        for sid in SHOCK_SINGLE:
            _refill(c)
            foe = _foe(tid)
            r = magic.cast(c, gd, sid, RNG(3), target=foe)
            assert r["ok"] and r["damage"] == 0, (tid, sid, r)
            assert not any(e["kind"] == "resonance" for e in c.active_effects), (tid, sid)
            assert "共鳴" not in r["message"], r["message"]


def test_resonant_strike_still_arms_on_normal_and_heavily_resisted_targets():
    """反向守衛:修法不得把共鳴一擊一併關掉 —— 一般目標與「高抗但不免疫」(99% → 仍 ≥ 1 傷害)照舊上膛。"""
    c = _caster(resonant=True)
    for resist in ({}, {"shock": 99}):
        _refill(c)
        foe = _foe("bandit")
        foe.resist = dict(resist)
        r = magic.cast(c, gd, "sparks", RNG(3), target=foe)
        assert r["damage"] >= 1, (resist, r)
        assert any(e["kind"] == "resonance" for e in c.active_effects), resist
        assert "共鳴" in r["message"]


def test_resonance_division_guard_holds_even_if_another_path_lifts_immune_damage():
    """縱深防禦(突變驗證用):共鳴一擊的 `damage / mult` 自帶 `mult > 0` 守衛,不能只靠電系分支那一道。
    模擬「日後別處又有人把免疫的 0 傷害抬成 1」(把 `_scaled_damage` 暫時換成帶 max(1) 的版本)→ 火系打火免疫怪:
    修前(沒有 mult > 0)ZeroDivisionError;修後不崩潰、也不上膛共鳴。"""
    assert "flame_atronach" in gd.bestiary and gd.bestiary["flame_atronach"]["resist"]["fire"] >= 100
    c = _caster(resonant=True)
    real = magic._scaled_damage
    magic._scaled_damage = lambda base, mult: max(1, round(base * mult))      # 壞掉的版本:免疫也有 1 點
    try:
        _refill(c)
        foe = _foe("flame_atronach")
        r = magic.cast(c, gd, "flames", RNG(3), target=foe)
        assert r["ok"] and "完全免疫" in r["message"]
        assert not any(e["kind"] == "resonance" for e in c.active_effects)
        assert "共鳴" not in r["message"]
    finally:
        magic._scaled_damage = real


def test_resisted_but_not_immune_still_takes_the_minimum_one_and_conducts():
    """免疫(0)與高抗(≥ 1)的分界:max(1, …) 的保底只對「真有傷害」的目標留著 → 99% 抗電者仍吃 1 點並導電。"""
    c = _caster()
    foe = _foe("bandit")
    foe.resist = {"shock": 99}
    r = magic.cast(c, gd, "sparks", RNG(3), target=foe)
    assert r["damage"] >= 1 and foe.health < foe.max_health
    assert magic.conduct_stacks(foe) == 1
    assert "完全免疫" not in r["message"]


def test_conduct_amplification_on_normal_targets_is_unchanged():
    """非免疫目標逐位元組不變:每擊 +1 層、倍率 1 + 0.03×層(R75 本體見 test_m8)。這裡只釘「第二擊比第一擊重」不被修法弄丟。"""
    c = _caster()
    foe = _foe("bandit")
    first = magic.cast(c, gd, "lightning_bolt", RNG(3), target=foe)["damage"]
    assert magic.conduct_stacks(foe) == 1
    assert abs(magic.conduct_damage_multiplier(foe) - 1.03) < 1e-9
    _refill(c)
    # 同一個 RNG 種子 → 同樣的傷害骰;差別只剩導電倍率
    foe2 = _foe("bandit")
    base = magic.cast(c, gd, "lightning_bolt", RNG(3), target=foe2)["damage"]
    assert base == first                       # 第一擊:無導電層,與 foe2 的第一擊相同
    _refill(c)
    second = magic.cast(c, gd, "lightning_bolt", RNG(3), target=foe)["damage"]
    assert second >= first and magic.conduct_stacks(foe) == 2


def test_no_damaging_spell_hurts_an_immune_target_and_none_crashes():
    """承重:全怪物 × 全傷害法術(含 AoE)× {一般施法者, 共鳴一擊戰法師}。
    resist_multiplier == 0(免疫)⇒ 零傷害、不疊導電、不崩潰、不上膛共鳴。任何元素日後再出現同型 bug 都會紅。"""
    checked_immune = 0
    for resonant in (False, True):
        c = _caster(resonant)
        for tid in gd.bestiary:
            for sid, el in DAMAGING:
                _refill(c)
                foe = _foe(tid)
                hp0 = foe.health
                r = magic.cast(c, gd, sid, RNG(5), target=foe, battle={"allies": []},
                               enemies=[foe], corpses=[foe], state=None)
                mult = formulas.resist_multiplier(magic.entity_resist(foe, gd), el)
                if mult == 0:
                    checked_immune += 1
                    assert foe.health == hp0 and r["damage"] == 0, (sid, tid, resonant, r["message"])
                    assert magic.conduct_stacks(foe) == 0, (sid, tid)
                    assert not any(e["kind"] == "resonance" for e in c.active_effects), (sid, tid)
    assert checked_immune > 0          # 掃描確實碰到了免疫組合(不是空轉)


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_shock_immunity OK")
