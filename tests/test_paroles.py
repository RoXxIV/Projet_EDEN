"""Paroles : avertissement de recopie et coupe propre des phrases trop longues."""
from eden.actions import shorten
from eden.engine import Engine, new_world
from eden.prompt import system_prompt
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
    assert any("reprenait presque mot pour mot ce que voix 1" in m for m in lina["inbox"])
    assert eng._check_repeat(lina, "Je suis près du puits, à l'ouest. Que vois-tu de ton côté ?")
    assert sum("mot pour mot" in m for m in lina["inbox"]) == 1


def test_le_monde_eden_reste_inchange():
    eng = _eng("eden")
    lina = eng.agent("A")
    eng.convo_add(lina, "B", "voix 1", NOE)
    eng._check_repeat(lina, LINA)
    assert not any("mot pour mot" in m for m in lina["inbox"])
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
