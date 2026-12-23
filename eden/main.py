"""Point d'entrée : EDEN.exe ou `python -m eden`.

Lance le monde en arrière-plan, sert l'interface sur http://127.0.0.1:8765 et ouvre le navigateur.
Fermer la fenêtre arrête le monde ; le relancer reprend au pas exact où il s'était arrêté.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

from . import __version__
from .config import app_dir, load_config, resource_dir, save_config
from .runner import Runner
from .scenario import load_scenario
from .server import make_server
from .storage import Store


def _already_running(host: str, port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/ping", timeout=1.5) as r:
            return json.loads(r.read()).get("app") == "eden"
    except Exception:
        return False


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    p = argparse.ArgumentParser(description="EDEN — simulation multi-agents locale")
    p.add_argument("--demo", action="store_true", help="démo sans modèle (contrôleur de test qui connaît la solution)")
    p.add_argument("--port", type=int, default=None)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--data-dir", type=Path, default=None)
    args = p.parse_args(argv)

    data_dir = args.data_dir or (app_dir() / "eden_data")
    cfg = load_config(data_dir)
    host = cfg["server"]["host"]
    port = args.port or cfg["server"]["port"]
    if args.demo:
        port += 1
    url = f"http://{host}:{port}/"

    print("=" * 64)
    print(f"  EDEN {__version__} — {'DÉMO (contrôleur de test, sans IA)' if args.demo else 'monde piloté par Ollama'}")
    print(f"  Données : {data_dir}")
    print(f"  Interface : {url}")
    print("  Fermez cette fenêtre pour arrêter le monde (il reprendra au même instant).")
    print("=" * 64)

    if _already_running(host, port):
        print("EDEN tourne déjà : ouverture de l'interface.")
        if not args.no_browser:
            webbrowser.open(url)
        return 0

    log_path = data_dir / ("eden_demo.log" if args.demo else "eden.log")
    log_lock = threading.Lock()

    def log(msg: str):
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
        with log_lock:
            print(line, flush=True)
            with log_path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")

    scen_name = cfg["simulation"].get("scenario", "eden")
    scenario = load_scenario(data_dir / "scenarios" / f"{scen_name}.json")
    store = Store(data_dir / ("eden_demo.db" if args.demo else "eden.db"))
    runner = Runner(cfg, store, scenario, demo=args.demo, log=log)

    def save_cfg():
        if not args.demo:
            save_config(data_dir, cfg)

    try:
        srv = make_server(runner, host, port, resource_dir(), save_cfg)
    except OSError as e:
        log(f"Impossible d'ouvrir le port {port} ({e}). Changez server.port dans {data_dir / 'config.json'}.")
        time.sleep(8)
        return 1
    runner.start()
    if cfg["server"].get("open_browser", True) and not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    log(f"Serveur prêt sur {url}")
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        log("Arrêt demandé : le monde est sauvegardé au dernier pas validé.")
        runner.stop()
        runner.join(timeout=5)
        srv.server_close()
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
