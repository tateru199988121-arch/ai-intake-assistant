# 評測集與自動化評測（eval/）

本目錄收錄公開可重現的評測資料集與評測腳本，涵蓋四大類情境：

- `datasets/qa_cases.json`：內規問答（相關題、同義詞題、無關拒答題、Prompt 注入對抗題）
- `datasets/interview_cases.json`：訪談抽取與原句／數字／型別查核（含 Prompt 注入對抗）
- `datasets/session_extract_cases.json`：單案自由文字抽取（含不覆寫保護、型別拒絕、個資遮罩與 Prompt 注入對抗）

## 執行方式

```bash
# 離線可重現模式（免 API key、驗證檢索與確定性護欄）
python3 eval/run_eval.py --mode mock --output-json /tmp/eval.json --output-md /tmp/eval.md

# 真實模型模式（需於環境變數設定 LLM_PROVIDER / LLM_API_KEY / LLM_MODEL）
python3 eval/run_eval.py --mode live --output-json /tmp/eval-live.json --output-md /tmp/eval-live.md
```

## 誠實聲明

- 報表套件明細中，每個案例只歸入一列。三份資料集內的注入案例集中列在 `injection_defense`，各套件列相加即為摘要的總通過數和總題數。摘要中的訪談和單案抽取通過率仍以各自的完整資料集計算。
- `--mode mock` 驗證的是程式檢索、欄位驗證、原句查核、數字查核、個資遮罩與防注入邊界的確定性表現，**不代表真實外部 LLM 的線上準確率**。
- 所有評測案例與期望值皆由 `knowledge/policies.md` 與 `docs/需求.md` 規則獨立手寫推導，不取自系統輸出。
