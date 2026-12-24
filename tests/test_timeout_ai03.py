"""AI-03 驗收測試：HTTP 逾時直接傳遞＋總 deadline 控制、session 逾時保護、幻覺數字退回範本。"""

from io import BytesIO
import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from agent.llm import AnthropicClient, OpenAIClient
from agent.qa import answer as qa_answer
from agent.session import Session
from core.retrieval import Section
from web.server import AssessmentHTTPServer, AssessmentRequestHandler, ThreadingHTTPServer

P05 = Section("P05", "聯徵資料限制", "聯徵資料不得送往外部雲端模型。")


class TimeoutAwareLLM:
    def __init__(self, response: str) -> None:
        self.response = response
        self.timeouts: list[float | None] = []

    def complete(self, system: str, user: str, *, timeout: float | None = None) -> str:
        self.timeouts.append(timeout)
        return self.response


class SlowLegacyLLM:
    def complete(self, system: str, user: str) -> str:
        time.sleep(1.5)
        return "{}"


def test_ai03_qa_passes_timeout_directly_without_spawning_thread(monkeypatch):
    """AI-03 可靠性原則：支援 timeout 參數的 LLM 客戶端不得建立 daemon thread 造成背景洩漏。

    期望值：qa.answer(..., timeout_s=12.5) 直接呼叫 client.complete(..., timeout=12.5)，
    且過程中不可建立任何 threading.Thread。
    """
    spawned: list[object] = []
    real_thread = threading.Thread

    def track_thread(*args, **kwargs):
        t = real_thread(*args, **kwargs)
        spawned.append(t)
        return t

    monkeypatch.setattr(threading, "Thread", track_thread)
    llm = TimeoutAwareLLM(json.dumps({"answer": "不得送外部雲端模型。", "cited": ["P05"]}))

    result = qa_answer("聯徵資料可以送外部雲端模型嗎？", [P05], llm=llm, timeout_s=12.5)
    assert result["source"] == "llm"
    assert llm.timeouts == [12.5]
    assert spawned == []


@pytest.mark.parametrize("client_cls", [OpenAIClient, AnthropicClient])
def test_ai03_http_client_enforces_overall_deadline_on_retries(monkeypatch, client_cls):
    """AI-03 可靠性原則：傳入 timeout 時須以整體 deadline 限制單次請求與重試，避免背景跑滿 184 秒。

    期望值：設定總 deadline=5.0 秒，第一次請求耗時 3.5 秒後回 503，剩餘時間 1.5 秒不足以等待
    2 秒重試間隔，應立即中止重試並拋出 TimeoutError（只呼叫一次 urlopen，且單次 timeout<=5.0）。
    """
    client = client_cls("fake-key", "fake-model", "https://llm.invalid")
    now = [100.0]
    seen_timeouts: list[float] = []
    sleeps: list[float] = []

    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    monkeypatch.setattr(time, "sleep", sleeps.append)

    def fake_urlopen(req, *, timeout):
        seen_timeouts.append(timeout)
        now[0] += 3.5
        raise urllib.error.HTTPError("https://llm.invalid", 503, "busy", {}, BytesIO(b"busy"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(TimeoutError):
        client.complete("sys", "usr", timeout=5.0)

    assert len(seen_timeouts) == 1
    assert seen_timeouts[0] <= 5.0
    assert sleeps == []


def test_ai03_session_say_supports_timeout_and_returns_error():
    """AI-03 可靠性原則：Session.say() 須支援逾時保護，逾時後快速回報 ok=False 且不改動事實。"""
    session = Session("需求", "痛點", llm=SlowLegacyLLM())
    started = time.monotonic()
    result = session.say("每月 100 件", timeout_s=0.15)
    elapsed = time.monotonic() - started

    assert elapsed < 1.0
    assert result["ok"] is False
    assert "逾時" in result["error"]


def test_ai03_session_report_supports_timeout_and_falls_back_to_template():
    """AI-03 可靠性原則：Session.report() 須支援逾時保護，逾時後退回範本摘要並附警語。"""
    session = Session("需求", "痛點", llm=SlowLegacyLLM())
    started = time.monotonic()
    report = session.report(timeout_s=0.15)
    elapsed = time.monotonic() - started

    assert elapsed < 1.0
    assert report["narrative_source"] == "template"
    assert any("逾時" in w for w in report["warnings"])


def test_ai03_report_strict_fallback_blocks_hallucinated_numbers_in_session_and_api(monkeypatch):
    """AI-03 防幻覺原則：啟用嚴格退回時，若 LLM 摘要含未允許數字（99999），應改回範本摘要且不輸出幻覺數字。"""

    class HallucinatingLLM:
        def complete(self, system: str, user: str) -> str:
            return "一、問題陳述：人工耗時。\n二、建議應用場景：可省 99999 小時。\n三、導入後流程：人工覆核。"

    session = Session("內部規章查詢", "翻找耗時", llm=HallucinatingLLM())
    session.answer("monthly_cases", 100)
    session.answer("minutes_per_case", 30)
    session.answer("expected_saving_ratio", 0.5)

    strict_report = session.report(fallback_on_unsupported_numbers=True)
    assert strict_report["narrative_source"] == "template"
    assert "99999" not in strict_report["narrative"]
    assert any("99999" in w for w in strict_report["warnings"])

    # 透過 Web API 存取 GET /api/sessions/{id}/report 亦須預設攔截幻覺摘要並退回範本
    monkeypatch.setattr(ThreadingHTTPServer, "__init__", lambda *args, **kwargs: None)
    server = AssessmentHTTPServer(("127.0.0.1", 19437), AssessmentRequestHandler, llm=None)
    server.server_port = 19437
    server.server_name = "localhost"
    server.sessions["s1"] = session

    class MemSock:
        def __init__(self, raw: bytes) -> None:
            self.req = BytesIO(raw)
            self.resp = BytesIO()

        def makefile(self, mode, *args):
            return self.req

        def sendall(self, data: bytes) -> None:
            self.resp.write(data)

    raw_req = b"GET /api/sessions/s1/report HTTP/1.1\r\nHost: localhost:19437\r\n\r\n"
    sock = MemSock(raw_req)
    AssessmentRequestHandler(sock, ("127.0.0.1", 54321), server)
    _, payload = sock.resp.getvalue().split(b"\r\n\r\n", 1)
    api_report = json.loads(payload)
    assert api_report["narrative_source"] == "template"
    assert "99999" not in api_report["narrative"]
    assert any("99999" in w for w in api_report["warnings"])
