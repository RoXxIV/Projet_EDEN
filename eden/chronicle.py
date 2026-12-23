"""Chroniqueur hors jeu : résume une journée à partir du journal administrateur.

Il n'agit jamais sur le monde et rien de ce qu'il écrit n'est transmis aux habitants.
"""
from __future__ import annotations

from .ollama import OllamaClient

SYSTEM = (
    "Tu es le chroniqueur extérieur d'une petite simulation. Des habitants vivent dans un monde coupé par un mur ; "
    "tu lis le journal brut d'une journée et tu en écris la chronique. Écris en français, au passé, en 5 à 8 "
    "phrases sobres. Cite entre guillemets une ou deux paroles ou pensées marquantes. Distingue ce qui a été dit "
    "à voix haute (paroles) de ce qui a été seulement pensé (pensées privées). N'invente rien qui ne figure pas "
    "dans le journal. Termine par une phrase sur la situation à la fin de la période (besoins, dangers, liens)."
)

IMPORTANT = {"monde", "jalon", "breche", "controle", "alarme", "naissance", "deces", "victoire", "arche", "sortie",
             "fin", "famille", "don", "livre", "age", "penurie"}
DIALOGUE = {"parole", "pensee"}
SKIP = {"collecte", "consommation", "soin", "objet"}
MAX_CHARS = 9000


def digest(events: list[dict]) -> str:
    """Condense les événements d'une journée pour tenir dans le contexte du modèle."""
    lines = []
    counts: dict[str, int] = {}
    for e in events:
        if e["type"] in SKIP:
            counts[e["type"]] = counts.get(e["type"], 0) + 1
            continue
        lines.append((e["type"], f"[{e['time']}] ({e['type']}) {e['text']}"))
    text = "\n".join(t for _, t in lines)
    if len(text) > MAX_CHARS:
        keep = [t for k, t in lines if k in IMPORTANT]
        others = [t for k, t in lines if k not in IMPORTANT]
        budget = MAX_CHARS - sum(len(t) + 1 for t in keep)
        step = max(1, len(others) * 120 // max(budget, 1))
        sampled = others[::step]
        merged = sorted(keep + sampled, key=lambda t: t[1:6])
        text = "\n".join(merged)[:MAX_CHARS]
    if counts:
        text += "\n(Actions de routine non détaillées : " + ", ".join(f"{k} ×{v}" for k, v in counts.items()) + ")"
    return text


def summarize(client: OllamaClient, label: str, events: list[dict], population: str) -> dict:
    body = digest(events)
    if not body.strip():
        return {"text": "Rien de notable dans le journal pour cette période.", "latency": 0.0}
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"Période : {label}.\nHabitants : {population}.\n\nJournal :\n{body}\n\n"
                                            "Écris maintenant la chronique."}]
    r = client.chat(messages, None, options={"num_predict": 500, "temperature": 0.5}, think=False)
    text = r["content"].strip()
    return {"text": text, "latency": r["latency"]}
