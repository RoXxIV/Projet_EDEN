"""Tabula Rasa : le fichier, les actions et ce que voit le modèle.

Dossier du monde :
    monde.jsonc     la définition (type « tabula », la consigne, les limites)
    reglages.json   le modèle et ses réglages
    world.txt       LE fichier : la seule chose que le modèle voit et modifie
    etat.json       compteurs de l'expérience (itération, pause…), invisibles pour lui
    history.jsonl   une ligne par itération : réponse brute, action, fichier avant/après, durée, jetons
    snapshots/      une copie du fichier toutes les N itérations
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..scenario import ScenarioError
from ..world_format import read_jsonc

KEYS = {"type", "nom", "description", "consigne", "iterations_max", "taille_max_caracteres", "instantane_tous_les",
        "pause_entre_iterations_s", "fichier_initial"}
DEFAULTS = {
    "consigne": "Tu peux écrire.",
    "iterations_max": 500,          # 0 = sans fin
    "taille_max_caracteres": 9000,  # au-delà, le fichier ne tient plus dans la fenêtre du modèle : on suspend
    "instantane_tous_les": 50,
    "pause_entre_iterations_s": 1,
    "fichier_initial": "",
}

# Mode d'emploi technique, neutre : comment agir sur le fichier. Rien sur quoi écrire ni pourquoi.
TECH = (
    "Fichier : world.txt\n"
    "Contenu actuel du fichier, entre les deux traits :\n"
    "----------\n{content}\n----------\n\n"
    "Actions possibles (une seule), réponse en un objet JSON :\n"
    '- {{"action": "WRITE", "content": "..."}} : ajoute du texte à la fin du fichier.\n'
    '- {{"action": "DELETE", "start": n, "end": m}} : supprime les lignes n à m (la première ligne est la ligne 1).\n'
    '- {{"action": "REPLACE", "content": "..."}} : remplace tout le contenu du fichier.\n'
    '- {{"action": "WAIT"}} : ne rien faire.'
)

SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["WRITE", "DELETE", "REPLACE", "WAIT"]},
        "content": {"type": "string"},
        "start": {"type": "integer"},
        "end": {"type": "integer"},
    },
    "required": ["action"],
}


class DecisionError(ValueError):
    pass


def is_tabula(path: Path) -> bool:
    try:
        return read_jsonc(path).get("type") == "tabula"
    except Exception:
        return False


def load_definition(path: Path) -> dict:
    data = read_jsonc(path)
    unknown = set(data) - KEYS
    if unknown:
        raise ScenarioError(f"clés inconnues : {', '.join(sorted(unknown))} (possibles : {', '.join(sorted(KEYS))})")
    d = {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}
    d["nom"] = data.get("nom") or path.parent.name
    d["description"] = data.get("description", "")
    if not isinstance(d["consigne"], str):
        raise ScenarioError("« consigne » : un texte (vide = aucune instruction)")
    for k in ("iterations_max", "taille_max_caracteres", "instantane_tous_les"):
        if not isinstance(d[k], int) or d[k] < 0:
            raise ScenarioError(f"« {k} » : un nombre entier positif")
    return d


def numbered(text: str) -> str:
    if not text:
        return ""
    return "\n".join(f"{n}| {line}" for n, line in enumerate(text.split("\n"), 1))


def messages(defn: dict, text: str) -> list[dict]:
    """Ce que reçoit le modèle : la consigne seule, puis le mode d'emploi et le fichier, séparément."""
    out = []
    if defn["consigne"].strip():
        out.append({"role": "system", "content": defn["consigne"]})
    # Le texte brut, sans numéros de ligne : des numéros affichés étaient recopiés dans ce qu'il écrivait.
    out.append({"role": "user", "content": TECH.format(content=text)})
    return out


def parse(content: str) -> dict:
    m = re.search(r"\{.*\}", (content or "").strip(), re.S)
    if not m:
        raise DecisionError("aucun objet JSON")
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise DecisionError(f"JSON invalide ({e.msg})") from None
    act = str(d.get("action", "")).upper().strip()
    if act in ("WRITE", "REPLACE"):
        if not isinstance(d.get("content"), str):
            raise DecisionError(f"{act} sans « content »")
        return {"action": act, "content": d["content"]}
    if act == "DELETE":
        try:
            return {"action": act, "start": int(d["start"]), "end": int(d["end"])}
        except (KeyError, TypeError, ValueError):
            raise DecisionError("DELETE sans « start » et « end » entiers") from None
    if act == "WAIT":
        return {"action": act}
    raise DecisionError(f"action inconnue « {d.get('action')} »")


def apply(text: str, d: dict) -> tuple[str, str]:
    """Applique l'action au texte. Renvoie (nouveau texte, issue). Une action impossible ne change rien."""
    act = d["action"]
    if act == "WRITE":
        if not text:
            return d["content"], "ajouté"
        sep = "" if text.endswith("\n") or d["content"].startswith("\n") else "\n"
        return text + sep + d["content"], "ajouté"
    if act == "REPLACE":
        return d["content"], "remplacé"
    if act == "DELETE":
        lines = text.split("\n") if text else []
        a, b = sorted((d["start"], d["end"]))
        if not lines or b < 1 or a > len(lines):
            return text, f"rien à supprimer (le fichier a {len(lines)} lignes)"
        a, b = max(a, 1), min(b, len(lines))
        return "\n".join(lines[:a - 1] + lines[b:]), f"lignes {a} à {b} supprimées"
    return text, "rien"


WORD = re.compile(r"[^\W\d_]+", re.U)


def metrics(history: list[dict], text: str) -> dict:
    """Mesures pour l'observateur (jamais montrées au modèle)."""
    counts = {"WRITE": 0, "DELETE": 0, "REPLACE": 0, "WAIT": 0, "erreur": 0}
    streak = best = 0
    repeats = writes = 0
    for h in history:
        counts[h["action"] if h["action"] in counts else "erreur"] += 1
        if h["before_len"] == h["after_len"] and h.get("changed") is False:
            streak += 1
            best = max(best, streak)
        else:
            streak = 0
        if h["action"] == "WRITE":
            writes += 1
            if h.get("repeat"):
                repeats += 1
    words = [w.lower() for w in WORD.findall(text)]
    lat = [h["latency"] for h in history if h.get("latency")]
    return {
        "actions": counts, "unchanged_streak": streak, "unchanged_best": best,
        "repeat_rate": round(repeats / writes, 2) if writes else 0,
        "words": len(words), "unique_words": len(set(words)),
        "diversity": round(len(set(words)) / len(words), 2) if words else 0,
        "lines": text.count("\n") + 1 if text else 0,
        "avg_latency": round(sum(lat) / len(lat), 1) if lat else 0,
        "tokens_in": sum(h.get("tokens_in", 0) for h in history),
        "tokens_out": sum(h.get("tokens_out", 0) for h in history),
    }
