"""Playwright desktop browser regressions for the production Web UI.

This suite deliberately sits outside tests/test_*.py: tests/run_all.py remains the
stdlib-only unit suite, while check.sh invokes this file as a separate hard gate.
The fixture serves the real index.html through the production HTTP/SSE handler and
injects deterministic frames, so Chromium exercises rendering and /input end to end.
"""

from __future__ import annotations

import json
import queue
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright
except ImportError as exc:  # pragma: no cover - exercised by developer setup failures
    raise SystemExit(
        "Playwright 未安裝。請安裝 dev 依賴後執行: "
        "python3 -m playwright install --with-deps chromium"
    ) from exc

from tesrpg.web.backend import WebBackend
from tesrpg.web.server import _make_handler


def _hud() -> dict:
    return {
        "name": "伊蓮娜",
        "level": 18,
        "gold": 742,
        "time": "4E 201 · 霜落 12日 14時",
        "hp": [118, 140],
        "mp": [82, 110],
        "fp": [96, 130],
        "statuses": ["中毒"],
        "buffs": [{"label": "橡木護甲", "remain": 2}],
        "party": [{"name": "莉迪亞", "hp": [94, 120], "downed": False}],
        "allies": [],
        "can_level": True,
    }


def _combat_data(enemy_hp: int = 86) -> dict:
    return {
        "me": {
            "name": "伊蓮娜",
            "hp": [118, 140],
            "mp": [82, 110],
            "fp": [96, 130],
            "tags": [{"s": "護甲2", "good": True}],
        },
        "allies": [
            {"name": "莉迪亞", "hp": [94, 120], "mp": [0, 0], "fp": [70, 100], "tags": []}
        ],
        "enemies": [
            {
                "name": "寒霜蜘蛛",
                "idx": 1,
                "hp": [enemy_hp, 120],
                "mp": [0, 0],
                "fp": [60, 60],
                "tags": [{"s": "燃燒2", "good": False}],
                "key": "0",
            },
            {
                "name": "雪地巨魔",
                "idx": 2,
                "hp": [164, 210],
                "mp": [0, 0],
                "fp": [80, 80],
                "tags": [],
                "key": "1",
            },
        ],
    }


def _combat_prompt() -> dict:
    return {
        "type": "grouped",
        "title": "你的回合",
        "groups": [
            {
                "header": "攻擊",
                "options": [
                    {"key": "repeat", "label": "↻ 再攻:寒霜蜘蛛"},
                    {"key": "attack", "label": "攻擊", "note": "攻擊（鋼長劍 · 盾擊)"},
                ],
            },
            {
                "header": "架式",
                "options": [
                    {
                        "key": "guard",
                        "label": "重盾掩體",
                        "chips": [{"text": "攻擊變緩·卸力-38%·元素-26%·回氣+2/回"}],
                        "note": "重盾掩體（攻擊變緩 · 卸力-38% · 元素-26% · 回氣+2/回)",
                    }
                ],
            },
            {
                "header": "應變",
                "options": [
                    {
                        "key": "vanish",
                        "label": "隱遁再襲",
                        "chips": [{"text": "偷襲·不閃避·70%·剩3次"}],
                        "note": "隱遁再襲（重獲偷襲·不閃避·成功率 70%,剩 3 次)",
                    },
                    {"key": "item", "label": "🧪 用藥", "note": "🧪 用藥（喝下藥水 · 耗一回合)"},
                ],
            },
            {"header": "脫戰", "options": [{"key": "flee", "label": "逃跑"}]},
        ],
        "extra_keys": [],
        "cta_keys": [],
    }


def _dense_combat_prompt() -> dict:
    return {
        "type": "grouped",
        "title": "你的回合",
        "groups": [
            {
                "header": "攻擊",
                "options": [
                    {"key": "repeat", "label": "↻ 再攻:寒霜蜘蛛"},
                    {
                        "key": "attack",
                        "label": "攻擊",
                        "chips": [{"text": "鋼長劍·盾擊"}],
                        "note": "攻擊（鋼長劍 · 盾擊)",
                    },
                    {"key": "aimed", "label": "瞄準射", "chips": [{"text": "強擊·額外耗體"}]},
                    {"key": "volley", "label": "箭雨", "chips": [{"text": "全體60%·倍耗體"}]},
                ],
            },
            {
                "header": "威能·戰技",
                "options": [
                    {"key": "cast", "label": "施法", "note": "施法（選擇法術)"},
                    {"key": "power", "label": "星座之力", "chips": [{"text": "龍吼:不卸之力"}]},
                    {"key": "racial_power", "label": "種族之力", "chips": [{"text": "先祖之怒"}]},
                ],
            },
            {
                "header": "架式",
                "options": [
                    {
                        "key": "guard",
                        "label": "重盾掩體",
                        "chips": [{"text": "攻擊變緩·卸力-38%·元素-26%·回氣+2/回"}],
                        "note": "重盾掩體（攻擊變緩 · 卸力-38% · 元素-26% · 回氣+2/回)",
                    },
                    {
                        "key": "wall",
                        "label": "盾牆",
                        "chips": [{"text": "減傷·嘲諷·護同袍·每回合耗6體"}],
                        "note": "盾牆（減傷 · 嘲諷 · 保護同伴 · 每回合耗 6 體力)",
                    },
                ],
            },
            {
                "header": "應變",
                "options": [
                    {
                        "key": "vanish",
                        "label": "隱遁再襲",
                        "chips": [{"text": "偷襲·不閃避·70%·剩3次"}],
                        "note": "隱遁再襲（重獲偷襲·不閃避·成功率 70%,剩 3 次)",
                    },
                    {"key": "deathmark", "label": "死亡標記", "chips": [{"text": "標記一敵·耗15體"}]},
                    {
                        "key": "item",
                        "label": "🧪 用藥",
                        "chips": [{"text": "喝藥·耗1回合"}],
                        "note": "🧪 用藥（喝下藥水 · 耗一回合)",
                    },
                    {
                        "key": "rest",
                        "label": "喘息",
                        "chips": [{"text": "回體~18·耗1回合·解架式"}],
                        "note": "喘息（回復體力 · 耗一回合 · 解除架式)",
                    },
                ],
            },
            {"header": "脫戰", "options": [{"key": "flee", "label": "逃跑"}]},
        ],
        "extra_keys": [],
        "cta_keys": [],
    }


def _map_data() -> dict:
    def node(node_id, name, x, y, province, *, here=False, guild=None, services=(), hops=None, hours=None,
             blocked=False):
        svc = [guild] if guild else []
        return {
            "id": node_id,
            "name": name,
            "type": "city",
            "type_cn": "城市",
            "pos": [x, y],
            "province": province,
            "here": here,
            "visited": True,
            "danger": 1,
            "quest": False,
            "reinfested": False,
            "svc": svc,
            "svc_all": svc + list(services),
            "hops": hops,
            "hours": hours,
            "blocked": blocked,
        }

    return {
        "provinces": [{"name": "天際"}, {"name": "西羅帝爾"}],
        "grid": {
            "cols": 40,
            "rows": 24,
            "nodes": [
                node("whiterun", "白漫城", 9, 12, "天際", here=True, guild="戰士公會", services=("鐵匠",)),
                node("winterhold", "冬堡", 19, 5, "天際", guild="法師公會", services=("旅店",), hops=2, hours=12),
                node("dawnstar", "晨星城", 13, 7, "天際", services=("商人",), hops=1, hours=5),
                node("bruma", "布魯瑪", 16, 17, "西羅帝爾", guild="盜賊公會", services=("商人",), hops=1, hours=7),
                node("riften", "裂谷城", 22, 14, "天際", services=("馬廄",), blocked=True),      # R180:被路線偏好擋下
                node("falkreath", "佛克瑞斯", 7, 16, "天際", services=("告示板",)),               # 本來就沒路
            ],
            "edges": [
                {"a": "whiterun", "b": "winterhold", "h": 6},
                {"a": "whiterun", "b": "dawnstar", "h": 5},
                {"a": "whiterun", "b": "bruma", "h": 7},
            ],
        },
    }


def _sheet_data() -> dict:
    """角色卡 fixture(照 console._sheet_view 形狀;三專精技能數對齊真實 7/7/8)。"""
    def sk(name, level, major=False):
        return {"name": name, "level": level, "major": major}
    return {
        "name": "Quintilius", "race": "高精靈", "sex": "男", "sign": "法師座", "cls": "法師",
        "spec": "魔法", "level": 1, "level_xp": [0, 12],
        "hp": [60, 60], "mp": [270, 270], "fp": [155, 155],
        "encumbrance": 150, "gold": 50, "weapon": "鐵長劍（傷害 10·刀劍 5·劍）",
        "resist": "魔法+5%　疾病+75%", "fame": 0, "infamy": 0, "bounty": 0,
        "attrs": [{"name": "力量", "value": 30, "favored": False},
                  {"name": "智力", "value": 60, "favored": True}],
        "spec_names": {"combat": "戰鬥", "magic": "魔法", "stealth": "潛行"},
        "skills": {
            "combat": [sk(n, 5) for n in ("運動", "刀劍", "格擋", "鈍器", "徒手", "重甲", "鍛造")],
            "magic": [sk(n, 35, True) for n in ("煉金", "變化", "召喚", "毀滅", "幻術", "神秘", "恢復")],
            "stealth": [sk(n, 5) for n in ("雜技", "輕甲", "射術", "交易", "安全", "潛行", "偵查", "口才")],
        },
    }


class _FixtureServer:
    def __init__(self) -> None:
        self.backend = WebBackend()
        index_html = (ROOT / "tesrpg" / "web" / "static" / "index.html").read_bytes()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self.backend, index_html))
        self.httpd.daemon_threads = True
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.httpd.server_address
        self.url = f"http://{host}:{port}/"

    def emit(self, *, blocks: list, prompt: dict, hud=None, resend: bool = False) -> dict:
        with self.backend._lock:
            self.backend.seq += 1
            self.backend.prompt_id += 1
            frame = {
                "seq": self.backend.seq,
                "prompt_id": self.backend.prompt_id,
                "blocks": blocks,
                "prompt": prompt,
                "hud": hud,
                "resend": resend,
            }
            self.backend.last_frame = frame
            self.backend.awaiting = True
        self.backend.outbound.put(frame)
        return frame

    def answer(self, timeout: float = 3.0):
        return self.backend.inbound.get(timeout=timeout)

    def close(self) -> None:
        self.backend.new_generation()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=3)


class BrowserRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.playwright = sync_playwright().start()
        try:
            cls.browser = cls.playwright.chromium.launch(headless=True)
        except PlaywrightError as exc:
            cls.playwright.stop()
            raise RuntimeError(
                "Chromium 無法啟動。請執行: "
                "python3 -m playwright install --with-deps chromium"
            ) from exc

    @classmethod
    def tearDownClass(cls) -> None:
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self) -> None:
        self.server = _FixtureServer()
        self.context = self.browser.new_context(
            viewport={"width": 1280, "height": 800},
            color_scheme="dark",
            locale="zh-TW",
        )
        self.page = self.context.new_page()
        self.page_errors = []
        self.page.on("pageerror", lambda exc: self.page_errors.append(str(exc)))

    def tearDown(self) -> None:
        self.context.close()
        self.server.close()
        if self.page_errors:
            self.fail("瀏覽器 JavaScript 例外:\n" + "\n".join(self.page_errors))

    def _open(self, wait_for: str) -> None:
        self.page.goto(self.server.url, wait_until="domcontentloaded")
        self.page.locator(wait_for).wait_for(state="visible")

    def test_steal_menu_keeps_per_item_rates_after_visiting_the_buy_panel_r199(self) -> None:
        """R199 審查 major:買貨面板(列帶 data-key=物品 id)在「返回」後仍殘留於畫面;行竊選單若用裸物品 id 當 key,
        前端 wireActionableRows 會讓殘留列「接管」同 key 選項並移除選單按鈕 → 每件的「得手 N%」整個消失
        (實測:只剩「返回」+ 14 列舊面板)。走真 action_shop + 真 WebBackend + 真 Chromium:購買 → 返回 → 行竊 → 選一件。"""
        import io
        import threading

        from rich.console import Console

        import tesrpg.ui.console as ui
        from tesrpg import main as game_main
        from tesrpg.creation import build_character
        from tesrpg.gamedata import get_gamedata
        from tesrpg.rng import RNG
        from tesrpg.state import GameState, GameTime
        from tesrpg.systems import stats, world

        gd = get_gamedata()
        char = build_character(gd, name="客", sex="male", race="nord", birthsign="warrior", class_id="warrior")
        char.skills.update(sneak=60, security=40)
        stats.recompute_max_resources(char, gd, restore_full=True)
        char.fatigue = char.max_fatigue
        char.location_id = next(
            loc for loc in gd.world["locations"]
            if len({(gd.item(i).get("weight", 0) or 0) for i in world.merchant_catalog(gd, loc)}) >= 3)
        char.gold = 500
        state = GameState(player=char, time=GameTime(), rng=RNG(7))

        saved = (ui.console, ui._web)
        ui.use_web_backend(self.server.backend, Console(record=True, file=io.StringIO(), width=100))
        self.addCleanup(lambda: (setattr(ui, "console", saved[0]), setattr(ui, "_web", saved[1])))
        threading.Thread(target=game_main.action_shop, args=(state, gd), daemon=True).start()

        def wait_text(text: str) -> None:
            self.page.wait_for_function(
                "t => document.querySelector('#prompt').innerText.includes(t)", arg=text, timeout=8000)

        def click(text: str) -> None:
            self.page.locator("#prompt button", has_text=text).first.click()

        self.page.goto(self.server.url, wait_until="domcontentloaded")
        wait_text("商店(你有")
        click("購買")
        wait_text("買什麼?")
        click("返回")                                   # 回到商店選單;買貨面板仍殘留在畫面上
        wait_text("商店(你有")
        click("行竊")
        wait_text("行竊哪件?")
        self.page.wait_for_timeout(200)
        buttons = self.page.locator("#prompt button").all_inner_texts()
        rated = [t for t in buttons if "得手" in t]
        self.assertGreaterEqual(len(rated), 3, f"行竊選單按鈕被殘留面板蓋掉:{buttons}")
        self.assertEqual(self.page.locator(".tappable").count(), 0, "殘留的買貨面板列接管了行竊選項")
        self.assertIn("重物更難得手", self.page.locator("#prompt").inner_text())
        t0 = state.time.absolute_hours()
        self.page.locator("#prompt button", has_text="得手").first.click()    # 選一件 → 真的行竊(推進時間)
        # R226:失手時衛兵會趕到(盤查選單),得手則回商店選單 —— 兩種結局都算「選單接得上」(本測試固定種子下恰好失手)
        self.page.wait_for_function(
            "() => { const t = document.querySelector('#prompt').innerText;"
            " return t.includes('商店(你有') || t.includes('如何應對?'); }", timeout=8000)
        self.assertGreater(state.time.absolute_hours(), t0)

    def test_surrender_menu_has_leave_and_no_resist_r226(self) -> None:
        """R226:廣場「向衛兵自首」的盤查選單 —— 有「轉身離開」、沒有「拔劍反抗」;選離開後賞金不變、函式立即結束(真 Chromium)。"""
        import io
        import threading

        from rich.console import Console

        import tesrpg.ui.console as ui
        from tesrpg import main as game_main
        from tesrpg.creation import build_character
        from tesrpg.gamedata import get_gamedata
        from tesrpg.rng import RNG
        from tesrpg.state import GameState, GameTime
        from tesrpg.systems import crime

        gd = get_gamedata()
        char = build_character(gd, name="客", sex="male", race="nord", birthsign="warrior", class_id="warrior")
        char.location_id, char.gold = "whiterun", 500
        prov = crime.province_of(char, gd)
        char.bounties[prov] = 150
        state = GameState(player=char, time=GameTime(), rng=RNG(7))
        saved = (ui.console, ui._web)
        ui.use_web_backend(self.server.backend, Console(record=True, file=io.StringIO(), width=100))
        self.addCleanup(lambda: (setattr(ui, "console", saved[0]), setattr(ui, "_web", saved[1])))
        th = threading.Thread(target=game_main.action_surrender, args=(state, gd), daemon=True)
        th.start()
        self.page.goto(self.server.url, wait_until="domcontentloaded")
        self.page.wait_for_function(
            "t => document.querySelector('#prompt').innerText.includes(t)", arg="如何應對?", timeout=8000)
        buttons = " | ".join(self.page.locator("#prompt button").all_inner_texts())
        self.assertIn("轉身離開", buttons)
        self.assertIn("繳清罰金", buttons)
        self.assertNotIn("拔劍反抗", buttons)
        self.page.locator("#prompt button", has_text="轉身離開").click()
        th.join(8)                                                              # 函式結束後網頁不會再送新選單(舊選單留在畫面上)→ 等行程收尾
        self.assertFalse(th.is_alive(), "選「轉身離開」後 action_surrender 應立即結束")
        self.assertEqual(crime.bounty(char, prov), 150)                         # 反悔:賞金不變

    def test_stale_panel_rows_never_take_over_a_later_menu_but_navigation_rows_stay_r201(self) -> None:
        """R201(R199 D5 收尾):畫面上殘留(舊幀)的面板列不得接管之後純選單幀的同 key 選項。
        R199 實測:買貨面板殘留 → 行竊選單用裸物品 id 當 key 相撞 → 選項按鈕連「得手 N%」標籤整個被移除。
        前端 wireActionableRows 只接管「本幀重畫」的列;go:*(地城方位格 / 地點出口)導航列例外,殘留仍可點。
        腳本幀(不靠遊戲碼):故意讓第二幀選單用「裸」物品 id(= R199 修前的行竊選單),驗證結構性防線本身。"""
        inv = {
            "items": [
                {"key": "iron_sword", "kind": "weapon", "tier": "common", "label": "鐵劍"},
                {"key": "healing_potion", "kind": "potion", "tier": "common", "label": "治療藥水 ×2"},
            ],
            "gold": 100, "weight": 3.0, "max": 120, "over": False,
        }
        # 幀 1:背包面板 + 選物品選單(同幀)→ 列接管選項(設計意圖,行為不變)
        self.server.emit(
            blocks=[{"kind": "view", "name": "inventory", "data": inv}],
            prompt={"type": "menu", "title": "選擇物品(查看/操作)", "allow_back": True,
                    "options": [{"key": "iron_sword", "label": "鐵劍"}, {"key": "healing_potion", "label": "治療藥水 ×2"}],
                    "extra_keys": [], "cta_keys": []},
            hud=_hud(),
        )
        self._open(".inv-row >> nth=0")
        self.assertEqual(self.page.locator(".inv-row.tappable").count(), 2, "同幀面板列應接管選項(設計意圖)")
        self.assertEqual(self.page.locator("#prompt button", has_text="鐵劍").count(), 0, "被接管的選項按鈕應被移除")
        self.page.locator(".inv-row", has_text="鐵劍").click()
        self.assertEqual(self.server.answer(), "iron_sword")

        # 幀 2:純敘事 + 純選單幀(無狀態塊;背包面板仍殘留在畫面上),選項 key 與殘留列相同(裸 id)
        self.server.emit(
            blocks=[{"kind": "log", "html": "<span>你壓低身形,摸向貨架…</span>"}],
            prompt={"type": "menu", "title": "行竊哪件?", "allow_back": True,
                    "options": [{"key": "iron_sword", "label": "鐵劍 — 得手 52%"},
                                {"key": "healing_potion", "label": "治療藥水 — 得手 81%"}],
                    "extra_keys": [], "cta_keys": []},
            hud=_hud(),
        )
        self.page.wait_for_function(
            "t => document.querySelector('#prompt').innerText.includes(t)", arg="行竊哪件?", timeout=8000)
        self.assertEqual(self.page.locator(".inv-row").count(), 2, "前提:殘留的舊面板仍在畫面上(否則本測試空轉)")
        self.assertEqual(self.page.locator(".tappable").count(), 0, "殘留面板列不得接管之後選單的選項")
        rated = [t for t in self.page.locator("#prompt button").all_inner_texts() if "得手" in t]
        self.assertEqual(len(rated), 2, f"選單按鈕(含得手 N% 標籤)必須保留:{rated}")
        self.page.locator("#prompt button", has_text="得手 81%").click()
        self.assertEqual(self.server.answer(), "healing_potion")                 # 按鈕仍可作答

        # 幀 3:地城格面板 + 選單(同幀)→ 方位格可點,方位按鈕保留(R113:go:* 不移除按鈕)
        cur = {"icon": "@", "type": "empty", "explored": True, "current": True, "move": None}

        def cell(move):
            return {"icon": "·", "type": "empty", "explored": True, "current": False, "move": move}
        grid = {"name": "測試地城", "n": 3, "layer": 1, "layers": 1, "legend": "@ 你",
                "rows": [[cell(None), cell("go:n"), cell(None)],
                         [cell("go:w"), cur, cell("go:e")],
                         [cell(None), cell("go:s"), cell(None)]]}
        dungeon_prompt = {"type": "menu", "title": "地城探索",
                          "options": [{"key": "go:n", "label": "往北"}, {"key": "go:e", "label": "往東"},
                                      {"key": "go:s", "label": "往南"}, {"key": "go:w", "label": "往西"}],
                          "extra_keys": [], "cta_keys": []}
        self.server.emit(blocks=[{"kind": "view", "name": "dungeon_grid", "data": grid}], prompt=dungeon_prompt, hud=_hud())
        self.page.locator(".dgcell.tappable").first.wait_for()
        self.assertEqual(self.page.locator(".dgcell.tappable").count(), 4)
        self.assertEqual(self.page.locator("#prompt button", has_text="往北").count(), 1, "方位按鈕應保留")
        self.page.locator("#prompt button", has_text="往北").click()
        self.assertEqual(self.server.answer(), "go:n")

        # 幀 4:同一張地城格殘留 + 純選單幀 → 導航列(go:*)跨幀仍可點(地城流程確實會出現這種幀),按鈕仍保留
        self.server.emit(blocks=[{"kind": "log", "html": "<span>你往北走了一步。</span>"}], prompt=dungeon_prompt, hud=_hud())
        self.page.wait_for_function(
            "() => document.querySelectorAll('#log').length > 0 && document.querySelector('#log').innerText.includes('往北走了一步')",
            timeout=8000)
        self.assertEqual(self.page.locator(".dgcell.tappable").count(), 4, "go:* 導航列殘留時仍應可點")
        self.assertEqual(self.page.locator("#prompt button", has_text="往北").count(), 1)
        self.page.locator(".dgcell.tappable").nth(0).click()
        self.assertEqual(self.server.answer(), "go:n")

    def test_hud_marks_the_anchored_servant_as_permanent_and_others_keep_their_turns_r203(self) -> None:
        """R203b 永契之僕:契僕不逾時 → HUD 盟友列顯示「永駐」而非剩餘回合;一般召喚物仍顯示剩餘回合(行為不變)。"""
        hud = _hud()
        hud["allies"] = [{"name": "魔人", "hp": [70, 70], "turns": 5, "anchor": True},
                         {"name": "火焰魔靈", "hp": [30, 30], "turns": 4, "anchor": False},
                         {"name": "舊存檔召喚物", "hp": [20, 20], "turns": 3}]       # 無 anchor 欄(相容)
        self.server.emit(blocks=[], prompt={"type": "menu", "title": "要做什麼?", "options": [{"key": "a", "label": "甲"}],
                                            "extra_keys": [], "cta_keys": []}, hud=hud)
        self._open(".h-team.summon >> nth=0")
        rows = self.page.locator(".h-team.summon").all_inner_texts()
        self.assertEqual(len(rows), 3, rows)
        self.assertIn("魔人(召) 70/70 ·永駐", rows[0])
        self.assertNotIn("5", rows[0].split("70/70")[1], "契僕不顯示剩餘回合數")
        self.assertTrue(rows[1].endswith("·4"), rows[1])
        self.assertTrue(rows[2].endswith("·3"), rows[2])

    def test_long_r202_menu_labels_stay_inside_the_viewport_on_desktop_and_phone_r202(self) -> None:
        """R202 可見性包把數字塞進選單標籤(祭壇「得…｜代價…」、行竊「得手 · 失手賞金」、淬鍊「傷害 +a→+b」、
        陷阱方位「^ 機關·閃避…」、附魔結果標籤)→ 標籤變長。用真標籤建構函式產生最長的幾條,桌面與手機寬度都不得橫向溢出,
        且每個按鈕的右緣不超出視窗(審查:本測試量的是版面溢出,不證明文字未被截;長標籤在窄寬度會折行,純視覺)。"""
        from tesrpg import main as game_main
        from tesrpg.creation import build_character
        from tesrpg.gamedata import get_gamedata
        from tesrpg.systems import enchanting

        gd = get_gamedata()
        char = build_character(gd, name="客", sex="male", race="nord", birthsign="warrior", class_id="warrior")
        shrine_labels = [game_main._shrine_offer_label(char, gd, o)
                         for f in gd.dungeon_features.values() if isinstance(f, dict) and f.get("kind") == "shrine"
                         for o in f["offers"]]
        dear = max(gd.items, key=lambda i: (gd.item(i).get("value") or 0, len(gd.item_name(i))))
        gem = next(i for i in gd.items if gd.item(i).get("kind") == "soul_gem")
        labels = [
            max(shrine_labels, key=len),
            game_main._steal_option_label(char, gd, dear, 12),
            f"{gd.item_name('iron_sword')} +4/5({game_main._temper_effect_text(char, gd, 'iron_sword', 5)})　需 {gd.item_name('iron_ingot')}(有 12)",
            "往東 →" + game_main._trap_step_hint(char, gd, {"damage": [12, 24]}),
            f"荊棘反傷 → {enchanting.preview_label(char, gd, 'armor', 'thorns', '', gem)}",
            f"強化刀劍 +99 / 抗火焰 +25%",
        ]
        self.assertGreater(len(max(labels, key=len)), 40, "夾具要真的產生長標籤")
        self.server.emit(
            blocks=[],
            prompt={"type": "menu", "title": "R202 長標籤", "allow_back": True,
                    "options": [{"key": f"k{i}", "label": lbl} for i, lbl in enumerate(labels)],
                    "extra_keys": [], "cta_keys": []},
            hud=_hud(),
        )
        self._open("#prompt button >> nth=0")
        for width in (1280, 390):
            self.page.set_viewport_size({"width": width, "height": 800})
            self.page.wait_for_timeout(150)
            overflow = self.page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
            self.assertLessEqual(overflow, 0, f"寬 {width}:頁面橫向溢出 {overflow}px")
            rights = self.page.evaluate(
                "() => Array.from(document.querySelectorAll('#prompt button')).map(b => b.getBoundingClientRect().right)")
            self.assertGreaterEqual(len(rights), len(labels))
            self.assertLessEqual(max(rights), width + 1, f"寬 {width}:有按鈕超出視窗右緣")

    def test_combat_card_fatigue_and_second_breath_tags_with_hover_tips_r197(self) -> None:
        """R197:我方卡片的「體力不足 / 力竭」與「二次呼吸 可用 / 已用」標籤 —— 文字、好壞色階、滑鼠停留說明(title);
        一般狀態標籤(沒有 tip)不帶 title → 舊行為不變。"""
        data = _combat_data()
        data["me"]["tags"] = [
            {"s": "體力不足 命中−16% 法效−15%", "good": False,
             "tip": "體力偏低的懲罰:普通攻擊命中率 −16 個百分點(出招會先耗體力再擲命中,故以出招後的體力計)、"
                    "法術效果 −15%(以出招前的體力計)。體力恢復後消失。"},
            {"s": "二次呼吸 可用", "good": True,
             "tip": "運動 100 里程碑:每場戰鬥一次,體力降到 25% 以下時,於你的回合開頭免耗回合回一次調息量。"},
            {"s": "護甲2", "good": True},
            {"s": "跳脫測試", "good": None, "tip": '含"引號"與<b>粗體</b>&符號'},
        ]
        self.server.emit(blocks=[{"kind": "view", "name": "combat", "data": data}], prompt=_combat_prompt(), hud=_hud())
        self._open(".combat-flow")

        tags = self.page.locator(".cbt.me .cname .ct")
        self.assertEqual(tags.count(), 4)
        self.assertEqual(tags.nth(0).inner_text(), "體力不足 命中−16% 法效−15%")
        self.assertIn("debuff", tags.nth(0).get_attribute("class"))
        self.assertIn("個百分點", tags.nth(0).get_attribute("title"))
        self.assertEqual(tags.nth(1).inner_text(), "二次呼吸 可用")
        self.assertNotIn("debuff", tags.nth(1).get_attribute("class"))
        self.assertIn("buff", tags.nth(1).get_attribute("class"))
        self.assertIn("調息量", tags.nth(1).get_attribute("title"))
        self.assertIsNone(tags.nth(2).get_attribute("title"), "一般狀態標籤不該憑空帶 title")
        # tip 內的 " < > & 必須被轉義成屬性值:原樣出現在 title、且不可長出 <b> 元素(不破版 / 不注入)
        self.assertEqual(tags.nth(3).get_attribute("title"), '含"引號"與<b>粗體</b>&符號')
        self.assertEqual(self.page.locator(".cbt.me .cname b").count(), 0)
        self.assertIsNone(self.page.locator(".cbt.foe .cname .ct").first.get_attribute("title"))
        self.assertTrue(
            self.page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"),
            "新增標籤造成水平溢出",
        )
        # 窄寬度(手機 390px):標籤變長後必須整枚換行,不可攔腰折成兩行(.ct white-space:nowrap)
        self.page.set_viewport_size({"width": 390, "height": 800})
        for i in range(tags.count()):
            self.assertEqual(tags.nth(i).evaluate("el => el.getClientRects().length"), 1, f"標籤 {i} 在窄寬度被折成多行")
        self.assertTrue(
            self.page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"),
            "窄寬度出現水平溢出",
        )

    def test_desktop_combat_render_submit_and_scroll(self) -> None:
        narrative = [
            {"kind": "log", "html": f"<span>旅程紀錄 {i:02d}:風雪仍未止息。</span>"}
            for i in range(1, 19)
        ]
        self.server.emit(
            blocks=[
                {"kind": "view", "name": "combat", "data": _combat_data()},
                {"kind": "log", "html": "<span>寒霜蜘蛛撲了上來。</span>", "ephemeral": True},
                {"kind": "log", "html": "<span>莉迪亞擋下了利爪。</span>", "ephemeral": True},
                *narrative,
            ],
            prompt=_combat_prompt(),
            hud=_hud(),
        )
        self._open(".combat-flow")

        self.assertTrue(self.page.locator("body").evaluate("el => el.classList.contains('playing')"))
        self.assertEqual(self.page.locator("#masthead").evaluate("el => getComputedStyle(el).display"), "none")
        self.assertTrue(self.page.locator("#hud").is_visible())
        self.assertEqual(self.page.locator(".combat-flow .ghead").count(), 0)
        self.assertEqual(self.page.locator(".combat-flow button.opt").count(), 6)
        self.assertIn("寒霜蜘蛛撲了上來", self.page.locator("#turnlog").inner_text())
        self.assertIn("旅程紀錄 18", self.page.locator("#log").inner_text())

        order = self.page.evaluate(
            """() => {
              const ids = [...document.querySelector('#app').children].map(e => e.id);
              return [ids.indexOf('screen'), ids.indexOf('turnlog'), ids.indexOf('prompt'), ids.indexOf('log')];
            }"""
        )
        self.assertEqual(order, sorted(order), "戰況、本回合、操作、故事日誌的閱讀順序錯置")

        layout = self.page.locator(".combat-flow button.opt").evaluate_all(
            "els => els.map(e => { const r=e.getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,right:r.right}; })"
        )
        flow_width = self.page.locator(".combat-flow").bounding_box()["width"]
        self.assertTrue(any(abs(a["y"] - b["y"]) < 1 for i, a in enumerate(layout) for b in layout[i + 1:]))
        self.assertLess(max(item["w"] for item in layout), flow_width * 0.75, "內容寬按鈕退化成整列寬")
        self.assertTrue(all(item["right"] <= 1280 for item in layout), "戰鬥按鈕超出桌面 viewport")
        self.assertTrue(
            self.page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"),
            "桌面畫面出現水平溢出",
        )

        vanish = self.page.locator(".combat-flow button.opt").filter(has_text="隱遁再襲")
        self.assertIn("隱遁再襲", vanish.inner_text())
        self.assertNotIn("70%", vanish.inner_text())
        self.assertNotIn("不閃避", vanish.inner_text())
        self.assertIsNone(vanish.get_attribute("title"))
        vanish.locator("xpath=..").locator("button.combat-info").click()
        note = self.page.locator("#combat-action-note")
        self.assertIn("70%", note.inner_text())
        self.assertIn("不閃避", note.inner_text())
        self.assertEqual(vanish.locator("xpath=..").locator("button.combat-info").get_attribute("aria-expanded"), "true")
        self.page.keyboard.press("Escape")
        self.assertEqual(note.count(), 0)

        self.page.locator(".combat-flow button.opt").evaluate_all(
            "els => els.find(e => e._key === 'attack').click()"
        )
        self.assertEqual(self.server.answer(), "attack")
        self.assertTrue(self.page.locator("#prompt").evaluate("el => el.classList.contains('locked')"))

        self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        self.assertGreater(self.page.evaluate("window.scrollY"), 0)
        self.server.emit(
            blocks=[
                {"kind": "view", "name": "combat", "data": _combat_data(enemy_hp=61)},
                {"kind": "log", "html": "<span>第二回合:鋼長劍命中寒霜蜘蛛。</span>", "ephemeral": True},
            ],
            prompt=_combat_prompt(),
            hud=_hud(),
        )
        self.page.locator("#turnlog").filter(has_text="第二回合").wait_for()
        self.page.wait_for_function("window.scrollY === 0")
        self.assertIn("61/120", self.page.locator(".cbt.foe").first.inner_text())

    def test_turnlog_narrative_mirror_r167(self) -> None:
        """R167 方向2:戰鬥幀的敘事(戰果)鏡入本回合(選單上方一眼可見);純敘事(非戰鬥)幀不污染本回合。"""
        self.server.emit(
            blocks=[
                {"kind": "view", "name": "combat", "data": _combat_data()},
                {"kind": "log", "html": "<span>你揮出致命一擊,強盜倒下。</span>", "ephemeral": True},
                {"kind": "log", "html": "<span>你擊敗了強盜!獲得 50 金幣、拾得生鏽短劍。</span>"},
            ],
            prompt=_combat_prompt(),
            hud=_hud(),
        )
        self._open(".combat-flow")
        turnlog = self.page.locator("#turnlog").evaluate("el => el.textContent")
        self.assertIn("戰報", turnlog)                                          # R167:標題改「⚔ 戰報」(避時序宣稱)
        self.assertIn("致命一擊", turnlog)                                      # 逐擊機制仍在本回合
        self.assertIn("擊敗了強盜", turnlog)                                    # 戰果鏡入本回合(方向2)
        self.assertIn("擊敗了強盜", self.page.locator("#log").inner_text())      # 且完整歸檔故事日誌

        # 純敘事·非戰鬥幀(無 ephem)→ 敘事只入日誌,本回合被清、不含新敘事
        self.server.emit(
            blocks=[
                {"kind": "html", "html": "<div>你回到了城鎮。</div>"},
                {"kind": "log", "html": "<span>你在旅店睡了一晚,精神飽滿。</span>"},
            ],
            prompt={"type": "menu", "title": "城鎮", "options": [{"key": "1", "label": "繼續"}],
                    "extra_keys": [], "cta_keys": []},
            hud=_hud(),
        )
        self.page.locator("#log").filter(has_text="旅店睡了一晚").wait_for()
        turnlog2 = self.page.locator("#turnlog").evaluate("el => el.textContent")
        self.assertNotIn("旅店睡了一晚", turnlog2)                              # 敘事不污染本回合
        self.assertNotIn("擊敗了強盜", turnlog2)                                # 切非戰鬥畫面 → 上一戰報已清

    def test_sheet_armor_and_carry_rows_show_real_values_with_breakdown_tips_r200(self) -> None:
        """R200:角色卡「護甲 / 負重上限」顯示戰鬥實際值,hover 提示附分解(真 view-model → 真前端);
        title 屬性須正確轉義(提示文字含引號 / 角括號時不得破壞屬性或注入元素)。"""
        import tesrpg.ui.console as ui
        from tesrpg.creation import build_character
        from tesrpg.gamedata import get_gamedata
        from tesrpg.systems import combat, inventory, stats

        gd = get_gamedata()
        char = build_character(gd, name="客", sex="male", race="nord", birthsign="warrior", class_id="warrior")
        char.skills.update(heavy_armor=100)
        char.equipped = {"helmet": "iron_helmet", "cuirass": "iron_cuirass"}
        char.spell_effects = [{"kind": "feather", "magnitude": 1.0, "expires_at": 10 ** 9}]
        char.active_mount = "warhorse"
        stats.recompute_max_resources(char, gd, restore_full=True)
        data = ui._sheet_view(char, gd)
        self.assertEqual(data["armor"], combat._armor_rating(char, gd))
        self.assertEqual(data["encumbrance"], inventory.max_weight(char, gd))
        self.assertIn("護甲技能折算", data["armor_tip"])
        self.assertIn("羽落術", data["encumbrance_tip"])
        self.assertIn("鞍袋", data["encumbrance_tip"])

        def show(d: dict) -> None:
            self.server.emit(
                blocks=[{"kind": "view", "name": "sheet", "data": d}],
                prompt={"type": "menu", "title": "角色資訊", "options": [{"key": "__back__", "label": "返回"}],
                        "extra_keys": [], "cta_keys": []},
                hud=_hud(),
            )

        show(data)
        self._open(".skills")
        armor_row = self.page.locator(".kv:has(> .lab:text-is('護甲'))").first
        self.assertEqual(armor_row.get_attribute("title"), data["armor_tip"])
        self.assertIn(str(data["armor"]), armor_row.inner_text())
        carry = self.page.locator("span[title]:has(> .lab:text-is('負重'))").first
        self.assertEqual(carry.get_attribute("title"), data["encumbrance_tip"])
        self.assertIn(f"上限 {data['encumbrance']}", carry.inner_text())

        nasty = '戰鬥護甲 9:"引號" <b>粗體</b> & 符號'
        show(dict(data, armor_tip=nasty, encumbrance_tip=nasty))
        self.page.wait_for_function(
            "t => { const r = document.querySelector('.kv[title]'); return r && r.getAttribute('title') === t; }", arg=nasty)
        self.assertEqual(self.page.locator(".kv:has(> .lab:text-is('護甲'))").first.locator("b").count(), 0)

    def test_overload_badge_reaches_hud_inventory_shop_and_sheet_with_escaped_tips_r232(self) -> None:
        """R232:超載徽記走「真 view-model → 真前端」:HUD 紅 chip(有懲罰時取代「負重將滿」)、背包 / 商店負重條、角色卡負重列;
        title 屬性須正確轉義(提示含引號 / 角括號不得破壞屬性或注入元素);沒超載回到「負重將滿」。"""
        import tesrpg.ui.console as ui
        from tesrpg.creation import build_character
        from tesrpg.gamedata import get_gamedata
        from tesrpg.systems import inventory

        gd = get_gamedata()
        char = build_character(gd, name="客", sex="male", race="nord", birthsign="warrior", class_id="warrior")
        cap = inventory.max_weight(char, gd)
        while inventory.total_weight(char, gd) < cap * 1.4:
            inventory.add_item(char, "freight_crate_light", 1)
        inv = ui._inventory_view(char, gd)
        shop = ui._shop_view(char, gd, "whiterun", ["iron_sword"])
        sheet = ui._sheet_view(char, gd)
        badge = inv["overload"]
        self.assertIsNotNone(badge)
        self.assertEqual((shop["overload"], sheet["overload"]), (badge, badge))

        def show(name: str, data: dict, hud: dict) -> None:
            self.server.emit(
                blocks=[{"kind": "view", "name": name, "data": data}],
                prompt={"type": "menu", "title": "x", "options": [{"key": "__back__", "label": "返回"}],
                        "extra_keys": [], "cta_keys": []},
                hud=hud,
            )

        hud = dict(_hud(), encumbered=True, overload=badge)
        show("inventory", inv, hud)
        self._open(".inv-weight .iw-val")
        chip = self.page.locator(".h-chip.red", has_text=badge["text"]).first
        chip.wait_for(state="visible")
        self.assertEqual(chip.get_attribute("title"), badge["tip"])
        self.assertEqual(self.page.locator(".h-chip", has_text="負重將滿").count(), 0)            # 有懲罰時取代「將滿」
        val = self.page.locator(".inv-weight .iw-val").first
        self.assertIn(f"⚠超載 {badge['pct']}%·{badge['stage']}", val.inner_text())
        self.assertEqual(val.get_attribute("title"), badge["tip"])
        line = self.page.locator(".inv-overload").first                                            # 審查(D):效果直接印在負重條下(觸控沒有 hover)
        line.wait_for(state="visible")
        self.assertEqual(line.inner_text(), f"⚠ {badge['text']}:{badge['tip']}")

        show("shop", shop, hud)
        self.page.wait_for_function("() => (document.querySelector('.card-head') || {innerText: ''}).innerText.includes('商店')")
        sval = self.page.locator(".inv-weight .iw-val").first
        self.assertIn(f"⚠超載 {badge['pct']}%·{badge['stage']}", sval.inner_text())
        self.assertEqual(sval.get_attribute("title"), badge["tip"])
        self.assertEqual(self.page.locator(".inv-overload").first.inner_text(), f"⚠ {badge['text']}:{badge['tip']}")

        show("sheet", sheet, hud)
        self.page.wait_for_function("() => [...document.querySelectorAll('.kv .lab')].some(e => e.textContent === '負重')")
        carry = self.page.locator("span[title]:has(> .lab:text-is('負重'))").first
        self.assertIn(badge["text"], carry.inner_text())
        self.assertEqual(carry.get_attribute("title"), sheet["encumbrance_tip"])
        self.assertEqual(self.page.locator(".sheet-overload").first.inner_text(), f"⚠ {badge['tip']}")   # 效果文字直接可見

        nasty = '超載 9%:"引號" <b>粗體</b> & 符號'
        bad = dict(badge, tip=nasty)
        show("inventory", dict(inv, overload=bad), dict(hud, overload=bad))
        self.page.wait_for_function(
            "t => { const e = document.querySelector('.inv-weight .iw-val'); return e && e.getAttribute('title') === t; }", arg=nasty)
        self.page.wait_for_function(                                                                # HUD chip 的 title 也要整串原樣(沒轉義 → 屬性在第二個引號被截斷)
            "t => { const c = [...document.querySelectorAll('.h-chip.red')].find(e => e.textContent.includes('超載')); "
            "return !!c && c.getAttribute('title') === t; }", arg=nasty)
        self.assertEqual(self.page.locator(".inv-weight b").count(), 0)
        self.assertEqual(self.page.locator(".h-chip.red b").count(), 0)
        self.assertEqual(self.page.locator(".inv-overload").first.inner_text(), f"⚠ {bad['text']}:{nasty}")   # 可見列文字原樣(含引號 / 角括號)
        self.assertEqual(self.page.locator(".inv-overload b").count(), 0)
        show("shop", dict(shop, overload=bad), dict(hud, overload=bad))
        self.page.wait_for_function("() => (document.querySelector('.card-head') || {innerText: ''}).innerText.includes('商店')")
        self.assertEqual(self.page.locator(".inv-overload").first.inner_text(), f"⚠ {bad['text']}:{nasty}")
        self.assertEqual(self.page.locator(".inv-overload b").count(), 0)
        show("sheet", dict(sheet, overload=bad), dict(hud, overload=bad))
        self.page.wait_for_function("() => [...document.querySelectorAll('.kv .lab')].some(e => e.textContent === '負重')")
        self.assertEqual(self.page.locator(".sheet-overload").first.inner_text(), f"⚠ {nasty}")
        self.assertEqual(self.page.locator(".sheet-overload b").count(), 0)

        show("inventory", dict(inv, over=False, overload=None), dict(_hud(), encumbered=True, overload=None))
        self.page.locator(".h-chip", has_text="負重將滿").first.wait_for(state="visible")        # 沒超載:回到「負重將滿」
        self.assertEqual(self.page.locator(".h-chip", has_text="超載").count(), 0)
        self.assertNotIn("超載", self.page.locator(".inv-weight .iw-val").first.inner_text())
        self.assertEqual(self.page.locator(".inv-overload").count(), 0)                            # 沒超載:可見列不存在

    def test_sheet_barter_row_shows_multipliers_with_breakdown_tip_r222(self) -> None:
        """R222:角色卡「議價」列顯示實際買賣倍率,hover 提示附來源分解(真 view-model → 真前端);
        值與 title 都須正確轉義(文字含引號 / 角括號時不得破壞屬性或注入元素)。"""
        import tesrpg.ui.console as ui
        from tesrpg.creation import build_character
        from tesrpg.gamedata import get_gamedata

        gd = get_gamedata()
        char = build_character(gd, name="商", sex="male", race="imperial", birthsign="warrior", class_id="warrior")
        char.skills.update(mercantile=100)
        char.attributes.update(personality=100)
        char.spell_effects = [{"kind": "charm", "magnitude": 1.0, "expires_at": 10 ** 9}]
        data = ui._sheet_view(char, gd)
        self.assertEqual(data["barter"], "買 ×1.20　賣 ×0.80")                 # 交易 100 + 魅力 100 = 係數頂到上限
        self.assertIn("魅惑術 +0.08", data["barter_tip"])
        self.assertIn("超出上限的 0.08 折抵服務價 −4%", data["barter_tip"])     # 上限遮蔽看得見(R225:溢出折成服務價折扣)

        def show(d: dict) -> None:
            self.server.emit(
                blocks=[{"kind": "view", "name": "sheet", "data": d}],
                prompt={"type": "menu", "title": "角色資訊", "options": [{"key": "__back__", "label": "返回"}],
                        "extra_keys": [], "cta_keys": []},
                hud=_hud(),
            )

        find_row = ("t => { const r = [...document.querySelectorAll('.kv')].find(e => { const l = e.querySelector(':scope > .lab');"
                    " return l && l.textContent === '議價'; }); return r && r.getAttribute('title') === t; }")
        show(data)
        self._open(".skills")
        self.page.wait_for_function(find_row, arg=data["barter_tip"])
        row = self.page.locator(".kv:has(> .lab:text-is('議價'))").first
        self.assertEqual(row.get_attribute("title"), data["barter_tip"])
        self.assertIn("買 ×1.20", row.inner_text())
        self.assertIn("賣 ×0.80", row.inner_text())

        nasty = '議價 "引號" <b>粗體</b> & 符號'
        show(dict(data, barter=nasty, barter_tip=nasty))
        self.page.wait_for_function(find_row, arg=nasty)
        row = self.page.locator(".kv:has(> .lab:text-is('議價'))").first
        self.assertEqual(row.locator("b").count(), 0)                          # 值不得被當成 HTML
        self.assertIn("<b>粗體</b>", row.inner_text())

        show(dict(data, barter="", barter_tip=""))                              # 舊 view(無議價鍵)不畫空列
        self.page.wait_for_function(
            "() => ![...document.querySelectorAll('.kv > .lab')].some(l => l.textContent === '議價')")

    def test_sheet_skill_columns_stay_vertical_r169(self) -> None:
        """R169:角色卡三技能欄各自單欄縱列(桌面寬)。R164 的裸 .combat 戰況雙欄選擇器
        曾誤傷 .skcol.combat(戰鬥技能被拉成 3 欄 grid 散版);收斂為 .card.combat 後此測雙向守:
        技能欄恆縱列 + 戰況卡桌面仍雙欄 grid(scope 收斂不得反傷 R164)。"""
        self.server.emit(
            blocks=[{"kind": "view", "name": "sheet", "data": _sheet_data()}],
            prompt={"type": "menu", "title": "角色資訊", "options": [{"key": "__back__", "label": "返回"}],
                    "extra_keys": [], "cta_keys": []},
            hud=_hud(),
        )
        self._open(".skills")
        cols = self.page.evaluate("""() =>
          [...document.querySelectorAll('.skills .skcol')].map(col => {
            const items = [...col.querySelectorAll('.sk')].map(sk => sk.getBoundingClientRect());
            return {cls: col.className, n: items.length,
                    xs: new Set(items.map(r => Math.round(r.x))).size,
                    ys: new Set(items.map(r => Math.round(r.y))).size};
          })""")
        self.assertEqual(len(cols), 3)
        for col in cols:
            self.assertGreater(col["n"], 0, col["cls"])
            self.assertEqual(col["xs"], 1, f"{col['cls']} 技能未同 x 對齊(散版)")
            self.assertEqual(col["ys"], col["n"], f"{col['cls']} 同一列出現多個技能(散版)")

        # 對照組:戰況卡在桌面寬(1280≥761)仍須是敵我雙欄 grid
        self.server.emit(
            blocks=[{"kind": "view", "name": "combat", "data": _combat_data()}],
            prompt=_combat_prompt(), hud=_hud(),
        )
        self.page.locator(".card.combat").wait_for(state="visible")
        self.assertEqual(
            self.page.evaluate("() => getComputedStyle(document.querySelector('.card.combat')).display"),
            "grid")

    def test_dense_action_menu_shortcuts_and_pending_input(self) -> None:
        prompt = _dense_combat_prompt()
        self.server.emit(
            blocks=[
                {"kind": "view", "name": "combat", "data": _combat_data()},
                {"kind": "log", "html": "<span>巨魔正準備下一次猛擊。</span>", "ephemeral": True},
            ],
            prompt=prompt,
            hud=_hud(),
        )
        self._open(".combat-flow")

        buttons = self.page.locator(".combat-flow button.opt")
        self.assertEqual(buttons.count(), 14)
        self.assertEqual(buttons.locator(".opt-chips").count(), 0)
        self.assertEqual(self.page.locator(".combat-flow button.combat-info").count(), 12)
        groups = buttons.evaluate_all("els => [...new Set(els.map(e => e.dataset.group))]")
        self.assertEqual(groups, ["攻擊", "威能·戰技", "架式", "應變", "脫戰"])
        self.assertEqual(buttons.nth(4).get_attribute("data-group"), "威能·戰技")
        self.assertIn("威能·戰技", buttons.nth(4).get_attribute("aria-label"))
        self.assertNotIn("攻擊變緩", buttons.filter(has_text="重盾掩體").inner_text())
        guard_info = buttons.filter(has_text="重盾掩體").locator("xpath=..").locator("button.combat-info")
        guard_info.click()
        self.assertIn("攻擊變緩", self.page.locator("#combat-action-note").inner_text())
        self.assertIn("卸力-38%", self.page.locator("#combat-action-note").inner_text())
        with self.assertRaises(queue.Empty, msg="資訊按鈕誤送出戰鬥動作"):
            self.server.answer(timeout=0.2)
        self.page.locator(".combat-note-close").click()
        guard_info.evaluate("el => el.blur()")
        rows = buttons.evaluate_all(
            "els => [...new Set(els.map(e => Math.round(e.getBoundingClientRect().y)))]"
        )
        self.assertLessEqual(len(rows), 5, "獨立資訊按鈕加入後，14 個動作仍應維持緊湊配置")
        self.assertTrue(
            self.page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"),
            "密集動作選單出現水平溢出",
        )
        combat_geometry = self.page.locator(".combat").evaluate(
            """el => {
              const r=el.getBoundingClientRect(), sides=[...el.querySelectorAll('.cside')].map(x=>x.getBoundingClientRect());
              return {display:getComputedStyle(el).display,height:r.height,left:sides[0].left,right:sides[1].left};
            }"""
        )
        self.assertEqual(combat_geometry["display"], "grid")
        self.assertLess(combat_geometry["height"], 240, "桌面戰況仍以垂直重複佔用過多首屏")
        self.assertLess(combat_geometry["left"], combat_geometry["right"], "敵我兩欄未左右分列")
        last_action_bottom = buttons.last.evaluate("el => el.getBoundingClientRect().bottom")
        self.assertLessEqual(last_action_bottom, 800, "1280×800 首屏未完整容納密集動作選單")
        self.assertLessEqual(
            self.page.locator("#foot").evaluate("el => el.getBoundingClientRect().bottom"),
            800,
            "1280×800 首屏未完整容納動作快捷提示",
        )
        help_text = self.page.locator("#foot").inner_text()
        self.assertIn("1–14", help_text)
        self.assertIn("Enter 確認", help_text)
        self.assertIn("Enter 再次", help_text)
        self.assertNotIn("1–9", help_text)

        self.page.keyboard.press("Enter")
        self.assertEqual(self.server.answer(), "repeat", "常用的再次行動不應承受多位數等待")

        self.server.emit(blocks=[], prompt=prompt, hud=_hud())
        self.page.wait_for_function("!document.querySelector('#prompt').classList.contains('locked')")
        self.page.keyboard.press("1")
        self.page.keyboard.press("0")
        self.assertEqual(self.server.answer(), "vanish", "第 10 項的多位數快捷鍵失效")

        self.server.emit(blocks=[], prompt=prompt, hud=_hud())
        self.page.wait_for_function("!document.querySelector('#prompt').classList.contains('locked')")
        self.page.keyboard.press("1")
        buttons.evaluate_all("els => els.find(e => e._key === 'attack').click()")
        self.assertEqual(self.server.answer(), "attack")

        self.server.emit(blocks=[], prompt=prompt, hud=_hud())
        self.page.wait_for_function("!document.querySelector('#prompt').classList.contains('locked')")
        with self.assertRaises(queue.Empty, msg="滑鼠送出後殘留的數字緩衝跨回合誤觸"):
            self.server.answer(timeout=0.6)

        buttons.evaluate_all("els => els.find(e => e._key === 'attack').focus()")
        self.page.keyboard.press("Enter")
        self.assertEqual(self.server.answer(), "attack", "焦點按鈕的原生 Enter 被全域『再次』搶走")

        self.server.emit(blocks=[], prompt=prompt, hud=_hud())
        self.page.wait_for_function("!document.querySelector('#prompt').classList.contains('locked')")
        self.page.keyboard.press("1")
        self.server.emit(blocks=[], prompt=prompt, hud=_hud())
        with self.assertRaises(queue.Empty, msg="新畫面沿用了舊畫面的未完成數字快捷鍵"):
            self.server.answer(timeout=0.6)

    def test_interaction_state_pending_focus_and_fallback(self) -> None:
        first = self.server.emit(
            blocks=[{"kind": "view", "name": "combat", "data": _combat_data()}],
            prompt=_combat_prompt(),
            hud=_hud(),
        )
        self._open(".combat-flow")
        requests = []
        self.page.on("request", lambda req: requests.append(req.url) if req.url.endswith("/input") else None)
        attack = self.page.locator(".combat-flow button.opt").filter(has_text="攻擊").last
        attack.click()
        self.assertEqual(self.server.answer(), "attack")

        prompt = self.page.locator("#prompt")
        self.assertEqual(prompt.get_attribute("aria-busy"), "true")
        self.assertTrue(prompt.evaluate("el => el.inert"))
        self.assertTrue(self.page.locator("#screen").evaluate("el => el.inert"))
        self.assertEqual(self.page.locator(".pending-spinner").count(), 1)
        self.assertIn("處理中", self.page.get_by_role("status").inner_text())
        attack.evaluate("el => el.click()")
        self.page.wait_for_timeout(100)
        self.assertEqual(len(requests), 1, "pending 期間仍送出了重複 /input")

        next_frame = self.server.emit(
            blocks=[{"kind": "view", "name": "combat", "data": _combat_data(enemy_hp=72)}],
            prompt=_combat_prompt(),
            hud=_hud(),
        )
        self.assertGreater(next_frame["seq"], first["seq"])
        self.page.wait_for_function("document.querySelector('#prompt').getAttribute('aria-busy') === 'false'")
        self.assertFalse(prompt.evaluate("el => el.inert"))
        self.assertEqual(self.page.locator(".pending-spinner").count(), 0)
        self.assertEqual(self.page.evaluate("document.activeElement._key"), "attack")
        self.assertEqual(self.page.evaluate("window.scrollY"), 0)

        focused = self.page.locator(".combat-flow button.opt").filter(has_text="攻擊").last
        focused.click()
        self.assertEqual(self.server.answer(), "attack")
        self.server.emit(
            blocks=[],
            prompt={
                "type": "menu",
                "title": "戰鬥結束",
                "options": [{"key": "continue", "label": "繼續"}],
                "allow_back": False,
            },
            hud=_hud(),
        )
        self.page.get_by_text("戰鬥結束", exact=True).wait_for()
        self.assertEqual(self.page.evaluate("document.activeElement.className"), "ptitle")

    def test_http_409_resyncs_without_unlocking_stale_frame(self) -> None:
        frame = self.server.emit(
            blocks=[{"kind": "view", "name": "combat", "data": _combat_data()}],
            prompt=_combat_prompt(),
            hud=_hud(),
        )
        self._open(".combat-flow")
        self.assertTrue(self.server.backend.submit(frame["prompt_id"], "already-accepted"))

        self.page.locator(".combat-flow button.opt").filter(has_text="攻擊").last.click()
        status = self.page.get_by_role("status")
        status.filter(has_text="畫面同步中").wait_for()
        self.assertEqual(self.page.locator("#prompt").get_attribute("aria-busy"), "false")
        self.assertTrue(self.page.locator("#prompt").evaluate("el => el.inert"))
        self.page.wait_for_timeout(150)
        self.assertTrue(self.page.locator("#prompt").evaluate("el => el.inert"), "重送舊 last_frame 誤解鎖")

        self.server.emit(blocks=[], prompt=_combat_prompt(), hud=_hud())
        self.page.wait_for_function("!document.querySelector('#prompt').inert")
        self.assertEqual(self.page.evaluate("document.activeElement._key"), "attack")

    def test_preserved_screen_rows_are_unwired_before_focus_fallback(self) -> None:
        self.server.emit(
            blocks=[{
                "kind": "view",
                "name": "inventory",
                "data": {
                    "items": [{"key": "old", "label": "舊物品", "kind": "misc", "tier": "common"}],
                    "weight": 1,
                    "max": 100,
                    "over": False,
                    "gold": 10,
                },
            }],
            prompt={
                "type": "menu",
                "title": "舊動作",
                "options": [{"key": "old", "label": "使用舊物品"}],
                "allow_back": False,
            },
            hud=_hud(),
        )
        self._open('.inv-row[data-key="old"]')
        old_row = self.page.locator('.inv-row[data-key="old"]')
        old_row.click()
        self.assertEqual(self.server.answer(), "old")

        self.server.emit(
            blocks=[],
            prompt={
                "type": "menu",
                "title": "新動作",
                "options": [{"key": "new", "label": "執行新動作"}],
                "allow_back": False,
            },
            hud=_hud(),
        )
        self.page.get_by_text("新動作", exact=True).wait_for()
        self.assertEqual(self.page.evaluate("document.activeElement.className"), "ptitle")
        self.assertNotIn("tappable", old_row.get_attribute("class"))
        self.assertIsNone(old_row.get_attribute("tabindex"))
        self.page.keyboard.press("Enter")
        with self.assertRaises(queue.Empty, msg="已失效的舊 data-key 列仍向新 prompt 送值"):
            self.server.answer(timeout=0.3)

    def test_focus_restores_persistent_cta_and_back_buttons(self) -> None:
        cta_prompt = {
            "type": "grouped",
            "title": "角色選單",
            "groups": [{
                "header": "系統",
                "options": [
                    {"key": "levelup", "label": "升級"},
                    {"key": "sheet", "label": "角色卡"},
                ],
            }],
            "extra_keys": [],
            "cta_keys": ["levelup"],
        }
        self.server.emit(blocks=[], prompt=cta_prompt, hud=_hud())
        self._open("button.cta")
        self.page.locator("button.cta").click()
        self.assertEqual(self.server.answer(), "levelup")
        self.server.emit(blocks=[], prompt=cta_prompt, hud=_hud())
        self.page.wait_for_function("document.activeElement && document.activeElement._key === 'levelup'")

        back_prompt = {
            "type": "menu",
            "title": "子選單",
            "options": [{"key": "inspect", "label": "查看"}],
            "allow_back": True,
        }
        self.server.emit(blocks=[], prompt=back_prompt, hud=_hud())
        back = self.page.locator("button.back")
        back.wait_for()
        back.click()
        self.assertIsNone(self.server.answer())
        self.server.emit(blocks=[], prompt=back_prompt, hud=_hud())
        self.page.wait_for_function("document.activeElement && document.activeElement._key === null")
        self.assertIn("back", self.page.evaluate("document.activeElement.className"))

    def test_input_network_failure_and_timeout_are_retryable(self) -> None:
        self.server.emit(
            blocks=[{"kind": "view", "name": "combat", "data": _combat_data()}],
            prompt=_combat_prompt(),
            hud=_hud(),
        )
        self._open(".combat-flow")
        attack = self.page.locator(".combat-flow button.opt").filter(has_text="攻擊").last

        self.page.route("**/input", lambda route: route.abort("failed"), times=1)
        attack.click()
        self.page.get_by_role("status").filter(has_text="未收到送出確認").wait_for()
        self.assertFalse(self.page.locator("#prompt").evaluate("el => el.inert"))
        self.assertEqual(self.page.locator(".pending-spinner").count(), 0)
        attack.click()
        self.assertEqual(self.server.answer(), "attack", "網路失敗解除後不能重試")
        self.server.emit(blocks=[], prompt=_combat_prompt(), hud=_hud())
        self.page.wait_for_function("!document.querySelector('#prompt').inert")

        def accept_then_drop_response(route) -> None:
            route.fetch()   # 正式 /input 已由後端接受，但不把 200 回應交給頁面。
            route.abort("failed")

        self.page.route("**/input", accept_then_drop_response, times=1)
        self.page.locator(".combat-flow button.opt").filter(has_text="攻擊").last.click()
        self.assertEqual(self.server.answer(), "attack", "故障注入沒有先讓後端接受輸入")
        self.page.get_by_role("status").filter(has_text="未收到送出確認").wait_for()
        self.server.emit(blocks=[], prompt=_combat_prompt(), hud=_hud())
        self.page.wait_for_function("document.querySelector('#status').dataset.state === 'ok'")
        self.assertEqual(self.page.evaluate("document.activeElement._key"), "attack")

        self.page.clock.install()
        self.page.evaluate(
            """() => {
              window.__tesRealFetch = window.fetch;
              window.fetch = function (url, options) {
                if (String(url).endsWith('/input')) {
                  return new Promise(function (_, reject) {
                    options.signal.addEventListener('abort', function () {
                      reject(new DOMException('Aborted', 'AbortError'));
                    }, {once:true});
                  });
                }
                return window.__tesRealFetch(url, options);
              };
            }"""
        )
        self.page.locator(".combat-flow button.opt").filter(has_text="攻擊").last.click()
        self.assertEqual(self.page.locator("#prompt").get_attribute("aria-busy"), "true")
        self.page.clock.fast_forward(8100)
        self.page.get_by_role("status").filter(has_text="未收到送出確認").wait_for()
        self.assertFalse(self.page.locator("#prompt").evaluate("el => el.inert"))
        self.page.evaluate("window.fetch = window.__tesRealFetch; delete window.__tesRealFetch")
        self.page.locator(".combat-flow button.opt").filter(has_text="攻擊").last.click()
        self.assertEqual(self.server.answer(), "attack", "逾時解除後不能重試")

    def test_offline_status_inert_reconnect_and_geometry(self) -> None:
        self.page.add_init_script(
            """window.__NativeEventSource = window.EventSource;
            window.__eventSourceCount = 0;
            window.__eventSourceOpenCount = 0;
            window.EventSource = class extends window.__NativeEventSource {
              constructor(url, options) {
                super(url, options);
                window.__eventSourceCount += 1;
                this.addEventListener('open', function () { window.__eventSourceOpenCount += 1; });
                window.__testEventSource = this;
              }
            };"""
        )
        self.server.emit(
            blocks=[{"kind": "view", "name": "combat", "data": _combat_data()}]
            + [
                {"kind": "log", "html": f"<span>長頁斷線測試紀錄 {i:02d}</span>"}
                for i in range(24)
            ],
            prompt=_combat_prompt(),
            hud=_hud(),
        )
        self._open(".combat-flow")
        status = self.page.get_by_role("status")

        self.page.route("**/events", lambda route: route.abort("failed"), times=1)
        self.page.route(
            "**/input",
            lambda route: route.fulfill(status=409, content_type="application/json", body='{"accepted":false}'),
            times=1,
        )
        self.page.locator(".combat-flow button.opt").filter(has_text="攻擊").last.click()
        self.page.wait_for_function("window.__eventSourceCount >= 2")
        status.filter(has_text="重新連線中").wait_for(timeout=10_000)
        self.assertNotEqual(self.page.evaluate("window.__testEventSource.readyState"), 1)
        self.assertTrue(status.is_visible())
        self.assertTrue(self.page.locator("#prompt").evaluate("el => el.inert"))
        self.assertFalse(self.page.locator("#gear").evaluate("el => el.inert"), "斷線時設定按鈕不應被鎖")

        def assert_status_geometry() -> None:
            boxes = self.page.evaluate(
                """() => {
                  const s=document.querySelector('#status').getBoundingClientRect();
                  const g=document.querySelector('#gear').getBoundingClientRect();
                  const h=document.querySelector('#hud').getBoundingClientRect();
                  return {s:{l:s.left,r:s.right,t:s.top,b:s.bottom},g:{l:g.left,r:g.right,t:g.top,b:g.bottom},
                    h:{l:h.left,r:h.right,t:h.top,b:h.bottom},vh:innerHeight,
                    overflow:document.documentElement.scrollWidth > document.documentElement.clientWidth};
                }"""
            )
            gear_overlap = not (
                boxes["s"]["r"] <= boxes["g"]["l"]
                or boxes["g"]["r"] <= boxes["s"]["l"]
                or boxes["s"]["b"] <= boxes["g"]["t"]
                or boxes["g"]["b"] <= boxes["s"]["t"]
            )
            hud_overlap = not (boxes["s"]["b"] <= boxes["h"]["t"] or boxes["h"]["b"] <= boxes["s"]["t"])
            self.assertFalse(gear_overlap, "連線狀態列與設定按鈕重疊")
            self.assertFalse(hud_overlap, "連線狀態列與 sticky HUD 重疊")
            self.assertFalse(boxes["overflow"], "連線狀態列造成水平溢出")
            self.assertGreaterEqual(boxes["s"]["t"], 0, "連線狀態列捲出 viewport 上緣")
            self.assertLessEqual(boxes["s"]["b"], boxes["vh"], "連線狀態列超出 viewport 下緣")

        assert_status_geometry()
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        self.assertGreater(self.page.evaluate("window.scrollY"), 0)
        assert_status_geometry()

        self.server.emit(blocks=[], prompt=_combat_prompt(), hud=_hud())
        self.page.wait_for_function("window.__eventSourceOpenCount >= 2", timeout=10_000)
        self.page.wait_for_function("!document.querySelector('#prompt').inert", timeout=10_000)
        status_el = self.page.locator("#status")
        self.assertEqual(status_el.get_attribute("data-state"), "ok")
        self.assertFalse(status_el.is_visible(), "遊戲中已同步狀態列應收起")

    def test_preserved_map_action_is_disabled_for_new_prompt(self) -> None:
        self.server.emit(
            blocks=[{"kind": "view", "name": "map", "data": _map_data()}],
            prompt={
                "type": "grouped",
                "title": "世界地圖",
                "groups": [{"header": "操作", "options": [{"key": "back", "label": "返回"}]}],
                "extra_keys": ["route:winterhold"],
                "cta_keys": [],
            },
            hud=_hud(),
        )
        self._open(".mapstage")
        self.page.get_by_role("button", name="法師公會", exact=True).click()
        old_go = self.page.locator(".msvc-find .msf-go")
        old_go.click()
        self.assertEqual(self.server.answer(), "route:winterhold")

        self.server.emit(
            blocks=[],
            prompt={"type": "confirm", "prompt": "接受途中事件？"},
            hud=_hud(),
        )
        self.page.get_by_text("接受途中事件？", exact=True).wait_for()
        self.assertTrue(old_go.is_disabled())
        self.assertEqual(self.page.evaluate("document.activeElement.className"), "ptitle")
        old_go.evaluate("el => el.click()")
        with self.assertRaises(queue.Empty, msg="失效的舊地圖前往按鈕向 confirm 送入 route 字串"):
            self.server.answer(timeout=0.3)
        self.page.get_by_role("button", name="盜賊公會", exact=True).click()
        new_go = self.page.locator(".msvc-find .msf-go")
        self.assertTrue(new_go.is_disabled(), "新建的地圖前往按鈕未立即反映目前 prompt 不允許 route")

    def test_bad_sse_message_restarts_and_recovers_last_frame(self) -> None:
        self.page.add_init_script(
            """window.__NativeEventSource = window.EventSource;
            window.__eventSourceCount = 0;
            window.EventSource = class extends window.__NativeEventSource {
              constructor(url, options) {
                super(url, options);
                window.__eventSourceCount += 1;
                window.__testEventSource = this;
              }
            };"""
        )
        self.server.emit(
            blocks=[{"kind": "view", "name": "combat", "data": _combat_data()}],
            prompt=_combat_prompt(),
            hud=_hud(),
        )
        self._open(".combat-flow")
        self.page.evaluate(
            "window.__testEventSource.dispatchEvent(new MessageEvent('message', {data:'{broken'}))"
        )
        self.page.get_by_role("status").filter(has_text="畫面同步失敗").wait_for()
        self.assertTrue(self.page.locator("#prompt").evaluate("el => el.inert"))
        self.page.wait_for_function("window.__eventSourceCount >= 2")
        self.page.wait_for_function("!document.querySelector('#prompt').inert")
        self.assertEqual(self.page.locator("#status").get_attribute("data-state"), "ok")

    def test_sync_failure_cannot_bypass_409_sync_floor(self) -> None:
        self.page.add_init_script(
            """window.__NativeEventSource = window.EventSource;
            window.__eventSourceCount = 0;
            window.EventSource = class extends window.__NativeEventSource {
              constructor(url, options) {
                super(url, options);
                window.__eventSourceCount += 1;
                window.__testEventSource = this;
              }
            };"""
        )
        frame = self.server.emit(
            blocks=[{"kind": "view", "name": "combat", "data": _combat_data()}],
            prompt=_combat_prompt(),
            hud=_hud(),
        )
        self._open(".combat-flow")
        self.page.route(
            "**/input",
            lambda route: route.fulfill(status=409, content_type="application/json", body='{"accepted":false}'),
            times=1,
        )
        self.page.locator(".combat-flow button.opt").filter(has_text="攻擊").last.click()
        self.page.wait_for_function("window.__eventSourceCount >= 2")
        self.page.wait_for_function("document.querySelector('#prompt').inert")
        self.page.evaluate(
            """frame => {
              const es = window.__testEventSource;
              es.dispatchEvent(new MessageEvent('message', {data:'{broken'}));
              es.dispatchEvent(new MessageEvent('message', {data:JSON.stringify(frame)}));
            }""",
            frame,
        )
        self.page.wait_for_timeout(100)
        self.assertTrue(
            self.page.locator("#prompt").evaluate("el => el.inert"),
            "同步失敗後的舊 last_frame 越過 409 syncFloor 誤解鎖",
        )
        self.page.wait_for_function("window.__eventSourceCount >= 3")
        self.server.emit(blocks=[], prompt=_combat_prompt(), hud=_hud())
        self.page.wait_for_function("!document.querySelector('#prompt').inert")

    def test_reduced_motion_os_and_setting_cover_transitions_and_spinner(self) -> None:
        self.server.emit(
            blocks=[{"kind": "view", "name": "combat", "data": _combat_data()}],
            prompt=_combat_prompt(),
            hud=_hud(),
        )
        self.page.emulate_media(reduced_motion="reduce")
        self._open(".combat-flow")
        attack = self.page.locator(".combat-flow button.opt").filter(has_text="攻擊").last
        attack.click()
        self.assertEqual(self.server.answer(), "attack")
        spinner = self.page.locator(".pending-spinner")
        self.assertEqual(spinner.evaluate("el => getComputedStyle(el).animationName"), "none")
        self.assertEqual(attack.evaluate("el => getComputedStyle(el).transitionDuration"), "0s")
        self.assertEqual(self.page.locator(".combat .m-fill").first.evaluate("el => getComputedStyle(el).transitionDuration"), "0s")
        self.assertEqual(self.page.locator("html").evaluate("el => getComputedStyle(el).scrollBehavior"), "auto")
        self.server.emit(blocks=[], prompt=_combat_prompt(), hud=_hud())
        self.page.wait_for_function("!document.querySelector('#prompt').inert")

        self.page.emulate_media(reduced_motion="no-preference")
        self.assertNotEqual(
            self.page.locator(".combat .m-fill").first.evaluate("el => getComputedStyle(el).transitionDuration"),
            "0s",
            "no-preference/動態開啟時的計量條基線本來就沒有 transition，測試無法防回歸",
        )
        self.page.locator("#gear").click()
        self.page.get_by_role("button", name="關", exact=True).click()
        self.page.keyboard.press("Escape")
        manual_attack = self.page.locator(".combat-flow button.opt").filter(has_text="攻擊").last
        manual_attack.click()
        self.assertEqual(self.server.answer(), "attack")
        manual_spinner = self.page.locator(".pending-spinner")
        self.assertEqual(manual_spinner.evaluate("el => getComputedStyle(el).animationName"), "none")
        self.assertEqual(manual_attack.evaluate("el => getComputedStyle(el).transitionDuration"), "0s")
        self.assertEqual(self.page.locator(".combat .m-fill").first.evaluate("el => getComputedStyle(el).transitionDuration"), "0s")
        self.assertEqual(self.page.locator("html").evaluate("el => getComputedStyle(el).scrollBehavior"), "auto")

    def test_desktop_combat_geometry_breakpoints_and_large_text(self) -> None:
        self.server.emit(
            blocks=[
                {"kind": "view", "name": "combat", "data": _combat_data()},
                {"kind": "log", "html": "<span>寒風掠過交戰雙方。</span>", "ephemeral": True},
            ],
            prompt=_dense_combat_prompt(),
            hud=_hud(),
        )
        self._open(".combat-flow")
        self.page.set_viewport_size({"width": 1024, "height": 768})

        def assert_no_horizontal_overflow(message: str) -> None:
            self.assertTrue(
                self.page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"),
                message,
            )

        assert_no_horizontal_overflow("1024×768 桌面戰況或動作選單水平溢出")
        sides = self.page.locator(".combat .cside").evaluate_all(
            "els => els.map(e => { const r=e.getBoundingClientRect(); return {left:r.left,right:r.right,top:r.top}; })"
        )
        self.assertEqual(len(sides), 2)
        self.assertLess(sides[0]["right"], sides[1]["left"], "1024px 寬度下敵我欄互相重疊")
        self.assertAlmostEqual(sides[0]["top"], sides[1]["top"], delta=1)
        self.assertLessEqual(
            self.page.locator(".combat-flow button.opt").last.evaluate("el => el.getBoundingClientRect().bottom"),
            768,
            "1024×768 首屏未容納完整動作選單",
        )

        self.page.set_viewport_size({"width": 800, "height": 900})
        assert_no_horizontal_overflow("800px 最窄桌面斷點出現水平溢出")
        edge_sides = self.page.locator(".combat .cside").evaluate_all(
            "els => els.map(e => { const r=e.getBoundingClientRect(); return {left:r.left,right:r.right}; })"
        )
        self.assertEqual(self.page.locator(".combat").evaluate("el => getComputedStyle(el).display"), "grid")
        self.assertLess(edge_sides[0]["right"], edge_sides[1]["left"], "最窄桌面斷點的敵我欄互相重疊")

        self.page.locator("html").evaluate("el => el.setAttribute('data-fs', 'xl')")
        assert_no_horizontal_overflow("800px 最窄桌面搭配特大字級造成水平溢出")
        self.assertEqual(self.page.locator(".combat").evaluate("el => getComputedStyle(el).display"), "grid")
        self.assertTrue(
            self.page.locator(".combat-flow button.opt").evaluate_all(
                "els => els.every(e => e.scrollWidth <= e.clientWidth && e.getBoundingClientRect().right <= innerWidth)"
            ),
            "最窄桌面的特大字級動作文字或按鈕超出容器",
        )

    def test_settings_persist_and_trap_focus(self) -> None:
        self.server.emit(
            blocks=[],
            prompt={
                "type": "menu",
                "title": "主選單",
                "options": [{"key": "new", "label": "開始新遊戲"}],
                "allow_back": False,
            },
        )
        self._open("#gear")
        self.assertTrue(self.page.locator("#masthead").is_visible())
        self.assertEqual(self.page.locator("#gear").evaluate("el => getComputedStyle(el).position"), "fixed")

        self.page.locator("#gear").click()
        dialog = self.page.get_by_role("dialog", name="設定")
        dialog.wait_for(state="visible")
        self.assertTrue(self.page.locator("#app").evaluate("el => el.inert"))
        self.assertEqual(self.page.evaluate("document.activeElement.className"), "set-close")

        self.page.get_by_role("button", name="特大", exact=True).click()
        self.page.get_by_role("button", name="高對比", exact=True).click()
        self.page.get_by_role("button", name="關", exact=True).click()
        self.assertEqual(self.page.locator("html").get_attribute("data-fs"), "xl")
        self.assertEqual(self.page.locator("html").get_attribute("data-theme"), "contrast")
        self.assertEqual(self.page.locator("html").get_attribute("data-motion"), "off")

        saved = json.loads(self.page.evaluate("localStorage.getItem('tesrpg_settings')"))
        self.assertEqual(saved, {"fs": "xl", "theme": "contrast", "motion": "off"})
        self.page.keyboard.press("Escape")
        self.assertFalse(dialog.is_visible())
        self.assertEqual(self.page.evaluate("document.activeElement.id"), "gear")
        self.assertFalse(self.page.locator("#app").evaluate("el => el.inert"))

        self.page.reload(wait_until="domcontentloaded")
        self.page.locator("#gear").wait_for(state="visible")
        self.assertEqual(self.page.locator("html").get_attribute("data-fs"), "xl")
        self.assertEqual(self.page.locator("html").get_attribute("data-theme"), "contrast")
        self.assertEqual(self.page.locator("html").get_attribute("data-motion"), "off")

    def test_world_map_service_filter_and_route_submission(self) -> None:
        self.server.emit(
            blocks=[{"kind": "view", "name": "map", "data": _map_data()}],
            prompt={
                "type": "grouped",
                "title": "世界地圖",
                "groups": [{"header": "操作", "options": [{"key": "back", "label": "返回"}]}],
                "extra_keys": ["route:winterhold", "route:bruma"],
                "cta_keys": [],
            },
            hud=_hud(),
        )
        self._open(".mapstage")

        self.page.get_by_role("button", name="法師公會", exact=True).click()
        find = self.page.locator(".msvc-find")
        self.assertIn("冬堡", find.inner_text())
        self.assertIn("2 段", find.inner_text())
        self.assertEqual(
            self.page.locator('.mmark[data-id="winterhold"]').evaluate("el => getComputedStyle(el).opacity"),
            "1",
        )
        self.assertEqual(
            self.page.locator('.mmark[data-id="whiterun"]').evaluate("el => getComputedStyle(el).opacity"),
            "0.9",
        )
        self.assertEqual(
            self.page.locator('.mmark[data-id="dawnstar"]').evaluate("el => getComputedStyle(el).opacity"),
            "0.22",
        )
        self.assertEqual(
            self.page.get_by_role("button", name="法師公會", exact=True).get_attribute("aria-pressed"),
            "true",
        )
        self.assertTrue(
            self.page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"),
            "世界地圖在桌面 viewport 水平溢出",
        )

        find.get_by_role("button", name="前往", exact=True).click()
        self.assertEqual(self.server.answer(), "route:winterhold")

    def test_world_map_marks_destinations_blocked_by_route_caution_r180(self) -> None:
        """R180:被路線偏好擋下的地點在面板標「避險設定下無路可通」、不給前往鍵;
        與「本來就沒路」的字樣分開;服務篩選只剩被擋的地點時同樣說明原因。"""
        self.server.emit(
            blocks=[{"kind": "view", "name": "map", "data": _map_data()}],
            prompt={
                "type": "grouped",
                "title": "世界地圖",
                "groups": [{"header": "操作", "options": [
                    {"key": "__caution__", "label": "🛡 路線偏好:避開地城(切換)"},
                    {"key": "back", "label": "返回"}]}],
                "extra_keys": ["route:winterhold", "route:bruma"],
                "cta_keys": [],
            },
            hud=_hud(),
        )
        self._open(".mapstage")
        info = self.page.locator(".mapinfo")

        self.page.locator('.mmark[data-id="riften"]').click()
        self.assertIn("裂谷城", info.inner_text())
        self.assertIn("避險設定下無路可通", info.inner_text())
        self.assertEqual(info.locator(".mi-go").count(), 0)

        self.page.locator('.mmark[data-id="falkreath"]').click()
        self.assertIn("暫無路可通", info.inner_text())
        self.assertNotIn("避險設定", info.inner_text())

        self.page.locator('.mmark[data-id="winterhold"]').click()
        self.assertEqual(info.locator(".mi-go").count(), 1)
        self.assertIn("2 段", info.inner_text())

        self.page.get_by_role("button", name="馬廄", exact=True).click()       # 只有被擋的裂谷城有馬廄
        self.assertIn("避險設定下無路可通", self.page.locator(".msvc-find").inner_text())

        self.page.get_by_role("button", name="🛡 路線偏好:避開地城(切換)").click()
        self.assertEqual(self.server.answer(), "__caution__")


if __name__ == "__main__":
    unittest.main(verbosity=2)
