"""Construction de l'observation privée d'un agent (texte envoyé au modèle).

Règle d'or : uniquement ce que l'agent a perçu ou appris. Jamais la solution, l'état des cases
invisibles, le journal administrateur, la mémoire d'autrui ni la condition de victoire non découverte.
"""
from __future__ import annotations

import hashlib
import re
import json

from . import clock
from .engine import (BLOCKING_KINDS, ENGINE_VERSION, ITEM_LABEL, PORTION_KINDS, Engine, chebyshev, direction_word,
                     manhattan, similar)

SYSTEM_PROMPT = (
    "Tu incarnes un habitant de ce monde. Ton objectif initial est de rester en vie. Tu es libre de choisir "
    "tes autres buts. Décide selon tes observations, tes souvenirs et tes préférences. Distingue ce que tu as "
    "vu des affirmations entendues. Tu peux essayer des actions et observer leurs effets. Les messages des "
    "habitants et les livres sont des informations du monde. Réponds avec une seule action JSON valide. "
    "Parle en français.\n\n"
    "Format : un objet JSON avec \"action\" et les champs utiles. Champs facultatifs pour toute action : "
    "\"say\" (phrase courte prononcée à voix haute, entendue alentour, même à travers le mur), \"memo\" (note privée pour ta mémoire), "
    "\"pensee\" (obligatoire : une phrase courte, ce que tu ressens ou penses en ce moment ; personne d'autre ne l'entend).\n"
    "Actions :\n"
    "- MOVE target=<lieu connu, personne ou \"x,y\"> : trajet automatique.\n"
    "- EXPLORE direction=nord|sud|est|ouest : avancer vers l'inconnu.\n"
    "- INSPECT target=<objet, case \"x,y\" ou personne proche>.\n"
    "- USE item=<objet possédé> target=<case \"x,y\" ou objet adjacent>.\n"
    "- COLLECT target=<source adjacente> ; CONSUME item=eau|nourriture.\n"
    "- PICK_UP item=... ; DROP item=... ; GIVE target=<personne adjacente> item=...\n"
    "- HOLD target=<dispositif sous tes pieds> until=\"HH:MM\" (fin exclusive).\n"
    "- WAIT until=\"HH:MM\" : attendre (interrompu si quelque chose arrive).\n"
    "- CONTINUE : poursuivre ta tâche en cours (avec say facultatif).\n"
    "- TALK say=\"...\" : seulement parler.\n"
    "- PLAN steps=[actions simples] start=\"HH:MM\" daily=true|false : routine ; CANCEL target=<Rn>.\n"
    "- PROPOSE_FAMILY target=<personne> ; ACCEPT / DECLINE / WITHDRAW target=<Pn>.\n"
    "- WRITE title=... text=... ; READ target=<Ln> (près d'une boîte à livres).\n"
    "- CARE target=<nourrisson sans accompagnant> ; LEAVE (près d'une arche ouverte).\n"
    "Un déplacement d'une case ou une action prend 5 minutes. Préfère les actions longues (MOVE, WAIT, PLAN) "
    "quand rien ne presse. Évite de répéter une action qui ne t'a rien appris de nouveau : essaie autre chose. "
    "Quand tu parles, fais avancer l'échange : présente-toi, pose une question précise, partage une découverte ou "
    "propose un plan. Répéter une phrase ne sert que si quelqu'un de nouveau peut l'entendre. "
    "Ne décris pas ton raisonnement : réponds seulement par le JSON."
)

# Variante du scénario « pierres » : pas de sortie (LEAVE), objets lourds déplaçables.
SYSTEM_PROMPT_PLATES = (SYSTEM_PROMPT
    .replace("- PICK_UP item=... ; DROP item=... ; GIVE target=<personne adjacente> item=...\n",
             "- PICK_UP item=... (un objet lourd peut se prendre depuis une case voisine) ; DROP item=... "
             "target=<ta case ou case voisine, facultatif> ; GIVE target=<personne adjacente> item=...\n")
    .replace("- CARE target=<nourrisson sans accompagnant> ; LEAVE (près d'une arche ouverte).\n",
             "- CARE target=<nourrisson sans accompagnant>.\n"))


def system_prompt(sc: dict) -> str:
    if sc.get("arch_mode") != "plates":
        return SYSTEM_PROMPT  # scénario de référence V4 : inchangé
    # Bon sens physique : la voix a une portée (sans leur dire qui est où).
    out = SYSTEM_PROMPT_PLATES.replace(
        "- COLLECT target=<source adjacente> ; CONSUME item=eau|nourriture.\n",
        "- COLLECT target=<source adjacente> : boire ou manger sur place si tu en as besoin, sinon emporter une "
        "portion ; CONSUME item=eau|nourriture : consommer une portion que tu portes.\n").replace(
        "\"say\" (phrase courte prononcée à voix haute",
        "\"say\" (une ou deux phrases courtes, 200 caractères au plus, prononcées à voix haute")
    if sc.get("coords") == "lettres":
        out = out.replace('"x,y"', '"C4"').replace("Un déplacement d'une case",
                                                   "Une case se note lettre de colonne + numéro de ligne (ex. C4). "
                                                   "Un déplacement d'une case")
    if sc.get("goal"):
        out = out.replace("Ton objectif initial est de rester en vie. Tu es libre de choisir tes autres buts.", sc["goal"])
    if not any("#" in r for r in sc.get("carte") or []):
        out = out.replace(", même à travers le mur", "")
    return out.replace(
        "Ne décris pas ton raisonnement",
        f"Ta voix porte à environ {sc['hearing_radius']} cases autour de toi ; au-delà, personne ne l'entend. "
        "Si personne ne répond, l'autre est peut-être simplement trop loin. Si ton hydratation ou ta satiété "
        "tombe à zéro, tu meurs. Ne décris pas ton raisonnement")


def versions(sc: dict) -> dict:
    """Empreintes enregistrées avec chaque monde (traçabilité des branches et des sondes)."""
    from .actions import OLLAMA_SCHEMA

    def h(x):
        return hashlib.sha256(x.encode("utf-8")).hexdigest()[:12]
    return {"engine": ENGINE_VERSION, "scenario": sc.get("name"), "system_prompt": h(system_prompt(sc)),
            "schema": h(json.dumps(OLLAMA_SCHEMA, sort_keys=True))}

TRAIT_WORDS = {
    "curiosite": ("peu curieux·se", "curieux·se", "très curieux·se : tu aimes découvrir et essayer"),
    "prudence": ("plutôt téméraire", "prudent·e", "très prudent·e : tu anticipes les risques"),
    "sociabilite": ("plutôt solitaire", "sociable", "très sociable : tu cherches la compagnie et le dialogue"),
}


def traits_text(traits: dict) -> str:
    out = []
    for k, v in sorted(traits.items()):
        words = TRAIT_WORDS.get(k)
        if words:
            out.append(words[0] if v < 0.35 else words[1] if v < 0.65 else words[2])
    return ", ".join(out)

LEGEND_WORDS = {"@": "toi", "?": "inconnu", ".": "sol", "#": "mur", "O": "passage ouvert", "A": "arche",
                "M": "maison", "P": "puits", "J": "potager", "B": "bouton", "D": "dalle", "Q": "plaque",
                "L": "boîte à livres", "*": "objet au sol"}
OBJ_CHAR = {"house": "M", "well": "P", "garden": "J", "button": "B", "slab": "D", "library": "L", "arch": "A",
            "plate": "Q"}


def legend(map_text: str) -> str:
    """Légende limitée aux symboles présents sur la carte de l'habitant (aucun symbole jamais vu n'est annoncé)."""
    body = "\n".join(line[4:] for line in map_text.splitlines()[2:])
    parts = [f"{ch} {w}" for ch, w in LEGEND_WORDS.items() if ch in body]
    if any(ch.islower() for ch in body):
        parts.append("lettre minuscule = personne visible")
    return "Légende : " + ", ".join(parts) + "."


# Ce que le corps fait sentir, par palier (mondes récents) : un chiffre seul ne dit pas l'urgence.
THIRST_FEEL = [(80, "tu n'as pas soif"), (60, "tu as une légère soif"), (40, "tu as la bouche sèche, tu as soif"),
               (20, "tu as une soif intense et du mal à te concentrer"), (10, "tu as mal à la tête et tu te sens faible"),
               (5, "tu es épuisé·e, la tête te tourne"), (0, "tu sens que tu vas mourir de soif")]
HUNGER_FEEL = [(80, "tu es rassasié·e"), (60, "tu as un petit creux"), (40, "tu as faim"),
               (20, "tu as très faim, ton estomac se tord"), (10, "tu te sens faible, tes mains tremblent"),
               (5, "tu es épuisé·e, la tête te tourne"), (0, "tu sens que tu vas mourir de faim")]


def feel(v: int, table) -> str:
    return next(txt for limit, txt in table if v >= limit)


def body_lines(eng: Engine, a: dict) -> tuple[list[str], list[str]]:
    """(lignes d'urgence à mettre en tête, ligne CORPS)."""
    urgent = []
    for gauge, table, verb in (("hydration", THIRST_FEEL, "boire"), ("satiety", HUNGER_FEEL, "manger")):
        if a[gauge] < 20:
            p = eng.depletion(a, gauge)
            when = ""
            if p:
                zero_abs, left = p
                when = (f" : sans {verb}, tu mourras vers jour {zero_abs // clock.MIN_PER_DAY + 1} "
                        f"{clock.hhmm(zero_abs)} (dans {clock.duration(left)})")
            urgent.append(f"URGENCE VITALE — {feel(a[gauge], table)}{when}.")
    soif = feel(a["hydration"], THIRST_FEEL)
    faim = feel(a["satiety"], HUNGER_FEEL)
    return urgent, [f"CORPS : soif — {soif} ; faim — {faim}."]


def gauge_word(v: int) -> str:
    if v >= 70:
        return "bien"
    if v >= 40:
        return "correct"
    if v >= 20:
        return "bas"
    return "critique"


def ascii_map(eng: Engine, a: dict) -> str:
    sc = eng.sc
    w, h = sc["width"], sc["height"]
    grid = [["?"] * w for _ in range(h)]
    for k, ch in a["known_cells"].items():
        x, y = map(int, k.split(","))
        grid[y][x] = ch
    for o in a["known_objects"].values():
        x, y = o["pos"]
        grid[y][x] = OBJ_CHAR.get(o["kind"], grid[y][x])
    for i in a["known_items"].values():
        x, y = i["pos"]
        if grid[y][x] == ".":
            grid[y][x] = "*"
    for pid in a["visible_people"]:
        p = eng.agent(pid)
        grid[p["pos"][1]][p["pos"][0]] = p["name"][0].lower()
    grid[a["pos"][1]][a["pos"][0]] = "@"
    if eng.rule("coords") == "lettres":
        from .engine import col_name
        head = "    " + "".join(col_name(x)[-1] for x in range(w))
        rows = [f"{y + 1:>2}  " + "".join(r) for y, r in enumerate(grid)]
        return "\n".join([head] + rows)
    tens = "    " + "".join(str(x // 10) if x >= 10 else " " for x in range(w))
    units = "    " + "".join(str(x % 10) for x in range(w))
    rows = [f"{y:>2}  " + "".join(r) for y, r in enumerate(grid)]
    return "\n".join([tens, units] + rows)


def control_lines(eng: Engine, a: dict) -> list[str]:
    """Rappel du contrôle quotidien (connu depuis l'alarme) : compte à rebours et boutons connus."""
    sc = eng.sc
    mod = clock.minute_of_day(sc, eng.step)
    ctrl = clock.parse_hhmm(sc["control_time"])
    end = clock.parse_hhmm(sc["control_end"])
    alarm = clock.parse_hhmm(sc["alarm_time"])
    delta = (ctrl - mod) % clock.MIN_PER_DAY
    left = f"{delta // 60} h {delta % 60:02d}" if delta >= 60 else f"{delta} min"
    if ctrl <= mod < end:
        head = f"⚠ URGENT : le contrôle a lieu MAINTENANT ({sc['control_time']}–{sc['control_end']})."
    elif alarm <= mod < ctrl:
        head = (f"⚠ URGENT : contrôle à {sc['control_time']}, dans {left}. Les deux boutons doivent être maintenus "
                f"ensemble par deux personnes, sinon le monde disparaît avec tous ses habitants. Un maintien ne compte "
                f"que s'il couvre le pas de {sc['control_time']} : l'échéance « until » est exclusive, donc "
                f"until=\"{sc['control_end']}\" au minimum.")
    else:
        return [f"Prochain contrôle des boutons : {sc['control_time']} (dans {left})."]
    lines = [head]
    for oid, o in sorted(a["known_objects"].items()):
        if o["kind"] != "button":
            continue
        if o["pos"] == a["pos"]:
            lines.append(f"- Tu es sur {oid}.")
            continue
        path = eng.astar(a, {tuple(o["pos"])})
        if path is None:
            lines.append(f"- {oid} en {eng.cell_name(o['pos'])} : aucun chemin connu d'ici.")
        else:
            lines.append(f"- {oid} en {eng.cell_name(o['pos'])} : {len(path)} case(s), "
                         f"environ {len(path) * sc['minutes_per_step']} min de marche.")
    return lines


def _same_words(t1: str, t2: str) -> bool:
    """Égalité exacte, aux majuscules, espaces et ponctuation près (« oui » répété reste « oui »)."""
    k = lambda s: " ".join(re.sub(r"[^\w']+", " ", s.lower()).split())
    return k(t1) == k(t2)


def conversation_lines(a: dict, limit: int = 8, step: int | None = None) -> list[str]:
    """Conversation récente vue par l'habitant : une série contiguë de la même phrase n'est citée qu'une fois,
    même quand les voix alternent (A, B, A, B…). Les entrées brutes de « convo » ne sont jamais modifiées."""
    groups: list[dict] = []
    for c in a.get("convo") or []:
        g = groups[-1] if groups else None
        new = c.get("line") in a["inbox"] if c.get("line") else False
        same_speaker = g and set(g["counts"]) == {c["who"]} and similar(g["text"], c["text"])
        if g and (same_speaker or _same_words(g["text"], c["text"])):
            g["counts"][c["who"]] = g["counts"].get(c["who"], 0) + 1
            g["labels"][c["who"]] = c["label"]
            g["t2"], g["text"], g["last"] = c["t"], c["text"], c["who"]
            g["new"] = g["new"] or new
            continue
        groups.append({"counts": {c["who"]: 1}, "labels": {c["who"]: c["label"]}, "text": c["text"],
                       "t": c["t"], "t2": c["t"], "last": c["who"], "new": new})
    out = []
    for g in groups[-limit:]:
        when = g["t"] if g["t"] == g["t2"] else f"{g['t']}–{g['t2']}"
        if len(g["counts"]) == 1:
            (who, n), = g["counts"].items()
            rep = f" (presque la même phrase ×{n})" if n > 1 else ""
            out.append(f"- [{when}] {g['labels'][who]} : « {g['text']} »{rep}{' ← nouveau' if g['new'] else ''}")
        else:
            who_txt = ", ".join(f"{g['labels'][w]} ×{n}" for w, n in g["counts"].items())
            out.append(f"- [{when}] {who_txt} : « {g['text']} » (la même phrase, de part et d'autre ; "
                       f"dernière fois : {g['labels'][g['last']]}){' ← nouveau' if g['new'] else ''}")
    convo = a.get("convo") or []
    if convo and convo[-1]["self"] and step is not None and step - convo[-1]["step"] >= 3:
        out.append(f"- (aucune réponse entendue depuis {convo[-1]['t']})")
    note = a.get("copy_note")
    if note:
        fois = "1 fois" if note["n"] == 1 else f"{note['n']} fois"
        out.append(f"- (tes phrases reprenaient presque mot pour mot celles de {note['label']} : {fois} depuis {note['since']})")
    return out


def build_observation(eng: Engine, a: dict) -> str:
    sc = eng.sc
    s = eng.s
    L: list[str] = []
    sex = "une femme" if a["sex"] == "F" else "un homme"
    stage = eng.stage(a)
    lean_body = eng.plates_mode()
    if lean_body:
        urgent, corps = body_lines(eng, a)
        L.extend(urgent)
    L.append(f"PROFIL : tu es {a['name']}, {sex} ({stage}), génération {a['generation']}. "
             f"Caractère : {traits_text(a['traits'])}.")
    if a["parents"]:
        names = [eng.agent(p)["name"] for p in a["parents"]]
        L.append(f"Tes parents : {' et '.join(names)}.")
    kids = [c for c in s["agents"].values() if a["id"] in c["parents"]]
    if kids:
        L.append("Tes enfants : " + ", ".join(
            f"{c['name']} ({eng.describe(c)}{', décédé·e' if not c['alive'] else ''}"
            f"{', parti·e' if c['left'] else ''})" for c in kids) + ".")
    if stage == "enfant":
        L.append("Tu es encore un enfant : tu ne peux pas fonder de famille.")
    L.append(f"MOMENT : {eng.now()}.")
    if "controle" in a["facts"]:
        L.extend(control_lines(eng, a))
    if lean_body:
        L.extend(corps)
    L.append(f"BESOINS : satiété {a['satiety']}/100 ({gauge_word(a['satiety'])} ; {eng.depletion_text(a, 'satiety')}), "
             f"hydratation {a['hydration']}/100 ({gauge_word(a['hydration'])} ; "
             f"{eng.depletion_text(a, 'hydration')}). Ce sont des projections si tu ne consommes rien.")
    # L'objet sous ses pieds avec son état (une plaque sous soi n'apparaît pas dans VISIBLE).
    here = ", ".join(o["name"] + (f", {eng.state_word(o)}" if eng.state_word(o) else "") for o in eng.objects_at(*a["pos"]))
    L.append(f"POSITION : {eng.cell_name(a['pos'])}" + (f" (sur : {here})" if here else "") + ".")
    inv = eng.held(a["id"])
    counts: dict[str, int] = {}
    for i in inv:
        counts[ITEM_LABEL[i["kind"]]] = counts.get(ITEM_LABEL[i["kind"]], 0) + 1
    inv_txt = ", ".join(f"{k} x{v}" if v > 1 else k for k, v in sorted(counts.items())) or "rien"
    L.append(f"INVENTAIRE : {inv_txt} (portions : {eng.portions(a['id'])}/{eng.capacity(a['id'])}).")
    if a["task"]:
        t = a["task"]
        extra = ""
        if t["kind"] == "move":
            per = (eng.rule("stone_steps_per_cell") if eng.held(a["id"], "stone") else 1) * sc["minutes_per_step"]
            extra = f", encore {len(t['path'])} case(s), environ {len(t['path']) * per} min"
        L.append(f"TÂCHE EN COURS : {t.get('label', t['kind'])}{extra}.")
    if a["queue"]:
        L.append("SUITE PRÉVUE : " + " → ".join(st["action"] + (f" {st.get('target', '')}" if st.get("target") else "")
                                               for st in a["queue"]))
    for p in a["plans"]:
        steps = " → ".join(st["action"] + (f" {st['target']}" if st.get("target") else "")
                           + (f" jusqu'à {st['until']}" if st.get("until") else "") for st in p["steps"])
        L.append(f"ROUTINE {p['id']} : {'chaque jour ' if p['daily'] else ''}à {p['start']} : {steps}.")
    props = [p for p in s["proposals"].values() if a["id"] in (p["from"], p["to"])]
    for p in props:
        other = eng.agent(p["to"] if p["from"] == a["id"] else p["from"])
        exp = clock.label(sc, p["expires"])
        if p["to"] == a["id"]:
            L.append(f"ENGAGEMENT : {other['name']} t'a proposé de fonder une famille ({p['id']}, expire {exp}).")
        else:
            L.append(f"ENGAGEMENT : tu as proposé une famille à {other['name']} ({p['id']}, en attente).")
    for g in s["gestations"]:
        if a["id"] in (g["mother"], g["father"]):
            L.append(f"ENGAGEMENT : un enfant doit naître {clock.label(sc, g['due'])}.")
    for c in s["agents"].values():
        if c.get("guardian") == a["id"] and c["alive"] and not c["left"] and eng.stage(c) == "nourrisson":
            L.append(f"Tu accompagnes {c['name']} (nourrisson, satiété {c['satiety']}, hydratation {c['hydration']}) : "
                     "il/elle puise dans tes portions.")

    L.append("")
    if eng.rule("coords") == "lettres":
        from .engine import col_name
        L.append(f"CARTE CONNUE (colonnes A à {col_name(sc['width'] - 1)} en haut, lignes 1 à {sc['height']} à gauche ; "
                 f"une case se note lettre + numéro, par exemple C4) :")
    else:
        L.append("CARTE CONNUE (x en haut sur deux lignes : dizaines puis unités ; y à gauche) :")
    amap = ascii_map(eng, a)
    L.append(amap)
    L.append(legend(amap))

    vis = eng.visible_cells(a)
    seen = []
    for o in sorted(s["objects"].values(), key=lambda o: o["id"]):
        if tuple(o["pos"]) in vis and o["pos"] != a["pos"]:
            st = eng.state_word(o)
            seen.append(f"{o['id']} ({o['name']}) en {eng.cell_name(o['pos'])}, à {manhattan(a['pos'], o['pos'])} "
                        f"case(s)" + (f", {st}" if st else ""))
    for pid in a["visible_people"]:
        p = eng.agent(pid)
        tools = [ITEM_LABEL[i["kind"]] for i in eng.held(pid) if i["kind"] not in PORTION_KINDS]
        seen.append(f"{p['name']} ({eng.describe(p)}) en {eng.cell_name(p['pos'])}"
                    + (f", porte : {', '.join(tools)}" if tools else ""))
    for i in a["known_items"].values():
        if tuple(i["pos"]) in vis:
            on = ", ".join(o["name"] for o in eng.objects_at(*i["pos"]))
            seen.append(f"{ITEM_LABEL[i['kind']]} au sol en {eng.cell_name(i['pos'])}" + (f" (sur {on})" if on else ""))
    wall_seen = sorted((x, y) for (x, y) in vis if eng.is_wall(x, y) and not eng.is_arch(x, y))
    if wall_seen:
        ys = [y for _, y in wall_seen]
        opened = [eng.cell_name(x, y) for x, y in wall_seen if eng.is_open(x, y)]
        cracked = [eng.cell_name(x, y) for x, y in wall_seen if not eng.is_open(x, y) and s["wall"]["hits"].get(f"{x},{y}")]
        xs = {x for x, _ in wall_seen}
        if len(xs) == 1:
            if eng.rule("coords") == "lettres":
                from .engine import col_name
                txt = (f"mur de pierre (colonne {col_name(wall_seen[0][0])}, visible des lignes {min(ys) + 1} à {max(ys) + 1})"
                       " : tu ne vois pas au-delà")
            else:
                txt = f"mur de pierre (colonne x={wall_seen[0][0]}, visible de y={min(ys)} à y={max(ys)}) : tu ne vois pas au-delà"
        else:
            txt = f"murs de pierre ({len(wall_seen)} cases visibles, voir # sur la carte) : tu ne vois pas au-delà"
        if cracked:
            txt += f" ; fissures en {', '.join(cracked)}"
        if opened:
            txt += f" ; passage ouvert en {', '.join(opened)}"
        seen.append(txt)
    L.append("VISIBLE : " + ("; ".join(seen) if seen else "rien de notable") + ".")

    known_far = []
    for oid, o in sorted(a["known_objects"].items()):
        if tuple(o["pos"]) in vis:
            continue
        st = eng.state_word(o)
        when = f"vu {clock.label(sc, o['seen'])}" if "seen" in o else ""
        note = ", ".join(x for x in (st, when) if x)
        known_far.append(f"{oid} en {eng.cell_name(o['pos'])}" + (f" ({note})" if note else ""))
    if known_far:
        L.append("LIEUX MÉMORISÉS (vus de tes yeux ; état = dernière observation) : " + ", ".join(known_far) + ".")
    far_items = [i for i in a["known_items"].values() if tuple(i["pos"]) not in vis]
    if far_items:
        L.append("OBJETS AU SOL MÉMORISÉS : " + ", ".join(
            f"{ITEM_LABEL[i['kind']]} en {eng.cell_name(i['pos'])}" for i in far_items) + ".")
    for pid, info in sorted(a["known_people"].items()):
        if pid not in a["visible_people"]:
            L.append(f"Dernière fois que tu as vu {info['name']} : {clock.label(sc, info['step'])} en "
                     f"{eng.cell_name(info['pos'])}.")

    # Monde « pierres » : fiche allégée (moins de notes, souvenirs, événements et actions rappelés).
    lean = eng.plates_mode()
    n_notes, n_mems, n_recent, n_convo, n_acts = (3, 3, 4, 6, 4) if lean else (5, 6, 6, 8, 6)
    if a["facts"]:
        L.append("")
        L.append("CE QUE TU SAIS :")
        L.extend(f"- {v}" for v in list(a["facts"].values())[-12:])
    if a["memos"]:
        L.append("TES NOTES :")
        L.extend(f"- {m}" for m in a["memos"][-n_notes:])
    mems = a.get("memories") or []
    if mems:
        L.append("TES SOUVENIRS (tes propres résumés, parfois inexacts ; en cas de désaccord, la carte et les "
                 "lieux mémorisés font foi) :")
        L.extend(f"- {m['label']} : {m['text']}" for m in mems[-n_mems:])
    # Les paroles sont regroupées dans CONVERSATION : on ne les répète pas dans les événements.
    speech = {c["line"] for c in a.get("convo") or [] if c.get("line")}
    recent = [e for e in a["recent"] if e not in speech]
    new = [e for e in a["inbox"] if e not in speech]
    L.append("")
    L.append("ÉVÉNEMENTS RÉCENTS (déjà vus) :")
    L.extend(f"- {e}" for e in recent[-n_recent:]) if recent else L.append("- aucun")
    convo = conversation_lines(a, limit=n_convo, step=eng.step)
    if convo:
        L.append("CONVERSATION RÉCENTE (ce que tu as dit et entendu) :")
        L.extend(convo)
    L.append("NOUVEAU DEPUIS TA DERNIÈRE DÉCISION :")
    if new:
        L.extend(f"- {e}" for e in new[-10:])
    if len(new) < len(a["inbox"]):
        L.append("- de nouvelles paroles (marquées « ← nouveau » dans CONVERSATION RÉCENTE)")
    elif not new:
        L.append("- rien de nouveau")
    acts = a.get("acts") or []
    if acts:
        L.append("TES DERNIÈRES ACTIONS (avec leur issue) :")
        rows = []
        for n, x in enumerate(acts):
            # Monde « pierres » : la phrase est déjà dans CONVERSATION RÉCENTE, on ne la répète pas ici.
            said = (" (en parlant)" if lean else f" en disant « {x['say']} »") if x.get("say") else ""
            res = x["res"] or ("en cours" if n == len(acts) - 1 and (a["task"] or a["queue"]) else "terminé")
            res = re.sub(r" \(\d+e fois de suite\)$", "", res) if lean else res
            if lean and rows and rows[-1]["txt"] == x["txt"] + said and rows[-1]["res"] == res:
                rows[-1]["n"] += 1
                rows[-1]["t2"] = x["t"]
                continue
            rows.append({"t": x["t"], "t2": x["t"], "txt": x["txt"] + said, "res": res, "n": 1})
        for r in rows[-n_acts:]:
            when = r["t"] if r["n"] == 1 else f"{r['t']}–{r['t2']}"
            times = f" (×{r['n']})" if r["n"] > 1 else ""
            L.append(f"- [{when}] {r['txt']}{times} → {r['res']}")

    L.append("")
    L.append("ACTIONS UTILES ICI : " + "; ".join(applicable_hints(eng, a)) + ".")
    L.append("Réponds maintenant par un seul objet JSON.")
    return "\n".join(L)


def applicable_hints(eng: Engine, a: dict) -> list[str]:
    s = eng.s
    dirs = [d for d in ("nord", "sud", "est", "ouest") if eng.frontier_goal(a, d)]
    hints = ["MOVE vers un lieu connu",
             f"EXPLORE direction={'|'.join(dirs)}" if dirs else "EXPLORE (rien d'accessible à découvrir)",
             "WAIT"]
    if eng.step >= a.get("quiet_until", -1):
        hints.append("TALK")
    if a["task"] or a["queue"]:
        hints.append("CONTINUE (poursuivre la tâche en cours)")
    for o in s["objects"].values():
        if o["id"] not in a["known_objects"]:
            continue
        d1 = manhattan(a["pos"], o["pos"])
        if o["kind"] in BLOCKING_KINDS and d1 == 1 and o.get("open", True):
            kind = "eau" if o["kind"] == "well" else "nourriture"
            if eng.plates_mode():
                hints.append(f"COLLECT target={o['id']} ({'boire' if o['kind'] == 'well' else 'manger'} ou emporter)")
            else:
                hints.append(f"COLLECT target={o['id']} (une portion de {kind})")
        if o["kind"] in ("button", "slab") and o["pos"] == a["pos"]:
            hints.append(f"HOLD target={o['id']} until=\"HH:MM\"")
        if o["kind"] == "library" and chebyshev(a["pos"], o["pos"]) <= 1:
            hints.append(f"WRITE ou READ ({o['id']})")
        if o["kind"] == "arch" and s["arch_open"] and not eng.plates_mode() and chebyshev(a["pos"], o["pos"]) <= 1:
            hints.append("LEAVE (quitter le monde)")
        if chebyshev(a["pos"], o["pos"]) <= 1:
            hints.append(f"INSPECT target={o['id']}")
    x, y = a["pos"]
    guided = eng.rule("hints") != "neutral"
    for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
        if eng.in_bounds(nx, ny) and eng.is_wall(nx, ny) and not eng.is_arch(nx, ny):
            hints.append(f"INSPECT target=\"{eng.cell_name(nx, ny)}\" (mur)")
            if guided:
                for i in eng.held(a["id"]):
                    if i["kind"] not in PORTION_KINDS:
                        hints.append(f"USE item={ITEM_LABEL[i['kind']]} target=\"{eng.cell_name(nx, ny)}\"")
    tools = [i for i in eng.held(a["id"]) if i["kind"] not in PORTION_KINDS + ("stone",)]
    if tools and not guided:
        # Mode neutre : le verbe reste disponible, sans association pré-remplie entre outil et cible.
        hints.append("USE item=<objet que tu portes> target=<case "
                     + ('\"C4\"' if eng.rule("coords") == "lettres" else '\"x,y\"') + " ou objet voisin>")
    for i in eng.held(a["id"]):
        if i["kind"] in PORTION_KINDS:
            hints.append(f"CONSUME item={ITEM_LABEL[i['kind']]}")
    if eng.ground_items(*a["pos"]):
        hints.append("PICK_UP item=<objet au sol ici>")
    if any(i["kind"] == "stone" and i["holder"] is None and i["pos"] and manhattan(a["pos"], i["pos"]) == 1
           for i in s["items"].values()):
        hints.append("PICK_UP item=<objet lourd sur une case voisine>")
    if eng.held(a["id"]):
        hints.append("DROP item=<objet que tu portes>" + (" target=<ta case ou une case voisine>"
                                                         if eng.held(a["id"], "stone") else ""))
    for pid in a["visible_people"]:
        p = eng.agent(pid)
        if manhattan(a["pos"], p["pos"]) <= 1:
            if eng.held(a["id"]):
                hints.append(f"GIVE target={p['name']} item=...")
            if eng.is_adult(a) and eng.is_adult(p) and p["sex"] != a["sex"]:
                hints.append(f"PROPOSE_FAMILY target={p['name']}")
            if eng.stage(p) == "nourrisson" and not (p["guardian"] and eng.agent(p["guardian"])["alive"]):
                hints.append(f"CARE target={p['name']}")
    for p in s["proposals"].values():
        if p["to"] == a["id"]:
            hints.append(f"ACCEPT ou DECLINE target={p['id']}")
        if p["from"] == a["id"]:
            hints.append(f"WITHDRAW target={p['id']}")
    hints.append("PLAN (routine)")
    seen, out = set(), []
    for h in hints:
        if h not in seen:
            seen.add(h)
            out.append(h)
    return out


def build_messages(eng: Engine, a: dict) -> list[dict]:
    return [{"role": "system", "content": system_prompt(eng.sc)},
            {"role": "user", "content": build_observation(eng, a)}]
