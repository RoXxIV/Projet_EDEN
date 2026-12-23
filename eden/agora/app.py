"""Agora : serveur web local et lancement (appelé par le menu d'EDEN quand le monde est de type « agora »)."""
from __future__ import annotations

import json
import mimetypes
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import __version__
from ..scenario import deep_merge
from .runner import AgoraRunner, Store
from .world import load_definition

DEFAULT_AGORA = {"pause_entre_tours_s": 2}


def state_payload(runner: AgoraRunner) -> dict:
    s = runner.snapshot()
    with runner.lock:
        status = dict(runner.status)
    names = {aid: a["name"] for aid, a in s["agents"].items()}
    agents = []
    for aid in [f"a{n}" for n in range(1, len(s["agents"]) + 1)]:   # ordre fixe à l'écran (3 à gauche, 3 à droite)
        a = s["agents"][aid]
        dms_in = sum(1 for m in s["dms"] if m["to"] == aid)
        agents.append({"id": aid, "name": a["name"], "traits": a["traits"], "last_say": a["last_say"],
                       "last_thought": a["last_thought"], "last_act": a["acts"][-1] if a["acts"] else None,
                       "turns": a["turns"], "notes": len(a["notes"]), "memories": len(a["memories"]), "dms_in": dms_in,
                       "projects": [p["title"] for p in s["projects"] if aid in p["members"]]})
    return {
        "app": "agora", "version": __version__, "monde": runner.defn["nom"], "goal": s["goal"],
        "round": s["round"] + 1, "turn": s["turn"], "status": status, "model": runner.client.model,
        "paused": runner.paused, "pause_s": runner.pause_s, "agents": agents,
        "mem_every": runner.defn["memoire_tous_les_tours"],
        "room": [{**m, "name": names[m["who"]]} for m in s["room"][-80:]],
        "dms": [{**m, "from_name": names[m["from"]], "to_name": names[m["to"]]} for m in s["dms"][-120:]],
        "board": [{**m, "name": names[m["who"]]} for m in s["board"]],
        "library": [{"id": b["id"], "title": b["title"], "author": b["author"], "t": b["t"],
                     "readers": [names[r] for r in b["readers"]], "length": len(b["text"])} for b in s["library"]],
        "projects": [{"id": p["id"], "title": p["title"], "text": p["text"], "owner": names[p["owner"]],
                      "members": [names[m] for m in p["members"]], "t": p["t"],
                      "contrib": [{**c, "name": names[c["who"]]} for c in p["contrib"][-20:]]} for p in s["projects"]],
    }


def agent_payload(runner: AgoraRunner, aid: str) -> dict | None:
    s = runner.snapshot()
    a = s["agents"].get(aid)
    if not a:
        return None
    return {"id": aid, "name": a["name"], "traits": a["traits"], "notes": a["notes"], "memories": a["memories"],
            "acts": a["acts"], "log": a["log"][-20:], "last_call": runner.store.last_call(aid)}


def make_handler(runner: AgoraRunner, web_dir: Path):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Agora/" + __version__

        def log_message(self, fmt, *args):
            pass

        def _send(self, code, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            p = u.path
            try:
                if p == "/api/ping":
                    return self._json({"app": "eden", "monde": runner.defn["nom"], "agora": True})
                if p == "/api/state":
                    return self._json(state_payload(runner))
                if p == "/api/agent":
                    data = agent_payload(runner, q.get("id", ""))
                    return self._json(data, 200 if data else 404)
                if p == "/api/book":
                    s = runner.snapshot()
                    b = next((b for b in s["library"] if b["id"] == q.get("id")), None)
                    return self._json(b, 200 if b else 404)
                if p == "/api/events":
                    return self._json(runner.store.events(int(q.get("after", 0) or 0)))
                name = "agora.html" if p in ("/", "/index.html") else p.lstrip("/")
                f = (web_dir / name).resolve()
                if web_dir.resolve() not in f.parents or not f.is_file():
                    return self._send(404, b"introuvable", "text/plain; charset=utf-8")
                ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
                if ctype.startswith("text/") or ctype.endswith("javascript"):
                    ctype += "; charset=utf-8"
                return self._send(200, f.read_bytes(), ctype)
            except Exception as e:
                return self._json({"error": str(e)}, 500)

        def do_POST(self):
            p = urlparse(self.path).path
            if p == "/api/pause":
                runner.paused = True
                runner.set_status("pause", "En pause.")
                return self._json({"ok": True})
            if p == "/api/resume":
                runner.paused = False
                runner.set_status("en_cours", "En cours.")
                return self._json({"ok": True})
            return self._json({"error": "inconnu"}, 404)

    return Handler


def run(world_dir: Path, world_file: Path, base_cfg: dict, web_dir: Path, args) -> int:
    """Fait vivre un monde Agora jusqu'à la fermeture de la fenêtre."""
    defn = load_definition(world_file)
    cfg = deep_merge({**base_cfg, "agora": DEFAULT_AGORA}, {})
    settings = world_dir / "reglages.json"
    if settings.exists():
        cfg = deep_merge(cfg, json.loads(settings.read_text(encoding="utf-8")))
    host, port = cfg["server"]["host"], args.port or cfg["server"]["port"]
    url = f"http://{host}:{port}/"
    log_path = world_dir / "agora.log"
    log_lock = threading.Lock()

    def log(msg: str):
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
        with log_lock:
            print(line, flush=True)
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")

    print("=" * 64)
    print(f"  Agora « {defn['nom']} » — {len(defn['habitants'])} habitants, piloté par Ollama ({cfg['ollama']['model']})")
    print(f"  Dossier : {world_dir}")
    print(f"  Interface : {url}")
    print("  Fermez cette fenêtre pour arrêter le monde (il reprendra au même tour).")
    print("=" * 64)
    store = Store(world_dir / "agora.db")
    runner = AgoraRunner(cfg, defn, store, log=log)
    try:
        srv = ThreadingHTTPServer((host, port), make_handler(runner, web_dir))
    except OSError as e:
        log(f"Impossible d'ouvrir le port {port} ({e}). Un autre monde tourne peut-être déjà.")
        import time
        time.sleep(8)
        return 1
    srv.daemon_threads = True
    runner.start()
    if cfg["server"].get("open_browser", True) and not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    log(f"Serveur prêt sur {url}")
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        log("Arrêt demandé : l'Agora est sauvegardée au dernier tour joué.")
        runner.stop_flag.set()
        runner.join(timeout=5)
        srv.server_close()
        store.close()
    return 0
