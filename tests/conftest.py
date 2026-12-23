import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eden import clock  # noqa: E402
from eden.engine import Engine, _new_agent, new_world  # noqa: E402
from eden.scenario import DEFAULT_SCENARIO  # noqa: E402


@pytest.fixture
def sc():
    return copy.deepcopy(DEFAULT_SCENARIO)


@pytest.fixture
def eng(sc):
    return Engine(new_world(sc, 7))


def step_at(sc, day, hhmm):
    return clock.step_at_abs(sc, (day - 1) * 1440 + clock.parse_hhmm(hhmm))


def run(eng: Engine, decide, until_step=None, max_steps=100_000):
    """Fait avancer le moteur ; decide(eng, agent) -> dict de décision (ou None = WAIT court)."""
    n = 0
    while not eng.s["ended"] and (until_step is None or eng.step < until_step) and n < max_steps:
        pending = eng.begin_step()
        decs = {}
        for aid in pending:
            d = decide(eng, eng.agent(aid)) or {"action": "WAIT", "until": "+5"}
            decs[aid] = {"decision": d}
        eng.apply_step(decs)
        n += 1
    return eng


def teleport(eng: Engine, aid, pos):
    """Réservé aux tests : place un agent et met à jour sa perception."""
    a = eng.agent(aid)
    a["pos"] = list(pos)
    a["task"] = None
    eng.update_knowledge(a)


def add_person(eng: Engine, aid, name, sex, generation, parents, pos, age_days=6):
    born = eng.step - age_days * clock.steps_per_day(eng.sc)
    a = _new_agent(aid, name, sex, generation, parents, born, pos, {})
    eng.s["agents"][aid] = a
    eng.update_knowledge(a)
    return a


def isolate(eng: Engine):
    """Réservé aux tests : neutralise le contrôle de 18 h et la perte des jauges pour isoler une règle."""
    eng.sc["control_time"] = "03:07"  # jamais atteint (pas de 5 minutes)
    eng.sc["satiety_loss"] = 0
    eng.sc["hydration_loss"] = 0