"""LLM 介面（docs/需求.md L1、L2）。"""

from dataclasses import dataclass
import inspect
import json
import logging
import os
import random
import threading
import time
from typing import Any
import urllib.error
import urllib.request

DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_ANTHROPIC_BASE_URL = "https://api.anthropic.com"
REQUEST_TIMEOUT_SECONDS = 60
MAX_RETRIES = 2
RETRY_DELAY_SECONDS = 2
MAX_RETRY_AFTER_SECONDS = 60.0
DEFAULT_TEMPERATURE = 0.2
DEFAULT_MAX_TOKENS = 1024
# 訪談分析最多 6 個痛點、每個 9 欄位加原句；4 案範例即需約 1,538 tokens，故放大上限。
INTERVIEW_MAX_TOKENS = 4096
MAX_METRICS_HISTORY = 500
RETRYABLE_HTTP_CODES = frozenset({429, 500, 502, 503, 504})

# 參考定價表（美元 / 百萬 token，依常見模型前綴比對；僅供成本估算參考）
_MODEL_PRICING_PER_MILLION: tuple[tuple[str, tuple[float, float]], ...] = (
    ("gpt-4o-mini", (0.15, 0.60)),
    ("gpt-4o", (2.50, 10.00)),
    ("gpt-4.1-mini", (0.40, 1.60)),
    ("gpt-4.1-nano", (0.10, 0.40)),
    ("gpt-4.1", (2.00, 8.00)),
    ("claude-3-5-haiku", (0.80, 4.00)),
    ("claude-3-5-sonnet", (3.00, 15.00)),
    ("claude-3-7-sonnet", (3.00, 15.00)),
    ("claude-haiku-4", (0.80, 4.00)),
    ("claude-sonnet-4", (3.00, 15.00)),
    ("gemini-2.0-flash", (0.10, 0.40)),
    ("gemini-2.5-flash", (0.15, 0.60)),
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LLMCallMetrics:
    """單次 LLM 呼叫之觀測指標（不含任何機密或使用者內容）。"""

    provider: str
    model: str
    latency_ms: float
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    estimated_cost_usd: float | None = None


def estimate_cost_usd(
    model: str, input_tokens: int | None, output_tokens: int | None
) -> float | None:
    """依參考定價表估算單次呼叫美元成本；未知模型或缺少 token 數回傳 None。"""
    if input_tokens is None or output_tokens is None:
        return None
    normalized = model.strip().lower()
    for prefix, (in_rate, out_rate) in _MODEL_PRICING_PER_MILLION:
        if normalized.startswith(prefix):
            return (input_tokens * in_rate + output_tokens * out_rate) / 1_000_000.0
    return None


def _parse_non_negative_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def _parse_retry_after(exc: urllib.error.HTTPError) -> float | None:
    headers = getattr(exc, "headers", None)
    if headers is None:
        return None
    raw = headers.get("Retry-After")
    if raw is None:
        return None
    try:
        seconds = float(str(raw).strip())
    except ValueError:
        return None
    if seconds < 0:
        return None
    return min(seconds, MAX_RETRY_AFTER_SECONDS)


def _shrink_socket_timeout(resp: Any, remaining: float) -> None:
    """把 socket 逾時改成剩餘時間（上限為單次逾時），避免多等舊逾時值，也不吃掉重試時間。

    取用私有屬性 resp.fp.raw._sock；取不到（例如測試用的假回應）時略過，
    所以必須有真實 socket 的測試（tests/test_mustfix_r2_1_real_socket.py）守住。
    """
    try:
        resp.fp.raw._sock.settimeout(max(0.001, min(float(REQUEST_TIMEOUT_SECONDS), remaining)))
    except AttributeError:
        return


def _read_with_deadline(resp: Any, deadline: float | None) -> str:
    """逐段讀取回應並檢查總 deadline，每次讀取前把 socket 逾時縮為剩餘時間。

    使用 read1（有資料就返回），不用 read(n)（會等到湊滿才返回）。
    注意：urlopen() 接收標頭階段仍只有單次 socket 逾時（慢送標頭無法保證準時），不在此函式涵蓋範圍。
    """
    chunks: list[bytes] = []
    while True:
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("LLM 請求超過總逾時上限")
            _shrink_socket_timeout(resp, remaining)
        chunk = resp.read1(8192)
        if not chunk:
            break
        chunks.append(chunk)
    if deadline is not None and time.monotonic() > deadline:
        raise TimeoutError("LLM 請求超過總逾時上限")
    return b"".join(chunks).decode("utf-8")


class _BaseHTTPClient:
    _provider_name = "unknown"

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        *,
        temperature: float = DEFAULT_TEMPERATURE,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        retry_backoff: float = 1.0,
        retry_jitter: float = 0.0,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._temperature = float(temperature)
        self._max_tokens = int(max_tokens)
        self._retry_backoff = max(1.0, float(retry_backoff))
        self._retry_jitter = max(0.0, float(retry_jitter))
        self._metrics_lock = threading.Lock()
        self.last_metrics: LLMCallMetrics | None = None
        self.metrics_history: list[LLMCallMetrics] = []

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(model={self._model!r}, base_url={self._base_url!r})"

    def _effective_max_tokens(self, requested: int | None) -> int:
        """用途要求的最低輸出上限與使用者設定取較大者，不蓋掉更大的 LLM_MAX_TOKENS。"""
        if requested is None:
            return self._max_tokens
        return max(self._max_tokens, requested)

    def _sanitize(self, message: str) -> str:
        if self._api_key:
            return message.replace(self._api_key, "[REDACTED]")
        return message

    def _compute_retry_delay(
        self, attempt: int, retry_after: float | None
    ) -> float | int:
        if retry_after is not None:
            return retry_after
        if self._retry_backoff == 1.0 and self._retry_jitter == 0.0:
            return RETRY_DELAY_SECONDS
        base = float(RETRY_DELAY_SECONDS) * (self._retry_backoff**attempt)
        jitter = random.uniform(0.0, self._retry_jitter) if self._retry_jitter > 0.0 else 0.0
        return base + jitter

    def _record_metrics(
        self,
        latency_ms: float,
        input_tokens: int | None,
        output_tokens: int | None,
        total_tokens: int | None,
    ) -> LLMCallMetrics:
        if total_tokens is None and input_tokens is not None and output_tokens is not None:
            total_tokens = input_tokens + output_tokens
        cost = estimate_cost_usd(self._model, input_tokens, output_tokens)
        metrics = LLMCallMetrics(
            provider=self._provider_name,
            model=self._model,
            latency_ms=round(max(0.0, latency_ms), 2),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=cost,
        )
        with self._metrics_lock:
            self.last_metrics = metrics
            self.metrics_history.append(metrics)
            if len(self.metrics_history) > MAX_METRICS_HISTORY:
                del self.metrics_history[:-MAX_METRICS_HISTORY]
        logger.info(
            "LLM call completed provider=%s model=%s latency_ms=%.2f input_tokens=%s output_tokens=%s total_tokens=%s estimated_cost_usd=%s",
            metrics.provider,
            metrics.model,
            metrics.latency_ms,
            metrics.input_tokens,
            metrics.output_tokens,
            metrics.total_tokens,
            f"{metrics.estimated_cost_usd:.6f}"
            if metrics.estimated_cost_usd is not None
            else "unknown",
        )
        return metrics

    def _post_json(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        deadline = time.monotonic() + max(0.0, timeout) if timeout is not None else None
        raw = ""
        for attempt in range(MAX_RETRIES + 1):
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("LLM 請求超過總逾時上限")
                req_timeout: float | int = min(float(REQUEST_TIMEOUT_SECONDS), remaining)
            else:
                req_timeout = REQUEST_TIMEOUT_SECONDS
            try:
                with urllib.request.urlopen(req, timeout=req_timeout) as resp:
                    raw = _read_with_deadline(resp, deadline)
                break
            except Exception as exc:
                retryable = False
                is_timeout = False
                retry_after: float | None = None
                if isinstance(exc, urllib.error.HTTPError):
                    logger.warning("LLM HTTP %s", exc.code)
                    retryable = exc.code in RETRYABLE_HTTP_CODES
                    retry_after = _parse_retry_after(exc)
                    message = f"LLM HTTP 錯誤（狀態碼 {exc.code}）"
                    exc.close()
                elif isinstance(exc, urllib.error.URLError):
                    logger.warning("LLM %s", type(exc).__name__)
                    is_timeout = isinstance(exc.reason, TimeoutError)
                    retryable = is_timeout
                    message = f"LLM 連線失敗：{self._sanitize(str(exc.reason))}"
                else:
                    logger.warning("LLM %s", type(exc).__name__)
                    is_timeout = isinstance(exc, TimeoutError)
                    retryable = is_timeout
                    message = f"LLM 請求失敗：{self._sanitize(str(exc))}"
                if not retryable or attempt == MAX_RETRIES:
                    if deadline is not None and (is_timeout or time.monotonic() >= deadline):
                        raise TimeoutError("LLM 請求超過總逾時上限") from None
                    raise RuntimeError(message) from None
                delay = self._compute_retry_delay(attempt, retry_after)
                if deadline is not None:
                    remaining_after = deadline - time.monotonic()
                    if remaining_after <= float(delay):
                        raise TimeoutError("LLM 請求超過總逾時上限") from None
                time.sleep(delay)

        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            raise RuntimeError("LLM 回傳非合法 JSON") from None

        if not isinstance(parsed, dict):
            raise RuntimeError("LLM 回傳格式異常") from None
        return parsed


class OpenAIClient(_BaseHTTPClient):
    _provider_name = "openai"

    def complete(
        self,
        system: str,
        user: str,
        *,
        timeout: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._api_key}",
        }
        payload = {
            "model": self._model,
            "temperature": self._temperature,
            "max_tokens": self._effective_max_tokens(max_tokens),
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        started = time.monotonic()
        data = self._post_json(url, headers, payload, timeout=timeout)
        latency_ms = (time.monotonic() - started) * 1000.0
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise RuntimeError("OpenAI 回傳缺少文字內容") from None
        if not isinstance(content, str):
            raise RuntimeError("OpenAI 回傳內容格式錯誤") from None
        if data["choices"][0].get("finish_reason") == "length":
            raise RuntimeError("OpenAI 回傳被 max_tokens 截斷")
        raw_usage = data.get("usage")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        self._record_metrics(
            latency_ms=latency_ms,
            input_tokens=_parse_non_negative_int(usage.get("prompt_tokens")),
            output_tokens=_parse_non_negative_int(usage.get("completion_tokens")),
            total_tokens=_parse_non_negative_int(usage.get("total_tokens")),
        )
        return content


class AnthropicClient(_BaseHTTPClient):
    _provider_name = "anthropic"

    def complete(
        self,
        system: str,
        user: str,
        *,
        timeout: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        url = f"{self._base_url}/v1/messages"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
        }
        payload = {
            "model": self._model,
            "temperature": self._temperature,
            "max_tokens": self._effective_max_tokens(max_tokens),
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        started = time.monotonic()
        data = self._post_json(url, headers, payload, timeout=timeout)
        latency_ms = (time.monotonic() - started) * 1000.0
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise RuntimeError("Anthropic 回傳缺少內容區塊") from None
        texts = [
            block["text"]
            for block in blocks
            if isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        ]
        if not texts:
            raise RuntimeError("Anthropic 回傳缺少文字內容") from None
        if data.get("stop_reason") == "max_tokens":
            raise RuntimeError("Anthropic 回傳被 max_tokens 截斷")
        raw_usage = data.get("usage")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        self._record_metrics(
            latency_ms=latency_ms,
            input_tokens=_parse_non_negative_int(usage.get("input_tokens")),
            output_tokens=_parse_non_negative_int(usage.get("output_tokens")),
            total_tokens=None,
        )
        return "".join(texts)


def _supports_kwarg(llm: Any, name: str) -> bool:
    """檢查 llm.complete 是否接受指定的關鍵字參數。"""
    complete = getattr(llm, "complete", None)
    if not callable(complete):
        return False
    try:
        sig = inspect.signature(complete)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind == inspect.Parameter.VAR_KEYWORD:
            return True
        if param.name == name and param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            return True
    return False


def supports_timeout_arg(llm: Any) -> bool:
    """檢查 llm.complete 是否接受 timeout 關鍵字參數。"""
    return _supports_kwarg(llm, "timeout")


def call_with_timeout(
    llm: Any,
    system_prompt: str,
    user_prompt: str,
    timeout_s: float,
    *,
    max_tokens: int | None = None,
) -> str:
    """呼叫 LLM 並套用總逾時上限。

    優先直接傳入 timeout 參數至底層 HTTP client 以避免背景執行緒洩漏；
    僅在未實作 timeout 參數的自訂/測試 LLM 上退回執行緒等待保護。
    """
    effective = max(0.0, float(timeout_s))
    if supports_timeout_arg(llm):
        extra: dict[str, Any] = {}
        if max_tokens is not None and _supports_kwarg(llm, "max_tokens"):
            extra["max_tokens"] = max_tokens
        return str(llm.complete(system_prompt, user_prompt, timeout=effective, **extra))

    value: list[str] = []
    error: list[BaseException] = []
    done = threading.Event()

    def _worker() -> None:
        try:
            value.append(llm.complete(system_prompt, user_prompt))
        except BaseException as exc:
            error.append(exc)
        finally:
            done.set()

    worker = threading.Thread(target=_worker, daemon=True)
    worker.start()

    if not done.wait(timeout=effective):
        raise TimeoutError("LLM 回答逾時")
    if error:
        raise error[0]
    return value[0]


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"環境變數 {name} 格式無效：{raw!r}") from exc


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"環境變數 {name} 格式無效：{raw!r}") from exc


def from_env() -> OpenAIClient | AnthropicClient | None:
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    model = os.environ.get("LLM_MODEL", "").strip()
    if not api_key or not model:
        return None

    provider = os.environ.get("LLM_PROVIDER", "openai").strip().lower() or "openai"
    base_url = os.environ.get("LLM_BASE_URL", "").strip()
    temperature = _env_float("LLM_TEMPERATURE", DEFAULT_TEMPERATURE)
    max_tokens = _env_int("LLM_MAX_TOKENS", DEFAULT_MAX_TOKENS)
    retry_backoff = _env_float("LLM_RETRY_BACKOFF", 1.0)
    retry_jitter = _env_float("LLM_RETRY_JITTER", 0.0)

    if provider == "openai":
        return OpenAIClient(
            api_key=api_key,
            model=model,
            base_url=base_url or DEFAULT_OPENAI_BASE_URL,
            temperature=temperature,
            max_tokens=max_tokens,
            retry_backoff=retry_backoff,
            retry_jitter=retry_jitter,
        )
    if provider == "anthropic":
        return AnthropicClient(
            api_key=api_key,
            model=model,
            base_url=base_url or DEFAULT_ANTHROPIC_BASE_URL,
            temperature=temperature,
            max_tokens=max_tokens,
            retry_backoff=retry_backoff,
            retry_jitter=retry_jitter,
        )
    logger.error("不支援的 LLM_PROVIDER：%s（僅支援 openai 或 anthropic）", provider)
    raise ValueError(f"不支援的 LLM_PROVIDER：{provider!r}（僅支援 openai 或 anthropic）")
