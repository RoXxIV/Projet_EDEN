"""Mémoire des habitants : le carnet brut d'une période devient un souvenir court.

Le carnet (a["day_log"]) contient uniquement ce que l'habitant a lui-même perçu, fait, dit ou pensé.
Le souvenir est écrit à la première personne et réinjecté dans ses prochaines observations
(section « TES SOUVENIRS »). Rien ne vient de la mémoire d'un autre habitant ni du journal administrateur.
"""
from __future__ import annotations

from . import clock

PERIODS = ((0, "la nuit"), (360, "le matin"), (720, "l'après-midi"), (1080, "la soirée"))
PERIOD_MINUTES = 360
KEEP = 12
MAX_CHARS = 520

SYSTEM = (
    "Tu es la mémoire d'un habitant. On te donne ses faits sûrs et son carnet brut d'une période. Chaque ligne "
    "du carnet a un niveau : « Observé » et « Perçu » sont des faits ; « Entendu » est une parole d'autrui, vraie "
    "ou fausse ; « Je pense » est une interprétation ; « J'essaie : X → issue » est une tentative et son "
    "résultat (sans « → », elle n'a pas abouti : ne la présente pas comme faite). Écris le souvenir qu'il en "
    "garde, à la première personne (« j'ai… »), en français, en 2 à 4 phrases, 400 caractères au plus. Garde "
    "ce qui compte pour la suite : lieux et objets découverts, voix rencontrées et ce qu'elles ont dit (en "
    "précisant que c'est entendu), ce qui a marché ou échoué, questions restées sans réponse. Ne contredis "
    "jamais les faits sûrs : ne dis pas que tu ignores un lieu qui y figure. Résume les répétitions en une "
    "fois. N'invente rien. Réponds seulement par le souvenir, sans titre."
)


def facts(engine, a: dict) -> str:
    """Faits sûrs : ce que l'habitant a vu de ses yeux (positions et derniers états observés)."""
    lines = []
    for oid, o in sorted(a.get("known_objects", {}).items()):
        st = engine.state_word(o)
        lines.append(f"- {o['name']} en {engine.cell_name(o['pos'])}" + (f" ({st} lors de ta dernière observation)"
                                                                       if st else ""))
    for pid, p in sorted(a.get("known_people", {}).items()):
        lines.append(f"- tu as vu {p['name']} ({p['desc']}), la dernière fois en {engine.cell_name(p['pos'])}")
    return "\n".join(lines) or "- aucun"


def period_label(sc: dict, step: int) -> str:
    """Nom de la période qui se termine juste avant ce pas (ex. « jour 2, le matin »)."""
    last = max(step - 1, 0)
    mod = clock.minute_of_day(sc, last)
    name = [n for start, n in PERIODS if mod >= start][-1]
    return f"jour {clock.day(sc, last)}, {name}"


def is_boundary(sc: dict, step: int) -> bool:
    return step > 0 and clock.minute_of_day(sc, step) % PERIOD_MINUTES == 0


def carnet(a: dict) -> str:
    lines = []
    for e in a.get("day_log") or []:
        n = e.get("n", 1)
        lines.append(f"[{e['t']}] {e['text']}" + (f" (×{n})" if n > 1 else ""))
    text = "\n".join(lines)
    return text[-6000:]


def mechanical(a: dict) -> str:
    """Souvenir sans modèle (tests, contrôleurs factices) : les dernières lignes du carnet."""
    items = [e["text"] for e in (a.get("day_log") or [])][-3:]
    return (" ; ".join(items))[:MAX_CHARS] or "Rien de notable."


def clip(text: str) -> str:
    """Coupe proprement à la dernière phrase complète sous la limite."""
    if len(text) <= MAX_CHARS:
        return text
    cut = text[:MAX_CHARS]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:end + 1] if end > MAX_CHARS // 2 else cut.rsplit(" ", 1)[0] + "…"


def consolidate(engine, client=None, log=print) -> int:
    """Condense le carnet de chaque habitant en souvenir. Renvoie le nombre de souvenirs écrits."""
    s, sc = engine.s, engine.sc
    if s.get("memory_step") == s["step"]:
        return 0
    label = period_label(sc, s["step"])
    written = 0
    for a in engine.residents():
        if engine.stage(a) == "nourrisson" or not a.get("day_log"):
            a["day_log"] = []
            continue
        if client is None:
            text = mechanical(a)
        else:
            sex = "une femme" if a["sex"] == "F" else "un homme"
            messages = [{"role": "system", "content": SYSTEM},
                        {"role": "user", "content": f"Habitant : {a['name']}, {sex}. Période : {label}.\n\n"
                                                    f"Faits sûrs (vus de ses yeux) :\n{facts(engine, a)}\n\n"
                                                    f"Carnet :\n{carnet(a)}\n\nÉcris maintenant son souvenir."}]
            r = client.chat(messages, None, options={"num_predict": 220, "temperature": 0.3}, think=False)
            text = clip(" ".join(r["content"].split()))
        mems = a.setdefault("memories", [])
        mems.append({"label": label, "text": text, "step": s["step"]})
        del mems[:-KEEP]
        a["day_log"] = []
        written += 1
    s["memory_step"] = s["step"]
    return written
