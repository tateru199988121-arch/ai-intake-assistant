"""AI-05 驗收測試：無效 LLM_PROVIDER 報錯、token/成本/延遲觀測、OpenAI 參數、Retry-After 與指數退避。"""

from email.message import Message
from io import BytesIO
import json
import logging
import math
import time
import urllib.error
import urllib.request

import pytest

from agent.llm import AnthropicClient, OpenAIClient, from_env


def test_ai05_invalid_llm_provider_raises_value_error_and_logs(monkeypatch, caplog):
    """AI-05：LLM_PROVIDER 拼錯（如 open_ai）不得靜默回傳 None，必須記錯誤日誌並拋出 ValueError 且不洩漏金鑰。"""
    secret = "sk-super-secret-do-not-leak"
    monkeypatch.setenv("LLM_PROVIDER", "open_ai")
    monkeypatch.setenv("LLM_API_KEY", secret)
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")

    with caplog.at_level(logging.ERROR):
        with pytest.raises(ValueError, match="open_ai"):
            from_env()

    assert "open_ai" in caplog.text
    assert secret not in caplog.text


def test_ai05_openai_payload_includes_temperature_and_max_tokens(monkeypatch):
    """AI-05：OpenAIClient 請求 payload 須明確設定 temperature 與 max_tokens。"""
    captured_payload: list[dict] = []

    def fake_urlopen(req, *, timeout):
        captured_payload.append(json.loads(req.data.decode("utf-8")))
        resp = {"choices": [{"message": {"content": "ok"}}]}
        return BytesIO(json.dumps(resp).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = OpenAIClient("fake-key", "gpt-4o-mini", "https://llm.invalid")
    assert client.complete("sys", "usr") == "ok"

    assert len(captured_payload) == 1
    payload = captured_payload[0]
    assert isinstance(payload.get("temperature"), (int, float))
    assert 0.0 <= payload["temperature"] <= 1.0
    assert isinstance(payload.get("max_tokens"), int)
    assert payload["max_tokens"] > 0


@pytest.mark.parametrize(
    ("client_cls", "model", "response_body", "expected_cost"),
    [
        (
            OpenAIClient,
            "gpt-4o-mini",
            {
                "choices": [{"message": {"content": "回答"}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 500, "total_tokens": 1500},
            },
            # 手算定價：gpt-4o-mini input $0.15/1M, output $0.60/1M
            # (1000 * 0.15 + 500 * 0.60) / 1_000_000 = 0.00045
            0.00045,
        ),
        (
            AnthropicClient,
            "claude-3-5-haiku-latest",
            {
                "content": [{"type": "text", "text": "回答"}],
                "usage": {"input_tokens": 1000, "output_tokens": 500},
            },
            # 手算定價：claude-3-5-haiku input $0.80/1M, output $4.00/1M
            # (1000 * 0.80 + 500 * 4.00) / 1_000_000 = 0.0028
            0.0028,
        ),
        (
            OpenAIClient,
            "unknown-custom-model",
            {
                "choices": [{"message": {"content": "回答"}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 500, "total_tokens": 1500},
            },
            None,
        ),
    ],
)
def test_ai05_records_latency_tokens_and_estimated_cost(
    monkeypatch, caplog, client_cls, model, response_body, expected_cost
):
    """AI-05：每次成功呼叫均紀錄 latency_ms、token 用量與估算成本，且日誌不含金鑰與使用者內容。"""
    secret = "fake-secret-token"

    def fake_urlopen(req, *, timeout):
        return BytesIO(json.dumps(response_body).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = client_cls(secret, model, "https://llm.invalid")

    with caplog.at_level(logging.INFO):
        assert client.complete("sys", "sensitive-user-prompt") == "回答"

    metrics = client.last_metrics
    assert metrics is not None
    assert metrics.model == model
    assert metrics.input_tokens == 1000
    assert metrics.output_tokens == 500
    assert metrics.total_tokens == 1500
    assert metrics.latency_ms >= 0.0
    if expected_cost is None:
        assert metrics.estimated_cost_usd is None
    else:
        assert metrics.estimated_cost_usd is not None
        assert math.isclose(metrics.estimated_cost_usd, expected_cost, rel_tol=1e-9)

    assert len(client.metrics_history) == 1
    assert "latency_ms" in caplog.text
    assert secret not in caplog.text
    assert "sensitive-user-prompt" not in caplog.text


def test_ai05_retry_respects_retry_after_header(monkeypatch):
    """AI-05：收到 HTTP 429 並附帶 Retry-After 秒數標頭時，應依標頭秒數等待重試。"""
    sleeps: list[float] = []
    monkeypatch.setattr(time, "sleep", sleeps.append)
    calls = [0]

    def fake_urlopen(req, *, timeout):
        calls[0] += 1
        if calls[0] == 1:
            hdrs = Message()
            hdrs["Retry-After"] = "3"
            raise urllib.error.HTTPError("https://llm.invalid", 429, "rate limit", hdrs, BytesIO(b""))
        return BytesIO(json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = OpenAIClient("fake-key", "gpt-4o-mini", "https://llm.invalid")
    assert client.complete("sys", "usr") == "ok"
    assert sleeps == [3.0]


def test_ai05_configurable_exponential_backoff_and_jitter(monkeypatch):
    """AI-05：啟用 retry_backoff=2.0 與 retry_jitter=0.5 時，兩次重試等待分別落於 [2.0,2.5] 與 [4.0,4.5]。"""
    sleeps: list[float] = []
    monkeypatch.setattr(time, "sleep", sleeps.append)
    calls = [0]

    def fake_urlopen(req, *, timeout):
        calls[0] += 1
        if calls[0] <= 2:
            raise urllib.error.HTTPError("https://llm.invalid", 503, "busy", Message(), BytesIO(b""))
        return BytesIO(json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = OpenAIClient(
        "fake-key",
        "gpt-4o-mini",
        "https://llm.invalid",
        retry_backoff=2.0,
        retry_jitter=0.5,
    )
    assert client.complete("sys", "usr") == "ok"
    assert len(sleeps) == 2
    assert 2.0 <= sleeps[0] <= 2.5
    assert 4.0 <= sleeps[1] <= 4.5
