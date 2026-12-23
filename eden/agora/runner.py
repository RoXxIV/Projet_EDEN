"""Agora : la boucle qui fait vivre le monde (un fil d'exécution), et sa sauvegarde SQLite.

Chaque tour est enregistré dès qu'il est joué : fermer la fenêtre arrête le monde, le relancer reprend au
tour suivant. Si Ollama ne répond pas, le tour est retenté plus tard, sans rien inventer.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

from ..ollama import OllamaClient, OllamaUnavailable
from .world import (SCHEMA, Agora, DecisionError, memory_due, memory_messages, new_state, store_memory)


class Store:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.lock = threading.Lock()
        with self.db:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK (id = 1), data TEXT)")
            self.db.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, round INTEGER, t TEXT, "
                            "type TEXT, agent TEXT, text TEXT, data TEXT)")
            self.db.execute("CREATE TABLE IF NOT EXISTS calls (id INTEGER PRIMARY KEY, round INTEGER, agent TEXT, "
                            "kind TEXT, prompt TEXT, raw TEXT, latency REAL, tokens_in INTEGER, tokens_out INTEGER)")

    def load(self) -> dict | None:
        row = self.db.execute("SELECT data FROM state WHERE id = 1").fetchone()
        return json.loads(row[0]) if row else None

    def commit(self, state: dict, events: list[dict], call: dict | None = None):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO state (id, data) VALUES (1, ?)", (json.dumps(state, ensure_ascii=False),))
            self.db.executemany("INSERT INTO events (round, t, type, agent, text, data) VALUES (?, ?, ?, ?, ?, ?)",
                                [(e["round"], e["t"], e["type"], e["agent"], e["text"],
                                  json.dumps(e["data"], ensure_ascii=False) if e["data"] else None) for e in events])
            if call:
                self.db.execute("INSERT INTO calls (round, agent, kind, prompt, raw, latency, tokens_in, tokens_out) "
                                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                (call["round"], call["agent"], call["kind"], call["prompt"], call["raw"],
                                 call["latency"], call["tokens_in"], call["tokens_out"]))

    def events(self, after: int = 0, limit: int = 300) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT id, round, t, type, agent, text FROM events WHERE id > ? ORDER BY id DESC "
                                   "LIMIT ?", (after, limit)).fetchall()
        return [dict(zip(("id", "round", "t", "type", "agent", "text"), r)) for r in reversed(rows)]

    def last_call(self, agent: str) -> dict | None:
        with self.lock:
            r = self.db.execute("SELECT round, prompt, raw, latency, tokens_in FROM calls WHERE agent = ? AND "
                                "kind = 'decision' ORDER BY id DESC LIMIT 1", (agent,)).fetchone()
        return dict(zip(("round", "prompt", "raw", "latency", "tokens_in"), r)) if r else None

    def close(self):
        self.db.close()


class AgoraRunner(threading.Thread):
    def __init__(self, cfg: dict, defn: dict, store: Store, log=print, client=None):
        super().__init__(daemon=True)
        self.cfg, self.defn, self.store, self.log = cfg, defn, store, log
        self.client = client or OllamaClient(dict(cfg["ollama"]))
        state = store.load()
        if state is None:
            state = new_state(defn)
            store.commit(state, [{"round": 0, "t": "ronde 1", "type": "monde", "agent": None,
                                  "text": f"L'Agora ouvre ses portes. Point de départ commun : {defn['objectif']}",
                                  "data": None}])
        self.world = Agora(state, defn)
        self.lock = threading.Lock()
        self.stop_flag = threading.Event()
        self.paused = False
        self.status = {"state": "demarrage", "text": "Démarrage…", "thinking": None}
        self.pause_s = float(cfg.get("agora", {}).get("pause_entre_tours_s", 2))

    def snapshot(self) -> dict:
        with self.lock:
            return json.loads(json.dumps(self.world.s))

    def set_status(self, state: str, text: str, thinking: str | None = None):
        with self.lock:
            self.status = {"state": state, "text": text, "thinking": thinking}

    def run(self):
        while not self.stop_flag.is_set():
            if self.paused:
                self.set_status("pause", "En pause.")
                self.stop_flag.wait(0.5)
                continue
            try:
                self.play_turn()
            except OllamaUnavailable as e:
                self.set_status("attente_ollama", f"Ollama ne répond pas ({e}). Nouvelle tentative dans 15 s.")
                self.log(f"Ollama indisponible : {e}")
                self.client.try_start_server()
                self.stop_flag.wait(15)
                continue
            except Exception as e:  # une erreur inattendue ne doit pas tuer le monde
                self.set_status("erreur", f"Erreur : {e}")
                self.log(f"Erreur pendant un tour : {e!r}")
                self.stop_flag.wait(10)
                continue
            if self.pause_s:
                self.stop_flag.wait(self.pause_s)

    def play_turn(self):
        w = self.world
        aid = w.current()
        a = w.agent(aid)
        self.set_status("reflexion", f"{a['name']} réfléchit…", aid)
        messages = [{"role": "system", "content": w.system_prompt(aid)}, {"role": "user", "content": w.observation(aid)}]
        decision, error, raw, lat, tin, tout = None, None, "", 0.0, 0, 0
        for attempt in range(2):
            r = self.client.chat(messages, SCHEMA)
            raw, lat, tin, tout = r["content"], lat + r["latency"], tin + r["tokens_in"], tout + r["tokens_out"]
            try:
                decision = w.parse(r["content"])
                break
            except DecisionError as e:
                error = str(e)
                messages = messages + [{"role": "assistant", "content": r["content"][:400]},
                                       {"role": "user", "content": f"Réponse invalide : {error}. Réponds uniquement par "
                                                                   "un objet JSON valide, avec « action » et « pensee »."}]
        call = {"round": w.s["round"], "agent": aid, "kind": "decision", "prompt": messages[1]["content"], "raw": raw,
                "latency": lat, "tokens_in": tin, "tokens_out": tout}
        with self.lock:
            w.events = []
            w.apply(aid, decision, error)
            label = w.label()
            due = memory_due(w.s, self.defn, aid)
            mem_msgs = memory_messages(w.s, aid) if due else None
            w.advance()
            events, state = w.events, json.loads(json.dumps(w.s))
        self.store.commit(state, events, call)
        if due:
            self.set_status("souvenir", f"{a['name']} se souvient…", aid)
            r = self.client.chat(mem_msgs, None, options={"num_predict": 220}, think=False)
            text = (r["content"] or "").strip()
            if text:
                with self.lock:
                    store_memory(w.s, aid, text, label)
                    w.events = [{"round": w.s["round"], "t": label, "type": "souvenir", "agent": aid,
                                 "text": f"Souvenir de {a['name']} : {text[:400]}", "data": None}]
                    events, state = w.events, json.loads(json.dumps(w.s))
                self.store.commit(state, events, {"round": state["round"], "agent": aid, "kind": "souvenir",
                                                  "prompt": mem_msgs[1]["content"], "raw": text,
                                                  "latency": r["latency"], "tokens_in": r["tokens_in"],
                                                  "tokens_out": r["tokens_out"]})
        self.set_status("en_cours", "En cours.")
