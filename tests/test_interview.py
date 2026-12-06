"""T1–T8 紅燈驗收：手寫抽取、假 LLM、記憶體 HTTP 與 Node DOM。

畫面契約（web/static/interview.html，由 interview.js 綁定事件）：
interview-form：分析表單；interview-transcript：全文輸入框；
interview-sample-btn：「看範例結果」按鈕；interview-analyze-btn：「用 AI 分析」按鈕；
interview-status：等待與來源標示；interview-error：錯誤訊息；
interview-result：結果容器，含 interview-candidates（排序清單）及
interview-matrix（SVG 矩陣容器）。範例來源標示可放在 status 或 result。
這些 id 必須在實際 HTML 中存在；測試不會憑空補齊缺失元素。
"""

from copy import deepcopy
from html.parser import HTMLParser
from io import BytesIO
import inspect
import json
from pathlib import Path
import re
import shutil
import subprocess
import time

import pytest

from agent.interview import analyze, from_extraction, sample
from agent.session import Session
from core.rules import REQUIRED_FIELDS
from web.server import AssessmentHTTPServer, AssessmentRequestHandler, ThreadingHTTPServer


ROOT = Path(__file__).resolve().parents[1]
SAMPLE_MD = ROOT / "knowledge/interview_sample.md"
SAMPLE_JSON = ROOT / "knowledge/interview_sample.json"
DEPARTMENT = "法金授信作業科"
MONTHLY_QUESTION = "請問這項作業目前每月大約處理多少件？（請填 0 或以上整數）"


def evidence(value, quote):
    return {"value": value, "quote": quote}


@pytest.fixture
def transcript():
    return SAMPLE_MD.read_text(encoding="utf-8")


@pytest.fixture
def raw():
    """逐句閱讀 interview_sample.md 手寫，保留原文出現順序，未讀系統抽取輸出。"""
    return {"candidates": [
        {
            "title": "財報登打",
            "pain": "客戶財報需逐欄登打授信系統",
            "scenario": "在行內草擬財報欄位，人工覆核後寫回授信系統",
            "quote": "客戶的財務報表要一欄一欄打進授信系統，每月大約 200 件，每件要 30 分鐘。",
            "facts": {
                "department": evidence(DEPARTMENT, "受訪單位：法金授信作業科"),
                "monthly_cases": evidence(200, "每月大約 200 件"),
                "minutes_per_case": evidence(30, "每件要 30 分鐘"),
                "expected_saving_ratio": evidence(0.5, "大概能省 50% 時間"),
                "data_types": evidence(["trade_secret"], "公司把客戶財報當營業秘密管理"),
                "external_model": evidence(False, "資料只能留在行內，不能送外部雲端"),
                "ai_action": evidence("draft", "先幫忙把欄位填好草稿，人再檢查"),
                "customer_facing": evidence(False, "不會直接給客戶看"),
                "system_integration": evidence(True, "填好的資料要寫回授信系統"),
            },
        },
        {
            "title": "初審意見起草",
            "pain": "整理個資及聯徵結果、撰寫初審意見耗時",
            "scenario": "外部模型起草初審意見，由人員修改，串接系統取資料",
            "quote": "要整理負責人的個人資料和聯徵查詢結果，每月 120 件，每件 45 分鐘。",
            "facts": {
                "department": evidence(DEPARTMENT, "受訪單位：法金授信作業科"),
                "monthly_cases": evidence(120, "每月 120 件"),
                "minutes_per_case": evidence(45, "每件 45 分鐘"),
                "expected_saving_ratio": evidence(0.4, "估計省 40% 時間"),
                "data_types": evidence(["personal", "credit_bureau"], "要整理負責人的個人資料和聯徵查詢結果"),
                "external_model": evidence(True, "想用外部雲端模型起草初審意見"),
                "ai_action": evidence("draft", "起草初審意見，人再修改"),
                "customer_facing": evidence(False, "意見只給內部看，不給客戶"),
                "system_integration": evidence(True, "需要串接授信系統取資料"),
            },
        },
        {
            "title": "內部授信規章查詢",
            "pain": "翻找內部授信規章費時且未統計次數",
            "scenario": "行內助理提供授信條文建議，不串接系統",
            "quote": "查內部授信規章每次要翻 10 分鐘，次數很多但沒有統計過。",
            "facts": {
                "department": evidence(DEPARTMENT, "受訪單位：法金授信作業科"),
                "minutes_per_case": evidence(10, "查內部授信規章每次要翻 10 分鐘"),
                "expected_saving_ratio": evidence(0.6, "大概省 60% 時間"),
                "data_types": evidence(["internal"], "只用內部一般資料"),
                "external_model": evidence(False, "在行內環境跑，不送外部雲端"),
                "ai_action": evidence("suggest", "希望有個助理提供相關條文建議"),
                "customer_facing": evidence(False, "也不面向客戶"),
                "system_integration": evidence(False, "不串接系統"),
            },
        },
        {
            "title": "公開產業新聞整理",
            "pain": "拜訪前需閱讀產業新聞",
            "scenario": "用行內模型整理公開新聞重點，供內部參考",
            "quote": "拜訪客戶前要看公開的產業新聞，每月 80 次，每次 15 分鐘。",
            "facts": {
                "department": evidence(DEPARTMENT, "受訪單位：法金授信作業科"),
                "monthly_cases": evidence(80, "每月 80 次"),
                "minutes_per_case": evidence(15, "每次 15 分鐘"),
                "expected_saving_ratio": evidence(0.5, "可以省 50% 時間"),
                "data_types": evidence(["public"], "只用公開資料"),
                "external_model": evidence(False, "用行內的模型就好，不送外部雲端"),
                "ai_action": evidence("suggest", "希望 AI 提供重點建議"),
                "customer_facing": evidence(False, "內容只給我們自己看，不給客戶"),
                "system_integration": evidence(False, "不串接系統"),
            },
        },
    ]}


# 以下為依原文與需求公式手算的正解；不呼叫 evaluate 或其他待驗函式產生。
EXPECTED = [
    ("財報登打", 200, 30, 0.5, ["trade_secret"], "draft", True,
     {"risk_level": "medium", "risk_rules": ["M1", "M3"],
      "departments": ["業務", "資訊", "資安"], "pending": [], "blockers": [],
      "checklist": ["C3", "C4", "C6"], "monthly_hours": 50, "annual_hours": 600,
      "quadrant": "優先試點"}),
    ("公開產業新聞整理", 80, 15, 0.5, ["public"], "suggest", False,
     {"risk_level": "low", "risk_rules": [], "departments": ["業務", "資訊"],
      "pending": [], "blockers": [], "checklist": ["C4"],
      "monthly_hours": 10, "annual_hours": 120, "quadrant": "小型快贏"}),
    ("初審意見起草", 120, 45, 0.4, ["personal", "credit_bureau"], "draft", True,
     {"risk_level": "high", "risk_rules": ["H1", "H2", "M1", "M2", "M3"],
      "departments": ["業務", "資訊", "資安", "法遵", "風險管理"],
      "pending": [], "blockers": ["B1"], "checklist": ["C1", "C2", "C3", "C4", "C5", "C6"],
      "monthly_hours": 36, "annual_hours": 432, "quadrant": "需調整方案"}),
    ("內部授信規章查詢", None, 10, 0.6, ["internal"], "suggest", False,
     {"risk_level": "medium", "risk_rules": ["M1"], "departments": ["業務", "資訊"],
      "pending": [], "blockers": [], "checklist": ["C4"],
      "monthly_hours": None, "annual_hours": None, "quadrant": "資訊不足"}),
]


def assert_contract(result, source="llm"):
    assert result["source"] == source
    assert isinstance(result["warnings"], list)
    assert all(isinstance(w, str) and w.strip() for w in result["warnings"])
    assert isinstance(result["candidates"], list)
    assert len(result["candidates"]) <= 6
    for rank, candidate in enumerate(result["candidates"], 1):
        assert type(candidate["rank"]) is int and candidate["rank"] == rank
        for field in ("title", "pain", "scenario", "quote"):
            assert isinstance(candidate[field], str)
        assert set(candidate["facts"]) == set(REQUIRED_FIELDS)
        assert isinstance(candidate["evidence"], dict)
        assert isinstance(candidate["evaluation"], dict)
        assert isinstance(candidate["followups"], list)
        for question in candidate["followups"]:
            assert {"field", "text"} <= question.keys()
    json.dumps(result, ensure_ascii=False, allow_nan=False)


def assert_expected(result, raw, source="llm"):
    assert_contract(result, source)
    assert result["warnings"] == []
    assert [c["title"] for c in result["candidates"]] == [row[0] for row in EXPECTED]
    originals = {c["title"]: c for c in raw["candidates"]}
    for candidate, row in zip(result["candidates"], EXPECTED):
        title, cases, minutes, ratio, types, action, integrated, evaluation = row
        assert candidate["facts"] == {
            "department": DEPARTMENT, "monthly_cases": cases, "minutes_per_case": minutes,
            "expected_saving_ratio": ratio, "data_types": types,
            "external_model": title == "初審意見起草", "ai_action": action,
            "customer_facing": False, "system_integration": integrated,
        }
        assert candidate["evaluation"] == evaluation
        original = originals[title]
        for field in ("pain", "scenario", "quote"):
            assert candidate[field] == original[field]
        assert candidate["evidence"] == {k: v["quote"] for k, v in original["facts"].items()}
        assert candidate["followups"] == (
            [{"field": "monthly_cases", "text": MONTHLY_QUESTION}] if cases is None else []
        )


def test_t1_t6_handwritten_extraction_matches_manual_expectations(transcript, raw):
    before = deepcopy(raw)
    assert_expected(from_extraction(transcript, raw), raw)
    assert raw == before, "純程式檢查不應改寫呼叫端 raw"


def test_t1_timeout_interface():
    parameter = inspect.signature(analyze).parameters["timeout_s"]
    assert parameter.default == 60
    assert parameter.annotation is float


@pytest.mark.parametrize("quote", ["這是一個完全沒有出現在訪談中的痛點原句", "客戶的財務報表", "財報登打", "        ", 123, None])
def test_t2_bad_candidate_quote_drops_only_that_candidate(transcript, raw, quote):
    raw["candidates"][0]["quote"] = quote
    result = from_extraction(transcript, raw)
    assert_contract(result)
    assert result["warnings"]
    assert [c["title"] for c in result["candidates"]] == [r[0] for r in EXPECTED[1:]]


def test_t2_quotes_ignore_spaces_and_newlines(transcript, raw):
    raw["candidates"][0]["quote"] = "客戶的財務報表要一欄一欄打進授信系統，\n每月大約200件，每件要30分鐘。"
    raw["candidates"][0]["facts"]["monthly_cases"]["quote"] = "每月\n大約200件"
    assert_expected(from_extraction(transcript, raw), raw)


def test_t2_quote_minimum_lengths_are_inclusive(transcript, raw):
    raw["candidates"][0]["quote"] = "客戶的財務報表要"
    raw["candidates"][0]["facts"]["ai_action"]["quote"] = "草稿，人"
    assert len(raw["candidates"][0]["quote"]) == 8
    assert len(raw["candidates"][0]["facts"]["ai_action"]["quote"]) == 4
    assert_expected(from_extraction(transcript, raw), raw)


@pytest.mark.parametrize("quote", ["未曾受訪的其他部門", "作業科", " ", None, ["受訪單位"]])
def test_t2_bad_field_quote_nulls_only_that_field(transcript, raw, quote):
    raw["candidates"][0]["facts"]["department"]["quote"] = quote
    result = from_extraction(transcript, raw)
    assert_contract(result)
    assert result["warnings"]
    candidate = next(c for c in result["candidates"] if c["title"] == "財報登打")
    assert candidate["facts"]["department"] is None
    assert candidate["facts"]["monthly_cases"] == 200
    assert candidate["evaluation"]["monthly_hours"] == 50
    assert [q["field"] for q in candidate["followups"]] == ["department"]


@pytest.mark.parametrize("field,value", [
    ("monthly_cases", 999), ("monthly_cases", 20), ("minutes_per_case", 45),
    ("expected_saving_ratio", 0.4), ("department", "財務管理科"),
])
def test_t3_value_must_be_supported_by_its_own_quote(transcript, raw, field, value):
    """45/40 雖出現在別案仍不可信，20 也不可冒用 200 的部分數字。"""
    raw["candidates"][0]["facts"][field]["value"] = value
    result = from_extraction(transcript, raw)
    assert_contract(result)
    assert result["warnings"]
    candidate = next(c for c in result["candidates"] if c["title"] == "財報登打")
    assert candidate["facts"][field] is None
    assert [q["field"] for q in candidate["followups"]] == [field]
    if field != "department":
        assert candidate["evaluation"]["monthly_hours"] is None


@pytest.mark.parametrize("field,value", [
    ("department", 123), ("monthly_cases", "200"), ("monthly_cases", True),
    ("monthly_cases", -1), ("monthly_cases", 200.0), ("minutes_per_case", "30"),
    ("minutes_per_case", False), ("minutes_per_case", -1), ("minutes_per_case", float("inf")),
    ("expected_saving_ratio", "0.5"), ("expected_saving_ratio", True),
    ("expected_saving_ratio", 1.1), ("expected_saving_ratio", float("nan")),
    ("data_types", ["secret"]), ("data_types", ["public", "invalid"]),
    ("data_types", "trade_secret"), ("data_types", []), ("ai_action", "approve"),
    ("external_model", "false"), ("customer_facing", "是"), ("system_integration", "true"),
    ("external_model", 0), ("customer_facing", 1),
])
def test_t4_invalid_values_are_not_coerced(transcript, raw, field, value):
    raw["candidates"][0]["facts"][field]["value"] = value
    result = from_extraction(transcript, raw)
    assert_contract(result)
    assert result["warnings"]
    candidate = next(c for c in result["candidates"] if c["title"] == "財報登打")
    assert candidate["facts"][field] is None
    assert [q["field"] for q in candidate["followups"]] == [field]


@pytest.mark.parametrize("bad", [None, [], "not a dict", 123, True, {},
                                 {"candidates": None}, {"candidates": {}}, {"candidates": "bad"}])
def test_t2_malformed_top_level_is_safe(transcript, bad):
    result = from_extraction(transcript, bad)
    assert_contract(result)
    assert result["candidates"] == []
    assert result["warnings"]


@pytest.mark.parametrize("bad", [None, 3, "bad", [], {"quote": "不存在而且也不是有效痛點的原句"}])
def test_t2_malformed_candidates_do_not_discard_good_siblings(transcript, raw, bad):
    raw["candidates"].insert(1, bad)
    result = from_extraction(transcript, raw)
    assert_contract(result)
    assert result["warnings"]
    assert [c["title"] for c in result["candidates"]] == [r[0] for r in EXPECTED]


@pytest.mark.parametrize("bad", [None, [], "bad", 123])
def test_t2_malformed_facts_become_missing(transcript, raw, bad):
    raw["candidates"] = [raw["candidates"][0]]
    raw["candidates"][0]["facts"] = bad
    result = from_extraction(transcript, raw)
    assert_contract(result)
    assert result["warnings"]
    assert len(result["candidates"]) == 1
    assert result["candidates"][0]["facts"] == dict.fromkeys(REQUIRED_FIELDS)


@pytest.mark.parametrize("bad", [None, 200, "200", [], {}, {"value": 200}, {"quote": "每月大約 200 件"}])
def test_t2_malformed_field_does_not_discard_other_fields(transcript, raw, bad):
    raw["candidates"][0]["facts"]["monthly_cases"] = bad
    result = from_extraction(transcript, raw)
    assert_contract(result)
    assert result["warnings"]
    candidate = next(c for c in result["candidates"] if c["title"] == "財報登打")
    assert candidate["facts"]["monthly_cases"] is None
    assert candidate["facts"]["minutes_per_case"] == 30


def test_t2_at_most_six_candidates(transcript, raw):
    raw["candidates"] = [deepcopy(raw["candidates"][0]) for _ in range(7)]
    for index, candidate in enumerate(raw["candidates"]):
        candidate["title"] = f"財報登打候選 {index}"
    result = from_extraction(transcript, raw)
    assert_contract(result)
    assert len(result["candidates"]) == 6
    assert result["warnings"]


def test_t5_all_missing_followups_reuse_session_order_and_question_text(transcript, raw):
    raw["candidates"] = [raw["candidates"][0]]
    raw["candidates"][0]["facts"] = {}
    session = Session("問題文字對照", "缺欄位")
    expected = []
    values = [DEPARTMENT, 200, 30, 0.5, ["trade_secret"], False, "draft", False, True]
    for field, value in zip(REQUIRED_FIELDS, values):
        question = session.state()["question"]
        assert question["field"] == field
        expected.append({"field": field, "text": question["text"]})
        session.answer(field, value)
    result = from_extraction(transcript, raw)
    assert_contract(result)
    assert result["candidates"][0]["followups"] == expected
    assert result["candidates"][0]["evaluation"]["quadrant"] == "資訊不足"


def sorting_input(specs):
    """排序專用虛構逐字稿，數字與欄位證據同時手寫生成；不借用 evaluate。"""
    candidates = []
    passages = []
    for title, cases, types, external, action in specs:
        pairs = {
            "department": ("測試部門", "受訪單位為測試部門。"),
            "minutes_per_case": (60, "每件作業耗時 60 分鐘。"),
            "expected_saving_ratio": (0.5, "預期節省 50% 時間。"),
            "data_types": (types, f"資料類型為 {','.join(types)}。"),
            "ai_action": (action, f"AI 作業層級為 {action}。"),
            "customer_facing": (False, "不會直接面向客戶。"),
            "system_integration": (False, "不需要串接既有系統。"),
        }
        if cases is not None:
            pairs["monthly_cases"] = (cases, f"每月作業量為 {cases} 件。")
        if external is not None:
            pairs["external_model"] = (external, "使用外部雲端模型。" if external else "不使用外部雲端模型。")
        quote = f"這是{title}的作業痛點，人工處理耗時。"
        passages.append(quote + "".join(q for v, q in pairs.values()))
        candidates.append({"title": title, "pain": title, "scenario": "提供作業輔助",
                           "quote": quote, "facts": {k: evidence(v, q) for k, (v, q) in pairs.items()}})
    return "\n".join(passages), {"candidates": candidates}


def test_t6_all_six_quadrants_in_required_order():
    transcript, raw = sorting_input([
        ("資訊不足案", None, ["public"], False, "suggest"),
        ("阻擋案", 100, ["credit_bureau"], True, "draft"),
        ("暫緩案", 20, ["internal"], False, "suggest"),
        ("審慎案", 100, ["public"], False, "execute"),
        ("快贏案", 20, ["public"], False, "suggest"),
        ("優先案", 100, ["public"], False, "suggest"),
    ])
    result = from_extraction(transcript, raw)
    assert_contract(result)
    assert [c["title"] for c in result["candidates"]] == ["優先案", "快贏案", "審慎案", "暫緩案", "阻擋案", "資訊不足案"]
    assert [c["evaluation"]["quadrant"] for c in result["candidates"]] == [
        "優先試點", "小型快贏", "審慎規劃", "暫緩", "需調整方案", "資訊不足",
    ]


def test_t6_same_quadrant_descending_hours_then_stable_input_order():
    transcript, raw = sorting_input([
        ("先出現同分", 80, ["public"], False, "suggest"),
        ("較高效益", 120, ["public"], False, "suggest"),
        ("後出現同分", 80, ["public"], False, "suggest"),
    ])
    result = from_extraction(transcript, raw)
    assert_contract(result)
    assert [c["title"] for c in result["candidates"]] == ["較高效益", "先出現同分", "後出現同分"]
    assert [c["evaluation"]["monthly_hours"] for c in result["candidates"]] == [60, 40, 40]


def test_t6_unknown_quadrant_puts_missing_hours_last():
    transcript, raw = sorting_input([
        ("無時數", None, ["public"], None, "suggest"),
        ("有時數較少", 20, ["public"], None, "suggest"),
        ("有時數較多", 100, ["public"], None, "suggest"),
    ])
    result = from_extraction(transcript, raw)
    assert_contract(result)
    assert [c["title"] for c in result["candidates"]] == ["有時數較多", "有時數較少", "無時數"]
    assert all(c["evaluation"]["quadrant"] == "資訊不足" for c in result["candidates"])


class FakeLLM:
    def __init__(self, response=None, error=None, delay=0):
        self.response = response
        self.error = error
        self.delay = delay
        self.calls = []

    def complete(self, system, user):
        self.calls.append((system, user))
        if self.delay:
            time.sleep(self.delay)
        if self.error:
            raise self.error
        return self.response


def assert_none(result, reason):
    assert_contract(result, "none")
    assert result["candidates"] == []
    assert result["warnings"]
    assert any(reason in w for w in result["warnings"])


def test_t7_offline_requires_ai_and_never_substitutes_sample(transcript):
    assert_none(analyze(transcript), "AI")


def test_t7_valid_llm_json_uses_same_checks_and_manual_expectations(transcript, raw):
    llm = FakeLLM(json.dumps(raw, ensure_ascii=False))
    assert_expected(analyze(transcript, llm=llm), raw)
    assert len(llm.calls) == 1


@pytest.mark.parametrize("response", ["不是 JSON", "{broken", "", "[]", "null", 123, None])
def test_t7_bad_llm_response_never_substitutes_sample(transcript, response):
    llm = FakeLLM(response)
    result = analyze(transcript, llm=llm)
    assert_contract(result, "none")
    assert result["candidates"] == [] and result["warnings"]
    assert len(llm.calls) == 1


def test_t7_llm_exception_never_substitutes_sample(transcript):
    llm = FakeLLM(error=RuntimeError("假的連線錯誤"))
    result = analyze(transcript, llm=llm)
    assert_contract(result, "none")
    assert result["candidates"] == [] and result["warnings"]


def test_t7_timeout_returns_within_one_second(transcript, raw):
    llm = FakeLLM(json.dumps(raw, ensure_ascii=False), delay=1.5)
    started = time.monotonic()
    result = analyze(transcript, llm=llm, timeout_s=0.2)
    elapsed = time.monotonic() - started
    assert elapsed < 1, f"timeout_s=0.2 卻等了 {elapsed:.3f} 秒"
    assert_none(result, "逾時")


def test_t7_redacts_before_llm_and_checks_quotes_against_redacted_text(transcript, raw):
    sensitive = "聯絡人身分證 A123456789，手機 0912-345-678，信箱 clerk@example.com。"
    cleaned_quote = "聯絡人身分證 [身分證]，手機 [手機]，信箱 [Email]。"
    candidate = deepcopy(raw["candidates"][0])
    candidate["quote"] = cleaned_quote
    candidate["title"] = "遮罩後證據"
    other = deepcopy(candidate)
    other["title"] = "未遮罩證據應丟掉"
    other["quote"] = sensitive
    llm = FakeLLM(json.dumps({"candidates": [candidate, other]}, ensure_ascii=False))
    result = analyze(transcript + "\n" + sensitive, llm=llm)
    assert len(llm.calls) == 1
    sent = "\n".join(llm.calls[0])
    for secret in ("A123456789", "0912-345-678", "clerk@example.com"):
        assert secret not in sent
    for marker in ("[身分證]", "[手機]", "[Email]"):
        assert marker in sent
    assert_contract(result)
    assert [c["title"] for c in result["candidates"]] == ["遮罩後證據"]
    assert result["candidates"][0]["quote"] == cleaned_quote
    assert result["warnings"]


def test_t7_llm_extraction_is_validated_instead_of_trusted(transcript, raw):
    raw["candidates"][0]["facts"]["monthly_cases"]["value"] = 999
    llm = FakeLLM(json.dumps(raw, ensure_ascii=False))
    result = analyze(transcript, llm=llm)
    assert_contract(result)
    candidate = next(c for c in result["candidates"] if c["title"] == "財報登打")
    assert candidate["facts"]["monthly_cases"] is None
    assert candidate["evaluation"]["monthly_hours"] is None
    assert result["warnings"]


def test_t1_sample_reads_separate_json_and_matches_manual_expectations(transcript, raw):
    response = sample()
    assert response["transcript"] == transcript
    assert_expected(response["result"], raw, source="sample")
    assert SAMPLE_JSON.is_file(), "knowledge/interview_sample.json 應由實作者撰寫"
    stored = json.loads(SAMPLE_JSON.read_text(encoding="utf-8"))
    extracted = from_extraction(transcript, stored)
    assert_contract(extracted)
    assert extracted["candidates"] == response["result"]["candidates"]
    assert extracted["warnings"] == response["result"]["warnings"]


class MemorySocket:
    def __init__(self, request):
        self.request = BytesIO(request)
        self.response = BytesIO()

    def makefile(self, mode, *args):
        return self.request

    def sendall(self, data):
        self.response.write(data)


@pytest.fixture
def interview_http(monkeypatch):
    """沿用 test_rag.py：跳過 HTTPServer 初始化，完全不建立 socket 或綁埠。"""
    monkeypatch.setattr(ThreadingHTTPServer, "__init__", lambda *args, **kwargs: None)
    server = AssessmentHTTPServer(("127.0.0.1", 19437), AssessmentRequestHandler, llm=None)
    server.server_port = 19437
    server.server_name = "localhost"

    def request(method="POST", path="/api/interview", body=None, headers=None, encoded=None):
        data = json.dumps(body, ensure_ascii=False).encode() if encoded is None else encoded
        if headers is None:
            headers = [("Host", "localhost:19437"), ("Content-Type", "application/json")]
        head = f"{method} {path} HTTP/1.1\r\n"
        head += "".join(f"{k}: {v}\r\n" for k, v in headers)
        head += f"Content-Length: {len(data)}\r\n\r\n"
        sock = MemorySocket(head.encode() + data)
        AssessmentRequestHandler(sock, ("127.0.0.1", 54321), server)
        response_head, payload = sock.response.getvalue().split(b"\r\n\r\n", 1)
        return int(response_head.split()[1]), json.loads(payload)

    return server, request


def test_t8_post_uses_server_llm_and_returns_analyze_result(interview_http, transcript, raw):
    server, request = interview_http
    server.llm = FakeLLM(json.dumps(raw, ensure_ascii=False))
    status, result = request(body={"transcript": transcript})
    assert status == 200
    assert_expected(result, raw)
    assert len(server.llm.calls) == 1


@pytest.mark.parametrize("length", [1, 6000])
def test_t8_post_length_includes_both_endpoints(interview_http, length):
    _, request = interview_http
    status, result = request(body={"transcript": "訪" * length})
    assert status == 200
    assert_none(result, "AI")


@pytest.mark.parametrize("body", [
    {}, {"transcript": ""}, {"transcript": "訪" * 6001}, {"transcript": None},
    {"transcript": 123}, {"transcript": True}, {"transcript": ["全文"]},
    {"transcript": {}}, [], "全文", None,
])
def test_t8_post_invalid_body_returns_400_without_llm(interview_http, body):
    server, request = interview_http
    server.llm = FakeLLM(error=AssertionError("無效請求不可送 LLM"))
    status, result = request(body=body)
    assert status == 400
    assert isinstance(result["error"], str) and result["error"]
    assert server.llm.calls == []


def test_t8_post_malformed_json_returns_400(interview_http):
    _, request = interview_http
    status, result = request(encoded=b'{"transcript":')
    assert status == 400
    assert result["error"]


def test_t8_get_sample_returns_transcript_and_result_without_llm(interview_http, transcript, raw):
    server, request = interview_http
    server.llm = FakeLLM(error=AssertionError("範例不可呼叫 LLM"))
    status, response = request("GET", "/api/interview/sample")
    assert status == 200
    assert response["transcript"] == transcript
    assert_expected(response["result"], raw, source="sample")
    assert server.llm.calls == []


@pytest.mark.parametrize("method,path", [("POST", "/api/interview"), ("GET", "/api/interview/sample")])
@pytest.mark.parametrize("header,value", [
    ("Host", None), ("Host", "evil.example:19437"), ("Host", "localhost:8765"),
    ("Origin", "http://evil.example:19437"), ("Origin", "http://localhost:8765"),
])
def test_t8_both_endpoints_keep_host_origin_guards(interview_http, method, path, header, value):
    server, request = interview_http
    server.llm = FakeLLM(error=AssertionError("拒絕請求不可送 LLM"))
    headers = [("Content-Type", "application/json")]
    if header != "Host":
        headers.append(("Host", "localhost:19437"))
    if value is not None:
        headers.append((header, value))
    status, result = request(method, path, {"transcript": "訪談"}, headers)
    assert status == 403
    assert result["error"]
    assert server.llm.calls == []


@pytest.mark.parametrize("content_type", [None, "text/plain"])
def test_t8_post_keeps_json_content_type_guard(interview_http, content_type):
    _, request = interview_http
    headers = [("Host", "localhost:19437")]
    if content_type:
        headers.append(("Content-Type", content_type))
    status, result = request(body={"transcript": "訪談"}, headers=headers)
    assert status == 415
    assert result["error"]


@pytest.mark.parametrize("host", ["localhost:19437", "127.0.0.1:19437"])
@pytest.mark.parametrize("method,path", [("POST", "/api/interview"), ("GET", "/api/interview/sample")])
def test_t8_accepts_same_port_local_origin(interview_http, host, method, path):
    _, request = interview_http
    status, response = request(method, path, {"transcript": "訪談"}, [
        ("Host", host), ("Origin", f"http://{host}"),
        ("Content-Type", "application/json; charset=utf-8"),
    ])
    assert status == 200
    if method == "POST":
        assert_none(response, "AI")
    else:
        assert_contract(response["result"], "sample")


class DomParser(HTMLParser):
    VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input",
                 "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.root = {"tag": "root", "attrs": {}, "children": []}
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = {"tag": tag, "attrs": dict(attrs), "children": []}
        self.stack[-1]["children"].append(node)
        if tag not in self.VOID_TAGS:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1]["children"].append(data)


NODE_RUNNER = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const ids = new Map();
class Element {
  constructor(tag, attrs = {}) {
    this.tagName = tag.toUpperCase();
    this.attrs = {...attrs}; this.children = []; this.listeners = new Map();
    this.hidden = Object.hasOwn(attrs, 'hidden');
    this.disabled = Object.hasOwn(attrs, 'disabled');
    this.value = attrs.value || ''; this.className = attrs.class || '';
    if (attrs.id) ids.set(attrs.id, this);
  }
  get textContent() {
    return this.children.map(c => typeof c === 'string' ? c : c.textContent).join('');
  }
  set textContent(value) { this.replaceChildren(String(value)); }
  get firstChild() { return this.children[0] || null; }
  appendChild(child) { this.children.push(child); return child; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  removeChild(child) {
    const index = this.children.indexOf(child);
    if (index < 0) throw new Error('NotFoundError');
    this.children.splice(index, 1); return child;
  }
  setAttribute(name, value) {
    this.attrs[name] = String(value);
    if (name === 'hidden') this.hidden = true;
    if (name === 'class') this.className = String(value);
  }
  getAttribute(name) { return this.attrs[name] ?? null; }
  removeAttribute(name) {
    delete this.attrs[name]; if (name === 'hidden') this.hidden = false;
  }
  addEventListener(name, callback) {
    if (!this.listeners.has(name)) this.listeners.set(name, []);
    this.listeners.get(name).push(callback);
  }
  async dispatch(name) {
    const callbacks = this.listeners.get(name) || [];
    if (!callbacks.length) throw new Error(`未綁定事件：${name}`);
    for (const callback of callbacks) await callback({preventDefault() {}, target: this});
  }
}
function build(node) {
  if (typeof node === 'string') return node;
  const element = new Element(node.tag, node.attrs);
  node.children.forEach(child => element.appendChild(build(child)));
  if (node.tag === 'textarea') element.value = element.textContent;
  return element;
}
const root = build(input.dom);
function visibleText(node) {
  if (typeof node === 'string') return node;
  return node.hidden ? '' : node.children.map(visibleText).join('');
}
function elements(node) {
  return [node, ...node.children.filter(c => typeof c !== 'string').flatMap(elements)];
}
const document = {
  getElementById: id => ids.get(id) || null,
  createElement: tag => new Element(tag),
  createElementNS: (namespace, tag) => new Element(tag),
  querySelectorAll: selector => {
    if (!selector.startsWith('.')) throw new Error(`未支援的選擇器：${selector}`);
    return elements(root).filter(n => n.className.split(/\s+/).includes(selector.slice(1)));
  },
};
const requests = [], errors = [];
let resolveFetch;
const pending = new Promise(resolve => { resolveFetch = resolve; });
const context = vm.createContext({
  document, window: {},
  console: {log() {}, warn() {}, error: (...args) => errors.push(args.join(' '))},
  fetch: (url, options) => { requests.push({url, options}); return pending; },
});
(async () => {
  vm.runInContext(input.script, context, {filename: 'interview.js'});
  ids.get('interview-transcript').value = input.transcript;
  const action = input.mode === 'sample'
    ? ids.get('interview-sample-btn').dispatch('click')
    : ids.get('interview-form').dispatch('submit');
  const loading = {
    text: visibleText(root),
    disabled: ids.get('interview-analyze-btn').disabled,
  };
  resolveFetch({ok: true, status: 200, json: async () => input.response});
  await action;
  process.stdout.write(JSON.stringify({
    requests, errors, loading,
    error: ids.get('interview-error').textContent,
    resultHidden: ids.get('interview-result').hidden,
    result: visibleText(ids.get('interview-result')),
    candidates: visibleText(ids.get('interview-candidates')),
    visible: visibleText(root),
  }));
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
"""


def ui_response(transcript, raw, source):
    """UI 的固定 HTTP 回應只來自手算表，不呼叫尚未實作的 sample/analyze。"""
    originals = {c["title"]: c for c in raw["candidates"]}
    candidates = []
    for rank, row in enumerate(EXPECTED, 1):
        title, cases, minutes, ratio, types, action, integrated, evaluation = row
        candidate = deepcopy(originals[title])
        candidate.update({
            "rank": rank, "evaluation": deepcopy(evaluation),
            "facts": {"department": DEPARTMENT, "monthly_cases": cases,
                      "minutes_per_case": minutes, "expected_saving_ratio": ratio,
                      "data_types": types, "external_model": title == "初審意見起草",
                      "ai_action": action, "customer_facing": False,
                      "system_integration": integrated},
            "evidence": {k: v["quote"] for k, v in originals[title]["facts"].items()},
            "followups": [] if cases is not None else [{"field": "monthly_cases", "text": MONTHLY_QUESTION}],
        })
        candidates.append(candidate)
    result = {"source": source, "warnings": [], "candidates": candidates}
    return {"transcript": transcript, "result": result} if source == "sample" else result


@pytest.mark.parametrize("mode", ["sample", "analyze"])
def test_t8_node_executes_fetch_and_renders_four_titles_without_errors(transcript, raw, mode):
    """元素 id 見模組 docstring；讀真實 HTML，執行 interview.js 與按鈕/表單事件。"""
    page = DomParser()
    page.feed((ROOT / "web/static/interview.html").read_text(encoding="utf-8"))
    script = (ROOT / "web/static/interview.js").read_text(encoding="utf-8")
    node = shutil.which("node")
    assert node, "驗收環境需要 Node.js"
    completed = subprocess.run(
        [node, "-e", NODE_RUNNER], input=json.dumps({
            "dom": page.root, "script": script, "transcript": transcript, "mode": mode,
            "response": ui_response(transcript, raw, "sample" if mode == "sample" else "llm"),
        }, ensure_ascii=False), text=True, capture_output=True, timeout=5, check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert not completed.stderr, completed.stderr
    state = json.loads(completed.stdout)
    assert state["error"] == "", f"流程的例外被顯示在畫面：{state['error']}"
    assert state["errors"] == []
    assert len(state["requests"]) == 1
    request = state["requests"][0]
    if mode == "sample":
        assert request["url"] == "/api/interview/sample"
        assert (request.get("options") or {}).get("method", "GET") == "GET"
        assert "人工整理範例，非 AI 即時輸出" in state["visible"]
    else:
        assert request["url"] == "/api/interview"
        assert request["options"]["method"] == "POST"
        assert json.loads(request["options"]["body"]) == {"transcript": transcript}
        assert "分析中…" in state["loading"]["text"]
        assert state["loading"]["disabled"]
    assert not state["resultHidden"]
    positions = []
    for row in EXPECTED:
        assert row[0] in state["result"]
        positions.append(state["candidates"].index(row[0]))
    assert positions == sorted(positions)
    assert MONTHLY_QUESTION in state["candidates"]
    for label in ("原句", "場景", "風險", "會簽", "阻擋", "象限", "下次訪談要問"):
        assert label in state["candidates"]


def test_t8_page_labels_navigation_assets_and_safe_rendering():
    html = (ROOT / "web/static/interview.html").read_text(encoding="utf-8")
    script = (ROOT / "web/static/interview.js").read_text(encoding="utf-8")
    index = (ROOT / "web/static/index.html").read_text(encoding="utf-8")
    for label in ("虛構訪談", "看範例結果", "用 AI 分析"):
        assert label in html
    assert "人工整理範例，非 AI 即時輸出" in html + script
    assert "interview.js" in html and "interview.css" in html
    assert (ROOT / "web/static/interview.css").is_file()
    assert re.search(r'<a\b[^>]*href=["\']/?interview\.html["\']', index)
    assert re.search(r"\.textContent\s*=", script)
    assert "createElementNS" in script
    assert not re.search(r"\.(?:innerHTML|outerHTML)\s*=|\.insertAdjacentHTML\s*\(|document\.write\s*\(", script)
