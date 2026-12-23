"""Paroles : avertissement de recopie et coupe propre des phrases trop longues."""
from eden.actions import shorten
from eden.engine import Engine, new_world
from eden.prompt import build_observation, conversation_lines, system_prompt
from eden.scenario import apply_map, preset, with_map

NOE = "Lina, je suis de retour près de la maison. J'ai vu une plaque en M3, mais elle est vide."
LINA = "Noé, je suis de retour près de la maison. J'ai vu une plaque en M3, mais elle est vide."


def _eng(name):
    return Engine(new_world(apply_map(with_map(preset(name))), 42))


def test_recopier_une_phrase_entendue_est_signale_mais_prononce():
    eng = _eng("pierres")
    lina = eng.agent("A")
    eng.convo_add(lina, "B", "voix 1, inconnue (vers l'est)", NOE)
    assert eng._check_repeat(lina, LINA) == LINA
    assert lina["copy_note"]["n"] == 1 and not any(LINA in m for m in lina["inbox"])   # signalé sans citer
    assert any("reprenaient presque mot pour mot celles de voix 1" in l for l in conversation_lines(lina, step=eng.step))
    assert eng._check_repeat(lina, "Je suis près du puits, à l'ouest. Que vois-tu de ton côté ?")
    assert "copy_note" not in lina                                                   # une vraie phrase efface le compteur


def test_le_monde_eden_reste_inchange():
    eng = _eng("eden")
    lina = eng.agent("A")
    eng.convo_add(lina, "B", "voix 1", NOE)
    eng._check_repeat(lina, LINA)
    assert "copy_note" not in lina
    assert "200 caractères" not in system_prompt(preset("eden"))
    assert "200 caractères" in system_prompt(preset("pierres"))


def test_une_phrase_trop_longue_est_coupee_proprement():
    long = NOE + " As-tu découvert quelque chose près du puits ou près des plaques 1 et 3 ? Peux-tu me dire si ces zones sont sûres"
    assert shorten(long, 200).endswith("plaques 1 et 3 ?")
    cut = shorten("mot " * 80, 200)
    assert len(cut) <= 200 and cut.endswith("mot…")


def test_le_nom_qu_une_voix_se_donne():
    from eden.engine import claimed_name, towards
    assert claimed_name("Bonjour Noé, je suis Lina. Tu es là ?") == "Lina"
    assert claimed_name("Je m'appelle Noé, je vis ici.") == "Noé"
    assert claimed_name("Je suis à D8, près du puits.") is None
    assert claimed_name("Je suis content de t'entendre.") is None
    assert towards("ouest") == "vers l'ouest" and towards("nord-est") == "vers le nord-est"


def test_les_reglages_d_echantillonnage_sont_transmis_a_ollama():
    from eden.config import DEFAULT_CONFIG
    from eden.ollama import OllamaClient
    c = OllamaClient({**DEFAULT_CONFIG["ollama"], "top_p": 0.8, "min_p": 0, "presence_penalty": 1.5})
    assert c.options["top_p"] == 0.8 and c.options["min_p"] == 0 and c.options["presence_penalty"] == 1.5
    assert "top_k" not in OllamaClient(dict(DEFAULT_CONFIG["ollama"])).options   # absent : valeur du modèle


def test_un_echo_alterne_n_est_cite_qu_une_fois_dans_la_fiche():
    """Sonde de l'audit externe : dix émissions identiques, une seule citation."""
    phrase = "Bonjour, est-ce que quelqu'un est là ?"
    e = Engine(new_world(preset("pierres"), 42))
    for step in range(13):
        pending = e.begin_step()
        for aid in pending:
            if step >= 1:
                assert build_observation(e, e.agent(aid)).count(phrase) == 1
        e.apply_step({aid: {"decision": {"action": "TALK", "say": phrase, "pensee": "test"}} for aid in pending})
    assert sum(1 for c in e.agent("A")["convo"]) >= 10                    # le brut reste complet


def test_le_regroupement_garde_les_changements_de_sens():
    lina = {"inbox": [], "convo": []}
    for n, (who, txt) in enumerate([("A", "J'ai de l'eau."), ("B", "Je n'ai pas d'eau."), ("A", "Viens à 17 h."),
                                    ("B", "Viens à 18 h."), ("A", "Va au puits."), ("B", "Va au potager.")]):
        lina["convo"].append({"step": n, "t": f"08:{n:02d}", "who": who, "label": "Toi" if who == "A" else "voix 1",
                              "text": txt, "self": who == "A", "line": None})
    lines = conversation_lines(lina, limit=10)
    assert len(lines) == 6


def test_une_case_une_heure_ou_un_lieu_different_n_est_pas_une_redite():
    from eden.engine import similar
    assert not similar("Je vais chercher de l'eau au puits en E6.", "Je vais chercher de l'eau au puits en F6.")
    assert not similar("Retrouve-moi près de la plaque à 17h30.", "Retrouve-moi près de la plaque à 18h30.")
    assert not similar("Je vais aller près du puits.", "Je vais aller près du potager.")
    assert similar("Je vais aller près du puits, attends-moi.", "Je vais aller près du puits, attends moi !")
    assert similar("J'aimerais te connaître, Lina. As-tu des projets pour aujourd'hui ?",
                   "J'aimerais mieux te connaître, Lina. As-tu des projets pour aujourd'hui ?")


def test_un_nouveau_rendez_vous_reveille_l_auditeur():
    eng = _eng("pierres")
    lina, noe = eng.agent("A"), eng.agent("B")
    lina["pos"], noe["pos"] = [9, 6], [11, 6]
    woken = []
    for msg in ("Rendez-vous près de la plaque à 17h30.", "Rendez-vous près de la plaque à 18h30."):
        while True:                                          # attendre que Noé ait une décision à prendre
            pending = eng.begin_step()
            if "B" in pending:
                break
            eng.apply_step({aid: {"decision": {"action": "WAIT", "pensee": "t"}} for aid in pending})
        eng.apply_step({aid: {"decision": {"action": "TALK", "say": msg, "pensee": "t"} if aid == "B"
                              else {"action": "WAIT", "pensee": "t"}} for aid in pending})
        woken.append(lina["heard_wake"].get("B"))
        for _ in range(6):                                   # 30 min de jeu entre les deux messages
            pending = eng.begin_step()
            eng.apply_step({aid: {"decision": {"action": "WAIT", "pensee": "t"}} for aid in pending})
    assert woken[0] is not None and woken[1] is not None and woken[1] > woken[0]
    assert [c["text"][-7:] for c in lina["convo"]] == ["17h30.", "18h30."] or len(lina["convo"]) == 2


def test_la_soif_critique_passe_en_tete_de_fiche():
    eng = _eng("pierres")
    lina = eng.agent("A"); lina["hydration"] = 8
    obs = build_observation(eng, lina)
    assert obs.startswith("URGENCE VITALE — tu es épuisé·e, la tête te tourne : sans boire, tu mourras vers")
    assert "CORPS : soif — tu es épuisé·e" in obs
    assert "tu meurs" in system_prompt(eng.sc)
    lina["hydration"] = 90
    assert not build_observation(eng, lina).startswith("URGENCE")
