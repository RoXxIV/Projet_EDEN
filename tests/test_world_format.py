"""Format de monde écrit à la main (monde.jsonc)."""
from pathlib import Path

import pytest

from eden import world_format as wf
from eden.engine import Engine, new_world
from eden.scenario import ScenarioError

TEMPLATE = Path(wf.__file__).parent / "modeles" / "pierres.jsonc"


def test_commentaires_et_virgules_finales_acceptes():
    txt = '{ // un commentaire\n "a": "http://x", /* bloc */ "b": [1, 2,], }'
    import json
    assert json.loads(wf.strip_comments(txt)) == {"a": "http://x", "b": [1, 2]}


def test_le_modele_pierres_donne_le_monde_attendu():
    sc = wf.load(TEMPLATE, "pierres")
    objs = {o["id"]: o for o in sc["objects"]}
    assert objs["puits"]["pos"] == [4, 5] and objs["potager"]["pos"] == [16, 5]
    assert objs[objs["puits"]["plate"]]["pos"] == [6, 6]
    assert [objs[p]["pos"] for p in objs["arche"]["plates"]] == [[8, 2], [12, 2]]
    assert sorted(sc["stones"]) == [[6, 6], [14, 6]]
    assert sc["hearing_radius"] == 20 and sc["coords"] == "lettres" and sc["hints"] == "neutral"
    lina, noe = sc["founders"]
    assert lina["pos"] == [3, 7] and lina["home"] == "maison_ouest" and lina["inventory"] == ["pickaxe"]
    assert noe["side"] == "est" and noe["inventory"] == ["basket"]
    s = new_world(sc, 1)
    assert Engine(s).s["objects"]["puits"]["open"] is True   # la pierre est sur la plaque


def test_valeurs_humaines_traduites():
    data = wf.read_jsonc(TEMPLATE)
    data["temps"] = {"debut": "06:30", "minutes_par_pas": 10}
    data["corps"]["soif_perte"] = 4
    data["regles"]["mur"] = {"cassable": False}
    sc = wf.to_scenario(data)
    assert sc["start_minute"] == 390 and sc["minutes_per_step"] == 10 and sc["hydration_loss"] == 4
    assert sc["hits_to_open"] >= 10 ** 9


def test_une_erreur_de_syntaxe_donne_la_ligne(tmp_path):
    f = tmp_path / "monde.jsonc"
    f.write_text('{\n  "nom": "x"\n  "description": "oubli de virgule"\n}', encoding="utf-8")
    with pytest.raises(ScenarioError, match="ligne 3"):
        wf.load(f)
