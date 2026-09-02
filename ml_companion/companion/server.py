"""A small local web server.

The interface is a browser page because that is what gives a five-year-old
big coloured buttons and a voice that reads the questions aloud, without
installing anything. It is still entirely local: the socket is bound to
127.0.0.1, so the server is reachable from this computer and from nothing
else - not from another machine on your wifi, and not from the internet.

The correct answer is never sent to the browser. The page posts back which
option he tapped and the server grades it. That keeps the answer key out of
reach of a child who works out how to open developer tools, which happens
sooner than you would think.
"""

from __future__ import annotations

import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from . import config
from .content import custom, skills as skills_mod
from .db import Database
from .engine import Companion
from .models import fluency

WEB_DIR = Path(__file__).parent / "web"
MAX_BODY_BYTES = 256 * 1024


class CompanionState:
    """One companion, shared across requests, guarded by one lock.

    The handler is threaded so a slow re-fit does not stall the page, but
    every model update runs one at a time - two answers landing together
    must not both read the same mastery estimate and overwrite each other.
    """

    def __init__(self) -> None:
        config.ensure_data_dir()
        self.db = Database(config.DB_PATH)
        self.companion = Companion(self.db)
        self.lock = threading.Lock()
        self._items = self.companion.item_index()

    def item(self, item_key: str):
        return self._items.get(item_key)

    def refresh_content(self) -> None:
        self.companion.reload_custom_content()
        self._items = self.companion.item_index()


STATE: CompanionState | None = None


def state() -> CompanionState:
    global STATE
    if STATE is None:
        STATE = CompanionState()
    return STATE


class Handler(BaseHTTPRequestHandler):
    server_version = "LearningCompanion/1.0"

    # ---- plumbing ----------------------------------------------------

    def log_message(self, fmt, *args):
        """Silence the per-request console spam; errors still surface."""
        return

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        if not path.is_file():
            self._send_json({"error": "not found"}, 404)
            return
        data = path.read_bytes()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type.endswith("javascript"):
            content_type += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise ValueError("request body too large")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("malformed JSON body") from exc
        return data if isinstance(data, dict) else {}

    # ---- routing -----------------------------------------------------

    def do_GET(self) -> None:
        path = urlparse(self.path).path

        if path in ("/", "/index.html"):
            self._send_file(WEB_DIR / "index.html")
            return
        if path in ("/parent", "/parent.html"):
            self._send_file(WEB_DIR / "parent.html")
            return

        if path.startswith("/static/"):
            name = path[len("/static/"):]
            # Reject anything that escapes the web directory.
            target = (WEB_DIR / name).resolve()
            if not str(target).startswith(str(WEB_DIR.resolve())):
                self._send_json({"error": "forbidden"}, 403)
                return
            self._send_file(target)
            return

        if path == "/api/dashboard":
            with state().lock:
                self._send_json(state().companion.dashboard())
            return

        self._send_json({"error": "not found"}, 404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json({"error": str(exc)}, 400)
            return

        try:
            handler = {
                "/api/session/start": self._session_start,
                "/api/answer": self._answer,
                "/api/session/end": self._session_end,
                "/api/ask": self._ask,
                "/api/custom/save": self._custom_save,
                "/api/custom/delete": self._custom_delete,
                "/api/question/answer": self._question_answer,
                "/api/settings": self._settings,
                "/api/refit": self._refit,
            }.get(path)
            if handler is None:
                self._send_json({"error": "not found"}, 404)
                return
            handler(payload)
        except Exception as exc:  # noqa: BLE001 - never take the app down mid-session
            self._send_json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    # ---- endpoints ---------------------------------------------------

    def _session_start(self, payload: dict) -> None:
        length = int(payload.get("length") or config.SESSION_LENGTH)
        length = max(config.MIN_SESSION_LENGTH, min(40, length))
        st = state()
        with st.lock:
            session_id, items = st.companion.next_session(length)
            name = st.db.learner_name(st.companion.learner_id)
        self._send_json({
            "session_id": session_id,
            "learner_name": name,
            # Strip the answer before it reaches the browser.
            "items": [_public_item(i) for i in items],
        })

    def _answer(self, payload: dict) -> None:
        st = state()
        item = st.item(str(payload.get("item_key", "")))
        if item is None:
            self._send_json({"error": "unknown item"}, 400)
            return

        response_ms = payload.get("response_ms")
        with st.lock:
            result = st.companion.record_answer(
                item,
                str(payload.get("response", "")),
                session_id=payload.get("session_id"),
                response_ms=float(response_ms) if response_ms is not None else None,
                position=payload.get("position"),
            )
            session_id = payload.get("session_id")
            fatigue = {"fatigued": False, "reason": "unknown"}
            if session_id:
                rows = st.db.session_attempts(int(session_id))
                signal = fluency.detect_fatigue(
                    [bool(r["correct"]) for r in rows],
                    [r["response_ms"] for r in rows if r["response_ms"] is not None],
                )
                fatigue = {"fatigued": signal.fatigued, "reason": signal.reason}

        self._send_json({
            "correct": result.correct,
            "correct_answer": result.correct_answer,
            "hint": result.hint,
            "mastery_after": round(result.mastery_after, 4),
            "mastery_delta": round(result.mastery_after - result.mastery_before, 4),
            "next_review_days": round(result.next_review_days, 4),
            "fatigue": fatigue,
        })

    def _session_end(self, payload: dict) -> None:
        session_id = payload.get("session_id")
        if not session_id:
            self._send_json({"error": "session_id required"}, 400)
            return
        with state().lock:
            summary = state().companion.end_session(
                int(session_id), str(payload.get("reason") or "finished")
            )
        self._send_json(summary)

    def _ask(self, payload: dict) -> None:
        text = str(payload.get("text", "")).strip()
        if not text:
            self._send_json({"error": "no question"}, 400)
            return
        with state().lock:
            self._send_json(state().companion.ask_question(text[:500]))

    def _custom_save(self, payload: dict) -> None:
        cleaned = custom.normalise_list(payload)
        if cleaned is None:
            self._send_json({"error": "list needs a kind and some content"}, 400)
            return
        st = state()
        with st.lock:
            lists = custom.load_lists(config.CUSTOM_CONTENT_PATH)
            lists = [l for l in lists if l["id"] != cleaned["id"]]
            lists.append(cleaned)
            custom.save_lists(config.CUSTOM_CONTENT_PATH, lists)
            st.refresh_content()
        self._send_json({"saved": cleaned["id"], "lists": lists})

    def _custom_delete(self, payload: dict) -> None:
        list_id = str(payload.get("id", ""))
        st = state()
        with st.lock:
            lists = [
                l for l in custom.load_lists(config.CUSTOM_CONTENT_PATH)
                if l["id"] != list_id
            ]
            custom.save_lists(config.CUSTOM_CONTENT_PATH, lists)
            st.refresh_content()
        self._send_json({"deleted": list_id, "lists": lists})

    def _question_answer(self, payload: dict) -> None:
        question_id = payload.get("id")
        answer = str(payload.get("answer", "")).strip()
        if not question_id or not answer:
            self._send_json({"error": "id and answer required"}, 400)
            return
        with state().lock:
            state().db.answer_question(int(question_id), answer[:2000])
        self._send_json({"ok": True})

    def _settings(self, payload: dict) -> None:
        st = state()
        with st.lock:
            if "learner_name" in payload:
                st.db.set_learner_name(
                    st.companion.learner_id, str(payload["learner_name"])[:60]
                )
            name = st.db.learner_name(st.companion.learner_id)
        self._send_json({"learner_name": name})

    def _refit(self, payload: dict) -> None:
        """Force a re-fit now rather than waiting for the attempt threshold."""
        with state().lock:
            self._send_json(state().companion.refit())


def _public_item(item) -> dict:
    data = item.to_dict()
    data.pop("answer", None)
    return data


def serve(host: str | None = None, port: int | None = None) -> ThreadingHTTPServer:
    host = host or config.HOST
    port = port if port is not None else config.PORT
    state()  # build the companion before the first request arrives
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    return httpd
