---
name: ai-intake
description: 操作、驗證與維護本專案的「AI 需求評估助理」（追問需求事實、以程式規則判定風險/會簽/阻擋/效益/象限並產出一頁式主管摘要，網頁下方的關鍵字檢索「內規問答」，以及新頁 /interview.html 的「訪談 → 優先順序」抽取查核與排序）。當要啟動本機網頁、調整評估規則、修改虛構內規或訪談範例、排查 LLM 或離線模式問題時使用。不要用於套用真實銀行合規政策、處理真實客戶/聯徵/營業秘密資料，或修改無關模組。
---

# AI 需求評估助理（ai-intake）

Agent 只負責追問事實、抽取文字與撰寫摘要；風險等級、會簽部門、阻擋條件、檢查清單、效益時數、優先象限與多案排序完全由可檢視的程式規則決定，缺資料就明確標示缺少項目。網頁下方另附「內規問答」（10 條虛構內規 `P01–P10`，採中文雙字詞＋BM25 關鍵字檢索，非向量檢索），首頁頁首連結另開 `/interview.html`「訪談優先排序」（貼訪談紀錄 → AI 抽痛點、場景、事實與原句 → 程式查核原句與數字 → 沿用規則評估排序、畫矩陣與產出下次訪談要問；內建人工整理範例，離線亦可檢視）。

## 前提

- Python 虛擬環境：專案根目錄已備妥 `.venv`（一律使用 `.venv/bin/python` 執行）。
- 環境變數（放在 `.env`，由 `web/server.py` 啟動時透過 `python-dotenv` 載入，以下僅列變數名，**切勿寫入或外洩金鑰**）：
  - `LLM_PROVIDER`：`openai`（預設）或 `anthropic`
  - `LLM_API_KEY`：API 金鑰
  - `LLM_MODEL`：模型名稱
  - `LLM_BASE_URL`：自訂 API 基底網址（選填；未設則用官方預設端點）
- 缺 `LLM_API_KEY` 或 `LLM_MODEL` 時，系統自動退回離線模式（`offline`，畫面標示「未使用 AI」，僅使用表單追問與範本摘要；內規問答顯示檢索到的條文原文摘錄；`/interview.html` 仍可點「看範例結果」檢視人工整理範例，點「用 AI 分析」則回報需要 AI、不以範例頂替）。

## 啟動指令

```bash
.venv/bin/python -m web.server
```

- 僅綁定本機 `http://127.0.0.1:8765`（瀏覽器開啟 `http://127.0.0.1:8765` 或 `http://localhost:8765`）。
- 內建 2 個虛構範例可一鍵帶入，支援即時評估卡與可列印的一頁式主管摘要；網頁下方為獨立「內規問答」區塊（附 3 個範例問題）；頁首「訪談優先排序」連結至 `http://127.0.0.1:8765/interview.html`（支援「看範例結果」與「用 AI 分析」）。

## 改規則的步驟

變更任何風險、會簽、阻擋（如 B1）、檢查清單（C1–C6）、效益公式或象限門檻時，嚴格依序執行：

1. **先改規格**：更新 `docs/需求.md` 中的對應欄位、規則代號與文字說明。
2. **再改測試**：在 `tests/test_rules.py`（及必要時的 `tests/test_boundaries.py`、`tests/test_session.py`）補齊或調整對應測試案例。
3. **最後改程式**：修改 `core/rules.py`（若影響追問、摘要或中文代號顯示，再同步調整 `core/models.py`、`agent/session.py`、`web/static/`）。
4. **執行驗證**：跑完整測試套件確認全數通過。

**改門檻時別漏掉畫面**：象限門檻（30 小時）在 `web/static/app.js`、`index.html`、`web/static/interview.html` 與 `web/static/interview.js`（`yFor(30)`）另有寫死的文字與分隔線，本 skill 的門檻描述也要一起改。改既有測試期望值只能用 `spec:` commit（訊息寫「依據：…」並記 `docs/糾正紀錄.md`），新值從 `docs/需求.md` 手算。

## 改內規、同義詞與驗證方法

### 改內規（`knowledge/policies.md`）
1. 每條須以 `## PXX 標題` 開頭（`core/retrieval.py` 依此分段解析），且僅限示範用虛構條文，不可放真實機構內部規範。
2. 若新增、刪除或大幅改寫條文，同步檢視 `docs/需求.md`（K1–K10）與 `tests/test_rag.py` 的評測題。

### 改同義詞（`knowledge/synonyms.md`）
1. 每行格式為 `口語詞=條文詞`（`#` 開頭為註解）；查詢前會補上條文詞並保留原詞。目前僅有 3 組：`個資=個人資料`、`部門=單位`、`徵信資料=聯徵資料`。
2. 調整後除了驗證對應口語題進入前 3 筆（K7），也要確認不相關題（K3）仍回傳空清單 `[]`，避免過度補詞把無關題撈進來。

### 驗證方法
1. 執行 `.venv/bin/python -m pytest -q`（涵蓋 `tests/test_rag.py`、`tests/test_rag_ui.py`、`tests/test_interview.py`、`tests/test_stability.py` 等全部測試）。
2. 若調整條文、同義詞或檢索權重，另以 `.venv/bin/python` 實跑 `core.retrieval.search()` 確認實際命中的條號與排序；若調整訪談範例（`knowledge/interview_sample.md`／`.json`）或查核排序邏輯（`agent/interview.py`），確認 `sample()` 回傳排序與 `docs/需求.md` T1–T9 期望值一致。
3. **畫面改動一定要瀏覽器實測，Python 測試抓不到畫面錯誤**（例如瀏覽器執行期 JS 例外、CSS `[hidden]` 顯示規則、互動狀態切換或排版跑版）：改過 `web/static/` 或 `web/server.py` 後，務必啟動 `.venv/bin/python -m web.server`，於 `http://127.0.0.1:8765` 與 `http://127.0.0.1:8765/interview.html` 開啟開發者工具 Console 實測單案評估流程、內規問答（查得到、查不到、查詢中狀態、離線／逾時退回原文）與訪談優先排序（看範例結果、逐字稿捲回頂端、矩陣紅點圖例、未落點項目、分析中提示）。

## 成功判準

```bash
.venv/bin/python -m pytest -q
```

- 上述測試全數通過（無失敗、無錯誤）。
- **畫面改動一定要瀏覽器實測，Python 測試抓不到畫面錯誤**：啟動 `.venv/bin/python -m web.server` 後，於 `http://127.0.0.1:8765` 與 `/interview.html` 確認 Console 無錯誤，且單案追問、即時評估卡、主管摘要（含阻擋時改寫導入後流程）、內規問答（查得到附出處、查不到不呼叫 LLM、離線顯示條文原文）與訪談優先排序（看範例結果標示人工整理範例、四案排序與矩陣紅點圖例、離線點用 AI 分析回報需要 AI）運作正常。

## 限制與踩過的坑

- **免費層只能用虛構資料**：免費層模型條款可能將輸入用於改進產品與人工審閱；即使送出前會經 `core/redact.py` 遮蔽台灣身分證、手機與 Email，仍嚴禁輸入真實客戶、聯徵或機密資料。
- **規則與門檻皆為示範假設**：所有風險等級（H1–H4、M1–M3）、會簽條件、B1 阻擋（聯徵＋外部雲端模型）與月省 30 小時象限門檻皆為展示假設，不是任何銀行的正式政策。
- **有 B1 阻擋時摘要不可照原方案寫**：無論 LLM 或離線範本，有阻擋時「導入後流程」必須改寫為調整後做法（例如聯徵資料不送外部模型）。
- **數字查核與格式保護**：LLM 產出的摘要不可憑空捏造數字（`core/numbers.py` 會比對事實與計算值，並排除行首條列編號與 H1/C6/B1 等代號），且提示詞要求純文字不加 Markdown 符號。
- **本機伺服器防護**：僅接受 `Host` 為 `127.0.0.1:8765` 或 `localhost:8765`（否則 403）、POST 須為 `application/json`（否則 415）、請求本體上限 100KB；session 存於記憶體，重啟即清空。
- **內規問答是關鍵字檢索、不是向量檢索**：收錄 10 條虛構內規（`P01–P10`），以中文雙字詞＋BM25 取前 3 條交給 LLM 作答並附出處，沒有語意理解，同義詞表 `knowledge/synonyms.md` 只有 3 組。查不到就說查不到且不呼叫 LLM；LLM 超過 20 秒、失敗或引用不實會改顯示條文原文；離線模式也可用。未公開題目小樣本抽查 10 題中 9 題符合（5/6 相關、4/4 無關），沒中的是「系統日誌要保存哪些欄位」（「日誌」對不到「紀錄」），屬小樣本抽查不可寫成準確率。下一步（未做）：向量檢索、擴大評測集。
- **訪談優先排序（`/interview.html`）的虛構前提與查核限制**：內建訪談（`knowledge/interview_sample.md`）是虛構的、沒有訪談過任何真人，「看範例結果」是人工整理範例而非 AI 輸出。範例排序為：1 財報登打（優先試點，50h）→ 2 公開產業新聞整理（小型快贏，10h）→ 3 初審意見起草（需調整方案，B1，36h）→ 4 內部授信規章查詢（資訊不足，補問每月件數）。2026-12-06 以真實免費 AI 跑範例一次約 17 秒、四案欄位與手算一致，另有一次超過 60 秒逾時（之後 `POST /api/interview` 總時限改 150 秒；函式預設 60 秒）；只有一份虛構訪談、一次成功，不可寫成準確率。已知限制：原句存在不代表原句足以支持判斷（尤其是非數字欄位），數字只查「有出現在原句」不查對應哪個欄位；痛點與場景文字是 AI 寫的、未查核；不能在畫面上修改欄位；排序順序是示範假設；仍需人確認。

- **靜態展示版（`site/`，給沒有環境的瀏覽者）**：`python scripts/build_site.py site` 產生；單案評估、內規問答與訪談範例在瀏覽器內以離線模式運算（沒有 AI），規則是 `web/demo/*.js` 的 JavaScript 移植，改了 `core/rules.py`、`agent/session.py`、`core/retrieval.py` 就必須同步改移植並跑 `tests/test_site.py` 的對照測試（隨機組合結果須與 Python 完全相同）。改了畫面就要重新建置並在瀏覽器實測。

## 相關檔案

- `docs/需求.md`：唯一規格來源（事實欄位、規則、保護機制、API、內規問答 K1–K10、訪談優先排序 T1–T9 與補充決定）
- `knowledge/policies.md`、`knowledge/synonyms.md`：10 條虛構內規（`P01–P10`）與 3 組同義詞對照表
- `knowledge/interview_sample.md`、`knowledge/interview_sample.json`：虛構訪談全文與人工整理之範例抽取資料
- `core/models.py`、`core/rules.py`：事實結構與評估規則引擎
- `core/retrieval.py`：內規中文雙字詞＋BM25 關鍵字檢索與同義詞擴展
- `core/redact.py`、`core/numbers.py`：送 LLM 前個資遮罩與摘要／問答數字查核
- `agent/llm.py`、`agent/session.py`、`agent/qa.py`、`agent/interview.py`：標準庫 `urllib` LLM 介面、追問狀態機、摘要產生、內規問答（含 20 秒逾時與引用驗證）與訪談抽取／原句數字查核／排序
- `web/server.py`、`web/static/`（`index.html`、`app.js`、`style.css`、`interview.html`、`interview.js`、`interview.css`）：本機伺服器與前端畫面（含 `POST /api/ask`、`POST /api/interview`、`GET /api/interview/sample` 與 `[hidden]` 規則）
- `web/demo/`、`scripts/build_site.py`：展示版的 JS 移植、fetch 代理與建置腳本（`tests/test_site.py`）
- `tests/`（`test_rules.py`、`test_guards.py`、`test_session.py`、`test_boundaries.py`、`test_hardening.py`、`test_stability.py`、`test_rag.py`、`test_rag_ui.py`、`test_interview.py`）：規則、保護、對話、穩定度、內規問答與訪談排序測試
- 畫面（2026-12-04 起）：評估卡與一頁摘要為視覺元件（結論橫幅、風險量表、優先矩陣、資料流向、工時長條、會簽流程、檢查卡片），只在 web/static/；顏色一律配圖示與文字。
- 免費層模型回應可能超過 20 秒且偶爾失敗（2026-12-04 實測），展示前先產好 PDF 備案。

- 8765 埠若已被占用，代表已有一份在跑：直接用它測，或先停掉再啟動（改過程式要重啟才生效）。
