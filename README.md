# EDEN

**Une expérience de simulation multi-agents locale : deux habitants pilotés par un petit modèle de langage tentent de survivre de part et d'autre d'un mur, sans qu'on leur explique les règles de leur monde.**

EDEN observe ce qu'un LLM de 8 milliards de paramètres, qui tourne sur une carte graphique grand public, comprend d'un monde physique simple. Il ne connaît que ce qu'il a lui-même vu, entendu ou essayé. Tout tourne en local avec [Ollama](https://ollama.com) : aucun compte, aucune clé d'API, aucun service payant.

> **Statut : prototype de recherche personnelle.** Les règles, le moteur et les prompts changent d'une version à l'autre. Les résultats observés sont décrits avec leurs limites dans [`RAPPORT_TECHNIQUE_EDEN.md`](RAPPORT_TECHNIQUE_EDEN.md) et [`Audit_EDEN.md`](Audit_EDEN.md).

## Le monde

Une carte de 21 × 15 cases, coupée en deux par un mur de pierre.

- **À l'ouest**, Lina : une maison, un **puits** (l'eau) et une **pioche**.
- **À l'est**, Noé : une maison, un **potager** (la nourriture) et un **panier**. **Noé n'a pas d'eau.**
- Toutes les 30 minutes de jeu, la faim et la soif augmentent. Sans eau, on tient 25 h.

Dans le scénario actuel, **`pierres`** :

- Le puits et le potager ne sont ouverts que si **leur plaque est chargée**. Au départ, une grosse pierre repose sur chacune.
- Au nord, une **arche** dans le mur est fermée par une grille. Elle se lève quand **ses deux plaques**, une de chaque côté, sont chargées en même temps.
- Une plaque se charge avec une pierre ou en se tenant dessus. Une pierre peut se faire rouler, lentement.
- Amener sa pierre à l'arche **ferme sa propre ressource**. L'autre voie consiste à frapper quatre fois la même case du mur à la pioche.

**Personne ne l'explique aux habitants.** Ils ne perçoivent que des effets : « la plaque remonte », « un couvercle se referme sur le puits », « la grille se lève ». La question de l'expérience : comprennent-ils le mécanisme, se parlent-ils à travers le mur, coopèrent-ils, avant que Noé meure de soif ?

Le scénario précédent, **`eden`**, est toujours disponible. Les deux habitants y doivent tenir deux boutons ensemble chaque jour à 18 h, et l'arche s'ouvre sur l'extérieur quand quatre adultes de deux générations se tiennent sur quatre dalles.

## Comment ça marche

```mermaid
flowchart LR
    M[Moteur Python<br/>seule autorité sur le monde] -->|observation privée<br/>de chaque habitant| P[Prompt]
    P --> O[Ollama<br/>qwen3:8b]
    O -->|une action JSON<br/>contrainte par schéma| V[Validation]
    V --> M
    M -->|état à chaque pas| DB[(SQLite)]
    DB --> UI[Interface web<br/>Vue.js]
```

- **Le moteur décide de tout** : déplacements, perception, faim, plaques, naissances. Le modèle ne fait que **choisir une action** (MOVE, INSPECT, PICK_UP, TALK, USE…) parmi celles que le moteur valide.
- **Perception limitée** :
  - **vue** : 6 cases, bloquée par le mur ;
  - **ouïe** : 6 cases, à travers le mur ;
  - **mémoire** : un carnet personnel, résumé toutes les 6 h de jeu.
  - Un habitant ne reçoit jamais l'état du monde, ni la mémoire d'un autre, ni la solution.
- **Temps** : un pas vaut 5 minutes de jeu. Le modèle n'est appelé que quand un habitant doit décider. Une journée de jeu prend 7 à 13 minutes réelles sur une RTX 2070.
- **Persistance** : l'état est enregistré à chaque pas. On ferme l'application, elle reprend exactement au même pas. Quand un monde s'éteint, un nouveau démarre.
- **Traçabilité** : chaque décision est enregistrée avec le prompt exact envoyé au modèle et sa réponse brute.

## Démarrer

Prérequis : Windows, Python 3.11 et [Ollama](https://ollama.com) installé. Le modèle `qwen3:8b` (environ 5 Go) est téléchargé au premier lancement s'il manque. Une carte graphique de 8 Go de VRAM suffit.

```powershell
git clone https://github.com/RoXxIV/Projet_EDEN.git
cd Projet_EDEN
python -m venv .venv
.\.venv\Scripts\python -m eden
```

L'interface s'ouvre dans le navigateur sur <http://127.0.0.1:8765>. Le moteur n'utilise que la bibliothèque standard de Python. Vue.js est fourni dans `eden/web/vendor/`.

- **Démo sans modèle** : `python -m eden --demo`. Un contrôleur de test qui connaît la solution joue à la place du LLM, pour voir le moteur tourner.
- **Exécutable autonome** : `powershell -ExecutionPolicy Bypass -File build_exe.ps1` construit `EDEN.exe` avec PyInstaller.
- **Tests** : `pip install -r requirements-dev.txt` puis `pytest` (74 tests).
- **Plusieurs mondes** : au lancement, EDEN demande quel monde charger ou propose d'en créer un. Chaque monde est un dossier `eden_data/mondes/<nom>/` avec son fichier `monde.jsonc` (carte dessinée, légende, mécanismes, habitants, règles, en français et commenté), ses réglages et ses parties. Voir [docs/MONDES.md](docs/MONDES.md).
- **Paramètres** : réglages communs dans `eden_data/config.json`, réglages propres à chaque monde dans son `reglages.json`. Voir le [guide d'utilisation](docs/GUIDE.md).

## Structure

```
eden/
  engine.py       moteur : règles, perception, plaques, paroles, besoins
  scenario.py     modèles « eden » et « pierres », carte en texte, validation d'un monde
  worlds.py       un dossier par monde : menu de lancement, création, reprise des anciennes données
  prompt.py       observation privée envoyée au modèle, prompt système
  actions.py      contrat d'action et schéma JSON imposé à Ollama
  controllers.py  contrôleurs : Ollama, démo, aléatoire, rejeu
  memory.py       carnet et souvenirs des habitants
  runner.py       boucle de vie du monde, reprise, branches
  storage.py      persistance SQLite
  server.py       API HTTP locale
  web/            interface (Vue.js, rendu pixel art sur canvas)
tests/            critères d'acceptation et tests du scénario « pierres »
docs/GUIDE.md     guide d'utilisation détaillé
docs/MONDES.md    créer et modifier un monde (carte, objets, règles, réglages)
docs/PARAMETRES.md comprendre et régler la réflexion des habitants (modèle, mémoire, réveils…)
```

## Documents

- [`Project_Eden.md`](Project_Eden.md) : le cahier des charges d'origine.
- [`RAPPORT_TECHNIQUE_EDEN.md`](RAPPORT_TECHNIQUE_EDEN.md) : le fonctionnement de la V4 en détail, avec les prompts complets, des requêtes et réponses réelles et l'analyse des premières parties.
- [`Audit_EDEN.md`](Audit_EDEN.md) : l'audit externe de ce rapport, dont la V5 applique les trois corrections prioritaires.
- [`docs/GUIDE.md`](docs/GUIDE.md) : utilisation, paramètres, analyse des parties, nouveautés de la V5.

## Versions

- **`v4`** (étiquette git) : la version examinée par l'audit, gardée comme référence.
- **V5** (branche principale) :
  - le scénario `pierres` ;
  - les échéances de faim et de soif affichées ;
  - un carnet qui sépare les faits des intentions ;
  - la parole toujours livrée, avec un réveil filtré ;
  - aucune association outil–cible pré-remplie ;
  - les prompts enregistrés.
