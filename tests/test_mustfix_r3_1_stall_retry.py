"""R3-1（第三輪必修）：第一次回應卡住時，單次上限到了就要放棄並重試。

期望值推導（需求 L2）：「請求逾時 60 秒；遇逾時，等 2 秒後重試，最多重試 2 次」。
總時限 190 秒不得讓單次等待超過 60 秒。縮小比例：單次上限 1 秒、重試間隔 0.1 秒、
總時限 3.5 秒；第一次 body 停住、第二次正常，應在約 1.1 秒成功（< 2.5 秒）且共 2 次嘗試。
使用真實 socket，不 mock urlopen。
"""

import json
import socket
import threading
import time

from agent import llm
from agent.llm import OpenAIClient

_BODY = json.dumps({"choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}]}).encode()


def _head(length: int) -> bytes:
    return (
        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
        b"Connection: close\r\nContent-Length: %d\r\n\r\n" % length
    )


def test_r3_1_first_body_stall_is_retried_within_per_request_limit(monkeypatch):
    monkeypatch.setattr(llm, "REQUEST_TIMEOUT_SECONDS", 1)
    monkeypatch.setattr(llm, "RETRY_DELAY_SECONDS", 0.1)
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)
    srv.settimeout(6)
    release = threading.Event()
    attempts: list[int] = []

    def run() -> None:
        held = []
        try:
            for n in range(2):
                conn, _ = srv.accept()
                attempts.append(n)
                held.append(conn)
                conn.settimeout(5)
                conn.recv(65536)
                if n == 0:
                    conn.sendall(_head(5000) + b'{"choices"')
                else:
                    conn.sendall(_head(len(_BODY)) + _BODY)
            release.wait(timeout=6)
        except OSError:
            pass
        finally:
            for conn in held:
                conn.close()
            srv.close()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    client = OpenAIClient("fake-key", "gpt-4o-mini", f"http://127.0.0.1:{srv.getsockname()[1]}")
    started = time.monotonic()

    try:
        content = client.complete("s", "u", timeout=3.5)
    finally:
        elapsed = time.monotonic() - started
        release.set()
        thread.join(timeout=7)

    assert content == "OK"
    assert len(attempts) == 2
    assert elapsed < 2.5
