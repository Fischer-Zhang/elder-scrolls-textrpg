# 作業指南:四原則與子代理分工(ops)

> 憲法(紅線、五階段流程)在 `CLAUDE.md`。本檔把四條原則落成可執行的規則:誰做什麼、何時派 Haiku、何時升級 Opus、怎麼省 Opus 的上下文。
> 落地紀錄見 handoff.md R171、R172、R175。改這裡的規則時,同步 CLAUDE.md「協作分工」段與 R171。

## 0. 四原則

1. Opus 5.5 作為顧問,處理重要決策。
2. Haiku 5.5 探索檔案和文件(需讀大量文本的階段)。
3. Sonnet 5.5 引導工作階段並撰寫程式碼。
4. 在不需要 Opus 的任務中節省其上下文。

## 1. 角色分工

| 角色 | 模型 | 做 | 不做 |
|---|---|---|---|
| 主對話 | Sonnet 5.5(使用者層預設) | 引導流程、寫碼、跑測試、審查、提交、彙整各代理的結果 | 設計方向與平衡取捨(一律問使用者) |
| scout | Haiku 5.5(`.claude/agents/scout.md`) | 大量閱讀、檢索、計數、長文摘要;每個要點附 路徑:行號 | 判斷、審查、解讀架構 |
| counsel | Opus 5.5(`.claude/agents/counsel.md`) | 看簡報後給反例、風險、建議、信心 | 拍板、改檔、呼叫其他代理 |
| design-reviewer | Fable 5.2(`.claude/agents/design-reviewer.md`) | 里程碑節點紙面的最後一審:逐案挑錯、補新點子,可重跑量測(R244) | 拍板、改檔、呼叫其他代理;`/design-node` 以外的用途 |
| reviewer | Sonnet(`.claude/agents/reviewer.md`) | 已完成改動的對抗審查:在自己的 worktree 裡找錯,每條附能重跑的證據(R246) | 改專案、改 git 狀態、呼叫其他代理;`/adversarial-review` 以外的用途 |
| 使用者 | — | 設計方向、平衡取捨、里程碑拍板 | — |

內建 Explore 不覆寫。它跑主對話模型(Sonnet),讀多少都算 Sonnet 的 token。大量閱讀改派 scout;Explore 只留給「需要理解架構或找根因、而且讀量小」的探索。

## 2. 五階段流程對應

| 階段 | 誰做 |
|---|---|
| 1 評估 | 大量閱讀派 scout(可並行);Sonnet 收結論、做推理 |
| 2 決定方向 | 符合 §4 的 O1–O5 才找 counsel;設計方向與平衡取捨由使用者拍板 |
| 3 實作 | Sonnet |
| 4 驗證 | Sonnet 跑 check.sh;4e 審查見 §9;出現 O3 才找 counsel |
| 5 文件與提交 | Sonnet |

## 3. 何時派 scout(原則 2)

**讀量門檻(H1):** 這一步要讀、但讀完不會改的內容,預估超過約 1,000 行或 5 個檔,就派 scout。1,000 行約等於一個大模組(combat.py 約 1,400 行、magic.py 約 1,160 行)。

**本專案的大文本(H2):** 內文一律派 scout 讀,主對話自己不讀;唯一例外是 H3 的「我即將編輯的那一段」。(2026-11 量測,數字會漂移,只作量級參考。)
- handoff.md:約 3,000 行,單行很長;讀兩節以上就派。
- 資料大檔:bestiary.json 約 11,400 行、quests.json 約 9,500、events.json 約 2,650、npcs.json 約 1,970、mastery.json 約 1,800。hook 另把整個 `tesrpg/data/` 目錄都當大文本偵測(單行很長,行數會低估讀量)。
- BESTIARY.md 約 1,400 行;tests/ 共 134 個模組、約 3 萬行。

**大文本硬規則(R175):** 主對話對上列大文本不印內文。
- 「印內文」= 用 Read、`cat`/`sed`/`head`、`grep`、Python 的 `print` 等任何方式,把大文本的內容(尤其是長行)印進主對話。
- 主對話只取事實:數量、有無、行號、ID、布林、≤40 字的定位片段。用 `grep -c`、`wc -l`、`grep -n 樣式 檔 | cut -c1-40`、`grep -o` 或只印數字的腳本取,輸出只剩這些。直接 `grep -n` 會把整行印出來(handoff.md 的行動輒數千字),自己就算違規。要看內文,派 scout 取逐字引文。
- 累計算,不是單次算:同一輪用 Bash/Grep 對大文本印出的中文長行合計約 150 字,hook 就當場提醒;約 600 字警報(§13)。Read 大文本只在回覆結束時併入統計。不要用多次小讀拼成大讀;把大文本切成 ≤40 字短行再印(`fold`/`cut`)同樣違規,只是 hook 量不到(§13 已知盲點)。
- scout 回報的事實,採納前用計數、存在性檢查或程式碼 grep 驗證,或再派一個 scout 對查。不要用「我自己讀大文本」來驗。

**主對話自己讀(H3):**
- 要編輯的檔,以及我即將編輯的那一段。必須親讀才改得對,例如 main.py(約 6,500 行)裡的某個函式。大文本只准讀「這一輪要改的那一段」(例如 handoff.md 裡我要改的那一節),不得因此順讀其他節。要編輯的檔請用 Read 讀:同一輪編輯同一檔的 Read,Stop 時算「編輯前自讀」、不計入;用 `cat`/`sed` 讀享有不到這個豁免,hook 照計。
- 非大文本檔、已知路徑的一小段。
- 一次 Grep 就能答的問題(輸出是計數或行號;大文本的內文不行)。

scout 沒有 Bash,讀不了 git 歷史。`git log` 之類由主對話自己跑,輸出小。

**使用規範:**
- 並行上限 3 個。按**問題**切片,不按目錄切。一題一人,每題要能獨立回答。
- 簡報自包含:問題一句、搜尋範圍(路徑或 glob)、答案格式。scout 不會讀 CLAUDE.md,也不會讀本檔。
- 摘要題要明說要幾點;每點附 路徑:行號 與逐字短引文。
- 數量題:scout 回數字與 pattern 後,主對話用 Grep 的計數模式重算一次,才採用。
- `NOT FOUND` 是有效答案,不要逼它猜。
- scout 的結論只當線索。判斷與採納在主對話做。

## 4. 何時升級 Opus(原則 1)

符合下列任一條,才派 counsel:

- **O1 紅線區的設計取捨:** 改動落在下列區域,而且有兩個以上可行設計要選。已拍板數值的落地、補測試、純重構都不算。
  - re-sim 區:`tesrpg/formulas.py`、`tesrpg/systems/combat.py`(改到時 check.sh 自動跑全部 sim),加上 `tesrpg/systems/magic.py`(改到時自動跑 `sim_assassin.py` 與召喚守衛 `sim_conj.py`)、`tesrpg/systems/enchanting.py`(不自動跑任何 sim:目前沒有 sim 量得到它)。
  - 存檔區:`tesrpg/models/character.py`、`tesrpg/state.py`、`tesrpg/systems/save_migrations.py`、`tesrpg/systems/saves.py`。
- **O2 全專案共用的收斂點:** `magic.apply_control`、`resolve_attack`、`stats.recompute_max_resources`、`ensure_*` 遷移;或一個設計同時跨三個以上 systems 模組。
- **O3 驗證違反預期,自查一輪後仍解釋不了:** 預期 byte-identical 的 sim 出現位移、同一測試修兩次仍紅、真瀏覽器回歸定位不了。
- **O4 推翻既有 R## 鐵律,或審查結論的真偽有爭議:** R39 就出現過審查誤報,審查結論要先驗證再採納。
- **O5 全域機制:** 新增或修改會留下來的 hook、permissions、settings(影響所有後續 session,失效又不易察覺)。當場還原的診斷不算。

**例外(R244):** `/design-node` 的審稿步驟固定派一次 counsel,不必符合 O1–O5(使用者 2026-12-24 核准的流程)。它只挑毛病、不定方向,而且算進下面的上限。

**不找 Opus:** 純 JSON 內容(R02)、文件同步、根因明確的單檔 bug、機械重構、寫測試、跑驗證、提交。平衡數值與設計方向直接問使用者,不讓 counsel 代答。

**上限:** 每里程碑 counsel 最多 2 次。里程碑以提交訊息開頭的 R## 界定:同一個 R## 的多次提交(`R171`、`R171 續`、`R171 續2`)算同一個里程碑;字尾字母算不同里程碑(`R114C` ≠ `R114`);沒有 R## 前綴的提交略過。第 3 次要先在對話裡寫一句理由,經使用者同意才呼叫。

**催交報告不計次、追問新問題計一次(R207,使用者 2026-11-22「照建議」):** 因撞回合上限、沒交報告而用 SendMessage 叫醒代理「催交報告」**不算**一次;用 SendMessage「追問新問題」才算一次。根因防線:簡報寫明「第 N 回合前必須交報告」(本 session 顧問 / scout 共 4 次撞上限沒交報告;範圍縮到 ≤8 次工具呼叫的 scout 都準時交)。(R175 的「總量 / session 門檻」使用者同意不加硬門檻。)

## 5. counsel 簡報模板

簡報不超過約 150 行,證據用摘錄,不貼整檔。簡報需要的大量事實,先由 scout 整理好。依序填入:

1. **決策問題**:一句,用問句。
2. **事實與證據**:只寫可驗證的事實,每條附 路徑:行號。
3. **候選方案**:A、B(可加 C),每個寫出代價。**不寫主對話的傾向。**
4. **已排除的方案與理由**。
5. **相關 R## 原文**:最多 3 條,從 CLAUDE.md 或 handoff §3 原樣複製,不改寫。
6. **希望顧問回答的問題**:最多 3 條。

不寫「我的初步結論」,避免顧問被錨定。counsel 的輸出格式已寫在它的 agent 檔裡(最強反例、風險、建議、信心、會改變結論的證據、需拍板的點)。

## 6. 省 Opus 的上下文(原則 4)

- counsel 只吃簡報(§5),不讓 Opus 自己讀大量文本。
- 不開 `/advisor`:伺服器端顧問每次讀整段主對話(實測:輸入就是整段 transcript),成本隨對話增長;Opus 5.5 的建議對 client 加密,無法稽核。
- 主對話只在需要和使用者多輪討論設計時才切到 Opus,最好在新 session 或 `/compact` 之後;定案就切回 Sonnet。切換當下,Opus 要以自己的價格把整段對話重新寫入快取,之後每輪也重讀整段對話。
- 不需要 Opus 的任務(§4「不找 Opus」清單)一律留在 Sonnet。
- 實測一次實質審查(hook 設計,簡報 63 行):Opus 6 輪、輸入(含快取)約 9.3 萬、輸出約 8.8 千 token。counsel 會用 Read 驗證簡報,並逐輪重讀上下文,所以簡報小不等於總量小。要壓低:簡報附足證據、註明哪些事實已驗證不必再讀,並可調低 counsel.md 的 `effort` 或 `maxTurns`。

## 7. 每輪代理檢查

有實作的輪次(改過檔、讀過 5 個以上的檔,或派過代理),回覆結尾寫一行:

`代理檢查|Opus:無(O1–O5 皆否)|Haiku:讀而未改 3 檔約 600 行 → 自己讀|counsel 0/2`

- 問答輪不檢查(例外:自讀大文本約 150 字以上的輪次也算實作輪,見 §13)。
- Opus 欄:列出符合的 O 條件,或「無」。
- Haiku 欄:本輪讀而未改的檔數與行數、派了幾次 scout;超過 H1 門檻卻自己讀的,寫出理由。
- counsel 欄:本里程碑已派次數 / 上限 2。
- 大文本自讀欄(R175):本輪主對話自讀過大文本(§3 硬規則;H3「即將編輯的那一段」除外)時,行內另加 `|大文本自讀:N 節(列出節名與理由)`,放在 Haiku 欄與 counsel 欄之間;也可以另起一行寫 `大文本自讀:N 節(…)`(hook 的補欄提示用這個形式)。只在正文別處提到這個詞不算。沒有自讀就不用寫。hook 實測自讀約 150 字以上時,缺這一欄會被提醒(§13)。
- 數字由 hook 實測(R172,見 §13):實作輪缺這一行時,Stop hook 回報改檔數、讀而未改的檔數與行數、本輪派代理次數、counsel 次數(R175 起加本輪自讀大文本的字數),主對話同輪補上(每輪最多一次)。O1–O5 的判斷仍由主對話寫。
- counsel 欄 hook 給兩個數字:以 R## 界定的本里程碑累計,以及自最近提交後的累計。新里程碑尚未提交時以後者為準;延續舊里程碑時以前者為準。

## 8. 子代理與 git 紅線

- 子代理不得在共享工作樹執行會改 git 狀態的指令:`git stash`、`checkout`、`restore`、`reset --hard`、`clean`。R45 就是審查代理在共享工作樹 stash,險些把資料檔回退後提交。
- 需要隔離時(byte-identical 比對、會寫檔的驗證),用 worktree:`EnterWorktree` 或 `isolation: worktree`。
- scout 與 counsel 唯讀、沒有 Bash,本條對它們天然成立。本條主要約束其他子代理。

## 9. 對抗審查(CLAUDE.md 開發流程 4e)

- **預設**:走 `/adversarial-review`(R246)。兩支腳本先做機械的部分,再派一位 `reviewer`(Sonnet,隔離 worktree),回報逐條重現後才修。審查不降成 Haiku。
- **為什麼要先跑腳本(2026-12-24 量過以前 15 次審查、84 條發現)**:每次 6–55 分鐘(中位數 20),跑指令平均只佔兩成,前 25 步幾乎都在讀檔找路;沒有一條發現來自重跑既有測試或模擬;約六分之一是測試缺口,逐行改壞就找得到。
- **改動要先推送**:隔離 worktree 預設從遠端的 main 開,沒推送的改動審查員看不到,而且不會報錯。
- **多維 fan-out**(Workflow)只在使用者明說「用 workflow / fan out」或開啟 ultracode 時才跑。Workflow 工具的規定是須使用者明確同意。
- **Workflow 內 agent 指定模型**:偵察用 Haiku,審查與驗證用 Sonnet。語法以 workflow-authoring skill 為準,實作前先查,不照記憶寫。

## 10. 量測與回報

- 每里程碑在 handoff §4 記一行:本輪 scout 次數、counsel 次數、審查模式(單一或 fan-out)。
- 子代理成本以 token 計(各模型的 input、output、cache),不以美元。美元數字是牌價換算,不是帳單。
- 背景啟動(`status: async_launched`)的子代理,PostToolUse 只回 `resolvedModel`,不回 token 數。要量 token,看 `claude -p --output-format json` 的 `modelUsage`。
- 帳本(R172,§13):`.claude/ledger/ops.jsonl` 記 Read/Edit/Write/Agent 呼叫(含子代理內的,以 `agent_type` 區分)。R175 起另記主對話 Bash/Grep 輸出的中文長行字數(只記數字與旗標,不記指令與輸出;子代理的 Bash/Grep 不記)。看摘要:`python3 .claude/hooks/ops_ledger.py status`。同上條,`claude -p` / `--agent` 獨立 process 不在內。
- Agent map 只列本 session 以 Agent 工具派出的子代理。`claude -p` 與 `claude --agent` 是獨立 process,不會出現在 map 裡;它們的用量以輸出 JSON 的 `modelUsage` 為準,並記入 handoff §4 的使用紀錄。

## 11. 變更本指南

- 換模型:改 `.claude/agents/*.md` 的 `model` 行,跑 `tests/test_agents.py` 與 §12 的現場驗證。
- 改分工、O1–O5 或 H1–H3:同步 CLAUDE.md「協作分工」段與 handoff R171。改重型代理的派工規則(§14):同步 handoff R192。
- 改 `.claude/hooks/ops_ledger.py`:跑 `python3 tests/test_ops_hook.py`(含 §13 接線 JSON 的驗證)。改接線(settings*.json 的 hooks 區塊)屬 O5。
- 接線 JSON 的唯一來源是腳本內的 `WIRING`(`ops_ledger.py wiring` 印出);§13 的 JSON 區塊須與它一致,測試鎖死。改 matcher 或事件時只改 `WIRING`,再重貼 §13。

## 12. 現場驗證(改 agent 檔後)

在專案目錄執行 `claude -p`,請主對話委派對應子代理,再檢查輸出 JSON 的 `modelUsage`:

- scout:應出現 `claude-haiku-5-5`,且 input(含 cache)遠小於主對話載入 CLAUDE.md 的量,證明 `omitClaudeMd` 生效。
- counsel:應出現 `claude-opus-5-5`。

這會花少量額度。先取得使用者同意,並設 `--max-budget-usd` 上限。

- 指令尾端加 `< /dev/null`,避免 CLI 等 3 秒 stdin。
- 在本 repo 用 `-p` 時,CLI 會因工作區未受信任而忽略 `.claude/settings.json` 的 `permissions.allow`。這不影響子代理載入。
- 互動 session 中途新增或修改的 agent 檔不會被載入。實測:同一 session 內呼叫新建的 counsel,回 `Agent type 'counsel' not found`〔2026-12-24 重測(VS Code、Claude Code 2.1.357):新建的 design-reviewer 在**同一輪**裡仍回 not found,但那一輪結束後就出現在可用清單,不必重開 session;skill 檔在同一輪內就會載入。以下「要重開 session」是舊版的實測〕。要重開 session 才會載入;`claude -p` 與 `claude --agent <名稱>` 每次都是新 process,馬上可用。
- 在 session 重開前要找 counsel:`claude --agent counsel -p "<簡報>" --max-budget-usd N --output-format json --no-session-persistence < /dev/null`。主執行緒直接以 counsel 的模型、工具與本文執行,不經 Sonnet 轉述;但這是獨立 process,不在 Agent map(見 §10)。

## 13. hook 帳本與「代理檢查」補數字(R172)

PostToolUse 記帳,Stop 補「代理檢查」的實測數字。R175 起另偵測主對話自讀大文本(見「大文本自讀偵測」);R192 起在派重型代理「之前」用 PreToolUse 問使用者(見「重型代理派工閘」,規則本體在 §14)。腳本 `.claude/hooks/ops_ledger.py`(只用 stdlib),測試 `tests/test_ops_hook.py`。

### 運作

| 事件 | 子命令 | 做什麼 |
|---|---|---|
| PreToolUse(`Agent\|Task`) | `pre` | R192:主對話派重型代理前,指定 Fable/Opus 或本輪第 2 個起 → 回 `permissionDecision: "ask"` 請使用者確認;重型派工記一筆 `PreAgent`(不存 prompt)。見「重型代理派工閘」 |
| PostToolUse(`Read\|Edit\|Write\|Agent\|Bash\|Grep`) | `post` | 記一筆:路徑、Read 的 `numLines`、Agent 的 `subagent_type`、`model` 覆寫、解析後模型與派工標籤(`description` 前 60 字);不存檔案內容與 prompt。R175 加:Bash/Grep 輸出含中文長行時記字數,Read 大文本記中文長行字數,Edit/Write 的 repo 外腳本檔提到大文本時記檔名清單 |
| PostToolUseFailure(`Bash`) | `post` | 失敗的 Bash(exit code 非 0)不走 PostToolUse,走這個事件,輸出在 payload 的 `error`;同一個子命令處理 |
| UserPromptSubmit | `prompt` | 記「新一輪開始」標記 |
| Stop | `stop` | 實作輪缺「代理檢查」行 → 回 `decision: block` 加實測數字,模型同輪補一行;自讀大文本達門檻時,該行須含「大文本自讀」欄 |

- **主對話與子代理**:子代理內的呼叫也會觸發同一組 hook,`agent_type` 非空(2026-11 實測)。帳本兩者都記,統計只取 `agent_type` 為空的記錄,子代理的讀量不會算到主對話頭上。
- **實作輪**(對應 §7):本輪主對話改過 repo 內的檔(`Edit`/`Write`;記憶檔、暫存檔不算),或讀過 ≥5 個不同檔,或派過代理;自讀大文本約 150 字以上也算。問答輪不提醒。
- **一輪**:同 session、最後一個 UserPromptSubmit 標記之後;兩邊都有 `prompt_id` 時須相同。
- **同輪最多提醒一次**:`stop_hook_active` 為真就放行,並在帳本記 `Reminded`;同輪已有 `Reminded` 也放行。模型已寫「代理檢查」行(行首,容許 markdown 前綴)就不提醒。
- **看不到最後訊息就放行**:Stop payload 沒有字串型的 `last_assistant_message` 時,hook 無從判斷模型是否已寫那行,一律放行(StopCheck 記 `skip_no_msg`),`status` 會警告。後備方案是讀 `transcript_path`,試跑確認需要再做。
- **H1 讀量只算 Read**(R172 使用者拍板):「讀而未改」的檔數與行數只取 Read 的 `numLines`,Bash、Grep 的輸出不併進這組數字;`sed -i` 與 Bash 內的改檔量不到。R175(使用者拍板 A)另開「大文本自讀」偵測,針對 §3 硬規則,不改 H1 的算法,見下節。
- **counsel 計數**:`Agent` 的 `subagent_type=counsel`,或實際用到 Opus 者(解析後模型優先;同步回應沒帶時看派工的 `model` 覆寫,`fork` 忽略覆寫);以 `tool_use_id` 去重。里程碑是提交訊息開頭的 R##(§4);時間取 `main` 上的 author date(rebase、amend 不改它),沒有 `main` 就退 HEAD;沒有 git 歷史就從帳本頭算。
- **內部錯誤**:一律 exit 0、不阻擋。寫帳本 `Error` 記錄,每個 session 只通知一次(PostToolUse、PostToolUseFailure、UserPromptSubmit 走 `additionalContext` 加 `systemMessage`,`hookEventName` 與觸發事件一致;Stop 只走 `systemMessage`,不續跑)。不設 `onFailure: block`。
- **啟動失敗**:接線命令尾端是 `|| exit 1`。`python3` 找不到腳本時 exit code 是 2,而 Stop hook 的 exit 2 會擋下結束並把 stderr 餵給模型;腳本被刪、或切到沒有它的分支而 settings 還在時,可能無限續跑。降成 exit 1 就是看得見、不擋人。
- **帳本**:預設 `<repo>/.claude/ledger/ops.jsonl`(gitignore,權限 0600)。只在 `\n` 斷行(U+2028 等不當換行);檔尾被截斷時,下次寫入先補換行,殘行只害到自己;`path`、`tuid` 型別不對的記錄當缺值。環境變數 `SLG_OPS_LEDGER` 可替換路徑,測試一律用它,不碰真帳本。`python3 .claude/hooks/ops_ledger.py status` 印摘要,`/sync` 會跑它:最後一筆的時間要接近本 session 最近一次讀寫,很舊或是空的,就是 hook 沒載入。

### 大文本自讀偵測(R175)

§3 的硬規則(主對話不印大文本內文)光寫在文件裡擋不住。hook 事後量出「印進主對話的大文本中文長行有多少字」,跨過門檻就當場提醒。

- **訊號**:輸出中「長度 > 40 字、且含中文的行」所含的中文字數(下稱 prose)。ASCII 計數、ID 與行號清單、≤40 字的定位片段都不算,對應硬規則允許的輸出。
- **記誰**:主對話的 Bash(成功走 PostToolUse,失敗走 PostToolUseFailure)、Grep、Read。子代理(`agent_type` 非空)的 Bash/Grep 不記不提醒,scout 讀大文本是本職。Bash/Grep 輸出的 prose < 40 就不寫帳本:一般 Bash(測試、git、計數)只付一次 hook 啟動成本(2026-11 實測約 24 ms),不碰帳本。
- **計入條件(gate)**:指令或路徑提到大文本檔名(`handoff.md`、`BESTIARY.md`、`bestiary.json`、`quests.json`、`events.json`、`npcs.json`、`mastery.json`)或 `tesrpg/data` → 計入。引用了本 session 寫過、且內容提到大文本檔名的 repo 外腳本檔(整條路徑,或 ≥6 字的檔名)也計入,這堵「把讀檔寫成腳本再跑」的繞法;repo 內的檔不 taint,因為它們本來就會提到這些檔名。兩者皆否、卻印出中文長行,只當「盲點提示」:`status` 顯示;自讀達門檻的 Stop 提醒在盲點累計 ≥600 字時也附一句。不計入、不當場提醒。
- **grep 逐行歸屬**:grep 家族(`grep`/`egrep`/`fgrep`/`rg`/`ag`/`git grep`,前面可有 `cd x &&`、環境變數)與 Grep 工具的輸出,逐行看行首的 `路徑:行號:` 前綴:前綴指向大文本的行才計;指向別的檔的行不計(多檔 grep 的其他檔、搜原始碼裡誰提到 `quests.json` 的輸出都不算誤報)。反過來,`grep -rn X .` 命中大文本的行,即使指令沒寫檔名也算(並帶出命中的檔名)。單檔 grep 沒有檔名前綴(只有行號),整行照計;非 grep 指令不做歸屬。
- **豁免**:git 的非讀內文子命令(`log`/`status`/`add`/`commit`/`push`/`rev-list`/`branch`/`ls-files`/`check-ignore`,以及帶 `--stat`/`--numstat`/`--name-only`/`--name-status`/`--shortstat` 的 `diff`/`show`)。前綴 `cd x &&`、`cd x;`、`VAR=val`、`env`、路徑式 `/usr/bin/git`、全域選項 `-C`/`-c`/`--git-dir`/`--work-tree` 都認得。`log`/`diff`/`show` 一帶 `-p`/`-u`/`-c`/`--cc`/`-U<n>`/`--unified`/`-L`/`--binary`/`--patch`/`--patch-with-stat`/`--patch-with-raw`/`--word-diff` 就會印出內文,不豁免;`git show <rev>:<path>` 印的是檔案本體,也不豁免。旗標清單永遠不完整,所以輸出實際含 `diff --git` 或 `@@` 標頭時,豁免作廢、照計。同一輪 Edit/Write 同一檔的 Read 是 H3「即將編輯的那一段」,Stop 另列為「編輯前自讀」、不計入;Bash 的 `cat`/`sed` 享有不到這個豁免。
- **提醒**:本輪 Bash/Grep 的累計 prose 跨過 150(WARN)→ `additionalContext` 給模型(改派 scout、勿再自己印);跨過 600(ALARM)→ 另加 `systemMessage` 給使用者。兩個門檻各自每輪最多一次(帳本 `BDWarn`):平行的工具呼叫是獨立行程,可能同時跨過門檻,所以追加後重讀帳本,每級只有順序最早那筆 `BDWarn` 的主人輸出(帳本裡可能留有重複的記錄,`status` 的「當場提醒」次數會略多)。Read 只在 Stop 時併入計算,Read 本身不當場提醒。
- **Stop**:本輪自讀 prose(Bash/Grep + Read,扣除豁免)≥150 就算實作輪(問答輪也一樣),「代理檢查」行內須含「大文本自讀」,或另起一行以「大文本自讀」開頭;正文別處提到這個詞不算。行存在但缺欄時,只要求補這一欄。缺行與缺欄共用同一個 `Reminded` 預算(同輪最多擋一次)。提醒文字另附本 session 累計字數,只供參考、不設 session 門檻:每輪都低於 150 字的小讀(滴漏)不會被擋。
- **關閉**:環境變數 `SLG_OPS_BIGDOC` 設成 `off`、`0`、`false` 或 `no`(不分大小寫):不當場提醒、Stop 不納入;仍記帳,`status` 標明已停用。測試不受這個變數影響(`_mod()` 會清掉它)。
- **隱私**:帳本只存 `via`、`gate`、prose、bytes、檔名清單與旗標,不存指令與輸出文字(測試鎖死)。
- **實測依據**(2026-11、Claude Code 2.1.319、`claude -p` 試驗;版本升級後重驗):Bash 的 `tool_response` 有 `stdout`/`stderr`;輸出超過 3 萬字時 stdout 被截斷,另有 `persistedOutputSize`(實際位元組數),hook 以它為大小;失敗的 Bash 走 PostToolUseFailure,`error` 欄含 exit code 與先印出的輸出;`additionalContext` 須放在 `hookSpecificOutput` 內模型才看得到,`systemMessage` 給使用者看。Grep 的 payload 形狀依文件與合成測試,本機沒有 Grep 工具,未在真 session 實測。最終腳本另用 `claude -p`(Haiku)端到端跑過兩次:Bash 成功與失敗兩條路徑都記帳,WARN、ALARM 各觸發一次,模型看得到 `additionalContext`,`systemMessage` 顯示給使用者;Stop 回 `decision: block`(exit 0、outcome success)後,模型補上含「大文本自讀」欄的行。CLI 把這種 block 標成「Stop hook error occurred」,只是顯示用語。互動 session(VS Code)的表現尚未驗,同下面試跑項 (c)。
- **已知盲點**:heredoc 臨時建立再執行的腳本(內容不經 Write/Edit,不 taint);`git add … && python …` 這類以 git 開頭的複合指令整條被豁免;輸出先導向檔案、再用路徑不含大文本檔名的 Read 讀(算不到);背景 Bash 的 `BashOutput`/`TaskOutput`、MCP 檔案讀取工具不在 matcher;單檔 grep 一個非大文本檔、搜尋樣式卻含大文本檔名時仍整條計入。指標只計「>40 字的中文長行」,所以用 `fold`/`cut` 切成 ≤40 字短行、每輪都低於 150 字的滴漏式小讀、`json.dumps` 預設把中文轉成 `\uXXXX` 的輸出,hook 都量不到,這幾種一樣違反 H2。盲點提示是補充訊號,不保證抓得到。
- **已知誤報來源**:指令字串(含 heredoc 腳本的內文)只要提到大文本檔名,輸出的中文長行就整條計入,hook 分不出那是大文本內文還是你自己印的標籤。2026-11 在 R175 實測:同一輪 83 次 Bash/Read/Grep 裡,有 4 次(各 74–102 字)是我自己驗證腳本的中文標籤輸出或測試程式碼,逐一查證都不是大文本內文。緩解:驗證腳本的輸出每行 ≤40 字(或用 ASCII),就不會被計入;被誤報時在「代理檢查」行寫「大文本自讀:0 節(誤報:…)」。誤報太吵就調高 `BIGDOC_WARN`/`BIGDOC_ALARM` 或關掉開關。

### 重型代理派工閘(R192)

軟規則(記憶、本指南)擋不住「派工當下沒想到要問」,所以在派出**之前**放一道閘,把決定權交還使用者。規則本體與自檢清單見 §14。

- **事件**:PreToolUse(`Agent|Task`)→ `pre`。只管主對話(`agent_type` 為空);子代理內的呼叫不管。
- **重型的定義**:派工時指定的模型含 `fable` 或 `opus`(`fork` 忽略 `model` 覆寫,不算);或 `isolation` 為 `worktree`、`remote`。`scout`、`counsel` 豁免(各有 §3 的並行 ≤3、§4 的每里程碑 2 次)。輕型派工不入帳、不出聲,只付一次 hook 啟動成本。
- **何時問**:① 指定重型模型 → 第 1 個就問;② 其他重型(例:只有 worktree)→ 本輪第 2 個起問,所以單一 worktree 審查代理(CLAUDE.md 開發流程 4e)照放行。問的方式是回 `permissionDecision: "ask"` 加理由,由使用者決定;**絕不回 deny**——這是 R172「hook 永不阻擋」唯一的例外,而且只是「詢問」不是「拒絕」。
- **計數**:先記一筆 `PreAgent`(只存 `st`、`model`、`why`、`desc` 前 60 字、`tuid`,不存 prompt),再讀帳本數本輪不同 `tuid` 的 `PreAgent`(同 `tuid` 只算一次,hook 重跑不重複計)。平行派工是獨立行程:先記後數,所以同一批裡最後記完的那個一定看得到全部,最早的那個可能放行。
- **fail-open**:內部錯誤只走 `systemMessage`,不問、不擋(與其他事件一致);帳本寫不了時,「指定重型模型就問」不受影響(不依賴帳本),只有「本輪第 2 個起」這條數不到。
- **關閉**:環境變數 `SLG_OPS_GATE` 設成 `off`、`0`、`false` 或 `no`(不分大小寫):不問,仍記 `PreAgent`。測試不受這個變數影響(`_mod()`、`_run()` 會清掉它)。
- **實測依據**(2026-11-19、Claude Code 2.1.327、隔離暫存專案〔獨立 settings 與帳本〕、`claude -p --model haiku`):讓模型派一個指定 `model: fable` 的 Agent → PreToolUse 觸發 `pre`、`ask` JSON 被接受、理由文字傳回模型、帳本有 `PreAgent`、**沒有** PostToolUse 的 Agent 記錄(代理沒被啟動,沒花到 Fable)。`-p` 沒有人可問,`ask` 等同未獲批准。
- **試跑要確認(尚未驗)**:(e) `ask` 在**互動 session**(VS Code)與 **auto 模式**下是否真的跳出給使用者——auto 模式若由分類器代為決定,這道閘形同虛設;若確認如此,退路是改走 `additionalContext` 提醒或「deny 加使用者同意旗標」,須另開里程碑。(f) 同一則訊息平行派出的多個 Agent,PreToolUse 是否各自獨立觸發(程式已假設會、並以先記後數兜底)。(g) hook 與 settings 的變動要重啟 session 才載入。
- **已知缺口(2026-11-19 counsel 審查指出,屬實)**:① 派工時**不指定 `model`**、而主對話本身跑在 Fable/Opus → 代理沿用重型模型,閘看不到(只剩 `isolation` 那條,且要同輪第 2 個才問)。目前主對話跑 Sonnet,此條不成立;換主模型時要重審。是否把「省略 model + 重型主模型」也算重型,待使用者定(須先查 hook payload 帶不帶得到主模型)。② 閘擋的是「派工參數」不是「成本本身」:被問後若模型改掉 `model`/`isolation` 再派,閘不再出聲;只靠 §14 自檢與使用者看得到的派工內容把關。〔R244:design-reviewer 的模型同樣寫在代理定義裡,派工參數沒有 `model`,所以閘不會問 —— 這是使用者同意過的例外,次數只靠 `/design-node` 的文字約束,帳本的 `Agent` 記錄可查〕③ `SendMessage` 續用既有重型代理不在 matcher(與 counsel 的缺口同源,見「已知限制」);其他可能派代理的工具名也不在。④ 「本輪」以使用者每次發話切:跨輪逐一派單一 worktree 代理永遠不會被問(單一審查代理放行的取捨);被使用者拒絕的派工已記 `PreAgent`,同輪重試會多算一次。⑤ hook 逾時或讀帳本失敗一律 fail-open 且無聲。

### 等待與狀態檢查的 pgrep -f 自我比對提醒(R234 W1)

**事故**(2026-11-30,R232 / R233):`until ! pgrep -f "腳本名"; do sleep 5; done` 永不結束 —— `pgrep -f` 比對**完整命令列**,而執行這條指令的 shell 的命令列就含這串字,所以永遠比對到自己:背景等待任務掛了 132 分鐘、狀態檢查永遠回「還在跑」。同一個錯在一個 session 內犯了 7 次(3 個等待迴圈 + 4 次診斷 / 狀態檢查);失敗**靜默**(沒輸出、沒錯誤,「沒收到完成通知」與「還沒跑完」看起來一樣),使用者從畫面抓到。軟規則(記憶 `background-waiters-never-pgrep-f`)擋不住,所以在指令跑完的當下提醒。

**行為**(`handle_post` 的 Bash 分支,`waitlint_text`):
- 只認「指令位置」且在引號外的 `pgrep` / `pkill` 帶 `-f`(`-af` `-lf` `--full` 等);echo 字串、heredoc 本體、grep 的引數裡提到它不算。
- **自我比對**:pattern 當 regex 吃得到**整條指令文字** → 警語「會比對到指令自己」(`pkill -f` 另註「會殺掉自己的 shell」)。`[x]` 技巧(`"[s]im_x"`)與括號交替(`sim_(a|b)\.py`)本身不比對自己,不警告。
- **迴圈**:沒有自我比對但出現在 `until` / `while` 迴圈裡(依名稱等待本身就脆弱)→ 較輕的警語。
- 警語附替代做法:`wait $pid` / `kill -0 PID` / 等 log 結尾標記,並包 `timeout`(Bash 工具的 timeout 參數對背景任務不保證生效);與 H2 同時成立時兩段 `additionalContext` 串接。
- 只提醒給模型(`additionalContext`),**不阻擋**、不發 `systemMessage`、**不入帳**(不存指令文字);lint 內部例外一律吞掉,不影響 H2。PostToolUseFailure(Bash 非零 exit)同樣提醒;**子代理**的 Bash 不提醒(同 H2,agent_type 非空)。
- 關閉:`SLG_OPS_WAITLINT=off`(也認 `0` / `false` / `no`)。不需改接線(PostToolUse 的 Bash matcher 本來就含 `post`)。

**已知缺口**:`ps | grep 名稱` 的自我比對(grep 自己的命令列含名稱)不在偵測範圍;pattern 來自變數展開(`"$name"`)讀不出內容 → 只在迴圈裡才提醒;引號不成對或極端的 shell 語法解析失敗 → 不猜、不提醒;heredoc 本體被當資料剔除(把腳本寫進 heredoc 再執行的情形看不到);假設執行指令的 shell 命令列含整條指令文字(本環境實測如此)。

### 接線(試跑放 `.claude/settings.local.json`,已 gitignore)

接線 JSON 的唯一來源是腳本內的 `WIRING`。`python3 .claude/hooks/ops_ledger.py wiring` 把它印到 stdout,不寫任何檔;`… wiring > .claude/settings.local.json` 會整檔覆寫,檔內已有其他設定就手動合併。下列區塊須與 `WIRING` 一致(測試鎖死)。

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Agent|Task",
        "hooks": [
          {
            "type": "command",
            "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/ops_ledger.py\" pre || exit 1",
            "timeout": 10
          }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Read|Edit|Write|Agent|Bash|Grep",
        "hooks": [
          {
            "type": "command",
            "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/ops_ledger.py\" post || exit 1",
            "timeout": 10
          }
        ]
      }
    ],
    "PostToolUseFailure": [
      {
        "matcher": "Bash",
        "hooks": [
          {
            "type": "command",
            "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/ops_ledger.py\" post || exit 1",
            "timeout": 10
          }
        ]
      }
    ],
    "UserPromptSubmit": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/ops_ledger.py\" prompt || exit 1",
            "timeout": 10
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/ops_ledger.py\" stop || exit 1",
            "timeout": 10
          }
        ]
      }
    ]
  },
  "permissions": {
    "allow": [
      "Bash(python3 .claude/hooks/ops_ledger.py status)"
    ]
  }
}
```

區塊內的 `permissions.allow` 讓 `/sync` 與日常免詢問地看 `status`。

### 試跑,再升格到 settings.json

- 試跑期放 `settings.local.json`,只影響本機。每個實作輪檢查:StopCheck 的數字和你的印象一致(改檔數、讀而未改行數、counsel 次數)、`Error` 為 0、提醒確實只補一次。
- 試跑要順手確認的未驗證項:(a) `prompt_id` 跨輪、`/compact` 後是否改變;(b) Stop 事件的 payload 有沒有 `prompt_id` 和 `last_assistant_message`(StopCheck 已記 `keys`、`has_msg`;沒有後者時提醒整套停用,`status` 會警告);(c) `decision: block` 在互動 session(VS Code)的實際表現(`claude -p` 已驗:模型照補);(d) R175 的門檻 150/600 在真 session 的誤報率:試跑時看 `status` 的「大文本自讀」一行與 `BDWarn` 次數,太吵就調 `BIGDOC_WARN`/`BIGDOC_ALARM`,或設 `SLG_OPS_BIGDOC=off`。
- 數字正確後,把同一份 JSON 搬進 `.claude/settings.json`(O5:全域機制,影響所有後續 session),並補一條測試,斷言 settings.json 的接線與本節 JSON 一致。

### 已知限制

- H1 的讀量只算 Read;`sed -i` 改檔量不到。Bash、Grep 只偵測「印大文本內文」(見「大文本自讀偵測」),不併進讀量。
- `claude -p`、`claude --agent counsel` 是獨立 process,不經 Agent 工具,不在帳本(§10)。新 session 載入 agent 檔後,走 Agent 工具即可。
- 帳本只讀尾端 4 MB。
- `SendMessage` 續用既有 counsel 子代理(又一輪 Opus)不入帳:matcher 不含它。計次規則見上「催交報告不計次、追問新問題計一次(R207)」。
- 兩個同時的 Stop 行程(check-then-act 無鎖)只有在重複接線時才會雙雙提醒;第二次 Stop 有 `stop_hook_active`,不成迴圈。
- repo 外的改檔(含 `~/.claude/settings.json`)不算實作輪。
- R192 已把 PreToolUse + `ask` 用在「重型代理派工閘」(見該節);auto 模式下 `ask` 的實際行為仍待驗(見該節 (e))。

## 14. 重型代理派工前自檢(R192)

**起因**:R191 設計階段,主對話一次派 3 個 Fable + worktree 設計代理——方案軸是我自己預設的(沒讓使用者或代理自提)、共用的量測工具被三個代理各重建一次、先花最貴的原型而非紙面方案、事前沒告知使用者成本。既有規則只管 scout(並行 ≤3,§3)與 counsel(§4),重型代理沒人管;「不替使用者預設方向」只存在記憶裡,派工當下沒有東西提醒。

**重型代理** = 主對話派的 Agent,且指定 Fable/Opus 模型,或隔離 worktree/remote。scout、counsel 不算(各有 §3、§4 的上限)。

派任何重型代理**之前**逐題自答;任一題答不出「是」,先停手問使用者,不要派:

1. **方向誰定**:方案軸、機制家族是使用者指定,或代理自提的嗎?我預設的軸只能當「種子」,告知使用者時要明說「這是我的假設」,並允許代理回報「此軸沒有好方案」。
2. **共用基礎設施**:有幾位代理要用同一套量測工具、fixture、harness?有就先建一份(入庫,或放暫存目錄供唯讀),再並行;別讓每位各重建一次(數字也才可比)。
3. **階段**:設計類固定走「紙面方案 → 使用者刪減 → 只對選中的做原型」。沒過紙面關就開原型,等於先花掉最貴的、再讓使用者否決。
4. **同意**:已告知使用者「幾位、什麼模型、做什麼、大約多貴」,並得到同意?使用者說「做 A」只授權里程碑與流程,不等於授權同時 N 位重型代理的成本。

**單一 worktree 審查代理**(CLAUDE.md 開發流程 4e,`/adversarial-review` 派的一位 Sonnet)是既定流程,不必每次問;但多維 fan-out 仍須使用者明說(§9)。

**design-reviewer(R244)**也是既定流程:使用者 2026-12-24 選「每次固定先派一位」,同意 `/design-node` 在顧問挑過毛病之後派一位 Fable 審紙面(過去實測約 16–27 萬 tokens、8–21 分鐘)。範圍只有**每個節點的第一版紙面一次**;同一節點再出一輪、或其他用途,照上面四題先問。

hook 的派工閘(§13「重型代理派工閘」)只是最後保險:它保證使用者在派出前被問到,**不保證**我問得對——問什麼仍由上面四題決定。閘跳出來時,理由文字就是這份清單的提醒。

## 15. 獲利宣稱檢核(R229 收尾)

**起因**:R229 評估時我把「魂石填充迴圈 +64%」當漏洞報給使用者 —— 那是議價滿這個最佳情境的價差,沒算庫存上限與填充條件(實測一般議價每階都虧、賣空魂石的店每次補貨只進 0.5~3.4 顆),使用者裁示「這不是純收益」,文件與記憶為此來回改了好幾處。同一輪押貨單守衛則相反:把預期遭遇全當要打,漏算獵馬 / 隱形的規避。兩個錯方向相反、根因相同:收入宣稱沒有固定的檢核項,每次臨時決定算哪些成本。

寫進文件 / 回報 / 守衛的「迴圈 / 套利 / 有利可圖 / 漏洞」宣稱,先過四項;缺一項不得寫成結論,只能寫「待量測」:

1. **條件**:數字對應哪個情境?最佳情境(議價滿、公會頂階、惡名滿…)必須標明,不得當通例;至少再報一個一般情境。
2. **庫存上限**:商店限量供貨 —— 算「有賣的店每次補貨最多」(`sim_economy.expected_restock`),不是「無限轉」。
3. **中間動作成本**:鏈上每一步(擒魂 / 製作 / 旅行 / 等待 / 戰鬥)逐步列出點擊、法力、風險、前置條件;沒折算的要寫明「未折算,方向 = 高估 / 低估」。
4. **口徑**:收入類比較用「每點擊淨收入」對地城樂觀基準(89),不用百分比利潤率或每期利潤(R226:時間免費下每期收入會誤導);只有價格不變式(同店 / 黑市 / 跨攤位倒掛、越界)可以只看價格。

**反向同樣適用**:守衛把成本算多了(押貨單預期遭遇全當要打)也是錯 —— 先列出專案已有的、會折減該成本的東西(坐騎 `encounter_evade`、幻術隱形、吸血鬼夜視、技能、里程碑)再下結論。

**範例**:`sim_economy.py` 配方轉賣段(每期、未折算製作成本 = 高估)與第 10 段押貨單(每點擊;含遭遇規避敏感度資訊表)是兩種口徑的現成寫法。
