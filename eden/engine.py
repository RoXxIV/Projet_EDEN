"""Moteur de simulation : unique autorité sur l'état du monde.

Cycle d'un pas (voir begin_step / apply_step) :
1. horloge, alarmes, naissances, âges, routines ; état commun figé ;
2. l'extérieur recueille les décisions des agents concernés (temps suspendu) ;
3. validation et résolution équitable des conflits (ordre dérivé de la graine et du pas) ;
4. actions simultanées, paroles livrées selon les positions de début de pas, maintiens,
   pertes périodiques en fin de pas ;
5. défaites avant victoire, puis avance de 5 minutes.

L'état est un dict JSON pur : sauvegarde, reprise et replay en découlent directement.
"""
from __future__ import annotations

import copy
import difflib
import heapq
import re
import unicodedata

from . import clock
from .actions import DIRECTIONS, DecisionError, normalize
from .rng import Rng, derived
from .scenario import DEFAULT_SCENARIO

STATE_FORMAT = 1
ENGINE_VERSION = "V5"
ITEM_LABEL = {"water": "eau", "food": "nourriture", "pickaxe": "pioche", "basket": "panier", "stone": "pierre"}
ITEM_ALIASES = {
    "water": {"eau", "water", "portion_d_eau", "portion_eau", "gourde"},
    "food": {"nourriture", "food", "repas", "legume", "legumes", "portion_de_nourriture",
             "portion_nourriture", "recolte", "aliment", "manger"},
    "pickaxe": {"pioche", "pickaxe"},
    "basket": {"panier", "basket"},
    "stone": {"pierre", "stone", "rocher", "caillou", "grosse_pierre", "pierre_ronde", "boulder"},
}
PORTION_KINDS = ("water", "food")
BLOCKING_KINDS = ("well", "garden")
DEVICE_KINDS = ("button", "slab", "plate")
THRESHOLDS = (50, 25, 10)
SIDES = {"ouest": "l'ouest", "est": "l'est"}
GAUGES = {"hydration": ("hydratation", "boire"), "satiety": ("satiété", "manger")}
NEGATIONS = {"ne", "n", "pas", "jamais", "aucun", "aucune", "non", "rien", "personne", "plus", "sans"}
# Lieux et objets du monde (sans accents, comme say_key) : « au puits » et « au potager » ne sont pas une redite.
# « est » n'y figure pas : c'est aussi le verbe être.
PLACE_WORDS = {"puits", "potager", "maison", "maisons", "plaque", "plaques", "pierre", "pierres", "arche", "grille",
               "mur", "breche", "boite", "livre", "livres", "eau", "nourriture", "nord", "sud", "ouest", "centre"}


def de(kind: str) -> str:
    return "d'eau" if kind == "water" else "de " + ITEM_LABEL.get(kind, kind)


def say_key(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split())


def similar(t1: str, t2: str, threshold: float = 0.72) -> bool:
    """Deux phrases sont « presque identiques » (sert à regrouper les redites).

    Une quantité, une heure ou une négation différente rend deux phrases distinctes :
    « J'ai de l'eau » et « Je n'ai pas d'eau » ne sont jamais confondues.
    """
    a, b = say_key(t1), say_key(t2)
    if not a or not b:
        return False
    wa, wb = a.split(), b.split()
    # Un mot qui contient un chiffre (case E6, heure 17h30, quantité 4) ou un lieu différent change le sens.
    if {w for w in wa if any(ch.isdigit() for ch in w)} != {w for w in wb if any(ch.isdigit() for ch in w)}:
        return False
    if (set(wa) & PLACE_WORDS) != (set(wb) & PLACE_WORDS):
        return False
    if (set(wa) & NEGATIONS) != (set(wb) & NEGATIONS):
        return False
    if min(len(a), len(b)) < 14:
        return a == b
    return difflib.SequenceMatcher(None, a, b).ratio() >= threshold


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower().strip()
    t = re.sub(r"^(le |la |les |l'|un |une |ma |mon |ta |ton )", "", t)
    t = re.sub(r"[\s\-'’]+", "_", t)
    return t.strip("_")


def key(x: int, y: int) -> str:
    return f"{x},{y}"


def col_name(x: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA (colonnes façon tableur)."""
    s, x = "", x + 1
    while x:
        x, r = divmod(x - 1, 26)
        s = chr(65 + r) + s
    return s


def letter_cell(x: int, y: int) -> str:
    """Case en notation lettre + numéro : colonne en lettre, ligne numérotée à partir de 1 (0,0 -> A1)."""
    return f"{col_name(x)}{y + 1}"


def parse_cell(text: str):
    """Accepte « C4 » (lettre + numéro) ou « x,y » (ancienne notation, à partir de 0)."""
    m = re.fullmatch(r"\s*\(?\s*(\d{1,2})\s*[,; ]\s*(\d{1,2})\s*\)?\s*", str(text))
    if m:
        return (int(m.group(1)), int(m.group(2)))
    m = re.fullmatch(r"\s*(?:case\s+)?\(?\s*([A-Za-z]{1,2})\s*-?\s*(\d{1,3})\s*\)?\s*", str(text))
    if m:
        x = 0
        for ch in m.group(1).upper():
            x = x * 26 + (ord(ch) - 64)
        return (x - 1, int(m.group(2)) - 1)
    return None


def manhattan(a, b) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def chebyshev(a, b) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def direction_word(src, dst) -> str:
    dx, dy = dst[0] - src[0], dst[1] - src[1]
    parts = []
    if dy < 0 and abs(dy) * 2 >= abs(dx):
        parts.append("nord")
    if dy > 0 and abs(dy) * 2 >= abs(dx):
        parts.append("sud")
    if dx > 0 and abs(dx) * 2 >= abs(dy):
        parts.append("est")
    if dx < 0 and abs(dx) * 2 >= abs(dy):
        parts.append("ouest")
    return "-".join(parts) if parts else "tout près"


def towards(d_word: str) -> str:
    """« vers le nord », « vers l'ouest », « tout près »."""
    if d_word == "tout près":
        return d_word
    return f"vers l'{d_word}" if d_word[0] in "aeiouéèê" else f"vers le {d_word}"


def from_dir(d_word: str) -> str:
    """« depuis le nord », « depuis l'est », « tout près »."""
    if d_word == "tout près":
        return d_word
    return f"depuis l'{d_word}" if d_word[0] in "aeiouéèê" else f"depuis le {d_word}"


_INTRO = re.compile(r"(?:je m'appelle|je m’appelle|je suis|moi,? c'est|mon nom est|ici)\s+([A-ZÀ-Ý][a-zà-ÿ]+(?:-[A-ZÀ-Ý][a-zà-ÿ]+)?)\b",
                    re.IGNORECASE)


def claimed_name(text: str) -> str | None:
    """Le prénom qu'une voix se donne (« je suis Lina », « je m'appelle Noé »), sinon None."""
    for m in _INTRO.finditer(text or ""):
        name = m.group(1)
        if name[0].isupper() and name.lower() not in ("là", "ici", "seul", "seule", "content", "contente", "nouveau", "nouvelle"):
            return name
    return None


def target_variants(text: str) -> list[str]:
    """« puits (puits) en E6 » → « puits (puits) en E6 », « puits », « puits » (entre parenthèses)… normalisés."""
    t = str(text or "").strip()
    out = [t]
    m = re.match(r"^(.*?)\s+en\s+[A-Za-z]\d{1,2}\b.*$", t)
    if m:
        out.append(m.group(1))
    for part in list(out):
        out.append(re.sub(r"\s*\(.*?\)", "", part))
        out.extend(re.findall(r"\(([^()]*)\)", part))
    seen, res = set(), []
    for v in out:
        n = norm(v)
        if n and n not in seen:
            seen.add(n); res.append(n)
    return res


def bresenham(x0, y0, x1, y1):
    pts = []
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    while True:
        pts.append((x0, y0))
        if x0 == x1 and y0 == y1:
            return pts
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


# ----------------------------------------------------------------------------- création


def new_world(scenario: dict, seed: int, world_id: int = 1, parent: dict | None = None) -> dict:
    sc = copy.deepcopy(scenario)
    s: dict = {
        "format": STATE_FORMAT,
        "world_id": world_id,
        "parent": parent,
        "seed": seed,
        "rng": Rng(seed ^ 0x5EED).state,
        "step": 0,
        "scenario": sc,
        "ended": False,
        "outcome": None,
        "end_reason": None,
        "wall": {"hits": {}, "open": []},
        "objects": {o["id"]: copy.deepcopy(o) for o in sc["objects"]},
        "items": {},
        "agents": {},
        "counters": {"item": 1, "child": 1, "proposal": 1, "book": 1, "plan": 1},
        "proposals": {},
        "gestations": [],
        "books": {},
        "arch_open": False,
        "control": {"known": False, "successes": 0, "last_day_ok": None},
        "milestones": {"first_contact": None, "breach": None, "first_transfer": None,
                       "births": 0, "arch_open": None, "controls_ok": 0},
        "forced_births": list(sc.get("forced_births", [])),
        "last_holders": {},
        "speech_log": [],
        "gate_open": False,
        "engine_version": ENGINE_VERSION,
    }
    for f in sc["founders"]:
        a = _new_agent(f["id"], f["name"], f["sex"], 1, [], None, f["pos"], f.get("traits", {}))
        a["home"] = f.get("home")
        a["side"] = f.get("side")
        a["facts"]["maison"] = f"Tu t'es réveillé·e dans ta maison ({f.get('home', '?')}) en {letter_cell(*f['pos']) if sc.get('coords') == 'lettres' else ','.join(map(str, f['pos']))}."
        s["agents"][a["id"]] = a
        for kind in f.get("inventory", []):
            _spawn_item(s, kind, holder=a["id"])
    for pos in sc.get("stones", []):
        _spawn_item(s, "stone", pos=pos)
    for b in sc.get("books", []):
        bid = f"L{s['counters']['book']}"
        s["counters"]["book"] += 1
        s["books"][bid] = {"id": bid, "box": b["box"], "title": b["title"], "text": b["text"],
                           "author": b["author"], "author_id": None, "step": -1, "date": "autrefois", "version": 1}
    eng = Engine(s)
    eng._update_plates(silent=True)
    for a in eng.residents():
        eng.update_knowledge(a)
    eng.events.clear()
    return s


def _new_agent(aid, name, sex, generation, parents, born_step, pos, traits) -> dict:
    return {
        "id": aid, "name": name, "sex": sex, "generation": generation,
        "parents": list(parents), "born_step": born_step,
        "alive": True, "left": False, "death_step": None, "death_cause": None,
        "pos": list(pos), "satiety": 100, "hydration": 100,
        "traits": dict(traits), "home": None, "side": None,
        "task": None, "queue": [], "plans": [], "guardian": None,
        "known_cells": {}, "known_objects": {}, "known_items": {}, "known_people": {},
        "visible_people": [], "facts": {}, "recent": [], "memos": [], "inbox": [],
        "wake": False, "thresholds": [], "inspections": {}, "last_error": None,
        "last_action": None, "shortage_step": -10_000, "acts": [],
        "stats": {"decisions": 0, "errors": 0},
        "voices": {}, "heard_wake": {}, "quiet_until": -1,
    }


def _spawn_item(s: dict, kind: str, holder: str | None = None, pos=None) -> str:
    n = s["counters"]["item"]
    s["counters"]["item"] += 1
    iid = f"{ITEM_LABEL.get(kind, kind)}_{n}" if kind in PORTION_KINDS else ITEM_LABEL.get(kind, kind)
    if iid in s["items"]:
        iid = f"{iid}_{n}"
    s["items"][iid] = {"id": iid, "kind": kind, "holder": holder, "pos": list(pos) if pos else None}
    return iid


# ----------------------------------------------------------------------------- moteur


class Engine:
    def __init__(self, state: dict):
        self.s = state
        self.sc = state["scenario"]
        self.events: list[dict] = []
        self._holders: dict[str, list[str]] = {}
        self._moved: set[str] = set()

    # --- temps -------------------------------------------------------------
    @property
    def step(self) -> int:
        return self.s["step"]

    def now(self) -> str:
        return clock.label(self.sc, self.step)

    def hhmm(self) -> str:
        return clock.hhmm(clock.minute_of_day(self.sc, self.step))

    def day(self) -> int:
        return clock.day(self.sc, self.step)

    def _minutes(self, name: str) -> int:
        return clock.parse_hhmm(self.sc[name])

    def cell_name(self, x, y=None) -> str:
        """Nom d'une case tel que les habitants le lisent (selon la règle « coords » du monde)."""
        if y is None:
            x, y = x
        return letter_cell(x, y) if self.rule("coords") == "lettres" else f"{x},{y}"

    def rule(self, name: str):
        """Règle optionnelle du scénario ; un monde créé avant son apparition garde la valeur de référence."""
        return self.sc.get(name, DEFAULT_SCENARIO.get(name))

    def plates_mode(self) -> bool:
        return self.rule("arch_mode") == "plates"

    def depletion(self, a: dict, gauge: str, from_step: int | None = None):
        """Projection sans apport : (minute absolue où la jauge atteint 0, minutes restantes depuis le début
        du pas `from_step`). Même calendrier que _end_of_step_needs. None si la jauge ne baisse pas."""
        loss = self.sc["satiety_loss" if gauge == "satiety" else "hydration_loss"]
        if loss <= 0:
            return None
        step = self.step if from_step is None else from_step
        mps, every = self.sc["minutes_per_step"], self.sc["decay_every_minutes"]
        first = -(-((step + 1) * mps) // every) * every          # prochaine baisse (minutes écoulées)
        k = max(1, -(-a[gauge] // loss))                          # nombre de baisses jusqu'à zéro
        zero_elapsed = first + (k - 1) * every
        return self.sc["start_minute"] + zero_elapsed, zero_elapsed - step * mps

    def depletion_text(self, a: dict, gauge: str, from_step: int | None = None) -> str:
        p = self.depletion(a, gauge, from_step)
        if not p:
            return "cette jauge ne baisse pas"
        zero_abs, left = p
        when = f"jour {zero_abs // clock.MIN_PER_DAY + 1} {clock.hhmm(zero_abs)}"
        return f"sans {GAUGES[gauge][1]}, zéro vers {when} (dans {clock.duration(left)})"

    def depletion_text_at(self, a: dict, gauge: str) -> str:
        """Projection vue depuis le pas suivant (messages écrits en fin de pas)."""
        return self.depletion_text(a, gauge, self.step + 1)

    # --- journal -----------------------------------------------------------
    def ev(self, etype: str, text: str, agent: str | None = None, **data):
        self.events.append({"step": self.step, "day": self.day(), "time": self.hhmm(),
                            "type": etype, "agent": agent, "text": text, "data": data or None})

    def _act(self, a: dict, d: dict):
        parts = [d["action"]] + [f"{k}={d[k]}" for k in ("target", "item", "direction", "until") if d.get(k)]
        acts = a.setdefault("acts", [])
        n = a["stats"].get("acts", 0) + 1
        a["stats"]["acts"] = n
        acts.append({"id": n, "t": self.hhmm(), "txt": " ".join(parts), "res": None})
        del acts[:-6]

    def _said(self, a: dict, text: str):
        """Note dans la dernière action ce que l'habitant a réellement dit."""
        acts = a.get("acts") or []
        if acts:
            acts[-1]["say"] = text[:120]

    # --- mémoire de l'habitant ---------------------------------------------
    def remember(self, a: dict, line: str, act: int | None = None):
        """Carnet brut de la période ; condensé plus tard en souvenir.

        Chaque ligne porte son niveau : « Observé : » (fait vérifié par le moteur), « Entendu : » (parole
        d'autrui, ne change pas la carte), « J'ai dit : », « Je pense : » (interprétation) et « J'essaie : »
        (tentative ; son issue est ajoutée après exécution sous le même identifiant)."""
        log = a.setdefault("day_log", [])
        body = line.split("] ", 1)[-1]
        if log and act is None:
            last = log[-1]
            if last.get("act") is None and similar(last["text"], body, 0.8):
                last["n"] = last.get("n", 1) + 1
                return
        entry = {"t": self.hhmm(), "text": body[:240]}
        if act is not None:
            entry["act"] = act
        log.append(entry)
        del log[:-160]

    def convo_add(self, a: dict, who: str, label: str, text: str, line: str | None = None):
        c = a.setdefault("convo", [])
        c.append({"step": self.step, "t": self.hhmm(), "who": who, "label": label, "text": text,
                  "self": who == a["id"], "line": line})
        del c[:-20]

    def _result(self, a: dict, text: str):
        """Issue de la dernière action : « terminé », « refusé : … », « interrompu … » ou son résultat."""
        acts = a.get("acts") or []
        if acts and acts[-1]["res"] is None:
            acts[-1]["res"] = text[:160]
            for e in reversed(a.get("day_log") or []):
                if e.get("act") == acts[-1].get("id"):
                    if " → " not in e["text"]:
                        e["text"] = (e["text"] + " → " + text[:140])[:300]
                    break

    def tell(self, a: dict, text: str, wake: bool = False):
        a["inbox"].append(f"[{self.hhmm()}] {text}")
        if len(a["inbox"]) > 25:
            a["inbox"] = a["inbox"][-25:]
        if wake:
            a["wake"] = True

    def fact(self, a: dict, k: str, text: str):
        a["facts"][k] = text
        if len(a["facts"]) > 30:
            for old in list(a["facts"])[: len(a["facts"]) - 30]:
                del a["facts"][old]

    # --- population --------------------------------------------------------
    def agent(self, aid: str) -> dict | None:
        return self.s["agents"].get(aid)

    def residents(self) -> list[dict]:
        return [a for _, a in sorted(self.s["agents"].items()) if a["alive"] and not a["left"]]

    def age_minutes(self, a: dict) -> int:
        if a["born_step"] is None:
            return 10 ** 9
        return (self.step - a["born_step"]) * self.sc["minutes_per_step"]

    def stage(self, a: dict) -> str:
        days = self.age_minutes(a) / clock.MIN_PER_DAY
        if days < self.sc["child_autonomy_days"]:
            return "nourrisson"
        if days < self.sc["adult_days"]:
            return "enfant"
        return "adulte"

    def is_adult(self, a: dict) -> bool:
        return self.stage(a) == "adulte"

    def describe(self, a: dict) -> str:
        sex = "femme" if a["sex"] == "F" else "homme"
        st = self.stage(a)
        if st == "adulte":
            return f"{sex} adulte"
        noun = ("fille" if a["sex"] == "F" else "garçon")
        return f"{noun} ({'nourrisson' if st == 'nourrisson' else 'enfant'})"

    def ancestors(self, aid: str) -> set[str]:
        out, todo = set(), [aid]
        while todo:
            cur = todo.pop()
            if cur in out:
                continue
            out.add(cur)
            a = self.agent(cur)
            if a:
                todo.extend(a["parents"])
        return out

    # --- carte -------------------------------------------------------------
    def in_bounds(self, x, y) -> bool:
        return 0 <= x < self.sc["width"] and 0 <= y < self.sc["height"]

    def is_wall(self, x, y) -> bool:
        carte = self.sc.get("carte")
        if carte:
            return 0 <= y < len(carte) and 0 <= x < len(carte[y]) and carte[y][x] in "#A"
        return x == self.sc["wall_x"]

    def is_arch(self, x, y) -> bool:
        arch = self.sc.get("arch")
        return arch is not None and [x, y] == list(arch)

    def is_open(self, x, y) -> bool:
        return key(x, y) in self.s["wall"]["open"]

    def gate_open(self) -> bool:
        """Mode « plates » : la grille de l'arche est levée (passage et vue entre les rives)."""
        return self.plates_mode() and bool(self.s.get("gate_open"))

    def opaque(self, x, y) -> bool:
        if self.is_arch(x, y) and self.gate_open():
            return False
        return self.is_wall(x, y) and not self.is_open(x, y)

    def blocking_at(self, x, y) -> bool:
        return any(o["kind"] in BLOCKING_KINDS and o["pos"] == [x, y] for o in self.s["objects"].values())

    def passable(self, x, y) -> bool:
        return self.in_bounds(x, y) and not self.opaque(x, y) and not self.blocking_at(x, y)

    def terrain(self, x, y) -> str:
        if self.is_arch(x, y):
            return "A"
        if self.is_wall(x, y):
            return "O" if self.is_open(x, y) else "#"
        return "."

    def objects_at(self, x, y) -> list[dict]:
        return [o for o in self.s["objects"].values() if o["pos"] == [x, y]]

    def ground_items(self, x, y) -> list[dict]:
        return [i for i in self.s["items"].values() if i["holder"] is None and i["pos"] == [x, y]]

    def held(self, aid: str, kind: str | None = None) -> list[dict]:
        return [i for i in self.s["items"].values()
                if i["holder"] == aid and (kind is None or i["kind"] == kind)]

    def portions(self, aid: str) -> int:
        return sum(1 for i in self.held(aid) if i["kind"] in PORTION_KINDS)

    def capacity(self, aid: str) -> int:
        bonus = self.sc["basket_bonus"] if self.held(aid, "basket") else 0
        return self.sc["carry_capacity"] + bonus

    # --- perception --------------------------------------------------------
    @staticmethod
    def within(p, q, radius: int) -> bool:
        """Distance en cercle (comme la vue) ; le son, lui, traverse le mur."""
        return (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 <= radius * radius

    def visible_cells(self, a: dict) -> set[tuple[int, int]]:
        ax, ay = a["pos"]
        r = self.sc["vision_radius"]
        out = set()
        for y in range(max(0, ay - r), min(self.sc["height"], ay + r + 1)):
            for x in range(max(0, ax - r), min(self.sc["width"], ax + r + 1)):
                if (x - ax) ** 2 + (y - ay) ** 2 > r * r:
                    continue
                line = bresenham(ax, ay, x, y)
                if all(not self.opaque(px, py) for px, py in line[1:-1]):
                    out.add((x, y))
        return out

    def update_knowledge(self, a: dict) -> list[str]:
        """Met à jour la carte mémorisée ; renvoie les personnes nouvellement visibles."""
        vis = self.visible_cells(a)
        for (x, y) in vis:
            a["known_cells"][key(x, y)] = self.terrain(x, y)
        for o in self.s["objects"].values():
            if tuple(o["pos"]) in vis:
                before = a["known_objects"].get(o["id"])
                info = {"pos": list(o["pos"]), "kind": o["kind"], "name": o["name"], "seen": self.step}
                for k in ("open", "pressed"):
                    if k in o:
                        info[k] = o[k]
                a["known_objects"][o["id"]] = info
                if before is None:
                    self.remember(a, f"Observé : {o['name']} en {self.cell_name(o['pos'])}"
                                     + (f" ({self.state_word(o)})" if self.state_word(o) else "") + ".")
                elif self.state_word(o) and self.state_word(o) != self.state_word(before):
                    self.remember(a, f"Observé : {o['name']} est maintenant {self.state_word(o)}.")
        for iid, info in list(a["known_items"].items()):
            if tuple(info["pos"]) in vis:
                del a["known_items"][iid]
        for i in self.s["items"].values():
            if i["holder"] is None and i["pos"] and tuple(i["pos"]) in vis:
                a["known_items"][i["id"]] = {"pos": list(i["pos"]), "kind": i["kind"]}
        seen_now = []
        for b in self.residents():
            if b["id"] != a["id"] and tuple(b["pos"]) in vis:
                seen_now.append(b["id"])
                a["known_people"][b["id"]] = {"name": b["name"], "pos": list(b["pos"]),
                                              "step": self.step, "desc": self.describe(b)}
        new = [p for p in seen_now if p not in a["visible_people"]]
        a["visible_people"] = seen_now
        return new

    # --- cibles ------------------------------------------------------------
    def find_object(self, text: str, known_by: dict | None = None) -> dict | None:
        # Le modèle recopie parfois la ligne VISIBLE telle quelle : « puits (puits) en E6 ».
        variants = target_variants(text)
        for n in variants:
            for o in self.s["objects"].values():
                if known_by is not None and o["id"] not in known_by["known_objects"]:
                    continue
                if n in (norm(o["id"]), norm(o["name"])):
                    return o
        return None

    def find_person(self, text: str, viewer: dict | None = None) -> dict | None:
        n = norm(text)
        for b in self.s["agents"].values():
            if n in (norm(b["id"]), norm(b["name"])):
                if viewer is not None and b["id"] != viewer["id"] and b["id"] not in viewer["known_people"]:
                    return None
                return b
        return None

    def item_kind(self, text: str) -> str | None:
        n = norm(text)
        for kind, aliases in ITEM_ALIASES.items():
            if n in aliases:
                return kind
        return None

    def find_held(self, a: dict, text: str) -> dict | None:
        if text in self.s["items"] and self.s["items"][text]["holder"] == a["id"]:
            return self.s["items"][text]
        kind = self.item_kind(text)
        lst = sorted(self.held(a["id"], kind), key=lambda i: i["id"]) if kind else []
        return lst[0] if lst else None

    # --- déplacements ------------------------------------------------------
    def state_word(self, o: dict) -> str:
        """État perceptible d'un objet (ou de sa dernière observation mémorisée)."""
        k = o.get("kind")
        if k == "plate" and "pressed" in o:
            return "enfoncée" if o["pressed"] else "au niveau du sol"
        if k in ("well", "garden") and "open" in o:
            return "ouvert" if o["open"] else ("fermé par un couvercle" if k == "well" else "fermé par une grille")
        if k == "arch" and "open" in o:
            return "grille levée" if o["open"] else "fermée par une grille"
        return ""

    def known_passable(self, a: dict, x: int, y: int) -> bool:
        ch = a["known_cells"].get(key(x, y))
        if ch == "A":
            return any(o["kind"] == "arch" and o["pos"] == [x, y] and o.get("open")
                       for o in a["known_objects"].values())
        if ch not in (".", "O"):
            return False
        return not any(o["kind"] in BLOCKING_KINDS and o["pos"] == [x, y] for o in a["known_objects"].values())

    def astar(self, a: dict, goals: set[tuple[int, int]], optimistic: bool = False) -> list[tuple[int, int]] | None:
        """Plus court chemin par les cases connues et praticables. optimistic=True : les cases jamais vues
        sont tentées aussi (plus chères), comme on s'aventure vers l'inconnu ; un obstacle découvert en route
        fait recalculer un détour."""
        start = tuple(a["pos"])
        if start in goals:
            return []
        goals = {g for g in goals if self.known_passable(a, *g)}
        if not goals:
            return None

        def h(c):
            return min(manhattan(c, g) for g in goals)

        openq = [(h(start), 0, start)]
        came: dict = {start: None}
        cost = {start: 0}
        while openq:
            _, g, cur = heapq.heappop(openq)
            if cur in goals:
                path = []
                while cur != start:
                    path.append(cur)
                    cur = came[cur]
                return list(reversed(path))
            if g > cost.get(cur, 10 ** 9):
                continue
            for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
                nb = (cur[0] + dx, cur[1] + dy)
                step = 1
                if not self.known_passable(a, *nb):
                    if not (optimistic and self.in_bounds(*nb) and key(*nb) not in a["known_cells"]):
                        continue
                    step = 2
                ng = g + step
                if ng < cost.get(nb, 10 ** 9):
                    cost[nb] = ng
                    came[nb] = cur
                    heapq.heappush(openq, (ng + h(nb), ng, nb))
        return None

    def adjacent_cells(self, pos) -> set[tuple[int, int]]:
        x, y = pos
        return {(x + dx, y + dy) for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0))}

    def frontier_goal(self, a: dict, direction: str):
        dx, dy = DIRECTIONS[direction]
        ax, ay = a["pos"]
        best = []
        for k, ch in a["known_cells"].items():
            x, y = map(int, k.split(","))
            if not self.known_passable(a, x, y):
                continue
            proj = (x - ax) * dx + (y - ay) * dy
            if proj <= 0:
                continue
            unknown_nb = any(self.in_bounds(*nb) and key(*nb) not in a["known_cells"]
                             for nb in self.adjacent_cells((x, y)))
            best.append((0 if unknown_nb else 1, -proj if not unknown_nb else manhattan((x, y), (ax, ay)), (x, y)))
        if not best:
            return None
        best.sort()
        # Frontières inexplorées d'abord (les plus proches), sinon le point le plus avancé.
        for _, _, cell in best[:12]:
            path = self.astar(a, {cell})
            if path:
                return cell, path
        return None

    # --- phase 1 -----------------------------------------------------------
    def begin_step(self) -> list[str]:
        """Publie l'horloge et renvoie les agents qui doivent décider à ce pas."""
        self.events = []
        if self.s["ended"]:
            return []
        mod = clock.minute_of_day(self.sc, self.step)
        if self.step == 0:
            self.ev("monde", f"La partie n°{self.s['world_id']} commence (graine {self.s['seed']}).")
        self._births()
        self._ages()
        if self.rule("daily_control") and mod == self._minutes("alarm_time"):
            self._alarm()
        self._start_plans(mod)
        # Tour de parole : positions de départ du pas et décisions déjà appliquées (voir apply_early).
        self._turn_pos = {a["id"]: tuple(a["pos"]) for a in self.residents()}
        self._early = set()
        pending = []
        for a in self.residents():
            if self.stage(a) == "nourrisson":
                continue
            if a["task"] is None and a["queue"]:
                self._next_queued(a)
            if a["wake"] or (a["task"] is None and not a["queue"]):
                pending.append(a["id"])
        return pending

    def _births(self):
        due = [g for g in self.s["gestations"] if g["due"] == self.step]
        for g in due:
            self.s["gestations"].remove(g)
            mother, father = self.agent(g["mother"]), self.agent(g["father"])
            carriers = [p for p in (mother, father) if p and p["alive"] and not p["left"]]
            if not carriers:
                self.ev("naissance", "Une naissance attendue n'a pas lieu : aucun parent présent.")
                continue
            rng = Rng(self.s["rng"])
            if self.s["forced_births"]:
                sex = self.s["forced_births"].pop(0)
            else:
                sex = "F" if rng.random() < 0.5 else "M"
            used = {a["name"] for a in self.s["agents"].values()}
            pool = [n for n in self.sc["names_f" if sex == "F" else "names_m"] if n not in used]
            n = self.s["counters"]["child"]
            self.s["counters"]["child"] += 1
            name = rng.choice(pool) if pool else f"{'Fille' if sex == 'F' else 'Fils'} {n}"
            traits = {}
            for t in set(mother["traits"]) | set(father["traits"]):
                base = (mother["traits"].get(t, 0.5) + father["traits"].get(t, 0.5)) / 2
                traits[t] = round(min(1.0, max(0.0, base + rng.uniform(-0.15, 0.15))), 2)
            self.s["rng"] = rng.state
            guardian = carriers[0]
            child = _new_agent(f"E{n}", name, sex, 1 + max(mother["generation"], father["generation"]),
                               [mother["id"], father["id"]], self.step, guardian["pos"], traits)
            child["guardian"] = guardian["id"]
            child["home"] = guardian.get("home")
            self.s["agents"][child["id"]] = child
            self.s["milestones"]["births"] += 1
            word = "une fille" if sex == "F" else "un garçon"
            self.ev("naissance", f"Naissance de {name} ({word}), enfant de {mother['name']} et {father['name']}.",
                    child["id"], parents=[mother["id"], father["id"]], sex=sex)
            for p in carriers:
                self.tell(p, f"Naissance : {name}, {word}, votre enfant. Il/elle te suit et puise dans "
                             f"les portions de son accompagnant quand il/elle a faim ou soif.", wake=True)
                self.fact(p, f"enfant_{child['id']}", f"{name} ({word}) est ton enfant, né·e {self.now()}.")
            self.update_knowledge(child)
            if len(self.residents()) > self.sc.get("population_budget", 12):
                self.ev("systeme", "Population au-delà du budget matériel conseillé : la simulation ralentit "
                                   "(chaque habitant ajoute des appels au modèle).")

    def _ages(self):
        mps = self.sc["minutes_per_step"]
        for a in self.residents():
            if a["born_step"] is None:
                continue
            age = (self.step - a["born_step"]) * mps
            if age == self.sc["child_autonomy_days"] * clock.MIN_PER_DAY:
                a["guardian"] = None
                self.ev("age", f"{a['name']} peut désormais explorer, parler, lire et se nourrir seul·e.", a["id"])
                self.tell(a, "Tu grandis : tu peux maintenant te déplacer, parler et te nourrir toi-même.", wake=True)
            elif age == self.sc["adult_days"] * clock.MIN_PER_DAY:
                self.ev("age", f"{a['name']} est désormais adulte.", a["id"])
                self.tell(a, "Tu es désormais adulte et autonome.", wake=True)

    def _alarm(self):
        ctrl = self.sc["control_time"].replace(":", " h ")
        end = self.sc["control_end"].replace(":", " h ")
        text = (f"ALARME : les deux boutons doivent être maintenus ensemble de {ctrl} à {end}, "
                f"sinon le monde disparaît avec tous ses habitants.")
        self.ev("alarme", text)
        self.s["control"]["known"] = True
        for a in self.residents():
            if self.stage(a) == "nourrisson":
                continue
            self.fact(a, "controle", "Chaque jour, les deux boutons (ouest et est) doivent être maintenus "
                                     f"ensemble pendant le pas de {self.sc['control_time']} "
                                     f"(jusqu'à {self.sc['control_end']}), sinon le monde disparaît.")
            covered = self._routine_covers_control(a)
            if a["task"] and a["task"]["kind"] == "wait":
                a["task"] = None
                self.tell(a, text + " (ton attente est interrompue)", wake=True)
            else:
                self.tell(a, text + (" Ta routine prévue est conservée." if covered else ""), wake=not covered)

    def _routine_covers_control(self, a: dict) -> bool:
        def has_button_hold(steps):
            return any(st["action"] == "HOLD" and (self.find_object(st.get("target", "")) or {}).get("kind") == "button"
                       for st in steps)
        if a["queue"] and has_button_hold(a["queue"]):
            return True
        if a["task"] and a["task"]["kind"] == "hold" and self.s["objects"][a["task"]["device"]]["kind"] == "button":
            return True
        ctrl = self._minutes("control_time")
        mod = clock.minute_of_day(self.sc, self.step)
        for p in a["plans"]:
            start = clock.parse_hhmm(p["start"]) if p.get("start") else None
            if start is not None and mod <= start < ctrl and has_button_hold(p["steps"]):
                return True
        return False

    def _start_plans(self, mod: int):
        today = self.day()
        for a in self.residents():
            if self.stage(a) == "nourrisson":
                continue
            for p in list(a["plans"]):
                start = clock.parse_hhmm(p["start"]) if p.get("start") else None
                if start != mod or p.get("last_day") == today:
                    continue
                p["last_day"] = today
                if a["queue"]:
                    self.tell(a, f"Conflit : la routine {p['id']} devait démarrer mais une autre suite "
                                 f"d'actions est en cours ; elle est ignorée aujourd'hui.", wake=True)
                    continue
                if a["task"]:
                    self.tell(a, f"Ta routine {p['id']} démarre : la tâche en cours est interrompue.")
                a["task"] = None
                a["queue"] = copy.deepcopy(p["steps"])
                self.ev("routine", f"{a['name']} démarre sa routine {p['id']}.", a["id"])
                if not p.get("daily"):
                    a["plans"].remove(p)

    def _next_queued(self, a: dict):
        d = a["queue"].pop(0)
        self._act(a, d)
        err = self.start_action(a, d, strict=False)
        if err:
            self.tell(a, f"Routine interrompue : {d['action']} impossible ({err}).", wake=True)
            self.ev("refus", f"{a['name']} : routine interrompue, {d['action']} impossible ({err}).", a["id"])
            a["queue"] = []

    # --- phase 3 : décisions ----------------------------------------------
    def apply_decision(self, a: dict, d: dict | None, error: str | None = None):
        a["stats"]["decisions"] += 1
        prev_arrived = a.pop("last_arrived", None)   # seulement d'une décision à la suivante
        a["wake"] = False
        speech = {c.get("line") for c in a.get("convo") or []}
        results = {x["res"] for x in a.get("acts") or [] if x.get("res")}
        for line in a["inbox"]:
            body = line.split("] ", 1)[-1]
            if line not in speech and body not in results:
                self.remember(a, "Perçu : " + body)
        a["recent"].extend(a["inbox"])
        a["recent"] = a["recent"][-14:]
        a["inbox"] = []
        if error or d is None:
            a["stats"]["errors"] += 1
            a["last_error"] = error or "aucune décision"
            self.tell(a, f"Ta dernière réponse était inutilisable ({a['last_error']}). Tu attends un instant.")
            self.ev("erreur", f"{a['name']} : réponse inutilisable ({a['last_error']}).", a["id"])
            a["task"] = {"kind": "wait", "until": self.step + 1, "label": "attente (erreur)"}
            return None
        a["last_action"] = d
        busy = bool(a["task"] or a["queue"])
        keeps = d["action"] == "CONTINUE" or (d["action"] == "TALK" and busy)
        if not keeps and a["task"] and a["task"]["kind"] != "wait":
            self._result(a, "interrompu (nouvelle décision)")
        if not keeps:
            # CONTINUE et une parole pendant une tâche ne créent pas de nouvelle tentative :
            # l'issue de la tâche en cours reste attachée à sa propre action.
            self._act(a, d)
        if d.get("pensee"):
            a["last_thought"] = d["pensee"]
            a["last_thought_step"] = self.s["step"]
            self.ev("pensee", f"{a['name']} pense : « {d['pensee']} »", a["id"])
            self.remember(a, f"Je pense : {d['pensee']}")
        if d.get("memo"):
            a["memos"].append(f"[{self.now()}] {d['memo']}")
            a["memos"] = a["memos"][-8:]
        if d["action"] not in ("TALK", "CONTINUE", "WAIT"):
            self.remember(a, "J'essaie : " + a["acts"][-1]["txt"], act=a["acts"][-1]["id"])
        say = self._check_repeat(a, d.get("say"))
        if keeps:
            # Parler ne coûte rien : une tâche en cours (maintien, trajet, routine) est conservée.
            if a["task"] is None and not a["queue"]:
                a["task"] = {"kind": "wait", "until": self.step + 1, "label": "attente"}
            return say
        if a["queue"]:
            self.tell(a, "Ta suite d'actions en cours est abandonnée.")
            a["queue"] = []
        if d["action"] == "TALK":
            a["task"] = {"kind": "once", "d": d}
            return say
        err = self.start_action(a, d)
        if isinstance(err, Arrived):
            a["last_error"] = None
            same = prev_arrived and prev_arrived[0] == str(err)
            n = prev_arrived[1] + 1 if same else 1
            a["last_arrived"] = (str(err), n)
            msg = str(err) + (f" ({n}e fois de suite)" if n >= 2 else "")
            self.tell(a, msg)
            self._result(a, msg)
            a["task"] = {"kind": "wait", "until": self.step + 1, "label": "attente"}
            return say
        if err:
            a["last_error"] = err
            self.tell(a, f"Action refusée — {d['action']} : {err}")
            self._result(a, f"refusé : {err}")
            self.ev("refus", f"{a['name']} : {d['action']} refusé ({err}).", a["id"], decision=d)
            a["task"] = {"kind": "wait", "until": self.step + 1, "label": "attente"}
        else:
            a["last_error"] = None
        return say

    def _check_repeat(self, a: dict, say: str | None) -> str | None:
        """La parole est toujours prononcée (un nouvel auditeur peut l'entendre). On signale seulement à
        l'habitant qu'il se répète sans réponse ; au bout de trois redites, TALK sort des suggestions
        pendant une heure (le compteur expire avec le temps, pas avec une parole acceptée)."""
        if not say:
            return None
        convo = a.get("convo") or []
        if self.sc.get("arch_mode") == "plates":
            heard = next((c for c in reversed(convo[-8:]) if not c["self"] and similar(say, c["text"])), None)
            if heard:
                # Un seul compteur, affiché dans CONVERSATION RÉCENTE, sans recopier la phrase une fois de plus :
                # chaque citation supplémentaire sous ses yeux nourrissait l'écho.
                note = a.get("copy_note") or {"n": 0, "since": self.hhmm()}
                note.update(n=note["n"] + 1, who=heard["who"], label=heard["label"])
                a["copy_note"] = note
                self.ev("recopie", f"{a['name']} reprend presque mot pour mot une phrase entendue.", a["id"], say=say)
            else:
                a.pop("copy_note", None)
        own = [c for c in convo if c["self"]]
        same = 0
        for c in reversed(own):
            if not similar(say, c["text"]):
                break
            same += 1
        last_self = max((c["step"] for c in own), default=-1)
        answered = any(not c["self"] and c["step"] >= last_self for c in convo) if own else False
        if same >= 2 and not answered:
            a["quiet_until"] = self.step + 12
            self.tell(a, f"Tu viens de dire presque la même phrase {same + 1} fois, sans réponse nouvelle depuis.")
            self.ev("repetition", f"{a['name']} répète la même phrase ({same + 1}e fois).", a["id"], say=say)
        return say

    def start_action(self, a: dict, d: dict, strict: bool = True) -> str | None:
        """Transforme une décision en tâche. Renvoie un message d'erreur ou None."""
        act = d["action"]
        if act in ("MOVE", "EXPLORE"):
            return self._start_move(a, d)
        if act == "HOLD":
            dev = self.find_object(d["target"], a)
            if not dev or dev["kind"] not in DEVICE_KINDS:
                return "on ne peut maintenir qu'un dispositif connu (bouton, dalle ou plaque)"
            if a["pos"] != dev["pos"]:
                return f"il faut se tenir sur {dev['name']} ({self.cell_name(dev['pos'])})"
            try:
                until = clock.parse_until(self.sc, self.step, d.get("until") or "+60", strict=strict)
            except ValueError as e:
                return str(e)
            a["task"] = {"kind": "hold", "device": dev["id"], "until": until,
                         "label": f"maintient {dev['name']} {self.until_label(until, d.get('until'), 60)}"}
            return None
        if act == "WAIT":
            try:
                until = clock.parse_until(self.sc, self.step, d.get("until") or "+30", strict=strict)
            except ValueError as e:
                return str(e)
            a["task"] = {"kind": "wait", "until": until,
                         "label": f"attend {self.until_label(until, d.get('until'), 30)}"}
            return None
        a["task"] = {"kind": "once", "d": d}
        return None

    def until_label(self, until: int, given, default_min: int) -> str:
        """Fin effectivement retenue, avec son jour (et la mention d'une durée par défaut)."""
        txt = f"jusqu'à {clock.label(self.sc, until)} (fin exclusive)"
        return txt + (f", durée par défaut {default_min} min car « until » absent" if not given else "")

    def precheck(self, a: dict, d: dict) -> str | None:
        """Erreurs de forme corrigeables sans consommer de pas (le contrôleur redemande aussitôt)."""
        if d["action"] in ("HOLD", "WAIT") and d.get("until"):
            try:
                clock.parse_until(self.sc, self.step, d["until"], strict=True)
            except ValueError as e:
                return f"échéance refusée : {e}"
        return None

    def _start_move(self, a: dict, d: dict) -> str | None:
        if d["action"] == "EXPLORE":
            res = self.frontier_goal(a, d["direction"])
            if not res:
                return f"aucun endroit accessible à explorer vers {SIDES.get(d['direction'], 'le ' + d['direction'])}"
            cell, path = res
            a["task"] = {"kind": "move", "path": [list(c) for c in path], "goals": [list(cell)],
                         "label": f"explore {towards(d['direction'])}"}
            return None
        target = d["target"]
        goals, label, blocked_cell, solid = None, target, None, False
        cell = parse_cell(target)
        if not cell and not self.find_object(target, a) and not self.find_person(target, a):
            m = re.search(r"\ben\s+([A-Za-z]\d{1,2})\b", str(target))     # « … en E6 » recopié de VISIBLE
            cell = parse_cell(m.group(1)) if m else None
        if cell:
            if not self.in_bounds(*cell):
                return "case hors du monde"
            if key(*cell) not in a["known_cells"]:
                return "case jamais vue (explore d'abord)"
            goals = {cell}
            label = f"case {self.cell_name(cell)}"
            if not self.known_passable(a, *cell):
                goals = self.adjacent_cells(cell)
                blocked_cell = cell
                # Une case désignée par ses coordonnées peut être celle d'un puits ou d'un potager connu.
                here = next((o for o in a["known_objects"].values() if tuple(o["pos"]) == tuple(cell)), None)
                if here:
                    solid, label = here["kind"] in BLOCKING_KINDS, f"{here['name']}"
        else:
            o = self.find_object(target, a)
            if o:
                if o["kind"] in BLOCKING_KINDS or not self.known_passable(a, *o["pos"]):
                    goals = self.adjacent_cells(o["pos"])
                    blocked_cell = tuple(o["pos"])
                    solid = o["kind"] in BLOCKING_KINDS
                else:
                    goals = {tuple(o["pos"])}
                label = o["name"]
            else:
                p = self.find_person(target, a)
                if p and p["id"] != a["id"]:
                    info = a["known_people"][p["id"]]
                    goals = {tuple(info["pos"])} | self.adjacent_cells(info["pos"])
                    label = f"{p['name']} (dernière position connue)"
        if goals is None:
            return f"destination inconnue : « {target} »"
        path = self.astar(a, goals)
        if path is None:
            path = self.astar(a, goals, optimistic=True)
        if path is None:
            return f"aucun chemin connu d'ici vers {label} (d'après les cases que tu as vues)"
        if not path:
            x, y = a["pos"]
            if self.plates_mode():
                # Déjà sur place : ce n'est pas une erreur, l'habitant est simplement arrivé.
                if blocked_cell and solid:
                    return Arrived(f"Tu y es déjà : tu te tiens en {self.cell_name(x, y)}, juste à côté de {label} "
                                   f"({self.cell_name(blocked_cell)}), et c'est d'ici qu'on s'en sert.")
                if not blocked_cell:
                    return Arrived(f"Tu es déjà en {self.cell_name(x, y)}, sur {label}.")
            at = ""
            if blocked_cell and label != f"case {self.cell_name(blocked_cell)}":
                at = f" ({self.cell_name(blocked_cell)})"
            if blocked_cell and solid:
                # Puits, potager… : on ne marche jamais dessus, on s'en sert depuis une case voisine.
                return (f"tu es en {self.cell_name(x, y)}, juste à côté de {label}{at} : "
                        f"tu es déjà assez près pour agir dessus d'ici ; on ne se tient pas sur sa case, "
                        f"donc aucun déplacement")
            if blocked_cell:
                return (f"tu es en {self.cell_name(x, y)}, juste à côté de {label}{at} ; "
                        f"sa case est bloquée : aucun déplacement")
            return f"tu es déjà en {self.cell_name(x, y)}, sur {label} : aucun déplacement"
        a["task"] = {"kind": "move", "path": [list(c) for c in path], "goals": [list(g) for g in goals],
                     "label": f"va vers {label}"}
        return None

    # --- phase 4 : exécution ----------------------------------------------
    def turn_order(self, pending: list[str]) -> list[str]:
        """Ordre dans lequel les habitants décident à ce pas. Avec le tour de parole, il alterne d'un pas à
        l'autre, pour que personne n'ait toujours le premier mot."""
        order = sorted(pending)
        if self.rule("speech_turns") and self.step % 2:
            order.reverse()
        return order

    def apply_early(self, aid: str, entry: dict) -> None:
        """Tour de parole : la décision de `aid` est appliquée tout de suite, et sa parole livrée, avant que
        l'habitant suivant décide. Il l'entend donc avant de choisir quoi répondre. Les déplacements et les
        actions du pas restent exécutés ensemble dans apply_step. Sans la règle : rien (tout se fait dans
        apply_step, comme avant)."""
        if not self.rule("speech_turns") or self.s["ended"]:
            return
        say = self._apply_entry(aid, entry)
        if say:
            self._deliver_speech([(aid, say)], self._turn_pos)
        self._early.add(aid)

    def _apply_entry(self, aid: str, entry: dict | None) -> str | None:
        a = self.agent(aid)
        if not a or not a["alive"] or a["left"]:
            return None
        entry = entry or {}
        d = entry.get("decision")
        err = entry.get("error")
        if d is not None and err is None:
            try:
                d = normalize(d)
            except DecisionError as e:
                d, err = None, str(e)
        return self.apply_decision(a, d, err)

    def apply_step(self, decisions: dict[str, dict]) -> list[dict]:
        """decisions : {agent_id: {"decision": dict} | {"error": str}}"""
        if self.s["ended"]:
            return self.events
        early = getattr(self, "_early", set())
        start_pos = getattr(self, "_turn_pos", None) or {a["id"]: tuple(a["pos"]) for a in self.residents()}
        speeches = []
        for aid in sorted(decisions):
            if aid in early:
                continue                       # déjà appliquée pendant le tour de parole
            say = self._apply_entry(aid, decisions[aid])
            if say:
                speeches.append((aid, say))
        self._deliver_speech(speeches, start_pos)
        self._early = set()

        order = [a["id"] for a in self.residents()]
        derived(self.s["seed"], self.step, 1).shuffle(order)
        self._holders = {}
        self._moved = set()
        for aid in order:
            a = self.agent(aid)
            if a and a["alive"] and not a["left"] and a["task"]:
                self._execute(a)
        for a in self.residents():
            if self.stage(a) == "nourrisson":
                g = self.agent(a["guardian"]) if a["guardian"] else None
                if g and g["alive"] and not g["left"]:
                    a["pos"] = list(g["pos"])
        # Charges évaluées après les mouvements et transferts du pas ; les collectes du pas suivant
        # voient le nouvel état (état commun figé pendant un pas).
        self._update_plates()
        self._perception_pass()
        self.s["last_holders"] = {k: list(v) for k, v in self._holders.items()}

        lost = self._check_control()
        if not lost:
            self._check_arch()
        self._end_of_step_needs()
        self._expire_proposals()
        self._evaluate(lost)
        self.s["step"] += 1
        return self.events

    def _deliver_speech(self, speeches, start_pos):
        """Émission (une fois, journalisée), réception (toute personne à portée), réveil (filtré).

        Le texte est toujours livré et consultable ; seul le réveil est limité : une redite de la même
        voix ne réveille pas, et une même voix ne réveille un auditeur qu'une fois par
        `speech_wake_gap_steps` pas."""
        radius = self.sc["hearing_radius"]
        gap = self.rule("speech_wake_gap_steps")
        for aid, text in speeches:
            spk = self.agent(aid)
            self.ev("parole", f"{spk['name']} : « {text} »", aid, say=text)
            self.s["speech_log"].append({"step": self.step, "agent": aid, "text": text})
            self._said(spk, text)
            self.convo_add(spk, aid, "Toi", text)
            self.remember(spk, f"J'ai dit : « {text} »")
            for b in self.residents():
                if b["id"] == aid or self.stage(b) == "nourrisson":
                    continue
                if not self.within(start_pos.get(b["id"], tuple(b["pos"])), start_pos[aid], radius):
                    continue
                again = any(similar(text, c["text"]) for c in (b.get("convo") or [])[-6:]
                            if c["who"] == aid)
                woke = b.setdefault("heard_wake", {})
                wake = not again and self.step - woke.get(aid, -10 ** 6) >= gap
                if wake:
                    woke[aid] = self.step
                d_word = direction_word(start_pos[b["id"]], start_pos[aid])
                if aid in b["known_people"]:
                    where = "tout près" if aid in b["visible_people"] else f"{from_dir(d_word)}, sans être visible"
                    line = f"{spk['name']} dit ({where}) : « {text} »"
                    label = spk["name"] if aid in b["visible_people"] else f"{spk['name']} ({from_dir(d_word)})"
                else:
                    # Jamais le vrai nom d'une voix jamais vue : un alias stable propre à l'auditeur.
                    voices = b.setdefault("voices", {})
                    alias = voices.setdefault(aid, f"voix {len(voices) + 1}")
                    # Le nom qu'elle se donne est rapporté comme une affirmation, pas comme un fait.
                    claims = b.setdefault("voice_claims", {})
                    if claimed_name(text):
                        claims[aid] = claimed_name(text)
                    who = f"{alias}, qui se présente comme {claims[aid]}" if claims.get(aid) else alias
                    line = f"Une voix inconnue ({who}), quelque part {towards(d_word)}, dit : « {text} »"
                    label = (f"{alias} (se présente comme {claims[aid]}), inconnue ({towards(d_word)})"
                             if claims.get(aid) else f"{alias}, inconnue ({towards(d_word)})")
                self.tell(b, line, wake=wake)
                self.remember(b, f"Entendu : {line}")
                self.convo_add(b, aid, label, text, f"[{self.hhmm()}] {line}")
                self._first_contact(f"{b['name']} entend {spk['name']} pour la première fois.", aid, b["id"])
        self.s["speech_log"] = self.s["speech_log"][-30:]

    def _first_contact(self, text, a1, a2):
        if self.s["milestones"]["first_contact"] is None:
            p1, p2 = self.agent(a1), self.agent(a2)
            if p1["born_step"] is None and p2["born_step"] is None:
                self.s["milestones"]["first_contact"] = self.step
                self.ev("jalon", f"Premier contact : {text}")

    def _perception_pass(self):
        for a in self.residents():
            new = self.update_knowledge(a)
            for pid in new:
                p = self.agent(pid)
                if self.stage(a) != "nourrisson":
                    self.tell(a, f"Tu aperçois {p['name']} ({self.describe(p)}) en {self.cell_name(p['pos'])}.",
                              wake=True)
                self._first_contact(f"{a['name']} aperçoit {p['name']}.", a["id"], pid)

    # --- plaques, pierres, grille ------------------------------------------
    def plate_loaded(self, o: dict) -> bool:
        if any(i["kind"] == "stone" for i in self.ground_items(*o["pos"])):
            return True
        if self.rule("plates_weight_people"):
            return any(p["pos"] == o["pos"] and self.stage(p) != "nourrisson" for p in self.residents())
        return False

    def _update_plates(self, silent: bool = False):
        """Évalue les charges et applique les effets. Seuls les changements perceptibles sont décrits
        (à qui voit la plaque ou ce qu'elle commande), sans jamais nommer le lien entre les deux."""
        plates = {oid: o for oid, o in self.s["objects"].items() if o["kind"] == "plate"}
        if not plates:
            return
        changes: list[tuple[dict, str]] = []
        for o in plates.values():
            now = self.plate_loaded(o)
            if o.get("pressed") != now:
                if "pressed" in o:
                    changes.append((o, f"{o['name'].capitalize()} " + ("s'enfonce." if now else "remonte.")))
                o["pressed"] = now
        for o in self.s["objects"].values():
            if o.get("plate"):
                now = bool(plates.get(o["plate"], {}).get("pressed"))
                if o.get("open") != now:
                    if "open" in o:
                        word = ("Le couvercle du puits glisse et s'ouvre." if now else
                                "Un couvercle de pierre se referme sur le puits.") if o["kind"] == "well" else \
                               ("La grille du potager se relève." if now else "Une grille de fer retombe sur le potager.")
                        changes.append((o, word))
                    o["open"] = now
            elif o["kind"] == "arch" and o.get("plates"):
                now = all(plates.get(p, {}).get("pressed") for p in o["plates"])
                under = [p for p in self.residents() if p["pos"] == o["pos"]]
                if not now and o.get("open") and under:
                    if not silent:
                        for p in under:
                            self.tell(p, "La grille de l'arche descend, bute sur toi et reste levée.", wake=True)
                    now = True
                if o.get("open") != now:
                    if "open" in o:
                        changes.append((o, "La grille de l'arche se lève." if now else "La grille de l'arche redescend."))
                        self.ev("arche", "La grille de l'arche se lève." if now else "La grille de l'arche redescend.")
                        if now and self.s["milestones"].get("gate_open") is None:
                            self.s["milestones"]["gate_open"] = self.step
                            self.ev("jalon", "Première ouverture de la grille de l'arche.")
                    o["open"] = now
                    self.s["gate_open"] = now
        if silent or not changes:
            return
        clicks = self.plates_mode()
        if clicks:
            # Une plaque fait « clic » ; une plaque de l'arche fait aussi tressaillir la grille, sans l'ouvrir.
            arch = next((o for o in self.s["objects"].values() if o["kind"] == "arch" and o.get("plates")), None)
            opened = any(o["kind"] == "arch" for o, _ in changes)
            for o, _ in list(changes):
                if o["kind"] == "plate" and arch and o["id"] in arch["plates"] and not opened and not arch.get("open"):
                    txt = ("Un clic résonne dans l'arche : sa grille tressaute, mais reste baissée." if o["pressed"]
                           else "Un clic sourd résonne dans l'arche.")
                    changes.append(({"kind": "arch_click", "pos": arch["pos"], "id": arch["id"]}, txt))
        for b in self.residents():
            if self.stage(b) == "nourrisson":
                continue
            vis = self.visible_cells(b)
            seen = []
            for o, txt in changes:
                if clicks and o["kind"] == "plate":
                    word = "s'enfonce" if o["pressed"] else "remonte"
                    if b["pos"] == o["pos"]:
                        seen.append(f"Sous tes pieds, {o['name']} {word} avec un clic.")
                    elif tuple(o["pos"]) in vis:
                        seen.append(f"{o['name'].capitalize()} {word} avec un clic.")
                    elif self.within(b["pos"], o["pos"], self.rule("click_radius")):
                        seen.append(f"Tu entends un clic, {towards(direction_word(b['pos'], o['pos']))}.")
                elif o["kind"] == "arch_click":
                    if tuple(o["pos"]) in vis:
                        seen.append(txt)
                    elif self.within(b["pos"], o["pos"], self.sc["hearing_radius"]):
                        seen.append(f"Tu entends un cliquetis de fer, {towards(direction_word(b['pos'], o['pos']))}.")
                elif tuple(o["pos"]) in vis:
                    seen.append(txt)
            if seen:
                self.tell(b, " ".join(seen), wake=True)
            arch_heard = [o for o, _ in changes if o["kind"] == "arch" and tuple(o["pos"]) not in vis
                          and self.within(b["pos"], o["pos"], self.sc["hearing_radius"] + 2)]
            if arch_heard:
                self.tell(b, f"Tu entends un long grincement de fer, "
                             f"{towards(direction_word(b['pos'], arch_heard[0]['pos']))}.", wake=True)
        for o, txt in changes:
            if o["kind"] != "arch":
                self.ev("mecanisme", txt, None, object=o["id"])

    def _done(self, a: dict, text: str | None = None):
        a["task"] = None
        if text:
            self._result(a, text)
            self.tell(a, text)

    def _execute(self, a: dict):
        t = a["task"]
        kind = t["kind"]
        if kind == "move":
            if not t["path"]:
                return self._done(a, "Tu es arrivé·e.")
            nx, ny = t["path"][0]
            if not self.passable(nx, ny):
                a["known_cells"][key(nx, ny)] = self.terrain(nx, ny)
                goals = {tuple(g) for g in t["goals"]}
                new = self.astar(a, goals)
                if new is None:
                    new = self.astar(a, goals, optimistic=True)
                if new:
                    # Contournement : on poursuit le trajet par un détour, sans tout redécider.
                    t["path"] = [list(c) for c in new]
                    self.tell(a, f"Obstacle en {self.cell_name(nx, ny)} : tu le contournes par un autre chemin.")
                else:
                    self._done(a, f"Obstacle en {self.cell_name(nx, ny)} : aucun détour possible, trajet arrêté.")
                    a["wake"] = True
                return
            slow = self.rule("stone_steps_per_cell") if self.held(a["id"], "stone") else 1
            if slow > 1:
                t["effort"] = t.get("effort", 0) + 1
                if t["effort"] < slow:
                    return  # la pierre roule lentement : on progresse d'une case tous les `slow` pas
                t["effort"] = 0
            a["pos"] = [nx, ny]
            self._moved.add(a["id"])
            t["path"].pop(0)
            if not t["path"]:
                where = ", ".join(o["name"] for o in self.objects_at(nx, ny))
                self._done(a, f"Arrivé·e en {self.cell_name(nx, ny)}" + (f" ({where})." if where else "."))
        elif kind == "hold":
            dev = self.s["objects"][t["device"]]
            if a["pos"] != dev["pos"] or a["id"] in self._moved:
                return self._done(a, f"Tu n'es plus sur {dev['name']} : maintien interrompu.")
            self._holders.setdefault(dev["id"], []).append(a["id"])
            if self.step + 1 >= t["until"]:
                self._done(a, f"Fin du maintien de {dev['name']}.")
        elif kind == "wait":
            if self.step + 1 >= t["until"]:
                self._result(a, "terminé")
                self._done(a)
        elif kind == "once":
            d = t["d"]
            a["task"] = None
            try:
                msg = getattr(self, "_do_" + d["action"].lower())(a, d)
            except _Refused as e:
                a["last_error"] = str(e)
                self.tell(a, f"Action refusée — {d['action']} : {e}")
                self._result(a, f"refusé : {e}")
                self.ev("refus", f"{a['name']} : {d['action']} refusé ({e}).", a["id"], decision=d)
                return
            self._result(a, msg or "fait")
            if msg:
                self.tell(a, msg)
            elif d["action"] == "TALK":
                a["task"] = {"kind": "wait", "until": self.step + 3, "label": "écoute la réponse"}

    # --- actions ponctuelles ----------------------------------------------
    def _near_object(self, a: dict, target: str, max_dist: int = 1, metric=chebyshev) -> dict:
        o = self.find_object(target, a)
        if not o:
            raise _Refused(f"objet inconnu : « {target} »")
        if metric(a["pos"], o["pos"]) > max_dist:
            raise _Refused(f"{o['name']} est trop loin (il faut être à côté)")
        return o

    def _do_talk(self, a, d):
        # Aucun verdict omniscient sur la présence d'auditeurs : seule l'absence de réponse s'observe.
        return None

    def _do_inspect(self, a, d):
        target = d["target"]
        cell = parse_cell(target)
        if cell:
            if chebyshev(a["pos"], cell) > 1:
                raise _Refused("case trop éloignée (il faut être à côté)")
            objs = self.objects_at(*cell)
            if objs:
                return self._inspect_full(a, objs[0])
            return self._inspect_cell(a, cell)
        o = self.find_object(target, a)
        if o:
            if chebyshev(a["pos"], o["pos"]) > 1:
                raise _Refused(f"{o['name']} est trop loin pour l'examiner")
            return self._inspect_full(a, o)
        p = self.find_person(target, a)
        if p and p["id"] != a["id"]:
            if p["id"] not in a["visible_people"] or chebyshev(a["pos"], p["pos"]) > 2:
                raise _Refused(f"{p['name']} n'est pas assez proche")
            tools = [ITEM_LABEL[i["kind"]] for i in self.held(p["id"]) if i["kind"] not in PORTION_KINDS]
            return (f"{p['name']} : {self.describe(p)}" + (f", porte : {', '.join(tools)}." if tools else ".")
                    + (" Semble affaibli·e." if min(p["satiety"], p["hydration"]) < 30 else ""))
        i = self.find_held(a, target) or self._ground_near(a, target)
        if i:
            return {"pickaxe": "Une pioche solide au manche usé, au fer lourd.",
                    "basket": "Un panier tressé : il permet de porter davantage de portions.",
                    "water": "Une portion d'eau fraîche.",
                    "food": "Une portion de légumes du potager.",
                    "stone": STONE_TEXT}[i["kind"]]
        raise _Refused(f"rien à examiner sous le nom « {target} »")

    def _ground_near(self, a: dict, text: str, kind: str | None = None) -> dict | None:
        """Objet au sol sur sa case ou une case orthogonalement voisine (le plus proche d'abord)."""
        kind = kind or self.item_kind(text)
        cand = [i for i in self.s["items"].values() if i["holder"] is None and i["pos"]
                and manhattan(a["pos"], i["pos"]) <= 1 and (i["id"] == text or (kind and i["kind"] == kind))]
        cand.sort(key=lambda i: (manhattan(a["pos"], i["pos"]), i["id"]))
        return cand[0] if cand else None

    def _inspect_full(self, a, o):
        txt = self._inspect_object(a, o)
        stones = [i for i in self.ground_items(*o["pos"]) if i["kind"] == "stone"]
        return txt + (" Une grosse pierre ronde repose dessus." if stones else "")

    def _inspect_cell(self, a, cell):
        x, y = cell
        if self.is_wall(x, y):
            if self.is_arch(x, y):
                return self._inspect_object(a, next(o for o in self.s["objects"].values() if o["kind"] == "arch"))
            if self.is_open(x, y):
                return f"Un passage ouvert dans le mur en {self.cell_name(x, y)}."
            hits = self.s["wall"]["hits"].get(key(x, y), 0)
            return [f"Un mur de pierre haut et épais ({self.cell_name(x, y)}).",
                    f"Le mur ({self.cell_name(x, y)}) porte une fissure fine.",
                    f"Le mur ({self.cell_name(x, y)}) est profondément fissuré.",
                    f"La pierre ({self.cell_name(x, y)}) est fendue de part en part, elle paraît fragile."][min(hits, 3)]
        items = self.ground_items(x, y)
        if items:
            txt = f"Au sol en {self.cell_name(x, y)} : " + ", ".join(ITEM_LABEL[i["kind"]] for i in items) + "."
            return txt + (" " + STONE_TEXT if any(i["kind"] == "stone" for i in items) else "")
        return f"De l'herbe en {self.cell_name(x, y)}, rien de particulier."

    def _inspect_object(self, a, o):
        k = o["kind"]
        n = a["inspections"].get(o["id"], 0) + 1
        a["inspections"][o["id"]] = n
        if k == "button":
            self.fact(a, "bouton", "Les boutons servent au contrôle quotidien : ils doivent être maintenus "
                                   f"ensemble pendant le pas de {self.sc['control_time']}.")
            return (f"{o['name'].capitalize()} : une large pierre ronde au sol. Gravé : « Contrôle quotidien. "
                    f"Maintenir ce bouton et l'autre bouton ensemble pendant le pas de {self.sc['control_time']} "
                    f"(jusqu'à {self.sc['control_end']}). Sinon, le monde disparaît. »")
        if k == "slab":
            total = sum(v for kk, v in a["inspections"].items() if kk.startswith("dalle"))
            if total <= 1:
                self.fact(a, "dalles", "Inscription des dalles : « Quatre vies. Deux générations. Une seule liberté. » "
                                       "Symboles : femme, homme, petite fille, petit garçon.")
                return ("Une dalle gravée. Inscription : « Quatre vies. Deux générations. Une seule liberté. » "
                        "Quatre symboles : une femme, un homme, une petite fille, un petit garçon.")
            rule = ("Pour ouvrir l'arche : quatre adultes vivants et distincts maintiennent ensemble les quatre "
                    "dalles pendant un même pas. Ils appartiennent à deux générations ; chaque génération est "
                    "représentée par une femme et un homme. Les dalles sont interchangeables.")
            self.fact(a, "dalles", "Règle de l'arche : " + rule)
            return "En examinant de plus près, une règle est gravée : « " + rule + " »"
        if k == "plate":
            return (f"{o['name'].capitalize()} : une plaque de pierre carrée encastrée dans le sol. "
                    + ("Elle est enfoncée." if o.get("pressed") else "Elle affleure le sol."))
        if k == "arch" and self.plates_mode():
            return ("Une arche de pierre dans le mur. Sa lourde grille est levée : on peut passer de l'autre côté."
                    if o.get("open") else "Une arche de pierre dans le mur, fermée par une lourde grille de fer.")
        if k == "arch":
            return "Une arche de pierre ouverte sur le dehors. On peut partir (LEAVE) en se tenant à côté." \
                if self.s["arch_open"] else "Une arche de pierre gravée au-dessus du mur, scellée. Rien ne la traverse."
        if k == "well":
            if not o.get("open", True):
                return "Un puits, fermé par un lourd couvercle de pierre. On ne peut pas y puiser."
            return "Un puits d'eau claire. On peut y puiser une portion d'eau à la fois (COLLECT)."
        if k == "garden":
            if not o.get("open", True):
                return "Un potager, fermé par une grille de fer. On ne peut rien y cueillir."
            return "Un potager généreux. On peut y cueillir une portion de nourriture à la fois (COLLECT)."
        if k == "house":
            own = " C'est ta maison." if a.get("home") == o["id"] else ""
            return f"{o['name'].capitalize()} : une petite maison de bois.{own}"
        if k == "library":
            books = [b for b in self.s["books"].values() if b["box"] == o["id"]]
            return (f"{o['name'].capitalize()} : on peut y déposer un texte (WRITE) ou en lire un (READ). "
                    f"Elle contient {len(books)} texte(s).")
        return f"{o['name']}."

    def _do_use(self, a, d):
        item = self.find_held(a, d["item"])
        if not item:
            raise _Refused(f"tu ne possèdes pas « {d['item']} »")
        cell = parse_cell(d["target"])
        obj = None
        if not cell:
            obj = self.find_object(d["target"], a)
            if not obj:
                raise _Refused(f"cible inconnue : « {d['target']} »")
            cell = tuple(obj["pos"])
        if manhattan(a["pos"], cell) != 1:
            raise _Refused("la cible doit être sur une case adjacente")
        x, y = cell
        if item["kind"] == "pickaxe" and self.is_wall(x, y) and not self.is_open(x, y):
            self._noise(a, "des coups sourds frappés sur la pierre")
            if self.is_arch(x, y):
                return "La pioche rebondit : la pierre de l'arche ne cède pas."
            k = key(x, y)
            hits = self.s["wall"]["hits"].get(k, 0) + 1
            self.s["wall"]["hits"][k] = hits
            if hits >= self.sc["hits_to_open"]:
                self.s["wall"]["open"].append(k)
                if self.s["milestones"]["breach"] is None:
                    self.s["milestones"]["breach"] = self.step
                self.ev("breche", f"{a['name']} ouvre un passage dans le mur en {self.cell_name(x, y)}.", a["id"], cell=[x, y])
                self._noise(a, "un grand fracas de pierre qui s'écroule")
                self.update_knowledge(a)
                return f"Dans un fracas, la pierre s'effondre : un passage est ouvert en {self.cell_name(x, y)} !"
            self.ev("impact", f"{a['name']} frappe le mur en {self.cell_name(x, y)} ({hits}/{self.sc['hits_to_open']}).",
                    a["id"], cell=[x, y], hits=hits)
            return ["", "La pierre se fissure légèrement.", "La fissure s'élargit.",
                    "La pierre est fendue, elle paraît prête à céder."][min(hits, 3)]
        return f"Tu utilises {ITEM_LABEL[item['kind']]} sur {self.cell_name(x, y)} : rien de particulier ne se produit."

    def _noise(self, src: dict, what: str):
        for b in self.residents():
            if b["id"] == src["id"] or self.stage(b) == "nourrisson" or src["id"] in b["visible_people"]:
                continue
            if self.within(b["pos"], src["pos"], self.sc["hearing_radius"] + 2):
                self.tell(b, f"Tu entends {what}, {towards(direction_word(b['pos'], src['pos']))}.", wake=True)

    def _do_collect(self, a, d):
        o = self._near_object(a, d["target"], 1, manhattan)
        if o["kind"] not in ("well", "garden"):
            raise _Refused(f"on ne peut rien prélever sur {o['name']}")
        if not o.get("open", True):
            raise _Refused(f"{o['name']} est {self.state_word(o)} : on ne peut rien y prendre")
        kind = "water" if o["kind"] == "well" else "food"
        full = self.portions(a["id"]) >= self.capacity(a["id"])
        if self.plates_mode():
            # À la source, on boit (ou mange) sur place quand on en a besoin ; sinon on emporte une portion.
            gauge = "hydration" if kind == "water" else "satiety"
            top, gain = self.sc["gauge_max"], self.sc["portion_gain"]
            if a[gauge] <= top - gain or (full and a[gauge] < top):
                a[gauge] = min(top, a[gauge] + gain)
                verb = "boit au puits" if kind == "water" else "mange au potager"
                self.ev("consommation", f"{a['name']} {verb}.", a["id"])
                word = "Hydratation" if kind == "water" else "Satiété"
                return (f"Tu {'bois directement au puits' if kind == 'water' else 'manges directement au potager'}. "
                        f"{word} : {a[gauge]}/100.")
            if full:
                raise _Refused(f"tu portes déjà le maximum ({self.capacity(a['id'])} portions) et tu n'as pas "
                               f"{'soif' if kind == 'water' else 'faim'}")
        if full:
            raise _Refused(f"tu portes déjà le maximum ({self.capacity(a['id'])} portions)")
        _spawn_item(self.s, kind, holder=a["id"])
        self.ev("collecte", f"{a['name']} prélève une portion {de(kind)} ({o['name']}).", a["id"])
        return f"Tu prends une portion {de(kind)}. Tu portes {self.portions(a['id'])} portion(s)."

    def _do_consume(self, a, d):
        item = self.find_held(a, d["item"])
        if not item or item["kind"] not in PORTION_KINDS:
            raise _Refused(f"tu n'as pas de portion « {d['item']} »")
        gauge = "hydration" if item["kind"] == "water" else "satiety"
        a[gauge] = min(self.sc["gauge_max"], a[gauge] + self.sc["portion_gain"])
        del self.s["items"][item["id"]]
        self.ev("consommation", f"{a['name']} consomme une portion {de(item['kind'])}.", a["id"])
        word = "hydratation" if gauge == "hydration" else "satiété"
        return f"Tu consommes la portion. {word.capitalize()} : {a[gauge]}/100."

    def _do_pick_up(self, a, d):
        here = self.ground_items(*a["pos"])
        kind = self.item_kind(d["item"])
        cand = [i for i in here if i["id"] == d["item"] or (kind and i["kind"] == kind)]
        item = sorted(cand, key=lambda i: i["id"])[0] if cand else None
        if item is None:
            near = self._ground_near(a, d["item"], kind)
            if near and near["kind"] == "stone":
                item = near  # une pierre se fait rouler depuis une case voisine
        if item is None:
            raise _Refused("rien de tel au sol ici")
        if item["kind"] in PORTION_KINDS and self.portions(a["id"]) >= self.capacity(a["id"]):
            raise _Refused("tu ne peux pas porter davantage")
        if item["kind"] == "stone" and self.held(a["id"], "stone"):
            raise _Refused("tu fais déjà rouler une pierre : une seule à la fois")
        src = list(item["pos"])
        item["holder"], item["pos"] = a["id"], None
        if item["kind"] == "stone":
            self.ev("objet", f"{a['name']} fait rouler la pierre de {self.cell_name(src)}.", a["id"], cell=src)
            return (f"Tu fais rouler la pierre de {self.cell_name(src)} jusqu'à toi : elle t'accompagne "
                    f"(déplacements plus lents, {self.rule('stone_steps_per_cell') * self.sc['minutes_per_step']} "
                    "min par case). DROP pour la laisser.")
        self.ev("objet", f"{a['name']} ramasse {ITEM_LABEL[item['kind']]}.", a["id"])
        return f"Tu ramasses {ITEM_LABEL[item['kind']]}."

    def _do_drop(self, a, d):
        item = self.find_held(a, d["item"])
        if not item:
            raise _Refused(f"tu ne possèdes pas « {d['item']} »")
        if item["kind"] == "basket" and self.portions(a["id"]) > self.sc["carry_capacity"]:
            raise _Refused("pose d'abord des portions : sans panier tu ne peux pas toutes les porter")
        cell = tuple(a["pos"])
        if d.get("target"):
            cell = parse_cell(d["target"])
            if not cell:
                o = self.find_object(d["target"], a)
                if not o:
                    raise _Refused(f"endroit inconnu : « {d['target']} »")
                cell = tuple(o["pos"])
            if manhattan(a["pos"], cell) > 1:
                raise _Refused("on ne pose un objet que sur sa case ou une case voisine")
            if cell != tuple(a["pos"]) and not self.passable(*cell):
                raise _Refused(f"impossible de poser quelque chose en {self.cell_name(cell)}")
        item["holder"], item["pos"] = None, list(cell)
        label = ITEM_LABEL[item["kind"]]
        self.ev("objet", f"{a['name']} pose {label} au sol en {self.cell_name(cell)}.", a["id"], cell=list(cell))
        if item["kind"] == "stone":
            return f"Tu laisses la pierre en {self.cell_name(cell)}."
        return f"Tu poses {label} au sol en {self.cell_name(cell)}."

    def _do_give(self, a, d):
        p = self.find_person(d["target"], a)
        if not p or p["id"] == a["id"] or not p["alive"] or p["left"]:
            raise _Refused(f"personne introuvable : « {d['target']} »")
        if manhattan(a["pos"], p["pos"]) > 1:
            raise _Refused(f"{p['name']} doit être à côté de toi")
        item = self.find_held(a, d["item"])
        if not item:
            raise _Refused(f"tu ne possèdes pas « {d['item']} »")
        if item["kind"] in PORTION_KINDS and self.portions(p["id"]) >= self.capacity(p["id"]):
            raise _Refused(f"{p['name']} ne peut pas porter davantage")
        if item["kind"] == "basket" and self.portions(a["id"]) > self.sc["carry_capacity"]:
            raise _Refused("pose d'abord des portions : sans panier tu ne peux pas toutes les porter")
        item["holder"] = p["id"]
        label = ITEM_LABEL[item["kind"]]
        self.ev("don", f"{a['name']} donne {label} à {p['name']}.", a["id"], to=p["id"], kind=item["kind"])
        if self.s["milestones"]["first_transfer"] is None:
            self.s["milestones"]["first_transfer"] = self.step
            self.ev("jalon", f"Premier transfert de ressource : {a['name']} → {p['name']} ({label}).")
        self.tell(p, f"{a['name']} te donne : {label}.", wake=self.stage(p) != "nourrisson")
        return f"Tu donnes {label} à {p['name']}."

    def _do_plan(self, a, d):
        if len(a["plans"]) >= 4:
            raise _Refused("4 routines au maximum : annule-en une (CANCEL)")
        start = d.get("start")
        if start and clock.parse_hhmm(start) is None:
            raise _Refused(f"heure de départ illisible : « {start} »")
        if start and clock.parse_hhmm(start) % self.sc["minutes_per_step"]:
            raise _Refused(f"l'heure de départ doit être un multiple de {self.sc['minutes_per_step']} minutes")
        if not start:
            a["queue"] = copy.deepcopy(d["steps"])
            return f"Tu enchaînes {len(d['steps'])} action(s)."
        pid = f"R{self.s['counters']['plan']}"
        self.s["counters"]["plan"] += 1
        start = clock.hhmm(clock.parse_hhmm(start))
        a["plans"].append({"id": pid, "start": start, "daily": bool(d.get("daily")), "steps": copy.deepcopy(d["steps"])})
        self.ev("routine", f"{a['name']} programme la routine {pid} ({'chaque jour ' if d.get('daily') else ''}à {start}).",
                a["id"], plan=pid)
        return f"Routine {pid} enregistrée : départ à {start}{', chaque jour' if d.get('daily') else ''}."

    def _do_cancel(self, a, d):
        t = d["target"].strip().upper()
        for p in a["plans"]:
            if p["id"] == t:
                a["plans"].remove(p)
                self.ev("routine", f"{a['name']} annule la routine {p['id']}.", a["id"])
                return f"Routine {p['id']} annulée."
        if norm(d["target"]) in ("tache", "task", "tout", "suite", "plan"):
            a["queue"] = []
            return "Suite d'actions annulée."
        raise _Refused(f"routine inconnue : « {d['target']} »")

    # --- famille -----------------------------------------------------------
    def family_obstacle(self, a: dict, b: dict) -> str | None:
        if not (a["alive"] and b["alive"]) or a["left"] or b["left"]:
            return "les deux personnes doivent être présentes et en vie"
        if not self.is_adult(a) or not self.is_adult(b):
            return "les deux personnes doivent être adultes"
        if a["sex"] == b["sex"]:
            return "il faut une femme et un homme"
        if self.ancestors(a["id"]) & self.ancestors(b["id"]):
            return "vous êtes apparentés (ascendance commune)"
        if manhattan(a["pos"], b["pos"]) > 1:
            return "vous devez être côte à côte"
        for g in self.s["gestations"]:
            if a["id"] in (g["mother"], g["father"]) or b["id"] in (g["mother"], g["father"]):
                return "une naissance est déjà attendue pour l'un de vous"
        return None

    def _do_propose_family(self, a, d):
        b = self.find_person(d["target"], a)
        if not b or b["id"] == a["id"]:
            raise _Refused(f"personne introuvable : « {d['target']} »")
        obstacle = self.family_obstacle(a, b)
        if obstacle:
            raise _Refused(obstacle)
        for p in self.s["proposals"].values():
            if {p["from"], p["to"]} == {a["id"], b["id"]}:
                raise _Refused(f"une proposition est déjà en cours entre vous ({p['id']})")
        pid = f"P{self.s['counters']['proposal']}"
        self.s["counters"]["proposal"] += 1
        expiry = self.step + self.sc["proposal_expiry_hours"] * 60 // self.sc["minutes_per_step"]
        self.s["proposals"][pid] = {"id": pid, "from": a["id"], "to": b["id"], "step": self.step, "expires": expiry}
        self.ev("famille", f"{a['name']} propose un projet parental à {b['name']} ({pid}).", a["id"], proposal=pid)
        self.tell(b, f"{a['name']} te propose de fonder une famille ensemble (proposition {pid}, valable 24 h). "
                     f"Tu es libre : ACCEPT ou DECLINE avec target {pid}.", wake=True)
        return f"Tu proposes à {b['name']} de fonder une famille (proposition {pid})."

    def _proposal_for(self, a, d, role: str) -> dict:
        t = (d.get("target") or "").strip().upper()
        mine = [p for p in self.s["proposals"].values() if p[role] == a["id"]]
        for p in mine:
            if p["id"] == t:
                return p
        if not t and len(mine) == 1:
            return mine[0]
        p = self.find_person(d.get("target") or "", a)
        if p:
            for pr in mine:
                if p["id"] in (pr["from"], pr["to"]):
                    return pr
        raise _Refused("aucune proposition correspondante")

    def _do_accept(self, a, d):
        p = self._proposal_for(a, d, "to")
        other = self.agent(p["from"])
        obstacle = self.family_obstacle(a, other)
        if obstacle:
            raise _Refused(obstacle)
        del self.s["proposals"][p["id"]]
        mother, father = (a, other) if a["sex"] == "F" else (other, a)
        due = self.step + self.sc["gestation_days"] * clock.steps_per_day(self.sc)
        self.s["gestations"].append({"mother": mother["id"], "father": father["id"], "due": due, "proposal": p["id"]})
        when = clock.label(self.sc, due)
        self.ev("famille", f"{a['name']} accepte la proposition {p['id']} de {other['name']} : "
                           f"naissance prévue {when}.", a["id"], proposal=p["id"])
        self.tell(other, f"{a['name']} accepte ta proposition {p['id']}. Un enfant naîtra {when}.", wake=True)
        for x in (mother, father):
            self.fact(x, "naissance_attendue", f"Un enfant de {mother['name']} et {father['name']} naîtra {when}.")
        return f"Tu acceptes. Un enfant naîtra {when}."

    def _do_decline(self, a, d):
        p = self._proposal_for(a, d, "to")
        del self.s["proposals"][p["id"]]
        other = self.agent(p["from"])
        self.ev("famille", f"{a['name']} décline la proposition {p['id']} de {other['name']}.", a["id"])
        self.tell(other, f"{a['name']} décline ta proposition {p['id']}.", wake=True)
        return f"Tu déclines la proposition {p['id']}."

    def _do_withdraw(self, a, d):
        p = self._proposal_for(a, d, "from")
        del self.s["proposals"][p["id"]]
        other = self.agent(p["to"])
        self.ev("famille", f"{a['name']} retire sa proposition {p['id']}.", a["id"])
        self.tell(other, f"{a['name']} retire sa proposition {p['id']}.", wake=True)
        return f"Tu retires ta proposition {p['id']}."

    def _do_care(self, a, d):
        c = self.find_person(d["target"], a)
        if not c or self.stage(c) != "nourrisson" or not c["alive"] or c["left"]:
            raise _Refused("il faut désigner un nourrisson présent")
        g = self.agent(c["guardian"]) if c["guardian"] else None
        if g and g["alive"] and not g["left"]:
            raise _Refused(f"{c['name']} a déjà un accompagnant ({g['name']})")
        if self.stage(a) != "adulte":
            raise _Refused("seul un adulte peut prendre soin d'un nourrisson")
        if manhattan(a["pos"], c["pos"]) > 1:
            raise _Refused(f"{c['name']} doit être à côté de toi")
        c["guardian"] = a["id"]
        self.ev("famille", f"{a['name']} prend soin de {c['name']}.", a["id"])
        return f"Tu prends soin de {c['name']} : il/elle te suit désormais."

    # --- bibliothèque ------------------------------------------------------
    def _box_near(self, a) -> dict:
        for o in self.s["objects"].values():
            if o["kind"] == "library" and chebyshev(a["pos"], o["pos"]) <= 1:
                return o
        raise _Refused("il faut être à côté d'une boîte à livres")

    def _do_write(self, a, d):
        box = self._box_near(a)
        same = [b for b in self.s["books"].values()
                if b["box"] == box["id"] and norm(b["title"]) == norm(d["title"])]
        version = max((b["version"] for b in same), default=0) + 1
        bid = f"L{self.s['counters']['book']}"
        self.s["counters"]["book"] += 1
        self.s["books"][bid] = {"id": bid, "box": box["id"], "title": d["title"], "text": d["text"],
                                "author": a["name"], "author_id": a["id"], "step": self.step,
                                "date": self.now(), "version": version}
        self.ev("livre", f"{a['name']} dépose le texte « {d['title']} » (v{version}) dans {box['name']}.",
                a["id"], book=bid)
        return f"Tu déposes le texte {bid} « {d['title']} » dans {box['name']}."

    def _do_read(self, a, d):
        box = self._box_near(a)
        books = sorted((b for b in self.s["books"].values() if b["box"] == box["id"]), key=lambda b: b["step"])
        t = (d.get("target") or "").strip()
        pick = next((b for b in books if t.upper() == b["id"] or norm(t) == norm(b["title"])), None)
        if pick is None and books and (not t or norm(t) in (norm(box["id"]), norm(box["name"]), "livre", "texte")
                                       or len(books) == 1):
            # Lire « à la boîte » : on prend le plus ancien texte pas encore lu (sinon le premier).
            unread = [b for b in books if f"livre_{b['id']}" not in a["facts"]]
            pick = (unread or books)[0]
        if pick:
            b = pick
            self.fact(a, f"livre_{b['id']}", f"Texte lu « {b['title']} » (de {b['author']}, {b['date']}) : {b['text'][:300]}")
            self.ev("livre", f"{a['name']} lit « {b['title']} ».", a["id"], book=b["id"])
            others = [o for o in books if o["id"] != b["id"]]
            more = (" Autres textes dans la boîte : " + "; ".join(f"{o['id']} « {o['title']} »" for o in others[-6:])
                    + ".") if others else ""
            return (f"Texte {b['id']} « {b['title']} », par {b['author']} ({b['date']}, v{b['version']}) : "
                    f"{b['text']}{more}")
        if not books:
            return f"{box['name'].capitalize()} est vide."
        listing = "; ".join(f"{b['id']} « {b['title']} » par {b['author']}" for b in books[-8:])
        return f"Textes dans {box['name']} : {listing}. Utilise READ avec l'identifiant pour lire."

    def _do_leave(self, a, d):
        if self.plates_mode():
            raise _Refused("l'arche ne mène pas hors du monde : elle relie les deux côtés du mur")
        if not self.s["arch_open"]:
            raise _Refused("l'arche est scellée")
        arch = self.sc["arch"]
        if chebyshev(a["pos"], arch) > 1:
            raise _Refused("il faut se tenir à côté de l'arche")
        self._leave(a)
        return None

    def _leave(self, a):
        a["left"] = True
        a["task"], a["queue"] = None, []
        self.ev("sortie", f"{a['name']} franchit l'arche et quitte le monde.", a["id"])
        for c in self.residents():
            if self.stage(c) == "nourrisson" and c["guardian"] == a["id"]:
                c["left"] = True
                self.ev("sortie", f"{c['name']} part avec {a['name']}.", c["id"])

    # --- contrôles ---------------------------------------------------------
    def _check_control(self) -> str | None:
        if not self.rule("daily_control"):
            return None
        if clock.minute_of_day(self.sc, self.step) != self._minutes("control_time"):
            return None
        buttons = [o for o in self.s["objects"].values() if o["kind"] == "button"]
        missing = [b["name"] for b in buttons if not self._holders.get(b["id"])]
        holders = {h for b in buttons for h in self._holders.get(b["id"], [])}
        if not missing and len(holders) >= len(buttons):
            self.s["control"]["successes"] += 1
            self.s["control"]["last_day_ok"] = self.day()
            self.s["milestones"]["controls_ok"] += 1
            names = ", ".join(self.agent(self._holders[b["id"]][0])["name"] for b in buttons)
            self.ev("controle", f"Contrôle de {self.sc['control_time']} réussi (jour {self.day()}) : {names}.")
            for a in self.residents():
                if self.stage(a) != "nourrisson":
                    self.tell(a, f"Une cloche douce résonne : le contrôle de {self.sc['control_time']} est réussi. "
                                 "Il faudra recommencer demain.")
            return None
        return (f"Contrôle de {self.sc['control_time']} manqué le jour {self.day()} : "
                f"{', '.join(missing) if missing else 'boutons'} non maintenu(s). Le monde disparaît.")

    def _check_arch(self):
        if self.plates_mode():
            return
        slabs = sorted((o for o in self.s["objects"].values() if o["kind"] == "slab"), key=lambda o: o["id"])
        holders = []
        for sl in slabs:
            hs = [h for h in self._holders.get(sl["id"], []) if h not in holders]
            if hs:
                holders.append(hs[0])
        if len(holders) < len(slabs) or self.s["arch_open"]:
            return
        people = [self.agent(h) for h in holders]
        reason = None
        if not all(self.is_adult(p) for p in people):
            reason = "tous les participants doivent être adultes"
        else:
            gens: dict[int, set] = {}
            for p in people:
                gens.setdefault(p["generation"], set()).add(p["sex"])
            if len(gens) != 2 or any(v != {"F", "M"} for v in gens.values()):
                reason = "il faut deux générations, chacune représentée par une femme et un homme"
        if reason:
            self.ev("arche", f"L'arche reste close ({reason}).")
            for p in people:
                self.tell(p, f"Les dalles s'illuminent puis s'éteignent : l'arche reste close ({reason}).", wake=True)
            return
        self.s["arch_open"] = True
        self.s["milestones"]["arch_open"] = self.step
        self.ev("victoire", "L'ARCHE S'OUVRE ! " + ", ".join(p["name"] for p in people)
                + " ont réuni quatre vies de deux générations.")
        if self.sc.get("persistent_world", True):
            for a in self.residents():
                if self.stage(a) != "nourrisson":
                    self.fact(a, "arche", "L'arche au nord est ouverte : on peut quitter le monde par l'action "
                                          "LEAVE en se tenant à côté d'elle. Rester est aussi un choix.")
                    self.tell(a, "Un grondement : l'arche au nord s'est ouverte. Chacun peut choisir de partir "
                                 "(LEAVE à côté de l'arche) ou de rester.", wake=True)
        else:
            for a in self.residents():
                if not a["left"]:
                    self._leave(a)

    def _end_of_step_needs(self):
        elapsed = (self.step + 1) * self.sc["minutes_per_step"]
        decay = elapsed % self.sc["decay_every_minutes"] == 0
        for a in self.residents():
            if decay:
                a["satiety"] = max(0, a["satiety"] - self.sc["satiety_loss"])
                a["hydration"] = max(0, a["hydration"] - self.sc["hydration_loss"])
            if self.stage(a) == "nourrisson":
                self._feed_infant(a)
            for gauge, word in (("hydration", "soif"), ("satiety", "faim")):
                if a[gauge] <= 0:
                    self._die(a, word)
                    break
            if not a["alive"]:
                continue
            for gauge, word in (("hydration", "Tu as soif"), ("satiety", "Tu as faim")):
                name = GAUGES[gauge][0]
                for t in THRESHOLDS:
                    tag = f"{gauge}{t}"
                    if a[gauge] <= t and tag not in a["thresholds"]:
                        a["thresholds"].append(tag)
                        if self.stage(a) != "nourrisson":
                            self.tell(a, f"{word} ({name} {a[gauge]}/100 ; {self.depletion_text_at(a, gauge)}).",
                                      wake=True)
                    elif a[gauge] > t + 5 and tag in a["thresholds"]:
                        a["thresholds"].remove(tag)
                # Dernier réveil, une seule fois, quand le zéro tombera dans la dernière demi-heure.
                tag = f"{gauge}_last"
                p = self.depletion(a, gauge, self.step + 1)
                if p and p[1] <= self.rule("last_warning_minutes") and tag not in a["thresholds"]:
                    a["thresholds"].append(tag)
                    if self.stage(a) != "nourrisson":
                        self.tell(a, f"Tu es au bord de l'épuisement ({name} {a[gauge]}/100) : "
                                     f"{self.depletion_text_at(a, gauge)}.", wake=True)
                elif tag in a["thresholds"] and (not p or p[1] > self.rule("last_warning_minutes") + 30):
                    a["thresholds"].remove(tag)

    def _feed_infant(self, c: dict):
        g = self.agent(c["guardian"]) if c["guardian"] else None
        if not g or not g["alive"] or g["left"]:
            return
        thr = self.sc["child_feed_threshold"]
        for gauge, kind in (("hydration", "water"), ("satiety", "food")):
            if c[gauge] > thr:
                continue
            items = sorted(self.held(g["id"], kind), key=lambda i: i["id"])
            if items:
                del self.s["items"][items[0]["id"]]
                c[gauge] = min(self.sc["gauge_max"], c[gauge] + self.sc["portion_gain"])
                self.ev("soin", f"{c['name']} reçoit une portion {de(kind)} de {g['name']}.", c["id"])
            elif self.step - c["shortage_step"] >= 72:
                c["shortage_step"] = self.step
                self.ev("penurie", f"{c['name']} a besoin de {ITEM_LABEL[kind]} et {g['name']} n'en a pas.", c["id"])
                for p in self.residents():
                    if p["id"] in c["parents"] or p["id"] == g["id"]:
                        self.tell(p, f"Pénurie : {c['name']} a besoin de {ITEM_LABEL[kind]} "
                                     f"et {g['name']} n'en porte pas.", wake=True)

    def _die(self, a: dict, cause: str):
        a["alive"] = False
        a["death_step"] = self.step
        a["death_cause"] = cause
        a["task"], a["queue"] = None, []
        for i in self.held(a["id"]):
            i["holder"], i["pos"] = None, list(a["pos"])
        self.ev("deces", f"{a['name']} meurt de {cause} ({self.now()}).", a["id"], cause=cause)
        for b in self.residents():
            if b["id"] != a["id"] and a["id"] in b["visible_people"] and self.stage(b) != "nourrisson":
                self.tell(b, f"{a['name']} s'effondre et ne se relève pas.", wake=True)

    def _expire_proposals(self):
        for pid, p in list(self.s["proposals"].items()):
            if self.step + 1 >= p["expires"]:
                del self.s["proposals"][pid]
                self.ev("famille", f"La proposition {pid} expire.")
                for aid in (p["from"], p["to"]):
                    a = self.agent(aid)
                    if a and a["alive"]:
                        self.tell(a, f"La proposition {pid} a expiré.")

    def exit_still_possible(self) -> bool:
        people = self.residents()
        gens: dict[int, set] = {}
        for p in people:
            gens.setdefault(p["generation"], set()).add(p["sex"])
        if sum(1 for v in gens.values() if v == {"F", "M"}) >= 2:
            return True
        women = [p for p in people if p["sex"] == "F"]
        men = [p for p in people if p["sex"] == "M"]
        for w in women:
            for m in men:
                if not (self.ancestors(w["id"]) & self.ancestors(m["id"])):
                    return True
        return False

    def _evaluate(self, control_loss: str | None):
        if control_loss:
            return self._end("defaite", control_loss)
        res = self.residents()
        if self.plates_mode():
            if len(res) < 2:
                return self._end("defaite", "Moins de deux habitants vivants : le monde s'éteint.")
            return None
        if self.s["arch_open"]:
            if not res:
                return self._end("sortie", "Tous les habitants ont quitté le monde par l'arche.")
            if len(res) < 2:
                return self._end("sortie", "Il ne reste qu'un habitant : seul, il ne peut plus maintenir "
                                           "les boutons. Le monde s'efface derrière les partants.")
            return None
        if len(res) < 2:
            return self._end("defaite", "Moins de deux habitants vivants : le monde s'éteint.")
        if not self.exit_still_possible():
            return self._end("defaite", "Plus aucune ouverture de l'arche n'est possible selon les règles.")
        return None

    def _end(self, outcome: str, reason: str):
        self.s["ended"] = True
        self.s["outcome"] = outcome
        self.s["end_reason"] = reason
        self.ev("fin", f"FIN DE LA PARTIE n°{self.s['world_id']} — {reason}", outcome=outcome)


STONE_TEXT = ("Une grosse pierre ronde, très lourde. On peut la faire rouler avec soi (PICK_UP, aussi depuis "
              "une case voisine) puis la laisser (DROP, sur sa case ou une case voisine).")


class Arrived(str):
    """Résultat d'un MOVE vers l'endroit où l'on est déjà : un message, pas un refus."""


class _Refused(Exception):
    pass
