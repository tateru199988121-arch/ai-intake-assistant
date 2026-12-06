"""以假 LLM 驗證 A1–A6、P2、L1；全程禁止建立網路連線。"""

from collections import deque
from dataclasses import asdict, is_dataclass
import json
import socket
import traceback
import urllib.error
import urllib.request

import pytest

from agent.llm import from_env
from agent.session import Session, parse_facts


ENV_NAMES = (
    "LLM_PROVIDER",
    "LLM_API_KEY",
    "LLM_MODEL",
    "LLM_BASE_URL",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
)
ANSWERS = [
    ("department", "業務"),
    ("monthly_cases", 300),
    ("minutes_per_case", 12.0),
    ("expected_saving_ratio", 0.5),
    ("data_types", ["public"]),
    ("external_model", False),
    ("ai_action", "suggest"),
    ("customer_facing", False),
    ("system_integration", False),
]
LOW_EVALUATION = {
    "risk_level": "low",
    "risk_rules": [],
    "departments": ["業務", "資訊"],
    "pending": [],
    "blockers": [],
    "checklist": ["C4"],
    "monthly_hours": 30.0,
    "annual_hours": 360.0,
    "quadrant": "優先試點",
}


class FakeLLM:
    """只提供需求 L1 的 complete 介面，記錄輸入並依序回覆或丟例外。"""

    def __init__(self, *responses):
        self.responses = deque(responses)
        self.calls = []

    def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        if not self.responses:
            raise AssertionError("假 LLM 沒有預設的下一筆回覆")
        response = self.responses.popleft()
        if isinstance(response, Exception):
            raise response
        return response


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)

    def deny_network(*args, **kwargs):
        raise AssertionError("測試禁止網路連線")

    monkeypatch.setattr(socket.socket, "connect", deny_network)
    monkeypatch.setattr(socket.socket, "connect_ex", deny_network)
    monkeypatch.setattr(urllib.request, "urlopen", deny_network)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", deny_network)


def facts_snapshot(facts):
    snapshot = asdict(facts) if is_dataclass(facts) else dict(facts)
    if snapshot.get("data_types") is not None:
        snapshot["data_types"] = tuple(snapshot["data_types"])
    return snapshot


def facts_dict(session):
    return facts_snapshot(session.state()["facts"])


def completed_session(llm=None):
    session = Session("文件分類", "人工整理耗時", llm=llm)
    for field, value in ANSWERS:
        session.answer(field, value)
    return session


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("department", "業務"),
        ("monthly_cases", 0),
        ("monthly_cases", 300),
        ("minutes_per_case", 0.0),
        ("minutes_per_case", 7.5),
        ("minutes_per_case", 12),
        ("expected_saving_ratio", 0),
        ("expected_saving_ratio", 0.5),
        ("expected_saving_ratio", 1),
        ("data_types", ["public"]),
        ("data_types", ["public", "internal", "personal", "credit_bureau", "trade_secret"]),
        ("external_model", False),
        ("external_model", True),
        ("ai_action", "suggest"),
        ("ai_action", "draft"),
        ("ai_action", "execute"),
        ("customer_facing", False),
        ("customer_facing", True),
        ("system_integration", False),
        ("system_integration", True),
    ],
)
def test_parse_accepts_valid_fields_and_range_endpoints(field, value):
    """A1、Facts：件數/分鐘≥0、比例含0與1、資料種類五選至少一、三動作及真正bool皆有效。"""
    clean, rejected = parse_facts({field: value})
    assert rejected == []
    assert set(clean) == {field}
    if field == "data_types":
        assert tuple(clean[field]) == tuple(value)
    else:
        assert clean[field] == value
    if field in {"external_model", "customer_facing", "system_integration"}:
        assert type(clean[field]) is bool
    if field == "monthly_cases":
        assert type(clean[field]) is int


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("department", 123),
        ("monthly_cases", True),
        ("monthly_cases", False),
        ("monthly_cases", -1),
        ("monthly_cases", 1.5),
        ("monthly_cases", "300"),
        ("minutes_per_case", True),
        ("minutes_per_case", False),
        ("minutes_per_case", -0.1),
        ("minutes_per_case", "12"),
        ("expected_saving_ratio", True),
        ("expected_saving_ratio", False),
        ("expected_saving_ratio", -0.01),
        ("expected_saving_ratio", 1.01),
        ("expected_saving_ratio", "0.5"),
        ("data_types", []),
        ("data_types", "public"),
        ("data_types", ["public", "unknown"]),
        ("data_types", ["public", 1]),
        ("external_model", "是"),
        ("external_model", 1),
        ("external_model", 0),
        ("ai_action", "approve"),
        ("ai_action", 1),
        ("customer_facing", "false"),
        ("customer_facing", 1),
        ("system_integration", "否"),
        ("system_integration", 0),
        ("title", "不可由抽取更新標題"),
        ("pain", "不可由抽取更新痛點"),
        ("risk_level", "low"),
    ],
)
def test_parse_rejects_wrong_types_ranges_and_unknown_keys(field, value):
    """A1：逐列違反型別、範圍或白名單；bool雖繼承int仍拒絕，中文字不轉bool，僅拒該鍵。"""
    clean, rejected = parse_facts({field: value})
    assert clean == {}
    assert rejected == [field]


def test_parse_ignores_null_and_keeps_valid_fields_in_mixed_input():
    """A1：null直接忽略，0件與False有效；-1分鐘與未知鍵各拒絕一次，不影響有效欄位。"""
    clean, rejected = parse_facts(
        {
            "department": None,
            "monthly_cases": 0,
            "external_model": False,
            "minutes_per_case": -1,
            "unexpected": "value",
        }
    )
    assert clean == {"monthly_cases": 0, "external_model": False}
    assert set(rejected) == {"minutes_per_case", "unexpected"}
    assert len(rejected) == 2


def test_parse_all_null_required_fields_are_ignored():
    """A1：九個必填鍵的null全部忽略，沒有有效值也沒有拒絕鍵。"""
    assert parse_facts({field: None for field, _ in ANSWERS}) == ({}, [])


@pytest.mark.parametrize("with_llm", [False, True])
def test_session_mode_and_initial_facts(with_llm):
    """A2、A5：未傳LLM為offline，傳只具complete的物件為llm；建立時只知道title/pain。"""
    llm = FakeLLM() if with_llm else None
    session = Session("文件分類", "人工整理耗時", llm=llm)
    state = session.state()
    assert state["mode"] == ("llm" if with_llm else "offline")
    facts = facts_dict(session)
    assert facts["title"] == "文件分類"
    assert facts["pain"] == "人工整理耗時"
    assert all(facts[field] is None for field, _ in ANSWERS)
    assert state["evaluation"]["risk_level"] == "unknown"
    if llm is not None:
        assert llm.calls == []


@pytest.mark.parametrize(
    ("field", "value"),
    [("monthly_cases", True), ("expected_saving_ratio", 1.1), ("external_model", "是"), ("other", 1)],
)
def test_invalid_answer_leaves_all_facts_unchanged(field, value):
    """A3、A1：bool件數、超界比例、字串bool及未知鍵均須ValueError，已有300件與其他事實不變。"""
    session = Session("文件分類", "人工整理耗時")
    session.answer("monthly_cases", 300)
    before = facts_dict(session)
    with pytest.raises(ValueError):
        session.answer(field, value)
    assert facts_dict(session) == before


def test_valid_answer_updates_fact_and_evaluation():
    """A3、A5、H3：answer設定execute後該事實已知，即使其他欄位缺漏仍high、H3。"""
    session = Session("文件分類", "人工整理耗時")
    session.answer("ai_action", "execute")
    state = session.state()
    assert facts_dict(session)["ai_action"] == "execute"
    assert "ai_action" not in state["missing"]
    assert state["evaluation"]["risk_level"] == "high"
    assert state["evaluation"]["risk_rules"] == ["H3"]


def test_state_questions_follow_required_order_and_have_options():
    """A5、M1：按九欄依序追問；種類/動作/bool提供合法選項，text/number無選項，填完月30年360。"""
    session = Session("文件分類", "人工整理耗時")
    expected_questions = [
        ("department", "text", set()),
        ("monthly_cases", "number", set()),
        ("minutes_per_case", "number", set()),
        ("expected_saving_ratio", "number", set()),
        ("data_types", "multi", {"public", "internal", "personal", "credit_bureau", "trade_secret"}),
        ("external_model", "bool", {False, True}),
        ("ai_action", "choice", {"suggest", "draft", "execute"}),
        ("customer_facing", "bool", {False, True}),
        ("system_integration", "bool", {False, True}),
    ]
    for index, (field, kind, options) in enumerate(expected_questions):
        state = session.state()
        assert {"facts", "missing", "question", "evaluation", "mode"} <= set(state)
        assert state["missing"] == [name for name, _ in ANSWERS[index:]]
        question = state["question"]
        assert {"field", "text", "type", "options"} <= set(question)
        assert question["field"] == field
        assert question["type"] == kind
        assert isinstance(question["text"], str) and question["text"].strip()
        assert isinstance(question["options"], list)
        assert {option["value"] for option in question["options"]} == options
        assert len(question["options"]) == len(options)
        for option in question["options"]:
            assert isinstance(option["label"], str) and option["label"].strip()
            if kind == "bool":
                assert type(option["value"]) is bool
        session.answer(field, ANSWERS[index][1])
    state = session.state()
    assert state["missing"] == []
    assert state["question"] is None
    assert state["evaluation"] == LOW_EVALUATION


def test_offline_say_raises_without_changing_facts():
    """A4：offline沒有抽取能力，say應ValueError且九欄仍缺漏。"""
    session = Session("文件分類", "人工整理耗時")
    before = facts_dict(session)
    with pytest.raises(ValueError):
        session.say("每月300件")
    assert facts_dict(session) == before


def test_say_fills_only_unknown_fields_and_reports_rejections():
    """A4、A1：0件與False是已知值不可覆寫；只補業務/draft，拒絕-1分鐘與未知risk_level。"""
    llm = FakeLLM(
        json.dumps(
            {
                "department": "業務",
                "monthly_cases": 999,
                "external_model": True,
                "ai_action": "draft",
                "minutes_per_case": -1,
                "risk_level": "low",
                "customer_facing": None,
            }
        )
    )
    session = Session("文件分類", "人工整理耗時", llm=llm)
    session.answer("monthly_cases", 0)
    session.answer("external_model", False)
    before = facts_dict(session)
    result = session.say("業務部想用AI草擬")
    assert result["ok"] is True
    assert set(result["filled"]) == {"department", "ai_action"}
    assert len(result["filled"]) == 2
    assert set(result["rejected"]) == {"minutes_per_case", "risk_level"}
    assert len(result["rejected"]) == 2
    assert result["redacted"] == 0
    assert facts_dict(session) == {**before, "department": "業務", "ai_action": "draft"}
    assert len(llm.calls) == 1


@pytest.mark.parametrize(
    "response",
    ["不是 JSON", '{"monthly_cases": 300', "[]", "null", '"文字"', RuntimeError("LLM無法服務")],
)
def test_say_handles_invalid_json_objects_and_exceptions_atomically(response):
    """A4：非JSON、破損JSON、非物件JSON或LLM例外均回ok=False，已知與未知事實全部不變。"""
    llm = FakeLLM(response)
    session = Session("文件分類", "人工整理耗時", llm=llm)
    session.answer("monthly_cases", 300)
    before = facts_dict(session)
    result = session.say("每件12分鐘")
    assert result["ok"] is False
    assert facts_dict(session) == before
    assert len(llm.calls) == 1


def test_say_redacts_every_user_text_before_llm():
    """P1/P2、A4：本次訊息含證號/手機/email共3次；標題、痛點、已知部門亦不得把原個資送LLM。"""
    llm = FakeLLM("{}")
    session = Session("A123456789 分類", "請聯絡0912-345-678", llm=llm)
    session.answer("department", "窗口 demo@example.com")
    result = session.say("A123456789、0912345678、demo@example.com 想改善流程")
    assert result["ok"] is True
    assert result["filled"] == []
    assert result["redacted"] == 3
    assert len(llm.calls) == 1
    system, user = llm.calls[0]
    assert isinstance(system, str) and isinstance(user, str)
    assert user.strip()
    sent = system + user
    for private in ("A123456789", "0912345678", "0912-345-678", "demo@example.com"):
        assert private not in sent


def test_offline_report_uses_template_with_calculated_evaluation():
    """A6、E/Q：offline用template，300×12×.5÷60=30、年360且low，故優先試點。"""
    session = completed_session()
    report = session.report()
    assert {"narrative", "narrative_source", "warnings", "evaluation", "facts"} <= set(report)
    assert report["narrative_source"] == "template"
    assert isinstance(report["narrative"], str) and report["narrative"].strip()
    assert report["warnings"] == []
    assert report["evaluation"] == LOW_EVALUATION
    assert facts_snapshot(report["facts"]) == facts_dict(session)


def test_llm_report_accepts_all_supported_numbers():
    """A6、N1：允許300件、12分鐘、比例.5、50%、月30、年360及固定12，故無數字警告。"""
    narrative = "每月300件，每件12分鐘，比例0.5即50%，月省30小時，12個月共360小時。"
    llm = FakeLLM(narrative)
    session = completed_session(llm)
    before = facts_dict(session)
    report = session.report()
    assert report["narrative_source"] == "llm"
    assert isinstance(report["narrative"], str) and report["narrative"].strip()
    assert report["warnings"] == []
    assert report["evaluation"] == LOW_EVALUATION
    assert facts_dict(session) == before
    assert len(llm.calls) == 1


def test_llm_report_allows_fixed_twelve_without_benefit_inputs():
    """A6：全缺數值時仍允許常數12，敘述12個月不應產生不支援數字警告。"""
    llm = FakeLLM("以12個月觀察流程。")
    report = Session("文件分類", "人工整理耗時", llm=llm).report()
    assert report["narrative_source"] == "llm"
    assert report["warnings"] == []
    assert report["evaluation"]["monthly_hours"] is None
    assert report["evaluation"]["annual_hours"] is None
    assert len(llm.calls) == 1


def test_llm_report_warns_about_unsupported_numbers():
    """A6、N1：allowed為300/12/.5/50/30/360；98765及4,321.5不在其中，兩者須進warnings。"""
    llm = FakeLLM("預估98765小時，另有4,321.5件；每月省30小時。")
    session = completed_session(llm)
    before = facts_dict(session)
    report = session.report()
    assert report["narrative_source"] == "llm"
    assert report["warnings"]
    warnings_text = json.dumps(report["warnings"], ensure_ascii=False)
    assert "98765" in warnings_text
    assert "4,321.5" in warnings_text
    assert report["evaluation"] == LOW_EVALUATION
    assert facts_dict(session) == before
    assert len(llm.calls) == 1


def test_llm_report_falls_back_to_template_on_exception():
    """A6：寫敘述時LLM丟例外，改用非空template並警告，月30年360評估及事實不變。"""
    llm = FakeLLM(RuntimeError("LLM無法服務"))
    session = completed_session(llm)
    before = facts_dict(session)
    report = session.report()
    assert report["narrative_source"] == "template"
    assert isinstance(report["narrative"], str) and report["narrative"].strip()
    assert report["warnings"]
    assert report["evaluation"] == LOW_EVALUATION
    assert facts_dict(session) == before
    assert len(llm.calls) == 1


def test_report_redacts_title_pain_and_fact_text_before_llm():
    """P2、A6：標題證號、痛點手機、部門email都是使用者文字，送出system/user均不可含原值。"""
    llm = FakeLLM("建議先盤點流程，保留人工覆核。")
    session = Session("A123456789 分類", "聯絡0912-345-678", llm=llm)
    session.answer("department", "demo@example.com")
    report = session.report()
    assert report["narrative_source"] == "llm"
    assert len(llm.calls) == 1
    system, user = llm.calls[0]
    assert isinstance(system, str) and isinstance(user, str)
    assert user.strip()
    sent = system + user
    for private in ("A123456789", "0912-345-678", "0912345678", "demo@example.com"):
        assert private not in sent


@pytest.mark.parametrize(
    "settings",
    [
        {},
        {"LLM_PROVIDER": "openai", "LLM_MODEL": "fake-model"},
        {"LLM_PROVIDER": "anthropic", "LLM_API_KEY": "fake-secret"},
        {"LLM_PROVIDER": "openai", "LLM_MODEL": "fake-model", "LLM_API_KEY": ""},
        {"LLM_PROVIDER": "anthropic", "LLM_MODEL": "", "LLM_API_KEY": "fake-secret"},
    ],
)
def test_from_env_returns_none_if_key_or_model_is_missing(monkeypatch, settings):
    """L1：清空環境後，key或model任一缺漏/空值皆無可用LLM，回None且不連網。"""
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    assert from_env() is None


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_from_env_builds_complete_interface_without_exposing_key(monkeypatch, capsys, caplog, provider):
    """L1：兩種provider具key/model時提供complete；假urllib錯誤含金鑰也不得透過例外或日誌洩漏。"""
    secret = "fake-secret-for-test-only"
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv("LLM_API_KEY", secret)
    monkeypatch.setenv("LLM_MODEL", "fake-model")
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.invalid")
    attempted = []

    def failed_request(*args, **kwargs):
        attempted.append(True)
        raise urllib.error.HTTPError(
            "https://llm.invalid", 401, f"invalid key: {secret}", {}, None
        )

    monkeypatch.setattr(urllib.request, "urlopen", failed_request)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", failed_request)
    llm = from_env()
    assert llm is not None
    assert callable(llm.complete)
    exception_text = ""
    result = ""
    try:
        result = llm.complete("測試系統訊息", "測試使用者訊息")
    except Exception as exc:
        exception_text = "".join(traceback.format_exception(exc))
    captured = capsys.readouterr()
    assert attempted
    assert secret not in exception_text
    assert secret not in str(result)
    assert secret not in captured.out + captured.err + caplog.text
