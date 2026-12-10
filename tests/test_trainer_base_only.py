"""訓練師 / 練習只認「基礎」技能(2026-12-09 邏輯怪異第二輪 F1;修正記錄不編 R 號)。

緣起:`main.action_trainer` 的上限檢查、計費、灌入的經驗量、↻ 連訓條件,以及練習提示的熟練度分母,原本全用 `char.skill()`(有效值 =
基礎 + 裝備 / 藥水 / 疾病 / 里程碑 … 各疊加層),違反「成長 / 夾限只用 base_skill()」紅線。實測症狀:
  ‧ 負層(共濟失調 security −10、斯庫瑪戒斷 alchemy 最多 −18):基礎 75 = 訓練師上限、有效 65 → 訓練師照教,連訓到基礎 85(衝過上限 10 級);
  ‧ 正層(皮革 / 玻璃 / 夜刃 / 十字軍套裝、銀舌 / 扒手里程碑、附魔):基礎 65 + 有效 +10 = 75 → 被說「已傾囊相授」,其實還能教 10 級;
  ‧ 灌的是 `skill_threshold(有效)`:有效 > 基礎時多灌殘餘經驗、有效 < 基礎時 5.0 xp < 升一級要 5.8 → 付錢沒升級;費用也隨有效等級漂。
守衛:
  A 負層下訓練師不再把基礎推過上限(真流程 action_trainer,腳本化 ui;含真實疾病層)
  B 正層下不再提早擋人;費用 / 灌入量只看基礎 → 每次買剛好 +1 級、殘餘 xp 不變(有效 −10 … +40 全測)
  C ↻ 連訓在基礎到上限時停(負層下不衝過)
  D 選單標籤的 Lv 與費用都是基礎口徑;練習選單標籤同口徑
  E 靜態守衛:這三個函式的原始碼裡不得出現 `.skill(` 呼叫(只准 base_skill),且掃描器抓得到違規
  F 突變(把 base_skill 偷換成有效值)下 A~D 會紅
"""
import ast
import inspect
import io

from rich.console import Console

import tesrpg.ui.console as ui
ui.console = Console(file=io.StringIO(), force_terminal=True, width=100)

from tesrpg import formulas
from tesrpg import main as M
from tesrpg.creation import build_character
from tesrpg.gamedata import get_gamedata
from tesrpg.models.character import Character
from tesrpg.rng import RNG
from tesrpg.state import GameState, GameTime
from tesrpg.systems import progression, world

gd = get_gamedata()
LOC = "whiterun"


def _state(gold=100000):
    c = build_character(gd, name="學", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
    c.location_id, c.gold = LOC, gold
    return GameState(player=c, time=GameTime(), rng=RNG(3)), c


def _trainable():
    """(spec, sid, cap):此城訓練師有得教、且對該技能沒有宗師加碼(上限 = 一般訓練師上限)的第一個技能。"""
    for spec in world.trainer_specs(gd, LOC):
        for sid in world.trainer_skills(gd, LOC, spec):
            cap = world.trainer_cap(gd, LOC, sid)
            if cap == formulas.TRAINER_CAP:
                return spec, sid, cap
    raise AssertionError("找不到一般上限的可訓練技能(資料變了?)")


class _Trainer:
    """腳本化 ui:依標題回答;記下技能選單的選項(驗標籤)與所有訊息。"""

    def __init__(self, spec, sid, confirm=True):
        self.spec, self.sid, self.confirm_ans = spec, sid, confirm
        self.asked, self.titles, self.msgs, self.skill_options = 0, [], [], None

    def menu(self, title, options, allow_back=False, **kw):
        self.titles.append(title)
        assert len(self.titles) <= 40, "訓練選單被反覆開啟 40 次以上 = 流程空轉"
        if title.startswith("向訓練師學哪一類"):
            return self.spec if self.asked < 1 else None
        if title.startswith("訓練哪項技能"):
            if self.asked < 1:
                self.asked += 1
                self.skill_options = options
                return self.sid
            return None
        return None

    def confirm_fn(self, prompt, *a, **k):
        return self.confirm_ans


def _run_trainer(st, spec, sid, confirm=True):
    script = _Trainer(spec, sid, confirm)
    saved = (ui.menu, ui.confirm, ui.message, ui.show_events)
    ui.menu, ui.confirm = script.menu, script.confirm_fn
    ui.message = lambda text, **k: script.msgs.append(text)
    ui.show_events = lambda *a, **k: None
    try:
        M.action_trainer(st, gd)
    finally:
        ui.menu, ui.confirm, ui.message, ui.show_events = saved
    return script


def _cost_from_base(c, base, n):
    """從基礎等級 base 起連買 n 次的總價(每次 +1 級;價格走真實 service_price)。"""
    total = 0
    for lv in range(base, base + n):
        total += world.service_price(c, gd, world.train_cost(lv))
    return total


def _fresh(sid, base, layer=0):
    """基礎 = base、經驗餘量 0;layer ≠ 0 → 掛一層裝備加成(正)/ 懲罰(負),使有效 = base + layer。"""
    st, c = _state()
    c.skills[sid] = base
    c.skill_xp[sid] = 0.0
    c.equip_skill_bonus = {sid: layer} if layer else {}
    assert c.base_skill(sid) == base and c.skill(sid) == base + layer
    return st, c


# --- A 負層:不再衝過上限 -------------------------------------------------------------
def test_a_negative_layer_cannot_push_the_base_past_the_trainer_cap():
    spec, sid, cap = _trainable()
    st, c = _fresh(sid, cap)
    c.disease_skill_penalty = {sid: -10}                    # 真實的疾病負層(共濟失調同款)
    assert c.skill(sid) == cap - 10 and c.base_skill(sid) == cap
    gold = c.gold
    script = _run_trainer(st, spec, sid)
    assert c.base_skill(sid) == cap, f"基礎被推過上限:{c.base_skill(sid)}"
    assert c.gold == gold and c.trainings_this_level == 0
    assert any("傾囊相授" in m for m in script.msgs), script.msgs


# --- B 正層:不提早擋人;費用 / 經驗只看基礎 --------------------------------------------
def test_a_positive_layer_does_not_make_the_trainer_stop_early():
    spec, sid, cap = _trainable()
    st, c = _fresh(sid, cap - 10, layer=10)                  # 有效 = cap;舊行為在此被擋「已傾囊相授」
    gold = c.gold
    script = _run_trainer(st, spec, sid)
    assert not any("傾囊相授" in m for m in script.msgs), script.msgs
    n = formulas.TRAININGS_PER_LEVEL
    assert c.base_skill(sid) == cap - 10 + n and c.trainings_this_level == n
    assert gold - c.gold == _cost_from_base(c, cap - 10, n)  # 費用逐次按基礎等級計


def test_each_purchase_is_exactly_one_base_level_whatever_the_layer():
    spec, sid, cap = _trainable()
    for layer in (-10, -5, 0, 10, 25, 40):
        st, c = _fresh(sid, 60, layer=layer)
        gold = c.gold
        _run_trainer(st, spec, sid, confirm=False)            # 只買第一次(↻ 答否)
        assert c.base_skill(sid) == 61, (layer, c.base_skill(sid))
        assert abs(c.skill_xp[sid]) < 1e-9, (layer, c.skill_xp[sid])       # 不多灌殘餘、不少灌(舊行為:+10 殘 0.8、−10 不升級)
        assert gold - c.gold == _cost_from_base(c, 60, 1), (layer, gold - c.gold)


# --- C ↻ 連訓 -------------------------------------------------------------------------
def test_the_again_loop_stops_at_the_base_cap_under_a_negative_layer():
    spec, sid, cap = _trainable()
    st, c = _fresh(sid, cap - 2, layer=-10)
    gold = c.gold
    _run_trainer(st, spec, sid, confirm=True)
    assert c.base_skill(sid) == cap and c.trainings_this_level == 2, (c.base_skill(sid), c.trainings_this_level)
    assert gold - c.gold == _cost_from_base(c, cap - 2, 2)


# --- D 標籤 ---------------------------------------------------------------------------
def test_menu_labels_show_the_base_level_and_the_base_price():
    spec, sid, cap = _trainable()
    st, c = _fresh(sid, 50, layer=20)                         # 有效 70 ≠ 基礎 50
    script = _run_trainer(st, spec, sid, confirm=False)
    row = next(o for o in script.skill_options if o[0] == sid)
    price = world.service_price(c, gd, world.train_cost(50))
    assert "(Lv 50)" in row[1] and f"{price} 金" in row[1], row[1]
    assert "(Lv 70)" not in row[1]


def test_practice_labels_use_the_same_base_level():
    spec, sid, cap = _trainable()
    st, c = _fresh(sid, 30, layer=20)
    label = M._practice_option_label(c, gd, sid)
    assert "(Lv 30)" in label and "(Lv 50)" not in label, label


# --- E 靜態守衛 -----------------------------------------------------------------------
_GUARDED = (M.action_trainer, M._practice_option_label, M.action_practice,
            progression.practice_block, progression.practice_quote, progression.practice_cost)   # 練習上限的判斷也只認基礎技能(對抗審查補:practice_block 的突變曾存活)


def _effective_reads(src: str) -> list[int]:
    """原始碼裡所有 `<x>.skill(...)` 呼叫(= 有效技能讀取)的行號;base_skill / skills 字典不算。"""
    tree = ast.parse(src)
    return sorted(n.lineno for n in ast.walk(tree)
                  if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "skill")


def test_the_growth_menus_never_read_the_effective_skill():
    for fn in _GUARDED:
        src = inspect.getsource(fn)
        assert _effective_reads(src) == [], f"{fn.__name__} 又讀了有效技能(成長 / 夾限只准 base_skill):行 {_effective_reads(src)}"


def test_the_scanner_catches_a_regression():
    assert _effective_reads("def f(char, sid):\n    return char.skill(sid)\n") == [2]
    assert _effective_reads("def f(char, sid):\n    return char.base_skill(sid) + char.skills[sid]\n") == []


# --- D2 練習上限(practice_block)也只認基礎 -----------------------------------------------------
def test_the_practice_cap_check_reads_the_base_level_only():
    _, c = _state()
    sid = "blade"
    cap = formulas.PRACTICE_CAP
    c.skills[sid] = cap - 5                                    # 基礎還差 5 級到頂
    c.equip_skill_bonus = {sid: 20}                            # 正層:有效值 = 基礎 + 20 > 上限
    assert c.skill(sid) >= cap
    assert "到頂" not in (progression.practice_block(c, gd, sid) or ""), "正層不該讓人提早被擋在練習上限外"
    c.skills[sid] = cap                                        # 基礎剛到頂
    c.equip_skill_bonus = {sid: -20}                           # 負層:有效值 < 上限
    assert c.skill(sid) < cap
    assert "到頂" in (progression.practice_block(c, gd, sid) or ""), "負層不該讓人衝過練習上限"


# --- F 突變 ---------------------------------------------------------------------------
def _swap(obj, name, value, probes):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        for probe in probes:
            probe()
    except AssertionError:                     # 只認斷言失敗(吞任何例外會讓突變被意外錯誤「抓到」)
        return False
    finally:
        setattr(obj, name, old)
    return True


def test_guards_fail_under_mutation():
    effective_as_base = lambda self, key: self.skill(key)     # 把 base_skill 偷換成有效值 = 回到修前行為
    probes = (test_a_negative_layer_cannot_push_the_base_past_the_trainer_cap,
              test_a_positive_layer_does_not_make_the_trainer_stop_early,
              test_each_purchase_is_exactly_one_base_level_whatever_the_layer,
              test_the_again_loop_stops_at_the_base_cap_under_a_negative_layer,
              test_menu_labels_show_the_base_level_and_the_base_price)
    for probe in probes:                                       # 每個守衛各自在突變下必紅(防「全綠但其實沒在守」)
        assert not _swap(Character, "base_skill", effective_as_base, (probe,)), probe.__name__
    assert not _swap(Character, "base_skill", effective_as_base, (test_practice_labels_use_the_same_base_level,))
    assert not _swap(Character, "base_skill", effective_as_base, (test_the_practice_cap_check_reads_the_base_level_only,))


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()


if __name__ == "__main__":
    run()
