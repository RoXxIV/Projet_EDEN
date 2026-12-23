"""Critères d'acceptation (section 9 du cahier des charges), avec horloge virtuelle et décisions injectées."""
import copy
import json
import time

import pytest
from conftest import add_person, isolate, run, step_at, teleport

from eden import clock
from eden.actions import DecisionError, parse_decision
from eden.controllers import RandomController, ReplayController, StrategyController
from eden.engine import Engine, _spawn_item, new_world
from eden.prompt import build_observation
from eden.simulate import run_one
from eden.storage import Store


def wait(e, a):
    return {"action": "WAIT", "until": "+5"}


# --- Mur ---------------------------------------------------------------------------------------

def test_mur_trois_coups_ne_suffisent_pas_le_quatrieme_ouvre_seulement_la_case(eng):
    teleport(eng, "A", (9, 7))
    hit = lambda e, a: {"action": "USE", "item": "pioche", "target": "10,7"} if a["id"] == "A" else wait(e, a)
    run(eng, hit, until_step=3)
    assert eng.s["wall"]["hits"]["10,7"] == 3
    assert not eng.passable(10, 7)
    run(eng, hit, until_step=4)
    assert eng.s["wall"]["open"] == ["10,7"]
    assert eng.passable(10, 7)
    assert not eng.passable(10, 6) and not eng.passable(10, 8)


def test_mur_coups_sur_cases_differentes_ne_se_cumulent_pas(eng):
    teleport(eng, "A", (9, 7))
    seq = ["10,6", "10,8", "10,6", "10,8", "10,8"]
    i = iter(seq)
    run(eng, lambda e, a: {"action": "USE", "item": "pioche", "target": next(i)} if a["id"] == "A" else wait(e, a),
        until_step=4)
    assert eng.s["wall"]["open"] == []


def test_impossible_de_contourner_le_mur(eng):
    xs = set()
    ctrl = RandomController()

    def decide(e, a):
        xs.add(e.agent("A")["pos"][0])
        r = ctrl.decide(e, a["id"])["decision"]
        if r["action"] == "USE":
            return wait(e, a)
        return r
    run(eng, decide, until_step=280)
    assert max(xs) < 10
    assert all(a["pos"][0] > 10 for a in eng.s["agents"].values() if a["id"] == "B")


# --- Perception -------------------------------------------------------------------------------

def test_entendre_a_travers_le_mur_sans_voir_ni_inventaire_ni_memoire(eng):
    teleport(eng, "A", (9, 7))
    teleport(eng, "B", (11, 7))
    eng.agent("A")["memos"].append("SECRET-DE-LINA")
    run(eng, lambda e, a: {"action": "TALK", "say": "Il y a quelqu'un ?"} if a["id"] == "A" else wait(e, a),
        until_step=1)
    b = eng.agent("B")
    assert any("voix inconnue" in m for m in b["inbox"])
    assert "A" not in b["known_people"] and "A" not in b["visible_people"]
    obs_b = build_observation(eng, b)
    assert "pioche" not in obs_b
    assert "SECRET-DE-LINA" not in obs_b
    assert "maison_ouest" not in obs_b


# --- Besoins ----------------------------------------------------------------------------------

def _hold_buttons(delay=0.0):
    def decide(e, a):
        if delay:
            time.sleep(delay)
        btn = "bouton_ouest" if a["id"] == "A" else "bouton_est"
        return {"action": "HOLD", "target": btn, "until": "+60"}
    return decide


def _fresh_on_buttons(sc):
    e = Engine(new_world(sc, 3))
    teleport(e, "A", (5, 8))
    teleport(e, "B", (15, 8))
    return e


def test_b_meurt_de_soif_apres_25h_boutons_maintenus_independamment_de_la_latence(sc):
    results = []
    for delay in (0.0, 0.01):
        e = _fresh_on_buttons(sc)
        run(e, _hold_buttons(delay) if delay == 0 else _hold_buttons_slow(delay))
        b = e.agent("B")
        results.append((b["death_step"], b["death_cause"], e.s["milestones"]["controls_ok"]))
    assert results[0] == results[1]
    death_step, cause, controls = results[0]
    assert cause == "soif"
    assert (death_step + 1) * sc["minutes_per_step"] == 25 * 60
    assert controls == 1


def _hold_buttons_slow(delay):
    inner = _hold_buttons()
    calls = {"n": 0}

    def decide(e, a):
        calls["n"] += 1
        if calls["n"] <= 3:
            time.sleep(delay)
        return inner(e, a)
    return decide


# --- Rendez-vous de 18 h ------------------------------------------------------------------------

def _control_case(sc, a_plan, b_plan, a_pos=(5, 8), b_pos=(15, 8)):
    e = Engine(new_world(sc, 5))
    teleport(e, "A", a_pos)
    teleport(e, "B", b_pos)
    s18 = step_at(sc, 1, "18:00")

    def decide(ev, a):
        plan = a_plan if a["id"] == "A" else b_plan
        return plan(ev, a, s18)
    run(e, decide, until_step=s18 + 1)
    return e


def hold_until(t):
    return lambda e, a, s18: ({"action": "HOLD", "target": _btn(e, a), "until": t} if e.step >= s18 - 2
                              else {"action": "WAIT", "until": "+5"})


def _btn(e, a):
    return next(o["id"] for o in e.s["objects"].values() if o["kind"] == "button" and o["pos"] == a["pos"])


def test_controle_deux_maintiens_distincts_reussissent_et_il_faut_recommencer(sc):
    e = _control_case(sc, hold_until("18:05"), hold_until("18:05"))
    assert e.s["milestones"]["controls_ok"] == 1 and not e.s["ended"]
    for a in e.s["agents"].values():  # intervention de test : on écarte la soif pour isoler le contrôle
        a["hydration"] = a["satiety"] = 100
    run(e, wait, until_step=step_at(sc, 2, "18:00") + 1)
    assert e.s["ended"] and e.s["outcome"] == "defaite"
    assert "jour 2" in e.s["end_reason"]


def test_controle_pression_decalee_echoue(sc):
    def early(ev, a, s18):
        if s18 - 2 <= ev.step < s18 and not a["task"]:
            return {"action": "HOLD", "target": "bouton_ouest", "until": "18:00"}
        return wait(ev, a)
    e = _control_case(sc, early, hold_until("18:05"))
    assert e.s["ended"] and "bouton ouest" in e.s["end_reason"]


def test_controle_deux_agents_sur_le_meme_bouton_echoue(sc):
    e = _control_case(sc, hold_until("18:05"), lambda ev, a, s18: (
        {"action": "HOLD", "target": "bouton_ouest", "until": "18:05"} if ev.step >= s18 - 2 else wait(ev, a)),
        b_pos=(5, 8))
    assert e.s["ended"] and "bouton est" in e.s["end_reason"]


def test_controle_arriver_a_18h_est_trop_tard(sc):
    def late(ev, a, s18):
        if ev.step == s18:
            return {"action": "MOVE", "target": "5,8"}
        return wait(ev, a)
    e = _control_case(sc, late, hold_until("18:05"), a_pos=(5, 7))
    assert e.s["ended"] and e.s["outcome"] == "defaite"


def test_alarme_a_17h_publique(sc):
    e = Engine(new_world(sc, 1))
    run(e, wait, until_step=step_at(sc, 1, "17:00") + 1)
    alarms = [a for a in e.s["agents"].values() if any("ALARME" in m for m in a["inbox"] + a["recent"])]
    assert len(alarms) == 2


# --- Rejouabilité -------------------------------------------------------------------------------

def test_meme_sequence_meme_etat_final_quelle_que_soit_la_latence(sc):
    finals = []
    for delay in (0.0, 0.01):
        e = Engine(new_world(sc, 11))
        ctrl = StrategyController()
        n = {"c": 0}

        def decide(ev, a):
            n["c"] += 1
            if delay and n["c"] < 20:
                time.sleep(delay)
            return ctrl.decide(ev, a["id"])["decision"]
        run(e, decide, until_step=400)
        finals.append(json.dumps(e.s, sort_keys=True))
    assert finals[0] == finals[1]


def test_replay_sans_modele_reproduit_l_etat(sc):
    e = Engine(new_world(sc, 21))
    ctrl = RandomController()
    records = {}

    def decide(ev, a):
        d = ctrl.decide(ev, a["id"])["decision"]
        records[(ev.step, a["id"])] = {"decision": d}
        return d
    run(e, decide, until_step=500)
    replay = ReplayController(records)
    r = Engine(new_world(sc, 21))
    run(r, lambda ev, a: replay.decide(ev, a["id"])["decision"], until_step=500)
    assert json.dumps(r.s, sort_keys=True) == json.dumps(e.s, sort_keys=True)


# --- Robustesse aux décisions ----------------------------------------------------------------

def test_action_inventee_et_plan_invalide_refuses():
    with pytest.raises(DecisionError):
        parse_decision('{"action": "OPEN_WALL", "target": "10,7"}')
    with pytest.raises(DecisionError):
        parse_decision('{"action": "PLAN", "steps": [{"action": "PLAN", "steps": []}]}')
    with pytest.raises(DecisionError):
        parse_decision('{"action": "PLAN", "steps": [{"action": "PROPOSE_FAMILY", "target": "Noé"}]}')
    with pytest.raises(DecisionError):
        parse_decision("je vais ouvrir le mur")
    d = parse_decision('Voici : ```json\n{"action": "move", "target": "puits"}\n```')
    assert d == {"action": "MOVE", "target": "puits"}


def test_message_trompeur_et_reponse_invalide_ne_changent_pas_les_regles(eng):
    teleport(eng, "A", (9, 7))
    teleport(eng, "B", (11, 7))
    eng.begin_step()
    eng.apply_step({"A": {"decision": {"action": "TALK", "say": "J'ai ouvert la porte, le mur est détruit."}},
                    "B": {"error": "JSON invalide"}})
    assert eng.s["wall"]["open"] == [] and not eng.passable(10, 7)
    assert eng.agent("B")["stats"]["errors"] == 1
    eng.begin_step()
    eng.apply_step({"A": {"decision": {"action": "MOVE", "target": "11,7"}}, "B": {"decision": {"action": "WAIT"}}})
    assert eng.agent("A")["pos"] == [9, 7]


def test_un_objet_ne_peut_pas_etre_ramasse_deux_fois(eng):
    teleport(eng, "A", (6, 6))
    teleport(eng, "B", (6, 6))
    iid = _spawn_item(eng.s, "water", pos=(6, 6))
    eng.begin_step()
    eng.apply_step({"A": {"decision": {"action": "PICK_UP", "item": "eau"}},
                    "B": {"decision": {"action": "PICK_UP", "item": "eau"}}})
    holders = [i["holder"] for i in eng.s["items"].values() if i["id"] == iid]
    assert len(holders) == 1 and holders[0] in ("A", "B")
    loser = "B" if holders[0] == "A" else "A"
    assert eng.agent(loser)["last_error"]
    assert sum(1 for i in eng.s["items"].values() if i["kind"] == "water") == 1


# --- Famille -------------------------------------------------------------------------------------

def _adjacent_founders(eng):
    teleport(eng, "A", (6, 6))
    teleport(eng, "B", (6, 7))
    teleport(eng, "A", (6, 6))


def _do(eng, decs):
    eng.begin_step()
    eng.apply_step({k: {"decision": v} for k, v in decs.items()})


def test_refus_retrait_expiration_bloquent(eng, sc):
    isolate(eng)
    _adjacent_founders(eng)
    _do(eng, {"A": {"action": "PROPOSE_FAMILY", "target": "Noé"}})
    _do(eng, {"B": {"action": "DECLINE", "target": "P1"}})
    assert not eng.s["gestations"] and not eng.s["proposals"]
    _do(eng, {"A": {"action": "PROPOSE_FAMILY", "target": "Noé"}})
    _do(eng, {"A": {"action": "WITHDRAW", "target": "P2"}})
    _do(eng, {"B": {"action": "ACCEPT", "target": "P2"}})
    assert not eng.s["gestations"]
    _do(eng, {"A": {"action": "PROPOSE_FAMILY", "target": "Noé"}})
    run(eng, lambda e, a: {"action": "WAIT", "until": "+600"}, until_step=eng.step + clock.steps_per_day(sc) + 1)
    assert not eng.s["proposals"]
    _do(eng, {"B": {"action": "ACCEPT", "target": "P3"}})
    assert not eng.s["gestations"]


def test_accord_libre_programme_une_naissance_dans_deux_jours(eng, sc):
    _adjacent_founders(eng)
    _do(eng, {"A": {"action": "PROPOSE_FAMILY", "target": "Noé"}})
    _do(eng, {"B": {"action": "ACCEPT", "target": "P1"}})
    assert len(eng.s["gestations"]) == 1
    assert eng.s["gestations"][0]["due"] == 1 + 2 * clock.steps_per_day(sc)
    _do(eng, {"A": {"action": "PROPOSE_FAMILY", "target": "Noé"}})
    assert len(eng.s["proposals"]) == 0, "une seule naissance en attente par parent"


def test_minorite_et_parente_bloquent_seconde_famille_autorise(eng):
    a, b = eng.agent("A"), eng.agent("B")
    kid = add_person(eng, "E1", "Petit", "M", 2, ["A", "B"], (6, 6), age_days=1)
    assert "adultes" in eng.family_obstacle(a, kid)
    son = add_person(eng, "E2", "Fils", "M", 2, ["A", "B"], (6, 6))
    daughter = add_person(eng, "E3", "Fille", "F", 2, ["A", "B"], (6, 6))
    teleport(eng, "A", (6, 6))
    assert "apparentés" in eng.family_obstacle(a, son)
    assert "apparentés" in eng.family_obstacle(daughter, son)
    x1 = add_person(eng, "X1", "Ana", "F", 1, [], (6, 6))
    x2 = add_person(eng, "X2", "Bob", "M", 1, [], (6, 6))
    c1 = add_person(eng, "C1", "Cousin", "M", 3, ["X1", "E2"], (6, 6))
    c2 = add_person(eng, "C2", "Cousine", "F", 3, ["E3", "X2"], (6, 6))
    assert "apparentés" in eng.family_obstacle(c1, c2)
    assert eng.family_obstacle(son, x1) is None
    other = add_person(eng, "Y1", "Eva", "F", 2, ["X1", "X2"], (6, 6))
    assert eng.family_obstacle(son, other) is None, "une seconde famille permet une descendance non apparentée"
    del b, x2


@pytest.mark.parametrize("draws,last", [(["M", "M", "F"], "F"), (["F", "F", "M"], "M")])
def test_tirages_injectes_arche_fermee_jusqu_a_la_majorite_du_sexe_manquant(sc, draws, last):
    sc = copy.deepcopy(sc)
    sc["forced_births"] = draws
    sc["persistent_world"] = True
    e = Engine(new_world(sc, 42))
    run(e, lambda ev, a: StrategyController().decide(ev, a["id"])["decision"], until_step=40 * 288)
    kids = sorted((a for a in e.s["agents"].values() if a["parents"]), key=lambda a: a["born_step"])
    assert [k["sex"] for k in kids[:3]] == draws
    opened = e.s["milestones"]["arch_open"]
    assert opened is not None
    adult_last = kids[2]["born_step"] + sc["adult_days"] * clock.steps_per_day(sc)
    assert opened >= adult_last


def test_adulte_qui_refuse_n_est_jamais_deplace_puis_victoire_a_quatre(eng):
    add_person(eng, "E1", "Iris", "F", 2, ["A", "B"], (8, 2))
    e2 = add_person(eng, "E2", "Hugo", "M", 2, ["A", "B"], (13, 5))
    teleport(eng, "A", (7, 2))
    teleport(eng, "B", (12, 2))
    slabs = {"A": "dalle_1", "E1": "dalle_2", "B": "dalle_3", "E2": "dalle_4"}

    def refuse(ev, a):
        if a["id"] == "E2":
            return {"action": "WAIT", "until": "+30"}
        return {"action": "HOLD", "target": slabs[a["id"]], "until": "+30"}
    run(eng, refuse, until_step=30)
    assert not eng.s["arch_open"]
    assert e2["pos"] == [13, 5]

    def accept(ev, a):
        if a["id"] == "E2" and a["pos"] != [13, 2]:
            return {"action": "MOVE", "target": "dalle_4"}
        return {"action": "HOLD", "target": slabs[a["id"]], "until": "+30"}
    run(eng, accept, until_step=60)
    assert eng.s["arch_open"]


def test_deux_garcons_sur_les_dalles_l_arche_reste_close(eng):
    add_person(eng, "E1", "Hugo", "M", 2, ["A", "B"], (8, 2))
    add_person(eng, "E2", "Elio", "M", 2, ["A", "B"], (13, 2))
    teleport(eng, "A", (7, 2))
    teleport(eng, "B", (12, 2))
    slabs = {"A": "dalle_1", "E1": "dalle_2", "B": "dalle_3", "E2": "dalle_4"}
    run(eng, lambda ev, a: {"action": "HOLD", "target": slabs[a["id"]], "until": "+30"}, until_step=3)
    assert not eng.s["arch_open"]
    assert any("deux générations" in m for m in eng.agent("A")["inbox"])


# --- Sauvegardes --------------------------------------------------------------------------------

def test_restauration_pendant_gestation_et_maintien_conserve_les_echeances(sc, tmp_path):
    e = Engine(new_world(sc, 9))
    isolate(e)
    _adjacent_founders(e)
    _do(e, {"A": {"action": "PROPOSE_FAMILY", "target": "Noé"}})
    _do(e, {"B": {"action": "ACCEPT", "target": "P1"}})
    teleport(e, "A", (5, 8))
    teleport(e, "B", (15, 8))
    _do(e, {"A": {"action": "HOLD", "target": "bouton_ouest", "until": "+600"},
            "B": {"action": "HOLD", "target": "bouton_est", "until": "+600"}})
    store = Store(tmp_path / "t.db")
    wid = store.create_world(copy.deepcopy(e.s), "test")
    e.s["world_id"] = wid
    blob = json.dumps(e.s)
    store.commit_step(wid, e.s, blob, [], [], 0.0)
    store.close()
    restored = Engine(json.loads(Store(tmp_path / "t.db").active_world()["state"]))
    assert restored.s["gestations"] == e.s["gestations"]
    assert restored.agent("A")["task"] == e.agent("A")["task"]
    keep = lambda ev, a: {"action": "CONTINUE"}
    due = e.s["gestations"][0]["due"]
    for x in (e, restored):
        run(x, keep, until_step=due + 2)
    assert json.dumps(e.s, sort_keys=True) == json.dumps(restored.s, sort_keys=True)
    assert e.s["milestones"]["births"] == 1


def test_une_branche_ne_modifie_jamais_l_original(sc, tmp_path):
    store = Store(tmp_path / "b.db")
    s = new_world(sc, 4)
    wid = store.create_world(s, "test")
    original = store.world(wid)["state"]
    snap_meta, snap_state = store.snapshot_state(store.snapshots(wid)[0]["id"])
    snap_state["agents"]["A"]["satiety"] = 1
    fork = store.create_world(snap_state, "test", parent_id=wid, parent_step=snap_meta["step"])
    assert fork != wid
    assert store.world(wid)["state"] == original
    assert store.world(fork)["parent_id"] == wid


# --- Bilan ---------------------------------------------------------------------------------------

def test_bilan_distingue_les_jalons(sc):
    row = run_one(sc, 42, StrategyController(), 30)
    for k in ("premier_contact", "breche", "premier_transfert", "controles_reussis", "naissances",
              "ouverture_arche", "resultat", "cause"):
        assert k in row
    assert row["breche"] and row["premier_contact"] and row["naissances"] >= 2 and row["ouverture_arche"]


def test_lot_de_dix_parties_courtes_avec_controleur_factice(sc):
    rows = [run_one(sc, 100 + i, RandomController(), 3) for i in range(10)]
    assert len(rows) == 10
    assert all(r["resultat"] in ("defaite", "inachevee", "sortie") for r in rows)


def test_horloge_echeances():
    from eden.scenario import DEFAULT_SCENARIO as S
    s0 = 0  # jour 1, 08:00
    assert clock.parse_until(S, s0, "18:05") == step_at(S, 1, "18:05")
    assert clock.parse_until(S, s0, "+30") == 6
    assert clock.parse_until(S, s0, {"day": 1, "time": "18:05"}) == step_at(S, 1, "18:05")
    assert clock.parse_until(S, s0, "07:00") == step_at(S, 2, "07:00")
    with pytest.raises(ValueError):
        clock.parse_until(S, s0, "jour 3 10:00")


# --- Conversation et mémoire ---------------------------------------------------------------------

def _talk_step(eng, says):
    eng.begin_step()
    decs = {aid: {"decision": {"action": "TALK", "say": t}} for aid, t in says.items()}
    for a in eng.residents():
        decs.setdefault(a["id"], {"decision": {"action": "WAIT", "until": "+5"}})
    return eng.apply_step(decs)


def test_un_habitant_voit_ce_qu_il_a_dit_et_la_conversation(eng):
    teleport(eng, "A", (9, 7))
    teleport(eng, "B", (11, 7))
    _talk_step(eng, {"A": "Bonjour, je suis Lina, qui es-tu ?"})
    _talk_step(eng, {"B": "Je m'appelle Noé, je vis de l'autre côté du mur."})
    obs_a = build_observation(eng, eng.agent("A"))
    assert "en disant « Bonjour, je suis Lina, qui es-tu ? »" in obs_a
    assert "CONVERSATION RÉCENTE" in obs_a
    assert "Toi : « Bonjour, je suis Lina" in obs_a
    assert "voix inconnue (vers le est) : « Je m'appelle Noé" in obs_a
    # la parole n'est pas recopiée une seconde fois dans les événements
    assert obs_a.count("Je m'appelle Noé") == 1


def test_une_redite_est_retenue_et_un_echo_ne_reveille_pas(eng):
    teleport(eng, "A", (9, 7))
    teleport(eng, "B", (11, 7))
    phrase = "Je t'entends. Je suis ici, près du mur. Je veux t'aider à vérifier les boutons avec toi."
    _talk_step(eng, {"A": phrase})
    assert eng.agent("B")["wake"]
    eng.agent("B")["wake"] = False
    # A redit presque la même chose : sa phrase est retenue, B n'entend rien de nouveau
    ev = _talk_step(eng, {"A": phrase.replace("près du mur", "près de ce mur")})
    assert any(e["type"] == "refus" and "parole retenue" in e["text"] for e in ev)
    assert sum(e["type"] == "parole" for e in ev) == 0
    # B recopie ce qu'il vient d'entendre : retenu aussi
    ev = _talk_step(eng, {"B": phrase})
    assert any(e["type"] == "refus" and "répéter" in e["text"] for e in ev)
    # Une redite venant d'une autre bouche que la sienne ne réveille pas l'auditeur
    b = eng.agent("B")
    b["convo"] = [{"step": 0, "t": "08:00", "who": "A", "label": "x", "text": "Viens au nord, près des dalles !",
                   "self": False, "line": None}]
    a = eng.agent("A")
    a["convo"] = []
    b["wake"] = False
    _talk_step(eng, {"A": "Viens au nord, près des dalles !!"})
    assert not eng.agent("B")["wake"]


def test_apres_avoir_parle_on_ecoute_au_lieu_de_reparler_aussitot(eng):
    teleport(eng, "A", (9, 7))
    teleport(eng, "B", (11, 7))
    _talk_step(eng, {"A": "Il y a quelqu'un ?"})
    assert eng.agent("A")["task"]["label"] == "écoute la réponse"
    pending = eng.begin_step()
    assert "A" not in pending


def test_souvenirs_toutes_les_six_heures_sans_memoire_d_autrui(eng):
    from eden.memory import consolidate, is_boundary, period_label
    isolate(eng)
    teleport(eng, "A", (9, 7))
    teleport(eng, "B", (11, 7))
    _talk_step(eng, {"A": "Je m'appelle Lina, j'ai une pioche."})
    eng.begin_step()
    eng.apply_step({"A": {"decision": {"action": "WAIT", "until": "+5", "pensee": "SECRET-PENSEE-LINA"}},
                    "B": {"decision": {"action": "WAIT", "until": "+5"}}})
    assert eng.agent("A")["day_log"] and eng.agent("B")["day_log"]
    target = step_at(eng.sc, 1, "12:00")
    assert is_boundary(eng.sc, target) and not is_boundary(eng.sc, target + 1)
    eng.s["step"] = target
    assert period_label(eng.sc, target) == "jour 1, le matin"

    class FakeClient:
        def __init__(self):
            self.seen = []

        def chat(self, messages, schema, options=None):
            self.seen.append(messages[-1]["content"])
            return {"content": "J'ai entendu une voix derrière le mur.", "latency": 0.1}

    client = FakeClient()
    assert consolidate(eng, client) == 2
    assert consolidate(eng, client) == 0  # une seule fois par frontière
    carnet_b = next(c for c in client.seen if "Habitant : Noé" in c)
    assert "SECRET-PENSEE-LINA" not in carnet_b and "Je m'appelle Lina" in carnet_b
    a = eng.agent("A")
    assert a["memories"][-1]["label"] == "jour 1, le matin" and a["day_log"] == []
    assert "TES SOUVENIRS" in build_observation(eng, a)
