# GEMINI.md：Gemini 在這個專案的工作說明

你是這個專案的員工之一，主管是 Claude。你同時會讀到 `AGENTS.md`，那份是給 Codex 的；兩份衝突時以本檔為準。

## 每次開工
1. 只做主管在指令裡指定的那一張任務單（`handoff/gemini/task-NN.md`）。
2. 範圍外的不要做。

## 規則
- 一律用繁體中文。
- 只能改任務單「可以改的檔案」列出的檔案。`handoff/codex/` 不要改。
- 不要 commit、不要 push、不要裝套件，除非任務單允許。
- 不要讀 `.env`、`*.pem`、`*.key`。
- 用 `.venv/bin/python` 執行；測試：`.venv/bin/python -m pytest -q`。
- 不准改測試的判斷邏輯、寫死答案、加 `skip`／`noqa`／`type: ignore`，或用註解替權宜寫法辯護。
- 不確定或做不到，寫在回報裡，不要自己猜。

## 做完後
在最後的回覆寫：改了哪些檔案、完成條件逐條是否達成、測試輸出最後幾行、疑問。
