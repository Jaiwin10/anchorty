"""SQLite persistence: agent library, versions, runs, audit events, LLM call telemetry and response cache.

Large artifacts (definitions, eval sets, reports) live as JSON files under data/agents/<id>/; the database
indexes them and stores everything that must survive a restart. WAL mode + a process-wide lock make it safe
for the Streamlit UI thread and the background factory thread to share.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL,
    current_version INTEGER NOT NULL DEFAULT 0,
    brief TEXT NOT NULL DEFAULT '',
    root_dir TEXT NOT NULL,
    final_score REAL,
    readiness TEXT,
    origin TEXT NOT NULL DEFAULT 'factory'
);
CREATE TABLE IF NOT EXISTS agent_versions (
    agent_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    score REAL,
    change_summary TEXT NOT NULL DEFAULT '',
    definition_path TEXT NOT NULL,
    PRIMARY KEY (agent_id, version)
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    agent_id TEXT,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    finished_at TEXT,
    error TEXT,
    summary_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    agent_id TEXT,
    ts TEXT NOT NULL,
    stage TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    data_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_events_run ON events(run_id, id);
CREATE INDEX IF NOT EXISTS idx_events_agent ON events(agent_id, id);
CREATE TABLE IF NOT EXISTS llm_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    ts TEXT NOT NULL,
    role TEXT NOT NULL,
    stage TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    cached INTEGER NOT NULL DEFAULT 0,
    ok INTEGER NOT NULL DEFAULT 1,
    fallback INTEGER NOT NULL DEFAULT 0,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_llm_run ON llm_calls(run_id);
CREATE TABLE IF NOT EXISTS llm_cache (
    key TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    response_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kb_versions (
    agent_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    manifest_json TEXT NOT NULL,
    PRIMARY KEY (agent_id, version)
);
"""


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class StorageError(RuntimeError):
    pass


class Store:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StorageError(f"Cannot create data directory {self.db_path.parent}: {exc}") from exc
        self._lock = threading.RLock()
        with self._conn() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                conn = sqlite3.connect(self.db_path, timeout=30, check_same_thread=False)
            except sqlite3.Error as exc:
                raise StorageError(f"Cannot open database {self.db_path}: {exc}") from exc
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                yield conn
                conn.commit()
            finally:
                conn.close()

    # ---------------------------------------------------------------- agents
    def upsert_agent(
        self,
        agent_id: str,
        name: str,
        root_dir: str,
        status: str,
        brief: str = "",
        origin: str = "factory",
    ) -> None:
        ts = now_iso()
        with self._conn() as c:
            c.execute(
                """INSERT INTO agents (id, name, created_at, updated_at, status, brief, root_dir, origin)
                   VALUES (?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET name=excluded.name, updated_at=excluded.updated_at,
                   status=excluded.status, root_dir=excluded.root_dir""",
                (agent_id, name, ts, ts, status, brief, root_dir, origin),
            )

    def update_agent(self, agent_id: str, **fields: Any) -> None:
        allowed = {"name", "status", "current_version", "final_score", "readiness", "brief"}
        bad = set(fields) - allowed
        if bad:
            raise ValueError(f"Unknown agent fields: {bad}")
        if not fields:
            return
        fields["updated_at"] = now_iso()
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._conn() as c:
            c.execute(f"UPDATE agents SET {cols} WHERE id=?", (*fields.values(), agent_id))

    def get_agent(self, agent_id: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()
        return dict(row) if row else None

    def list_agents(self) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM agents ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]

    def delete_agent(self, agent_id: str) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM agents WHERE id=?", (agent_id,))
            c.execute("DELETE FROM agent_versions WHERE agent_id=?", (agent_id,))
            c.execute("DELETE FROM kb_versions WHERE agent_id=?", (agent_id,))
            c.execute("DELETE FROM events WHERE agent_id=?", (agent_id,))
            c.execute("DELETE FROM runs WHERE agent_id=?", (agent_id,))

    def add_version(self, agent_id: str, version: int, definition_path: str, change_summary: str, score: float | None) -> None:
        with self._conn() as c:
            c.execute(
                """INSERT INTO agent_versions (agent_id, version, created_at, score, change_summary, definition_path)
                   VALUES (?,?,?,?,?,?)
                   ON CONFLICT(agent_id, version) DO UPDATE SET score=excluded.score,
                   change_summary=excluded.change_summary, definition_path=excluded.definition_path""",
                (agent_id, version, now_iso(), score, change_summary, definition_path),
            )

    def list_versions(self, agent_id: str) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM agent_versions WHERE agent_id=? ORDER BY version", (agent_id,)).fetchall()
        return [dict(r) for r in rows]

    def add_kb_version(self, agent_id: str, version: int, manifest: dict) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO kb_versions (agent_id, version, created_at, manifest_json) VALUES (?,?,?,?)",
                (agent_id, version, now_iso(), json.dumps(manifest)),
            )

    def list_kb_versions(self, agent_id: str) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM kb_versions WHERE agent_id=? ORDER BY version", (agent_id,)).fetchall()
        return [{**dict(r), "manifest": json.loads(r["manifest_json"])} for r in rows]

    # ------------------------------------------------------------------ runs
    def start_run(self, kind: str, agent_id: str | None = None) -> str:
        run_id = f"run-{uuid.uuid4().hex[:10]}"
        with self._conn() as c:
            c.execute(
                "INSERT INTO runs (id, agent_id, kind, status, started_at) VALUES (?,?,?,?,?)",
                (run_id, agent_id, kind, "running", now_iso()),
            )
        return run_id

    def set_run_agent(self, run_id: str, agent_id: str) -> None:
        with self._conn() as c:
            c.execute("UPDATE runs SET agent_id=? WHERE id=?", (agent_id, run_id))

    def set_run_stage(self, run_id: str, stage: str) -> None:
        with self._conn() as c:
            c.execute("UPDATE runs SET stage=? WHERE id=?", (stage, run_id))

    def finish_run(self, run_id: str, status: str, summary: dict | None = None, error: str | None = None) -> None:
        with self._conn() as c:
            c.execute(
                "UPDATE runs SET status=?, finished_at=?, summary_json=?, error=? WHERE id=?",
                (status, now_iso(), json.dumps(summary or {}, default=str), error, run_id),
            )

    def reopen_run(self, run_id: str) -> None:
        with self._conn() as c:
            c.execute("UPDATE runs SET status='running', finished_at=NULL, error=NULL WHERE id=?", (run_id,))

    def get_run(self, run_id: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["summary"] = json.loads(d.pop("summary_json") or "{}")
        return d

    def list_runs(self, agent_id: str | None = None, limit: int = 50) -> list[dict]:
        q = "SELECT * FROM runs"
        args: tuple = ()
        if agent_id:
            q += " WHERE agent_id=?"
            args = (agent_id,)
        q += " ORDER BY started_at DESC LIMIT ?"
        with self._conn() as c:
            rows = c.execute(q, (*args, limit)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["summary"] = json.loads(d.pop("summary_json") or "{}")
            out.append(d)
        return out

    def mark_interrupted_runs(self) -> int:
        """Runs left 'running' by a previous process (e.g. app restart) are marked interrupted, not hidden."""
        with self._conn() as c:
            cur = c.execute(
                "UPDATE runs SET status='interrupted', finished_at=?, error='process restarted while running' WHERE status='running'",
                (now_iso(),),
            )
            # an agent whose build died with the process would otherwise read "building" forever
            c.execute(
                "UPDATE agents SET status='interrupted', updated_at=? WHERE status IN ('drafting','requirements','building') "
                "AND id NOT IN (SELECT agent_id FROM runs WHERE status='running' AND agent_id IS NOT NULL)",
                (now_iso(),),
            )
            return cur.rowcount

    # ---------------------------------------------------------------- events
    def add_event(
        self, run_id: str | None, stage: str, message: str, level: str = "info", data: dict | None = None, agent_id: str | None = None
    ) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT INTO events (run_id, agent_id, ts, stage, level, message, data_json) VALUES (?,?,?,?,?,?,?)",
                (run_id, agent_id, now_iso(), stage, level, message, json.dumps(data or {}, default=str)),
            )

    def list_events(self, run_id: str | None = None, agent_id: str | None = None, after_id: int = 0, limit: int = 500) -> list[dict]:
        clauses, args = ["id > ?"], [after_id]
        if run_id:
            clauses.append("run_id = ?")
            args.append(run_id)
        if agent_id:
            clauses.append("agent_id = ?")
            args.append(agent_id)
        q = f"SELECT * FROM events WHERE {' AND '.join(clauses)} ORDER BY id DESC LIMIT ?"
        with self._conn() as c:
            rows = c.execute(q, (*args, limit)).fetchall()
        out = [{**dict(r), "data": json.loads(r["data_json"])} for r in rows]
        return list(reversed(out))

    def next_events(self, agent_id: str, after_id: int, limit: int) -> list[dict]:
        """The oldest events after `after_id`, for following along. (`list_events` returns the newest ones instead.)"""
        with self._conn() as c:
            rows = c.execute("SELECT * FROM events WHERE agent_id=? AND id > ? ORDER BY id LIMIT ?", (agent_id, after_id, limit)).fetchall()
        return [{**dict(r), "data": json.loads(r["data_json"])} for r in rows]

    # ------------------------------------------------------------- telemetry
    def record_llm_call(self, **row: Any) -> None:
        cols = [
            "run_id", "role", "stage", "provider", "model", "prompt_tokens", "completion_tokens",
            "latency_ms", "cached", "ok", "fallback", "error",
        ]
        values = [row.get(k) for k in cols]
        with self._conn() as c:
            c.execute(
                f"INSERT INTO llm_calls (ts, {', '.join(cols)}) VALUES (?, {', '.join('?' for _ in cols)})",
                (now_iso(), *values),
            )

    def llm_usage(self, run_id: str | None = None) -> list[dict]:
        q = """SELECT role, provider, model, COUNT(*) AS calls, SUM(cached) AS cached_calls,
                      SUM(prompt_tokens) AS prompt_tokens, SUM(completion_tokens) AS completion_tokens,
                      AVG(CASE WHEN cached=0 THEN latency_ms END) AS avg_latency_ms,
                      SUM(1-ok) AS errors, SUM(fallback) AS fallbacks
               FROM llm_calls"""
        args: tuple = ()
        if run_id:
            q += " WHERE run_id=?"
            args = (run_id,)
        q += " GROUP BY role, provider, model ORDER BY calls DESC"
        with self._conn() as c:
            return [dict(r) for r in c.execute(q, args).fetchall()]

    def run_token_total(self, run_id: str) -> int:
        with self._conn() as c:
            row = c.execute(
                "SELECT COALESCE(SUM(prompt_tokens + completion_tokens), 0) FROM llm_calls WHERE run_id=? AND cached=0",
                (run_id,),
            ).fetchone()
        return int(row[0])

    def recent_llm_calls(self, limit: int = 100) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM llm_calls ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]

    # ----------------------------------------------------------------- cache
    def cache_get(self, key: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT response_json FROM llm_cache WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def cache_put(self, key: str, response: dict) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO llm_cache (key, created_at, response_json) VALUES (?,?,?)",
                (key, now_iso(), json.dumps(response)),
            )

    def cache_delete_scope(self, scope: str) -> int:
        with self._conn() as c:
            return c.execute("DELETE FROM llm_cache WHERE key >= ? AND key < ?", (f"{scope}:", f"{scope};")).rowcount

    def cache_clear(self) -> int:
        with self._conn() as c:
            return c.execute("DELETE FROM llm_cache").rowcount

    def cache_size(self) -> int:
        with self._conn() as c:
            return int(c.execute("SELECT COUNT(*) FROM llm_cache").fetchone()[0])

    # ----------------------------------------------------------------- stats
    def overview_stats(self) -> dict:
        with self._conn() as c:
            agents = c.execute("SELECT COUNT(*) FROM agents").fetchone()[0]
            evaluated = c.execute("SELECT COUNT(*) FROM agents WHERE final_score IS NOT NULL").fetchone()[0]
            attention = c.execute(
                "SELECT COUNT(*) FROM agents WHERE status IN ('failed','interrupted') OR readiness IN ('not_ready','ready_with_caveats')"
            ).fetchone()[0]
            # every scored agent version is one full pass of its frozen eval set; unlike the audit log, versions also
            # exist for agents imported as bundles (e.g. the demos seeded on a fresh hosted instance)
            eval_runs = c.execute("SELECT COUNT(*) FROM agent_versions WHERE score IS NOT NULL").fetchone()[0]
            calls = c.execute(
                "SELECT COUNT(*), COALESCE(SUM(prompt_tokens+completion_tokens),0), COALESCE(SUM(cached),0) FROM llm_calls"
            ).fetchone()
        return {
            "agents": agents,
            "evaluated": evaluated,
            "attention": attention,
            "eval_runs": eval_runs,
            "llm_calls": calls[0],
            "llm_tokens": calls[1],
            "llm_cached": calls[2],
        }


_STORES: dict[str, Store] = {}
_STORES_LOCK = threading.Lock()


def get_store(db_path: str | Path | None = None) -> Store:
    if db_path is None:
        from anchorty.config import get_settings

        db_path = get_settings().db_path
    key = str(Path(db_path).resolve())
    with _STORES_LOCK:
        if key not in _STORES:
            _STORES[key] = Store(db_path)
        return _STORES[key]
