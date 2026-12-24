"""M-2（PR #1 複審必修）：網頁單案流程要有總時限；慢速回應不得拖過 deadline。

期望值推導（從需求原文）：
- L2：逾時 60 秒、重試等 2 秒、共 3 次嘗試 → 最長 3×60+2×2=184 秒。審查建議伺服器設略高於 184 的
  總時限（190 秒），不修改 L2；Retry-After 單次最多 60 秒，兩次等待加三次嘗試不得讓整體超過 190 秒。
- K9：內規問答「含重試的總時間」超過 20 秒即退回 extract，warnings 說明逾時。
- 慢速回應（對方持續慢送資料）的 read 必須逐段檢查 deadline，不得等到讀完才發現超時。
時間用虛擬時鐘模擬（monotonic／sleep／慢速串流都推進同一個時鐘），測試不真的等待。
"""

from io import BytesIO
import json
import time
import urllib.error
import urllib.request

import pytest

from agent.llm import OpenAIClient
from agent.qa import answer as qa_answer
from agent.session import Session
from core.retrieval import Section
from web.server import AssessmentHTTPServer, AssessmentRequestHandler, ThreadingHTTPServer

TOTAL_LIMIT_S = 190.0
P05 = Section("P05", "聯徵資料限制", "聯徵資料不得送往外部雲端模型。")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(time, "monotonic", c.monotonic)
    monkeypatch.setattr(time, "sleep", c.sleep)
    return c


class MemSock:
    def __init__(self, raw: bytes) -> None:
        self.req = BytesIO(raw)
        self.resp = BytesIO()

    def makefile(self, mode, *args):
        return self.req

    def sendall(self, data: bytes) -> None:
        self.resp.write(data)


def _server(monkeypatch, llm):
    monkeypatch.setattr(ThreadingHTTPServer, "__init__", lambda *a, **k: None)
    server = AssessmentHTTPServer(("127.0.0.1", 19438), AssessmentRequestHandler, llm=llm)
    server.server_port = 19438
    server.server_name = "localhost"
    return server


def _request(server, method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else b""
    raw = (
        f"{method} {path} HTTP/1.1\r\nHost: localhost:19438\r\n"
        f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\n\r\n"
    ).encode() + data
    sock = MemSock(raw)
    AssessmentRequestHandler(sock, ("127.0.0.1", 54321), server)
    return json.loads(sock.resp.getvalue().split(b"\r\n\r\n", 1)[1])


def _always_429_retry_after_60(clock, seen_timeouts):
    """每次嘗試耗 30 秒後回 429＋Retry-After: 60：不設總時限時 3×30+2×60=210 秒 > 190。"""

    def fake_urlopen(req, *, timeout):
        seen_timeouts.append(timeout)
        clock.now += min(30.0, timeout)
        raise urllib.error.HTTPError(
            "https://llm.invalid", 429, "slow", {"Retry-After": "60"}, BytesIO(b"x")
        )

    return fake_urlopen


def test_m2_web_message_has_overall_deadline_with_real_client(monkeypatch, clock):
    seen: list[float] = []
    monkeypatch.setattr(urllib.request, "urlopen", _always_429_retry_after_60(clock, seen))
    client = OpenAIClient("fake-key", "gpt-4o-mini", "https://llm.invalid")
    server = _server(monkeypatch, client)
    server.sessions["s1"] = Session("需求", "痛點", llm=client)
    started = clock.now

    payload = _request(server, "POST", "/api/sessions/s1/message", {"text": "每月 100 件"})

    assert clock.now - started <= TOTAL_LIMIT_S
    assert payload["result"]["ok"] is False
    assert "逾時" in payload["result"]["error"]
    assert seen and all(t <= TOTAL_LIMIT_S for t in seen)


def test_m2_web_report_has_overall_deadline_with_real_client(monkeypatch, clock):
    seen: list[float] = []
    monkeypatch.setattr(urllib.request, "urlopen", _always_429_retry_after_60(clock, seen))
    client = OpenAIClient("fake-key", "gpt-4o-mini", "https://llm.invalid")
    server = _server(monkeypatch, client)
    session = Session("內部規章查詢", "翻找耗時", llm=client)
    server.sessions["s1"] = session
    started = clock.now

    report = _request(server, "GET", "/api/sessions/s1/report")

    assert clock.now - started <= TOTAL_LIMIT_S
    assert report["narrative_source"] == "template"
    assert any("逾時" in w for w in report["warnings"])


class _SlowResp:
    """對方持續慢慢送資料：每個 byte 隔 0.5 秒（虛擬時鐘）。"""

    def __init__(self, clock: Clock, payload: bytes) -> None:
        self._clock = clock
        self._buf = BytesIO(payload)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, n: int = -1) -> bytes:  # 會一路讀到湊滿或結束
        out = b""
        while True:
            chunk = self._buf.read(1)
            if not chunk:
                return out
            self._clock.now += 0.5
            out += chunk
            if 0 <= n <= len(out):
                return out

    def read1(self, n: int = -1) -> bytes:  # 有資料就返回，每次一個 byte
        chunk = self._buf.read(1)
        if chunk:
            self._clock.now += 0.5
        return chunk


def _slow_body() -> bytes:
    body = {"choices": [{"message": {"content": json.dumps({"answer": "不得。", "cited": ["P05"]})}}]}
    return json.dumps(body).encode("utf-8")


def test_m2_slow_streaming_response_respects_deadline(monkeypatch, clock):
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda req, *, timeout: _SlowResp(clock, _slow_body())
    )
    client = OpenAIClient("fake-key", "gpt-4o-mini", "https://llm.invalid")
    started = clock.now

    result = qa_answer("聯徵資料可以送外部雲端模型嗎？", [P05], llm=client, timeout_s=1.0)

    assert clock.now - started <= 1.0 + 1.0  # 最多多讀一個 chunk，不可等讀完（約 60 秒）
    assert result["source"] == "extract"
    assert any("逾時" in w for w in result["warnings"])


def test_m2_web_ask_total_limit_is_20_seconds_with_slow_stream(monkeypatch, clock):
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda req, *, timeout: _SlowResp(clock, _slow_body())
    )
    client = OpenAIClient("fake-key", "gpt-4o-mini", "https://llm.invalid")
    server = _server(monkeypatch, client)
    started = clock.now

    result = _request(server, "POST", "/api/ask", {"question": "聯徵資料可以送外部雲端模型嗎？"})

    assert clock.now - started <= 21.0
    assert result["source"] == "extract"
    assert any("逾時" in w for w in result["warnings"])


def test_m2_web_interview_150_second_limit_with_slow_stream(monkeypatch, clock):
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda req, *, timeout: _SlowResp(clock, _slow_body() * 1000)
    )
    client = OpenAIClient("fake-key", "gpt-4o-mini", "https://llm.invalid")
    server = _server(monkeypatch, client)
    started = clock.now

    result = _request(server, "POST", "/api/interview", {"transcript": "訪談內容"})

    assert clock.now - started <= 151.0
    assert result["source"] == "none"
    assert any("逾時" in w for w in result["warnings"])
