"""LLM 介面（docs/需求.md L1、L2）。"""

import json
import logging
import os
import time
import urllib.error
import urllib.request

DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_ANTHROPIC_BASE_URL = "https://api.anthropic.com"
REQUEST_TIMEOUT_SECONDS = 60
MAX_RETRIES = 2
RETRY_DELAY_SECONDS = 2
RETRYABLE_HTTP_CODES = frozenset({429, 500, 502, 503, 504})

logger = logging.getLogger(__name__)


class _BaseHTTPClient:
    def __init__(self, api_key: str, model: str, base_url: str) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(model={self._model!r}, base_url={self._base_url!r})"

    def _sanitize(self, message: str) -> str:
        if self._api_key:
            return message.replace(self._api_key, "[REDACTED]")
        return message

    def _post_json(self, url: str, headers: dict[str, str], payload: dict) -> dict:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        for attempt in range(MAX_RETRIES + 1):
            try:
                with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
                    raw = resp.read().decode("utf-8")
                break
            except Exception as exc:
                retryable = False
                if isinstance(exc, urllib.error.HTTPError):
                    logger.warning("LLM HTTP %s", exc.code)
                    retryable = exc.code in RETRYABLE_HTTP_CODES
                    message = f"LLM HTTP 錯誤（狀態碼 {exc.code}）"
                    exc.close()
                elif isinstance(exc, urllib.error.URLError):
                    logger.warning("LLM %s", type(exc).__name__)
                    retryable = isinstance(exc.reason, TimeoutError)
                    message = f"LLM 連線失敗：{self._sanitize(str(exc.reason))}"
                else:
                    logger.warning("LLM %s", type(exc).__name__)
                    retryable = isinstance(exc, TimeoutError)
                    message = f"LLM 請求失敗：{self._sanitize(str(exc))}"
                if not retryable or attempt == MAX_RETRIES:
                    raise RuntimeError(message) from None
                time.sleep(RETRY_DELAY_SECONDS)

        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            raise RuntimeError("LLM 回傳非合法 JSON") from None

        if not isinstance(parsed, dict):
            raise RuntimeError("LLM 回傳格式異常") from None
        return parsed


class OpenAIClient(_BaseHTTPClient):
    def complete(self, system: str, user: str) -> str:
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._api_key}",
        }
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        data = self._post_json(url, headers, payload)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise RuntimeError("OpenAI 回傳缺少文字內容") from None
        if not isinstance(content, str):
            raise RuntimeError("OpenAI 回傳內容格式錯誤") from None
        return content


class AnthropicClient(_BaseHTTPClient):
    def complete(self, system: str, user: str) -> str:
        url = f"{self._base_url}/v1/messages"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
        }
        payload = {
            "model": self._model,
            "max_tokens": 1024,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        data = self._post_json(url, headers, payload)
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
        return "".join(texts)


def from_env():
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    model = os.environ.get("LLM_MODEL", "").strip()
    if not api_key or not model:
        return None

    provider = os.environ.get("LLM_PROVIDER", "openai").strip().lower() or "openai"
    base_url = os.environ.get("LLM_BASE_URL", "").strip()

    if provider == "openai":
        return OpenAIClient(
            api_key=api_key,
            model=model,
            base_url=base_url or DEFAULT_OPENAI_BASE_URL,
        )
    if provider == "anthropic":
        return AnthropicClient(
            api_key=api_key,
            model=model,
            base_url=base_url or DEFAULT_ANTHROPIC_BASE_URL,
        )
    return None
