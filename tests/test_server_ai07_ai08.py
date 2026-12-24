"""AI-07 與 AI-08 驗收測試：Web 伺服器生產強化、輸入長度限制（含 JS 對照）、結構化日誌與 do_POST 重構。"""

from io import BytesIO
import inspect
import json
import logging
from pathlib import Path
import shutil
import subprocess
import time

import pytest

from web import server as web_server
from web.server import (
    AssessmentHTTPServer,
    AssessmentRequestHandler,
    ThreadingHTTPServer,
)

ROOT = Path(__file__).resolve().parents[1]


class TrackingMemorySocket:
    def __init__(self, data: bytes) -> None:
        self.request = BytesIO(data)
        self.response = BytesIO()
        self.timeout: float | None = None

    def settimeout(self, value: float | None) -> None:
        self.timeout = value

    def makefile(self, mode, *args):
        return self.request

    def sendall(self, data: bytes) -> None:
        self.response.write(data)


@pytest.fixture
def server_client(monkeypatch):
    monkeypatch.setattr(ThreadingHTTPServer, "__init__", lambda *args, **kwargs: None)

    def make_server(**kwargs):
        srv = AssessmentHTTPServer(("127.0.0.1", 19437), AssessmentRequestHandler, **kwargs)
        srv.server_port = 19437
        srv.server_name = "localhost"
        return srv

    def send(srv, method: str, path: str, body: dict | None = None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else b""
        headers = [
            ("Host", "localhost:19437"),
        ]
        if method == "POST":
            headers.append(("Content-Type", "application/json"))
            headers.append(("Content-Length", str(len(data))))
        head = f"{method} {path} HTTP/1.1\r\n"
        head += "".join(f"{k}: {v}\r\n" for k, v in headers)
        head += "\r\n"
        sock = TrackingMemorySocket(head.encode("utf-8") + data)
        AssessmentRequestHandler(sock, ("127.0.0.1", 54321), srv)
        raw_head, raw_body = sock.response.getvalue().split(b"\r\n\r\n", 1)
        head_lines = raw_head.decode("iso-8859-1").split("\r\n")
        status = int(head_lines[0].split()[1])
        resp_headers = {}
        for line in head_lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                resp_headers[k.strip().lower()] = v.strip()
        return status, resp_headers, raw_body, sock

    return make_server, send


def test_ai07_resolve_host_port_supports_env_and_cli(monkeypatch):
    """AI-07：預設 127.0.0.1:8765；環境變數 HOST/PORT 可覆寫；CLI --host/--port 優先。"""
    monkeypatch.delenv("HOST", raising=False)
    monkeypatch.delenv("PORT", raising=False)
    assert web_server.resolve_host_port([]) == ("127.0.0.1", 8765)

    monkeypatch.setenv("HOST", "0.0.0.0")
    monkeypatch.setenv("PORT", "9000")
    assert web_server.resolve_host_port([]) == ("0.0.0.0", 9000)

    assert web_server.resolve_host_port(["--host", "127.0.0.1", "--port", "9123"]) == (
        "127.0.0.1",
        9123,
    )

    monkeypatch.setenv("PORT", "not-a-number")
    with pytest.raises(ValueError):
        web_server.resolve_host_port([])


def test_ai07_health_endpoint_returns_status_mode_and_sessions(server_client):
    """AI-07：GET /health 回傳 200，含 status=ok、mode 與目前存活 sessions 數量。"""
    make_server, send = server_client
    srv = make_server(llm=None)

    status, _, body, _ = send(srv, "GET", "/health")
    assert status == 200
    payload = json.loads(body)
    assert payload == {"status": "ok", "mode": "offline", "sessions": 0}

    status2, _, _, _ = send(srv, "POST", "/api/sessions", {"title": "需求一", "pain": "痛點一"})
    assert status2 == 200
    status3, _, body3, _ = send(srv, "GET", "/health")
    assert status3 == 200
    assert json.loads(body3)["sessions"] == 1


def test_ai07_security_headers_include_x_frame_options_and_csp(server_client):
    """AI-07 安全原則：回應標頭須含 X-Frame-Options: DENY 與嚴格 Content-Security-Policy。"""
    make_server, send = server_client
    srv = make_server(llm=None)

    status, headers, _, sock = send(srv, "GET", "/health")
    assert status == 200
    assert headers.get("x-frame-options") == "DENY"
    csp = headers.get("content-security-policy", "")
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp
    assert sock.timeout is not None and sock.timeout > 0


def test_ai07_server_explicit_concurrency_attributes():
    """AI-07：AssessmentHTTPServer 明確宣告 daemon_threads=True 與 request_queue_size>=128。"""
    assert "daemon_threads" in AssessmentHTTPServer.__dict__
    assert AssessmentHTTPServer.daemon_threads is True
    assert "request_queue_size" in AssessmentHTTPServer.__dict__
    assert AssessmentHTTPServer.request_queue_size >= 128


def test_ai07_session_lru_eviction_and_ttl_expiry_cleans_locks(server_client, monkeypatch):
    """AI-07 記憶體防洩漏原則：超出 max_sessions 時淘汰最久未使用 session 並清除鎖；超過 TTL 自動失效。"""
    make_server, send = server_client
    now = [1000.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])

    srv = make_server(llm=None, max_sessions=2, session_ttl_s=60.0)
    _, _, b1, _ = send(srv, "POST", "/api/sessions", {"title": "A", "pain": "P"})
    s1 = json.loads(b1)["id"]
    now[0] += 1.0
    _, _, b2, _ = send(srv, "POST", "/api/sessions", {"title": "B", "pain": "P"})
    s2 = json.loads(b2)["id"]
    # 存取 s1 讓 s2 變成最久未使用
    now[0] += 1.0
    assert send(srv, "GET", f"/api/sessions/{s1}/report")[0] == 200
    now[0] += 1.0
    _, _, b3, _ = send(srv, "POST", "/api/sessions", {"title": "C", "pain": "P"})
    s3 = json.loads(b3)["id"]

    assert len(srv.sessions) == 2
    assert s2 not in srv.sessions
    assert s2 not in srv.session_locks
    assert send(srv, "GET", f"/api/sessions/{s2}/report")[0] == 404
    assert send(srv, "GET", f"/api/sessions/{s1}/report")[0] == 200
    assert send(srv, "GET", f"/api/sessions/{s3}/report")[0] == 200

    # 推進超過 TTL (60s) 後全部過期清理
    now[0] += 61.0
    assert send(srv, "GET", f"/api/sessions/{s1}/report")[0] == 404
    assert len(srv.sessions) == 0
    assert len(srv.session_locks) == 0


def test_ai07_input_length_limits_for_title_pain_and_message(server_client):
    """AI-07 安全原則：title 上限 200 字、pain 上限 2000 字、message text 上限 2000 字，超限回 400 且不呼叫 LLM。"""
    make_server, send = server_client

    class CountingLLM:
        def __init__(self) -> None:
            self.calls = 0

        def complete(self, system: str, user: str) -> str:
            self.calls += 1
            return "{}"

    llm = CountingLLM()
    srv = make_server(llm=llm)

    # 邊界通過：title=200、pain=2000
    status_ok, _, body_ok, _ = send(
        srv, "POST", "/api/sessions", {"title": "標" * 200, "pain": "痛" * 2000}
    )
    assert status_ok == 200
    sid = json.loads(body_ok)["id"]

    # 超界拒絕：title=201、pain=2001
    assert send(srv, "POST", "/api/sessions", {"title": "標" * 201, "pain": "痛"})[0] == 400
    assert send(srv, "POST", "/api/sessions", {"title": "標", "pain": "痛" * 2001})[0] == 400

    # message：2000 字通過、2001 字 400 且不呼叫 LLM
    assert send(srv, "POST", f"/api/sessions/{sid}/message", {"text": "訊" * 2000})[0] == 200
    assert llm.calls == 1
    assert send(srv, "POST", f"/api/sessions/{sid}/message", {"text": "訊" * 2001})[0] == 400
    assert llm.calls == 1


def test_ai07_demo_shim_matches_python_title_and_pain_length_limits(server_client):
    """AI-07 展示版一致性：demo-shim.js 對 title(200/201) 與 pain(2000/2001) 的驗證狀態與錯誤訊息須同 server.py。"""
    make_server, send = server_client
    srv = make_server(llm=None)

    cases = [
        {"title": "標" * 200, "pain": "痛" * 2000},
        {"title": "標" * 201, "pain": "痛"},
        {"title": "標", "pain": "痛" * 2001},
    ]
    py_results = []
    for body in cases:
        status, _, raw, _ = send(srv, "POST", "/api/sessions", body)
        parsed = json.loads(raw)
        py_results.append({"status": status, "error": parsed.get("error")})

    node = shutil.which("node")
    assert node, "需要 Node.js 執行展示版對照測試"
    script = r"""
const fs = require('node:fs');
const path = require('node:path');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const {install} = require(path.join(input.demo, 'demo-shim.js'));
const fakeWindow = {
  document: null,
  fetch: async () => { throw new Error('不應呼叫原始 fetch'); },
  location: new URL('https://demo.invalid/demo/index.html'),
};
install({window: fakeWindow, data: {sections: [], interview_sample: null}});
(async () => {
  const out = [];
  for (const body of input.cases) {
    const res = await fakeWindow.fetch('/api/sessions', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body),
    });
    const parsed = await res.json();
    out.push({status: res.status, error: parsed.error ?? null});
  }
  process.stdout.write(JSON.stringify(out));
})();
"""
    completed = subprocess.run(
        [node, "-e", script],
        input=json.dumps({"demo": str(ROOT / "web/demo"), "cases": cases}, ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=15,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    js_results = json.loads(completed.stdout)
    assert [r["status"] for r in py_results] == [200, 400, 400]
    assert js_results == py_results


def test_ai08_logging_preserves_error_details_with_redaction(server_client, caplog, capsys):
    """AI-08：web/server.py 改用 logging，保留錯誤原因而非硬壓成 'HTTP error'，並脫敏路徑參數、查詢字串與個資。"""
    make_server, send = server_client
    srv = make_server(llm=None)

    with caplog.at_level(logging.INFO, logger="web.server"):
        status, _, _, _ = send(
            srv, "GET", "/api/sessions/secret-sid-123/report?token=my-secret"
        )
    assert status == 404
    err_out = capsys.readouterr().err
    combined = caplog.text + err_out
    assert "404" in combined
    assert "secret-sid-123" not in combined
    assert "my-secret" not in combined
    assert "/api/sessions/{id}/report" in combined

    # log_message 不得壓成固定 "HTTP error"，並須遮罩其中個資
    dummy_handler = object.__new__(AssessmentRequestHandler)
    with caplog.at_level(logging.WARNING, logger="web.server"):
        dummy_handler.log_message("code %d, message %s (id=%s)", 400, "Bad request", "A123456789")
    assert "Bad request" in caplog.text
    assert "A123456789" not in caplog.text
    assert "[身分證]" in caplog.text


def test_ai08_do_post_refactored_into_route_handlers_and_shared_helper():
    """AI-08：do_POST 拆分為路由分派與共用 JSON helper，主函式行數應精簡（< 50 行）。"""
    assert callable(getattr(AssessmentRequestHandler, "_read_json_or_respond", None))
    do_post_lines = len(inspect.getsource(AssessmentRequestHandler.do_POST).splitlines())
    assert do_post_lines < 50, f"do_POST 仍有 {do_post_lines} 行，尚未完成路由拆分重構"
