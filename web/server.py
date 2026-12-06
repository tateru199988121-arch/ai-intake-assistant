"""本機網頁伺服器（docs/需求.md 網頁章節）。

只使用 Python 標準庫（http.server）提供 API 與靜態檔案，僅綁定 127.0.0.1:8765。
啟動時若專案根目錄存在 .env，會透過 python-dotenv 載入環境變數。
"""

from __future__ import annotations

import dataclasses
import json
import mimetypes
import posixpath
import threading
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from agent import llm as agent_llm
from agent.interview import analyze as interview_analyze
from agent.interview import sample as interview_sample
from agent.qa import answer as qa_answer
from agent.session import Session
from core.retrieval import load_sections

HOST = "127.0.0.1"
PORT = 8765
MAX_BODY_BYTES = 100 * 1024  # 100KB

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"
POLICIES_PATH = PROJECT_ROOT / "knowledge" / "policies.md"

_UNSET = object()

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
    """攜帶 session 儲存區與 LLM 實例的 HTTP 伺服器。"""

    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_class: type[BaseHTTPRequestHandler],
        *,
        llm: Any = None,
        static_dir: Path = STATIC_DIR,
    ) -> None:
        super().__init__(server_address, handler_class)
        self.llm = llm
        self.static_dir = static_dir.resolve()
        self.sessions: dict[str, Session] = {}
        self.sessions_lock = threading.Lock()
        self.session_locks: dict[str, Any] = {}
        self.policy_sections = load_sections(POLICIES_PATH)


class AssessmentRequestHandler(BaseHTTPRequestHandler):
    """處理評估 API 與 web/static 靜態檔案請求。"""

    server: AssessmentHTTPServer

    def parse_request(self) -> bool:
        if not super().parse_request():
            return False

        port = self.server.server_port
        allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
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

    def log_message(self, fmt: str, *args: Any) -> None:
        super().log_message("HTTP error")

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        super().log_message("HTTP %s", code)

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

    def _get_session(self, session_id: str) -> Session | None:
        with self.server.sessions_lock:
            return self.server.sessions.get(session_id)

    def _get_session_lock(self, session_id: str) -> Any:
        with self.server.sessions_lock:
            return self.server.session_locks.setdefault(session_id, threading.Lock())

    def _resolve_static_file(self, url_path: str) -> tuple[int, Path | None]:
        decoded = unquote(url_path)
        if "\x00" in decoded or "\\" in decoded:
            return HTTPStatus.FORBIDDEN, None

        # 檢查原始與解碼後的路徑段是否含 ..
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

        static_root = self.server.static_dir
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

    def do_GET(self) -> None:
        path = urlsplit(self.path).path

        if path.startswith("/api/"):
            parts = [p for p in path.split("/") if p]
            # GET /api/interview/sample
            if parts == ["api", "interview", "sample"]:
                try:
                    payload = interview_sample()
                except Exception:
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {"error": "讀取訪談範例時發生內部錯誤"},
                    )
                    return
                self._send_json(HTTPStatus.OK, payload)
                return

            # GET /api/sessions/{id}/report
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
                        report = session.report()
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                except Exception:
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

    def do_POST(self) -> None:
        content_types = self.headers.get_all("Content-Type", [])
        if len(content_types) != 1 or self.headers.get_content_type() != "application/json":
            self._send_json(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                {"error": "Content-Type 必須為 application/json"},
            )
            return
        path = urlsplit(self.path).path
        parts = [p for p in path.split("/") if p]

        # POST /api/interview
        if parts == ["api", "interview"]:
            try:
                body = self._read_json_body()
            except _BodyTooLargeError as exc:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": str(exc)})
                return
            except _BadRequestError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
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
                result = interview_analyze(transcript, llm=self.server.llm, timeout_s=150)
            except Exception:
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": "分析訪談紀錄時發生內部錯誤"},
                )
                return

            self._send_json(HTTPStatus.OK, result)
            return

        # POST /api/ask
        if parts == ["api", "ask"]:
            try:
                body = self._read_json_body()
            except _BodyTooLargeError as exc:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": str(exc)})
                return
            except _BadRequestError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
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
                result = qa_answer(question, self.server.policy_sections, llm=self.server.llm)
            except Exception:
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": "查詢內規時發生內部錯誤"},
                )
                return

            self._send_json(HTTPStatus.OK, result)
            return

        # POST /api/sessions
        if parts == ["api", "sessions"]:
            try:
                body = self._read_json_body()
            except _BodyTooLargeError as exc:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": str(exc)})
                return
            except _BadRequestError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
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

            try:
                session = Session(title=title.strip(), pain=pain.strip(), llm=self.server.llm)
                state = session.state()
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            except Exception:
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": "建立評估工作階段時發生內部錯誤"},
                )
                return

            session_id = uuid.uuid4().hex
            with self.server.sessions_lock:
                self.server.sessions[session_id] = session

            payload = {"id": session_id, **state}
            self._send_json(HTTPStatus.OK, payload)
            return

        # POST /api/sessions/{id}/answer
        if (
            len(parts) == 4
            and parts[0] == "api"
            and parts[1] == "sessions"
            and parts[3] == "answer"
        ):
            session_id = unquote(parts[2])
            session = self._get_session(session_id)
            if session is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "找不到評估工作階段"})
                return

            try:
                body = self._read_json_body()
            except _BodyTooLargeError as exc:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": str(exc)})
                return
            except _BadRequestError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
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
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": "更新回答時發生內部錯誤"},
                )
                return

            self._send_json(HTTPStatus.OK, state)
            return

        # POST /api/sessions/{id}/message
        if (
            len(parts) == 4
            and parts[0] == "api"
            and parts[1] == "sessions"
            and parts[3] == "message"
        ):
            session_id = unquote(parts[2])
            session = self._get_session(session_id)
            if session is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "找不到評估工作階段"})
                return

            try:
                body = self._read_json_body()
            except _BodyTooLargeError as exc:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": str(exc)})
                return
            except _BadRequestError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            text = body.get("text")
            if not isinstance(text, str) or not text.strip():
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "請提供非空的訊息內容（text）"},
                )
                return

            try:
                with self._get_session_lock(session_id):
                    result = session.say(text)
                    state = session.state()
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            except Exception:
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": "處理訊息時發生內部錯誤"},
                )
                return

            self._send_json(HTTPStatus.OK, {"result": result, "state": state})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "找不到 API 路徑"})


def _load_dotenv_if_present() -> None:
    """若專案根目錄存在 .env，使用 python-dotenv 載入。"""
    env_path = PROJECT_ROOT / ".env"
    if not env_path.is_file():
        return
    from dotenv import load_dotenv

    load_dotenv(dotenv_path=env_path)


def create_server(
    host: str = HOST,
    port: int = PORT,
    *,
    llm: Any = _UNSET,
    static_dir: Path = STATIC_DIR,
) -> AssessmentHTTPServer:
    """建立評估網頁伺服器實例（預設只綁定 127.0.0.1:8765）。"""
    resolved_llm = agent_llm.from_env() if llm is _UNSET else llm
    return AssessmentHTTPServer(
        (host, port),
        AssessmentRequestHandler,
        llm=resolved_llm,
        static_dir=static_dir,
    )


def main() -> None:
    _load_dotenv_if_present()
    server = create_server(host=HOST, port=PORT)
    mode_label = "AI 輔助模式" if server.llm is not None else "離線模式（未使用 AI）"
    print(f"AI 需求評估助理已啟動：http://{HOST}:{PORT}（{mode_label}）", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
