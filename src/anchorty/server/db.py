"""Accounts, ownership, keys, jobs and chats, in the same SQLite file as the engine's own tables.

Every query about an agent takes the user id, so there is no way to ask for an agent without saying who is asking.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
import uuid
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from anchorty.persistence.store import Store

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, google_sub TEXT UNIQUE, email TEXT, name TEXT,
    created_at REAL NOT NULL, expires_at REAL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS provider_keys (
    user_id TEXT NOT NULL, provider TEXT NOT NULL, secret BLOB NOT NULL, last4 TEXT NOT NULL,
    status TEXT NOT NULL, updated_at REAL NOT NULL, PRIMARY KEY (user_id, provider)
);
CREATE TABLE IF NOT EXISTS hosted_agents (
    agent_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, provider TEXT NOT NULL, funding TEXT NOT NULL,
    unattended INTEGER NOT NULL DEFAULT 0, stage TEXT NOT NULL, reason_json TEXT NOT NULL DEFAULT 'null',
    created_at REAL NOT NULL, updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hosted_user ON hosted_agents(user_id);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id TEXT NOT NULL, user_id TEXT NOT NULL, kind TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL, run_after REAL NOT NULL, lease_until REAL NOT NULL DEFAULT 0,
    worker TEXT, attempts INTEGER NOT NULL DEFAULT 0, pauses INTEGER NOT NULL DEFAULT 0, cancel INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL, error TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_one_active ON jobs(agent_id) WHERE status IN ('queued', 'running');
CREATE TABLE IF NOT EXISTS free_builds (
    person TEXT PRIMARY KEY, agent_id TEXT NOT NULL, day TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_counts (
    subject TEXT NOT NULL, day TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY (subject, day)
);
CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, user_id TEXT NOT NULL, title TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chats_agent ON chats(agent_id, user_id);
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL, role TEXT NOT NULL, body_json TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_chat ON chat_messages(chat_id, id);
"""

_SCHEMA += """
CREATE TABLE IF NOT EXISTS agent_releases (
    agent_id TEXT NOT NULL, n INTEGER NOT NULL, created_at REAL NOT NULL, tested_at TEXT NOT NULL, score REAL NOT NULL,
    verdict TEXT NOT NULL, tests TEXT NOT NULL, fingerprint TEXT NOT NULL, based_on INTEGER, PRIMARY KEY (agent_id, n)
);
CREATE TABLE IF NOT EXISTS shares (
    agent_id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, enabled INTEGER NOT NULL, show_details INTEGER NOT NULL,
    daily_messages INTEGER NOT NULL, embed INTEGER NOT NULL, embed_sites TEXT NOT NULL DEFAULT '[]', created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_keys (
    id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE, name TEXT NOT NULL, last4 TEXT NOT NULL,
    daily_messages INTEGER NOT NULL, created_at REAL NOT NULL, last_used_at REAL
);
CREATE INDEX IF NOT EXISTS idx_agent_keys ON agent_keys(agent_id);
"""
_SCHEMA += """
CREATE TABLE IF NOT EXISTS message_votes (message_id INTEGER PRIMARY KEY, helpful INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id TEXT NOT NULL, contact TEXT NOT NULL, note TEXT NOT NULL, conversation_json TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_contacts_agent ON contacts(agent_id);
CREATE TRIGGER IF NOT EXISTS votes_go_with_messages AFTER DELETE ON chat_messages BEGIN
    DELETE FROM message_votes WHERE message_id = OLD.id;
END;
"""
_SCHEMA += """
CREATE TABLE IF NOT EXISTS trials (
    id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id TEXT NOT NULL, release INTEGER NOT NULL, model TEXT NOT NULL,
    status TEXT NOT NULL, result_json TEXT NOT NULL DEFAULT 'null', created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trials_agent ON trials(agent_id);
"""
_SCHEMA += """
CREATE TABLE IF NOT EXISTS sent_messages (
    agent_id TEXT NOT NULL, sender TEXT NOT NULL, client_id TEXT NOT NULL, chat_id TEXT, message_id INTEGER, created_at REAL NOT NULL,
    PRIMARY KEY (agent_id, sender, client_id)
);
"""
_ADDED = {"hosted_agents": {"release": "INTEGER", "files_changed": "INTEGER NOT NULL DEFAULT 0", "watch": "TEXT NOT NULL DEFAULT 'off'",
                           "next_check": "REAL NOT NULL DEFAULT 0", "model": "TEXT NOT NULL DEFAULT ''"},
          "agent_releases": {"model": "TEXT NOT NULL DEFAULT ':'"},
          "contacts": {"conversation_json": "TEXT NOT NULL DEFAULT '[]'"},
          "shares": {"contact": "INTEGER NOT NULL DEFAULT 0", "suggested": "TEXT NOT NULL DEFAULT '[]'"}}  # columns newer than the table

LEASE_S = 45.0
ANSWER_S = 300.0  # an answer that takes longer than this has been lost


def today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class ServerDB:
    def __init__(self, store: Store, secret_key: str):
        self.store = store
        self._box = Fernet(secret_key.encode())
        with self._conn() as c:
            c.executescript(_SCHEMA)
            for table, columns in _ADDED.items():
                have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
                for name, kind in columns.items():
                    if name not in have:
                        c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")

    def _conn(self):  # noqa: ANN202
        return self.store._conn()

    def _one(self, sql: str, *args: Any) -> dict | None:
        with self._conn() as c:
            row = c.execute(sql, args).fetchone()
        return dict(row) if row else None

    def _all(self, sql: str, *args: Any) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute(sql, args).fetchall()]

    def _run(self, sql: str, *args: Any) -> int:
        with self._conn() as c:
            return c.execute(sql, args).rowcount

    # ------------------------------------------------------------- people
    def create_guest(self, hours: float) -> dict:
        now, uid = time.time(), f"u_{uuid.uuid4().hex}"
        self._run("INSERT INTO users (id, kind, created_at, expires_at) VALUES (?, 'guest', ?, ?)", uid, now, now + hours * 3600)
        return self.user(uid)  # type: ignore[return-value]

    def user(self, user_id: str) -> dict | None:
        return self._one("SELECT * FROM users WHERE id=?", user_id)

    def sign_in(self, sub: str, email: str, name: str, guest_id: str | None) -> dict:
        """The account for a Google identity. Work done as a guest moves into it, running builds included."""
        with self._conn() as c:
            row = c.execute("SELECT id FROM users WHERE google_sub=?", (sub,)).fetchone()
            uid = row["id"] if row else f"u_{uuid.uuid4().hex}"
            if row:
                c.execute("UPDATE users SET email=?, name=? WHERE id=?", (email, name, uid))
            else:
                c.execute("INSERT INTO users (id, kind, google_sub, email, name, created_at) VALUES (?, 'google', ?, ?, ?, ?)", (uid, sub, email, name, time.time()))
            guest = c.execute("SELECT id FROM users WHERE id=? AND kind='guest'", (guest_id,)).fetchone() if guest_id else None
            if guest:
                for table in ("hosted_agents", "jobs", "chats"):
                    c.execute(f"UPDATE {table} SET user_id=? WHERE user_id=?", (uid, guest_id))
                c.execute("UPDATE OR IGNORE provider_keys SET user_id=? WHERE user_id=?", (uid, guest_id))
                c.execute("DELETE FROM provider_keys WHERE user_id=?", (guest_id,))
                c.execute("DELETE FROM sessions WHERE user_id=?", (guest_id,))
                c.execute("DELETE FROM users WHERE id=?", (guest_id,))
        return self.user(uid)  # type: ignore[return-value]

    def delete_user(self, user_id: str) -> None:
        """The account itself. Its agents have files on disk and are deleted by the caller first."""
        with self._conn() as c:
            c.execute("DELETE FROM chat_messages WHERE chat_id IN (SELECT id FROM chats WHERE user_id=?)", (user_id,))
            for table in ("sessions", "provider_keys", "chats", "jobs"):
                c.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))
            c.execute("DELETE FROM users WHERE id=?", (user_id,))

    def expired_guests(self) -> list[str]:
        return [r["id"] for r in self._all("SELECT id FROM users WHERE kind='guest' AND expires_at < ?", time.time())]

    # ----------------------------------------------------------- sessions
    def open_session(self, user: dict, days: int) -> tuple[str, float]:
        token, now = secrets.token_urlsafe(32), time.time()
        expires = min(now + days * 86400, user["expires_at"] or float("inf"))
        self._run("INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)", _hash(token), user["id"], now, expires)
        return token, expires

    def session_user(self, token: str) -> dict | None:
        return self._one("SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash=? AND s.expires_at > ?", _hash(token), time.time())

    def close_session(self, token: str) -> None:
        self._run("DELETE FROM sessions WHERE token_hash=?", _hash(token))

    def drop_expired(self) -> None:
        self._run("DELETE FROM sessions WHERE expires_at < ?", time.time())
        month_ago = time.time() - 30 * 86400
        self._run("DELETE FROM chat_messages WHERE chat_id IN (SELECT id FROM chats WHERE user_id='public' AND created_at < ?)", month_ago)
        self._run("DELETE FROM chats WHERE user_id='public' AND created_at < ?", month_ago)
        self._run("DELETE FROM contacts WHERE created_at < ?", time.time() - 90 * 86400)
        self._run("DELETE FROM sent_messages WHERE created_at < ?", time.time() - 86400)
        self._run("DELETE FROM daily_counts WHERE day < ?", time.strftime("%Y-%m-%d", time.gmtime(time.time() - 7 * 86400)))

    # --------------------------------------------------------------- keys
    def save_key(self, user_id: str, provider: str, secret: str, status: str) -> None:
        self._run("INSERT INTO provider_keys (user_id, provider, secret, last4, status, updated_at) VALUES (?,?,?,?,?,?) "
                  "ON CONFLICT(user_id, provider) DO UPDATE SET secret=excluded.secret, last4=excluded.last4, status=excluded.status, updated_at=excluded.updated_at",
                  user_id, provider, self._box.encrypt(secret.encode()), secret[-4:], status, time.time())

    def key_secret(self, user_id: str, provider: str) -> str | None:
        row = self._one("SELECT secret FROM provider_keys WHERE user_id=? AND provider=?", user_id, provider)
        try:
            return self._box.decrypt(row["secret"]).decode() if row else None
        except InvalidToken:  # the site's secret key was changed; the user has to enter the key again
            return None

    def set_key_status(self, user_id: str, provider: str, status: str) -> None:
        self._run("UPDATE provider_keys SET status=? WHERE user_id=? AND provider=?", status, user_id, provider)

    def keys(self, user_id: str) -> list[dict]:
        return self._all("SELECT provider, last4, status FROM provider_keys WHERE user_id=? ORDER BY provider", user_id)

    def delete_key(self, user_id: str, provider: str) -> bool:
        return self._run("DELETE FROM provider_keys WHERE user_id=? AND provider=?", user_id, provider) > 0

    # ------------------------------------------------------------- agents
    def add_agent(self, agent_id: str, user_id: str, provider: str, funding: str, unattended: bool) -> None:
        now = time.time()
        self._run("INSERT INTO hosted_agents (agent_id, user_id, provider, funding, unattended, stage, created_at, updated_at) VALUES (?,?,?,?,?,'collecting',?,?)",
                  agent_id, user_id, provider, funding, int(unattended), now, now)

    _AGENT = ("SELECT h.*, a.name, a.brief, a.root_dir, COALESCE(r.score, a.final_score) AS final_score, COALESCE(r.verdict, a.readiness) AS readiness, r.model AS release_model "
              "FROM hosted_agents h JOIN agents a ON a.id = h.agent_id LEFT JOIN agent_releases r ON r.agent_id = h.agent_id AND r.n = h.release")

    @staticmethod
    def _agent_row(row: dict | None) -> dict | None:
        return {**{k: v for k, v in row.items() if k != "reason_json"}, "reason": json.loads(row["reason_json"])} if row else None

    def agent(self, agent_id: str, user_id: str) -> dict | None:
        return self._agent_row(self._one(f"{self._AGENT} WHERE h.agent_id=? AND h.user_id=?", agent_id, user_id))

    def agents(self, user_id: str) -> list[dict]:
        return [self._agent_row(r) for r in self._all(f"{self._AGENT} WHERE h.user_id=? ORDER BY h.created_at DESC", user_id)]  # type: ignore[misc]

    def set_stage(self, agent_id: str, stage: str, reason: dict | None = None) -> None:
        with self._conn() as c:
            self._stage(c, agent_id, stage, reason)

    def owner(self, agent_id: str) -> dict | None:
        """For the worker, which acts for whoever owns the agent. Routes must use `agent`."""
        return self._agent_row(self._one(f"{self._AGENT} WHERE h.agent_id=?", agent_id))

    def edit_setup(self, agent_id: str, brief: str | None, unattended: bool | None) -> bool:
        """Change an agent that has not been started. False if it was, even a moment ago."""
        with self._conn() as c:
            if not c.execute("UPDATE hosted_agents SET unattended=COALESCE(?, unattended), updated_at=? WHERE agent_id=? AND stage='collecting'",
                             (None if unattended is None else int(unattended), time.time(), agent_id)).rowcount:
                return False
            if brief is not None:
                c.execute("UPDATE agents SET brief=? WHERE id=?", (brief, agent_id))
            return True

    def set_funding(self, agent_id: str, provider: str, funding: str) -> None:
        self._run("UPDATE hosted_agents SET model=CASE WHEN provider=? THEN model ELSE '' END, provider=?, funding=? WHERE agent_id=?", provider, provider, funding, agent_id)

    def forget_agent(self, agent_id: str) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM chat_messages WHERE chat_id IN (SELECT id FROM chats WHERE agent_id=?)", (agent_id,))
            for table in ("chats", "jobs", "agent_releases", "shares", "agent_keys", "contacts", "trials", "sent_messages", "hosted_agents"):
                c.execute(f"DELETE FROM {table} WHERE agent_id=?", (agent_id,))

    def mark_files_changed(self, agent_id: str) -> None:
        self._run("UPDATE hosted_agents SET files_changed=1 WHERE agent_id=? AND stage != 'collecting'", agent_id)

    def set_watch(self, agent_id: str, mode: str, first_check: float) -> None:
        self._run("UPDATE hosted_agents SET watch=?, next_check=? WHERE agent_id=?", mode, first_check, agent_id)

    def claim_page_check(self, every_s: float) -> str | None:
        """An agent whose web pages are due for a look. Moves its next look on at once, so two workers don't both go."""
        now = time.time()
        with self._conn() as c:
            row = c.execute("""UPDATE hosted_agents SET next_check=? WHERE agent_id = (SELECT agent_id FROM hosted_agents
                               WHERE watch != 'off' AND stage='ready' AND next_check < ? ORDER BY next_check LIMIT 1) RETURNING agent_id""", (now + every_s, now)).fetchone()
        return row["agent_id"] if row else None

    # ----------------------------------------------------------- versions
    def add_release(self, agent_id: str, n: int, card: dict, fingerprint: str, based_on: int | None, model: str) -> None:
        """`model` is "provider:model" as chosen by the owner, or "provider:" for the usual one."""
        self._run("INSERT INTO agent_releases (agent_id, n, created_at, tested_at, score, verdict, tests, fingerprint, based_on, model) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  agent_id, n, time.time(), card["generated_at"], card["final_score"], card["readiness"]["status"], card["eval_set_hash"], fingerprint, based_on, model)

    def releases(self, agent_id: str) -> list[dict]:
        """Newest first."""
        return self._all("SELECT * FROM agent_releases WHERE agent_id=? ORDER BY n DESC", agent_id)

    def drop_release(self, agent_id: str, n: int) -> None:
        self._run("DELETE FROM agent_releases WHERE agent_id=? AND n=?", agent_id, n)

    def set_release(self, agent_id: str, n: int) -> None:
        self._run("UPDATE hosted_agents SET release=?, files_changed=0, stage='ready', reason_json='null', updated_at=? WHERE agent_id=?", n, time.time(), agent_id)

    def test_set_numbers(self, agent_id: str) -> dict[int, int]:
        """Version to test set number. Versions with the same number answered the same questions, so their scores compare."""
        numbers: dict[str, int] = {}
        return {r["n"]: numbers.setdefault(r["tests"], len(numbers) + 1) for r in reversed(self.releases(agent_id))}

    def test_set_number(self, agent_id: str, n: int | None) -> int:
        return self.test_set_numbers(agent_id).get(n or 0, 1)

    # ------------------------------------------------------- model trials
    def set_model(self, agent_id: str, model: str) -> None:
        self._run("UPDATE hosted_agents SET model=? WHERE agent_id=?", model, agent_id)

    @staticmethod
    def _trial_row(row: dict) -> dict:
        return {**{k: v for k, v in row.items() if k not in ("result_json", "agent_id")}, "result": json.loads(row["result_json"])}

    def add_trial(self, agent_id: str, release: int, model: str) -> dict:
        with self._conn() as c:
            tid = c.execute("INSERT INTO trials (agent_id, release, model, status, created_at) VALUES (?,?,?,'waiting',?)", (agent_id, release, model, time.time())).lastrowid
        return self.trial(tid)  # type: ignore[arg-type, return-value]

    def forget_old_trials(self, agent_id: str, keep: int) -> None:
        self._run("DELETE FROM trials WHERE agent_id=? AND id NOT IN (SELECT id FROM trials WHERE agent_id=? ORDER BY id DESC LIMIT ?)", agent_id, agent_id, keep)

    def trial(self, trial_id: int) -> dict | None:
        row = self._one("SELECT * FROM trials WHERE id=?", trial_id)
        return self._trial_row(row) if row else None

    def trials(self, agent_id: str) -> list[dict]:
        return [self._trial_row(r) for r in self._all("SELECT * FROM trials WHERE agent_id=? ORDER BY id DESC", agent_id)]

    def set_trial(self, trial_id: int, status: str, result: dict | None = None) -> None:
        self._run("UPDATE trials SET status=?, result_json=? WHERE id=?", status, json.dumps(result), trial_id)

    def drop_trial(self, trial_id: int) -> None:
        self._run("DELETE FROM trials WHERE id=?", trial_id)

    # ------------------------------------------------------------ sharing
    @staticmethod
    def _share_row(row: dict | None) -> dict | None:
        return {**row, "embed_sites": json.loads(row["embed_sites"]), "suggested": json.loads(row["suggested"])} if row else None

    def share(self, agent_id: str) -> dict | None:
        return self._share_row(self._one("SELECT * FROM shares WHERE agent_id=?", agent_id))

    def share_by_slug(self, slug: str) -> dict | None:
        return self._share_row(self._one("SELECT * FROM shares WHERE slug=?", slug))

    def save_share(self, agent_id: str, enabled: bool, show_details: bool, daily_messages: int, embed: bool, embed_sites: list[str],
                   contact: bool = False, suggested: list[str] | None = None) -> dict:
        """The address is made once and kept, so switching a link off and on again does not break it."""
        self._run("INSERT INTO shares (agent_id, slug, enabled, show_details, daily_messages, embed, embed_sites, contact, suggested, created_at) VALUES (?,?,?,?,?,?,?,?,?,?) "
                  "ON CONFLICT(agent_id) DO UPDATE SET enabled=excluded.enabled, show_details=excluded.show_details, daily_messages=excluded.daily_messages, "
                  "embed=excluded.embed, embed_sites=excluded.embed_sites, contact=excluded.contact, suggested=excluded.suggested",
                  agent_id, secrets.token_hex(8), int(enabled), int(show_details), daily_messages, int(embed), json.dumps(embed_sites),
                  int(contact), json.dumps(suggested or []), time.time())
        return self.share(agent_id)  # type: ignore[return-value]

    # --------------------------------------------- what people outside said
    def outside_questions(self, agent_id: str, days: int, limit: int) -> list[dict]:
        """Newest first: each question with what became of it, without anything about who asked."""
        rows = self._all("""SELECT q.chat_id, q.body_json AS asked, a.body_json AS answer, q.created_at AS at, v.helpful FROM chats c
                            JOIN chat_messages q ON q.chat_id = c.id AND q.role = 'user'
                            JOIN chat_messages a ON a.id = (SELECT MIN(id) FROM chat_messages WHERE chat_id = c.id AND role = 'assistant' AND id > q.id)
                            LEFT JOIN message_votes v ON v.message_id = a.id
                            WHERE c.agent_id = ? AND c.user_id = 'public' AND q.created_at > ? ORDER BY q.id DESC LIMIT ?""", agent_id, time.time() - days * 86400, limit)
        return [{"chat_id": r["chat_id"], "question": json.loads(r["asked"])["text"], "declined": bool(json.loads(r["answer"])["declined"]), "at": r["at"],
                 "day": time.strftime("%Y-%m-%d", time.gmtime(r["at"])), "helpful": r["helpful"]} for r in rows]

    def vote(self, agent_id: str, chat_id: str, message_id: int, helpful: bool) -> bool:
        return self._run("INSERT INTO message_votes (message_id, helpful) SELECT m.id, ? FROM chat_messages m JOIN chats c ON c.id = m.chat_id "
                         "WHERE m.id=? AND c.id=? AND c.agent_id=? AND c.user_id='public' AND m.role='assistant' ON CONFLICT(message_id) DO UPDATE SET helpful=excluded.helpful",
                         int(helpful), message_id, chat_id, agent_id) > 0

    def add_contact(self, agent_id: str, contact: str, note: str, chat_id: str | None) -> None:
        """Keeps a copy of the conversation, not a link to it: what the visitor asks afterwards is not the owner's business."""
        said = [{"role": m["role"], "text": m["text"]} for m in self.messages(chat_id)] if chat_id else []
        self._run("INSERT INTO contacts (agent_id, contact, note, conversation_json, created_at) VALUES (?,?,?,?,?)", agent_id, contact, note,
                  json.dumps(said), time.time())

    def contacts(self, agent_id: str) -> list[dict]:
        return self._all("SELECT * FROM contacts WHERE agent_id=? ORDER BY id DESC", agent_id)

    def delete_contact(self, agent_id: str, contact_id: int) -> bool:
        return self._run("DELETE FROM contacts WHERE agent_id=? AND id=?", agent_id, contact_id) > 0

    def add_agent_key(self, agent_id: str, name: str, daily_messages: int) -> tuple[str, dict]:
        token, kid = f"ak_{secrets.token_urlsafe(32)}", f"key_{uuid.uuid4().hex[:12]}"
        self._run("INSERT INTO agent_keys (id, agent_id, token_hash, name, last4, daily_messages, created_at) VALUES (?,?,?,?,?,?,?)",
                  kid, agent_id, _hash(token), name, token[-4:], daily_messages, time.time())
        return token, next(k for k in self.agent_keys(agent_id) if k["id"] == kid)

    def agent_keys(self, agent_id: str) -> list[dict]:
        return self._all("SELECT id, name, last4, daily_messages, created_at, last_used_at FROM agent_keys WHERE agent_id=? ORDER BY created_at", agent_id)

    def agent_key(self, token: str) -> dict | None:
        row = self._one("SELECT * FROM agent_keys WHERE token_hash=?", _hash(token))
        if row:
            self._run("UPDATE agent_keys SET last_used_at=? WHERE id=?", time.time(), row["id"])
        return row

    def delete_agent_key(self, agent_id: str, key_id: str) -> bool:
        return self._run("DELETE FROM agent_keys WHERE agent_id=? AND id=?", agent_id, key_id) > 0

    # ---------------------------------------------------------- free pool
    # `person` is the Google identity, not the account, so deleting an account does not earn another free build
    def claim_free_build(self, person: str, agent_id: str, per_day: int) -> bool:
        """One free build per person, ever, while today's pool lasts. Checked and taken in a single statement."""
        return self._run("INSERT OR IGNORE INTO free_builds (person, agent_id, day) SELECT ?, ?, ? WHERE (SELECT COUNT(*) FROM free_builds WHERE day=?) < ?",
                         person, agent_id, today(), today(), per_day) > 0

    def release_free_build(self, agent_id: str) -> None:
        self._run("DELETE FROM free_builds WHERE agent_id=?", agent_id)

    def free_build_status(self, person: str, per_day: int) -> str:
        if per_day <= 0:
            return "off"
        if self._one("SELECT 1 AS x FROM free_builds WHERE person=?", person):
            return "used"
        taken = self._one("SELECT COUNT(*) AS n FROM free_builds WHERE day=?", today())
        return "available" if taken and taken["n"] < per_day else "all_taken"

    def count_today(self, subject: str, limit: int) -> bool:
        """Count one use; False once `limit` is reached for the day."""
        return self._run("INSERT INTO daily_counts (subject, day, n) SELECT ?, ?, 1 WHERE ? > 0 ON CONFLICT(subject, day) DO UPDATE SET n = n + 1 WHERE n < ?",
                         subject, today(), limit, limit) > 0

    # --------------------------------------------------------------- jobs
    @staticmethod
    def _enqueue(c: Any, agent_id: str, kind: str, payload: dict, delay_s: float = 0.0, pauses: int = 0) -> None:
        now = time.time()
        c.execute("INSERT INTO jobs (agent_id, user_id, kind, payload_json, status, run_after, pauses, created_at) "
                  "SELECT agent_id, user_id, ?, ?, 'queued', ?, ?, ? FROM hosted_agents WHERE agent_id=?", (kind, json.dumps(payload), now + delay_s, pauses, now, agent_id))

    @staticmethod
    def _stage(c: Any, agent_id: str, stage: str, reason: dict | None) -> None:
        c.execute("UPDATE hosted_agents SET stage=?, reason_json=?, updated_at=? WHERE agent_id=?", (stage, json.dumps(reason), time.time(), agent_id))

    def begin(self, agent_id: str, expected: tuple[str, ...], stage: str, kind: str, payload: dict | None = None) -> bool:
        """Move an agent on and queue the work for it, together. False if it was not in an expected stage (a double click)."""
        marks = ",".join("?" for _ in expected)
        with self._conn() as c:
            moved = c.execute(f"UPDATE hosted_agents SET stage=?, reason_json='null', updated_at=? WHERE agent_id=? AND stage IN ({marks}) "
                              "AND NOT EXISTS (SELECT 1 FROM jobs WHERE agent_id=? AND status IN ('queued','running'))",
                              (stage, time.time(), agent_id, *expected, agent_id)).rowcount
            if moved:
                self._enqueue(c, agent_id, kind, payload or {})
            return moved > 0

    def finish(self, job: dict, worker: str, stage: str, reason: dict | None = None, then: str | None = None, payload: dict | None = None,
               delay_s: float = 0.0, pauses: int = 0, release: int | None = None, files_tested: bool = False) -> bool:
        """End a job, record where that leaves the agent and queue what follows, all or nothing.
        False if the job is no longer this worker's, in which case nothing it found out counts."""
        with self._conn() as c:
            if not c.execute("UPDATE jobs SET status='done' WHERE id=? AND worker=? AND status='running'", (job["id"], worker)).rowcount:
                return False
            self._stage(c, job["agent_id"], stage, reason)
            if release is not None:
                c.execute("UPDATE hosted_agents SET release=? WHERE agent_id=?", (release, job["agent_id"]))
            if files_tested:
                c.execute("UPDATE hosted_agents SET files_changed=0 WHERE agent_id=?", (job["agent_id"],))
            if then:
                self._enqueue(c, job["agent_id"], then, payload or {}, delay_s, pauses)
            return True

    def last_job(self, agent_id: str) -> dict | None:
        row = self._one("SELECT * FROM jobs WHERE agent_id=? ORDER BY id DESC LIMIT 1", agent_id)
        return {**row, "payload": json.loads(row["payload_json"])} if row else None

    def claim_job(self, worker: str, kinds: tuple[str, ...]) -> dict | None:
        """Take the oldest job that is due, or one whose worker died. One statement, so two workers can't take the same."""
        now = time.time()
        marks = ",".join("?" for _ in kinds)
        with self._conn() as c:
            row = c.execute(
                f"""UPDATE jobs SET status='running', worker=?, lease_until=?, attempts=attempts+1 WHERE id = (
                      SELECT j.id FROM jobs j WHERE j.kind IN ({marks})
                        AND ((j.status='queued' AND j.run_after <= ?) OR (j.status='running' AND j.lease_until < ?))
                        AND (j.kind != 'build' OR NOT EXISTS (
                          SELECT 1 FROM jobs o WHERE o.user_id=j.user_id AND o.kind='build' AND o.status='running' AND o.lease_until >= ? AND o.id != j.id))
                      ORDER BY j.run_after LIMIT 1) RETURNING *""",
                (worker, now + LEASE_S, *kinds, now, now, now)).fetchone()
        return {**dict(row), "payload": json.loads(row["payload_json"])} if row else None

    def renew_lease(self, job_id: int, worker: str) -> bool:
        return self._run("UPDATE jobs SET lease_until=? WHERE id=? AND worker=? AND status='running'", time.time() + LEASE_S, job_id, worker) > 0

    def release_jobs(self, worker_prefix: str) -> None:
        """Hand back everything a worker that is shutting down on purpose was doing. Not counted as a failed attempt."""
        self._run("UPDATE jobs SET lease_until=0, attempts=attempts-1, worker=NULL WHERE status='running' AND substr(worker, 1, ?) = ?", len(worker_prefix), worker_prefix)

    def may_continue(self, job_id: int, worker: str) -> bool:
        """False once the user cancelled the job or another worker took it over."""
        row = self._one("SELECT cancel FROM jobs WHERE id=? AND worker=? AND status='running'", job_id, worker)
        return bool(row) and not row["cancel"]  # type: ignore[index]

    def active_job(self, agent_id: str) -> dict | None:
        return self._one("SELECT * FROM jobs WHERE agent_id=? AND status IN ('queued','running')", agent_id)

    def cancel_job(self, agent_id: str) -> str | None:
        """'cancelled' if it had not started, 'stopping' if a worker has to notice first, None if there was nothing."""
        with self._conn() as c:
            if c.execute("UPDATE jobs SET status='cancelled' WHERE agent_id=? AND status='queued'", (agent_id,)).rowcount:
                return "cancelled"
            return "stopping" if c.execute("UPDATE jobs SET cancel=1 WHERE agent_id=? AND status='running'", (agent_id,)).rowcount else None

    def drop_waiting(self, agent_id: str) -> bool:
        """Remove a job that waits for its next try. False if a worker has it already, which is then left alone."""
        with self._conn() as c:
            for row in c.execute("SELECT payload_json FROM jobs WHERE agent_id=? AND status='queued' AND kind='trial'", (agent_id,)).fetchall():
                c.execute("UPDATE trials SET status='stopped' WHERE id=?", (json.loads(row["payload_json"])["trial_id"],))
            c.execute("UPDATE jobs SET status='cancelled' WHERE agent_id=? AND status='queued'", (agent_id,))
            return c.execute("SELECT 1 FROM jobs WHERE agent_id=? AND status='running'", (agent_id,)).fetchone() is None

    def run_now(self, agent_id: str) -> bool:
        return self._run("UPDATE jobs SET run_after=? WHERE agent_id=? AND status='queued'", time.time(), agent_id) > 0

    def jobs_ahead(self, job: dict) -> int:
        row = self._one("SELECT COUNT(*) AS n FROM jobs WHERE status='queued' AND kind=? AND run_after < ? AND id != ?", job["kind"], job["run_after"], job["id"])
        return row["n"] if row else 0

    # -------------------------------------------------------------- chats
    def open_chat(self, agent_id: str, user_id: str, title: str) -> str:
        cid = f"c_{uuid.uuid4().hex}"
        self._run("INSERT INTO chats (id, agent_id, user_id, title, created_at) VALUES (?,?,?,?,?)", cid, agent_id, user_id, title, time.time())
        return cid

    def chat(self, chat_id: str, agent_id: str, user_id: str) -> dict | None:
        return self._one("SELECT * FROM chats WHERE id=? AND agent_id=? AND user_id=?", chat_id, agent_id, user_id)

    def chats(self, agent_id: str, user_id: str) -> list[dict]:
        return self._all("SELECT id, title, created_at FROM chats WHERE agent_id=? AND user_id=? ORDER BY created_at DESC LIMIT 100", agent_id, user_id)

    def add_message(self, chat_id: str, role: str, body: dict) -> int:
        with self._conn() as c:
            return int(c.execute("INSERT INTO chat_messages (chat_id, role, body_json, created_at) VALUES (?,?,?,?)", (chat_id, role, json.dumps(body), time.time())).lastrowid or 0)

    def claim_message(self, agent_id: str, sender: str, client_id: str) -> dict | None:
        """None if this message is new and now ours to answer; otherwise what became of it (`message_id` is null while it is being answered)."""
        now = time.time()
        with self._conn() as c:
            c.execute("DELETE FROM sent_messages WHERE agent_id=? AND sender=? AND client_id=? AND message_id IS NULL AND created_at < ?", (agent_id, sender, client_id, now - ANSWER_S))
            if c.execute("INSERT OR IGNORE INTO sent_messages (agent_id, sender, client_id, created_at) VALUES (?,?,?,?)", (agent_id, sender, client_id, now)).rowcount:
                return None
            return dict(c.execute("SELECT * FROM sent_messages WHERE agent_id=? AND sender=? AND client_id=?", (agent_id, sender, client_id)).fetchone())

    def settle_message(self, agent_id: str, sender: str, client_id: str, chat_id: str | None, message_id: int | None) -> None:
        """Remember the answer, or forget the attempt if there was none, so that it can be made again."""
        if message_id is None:
            self._run("DELETE FROM sent_messages WHERE agent_id=? AND sender=? AND client_id=?", agent_id, sender, client_id)
        else:
            self._run("UPDATE sent_messages SET chat_id=?, message_id=? WHERE agent_id=? AND sender=? AND client_id=?", chat_id, message_id, agent_id, sender, client_id)

    def message(self, message_id: int) -> dict | None:
        r = self._one("SELECT * FROM chat_messages WHERE id=?", message_id)
        return {"id": r["id"], "role": r["role"], **json.loads(r["body_json"])} if r else None

    def messages(self, chat_id: str) -> list[dict]:
        return [{"id": r["id"], "role": r["role"], "created_at": r["created_at"], **json.loads(r["body_json"])}
                for r in self._all("SELECT * FROM chat_messages WHERE chat_id=? ORDER BY id", chat_id)]
