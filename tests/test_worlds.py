"""Architecture multi-mondes : un dossier par monde, carte en texte, menu de lancement."""
import json
from pathlib import Path

import pytest

from eden.controllers import RandomController
from eden.engine import Engine, new_world
from eden.scenario import ScenarioError, preset
from eden.storage import Store
from eden.worlds import choose_world, create_world, ensure_worlds, list_worlds, load_world


def play(sc, seed=5, steps=120):
    eng = Engine(new_world(sc, seed))
    ctl = RandomController()
    for _ in range(steps):
        if eng.s["ended"]:
            break
        pending = eng.begin_step()
        eng.apply_step({aid: {"decision": ctl.decide(eng, aid)["decision"]} for aid in pending})
    return eng.s


def test_premier_lancement_cree_les_mondes_de_base(tmp_path):
    made = ensure_worlds(tmp_path, log=lambda m: None)
    assert set(made) == {"pierres", "eden"}
    d = tmp_path / "mondes" / "eden"            # référence V4 : ancien format
    data = json.loads((d / "monde.json").read_text(encoding="utf-8"))
    assert list(data)[:4] == ["name", "modele", "description", "carte"]
    assert len(data["carte"]) == 15 and all(len(r) == 21 for r in data["carte"])
    assert data["carte"][0][10] == "A" and data["carte"][7][10] == "#"
    d = tmp_path / "mondes" / "pierres"         # nouveau format, commenté
    text = (d / "monde.jsonc").read_text(encoding="utf-8")
    assert '"nom": "pierres"' in text and "// " in text and not (d / "monde.json").exists()
    for name in made:
        assert (tmp_path / "mondes" / name / "reglages.json").exists()
    assert ensure_worlds(tmp_path) == []  # une seule fois


@pytest.mark.parametrize("name", ["pierres", "eden"])
def test_un_monde_en_dossier_joue_exactement_comme_son_modele(tmp_path, name):
    ensure_worlds(tmp_path, log=lambda m: None)
    _, sc = load_world(tmp_path / "mondes" / name, {})
    from eden import world_format
    ref = (world_format.to_scenario(world_format.read_jsonc(Path(world_format.__file__).parent / "modeles" / "pierres.jsonc"))
           if name == "pierres" else preset(name))
    a, b = play(sc), play(ref)
    for key in ("step", "agents", "items", "wall", "objects", "ended"):
        assert a[key] == b[key], key


def test_anciennes_donnees_reprises_dans_le_bon_monde(tmp_path):
    old = Store(tmp_path / "eden.db")
    old.create_world(new_world(preset("eden"), 42), "ollama")
    old.close()
    (tmp_path / "config.json").write_text(json.dumps({"simulation": {"scenario": "pierres"}}), encoding="utf-8")
    ensure_worlds(tmp_path, log=lambda m: None)
    assert (tmp_path / "eden.db").exists()  # l'original reste
    assert (tmp_path / "mondes" / "eden" / "eden.db").exists()
    assert not (tmp_path / "mondes" / "pierres" / "eden.db").exists()
    info = {w["name"]: w for w in list_worlds(tmp_path)}
    assert info["eden"]["parties"] == 1 and info["pierres"]["parties"] == 0


def test_creer_un_monde_depuis_un_modele_ou_une_copie(tmp_path):
    ensure_worlds(tmp_path, log=lambda m: None)
    d = create_world(tmp_path, "essai_1", "pierres")
    assert '"nom": "essai_1"' in (d / "monde.jsonc").read_text(encoding="utf-8")
    (d / "reglages.json").write_text(json.dumps({"ollama": {"model": "qwen3:4b"}}), encoding="utf-8")
    d2 = create_world(tmp_path, "essai_2", "essai_1")
    cfg, sc = load_world(d2, {"ollama": {"model": "qwen3:8b", "temperature": 0.7}})
    assert cfg["ollama"] == {"model": "qwen3:4b", "temperature": 0.7}
    assert sc["arch_mode"] == "plates" and sc["name"] == "essai_2"
    with pytest.raises(ValueError):
        create_world(tmp_path, "essai_1", "pierres")
    with pytest.raises(ValueError):
        create_world(tmp_path, "../dehors", "pierres")


def _edit(d, fn):
    from eden import world_format
    f = d / "monde.jsonc"
    data = world_format.read_jsonc(f)
    fn(data)
    f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_carte_personnalisee_murs_et_arche_suivent_le_dessin(tmp_path):
    ensure_worlds(tmp_path, log=lambda m: None)
    d = create_world(tmp_path, "labyrinthe", "pierres")

    def redraw(data):
        rows = [list(r) for r in data["carte"]]
        rows[0][10] = "#"
        rows[1][10] = "A"          # l'arche descend d'une case
        for x in range(0, 4):
            rows[10][x] = "#"      # un mur supplémentaire au sud-ouest
        data["carte"] = ["".join(r) for r in rows]
        data["mecanismes"][2]["objet"] = "K2"   # le mécanisme suit l'arche
    _edit(d, redraw)
    _, sc = load_world(d, {})
    eng = Engine(new_world(sc, 1))
    assert sc["arch"] == [10, 1] and eng.s["objects"]["arche"]["pos"] == [10, 1]
    assert eng.is_wall(2, 10) and not eng.passable(2, 10) and eng.is_arch(10, 1)
    assert eng.is_wall(10, 0) and not eng.is_wall(11, 0)


@pytest.mark.parametrize("bad, msg", [
    (lambda d: d["carte"].__setitem__(3, d["carte"][3] + "."), "ligne 4 : 22 caractères"),
    (lambda d: d["carte"].__setitem__(3, "Z" + d["carte"][3][1:]), "sans légende : Z"),
    (lambda d: d["habitants"][0].__setitem__("depart", "K5"), "n'est pas praticable"),
    (lambda d: d["habitants"][0].__setitem__("depart", "Z40"), "hors de la carte"),
    (lambda d: d["mecanismes"][0].__setitem__("marche_si", ["A1"]), "n'est pas une plaque"),
    (lambda d: d["sens"].__setitem__("ouïe", 3), "clé\\(s\\) inconnue"),
    (lambda d: d["mecanismes"].pop(), "l'arche a besoin d'un mécanisme"),
])
def test_monde_mal_decrit_message_clair(tmp_path, bad, msg):
    ensure_worlds(tmp_path, log=lambda m: None)
    d = create_world(tmp_path, "casse", "pierres")
    _edit(d, bad)
    with pytest.raises(ScenarioError, match=msg):
        load_world(d, {})


def test_menu_de_lancement(tmp_path):
    ensure_worlds(tmp_path, log=lambda m: None)
    names = [w["name"] for w in list_worlds(tmp_path)]
    out = []

    def asker(answers):
        it = iter(answers)
        return lambda prompt: next(it)
    # Entrée vide : le dernier monde utilisé.
    assert choose_world(tmp_path, "pierres", ask=asker([""]), say=out.append).name == "pierres"
    assert choose_world(tmp_path, None, ask=asker([str(names.index("eden") + 1)]), say=out.append).name == "eden"
    # Créer un monde depuis le menu, puis le lancer.
    made = choose_world(tmp_path, None, ask=asker([str(len(names) + 1), "mon_monde", "1", ""]), say=out.append)
    assert made.name == "mon_monde" and ((made / "monde.json").exists() or (made / "monde.jsonc").exists())
    assert choose_world(tmp_path, None, ask=asker(["q"]), say=out.append) is None
