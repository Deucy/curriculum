"""SQLite storage. One file, on this machine, and nowhere else.

The schema separates the three things the models need to remember:

* ``skill_state`` - one row per skill: the mastery estimate and the fitted
  knowledge-tracing parameters
* ``item_state``  - one row per individual fact: its review history and
  when it next comes due
* ``attempts``    - the raw log every model is re-fit from

Keeping the raw attempt log matters. Mastery estimates are summaries, and
a summary cannot be re-derived under better parameters; the log can.
"""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS learner (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS skill_state (
    learner_id  INTEGER NOT NULL,
    skill_id    TEXT NOT NULL,
    p_mastery   REAL NOT NULL,
    params_json TEXT,
    n_right     INTEGER NOT NULL DEFAULT 0,
    n_wrong     INTEGER NOT NULL DEFAULT 0,
    fitted_at   REAL,
    updated_at  REAL NOT NULL,
    PRIMARY KEY (learner_id, skill_id)
);

CREATE TABLE IF NOT EXISTS item_state (
    learner_id   INTEGER NOT NULL,
    item_key     TEXT NOT NULL,
    skill_id     TEXT NOT NULL,
    n_right      INTEGER NOT NULL DEFAULT 0,
    n_wrong      INTEGER NOT NULL DEFAULT 0,
    last_seen_at REAL,
    next_due_at  REAL,
    PRIMARY KEY (learner_id, item_key)
);

CREATE TABLE IF NOT EXISTS attempts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    learner_id   INTEGER NOT NULL,
    session_id   INTEGER,
    skill_id     TEXT NOT NULL,
    item_key     TEXT NOT NULL,
    correct      INTEGER NOT NULL,
    response_ms  REAL,
    position     INTEGER,
    asked_at     REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    learner_id  INTEGER NOT NULL,
    started_at  REAL NOT NULL,
    ended_at    REAL,
    n_items     INTEGER NOT NULL DEFAULT 0,
    n_correct   INTEGER NOT NULL DEFAULT 0,
    end_reason  TEXT
);

CREATE TABLE IF NOT EXISTS questions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    learner_id    INTEGER NOT NULL,
    text          TEXT NOT NULL,
    asked_at      REAL NOT NULL,
    reply         TEXT,
    source        TEXT,
    needs_parent  INTEGER NOT NULL DEFAULT 0,
    parent_answer TEXT,
    answered_at   REAL
);

CREATE TABLE IF NOT EXISTS model_state (
    learner_id INTEGER NOT NULL,
    key        TEXT NOT NULL,
    value_json TEXT NOT NULL,
    updated_at REAL NOT NULL,
    PRIMARY KEY (learner_id, key)
);

CREATE INDEX IF NOT EXISTS idx_attempts_skill
    ON attempts (learner_id, skill_id, asked_at);
CREATE INDEX IF NOT EXISTS idx_attempts_item
    ON attempts (learner_id, item_key, asked_at);
CREATE INDEX IF NOT EXISTS idx_item_due
    ON item_state (learner_id, next_due_at);
CREATE INDEX IF NOT EXISTS idx_questions_pending
    ON questions (learner_id, needs_parent, answered_at);
"""


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        # The UI issues a burst of reads while a write is in flight; WAL
        # keeps those from blocking each other.
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)

    # ---- learners ----------------------------------------------------

    def get_or_create_learner(self, name: str = "Learner") -> int:
        with self.connect() as conn:
            row = conn.execute("SELECT id FROM learner ORDER BY id LIMIT 1").fetchone()
            if row:
                return int(row["id"])
            cur = conn.execute(
                "INSERT INTO learner (name, created_at) VALUES (?, ?)",
                (name, time.time()),
            )
            return int(cur.lastrowid)

    def learner_name(self, learner_id: int) -> str:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT name FROM learner WHERE id = ?", (learner_id,)
            ).fetchone()
            return row["name"] if row else "Learner"

    def set_learner_name(self, learner_id: int, name: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE learner SET name = ? WHERE id = ?", (name.strip() or "Learner", learner_id)
            )

    # ---- skill state -------------------------------------------------

    def skill_states(self, learner_id: int) -> dict[str, dict]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM skill_state WHERE learner_id = ?", (learner_id,)
            ).fetchall()
        states = {}
        for row in rows:
            states[row["skill_id"]] = {
                "p_mastery": row["p_mastery"],
                "params": json.loads(row["params_json"]) if row["params_json"] else None,
                "n_right": row["n_right"],
                "n_wrong": row["n_wrong"],
                "fitted_at": row["fitted_at"],
                "updated_at": row["updated_at"],
            }
        return states

    def upsert_skill_state(
        self,
        learner_id: int,
        skill_id: str,
        *,
        p_mastery: float,
        params: dict | None = None,
        n_right: int | None = None,
        n_wrong: int | None = None,
        fitted_at: float | None = None,
    ) -> None:
        now = time.time()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM skill_state WHERE learner_id = ? AND skill_id = ?",
                (learner_id, skill_id),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """INSERT INTO skill_state
                       (learner_id, skill_id, p_mastery, params_json,
                        n_right, n_wrong, fitted_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (learner_id, skill_id, p_mastery,
                     json.dumps(params) if params else None,
                     n_right or 0, n_wrong or 0, fitted_at, now),
                )
                return
            conn.execute(
                """UPDATE skill_state
                   SET p_mastery = ?, params_json = ?, n_right = ?,
                       n_wrong = ?, fitted_at = ?, updated_at = ?
                   WHERE learner_id = ? AND skill_id = ?""",
                (
                    p_mastery,
                    json.dumps(params) if params is not None
                    else existing["params_json"],
                    existing["n_right"] if n_right is None else n_right,
                    existing["n_wrong"] if n_wrong is None else n_wrong,
                    existing["fitted_at"] if fitted_at is None else fitted_at,
                    now,
                    learner_id,
                    skill_id,
                ),
            )

    # ---- item state --------------------------------------------------

    def item_states(self, learner_id: int) -> dict[str, dict]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM item_state WHERE learner_id = ?", (learner_id,)
            ).fetchall()
        return {
            row["item_key"]: {
                "skill_id": row["skill_id"],
                "n_right": row["n_right"],
                "n_wrong": row["n_wrong"],
                "last_seen_at": row["last_seen_at"],
                "next_due_at": row["next_due_at"],
            }
            for row in rows
        }

    def upsert_item_state(
        self,
        learner_id: int,
        item_key: str,
        skill_id: str,
        *,
        n_right: int,
        n_wrong: int,
        last_seen_at: float,
        next_due_at: float,
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO item_state
                   (learner_id, item_key, skill_id, n_right, n_wrong,
                    last_seen_at, next_due_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (learner_id, item_key) DO UPDATE SET
                     n_right = excluded.n_right,
                     n_wrong = excluded.n_wrong,
                     last_seen_at = excluded.last_seen_at,
                     next_due_at = excluded.next_due_at""",
                (learner_id, item_key, skill_id, n_right, n_wrong,
                 last_seen_at, next_due_at),
            )

    # ---- attempts and sessions ---------------------------------------

    def start_session(self, learner_id: int) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO sessions (learner_id, started_at) VALUES (?, ?)",
                (learner_id, time.time()),
            )
            return int(cur.lastrowid)

    def end_session(self, session_id: int, end_reason: str = "finished") -> None:
        with self.connect() as conn:
            conn.execute(
                """UPDATE sessions SET
                     ended_at = ?,
                     end_reason = ?,
                     n_items = (SELECT COUNT(*) FROM attempts WHERE session_id = ?),
                     n_correct = (SELECT COALESCE(SUM(correct), 0) FROM attempts
                                  WHERE session_id = ?)
                   WHERE id = ?""",
                (time.time(), end_reason, session_id, session_id, session_id),
            )

    def log_attempt(
        self,
        learner_id: int,
        *,
        session_id: int | None,
        skill_id: str,
        item_key: str,
        correct: bool,
        response_ms: float | None,
        position: int | None,
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO attempts
                   (learner_id, session_id, skill_id, item_key, correct,
                    response_ms, position, asked_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (learner_id, session_id, skill_id, item_key, int(bool(correct)),
                 response_ms, position, time.time()),
            )

    def attempts_for_skill(self, learner_id: int, skill_id: str) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return conn.execute(
                """SELECT correct, response_ms, asked_at FROM attempts
                   WHERE learner_id = ? AND skill_id = ?
                   ORDER BY asked_at""",
                (learner_id, skill_id),
            ).fetchall()

    def attempts_for_item(self, learner_id: int, item_key: str) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return conn.execute(
                """SELECT correct, response_ms, asked_at FROM attempts
                   WHERE learner_id = ? AND item_key = ?
                   ORDER BY asked_at""",
                (learner_id, item_key),
            ).fetchall()

    def all_attempts(self, learner_id: int) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return conn.execute(
                """SELECT skill_id, item_key, correct, response_ms, asked_at
                   FROM attempts WHERE learner_id = ? ORDER BY asked_at""",
                (learner_id,),
            ).fetchall()

    def attempt_count(self, learner_id: int) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM attempts WHERE learner_id = ?",
                (learner_id,),
            ).fetchone()
            return int(row["n"])

    def recent_sessions(self, learner_id: int, limit: int = 20) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT * FROM sessions WHERE learner_id = ? AND ended_at IS NOT NULL
                   ORDER BY started_at DESC LIMIT ?""",
                (learner_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def session_attempts(self, session_id: int) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return conn.execute(
                """SELECT correct, response_ms, skill_id FROM attempts
                   WHERE session_id = ? ORDER BY id""",
                (session_id,),
            ).fetchall()

    # ---- curiosity ---------------------------------------------------

    def add_question(
        self, learner_id: int, text: str, reply: str, source: str, needs_parent: bool
    ) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """INSERT INTO questions
                   (learner_id, text, asked_at, reply, source, needs_parent)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (learner_id, text, time.time(), reply, source, int(needs_parent)),
            )
            return int(cur.lastrowid)

    def questions(self, learner_id: int, pending_only: bool = False) -> list[dict]:
        query = "SELECT * FROM questions WHERE learner_id = ?"
        if pending_only:
            query += " AND needs_parent = 1 AND answered_at IS NULL"
        query += " ORDER BY asked_at DESC"
        with self.connect() as conn:
            return [dict(r) for r in conn.execute(query, (learner_id,)).fetchall()]

    def answer_question(self, question_id: int, answer: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE questions SET parent_answer = ?, answered_at = ? WHERE id = ?",
                (answer, time.time(), question_id),
            )

    def question_count(self, learner_id: int) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM questions WHERE learner_id = ?",
                (learner_id,),
            ).fetchone()
            return int(row["n"])

    # ---- model state -------------------------------------------------

    def get_model_state(self, learner_id: int, key: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT value_json FROM model_state WHERE learner_id = ? AND key = ?",
                (learner_id, key),
            ).fetchone()
        return json.loads(row["value_json"]) if row else None

    def set_model_state(self, learner_id: int, key: str, value: dict) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO model_state (learner_id, key, value_json, updated_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT (learner_id, key) DO UPDATE SET
                     value_json = excluded.value_json,
                     updated_at = excluded.updated_at""",
                (learner_id, key, json.dumps(value), time.time()),
            )
