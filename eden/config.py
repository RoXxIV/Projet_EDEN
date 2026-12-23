"""Configuration et emplacement des données (à côté de l'exe, dans eden_data/)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .scenario import deep_merge

DEFAULT_CONFIG = {
    "ollama": {
        "host": "http://127.0.0.1:11434",
        "model": "qwen3:8b",
        "temperature": 0.7,
        "num_ctx": 4096,
        "num_predict": 200,
        "keep_alive": "30m",
        "timeout_s": 180,
        "think": False,              # réflexion de qwen3 avant chaque décision (bien plus lent)
        "num_predict_think": 2500,   # longueur max (réflexion + réponse) quand think est activé
        "num_ctx_think": 7168,       # fenêtre de lecture quand think est activé (fiche + réflexion)
    },
    "server": {"host": "127.0.0.1", "port": 8765, "open_browser": True},
    "simulation": {
        "real_minutes_per_day": 0,
        "pause_between_calls_ms": 150,
        "restart_delay_s": 20,
        "memory": True,
    },
}


def app_dir() -> Path:
    """Dossier de l'exe (mode figé) ou racine du projet (mode développement)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_dir() -> Path:
    """Fichiers embarqués (interface web)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "eden" / "web"


def load_config(data_dir: Path) -> dict:
    path = data_dir / "config.json"
    data_dir.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
        return json.loads(json.dumps(DEFAULT_CONFIG))
    return deep_merge(DEFAULT_CONFIG, json.loads(path.read_text(encoding="utf-8")))


def save_config(data_dir: Path, cfg: dict):
    (data_dir / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
