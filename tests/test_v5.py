"""V5 : scénario « pierres » et corrections de l'audit (temps, faits/intentions, parole)."""
import pytest

from eden import clock
from eden.engine import Engine, new_world
from eden.prompt import applicable_hints, ascii_map, build_observation, legend
from eden.scenario import preset

from conftest import run, step_at, teleport


@pytest.fixture
def pe():
    """Monde « pierres » : plus de contrôle à 18 h, plaques et pierres, arche-grille."""
    return Engine(new_world(preset("pierres"), 7))


def stone_at(eng, pos):
    return [i for i in eng.s["items"].values() if i["kind"] == "stone" and i["holder"] is None and i["pos"] == list(pos)]


def one(eng, decisions):
    """Un pas avec des décisions imposées (les autres attendent)."""
    eng.begin_step()
    decs = {aid: {"decision": d} for aid, d in decisions.items()}
    for a in eng.residents():
        decs.setdefault(a["id"], {"decision": {"action": "WAIT", "until": "+5"}})
    return eng.apply_step(decs)


# --- scénario « pierres » -----------------------------------------------------------------------

def test_depart_ressources_ouvertes_grille_fermee_pas_de_controle(pe):
    o = pe.s["objects"]
    assert o["puits"]["open"] and o["potager"]["open"] and not o["arche"]["open"]
    assert o["plaque_1"]["pressed"] and o["plaque_4"]["pressed"]
    assert not o["plaque_2"]["pressed"] and not o["plaque_3"]["pressed"]
    assert stone_at(pe, (6, 6)) and stone_at(pe, (14, 6))
    # Un jour entier sans rien faire : aucun contrôle, aucune alarme, le monde continue.
    pe.sc["hydration_loss"] = 0
    pe.sc["satiety_loss"] = 0
    run(pe, lambda e, a: {"action": "WAIT", "until": "+60"}, until_step=step_at(pe.sc, 2, "09:00"))
    assert not pe.s["ended"]
    assert "controle" not in pe.agent("A")["facts"]


def test_retirer_la_pierre_ferme_le_puits_et_c_est_perceptible(pe):
    teleport(pe, "A", (5, 6))  # voisine de la plaque 1, en vue du puits
    ev = one(pe, {"A": {"action": "PICK_UP", "item": "pierre"}})
    assert pe.held("A", "stone") and not pe.s["objects"]["plaque_1"]["pressed"]
    assert not pe.s["objects"]["puits"]["open"]
    lina = pe.agent("A")
    assert any("remonte" in m for m in lina["inbox"]) and any("couvercle" in m for m in lina["inbox"])
    # Le texte ne nomme jamais le lien plaque → puits.
    assert not any("plaque 1" in m and "puits" in m and "commande" in m for m in lina["inbox"])
    teleport(pe, "A", (4, 6))
    one(pe, {"A": {"action": "COLLECT", "target": "puits"}})
    assert lina["last_error"] and "fermé" in lina["last_error"]
    # Reposer la pierre sur la plaque rouvre le puits.
    teleport(pe, "A", (5, 6))
    one(pe, {"A": {"action": "DROP", "item": "pierre", "target": "plaque_1"}})
    assert stone_at(pe, (6, 6)) and pe.s["objects"]["puits"]["open"]


def test_une_personne_sur_la_plaque_la_maintient_jusqu_a_son_depart(pe):
    teleport(pe, "A", (6, 6))  # debout sur la plaque 1, avec la pierre
    one(pe, {"A": {"action": "PICK_UP", "item": "pierre"}})
    assert pe.held("A", "stone") and pe.s["objects"]["puits"]["open"]  # son poids suffit
    one(pe, {"A": {"action": "MOVE", "target": "6,7"}})
    one(pe, {"A": {"action": "CONTINUE"}})
    assert pe.agent("A")["pos"] == [6, 7] and not pe.s["objects"]["puits"]["open"]


def test_rouler_une_pierre_ralentit_et_une_seule_a_la_fois(pe):
    teleport(pe, "A", (5, 6))
    one(pe, {"A": {"action": "PICK_UP", "item": "pierre"}})
    one(pe, {"A": {"action": "MOVE", "target": "5,2"}})  # 4 cases
    for _ in range(7):
        one(pe, {"A": {"action": "CONTINUE"}})
    assert pe.agent("A")["pos"] == [5, 2]  # 4 cases en 8 pas
    pe.s["items"]["pierre_x"] = {"id": "pierre_x", "kind": "stone", "holder": None, "pos": [5, 1]}
    one(pe, {"A": {"action": "PICK_UP", "item": "pierre"}})
    assert "une seule à la fois" in pe.agent("A")["last_error"]


def test_deux_charges_levent_la_grille_et_on_traverse_puis_elle_redescend(pe):
    teleport(pe, "A", (8, 2))   # Lina debout sur la plaque 2
    teleport(pe, "B", (12, 3))  # Noé à côté de la plaque 3
    pe.s["items"]["pierre_b"] = {"id": "pierre_b", "kind": "stone", "holder": "B", "pos": None}
    ev = one(pe, {"B": {"action": "DROP", "item": "pierre", "target": "12,2"}})
    assert pe.s["objects"]["arche"]["open"] and pe.gate_open()
    assert any(e["type"] == "jalon" for e in ev)
    assert pe.passable(10, 0) and not pe.opaque(10, 0)
    # Noé voit désormais l'arche ouverte et passe à l'ouest.
    noe = pe.agent("B")
    assert noe["known_objects"]["arche"]["open"]
    for target in ("arche", "9,0"):  # sous l'arche, puis le côté ouest qu'il découvre en passant
        one(pe, {"B": {"action": "MOVE", "target": target}})
        for _ in range(6):
            if not noe["task"]:
                break
            one(pe, {"B": {"action": "CONTINUE"}})
    assert noe["pos"] == [9, 0]
    # Lina quitte sa plaque : la grille redescend.
    one(pe, {"A": {"action": "MOVE", "target": "7,2"}})
    one(pe, {"A": {"action": "CONTINUE"}})
    assert not pe.s["objects"]["arche"]["open"] and not pe.passable(10, 0)


def test_la_grille_ne_se_referme_pas_sur_quelqu_un(pe):
    teleport(pe, "A", (8, 2))
    pe.s["items"]["pierre_b"] = {"id": "pierre_b", "kind": "stone", "holder": None, "pos": [12, 2]}
    one(pe, {})
    assert pe.gate_open()
    teleport(pe, "B", (10, 0))  # sous l'arche
    teleport(pe, "A", (7, 2))   # Lina quitte la plaque
    one(pe, {})
    assert pe.gate_open() and any("bute sur toi" in m for m in pe.agent("B")["inbox"])


def test_pas_d_indice_sur_les_pierres_ni_de_pioche_pre_remplie(pe):
    lina = pe.agent("A")
    teleport(pe, "A", (9, 7))
    hints = applicable_hints(pe, lina)
    assert not any(h.startswith("USE item=pioche") for h in hints)
    assert any(h.startswith("USE item=<objet que tu portes>") for h in hints)
    obs = build_observation(pe, lina)
    assert "LEAVE" not in obs and "contrôle" not in obs.lower()
    assert "arche" not in pe.s["objects"]["plaque_2"]["name"]  # noms neutres


def test_noe_meurt_de_soif_s_il_ne_comprend_pas_le_mecanisme(pe):
    run(pe, lambda e, a: {"action": "WAIT", "until": "+60"}, until_step=step_at(pe.sc, 2, "09:30"))
    noe = pe.agent("B")
    assert not noe["alive"] and noe["death_cause"] == "soif"
    assert pe.s["ended"]


# --- correction 1 : temps disponible ------------------------------------------------------------

def test_projection_d_epuisement_et_reveil_de_la_derniere_demi_heure(eng):
    lina = eng.agent("A")
    assert "zéro vers jour 2 09:00 (dans 25 h 00)" in eng.depletion_text(lina, "hydration")
    obs = build_observation(eng, lina)
    assert "hydratation 100/100 (bien ; sans boire, zéro vers jour 2 09:00" in obs
    # Une tâche longue n'empêche plus d'être réveillé une fois avant l'épuisement.
    eng.sc["control_time"] = "03:07"
    teleport(eng, "A", (5, 8))
    lina["hydration"] = 4
    lina["thresholds"] = ["hydration50", "hydration25", "hydration10"]  # seuils déjà annoncés
    eng.begin_step()
    eng.apply_step({"A": {"decision": {"action": "HOLD", "target": "bouton_ouest", "until": "+180"}},
                    "B": {"decision": {"action": "WAIT", "until": "+600"}}})
    woke_at = None
    for _ in range(12):
        pending = eng.begin_step()
        if "A" in pending:
            woke_at = eng.step
            assert any("bord de l'épuisement" in m for m in lina["inbox"])
            break
        eng.apply_step({})
    assert woke_at is not None and lina["alive"]


def test_heure_seule_deja_passee_exige_le_jour(eng):
    eng.s["step"] = step_at(eng.sc, 1, "21:20")
    a = eng.agent("A")
    err = eng.precheck(a, {"action": "HOLD", "target": "bouton_ouest", "until": "18:05"})
    assert err and "jour 2 18:05" in err
    assert eng.precheck(a, {"action": "WAIT", "until": "jour 2 07:00"}) is None
    teleport(eng, "A", (5, 8))
    assert eng.start_action(a, {"action": "WAIT", "until": "+30"}) is None
    assert "jour 1, 21:50" in a["task"]["label"]


# --- correction 2 : faits et intentions ---------------------------------------------------------

def test_tentative_et_issue_dans_le_carnet(eng):
    lina = eng.agent("A")
    one(eng, {"A": {"action": "MOVE", "target": "4,6"}})
    entry = [e for e in lina["day_log"] if e["text"].startswith("J'essaie : MOVE")][-1]
    assert " → " not in entry["text"]
    for _ in range(3):
        one(eng, {"A": {"action": "CONTINUE"}})
    entry = [e for e in lina["day_log"] if e["text"].startswith("J'essaie : MOVE")][-1]
    assert "→ Arrivé·e en 4,6" in entry["text"]
    assert any(e["text"].startswith("Observé : puits en 4,5") for e in lina["day_log"])


def test_deja_a_cote_d_un_objet_bloque_message_geometrique(eng):
    teleport(eng, "A", (9, 0))
    err = eng.start_action(eng.agent("A"), {"action": "MOVE", "target": "arche"})
    assert "tu es en 9,0, juste à côté de arche (10,0)" in err and "aucun déplacement" in err


def test_carte_coordonnees_completes_et_legende_sans_symbole_jamais_vu(eng):
    lina = eng.agent("A")
    m = ascii_map(eng, lina)
    tens, units = m.splitlines()[:2]
    assert tens[4 + 12] == "1" and units[4 + 12] == "2" and tens[4 + 5] == " "
    leg = legend(m)
    assert "passage ouvert" not in leg and "dalle" not in leg


def test_souvenir_recoit_les_faits_surs(eng):
    from eden.memory import consolidate
    lina = eng.agent("A")
    one(eng, {"A": {"action": "WAIT", "until": "+5", "pensee": "je ne sais pas où est le puits"}})
    eng.s["step"] = step_at(eng.sc, 1, "12:00")

    class Fake:
        seen = []

        def chat(self, messages, schema, options=None, think=None):
            Fake.seen.append(messages)
            return {"content": "Souvenir.", "latency": 0.0}

    consolidate(eng, Fake())
    user = next(m[-1]["content"] for m in Fake.seen if "Habitant : Lina" in m[-1]["content"])
    assert "Faits sûrs" in user and "puits en 4,5" in user
    assert "Ne contredis" in Fake.seen[0][0]["content"]


# --- correction 3 : parole --------------------------------------------------------------------

def test_appel_repete_en_entrant_a_portee_est_recu(eng):
    teleport(eng, "A", (9, 7))
    teleport(eng, "B", (18, 7))  # hors de portée
    phrase = "Est-ce que quelqu'un m'entend ? J'ai besoin d'eau."
    one(eng, {"B": {"action": "TALK", "say": phrase}})
    assert not any(phrase in m for m in eng.agent("A")["inbox"])
    teleport(eng, "B", (11, 7))
    eng.agent("A")["wake"] = False
    one(eng, {"B": {"action": "TALK", "say": phrase}})
    assert any(phrase in m for m in eng.agent("A")["inbox"]) and eng.agent("A")["wake"]


def test_dix_repetitions_immobiles_un_seul_reveil(eng):
    teleport(eng, "A", (9, 7))
    teleport(eng, "B", (11, 7))
    wakes = 0
    for _ in range(10):
        eng.agent("A")["wake"] = False
        one(eng, {"B": {"action": "TALK", "say": "Il y a quelqu'un de l'autre côté du mur ?"}})
        wakes += eng.agent("A")["wake"]
    assert wakes == 1


def test_negation_et_quantites_restent_distinctes():
    from eden.engine import similar
    assert not similar("J'ai de l'eau pour toi, viens près du mur", "Je n'ai pas d'eau pour toi, viens près du mur")
    assert not similar("Rendez-vous à 18:00 près du grand mur", "Rendez-vous à 19:00 près du grand mur")
    assert similar("Je suis ici, près du mur, je t'attends", "Je suis ici, près de ce mur, je t'attends")


def test_parler_pendant_un_maintien_ne_l_annule_pas(eng):
    eng.sc["control_time"] = "03:07"
    teleport(eng, "A", (5, 8))
    one(eng, {"A": {"action": "HOLD", "target": "bouton_ouest", "until": "+60"}})
    one(eng, {"A": {"action": "TALK", "say": "Je tiens le bouton."}})
    assert eng.agent("A")["task"]["kind"] == "hold"


def test_aucun_verdict_omniscient_apres_avoir_parle(eng):
    teleport(eng, "A", (3, 7))
    one(eng, {"A": {"action": "TALK", "say": "Bonjour ?"}})
    assert not any("personne ne semble" in m for m in eng.agent("A")["inbox"])
    for _ in range(3):
        eng.begin_step()
        eng.apply_step({})
    assert "(aucune réponse entendue depuis 08:00)" in build_observation(eng, eng.agent("A"))
