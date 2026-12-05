---
description: 一鍵驗證鏈(編譯 → 全測試 → 真瀏覽器回歸 → 條件式平衡模擬);可加 --sim / --smoke
argument-hint: "[--sim] [--smoke]"
allowed-tools: Bash(bash check.sh:*)
---
跑 `bash check.sh $ARGUMENTS`(對應 CLAUDE.md「提交前檢查表」與「開發節奏」)。

- 任何步驟未過(腳本非零退出)→ 指出是哪一步(py_compile / run_all / browser_ui / sim / smoke)、貼關鍵錯誤行,然後停下等我決定,不要擅自修。
- 若出現 sim 的 `⚠` 旗標 → 指出是哪一支 sim、摘要那幾行。`sim_assassin` 的 `⚠` 可能踩到刺客平衡紅線(見 handoff §3 R07/R10/R15/R20/R21);其他守衛各守什麼,看 `check.sh` 裡該步驟的標題與那支 sim 的檔頭說明。
- 全通過 → 簡短回報「✅ check 全通過」即可。
