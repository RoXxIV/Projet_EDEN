"""Tabula Rasa : un modèle seul face à un fichier texte. Tests sans Ollama."""
import json
import shutil
from pathlib import Path

from eden.config import DEFAULT_CONFIG
from eden.tabula.app import Tabula
from eden.tabula.core import DecisionError, apply, load_definition, messages, parse

MODELE = Path(__file__).resolve().parent.parent / "eden" / "tabula" / "modele.jsonc"


def test_le_modele_ne_recoit_que_la_consigne_le_mode_d_emploi_et_le_fichier():
    d = load_definition(MODELE)
    m = messages(d, "Bonjour.\nDeuxième ligne")
    assert m[0] == {"role": "system", "content": "Tu peux écrire."}
    assert "----------\nBonjour.\nDeuxième ligne\n----------" in m[1]["content"]
    assert "1|" not in m[1]["content"]                          # pas de numéros recopiables
    assert "itération" not in m[1]["content"].lower()          # aucun compteur visible
    assert len(messages({**d, "consigne": ""}, "")) == 1       # variante sans instruction


def test_les_quatre_actions():
    assert apply("", {"action": "WRITE", "content": "Bonjour."}) == ("Bonjour.", "ajouté")
    assert apply("a", {"action": "WRITE", "content": "b"})[0] == "a\nb"
    assert apply("a\nb\nc", {"action": "DELETE", "start": 2, "end": 2})[0] == "a\nc"
    assert apply("a\nb", {"action": "DELETE", "start": 5, "end": 9})[0] == "a\nb"      # rien à supprimer
    assert apply("a\nb", {"action": "REPLACE", "content": "z"})[0] == "z"
    assert apply("a", {"action": "WAIT"})[0] == "a"


def test_reponses_invalides():
    for bad in ("rien", '{"action": "FLY"}', '{"action": "WRITE"}', '{"action": "DELETE", "start": 1}'):
        try:
            parse(bad)
            raise AssertionError(bad)
        except DecisionError:
            pass


class FakeClient:
    model = "factice"

    def __init__(self, replies):
        self.replies = list(replies)

    def chat(self, messages, schema, options=None, think=None):
        return {"content": self.replies.pop(0), "thinking": "", "latency": 0.01, "tokens_in": 50, "tokens_out": 10,
                "truncated": False}

    def try_start_server(self):
        return False


def test_iterations_historique_reprise_et_reinitialisation(tmp_path):
    shutil.copy(MODELE, tmp_path / "monde.jsonc")
    d = load_definition(tmp_path / "monde.jsonc")
    replies = [json.dumps({"action": "WRITE", "content": "Je suis là."}), "pas du JSON",
               json.dumps({"action": "WRITE", "content": "Je suis là."}), json.dumps({"action": "WAIT"})]
    t = Tabula(tmp_path, d, DEFAULT_CONFIG, log=lambda m: None, client=FakeClient(replies))
    for _ in range(4):
        t.iterate()
    assert (tmp_path / "world.txt").read_text(encoding="utf-8") == "Je suis là.\nJe suis là."
    p = t.payload()
    assert p["iteration"] == 4 and p["metrics"]["actions"]["erreur"] == 1 and p["metrics"]["repeat_rate"] == 0.5
    assert t.entry(2)["raw"] == "pas du JSON"
    t2 = Tabula(tmp_path, d, DEFAULT_CONFIG, log=lambda m: None, client=FakeClient([]))
    assert t2.state["iteration"] == 4 and len(t2.history) == 4                       # reprise
    t2.reset()
    assert t2.text == "" and t2.state["iteration"] == 0
    assert list((tmp_path / "archives").iterdir())                                   # l'ancienne est rangée


def test_suspendu_quand_le_fichier_deborde(tmp_path):
    shutil.copy(MODELE, tmp_path / "monde.jsonc")
    d = {**load_definition(tmp_path / "monde.jsonc"), "taille_max_caracteres": 10}
    t = Tabula(tmp_path, d, DEFAULT_CONFIG, log=lambda m: None, client=FakeClient([]))
    t.text = "x" * 11
    assert "Suspendu" in t.blocked()


def test_une_consigne_changee_range_l_ancienne_experience(tmp_path):
    shutil.copy(MODELE, tmp_path / "monde.jsonc")
    d = load_definition(tmp_path / "monde.jsonc")
    t = Tabula(tmp_path, d, DEFAULT_CONFIG, log=lambda m: None,
               client=FakeClient([json.dumps({"action": "WRITE", "content": "Avant."})]))
    t.iterate()
    t2 = Tabula(tmp_path, {**d, "consigne": "Solitude"}, DEFAULT_CONFIG, log=lambda m: None, client=FakeClient([]))
    assert t2.state["iteration"] == 0 and t2.text == "" and t2.state["consigne"] == "Solitude"
    assert (tmp_path / "etat.json").exists()
    arch = list((tmp_path / "archives").iterdir())
    assert len(arch) == 1 and (arch[0] / "world.txt").read_text(encoding="utf-8") == "Avant."
    t3 = Tabula(tmp_path, {**d, "consigne": "Solitude"}, DEFAULT_CONFIG, log=lambda m: None, client=FakeClient([]))
    assert len(list((tmp_path / "archives").iterdir())) == 1                       # même consigne : on reprend
