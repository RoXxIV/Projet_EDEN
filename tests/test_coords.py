"""Notation des cases « lettre + numéro » (C4) pour les habitants du scénario pierres."""
from eden.engine import Engine, col_name, letter_cell, new_world, parse_cell
from eden.prompt import build_messages
from eden.scenario import apply_map, preset, with_map


def _world(name):
    return new_world(apply_map(with_map(preset(name))), 42)


def test_noms_de_colonnes_et_lecture_des_cases():
    assert [col_name(x) for x in (0, 10, 20, 25, 26)] == ["A", "K", "U", "Z", "AA"]
    assert letter_cell(10, 0) == "K1"
    assert parse_cell("K1") == (10, 0) and parse_cell("c4") == (2, 3) and parse_cell("case U15") == (20, 14)
    assert parse_cell("10,0") == (10, 0)          # ancienne notation toujours comprise
    assert parse_cell("plaque_2") is None


def test_pierres_parle_en_lettres_et_numeros():
    st = _world("pierres")
    eng = Engine(st)
    noe = st["agents"]["B"]
    system, user = build_messages(eng, noe)[0]["content"], build_messages(eng, noe)[-1]["content"]
    assert "POSITION : R8" in user and "en O7" in user and "ABCDEFGHIJKLMNOPQRSTU" in user
    assert '"C4"' in system and '"x,y"' not in system
    noe["pos"] = [15, 5]
    eng.update_knowledge(noe)
    assert "P6, juste à côté de potager (Q6)" in eng._start_move(noe, {"action": "MOVE", "target": "potager"})
    assert eng._start_move(noe, {"action": "MOVE", "target": "R8"}) is None   # case comprise


def test_eden_garde_l_ancienne_notation():
    st = _world("eden")
    user = build_messages(Engine(st), st["agents"]["B"])[-1]["content"]
    assert "POSITION : 17,7" in user


def test_viser_la_case_du_puits_par_ses_coordonnees_dit_qu_on_est_assez_pres():
    st = _world("pierres")
    eng = Engine(st)
    lina = st["agents"]["A"]
    lina["pos"] = [3, 5]
    eng.update_knowledge(lina)
    msg = eng._start_move(lina, {"action": "MOVE", "target": "E6"})
    assert "juste à côté de puits (E6)" in msg and "c'est d'ici qu'on s'en sert" in msg


def test_aucune_coordonnee_x_y_dans_le_prompt_apres_un_trajet():
    import re
    st = _world("pierres")
    eng = Engine(st)
    noe = st["agents"]["B"]
    for n in range(12):
        eng.begin_step()
        decs = {a["id"]: {"decision": {"action": "WAIT", "until": "+5"}} for a in eng.residents()}
        if n == 0:
            decs["B"] = {"decision": {"action": "MOVE", "target": "boite_est"}}
        else:
            decs["B"] = {"decision": {"action": "CONTINUE"}}
        eng.apply_step(decs)
    user = build_messages(eng, noe)[-1]["content"]
    assert "Arrivé·e en O5" in user
    assert not re.search(r"\b\d{1,2},\d{1,2}\b", user)


def test_un_trajet_traverse_l_inconnu_et_contourne_un_obstacle_decouvert():
    st = _world("pierres")
    eng = Engine(st)
    lina = st["agents"]["A"]
    lina["pos"] = [3, 10]
    lina["known_cells"] = {k: v for k, v in lina["known_cells"].items() if int(k.split(",")[1]) != 11}
    lina["known_cells"]["3,12"] = "."
    # La rangée 12 (y = 11) n'a jamais été vue : le trajet s'y aventure quand même.
    assert eng._start_move(lina, {"action": "MOVE", "target": "D13"}) is None
    assert lina["task"]["path"][-1] == [3, 12]


def test_une_destination_recopiee_de_la_ligne_visible_est_comprise():
    from eden.engine import target_variants
    assert "puits" in target_variants("puits (puits) en E6")
    assert "boite_a_livres_ouest" in target_variants("boite_a_livres_ouest (boîte à livres ouest) en G5")
    st = _world("pierres")
    eng = Engine(st); lina = eng.agent("A")
    assert eng.find_object("puits (puits) en E6", lina)["kind"] == "well"
    lina["pos"] = [10, 2]; eng.update_knowledge(lina)        # K2… voisin de l'arche K1
    lina["pos"] = [11, 1]
    msg = eng._start_move(lina, {"action": "MOVE", "target": "K1"})
    assert "case K1 (K1)" not in str(msg)
