"""公會:入會/晉升門檻、對立排他、階級福利。

扁平化修正(對齊 DESIGN §3.7「晉升需技能門檻 + 完成晉升任務」):
- **入會門檻**:把關技能(`gate_skills` 取最高)須達 `join_skill`,給職業認同。
- **晉升門檻**:每階 `rank_skill_req[rank]` —— 技能不到位就接不到該階晉升任務。
- **對立排他**(`rivals`):不能同時加入勢不兩立的公會。
- **守法**(`lawful`):戰士公會不收/不升有未繳賞金的通緝犯。
- **階級福利**(`perk`):隨階級成長的實質回報(修理折扣/法術折扣/銷贓加成)。

晉升本身仍由 `quests._complete` 在完成晉升任務時觸發。
"""

from __future__ import annotations

from tesrpg.gamedata import GameData
from tesrpg.models import Character


# 犯罪/隱蔽公會(R97):成員身分是秘密,預設不公開 —— NPC 以 `secret_guild` 標(非 `guild`),
# 揭露須會員 / 高好感 / 調查(見 dialogue.secret_guild_revealed)。公開公會走 `guild` 標。
CRIMINAL_GUILDS = {"thieves_guild", "dark_brotherhood", "mythic_dawn"}


def is_criminal_guild(faction_id: str) -> bool:
    return faction_id in CRIMINAL_GUILDS


def is_member(char: Character, faction_id: str) -> bool:
    return faction_id in char.factions


def rank_index(char: Character, faction_id: str) -> int:
    return char.factions.get(faction_id, -1)


def rank_name(char: Character, gamedata: GameData, faction_id: str) -> str:
    idx = rank_index(char, faction_id)
    if idx < 0:
        return "非會員"
    ranks = gamedata.factions[faction_id]["ranks"]
    return ranks[min(idx, len(ranks) - 1)]


def renounced(char: Character, gamedata: GameData, faction_id: str) -> bool:
    """玩家是否已與該組織決裂:接過(進行中或已完成)任何帶 `expel_faction == faction_id` 的任務(如反達貢主線)。

    純衍生自既有的 `char.quests` / `char.completed_quests`,零存檔欄。入會閘(`join_block_reason`)讀它:
    先入會再接任務 → `quests.accept_quest` 移除會籍;先接任務再入會 → 被這裡擋下 —— 兩種順序結果一致。"""
    for qid in (*char.quests, *char.completed_quests):
        if gamedata.quests.get(qid, {}).get("expel_faction") == faction_id:
            return True
    return False


def ensure_faction_fields(char: Character, gamedata: GameData) -> None:
    """載入遷移(冪等):剔除舊版「被逐出」留下的負階級殘影。

    舊版 `quests.accept_quest` 對 `expel_faction` 寫 `char.factions[fid] = -1` 並保留 key → `is_member` 仍為真
    (與 `rank_name`「非會員」並存、擋住對立公會入會、被隱蔽教徒當同志)。現行寫法是直接移除會籍;
    階級 < 0 從來不是合法的會籍,舊檔裡殘留者一律視為已移除(再入會由 `renounced` 照舊擋住)。"""
    for fid, rank in list(char.factions.items()):
        if isinstance(rank, (int, float)) and not isinstance(rank, bool) and rank < 0:
            del char.factions[fid]


# --- 技能把關 -----------------------------------------------------------
def gate_level(char: Character, gamedata: GameData, faction_id: str) -> int:
    """把關技能(`gate_skills`)中的最高等級 —— 代表你在這個領域的造詣。"""
    skills = gamedata.factions[faction_id].get("gate_skills", [])
    return max((char.skill(s) for s in skills), default=0)


def gate_skill_names(gamedata: GameData, faction_id: str) -> str:
    skills = gamedata.factions[faction_id].get("gate_skills", [])
    return "、".join(gamedata.skill_name(s) for s in skills)


def rank_skill_req(gamedata: GameData, faction_id: str, rank: int) -> int:
    reqs = gamedata.factions[faction_id].get("rank_skill_req", [])
    if not reqs or rank < 0:
        return 0
    return reqs[min(rank, len(reqs) - 1)]


def _has_unpaid_bounty(char: Character) -> bool:
    return sum(char.bounties.values()) > 0


def joined_rivals(char: Character, gamedata: GameData, faction_id: str) -> list[str]:
    rivals = gamedata.factions[faction_id].get("rivals", [])
    return [r for r in rivals if r in char.factions]


# --- 宿敵敵意(R96:純衍生自 char.factions,零存檔欄)----------------------
# 公會 fid 視玩家為仇敵 ⟺ 玩家在 fid 的某個 rival 公會中有階級。rivals 入會互斥 →
# 你永不可能同時是某會與其宿敵的會員,故此衍生自洽。tier 隨在宿敵公會的階級成長。
def faction_hostility(char: Character, gamedata: GameData, faction_id: str) -> int:
    """fid 對玩家的敵意 tier(0=無敵意);純衍生、零存檔欄。"""
    if getattr(char, "cover_guild", "") == faction_id:   # R100 臥底:掩護期 B 視你為自己人(不敵視)
        return 0
    if is_member(char, faction_id):     # 自己人;且互斥保證不會同時是其宿敵會員
        return 0
    rivals = gamedata.factions.get(faction_id, {}).get("rivals", [])
    return max((rank_index(char, r) + 1 for r in rivals if is_member(char, r)), default=0)


def is_hostile(char: Character, gamedata: GameData, faction_id: str) -> bool:
    return faction_hostility(char, gamedata, faction_id) >= 1


def most_hostile_guild(char: Character, gamedata: GameData) -> tuple[str | None, int]:
    """敵意最高的公會(給路途宿敵伏擊挑「哪個公會派打手」);決定性走 sorted。"""
    best_fid, best_tier = None, 0
    for fid in sorted(gamedata.factions):
        tier = faction_hostility(char, gamedata, fid)
        if tier > best_tier:
            best_fid, best_tier = fid, tier
    return best_fid, best_tier


# --- 入會 ---------------------------------------------------------------
def join_block_reason(char: Character, gamedata: GameData, faction_id: str) -> str | None:
    """回傳「不能入會」的原因(繁中);可入會則 None。"""
    f = gamedata.factions[faction_id]
    if is_member(char, faction_id):
        return "你已是會員。"
    # 大事件解鎖:某些組織(如神話黎明)須待 world_events_fired 含指定大事件後才現身/可入會
    unlock_event = f.get("unlock_event")
    if unlock_event and unlock_event not in getattr(char, "world_events_fired", []):
        return "此處空無一人 —— 改變世道的大事件尚未到來,這個組織還隱於陰影之中。"
    # 大義覆滅:湮滅危機任一結局後神話黎明徹底滅亡(`<faction>_eradicated` 世界旗標)→ 不可再入會。
    if f"{faction_id}_eradicated" in getattr(char, "world_events_fired", []):
        return "這個組織已在湮滅危機中徹底覆滅 —— 再無人接納你。"
    # 叛離(接過帶 expel_faction 的任務,如反達貢主線):與該組織決裂 —— 不論先入會或先接任務,都不再接納(見 renounced)。
    if renounced(char, gamedata, faction_id):
        return f"你已背棄{f['name']} —— 他們不會再接納你。"
    rivals = joined_rivals(char, gamedata, faction_id)
    if rivals:
        names = "、".join(gamedata.factions[r]["name"] for r in rivals)
        return f"你身屬{names},與本會勢不兩立,恕不接納。"
    if f.get("lawful") and _has_unpaid_bounty(char):
        return "你身負通緝賞金,先把案底了結再來談入會。"
    need = f.get("join_skill", 0)
    if gate_level(char, gamedata, faction_id) < need:
        return f"入會須 {gate_skill_names(gamedata, faction_id)} 任一達 {need}(你目前 {gate_level(char, gamedata, faction_id)})。"
    return None


def can_join(char: Character, gamedata: GameData, faction_id: str) -> bool:
    return join_block_reason(char, gamedata, faction_id) is None


def join(char: Character, faction_id: str) -> None:
    if faction_id not in char.factions:
        char.factions[faction_id] = 0      # 入會即最低階


# --- 晉升門檻 -----------------------------------------------------------
def meets_rank_skill(char: Character, gamedata: GameData, faction_id: str) -> bool:
    """是否達到「接取當前階級晉升任務」所需的技能門檻。"""
    rank = rank_index(char, faction_id)
    return gate_level(char, gamedata, faction_id) >= rank_skill_req(gamedata, faction_id, rank)


def advance_block_reason(char: Character, gamedata: GameData, faction_id: str) -> str | None:
    """回傳「目前無法晉升」的原因;可接晉升任務則 None。"""
    f = gamedata.factions[faction_id]
    rank = rank_index(char, faction_id)
    if rank >= len(f.get("rank_quests", [])):
        return "你已達公會目前開放的最高階級,暫無新委託(更多晉升內容待後續更新)。"
    if f.get("lawful") and _has_unpaid_bounty(char):
        return "通緝在身,公會暫停你的晉升 —— 先繳清賞金。"
    need = rank_skill_req(gamedata, faction_id, rank)
    if gate_level(char, gamedata, faction_id) < need:
        return (f"晉升下一階須 {gate_skill_names(gamedata, faction_id)} 任一達 {need}"
                f"(你目前 {gate_level(char, gamedata, faction_id)}) —— 多歷練再回來。")
    return None


# --- 階級福利(perk)----------------------------------------------------
def perk_value(char: Character, gamedata: GameData, faction_id: str) -> float:
    """會員在此公會的福利強度(隨階級成長,夾限到 cap);非會員=0。"""
    if not is_member(char, faction_id):
        return 0.0
    perk = gamedata.factions[faction_id].get("perk")
    if not perk:
        return 0.0
    return min(perk["cap"], perk["per_rank"] * rank_index(char, faction_id))


def _best_perk(char: Character, gamedata: GameData, kind: str) -> float:
    """跨所有已入會公會,取指定 perk 類型的最佳值。"""
    best = 0.0
    for fid in char.factions:
        perk = gamedata.factions.get(fid, {}).get("perk")
        if perk and perk["kind"] == kind:
            best = max(best, perk_value(char, gamedata, fid))
    return best


def armory_discount(char: Character, gamedata: GameData) -> float:
    """戰士公會:軍械庫之誼 —— 在鐵匠/商店買武器、護甲的折扣(0..1)。"""
    return _best_perk(char, gamedata, "armory_discount")


def spell_discount(char: Character, gamedata: GameData) -> float:
    """法師公會:公會販售法術的折扣(0..1)。"""
    return _best_perk(char, gamedata, "spell_discount")


def sell_bonus(char: Character, gamedata: GameData) -> float:
    """盜賊公會:出售(銷贓)價的加成比例(0..1)。"""
    return _best_perk(char, gamedata, "sell_bonus")


def conjure_boon(char: Character, gamedata: GameData) -> float:
    """神話黎明:達貢之佑 —— 召喚物生命/駐留的強化比例(0..cap)。"""
    return _best_perk(char, gamedata, "conjure_boon")


def restoration_boon(char: Character, gamedata: GameData) -> float:
    """九神騎士團:聖光眷顧 —— 治療法術回復量的強化比例(0..cap)。"""
    return _best_perk(char, gamedata, "restoration_boon")


def merc_discount(char: Character, gamedata: GameData) -> float:
    """戰友團:盾袍之誼 —— 招募傭兵盟友的酬金折扣(0..cap)。"""
    return _best_perk(char, gamedata, "merc_discount")


def sun_ward(char: Character, gamedata: GameData) -> float:
    """血族(R52):晝行之佑 —— 日光灼傷遞減比例(0..cap;只 vampirism 讀)。"""
    return _best_perk(char, gamedata, "sun_ward")


def beast_vigor(char: Character, gamedata: GameData) -> float:
    """獵群(R52):獸血之盛 —— 獸形時程延長 + 吞噬回血強化比例(0..cap;只 lycanthropy 讀)。"""
    return _best_perk(char, gamedata, "beast_vigor")


def perk_desc(char: Character, gamedata: GameData, faction_id: str) -> str | None:
    """給 UI 顯示的福利說明(含目前強度)。"""
    perk = gamedata.factions[faction_id].get("perk")
    if not perk:
        return None
    val = perk_value(char, gamedata, faction_id)
    pct = int(round(val * 100))
    return f"{perk['desc']}(目前 {pct}%)"
