"""Monde « rencontre » : sans mur ni arche, un objectif donné aux habitants."""
from pathlib import Path

from eden import world_format
from eden.engine import Engine, new_world
from eden.prompt import build_messages

MODELE = Path(__file__).resolve().parents[1] / "eden" / "modeles" / "rencontre.jsonc"


def _eng():
    return Engine(new_world(world_format.load(MODELE, "rencontre"), 7))


def test_monde_sans_mur_ni_arche():
    eng = _eng()
    assert "arch" not in eng.sc and not eng.is_arch(7, 0)
    assert not any(eng.is_wall(x, y) for x in range(eng.sc["width"]) for y in range(eng.sc["height"]))
    assert {o["kind"] for o in eng.s["objects"].values()} == {"house", "well", "garden", "library"}


def test_l_objectif_remplace_rester_en_vie_et_le_mur_disparait():
    eng = _eng()
    system = build_messages(eng, eng.agent("A"))[0]["content"]
    assert "Ton but est de rencontrer quelqu'un" in system
    assert "Ton objectif initial est de rester en vie" not in system
    assert "à travers le mur" not in system


def test_se_rencontrer_et_fonder_une_famille():
    eng = _eng()
    lina, noe = eng.agent("A"), eng.agent("B")
    lina["pos"], noe["pos"] = [6, 6], [7, 6]          # côte à côte, près de la boîte à livres
    eng.update_knowledge(lina); eng.update_knowledge(noe)
    assert "propose" in eng._do_propose_family(lina, {"target": "Noé"})
    pid = next(iter(eng.s["proposals"]))
    assert "naîtra" in eng._do_accept(noe, {"target": pid})
    assert eng.s["gestations"]
