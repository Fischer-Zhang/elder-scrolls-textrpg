# CLAUDE.md — 流亡者 (tesrpg) 開發憲法

上古卷軸風格的**技能驅動沙盒文字 RPG**(**瀏覽器 Web 版**;Python 後端,`rich` 把畫面渲成 HTML)。
單一英雄、learn-by-doing(做什麼練什麼)、跨九省探索鑽地城。
> ⚠ **本專案已 Web-only**:終端機版(`python3 -m tesrpg`)已移除;`tesrpg/ui/console.py` 現為 Web 的渲染/輸入接層(rich→HTML view-model + `_web_prompt`),5 個輸入原語在無 web backend 時直接 raise。

> **本檔是給 Claude 的開發憲法**:每次改動都適用的節奏 + 跨領域紅線 + 提交檢查表 + 子系統鐵律「索引」。
> 子系統鐵律**本體**在 [handoff.md](handoff.md) §3(以 `R##` 標號);完整現況清單見 handoff §1;設計理念見 [DESIGN.md](DESIGN.md);玩家「怎麼玩」見 [README.md](README.md);**全增益效果目錄(含實際數值/疊加規則,按來源層橫切)見 [BUFFS.md](BUFFS.md)**(改增益常數順手更新);**角色構築縱切盤點(按 build 走完所有層+分支取捨)見 [build.md](build.md)**;**全怪物圖鑑(數據+行為+掉落,由 `tools/gen_bestiary.py` 自動生成)見 [BESTIARY.md](BESTIARY.md)**(改 bestiary 順手重生)。

## 怎麼跑 / 測試

```bash
python3 -m tesrpg.web                     # Web 版(唯一進入點)→ http://127.0.0.1:8080
python3 tests/run_all.py                  # 全綠;模組數見結尾「全部通過 (N 個測試模組)」(別在文件硬寫數字)
python3 tests/browser_ui.py               # Playwright/Chromium 桌面 UI 真瀏覽器回歸
bash check.sh                             # ★ 一鍵驗證:編譯 → 單元/流程 → 真瀏覽器 → 條件式 sim
shopt -s globstar; python3 -m py_compile tesrpg/**/*.py tesrpg/*.py tests/*.py .claude/hooks/*.py   # 純編譯檢查(完整形;少了 tesrpg/*.py 會漏掉 main/state/formulas 等頂層模組)
PYTHONPATH=. python3 sim_assassin.py      # 平衡回歸模擬(改戰鬥常數後必跑;R242 起末段含潛行 100 割喉 / 潛伏的真實規則守衛、R243 起再加 R71 敏捷 55 / 100 兩段守衛〔並行 ≤8 進程,約 1 分鐘〕)
PYTHONPATH=. python3 sim_reckless.py      # 搏命連斬群戰/終王牆守衛(R191;改戰鬥常數或搏命參數後跑,約 3 分鐘,⚠ 即警示;R238 起只有強度過頭 / 破牆線 / 節點被支配才 ⚠,「輸給皆不選」「相當性」只標 ℹ)
PYTHONPATH=. python3 sim_monk.py          # 徒手 100 崩勁釋放/鐵布衫群戰/終王牆守衛(R193;改徒手/失衡/崩勁參數後跑,約 1 分鐘,⚠ 即警示;R238 起只有強度過頭 / 破牆線才 ⚠,「輸給皆不選」只標 ℹ)
PYTHONPATH=. python3 sim_blunt.py         # 鈍器 100 橫掃/蓄力重擊守衛(R245;終王不比使用者接受時更鬆、兩側各有主場;改鈍器/傷害/護甲/體力參數後跑,約 30 秒,⚠ 即警示)
PYTHONPATH=. python3 sim_burst.py         # 首領戰守衛(R247;只有後期能秒殺、整場不超過最強近戰、終王沒有變好打;改偷襲/鈍器/傷害/首領血量後跑,約 10 秒,⚠ = 平衡跑掉 → 列給使用者並附解法)
PYTHONPATH=. python3 sim_resto.py         # 恢復 100 守衛(R249;直接跑真實 main.run_battle、含同伴;終王不比使用者接受時更好打、兩側各有主場;改治療 / 生機 / 首領資料後跑,約 1 分鐘,⚠ 即警示)
PYTHONPATH=. python3 sim_dungeon.py       # 整趟地城全清+boss 與終王牆守衛(R194;改一氣呵成/殺勢回體/體力公式後跑,約 30 秒,⚠ 即警示;單場 sim 看不到體力壓力;`python3 sim_dungeon.py dist [n]` = 體力分布量測〔R235;只印不改邏輯,約 20 秒·4 進程,體力曲線改版前後各量一次對照〕)
PYTHONPATH=. python3 sim_flee.py          # 運動 50 健步如飛脫身加成守衛(R195;整趟地城最後一搏逃跑政策,量死亡/逃走/通關 vs 節氣,約 1 分鐘,⚠ 即警示;逃跑原不在其他 sim 路徑)
PYTHONPATH=. CMP_N=120 python3 sim_conj_sides.py   # 召喚系三節點「兩側」分情境對照(R203 後;手動工具·print-only·不接 check.sh·約 8 分鐘):確認每節點兩個選項差距不大、各有選擇理由(被支配 = 沒有理由);須在倉庫根目錄跑
PYTHONPATH=. python3 sim_camp.py          # 紮營風險基線(R231 階段 1;手動工具·print-only·不接 check.sh·約 25 秒):整趟地城清完後的終態 × 遭襲死亡率 / 損血 / 耗藥,對照 今天 / A1 各 k / 走回旅店 / 鄰地紮營;改休息 / 遭遇相關規則或 `camp.py` 的 K_AMBUSH / 安頓期 / 段長後跑;`sim_camp.py meal`(R231 階段 3:旅店飽食 ×F 對 A1 的影響表,約 1 分鐘)= 改 `meals.REST_MULT` / `MEAL_HOURS` 後跑
PYTHONPATH=. python3 sim_overload.py      # 超載懲罰量測(R232;手動工具·print-only·不接 check.sh·約 30 秒):整趟地城 × 超載比例,走真實管道(背包塞貨箱 → encumbrance 七個掛點〔R232 原五個 + 2026-12-03 入場潛行 / 偷襲傷害;地城只吃得到偷襲傷害〕);改 `encumbrance` 曲線 / 各管道最大值 / 掛法後跑
PYTHONPATH=. python3 sim_approach.py      # 入場潛行 × 超重量測(2026-12-03 修正,不編 R 號;手動工具·print-only·不接 check.sh·約 40 秒):野外遭遇路徑開戰先擲 `try_stealth_approach`(`sim_assassin.fight(approach=...)`),五變體(無新管道 / 只入場潛行 / 只偷襲傷害 / 現行 .60 / .30)× 超重 × 情境;改 `encumbrance.APPROACH_MAX` / `SNEAK_DAMAGE_MAX` 後跑;⚠ 地城怪格在真實遊戲不擲入場潛行(`run_battle` 預設 opening = True),地城請看 sim_overload
PYTHONPATH=. python3 sim_builds.py        # 各 build 完全體 × 48 個 solo 首領勝率矩陣(手動工具·print-only·不接 check.sh;並行約 3.5 分鐘〔原循序約 35~40 分鐘〕,輸出與循序版逐位元組同,`tests/test_sim_builds_parallel.py` 守衛;改構築 / 戰鬥參數後想看全矩陣時跑)
PYTHONPATH=. python3 sim_duel.py          # 各 build 互鬥勝率矩陣(手動工具·print-only·不接 check.sh·約 8 分鐘·需 Python ≥ 3.12):非正典(遊戲無 PvP),只是相對戰力探針、不是平衡訊號;輸出裡的 ⚠ 是保真度聲明、不是警示;構築與政策沿用 sim_builds,守衛見 `tests/test_sim_duel_policy.py`
PYTHONPATH=. python3 sim_maxhit.py        # 各 build 非潛行單擊最高傷害(burst 天花板)探針(手動工具·print-only·不接 check.sh·約 30 秒):對無防禦假人與重甲假人各量一次;沿用 sim_builds 的完全體 build
PYTHONPATH=. python3 sim_endgame.py       # 終局強度(手動工具·print-only·不接 check.sh·約 7 分鐘):各 build 完全體 + 自鍛增益(頂階吸血附魔 / 抗火附魔 + 治療藥水;無戴德拉誓福、無神器)對 solo 首領的勝率;⚠ 吸血強度寫死 24、不讀 `enchanting.py`,改附魔常數它量不到
PYTHONPATH=. python3 sim_economy.py       # 經濟量測(R222;約 10 秒,⚠ 即警示;第 11 段為資訊):議價倍率 / 套利掃描 / 地城與任務收入 / 訓練等去處 / 配方轉賣;改價格、折扣、銷贓、配方、物品底價後跑(check.sh 偵測到相關檔會自動跑)
PYTHONPATH=. python3 sim_arrest.py        # 抓捕 / 行竊 / 收入量測(R227 前置;手動工具·print-only·不接 check.sh·約 3~6 分鐘):抓捕情境每點擊收入(A1)· 行竊 vs 地城每點擊(A2)· 訓練收入減支出(A3)· 金幣換實力 vs 親自玩(A3′,含訓練每級限次敏感度);改行竊 / 抓捕 / 封店 / 殺官 / 訓練價參數後跑;須在倉庫根目錄跑
```
- Python 3.12;遊戲 runtime 的 `rich` 可由系統套件提供(`python3-rich`);dev 工具走 `.[dev]`。sudo 需密碼、無 `jq`(寫 hook 要用 `python3` 解析 stdin)。
- 真瀏覽器測試是 dev-only:安裝 `.[dev]` 後執行 `python3 -m playwright install --with-deps chromium`;遊戲 runtime 仍只有 `rich`。
- 存檔在 `~/.tesrpg/saves/slotN.json`,名人堂在 `~/.tesrpg/hall.json`(repo 外的真實資料;測試與 `check.sh`,含 `--smoke`,都不碰)。

## 開發流程(每個里程碑走完五階段;⚠ 一次只推一個里程碑)

1. **評估**:理解範圍 / 找根因 / 盤點選項(範圍不明就走 plan-mode:Explore→Plan 子代理)。
2. **決定方向**:給選項、讓使用者拍板(功能性 > 數值;不替使用者預設方向)。重做里程碑節點時,第 1–2 步走 `/design-node`(R244)。
3. **實作**(data + systems + main/ui;內容優先純改 JSON)。
4. **驗證**(全綠才算數;一鍵 a–d = `bash check.sh` / `/check`):
   - a. 單元測試 `tests/run_all.py`(**自動探索** `tests/test_*.py`:新模組/新測試函式皆無需登錄;每模組 `run()` 用 `sorted(globals())` 跑全部 `test_*`;須全綠)
   - b. 真瀏覽器回歸 `tests/browser_ui.py`:Chromium 走正式 `index.html`+HTTP/SSE+`/input`,驗桌面版面/互動/持久化;**不可缺依賴就 skip**
   - c. 平衡模擬:改戰鬥常數跑 `sim_assassin.py`,勝率/回合數不退化
   - d. 無頭煙霧:WebBackend 自動作答驅動 `main()`(或 patch `ui.menu`/`Console(file=StringIO())`)抓 traceback
   - e. 對抗審查:走 `/adversarial-review`(R246;改動要先推送,審查員的 worktree 從遠端 main 開)→ 預設單一 Sonnet 審查子代理(worktree 內);多維 fan-out(Workflow)需使用者明說或 ultracode,見 ops.md §9 → 獨立懷疑者**對抗式驗證**,只留能真實重現的(仍在背景跑時不擋提交,見「自動提交閘門」)
   - f. 覆核+修正:逐一覆核(有誤報、也有「會引入新 bug 的錯誤修法」)→ 補回歸測試 → 重跑全套
5. **修改文件 + 提交推送**:同步 `handoff.md`(§1 現況 / §3 鐵律 R##)與必要的 `CLAUDE.md` → **驗證綠即自動 `git commit` & `git push origin main`(本專案慣例,見 handoff §3 R22;不需明說。紅燈則不提交、先修)**。
   - a. **回頭標註**(R174 反向註記的執行面):提交前,用本輪的 R## / 功能關鍵詞,請 scout 搜(R175:別自讀大文本)handoff、程式註解、測試 docstring 裡含「待決 / 待使用者 / 未裁示 / 待另案」的行;本輪解決或取代了的,就地標〔R### 已…〕(被取代的文字仍依 R174 用刪除線、不刪)。
   - b. **不累積待辦**:「前瞻 / 待決 / 未量測 / 另案」只在最後訊息告訴使用者,**不進 handoff**,除非使用者要求(§6 條目的來源只能是使用者);有實際發生紀錄的缺陷(能重現、有影響)例外,記進 §7 已知限制。

## 鐵律總則(跨領域紅線,全文)

- **現實邏輯優先於平衡**(R138b 使用者鐵令):機制的字面數值關係不得違反物理/主題直覺(如盾防元素>防物理、布甲>鐵甲、火燒治癒);**即使端到端數學能自圓、平衡實測更好看,違反直覺的設計一律推翻或先問使用者**——平衡在現實邏輯的框架內調,不得反過來(先例:重盾元素卸力恆≤物理,知情接受 gauntlet 100→0% 回落;同族:R45/R115 誓福按原典)。
- **成長/夾限只用 `base_skill()/base_attr()`**;裝備/吸血鬼/斯庫瑪/狼人/里程碑/**達貢之力**加成走獨立疊加層,**絕不寫回 base**。
- **任何改動 `char.equipped`(穿/卸/丟/賣)後必 `stats.recompute_max_resources(char, gamedata)`**(務必帶 gamedata,否則 fortify 視為 0)。
- **改任何戰鬥/施法/刺客/附魔常數 → 必跑 `sim_assassin.py` 與 `sim_burst.py`**,守群體規模反制、**fear/paralyze solo boss 機率減免**(`SOLO_CONTROL_RESIST_CHANCE`;R44 改為機率抵抗,非完全免疫)與下一條。
- **不設單擊上限,用平衡處理**(使用者鐵令,R247;取代早期的「單體首領須存活」):爆發過頭時不得用「一擊最多打掉 X% 血」「至少要 N 下」這類鎖。守的是整體:只有後期構築能一擊打死滿血首領;首領戰的整體表現不得明顯超過最強的近戰構築;終王勝率不得上升(`sim_burst.py` / `sim_blunt.py`)。
- **抓到平衡問題 → 列給使用者,同時附上量過的解法**(使用者 2026-12-24),由他決定;不自行削弱,也不自行改守衛的接受值。
- **所有控場(fear/paralyze/stagger/slow/weaken)施加一律走 `magic.apply_control`**(R44 單一決策點:硬控去重 + 玩家 willpower/solo BOSS 機率抵抗 + 軟控照施);**絕不**就地 `active_effects.append({"kind":控場})`。
- **狀態讀取一致(R190)**:任何「對目標狀態有加乘」的程式(獵手之眼、看破…)一律呼叫 `combat.afflicted(target, kinds)`,**不得**自掃 `active_effects`、不得讀來源/回合數/自訂標記;新增控場來源一律走 `magic.apply_control`(applied/blocked 皆留「餘韻」echo、resisted 不留)。餘韻只供讀取,命中減益/失能/tick/驅散邏輯不得讀它。同一狀態不得因來源不同(t1/t2、誰施加)而被不同對待;buff 同理(讀取端不得依賴來源給的回合數)。
- **名聲 / 惡名各管各的(2026-12-09,使用者「確立兩軸各管各的」)**:任何讀數不得把名聲與惡名相減 / 互比(NPC 態度只看交情與陣營,兩軸各走各自的反應話題)。只有兩個有意的共同結算點:九神賜福閘 `divines.can_bless`(Oblivion 原典例外)與買價 `renown.price_factor`;新增讀數相抵 → `tests/test_axes_independent.py` 紅燈,先問使用者,不改測試。
- **同源多節點 getter 必聚合**(相加/取最/取後),不得 first-wins 遮蔽。
- **存檔向後相容**:新技能 → `progression.ensure_all_skills`;新里程碑欄 → `ensure_mastery_choices`;新欄位 → dataclass 預設值(`from_dict` 走 `cls(**d)`)。
- **內容優先純改 `data/*.json`**(地點/怪/物品/法術/任務/事件/開局/里程碑),不動邏輯。
- **獲利宣稱檢核(ops.md §15)**:寫進文件 / 回報 / 守衛的「迴圈 / 套利 / 有利可圖 / 漏洞」宣稱,先過四項 —— 條件(最佳情境標明)/ 庫存上限 / 中間動作成本 / 每點擊口徑;缺一項只能寫「待量測」;守衛把成本算多了同樣是錯(R229 魂石 +64% 錯判、押貨單漏算規避的教訓)。
- **數量別盲信**:文件中的技能/地點/測試數是快照;有疑義以 `run_all.py` 輸出、`len(gamedata.skills)`、JSON 為準並順手更新。

## 設計通則(提案與設計時逐條過;另見上方總則的現實邏輯優先 R138b、狀態讀取一致 R190)

- **100 階要有改變行為的機制**(使用者通則,R189 / R193):每個 100 階選項都要能改變玩法;純數值(命中 / 傷害 / 護甲 / 威力)不算。
- **里程碑不為單一職業改**(使用者通則,R236):判準 = 同一節點的兩個選項各在某職業情境勝過對方,才算有取捨。
- **破紅線只標示,不自行淘汰**(使用者 2026-12-24「破紅線標示就好,我來決定到底要不要採用」):提案碰到紅線(終王牆、首領秒殺、各上限…)照樣列出,寫明破哪一條、和今天比差多少,由使用者拍板;拍板前後的守衛與 sim 照跑。
- **誓福 / 神祇加成按原典**(使用者鐵令,R115):原典加成會破紅線時只通知、列出數值,由使用者定;不擅自換成安全屬性。
- **新內容優先整合進既有系統**(使用者偏好,R88):提案前先查主題重疊的系統,優先掛到冷系統的階級 / 進度上,不另起平行派系。
- **預覽 = 實擲**(R199 / R200 / R237):給玩家看的數字與行動閘,走和結算同一條計算,不另算一份。

## 協作分工(四原則;細則見 ops.md)

| 角色 | 做 | 不做 |
|---|---|---|
| 主對話(Sonnet) | 引導流程、寫碼、測試、審查、提交、彙整各代理結果 | 設計方向與平衡取捨(問使用者);自讀大文本內文(handoff.md/大型 JSON/BESTIARY.md)——唯一例外是我即將編輯的那一段 |
| scout(Haiku,`.claude/agents/scout.md`) | 大量閱讀(讀而不改 >~1000 行或 ≥5 檔)、大文本內文一律由它讀、檢索、摘要;附 路徑:行號 | 判斷、審查、解讀架構 |
| counsel(Opus,`.claude/agents/counsel.md`) | 紅線區設計取捨、全專案收斂點、驗證反常、推翻鐵律、全域機制(hook/settings)時,給反例/風險/建議 | 拍板、改檔 |
| design-reviewer(Fable,`.claude/agents/design-reviewer.md`) | 里程碑節點紙面的最後一審:逐案挑錯、補新點子;只由 `/design-node` 派,每個節點的第一版紙面一次(使用者常設同意,R244) | 拍板、改檔 |
| reviewer(Sonnet,`.claude/agents/reviewer.md`) | 已完成改動的對抗審查:在自己的 worktree 裡找錯,每條附能重跑的證據;只由 `/adversarial-review` 派,每里程碑一位(R246) | 改專案、改 git 狀態、派代理 |

- 🔴 Opus 只給建議、不拍板;counsel 每里程碑至多 2 次、簡報 ≤150 行、不開 `/advisor`;有實作的輪次結尾寫一行「代理檢查」(自讀過大文本者加「大文本自讀:N 節」欄,見 ops.md §7/§13)。
- 🔴 scout 並行 ≤3、按問題切;子代理不得在共享工作樹改 git 狀態(stash/checkout/restore/reset --hard/clean),需隔離用 worktree。
- 🔴 **重型代理(指定 Fable/Opus,或隔離 worktree/remote;scout/counsel 不算,design-reviewer 依上表範圍免問)派工前先過 ops.md §14 四題自檢**:方向誰定(不替使用者預設方案軸)/共用工具先建一份再並行/設計類先紙面、使用者刪減後才做原型/已告知「幾位·什麼模型·做什麼·多貴」並得同意。同輪第 2 個起或指定 Fable/Opus,PreToolUse 閘會跳確認(R192)。

## 子系統鐵律索引(本體見 handoff §3 `R##`;標籤:`re-sim`=重跑 sim、`recompute`、`migrate`=ensure_*、`save`=存檔相容)

> 每列是**索引摘要**(函式/檔案/紅線重點)。完整條文在 handoff.md §3 `### R##`;瘦身前全表見 git `7ec6d2c:CLAUDE.md`。**新增 R## 時:handoff §3 寫本體、此表加一列 ≤120 字摘要(不以「…」結尾、編號遞增接表尾),兩處一起改**;`tests/test_docs_hygiene.py` 守這條並與 handoff 標題對帳。
> ⚠ **R247 起沒有單擊上限**:下表較早各列裡的「solo 秒殺 0%」「solo 夾」紅線都已由鐵律總則「不設單擊上限,用平衡處理」取代。

| R## | 一行要旨 | 標籤 |
|---|---|---|
| R01 | 碼/變數/key 英文,玩家文字繁中 |  |
| R02 | 新增內容只改 JSON、不動邏輯 |  |
| R03 | to_dict/from_dict 全欄 + cls(d) 預設 + 防禦夾限 | save |
| R04 | resolve_attack 通用任意組合 |  |
| R05 | max_health 是有效上限 | recompute |
| R06 | level_xp 餵升級 | migrate |
| R07 | 偷襲 opening 條件 | re-sim |
| R08 | 偵查備戰 prep_budget |  |
| R09 | 運動=旅行加速 + 降戰鬥體力 |  |
| R10 | magic.cast 玩家專用 | re-sim |
| R11 | 難度靠 min_level + danger,不縮放怪數值 |  |
| R12 | 地點帶 biome、怪帶 biomes |  |
| R13 | events/quests 可加 provinces 做在地化 |  |
| R14 | fire/frost/shock 吃 magic 抗性 |  |
| R15 | 附魔載體 encha/enchj/enchw/enchws | recompute, re-sim |
| R16 | 公會規則在 factions.py/資料 factions.json |  |
| R17 | AoE 每敵各取獨立 make_status_effect dict(勿共用) |  |
| R18 | apply_origin 只改處境不動屬性/技能 |  |
| R19 | vampirism.update 每圈頂端 | migrate, recompute |
| R20 | skooma.update 在 vampirism 後 | re-sim, migrate |
| R21 | 門檻只認 base_skill() | re-sim, migrate |
| R22 | 提交慣例:驗證全綠即自動 commit & push 到 main(不需明說;紅燈不提交先修);commit 訊息繁中 + Co-Authored-By |  |
| R23 | 對話條件複用 events.meets(無 state 鍵就地加、需 state 走 meets_dialogue) | save |
| R24 | AI 戰爭 aiwar.update 在 worldstate 後/tick_tax 前 | re-sim, save |
| R25 | 房產 house_stash 不計負重(存穿戴擋免漏 recompute) | re-sim, recompute, save |
| R26 | 湮滅危機主線(source:"main"+requires_* gate):雙結局打達貢、達貢之力=永久獨立層；🔴 改 aiwar 跑 sim_worldwar,加永久層/solo boss 跑 sim_assassin | re-sim, recompute, save |
| R27 | Web-only |  |
| R28 | pos 座標與 links 連線皆依正典 TES 地理(UESP | re-sim, save |
| R29 | 城鎮服務專精化:訓練師可教技=trainers.json「skills」覆寫→公會推導系(world._GUILD_SPEC)→全技後備,∪招牌 master 技;TRAINER_CAP 唯一數值旋鈕、法師公會法術每省守一學派+保底9道 |  |
| R30 | 煉金限時增益藥水:brew 出強化屬性/技能/抗元素限時藥(synth brewb) | recompute, save |
| R31 | 毒劑深化:五毒型(DoT/麻痺+衰毒·遲緩·懼毒),特殊毒型需 mastery.poison_unlocks 解鎖；🔴 塗毒控場守 _is_solo+去重;改 combat/formulas/alchemy 跑 sim_assassin | re-sim, save |
| R32 | 煉金效果逐步揭露:材料效果預設 ???,三源揭露(taste / brew / passive_reveal)；🔴 純資訊層、brew 數學不變;known_effects 存檔欄 + ensure_known_effects 防呆 | save |
| R33 | 裝備耐久/修理整套移除 | re-sim, save |
| R34 | 技能里程碑深化:冷技能身份化(檔A)；~~🔴 on_evade 每回合至多一次(_evade_counter_used,回合頂重置)防反制隨敵…~~〔R183 取代〕 | re-sim, save |
| R35 | 技能里程碑深化:去冗餘/修 no-brainer 波次；🔴 鐵則:MAX 聚合軸(counter/vanish_floor)的二選一弱邊易成隱形 no-brainer,弱邊優先 SUM-capped 軸(evasion/restamina) | re-sim, save |
| R36 | security 功能化 + 核心 loop 修復(混合身份:地城入侵+盜賊) | save |
| R37 | smithing 功能化身份(混合:工匠·省料 vs 鋒銳·淬鍊威力)；🔴 temper flat 進偷襲倍率前,必跑 sim_assassin:solo boss 仍 0%(cap 夾)·精英 oneshot Δ0% | re-sim, save |
| R38 | speechcraft 功能化身份(混合:社交問題解決者 + 戰場號令) | save |
| R39 | 使用者點名兩改:block 盾反 + empower 遞減疊加曲線；🔴 流程教訓:平衡取捨必先問使用者(審查建議的「MAX 封 20%」曾自行套用被糾正,已還原) | re-sim |
| R40 | 弓手散兵戰技:由「裝弓即免費」改為 marksman 里程碑解鎖；🔴 散兵走位複用 vanish、拔掉 can_vanish(sneak 25)閘,但保留 vanish_used<vcap 與 vanish_chance 三道煞車 | save |
| R41 | 雙手武器握法系統 + 鈍器 mace/axe 分流；🔴 三提交每個跑 sim_assassin byte-identical(刺客匕首非 mace/axe、不持 2H/重盾);85% 甲夾/麻痺免疫全守 | re-sim, save |
| R42 | 反傷流功能化:反傷吃 raw(解耦護甲)+ 荊棘附魔身份；🔴 不夾(使用者拍板),靠物理限定/盾反體力閘/物理敵 raw 小自然守;日後加 raw>~300 的物理敵須重評估加夾 | re-sim |
| R43 | 怪物攻擊多樣化:多攻擊模式曲目 + on_hit 控場放寬(全控)；🔴 雙軌防禦:on_hit 在 if hit: 內→落空連控帶傷全免(閃躲第一道·通用) | re-sim, save |
| R44 | BOSS 控場「機率減免」+ 控場施加集中化(magic.apply_control)；🔴 取代 R31/R15「solo 完全免疫」;過強再加 solo 控場時程上限或調 SOLO_CONTROL_RESIST_CHANCE | re-sim, save |
| R45 | 戴德拉誓福引擎 + 神殿任務(首位親王 阿祖拉;之後每位親王純 JSON 加)；🔴 誓福不碰 sneak/武傷、strength≤達貢;boss solo+raw、硬控≤0.30/turns1 | recompute, save |
| R46 | Wabbajack 命中隨機混沌效果(瘋神謝歐格拉斯神器)；🔴 複用 helper + 直接賦值非遞迴:回火絕不呼叫 resolve_attack、硬控走中央 helper、solo 受夾;玩家不可鍛造(測試鎖) | re-sim |
| R47 | 灰狐面具 talk_down_cap + 盜賊神器換手(使用者點名:盜賊公會神器改灰狐面具〔提高可協商罰金〕·骷髏鑰改 Noct…；🔴 back-compat 無源回 {} | save |
| R48 | 秩序之劍 order 附魔:移除傷害變異(Jyggalag 神器)；🔴 非 order 武器走原 rng.roll(byte-identical);sword 沒有偷襲專精加成(solo 夾已由 R247 取消) | re-sim |
| R49 | 戴德拉神殿線末位親王 Hermaeus Mora(禁忌真知)+ Oghma 無限祕典三徑機制(17 親王全集)；🔴 未碰 combat/formulas、誓福 fixtures boons=[] → byte-identical;零新存檔欄 | recompute, save |
| R50 | 血月詛咒深化:吸血鬼/狼人(月相 + 主動獸性 + 識破圍捕)；🔴 平衡:滿月只給可用性/時程·圍捕用既有 city_guard → byte-identical | re-sim, save |
| R51 | 詛咒巢穴與同類:吸血鬼隱穴 + 狼人巢穴(安全區·同類 NPC·招募 kin)；🔴 安全區:巢穴非城/鎮 → _curse_manhunt 天然不觸發(零改 R50) | re-sim, save |
| R52 | 血族階級政治 + 巢穴升級:吸血鬼血族 / 狼人獵群階級梯；🔴 sim byte-identical(perk 只詛咒模組讀、刺客永不入會);perk cap 0.6·誓福守紅線·boss cc≤0.30 | re-sim, save |
| R53 | 疾病系統 + 統一治癒(含吸血/狼人潛伏期解除)；🔴 疾病 = 懲罰層不強化玩家、零寫 base;動 combat/character 須隔離 worktree 驗 sim byte-identical;新欄 dataclass 預設 | re-sim, save |
| R54 | 疾病可釀:煉金療疾藥水(R53 收尾;統一淨化·純資料 + 一條 brew 分支)；🔴 零回歸:cure_disease 只在 3 材料、無「雙療疾」配對 → 既有 buff/回復/毒藥配對不含它 | re-sim, save |
| R55 | 成就/重玩性:首達通知 + 後期成就(複用 accessor)；🔴 零存檔欄、成就純讀零 char 變動、不碰 combat → sim_assassin byte-identical | save |
| R56 | 吸血鬼能力深化:夜視 + 魅惑(戰鬥+社交)+ 偽裝暗影套裝 | re-sim, recompute, save |
| R57 | 血族/獵群任務線深化 + 夜影套裝改高階 capstone | re-sim, save |
| R58 | Web 故事日誌:敘事 log 區持久化(分區捲動)；🔴 鐵律:狀態快照走 view block(替換)、敘事/旁白走 log block(入日誌),絕不把敘事塞進 view(否則缺席日誌且一行動即失) |  |
| R59 | 角色卡里程碑頁面 redesign:扁平 154 卡 → 系統/技能折疊手風琴 + 配對卡 + 三態；🔴 改顯示動 _masteries_view+renderMasteries+.msk-* CSS |  |
| R60 | 遊戲內指南/圖鑑(codex):深沙盒 how-to 入口；🔴 加/改分類純改 data/codex.json(R02·section h/p/kv/li·id 穩定);清單用動態鉤子 entry.dynamic 非硬寫;codex 唯讀 |  |
| R61 | 種族深化:戰系主動威能(第二威能槽)+ 其餘被動天賦(混合身份)；🔴 戰系威能絕不進匕首/blade、不餵偷襲;控場必走 apply_control;spell_absorb 短路於 >0 前,非布萊頓不擲 rng | re-sim |
| R62 | 職業深化:偏好屬性功能化(創角 +5)+ 專精跑時加速(同系技能 +20% XP)；🔴 非 byte-identical 必跑 sim:刺客偏好 speed/agility +5 → solo 秒殺仍 0%、群戰死亡率 ↓3-5pp | re-sim |
| R63 | 屬性深化:每個屬性過 200 仍有意義(漸進曲線+第二段效果 _soft_cap)；🔴 ~~hit_chance 完全不動(刺客 agi55 撞 0.95 舊夾,改它即破 byte-identical)~~〔R243 取代〕,敏捷改走第二段 | re-sim, recompute, save |
| R64 | 升級資源精簡:移除三選一資源 + 屬性點 4→5(資源全屬性驅動)；🔴 存檔相容:char.resource_levels 欄位保留、stats.recompute_max_resources 續讀舊加成,零遷移零刪欄位(R03) | save |
| R65 | 魔抗再分配:意志 + 大法師套裝給魔抗、布萊頓魔抗下修；🔴 sim_assassin byte-identical(刺客非布萊頓);法師 vs 元素 boss 顯著改善為設計目的;~~魔抗免疫需極限堆疊~~〔12-10 更正:兩件神器即達〕 | re-sim, recompute |
| R66 | resist 附魔再平衡:soul^0.7 非線性 + 魔抗/單元素分流；🔴 單元素 = 魔抗×2 為構造式;調 RESIST_SOUL_EXP/RESIST_MAGIC_ANCHOR 改 _resist_magnitude | save |
| R67 | 智力法術威力大改〔R214 部分取代:曲線仍有效、屬性改依學派〕:int100=+30%、>100 才 softcap；🔴 只動 intelligence_spell_potency;sim_assassin byte-identical | re-sim |
| R68 | 法袍三階套裝再平衡:新增「法術威力」set-bonus + 魔抗分級；🔴 調數值純改 armor_sets.json 重跑 sim_builds;新 set-bonus 鍵走專屬 getter(勿進 _apply_enchant) | re-sim |
| R69 | 反風箏:閃避效益遞減(全域,formulas.hit_chance)+ vanish 不躲 solo BOSS；🔴 動戰鬥常數必跑 sim_assassin(守 solo 偷襲秒殺 0%)+ sim_builds | re-sim |
| R70 | 偷襲倍率全面重構:基倍效益遞減 + 各因子下修；🔴 五因子皆在 formulas.py(+影刃 mastery.json),動任一必跑 sim_assassin(守 solo 秒殺 0%、R63 追擊 0%)+ sim_builds | re-sim |
| R71 | 隱遁不再無敵:純再潛行(無防禦)+ 命中地板 5%→3%；🔴 floor 在 hit_chance、vanish-skip 全移除;動任一跑 sim_assassin(守 solo 秒殺 0%、R63 追擊 0%)+ sim_builds | re-sim |
| R72 | 無聲披掛也免「偷襲傷害」護甲折扣(對稱命中端)；🔴 全免 = 等效無甲,而無甲 apex 正是 sim 已驗上界 → 龍鱗 build 至多打平不超出;sim_assassin byte-identical | re-sim |
| R73 | 冰系法術補控場:凍麻 benumb(純減命中軟控)；🔴 走 apply_control(R44)、新 kind 三步;純減命中不碰先攻/傷害;benumb 為 active_effects 暫態不入檔 | re-sim |
| R74 | 冰系高級法術 + 三系終極法術(純 JSON 內容)；🔴 sim_assassin BYTE-IDENTICAL(純資料改·刺客不施法) | re-sim |
| R75 | 電系識別:感電易傷 conduct(疊層放大電傷)+ 電傷降火/冰中間；🔴 conduct 只電系讀、每擊刷新/3 回合清零/夾 10 層;抗性後乘不破終王牆;改倍率跑 sim_builds | re-sim |
| R76 | 法術 DoT/HoT 吃法術威力；🔴 僅 magic.cast 施加者吃對應學派 power(_POWER_SCALED_STATUSES),combat 路徑 DoT 不吃;改集合/幅度跑 sim_builds+sim_assassin | re-sim |
| R77 | 法杖施法焦點(持杖強化施法,非只 OOM 近戰棒)；🔴 威力走 staff_spell_power(與套裝相加)、元素加傷走 staff_element_flat(同系限定、吃抗性);動它跑 sim_builds+sim_assassin | re-sim |
| R78 | 終極法術改任務取得 + 三系完全體大法師 + 合體王頂點(R-arcane)；🔴 未碰 combat/formulas;R78b 法師公會 mg5 改授誓福 archmage_insight(+10% 法術威力) | re-sim, save |
| R79 | 常態世界脈動:動態世界新聞層 + 聚光激增可重複委託；🔴 加脈動純改 world_pulse.json、加可重複委託純改 quests.json(R02);2 新存檔欄走 ensure_pulse_fields 遷移 | save |
| R80 | 任務生態活化:委託多樣化/在地化 + NPC 一次性任務(城鎮 + 野外)；🔴 純內容改 quests.json、零新存檔欄;反 min-max:repeatable<一次性同難度、collect 報酬≤材料買價 | save |
| R81 | NPC 社交叢集復活:role 身份化 + 流言線索(混合)+ 好感回報；🔴 純社交/內容、零碰 combat/formulas、零新存檔欄(sim byte-identical);防刷:追問傳聞一次性鎖、線索 reward 只純量 | save |
| R82 | 套話/秘密功能化(修死功能+撬出可行動情報)；🔴 死 bug:_do_pump 誤讀 npcs.json(恆 None)致 8 個秘密讀不到,改讀 dialogue.json 覆寫層;secret 可為 {text, effects} | save |
| R83 | 出生星座深化:5 個冷星座補主動威能 + 被動天賦(完成 R61「星座留後續」)；🔴 戰士座與獸人/紅衛兩個每日威能各加 berserk_buff,_self_empower SUM ≤0.40 有界;冷卻複用 power_last_day | re-sim, save |
| R84 | 犯罪/通緝系統深化:賞金獵人路途追殺(威脅)+亡命徒地下世界(回報)·雙軸通緝身份；🔴 防套利地板 buy=max(buy_price,fence_sell+1)>sell;加價只在 action_fence,不動全域 sell_price | save |
| R85 | 湮滅危機尾聲:英雄/叛徒的餘暉(依結局分流的傳奇收尾·純 JSON)；🔴 守 R45 紅線:無 strength/sneak/武器技能 | save |
| R86 | 同伴戰鬥施法:輔助型同伴在戰鬥中各施其職(角色感知支援)；🔴 不碰 player-only 的 magic.cast,另立 companion_support_act;固定 power=1.0(不隨玩家成長),治療先於增益 | re-sim |
| R87 | 敵方支援施法者:敵陣治療/護盾 AI(對稱 R86)；🔴 棄敵方 empower(反讓玩家易勝)改 heal/shield;ENEMY_SUPPORT_POWER=0.35,無 stalemate、先點治療者破解(sim_party) | re-sim |
| R88 | 斯庫瑪走私生意:整併入盜賊公會(高階解鎖·月糖精煉 sink + 跨省走私委託)；🔴 反印鈔機:不加寬銷贓售價,SKOOMA_REFINE_COST×月糖價 ≥ 斯庫瑪價(5×25≥120),套利回歸測試鎖門 | save |
| R89 | 戰士/法師公會功能化:rank-gated 招牌動詞(戰士=免費淬鍊·法師=奧術服務:免魂石回充/魔藥補給)；🔴 淬鍊須繞過 can_temper 缺錠檢查(真 bug)且受 effective_temper_cap 夾 | save |
| R90 | 煉金增益軸補完:餵飽 R30 限時增益藥引擎(純資料·8 新材料)；🔴 可釀增益池絕不含 fattr_strength 與 fskill_ 武傷/潛行系(只靠資料缺席守,測試鎖死) | save |
| R91 | 煉金材料加厚+安全增益池續填(承 R90)；🔴 smithing 入紅線守門:fortify_smithing 抬 temper cap 頂武傷,_FORBIDDEN 加 fskill_smithing;brew-diff 零既有配方變動 | save |
| R92 | 攻擊向 fortify 藥開放(力量/武器技能/潛行/毀滅;依 R30「放開→必過 sim」)；🔴 potion_buff 取最強非疊加(最壞單瓶);sim_assassin 加 fortify-dosed 場景;7 新材料與舊配方零共有 | re-sim, save |
| R93 | 野外採集解耦:生態系材料池隨機抽取(動作/物品/數量三者解耦·偵查成長)；🔴 brew 邏輯零改只動取得端;攻擊向 fortify 對零新共置(守 R92 紅線),smithing/mysticism 無野採材料 | save |
| R94 | 野採稀有度功能化:偵查定值預算 + 原料擴展(承 R93)；🔴 brew 邏輯零改(只 ADD 材料),確定性 brew-diff 證既有 528 對零位移;攻擊向新來源只改取得難度,零 smithing/mysticism 產物 | re-sim, save |
| R95 | 煉金材料正典化:生物部位移 creature loot + 2 新怪 + 野採池重建(承 R94)；🔴 brew effects 零改只移取得端;生物部位走 creature loot、植物/菌/昆蟲走野採;加新怪守 R11/R12 | re-sim, save |
| R96 | 公會宿敵生態 Phase 1:派系敵意+對立後果(零存檔欄)；🔴 通用規則:guild 標 NPC 只攜公會內容(hostile 不發任務會鎖死一般任務),test_guild_npcs_carry_only_guild_content 守 | re-sim, save |
| R97 | 公會社交網:隱蔽犯罪身分 + 同會相認 + 調查揭露 + 臥底(承 R96)；🔴 零新存檔欄,衍生自 char.factions/npc_disposition/dialogue_done;犯罪公會即使被看穿仍不公然敵視 | re-sim, save |
| R98 | 犯罪公會服務層:已揭露犯罪同志的會員專屬服務(承 R97)；🔴 可見性閘:要求鍵 secret_comrade:<guild>(NPC.secret_guild==值 ∧ is_member ∧ 已揭露),無揭露前/跨公會洩漏 | save |
| R99 | 公會諜報層:臥底揭發 + 招募內線 + 反間任務 + 大廳反間服務(承 R96–R98·使用者點名三項)；🔴 cint_ 加入 action_board 排除(只走大廳·不上公開告示板) | save |
| R100 | 玩家雙面間諜系統:臥底生涯(掩護↔價值觀漂移·殺知情者滅口·真叛變)(承 R96–R99)；🔴 零戰鬥面狀態(無 *_bonus、不碰 attr/skill);cover_guild 絕不寫進 char.factions,空值全 no-op | re-sim, save |
| R101 | 名聲/惡名變活的社交軸(~~位移態度~~〔2026-12-09 取代:兩軸各管各的,見鐵律總則〕+ 社交 + 經濟)；🔴 零新存檔欄;tier-0 no-op;不重複 R84 crime 惡名軸;反套利地板恆守 | save |
| R102 | 徒手技能深化:失衡疊層→徒手傷害遞增+兩段擊倒(使用者三拍板)；🔴 三 hook 全閘 hand_to_hand;per-enemy 層、控場走 apply_control、ramp 不餵 sneak_mult;終王 dagon 牆守 | re-sim, save |
| R103 | 徒手失衡 gated:里程碑解鎖(hand_to_hand 25)+輕裝武僧(不穿重甲)；🔴 門檻只認 base_skill、獸形排除;改 opt_id+kind→ensure_mastery_choices 退舊選 pending | re-sim, save |
| R104 | 實用/幻術魔法軸:讓魔法首次在戰鬥外有意義(魅惑/隱形/安撫/羽落/偵知)；🔴 隱形偷襲首擊照常吃首領戒心(R247)、calm solo 免疫、絕不寫 base;加實用法術純改 spells.json(5 新 kind) | re-sim, save |
| R105 | 召喚師深化:召喚物角色定位 + 各自行動模式 + 元素被動 + 隨召喚主成長(冷系統審計 → 使用者逐步拍板)；🔴 無嘲諷者短路不擲 rng) | re-sim, save |
| R106 | 召喚師深化 II:角色擴展+里程碑重設計+施法/指揮/死靈(承 R105)；🔴 刺客不召喚/不束縛→sim_assassin byte-identical;sim_party 守 dagon 720 終王 0% 牆、無 stalemate | re-sim, save |
| R107 | 九神信仰:單槽限時祝福 + 德行閘 + 朝聖贖罪(9 reach + 2 kill 試煉 → 帝都,可重複)；🔴 刻意反轉 R84「惡名終身」(使用者拍板唯一例外):clear_infamy 歸零惡名,bounties 不清 | re-sim, save |
| R108 | 九神騎士團聖物戒律:十字軍聖物 + Umaril 弧(KotN 正典)；🔴 聖物依德行鎖裝(requires_virtue 短路,sim 裝備非聖物);test_relics 鎖單一來源掃全發放面 + kill 目標可達 guard | re-sim, save |
| R109 | 劇情敵 NPC 化:野外狩獵 + 城內暗殺 + 謀殺目擊制；🔴 鐵律:action_contract(大廳出擊生成)整個移除,合約目標一律在世界裡,大廳只 _contract_hint 指路 | re-sim, save |
| R110 | 家園基地化:房產 tier+擴建(藥草園/臥房/商誼)+legacy/成就承認；🔴 藥草園預算 6 不吃 scout(守 R93/R94)、value cap 10 承重界(排除 moon_sugar/nirnroot/rare)、零XP | save |
| R111 | 地城再滋擾:重踞變體 + 清剿委託(地城重返迴圈)；🔴 第一鐵律:cleared_dungeons 恆單調不減(主線門鏈/任務/成就皆依賴),重踞 = 平行衍生狀態 dungeon_reinfest_at | re-sim, save |
| R112 | 故事日誌雙區化:上「本回合」+下「順時序歷史」〔已被 R162 續 IV 取代:本回合改進 #turnlog〕；🔴 改日誌呈現動 render/appendJournal/journalZones/#log CSS |  |
| R113 | 戰鬥/地城操作流:↻ 再次 + 目標記憶 + 方向鍵(UI/UX 審計 包A)；🔴 cmem 絕不入檔 | re-sim |
| R114 | 資訊可見性:限時增益總覽 + HUD 狀態補齊 + 任務追蹤(UI/UX 審計 包B)；🔴 增益/狀態走 _timed_buffs/_status_flags 單一資料源 |  |
| R114C | 經濟 QoL 批次:賣貨/倉庫/連煉/連訓/直達旅店/城區連逛(UI/UX 審計 包C)；🔴 城區連逛(唯一結構改動):_stay_district 只在 not died 設、迭代基數不變(1 dispatch/圈);確認門檻只是安全閘 |  |
| R114D | 長途旅行:BFS 沿路自動趕路(UI/UX 審計 包D·收尾)；🔴 rng 等同手動逐跳(route 零 rng、每跳 world.travel 抽同序);route_to 只經 is_visible;遇襲即停不硬拖傷兵 |  |
| R115 | 九神深線:神之選民試煉 + 永久神性誓福(首位 阿卡托什·R45 引擎複用)；🔴 使用者鐵令:加成按原典神格設計,破 R45 紅線只通知由使用者定奪〔記憶 [[boons-follow-canon-notify-on-redline]]〕 | save-safe |
| R116 | 幸運功能化:傷害骰下界抬升 + 瓦巴賈克回火化險(天命影響數值浮動與隨機效果)；🔴 上界 HI=1.15 永不動(骰在偷襲倍率前);luck≤40 不擲 rng,base-40 中性 | re-sim |
| R117 | 敵方反傷:秩序騎士「灰潮的反噬」(物理反傷·懲罰爆發/秒殺)；🔴 直接扣血非遞迴(不觸發玩家 thorns → 無環),reflect==0 短路 byte-identical;只懲罰物理爆發,無 build 被 wall | re-sim |
| R118 | 變化系功能化:負重控場線+破盾反震(石膚反擊 shield_recoil)；🔴 校準 ≤0.3 恆等舊 flat 0.15(slow byte-identical);反震限作用中護膚盾被物理擊中,走 apply_control 非遞迴 | re-sim |
| R119 | 秘術功能化:非元素魔法傷害法術線(consistency 破抗身份)+里程碑支撐；🔴 sim_builds 新 make_arcanist:達貢 720 offense 牆守(arcanist 0%);利基獨一、非 trivialize | re-sim |
| R120 | 秘術頂點功能化:秘蝕(arcane erosion)—— 破抗輔助頂點(削魔抗·輔助所有傷害魔法)；🔴 不 mutate boss(計傷時臨時降抗,floored≥0 不製造弱點);秘蝕法師 vs 達貢全 0% | re-sim |
| R121 | 秘術終極試煉:非戰鬥實用法術+念力球解謎+湮識(魔法核彈+加深秘蝕)；🔴 sim_builds 守達貢牆:arcanist(含湮識+深蝕)1% vs mehrunes_dagon;終極獎勵有感但不 trivialize;零新存檔欄 | re-sim |
| R122 | 恢復系功能化:聖騎士(反死靈聖光 + 守護庇佑)完整弧 — Phase A:聖光反死靈核心〔聖光攻擊線已被 R123 取代〕；🔴 holy 分支 gated 於 eff.get("holy");make_paladin 守達貢牆 0% | re-sim, save-safe |
| R123 | 恢復系反死靈改制:治療傷害不死(取代 R122 聖光攻擊線)；🔴 只對不死·對活物治療零傷害 → 恢復系對活人零遠程輸出(靠近戰) | re-sim, save-safe |
| R124 | 試煉指引:門檻觸發提示 + NPC 流言指向 + codex 索引(三層·純衍生)；🔴 零新存檔欄(提示走 session 暫態);加試煉族純改 trials.FAMILIES;NPC 指路純改 npcs.json rumor_trial | save-safe |
| R125 | UI/UX 打磨批次:導航/自動趕路+戰鬥可讀性+新手清晰(Theme 1+3+4)；🔴 導航走 _quest_target_location_set(route_to 只經 is_visible);戰鬥標籤保 {s,good} 形狀 | save-safe |
| R126 | 戰鬥中喝藥:回合制用藥(近戰/潛行終獲中場續戰)；🔴 sim 驗:法系 offense 牆完整守(帶 8 治療仍 out-DPS 不了達貢 720);近戰 vs 達貢軟化但在既有吸血鬼附魔範圍內,治療固定回 50 | re-sim, save-safe |
| R127 | 物理抗性正規化+達貢真身(pen-免疫物理牆)；🔴 玩家物抗 cap 拍板 25%(知情:4-bandit 死亡 60→25%,軟化 R71 仍存風險);test_player_cap_keeps_group_risk_real_r71 | re-sim, save |
| R128 | 全怪物物理抗性:按適合程度填入 41 怪(幽體/構造/元素/厚甲/魔神/骨血肉分級)；🔴 sim_assassin byte-identical;R128b 物種一致 | re-sim, content |
| R129 | 同伴深化:同伴變「類玩家角色」(屬性+技能+裝備驅動戰力)+裝備槽戰利品 sink+戰術傾向；🔴 鐵律:同伴戰力走共用玩家公式、生成時烘焙;武器技能夾 ≤80;單同伴孤立牆 0%(sim_party) | re-sim, save |
| R130 | 同伴收尾:血僕/同窩戰士專屬支線+忠誠頂點+fortify_skill 護甲平價；🔴 byte-identical 對新玩家層是空證據(fight_solo_companion 未套頂點);ally_regen 頂點單刷達貢,使用者拍板接受 | re-sim, content |
| R131 | 元素抗性算法改分兩段(元素層×魔抗層):修「元素+魔抗疊過100歸零」硬牆；🔴 終王牆守:solo 元素法師 vs 達貢/dagon_true=0%;fused(R78)可元素法師 solo=刻意軟化 | re-sim |
| R132 | 閃避來源重構:雜技+敏捷雙主軸「單一投入遞減」+ 敏捷通用反射(接受更耐打·放寬 R71)；🔴 硬紅線守:solo 一擊秒殺全 0%·R63 追擊 0%(閃避與偷襲傷正交)〔R243:敏捷差項改軟上限,部分收回放寬〕 | re-sim |
| R133 | 達貢三形物理抗性階梯 70/50/30(「物理不獨大」終王)；🔴 紅線:偷襲秒殺全 0%(cap 主導·物抗只讓偷襲傷更小) | re-sim, content |
| R134 | BOSS 召喚爪牙:18 王名冊 + 殺王潰散 + 爪牙三重排除(戰利品/擒魂/擊殺計數)；🔴 平衡:名冊王勝率維持 | re-sim, save-safe, content |
| R135 | 召喚爪牙擴充:增援變體 5 王 + 瘋神隨機爪牙表 + BESTIARY【召喚】tag(+重大裁決:配爪牙王=帶隊向)；🔴 重大發現+裁決:名冊王多為試煉/進度王·質量閘原只驗完全體 | re-sim, content |
| R136 | 弓手里程碑重造:75 箭雨(AoE)+ 100 雙側救活(連珠箭/獵手之眼)；🔴 永不吃偷襲倍率(呼叫端硬寫 sneak=False) | re-sim |
| R137 | w1H/2H 分流:「格擋姿態」取代整回合格擋動作(續戰特化 vs 爆發特化)；🔴 姿態三件套 fatigue>0 閘整組 | re-sim |
| R138 | 重盾「掩體」:元素卸力係數+掩體回氣(遊戲內可見)+R138b 元素次序鐵令；🔴 回氣必<攻擊成本(test 鎖)、刻意不 gate fatigue>0(力竭喘息=脫困);現實邏輯>平衡身份(元素消耗戰知情回落) | re-sim |
| R139 | 現實邏輯審計批次 1:毒/元素抗性 rubric(~~無血肉之軀不可被下毒~~〔12-11 無血肉與毒免疫分開〕)；🔴 加不死/構造/元素怪必配毒抗(guard 自動把關) | re-sim, content |
| R140 | 現實邏輯審計批次 2:心智控場豁免(嚇不動白骨與傀儡)；🔴 fear/calm 永不作用 mindless(單點閘·divine 唯一旁路) | re-sim, content |
| R141 | 現實邏輯審計批次 3:戰鬥公式裝備前提 gate(裸身沒有可反震的厚甲)；🔴 護甲/持盾系 perk 一律走 _armor_tree_active | re-sim |
| R142 | 現實邏輯審計批次 4:裝備數據曲線(材質階梯不反轉) | content |
| R143 | 現實邏輯審計批次 5:煉金材料主題重指派(火鹽不再教你格擋)；🔴 改材料效果必跑全配對 brew-diff | content |
| R144 | 現實邏輯審計批次 6:世界/行為邏輯(達貢不在路上散步·巨狼真的沒穿甲)；🔴 solo 具名王必 weight:0(白名單 guard) | re-sim, content |
| R145 | 現實邏輯審計批次 7(群 4·方案 C):板甲擋不住凝視·荊棘反彈不了弩矢；🔴 新怪:凝視/咒標 magic·投射標 ranged·戰吼=物理 | re-sim, content |
| R146 | 地城互動深化:第三種互動格 FEATURE；🔴 shrine 安全池(guard 強制):fortify_attribute 排 strength、fortify_skill 排武器/sneak/resist_element,≤單瓶上界 | content |
| R147 | 運動樹身份化:「調息」續戰(耗一回合換回體·主動招牌招式)；🔴 自動解除 guard_stance/shield_wall(不能持盾喘息=防無限姿態關鍵閘);耗一回合=不攻擊=唯一成本閘 | re-sim |
| R148 | 血族↔獵群宿仇接進 R96 敵意引擎(選邊詛咒血脈的世界後果)；🔴 加公會宿仇純改 factions.json rivals(對稱雙向) | content |
| R149 | 元素刃三術招牌狀態:焰刃引燃/霜刃凍麻/雷刃踉蹌；🔴 rider 非 burst→不破終王牆(戰法師持焰刃 vs dagon720=0/20);soft 控僅減命中非 lock | re-sim |
| R150 | 修 R129 同伴戰術傾向:build-id 誤比對+游擊先點治療者；🔴 sim 不設 companion_build→tactic 恆 None(byte-identical);test_companion_tactics 證非空測 | save-safe |
| R151 | 地城 FEATURE 內容擴充:模板 6→26+鋪進 26 座泛用地城；🔴 加特色格純改 dungeon_features.json(shrine 守安全池)+dungeons.json opt-in;隨地城重生勿加持久旗標 | content |
| R152 | 幻術「狂亂」frenzy:借刀殺人的攻擊向控場(illusion 招牌未交付)；🔴 守 rng.choice([]) IndexError;敵 vs 敵純傷害(resolve_attack 全 _is_player-gated,無環) | re-sim |
| R153 | 互動世界地圖:面板內點擊旅行+我的位置聚焦+手機縮放/滾動陷阱修復；🔴 未碰 combat/formulas/magic→sim byte-identical;點擊旅行只是 _travel_route 另一入口(rng 同 R114D) |  |
| R154 | 角色卡資訊補完:誓福/疾病/附魔充能/魂 token review+修 renown 死視圖；🔴 sim byte-identical(未碰戰鬥·solo 秒殺 0.0%)、零新存檔欄、R27 終端 fallback 全保留(只刪確認死碼) |  |
| R155 | 新手清晰度批次:預設職業機制說明+創角衍生數值預覽+系統開場指路+種族/星座圖鑑；🔴 sim byte-identical(未碰戰鬥;首戰指路 rng 前 gated,game_loop 外 _onset_hinted 恆 None) |  |
| R156 | 戰鬥/日誌可讀性:戰鬥流水帳與敘事分離+選單分桶+屍體/本回合收束；🔴 逐回合流水帳走 _cmsg/combat_event(ephemeral)、與敘事分離;sim byte-identical(呈現層·sim 走自有 _round) |  |
| R157 | 設定面板:字級/深色主題變體/減動態/操作說明；🔴 純前端·唯一改 index.html·零 Python·client-only localStorage→sim/run_all 天然不受影響 |  |
| R158 | 存檔槽位/多角色:角色名冊主選單+遷移+原子寫+隱退存檔；🔴 存讀檔格式完全不變(R03)、不加任何存檔欄,from_dict 忽略未知鍵;新 systems/saves.py 純持久化(MAX_SLOTS=8) | save-safe |
| R159 | 服務可發現性:城鎮服務/宗師目錄(codex)+修 R153 公會大廳遮蔽回歸；🔴 純 UI/唯讀衍生·零存檔欄→sim byte-identical;回歸因 svc_all 缺公會鍵,修=_GUILD_HALL_CN+_SVC_FULL |  |
| R160 | 名人堂/往昔英雄+成就補完(誓福按來源/試煉 boss/忠誠弧·修 curse-rank 回歸)；🔴 純 UI/持久化:hall.json 獨立檔、不加 Character/GameState 欄(零存檔格式變更) | save-safe |
| R160b | 服務可發現性 II:馬廄/房產進反查通道+地點卡就地易讀性(城鎮專精現場可見)；🔴 純 UI/唯讀衍生·零存檔欄;馬廄/房產走 has_stable/house_at accessor、非 service key(不破 R159 詞彙守衛) |  |
| R160c | 服務可發現性 III:世界地圖服務標記/篩選(公會徽+篩選高亮+最近 X 導航)；🔴 純前端(唯一改 index.html renderMap)·零後端/存檔/combat,payload 已備 svc/svc_all/hops |  |
| R161 | 玩家文字用語一致性大掃除:同概念異詞正規化(魔力→法力、復原→恢復、秘術→神秘…六正名)；🔴 純顯示字串+skills.json name、零存檔;combat/formulas 用英文 id→sim byte-identical | save-safe |
| R162 | 戰鬥動作選單瘦身:內容寬+無表頭收一片+風味備註 hover/決策數字 chip；🔴 唯一改 index.html·零 Python/combat/formulas/存檔;偵測=grouped spec 含 flee/leave key |  |
| R163 | Playwright 真瀏覽器桌面 UI 回歸硬閘門 | test-only |
| R164 | 桌面戰鬥動作選單可用性 + 首屏密度；🔴 未碰 combat/formulas/存檔 | save-safe |
| R166 | Web 互動可靠性與精準無障礙；🔴 HTTP 200 不解鎖 | save-safe |
| R167 | 本回合/故事日誌可讀性:戰果鏡入本回合(方向 2)+戰鬥動作分類收斂(方向 1)；🔴 零 combat/formulas/magic·零存檔欄;block 協定不變;loot_report 仍非 ephemeral(戰果靠前端鏡入) | save-safe |
| R168 | 任務日誌分桶重造:3→6 桶(source 顯式查表)+ 完成數措辭；🔴 加新 source 必登錄查表(test 攔) | save-safe |
| R169 | 修 R164 回歸:角色卡戰鬥技能欄散版(裸 .combat 選擇器洩漏)；🔴 view 專屬 CSS 須錨 view root(.card.combat),勿用裸語義 class(combat/magic/stealth 撞 skcol) |  |
| R171 | 四原則分工:scout(Haiku 唯讀檢索/長文摘要)/ counsel(Opus 唯讀顧問,紅線區設計取捨才找,每里程碑 ≤2)+ 作業指南 ops.md;共享工作樹禁改 git 狀態 | |
| R172 | 代理使用帳本 hook:PostToolUse 記帳(主對話=agent_type 空)+ Stop 補「代理檢查」實測數字(同輪最多一次);hook 永不擋人、exit 0;里程碑=R## | |
| R173 | 開發檔案整理第 1 層:只改程式證實過期的事實+已完成清單;刪前逐條清單經使用者簽核;§1 敘事 72 段無 R## 對應,不得當重複砍;build.md 為 6/18 快照 | |
| R174 | 整理第 2 層:被取代規則一律「刪除線+註記」不刪文字;取代宣告多為取代者自述,真過期僅 8 組;新增「取代」須在被取代處加反向註記 | |
| R175 | 主對話自讀大文本偵測(ops.md H2 硬規則落地):hook 量 Bash/Grep/Read 的中文長行字數(150 提醒/600 警報)+ H2/H3 收窄為「即將編輯的那一段」;🔴 只記數字不記內文·永不擋人·子代理不計 | |
| R176 | 夏暮群島(第九省)Phase 1:20 節點+海路邊境(僅接瓦倫森林)+isle 生態(招牌怪全弱電);🔴 加省必配 MAJOR_CITIES 首府·NPC 城≥3/鎮≥2·跨省只經邊境·頭目 weight0⇒solo·擴格只平移 pos | re-sim, save-safe, content |
| R177 | 夏暮群島 Phase 2「風味與深度」(脈動/NPC 委託/流言/重踞/地標/房產馬廄/開局/幻術宗師);🔴 群島神殿只做地標(不設 shrine)·省級事件文字須海陸皆通·重踞變體不越階·在地任務目標須島內可達 | save-safe, content |
| R178 | 獅鷲:野怪 danger 4 + 具名頭目「旋風」阿芙瑪 + 國王避風隘原地改地城 + 獅鷲掠空三選項皆檢定;🔴 具名頭目登場須標 boss.named·加在地非 solo 怪會洗牌該省領主委託·野外改地城先量過路風險 | re-sim, save-safe, content |
| R179 | 獅鷲收尾:no_bounty 把獅鷲擋在委託素材池外 + 阿芙瑪加心智攻擊「懾魂長唳」(magic·恐懼);🔴 不宜懸賞的生物標 no_bounty·怪物 1 回合硬控對玩家實際不生效(~~既有引擎時序,待決~~〔R181 已修〕) | re-sim, save-safe, content |
| R180 | 自動趕路避險:角色存路線偏好三檔(不限/避開地城/避開高危 danger≥4),只過濾途中節點;🔴 起點終點豁免·到不了就明說絕不改走·入口共用 route_to/routes_from·預設 off 逐位元組不變 | save |
| R181 | 回合照字面(`turns:N`=持有者 N 個行動):怪物 on_hit 控場對玩家+1、敵方護盾+1、閃身反打踉蹌 t1→t2;🔴 dot/召喚物不補·同種硬控連損 ≤1·sim_assassin 看不到此維度須看 sim_builds | re-sim |
| R182 | 盾擊破勢衰弱照字面:`weaken_turns` = 怪物 N 次出手(施加處 +1;原只 1 次);🔴 stagger 的 turns:2 本意=1 次出手不動·持續型要 N 次出手在施加處 +1 | re-sim |
| R183 | 閃身反打每次閃過各自判定(取代 R34 每回合一次);反擊仍限物理近戰(元素/遠程不反擊·R145);🔴 N 怪同回合最多 N 次反擊/踉蹌·輕甲閃避 build 不在 sim_builds 矩陣〔R185 曾試均分後已取消〕 | re-sim |
| R184 | 單槽附帶狀態「後解鎖覆蓋先前」:weapon_mod.on_hit_status/spell_on_hit 依解鎖門檻排序、非 JSON 列序；🔴 單槽取最後一個走 _chosen_options_by_unlock,相加/取最大維持列序 | save-safe |
| R185 | ~~閃身反打「圍攻分神」:反擊機率÷在場存活敵數(修風暴之舞單側穩賺)~~〔2026-11-17 使用者取消,程式碼已還原;風暴之舞維持 R183 行為,改修幻影步;分析見 handoff R185,守衛段原碼見 `fbac259`〕 | re-sim |
| R186 | 幻影步(輕甲 100)改「殘影連襲」:閃過任何敵攻凝殘影(≤3)→主動耗盡連擊最低血敵；🔴 連襲每擊 sneak=False·不碰任何上限/R132·殘影戰鬥內必清·閘 afterimage_ready main/sim 共用 | re-sim |
| R187 | 閃避上限遮蔽節點重設計(第一組):雜技 100 借風騰挪·偵察 75 臨危備戰(兼帶舊平調閃避);+「氣勢」守終王牆;🔴 不碰任何上限;改額外出手類機制必量 solo 終王牆(含 BOSS 召喚爪牙);開戰氣勢 3→2 | re-sim, save |
| R188 | 戰鬥內常駐效果哨兵修正:格擋姿態/盾牆/戰旗/號令 turns 99→combat.PERSISTENT_TURNS(HUD 不再倒數、不失效)；🔴 新增戰鬥內常駐效果一律用此常數(tick −1,勿用 99)·離戰必 clear() | save-safe |
| R189 | 刀劍 100 兩邊不對等:鋒芒畢露(命中+5% 被 0.95 夾死)→「看破」(打中踉蹌目標補傷+20%·讀取窗口由 R190 統一);使用者通則:所有 100 階要有改變行為的機制；🔴 只認踉蹌(持續型控場會刷常駐加成破牆)·不碰上限 | re-sim, save |
| R190 | 狀態讀取一致化:magic.apply_control 統一留 2 回合「餘韻」+combat.afflicted 唯一讀取入口(取代 R189);使用者通則:同狀態不因來源異待；🔴 餘韻只供讀取;看破 R=0.20 知情接受 | re-sim |
| R191 | 刀劍 100 savage 改主動戰技「搏命連斬」(連斬兩記·第二記 ×0.6·耗 30 體·沒倒下會還擊〔不可閃避/舉盾〕)；🔴 每記 sneak=False·overextended 只存在於還擊內·守衛 sim_reckless.py | re-sim, save-safe |
| R192 | 重型代理派工閘:ops §14 四題自檢+PreToolUse ask 硬閘(Fable/Opus 或同輪第 2 個;scout/counsel 豁免)；🔴 只問不擋(R172 唯一例外)·SLG_OPS_GATE=off;ask 行為待驗 |  |
| R193 | 徒手 100 逐選項功能化:化勁通玄→「崩勁釋放」(失衡≥4 層釋放·每層+20%·耗 20 體)+鐵布衫→「體力化傷」(物理傷害 20% 由體力代扣)；🔴 sneak=False·零 rng 未選·sim_monk.py 守衛 | re-sim, save-safe |
| R194 | 運動 100 逐選項功能化(R193 續;開 R147 有限例外):二次呼吸=一氣呵成(體力≤25% 免耗回合回一次調息量·一場一次)/無盡之軀=殺勢回體(親手擊殺回 3%·爪牙不算);🔴 不碰力竭懸崖;新 sim_dungeon.py | re-sim, save-safe |
| R195 | 運動 50「長途健步」→「健步如飛」:逃跑/潛行撤退成功率 +0.15(escape_bonus·兼帶舊 −0.10 旅速·opt_id 不變);🔴 未選逐位元組不變·預覽=實擲;守衛 sim_flee.py(逃跑原不在 sim 路徑) | re-sim, save-safe |
| R196 | 事件檢定:運動檢定首批 8 選項(附加尾端·失敗複製同事件既有檢定)+選項顯示成功率(events.check_chance 單一出處=預覽=實擲);🔴 零存檔欄·sim 不走事件→byte-identical 不當安全證據 | save-safe, content |
| R197 | 可見性包:事件經驗升點提示+體力懲罰/二次呼吸戰鬥卡片標籤(_hit_chain 共用·預覽=實擲)+旅行實際時數(travel_hours 單一出處)+ui.pct 取整；🔴 5 sim byte-identical | re-sim, save-safe |
| R198 | 事件資料整理:wild_beast 省份限定移進 trigger(+荒野)· 檢定成功必練同技能(41/41)· 標籤句尾 = 正典技能名;守衛擋死鍵/標點;🔴 純資料·零程式·sim 不走事件 | save-safe, content |
| R199 | 預覽=實擲第二批:說服預覽與實擲同源 dialogue._persuade_p(使用者拍板 PERSUADE_USES_CHARM=True)+行竊逐件得手%·選單 key 帶 steal:；🔴 行竊零機率改動·說服只改魅惑中玩家 | save-safe |
| R200 | 預覽修正包+內嵌常數收斂(R199 審計 D2+D3):重盾姿態/角色卡護甲·負重/撬鎖塔之鑰/充能預覽改走單一出處;🔴 零機率改動·非機率百分比一律四捨五入(AST 守衛);護甲數字改戰鬥實際值 | re-sim, save-safe |
| R201 | 選單 key 相撞掃描收尾:前端 wireActionableRows 只接管「本幀重畫」的面板列(go:* 導航列例外)+掃描器 tests/_stale_scan.py；🔴 面板列要可點須與選單同幀送出·新面板補 ROW_FIELDS | save-safe |
| R202 | 可見性缺口包(R199 D4):行竊失手賞金·監牢刑期·休息預估·淬鍊每級·換裝戰鬥護甲·附魔強度/消耗·陷阱/謎題/祭壇機率,皆走與實擲共用的單一出處;🔴 零機率改動·預覽=實擲對帳·資料文字數字有守衛 | save-safe |
| R203 | 召喚 75/100 重新設計 a–d:非亡者名額 3 + tick_summons 出處 / 永契之僕(契僕不逾時)/ 瞬發契印(首道召喚免耗回合)/ 就地起屍(回合末自動起屍);🔴 政策上限引用規則常數·opt_id 不變零遷移 | re-sim, save-safe |
| R204 | 束縛兵刃一致性 + 束縛騎士:巨劍/戰斧雙手形不配盾·重盾下束縛皆不可凝(堵達貢牆)·耗體用自身速度·反擊同屬元素·可備戰預凝;偷襲倍率維持會吃;🔴 刃傷只看召喚+力量 | re-sim, save-safe |
| R205 | 召喚 50 換案:束縛精通→戰陣號令(玩家召喚物集火;party.ally_target 單一決策點·main/sim 共用);🔴 無節點逐位元組同·舊 opt_id 靠 ensure 清空重選;單王略差=設計代價;束縛兵刃不再吃里程碑 | re-sim, save-safe |
| R206 | 小問題清倉:流言線索回溯認列(拿掉已清守衛;🔴 日後勿把「已清地城接任務即時完成」當 bug,repeatable 除外)·閃身反打日誌(事件 `counter`)·死資料(per_level / escort)·遲緩文案·破折號守衛 | re-sim, save-safe, content |
| R207 | 待決項裁決收尾:速度屬性說明改「追擊·逃跑·潛行撤退」·跨技能經驗平價/極致死靈師對達貢=不處理·R175 續問規則(催交報告不計次,見 ops.md)·~~R138 龜殼施法者排下個獨立里程碑~~〔R220 已做〕;過期說明=註記不刪 | content |
| R208 | 起手包定位:弓手專精→潛行系+starting_weapon 固定起手武器(刺客/盜賊匕首·弓手弓·純施法學徒法杖〔素杖無焦點〕);🔴 改技能 spec 歸類全存檔回溯·刪職業 id 舊檔崩;改刺客包 sim 非 byte-id | save-safe, content |
| R209 | 職業差異化:盜賊偏好→敏捷+魅力·~~魔靈伴只留召喚系(no_starter_schools,死靈法師保留)~~〔R210 取代〕·斥候起手弓·出身推薦補強；🔴 刺客起手包(偏好/專精/主修)不動=sim byte-id | save-safe, content |
| R210 | 法師系起手法術重排:classes.json starting_spells 完整清單;擒魂術只給召喚師/死靈法師·魔靈伴只給召喚師·亡者復生不起手;~~🔴 weapon_imbue 無重施去重(待決)~~〔R211 已修〕 | content, save-safe |
| R211 | 法術附魔/護盾單槽:weapon_imbue 全元素單槽·護盾 source=spell_shield 單槽(他源 shield 不動);堵地城預施疊 27 層×6.8;~~🔴 生機 renewal 仍可疊(待決)~~〔R212 已修〕 | re-sim, save-safe |
| R212 | 法術回復單槽:生機 / 生機共鳴(含盟友路徑)以 `source=spell_regen` 單槽,他源 regen(附魔再生/堅毅/宗師光環)不動;自我增益類至此皆單槽 | re-sim, save-safe |
| R213 | 變化系護盾三階處處高階勝:橡木膚 30×4 回合/19 魔·鐵膚 75×6/35 魔·石膚 55×5/30 不動(sim 基準);階層守衛 test_shield_tiers_r213;BUFFS 補 R211/R212 同步 | content, save-safe |
| R214 | 法術威力的屬性依學派(skills.json attr:毀滅/召喚=智力·恢復/變化/神秘=意志·幻術=魅力);R67 曲線不變;🔴 聖騎+18%·戰法師−9%·束縛騎士+6% ~~須重跑 sim(未跑)~~〔R216 已量:無破牆〕 | re-sim, content |
| R215 | 變化系里程碑重設計:75 瞬發護體(每場首道自我護盾免耗回合)對石膚+30;100 元素護膚(護盾值×0.3 當元素護甲·乘在抗性×魔抗後)對石膚反擊；🔴 未選逐位元組同·元素減傷一般情況<同盾物理(R138b·邊際見 R216/R217) | re-sim, save |
| R216 | R208–R215 補驗收:對抗審查無邏輯 bug·7 支 sim 0 警示·R214 前後量測無破牆;補配點文字/bound_armor 守衛;待裁項(出身武器覆蓋起手武器·R138b 元素護膚邊際)已於 R217 處理 | re-sim, content |
| R217 | 起手武器身分優先+R138b 措辭精確化(R216 A1/A2):固定武器職業的出身武器只在同系升級才換手(304 組開局 94 組還原);「元素護膚恆弱」→「一般情況弱」；🔴 守衛 test_origin_weapon_r217+突變矩陣 | content, save-safe |
| R218 | 單槽取代可見性:occupied_slot/spell_slot/replaced_slot 純讀單一出處→戰報補「取代了原有的 X」;🔴 只動字串·零 rng 零數值;守衛 test_replace_report_r218 | save-safe |
| R219 | 握法不變量「最後裝的贏」+弓改雙手:grip_displaced+ensure_grip 單一出處;封掉「重盾休眠武器」漏洞；🔴 輕盾仍被雙手武器擋·重盾改互換·被收起者留背包·零戰鬥計算改動;守衛 test_grip_r219 | save-safe, content |
| R220 | 姿態鎖施法(R138 收尾;使用者拍板 B·只鎖雙手重盾姿態):combat.casting_locked 單一決策點(不依 fatigue>0)→magic.cast 閘/選單標鎖定；🔴 輕盾姿態·無姿態·獸形不受影響 | re-sim |
| R221 | 事件檢定第二批:14 個零檢定技能各補 1 個事件檢定(純改 events.json,附加在既有事件尾端,既有數字鍵不位移)；🔴 22 個技能每個至少 1 個事件檢定(新契約:新增技能須同時補一個);守衛 test_events_r221 | save-safe, content |
| R222 | 經濟量測+議價看得見(零機制):sim_economy.py(價格全走真實函式)+world.barter_breakdown 單一出處→角色卡「議價」列/商店標題；🔴 價格逐金幣不變·議價各項相加順序不得動·經濟提案先過「時間免費」檢驗 | re-sim |
| R223 | 銷贓與贓物:全域「任何賣出價<world.min_buy_price」(夾銷贓價·不抬買價)+贓物件數各地方各記各的；🔴 進出背包只走 add_item/remove_item·搬到別處存放必帶贓物件數·新賣出管道必受全域規則約束 | re-sim, save |
| R224 | 練習與訓練師分工:練習只練到 PRACTICE_CAP(50)且要符合描述(practice.requires)·訓練師 75·宗師 100；🔴 練習上限必<訓練師上限·條件只管練習動作·新技能描述須與 requires 一致 | re-sim, content |
| R225 | 商人玩法:①議價溢出折抵服務價②投資商店兩階 1,000/3,000(~~第二階「大城貨源」擴大目錄~~〔R228 取代:改「商會門路」訂貨〕)③行情；🔴 折抵只進服務價·行情只動賣給商店且夾 min_buy_price−1(R223) | re-sim, save |
| R225 ④ | 盜賊賣價與行竊衰減:買價地板看基準賣價;行竊同店同補貨期每次(含失手)得手率×0.93；🔴 賣方加成一律夾 min_buy−1;mark_stolen 只限 crime/housing/party/inventory 呼叫 | re-sim, save |
| R226 | 抓捕與封店:行竊失手衛兵趕到+賞金≥300 crime.shop_refuses→action_shop 拒絕服務(銷贓/黑市/旅店/訓練不擋)+廣場自首；🔴 封店只讀賞金·封店線須>說退上限與武士線(sim_economy 守衛 9) | re-sim, save |
| R227 | 訓練每級限次:訓練師每個角色等級最多教 5 次(formulas.TRAININGS_PER_LEVEL·宗師同額度),限制金幣換實力;🔴 新訓練購買路徑必走 world.trainings_left·重置只在升級確認 | re-sim, save |
| R228 | 投資商店第二階改制「商會門路」:不再擴大目錄,改向商會訂貨(價=現買價×1.25·下次補貨到貨·不退款;存檔欄 shop_orders)；🔴 同省無貨可訂的店(邊境四鎮)不賣第二階·訂的貨不上架(偷不到)·選單 key 帶 order: | re-sim, save |
| R229 | 交易 100 重設計:側 2「商會網路」(腳夫寄賣+行情簿)/側 1「行商押運」(押貨單,freight.py)；🔴 不碰賣價上限·賣乾淨貨的新管道夾 clean_count·物品出口必看 inventory.is_freight | re-sim, save-safe, content |
| R230 | 經濟介面摩擦 tripwire:價格夾限 R223/R225③ 是「介面摩擦」的保險;test_trade_friction_r230 鎖買賣每型 2~4 點擊且無批次入口；🔴 任何讓買賣更省點擊的 QoL 讓測試紅=先重評夾限,不改測試 | re-sim |
| R231 | 時間成本里程碑:紮營遭襲(camp.py)+旅店飽食(meals.py,休息回復×1.5)；🔴 改 K/安頓期/段長跑 sim_camp,改 REST_MULT/MEAL_HOURS 跑 sim_camp meal;可選 C 期限內容不做 | re-sim, save |
| R232 | 超載懲罰:encumbrance.py 單一出處,u=min(o,1)^1.5;滿載旅行+100%/耗體×3/命中−0.30/閃避×0.40；🔴 全部後夾·不改任何上限·沒超載恆等;超載判斷只走 encumbrance.overload | re-sim |
| R233 | 固定耗體乘超載(R232 後續):encumbrance.scaled_fatigue 單一出處,乘在成本端;乘 9 個招式；🔴 新增「扣體力」位置須在 test_fixed_fatigue_r233 AST 表登記「已乘/豁免+理由」 | re-sim |
| R234 | 等待/狀態檢查的 pgrep -f 自我比對提醒(ops hook W1,waitlint_text):只認指令位置且在引號外的 pgrep/pkill -f；🔴 只提醒給模型·不阻擋·不入帳·SLG_OPS_WAITLINT=off |  |
| R235 | 體力不足減成改「過半才開始+凸曲線」(命中/法效/閃避共用 fatigue_curve;閃避單一出處 combat.player_evasion)；🔴 使用者裁示知情接受:刺客二次呼吸−18pp·reckless 新 ⚠2·戰法師達貢真身升 | re-sim |
| R236 | R235 後續校準(評估結案·程式未改):~~建議只做 B(閃避自帶門檻 .35)~~〔使用者否決:閃避已經太強,不降門檻〕；🔴 使用者通則:里程碑不為單一職業改·判準=同節點兩邊各在某職業情境勝過對方(有取捨);接受連斬=群戰收頭 | re-sim |
| R237 | 預覽=實擲收尾(R233⑤·使用者「A2」):reckless_ready 閘=額外耗體+這一揮·戰旗補體力閘；🔴 新增扣體力動作的閘須比標籤全部成本(原閘短付被 max(0) 吞掉);守衛 test_preview_gates_r237 | re-sim |
| R238 | sim_reckless 守衛重校(R236 通則;零遊戲行為):單格輸給皆不選/相當性降 ℹ,新增「節點被支配」(judge() 純函式)；🔴 新守衛不得把單格/parity 做成 ⚠·資訊行不含 ⚠ 字元〔check.sh 判讀〕 | re-sim |
| R239 | 徒手 100 崩勁釋放修正(取代 R193「釋放不踉蹌/不擊倒」):釋放那一擊命中可踉蹌(≥4 層)/滿 8 層 25% 擊倒；🔴 病因=釋放失去普攻自帶踉蹌,非體力;命中清層;~~下案=疊層改由擒拿手給~~〔R240 已做〕 | re-sim, save-safe |
| R240 | 失衡疊層固定制:每擊 1 層、擒拿手 +1(不隨技能,取代 R102 的 skill//50 階梯);🔴 poise_rate 改 poise_stacks、公式 keyword-only;25 階解鎖閘不動 | re-sim, save-safe |
| R241 | 安全技能高危鎖加難 S1:dungeons.json danger 5 鎖上下界 +15、danger 6 +20(純資料、同寬平移不動亂數流);其餘方案全不做,見 security_redesign.md | content |
| R242 | 潛行 100 功能化:影刃→「割喉」戰技(≤60% 血處決·首領只重施踉蹌+流血·無血肉不可)/ 踏影→「潛伏」(安靜動作+維持檢定);🔴 首領零傷害數字·新耗體登記 R233 | re-sim, save-safe |
| R243 | 敏捷差軟上限:命中的敏捷差改攻守對稱軟上限(25 點內線性、之後漸近 ±0.15;元素 / 物理同規則);🔴 R71 紅線拆兩段(敏捷 55 / 100);調常數跑 sim_assassin + sim_builds | re-sim |
| R244 | 節點設計 skill `/design-node`:現況腳本→量測→出方案→顧問、Fable 各審一次→使用者選;🔴 拍板前不改遊戲程式·Fable 限每節點第一版紙面一次 |  |
| R245 | 鈍器 100 功能化:破甲重錘→「橫掃」(主目標全傷·旁及 2 名半傷)/ 震盪一擊→「蓄力重擊」(舉一回合·下一擊 ×2.5〔R247 改 ×1.5+震傷 ×1〕);兩側不限次;🔴 終王變鬆=使用者知情接受,sim_blunt 守 | re-sim, save-safe |
| R246 | 對抗審查 skill `/adversarial-review`:審查包+逐行改壞兩支腳本→派一位 reviewer(Sonnet·worktree)→重現得了才修;🔴 改動要先推送才派 |  |
| R247 | 取消所有單擊上限(偷襲 0.40·衝鋒 0.45),改用平衡:首領戒心 `SOLO_WARINESS`(偷襲加成 ×0.7)+ 重擊拆成當下與震傷;🔴 sim_burst 守整體,不得再加鎖 | re-sim |
| R248 | 平衡調整(使用者選「做1、4」):拳頭隨徒手技能變硬(滿級 +8,`fist_damage` 單一出處)+ 主線達貢血 720→800;🔴 獸爪/束縛/盾擊不走成長;兩數值改動先問 | re-sim |
| R249 | 恢復 100 功能化:單體治療補回 ≥ 四分之一條血 → 被補的人立刻反擊(振作)/ 生機在身受擊當場癒合(生生不息);🔴 死者不回血、癒合 ≤ 該擊傷害 | re-sim, save-safe |
| R250 | 達貢「灼傷」:被牠打中,接下來兩次行動受到的治療法術減半(`sear`);🔴 治療法術的每條路都走 `magic.healing_received`,漏一條就能繞過 | re-sim, save-safe |

## 自動提交閘門 / 換 session 前檢查表

**提交是自動的**:驗證全綠 → `git commit` & `git push origin main`(本專案慣例,**不需使用者明說**;紅燈則不提交、先修)。推送前先過這道閘(一鍵 `/check` = `bash check.sh`):
- [ ] `python3 tests/run_all.py` 全綠(讀結尾印的模組數,勿信文件數字)
- [ ] `python3 tests/browser_ui.py` 真 Chromium 桌面 UI 回歸全綠(不可 skip)
- [ ] 觸戰鬥/施法/刺客/附魔常數 → `PYTHONPATH=. python3 sim_assassin.py`(或 `./check.sh --sim`;`check.sh` 只在改到 `formulas.py` / `combat.py` / `magic.py` 時自動跑,常數在資料 JSON 或其他模組時要自己跑。注意:它不載入 `enchanting.py`、不走玩家施法 `magic.cast`,這兩處的改動它量不到;`enchanting.py` 目前沒有任何模擬量得到,只有單元測試守著)
- [ ] 觸價格 / 折扣 / 銷贓 / 配方 / 物品底價 → `PYTHONPATH=. python3 sim_economy.py`(`check.sh` 偵測到相關檔會自動跑;看 ⚠ 行)
- [ ] 編譯檢查通過(`check.sh` 已含完整 `py_compile`)
- [ ] `~/.tesrpg/` 是真實存檔:`check.sh`(含 `--smoke`)不碰,也不要用腳本清
- [ ] 改了規則/數量/現況 → 同步 `handoff.md`(§3 鐵律 R## / §1 現況)
- [ ] commit 訊息末加 `Co-Authored-By:` 行 → `git push origin main`

**不必等背景審查**:確定性閘門過了就提交 —— `check.sh` 全綠、該跑的 sim 都跑過且 `⚠` 已人眼覆核(sim 只印不擋)、煙霧通過。仍在背景跑的對抗審查(開發流程 4e)不擋提交;審查事後確認的 bug 補一個 follow-up 提交(使用者 2026-06-24 糾正,R84)。

**換 session 前**(= `/sync`):全綠 + sim 穩 + 煙霧通 + 審查確認 bug 修完 + 回歸測試補完 + **handoff.md 已更新本輪里程碑** + **本輪解決的舊待辦已回頭標註**(第 5 階段 a;且本輪工作已 commit & push)。

## 自動化(`.claude/` 已配置)

- `check.sh` — 單指令驗證鏈(完整 `py_compile` → `run_all.py` → Playwright/Chromium 桌面 UI 硬閘門 → 改到 `formulas.py`/`combat.py` 或帶 `--sim` 跑全部 sim 並標出 `⚠` 行;其餘按檔觸發:`magic.py` → `sim_assassin.py` + `sim_conj.py`、召喚相關檔 → `sim_conj.py`、治療 / 里程碑 / 怪物資料 → `sim_resto.py`(R249)、AI 戰爭相關檔 → `sim_worldwar.py`、價格 / 銷贓 / 配方 / 物品底價相關檔 → `sim_economy.py`(R222)→ `--smoke` 才跑煙霧,只寫暫存目錄,不碰玩家存檔)。
- `/check` slash-command = `bash check.sh`;`/sync` = 跑 `check.sh --smoke` + 印換 session 檢查表 + 提示更新 handoff.md。
- `/design-node` skill(`.claude/skills/design-node/`,R244)— 重做里程碑節點的紙面流程,到使用者拍板為止。附兩支唯讀腳本:`node_report.py`(節點現況:參數、讀取點、sim / 測試 / handoff 行號)與 `compare_options.py`(同一構築換選項的勝率 / 剩血 / 回合對照),以及否決過的點子清單(拍板後補列)。守衛 `tests/test_design_node_skill.py`。
- `/adversarial-review` skill(`.claude/skills/adversarial-review/`,R246)— 開發流程 4e–4f 的固定做法:腳本先做機械檢查,再派一位審查員,逐條重現後修正。附兩支腳本:`review_packet.py`(改了哪些函式、誰呼叫、資料舊值新值、該查哪幾項,給審查員當地圖)與 `mutate.py`(把改到的程式和數值逐一改壞,列出測試沒抓到的;提交前也可以單獨跑)。守衛 `tests/test_adversarial_review_skill.py`。
- `.claude/hooks/ops_ledger.py` — 代理使用帳本 + Stop 補「代理檢查」數字(R172,設計與接線 JSON 見 ops.md §13);試跑階段接在 gitignore 的 `settings.local.json`,數字驗證後才升格 `settings.json`。帳本 `.claude/ledger/`(gitignore)。R175 加主對話自讀大文本偵測(Bash/Grep/Read 的中文長行字數;`SLG_OPS_BIGDOC=off` 關閉);R192 加 PreToolUse 重型代理派工閘(`pre` 子命令;`SLG_OPS_GATE=off` 關閉;規則見 ops.md §14);R234 加 `post` 的 W1 提醒(`pgrep -f` 自我比對;`SLG_OPS_WAITLINT=off` 關閉;見 ops.md §13);接線由 `python3 .claude/hooks/ops_ledger.py wiring` 產生,使用者自行寫入 settings(WIRING 新增 PreToolUse 後,`test_wiring_subcommand_equals_constant_and_ops_md_snippet` 會在 settings.local.json 未更新前紅燈——重跑 wiring 即可)。
- `.claude/settings.json` 已預許可唯讀測試/sim/git 指令(減少權限詢問)。`git commit`/`push` **不**預許可(刻意保留可見),但依本專案慣例驗證綠後仍自動執行(見上「自動提交閘門」/ handoff §3 R22)。

## 架構 / 重要檔案

- **資料驅動**:規則引擎在 `tesrpg/systems/*.py` + `tesrpg/formulas.py`;內容全在 `tesrpg/data/*.json`
  (races/birthsigns/classes/skills/spells/weapons/armor/recipes/bestiary/world/dungeons/quests/factions/events/origins/rulers/mastery/landmarks…)。
- **核心循環**:行動制(在地點選行動 → 推進時/日 → 觸發事件/遭遇);戰鬥是回合制子迴圈。
- 進入點/主迴圈:`tesrpg/main.py`;狀態/存檔:`tesrpg/state.py`;角色:`tesrpg/models/character.py`。
- 規則:`tesrpg/formulas.py` + `tesrpg/systems/*.py`(combat/magic/progression/mastery/smithing/vampirism/skooma/politics…)。
- UI:**Web-only** —— `tesrpg/web/`(stdlib HTTP+SSE 後端 + `static/index.html` 前端)+ `tesrpg/ui/console.py`(渲染/輸入接層:`_*_view` view-model + rich→HTML 退路 + `_web_prompt`)。平衡工具:`sim_assassin.py`;設計/交接:`DESIGN.md`、`handoff.md`。
