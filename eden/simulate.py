"""Simulation en lot, sans rendu ni modèle.

    python -m eden.simulate --seed 42 --runs 10 --max-days 30 --controller strategie
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from pathlib import Path

from . import clock
from .controllers import RandomController, StrategyController
from .engine import Engine, new_world
from .scenario import load_scenario


def run_one(sc: dict, seed: int, controller, max_days: int, world_id: int = 1, on_events=None) -> dict:
    state = new_world(sc, seed, world_id)
    eng = Engine(state)
    limit = max_days * clock.steps_per_day(sc)
    calls = 0
    t0 = time.perf_counter()
    while not state["ended"] and state["step"] < limit:
        pending = eng.begin_step()
        decisions = {}
        for aid in eng.turn_order(pending):
            r = controller.decide(eng, aid)
            calls += 1
            decisions[aid] = {"decision": r.get("decision"), "error": r.get("error")}
            eng.apply_early(aid, decisions[aid])
        evs = eng.apply_step(decisions)
        if on_events:
            on_events(evs)
    m = state["milestones"]
    fmt = (lambda st: clock.label(sc, st) if st is not None else "")
    return {
        "graine": seed,
        "resultat": state["outcome"] or "inachevee",
        "cause": state["end_reason"] or f"limite de {max_days} jours atteinte",
        "jours": clock.day(sc, state["step"]),
        "premier_contact": fmt(m["first_contact"]),
        "breche": fmt(m["breach"]),
        "premier_transfert": fmt(m["first_transfer"]),
        "controles_reussis": m["controls_ok"],
        "naissances": m["births"],
        "ouverture_arche": fmt(m["arch_open"]),
        "decisions": calls,
        "secondes_reelles": round(time.perf_counter() - t0, 2),
    }


def main(argv=None):
    p = argparse.ArgumentParser(description="Simulation EDEN en lot (contrôleurs de test, sans Ollama)")
    p.add_argument("--scenario", default="eden")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--runs", type=int, default=10)
    p.add_argument("--max-days", type=int, default=30)
    p.add_argument("--controller", choices=["strategie", "factice"], default="strategie")
    p.add_argument("--csv", type=Path, default=None, help="fichier bilan CSV")
    p.add_argument("--verbose", action="store_true")
    args = p.parse_args(argv)
    from . import world_format
    from .scenario import PRESETS, apply_map, preset, with_map
    world = Path(args.scenario)
    if world.is_dir() or world.suffix == ".jsonc":      # un dossier de monde ou un monde.jsonc
        f = world / world_format.WORLD_FILE if world.is_dir() else world
        sc = world_format.load(f, f.parent.name)
    elif args.scenario in world_format.templates():     # modèle au nouveau format (pierres…)
        sc = world_format.to_scenario(world_format.read_jsonc(
            Path(world_format.__file__).parent / "modeles" / f"{args.scenario}.jsonc"), args.scenario)
    elif args.scenario in PRESETS:
        sc = apply_map(with_map(preset(args.scenario)))
    else:
        path = Path("scenarios") / f"{args.scenario}.json"
        sc = load_scenario(path if path.exists() else None)
    ctrl = StrategyController() if args.controller == "strategie" else RandomController()
    rows = []
    for i in range(args.runs):
        cb = (lambda evs: [print(f"  [{e['day']}j {e['time']}] {e['text']}") for e in evs
                           if e["type"] not in ("collecte", "consommation", "parole", "soin", "impact")]) \
            if args.verbose else None
        row = run_one(sc, args.seed + i, ctrl, args.max_days, i + 1, cb)
        rows.append(row)
        print(f"partie {i + 1:>2} graine {row['graine']} : {row['resultat']:<10} jour {row['jours']:>3} — {row['cause']}")
    if args.csv:
        with args.csv.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=";")
            w.writeheader()
            w.writerows(rows)
        print(f"Bilan écrit dans {args.csv}")
    return rows


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
