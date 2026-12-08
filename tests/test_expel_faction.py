"""「逐出」= 乾淨退出會籍(2026-12-08 修正,不編 R 號):

盤點抓到:神話黎明會員接下反達貢主線(`main_oblivion`,帶 `expel_faction`)時,`quests.accept_quest` 把階級寫成 −1
卻**保留 key** → `factions.is_member`(key 存在)仍為真,與 `rank_name`「非會員」並存。窗口期 = 接任務到主線完成
(完成獎勵的 `eradicate_faction` 才會 pop;遊戲裡沒有放棄任務的功能)。窗口期內:
  · 戰士公會 / 九神騎士團入會被擋(「你身屬神話黎明,與本會勢不兩立」);重新入會回「你已是會員」;
  · 角色卡寫「神話黎明「非會員」」、perk 顯示「(目前 -10%)」、`legacy.compute` 的 `ranks[-1]` 負索引顯示最高階「曼卡的門徒」;
  · 4 位隱蔽神話黎明 NPC 把你當同志(同會自知),給全套同志專屬話題(打聽禁術貨源 / 招募為內線 / 出賣臥底)。
  · 反過來「先接主線、再入會」不會被逐出(接任務當下還不是會員)→ 兩種順序結果不一致。
修法:逐出時直接移除會籍(與主線完成的 eradicate、臥底叛變的 pop 同一種乾淨退出);入會閘 `join_block_reason` 以
`factions.renounced`(接過帶 expel_faction 的任務,純衍生自 char.quests / completed_quests,零存檔欄)擋住再入會
→ 兩種順序一致;載入遷移 `factions.ensure_faction_fields` 清掉舊檔殘留的負階級;`legacy.compute` 加防禦。"""

import json

from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import dialogue, factions, legacy, quests, save_migrations, stats, world

gd = get_gamedata()
# 取自資料而非寫死:日後新增帶 expel_faction 的任務自動納入
EXPEL_QUESTS = sorted((qid, q["expel_faction"]) for qid, q in gd.quests.items() if q.get("expel_faction"))
SECRET_MD_NPCS = sorted(n for n, v in gd.npcs.items() if v.get("secret_guild") == "mythic_dawn")


def _char():
    c = build_character(gd, name="t", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    c.world_events_fired.append("kvatch_falls")        # 神話黎明現身、主線可接
    stats.recompute_max_resources(c, gd, restore_full=True)
    return c


def _member(fid: str, rank: int = 2):
    c = _char()
    factions.join(c, fid)
    c.factions[fid] = rank
    return c


def _state(c):
    return GameState(player=c, time=GameTime(), rng=RNG(1))


def _topics(c, nid):
    st = _state(c)
    ctx = dialogue.talk_ctx(st, gd, nid)
    att = dialogue.attitude(c, st, gd, nid, ctx)
    return att, [t["id"] for t in dialogue.topics_for(c, st, gd, nid, ctx, att)]


# --- 資料前提 ---------------------------------------------------------------
def test_there_is_an_expel_quest_and_it_targets_a_real_faction():
    assert EXPEL_QUESTS and SECRET_MD_NPCS                          # 非空轉
    assert ("main_oblivion", "mythic_dawn") in EXPEL_QUESTS
    assert all(fid in gd.factions for _, fid in EXPEL_QUESTS)


# --- 逐出 = 乾淨移除 --------------------------------------------------------
def test_accepting_an_expel_quest_removes_the_membership_cleanly():
    for qid, fid in EXPEL_QUESTS:
        c = _member(fid, 3)
        assert factions.is_member(c, fid)
        quests.accept_quest(c, gd, qid)
        assert fid not in c.factions and not factions.is_member(c, fid), (qid, fid)   # 修前:{fid: -1}
        assert factions.rank_index(c, fid) == -1 and factions.rank_name(c, gd, fid) == "非會員"
        assert factions.perk_value(c, gd, fid) == 0.0
        desc = factions.perk_desc(c, gd, fid) or ""
        assert "目前 -" not in desc, desc                                              # 修前:「(目前 -10%)」
        assert quests.is_active(c, qid)


def test_accepting_ordinary_quests_leaves_memberships_alone():
    c = _member("fighters_guild", 0)
    c.factions["thieves_guild"] = 1
    quests.accept_quest(c, gd, "fg1")
    assert c.factions == {"fighters_guild": 0, "thieves_guild": 1}


def test_expelled_player_looks_exactly_like_a_never_member_everywhere_else():
    """逐出後除了「不能再入原組織」,與從未入會者在各讀取點一致(修前:入會被擋、被當同志、結算顯示最高階…)。"""
    for qid, fid in EXPEL_QUESTS:
        x = _member(fid, 3)
        quests.accept_quest(x, gd, qid)
        n = _char()
        for other in gd.factions:
            if other == fid:
                continue
            assert factions.join_block_reason(x, gd, other) == factions.join_block_reason(n, gd, other), (fid, other)
            assert factions.faction_hostility(x, gd, other) == factions.faction_hostility(n, gd, other), (fid, other)
        assert factions.most_hostile_guild(x, gd) == factions.most_hostile_guild(n, gd)
        assert legacy.compute(_state(x), gd, "death")["factions"] == legacy.compute(_state(n), gd, "death")["factions"] == []
        assert world.is_visible(x, gd, "dawn_sanctum") == world.is_visible(n, gd, "dawn_sanctum") is False
        assert [f for f in x.factions] == []                                          # 角色卡 / 公會面板的清單來源


def test_hero_path_player_can_join_the_rival_guild_after_being_expelled():
    """修前被「你身屬神話黎明」擋在戰士公會門外(實際敵意 tier 是 0,沒有任何理由擋)。"""
    x = _member("mythic_dawn", 3)
    assert factions.join_block_reason(x, gd, "fighters_guild") is not None         # 真會員仍擋(對立排他照舊)
    quests.accept_quest(x, gd, "main_oblivion")
    assert factions.join_block_reason(x, gd, "fighters_guild") is None


def test_secret_mythic_dawn_npcs_no_longer_treat_the_expelled_as_a_comrade():
    assert SECRET_MD_NPCS
    for nid in SECRET_MD_NPCS:
        real = _member("mythic_dawn", 2)
        att_r, ids_r = _topics(real, nid)
        assert att_r == "comrade" and "crime_supply" in ids_r, nid                  # 對照:真會員照舊(沒有矯枉過正)
        x = _member("mythic_dawn", 2)
        quests.accept_quest(x, gd, "main_oblivion")
        att_x, ids_x = _topics(x, nid)
        att_n, ids_n = _topics(_char(), nid)
        assert (att_x, ids_x) == (att_n, ids_n), nid                                # 修前:comrade + 全套同志話題
        assert "crime_supply" not in ids_x


# --- 兩種順序一致:接過主線就不能再入會 ---------------------------------------------
def test_cannot_join_after_accepting_the_expel_quest_in_either_order():
    for qid, fid in EXPEL_QUESTS:
        ctrl = _char()
        assert factions.join_block_reason(ctrl, gd, fid) is None                    # 對照:沒接過 → 可入會
        # 順序 A:先入會、再接任務 → 被逐出,之後不能再入
        a = _member(fid, 2)
        quests.accept_quest(a, gd, qid)
        reason_a = factions.join_block_reason(a, gd, fid)
        assert reason_a and "背棄" in reason_a, (qid, reason_a)                      # 修前:「你已是會員。」
        # 順序 B:先接任務、再入會 → 直接擋(修前:可入會,帶著進行中的主線當真會員)
        b = _char()
        quests.accept_quest(b, gd, qid)
        assert not factions.is_member(b, fid)
        reason_b = factions.join_block_reason(b, gd, fid)
        assert reason_b == reason_a, (qid, reason_b)                                 # 兩種順序結果一致


def test_renounced_is_derived_from_existing_quest_state_only():
    for qid, fid in EXPEL_QUESTS:
        c = _char()
        assert not factions.renounced(c, gd, fid)
        c.quests[qid] = {"stage": 0, "branch": 0, "base": 0}                         # 進行中
        assert factions.renounced(c, gd, fid)
        del c.quests[qid]
        c.completed_quests.append(qid)                                               # 已完成(沒有進行中的)
        assert factions.renounced(c, gd, fid)
        assert not any(factions.renounced(c, gd, other) for other in gd.factions if other != fid)


def test_after_the_crisis_the_eradicated_message_takes_priority_and_rivals_stay_open():
    c = _member("mythic_dawn", 2)
    quests.accept_quest(c, gd, "main_oblivion")
    quests._complete(c, gd, "main_oblivion")                                         # 走真正的完成獎勵(eradicate_faction)
    assert c.factions == {} and "mythic_dawn_eradicated" in c.world_events_fired
    assert "徹底覆滅" in factions.join_block_reason(c, gd, "mythic_dawn")
    assert factions.join_block_reason(c, gd, "fighters_guild") is None
    assert legacy.compute(_state(c), gd, "death")["factions"] == []


# --- 舊檔相容:載入遷移 --------------------------------------------------------------
def test_load_migration_drops_legacy_negative_rank_leftovers_and_is_idempotent():
    c = _char()
    c.factions = {"mythic_dawn": -1, "companions": 0, "mages_guild": 2}              # 舊版逐出殘影 + 兩個合法會籍(皆非戰士公會的宿敵)
    c.quests["main_oblivion"] = {"stage": 1, "branch": 0, "base": 0}                 # 窗口期的存檔:主線進行中
    raw = json.loads(json.dumps(_state(c).to_dict()))
    loaded = GameState.from_dict(raw).player
    assert loaded.factions == {"companions": 0, "mages_guild": 2}                    # 殘影清掉、合法會籍(含 0 階)不動
    assert not factions.is_member(loaded, "mythic_dawn") and factions.renounced(loaded, gd, "mythic_dawn")
    assert factions.join_block_reason(loaded, gd, "fighters_guild") is None          # 殘影期擋入會的問題隨載入消失
    assert "背棄" in factions.join_block_reason(loaded, gd, "mythic_dawn")
    before = dict(loaded.factions)
    save_migrations.run_load_migrations(loaded, GameTime(), gd)                      # 冪等:再跑一次不變
    assert loaded.factions == before


def test_legacy_summary_never_shows_a_negative_rank_as_the_top_rank():
    """縱深防禦:即使壞檔繞過了載入遷移,結算也不得把 −1 當成 ranks[-1](最高階)。"""
    c = _char()
    c.factions = {"mythic_dawn": -1, "mages_guild": 1}
    res = legacy.compute(_state(c), gd, "death")
    assert res["factions"] == [(gd.factions["mages_guild"]["name"], gd.factions["mages_guild"]["ranks"][1])]
    ref = _char()
    ref.factions = {"mages_guild": 1}
    assert res["score"] == legacy.compute(_state(ref), gd, "death")["score"]      # 殘影不加分(修前:(−1 + 1) × 60 = 0 也不扣,只是名稱錯)


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
    print("test_expel_faction OK")
