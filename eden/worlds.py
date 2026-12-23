"""Mondes : un dossier par monde, choisi au lancement.

    eden_data/
      config.json              réglages communs (Ollama, serveur, rythme par défaut)
      mondes/
        <nom>/
          monde.jsonc          carte, objets, habitants et règles du monde (format lisible, commenté ;
                               voir world_format.py et docs/MONDES.md). Ancien format : monde.json
          reglages.json        réglages propres à ce monde (priment sur config.json ; facultatif)
          eden.db, eden.log    ses parties (chaque partie est une graine), instantanés et journaux

Un « monde » est une définition (carte + règles) ; il vit une suite de « parties ». Quand une partie
s'éteint, la suivante démarre dans le même monde.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

from . import world_format
from .scenario import PRESETS, ScenarioError, deep_merge, load_scenario, preset, with_map

WORLD_FILE = "monde.json"            # ancien format (le monde « eden », référence V4)
NEW_WORLD_FILE = world_format.WORLD_FILE  # monde.jsonc
SETTINGS_FILE = "reglages.json"
DESCRIPTIONS = {
    "pierres": "Plaques, pierres et arche-grille ; pas de contrôle à 18 h. Noé n'a pas d'eau.",
    "eden": "Scénario de référence V4 : boutons à tenir à 18 h, quatre dalles, sortie par l'arche.",
}


def world_file(path: Path) -> Path | None:
    """Fichier de définition d'un dossier de monde : monde.jsonc, sinon l'ancien monde.json."""
    for name in (NEW_WORLD_FILE, WORLD_FILE):
        if (path / name).exists():
            return path / name
    return None


def _set_name(text: str, name: str) -> str:
    """Remplace la valeur de « nom » dans un monde.jsonc sans toucher aux commentaires."""
    out, n = re.subn(r'("nom"\s*:\s*)"[^"]*"', lambda m: m.group(1) + json.dumps(name, ensure_ascii=False), text, count=1)
    return out if n else text


def worlds_dir(data_dir: Path) -> Path:
    return data_dir / "mondes"


def valid_name(name: str) -> str | None:
    """Nom de dossier sûr : lettres, chiffres, tiret et soulignement, 1 à 40 caractères."""
    name = (name or "").strip().replace(" ", "_")
    return name if re.fullmatch(r"[A-Za-z0-9_\-]{1,40}", name) else None


def write_json(path: Path, data: dict):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def create_world(data_dir: Path, name: str, template: str) -> Path:
    """Crée mondes/<name>/ à partir d'un préréglage (« pierres », « eden ») ou d'un monde existant."""
    if not valid_name(name):
        raise ValueError("nom invalide (lettres, chiffres, - et _ uniquement)")
    dest = worlds_dir(data_dir) / name
    if dest.exists():
        raise ValueError(f"le monde « {name} » existe déjà")
    src = worlds_dir(data_dir) / template
    src_file = world_file(src) if src.is_dir() else None
    settings = (src / SETTINGS_FILE).read_text(encoding="utf-8") if src_file and (src / SETTINGS_FILE).exists() else None
    text = None
    if src_file and src_file.name == NEW_WORLD_FILE:
        text = _set_name(src_file.read_text(encoding="utf-8"), name)
    elif src_file:
        data = json.loads(src_file.read_text(encoding="utf-8"))
    elif template in world_format.templates():
        text = _set_name(world_format.template(template), name)
    elif template in PRESETS:
        data = with_map({**preset(template), "modele": template, "description": DESCRIPTIONS.get(template, "")})
        settings = None
    else:
        raise ValueError(f"modèle inconnu : « {template} »")
    dest.mkdir(parents=True)
    if text is not None:
        (dest / NEW_WORLD_FILE).write_text(text, encoding="utf-8")
    else:
        data["name"] = name
        write_json(dest / WORLD_FILE, data)
    if settings:
        (dest / SETTINGS_FILE).write_text(settings, encoding="utf-8")
    else:
        write_json(dest / SETTINGS_FILE, {"simulation": {}, "ollama": {}})
    return dest


def ensure_worlds(data_dir: Path, log=print) -> list[str]:
    """Premier lancement de cette version : crée les mondes de base et reprend les anciennes données.

    L'ancienne base eden_data/eden.db (parties du scénario configuré avant) est copiée dans le monde
    correspondant ; l'original n'est pas supprimé."""
    root = worlds_dir(data_dir)
    if root.exists() and any(world_file(p) for p in root.iterdir() if p.is_dir()):
        return []
    root.mkdir(parents=True, exist_ok=True)
    made = []
    legacy_cfg = {}
    if (data_dir / "config.json").exists():
        legacy_cfg = json.loads((data_dir / "config.json").read_text(encoding="utf-8"))
    for name in PRESETS:
        dest = create_world(data_dir, name, name)
        old = data_dir / "scenarios" / f"{name}.json"
        if old.exists() and not world_file(dest).name == NEW_WORLD_FILE:  # règles personnalisées de l'ancienne version
            data = with_map({**load_scenario(old), "modele": name, "description": DESCRIPTIONS.get(name, "")})
            data["name"] = name
            write_json(dest / WORLD_FILE, data)
        made.append(name)
    old_db = data_dir / "eden.db"
    if old_db.exists():
        target = _legacy_db_world(old_db) or legacy_cfg.get("simulation", {}).get("scenario", "eden")
        if target not in made:
            target = "eden"
        _copy_db(old_db, worlds_dir(data_dir) / target / "eden.db")
        log(f"Anciennes parties reprises dans le monde « {target} » (copie de {old_db.name}).")
    return made


def _legacy_db_world(db: Path) -> str | None:
    """Scénario de la dernière partie de l'ancienne base."""
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        row = con.execute("SELECT state FROM worlds ORDER BY id DESC LIMIT 1").fetchone()
        con.close()
        return json.loads(row[0])["scenario"].get("name", "eden") if row else None
    except Exception:
        return None


def _copy_db(src: Path, dest: Path):
    """Copie cohérente d'une base SQLite en WAL (API de sauvegarde, pas une copie de fichier)."""
    s = sqlite3.connect(str(src))
    d = sqlite3.connect(str(dest))
    with d:
        s.backup(d)
    d.close()
    s.close()


def list_worlds(data_dir: Path) -> list[dict]:
    out = []
    root = worlds_dir(data_dir)
    if not root.exists():
        return out
    for p in sorted(root.iterdir()):
        f = world_file(p) if p.is_dir() else None
        if not f:
            continue
        info = {"name": p.name, "path": p, "description": "", "parties": 0, "last": None, "error": None}
        try:
            data = world_format.read_jsonc(f) if f.name == NEW_WORLD_FILE else json.loads(f.read_text(encoding="utf-8"))
            info["description"] = data.get("description", "")
        except Exception as e:
            info["error"] = f"{f.name} illisible : {e}"
        db = p / "eden.db"
        if db.exists():
            info["last"] = db.stat().st_mtime
            try:
                con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                info["parties"] = con.execute("SELECT COUNT(*) FROM worlds").fetchone()[0]
                con.close()
            except Exception:
                pass
        out.append(info)
    return out


def load_world(path: Path, base_cfg: dict) -> tuple[dict, dict]:
    """Renvoie (réglages fusionnés, scénario validé) d'un dossier de monde. Lève ScenarioError."""
    f = world_file(path)
    if f is None:
        raise ScenarioError(f"aucun fichier {NEW_WORLD_FILE} dans {path}")
    if f.name == NEW_WORLD_FILE:
        scenario = world_format.load(f, path.name)
    else:
        scenario = load_scenario(f)
    scenario["name"] = scenario.get("name") or path.name
    cfg = base_cfg
    if (path / SETTINGS_FILE).exists():
        try:
            cfg = deep_merge(base_cfg, json.loads((path / SETTINGS_FILE).read_text(encoding="utf-8")))
        except json.JSONDecodeError as e:
            raise ScenarioError(f"{SETTINGS_FILE} illisible : {e}") from None
    return cfg, scenario


def save_setting(path: Path, section: str, key: str, value):
    """Enregistre un réglage changé depuis l'interface dans reglages.json du monde."""
    f = path / SETTINGS_FILE
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    data.setdefault(section, {})[key] = value
    write_json(f, data)


def choose_world(data_dir: Path, last: str | None, ask=input, say=print) -> Path | None:
    """Menu console du lancement. Renvoie le dossier choisi (None : quitter)."""
    while True:
        worlds = list_worlds(data_dir)
        say("")
        say("Mondes disponibles :")
        default = 1
        for n, w in enumerate(worlds, 1):
            when = datetime.fromtimestamp(w["last"]).strftime("%d/%m %H:%M") if w["last"] else "jamais lancé"
            parts = f"{w['parties']} partie(s)" if w["parties"] else "aucune partie"
            say(f"  {n}. {w['name']} — {w['description'] or 'sans description'} ({parts}, {when})")
            if w["name"] == last:
                default = n
        say(f"  {len(worlds) + 1}. Créer un nouveau monde")
        say("  Q. Quitter")
        try:
            raw = ask(f"Quel monde charger ? [{default}] ").strip()
        except EOFError:  # pas de console interactive : monde par défaut
            raw = ""
        if raw.lower() in ("q", "quitter"):
            return None
        choice = default if not raw else (int(raw) if raw.isdigit() else -1)
        if 1 <= choice <= len(worlds):
            return worlds[choice - 1]["path"]
        if choice == len(worlds) + 1:
            made = _create_interactive(data_dir, worlds, ask, say)
            if made:
                return made
            continue
        say("Choix invalide.")


def _create_interactive(data_dir: Path, worlds: list[dict], ask, say) -> Path | None:
    name = valid_name(ask("Nom du nouveau monde (lettres, chiffres, - et _) : "))
    if not name:
        say("Nom invalide.")
        return None
    base = list(dict.fromkeys(world_format.templates() + list(PRESETS)))
    templates = base + [w["name"] for w in worlds if w["name"] not in base]
    say("Partir de :")
    for n, t in enumerate(templates, 1):
        kind = "modèle" if t in base else "copie du monde"
        say(f"  {n}. {kind} « {t} »")
    raw = ask("Modèle [1] : ").strip() or "1"
    if not raw.isdigit() or not 1 <= int(raw) <= len(templates):
        say("Choix invalide.")
        return None
    try:
        path = create_world(data_dir, name, templates[int(raw) - 1])
    except ValueError as e:
        say(f"Impossible : {e}.")
        return None
    say(f"Monde créé : {path}")
    say(f"  Carte, objets, habitants et règles : {world_file(path)}")
    say(f"  Réglages propres (modèle, rythme…) : {path / SETTINGS_FILE}")
    go = ask("Le lancer maintenant ? (sinon modifiez-le puis relancez EDEN) [O/n] ").strip().lower()
    return path if go in ("", "o", "oui", "y") else None
