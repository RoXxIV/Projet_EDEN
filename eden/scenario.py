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
}


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def load_scenario(path: Path | None) -> dict:
    """Charge le scénario ; crée le fichier d'exemple s'il n'existe pas."""
    if path is None:
        return copy.deepcopy(DEFAULT_SCENARIO)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(DEFAULT_SCENARIO, ensure_ascii=False, indent=2), encoding="utf-8")
        return copy.deepcopy(DEFAULT_SCENARIO)
    data = json.loads(path.read_text(encoding="utf-8"))
    return deep_merge(DEFAULT_SCENARIO, data)
