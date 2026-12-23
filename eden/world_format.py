"""Format des mondes écrit à la main : monde.jsonc (JSON avec commentaires, clés en français).

Le fichier décrit le monde comme une personne le pense : une carte dessinée, une légende qui dit ce que
veut dire chaque symbole, des mécanismes qui se lisent comme des phrases (« le puits marche si la plaque
G7 est enfoncée »), des positions notées comme sur la carte (C4). Ce module le traduit vers le scénario
interne du moteur, en vérifiant tout et en expliquant chaque erreur en français.

Tout ce qui n'est pas écrit garde la valeur par défaut. La référence complète est docs/MONDES.md.
"""
from __future__ import annotations

import copy
import json
import re
import unicodedata
from pathlib import Path

from .scenario import ScenarioError, apply_map, preset

WORLD_FILE = "monde.jsonc"

# Types que la légende sait placer : type écrit dans le fichier -> nature interne.
TYPES = {
    "sol": None, "mur": None, "arche": "arch",
    "maison": "house", "puits": "well", "potager": "garden", "boite_a_livres": "library",
    "plaque": "plate", "pierre": "stone",
}
DEFAULT_NAMES = {"arch": "arche", "house": "maison", "well": "puits", "garden": "potager",
                 "library": "boîte à livres", "plate": "plaque"}
ITEMS = {"pioche": "pickaxe", "panier": "basket", "eau": "water", "nourriture": "food"}

# Clés autorisées : une faute de frappe est signalée au lieu d'être ignorée en silence.
KEYS = {
    "": {"nom", "description", "carte", "legende", "noms", "mecanismes", "habitants", "temps", "corps", "sens",
         "regles", "prenoms", "livres", "objectif"},
    "temps": {"debut", "minutes_par_pas"},
    "corps": {"jauge_max", "toutes_les_minutes", "soif_perte", "faim_perte", "portion_rend",
              "portions_portables", "bonus_panier"},
    "sens": {"vue", "ouie"},
    "regles": {"mur", "pierres", "plaque_enfoncee_par_une_personne", "famille", "aide_aux_habitants",
               "tour_de_parole"},
    "regles.mur": {"cassable", "coups"},
    "regles.pierres": {"pas_par_case"},
    "regles.famille": {"gestation_jours", "autonomie_jours", "adulte_jours", "population_max"},
    "prenoms": {"filles", "garcons"},
    "livre": {"boite", "titre", "texte", "auteur"},
    "habitant": {"nom", "sexe", "depart", "maison", "objets", "caractere"},
    "caractere": {"curiosite", "prudence", "sociabilite"},
}


# --------------------------------------------------------------------------- lecture du fichier
def strip_comments(text: str) -> str:
    """Retire les commentaires // et /* */ (hors des chaînes) et les virgules finales.
    Les retours à la ligne sont gardés : les numéros de ligne des erreurs restent justes."""
    out, i, n = [], 0, len(text)
    in_str = False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
        elif c == '"':
            in_str = True
            out.append(c)
            i += 1
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append("".join("\n" if ch == "\n" else " " for ch in text[i:j]))
            i = j
        else:
            out.append(c)
            i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def read_jsonc(path: Path) -> dict:
    try:
        data = json.loads(strip_comments(path.read_text(encoding="utf-8")))
    except json.JSONDecodeError as e:
        raise ScenarioError(f"{path.name}, ligne {e.lineno} : ce n'est pas du JSON valide ({e.msg}). "
                            "Vérifie les virgules, guillemets et accolades autour de cette ligne.") from None
    if not isinstance(data, dict):
        raise ScenarioError(f"{path.name} doit contenir un objet {{ … }}")
    return data


# --------------------------------------------------------------------------- outils
def col_index(letters: str) -> int:
    x = 0
    for ch in letters.upper():
        x = x * 26 + (ord(ch) - 64)
    return x - 1


def parse_pos(text, where: str, width: int, height: int) -> tuple[int, int]:
    m = re.fullmatch(r"\s*([A-Za-z]{1,2})\s*(\d{1,3})\s*", str(text))
    if not m:
        raise ScenarioError(f"{where} : « {text} » n'est pas une case (écris par exemple « C4 »)")
    x, y = col_index(m.group(1)), int(m.group(2)) - 1
    if not (0 <= x < width and 0 <= y < height):
        raise ScenarioError(f"{where} : « {text} » est hors de la carte ({width} colonnes, {height} lignes)")
    return x, y


def cell_label(x: int, y: int) -> str:
    s, n = "", x + 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return f"{s}{y + 1}"


def slug(name: str) -> str:
    t = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_") or "objet"


def check_keys(d: dict, allowed_key: str, where: str):
    if not isinstance(d, dict):
        raise ScenarioError(f"{where} doit être un objet {{ … }}")
    unknown = set(d) - KEYS[allowed_key]
    if unknown:
        raise ScenarioError(f"{where} : clé(s) inconnue(s) {', '.join(sorted(unknown))}. "
                            f"Clés possibles : {', '.join(sorted(KEYS[allowed_key]))}")


def number(v, where: str, lo=None, hi=None, integer=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or (integer and int(v) != v):
        raise ScenarioError(f"{where} doit être un nombre{' entier' if integer else ''} (reçu : {v!r})")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise ScenarioError(f"{where} doit être entre {lo} et {hi} (reçu : {v})")
    return int(v) if integer else v


# --------------------------------------------------------------------------- traduction
def to_scenario(data: dict, folder_name: str = "") -> dict:
    """Traduit un monde.jsonc (déjà lu) en scénario interne validé. Lève ScenarioError."""
    check_keys(data, "", "monde.jsonc")
    sc = preset("pierres")          # valeurs par défaut des mondes au nouveau format
    sc.update({"objects": [], "founders": [], "stones": [], "modele": "pierres", "coords": "lettres",
               "arch_mode": "plates", "daily_control": False, "persistent_world": True})
    sc["name"] = str(data.get("nom") or folder_name or "monde")
    sc["description"] = str(data.get("description", ""))

    # Carte et légende
    rows = data.get("carte")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, str) for r in rows):
        raise ScenarioError("« carte » : une liste de lignes de texte, une par rangée (la 1re est la rangée 1)")
    width, height = len(rows[0]), len(rows)
    for n, r in enumerate(rows, 1):
        if len(r) != width:
            raise ScenarioError(f"« carte », ligne {n} : {len(r)} caractères au lieu de {width} "
                                "(toutes les lignes doivent avoir la même longueur)")
    legend = {".": "sol", "#": "mur", "A": "arche", **(data.get("legende") or {})}
    symbols = {}
    for sym, v in legend.items():
        if len(sym) != 1:
            raise ScenarioError(f"« legende » : « {sym} » doit être un seul caractère")
        entry = {"type": v} if isinstance(v, str) else dict(v) if isinstance(v, dict) else None
        if not entry or entry.get("type") not in TYPES:
            raise ScenarioError(f"« legende », symbole « {sym} » : type inconnu {entry and entry.get('type')!r}. "
                                f"Types possibles : {', '.join(TYPES)}")
        extra = set(entry) - {"type", "nom", "pierre"}
        if extra:
            raise ScenarioError(f"« legende », symbole « {sym} » : clé(s) inconnue(s) {', '.join(sorted(extra))} "
                                "(possibles : type, nom, pierre)")
        symbols[sym] = entry
    unknown = sorted({ch for r in rows for ch in r} - set(symbols))
    if unknown:
        raise ScenarioError(f"« carte » : symbole(s) sans légende : {' '.join(unknown)}")

    names = {}
    for cell, nm in (data.get("noms") or {}).items():
        names[parse_pos(cell, f"« noms », {cell}", width, height)] = str(nm)

    placed = []        # (x, y, nature, entrée de légende)
    carte = []
    for y, r in enumerate(rows):
        line = ""
        for x, ch in enumerate(r):
            e = symbols[ch]
            t = e["type"]
            line += "#" if t == "mur" else "A" if t == "arche" else "."
            if TYPES[t]:
                placed.append((x, y, TYPES[t], e))
        carte.append(line)
    sc["carte"] = carte
    if sum(1 for p in placed if p[2] == "arch") > 1:
        raise ScenarioError("la carte ne peut contenir qu'une seule arche (pour l'instant)")
    if not any(p[2] == "arch" for p in placed):
        sc.pop("arch", None)          # monde sans arche (et souvent sans mur)

    # Objets : noms lisibles, identifiants dérivés des noms
    objects, by_cell = [], {}
    base_names = {}
    for x, y, kind, e in placed:
        if kind == "stone":
            continue
        default = f"plaque {cell_label(x, y)}" if kind == "plate" else DEFAULT_NAMES[kind]
        base_names[(x, y)] = names.get((x, y)) or e.get("nom") or default
    counts = {}
    for nm in base_names.values():
        counts[nm] = counts.get(nm, 0) + 1
    seen = {}
    for x, y, kind, e in placed:
        if kind == "stone":
            sc["stones"].append([x, y])
            continue
        nm = base_names[(x, y)]
        if counts[nm] > 1 and (x, y) not in names:
            seen[nm] = seen.get(nm, 0) + 1
            nm = f"{nm} {seen[nm]}"
        oid = slug(nm)
        if any(o["id"] == oid for o in objects):
            raise ScenarioError(f"deux objets portent le même nom « {nm} » : donne-leur des noms différents dans « noms »")
        o = {"id": oid, "kind": kind, "name": nm, "pos": [x, y]}
        objects.append(o)
        by_cell[(x, y)] = o
        if kind == "plate" and e.get("pierre"):
            sc["stones"].append([x, y])
    sc["objects"] = objects

    # Mécanismes
    for n, m in enumerate(data.get("mecanismes") or [], 1):
        where = f"« mecanismes », n° {n}"
        if not isinstance(m, dict) or "objet" not in m:
            raise ScenarioError(f"{where} : il faut au moins « objet » (la case de l'objet commandé)")
        extra = set(m) - {"objet", "marche_si", "s_ouvre_si"}
        if extra:
            raise ScenarioError(f"{where} : clé(s) inconnue(s) {', '.join(sorted(extra))} (possibles : objet, marche_si, s_ouvre_si)")
        target = by_cell.get(parse_pos(m["objet"], where, width, height))
        if not target:
            raise ScenarioError(f"{where} : il n'y a pas d'objet en {m['objet']}")

        def plates(cells, key):
            out = []
            for c in cells if isinstance(cells, list) else [cells]:
                o = by_cell.get(parse_pos(c, f"{where}, {key}", width, height))
                if not o or o["kind"] != "plate":
                    raise ScenarioError(f"{where}, {key} : {c} n'est pas une plaque")
                out.append(o["id"])
            return out
        if "marche_si" in m:
            if target["kind"] not in ("well", "garden"):
                raise ScenarioError(f"{where} : « marche_si » s'applique à un puits ou un potager, pas à {target['name']}")
            ids = plates(m["marche_si"], "marche_si")
            if len(ids) != 1:
                raise ScenarioError(f"{where} : pour l'instant, une ressource dépend d'une seule plaque")
            target["plate"] = ids[0]
        if "s_ouvre_si" in m:
            if target["kind"] != "arch":
                raise ScenarioError(f"{where} : « s_ouvre_si » s'applique à l'arche, pas à {target['name']}")
            target["plates"] = plates(m["s_ouvre_si"], "s_ouvre_si")
    arch = next((o for o in objects if o["kind"] == "arch"), None)
    if arch and not arch.get("plates"):
        raise ScenarioError("l'arche a besoin d'un mécanisme : { \"objet\": \"<case de l'arche>\", \"s_ouvre_si\": [\"<plaque>\", …] }")

    # Habitants
    founders = data.get("habitants") or []
    if not isinstance(founders, list) or len(founders) < 1:
        raise ScenarioError("« habitants » : au moins un habitant")
    for n, h in enumerate(founders):
        where = f"« habitants », n° {n + 1}"
        check_keys(h, "habitant", where)
        if not h.get("nom"):
            raise ScenarioError(f"{where} : il faut un « nom »")
        sex = h.get("sexe")
        if sex not in ("F", "M"):
            raise ScenarioError(f"{where} ({h['nom']}) : « sexe » vaut \"F\" ou \"M\"")
        pos = parse_pos(h.get("depart"), f"{where} ({h['nom']}), depart", width, height)
        if carte[pos[1]][pos[0]] != "." or (by_cell.get(pos) and by_cell[pos]["kind"] in ("well", "garden")):
            raise ScenarioError(f"{where} ({h['nom']}) : la case de départ {h['depart']} n'est pas praticable")
        home = None
        if h.get("maison"):
            o = by_cell.get(parse_pos(h["maison"], f"{where} ({h['nom']}), maison", width, height))
            if not o or o["kind"] != "house":
                raise ScenarioError(f"{where} ({h['nom']}) : il n'y a pas de maison en {h['maison']}")
            home = o["id"]
        inventory = []
        for it in h.get("objets", []):
            if it not in ITEMS:
                raise ScenarioError(f"{where} ({h['nom']}) : objet inconnu « {it} » (possibles : {', '.join(ITEMS)})")
            inventory.append(ITEMS[it])
        traits = h.get("caractere", {})
        check_keys(traits, "caractere", f"{where} ({h['nom']}), caractere")
        for k, v in traits.items():
            number(v, f"{where} ({h['nom']}), caractere.{k}", 0, 1)
        sc["founders"].append({
            "id": chr(65 + n), "name": str(h["nom"]), "sex": sex, "pos": list(pos), "home": home,
            "side": "ouest" if pos[0] < width / 2 else "est", "inventory": inventory,
            "traits": {"curiosite": 0.5, "prudence": 0.5, "sociabilite": 0.5, **traits},
        })

    # Temps, corps, sens, règles, prénoms
    t = data.get("temps") or {}
    check_keys(t, "temps", "« temps »")
    if "debut" in t:
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(t["debut"]))
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise ScenarioError(f"« temps », debut : « {t['debut']} » n'est pas une heure (ex. \"08:00\")")
        sc["start_minute"] = int(m.group(1)) * 60 + int(m.group(2))
    if "minutes_par_pas" in t:
        sc["minutes_per_step"] = number(t["minutes_par_pas"], "« temps », minutes_par_pas", 1, 60, True)
    body = data.get("corps") or {}
    check_keys(body, "corps", "« corps »")
    for k, ik, lo, hi in (("jauge_max", "gauge_max", 10, 1000), ("toutes_les_minutes", "decay_every_minutes", 5, 1440),
                          ("soif_perte", "hydration_loss", 0, 100), ("faim_perte", "satiety_loss", 0, 100),
                          ("portion_rend", "portion_gain", 1, 1000), ("portions_portables", "carry_capacity", 0, 50),
                          ("bonus_panier", "basket_bonus", 0, 50)):
        if k in body:
            sc[ik] = number(body[k], f"« corps », {k}", lo, hi, True)
    senses = data.get("sens") or {}
    check_keys(senses, "sens", "« sens »")
    if "vue" in senses:
        sc["vision_radius"] = number(senses["vue"], "« sens », vue", 1, 100, True)
    if "ouie" in senses:
        sc["hearing_radius"] = number(senses["ouie"], "« sens », ouie", 0, 200, True)
    rules = data.get("regles") or {}
    check_keys(rules, "regles", "« regles »")
    wall = rules.get("mur") or {}
    check_keys(wall, "regles.mur", "« regles », mur")
    if "coups" in wall:
        sc["hits_to_open"] = number(wall["coups"], "« regles », mur.coups", 1, 1000, True)
    if wall.get("cassable") is False:
        sc["hits_to_open"] = 10 ** 9
    stones = rules.get("pierres") or {}
    check_keys(stones, "regles.pierres", "« regles », pierres")
    if "pas_par_case" in stones:
        sc["stone_steps_per_cell"] = number(stones["pas_par_case"], "« regles », pierres.pas_par_case", 1, 10, True)
    if "plaque_enfoncee_par_une_personne" in rules:
        sc["plates_weight_people"] = bool(rules["plaque_enfoncee_par_une_personne"])
    fam = rules.get("famille") or {}
    check_keys(fam, "regles.famille", "« regles », famille")
    for k, ik in (("gestation_jours", "gestation_days"), ("autonomie_jours", "child_autonomy_days"),
                  ("adulte_jours", "adult_days"), ("population_max", "population_budget")):
        if k in fam:
            sc[ik] = number(fam[k], f"« regles », famille.{k}", 0, 1000)
    if "tour_de_parole" in rules:
        if not isinstance(rules["tour_de_parole"], bool):
            raise ScenarioError("« regles », tour_de_parole : true ou false")
        sc["speech_turns"] = rules["tour_de_parole"]
    if "aide_aux_habitants" in rules:
        v = rules["aide_aux_habitants"]
        if v not in ("neutre", "guidee"):
            raise ScenarioError("« regles », aide_aux_habitants : \"neutre\" ou \"guidee\"")
        sc["hints"] = "neutral" if v == "neutre" else "guided"
    first = data.get("prenoms") or {}
    check_keys(first, "prenoms", "« prenoms »")
    if first.get("filles"):
        sc["names_f"] = [str(x) for x in first["filles"]]
    if first.get("garcons"):
        sc["names_m"] = [str(x) for x in first["garcons"]]

    # Objectif donné aux habitants (remplace « rester en vie » dans leurs règles).
    if data.get("objectif"):
        sc["goal"] = str(data["objectif"]).strip()

    # Livres posés au départ dans les boîtes à livres.
    sc["books"] = []
    for n, b in enumerate(data.get("livres") or [], 1):
        where = f"« livres », n° {n}"
        if not isinstance(b, dict):
            raise ScenarioError(f"{where} : un livre s'écrit {{ \"boite\": \"G5\", \"titre\": \"…\", \"texte\": \"…\" }}")
        check_keys(b, "livre", where)
        for k in ("boite", "titre", "texte"):
            if not str(b.get(k) or "").strip():
                raise ScenarioError(f"{where} : il manque « {k} »")
        box = by_cell.get(parse_pos(b["boite"], f"{where}, boite", width, height))
        if not box or box["kind"] != "library":
            raise ScenarioError(f"{where} : « {b['boite']} » n'est pas une boîte à livres de la carte")
        if len(str(b["texte"])) > 600:
            raise ScenarioError(f"{where} : texte trop long ({len(str(b['texte']))} caractères, 600 au plus)")
        sc["books"].append({"box": box["id"], "title": str(b["titre"]).strip(), "text": str(b["texte"]).strip(),
                            "author": str(b.get("auteur") or "un ancien habitant").strip()})

    sc.pop("wall_x", None)
    return apply_map(sc)


def load(path: Path, folder_name: str = "") -> dict:
    """Lit et traduit un monde.jsonc. Les erreurs nomment le fichier."""
    try:
        return to_scenario(read_jsonc(path), folder_name)
    except ScenarioError as e:
        msg = str(e)
        raise ScenarioError(msg if msg.startswith(path.name) else f"{path.name} : {msg}") from None


def template(name: str) -> str:
    """Texte d'un modèle de monde au nouveau format (pour créer un monde)."""
    return (Path(__file__).parent / "modeles" / f"{name}.jsonc").read_text(encoding="utf-8")


def templates() -> list[str]:
    folder = Path(__file__).parent / "modeles"
    return sorted(p.stem for p in folder.glob("*.jsonc")) if folder.exists() else []
