"""L2、L3：假 HTTP、假 sleep 與記憶體請求，不連網。"""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest

from agent.llm import AnthropicClient, OpenAIClient
from agent.session import Session
from web.server import AssessmentHTTPServer, AssessmentRequestHandler, ThreadingHTTPServer


@pytest.fixture(autouse=True)
def no_network_or_sleep(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("測試不可連網")

    monkeypatch.setattr(socket, "socket", denied)
    monkeypatch.setattr(urllib.request, "urlopen", denied)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", denied)
    sleeps = []
    monkeypatch.setattr(time, "sleep", sleeps.append)
    return sleeps


@pytest.fixture(params=[OpenAIClient, AnthropicClient])
def client(request):
    return request.param("fake-secret", "fake-model", "https://llm.invalid")


def fake_response(client, text="{}"):
    payload = (
        {"choices": [{"message": {"content": text}}]}
        if isinstance(client, OpenAIClient)
        else {"content": [{"type": "text", "text": text}]}
    )
    return BytesIO(json.dumps(payload).encode())


def failure(kind):
    detail = "fake-secret private-content"
    if isinstance(kind, int):
        return urllib.error.HTTPError("https://llm.invalid", kind, detail, {}, BytesIO(detail.encode()))
    if kind == "timeout":
        return TimeoutError(detail)
    if kind == "url-timeout":
        return urllib.error.URLError(TimeoutError(detail))
    if kind == "url-error":
        return urllib.error.URLError(detail)
    return ValueError(detail)


def test_timeout_is_sixty_seconds(monkeypatch, client, no_network_or_sleep):
    timeouts = []

    def urlopen(req, *, timeout):
        timeouts.append(timeout)
        return fake_response(client)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert client.complete("system", "private-content") == "{}"
    assert timeouts == [60]
    assert no_network_or_sleep == []


@pytest.mark.parametrize("kind", [429, 500, 502, 503, 504, "timeout", "url-timeout"])
@pytest.mark.parametrize("failures", [1, 2, 3])
def test_retry_budget(monkeypatch, client, no_network_or_sleep, caplog, capsys, kind, failures):
    calls = []

    def urlopen(req, *, timeout):
        calls.append(timeout)
        if len(calls) <= failures:
            raise failure(kind)
        return fake_response(client)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    if failures == 3:
        with pytest.raises(RuntimeError):
            client.complete("system", "private-content")
    else:
        assert client.complete("system", "private-content") == "{}"
    assert calls == [60] * min(failures + 1, 3)
    assert no_network_or_sleep == [2] * min(failures, 2)
    captured = capsys.readouterr()
    logs = caplog.text + captured.out + captured.err
    assert "fake-secret" not in logs
    assert "private-content" not in logs


@pytest.mark.parametrize("kind", [400, 401, 403, 404, 501, "url-error", "other"])
def test_other_errors_do_not_retry(monkeypatch, client, no_network_or_sleep, caplog, capsys, kind):
    calls = []

    def urlopen(req, *, timeout):
        calls.append(timeout)
        raise failure(kind)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(RuntimeError):
        client.complete("system", "user")
    assert calls == [60]
    assert no_network_or_sleep == []
    captured = capsys.readouterr()
    logs = caplog.text + captured.out + captured.err
    assert "fake-secret" not in logs
    assert "private-content" not in logs
    if kind == "url-error":
        assert "URLError" in logs


@pytest.mark.parametrize("raw", [b"not json", b"[]"])
def test_invalid_payload_does_not_retry(monkeypatch, client, no_network_or_sleep, raw):
    calls = []

    def urlopen(req, *, timeout):
        calls.append(timeout)
        return BytesIO(raw)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(RuntimeError):
        client.complete("system", "user")
    assert calls == [60]
    assert no_network_or_sleep == []


def test_exhaustion_preserves_session_fallback(monkeypatch, client, no_network_or_sleep):
    calls = []

    def urlopen(req, *, timeout):
        calls.append(timeout)
        raise failure(503)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    session = Session("需求", "痛點", llm=client)
    before = session.state()
    assert session.say("整理資料")["ok"] is False
    assert session.state() == before
    report = session.report()
    assert report["narrative_source"] == "template"
    assert report["warnings"]
    assert calls == [60] * 6
    assert no_network_or_sleep == [2] * 4


class MemorySocket:
    def __init__(self, data):
        self.request = BytesIO(data)
        self.response = BytesIO()

    def makefile(self, mode, *args):
        return self.request

    def sendall(self, data):
        self.response.write(data)


@pytest.fixture
def request_api(monkeypatch):
    monkeypatch.setattr(ThreadingHTTPServer, "__init__", lambda *args, **kwargs: None)
    server = AssessmentHTTPServer(("127.0.0.1", 19437), AssessmentRequestHandler)
    server.server_port = 19437
    server.server_name = "localhost"

    def request(method, path, body=None):
        data = json.dumps(body or {}).encode()
        head = (
            f"{method} {path} HTTP/1.1\r\nHost: localhost:19437\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\n\r\n"
        )
        sock = MemorySocket(head.encode() + data)
        AssessmentRequestHandler(sock, ("127.0.0.1", 54321), server)
        headers, payload = sock.response.getvalue().split(b"\r\n\r\n", 1)
        return int(headers.split()[1]), json.loads(payload)

    return server, request


@pytest.mark.parametrize("blocked_route", ["message", "report"])
@pytest.mark.parametrize("other_route", ["create", "answer", "report"])
def test_waiting_llm_does_not_block_other_sessions(request_api, blocked_route, other_route):
    server, request = request_api
    entered = threading.Event()
    release = threading.Event()

    class BlockingLLM:
        def complete(self, system, user):
            entered.set()
            if not release.wait(5):
                raise AssertionError("未釋放假 LLM")
            return "{}"

    server.sessions["slow"] = Session("慢需求", "痛點", llm=BlockingLLM())
    server.sessions["other"] = Session("其他需求", "痛點")
    with ThreadPoolExecutor(max_workers=2) as pool:
        slow = pool.submit(
            request, "POST" if blocked_route == "message" else "GET",
            f"/api/sessions/slow/{blocked_route}", {"text": "整理資料"},
        )
        try:
            assert entered.wait(2), "請求未進入假 LLM"
            if other_route == "create":
                args = ("POST", "/api/sessions", {"title": "新需求", "pain": "痛點"})
            elif other_route == "answer":
                args = ("POST", "/api/sessions/other/answer", {"field": "department", "value": "作業部"})
            else:
                args = ("GET", "/api/sessions/other/report")
            other = pool.submit(request, *args)
            assert other.result(timeout=1)[0] == 200
            assert not slow.done()
        finally:
            release.set()
        assert slow.result(timeout=2)[0] == 200


def test_access_log_excludes_url_content(request_api, capsys):
    _, request = request_api
    assert request("GET", "/api/sessions/private-content/report?key=fake-secret")[0] == 404
    logs = capsys.readouterr().err
    assert "404" in logs
    assert "private-content" not in logs
    assert "fake-secret" not in logs
