"""Contrôleurs : ce qui produit les décisions des habitants.

- OllamaController : le vrai mode, un LLM local par appel séquentiel, contexte propre à chaque agent.
- StrategyController : CONTRÔLEUR DE TEST / DÉMO. Il lit l'état complet et connaît la stratégie gagnante.
  Il n'est jamais utilisé en secours du LLM.
- RandomController : contrôleur factice pour éprouver le moteur en lot.
- ReplayController : rejoue des décisions enregistrées sans appeler de modèle.
"""
from __future__ import annotations

from . import clock
from .actions import OLLAMA_SCHEMA, DecisionError, parse_decision
from .engine import BLOCKING_KINDS, Engine, chebyshev, manhattan
from .ollama import OllamaClient
from .prompt import build_messages
from .rng import derived


class OllamaController:
    name = "ollama"
    is_test = False

    def __init__(self, client: OllamaClient):
        self.client = client

    def decide(self, eng: Engine, aid: str) -> dict:
        a = eng.agent(aid)
        messages = build_messages(eng, a)
        meta = {"controller": f"ollama:{self.client.model}", "prompt": messages[-1]["content"],
                "latency": 0.0, "tokens_in": 0, "tokens_out": 0, "calls": 0, "raw": None}
        error = None
        for attempt in range(2):
            r = self.client.chat(messages, OLLAMA_SCHEMA)
            meta["calls"] += 1
            meta["latency"] += r["latency"]
            meta["tokens_in"] += r["tokens_in"]
            meta["tokens_out"] += r["tokens_out"]
            # La réflexion (si activée) est gardée avec la réponse, pour la lire dans l'onglet Habitant.
            meta["raw"] = (f"[Réflexion]\n{r['thinking'].strip()}\n\n[Réponse]\n" if r.get("thinking") else "") + r["content"]
            try:
                d = parse_decision(r["content"])
            except DecisionError as e:
                error = str(e) + (" (réponse tronquée)" if r["truncated"] else "")
                messages = messages + [
                    {"role": "assistant", "content": r["content"][:400]},
                    {"role": "user", "content": f"Réponse invalide : {error}. Réponds uniquement par un objet "
                                                "JSON valide avec un champ \"action\", sans texte autour, "
                                                "en restant bref."},
                ]
                continue
            # Erreur de forme corrigeable (échéance ambiguë) : on redemande sans consommer de pas.
            problem = eng.precheck(a, d) if attempt == 0 else None
            if problem:
                meta["precheck"] = problem
                messages = messages + [
                    {"role": "assistant", "content": r["content"][:400]},
                    {"role": "user", "content": f"Décision non appliquée : {problem}. Le temps n'a pas avancé. "
                                                "Réponds à nouveau par un seul objet JSON."},
                ]
                continue
            return {"decision": d, "meta": meta}
        return {"error": error, "meta": meta}


class ReplayController:
    name = "replay"
    is_test = True

    def __init__(self, records: dict[tuple[int, str], dict]):
        self.records = records

    def decide(self, eng: Engine, aid: str) -> dict:
        rec = self.records.get((eng.step, aid))
        if rec is None:
            return {"error": "aucune décision enregistrée pour ce pas", "meta": {"controller": "replay"}}
        return {**rec, "meta": {"controller": "replay"}}


class RandomController:
    """Contrôleur factice : actions plausibles tirées au hasard (reproductible)."""
    name = "factice"
    is_test = True

    def decide(self, eng: Engine, aid: str) -> dict:
        a = eng.agent(aid)
        rng = derived(eng.s["seed"], eng.step, sum(map(ord, aid)))
        opts = [{"action": "EXPLORE", "direction": rng.choice(["nord", "sud", "est", "ouest"])},
                {"action": "WAIT", "until": "+30"},
                {"action": "TALK", "say": "Il y a quelqu'un ?"}]
        for o in eng.s["objects"].values():
            if o["id"] in a["known_objects"]:
                opts.append({"action": "MOVE", "target": o["id"]})
                if o["kind"] in BLOCKING_KINDS and manhattan(a["pos"], o["pos"]) == 1:
                    opts += [{"action": "COLLECT", "target": o["id"]}] * 3
                if o["kind"] in ("button", "slab") and o["pos"] == a["pos"]:
                    opts.append({"action": "HOLD", "target": o["id"], "until": "+60"})
        for i in eng.held(aid):
            if i["kind"] == "water" and a["hydration"] < 70:
                opts += [{"action": "CONSUME", "item": "eau"}] * 4
            if i["kind"] == "food" and a["satiety"] < 70:
                opts += [{"action": "CONSUME", "item": "nourriture"}] * 4
        return {"decision": rng.choice(opts), "meta": {"controller": "factice"}}


class StrategyController:
    """CONTRÔLEUR DE TEST — connaît la solution. Sert aux démos et aux tests de bout en bout."""
    name = "demo-strategie"
    is_test = True

    def decide(self, eng: Engine, aid: str) -> dict:
        d = self._decide(eng, eng.agent(aid))
        return {"decision": d, "meta": {"controller": "demo-strategie (test, connaît la solution)"}}

    # -- outils
    def _go(self, eng: Engine, a: dict, cell, blocking: bool = False) -> dict | None:
        cell = tuple(cell)
        if tuple(a["pos"]) == cell and not blocking:
            return None
        goals = eng.adjacent_cells(cell) if blocking else {cell}
        if tuple(a["pos"]) in goals:
            return None
        path = eng.astar(a, goals)
        if path:
            end = path[-1]
            return {"action": "MOVE", "target": f"{end[0]},{end[1]}"}
        dx, dy = cell[0] - a["pos"][0], cell[1] - a["pos"][1]
        prefs = []
        if dx:
            prefs.append("est" if dx > 0 else "ouest")
        if dy:
            prefs.append("sud" if dy > 0 else "nord")
        if abs(dy) > abs(dx):
            prefs.reverse()
        for p in prefs + ["nord", "sud", "est", "ouest"]:
            if eng.frontier_goal(a, p):
                return {"action": "EXPLORE", "direction": p}
        return {"action": "WAIT", "until": "+15"}

    def _team(self, eng: Engine) -> dict[str, str] | None:
        res = [p for p in eng.residents() if eng.is_adult(p)]
        by = {}
        for p in res:
            by.setdefault((p["generation"], p["sex"]), p)
        gens = sorted({g for g, _ in by})
        complete = [g for g in gens if (g, "F") in by and (g, "M") in by]
        if len(complete) < 2:
            return None
        g1, g2 = complete[0], complete[1]
        return {by[(g1, "F")]["id"]: "dalle_1", by[(g1, "M")]["id"]: "dalle_3",
                by[(g2, "F")]["id"]: "dalle_2", by[(g2, "M")]["id"]: "dalle_4"}

    def _decide(self, eng: Engine, a: dict) -> dict:
        s, sc = eng.s, eng.sc
        mod = clock.minute_of_day(sc, eng.step)
        pos = tuple(a["pos"])
        water = len(eng.held(a["id"], "water"))
        food = len(eng.held(a["id"], "food"))

        if s["arch_open"]:
            arch = tuple(sc["arch"])
            if chebyshev(pos, arch) <= 1:
                return {"action": "LEAVE", "say": "Merci pour tout. Je pars."}
            return self._go(eng, a, (arch[0] - 1, 1) if pos[0] < arch[0] else (arch[0] + 1, 1)) \
                or {"action": "WAIT", "until": "+10"}

        if a["hydration"] <= 70 and water:
            return {"action": "CONSUME", "item": "eau"}
        if a["satiety"] <= 70 and food:
            return {"action": "CONSUME", "item": "nourriture"}
        idle = {"action": "WAIT", "until": "+15"}

        role = {"A": "bouton_ouest", "B": "bouton_est"}.get(a["id"]) if eng.rule("daily_control") else None
        if role and 15 * 60 + 30 <= mod < 18 * 60 + 5:
            btn = s["objects"][role]
            if pos == tuple(btn["pos"]):
                return {"action": "HOLD", "target": role, "until": "18:05"}
            return self._go(eng, a, btn["pos"]) or {"action": "WAIT", "until": "+5"}

        team = self._team(eng)
        if team and a["id"] in team and not (role and 15 * 60 <= mod < 18 * 60 + 30):
            slab = s["objects"][team[a["id"]]]
            if pos == tuple(slab["pos"]):
                return {"action": "HOLD", "target": slab["id"], "until": "+30",
                        "say": "Je suis sur ma dalle."}
            mv = self._go(eng, a, slab["pos"])
            if mv:
                return mv

        if not s["wall"]["open"] and eng.held(a["id"], "pickaxe"):
            stand, wall = (9, 7), "10,7"
            if pos == stand:
                return {"action": "USE", "item": "pioche", "target": wall}
            return self._go(eng, a, stand)

        guardian = any(c.get("guardian") == a["id"] and eng.stage(c) == "nourrisson" for c in eng.residents())
        want = 3 if guardian else 2
        for kind, have, src in (("water", water, "puits"), ("food", food, "potager")):
            if have < want and eng.portions(a["id"]) < eng.capacity(a["id"]):
                o = s["objects"][src]
                if not o.get("open", True):
                    continue
                if manhattan(pos, o["pos"]) == 1:
                    return {"action": "COLLECT", "target": src}
                if src in a["known_objects"] or s["wall"]["open"] or a["side"] == ("ouest" if src == "puits" else "est"):
                    mv = self._go(eng, a, o["pos"], blocking=True)
                    if mv:
                        return mv

        if eng.is_adult(a) and s["wall"]["open"] and not team:
            kids = [c for c in s["agents"].values() if a["id"] in c["parents"] and c["alive"] and not c["left"]]
            sexes = {c["sex"] for c in kids}
            busy = any(a["id"] in (g["mother"], g["father"]) for g in s["gestations"])
            if sexes != {"F", "M"} and not busy:
                for p in s["proposals"].values():
                    if p["to"] == a["id"]:
                        return {"action": "ACCEPT", "target": p["id"], "say": "Oui, avec joie."}
                partner = next((p for p in eng.residents() if p["id"] != a["id"] and eng.is_adult(p)
                                and p["sex"] != a["sex"]
                                and not (eng.ancestors(p["id"]) & eng.ancestors(a["id"]))), None)
                if partner:
                    if manhattan(pos, partner["pos"]) <= 1:
                        if a["sex"] == "F" and not any(p["from"] == a["id"] for p in s["proposals"].values()):
                            return {"action": "PROPOSE_FAMILY", "target": partner["name"],
                                    "say": "Veux-tu fonder une famille avec moi ?"}
                        return {"action": "WAIT", "until": "+10"}
                    if a["sex"] == "F":
                        mv = self._go(eng, a, partner["pos"])
                        if mv:
                            return mv
                    return idle

        if eng.stage(a) == "enfant":
            parent = next((eng.agent(p) for p in a["parents"] if eng.agent(p)["alive"] and not eng.agent(p)["left"]), None)
            if parent and manhattan(pos, parent["pos"]) > 3:
                mv = self._go(eng, a, parent["pos"])
                if mv:
                    return mv
        return idle
