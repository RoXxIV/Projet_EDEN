"""Scénario de référence « eden ». Les valeurs sont surchargeables par scenarios/eden.json."""
from __future__ import annotations

import copy
import json
from pathlib import Path

DEFAULT_SCENARIO: dict = {
    "name": "eden",
    "width": 21,
    "height": 15,
    "wall_x": 10,
    "hits_to_open": 4,
    "arch": [10, 0],
    "minutes_per_step": 5,
    "start_minute": 480,
    "decay_every_minutes": 30,
    "satiety_loss": 1,
    "hydration_loss": 2,
    "portion_gain": 40,
    "gauge_max": 100,
    "carry_capacity": 4,
    "basket_bonus": 4,
    "vision_radius": 6,
    "hearing_radius": 6,
    "coords": "xy",  # « lettres » : cases notées C4 (colonne en lettre, ligne à partir de 1)
    "alarm_time": "17:00",
    "control_time": "18:00",
    "control_end": "18:05",
    "proposal_expiry_hours": 24,
    "gestation_days": 2,
    "child_autonomy_days": 2,
    "adult_days": 5,
    "child_feed_threshold": 60,
    "persistent_world": True,
    "population_budget": 12,
    "founders": [
        {
            "id": "A", "name": "Lina", "sex": "F", "side": "ouest", "pos": [3, 7],
            "home": "maison_ouest", "inventory": ["pickaxe"],
            "traits": {"curiosite": 0.7, "prudence": 0.4, "sociabilite": 0.6},
        },
        {
            "id": "B", "name": "Noé", "sex": "M", "side": "est", "pos": [17, 7],
            "home": "maison_est", "inventory": ["basket"],
            "traits": {"curiosite": 0.5, "prudence": 0.6, "sociabilite": 0.7},
        },
    ],
    "objects": [
        {"id": "maison_ouest", "kind": "house", "name": "maison ouest", "pos": [3, 7]},
        {"id": "maison_est", "kind": "house", "name": "maison est", "pos": [17, 7]},
        {"id": "puits", "kind": "well", "name": "puits", "pos": [4, 5]},
        {"id": "potager", "kind": "garden", "name": "potager", "pos": [16, 5]},
        {"id": "bouton_ouest", "kind": "button", "name": "bouton ouest", "pos": [5, 8]},
        {"id": "bouton_est", "kind": "button", "name": "bouton est", "pos": [15, 8]},
        {"id": "dalle_1", "kind": "slab", "name": "dalle 1", "pos": [7, 2]},
        {"id": "dalle_2", "kind": "slab", "name": "dalle 2", "pos": [8, 2]},
        {"id": "dalle_3", "kind": "slab", "name": "dalle 3", "pos": [12, 2]},
        {"id": "dalle_4", "kind": "slab", "name": "dalle 4", "pos": [13, 2]},
        {"id": "arche", "kind": "arch", "name": "arche", "pos": [10, 0]},
        {"id": "boite_ouest", "kind": "library", "name": "boîte à livres ouest", "pos": [6, 4]},
        {"id": "boite_est", "kind": "library", "name": "boîte à livres est", "pos": [14, 4]},
    ],
    "names_f": ["Iris", "Maya", "Rose", "Alba", "Nina", "Léa", "Zoé", "Clara", "Jade", "Elsa", "Mila", "Sara"],
    "names_m": ["Hugo", "Elio", "Nils", "Tom", "Léo", "Sacha", "Axel", "Jules", "Malo", "Timo", "Gabin", "Oscar"],
    "forced_births": [],
    # Règles optionnelles (valeurs du scénario de référence V4).
    "daily_control": True,        # contrôle quotidien des boutons à 18 h
    "arch_mode": "slabs",         # "slabs" : 4 dalles et sortie ; "plates" : l'arche est une grille entre les rives
    "hints": "guided",            # "guided" : actions pré-remplies ; "neutral" : verbes sans association outil–cible
    "plates_weight_people": True, # une personne debout sur une plaque l'enfonce aussi
    "stone_steps_per_cell": 2,    # rouler une pierre ralentit : 2 pas (10 min) par case
    "click_radius": 8,            # portée du clic d'une plaque (cases), pour qui ne la voit pas
    "speech_wake_gap_steps": 3,   # une même voix ne réveille un auditeur qu'une fois par 15 min
    "speech_turns": False,        # tour de parole : au même pas, les habitants décident l'un après l'autre
    "last_warning_minutes": 30,   # réveil unique quand une jauge va tomber à zéro dans moins de 30 min
}

# Scénario « pierres » (2026-12-23) : plus de contrôle à 18 h. Chaque rive a une ressource ouverte par une
# plaque chargée d'une pierre ; l'arche, grille entre les deux rives, se lève quand ses deux plaques sont
# chargées. Déplacer sa pierre vers l'arche ferme sa ressource. Le mur reste cassable à la pioche.
PIERRES_OVERRIDE: dict = {
    "name": "pierres",
    "daily_control": False,
    "arch_mode": "plates",
    "hints": "neutral",
    "speech_turns": True,
    "hearing_radius": 20,
    "coords": "lettres",
    "persistent_world": True,
    "objects": [
        {"id": "maison_ouest", "kind": "house", "name": "maison ouest", "pos": [3, 7]},
        {"id": "maison_est", "kind": "house", "name": "maison est", "pos": [17, 7]},
        {"id": "puits", "kind": "well", "name": "puits", "pos": [4, 5], "plate": "plaque_1"},
        {"id": "potager", "kind": "garden", "name": "potager", "pos": [16, 5], "plate": "plaque_4"},
        {"id": "plaque_1", "kind": "plate", "name": "plaque 1", "pos": [6, 6]},
        {"id": "plaque_2", "kind": "plate", "name": "plaque 2", "pos": [8, 2]},
        {"id": "plaque_3", "kind": "plate", "name": "plaque 3", "pos": [12, 2]},
        {"id": "plaque_4", "kind": "plate", "name": "plaque 4", "pos": [14, 6]},
        {"id": "arche", "kind": "arch", "name": "arche", "pos": [10, 0], "plates": ["plaque_2", "plaque_3"]},
        {"id": "boite_ouest", "kind": "library", "name": "boîte à livres ouest", "pos": [6, 4]},
        {"id": "boite_est", "kind": "library", "name": "boîte à livres est", "pos": [14, 4]},
    ],
    "stones": [[6, 6], [14, 6]],
}

PRESETS = {"eden": {}, "pierres": PIERRES_OVERRIDE}


def preset(name: str) -> dict:
    return deep_merge(DEFAULT_SCENARIO, PRESETS.get(name, {}))


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


class ScenarioError(ValueError):
    """Monde mal décrit : message lisible pour la personne qui l'a écrit."""


MAP_HELP = "« carte » : une ligne par rangée y ; « . » sol, « # » mur (cassable à la pioche), « A » arche (dans un mur)"


def with_map(sc: dict) -> dict:
    """Ajoute la « carte » en texte quand le scénario décrit encore le mur par sa colonne (wall_x)."""
    sc = copy.deepcopy(sc)
    if not sc.get("carte"):
        ax, ay = sc["arch"]
        rows = []
        for y in range(sc["height"]):
            rows.append("".join("A" if (x, y) == (ax, ay) else "#" if x == sc["wall_x"] else "."
                                for x in range(sc["width"])))
        sc["carte"] = rows
    # Ordre lisible pour la personne qui édite : description et carte en tête.
    head = {k: sc.pop(k) for k in ("name", "modele", "description", "carte") if k in sc}
    return {**head, **sc}


def apply_map(sc: dict) -> dict:
    """Déduit dimensions et arche de la « carte » et vérifie la cohérence du monde. Lève ScenarioError."""
    rows = sc.get("carte")
    if rows:
        if not isinstance(rows, list) or not all(isinstance(r, str) for r in rows):
            raise ScenarioError(MAP_HELP)
        width = len(rows[0])
        if any(len(r) != width for r in rows):
            raise ScenarioError("toutes les lignes de la « carte » doivent avoir la même longueur")
        bad = {ch for r in rows for ch in r} - set(".#A")
        if bad:
            raise ScenarioError(f"caractère(s) inconnu(s) dans la carte : {''.join(sorted(bad))} ({MAP_HELP})")
        arches = [(x, y) for y, r in enumerate(rows) for x, ch in enumerate(r) if ch == "A"]
        if len(arches) > 1:
            raise ScenarioError("une seule arche « A » par carte")
        sc["width"], sc["height"] = width, len(rows)
        if arches:
            sc["arch"] = list(arches[0])
            for o in sc["objects"]:
                if o["kind"] == "arch":
                    o["pos"] = list(arches[0])

    def wall(x, y):
        return rows[y][x] in "#A" if rows else x == sc["wall_x"]

    def check(what, pos, on_wall_ok=False):
        x, y = pos
        if not (0 <= x < sc["width"] and 0 <= y < sc["height"]):
            raise ScenarioError(f"{what} en {x},{y} est hors de la carte ({sc['width']} × {sc['height']})")
        if wall(x, y) and not on_wall_ok:
            raise ScenarioError(f"{what} en {x},{y} est dans un mur")

    ids = set()
    for o in sc["objects"]:
        check(f"l'objet « {o['id']} »", o["pos"], on_wall_ok=o["kind"] == "arch")
        ids.add(o["id"])
    for o in sc["objects"]:
        for ref in ([o["plate"]] if o.get("plate") else []) + list(o.get("plates", [])):
            if ref not in ids:
                raise ScenarioError(f"« {o['id']} » dépend de « {ref} », qui n'existe pas")
    for f in sc["founders"]:
        check(f"l'habitant « {f['name']} »", f["pos"])
    for s in sc.get("stones", []):
        check("une pierre", s)
    return sc


def load_scenario(path: Path | None) -> dict:
    """Charge le scénario ; crée le fichier d'exemple (préréglage du même nom) s'il n'existe pas."""
    if path is None:
        return copy.deepcopy(DEFAULT_SCENARIO)
    if not path.exists():
        base = preset(path.stem)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(base, ensure_ascii=False, indent=2), encoding="utf-8")
        return base
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ScenarioError(f"{path.name} n'est pas un JSON valide (ligne {e.lineno}) : {e.msg}") from None
    # Un monde part de son modèle (« modele ») ; ses propres valeurs priment.
    model = data.get("modele") or (data.get("name") if data.get("name") in PRESETS else path.stem)
    base = preset(model)
    return apply_map(deep_merge(base, data))
