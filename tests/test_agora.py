"""Agora : six agents, vie sociale seule. Tests sans Ollama (client factice)."""
import json
from pathlib import Path

from eden.agora.runner import AgoraRunner, Store
from eden.agora.world import Agora, DecisionError, load_definition, new_state
from eden.config import DEFAULT_CONFIG

MODELE = Path(__file__).resolve().parent.parent / "eden" / "agora" / "modele.jsonc"


def _world():
    d = load_definition(MODELE)
    return Agora(new_state(d), d), d


def test_le_modele_charge_six_habitants():
    w, d = _world()
    assert [h["nom"] for h in d["habitants"]] == ["Inès", "Malik", "Jeanne", "Théo", "Yasmine", "Paul"]
    assert "Vous pouvez parler." in w.system_prompt("a1") and "Agora" not in w.system_prompt("a1")


def test_la_parole_est_entendue_par_tous_et_marquee_nouvelle():
    w, _ = _world()
    w.apply("a1", {"action": "PARLER", "texte": "Bonjour à tous, je suis Inès.", "pensee": "Je me lance."})
    w.advance()
    obs = w.observation("a2")
    assert "Inès : « Bonjour à tous, je suis Inès. » ← nouveau" in obs
    assert "Je me lance" not in obs                 # la pensée reste privée
    w.mark_seen("a2")
    assert "← nouveau" not in w.observation("a2")


def test_un_message_prive_n_est_lu_que_par_son_destinataire():
    w, _ = _world()
    w.apply("a1", {"action": "ECRIRE_A", "destinataire": "Paul", "texte": "Tu es là ?", "pensee": "."})
    assert "Inès → toi : « Tu es là ? »" in w.observation("a6")
    assert "Tu es là ?" not in w.observation("a3")
    assert "Toi → Paul" in w.observation("a1")


def test_carnet_prive_bibliotheque_et_projets():
    w, _ = _world()
    w.apply("a1", {"action": "NOTER", "texte": "Malik semble calme.", "pensee": "."})
    assert "Malik semble calme" in w.observation("a1") and "Malik semble calme" not in w.observation("a2")
    w.apply("a2", {"action": "PUBLIER", "titre": "Charte", "texte": "Article 1 : on s'écoute.", "pensee": "."})
    assert "« Charte », par Malik" in w.observation("a3")
    assert "lis « Charte »" in w.apply("a3", {"action": "LIRE", "titre": "charte", "pensee": "."})
    assert "Article 1 : on s'écoute." in w.observation("a3")
    w.apply("a3", {"action": "CREER_PROJET", "titre": "Nom de la communauté", "texte": "Trouver un nom.", "pensee": "."})
    assert "rejoins d'abord" in w.apply("a4", {"action": "CONTRIBUER", "titre": "Nom", "texte": "Les Lucioles", "pensee": "."})
    w.apply("a4", {"action": "REJOINDRE_PROJET", "titre": "nom de la communaute", "pensee": "."})
    w.apply("a4", {"action": "CONTRIBUER", "titre": "Nom de la communauté", "texte": "Les Lucioles", "pensee": "."})
    assert "Théo : Les Lucioles" in w.observation("a5")


def test_une_redite_n_est_citee_qu_une_fois():
    w, _ = _world()
    for aid in ("a1", "a2", "a1"):
        w.apply(aid, {"action": "PARLER", "texte": "On choisit un nom ?", "pensee": "."})
    obs = w.observation("a3")
    assert obs.count("On choisit un nom ?") == 1 and "×3" in obs


def test_l_ordre_tourne_a_chaque_ronde():
    w, _ = _world()
    first = [w.current()]
    for _ in range(6):
        w.advance()
    first.append(w.current())
    assert first == ["a1", "a2"] and w.s["round"] == 1


def test_decisions_invalides():
    w, _ = _world()
    for bad, msg in (("rien", "aucun objet JSON"), ('{"action": "VOLER", "pensee": "."}', "action inconnue"),
                     ('{"action": "PARLER", "pensee": "."}', "exige le champ « texte »")):
        try:
            w.parse(bad)
            raise AssertionError("aurait dû échouer")
        except DecisionError as e:
            assert msg in str(e)
    assert "personne ne s'appelle" in w.apply("a1", {"action": "ECRIRE_A", "destinataire": "Zoé", "texte": "x", "pensee": "."})


class FakeClient:
    model = "factice"

    def __init__(self):
        self.n = 0

    def chat(self, messages, schema, options=None, think=None):
        self.n += 1
        if schema is None:
            content = "J'ai rencontré les autres et nous avons parlé d'un nom."
        else:
            me = messages[0]["content"].split(".")[0].replace("Tu es ", "")
            content = json.dumps({"action": "PARLER", "texte": f"Bonjour, je suis {me} ({self.n}).", "pensee": "Bien."})
        return {"content": content, "thinking": "", "latency": 0.01, "tokens_in": 100, "tokens_out": 20, "truncated": False}

    def try_start_server(self):
        return False


def test_la_boucle_joue_sauvegarde_et_reprend(tmp_path):
    d = load_definition(MODELE)
    cfg = {**DEFAULT_CONFIG, "agora": {"pause_entre_tours_s": 0}}
    store = Store(tmp_path / "agora.db")
    r = AgoraRunner(cfg, d, store, log=lambda m: None, client=FakeClient())
    for _ in range(50):
        r.play_turn()
    s = r.snapshot()
    assert s["round"] == 8 and len(s["room"]) == 50
    assert all(len(a["memories"]) >= 1 for a in s["agents"].values())     # un souvenir toutes les 8 actions
    store.close()
    store2 = Store(tmp_path / "agora.db")
    r2 = AgoraRunner(cfg, d, store2, log=lambda m: None, client=FakeClient())
    assert r2.snapshot()["round"] == 8 and len(r2.snapshot()["room"]) == 50     # reprise au même tour
    assert store2.last_call("a1")["prompt"].startswith("MOMENT")
    store2.close()
