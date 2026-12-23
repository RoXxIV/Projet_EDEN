"""Serveur HTTP local (127.0.0.1) : interface Vue + API JSON en lecture, commandes en écriture."""
from __future__ import annotations

import csv
import io
import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__, clock
from .engine import ITEM_LABEL, Engine
from .prompt import ascii_map


def view_payload(state: dict, perspective: str | None = None) -> dict:
    """Données de rendu d'une vue figée (omnisciente, ou perception d'un habitant)."""
    eng = Engine(state)
    sc = state["scenario"]
    cells = []
    for y in range(sc["height"]):
        row = []
        for x in range(sc["width"]):
            row.append(eng.terrain(x, y))
        cells.append("".join(row))
    agents = []
    for a in state["agents"].values():
        if not a["alive"] or a["left"]:
            continue
        agents.append({"id": a["id"], "name": a["name"], "sex": a["sex"], "stage": eng.stage(a),
                       "pos": a["pos"], "generation": a["generation"],
                       "task": (a["task"] or {}).get("label") or (a["task"] or {}).get("kind")})
    view = {
        "width": sc["width"], "height": sc["height"], "cells": cells,
        "hits": state["wall"]["hits"], "open": state["wall"]["open"], "hits_to_open": sc["hits_to_open"],
        "objects": list(state["objects"].values()),
        "items": [i for i in state["items"].values() if i["holder"] is None]
                 + [{"id": i["id"], "kind": i["kind"], "holder": i["holder"], "pos": state["agents"][i["holder"]]["pos"],
                     "carried": True} for i in state["items"].values()
                    if i["kind"] == "stone" and i["holder"] in state["agents"]],
        "agents": agents, "holders": state.get("last_holders", {}),
        "arch_open": state["arch_open"] or bool(state.get("gate_open")),
        "speech": [dict(s, time=clock.hhmm(clock.minute_of_day(sc, s["step"])))
                   for s in state.get("speech_log", []) if s["step"] >= state["step"] - 12],
        # Pensées récentes (privées : dans la vue d'un habitant, seulement les siennes).
        "thoughts": [{"agent": a["id"], "text": a["last_thought"], "step": a.get("last_thought_step", 0),
                      "time": clock.hhmm(clock.minute_of_day(sc, a.get("last_thought_step", 0)))}
                     for a in state["agents"].values()
                     if a["alive"] and not a["left"] and a.get("last_thought")
                     and a.get("last_thought_step", -99) >= state["step"] - 12
                     and (not perspective or a["id"] == perspective)],
        "clock": clock.label(sc, state["step"]), "step": state["step"], "world": state["world_id"],
        "hearing_radius": sc["hearing_radius"], "vision_radius": sc["vision_radius"],
        "coords": eng.rule("coords"),
        "books_initial": sum(1 for b in state.get("books", {}).values() if b.get("step") == -1),
        "perspective": None,
    }
    a = state["agents"].get(perspective) if perspective else None
    if a:
        view["perspective"] = {
            "id": a["id"], "name": a["name"],
            "known": list(a["known_cells"].keys()),
            "visible": [f"{x},{y}" for (x, y) in eng.visible_cells(a)],
            "known_objects": list(a["known_objects"].keys()),
            "ascii": ascii_map(eng, a),
        }
    return view


def status_payload(runner) -> dict:
    state = runner.published()
    with runner.lock:
        st = dict(runner.status)
    out = {"version": __version__, "monde": runner.world_name, "status": st, "paused": runner.paused, "demo": runner.demo,
           "model": runner.model_info, "speed": runner.real_minutes_per_day, "world": None}
    if not state:
        return out
    eng = Engine(state)
    sc = state["scenario"]
    mod = clock.minute_of_day(sc, state["step"])
    ctrl = clock.parse_hhmm(sc["control_time"])
    holders = state.get("last_holders", {})
    agents = []
    for a in sorted(state["agents"].values(), key=lambda a: (a["born_step"] or -1, a["id"])):
        inv: dict[str, int] = {}
        for i in eng.held(a["id"]):
            inv[ITEM_LABEL[i["kind"]]] = inv.get(ITEM_LABEL[i["kind"]], 0) + 1
        alerts = []
        if a["alive"] and not a["left"]:
            if a["hydration"] <= 25:
                alerts.append("soif")
            if a["satiety"] <= 25:
                alerts.append("faim")
            if a.get("last_error"):
                alerts.append("refus : " + a["last_error"][:60])
        age_days = None if a["born_step"] is None else round(eng.age_minutes(a) / 1440, 1)
        agents.append({
            "id": a["id"], "name": a["name"], "sex": a["sex"], "generation": a["generation"],
            "stage": eng.stage(a) if a["alive"] else "décédé·e", "age_days": age_days,
            "alive": a["alive"], "left": a["left"], "death_cause": a["death_cause"],
            "pos": a["pos"], "satiety": a["satiety"], "hydration": a["hydration"],
            "activity": (a["task"] or {}).get("label") or ("suite d'actions" if a["queue"] else "décide…"),
            "inventory": inv, "alerts": alerts, "parents": a["parents"],
            "thinking": st.get("thinking") == a["id"], "thought": a.get("last_thought"),
        })
    totals = runner.store.totals(state["world_id"])
    out["world"] = {
        "id": state["world_id"], "seed": state["seed"], "step": state["step"], "clock": clock.label(sc, state["step"]),
        "day": clock.day(sc, state["step"]), "time": clock.hhmm(mod),
        "next_control": f"{sc['control_time']}" + (" (aujourd'hui)" if mod <= ctrl else " (demain)"),
        "control_known": state["control"]["known"],
        "buttons": {o["id"]: bool(holders.get(o["id"])) for o in state["objects"].values() if o["kind"] == "button"},
        "slabs": {o["id"]: bool(holders.get(o["id"])) for o in state["objects"].values() if o["kind"] == "slab"},
        "arch_open": state["arch_open"], "ended": state["ended"], "outcome": state["outcome"],
        "scenario": sc.get("name", "eden"), "modele": sc.get("modele") or sc.get("name", "eden"),
        "daily_control": eng.rule("daily_control"), "coords": eng.rule("coords"),
        "gate_open": bool(state.get("gate_open")),
        "has_arch": bool(sc.get("arch")), "has_wall": any("#" in r for r in sc.get("carte") or []) or "carte" not in sc,
        "description": sc.get("description", ""), "goal": sc.get("goal", ""),
        "plates": {o["id"]: bool(o.get("pressed")) for o in state["objects"].values() if o["kind"] == "plate"},
        "resources": {o["id"]: bool(o.get("open", True)) for o in state["objects"].values() if o.get("plate")},
        "end_reason": state["end_reason"], "milestones": {k: (clock.label(sc, v) if isinstance(v, int) and k not in
                                                              ("births", "controls_ok") and v is not None else v)
                                                          for k, v in state["milestones"].items()},
        "parent": state.get("parent"), "agents": agents, "totals": totals,
        "population": len(eng.residents()),
    }
    return out


def agent_payload(runner, aid: str) -> dict | None:
    state = runner.published()
    if not state or aid not in state["agents"]:
        return None
    a = state["agents"][aid]
    eng = Engine(state)
    with runner.lock:
        last = dict(runner.last_calls.get(aid) or {})
    family = []
    for b in state["agents"].values():
        if b["id"] in a["parents"]:
            family.append({"rel": "parent", "name": b["name"], "id": b["id"]})
        if aid in b["parents"]:
            family.append({"rel": "enfant", "name": b["name"], "id": b["id"]})
        if b["id"] != aid and set(b["parents"]) & set(a["parents"]) and a["parents"]:
            family.append({"rel": "fratrie", "name": b["name"], "id": b["id"]})
    return {
        "id": aid, "name": a["name"], "sex": a["sex"], "generation": a["generation"], "traits": a["traits"],
        "stage": eng.stage(a), "facts": a["facts"], "memos": a["memos"], "recent": a["recent"][-10:],
        "memories": a.get("memories") or [], "convo": (a.get("convo") or [])[-12:],
        "inbox": a["inbox"], "plans": a["plans"], "queue": a["queue"], "task": a["task"],
        "known_people": a["known_people"], "family": family, "stats": a["stats"],
        "ancestors": sorted(eng.ancestors(aid) - {aid}),
        "last_call": last, "history": runner.store.last_decisions(state["world_id"], aid, 8),
        "ascii": ascii_map(eng, a) if a["alive"] and not a["left"] else None,
    }


def genealogy_payload(state: dict) -> list[dict]:
    return [{"id": a["id"], "name": a["name"], "sex": a["sex"], "generation": a["generation"],
             "parents": a["parents"], "alive": a["alive"], "left": a["left"],
             "born": clock.label(state["scenario"], a["born_step"]) if a["born_step"] is not None else "fondateur"}
            for a in state["agents"].values()]


def make_handler(runner, web_dir: Path, save_cfg):
    class Handler(BaseHTTPRequestHandler):
        server_version = "EDEN/" + __version__

        def log_message(self, fmt, *args):  # silence
            pass

        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            p = u.path
            try:
                if p == "/api/ping":
                    return self._json({"app": "eden", "version": __version__, "monde": runner.world_name})
                if p == "/api/status":
                    return self._json(status_payload(runner))
                if p == "/api/view":
                    state = runner.published()
                    return self._json(view_payload(state, q.get("agent")) if state else None)
                if p == "/api/agent":
                    data = agent_payload(runner, q.get("id", ""))
                    return self._json(data, 200 if data else 404)
                if p == "/api/genealogy":
                    state = runner.published()
                    return self._json(genealogy_payload(state) if state else [])
                if p == "/api/events":
                    wid = int(q.get("world") or runner.world_id or 0)
                    return self._json(runner.store.events(wid, int(q.get("after", 0) or 0), q.get("agent") or None,
                                                          q.get("type") or None, int(q.get("limit", 200)),
                                                          int(q["before"]) if q.get("before") else None))
                if p == "/api/chronicles":
                    wid = int(q.get("world") or runner.world_id or 0)
                    return self._json(runner.store.chronicles(wid))
                if p == "/api/worlds":
                    return self._json(runner.store.list_worlds())
                if p == "/api/snapshots":
                    wid = int(q.get("world") or runner.world_id or 0)
                    return self._json(runner.store.snapshots(wid))
                if p == "/api/days":
                    wid = int(q.get("world") or runner.world_id or 0)
                    return self._json(runner.store.day_stats(wid))
                if p == "/api/export.jsonl":
                    wid = int(q.get("world") or runner.world_id or 0)
                    buf = io.StringIO()
                    for e in runner.store.all_events(wid):
                        buf.write(json.dumps(e, ensure_ascii=False) + "\n")
                    for d in runner.store.decisions(wid):
                        buf.write(json.dumps({"kind": "decision", **d}, ensure_ascii=False) + "\n")
                    return self._send(200, buf.getvalue().encode("utf-8"), "application/x-ndjson; charset=utf-8",
                                      {"Content-Disposition": f'attachment; filename="eden_monde_{wid}.jsonl"'})
                if p == "/api/bilan.csv":
                    buf = io.StringIO()
                    w = csv.writer(buf, delimiter=";")
                    w.writerow(["monde", "graine", "parent", "statut", "resultat", "cause", "jours", "controleur",
                                "secondes_reelles", "appels", "tokens_entree", "tokens_sortie", "erreurs",
                                "latence_moyenne_s", "s_reelles_par_jour"])
                    for wd in runner.store.list_worlds():
                        t = runner.store.totals(wd["id"])
                        w.writerow([wd["id"], wd["seed"], wd["parent_id"] or "", wd["status"], wd["outcome"] or "",
                                    wd["end_reason"] or "", wd["day"], wd["controller"], round(t["rs"], 1), t["calls"],
                                    t["tin"], t["tout"], t["err"],
                                    round(t["lat"] / t["calls"], 2) if t["calls"] else "",
                                    round(t["rs"] / t["days"], 1) if t["days"] else ""])
                    return self._send(200, ("\ufeff" + buf.getvalue()).encode("utf-8"), "text/csv; charset=utf-8",
                                      {"Content-Disposition": 'attachment; filename="eden_bilan.csv"'})
                return self._static(p)
            except Exception as e:  # l'interface ne doit jamais faire tomber le monde
                return self._json({"error": str(e)}, 500)

        def do_POST(self):
            u = urlparse(self.path)
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                return self._json({"error": "JSON invalide"}, 400)
            if u.path != "/api/control" or not isinstance(body, dict):
                return self._json({"error": "inconnu"}, 404)
            cmd = body.get("cmd")
            if cmd not in ("pause", "resume", "step", "speed", "save", "fork", "chronicle"):
                return self._json({"error": "commande inconnue"}, 400)
            if cmd == "speed":
                body["save_cb"] = save_cfg
            runner.command(body)
            return self._json({"ok": True})

        def _static(self, path: str):
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            target = (web_dir / rel).resolve()
            if web_dir.resolve() not in target.parents and target != web_dir.resolve() or not target.is_file():
                return self._send(404, b"introuvable", "text/plain; charset=utf-8")
            known = {".html": "text/html", ".js": "application/javascript", ".css": "text/css",
                     ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon", ".json": "application/json"}
            ctype = known.get(target.suffix.lower()) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            return self._send(200, target.read_bytes(), ctype)

    return Handler


def make_server(runner, host: str, port: int, web_dir: Path, save_cfg) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), make_handler(runner, web_dir, save_cfg))
    srv.daemon_threads = True
    return srv
