"""本機網頁伺服器（docs/需求.md 網頁章節）。

只使用 Python 標準庫（http.server）提供 API 與靜態檔案，預設僅綁定 127.0.0.1:8765。
支援 HOST/PORT 環境變數與 --host/--port CLI 參數，啟動時若專案根目錄存在 .env，會透過 python-dotenv 載入環境變數。
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import dataclasses
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import mimetypes
import os
from pathlib import Path
import posixpath
import re
import sys
import threading
import time
from typing import Any
from urllib.parse import unquote, urlsplit
import uuid

from agent import llm as agent_llm
from agent.interview import analyze as interview_analyze
from agent.interview import sample as interview_sample
from agent.qa import answer as qa_answer
from agent.session import Session
from core.redact import redact
from core.retrieval import load_sections

HOST = "127.0.0.1"
PORT = 8765
MAX_BODY_BYTES = 100 * 1024  # 100KB
MAX_TITLE_CHARS = 200
MAX_PAIN_CHARS = 2000
MAX_MESSAGE_CHARS = 2000
DEFAULT_REQUEST_TIMEOUT_SECONDS = 30.0
# 單案流程（/message、/report）的 LLM 總時限：略高於 L2 最長 184 秒（3×60 + 2×2），
# 不改需求 L2，只擋住 Retry-After 造成的延長。
SESSION_LLM_TOTAL_TIMEOUT_SECONDS = 190.0
DEFAULT_MAX_SESSIONS = 256
DEFAULT_SESSION_TTL_SECONDS = 3600.0

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'"
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"
POLICIES_PATH = PROJECT_ROOT / "knowledge" / "policies.md"

_UNSET = object()
_SESSION_PATH_RE = re.compile(r"^/api/sessions/[^/]+(/(?:answer|message|report))?$")
_QUERY_RE = re.compile(r"\?[^\s\"']+")

_EXTRA_MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".txt": "text/plain; charset=utf-8",
}

logger = logging.getLogger("web.server")


class _DynamicStderrHandler(logging.Handler):
    """每次輸出時動態寫入目前的 sys.stderr，確保日誌與測試捕捉一致。"""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            sys.stderr.write(msg + "\n")
            sys.stderr.flush()
        except Exception:
            self.handleError(record)


def configure_logging(level: int = logging.INFO) -> None:
    """集中設定伺服器日誌格式（僅在尚未掛載 handler 時新增）。"""
    logger.setLevel(level)
    if not any(isinstance(h, _DynamicStderrHandler) for h in logger.handlers):
        handler = _DynamicStderrHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
        )
        logger.addHandler(handler)


configure_logging()


def _sanitize_path_for_log(raw_path: str) -> str:
    """移除 query/fragment 並將 session id 路徑段與個資脫敏。"""
    clean_path = urlsplit(raw_path).path or "/"
    match = _SESSION_PATH_RE.match(clean_path)
    if match:
        suffix = match.group(1) or ""
        return f"/api/sessions/{{id}}{suffix}"
    redacted, _ = redact(clean_path)
    return redacted.replace("\r", "").replace("\n", "")


def _sanitize_log_text(message: str) -> str:
    """對日誌錯誤訊息脫敏（移除查詢字串、遮罩個資、防止換行注入）。"""
    no_query = _QUERY_RE.sub("?[REDACTED]", message)
    redacted, _ = redact(no_query)
    return redacted.replace("\r", " ").replace("\n", " ").strip()


def _to_jsonable(value: Any) -> Any:
    """將 dataclass、tuple 等物件轉為可 JSON 序列化的資料結構。"""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return _to_jsonable(dataclasses.asdict(value))
    if isinstance(value, dict):
        return {str(k): _to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_jsonable(item) for item in value]
    return value


class _BodyTooLargeError(Exception):
    """請求本體超過 MAX_BODY_BYTES。"""


class _BadRequestError(Exception):
    """請求格式錯誤。"""


class AssessmentHTTPServer(ThreadingHTTPServer):
    """攜帶 session 儲存區、併發上限與 LLM 實例的 HTTP 伺服器。"""

    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 128

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_class: type[BaseHTTPRequestHandler],
        *,
        llm: Any = None,
        static_dir: Path = STATIC_DIR,
        max_sessions: int = DEFAULT_MAX_SESSIONS,
        session_ttl_s: float = DEFAULT_SESSION_TTL_SECONDS,
        request_timeout: float = DEFAULT_REQUEST_TIMEOUT_SECONDS,
    ) -> None:
        super().__init__(server_address, handler_class)
        self.llm = llm
        self.static_dir = static_dir.resolve()
        self.max_sessions = max(1, int(max_sessions))
        self.session_ttl_s = max(1.0, float(session_ttl_s))
        self.request_timeout = max(1.0, float(request_timeout))
        self.sessions: dict[str, Session] = {}
        self.sessions_lock = threading.Lock()
        self.session_locks: dict[str, threading.Lock] = {}
        self.session_last_access: dict[str, float] = {}
        self.policy_sections = load_sections(POLICIES_PATH)


class AssessmentRequestHandler(BaseHTTPRequestHandler):
    """處理評估 API 與 web/static 靜態檔案請求。"""

    @property
    def _app_server(self) -> Any:
        return self.server

    def setup(self) -> None:
        super().setup()
        timeout = getattr(
            self.server, "request_timeout", DEFAULT_REQUEST_TIMEOUT_SECONDS
        )
        if hasattr(self.connection, "settimeout"):
            self.connection.settimeout(timeout)

    def _allowed_hosts(self) -> set[str]:
        srv = self._app_server
        port = srv.server_port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        bind_addr = getattr(srv, "server_address", ("127.0.0.1", port))
        bind_host = str(bind_addr[0]) if bind_addr else "127.0.0.1"
        if bind_host not in ("127.0.0.1", "localhost"):
            extra_raw = os.environ.get("ALLOWED_HOSTS", "")
            for item in extra_raw.split(","):
                host_entry = item.strip().lower()
                if host_entry:
                    allowed.add(host_entry)
        return allowed

    def parse_request(self) -> bool:
        if not super().parse_request():
            return False

        allowed_hosts = self._allowed_hosts()
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0].lower() not in allowed_hosts:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "僅接受本機同埠 Host"})
            return False

        origins = self.headers.get_all("Origin", [])
        allowed_origins = {f"http://{host}" for host in allowed_hosts}
        if origins and (len(origins) != 1 or origins[0] not in allowed_origins):
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "僅接受本機同埠 Origin"})
            return False
        return True

    def log_message(self, format: str, *args: Any) -> None:
        try:
            rendered = format % args if args else str(format)
        except Exception:
            rendered = str(format)
        logger.warning("HTTP warning: %s", _sanitize_log_text(rendered))

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        method = getattr(self, "command", "-") or "-"
        raw_path = getattr(self, "path", "/") or "/"
        safe_path = _sanitize_path_for_log(raw_path)
        logger.info("%s %s status=%s", method, safe_path, code)

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: Any) -> None:
        data = json.dumps(_to_jsonable(payload), ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, data, "application/json; charset=utf-8")

    def _read_json_body(self) -> dict[str, Any]:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise _BadRequestError("缺少 Content-Length 標頭")
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise _BadRequestError("Content-Length 格式無效") from exc
        if length < 0:
            raise _BadRequestError("Content-Length 不可為負數")
        if length > MAX_BODY_BYTES:
            raise _BodyTooLargeError("請求內容超過上限（100KB）")

        raw = self.rfile.read(length) if length > 0 else b""
        if len(raw) > MAX_BODY_BYTES:
            raise _BodyTooLargeError("請求內容超過上限（100KB）")

        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise _BadRequestError("請求內容必須為合法的 UTF-8 JSON") from exc

        if not isinstance(parsed, dict):
            raise _BadRequestError("請求內容必須為 JSON 物件")
        return parsed

    def _read_json_or_respond(self) -> dict[str, Any] | None:
        """共用 JSON body 讀取輔助：失敗時直接送出對應 413/400 回應並回傳 None。"""
        try:
            return self._read_json_body()
        except _BodyTooLargeError as exc:
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": str(exc)})
            return None
        except _BadRequestError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return None

    def _purge_expired_sessions_locked(self, now: float) -> None:
        srv = self._app_server
        last_access: dict[str, float] | None = getattr(
            srv, "session_last_access", None
        )
        if last_access is None:
            return
        ttl = float(getattr(srv, "session_ttl_s", DEFAULT_SESSION_TTL_SECONDS))
        expired = [
            sid for sid, ts in list(last_access.items()) if (now - ts) > ttl
        ]
        locks: dict[str, Any] | None = getattr(srv, "session_locks", None)
        for sid in expired:
            srv.sessions.pop(sid, None)
            last_access.pop(sid, None)
            if locks is not None:
                locks.pop(sid, None)

    def _evict_lru_if_needed_locked(self) -> None:
        srv = self._app_server
        max_sessions = int(getattr(srv, "max_sessions", DEFAULT_MAX_SESSIONS))
        last_access: dict[str, float] | None = getattr(
            srv, "session_last_access", None
        )
        locks: dict[str, Any] | None = getattr(srv, "session_locks", None)
        while len(srv.sessions) >= max_sessions:
            if last_access:
                oldest_sid = min(
                    srv.sessions.keys(),
                    key=lambda sid: last_access.get(sid, 0.0),
                )
            else:
                oldest_sid = next(iter(srv.sessions))
            srv.sessions.pop(oldest_sid, None)
            if last_access is not None:
                last_access.pop(oldest_sid, None)
            if locks is not None:
                locks.pop(oldest_sid, None)

    def _store_session(self, session_id: str, session: Session) -> None:
        srv = self._app_server
        now = time.monotonic()
        with srv.sessions_lock:
            self._purge_expired_sessions_locked(now)
            self._evict_lru_if_needed_locked()
            srv.sessions[session_id] = session
            last_access: dict[str, float] | None = getattr(
                srv, "session_last_access", None
            )
            if last_access is not None:
                last_access[session_id] = now

    def _get_session(self, session_id: str) -> Session | None:
        srv = self._app_server
        now = time.monotonic()
        with srv.sessions_lock:
            self._purge_expired_sessions_locked(now)
            session: Session | None = srv.sessions.get(session_id)
            if session is not None:
                last_access: dict[str, float] | None = getattr(
                    srv, "session_last_access", None
                )
                if last_access is not None:
                    last_access[session_id] = now
            return session

    def _get_session_lock(self, session_id: str) -> threading.Lock:
        srv = self._app_server
        with srv.sessions_lock:
            locks: dict[str, threading.Lock] | None = getattr(
                srv, "session_locks", None
            )
            if locks is None:
                return threading.Lock()
            return locks.setdefault(session_id, threading.Lock())

    def _resolve_static_file(self, url_path: str) -> tuple[int, Path | None]:
        decoded = unquote(url_path)
        if "\x00" in decoded or "\\" in decoded:
            return HTTPStatus.FORBIDDEN, None

        raw_segments = [seg for seg in url_path.split("/") if seg]
        decoded_segments = [seg for seg in decoded.split("/") if seg]
        if any(seg in ("..", ".") for seg in raw_segments + decoded_segments):
            return HTTPStatus.FORBIDDEN, None

        normalized = posixpath.normpath(decoded)
        if normalized in ("/", "."):
            rel_path = "index.html"
        else:
            rel_path = normalized.lstrip("/")
            if rel_path.startswith("..") or "/../" in f"/{rel_path}/":
                return HTTPStatus.FORBIDDEN, None

        static_root: Path = self._app_server.static_dir
        candidate = (static_root / rel_path).resolve()
        try:
            candidate.relative_to(static_root)
        except ValueError:
            return HTTPStatus.FORBIDDEN, None

        if not candidate.is_file():
            return HTTPStatus.NOT_FOUND, None
        return HTTPStatus.OK, candidate

    def _serve_static(self, url_path: str) -> None:
        status, file_path = self._resolve_static_file(url_path)
        if status == HTTPStatus.FORBIDDEN:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "禁止存取此路徑"})
            return
        if status != HTTPStatus.OK or file_path is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "找不到檔案"})
            return

        suffix = file_path.suffix.lower()
        content_type = _EXTRA_MIME_TYPES.get(suffix)
        if content_type is None:
            guessed, _ = mimetypes.guess_type(str(file_path))
            content_type = guessed or "application/octet-stream"

        data = file_path.read_bytes()
        self._send_bytes(HTTPStatus.OK, data, content_type)

    def _handle_health(self) -> None:
        srv = self._app_server
        now = time.monotonic()
        with srv.sessions_lock:
            self._purge_expired_sessions_locked(now)
            active_sessions = len(srv.sessions)
        mode = "llm" if srv.llm is not None else "offline"
        self._send_json(
            HTTPStatus.OK,
            {"status": "ok", "mode": mode, "sessions": active_sessions},
        )

    def do_GET(self) -> None:
        path = urlsplit(self.path).path

        if path == "/health":
            self._handle_health()
            return

        if path.startswith("/api/"):
            parts = [p for p in path.split("/") if p]
            if parts == ["api", "interview", "sample"]:
                try:
                    payload = interview_sample()
                except Exception:
                    logger.exception("讀取訪談範例時發生內部錯誤")
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {"error": "讀取訪談範例時發生內部錯誤"},
                    )
                    return
                self._send_json(HTTPStatus.OK, payload)
                return

            if (
                len(parts) == 4
                and parts[0] == "api"
                and parts[1] == "sessions"
                and parts[3] == "report"
            ):
                session_id = unquote(parts[2])
                session = self._get_session(session_id)
                if session is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "找不到評估工作階段"})
                    return
                try:
                    with self._get_session_lock(session_id):
                        report = session.report(
                            timeout_s=SESSION_LLM_TOTAL_TIMEOUT_SECONDS,
                            fallback_on_unsupported_numbers=True,
                        )
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                except Exception:
                    logger.exception("產生報告時發生內部錯誤")
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {"error": "產生報告時發生內部錯誤"},
                    )
                    return
                self._send_json(HTTPStatus.OK, report)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "找不到 API 路徑"})
            return

        self._serve_static(path)

    def _handle_post_interview(self) -> None:
        body = self._read_json_or_respond()
        if body is None:
            return
        transcript = body.get("transcript")
        if (
            not isinstance(transcript, str)
            or not (1 <= len(transcript) <= 6000)
            or not transcript.strip()
        ):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "請提供 1 至 6000 字的訪談紀錄（transcript）"},
            )
            return
        try:
            result = interview_analyze(transcript, llm=self._app_server.llm, timeout_s=150)
        except Exception:
            logger.exception("分析訪談紀錄時發生內部錯誤")
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "分析訪談紀錄時發生內部錯誤"},
            )
            return
        self._send_json(HTTPStatus.OK, result)

    def _handle_post_ask(self) -> None:
        body = self._read_json_or_respond()
        if body is None:
            return
        question = body.get("question")
        if (
            not isinstance(question, str)
            or not (1 <= len(question) <= 500)
            or not question.strip()
        ):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "請提供 1 至 500 字的問題（question）"},
            )
            return
        try:
            result = qa_answer(
                question, self._app_server.policy_sections, llm=self._app_server.llm
            )
        except Exception:
            logger.exception("查詢內規時發生內部錯誤")
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "查詢內規時發生內部錯誤"},
            )
            return
        self._send_json(HTTPStatus.OK, result)

    def _handle_post_sessions(self) -> None:
        body = self._read_json_or_respond()
        if body is None:
            return
        title = body.get("title")
        pain = body.get("pain")
        if (
            not isinstance(title, str)
            or not isinstance(pain, str)
            or not title.strip()
            or not pain.strip()
        ):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "請提供非空的需求標題（title）與痛點說明（pain）"},
            )
            return
        if len(title) > MAX_TITLE_CHARS:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": f"需求標題（title）不可超過 {MAX_TITLE_CHARS} 字"},
            )
            return
        if len(pain) > MAX_PAIN_CHARS:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": f"痛點說明（pain）不可超過 {MAX_PAIN_CHARS} 字"},
            )
            return
        try:
            session = Session(
                title=title.strip(), pain=pain.strip(), llm=self._app_server.llm
            )
            state = session.state()
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        except Exception:
            logger.exception("建立評估工作階段時發生內部錯誤")
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "建立評估工作階段時發生內部錯誤"},
            )
            return
        session_id = uuid.uuid4().hex
        self._store_session(session_id, session)
        self._send_json(HTTPStatus.OK, {"id": session_id, **state})

    def _handle_post_session_answer(self, session_id: str) -> None:
        session = self._get_session(session_id)
        if session is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "找不到評估工作階段"})
            return
        body = self._read_json_or_respond()
        if body is None:
            return
        field = body.get("field")
        if not isinstance(field, str) or not field.strip() or "value" not in body:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "請提供欄位名稱（field）與數值（value）"},
            )
            return
        try:
            with self._get_session_lock(session_id):
                session.answer(field, body["value"])
                state = session.state()
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        except Exception:
            logger.exception("更新回答時發生內部錯誤")
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "更新回答時發生內部錯誤"},
            )
            return
        self._send_json(HTTPStatus.OK, state)

    def _handle_post_session_message(self, session_id: str) -> None:
        session = self._get_session(session_id)
        if session is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "找不到評估工作階段"})
            return
        body = self._read_json_or_respond()
        if body is None:
            return
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "請提供非空的訊息內容（text）"},
            )
            return
        if len(text) > MAX_MESSAGE_CHARS:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": f"訊息內容（text）不可超過 {MAX_MESSAGE_CHARS} 字"},
            )
            return
        try:
            with self._get_session_lock(session_id):
                result = session.say(
                    text, timeout_s=SESSION_LLM_TOTAL_TIMEOUT_SECONDS
                )
                state = session.state()
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        except Exception:
            logger.exception("處理訊息時發生內部錯誤")
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "處理訊息時發生內部錯誤"},
            )
            return
        self._send_json(HTTPStatus.OK, {"result": result, "state": state})

    def do_POST(self) -> None:
        content_types = self.headers.get_all("Content-Type", [])
        if len(content_types) != 1 or self.headers.get_content_type() != "application/json":
            self._send_json(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                {"error": "Content-Type 必須為 application/json"},
            )
            return

        parts = tuple(p for p in urlsplit(self.path).path.split("/") if p)
        static_routes: dict[tuple[str, ...], Callable[[], None]] = {
            ("api", "interview"): self._handle_post_interview,
            ("api", "ask"): self._handle_post_ask,
            ("api", "sessions"): self._handle_post_sessions,
        }
        handler = static_routes.get(parts)
        if handler is not None:
            handler()
            return

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "sessions":
            session_id = unquote(parts[2])
            session_routes: dict[str, Callable[[str], None]] = {
                "answer": self._handle_post_session_answer,
                "message": self._handle_post_session_message,
            }
            session_handler = session_routes.get(parts[3])
            if session_handler is not None:
                session_handler(session_id)
                return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "找不到 API 路徑"})


def _load_dotenv_if_present() -> None:
    """若專案根目錄存在 .env，使用 python-dotenv 載入。"""
    env_path = PROJECT_ROOT / ".env"
    if not env_path.is_file():
        return
    from dotenv import load_dotenv

    load_dotenv(dotenv_path=env_path)


def resolve_host_port(argv: list[str] | None = None) -> tuple[str, int]:
    """解析伺服器綁定位址與連接埠（優先順序：CLI 參數 > 環境變數 HOST/PORT > 預設值）。"""
    env_host = os.environ.get("HOST", "").strip() or HOST
    raw_env_port = os.environ.get("PORT", "").strip()
    if raw_env_port:
        try:
            env_port = int(raw_env_port)
        except ValueError as exc:
            raise ValueError(f"環境變數 PORT 必須為整數：{raw_env_port!r}") from exc
    else:
        env_port = PORT

    parser = argparse.ArgumentParser(description="AI 需求評估助理本機伺服器")
    parser.add_argument("--host", default=env_host, help=f"綁定位址（預設 {HOST}）")
    parser.add_argument("--port", type=int, default=env_port, help=f"連接埠（預設 {PORT}）")
    args = parser.parse_args(argv if argv is not None else [])

    host = str(args.host).strip() or HOST
    port = int(args.port)
    if not (1 <= port <= 65535):
        raise ValueError(f"PORT 必須介於 1 至 65535：{port}")
    return host, port


def create_server(
    host: str = HOST,
    port: int = PORT,
    *,
    llm: Any = _UNSET,
    static_dir: Path = STATIC_DIR,
    max_sessions: int = DEFAULT_MAX_SESSIONS,
    session_ttl_s: float = DEFAULT_SESSION_TTL_SECONDS,
    request_timeout: float = DEFAULT_REQUEST_TIMEOUT_SECONDS,
) -> AssessmentHTTPServer:
    """建立評估網頁伺服器實例（預設只綁定 127.0.0.1:8765）。"""
    resolved_llm = agent_llm.from_env() if llm is _UNSET else llm
    return AssessmentHTTPServer(
        (host, port),
        AssessmentRequestHandler,
        llm=resolved_llm,
        static_dir=static_dir,
        max_sessions=max_sessions,
        session_ttl_s=session_ttl_s,
        request_timeout=request_timeout,
    )


def main(argv: list[str] | None = None) -> None:
    configure_logging()
    _load_dotenv_if_present()
    host, port = resolve_host_port(sys.argv[1:] if argv is None else argv)
    server = create_server(host=host, port=port)
    mode_label = "AI 輔助模式" if server.llm is not None else "離線模式（未使用 AI）"
    print(f"AI 需求評估助理已啟動：http://{host}:{port}（{mode_label}）", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
