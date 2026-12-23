"""Contrat de décision : une réponse JSON = une action.

La validation se fait en deux temps :
1. `parse_decision` : forme (JSON, action connue, champs et longueurs) ;
2. le moteur : positions, propriété, portée, durée et droits, au moment de l'exécution.
Aucun texte d'agent n'est jamais exécuté : il n'est que lu comme donnée.
"""
from __future__ import annotations

import json
import re

ACTIONS = [
    "MOVE", "EXPLORE", "INSPECT", "USE", "COLLECT", "CONSUME", "PICK_UP", "DROP", "GIVE",
    "HOLD", "WAIT", "PLAN", "CANCEL", "TALK", "CONTINUE",
    "PROPOSE_FAMILY", "ACCEPT", "DECLINE", "WITHDRAW", "WRITE", "READ", "CARE", "LEAVE",
]
PLAN_SUB_ACTIONS = {
    "MOVE", "EXPLORE", "INSPECT", "USE", "COLLECT", "CONSUME", "PICK_UP", "DROP", "GIVE",
    "HOLD", "WAIT", "TALK",
}
DIRECTIONS = {"nord": (0, -1), "sud": (0, 1), "est": (1, 0), "ouest": (-1, 0)}

LIMITS = {"say": 200, "memo": 200, "pensee": 160, "title": 60, "text": 600, "target": 60, "item": 40}
MAX_PLAN_STEPS = 6

# Champs requis par action (au moins un des groupes de la liste).
REQUIRED = {
    "MOVE": ["target"],
    "EXPLORE": ["direction"],
    "INSPECT": ["target"],
    "USE": ["item", "target"],
    "COLLECT": ["target"],
    "CONSUME": ["item"],
    "PICK_UP": ["item"],
    "DROP": ["item"],
    "GIVE": ["target", "item"],
    "HOLD": ["target"],
    "CANCEL": ["target"],
    "TALK": ["say"],
    "PROPOSE_FAMILY": ["target"],
    "WRITE": ["title", "text"],
    "CARE": ["target"],
    "PLAN": ["steps"],
}

# Schéma JSON transmis à Ollama (sortie structurée). Volontairement plat pour les petits modèles ;
# la validation stricte par action est faite ici, pas par la grammaire.
_SUB_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": sorted(PLAN_SUB_ACTIONS)},
        "target": {"type": "string"},
        "item": {"type": "string"},
        "direction": {"type": "string", "enum": list(DIRECTIONS)},
        "until": {"type": "string"},
    },
    "required": ["action"],
}
DECISION_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ACTIONS},
        "target": {"type": "string"},
        "item": {"type": "string"},
        "direction": {"type": "string", "enum": list(DIRECTIONS)},
        "until": {"type": "string"},
        "say": {"type": "string"},
        "memo": {"type": "string"},
        "pensee": {"type": "string"},
        "title": {"type": "string"},
        "text": {"type": "string"},
        "start": {"type": "string"},
        "daily": {"type": "boolean"},
        "steps": {"type": "array", "items": _SUB_SCHEMA},
    },
    "required": ["action"],
}


_FIELD_SCHEMA = {
    "target": {"type": "string"},
    "item": {"type": "string"},
    "direction": {"type": "string", "enum": list(DIRECTIONS)},
    "until": {"type": "string"},
    "title": {"type": "string"},
    "text": {"type": "string"},
    "start": {"type": "string"},
    "daily": {"type": "boolean"},
    "steps": {"type": "array", "items": _SUB_SCHEMA, "minItems": 1, "maxItems": 6},
    "say": {"type": "string"},
}
_OPTIONAL_BY_ACTION = {
    "HOLD": ["until"], "WAIT": ["until"], "READ": ["target"], "PLAN": ["start", "daily"],
    "ACCEPT": ["target"], "DECLINE": ["target"], "WITHDRAW": ["target"], "DROP": ["target"],
}


def _action_schema(action: str) -> dict:
    """Une variante par action : ses champs obligatoires d'abord, puis la pensée, puis les facultatifs."""
    req = list(REQUIRED.get(action, []))
    props: dict = {"action": {"type": "string", "enum": [action]}}
    for k in req:
        props[k] = _FIELD_SCHEMA[k]
    if action == "READ":
        props["target"] = _FIELD_SCHEMA["target"]
    props["pensee"] = {"type": "string"}
    for k in _OPTIONAL_BY_ACTION.get(action, []):
        props.setdefault(k, _FIELD_SCHEMA[k])
    if "say" not in props:
        props["say"] = {"type": "string"}
    props["memo"] = {"type": "string"}
    return {"type": "object", "properties": props, "required": ["action"] + req + ["pensee"]}


# Schéma transmis à Ollama : la grammaire impose les champs requis de chaque action et une pensée.
# (La validation Python, elle, n'exige pas la pensée : tests, rejeu, contrôleurs de test.)
OLLAMA_SCHEMA = {"anyOf": [_action_schema(a) for a in ACTIONS]}


class DecisionError(ValueError):
    """Réponse refusée avant toute modification d'état."""


def extract_json(text: str) -> dict:
    if not isinstance(text, str) or not text.strip():
        raise DecisionError("réponse vide")
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    start = t.find("{")
    if start < 0:
        raise DecisionError("aucun objet JSON trouvé")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(t)):
        c = t[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                try:
                    obj = json.loads(t[start:i + 1])
                except json.JSONDecodeError as e:
                    raise DecisionError(f"JSON invalide : {e.msg}") from None
                if not isinstance(obj, dict):
                    raise DecisionError("le JSON doit être un objet")
                return obj
    raise DecisionError("JSON tronqué ou incomplet")


def _clean_str(d: dict, key: str) -> str | None:
    v = d.get(key)
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        v = str(v)
    if isinstance(v, dict) and key == "until":
        return v  # type: ignore[return-value]
    if not isinstance(v, str):
        raise DecisionError(f"le champ « {key} » doit être un texte")
    v = v.strip()
    if not v:
        return None
    lim = LIMITS.get(key)
    if lim and len(v) > lim:
        v = shorten(v, lim)
    return v


def shorten(text: str, lim: int) -> str:
    """Coupe un texte trop long sans le couper au milieu d'un mot : à la dernière fin de phrase
    si elle garde au moins la moitié du texte, sinon au dernier mot entier, suivi de « … »."""
    cut = text[:lim]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "), cut.rfind("."), cut.rfind("!"), cut.rfind("?"))
    if end >= lim // 2:
        return cut[:end + 1]
    space = cut[:lim - 1].rfind(" ")
    return (cut[:space] if space >= lim // 2 else cut[:lim - 1]).rstrip(" ,;:") + "…"


def normalize(raw: dict, *, sub: bool = False) -> dict:
    """Valide la forme d'une décision et renvoie une version propre."""
    if not isinstance(raw, dict):
        raise DecisionError("une décision doit être un objet JSON")
    action = raw.get("action")
    if not isinstance(action, str):
        raise DecisionError("champ « action » manquant")
    action = action.strip().upper().replace(" ", "_").replace("-", "_")
    allowed = PLAN_SUB_ACTIONS if sub else set(ACTIONS)
    if action not in allowed:
        if sub and action in ACTIONS:
            raise DecisionError(f"l'action {action} n'est pas autorisée dans un plan")
        raise DecisionError(f"action inconnue : {action}")
    d: dict = {"action": action}
    for key in ("target", "item", "direction", "until", "say", "memo", "pensee", "title", "text", "start"):
        v = _clean_str(raw, key)
        if v is not None:
            d[key] = v
    # Tolérances courantes des petits modèles : objet consommé donné dans « target ».
    if action in ("CONSUME", "PICK_UP", "DROP") and "item" not in d and "target" in d:
        d["item"] = d.pop("target")
    if "direction" in d:
        dd = d["direction"].lower()
        if dd not in DIRECTIONS:
            raise DecisionError("direction attendue : nord, sud, est ou ouest")
        d["direction"] = dd
    if isinstance(raw.get("daily"), bool):
        d["daily"] = raw["daily"]
    for key in REQUIRED.get(action, []):
        if key == "steps":
            continue
        if key not in d:
            raise DecisionError(f"{action} exige le champ « {key} »")
    if action == "PLAN":
        if sub:
            raise DecisionError("pas de plan imbriqué")
        steps = raw.get("steps")
        if not isinstance(steps, list) or not steps:
            raise DecisionError("PLAN exige une liste « steps » non vide")
        if len(steps) > MAX_PLAN_STEPS:
            raise DecisionError(f"un plan contient au plus {MAX_PLAN_STEPS} actions")
        d["steps"] = [normalize(s, sub=True) for s in steps]
    return d


def parse_decision(text: str) -> dict:
    return normalize(extract_json(text))
