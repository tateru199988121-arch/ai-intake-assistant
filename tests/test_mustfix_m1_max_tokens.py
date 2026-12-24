"""M-1（PR #1 複審必修）：max_tokens 不得切斷訪談分析；被截斷的回應不得當成正常結果。

期望值推導（不取自系統輸出）：
- knowledge/interview_sample.json 是 4 案訪談範例的輸出。複審以 tiktoken o200k_base 計算，
  壓縮 JSON 為 1,102 tokens、縮排格式為 1,538 tokens，皆大於舊上限 1,024。
- 因此：訪談請求送出的 max_tokens 必須 >= 1,538（需求 A 訪談最多 6 個痛點，故再留餘裕，
  下限取 4,096）；模型輸出被截斷（finish_reason=length／stop_reason=max_tokens）要視為失敗，
  走既有退回流程（不得以 llm 來源、無警告輸出）。
"""

from io import BytesIO
import json
import urllib.request

import pytest

from agent.interview import SAMPLE_JSON_PATH, SAMPLE_MD_PATH, analyze
from agent.llm import AnthropicClient, OpenAIClient
from agent.qa import answer as qa_answer
from agent.session import Session
from core.retrieval import Section

SAMPLE_OUTPUT_TOKENS = 1538  # 複審以 tiktoken o200k_base 計算的縮排格式 token 數
P05 = Section("P05", "聯徵資料限制", "聯徵資料不得送往外部雲端模型。")


def _sample_output_text() -> str:
    raw = json.loads(SAMPLE_JSON_PATH.read_text(encoding="utf-8"))
    return json.dumps(raw, ensure_ascii=False, indent=2)


def _fake_openai_server(monkeypatch, content: str, needed_tokens: int):
    """模擬 OpenAI：模型要輸出 needed_tokens 個 token；上限不足就截斷並回 finish_reason=length。"""
    seen: list[dict] = []

    def fake_urlopen(req, *, timeout):
        payload = json.loads(req.data.decode("utf-8"))
        seen.append(payload)
        limit = payload.get("max_tokens")
        if limit is not None and limit < needed_tokens:
            cut = content[: max(1, int(len(content) * limit / needed_tokens))]
            body = {"choices": [{"message": {"content": cut}, "finish_reason": "length"}]}
        else:
            body = {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
        return BytesIO(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return seen


def test_m1_interview_sample_four_cases_not_truncated_with_real_client(monkeypatch):
    """4 案範例輸出需 1,538 tokens；經真實 OpenAIClient 的 analyze() 必須拿到 4 個候選。"""
    seen = _fake_openai_server(monkeypatch, _sample_output_text(), SAMPLE_OUTPUT_TOKENS)
    client = OpenAIClient("fake-key", "gpt-4o-mini", "https://llm.invalid")
    transcript = SAMPLE_MD_PATH.read_text(encoding="utf-8")

    result = analyze(transcript, llm=client)

    assert seen[0]["max_tokens"] >= 4096
    assert len(result["candidates"]) == 4
    assert result["source"] == "llm"


def test_m1_anthropic_interview_request_limit_covers_sample(monkeypatch):
    seen: list[dict] = []

    def fake_urlopen(req, *, timeout):
        seen.append(json.loads(req.data.decode("utf-8")))
        body = {"content": [{"type": "text", "text": _sample_output_text()}], "stop_reason": "end_turn"}
        return BytesIO(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = AnthropicClient("fake-key", "claude-sonnet-4", "https://llm.invalid")
    result = analyze(SAMPLE_MD_PATH.read_text(encoding="utf-8"), llm=client)

    assert seen[0]["max_tokens"] >= 4096
    assert len(result["candidates"]) == 4


def test_m1_interview_truncated_response_is_failure_not_silent(monkeypatch):
    """模型仍被截斷（finish_reason=length）時，不得當作正常分析結果。"""
    _fake_openai_server(monkeypatch, _sample_output_text(), needed_tokens=10**6)
    client = OpenAIClient("fake-key", "gpt-4o-mini", "https://llm.invalid")
    result = analyze(SAMPLE_MD_PATH.read_text(encoding="utf-8"), llm=client)

    assert result["source"] == "none"
    assert result["candidates"] == []
    assert result["warnings"]


@pytest.mark.parametrize(
    ("client_cls", "body"),
    [
        (OpenAIClient, {"choices": [{"message": {"content": "一、問題陳述：人工耗"}, "finish_reason": "length"}]}),
        (AnthropicClient, {"content": [{"type": "text", "text": "一、問題陳述：人工耗"}], "stop_reason": "max_tokens"}),
    ],
)
def test_m1_truncated_report_summary_falls_back_to_template(monkeypatch, client_cls, body):
    """摘要被切在句中，不得以 narrative_source=llm、warnings=[] 輸出。"""
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda req, *, timeout: BytesIO(json.dumps(body).encode("utf-8"))
    )
    session = Session("內部規章查詢", "翻找耗時", llm=client_cls("k", "m", "https://llm.invalid"))
    report = session.report()

    assert report["narrative_source"] == "template"
    assert report["warnings"]


def test_m1_truncated_qa_answer_falls_back_to_extract(monkeypatch):
    body = {"choices": [{"message": {"content": '{"answer": "不得送'}, "finish_reason": "length"}]}
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda req, *, timeout: BytesIO(json.dumps(body).encode("utf-8"))
    )
    client = OpenAIClient("k", "m", "https://llm.invalid")
    result = qa_answer("聯徵資料可以送外部雲端模型嗎？", [P05], llm=client)

    assert result["source"] == "extract"
    assert result["warnings"]


@pytest.mark.parametrize(("user_setting", "expected"), [(1024, 4096), (8192, 8192)])
def test_m1_interview_limit_is_max_of_user_setting_and_4096(monkeypatch, user_setting, expected):
    """訪談上限 = max(使用者 LLM_MAX_TOKENS, 4096)：設定更大時不得被蓋成 4096。"""
    seen = _fake_openai_server(monkeypatch, _sample_output_text(), SAMPLE_OUTPUT_TOKENS)
    client = OpenAIClient("k", "m", "https://llm.invalid", max_tokens=user_setting)
    analyze(SAMPLE_MD_PATH.read_text(encoding="utf-8"), llm=client)

    assert seen[0]["max_tokens"] == expected
