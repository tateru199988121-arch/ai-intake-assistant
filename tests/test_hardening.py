"""瀏覽器實測補充 N2、A7、W1、W2；不使用網路或真實 LLM。"""

from io import BytesIO
import json
import threading
from types import SimpleNamespace

import pytest

from agent.session import Session
from core.numbers import unsupported_numbers
from web.server import AssessmentRequestHandler, STATIC_DIR


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1. 說明\n2、說明\n3) 說明", []),
        ("  14. 說明\n\t25、說明\n36) 說明", []),
        ("H1 C6 B1 H12 abc123", []),
        ("1.5 倍、3 天", ["1.5", "3"]),
        ("1. H1：省 1,200.5 小時與 50%\n2、需 3 天", ["1,200.5", "50", "3"]),
        ("正文 2、說明及 3) 說明", ["2", "3"]),
        ("9、2.50、9、1,000", ["9", "2.50", "9", "1,000"]),
    ],
)
def test_n2_list_markers_and_codes(text, expected):
    """N2：只排除行首條列及英文字母緊接的代號；N1 的數值序列、天數、小數仍逐一查核。"""
    assert unsupported_numbers(text, set()) == expected


def test_n2_allowed_values_still_apply():
    """N1/N2：1,200=1200 可允許，條列2不查核，1.5與3未允許應依序列出。"""
    assert unsupported_numbers("2. 共1,200件，需1.5倍與3天，C6", {1200}) == ["1.5", "3"]


@pytest.mark.parametrize("blocked", [False, True])
def test_a7_report_prompt(blocked):
    """A7：假LLM查提示詞的純文字要求及阻擋資訊；B1由聯徵+外部模型手算成立，不比對摘要措辭。"""
    calls = []

    class FakeLLM:
        def complete(self, system, user):
            calls.append((system, json.loads(user)))
            return "問題陳述：人工處理。建議應用場景：輔助整理。導入後流程：先確認資料使用方式。"

    session = Session("虛構需求", "人工整理", llm=FakeLLM())
    session.answer("data_types", ["credit_bureau"] if blocked else ["public"])
    session.answer("external_model", True)
    session.report()
    system, payload = calls[0]
    assert "純文字" in system
    assert "Markdown" in system
    assert payload["evaluation"]["blockers"] == (["B1"] if blocked else [])
    assert "blockers" in system
    assert "導入後流程" in system and "調整" in system


class MemorySocket:
    def __init__(self, request):
        self.request = BytesIO(request)
        self.response = BytesIO()

    def makefile(self, mode, *args):
        return self.request

    def sendall(self, data):
        self.response.write(data)


@pytest.fixture
def http_request():
    server = SimpleNamespace(
        server_name="localhost", server_port=19437,
        server_address=("127.0.0.1", 19437), llm=None,
        static_dir=STATIC_DIR.resolve(), sessions={}, sessions_lock=threading.Lock(),
    )

    def request(method="POST", path="/api/sessions", headers=None, body=None):
        data = json.dumps(body or {"title": "虛構需求", "pain": "整理耗時"}).encode()
        fields = [("Host", "127.0.0.1:19437"), ("Content-Type", "application/json")]
        if headers is not None:
            fields = headers
        head = f"{method} {path} HTTP/1.1\r\n"
        head += "".join(f"{key}: {value}\r\n" for key, value in fields)
        head += f"Content-Length: {len(data)}\r\n\r\n"
        sock = MemorySocket(head.encode() + data)
        AssessmentRequestHandler(sock, ("127.0.0.1", 54321), server)
        raw_head, raw_body = sock.response.getvalue().split(b"\r\n\r\n", 1)
        return int(raw_head.split()[1]), raw_body

    return request


@pytest.mark.parametrize("method,path", [("GET", "/"), ("GET", "/api/sessions/missing/report"), ("POST", "/api/sessions")])
@pytest.mark.parametrize("host", [None, "evil.example:19437", "localhost:8765", "127.0.0.1:19438", "localhost", "localhost:19437.evil", "user@localhost:19437"])
def test_w1_reject_host(http_request, method, path, host):
    """W1：實際埠19437；缺Host、外站、錯埠、缺埠與偽裝本機名稱皆應403，GET/POST一致。"""
    headers = [("Content-Type", "application/json")]
    if host is not None:
        headers.append(("Host", host))
    assert http_request(method, path, headers)[0] == 403


@pytest.mark.parametrize("host", ["127.0.0.1:19437", "localhost:19437"])
@pytest.mark.parametrize("origin", [None, "http://127.0.0.1:19437", "http://localhost:19437"])
@pytest.mark.parametrize("content_type", ["application/json", "application/json; charset=utf-8"])
def test_w1_w2_allow_local_json(http_request, host, origin, content_type):
    """W1/W2：兩種本機Host及同埠本機Origin可通過；JSON可帶charset，無Origin的本機客戶端亦可。"""
    headers = [("Host", host), ("Content-Type", content_type)]
    if origin is not None:
        headers.append(("Origin", origin))
    status, body = http_request(headers=headers)
    assert status == 200
    assert json.loads(body)["mode"] == "offline"


@pytest.mark.parametrize("content_type", [None, "text/plain", "application/x-www-form-urlencoded", "application/jsonp"])
@pytest.mark.parametrize("path", ["/api/sessions", "/api/sessions/missing/answer", "/api/sessions/missing/message"])
def test_w2_reject_non_json(http_request, content_type, path):
    """W2：所有POST先驗媒體型別；缺少或非application/json，即使JSON本體合法仍415。"""
    headers = [("Host", "localhost:19437")]
    if content_type is not None:
        headers.append(("Content-Type", content_type))
    assert http_request(path=path, headers=headers)[0] == 415


@pytest.mark.parametrize("origin", ["null", "http://evil.example:19437", "http://localhost:8765", "https://localhost:19437", "http://localhost:19437.evil", "http://localhost:19437/path"])
@pytest.mark.parametrize("method,path", [("POST", "/api/sessions"), ("GET", "/")])
def test_w2_reject_foreign_origin(http_request, origin, method, path):
    """W2：Origin存在時須為HTTP本機同埠來源，外站、異埠、不透明來源及畸形來源皆403。"""
    headers = [("Host", "localhost:19437"), ("Origin", origin), ("Content-Type", "application/json")]
    assert http_request(method, path, headers)[0] == 403


@pytest.mark.parametrize("header,value,expected", [("Host", "evil.example:19437", 403), ("Origin", "http://evil.example", 403), ("Content-Type", "text/plain", 415)])
def test_w1_w2_reject_ambiguous_headers(http_request, header, value, expected):
    """W1/W2：重複的安全標頭不得只採第一筆而放行外站或非JSON請求。"""
    headers = [("Host", "localhost:19437"), ("Origin", "http://localhost:19437"), ("Content-Type", "application/json"), (header, value)]
    assert http_request(headers=headers)[0] == expected


@pytest.mark.parametrize(
    "data_types,external_model,blocked",
    [
        (["credit_bureau"], True, True),
        (["public"], True, False),
        (["credit_bureau"], False, False),
    ],
)
def test_a8_template_narrative_adjusts_blocked_flow(data_types, external_model, blocked):
    """A8：聯徵搭配外部模型時須調整範本流程；無阻擋時不加阻擋措辭。"""
    session = Session("虛構需求", "人工整理")
    session.answer("data_types", data_types)
    session.answer("external_model", external_model)
    report = session.report()

    assert report["narrative_source"] == "template"
    assert report["evaluation"]["blockers"] == (["B1"] if blocked else [])
    assert ("聯徵資料不送外部模型" in report["narrative"]) == blocked
    if blocked:
        flow = report["narrative"].split("三、導入後流程：", 1)[1]
        assert "聯徵資料不送外部模型" in flow
        assert "透過外部雲端模型執行" not in flow
