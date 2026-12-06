"""docs/需求.md K1–K6 的驗收測試；假 LLM、記憶體 HTTP，不讀 .env。"""

from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
import re
import socket
import urllib.request

import pytest

from agent.qa import answer
from core.retrieval import Section, load_sections, search
from web.server import AssessmentHTTPServer, AssessmentRequestHandler, ThreadingHTTPServer


ROOT = Path(__file__).resolve().parents[1]
POLICIES = ROOT / "knowledge" / "policies.md"
CASES = [
    ("為什麼要會簽法遵？", "P03"),
    ("什麼情況需要資安單位會簽？", "P02"),
    ("聯徵資料可以送到外部雲端模型嗎？", "P05"),
    ("個人資料使用前要做什麼處理？", "P06"),
    ("AI 起草的內容需要人員覆核嗎？", "P07"),
    ("稽核紀錄要留什麼？", "P08"),
    ("高風險提案要加簽哪個單位？", "P04"),
    ("外部供應商的資料保存期限要確認嗎？", "P09"),
]
UNRELATED = ["員工旅遊補助多少錢？", "今天台北天氣如何？", "午餐吃什麼好？"]
P05 = Section(
    "P05", "聯徵資料限制",
    "聯徵資料不得送往外部雲端模型。提案若有此情形一律阻擋，需改用內部模型環境或移除聯徵資料後重新評估。",
)
QUESTION = "聯徵資料可以送到外部雲端模型嗎？"


class FakeLLM:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def complete(self, system, user):
        self.calls.append((system, user))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("RAG 測試禁止網路連線")

    monkeypatch.setattr(socket, "socket", denied)
    monkeypatch.setattr(urllib.request, "urlopen", denied)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", denied)


def citation(section):
    return {"id": section.id, "title": section.title, "text": section.text}


def assert_contract(result):
    assert {"answer", "citations", "source", "warnings"} <= result.keys()
    assert isinstance(result["answer"], str)
    assert result["source"] in {"llm", "extract", "none"}
    assert isinstance(result["warnings"], list)
    assert all(isinstance(item, str) for item in result["warnings"])
    assert isinstance(result["citations"], list)
    for item in result["citations"]:
        assert {"id", "title", "text"} <= item.keys()
        assert all(isinstance(item[key], str) for key in ("id", "title", "text"))


def test_load_policy_sections():
    """K1、knowledge/policies.md：十個 P01–P10 段落，條號、標題及原文不可遺失或混入總標題。"""
    sections = load_sections(POLICIES)
    assert isinstance(sections, list)
    source = POLICIES.read_text(encoding="utf-8")
    expected = re.findall(r"^## (P\d{2}) ([^\n]+)\n(.*?)(?=^## |\Z)", source, re.M | re.S)
    assert [section.id for section in sections] == [f"P{i:02}" for i in range(1, 11)]
    assert all(isinstance(section, Section) for section in sections)
    assert [(s.id, s.title, s.text) for s in sections] == [
        (sid, title, text.strip()) for sid, title, text in expected
    ]


def test_load_sections_uses_given_path(tmp_path):
    """K1：load_sections(path) 解析指定檔案，不能只回傳固定的示範知識庫。"""
    path = tmp_path / "policy.md"
    path.write_text("# 虛構內規\n\n## P21 測試條文\n第一段原文。\n第二行。\n\n## P22 另一條\n另一段原文。\n", encoding="utf-8")
    assert load_sections(path) == [
        Section("P21", "測試條文", "第一段原文。\n第二行。"),
        Section("P22", "另一條", "另一段原文。"),
    ]


@pytest.mark.parametrize("question,expected_id", CASES)
def test_required_policy_in_top_three(question, expected_id):
    """K2：八個指定問題的正解條文，逐題須出現在前三筆。"""
    hits = search(question, load_sections(POLICIES))
    assert 1 <= len(hits) <= 3
    assert expected_id in [section.id for section, score in hits]


@pytest.mark.parametrize("question", UNRELATED)
def test_unrelated_search_is_empty(question):
    """K3：旅遊補助、天氣及午餐三題與內規無關，須回空清單。"""
    assert search(question, load_sections(POLICIES)) == []


@pytest.mark.parametrize("k", [1, 2, 3])
def test_search_sorted_limited_and_repeatable(k):
    """K1：最多 k 筆、分數遞減、同輸入同結果，不指定需求未定義的分數公式。"""
    sections = [
        Section("P21", "資安", "外部雲端模型資安會簽"),
        Section("P22", "模型", "外部雲端模型"),
        Section("P23", "會簽", "資安會簽"),
        Section("P24", "無關", "午餐便當"),
    ]
    hits = search("外部雲端模型資安會簽", sections, k=k)
    assert isinstance(hits, list) and 1 <= len(hits) <= k
    assert all(isinstance(hit, tuple) and len(hit) == 2 for hit in hits)
    assert all(section in sections and isinstance(score, float) for section, score in hits)
    assert len({section.id for section, score in hits}) == len(hits)
    scores = [score for section, score in hits]
    assert scores == sorted(scores, reverse=True)
    assert hits == search("外部雲端模型資安會簽", sections, k=k)
    assert hits == search("外部雲端模型資安會簽", sections, k=3)[:k]


def test_search_empty_knowledge():
    """K1：沒有知識條文時，任何問題均無相關條文。"""
    assert search(QUESTION, []) == []


@pytest.mark.parametrize("question", UNRELATED)
def test_no_policy_does_not_call_llm(question):
    """K4：查無條文時答覆含「查不到」、無引用，且不得呼叫 LLM。"""
    llm = FakeLLM(RuntimeError("不應呼叫"))
    result = answer(question, [P05], llm=llm)
    assert_contract(result)
    assert result["source"] == "none"
    assert "查不到" in result["answer"]
    assert result["citations"] == []
    assert llm.calls == []


def test_offline_answer_extracts_original_policy():
    """K4：llm=None 時從查到的條文原文組成回答，引用包含條號、標題、原文。"""
    result = answer(QUESTION, [P05])
    assert_contract(result)
    assert result["source"] == "extract"
    assert P05.text in result["answer"]
    assert result["citations"] == [citation(P05)]
    assert result["warnings"] == []


def test_llm_answer_and_retrieved_context_only():
    """K4：有效 cited 使用 LLM 答覆；只送檢索命中條文，提示要求 JSON answer/cited。"""
    other = Section("P99", "餐飲", "紫色便當專用暗語")
    llm = FakeLLM(json.dumps({"answer": "聯徵資料不得送往外部模型。", "cited": ["P05"]}))
    result = answer(QUESTION, [P05, other], llm=llm)
    assert_contract(result)
    assert result["source"] == "llm"
    assert result["answer"] == "聯徵資料不得送往外部模型。"
    assert result["citations"] == [citation(P05)]
    assert result["warnings"] == []
    assert len(llm.calls) == 1
    system, user = llm.calls[0]
    assert isinstance(system, str) and isinstance(user, str)
    sent = system + user
    assert QUESTION in sent and P05.text in sent and "P05" in sent
    assert other.text not in sent and other.id not in sent
    assert "JSON" in sent and "answer" in sent and "cited" in sent


def test_question_is_redacted_before_llm():
    """K4、P1/P2：問題中證號、手機與 email 都先遮罩，再交給假 LLM。"""
    llm = FakeLLM('{"answer":"不得外送。","cited":["P05"]}')
    result = answer(QUESTION + " A123456789 0912-345-678 demo@example.com", [P05], llm=llm)
    assert result["source"] == "llm"
    assert len(llm.calls) == 1
    sent = "\n".join(llm.calls[0])
    for private in ("A123456789", "0912-345-678", "demo@example.com"):
        assert private not in sent
    for replacement in ("[身分證]", "[手機]", "[Email]"):
        assert replacement in sent


@pytest.mark.parametrize("response", [
    '{"answer":"可以外送。","cited":[]}',
    '{"answer":"可以外送。","cited":["P99"]}',
    '{"answer":"可以外送。","cited":["P05","P99"]}',
    "不是 JSON", '{"answer":', "[]", "null",
    RuntimeError("假 LLM 失敗"),
])
def test_invalid_llm_response_falls_back_to_extract(response):
    """K4：空/不明/混合 cited、非 JSON 物件及 LLM 例外均退回原文，warnings 說明失敗。"""
    llm = FakeLLM(response)
    unrelated = Section("P99", "餐飲", "紫色便當專用暗語")
    result = answer(QUESTION, [P05, unrelated], llm=llm)
    assert_contract(result)
    assert result["source"] == "extract"
    assert P05.text in result["answer"]
    assert result["citations"] == [citation(P05)]
    assert result["warnings"] and all(w.strip() for w in result["warnings"])
    assert len(llm.calls) == 1


def test_llm_explicitly_cannot_answer():
    """K4 例外分支：cited=[] 且答覆含「查不到」，source 應為 none。"""
    llm = FakeLLM('{"answer":"查不到足以回答的條文。","cited":[]}')
    result = answer(QUESTION, [P05], llm=llm)
    assert_contract(result)
    assert result["source"] == "none"
    assert "查不到" in result["answer"]
    assert result["citations"] == []
    assert len(llm.calls) == 1


@pytest.mark.parametrize("text,bad_numbers", [
    ("稽核紀錄保存1,200件，抽查2.5%。", []),
    ("稽核紀錄保存999天，抽查3.5%。", ["999", "3.5"]),
    ("稽核紀錄保存12個月。", ["12"]),
])
def test_answer_numbers_come_from_cited_policy(text, bad_numbers):
    """K4、N1：允許引用原文的1200/2.5，未引用條文的999/3.5與額外常數12不可自動放行。"""
    cited = Section("P21", "稽核紀錄", "稽核紀錄包含1,200件資料，抽查2.5%。")
    uncited = Section("P22", "稽核紀錄備註", "稽核紀錄另有999天、3.5%的示範數字。")
    llm = FakeLLM(json.dumps({"answer": text, "cited": ["P21"]}))
    result = answer("稽核紀錄", [cited, uncited], llm=llm)
    assert_contract(result)
    assert result["source"] == "llm" and result["answer"] == text
    assert result["citations"] == [citation(cited)]
    if bad_numbers:
        warnings = "\n".join(result["warnings"])
        assert all(number in warnings for number in bad_numbers)
    else:
        assert result["warnings"] == []


class MemorySocket:
    def __init__(self, request):
        self.request = BytesIO(request)
        self.response = BytesIO()

    def makefile(self, mode, *args):
        return self.request

    def sendall(self, data):
        self.response.write(data)


@pytest.fixture
def ask_http(monkeypatch):
    monkeypatch.setattr(ThreadingHTTPServer, "__init__", lambda *args, **kwargs: None)
    server = AssessmentHTTPServer(("127.0.0.1", 19437), AssessmentRequestHandler, llm=None)
    server.server_port = 19437
    server.server_name = "localhost"

    def request(body, headers=None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        if headers is None:
            headers = [("Host", "localhost:19437"), ("Content-Type", "application/json")]
        head = "POST /api/ask HTTP/1.1\r\n"
        head += "".join(f"{key}: {value}\r\n" for key, value in headers)
        head += f"Content-Length: {len(data)}\r\n\r\n"
        sock = MemorySocket(head.encode() + data)
        AssessmentRequestHandler(sock, ("127.0.0.1", 54321), server)
        head, payload = sock.response.getvalue().split(b"\r\n\r\n", 1)
        return int(head.split()[1]), json.loads(payload)

    return server, request


def test_ask_offline_returns_k4_result(ask_http):
    """K5/K4：無需 session 即可問內規，離線回原文與 P05 引用的 K4 dict。"""
    server, request = ask_http
    status, result = request({"question": QUESTION})
    assert status == 200
    assert_contract(result)
    assert result["source"] == "extract"
    assert citation(P05) in result["citations"]
    assert P05.text in result["answer"]


def test_ask_uses_server_fake_llm(ask_http):
    """K5/K4：API 使用伺服器的假 LLM，原樣傳回有效回答與引用，不連外部服務。"""
    server, request = ask_http
    server.llm = FakeLLM('{"answer":"不得外送。","cited":["P05"]}')
    status, result = request({"question": QUESTION})
    assert status == 200
    assert_contract(result)
    assert result["source"] == "llm" and result["answer"] == "不得外送。"
    assert result["citations"] == [citation(P05)]
    assert len(server.llm.calls) == 1


@pytest.mark.parametrize("length", [1, 500])
def test_ask_question_length_endpoints(ask_http, length):
    """K5：1–500 字包含兩端，以中文字元計數，不能把 UTF-8 位元組長度當字數。"""
    server, request = ask_http
    status, result = request({"question": "問" * length})
    assert status == 200
    assert_contract(result)


@pytest.mark.parametrize("body", [{}, {"question": ""}, {"question": "問" * 501},
                                      {"question": None}, {"question": 123},
                                      {"question": True}, {"question": ["內規"]}])
def test_ask_rejects_invalid_question(ask_http, body):
    """K5：缺問題、非字串、0字及501字均應400，並提供 error。"""
    server, request = ask_http
    status, result = request(body)
    assert status == 400
    assert isinstance(result["error"], str) and result["error"]


@pytest.mark.parametrize("headers,status", [
    ([("Host", "evil.example:19437"), ("Content-Type", "application/json")], 403),
    ([("Host", "localhost:8765"), ("Content-Type", "application/json")], 403),
    ([("Content-Type", "application/json")], 403),
    ([("Host", "localhost:19437"), ("Content-Type", "text/plain")], 415),
    ([("Host", "localhost:19437")], 415),
    ([("Host", "localhost:19437"), ("Content-Type", "application/json"),
      ("Origin", "http://evil.example:19437")], 403),
    ([("Host", "localhost:19437"), ("Content-Type", "application/json"),
      ("Origin", "http://localhost:8765")], 403),
])
def test_ask_keeps_host_origin_and_json_guards(ask_http, headers, status):
    """K5 沿用 W1/W2：外站/錯埠/缺 Host、外站/錯埠 Origin 及非 JSON 仍拒絕。"""
    server, request = ask_http
    actual, result = request({"question": QUESTION}, headers)
    assert actual == status
    assert result["error"]


@pytest.mark.parametrize("host", ["localhost:19437", "127.0.0.1:19437"])
def test_ask_accepts_local_origin(ask_http, host):
    """K5/W1/W2：兩種本機同埠 Host/Origin 及帶 charset 的 JSON 均能問答。"""
    server, request = ask_http
    status, result = request({"question": QUESTION}, [
        ("Host", host), ("Origin", f"http://{host}"),
        ("Content-Type", "application/json; charset=utf-8"),
    ])
    assert status == 200
    assert_contract(result)


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = {"tag": "root", "text": "", "children": []}
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = {"tag": tag, "text": "", "children": []}
        self.stack[-1]["children"].append(node)
        if tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        for node in self.stack:
            node["text"] += data


def descendants(node):
    yield node
    for child in node["children"]:
        yield from descendants(child)


def test_ui_has_independent_policy_block_and_three_examples():
    """K6 靜態檢查：獨立內規問答區塊須有虛構/關鍵字標示及至少三個可點控制項。"""
    page = PageParser()
    page.feed((ROOT / "web/static/index.html").read_text(encoding="utf-8"))
    blocks = [node for node in descendants(page.root)
              if node["tag"] in {"section", "aside", "div"}
              and any(child["tag"] in {"h1", "h2", "h3", "h4"}
                      and child["text"].strip() == "內規問答" for child in descendants(node))]
    assert blocks, "缺少獨立的內規問答區塊與標題"
    labelled = [block for block in blocks if "虛構內規・關鍵字檢索" in block["text"]]
    assert labelled, "內規問答區塊缺少虛構內規與檢索方式標示"
    block = min(labelled, key=lambda node: len(node["text"]))
    controls = [node for node in descendants(block)
                if node["tag"] in {"button", "a"} and node["text"].strip()]
    assert len(controls) >= 3, "內規問答區塊須提供三個可點範例"


def test_ui_ask_wiring_and_safe_text_rendering():
    """K6 靜態檢查：串接 /api/ask、處理回答與引用欄位，使用 textContent 且禁止 HTML 插入。"""
    script = (ROOT / "web/static/app.js").read_text(encoding="utf-8")
    assert "/api/ask" in script
    for field in ("answer", "citations", "id", "title", "text"):
        assert re.search(rf"\.{field}\b|[\"']{field}[\"']", script), f"缺少 {field} 欄位處理"
    assert re.search(r"\.textContent\s*=", script)
    assert not re.search(r"\.(?:innerHTML|outerHTML)\s*=|\.insertAdjacentHTML\s*\(|document\.write\s*\(", script)


@pytest.mark.parametrize("question,expected_id", [
    ("個資使用前要怎麼處理？", "P06"),
    ("徵信資料可以傳到外部雲端嗎？", "P05"),
    ("高風險案子要加簽哪個部門？", "P04"),
])
def test_k7_synonym_policy_in_top_three(question, expected_id):
    """K7：需求指定的三個口語問題，正解條文須出現在前三筆。"""
    hits = search(question, load_sections(POLICIES), k=3)
    assert 1 <= len(hits) <= 3
    assert expected_id in [section.id for section, score in hits[:3]]


def test_k7_synonyms_file_contains_required_pairs():
    """K7：固定路徑的同義詞表須存在，且逐行包含需求指定的三組對照。"""
    path = ROOT / "knowledge" / "synonyms.md"
    assert path.is_file(), "缺少 knowledge/synonyms.md"
    lines = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()}
    assert {"個資=個人資料", "部門=單位", "徵信資料=聯徵資料"} <= lines
