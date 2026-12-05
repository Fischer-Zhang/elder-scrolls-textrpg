"""sim_duel(各構築互鬥,手動工具)的出招政策必須涵蓋 sim_builds 的每個構築。

2026-12-05:sim_builds 陸續加了徒手 / 重盾 / 束縛騎士 / 聖騎士 / 秘術構築,sim_duel 的政策表沒跟上,
一跑就 KeyError: 'monk'(實際缺 8 個)。缺的改為沿用 sim_builds 的同簽名政策(秘術構築沿用
sim_duel 自己的法師政策)。
只守「每個構築都打得完」與「姿態設定有帶進去」,不量勝率。
"""
import sim_builds as S
import sim_duel as D


def test_every_build_has_a_duel_policy():
    missing = [n for n in S.BUILDS if n not in D.POLICY]
    assert not missing, f"sim_duel 缺出招政策:{missing}"


def test_every_build_can_fight_as_either_side():
    for name in S.BUILDS:
        for pair in ((name, "warrior_2H"), ("warrior_2H", name)):
            assert D.duel(*pair, seed=1, a_first=True) in ("A", "B", "draw"), pair


def test_stance_builds_receive_the_stance_flag_on_either_side():
    original = D.POLICY["great_shield"]
    for pair in (("great_shield", "warrior_2H"), ("warrior_2H", "great_shield")):
        seen = []

        def spy(c, opp, rng, st):
            seen.append(st.get("use_stance"))
            return original(c, opp, rng, st)

        D.POLICY["great_shield"] = spy
        try:
            D.duel(*pair, seed=1, a_first=True)
        finally:
            D.POLICY["great_shield"] = original
        assert seen and all(v is True for v in seen), (pair, seen[:3])


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_sim_duel_policy OK")
