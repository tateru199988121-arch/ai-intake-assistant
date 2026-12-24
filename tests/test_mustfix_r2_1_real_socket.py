"""R2-1（第二輪複審必修）：回應送到一半停住時，總時限仍要準時。

期望值推導（K9）：問答超過 20 秒（含重試）即退回 extract。以 1 秒總時限縮小比例：
伺服器在 0.9 秒送出標頭與部分 body 後停住，總時間必須接近 1 秒（< 1.5 秒），
不得多等一個舊的 socket 逾時（修補前約 1.9 秒；60 秒逾時下就是 K9 的 38 秒）。
使用真實 socket，不 mock urlopen，才抓得到 socket 逾時固定的問題。
"""

import socket
import threading
import time

from agent.llm import OpenAIClient
from agent.qa import answer as qa_answer
from core.retrieval import Section

P05 = Section("P05", "聯徵資料限制", "聯徵資料不得送往外部雲端模型。")


def _stalling_server(first_delay: float, hold: float):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)

    def run() -> None:
        conn, _ = srv.accept()
        conn.settimeout(5)
        try:
            conn.recv(65536)
            time.sleep(first_delay)
            conn.sendall(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                b"Content-Length: 5000\r\n\r\n" + b'{"choices"'
            )
            time.sleep(hold)
        except OSError:
            pass
        finally:
            conn.close()
            srv.close()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return srv.getsockname()[1], t


def test_r2_1_body_stall_respects_total_deadline_with_real_socket():
    port, thread = _stalling_server(first_delay=0.9, hold=4.0)
    client = OpenAIClient("fake-key", "gpt-4o-mini", f"http://127.0.0.1:{port}")
    started = time.monotonic()

    result = qa_answer("聯徵資料可以送外部雲端模型嗎？", [P05], llm=client, timeout_s=1.0)
    elapsed = time.monotonic() - started

    assert elapsed < 1.5
    assert result["source"] == "extract"
    assert any("逾時" in w for w in result["warnings"])
    thread.join(timeout=6)
