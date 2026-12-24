"""Point d'entrée : EDEN.exe ou `python -m eden`.

Demande quel monde charger (un dossier par monde dans eden_data/mondes/), le fait vivre en arrière-plan,
sert l'interface sur http://127.0.0.1:8765 et ouvre le navigateur. Fermer la fenêtre arrête le monde ;
le relancer reprend au pas exact où il s'était arrêté.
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
from .scenario import ScenarioError
from .server import make_server
from .storage import Store
from .agora.app import run as run_agora
from .agora.world import is_agora
from .tabula.app import run as run_tabula
from .tabula.core import is_tabula
from .worlds import choose_world, ensure_worlds, load_world, save_setting, world_file, worlds_dir


def _already_running(host: str, port: int) -> dict | None:
    """Renvoie la réponse de l'EDEN qui occupe déjà ce port (None s'il n'y en a pas)."""
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/ping", timeout=1.5) as r:
            data = json.loads(r.read())
            return data if data.get("app") == "eden" else None
    except Exception:
        return None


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
    p.add_argument("--monde", default=None, help="nom du monde à charger, sans passer par le menu")
    args = p.parse_args(argv)

    data_dir = args.data_dir or (app_dir() / "eden_data")
    base_cfg = load_config(data_dir)
    print("=" * 64)
    print(f"  EDEN {__version__}")
    print(f"  Mondes : {worlds_dir(data_dir)}")
    print("=" * 64)
    ensure_worlds(data_dir)
    while True:
        if args.monde:
            world_dir = worlds_dir(data_dir) / args.monde
            if not world_file(world_dir):
                print(f"Monde introuvable : {args.monde}")
                time.sleep(5)
                return 1
        else:
            # Par défaut : le dernier monde lancé (ou, juste après la migration, l'ancien scénario configuré).
            last = base_cfg.get("last_world") or base_cfg.get("simulation", {}).get("scenario")
            world_dir = choose_world(data_dir, last)
            if world_dir is None:
                return 0
        try:
            wf = world_file(world_dir)
            if wf and wf.suffix == ".jsonc" and is_agora(wf):
                # Monde de type « agora » : six agents, vie sociale seule (voir eden/agora/).
                base_cfg["last_world"] = world_dir.name
                save_config(data_dir, base_cfg)
                return run_agora(world_dir, wf, base_cfg, resource_dir(), args)
            if wf and wf.suffix == ".jsonc" and is_tabula(wf):
                # Monde de type « tabula » : un modèle seul face à un fichier texte (voir eden/tabula/).
                base_cfg["last_world"] = world_dir.name
                save_config(data_dir, base_cfg)
                return run_tabula(world_dir, wf, base_cfg, resource_dir(), args)
            cfg, scenario = load_world(world_dir, base_cfg)
            break
        except ScenarioError as e:
            print(f"\nLe monde « {world_dir.name} » est mal décrit : {e}")
            print(f"Corrigez {world_file(world_dir) or world_dir} puis relancez, ou choisissez un autre monde.")
            if args.monde:
                time.sleep(8)
                return 1
    if not args.demo:
        base_cfg["last_world"] = world_dir.name
        save_config(data_dir, base_cfg)
    host = cfg["server"]["host"]
    port = args.port or cfg["server"]["port"]
    if args.demo:
        port += 1
    url = f"http://{host}:{port}/"

    print("=" * 64)
    print(f"  Monde « {world_dir.name} » — {'DÉMO (contrôleur de test, sans IA)' if args.demo else 'piloté par Ollama'}")
    print(f"  Dossier : {world_dir}")
    print(f"  Interface : {url}")
    print("  Fermez cette fenêtre pour arrêter le monde (il reprendra au même instant).")
    print("=" * 64)

    other = _already_running(host, port)
    if other:
        if other.get("monde") not in (None, world_dir.name):
            print(f"Le monde « {other['monde']} » tourne déjà sur ce port. Fermez sa fenêtre d'abord, ou donnez "
                  f"un autre port à ce monde (\"server\": {{\"port\": ...}} dans {world_dir / 'reglages.json'}).")
            time.sleep(10)
            return 1
        print("Ce monde tourne déjà : ouverture de l'interface.")
        if not args.no_browser:
            webbrowser.open(url)
        return 0

    log_path = world_dir / ("eden_demo.log" if args.demo else "eden.log")
    log_lock = threading.Lock()

    def log(msg: str):
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
        with log_lock:
            print(line, flush=True)
            with log_path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")

    store = Store(world_dir / ("eden_demo.db" if args.demo else "eden.db"))
    runner = Runner(cfg, store, scenario, demo=args.demo, log=log)
    runner.world_name = world_dir.name

    def save_cfg():
        if not args.demo:  # le rythme choisi dans l'interface est propre à ce monde
            save_setting(world_dir, "simulation", "real_minutes_per_day", cfg["simulation"]["real_minutes_per_day"])

    try:
        srv = make_server(runner, host, port, resource_dir(), save_cfg)
    except OSError as e:
        log(f"Impossible d'ouvrir le port {port} ({e}). Changez server.port dans {world_dir / 'reglages.json'}.")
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
