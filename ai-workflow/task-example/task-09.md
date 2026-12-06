# Codex task-09：LLM 穩定度
讀 docs/需求.md「穩定度」L2、L3。先在新檔 tests/test_stability.py 寫紅燈測試（假的 urlopen、假的 sleep，不連網、不真的等），再改 agent/llm.py、web/server.py。
既有測試若斷言 30 秒而與 L2 衝突，不要改它，停下來在回報寫明檔案行號。不讀 .env、不裝套件。
完成條件：`.venv/bin/python -m pytest -q` 全綠（或只剩上述衝突）。不要 commit，回報改了哪些檔與測試輸出。
