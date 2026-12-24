"""Tabula Rasa : la boucle (un fil d'exécution), le serveur web local et le lancement."""
from __future__ import annotations

import json
import mimetypes
import shutil
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import __version__
from ..ollama import OllamaClient, OllamaUnavailable
from ..scenario import deep_merge
from .core import SCHEMA, DecisionError, apply, load_definition, messages, metrics, parse

STATE = "etat.json"
TEXT = "world.txt"
HISTORY = "history.jsonl"


class Tabula(threading.Thread):
    def __init__(self, world_dir: Path, defn: dict, cfg: dict, log=print, client=None):
        super().__init__(daemon=True)
        self.dir, self.defn, self.cfg, self.log = world_dir, defn, cfg, log
        self.client = client or OllamaClient(dict(cfg["ollama"]))
        self.lock = threading.Lock()
        self.stop_flag = threading.Event()
        self.step_once = threading.Event()
        self.status = {"state": "demarrage", "text": "Démarrage…"}
        self.load()
        if self.state["iteration"] and self.state.get("consigne") != self.defn["consigne"]:
            # consigne changée dans monde.jsonc : on ne mélange pas deux expériences
            old = self.state.get("consigne")
            stamp = self._archive()
            self.load()
            self.save(None)
            self.log(f"Consigne changée (« {old} » → « {self.defn['consigne']} ») : "
                     f"l'ancienne expérience est rangée dans archives/{stamp}, le fichier repart de zéro.")

    # --- fichiers
    def load(self):
        p = self.dir / STATE
        self.state = json.loads(p.read_text(encoding="utf-8")) if p.exists() else \
            {"iteration": 0, "paused": False, "started": datetime.now().isoformat(timespec="seconds"),
             "consigne": self.defn["consigne"], "model": self.client.model}
        t = self.dir / TEXT
        if not t.exists():
            t.write_text(self.defn["fichier_initial"], encoding="utf-8")
        self.text = t.read_text(encoding="utf-8")
        self.history = []
        h = self.dir / HISTORY
        if h.exists():
            for line in h.read_text(encoding="utf-8").splitlines():
                try:
                    self.history.append(json.loads(line))
                except json.JSONDecodeError:
                    pass

    def save(self, entry: dict | None):
        (self.dir / TEXT).write_text(self.text, encoding="utf-8")
        (self.dir / STATE).write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")
        if entry:
            with (self.dir / HISTORY).open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        every = self.defn["instantane_tous_les"]
        if entry and every and self.state["iteration"] % every == 0:
            snap = self.dir / "snapshots"
            snap.mkdir(exist_ok=True)
            (snap / f"iteration_{self.state['iteration']:05d}.txt").write_text(self.text, encoding="utf-8")

    def _archive(self) -> str:
        """Range l'expérience en cours dans archives/<horodatage>/ (rien n'est effacé)."""
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = self.dir / "archives" / stamp
        dest.mkdir(parents=True, exist_ok=True)
        for name in (TEXT, STATE, HISTORY, "snapshots"):
            if (self.dir / name).exists():
                shutil.move(str(self.dir / name), str(dest / name))
        return stamp

    def reset(self):
        """Réinitialiser : l'expérience en cours est rangée dans archives/, le fichier repart vide."""
        with self.lock:
            stamp = self._archive()
            paused = self.state.get("paused", False)
            self.load()
            self.state["paused"] = paused
            self.save(None)
        self.log(f"Réinitialisé (ancienne expérience rangée dans archives/{stamp}).")

    # --- boucle
    def set_status(self, state: str, text: str):
        with self.lock:
            self.status = {"state": state, "text": text}

    def blocked(self) -> str | None:
        mx = self.defn["iterations_max"]
        if mx and self.state["iteration"] >= mx:
            return f"Terminé : {mx} itérations."
        if len(self.text) > self.defn["taille_max_caracteres"]:
            return (f"Suspendu : le fichier dépasse {self.defn['taille_max_caracteres']} caractères et ne tiendrait plus "
                    "en entier dans la fenêtre du modèle.")
        return None

    def run(self):
        while not self.stop_flag.is_set():
            stop = self.blocked()
            if stop:
                self.set_status("fin", stop)
                self.stop_flag.wait(1)
                continue
            if self.state["paused"] and not self.step_once.is_set():
                self.set_status("pause", "En pause.")
                self.stop_flag.wait(0.3)
                continue
            self.step_once.clear()
            try:
                self.iterate()
            except OllamaUnavailable as e:
                self.set_status("attente_ollama", f"Ollama ne répond pas ({e}). Nouvelle tentative dans 15 s.")
                self.client.try_start_server()
                self.stop_flag.wait(15)
                continue
            except Exception as e:
                self.set_status("erreur", f"Erreur : {e}")
                self.log(f"Erreur : {e!r}")
                self.stop_flag.wait(10)
                continue
            if not self.state["paused"]:
                self.stop_flag.wait(float(self.defn["pause_entre_iterations_s"]))

    def iterate(self):
        self.set_status("ecrit", "Le modèle réfléchit…")
        before = self.text
        msgs = messages(self.defn, before)
        r = self.client.chat(msgs, SCHEMA)
        entry = {"iteration": self.state["iteration"] + 1, "at": datetime.now().isoformat(timespec="seconds"),
                 "model": self.client.model, "raw": r["content"], "latency": round(r["latency"], 2),
                 "tokens_in": r["tokens_in"], "tokens_out": r["tokens_out"], "truncated": r["truncated"],
                 "before_len": len(before)}
        try:
            d = parse(r["content"])
            after, outcome = apply(before, d)
            entry.update(action=d["action"], outcome=outcome, **{k: d[k] for k in ("content", "start", "end") if k in d})
            if d["action"] == "WRITE":
                entry["repeat"] = bool(d["content"].strip()) and d["content"].strip() in before
        except DecisionError as e:
            after, outcome = before, f"réponse inutilisable ({e})"
            entry.update(action="erreur", outcome=outcome)
        entry.update(after_len=len(after), changed=after != before, text=after)
        with self.lock:
            self.text = after
            self.state["iteration"] += 1
            self.history.append(entry)
            self.save(entry)
        self.set_status("en_cours", "En cours.")

    # --- vues
    def payload(self) -> dict:
        with self.lock:
            hist = self.history
            light = [{k: h.get(k) for k in ("iteration", "action", "outcome", "latency", "before_len", "after_len",
                                             "changed", "content", "start", "end")} for h in hist[-300:]]
            last = hist[-1] if hist else None
            return {"app": "tabula", "version": __version__, "monde": self.defn["nom"], "consigne": self.defn["consigne"],
                    "model": self.client.model, "iteration": self.state["iteration"],
                    "iterations_max": self.defn["iterations_max"], "max_chars": self.defn["taille_max_caracteres"],
                    "paused": self.state["paused"], "status": dict(self.status), "text": self.text,
                    "chars": len(self.text), "metrics": metrics(hist, self.text), "history": light,
                    "last": {k: last.get(k) for k in ("iteration", "action", "outcome", "content", "start", "end",
                                                      "before_len", "after_len")} if last else None,
                    "sizes": [h["after_len"] for h in hist]}

    def entry(self, n: int) -> dict | None:
        with self.lock:
            h = next((h for h in self.history if h["iteration"] == n), None)
            if not h:
                return None
            prev = next((x for x in self.history if x["iteration"] == n - 1), None)
            return {**h, "text_before": prev["text"] if prev else self.defn["fichier_initial"]}


def make_handler(tab: Tabula, web_dir: Path):
    class Handler(BaseHTTPRequestHandler):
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
            try:
                if u.path == "/api/ping":
                    return self._json({"app": "eden", "monde": tab.defn["nom"], "tabula": True})
                if u.path == "/api/state":
                    return self._json(tab.payload())
                if u.path == "/api/iteration":
                    e = tab.entry(int(q.get("n", 0) or 0))
                    return self._json(e, 200 if e else 404)
                name = "tabula.html" if u.path in ("/", "/index.html") else u.path.lstrip("/")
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
            if p in ("/api/pause", "/api/resume"):
                with tab.lock:
                    tab.state["paused"] = p == "/api/pause"
                    tab.save(None)
                return self._json({"ok": True})
            if p == "/api/step":
                tab.step_once.set()
                return self._json({"ok": True})
            if p == "/api/reset":
                tab.reset()
                return self._json({"ok": True})
            return self._json({"error": "inconnu"}, 404)

    return Handler


def run(world_dir: Path, world_file: Path, base_cfg: dict, web_dir: Path, args) -> int:
    defn = load_definition(world_file)
    cfg = deep_merge(base_cfg, {})
    settings = world_dir / "reglages.json"
    if settings.exists():
        cfg = deep_merge(cfg, json.loads(settings.read_text(encoding="utf-8")))
    host, port = cfg["server"]["host"], args.port or cfg["server"]["port"]
    url = f"http://{host}:{port}/"
    log_lock = threading.Lock()

    def log(msg: str):
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
        with log_lock:
            print(line, flush=True)
            with (world_dir / "tabula.log").open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")

    print("=" * 64)
    print(f"  Tabula Rasa « {defn['nom']} » — consigne : « {defn['consigne']} » ({cfg['ollama']['model']})")
    print(f"  Le fichier : {world_dir / TEXT}")
    print(f"  Interface : {url}")
    print("  Fermez cette fenêtre pour arrêter (l'expérience reprendra à la même itération).")
    print("=" * 64)
    tab = Tabula(world_dir, defn, cfg, log=log)
    try:
        srv = ThreadingHTTPServer((host, port), make_handler(tab, web_dir))
    except OSError as e:
        log(f"Impossible d'ouvrir le port {port} ({e}). Un autre monde tourne peut-être déjà.")
        time.sleep(8)
        return 1
    srv.daemon_threads = True
    tab.start()
    if cfg["server"].get("open_browser", True) and not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    log(f"Serveur prêt sur {url}")
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        log("Arrêt : l'expérience est sauvegardée à la dernière itération.")
        tab.stop_flag.set()
        tab.join(timeout=5)
        srv.server_close()
    return 0
