# ADR 0002｜以 Python 對照測試驗證離線展示版

狀態：已採用

## 背景

靜態展示版須能從檔案或靜態網站開啟，並讓使用者在瀏覽器完成離線流程。正式本機服務以 Python 執行同一套規格。

## 決策

建置腳本 `scripts/build_site.py` 產生展示資料。瀏覽器以 `web/demo/` 下的 JS 實作規則、檢索與離線流程，沿用 `web/static/` 的介面。測試透過 Node.js 比對 JS 與 Python 的評估結果、知識庫資料、檢索及離線流程。

## 影響

展示版可直接放在靜態主機。Python 與 JS 各有實作，規格異動時要同步更新兩端並執行對照測試。

依據：[建置腳本](../../scripts/build_site.py)、[離線展示程式](../../web/demo/)、[對照測試](../../tests/test_site.py)。
