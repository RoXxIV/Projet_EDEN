"""Tour de parole : au même pas, le second habitant entend le premier avant de décider."""
from eden.engine import Engine, new_world
from eden.prompt import build_observation
from eden.scenario import apply_map, preset, with_map


def _eng(name="pierres"):
    e = Engine(new_world(apply_map(with_map(preset(name))), 42))
    e.agent("A")["pos"], e.agent("B")["pos"] = [9, 6], [11, 6]
    return e


def _say(text):
    return {"decision": {"action": "TALK", "say": text, "pensee": "t"}}


def test_le_second_entend_le_premier_avant_de_decider():
    e = _eng()
    pending = e.begin_step()
    first, second = e.turn_order(pending)
    e.apply_early(first, _say("Bonjour, je m'appelle Lina. Qui es-tu ?"))
    obs = build_observation(e, e.agent(second))
    assert "Bonjour, je m'appelle Lina. Qui es-tu ?" in obs and "← nouveau" in obs
    e.apply_early(second, _say("Je suis Noé."))
    e.apply_step({first: _say("x"), second: _say("y")})       # déjà appliquées : ignorées ici
    said = [c["text"] for c in e.agent(first)["convo"]]
    assert said == ["Bonjour, je m'appelle Lina. Qui es-tu ?", "Je suis Noé."]


def test_l_ordre_alterne_d_un_pas_a_l_autre():
    e = _eng()
    orders = []
    for _ in range(2):
        pending = e.begin_step()
        orders.append(e.turn_order(pending))
        e.apply_step({aid: {"decision": {"action": "TALK", "say": f"pas {e.step}", "pensee": "t"}} for aid in pending})
    assert orders[0] == list(reversed(orders[1]))


def test_sans_la_regle_rien_ne_change():
    e = _eng("eden")
    pending = e.begin_step()
    e.apply_early(pending[0], _say("Bonjour."))
    assert not e.agent(pending[0]).get("convo")              # rien d'appliqué avant apply_step
