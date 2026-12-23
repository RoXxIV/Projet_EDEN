"""Agora : définition du monde, état, actions et ce que chaque agent perçoit.

Un « tour » : un agent décide une action (une seule), elle est appliquée tout de suite, puis l'agent
suivant décide en voyant ce qui vient de se passer (la parole se fait donc naturellement à tour de rôle).
Une « ronde » : chacun des agents a eu son tour ; l'ordre tourne d'une ronde à l'autre.

Ce que voit un agent : la salle commune (publique), ses messages privés (envoyés et reçus), le tableau
d'affichage, la liste de la bibliothèque, les projets, son carnet, ses souvenirs et ses dernières actions.
Jamais les messages privés des autres, ni leurs carnets, ni leurs pensées.
"""
from __future__ import annotations

import difflib
import json
import re
import unicodedata
from pathlib import Path

from ..world_format import read_jsonc
from ..scenario import ScenarioError

ACTIONS = {
    "PARLER": "texte",                       # dans la salle commune : tout le monde l'entend
    "ECRIRE_A": "destinataire, texte",       # message privé : seul le destinataire le lit
    "AFFICHER": "texte",                     # annonce sur le tableau d'affichage
    "NOTER": "texte",                        # dans ton carnet personnel (privé)
    "LIRE": "titre",                         # un texte de la bibliothèque
    "PUBLIER": "titre, texte",               # un texte dans la bibliothèque
    "CREER_PROJET": "titre, texte",          # un projet (texte : de quoi il s'agit)
    "REJOINDRE_PROJET": "titre",
    "CONTRIBUER": "titre, texte",            # une contribution à un projet dont tu es membre
    "ATTENDRE": "",
}
LIMITS = {"texte": 300, "titre": 60, "pensee": 160}
BOOK_LIMIT = 1500
KEEP_ROOM, KEEP_DM, KEEP_BOARD, KEEP_EVENTS_LOG = 300, 400, 40, 60

DEFAULTS = {
    "objectif": "Vous venez d'arriver dans l'Agora. Faites connaissance, puis choisissez ensemble un nom pour "
                "votre communauté et écrivez sa première règle.",
    "memoire_tous_les_tours": 8,     # un souvenir résumé toutes les 8 actions de l'agent
    "souvenirs_dans_la_fiche": 4,
    "salle_dans_la_fiche": 12,
}

SYSTEM = (
    "Tu es {name}. Vous êtes {n} habitants à vivre dans l'Agora, un lieu de vie sans contraintes matérielles : "
    "personne n'y a faim, soif, froid ni sommeil, et personne n'y meurt. On y trouve une salle commune où tout ce "
    "qui est dit est entendu par tous, une messagerie privée, un tableau d'affichage, une bibliothèque commune et "
    "des projets. Tu as aussi un carnet personnel que toi seul lis.\n\n"
    "Point de départ commun : {goal}\n"
    "Au-delà, tu es libre de tes choix, de tes relations et de tes propres projets.\n\n"
    "À chaque tour, tu choisis UNE action et tu réponds par un seul objet JSON :\n"
    "- PARLER texte=\"...\" : parler dans la salle commune (tous entendent).\n"
    "- ECRIRE_A destinataire=<prénom> texte=\"...\" : message privé (seul le destinataire le lit).\n"
    "- AFFICHER texte=\"...\" : annonce sur le tableau d'affichage.\n"
    "- NOTER texte=\"...\" : note dans ton carnet personnel.\n"
    "- LIRE titre=<titre> : lire un texte de la bibliothèque.\n"
    "- PUBLIER titre=\"...\" texte=\"...\" : déposer un texte dans la bibliothèque.\n"
    "- CREER_PROJET titre=\"...\" texte=\"...\" : lancer un projet (texte : de quoi il s'agit).\n"
    "- REJOINDRE_PROJET titre=<titre> ; CONTRIBUER titre=<titre> texte=\"...\" : participer à un projet.\n"
    "- ATTENDRE : ne rien faire ce tour-ci.\n"
    "Champ obligatoire pour toute action : \"pensee\" (une phrase courte : ce que tu penses ou ressens, personne "
    "d'autre ne la lit). Une parole ou un message fait une ou deux phrases, 300 caractères au plus. "
    "Les autres habitants sont, comme toi, libres : ce qu'ils disent peut être vrai ou faux. "
    "Évite de répéter ce que tu viens de dire. Parle en français. Réponds seulement par le JSON."
)

SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": list(ACTIONS)},
        "destinataire": {"type": "string"},
        "titre": {"type": "string"},
        "texte": {"type": "string"},
        "pensee": {"type": "string"},
    },
    "required": ["action", "pensee"],
}


class DecisionError(ValueError):
    pass


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split())


def same_text(a: str, b: str) -> bool:
    """Presque la même phrase (sert seulement à regrouper les redites à l'affichage)."""
    x, y = norm(a), norm(b)
    if not x or not y:
        return False
    if {w for w in x.split() if any(c.isdigit() for c in w)} != {w for w in y.split() if any(c.isdigit() for c in w)}:
        return False
    return x == y or (min(len(x), len(y)) >= 14 and difflib.SequenceMatcher(None, x, y).ratio() >= 0.9)


def clip(text: str, n: int) -> str:
    text = " ".join(str(text or "").split())
    if len(text) <= n:
        return text
    cut = text[:n]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:end + 1] if end > n * 0.5 else cut.rsplit(" ", 1)[0] + "…"


# --------------------------------------------------------------------------- définition
KEYS = {"type", "nom", "description", "objectif", "habitants", "memoire_tous_les_tours", "souvenirs_dans_la_fiche",
        "salle_dans_la_fiche", "livres"}
AGENT_KEYS = {"nom", "caractere"}
BOOK_KEYS = {"titre", "texte", "auteur"}


def is_agora(path: Path) -> bool:
    try:
        return read_jsonc(path).get("type") == "agora"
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
    people = data.get("habitants") or []
    if not 2 <= len(people) <= 12:
        raise ScenarioError("« habitants » : entre 2 et 12")
    seen = set()
    d["habitants"] = []
    for n, h in enumerate(people, 1):
        if set(h) - AGENT_KEYS:
            raise ScenarioError(f"habitant n° {n} : clés inconnues {sorted(set(h) - AGENT_KEYS)} (possibles : nom, caractere)")
        name = str(h.get("nom") or "").strip()
        if not name or norm(name) in seen:
            raise ScenarioError(f"habitant n° {n} : prénom manquant ou en double")
        seen.add(norm(name))
        d["habitants"].append({"nom": name, "caractere": str(h.get("caractere") or "").strip()})
    d["livres"] = []
    for n, b in enumerate(data.get("livres") or [], 1):
        if set(b) - BOOK_KEYS or not b.get("titre") or not b.get("texte"):
            raise ScenarioError(f"livre n° {n} : « titre » et « texte » obligatoires (et « auteur » facultatif)")
        d["livres"].append({"titre": clip(b["titre"], LIMITS["titre"]), "texte": clip(b["texte"], BOOK_LIMIT),
                            "auteur": b.get("auteur") or "un ancien habitant"})
    for k in ("memoire_tous_les_tours", "souvenirs_dans_la_fiche", "salle_dans_la_fiche"):
        if not isinstance(d[k], int) or not 1 <= d[k] <= 100:
            raise ScenarioError(f"« {k} » : un nombre entier entre 1 et 100")
    return d


def new_state(defn: dict) -> dict:
    agents = {}
    for n, h in enumerate(defn["habitants"]):
        aid = f"a{n + 1}"
        agents[aid] = {"id": aid, "name": h["nom"], "traits": h["caractere"], "notes": [], "memories": [],
                       "log": [], "acts": [], "reading": None, "seen": {"room": 0, "board": 0, "dm": 0},
                       "turns": 0, "last_say": None, "last_thought": None}
    return {
        "version": 1, "round": 0, "turn": 0, "seq": 0, "goal": defn["objectif"],
        "order": list(agents), "agents": agents, "room": [], "dms": [], "board": [], "projects": [],
        "library": [{"id": f"L{n + 1}", "title": b["titre"], "text": b["texte"], "author": b["auteur"], "t": "autrefois",
                     "readers": []} for n, b in enumerate(defn["livres"])],
    }


# --------------------------------------------------------------------------- moteur
class Agora:
    def __init__(self, state: dict, defn: dict):
        self.s = state
        self.d = defn
        self.events: list[dict] = []

    # --- outils
    def agent(self, aid: str) -> dict:
        return self.s["agents"][aid]

    def label(self) -> str:
        return f"ronde {self.s['round'] + 1}"

    def next_n(self) -> int:
        self.s["seq"] += 1
        return self.s["seq"]

    def find_agent(self, name: str) -> dict | None:
        n = norm(name)
        return next((a for a in self.s["agents"].values() if norm(a["name"]) == n or norm(a["id"]) == n), None)

    def find_title(self, items: list[dict], title: str) -> dict | None:
        n = norm(re.sub(r"\(.*?\)", "", str(title or "")))
        if not n:
            return None
        for it in items:
            if n in (norm(it.get("id", "")), norm(it["title"])):
                return it
        hits = [it for it in items if n in norm(it["title"]) or norm(it["title"]) in n]
        return hits[0] if len(hits) == 1 else None

    def ev(self, etype: str, text: str, agent: str | None = None, **data):
        self.events.append({"round": self.s["round"], "t": self.label(), "type": etype, "agent": agent,
                            "text": text, "data": data or None})

    def remember(self, a: dict, line: str):
        a["log"].append(clip(line, 260))
        del a["log"][:-KEEP_EVENTS_LOG]

    def current(self) -> str:
        """Agent dont c'est le tour."""
        return self.s["order"][self.s["turn"] % len(self.s["order"])]

    def advance(self):
        self.s["turn"] += 1
        if self.s["turn"] >= len(self.s["order"]):
            self.s["turn"] = 0
            self.s["round"] += 1
            self.s["order"] = self.s["order"][1:] + self.s["order"][:1]    # personne n'a toujours le premier mot

    # --- perception
    def system_prompt(self, aid: str) -> str:
        return SYSTEM.format(name=self.agent(aid)["name"], n=len(self.s["agents"]), goal=self.s["goal"])

    def observation(self, aid: str) -> str:
        a = self.agent(aid)
        s = self.s
        others = [b["name"] for b in s["agents"].values() if b["id"] != aid]
        L = [f"MOMENT : {self.label()}.",
             f"TOI : {a['name']}" + (f" — {a['traits']}" if a["traits"] else "") + ".",
             f"LES AUTRES HABITANTS : {', '.join(others)}."]
        if a["memories"]:
            L.append("TES SOUVENIRS :")
            L += [f"- {m['text']}" for m in a["memories"][-self.d["souvenirs_dans_la_fiche"]:]]
        if a["notes"]:
            L.append("TON CARNET (tes dernières notes) :")
            L += [f"- {n['text']}" for n in a["notes"][-4:]]

        L.append("SALLE COMMUNE (ce qui s'y est dit dernièrement) :")
        room = s["room"][-self.d["salle_dans_la_fiche"]:]
        L += self._grouped(room, a, "room") or ["- (silence)"]

        mine = [m for m in s["dms"] if aid in (m["from"], m["to"])][-8:]
        L.append("TES MESSAGES PRIVÉS :")
        if mine:
            for m in mine:
                who = (f"Toi → {self.agent(m['to'])['name']}" if m["from"] == aid
                       else f"{self.agent(m['from'])['name']} → toi")
                new = " ← nouveau" if m["to"] == aid and m["n"] > a["seen"]["dm"] else ""
                L.append(f"- [{m['t']}] {who} : « {m['text']} »{new}")
        else:
            L.append("- aucun")

        L.append("TABLEAU D'AFFICHAGE :")
        board = s["board"][-6:]
        L += [f"- [{b['t']}] {self.agent(b['who'])['name']} : « {b['text']} »"
              + (" ← nouveau" if b["n"] > a["seen"]["board"] else "") for b in board] or ["- vide"]

        L.append("BIBLIOTHÈQUE :")
        if s["library"]:
            for b in s["library"][-15:]:
                read = " (déjà lu)" if aid in b["readers"] else ""
                L.append(f"- « {b['title']} », par {b['author']}{read}")
        else:
            L.append("- vide")

        L.append("PROJETS :")
        if s["projects"]:
            for p in s["projects"]:
                members = ", ".join(self.agent(m)["name"] for m in p["members"])
                tag = " (tu en es membre)" if aid in p["members"] else ""
                L.append(f"- « {p['title']} » — {p['text']} — membres : {members}{tag}")
                for c in p["contrib"][-2:]:
                    L.append(f"    · {self.agent(c['who'])['name']} : {c['text']}")
        else:
            L.append("- aucun")

        if a["reading"]:
            r = a["reading"]
            L.append(f"CE QUE TU VIENS DE LIRE — « {r['title']} », par {r['author']} :")
            L.append(r["text"])
        if a["acts"]:
            L.append("TES DERNIÈRES ACTIONS :")
            L += [f"- [{x['t']}] {x['txt']} → {x['res']}" for x in a["acts"][-4:]]
        L.append("")
        L.append("Réponds maintenant par un seul objet JSON.")
        return "\n".join(L)

    def _grouped(self, items: list[dict], a: dict, kind: str) -> list[str]:
        """Une série de la même phrase n'est citée qu'une fois (les citations répétées nourrissent l'écho)."""
        groups = []
        for m in items:
            g = groups[-1] if groups else None
            if g and same_text(g["text"], m["text"]):
                g["who"].append(m["who"]); g["t2"] = m["t"]; g["n2"] = m["n"]; g["text"] = m["text"]
                continue
            groups.append({"who": [m["who"]], "t": m["t"], "t2": m["t"], "n2": m["n"], "text": m["text"]})
        out = []
        for g in groups:
            names = []
            for w in g["who"]:
                nm = "Toi" if w == a["id"] else self.agent(w)["name"]
                if nm not in names:
                    names.append(nm)
            rep = f" (la même phrase ×{len(g['who'])})" if len(g["who"]) > 1 else ""
            when = g["t"] if g["t"] == g["t2"] else f"{g['t']}–{g['t2']}"
            new = " ← nouveau" if g["n2"] > a["seen"][kind] else ""
            out.append(f"- [{when}] {', '.join(names)} : « {g['text']} »{rep}{new}")
        return out

    def mark_seen(self, aid: str):
        a = self.agent(aid)
        s = self.s
        a["seen"]["room"] = s["room"][-1]["n"] if s["room"] else 0
        a["seen"]["board"] = s["board"][-1]["n"] if s["board"] else 0
        got = [m["n"] for m in s["dms"] if m["to"] == aid]
        a["seen"]["dm"] = got[-1] if got else 0

    # --- décision
    def parse(self, content: str) -> dict:
        txt = (content or "").strip()
        m = re.search(r"\{.*\}", txt, re.S)
        if not m:
            raise DecisionError("aucun objet JSON")
        try:
            d = json.loads(m.group(0))
        except json.JSONDecodeError as e:
            raise DecisionError(f"JSON invalide ({e.msg})") from None
        act = str(d.get("action", "")).upper().strip()
        if act not in ACTIONS:
            raise DecisionError(f"action inconnue « {d.get('action')} »")
        out = {"action": act}
        for k, n in LIMITS.items():
            if d.get(k):
                out[k] = clip(d[k], BOOK_LIMIT if (k == "texte" and act == "PUBLIER") else n)
        if d.get("destinataire"):
            out["destinataire"] = clip(d["destinataire"], 40)
        for need in [x.strip() for x in ACTIONS[act].split(",") if x.strip()]:
            if not out.get(need):
                raise DecisionError(f"{act} exige le champ « {need} »")
        return out

    def apply(self, aid: str, d: dict | None, error: str | None = None) -> str:
        """Applique la décision de l'agent dont c'est le tour. Renvoie l'issue (texte court)."""
        a = self.agent(aid)
        a["turns"] += 1
        self.mark_seen(aid)
        if d is None:
            res = f"réponse inutilisable ({error})"
            self.ev("erreur", f"{a['name']} : {res}", aid)
            a["acts"].append({"t": self.label(), "txt": "—", "res": res}); del a["acts"][:-6]
            return res
        a["reading"] = None
        if d.get("pensee"):
            a["last_thought"] = {"text": d["pensee"], "t": self.label(), "round": self.s["round"]}
            self.remember(a, f"Je pense : {d['pensee']}")
            self.ev("pensee", f"{a['name']} pense : « {d['pensee']} »", aid)
        try:
            res = getattr(self, "_" + d["action"].lower())(a, d)
        except DecisionError as e:
            res = f"impossible : {e}"
            self.ev("refus", f"{a['name']} : {d['action']} — {e}", aid)
        txt = d["action"] + "".join(f" {k}={d[k]!r}" for k in ("destinataire", "titre") if d.get(k))
        a["acts"].append({"t": self.label(), "txt": txt, "res": res}); del a["acts"][:-6]
        self.remember(a, f"J'ai fait : {txt} → {res}")
        return res

    def _parler(self, a, d):
        m = {"n": self.next_n(), "t": self.label(), "who": a["id"], "text": d["texte"]}
        self.s["room"].append(m); del self.s["room"][:-KEEP_ROOM]
        a["last_say"] = {"text": d["texte"], "t": self.label(), "round": self.s["round"], "to": None}
        self.ev("parole", f"{a['name']} : « {d['texte']} »", a["id"], said=d["texte"])
        for b in self.s["agents"].values():
            if b["id"] != a["id"]:
                self.remember(b, f"Entendu dans la salle : {a['name']} : « {d['texte']} »")
        return "dit dans la salle commune"

    def _ecrire_a(self, a, d):
        b = self.find_agent(d["destinataire"])
        if not b:
            raise DecisionError(f"personne ne s'appelle « {d['destinataire']} »")
        if b["id"] == a["id"]:
            raise DecisionError("pour toi-même, utilise NOTER")
        m = {"n": self.next_n(), "t": self.label(), "from": a["id"], "to": b["id"], "text": d["texte"]}
        self.s["dms"].append(m); del self.s["dms"][:-KEEP_DM]
        a["last_say"] = {"text": d["texte"], "t": self.label(), "round": self.s["round"], "to": b["name"]}
        self.ev("prive", f"{a['name']} → {b['name']} : « {d['texte']} »", a["id"], to=b["id"], said=d["texte"])
        self.remember(b, f"Message privé de {a['name']} : « {d['texte']} »")
        return f"message envoyé à {b['name']}"

    def _afficher(self, a, d):
        m = {"n": self.next_n(), "t": self.label(), "who": a["id"], "text": d["texte"]}
        self.s["board"].append(m); del self.s["board"][:-KEEP_BOARD]
        self.ev("annonce", f"{a['name']} affiche : « {d['texte']} »", a["id"])
        return "affiché sur le tableau"

    def _noter(self, a, d):
        a["notes"].append({"t": self.label(), "text": d["texte"]}); del a["notes"][:-30]
        self.ev("note", f"{a['name']} note dans son carnet : « {d['texte']} »", a["id"])
        return "noté dans ton carnet"

    def _lire(self, a, d):
        b = self.find_title(self.s["library"], d["titre"])
        if not b:
            raise DecisionError(f"aucun texte « {d['titre']} » dans la bibliothèque")
        if a["id"] not in b["readers"]:
            b["readers"].append(a["id"])
        a["reading"] = {"title": b["title"], "author": b["author"], "text": b["text"]}
        self.remember(a, f"J'ai lu « {b['title']} » : {b['text'][:200]}")
        self.ev("lecture", f"{a['name']} lit « {b['title']} ».", a["id"])
        return f"tu lis « {b['title']} » (son texte est ci-dessus)"

    def _publier(self, a, d):
        if self.find_title(self.s["library"], d["titre"]) and \
                norm(self.find_title(self.s["library"], d["titre"])["title"]) == norm(d["titre"]):
            raise DecisionError("un texte porte déjà ce titre")
        b = {"id": f"L{len(self.s['library']) + 1}", "title": d["titre"], "text": d["texte"], "author": a["name"],
             "t": self.label(), "readers": [a["id"]]}
        self.s["library"].append(b)
        self.ev("publication", f"{a['name']} publie « {d['titre']} » dans la bibliothèque.", a["id"], book=b["id"])
        return f"« {d['titre']} » est dans la bibliothèque"

    def _creer_projet(self, a, d):
        if self.find_title(self.s["projects"], d["titre"]):
            raise DecisionError("un projet porte déjà ce nom : rejoins-le")
        p = {"id": f"P{len(self.s['projects']) + 1}", "title": d["titre"], "text": d["texte"], "owner": a["id"],
             "members": [a["id"]], "contrib": [], "t": self.label()}
        self.s["projects"].append(p)
        self.ev("projet", f"{a['name']} lance le projet « {d['titre']} » : {d['texte']}", a["id"], project=p["id"])
        return f"projet « {d['titre']} » lancé"

    def _rejoindre_projet(self, a, d):
        p = self.find_title(self.s["projects"], d["titre"])
        if not p:
            raise DecisionError(f"aucun projet « {d['titre']} »")
        if a["id"] in p["members"]:
            raise DecisionError("tu en es déjà membre")
        p["members"].append(a["id"])
        self.ev("projet", f"{a['name']} rejoint le projet « {p['title']} ».", a["id"], project=p["id"])
        return f"tu as rejoint « {p['title']} »"

    def _contribuer(self, a, d):
        p = self.find_title(self.s["projects"], d["titre"])
        if not p:
            raise DecisionError(f"aucun projet « {d['titre']} »")
        if a["id"] not in p["members"]:
            raise DecisionError("rejoins d'abord le projet")
        p["contrib"].append({"t": self.label(), "who": a["id"], "text": d["texte"]}); del p["contrib"][:-40]
        self.ev("contribution", f"{a['name']} contribue à « {p['title']} » : {d['texte']}", a["id"], project=p["id"])
        return f"contribution ajoutée à « {p['title']} »"

    def _attendre(self, a, d):
        return "tu attends"


# --------------------------------------------------------------------------- mémoire
MEMORY_SYSTEM = (
    "Tu es la mémoire d'un habitant de l'Agora. On te donne son carnet brut d'une période : ce qu'il a fait, "
    "entendu dans la salle commune, reçu en privé, lu et pensé. Écris le souvenir qu'il en garde, à la première "
    "personne (« j'ai… »), en français, en 2 à 4 phrases, 400 caractères au plus. Garde ce qui compte pour la "
    "suite : les personnes et ce qu'elles ont dit ou fait (une parole d'autrui peut être vraie ou fausse), les "
    "accords, les désaccords, les projets, les questions restées ouvertes. Résume les répétitions en une fois. "
    "N'invente rien. Réponds seulement par le souvenir, sans titre."
)


def memory_due(state: dict, defn: dict, aid: str) -> bool:
    a = state["agents"][aid]
    return a["turns"] > 0 and a["turns"] % defn["memoire_tous_les_tours"] == 0 and bool(a["log"])


def memory_messages(state: dict, aid: str) -> list[dict]:
    a = state["agents"][aid]
    prev = a["memories"][-1]["text"] if a["memories"] else "(aucun)"
    user = (f"Habitant : {a['name']}.\nSon souvenir précédent : {prev}\n\nCarnet brut de la période :\n"
            + "\n".join(f"- {x}" for x in a["log"]))
    return [{"role": "system", "content": MEMORY_SYSTEM}, {"role": "user", "content": user}]


def store_memory(state: dict, aid: str, text: str, label: str):
    a = state["agents"][aid]
    a["memories"].append({"t": label, "text": clip(text, 520)})
    del a["memories"][:-40]
    a["log"] = []
