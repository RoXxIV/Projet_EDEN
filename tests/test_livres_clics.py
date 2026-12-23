"""Livres de départ, boire à la source, « déjà là », clics des plaques, fiche allégée."""
from pathlib import Path

from eden import world_format
from eden.engine import Arrived, Engine, new_world
from eden.prompt import build_observation

MODELE = Path(__file__).resolve().parents[1] / "eden" / "modeles" / "pierres.jsonc"


def _eng():
    return Engine(new_world(world_format.load(MODELE, "pierres"), 42))


def test_les_livres_de_depart_sont_dans_les_boites_et_se_lisent():
    eng = _eng()
    lina = eng.agent("A")
    lina["pos"] = [6, 5]                       # G6, à côté de la boîte ouest (G5)
    listing = eng._do_read(lina, {"target": ""})
    assert "Le porteur d'eau" in listing and "un ancien habitant" in listing
    bid = next(b["id"] for b in eng.s["books"].values() if b["box"] == "boite_a_livres_ouest")
    txt = eng._do_read(lina, {"target": bid})
    assert "Ce qui pèse sur la dalle" in txt and "autrefois" in txt
    assert any("Ce qui pèse sur la dalle" in f for f in lina["facts"].values())


def test_un_livre_mal_place_est_signale(tmp_path):
    t = MODELE.read_text(encoding="utf-8").replace('"boite": "G5"', '"boite": "A1"')
    p = tmp_path / "monde.jsonc"
    p.write_text(t, encoding="utf-8")
    try:
        world_format.load(p, "x")
        assert False, "aurait dû échouer"
    except Exception as e:
        assert "n'est pas une boîte à livres" in str(e)


def test_a_la_source_on_boit_quand_on_a_soif_sinon_on_emporte():
    eng = _eng()
    lina = eng.agent("A")
    lina["pos"] = [3, 5]                       # D6, à côté du puits (E6)
    lina["hydration"] = 30
    assert "bois directement au puits" in eng._do_collect(lina, {"target": "puits"})
    assert lina["hydration"] == 70
    lina["hydration"] = 95
    assert "Tu prends une portion" in eng._do_collect(lina, {"target": "puits"})
    for _ in range(3):
        eng._do_collect(lina, {"target": "puits"})
    assert "bois directement" in eng._do_collect(lina, {"target": "puits"})   # mains pleines, soif légère
    assert lina["hydration"] == 100


def test_aller_ou_l_on_est_deja_n_est_pas_un_refus():
    eng = _eng()
    lina = eng.agent("A")
    lina["pos"] = [3, 5]
    eng.update_knowledge(lina)
    r = eng._start_move(lina, {"action": "MOVE", "target": "puits"})
    assert isinstance(r, Arrived) and "c'est d'ici qu'on s'en sert" in r
    eng.apply_decision(lina, {"action": "MOVE", "target": "puits"})
    assert not any(e["type"] == "refus" for e in eng.events)


def test_une_plaque_de_l_arche_fait_clic_et_fait_tressaillir_la_grille():
    eng = _eng()
    lina, noe = eng.agent("A"), eng.agent("B")
    lina["pos"] = [8, 2]                       # I3 : plaque près de l'arche
    noe["pos"] = [12, 4]                       # à l'est, près de M3, sans voir I3 (mur)
    lina["inbox"].clear(); noe["inbox"].clear()
    eng._update_plates()
    assert any("Sous tes pieds, plaque I3 s'enfonce avec un clic." in m for m in lina["inbox"])
    assert any("grille tressaute, mais reste baissée" in m for m in lina["inbox"])
    assert any("clic" in m for m in noe["inbox"])
    assert not eng.s.get("gate_open")


def test_la_fiche_reste_courte():
    eng = _eng()
    a = eng.agent("A")
    for i in range(20):
        a["memos"].append(f"NOTEX{i} " + "x" * 120)
        a.setdefault("memories", []).append({"label": f"période {i}", "text": "SOUVX " + "y" * 350})
    obs = build_observation(eng, a)
    assert obs.count("NOTEX") == 3 and obs.count("SOUVX") == 3


def test_lire_a_la_boite_sans_identifiant_lit_le_livre():
    eng = _eng()
    lina = eng.agent("A")
    lina["pos"] = [6, 5]
    for target in ("", "boite_a_livres_ouest"):
        txt = eng._do_read(lina, {"target": target})
        assert "Ce qui pèse sur la dalle" in txt


def test_la_grammaire_de_read_demande_la_cible_avant_la_pensee():
    from eden.actions import OLLAMA_SCHEMA
    v = next(v for v in OLLAMA_SCHEMA["anyOf"] if v["properties"]["action"]["enum"] == ["READ"])
    keys = list(v["properties"])
    assert keys.index("target") < keys.index("pensee")


def test_l_etat_de_la_plaque_sous_ses_pieds_est_indique():
    eng = _eng()
    lina = eng.agent("A")
    lina["pos"] = [6, 6]                       # G7 : plaque chargée par sa pierre
    eng.update_knowledge(lina)
    assert "POSITION : G7 (sur : plaque G7, enfoncée)." in build_observation(eng, lina)


def test_les_plaques_portent_le_nom_de_leur_case():
    eng = _eng()
    names = sorted(o["name"] for o in eng.s["objects"].values() if o["kind"] == "plate")
    assert names == ["plaque G7", "plaque I3", "plaque M3", "plaque O7"]


def test_deja_la_repete_est_signale_et_regroupe():
    eng = _eng()
    noe = eng.agent("B")
    noe["pos"] = [14, 6]                       # O7, sur sa plaque
    eng.update_knowledge(noe)
    for _ in range(3):
        eng.apply_decision(noe, {"action": "MOVE", "target": "plaque_o7"})
    assert "(3e fois de suite)" in noe["inbox"][-1]
    obs = build_observation(eng, noe)
    assert obs.count("MOVE target=plaque_o7") == 1 and "(×3)" in obs


def test_option_reflexion_de_qwen3():
    from eden.ollama import OllamaClient
    base = {"host": "http://127.0.0.1:1", "model": "qwen3:8b"}
    off, on = OllamaClient(base), OllamaClient({**base, "think": True})
    assert not off.think and off.options["num_ctx"] == 4096
    assert on.think and on.options["num_ctx"] >= 7168 and on.think_predict == 2500
