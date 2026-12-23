"""Persistance SQLite : mondes, état courant (à chaque pas), instantanés, événements, décisions, statistiques.

Chaque pas est validé dans une seule transaction : fermer l'exe à n'importe quel moment
reprend au dernier pas validé.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS worlds (
    id INTEGER PRIMARY KEY,
    seed INTEGER NOT NULL,
    parent_id INTEGER,
    parent_step INTEGER,
    created_at REAL NOT NULL,
    ended_at REAL,
    status TEXT NOT NULL DEFAULT 'actif',
    outcome TEXT,
    end_reason TEXT,
    controller TEXT,
    step INTEGER NOT NULL DEFAULT 0,
    day INTEGER NOT NULL DEFAULT 1,
    state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    world_id INTEGER NOT NULL,
    step INTEGER NOT NULL,
    day INTEGER NOT NULL,
    time TEXT NOT NULL,
    type TEXT NOT NULL,
    agent TEXT,
    text TEXT NOT NULL,
    data TEXT
);
CREATE INDEX IF NOT EXISTS ix_events_world ON events(world_id, id);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY,
    world_id INTEGER NOT NULL,
    step INTEGER NOT NULL,
    agent TEXT NOT NULL,
    decision TEXT,
    error TEXT,
    raw TEXT,
    controller TEXT,
    latency REAL,
    tokens_in INTEGER,
    tokens_out INTEGER,
    calls INTEGER
);
CREATE INDEX IF NOT EXISTS ix_decisions_world ON decisions(world_id, step);
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY,
    world_id INTEGER NOT NULL,
    step INTEGER NOT NULL,
    day INTEGER NOT NULL,
    reason TEXT,
    created_at REAL NOT NULL,
    state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chronicles (
    id INTEGER PRIMARY KEY,
    world_id INTEGER NOT NULL,
    day INTEGER NOT NULL,
    label TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at REAL NOT NULL,
    latency REAL
);
CREATE TABLE IF NOT EXISTS days (
    world_id INTEGER NOT NULL,
    day INTEGER NOT NULL,
    real_seconds REAL NOT NULL DEFAULT 0,
    calls INTEGER NOT NULL DEFAULT 0,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    latency REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (world_id, day)
);
"""


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(decisions)")}
        if "prompt" not in cols:  # V5 : contexte privé exact de chaque décision (traçabilité de l'audit)
            self.db.execute("ALTER TABLE decisions ADD COLUMN prompt TEXT")

    def close(self):
        with self.lock:
            self.db.close()

    # --- mondes ------------------------------------------------------------
    def create_world(self, state: dict, controller: str, parent_id=None, parent_step=None) -> int:
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO worlds(seed, parent_id, parent_step, created_at, controller, step, day, state) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (state["seed"], parent_id, parent_step, time.time(), controller, state["step"], 1, "{}"))
            wid = cur.lastrowid
            state["world_id"] = wid
            blob = json.dumps(state, ensure_ascii=False)
            self.db.execute("UPDATE worlds SET state=? WHERE id=?", (blob, wid))
            self.db.execute("INSERT INTO snapshots(world_id, step, day, reason, created_at, state) VALUES (?,?,?,?,?,?)",
                            (wid, state["step"], 1, "creation", time.time(), blob))
            return wid

    def active_world(self) -> dict | None:
        with self.lock:
            row = self.db.execute("SELECT * FROM worlds WHERE status='actif' ORDER BY id DESC LIMIT 1").fetchone()
            return dict(row) if row else None

    def world(self, wid: int) -> dict | None:
        with self.lock:
            row = self.db.execute("SELECT * FROM worlds WHERE id=?", (wid,)).fetchone()
            return dict(row) if row else None

    def list_worlds(self) -> list[dict]:
        with self.lock:
            rows = self.db.execute(
                "SELECT id, seed, parent_id, parent_step, created_at, ended_at, status, outcome, end_reason, "
                "controller, step, day FROM worlds ORDER BY id DESC").fetchall()
            return [dict(r) for r in rows]

    def set_world_status(self, wid: int, status: str, outcome=None, reason=None):
        with self.lock:
            self.db.execute("UPDATE worlds SET status=?, outcome=COALESCE(?, outcome), "
                            "end_reason=COALESCE(?, end_reason), ended_at=? WHERE id=?",
                            (status, outcome, reason, time.time() if status != "actif" else None, wid))

    def next_seed(self) -> int:
        with self.lock:
            row = self.db.execute("SELECT MAX(seed) AS s FROM worlds").fetchone()
            return (row["s"] or 41) + 1

    # --- pas ---------------------------------------------------------------
    def commit_step(self, wid: int, state: dict, blob: str, events: list[dict], decisions: list[dict],
                    real_seconds: float, snapshot_reason: str | None = None):
        with self.lock:
            db = self.db
            db.execute("BEGIN")
            try:
                db.execute("UPDATE worlds SET state=?, step=?, day=? WHERE id=?",
                           (blob, state["step"], _day_of(state), wid))
                db.executemany(
                    "INSERT INTO events(world_id, step, day, time, type, agent, text, data) VALUES (?,?,?,?,?,?,?,?)",
                    [(wid, e["step"], e["day"], e["time"], e["type"], e["agent"], e["text"],
                      json.dumps(e["data"], ensure_ascii=False) if e.get("data") else None) for e in events])
                db.executemany(
                    "INSERT INTO decisions(world_id, step, agent, decision, error, raw, controller, latency, "
                    "tokens_in, tokens_out, calls, prompt) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    [(wid, d["step"], d["agent"], json.dumps(d["decision"], ensure_ascii=False) if d.get("decision") else None,
                      d.get("error"), d.get("raw"), d.get("controller"), d.get("latency", 0), d.get("tokens_in", 0),
                      d.get("tokens_out", 0), d.get("calls", 0), d.get("prompt")) for d in decisions])
                step_day = _day_of_step(state, state["step"] - 1)
                db.execute("INSERT INTO days(world_id, day) VALUES (?,?) ON CONFLICT DO NOTHING", (wid, step_day))
                db.execute(
                    "UPDATE days SET real_seconds=real_seconds+?, calls=calls+?, tokens_in=tokens_in+?, "
                    "tokens_out=tokens_out+?, errors=errors+?, latency=latency+? WHERE world_id=? AND day=?",
                    (real_seconds, sum(d.get("calls", 0) for d in decisions),
                     sum(d.get("tokens_in", 0) for d in decisions), sum(d.get("tokens_out", 0) for d in decisions),
                     sum(1 for d in decisions if d.get("error")), sum(d.get("latency", 0) for d in decisions),
                     wid, step_day))
                if snapshot_reason:
                    db.execute("INSERT INTO snapshots(world_id, step, day, reason, created_at, state) "
                               "VALUES (?,?,?,?,?,?)", (wid, state["step"], _day_of(state), snapshot_reason,
                                                        time.time(), blob))
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise

    def add_snapshot(self, wid: int, state: dict, reason: str) -> int:
        with self.lock:
            cur = self.db.execute("INSERT INTO snapshots(world_id, step, day, reason, created_at, state) "
                                  "VALUES (?,?,?,?,?,?)", (wid, state["step"], _day_of(state), reason, time.time(),
                                                           json.dumps(state, ensure_ascii=False)))
            return cur.lastrowid

    def snapshots(self, wid: int) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT id, world_id, step, day, reason, created_at FROM snapshots "
                                   "WHERE world_id=? ORDER BY step", (wid,)).fetchall()
            return [dict(r) for r in rows]

    def snapshot_state(self, sid: int) -> tuple[dict, dict] | None:
        with self.lock:
            row = self.db.execute("SELECT * FROM snapshots WHERE id=?", (sid,)).fetchone()
            if not row:
                return None
            d = dict(row)
            return d, json.loads(d.pop("state"))

    # --- lecture -----------------------------------------------------------
    def events(self, wid: int, after: int = 0, agent: str | None = None, etype: str | None = None,
               limit: int = 200, before: int | None = None) -> list[dict]:
        q = "SELECT id, step, day, time, type, agent, text FROM events WHERE world_id=?"
        args: list = [wid]
        if after:
            q += " AND id>?"
            args.append(after)
        if before:
            q += " AND id<?"
            args.append(before)
        if agent:
            q += " AND agent=?"
            args.append(agent)
        if etype:
            q += " AND type=?"
            args.append(etype)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self.lock:
            rows = self.db.execute(q, args).fetchall()
        return [dict(r) for r in reversed(rows)]

    def events_for_day(self, wid: int, day: int) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT step, day, time, type, agent, text FROM events WHERE world_id=? AND day=? "
                                   "ORDER BY id", (wid, day)).fetchall()
        return [dict(r) for r in rows]

    def add_chronicle(self, wid: int, day: int, label: str, text: str, latency: float):
        with self.lock:
            self.db.execute("INSERT INTO chronicles(world_id, day, label, text, created_at, latency) "
                            "VALUES (?,?,?,?,?,?)", (wid, day, label, text, time.time(), latency))

    def chronicles_for(self, wid: int, day: int) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT id FROM chronicles WHERE world_id=? AND day=? AND label LIKE '%fin du monde%'",
                                   (wid, day)).fetchall()
        return [dict(r) for r in rows]

    def chronicles(self, wid: int | None = None) -> list[dict]:
        q = "SELECT id, world_id, day, label, text, created_at FROM chronicles"
        args: tuple = ()
        if wid:
            q += " WHERE world_id=?"
            args = (wid,)
        with self.lock:
            rows = self.db.execute(q + " ORDER BY id DESC LIMIT 200", args).fetchall()
        return [dict(r) for r in rows]

    def all_events(self, wid: int):
        with self.lock:
            rows = self.db.execute("SELECT * FROM events WHERE world_id=? ORDER BY id", (wid,)).fetchall()
        return [dict(r) for r in rows]

    def decisions(self, wid: int) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT * FROM decisions WHERE world_id=? ORDER BY id", (wid,)).fetchall()
        return [dict(r) for r in rows]

    def last_decisions(self, wid: int, agent: str, limit: int = 5) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT step, decision, error, raw, controller, latency, tokens_in, tokens_out "
                                   "FROM decisions WHERE world_id=? AND agent=? ORDER BY id DESC LIMIT ?",
                                   (wid, agent, limit)).fetchall()
        return [dict(r) for r in rows]

    def day_stats(self, wid: int) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT * FROM days WHERE world_id=? ORDER BY day", (wid,)).fetchall()
        return [dict(r) for r in rows]

    def totals(self, wid: int) -> dict:
        with self.lock:
            r = self.db.execute("SELECT COALESCE(SUM(real_seconds),0) rs, COALESCE(SUM(calls),0) calls, "
                                "COALESCE(SUM(tokens_in),0) tin, COALESCE(SUM(tokens_out),0) tout, "
                                "COALESCE(SUM(errors),0) err, COALESCE(SUM(latency),0) lat, COUNT(*) days "
                                "FROM days WHERE world_id=?", (wid,)).fetchone()
        return dict(r)


def _day_of_step(state: dict, step: int) -> int:
    sc = state["scenario"]
    return (sc["start_minute"] + max(0, step) * sc["minutes_per_step"]) // 1440 + 1


def _day_of(state: dict) -> int:
    return _day_of_step(state, state["step"])
