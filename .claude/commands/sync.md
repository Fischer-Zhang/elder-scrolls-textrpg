---
description: 換 session 前同步儀式:完整驗證 + 檢查表 + 提示更新 handoff.md
allowed-tools: Bash(bash check.sh:*), Bash(git status), Bash(git log:*), Bash(git diff:*), Bash(python3 .claude/hooks/ops_ledger.py status)
---
執行「換 session 前同步」(對應 CLAUDE.md 換 session 前檢查表):

1. 跑 `bash check.sh --smoke`(完整驗證:編譯 → 全測試 → 真瀏覽器回歸 → 條件式 sim → save/load 煙霧,煙霧只寫暫存目錄,不碰玩家存檔)。**紅燈就停下,先修再說。**
2. 跑 `git status` 與 `git log --oneline -5`,讓我看未提交的工作與近期里程碑。
2b. 跑 `python3 .claude/hooks/ops_ledger.py status`(代理使用帳本,ops.md §13)並原樣貼出。「最後一筆」的時間應接近本 session 最近一次 Read/Edit/Write/Agent;**很舊或帳本是空的 = hook 沒載入**,請明講(檢查 settings 的 hooks 區塊),別當沒事。也貼出本里程碑 counsel 次數與「內部錯誤」筆數。
3. 逐項核對換 session 檢查表,逐條標 ✅/❌:
   - 全部測試全綠
   - sim 穩(無新 `⚠`,或 `⚠` 已人眼確認屬既定強項)
   - 煙霧通過
   - 對抗審查確認的 bug 都修了
   - 回歸測試都補了
   - **handoff.md 已記本輪里程碑**
   - **本輪解決的舊待辦已回頭標註**(CLAUDE.md 開發流程第 5 階段 a:請 scout 搜 handoff / 程式註解 / 測試 docstring 裡的「待決 / 待使用者 / 未裁示 / 待另案」;本輪新增的「前瞻 / 待決」沒有進 handoff)
4. 若 handoff.md 尚未記本輪 → **草擬**一條 §1 里程碑摘要(以及任何該新增/退役的 §3 `R##` 鐵律)給我確認後再寫入。**內容需我判斷,勿擅自大改 handoff。**
5. 全部就緒(全綠 + handoff 已更新)→ 依本專案慣例(R22)**自動 `git commit` & `git push origin main`**;紅燈則停下先修,不提交。
