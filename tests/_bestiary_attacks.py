"""怪物「遊戲裡真的會用到的每一招」—— 測試掃描的單一出處(2026-12-10 對抗審查 D1 / D2 之後新增)。

每隻怪都有必填的後備單招 `attack`,另有選填的曲目 `attacks`(`combat.choose_attack`:有曲目就從曲目選,曲目全被 `when` 擋住才退回 `attack`)。
**25 隻怪沒有曲目、只用 `attack`**(jungle_toad / moor_witch / sand_adder / swamp_lizard / strangler_vine / sugar_vine / sand_scorpion…)。
只掃 `attacks` 會漏掉它們 —— 「250 條 on_hit」「0 / 166 帶 infect / disease」都曾是這個漏掃口徑的數字,結果被吸收的命中仍會讓
jungle_toad / moor_witch / sand_adder 傳染疾病,而守衛是綠的。
有曲目的怪,後備 `attack` 多半是曲目某一招的副本(去掉 weight / when / cooldown 後相同;138 隻裡 127 隻),不重複列;不同的(11 隻,例如
sea_sload 的腐蝕黏液)只在後備路徑出現,仍算「會用到」,列入。

任何要「掃全部怪物招式」的測試都該用這裡的 `all_attacks`,不要自己 `enumerate(b["attacks"])`。這是輔助模組(不以 `test_` 開頭,不會被探索成測試)。
"""
import json

_PLAN = frozenset(("weight", "when", "cooldown"))               # 選招用的欄位,不影響「這一招做什麼」


def _core(atk):
    return json.dumps({k: v for k, v in atk.items() if k not in _PLAN}, sort_keys=True, ensure_ascii=False)


def all_attacks(gd):
    """[(怪物 id, where, 招式 dict)];where = 曲目索引(int)或 "attack"(後備 / 單招)。依怪物 id 排序,穩定。"""
    out = []
    for tid, b in sorted(gd.bestiary.items()):
        rep = b.get("attacks") or []
        for idx, a in enumerate(rep):
            out.append((tid, idx, a))
        base = b.get("attack")
        if base and _core(base) not in {_core(a) for a in rep}:
            out.append((tid, "attack", base))
    return out


def live(foe, where):
    """`combat.spawn_creature` 生出來的怪身上對應的那一招(可直接餵 `resolve_attack(attack=…)`)。"""
    return foe.attack if where == "attack" else foe.attacks[where]
