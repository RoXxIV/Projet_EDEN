"""Boucle de vie du monde : tourne tant que l'exe tourne, reprend au dernier pas validé.

Jamais de fin : quand un monde s'achève (défaite ou départ de tous), il est archivé
et une nouvelle partie démarre automatiquement dans le même monde, avec la graine suivante.
"""
from __future__ import annotations

import json
import threading
import time
import traceback

from . import clock
from .controllers import OllamaController, StrategyController
from .chronicle import summarize
from .memory import consolidate, is_boundary
from .engine import Engine, new_world
from .ollama import OllamaClient, OllamaUnavailable
from .prompt import versions


class Runner(threading.Thread):
    def __init__(self, cfg: dict, store, scenario: dict, demo: bool = False, log=print):
        super().__init__(daemon=True, name="eden-runner")
        self.cfg = cfg
        self.store = store
        self.scenario = scenario
        self.demo = demo
        self.log = log
        self.lock = threading.RLock()
        self.paused = False
        self.step_budget = 0
        self.stop_flag = threading.Event()
        self.commands: list[dict] = []
        self.status = {"state": "demarrage", "message": "Démarrage…", "thinking": None, "since": time.time()}
        self.engine: Engine | None = None
        self.world_id: int | None = None
        self.blob: str | None = None
        self.last_calls: dict[str, dict] = {}
        self.controller = None
        self.model_info = "démo (contrôleur de test, sans IA)" if demo else cfg["ollama"]["model"]
        self.world_name = scenario.get("name", "eden")
        sim = cfg["simulation"]
        self.real_minutes_per_day = float(sim.get("real_minutes_per_day", 0))
        self.pause_between_calls = sim.get("pause_between_calls_ms", 150) / 1000
        self.restart_delay = sim.get("restart_delay_s", 20)

    # --- interface pour le serveur ------------------------------------------
    def set_status(self, state: str, message: str = "", thinking=None):
        with self.lock:
            self.status = {"state": state, "message": message, "thinking": thinking, "since": time.time()}

    def published(self) -> dict | None:
        with self.lock:
            blob = self.blob
        return json.loads(blob) if blob else None

    def command(self, cmd: dict):
        with self.lock:
            self.commands.append(cmd)

    def stop(self):
        self.stop_flag.set()

    # --- démarrage -----------------------------------------------------------
    def _prepare_controller(self):
        if self.demo:
            self.controller = StrategyController()
            return
        client = OllamaClient(self.cfg["ollama"])
        tried_start = False
        while not self.stop_flag.is_set():
            try:
                v = client.version()
                if not client.has_model():
                    self.set_status("telechargement", f"Modèle {client.model} absent : téléchargement…")
                    client.pull(lambda m: self.set_status("telechargement", m))
                    continue
                if client.options.get("use_mmap") is False:
                    # Un modèle déjà chargé garde ses réglages : on le recharge pour ne pas dupliquer 6 Go en RAM.
                    self.set_status("demarrage", f"Rechargement de {client.model} (économie de RAM)…")
                    client.unload()
                self.model_info = f"{client.model} (Ollama {v})"
                self.controller = OllamaController(client)
                self.log(f"Ollama {v} prêt, modèle {client.model}.")
                return
            except OllamaUnavailable as e:
                if not tried_start:
                    tried_start = True
                    self.set_status("attente_ollama", "Ollama ne répond pas : tentative de démarrage…")
                    if client.try_start_server():
                        continue
                self.set_status("attente_ollama", f"{e}. Nouvelle tentative dans 15 s (lancez Ollama).")
                self.stop_flag.wait(15)
            except RuntimeError as e:
                self.set_status("erreur", f"Ollama : {e}. Nouvelle tentative dans 30 s.")
                self.stop_flag.wait(30)

    def _load_or_create(self):
        row = self.store.active_world()
        state = json.loads(row["state"]) if row else None
        if state and state["scenario"].get("name", "eden") != self.scenario.get("name", "eden"):
            # Le scénario configuré a changé : l'ancien monde est suspendu (conservé), un nouveau commence.
            self.store.add_snapshot(row["id"], state, "avant changement de scénario")
            self.store.set_world_status(row["id"], "suspendu")
            self.log(f"Partie n°{row['id']} (scénario « {state['scenario'].get('name', 'eden')} ») suspendue : "
                     f"le scénario de ce monde est désormais « {self.scenario.get('name')} ».")
            state = None
        if state:
            self.world_id = row["id"]
            self.log(f"Reprise de la partie n°{row['id']} au {clock.label(state['scenario'], state['step'])}.")
        else:
            state = self._create_world()
        self._install(state)

    def _create_world(self, seed: int | None = None) -> dict:
        seed = seed if seed is not None else self.store.next_seed()
        state = new_world(self.scenario, seed)
        state["meta"] = {**versions(self.scenario), "model": self.model_info,
                         "ollama_options": {k: v for k, v in self.cfg["ollama"].items() if k not in ("host",)},
                         "seed": seed, "model_seed": None}
        wid = self.store.create_world(state, self.controller.name if self.controller else "?")
        self.log(f"Nouvelle partie n°{wid} (graine {seed}).")
        return state

    def _install(self, state: dict):
        self.engine = Engine(state)
        self.world_id = state["world_id"]
        with self.lock:
            self.blob = json.dumps(state, ensure_ascii=False)

    # --- boucle --------------------------------------------------------------
    def run(self):
        while not self.stop_flag.is_set():
            try:
                self._prepare_controller()
                if self.stop_flag.is_set():
                    return
                self._load_or_create()
                self._loop()
            except Exception as e:  # ne jamais laisser le monde mourir d'un bug : on journalise et on relance
                self.log("ERREUR du runner :\n" + traceback.format_exc())
                self.set_status("erreur", f"Erreur interne : {e}. Redémarrage de la boucle dans 10 s.")
                self.stop_flag.wait(10)

    def _handle_commands(self):
        with self.lock:
            cmds, self.commands = self.commands, []
        for c in cmds:
            k = c.get("cmd")
            if k == "pause":
                self.paused = True
            elif k == "resume":
                self.paused = False
                self.step_budget = 0
            elif k == "step":
                self.paused = True
                self.step_budget += max(1, int(c.get("n", 1)))
            elif k == "speed":
                self.real_minutes_per_day = max(0.0, float(c.get("value", 0)))
                self.cfg["simulation"]["real_minutes_per_day"] = self.real_minutes_per_day
                if c.get("save_cb"):
                    c["save_cb"]()
            elif k == "save":
                sid = self.store.add_snapshot(self.world_id, self.engine.s, c.get("reason", "manuelle"))
                self.log(f"Sauvegarde manuelle n°{sid}.")
            elif k == "fork":
                self._fork(int(c["snapshot"]))
            elif k == "chronicle":
                s = self.engine.s
                self._chronicle(clock.day(s["scenario"], s["step"]),
                                f"jour {clock.day(s['scenario'], s['step'])} jusqu'à "
                                f"{clock.hhmm(clock.minute_of_day(s['scenario'], s['step']))}")

    def _chronicle(self, day: int, label: str):
        """Chronique hors jeu d'une journée (n'agit jamais sur le monde)."""
        if not isinstance(self.controller, OllamaController) or not self.cfg["simulation"].get("chronicle", True):
            return
        try:
            self.set_status("chronique", f"Le chroniqueur résume le {label}…")
            s = self.engine.s
            pop = ", ".join(f"{a['name']} ({'F' if a['sex'] == 'F' else 'H'}, gén. {a['generation']}"
                            f"{', mort·e' if not a['alive'] else ''}{', parti·e' if a['left'] else ''})"
                            for a in s["agents"].values())
            events = self.store.events_for_day(self.world_id, day)
            r = summarize(self.controller.client, f"partie n°{self.world_id}, {label}", events, pop)
            self.store.add_chronicle(self.world_id, day, label, r["text"], r["latency"])
            self.log(f"Chronique du {label} écrite ({r['latency']:.1f} s).")
        except Exception as e:  # la chronique ne doit jamais bloquer le monde
            self.log(f"Chronique impossible : {e}")

    def _memories(self):
        """Toutes les 6 h de jeu, chaque habitant condense son carnet en souvenir (temps suspendu)."""
        use_llm = isinstance(self.controller, OllamaController) and self.cfg["simulation"].get("memory", True)
        try:
            self.set_status("memoire", "Les habitants rangent leurs souvenirs…")
            t0 = time.perf_counter()
            n = consolidate(self.engine, self.controller.client if use_llm else None)
            if n:
                self.log(f"Souvenirs écrits pour {n} habitant(s) ({time.perf_counter() - t0:.1f} s).")
        except Exception as e:  # la mémoire ne doit jamais bloquer le monde
            self.log(f"Souvenirs impossibles pour l'instant : {e}")

    def _fork(self, snapshot_id: int):
        got = self.store.snapshot_state(snapshot_id)
        if not got:
            return
        meta, state = got
        self.store.add_snapshot(self.world_id, self.engine.s, "avant bifurcation")
        self.store.set_world_status(self.world_id, "suspendu")
        state["parent"] = {"world": meta["world_id"], "step": meta["step"], "snapshot": snapshot_id}
        state["ended"], state["outcome"], state["end_reason"] = False, None, None
        wid = self.store.create_world(state, self.controller.name, parent_id=meta["world_id"], parent_step=meta["step"])
        self.log(f"Bifurcation : partie n°{wid} créée depuis l'instantané {snapshot_id} (partie {meta['world_id']}).")
        self._install(state)

    def _loop(self):
        eng = self.engine
        spd = clock.steps_per_day(eng.sc)
        while not self.stop_flag.is_set():
            self._handle_commands()
            eng = self.engine
            if eng.s["ended"]:
                self._after_end()
                continue
            if self.paused and self.step_budget <= 0:
                self.set_status("pause", "Simulation en pause.")
                self.stop_flag.wait(0.25)
                continue
            t0 = time.perf_counter()
            backup = self.blob
            if is_boundary(eng.sc, eng.step) and eng.s.get("memory_step") != eng.step:
                self._memories()
            pending = eng.begin_step()
            decisions, records = {}, []
            try:
                for aid in eng.turn_order(pending):
                    a = eng.agent(aid)
                    self.set_status("reflexion", f"{a['name']} réfléchit…", thinking=aid)
                    r = self.controller.decide(eng, aid)
                    meta = r.get("meta", {})
                    decisions[aid] = {"decision": r.get("decision"), "error": r.get("error")}
                    eng.apply_early(aid, decisions[aid])     # tour de parole : le suivant l'entend avant de décider
                    rec = {"step": eng.step, "agent": aid, "decision": r.get("decision"), "error": r.get("error"),
                           "raw": meta.get("raw"), "controller": meta.get("controller"),
                           "latency": meta.get("latency", 0), "tokens_in": meta.get("tokens_in", 0),
                           "tokens_out": meta.get("tokens_out", 0), "calls": meta.get("calls", 0),
                           "prompt": meta.get("prompt")}
                    records.append(rec)
                    with self.lock:
                        self.last_calls[aid] = {**rec, "prompt": meta.get("prompt"), "at": eng.now(),
                                                "world": self.world_id}
                    if meta.get("calls") and self.pause_between_calls:
                        time.sleep(self.pause_between_calls)
            except (OllamaUnavailable, RuntimeError) as e:
                # Gel : on revient à l'état validé, aucune décision n'est inventée.
                self._install(json.loads(backup))
                self.set_status("attente_ollama", f"Partie gelée : {e}. Nouvelle tentative dans 15 s.")
                self.log(f"Ollama indisponible, partie gelée : {e}")
                if isinstance(e, OllamaUnavailable) and isinstance(self.controller, OllamaController):
                    self.controller.client.try_start_server()
                self.stop_flag.wait(15)
                continue
            events = eng.apply_step(decisions)
            blob = json.dumps(eng.s, ensure_ascii=False)
            elapsed = time.perf_counter() - t0
            snap = "quotidienne" if eng.step % spd == 0 else None
            if any(e["type"] in ("naissance", "victoire", "breche") for e in events):
                snap = snap or "evenement"
            self.store.commit_step(self.world_id, eng.s, blob, events, records, elapsed, snap)
            with self.lock:
                self.blob = blob
            for e in events:
                if e["type"] in ("naissance", "deces", "breche", "victoire", "fin", "jalon", "controle", "sortie"):
                    self.log(f"[partie {self.world_id} · j{e['day']} {e['time']}] {e['text']}")
            if clock.minute_of_day(eng.sc, eng.step) == 0 and not eng.s["ended"]:
                prev = clock.day(eng.sc, eng.step) - 1
                self._chronicle(prev, f"jour {prev}")
            if self.step_budget > 0:
                self.step_budget -= 1
            if not pending:
                self.set_status("en_cours", "Le monde suit son cours.")
            target = self.real_minutes_per_day * 60 / spd if self.real_minutes_per_day > 0 else 0.004
            remaining = target - (time.perf_counter() - t0)
            if remaining > 0:
                self.stop_flag.wait(remaining)

    def _after_end(self):
        s = self.engine.s
        self.store.set_world_status(self.world_id, "termine", s["outcome"], s["end_reason"])
        self.log(f"Partie n°{self.world_id} terminée : {s['end_reason']}")
        last_day = clock.day(s["scenario"], max(0, s["step"] - 1))
        if not self.store.chronicles_for(self.world_id, last_day):
            self._chronicle(last_day, f"jour {last_day} (fin du monde)")
        for remaining in range(int(self.restart_delay), 0, -1):
            if self.stop_flag.is_set():
                return
            self.set_status("fin", f"Partie n°{self.world_id} terminée — {s['end_reason']} "
                                   f"Une nouvelle partie commence dans {remaining} s.")
            self.stop_flag.wait(1)
        self._install(self._create_world())
