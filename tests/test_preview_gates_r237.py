"""R237 預覽 = 實擲收尾(R233⑤ / R236 (c)):兩個「閘比標籤 / 實扣少算一項」的缺口補齊。

① 搏命連斬 `combat.reckless_ready`:原只比「額外耗體 30」,實扣卻是「這一揮(`player_attack_cost`)+ 額外 30」,
   體力落在 [30, 30 + 一揮) 時選單開放、實扣被 `max(0)` 吞掉短付(白嫖一部分代價;同型 R193 崩勁審查已修,`release_ready` 已含這一揮)。
   修:閘 = 額外耗體 + `attack_fatigue_cost`(純計算單一出處,與 `player_attack_cost` 共用)。
② 騎士戰旗(`main._choose_combat_action`):標籤寫「耗 15 魔 / 10 體」、實扣也扣 10 體,閘卻只比法力 → 體力不足時短付。
   修:閘補 `player.fatigue >= _fx(STANDARD_COST_FATIGUE)`(同號令 / 魅惑凝視 / 致命烙印)。
守衛:
  1. 搏命:掃體力 0..max(步 0.5 + 邊界點),`ready` ⟺ `fatigue >= 額外 + 一揮`;凡 ready,實扣恰為 一揮 + 額外(沒有被 max(0) 吞掉的短付);
     並直接證明舊閘的漏洞(體力 = 額外耗體時繞過閘硬施放 → 實扣 < 一揮 + 額外)= 這個閘為什麼必須含這一揮。
  2. 超重下同樣成立(額外耗體與這一揮都吃超重倍率,閘 / 實扣同一份數字)。
  3. 戰旗:法力足、體力不夠 → 不提供;體力剛好 → 提供;選了之後實扣剛好是標籤的體力(不短付);超重 0 / 0.5 / 1.0。
  4. 不動的:沒體力問題的情況(體力滿)兩閘行為與舊逐位元組同(滿體選單仍提供搏命 / 戰旗)。
"""
from tests import test_fixed_fatigue_r233 as R
from tesrpg import main as M
from tesrpg.rng import RNG
from tesrpg.systems import combat

gd = R.gd


def _extra(c):
    return combat.reckless_spec(c, gd)["fatigue"]


def _run_flurry(c):
    """帶著當前體力直接跑一次連斬(攻擊全 stub 成落空 → 只看體力帳,不受命中隨機影響);回 (扣除量, 事後體力)。"""
    before = c.fatigue
    with R._stub_attacks():
        list(combat.reckless_flurry(c, R._foe(), gd, RNG(1)))
    return before - c.fatigue, c.fatigue


def _cast_standard_at(c, fat):
    """從指定體力開打真實 `run_battle`:第 1 回合立戰旗、第 2 回合逃跑(`try_flee` 打樁成必成功);回 (戰鬥損失的體力, 剩餘體力)。
    (R233 的 `_battle_loss` 一律從滿體開始,測不到邊界點。)"""
    st = R.GameState(player=c, rng=RNG(3), time=R.GameTime())
    foe = R._foe("mudcrab", hp=9999, seed=2)
    calls, seen = {"n": 0}, {}

    def _act(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"type": "standard"}
        seen["flag"] = M._has_standard(c)                       # 戰鬥還沒結束時讀(R188:離戰必清暫態效果,戰後本來就不在)
        return {"type": "flee"}
    c.fatigue = fat
    with R._patched(M, _choose_combat_action=_act), R._patched(combat, try_flee=lambda *a, **k: True):
        M.run_battle(st, gd, [foe])
    return fat - c.fatigue, c.fatigue, seen.get("flag")


# ---- 1 搏命連斬 -------------------------------------------------------------------------------
def test_reckless_ready_is_exactly_extra_plus_swing_and_ready_means_fully_paid():
    c = R._swordsman()
    extra, swing = _extra(c), combat.attack_fatigue_cost(c, gd)
    assert extra == 30 and swing > 0
    points = sorted({x / 2 for x in range(0, int(c.max_fatigue * 2) + 1)} | {extra, extra + swing, extra + swing - 0.5, extra + swing + 0.5})
    for fat in points:
        c.fatigue = fat
        assert combat.reckless_ready(c, gd) is (fat >= extra + swing), fat
        if combat.reckless_ready(c, gd):
            paid, left = _run_flurry(c)
            assert abs(paid - (swing + extra)) < 1e-9 and left >= 0, (fat, paid, swing + extra)   # 預覽 = 實擲:全額付清,沒有短付


def test_the_old_gate_let_a_short_paid_cast_through_and_the_new_gate_blocks_exactly_that_window():
    c = R._swordsman()
    extra, swing = _extra(c), combat.attack_fatigue_cost(c, gd)
    for fat in (extra, extra + swing / 2, extra + swing - 0.25):                    # 舊閘(fatigue >= 額外)會放行的整段窗口
        c.fatigue = fat
        assert not combat.reckless_ready(c, gd), fat                                  # 新閘擋下
        paid, left = _run_flurry(c)                                                   # 繞過閘硬施放 = 舊行為:付不齊
        assert paid < swing + extra - 1e-9 and left == 0, (fat, paid)                 # 短付被 max(0) 吞掉 → 這就是閘必須含這一揮的理由
    c.fatigue = c.max_fatigue
    assert combat.reckless_ready(c, gd)                                               # 滿體不受影響(沒體力問題 → 逐位元組同舊)


def test_reckless_gate_and_payment_agree_under_overload_too():
    for o in R.OS_SHOWN[1:]:
        with R._over(o):
            c = R._swordsman()
            extra, swing = _extra(c), combat.attack_fatigue_cost(c, gd)
            assert extra == R._want(30, o)
            c.fatigue = extra + swing - 0.5
            assert not combat.reckless_ready(c, gd), o
            c.fatigue = extra + swing
            assert combat.reckless_ready(c, gd), o
            paid, left = _run_flurry(c)
            assert abs(paid - (swing + extra)) < 1e-9 and abs(left) < 1e-9, (o, paid, swing + extra, left)


# ---- 2 戰旗 -----------------------------------------------------------------------------------
def test_standard_needs_the_fatigue_its_label_advertises_and_pays_exactly_that():
    for o in R.OS_SHOWN:
        with R._over(o):
            c, foes = R._knight(), [R._foe("wolf")]
            cost = R._want(M.STANDARD_COST_FATIGUE, o)
            assert c.magicka >= M.STANDARD_COST_MAGICKA                                # 法力足 → 體力是唯一變數
            c.fatigue = c.max_fatigue
            assert "standard" in R._menu(c, foes), o                                   # 滿體仍提供(不動沒體力問題的情況)
            for fat in (0, cost - 1):
                c.fatigue = fat
                assert "standard" not in R._menu(c, foes), (o, fat)                    # 原閘只比法力 → 這裡會提供、實扣短付
            c.fatigue = cost
            assert "standard" in R._menu(c, foes), o                                   # 體力剛好 → 提供
            assert f"/{cost}體" in R._chip(R._menu(c, foes)["standard"]), o            # 標籤數字 = 閘的門檻 = 下面的實扣
            for spare in (0, 7):                                                       # 體力剛好 / 多 7 點:實扣都恰為標籤的體力
                c = R._knight()
                loss, left, flag = _cast_standard_at(c, cost + spare)
                assert loss == cost and left == spare, (o, spare, loss, left)          # 付清,不多不少(原閘在體力不足時會短付)
                assert flag is True, o                                                 # 旗確實立起


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_preview_gates_r237 OK")
