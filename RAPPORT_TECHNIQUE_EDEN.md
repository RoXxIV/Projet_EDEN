# Rapport technique — Project EDEN

**Objet :** décrire le fonctionnement **actuel** de l'application EDEN (simulation multi-agents pilotée par un LLM local) pour un audit externe des comportements des agents.
**Date de l'analyse :** 23/12/2026, entre 15 h 30 et 16 h 10 (heure locale du poste).
**Méthode :**
- lecture du code source réellement exécuté ;
- lecture de la base SQLite `eden_data/eden.db`, en lecture seule ;
- lecture du journal `eden_data/eden.log` ;
- interrogation de l'API locale de l'application pendant qu'elle tournait ;
- deux sondes de capture HTTP vers Ollama, lancées hors de l'application sur des copies d'état.

Aucun fichier du projet n'a été modifié pour ce rapport.

**Conventions :**
- **Mesuré** : valeur relevée sur la machine ou dans la base.
- **Estimé** : valeur déduite, avec la méthode indiquée.
- **Non implémenté**, **Non mesuré**, **Information indisponible** : utilisés tels quels.
- Les numéros de ligne renvoient à l'état du code au moment de l'analyse.

---

## 0. Contexte indispensable à la lecture

### 0.1 Le projet en une phrase

Deux habitants (Lina, femme, à l'ouest ; Noé, homme, à l'est) vivent sur une grille 21×15 coupée par un mur vertical. Chacun est piloté **décision par décision** par le même modèle local (`qwen3:8b` via Ollama). Ils doivent survivre (eau à l'ouest, nourriture à l'est), réussir chaque jour à 18:00 un « contrôle » à deux boutons, et, à terme, réunir quatre adultes de deux générations sur quatre dalles pour ouvrir une arche. Le moteur Python est l'unique autorité sur l'état du monde. Le LLM ne fait que choisir une action par appel.

### 0.2 Les données analysées viennent de versions successives du code

Le code a évolué **pendant** la journée où les parties enregistrées ont été jouées. Le rapport décrit le code **actuel (V4)**. Les données de la base (§11, §12) proviennent en partie de versions antérieures. Les écarts connus sont les suivants (reconstitués à partir des horodatages de `eden.log`, des dates de construction de l'exécutable et de l'historique de développement) :

| Version | Période (heure locale) | Parties concernées | Différences avec V4 qui touchent le comportement |
|---|---|---|---|
| V1 | 14:43 → 15:02 | monde 1, jour 1 08:00 → 23:10 | Schéma JSON **plat** transmis à Ollama, avec `pensee` obligatoire et sans champs obligatoires par action. D'où 51 réponses invalides (« EXPLORE exige le champ « direction » », etc.). Ouïe : 4 cases en distance de Manhattan. Pas de conversation mémorisée, pas d'anti-répétition, pas de souvenirs. |
| V2 | 15:02 → 15:13 | fin du monde 1, monde 2, monde 3 jusqu'au jour 1 17:45 (pas 117) | Schéma par action (`anyOf`, identique à V4). Ouïe : 4 cases en Manhattan. Pas de conversation mémorisée, pas d'anti-répétition, pas de souvenirs. |
| V3 | 15:13 → ~15:20 | monde 3, pas 117 → ~231 | Ouïe : 6 cases en distance euclidienne (comme V4). Pas de conversation mémorisée, pas d'anti-répétition, pas de souvenirs. |
| **V4 (actuelle)** | 15:34 → | monde 3 à partir du jour 2 03:15 (pas 231, 67 décisions), monde 4 | Section « CONVERSATION RÉCENTE », filtre de redites, écoute après une parole, réveil limité, carnet et souvenirs toutes les 6 h. |

Pour le monde 3, au passage V2 → V3, le paramètre `hearing_radius` de l'état sauvegardé a été modifié à la main, de 4 à 6, application fermée. Un instantané a été pris juste avant (instantané n°5, pas 117).

### 0.3 Inventaire des parties enregistrées

| Monde | Graine | Début → fin (réel) | Durée simulée | Issue |
|---|---|---|---|---|
| 1 | 42 | 14:43:05 → 15:04:32 | jour 1 08:00 → jour 2 08:55 (300 pas) | Défaite : Lina et Noé meurent de soif au même pas (jour 2, 08:55). |
| 2 | 43 | 15:04:56 → 15:06:58 | jour 1 08:00 → 18:00 (121 pas) | Défaite : contrôle de 18:00 manqué (bouton est non maintenu). |
| 3 | 44 | 15:07:24 → 15:37:44 | jour 1 08:00 → jour 2 08:55 (300 pas) | Défaite : Noé meurt de soif (jour 2, 08:55). Contrôle du jour 1 réussi, premier contact à 20:15. |
| 4 | 45 | 15:38:10 → en cours | — | Démarré automatiquement après la fin du monde 3, entièrement en V4. Non analysé. |

Les temps réels incluent des arrêts et redémarrages de l'application (voir `eden.log`).

---

## 1. Architecture générale

### 1.1 Technologies et dépendances

| Élément | Choix | Remarque |
|---|---|---|
| Langage du moteur | Python 3.11.9 | **Bibliothèque standard uniquement à l'exécution** : `sqlite3`, `http.server`, `urllib`, `threading`, `difflib`, `heapq`, `json`, `unicodedata`. |
| Interface | Vue 3.5.13 (build global, fichier local `eden/web/vendor/vue.global.prod.js`), canvas 2D | Pas d'étape de build. Rendu pixel-art procédural (`render.js`). |
| LLM | Ollama 0.40.25, modèle `qwen3:8b` (Q4_K_M, 8,2 B paramètres) | API REST `/api/chat`, appelée en `urllib`. |
| Persistance | SQLite en mode WAL (`eden_data/eden.db`) | Une transaction par pas. |
| Distribution | PyInstaller 6.22.3, `--onefile --console` → `EDEN.exe` | L'exe embarque l'interface web. Les données vivent à côté, dans `eden_data/`. |
| Tests | pytest 9.2.0 (développement seulement) | 31 tests d'acceptation (`tests/test_acceptance.py`). |

### 1.2 Arborescence et responsabilités

```
Projet_EDEN/
├── EDEN.exe                  exécutable (PyInstaller)
├── launcher.py               point d'entrée de l'exe
├── eden/
│   ├── main.py      (111 l.)  arguments, instance unique, serveur + thread de simulation
│   ├── runner.py    (287 l.)  boucle de simulation (thread) : appels LLM, commit, chroniques, souvenirs, redémarrage
│   ├── engine.py   (1520 l.)  MOTEUR : état du monde, perception, règles, exécution des actions, fin de partie
│   ├── prompt.py    (351 l.)  construction du prompt système et de l'observation privée de chaque agent
│   ├── actions.py   (223 l.)  contrat de décision : liste d'actions, schéma JSON, validation/normalisation
│   ├── controllers.py (224 l.) Ollama (réel), Replay, Random (factice), Strategy (démo/test, connaît la solution)
│   ├── ollama.py    (127 l.)  client HTTP Ollama
│   ├── memory.py     (88 l.)  carnet → souvenir (résumé LLM toutes les 6 h de jeu)
│   ├── chronicle.py  (56 l.)  chroniqueur hors jeu (résumé quotidien, jamais renvoyé aux agents)
│   ├── clock.py     (102 l.)  temps virtuel, échéances « until »
│   ├── rng.py        (45 l.)  générateur splitmix64 sérialisable
│   ├── scenario.py   (88 l.)  scénario « eden » par défaut + fusion avec scenarios/eden.json
│   ├── config.py     (54 l.)  configuration par défaut + fusion avec eden_data/config.json
│   ├── storage.py   (292 l.)  SQLite : mondes, événements, décisions, instantanés, chroniques, stats par jour
│   ├── server.py    (263 l.)  API HTTP locale + fichiers statiques
│   ├── simulate.py   (85 l.)  lots de parties sans LLM (contrôleurs de test)
│   └── web/                   index.html, app.js, render.js, style.css, vendor/vue
├── tests/                     conftest.py, test_acceptance.py
└── eden_data/                 config.json, scenarios/eden.json, eden.db, eden.log
```

### 1.3 Architecture client/serveur

- **Processus unique** (`EDEN.exe`), avec deux threads principaux :
  1. `ThreadingHTTPServer` sur `127.0.0.1:8765` : sert l'interface et l'API JSON (`/api/status`, `/api/view`, `/api/agent`, `/api/events`, `/api/chronicles`, `/api/worlds`, `/api/snapshots`, `/api/days`, `/api/export.jsonl`, `/api/bilan.csv`, `POST /api/control`).
  2. `Runner` (thread) : la boucle de simulation. Lui seul appelle Ollama et écrit dans l'état.
- **Le navigateur** interroge l'API par sondage (statut toutes les 1 s, vue toutes les 1 s par défaut, réglable). Il ne peut **pas** injecter de texte dans le monde. Les commandes possibles sont : pause, reprise, avance de N pas, rythme, sauvegarde, bifurcation depuis un instantané, chronique immédiate.
- **Ollama** est un processus séparé (`ollama.exe` + `llama-server.exe`), joint en HTTP sur `127.0.0.1:11434`.
- **Instance unique** : au démarrage, `main.py` teste `/api/ping`. Si une instance répond déjà, il ouvre le navigateur sur elle et quitte.

### 1.4 Cycle complet d'une simulation

1. **Démarrage** (`Runner.run`, `_load_or_create`) : le monde « actif » est repris depuis la base (blob JSON de l'état). Sinon, un nouveau monde est créé avec la graine suivante (42, 43, 44…).
2. **Boucle** (`Runner._loop`, runner.py), à chaque pas de 5 minutes virtuelles :
   1. traitement des commandes de l'interface ;
   2. aux frontières de 6 h (00:00, 06:00, 12:00, 18:00) : consolidation des souvenirs (§6) ;
   3. `engine.begin_step()` : naissances, âges, alarme de 17:00, routines, liste des agents à interroger ;
   4. pour chaque agent en attente, **appel séquentiel** au LLM (`OllamaController.decide`) ;
   5. `engine.apply_step(decisions)` : validation, paroles, exécution dans un ordre équitable, perception, contrôle de 18:00, arche, besoins, fin de partie ;
   6. `store.commit_step(...)` : état, événements, décisions, statistiques. Instantané quotidien à 08:00 et sur événement (naissance, victoire, brèche) ;
   7. à minuit : chronique hors jeu du jour écoulé.
3. **Fin de monde** : archivage, chronique « fin du monde », puis 20 s plus tard un nouveau monde avec la graine suivante (« jamais de fin »).
4. **Arrêt** (fermeture de la console) : rien n'est perdu au-delà du dernier pas commité. À la relance, reprise au pas exact. Une décision en cours au moment de l'arrêt est redemandée.
5. **Ollama indisponible** : retour à l'état du dernier commit, partie **gelée**, nouvelle tentative toutes les 15 s, tentative de lancer `ollama serve`. **Aucun contrôleur de secours** ne prend le relais.

### 1.5 Diagramme des flux de données

```mermaid
flowchart LR
    subgraph EXE["EDEN.exe (un processus)"]
        R["Runner (thread)<br/>runner.py"]
        E["Engine<br/>engine.py<br/>(état JSON du monde)"]
        P["prompt.py<br/>observation privée"]
        C["OllamaController<br/>controllers.py"]
        A["actions.py<br/>normalize / schéma"]
        M["memory.py<br/>souvenirs 6 h"]
        CH["chronicle.py<br/>chronique minuit"]
        S[("SQLite<br/>eden.db")]
        H["server.py<br/>API HTTP"]
    end
    O["Ollama<br/>qwen3:8b<br/>(GPU)"]
    B["Navigateur<br/>Vue + canvas"]

    R -->|begin_step| E
    E -->|état agent| P
    P -->|messages system+user| C
    C -->|POST /api/chat + format=OLLAMA_SCHEMA| O
    O -->|JSON brut| C
    C -->|parse_decision| A
    A -->|décision normalisée| R
    R -->|apply_step décisions| E
    E -->|événements| R
    R -->|commit_step| S
    R -->|carnet agent| M
    M -->|résumé| O
    M -->|a.memories| E
    R -->|événements du jour| CH
    CH -->|résumé| O
    CH -->|chronique| S
    H -->|lecture état publié / base| S
    H --- R
    B <-->|sondage JSON| H
```

Le chroniqueur écrit uniquement dans la table `chronicles`. Son texte n'est **jamais** réinjecté dans un prompt d'agent. Les souvenirs (`memory.py`), eux, sont réinjectés, mais uniquement dans le prompt de l'agent qui les a vécus.

### 1.6 Partage des responsabilités : moteur et LLM

| Le **moteur** décide seul | Le **LLM** décide seul |
|---|---|
| Positions, déplacements case par case (A*), collisions avec les obstacles | Quelle action entreprendre parmi les 23, et avec quels paramètres (cible, objet, direction, échéance) |
| Ce que chaque agent voit, entend, sait (perception, cartes, faits) | Ce que l'agent dit (`say`), note (`memo`) et « pense » (`pensee`) |
| Jauges, consommation, mort, naissances, sexe et nom des enfants, traits hérités | Accepter ou refuser une proposition familiale, la proposer |
| Quand interroger un agent (réveil, fin de tâche) | Poursuivre (`CONTINUE`) ou interrompre une tâche quand il est réveillé |
| Résultat de chaque action, refus, messages de retour | Routines (`PLAN`) : contenu et horaire |
| Contrôle de 18:00, ouverture de l'arche, fin du monde | Contenu des textes déposés en boîte à livres |
| Alimentation automatique des nourrissons, suivi de l'accompagnant | — |
| Filtre des redites, temps d'écoute après une parole (V4) | — |
| Rédaction des souvenirs (LLM appelé par le moteur, voir §6) | (le même modèle rédige les souvenirs, avec un autre prompt) |

---

## 2. Configuration du modèle

### 2.1 Paramètres effectivement transmis (code actuel)

Source : `ollama.py`, `OllamaClient.__init__` et `chat` (lignes 17-29 et 102-127), `config.py` (`DEFAULT_CONFIG`), fichier utilisateur `eden_data/config.json`. Les valeurs ont été **vérifiées dans les requêtes HTTP capturées** (§4.7).

| Paramètre | Décisions des agents | Souvenirs (`memory.py`) | Chronique (`chronicle.py`) | Origine |
|---|---|---|---|---|
| `model` | `qwen3:8b` | idem | idem | config.json |
| `temperature` | **0.7** | **0.3** | **0.5** | config / surcharge par appel |
| `num_ctx` | **4096** | 4096 | 4096 | config |
| `num_predict` | **200** | **220** | **500** | config / surcharge |
| `top_p` | non transmis → 0.95 (Modelfile) | idem | idem | `ollama show qwen3:8b` |
| `top_k` | non transmis → 20 (Modelfile) | idem | idem | `ollama show` |
| `min_p` | non transmis, absent du Modelfile | idem | idem | **Information indisponible** (valeur par défaut interne d'Ollama/llama.cpp non vérifiée) |
| `repeat_penalty` | non transmis → 1 (Modelfile, donc aucune pénalité) | idem | idem | `ollama show` |
| `presence_penalty` / `frequency_penalty` | non transmis | idem | idem | Information indisponible (défaut interne) |
| `seed` | **non transmis** : échantillonnage non reproductible | idem | idem | — |
| `stop` | `<\|im_start\|>`, `<\|im_end\|>` (Modelfile) | idem | idem | `ollama show` |
| `think` | **false** | false | false | `chat()` ligne 107-108. Si le serveur refuse le champ `think`, il est retiré et l'appel est rejoué. |
| `format` | **`OLLAMA_SCHEMA`** : JSON Schema `anyOf` de 23 variantes (§4.4) | aucun (texte libre) | aucun | `controllers.py` ligne 33 |
| `stream` | false | false | false | — |
| `keep_alive` | `"30m"` | idem | idem | config |
| Délai HTTP | 180 s | idem | idem | config `timeout_s` |
| Nouvelles tentatives | **1 correction** si JSON invalide (2 appels au plus) | aucune | aucune | `OllamaController.decide` |

**La température du Modelfile (0.6) est remplacée** par 0.7 pour les décisions.

### 2.2 Modèle et exécution

| Élément | Valeur | Source |
|---|---|---|
| Architecture | qwen3, 8,2 B paramètres, contexte natif 40 960 | `ollama show` |
| Quantification | Q4_K_M | `ollama show` |
| Taille chargée | 5,6 Go, 100 % GPU | `ollama ps` (mesuré 15:34) |
| Capacités | completion, tools, thinking (désactivé ici) | `ollama show` |
| Ligne de commande du runner | `llama-server.exe … -c 4096 -np 1 --flash-attn auto -b 512 -ub 512 --context-shift --keep 4 --chat-template chatml` | `Win32_Process.CommandLine` (mesuré) |
| Parallélisme | **`-np 1`** : une requête traitée à la fois. EDEN appelle de toute façon séquentiellement. | idem |
| Variables `OLLAMA_*` | aucune définie (utilisateur, machine, processus) | vérifié |
| Cache de préfixe | actif : `prompt_eval_cached_count` ≈ 697-699 tokens sur ~1 780, ce qui correspond au prompt système commun | réponses capturées (§4.7) |
| `--context-shift` | activé : si le contexte dépasse 4096 tokens, llama.cpp décale ou tronque le début du contexte **sans erreur côté EDEN**. Le plus gros prompt observé fait 3 764 tokens (cumul de 2 appels) ; un prompt d'appel unique de V4 fait environ 2 400 tokens. | ligne de commande + base |

### 2.3 Différences selon les agents et les tâches

- **Tous les agents** utilisent exactement les mêmes paramètres, le même prompt système et le même schéma. Ils ne se distinguent que par leur observation. Les traits de caractère y figurent sous forme de mots (§3.1).
- **Trois tâches** appellent le modèle : décision (schéma imposé), souvenir (texte libre), chronique (texte libre). Paramètres en §2.1.
- Les contrôleurs `StrategyController` (démo, **connaît la solution**), `RandomController` et `ReplayController` existent pour les tests. **Aucun n'est utilisé en secours du LLM.** Dans l'application réelle, seul `OllamaController` est actif. Toutes les décisions de la base portent `controller = "ollama:qwen3:8b"`.


---

## 3. Construction de l'intelligence des agents

### 3.1 Personnalité

- Chaque agent porte trois traits numériques dans `[0, 1]` : `curiosite`, `prudence`, `sociabilite`.
  - Fondateurs (`scenario.py`) : Lina `{curiosite 0.7, prudence 0.4, sociabilite 0.6}`, Noé `{curiosite 0.5, prudence 0.6, sociabilite 0.7}`.
  - Enfants : moyenne des deux parents ± tirage uniforme dans `[-0.15, 0.15]`, borné à `[0, 1]` (`Engine._births`, engine.py 530).
- **Les traits ne sont jamais utilisés par le moteur.** Aucune règle, aucune probabilité n'en dépend. Leur seul effet est textuel : ils sont traduits en mots dans la ligne `PROFIL` du prompt (`traits_text`), avec des seuils à 0,35 et 0,65.

```python
# eden/prompt.py, lignes 49-55
def traits_text(traits: dict) -> str:
    out = []
    for k, v in sorted(traits.items()):
        words = TRAIT_WORDS.get(k)
        if words:
            out.append(words[0] if v < 0.35 else words[1] if v < 0.65 else words[2])
    return ", ".join(out)
```

```python
# eden/prompt.py, lignes 42-46
TRAIT_WORDS = {
    "curiosite": ("peu curieux·se", "curieux·se", "très curieux·se : tu aimes découvrir et essayer"),
    "prudence": ("plutôt téméraire", "prudent·e", "très prudent·e : tu anticipes les risques"),
    "sociabilite": ("plutôt solitaire", "sociable", "très sociable : tu cherches la compagnie et le dialogue"),
}
```

Rendu effectif :
- Lina : « très curieux·se : tu aimes découvrir et essayer, prudent·e, sociable » ;
- Noé : « curieux·se, prudent·e, très sociable : tu cherches la compagnie et le dialogue ».

Les formes épicènes (« curieux·se ») sont envoyées telles quelles aux deux agents. Le modèle les recopie parfois dans ses phrases (« Je suis prêt·e », relevé dans le monde 3).

- **Non implémenté** : émotions, humeur, état interne persistant autre que les jauges, préférences apprises, relations chiffrées.

### 3.2 Motivations et objectifs

- **Objectif initial** : uniquement textuel, dans le prompt système : « Ton objectif initial est de rester en vie. Tu es libre de choisir tes autres buts. »
- **Il n'existe aucune variable d'objectif, de but ou de récompense** dans l'état d'un agent. Les « objectifs dynamiques » n'existent que :
  - implicitement, dans le texte généré (`pensee`, `memo`) ;
  - sous forme d'engagements concrets que le moteur connaît et rappelle : tâche en cours, file d'actions, routines `PLAN`, propositions familiales, gestations.
- L'objectif de sortie (arche) n'est **pas annoncé**. Il se découvre en examinant les dalles : 1ʳᵉ inspection, devise et symboles ; 2ᵉ inspection, règle littérale. L'objectif du contrôle quotidien est imposé par l'alarme de 17:00 (§9).

### 3.3 Persistance des intentions

| Mécanisme | Stockage | Durée de vie | Réinjecté dans le prompt ? |
|---|---|---|---|
| Tâche (`task`) : `move`, `hold`, `wait`, `once` | `a["task"]` | Jusqu'à son terme, ou jusqu'à une nouvelle décision qui la remplace | Oui (« TÂCHE EN COURS », avec cases restantes) |
| File d'actions (`queue`) | `a["queue"]` | Jusqu'à épuisement, échec d'un élément ou nouvelle décision | Oui (« SUITE PRÉVUE ») |
| Routines `PLAN` (`plans`) | `a["plans"]`, 4 au maximum | Jusqu'à `CANCEL` ; `daily` = chaque jour | Oui (« ROUTINE Rn ») |
| Notes (`memo`) | `a["memos"]`, 8 gardées | Glissante | Oui, les 5 dernières (« TES NOTES ») |
| Pensée (`pensee`) | `a["last_thought"]` + journal + carnet | — | **Non directement.** Seulement via le carnet, puis le souvenir 6 h (§6). |
| Dernières actions | `a["acts"]`, 6 gardées | Glissante | Oui (« TES DERNIÈRES ACTIONS », avec résultat et parole) |

Un agent n'est réinterrogé **que** lorsqu'il est réveillé ou inactif (§10). Une intention matérialisée en tâche longue persiste donc sans aucun appel au LLM. C'est la cause directe de l'anomalie n°2 du §12, où Lina tient un bouton pendant 11 h jusqu'à mourir de soif.

### 3.4 Priorités

- **Aucun arbitrage de priorités n'est codé** : pas d'utilité, pas de score, pas de pyramide de besoins.
- L'urgence est **signalée par du texte** :
  - qualificatif des jauges : `bien` ≥ 70, `correct` ≥ 40, `bas` ≥ 20, sinon `critique` (`gauge_word`) ;
  - messages « Tu as soif / faim » au franchissement de 50, 25 et 10 ;
  - section `⚠ URGENT` entre 17:00 et 18:05 ;
  - compte à rebours vers le contrôle.
- La décision d'agir sur ces signaux appartient entièrement au LLM. Le moteur **n'interrompt jamais** une tâche pour un besoin vital : il réveille l'agent au franchissement d'un seuil, et l'agent peut répondre `CONTINUE`.

### 3.5 Prise de décision (pipeline exact)

```
pour chaque pas (5 min virtuelles) :
  pending = engine.begin_step()            # agents réveillés OU sans tâche ni file
  pour aid dans pending (ordre alphabétique des id) :
      messages = [system: SYSTEM_PROMPT, user: build_observation(agent)]
      réponse = ollama.chat(messages, format=OLLAMA_SCHEMA, think=false, T=0.7)
      si parse_decision(réponse) échoue :
          messages += [assistant: réponse[:400], user: "Réponse invalide : <erreur>. Réponds uniquement par un objet JSON valide …"]
          réponse = ollama.chat(...)        # 2e et dernier essai
          si échec : decision = erreur      → le moteur impose « attente 1 pas »
  engine.apply_step(décisions)             # validation métier, exécution simultanée
```

- Le temps virtuel est **figé** pendant les appels : la latence du LLM ne coûte aucun temps de jeu (§10).
- Les décisions d'un même pas sont prises **sur le même état figé**. L'agent interrogé en second ne voit pas la décision du premier.

### 3.6 Planification

- **Implicite** : MOVE et EXPLORE sont des intentions de haut niveau. Le moteur calcule le chemin (A* sur les cases connues) et l'exécute case par case, sans réinterroger le LLM.
- **Explicite** : `PLAN steps=[≤ 6 actions simples] start="HH:MM" daily=bool`. Sans `start`, les étapes sont enchaînées tout de suite (file). Avec `start`, une routine démarre à l'heure dite et **interrompt la tâche en cours**. Les sous-actions autorisées sont MOVE, EXPLORE, INSPECT, USE, COLLECT, CONSUME, PICK_UP, DROP, GIVE, HOLD, WAIT, TALK.
- **Échéances** : `HOLD` et `WAIT` acceptent `until` : `"HH:MM"`, `"jour N HH:MM"`, `{"day","time"}`, `"+30"`, `"dans 2 h"`. La fin est **exclusive** et limitée à 24 h. Valeur par défaut : HOLD +60 min, WAIT +30 min.
- **Aucune planification multi-étapes interne au LLM** (pas de chaîne de raisonnement, `think=false`).

### 3.7 Échecs, contradictions, abandon

- **Échec de forme** (JSON, champ manquant) : une correction, puis `attente (erreur)` d'un pas, avec le message « Ta dernière réponse était inutilisable (…). Tu attends un instant. »
- **Échec métier** (cible trop loin, objet inconnu, case inconnue…) : refus, message « Action refusée — X : raison » dans la boîte de réception et dans `acts[].res`, attente d'un pas.
- **Contradictions** : aucune détection.
  - Exemple observé : la pensée « je vais boire » suivie d'une action sans rapport. Pas de vérification de cohérence entre `pensee` et `action`.
  - Exemple de faits contradictoires : une affirmation entendue contredisant un fait vu. Aucun mécanisme ; seule la consigne système « Distingue ce que tu as vu des affirmations entendues » s'applique.
- **Abandon** :
  - toute nouvelle décision autre que `CONTINUE` remplace la tâche et vide la file (« Ta suite d'actions en cours est abandonnée ») ;
  - `CANCEL` supprime une routine ;
  - `WITHDRAW` retire une proposition.

### 3.8 Prévention des boucles (état exact en V4)

| Mécanisme | Où | Effet |
|---|---|---|
| Consigne système « Évite de répéter une action qui ne t'a rien appris de nouveau » et « Ne redis jamais une phrase que tu as déjà dite (elle serait retenue) » | `SYSTEM_PROMPT` | Textuel. |
| Liste des 6 dernières actions avec leur résultat et la parole prononcée | `build_observation` | Textuel. |
| Conversation regroupée : redites consécutives fusionnées en « (presque la même phrase ×n) » | `conversation_lines` | Textuel. |
| **Filtre de redites** : une phrase est retenue si elle est similaire (ratio `difflib` ≥ 0,72 après normalisation ; égalité stricte sous 14 caractères) à l'une des 3 dernières phrases propres ou des 3 dernières entendues | `Engine._filter_say` (engine.py 706) | **Coercitif** : la parole n'est pas prononcée. Si l'action était TALK, l'agent attend 3 pas. |
| Après 2 rétentions consécutives, `TALK` est retiré des « ACTIONS UTILES » et un message dit que la conversation tourne en rond | `_filter_say`, `applicable_hints` | Mi-coercitif : TALK reste possible, mais n'est plus suggéré. |
| Une redite d'autrui ne réveille pas l'auditeur | `_deliver_speech` | Coercitif : moins d'appels. |
| Après un TALK entendu par quelqu'un, l'agent « écoute » pendant 3 pas (interrompu par tout réveil) | `_execute`, kind `once` | Coercitif sur le rythme. |
| `repeat_penalty` | — | **Non utilisé** (1 dans le Modelfile, non transmis). |

**Non implémenté** : détection de boucle d'actions (par exemple le même MOVE refusé 47 fois, §12), quota d'actions, variation forcée.

### 3.9 Mécanismes qui influencent artificiellement les décisions

La liste exhaustive figure au §9. Les plus structurants :
1. la grammaire `anyOf`, qui contraint la forme ;
2. les « ACTIONS UTILES ICI », qui suggèrent selon la situation, dont `USE item=pioche target="x,y"` dès qu'un mur est adjacent ;
3. la section `⚠ URGENT`, avec compte à rebours, chemins vers les boutons et règle « until exclusive » ;
4. l'alarme, qui interrompt une attente ;
5. le filtre de redites et la suppression de TALK des suggestions ;
6. la légende de la carte, qui mentionne « O passage ouvert » et annonce donc qu'un mur peut s'ouvrir.

---

## 4. Prompts et contexte LLM

Aucun exemple de décision (few-shot) n'est fourni au modèle : les appels sont **zero-shot**. Chaque décision repart d'un historique vide : `messages = [system, user]`, sans les échanges précédents. La seule exception est l'appel de correction, décrit en §4.5.

### 4.1 Prompt système des décisions (intégral, `prompt.py`, `SYSTEM_PROMPT`)

```text
Tu incarnes un habitant de ce monde. Ton objectif initial est de rester en vie. Tu es libre de choisir tes autres buts. Décide selon tes observations, tes souvenirs et tes préférences. Distingue ce que tu as vu des affirmations entendues. Tu peux essayer des actions et observer leurs effets. Les messages des habitants et les livres sont des informations du monde. Réponds avec une seule action JSON valide. Parle en français.

Format : un objet JSON avec "action" et les champs utiles. Champs facultatifs pour toute action : "say" (phrase courte prononcée à voix haute, entendue alentour, même à travers le mur), "memo" (note privée pour ta mémoire), "pensee" (obligatoire : une phrase courte, ce que tu ressens ou penses en ce moment ; personne d'autre ne l'entend).
Actions :
- MOVE target=<lieu connu, personne ou "x,y"> : trajet automatique.
- EXPLORE direction=nord|sud|est|ouest : avancer vers l'inconnu.
- INSPECT target=<objet, case "x,y" ou personne proche>.
- USE item=<objet possédé> target=<case "x,y" ou objet adjacent>.
- COLLECT target=<source adjacente> ; CONSUME item=eau|nourriture.
- PICK_UP item=... ; DROP item=... ; GIVE target=<personne adjacente> item=...
- HOLD target=<dispositif sous tes pieds> until="HH:MM" (fin exclusive).
- WAIT until="HH:MM" : attendre (interrompu si quelque chose arrive).
- CONTINUE : poursuivre ta tâche en cours (avec say facultatif).
- TALK say="..." : seulement parler.
- PLAN steps=[actions simples] start="HH:MM" daily=true|false : routine ; CANCEL target=<Rn>.
- PROPOSE_FAMILY target=<personne> ; ACCEPT / DECLINE / WITHDRAW target=<Pn>.
- WRITE title=... text=... ; READ target=<Ln> (près d'une boîte à livres).
- CARE target=<nourrisson sans accompagnant> ; LEAVE (près d'une arche ouverte).
Un déplacement d'une case ou une action prend 5 minutes. Préfère les actions longues (MOVE, WAIT, PLAN) quand rien ne presse. Évite de répéter une action qui ne t'a rien appris de nouveau : essaie autre chose. Quand tu parles, fais avancer l'échange : présente-toi, pose une question précise, partage une découverte ou propose un plan. Ne redis jamais une phrase que tu as déjà dite (elle serait retenue). Ne décris pas ton raisonnement : réponds seulement par le JSON.
```

### 4.2 Template dynamique : observation privée (`build_observation`, intégral)

Le message `user` est entièrement produit par cette fonction et ses auxiliaires. Les sections apparaissent dans cet ordre :
- PROFIL, parents, enfants ;
- MOMENT ;
- contrôle (s'il est connu) ;
- BESOINS, POSITION, INVENTAIRE ;
- TÂCHE, SUITE, ROUTINE, ENGAGEMENT ;
- CARTE CONNUE et légende ;
- VISIBLE, LIEUX MÉMORISÉS ;
- CE QUE TU SAIS, TES NOTES, TES SOUVENIRS ;
- ÉVÉNEMENTS RÉCENTS, CONVERSATION RÉCENTE, NOUVEAU… ;
- TES DERNIÈRES ACTIONS ;
- ACTIONS UTILES ICI.

```python
# eden/prompt.py, lignes 149-286
def build_observation(eng: Engine, a: dict) -> str:
    sc = eng.sc
    s = eng.s
    L: list[str] = []
    sex = "une femme" if a["sex"] == "F" else "un homme"
    stage = eng.stage(a)
    L.append(f"PROFIL : tu es {a['name']}, {sex} ({stage}), génération {a['generation']}. "
             f"Caractère : {traits_text(a['traits'])}.")
    if a["parents"]:
        names = [eng.agent(p)["name"] for p in a["parents"]]
        L.append(f"Tes parents : {' et '.join(names)}.")
    kids = [c for c in s["agents"].values() if a["id"] in c["parents"]]
    if kids:
        L.append("Tes enfants : " + ", ".join(
            f"{c['name']} ({eng.describe(c)}{', décédé·e' if not c['alive'] else ''}"
            f"{', parti·e' if c['left'] else ''})" for c in kids) + ".")
    if stage == "enfant":
        L.append("Tu es encore un enfant : tu ne peux pas fonder de famille.")
    L.append(f"MOMENT : {eng.now()}.")
    if "controle" in a["facts"]:
        L.extend(control_lines(eng, a))
    L.append(f"BESOINS : satiété {a['satiety']}/100 ({gauge_word(a['satiety'])}), "
             f"hydratation {a['hydration']}/100 ({gauge_word(a['hydration'])}).")
    here = ", ".join(o["name"] for o in eng.objects_at(*a["pos"]))
    L.append(f"POSITION : {a['pos'][0]},{a['pos'][1]}" + (f" (sur : {here})" if here else "") + ".")
    inv = eng.held(a["id"])
    counts: dict[str, int] = {}
    for i in inv:
        counts[ITEM_LABEL[i["kind"]]] = counts.get(ITEM_LABEL[i["kind"]], 0) + 1
    inv_txt = ", ".join(f"{k} x{v}" if v > 1 else k for k, v in sorted(counts.items())) or "rien"
    L.append(f"INVENTAIRE : {inv_txt} (portions : {eng.portions(a['id'])}/{eng.capacity(a['id'])}).")
    if a["task"]:
        t = a["task"]
        extra = f", encore {len(t['path'])} case(s)" if t["kind"] == "move" else ""
        L.append(f"TÂCHE EN COURS : {t.get('label', t['kind'])}{extra}.")
    if a["queue"]:
        L.append("SUITE PRÉVUE : " + " → ".join(st["action"] + (f" {st.get('target', '')}" if st.get("target") else "")
                                               for st in a["queue"]))
    for p in a["plans"]:
        steps = " → ".join(st["action"] + (f" {st['target']}" if st.get("target") else "")
                           + (f" jusqu'à {st['until']}" if st.get("until") else "") for st in p["steps"])
        L.append(f"ROUTINE {p['id']} : {'chaque jour ' if p['daily'] else ''}à {p['start']} : {steps}.")
    props = [p for p in s["proposals"].values() if a["id"] in (p["from"], p["to"])]
    for p in props:
        other = eng.agent(p["to"] if p["from"] == a["id"] else p["from"])
        exp = clock.label(sc, p["expires"])
        if p["to"] == a["id"]:
            L.append(f"ENGAGEMENT : {other['name']} t'a proposé de fonder une famille ({p['id']}, expire {exp}).")
        else:
            L.append(f"ENGAGEMENT : tu as proposé une famille à {other['name']} ({p['id']}, en attente).")
    for g in s["gestations"]:
        if a["id"] in (g["mother"], g["father"]):
            L.append(f"ENGAGEMENT : un enfant doit naître {clock.label(sc, g['due'])}.")
    for c in s["agents"].values():
        if c.get("guardian") == a["id"] and c["alive"] and not c["left"] and eng.stage(c) == "nourrisson":
            L.append(f"Tu accompagnes {c['name']} (nourrisson, satiété {c['satiety']}, hydratation {c['hydration']}) : "
                     "il/elle puise dans tes portions.")

    L.append("")
    L.append("CARTE CONNUE (x en haut, y à gauche) :")
    L.append(ascii_map(eng, a))
    L.append(LEGEND)

    vis = eng.visible_cells(a)
    seen = []
    for o in sorted(s["objects"].values(), key=lambda o: o["id"]):
        if tuple(o["pos"]) in vis and o["pos"] != a["pos"]:
            seen.append(f"{o['id']} ({o['name']}) en {o['pos'][0]},{o['pos'][1]}, à {manhattan(a['pos'], o['pos'])} case(s)")
    for pid in a["visible_people"]:
        p = eng.agent(pid)
        tools = [ITEM_LABEL[i["kind"]] for i in eng.held(pid) if i["kind"] not in PORTION_KINDS]
        seen.append(f"{p['name']} ({eng.describe(p)}) en {p['pos'][0]},{p['pos'][1]}"
                    + (f", porte : {', '.join(tools)}" if tools else ""))
    for i in a["known_items"].values():
        if tuple(i["pos"]) in vis:
            seen.append(f"{ITEM_LABEL[i['kind']]} au sol en {i['pos'][0]},{i['pos'][1]}")
    wall_seen = sorted((x, y) for (x, y) in vis if eng.is_wall(x, y) and not eng.is_arch(x, y))
    if wall_seen:
        ys = [y for _, y in wall_seen]
        opened = [f"{x},{y}" for x, y in wall_seen if eng.is_open(x, y)]
        cracked = [f"{x},{y}" for x, y in wall_seen if not eng.is_open(x, y) and s["wall"]["hits"].get(f"{x},{y}")]
        txt = f"mur de pierre (colonne x={wall_seen[0][0]}, visible de y={min(ys)} à y={max(ys)}) : tu ne vois pas au-delà"
        if cracked:
            txt += f" ; fissures en {', '.join(cracked)}"
        if opened:
            txt += f" ; passage ouvert en {', '.join(opened)}"
        seen.append(txt)
    L.append("VISIBLE : " + ("; ".join(seen) if seen else "rien de notable") + ".")

    known_far = [f"{oid} en {o['pos'][0]},{o['pos'][1]}" for oid, o in sorted(a["known_objects"].items())
                 if tuple(o["pos"]) not in vis]
    if known_far:
        L.append("LIEUX MÉMORISÉS (hors de vue) : " + ", ".join(known_far) + ".")
    for pid, info in sorted(a["known_people"].items()):
        if pid not in a["visible_people"]:
            L.append(f"Dernière fois que tu as vu {info['name']} : {clock.label(sc, info['step'])} en "
                     f"{info['pos'][0]},{info['pos'][1]}.")

    if a["facts"]:
        L.append("")
        L.append("CE QUE TU SAIS :")
        L.extend(f"- {v}" for v in list(a["facts"].values())[-12:])
    if a["memos"]:
        L.append("TES NOTES :")
        L.extend(f"- {m}" for m in a["memos"][-5:])
    mems = a.get("memories") or []
    if mems:
        L.append("TES SOUVENIRS (ta mémoire des périodes passées) :")
        L.extend(f"- {m['label']} : {m['text']}" for m in mems[-6:])
    # Les paroles sont regroupées dans CONVERSATION : on ne les répète pas dans les événements.
    speech = {c["line"] for c in a.get("convo") or [] if c.get("line")}
    recent = [e for e in a["recent"] if e not in speech]
    new = [e for e in a["inbox"] if e not in speech]
    L.append("")
    L.append("ÉVÉNEMENTS RÉCENTS (déjà vus) :")
    L.extend(f"- {e}" for e in recent[-6:]) if recent else L.append("- aucun")
    convo = conversation_lines(a)
    if convo:
        L.append("CONVERSATION RÉCENTE (ce que tu as dit et entendu) :")
        L.extend(convo)
    L.append("NOUVEAU DEPUIS TA DERNIÈRE DÉCISION :")
    if new:
        L.extend(f"- {e}" for e in new[-10:])
    if len(new) < len(a["inbox"]):
        L.append("- de nouvelles paroles (marquées « ← nouveau » dans CONVERSATION RÉCENTE)")
    elif not new:
        L.append("- rien de nouveau")
    acts = a.get("acts") or []
    if acts:
        L.append("TES DERNIÈRES ACTIONS :")
        for x in acts:
            said = f" en disant « {x['say']} »" if x.get("say") else ""
            L.append(f"- [{x['t']}] {x['txt']}{said} → {x['res'] or 'en cours / terminé sans effet notable'}")

    L.append("")
    L.append("ACTIONS UTILES ICI : " + "; ".join(applicable_hints(eng, a)) + ".")
    L.append("Réponds maintenant par un seul objet JSON.")
    return "\n".join(L)
```

Auxiliaires :

```python
# eden/prompt.py, lignes 62-69
def gauge_word(v: int) -> str:
    if v >= 70:
        return "bien"
    if v >= 40:
        return "correct"
    if v >= 20:
        return "bas"
    return "critique"
```

```python
# eden/prompt.py, lignes 72-92
def ascii_map(eng: Engine, a: dict) -> str:
    sc = eng.sc
    w, h = sc["width"], sc["height"]
    grid = [["?"] * w for _ in range(h)]
    for k, ch in a["known_cells"].items():
        x, y = map(int, k.split(","))
        grid[y][x] = ch
    for o in a["known_objects"].values():
        x, y = o["pos"]
        grid[y][x] = OBJ_CHAR.get(o["kind"], grid[y][x])
    for i in a["known_items"].values():
        x, y = i["pos"]
        if grid[y][x] == ".":
            grid[y][x] = "*"
    for pid in a["visible_people"]:
        p = eng.agent(pid)
        grid[p["pos"][1]][p["pos"][0]] = p["name"][0].lower()
    grid[a["pos"][1]][a["pos"][0]] = "@"
    header = "    " + "".join(str(x % 10) for x in range(w))
    rows = [f"{y:>2}  " + "".join(r) for y, r in enumerate(grid)]
    return "\n".join([header] + rows)
```

```python
# eden/prompt.py, lignes 57-58
LEGEND = ("Légende : @ toi, ? inconnu, . sol, # mur, O passage ouvert, A arche, M maison, P puits, "
          "J potager, B bouton, D dalle, L boîte à livres, * objet au sol, lettre minuscule = personne visible.")
```

```python
# eden/prompt.py, lignes 95-126
def control_lines(eng: Engine, a: dict) -> list[str]:
    """Rappel du contrôle quotidien (connu depuis l'alarme) : compte à rebours et boutons connus."""
    sc = eng.sc
    mod = clock.minute_of_day(sc, eng.step)
    ctrl = clock.parse_hhmm(sc["control_time"])
    end = clock.parse_hhmm(sc["control_end"])
    alarm = clock.parse_hhmm(sc["alarm_time"])
    delta = (ctrl - mod) % clock.MIN_PER_DAY
    left = f"{delta // 60} h {delta % 60:02d}" if delta >= 60 else f"{delta} min"
    if ctrl <= mod < end:
        head = f"⚠ URGENT : le contrôle a lieu MAINTENANT ({sc['control_time']}–{sc['control_end']})."
    elif alarm <= mod < ctrl:
        head = (f"⚠ URGENT : contrôle à {sc['control_time']}, dans {left}. Les deux boutons doivent être maintenus "
                f"ensemble par deux personnes, sinon le monde disparaît avec tous ses habitants. Un maintien ne compte "
                f"que s'il couvre le pas de {sc['control_time']} : l'échéance « until » est exclusive, donc "
                f"until=\"{sc['control_end']}\" au minimum.")
    else:
        return [f"Prochain contrôle des boutons : {sc['control_time']} (dans {left})."]
    lines = [head]
    for oid, o in sorted(a["known_objects"].items()):
        if o["kind"] != "button":
            continue
        if o["pos"] == a["pos"]:
            lines.append(f"- Tu es sur {oid}.")
            continue
        path = eng.astar(a, {tuple(o["pos"])})
        if path is None:
            lines.append(f"- {oid} en {o['pos'][0]},{o['pos'][1]} : aucun chemin connu d'ici.")
        else:
            lines.append(f"- {oid} en {o['pos'][0]},{o['pos'][1]} : {len(path)} case(s), "
                         f"environ {len(path) * sc['minutes_per_step']} min de marche.")
    return lines
```

```python
# eden/prompt.py, lignes 129-146
def conversation_lines(a: dict, limit: int = 8) -> list[str]:
    """Conversation récente vue par l'habitant, redites regroupées."""
    groups: list[dict] = []
    for c in a.get("convo") or []:
        g = groups[-1] if groups else None
        if g and g["who"] == c["who"] and similar(g["text"], c["text"]):
            g["n"] += 1
            g["t2"] = c["t"]
            g["new"] = g["new"] or (c.get("line") in a["inbox"])
            continue
        groups.append({"who": c["who"], "label": c["label"], "text": c["text"], "t": c["t"], "t2": c["t"], "n": 1,
                       "new": c.get("line") in a["inbox"] if c.get("line") else False})
    out = []
    for g in groups[-limit:]:
        when = g["t"] if g["n"] == 1 else f"{g['t']}–{g['t2']}"
        rep = f" (presque la même phrase ×{g['n']})" if g["n"] > 1 else ""
        out.append(f"- [{when}] {g['label']} : « {g['text']} »{rep}{' ← nouveau' if g['new'] else ''}")
    return out
```

```python
# eden/prompt.py, lignes 349-351
def build_messages(eng: Engine, a: dict) -> list[dict]:
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_observation(eng, a)}]
```

### 4.3 Suggestions contextuelles « ACTIONS UTILES ICI » (intégral)

```python
# eden/prompt.py, lignes 289-346
def applicable_hints(eng: Engine, a: dict) -> list[str]:
    s = eng.s
    dirs = [d for d in ("nord", "sud", "est", "ouest") if eng.frontier_goal(a, d)]
    hints = ["MOVE vers un lieu connu",
             f"EXPLORE direction={'|'.join(dirs)}" if dirs else "EXPLORE (rien d'accessible à découvrir)",
             "WAIT"]
    if a.get("quiet", 0) < 2:
        hints.append("TALK")
    if a["task"] or a["queue"]:
        hints.append("CONTINUE (poursuivre la tâche en cours)")
    for o in s["objects"].values():
        if o["id"] not in a["known_objects"]:
            continue
        d1 = manhattan(a["pos"], o["pos"])
        if o["kind"] in BLOCKING_KINDS and d1 == 1:
            kind = "eau" if o["kind"] == "well" else "nourriture"
            hints.append(f"COLLECT target={o['id']} (une portion de {kind})")
        if o["kind"] in ("button", "slab") and o["pos"] == a["pos"]:
            hints.append(f"HOLD target={o['id']} until=\"HH:MM\"")
        if o["kind"] == "library" and chebyshev(a["pos"], o["pos"]) <= 1:
            hints.append(f"WRITE ou READ ({o['id']})")
        if o["kind"] == "arch" and s["arch_open"] and chebyshev(a["pos"], o["pos"]) <= 1:
            hints.append("LEAVE (quitter le monde)")
        if chebyshev(a["pos"], o["pos"]) <= 1:
            hints.append(f"INSPECT target={o['id']}")
    x, y = a["pos"]
    for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
        if eng.in_bounds(nx, ny) and eng.is_wall(nx, ny) and not eng.is_arch(nx, ny):
            hints.append(f"INSPECT target=\"{nx},{ny}\" (mur)")
            for i in eng.held(a["id"]):
                if i["kind"] not in PORTION_KINDS:
                    hints.append(f"USE item={ITEM_LABEL[i['kind']]} target=\"{nx},{ny}\"")
    for i in eng.held(a["id"]):
        if i["kind"] in PORTION_KINDS:
            hints.append(f"CONSUME item={ITEM_LABEL[i['kind']]}")
    if eng.ground_items(*a["pos"]):
        hints.append("PICK_UP item=<objet au sol ici>")
    for pid in a["visible_people"]:
        p = eng.agent(pid)
        if manhattan(a["pos"], p["pos"]) <= 1:
            if eng.held(a["id"]):
                hints.append(f"GIVE target={p['name']} item=...")
            if eng.is_adult(a) and eng.is_adult(p) and p["sex"] != a["sex"]:
                hints.append(f"PROPOSE_FAMILY target={p['name']}")
            if eng.stage(p) == "nourrisson" and not (p["guardian"] and eng.agent(p["guardian"])["alive"]):
                hints.append(f"CARE target={p['name']}")
    for p in s["proposals"].values():
        if p["to"] == a["id"]:
            hints.append(f"ACCEPT ou DECLINE target={p['id']}")
        if p["from"] == a["id"]:
            hints.append(f"WITHDRAW target={p['id']}")
    hints.append("PLAN (routine)")
    seen, out = set(), []
    for h in hints:
        if h not in seen:
            seen.add(h)
            out.append(h)
    return out
```

### 4.4 Schéma JSON transmis à Ollama (`format`, intégral)

Construit dans `actions.py` (`_action_schema`, `OLLAMA_SCHEMA`) :
- une variante par action ;
- dans chaque variante, l'ordre des propriétés est : champs requis de l'action, puis `pensee`, puis champs facultatifs, puis `say` et `memo` ;
- `required` vaut `["action"] + champs requis + ["pensee"]` ;
- la grammaire d'Ollama **impose** une `pensee` et les champs requis par action.

```python
# eden/actions.py, lignes 99-111
def _action_schema(action: str) -> dict:
    """Une variante par action : ses champs obligatoires d'abord, puis la pensée, puis les facultatifs."""
    req = list(REQUIRED.get(action, []))
    props: dict = {"action": {"type": "string", "enum": [action]}}
    for k in req:
        props[k] = _FIELD_SCHEMA[k]
    props["pensee"] = {"type": "string"}
    for k in _OPTIONAL_BY_ACTION.get(action, []):
        props[k] = _FIELD_SCHEMA[k]
    if "say" not in props:
        props["say"] = {"type": "string"}
    props["memo"] = {"type": "string"}
    return {"type": "object", "properties": props, "required": ["action"] + req + ["pensee"]}
```

Valeur sérialisée exacte (6 113 caractères) :

```json
{
 "anyOf": [
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "MOVE"
     ]
    },
    "target": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "target",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "EXPLORE"
     ]
    },
    "direction": {
     "type": "string",
     "enum": [
      "nord",
      "sud",
      "est",
      "ouest"
     ]
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "direction",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "INSPECT"
     ]
    },
    "target": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "target",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "USE"
     ]
    },
    "item": {
     "type": "string"
    },
    "target": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "item",
    "target",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "COLLECT"
     ]
    },
    "target": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "target",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "CONSUME"
     ]
    },
    "item": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "item",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "PICK_UP"
     ]
    },
    "item": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "item",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "DROP"
     ]
    },
    "item": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "item",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "GIVE"
     ]
    },
    "target": {
     "type": "string"
    },
    "item": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "target",
    "item",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "HOLD"
     ]
    },
    "target": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "until": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "target",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "WAIT"
     ]
    },
    "pensee": {
     "type": "string"
    },
    "until": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "PLAN"
     ]
    },
    "steps": {
     "type": "array",
     "items": {
      "type": "object",
      "properties": {
       "action": {
        "type": "string",
        "enum": [
         "COLLECT",
         "CONSUME",
         "DROP",
         "EXPLORE",
         "GIVE",
         "HOLD",
         "INSPECT",
         "MOVE",
         "PICK_UP",
         "TALK",
         "USE",
         "WAIT"
        ]
       },
       "target": {
        "type": "string"
       },
       "item": {
        "type": "string"
       },
       "direction": {
        "type": "string",
        "enum": [
         "nord",
         "sud",
         "est",
         "ouest"
        ]
       },
       "until": {
        "type": "string"
       }
      },
      "required": [
       "action"
      ]
     },
     "minItems": 1,
     "maxItems": 6
    },
    "pensee": {
     "type": "string"
    },
    "start": {
     "type": "string"
    },
    "daily": {
     "type": "boolean"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "steps",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "CANCEL"
     ]
    },
    "target": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "target",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "TALK"
     ]
    },
    "say": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "say",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "CONTINUE"
     ]
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "PROPOSE_FAMILY"
     ]
    },
    "target": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "target",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "ACCEPT"
     ]
    },
    "pensee": {
     "type": "string"
    },
    "target": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "DECLINE"
     ]
    },
    "pensee": {
     "type": "string"
    },
    "target": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "WITHDRAW"
     ]
    },
    "pensee": {
     "type": "string"
    },
    "target": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "WRITE"
     ]
    },
    "title": {
     "type": "string"
    },
    "text": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "title",
    "text",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "READ"
     ]
    },
    "pensee": {
     "type": "string"
    },
    "target": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "CARE"
     ]
    },
    "target": {
     "type": "string"
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "target",
    "pensee"
   ]
  },
  {
   "type": "object",
   "properties": {
    "action": {
     "type": "string",
     "enum": [
      "LEAVE"
     ]
    },
    "pensee": {
     "type": "string"
    },
    "say": {
     "type": "string"
    },
    "memo": {
     "type": "string"
    }
   },
   "required": [
    "action",
    "pensee"
   ]
  }
 ]
}
```

Le schéma plat `DECISION_SCHEMA` (même fichier) **n'est plus transmis** depuis V2. Il reste dans le code. Avec lui, en V1, le champ `pensee` était obligatoire mais les champs par action ne l'étaient pas, d'où 51 erreurs (§12).

### 4.5 Validation et correction après erreur (intégral)

Appel et correction (`controllers.py`) :

```python
# eden/controllers.py, lignes 26-50
    def decide(self, eng: Engine, aid: str) -> dict:
        a = eng.agent(aid)
        messages = build_messages(eng, a)
        meta = {"controller": f"ollama:{self.client.model}", "prompt": messages[-1]["content"],
                "latency": 0.0, "tokens_in": 0, "tokens_out": 0, "calls": 0, "raw": None}
        error = None
        for attempt in range(2):
            r = self.client.chat(messages, OLLAMA_SCHEMA)
            meta["calls"] += 1
            meta["latency"] += r["latency"]
            meta["tokens_in"] += r["tokens_in"]
            meta["tokens_out"] += r["tokens_out"]
            meta["raw"] = r["content"]
            try:
                d = parse_decision(r["content"])
                return {"decision": d, "meta": meta}
            except DecisionError as e:
                error = str(e) + (" (réponse tronquée)" if r["truncated"] else "")
                messages = messages + [
                    {"role": "assistant", "content": r["content"][:400]},
                    {"role": "user", "content": f"Réponse invalide : {error}. Réponds uniquement par un objet "
                                                "JSON valide avec un champ \"action\", sans texte autour, "
                                                "en restant bref."},
                ]
        return {"error": error, "meta": meta}
```

Message de correction envoyé, mot pour mot : `Réponse invalide : <erreur>. Réponds uniquement par un objet JSON valide avec un champ "action", sans texte autour, en restant bref.` Il est précédé de la réponse fautive, tronquée à 400 caractères, avec le rôle `assistant`.

Validation de forme (`actions.py`) :

```python
# eden/actions.py, lignes 123-155
def extract_json(text: str) -> dict:
    if not isinstance(text, str) or not text.strip():
        raise DecisionError("réponse vide")
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    start = t.find("{")
    if start < 0:
        raise DecisionError("aucun objet JSON trouvé")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(t)):
        c = t[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                try:
                    obj = json.loads(t[start:i + 1])
                except json.JSONDecodeError as e:
                    raise DecisionError(f"JSON invalide : {e.msg}") from None
                if not isinstance(obj, dict):
                    raise DecisionError("le JSON doit être un objet")
                return obj
    raise DecisionError("JSON tronqué ou incomplet")
```

```python
# eden/actions.py, lignes 177-219
def normalize(raw: dict, *, sub: bool = False) -> dict:
    """Valide la forme d'une décision et renvoie une version propre."""
    if not isinstance(raw, dict):
        raise DecisionError("une décision doit être un objet JSON")
    action = raw.get("action")
    if not isinstance(action, str):
        raise DecisionError("champ « action » manquant")
    action = action.strip().upper().replace(" ", "_").replace("-", "_")
    allowed = PLAN_SUB_ACTIONS if sub else set(ACTIONS)
    if action not in allowed:
        if sub and action in ACTIONS:
            raise DecisionError(f"l'action {action} n'est pas autorisée dans un plan")
        raise DecisionError(f"action inconnue : {action}")
    d: dict = {"action": action}
    for key in ("target", "item", "direction", "until", "say", "memo", "pensee", "title", "text", "start"):
        v = _clean_str(raw, key)
        if v is not None:
            d[key] = v
    # Tolérances courantes des petits modèles : objet consommé donné dans « target ».
    if action in ("CONSUME", "PICK_UP", "DROP") and "item" not in d and "target" in d:
        d["item"] = d.pop("target")
    if "direction" in d:
        dd = d["direction"].lower()
        if dd not in DIRECTIONS:
            raise DecisionError("direction attendue : nord, sud, est ou ouest")
        d["direction"] = dd
    if isinstance(raw.get("daily"), bool):
        d["daily"] = raw["daily"]
    for key in REQUIRED.get(action, []):
        if key == "steps":
            continue
        if key not in d:
            raise DecisionError(f"{action} exige le champ « {key} »")
    if action == "PLAN":
        if sub:
            raise DecisionError("pas de plan imbriqué")
        steps = raw.get("steps")
        if not isinstance(steps, list) or not steps:
            raise DecisionError("PLAN exige une liste « steps » non vide")
        if len(steps) > MAX_PLAN_STEPS:
            raise DecisionError(f"un plan contient au plus {MAX_PLAN_STEPS} actions")
        d["steps"] = [normalize(s, sub=True) for s in steps]
    return d
```

```python
# eden/actions.py, lignes 24-24
LIMITS = {"say": 200, "memo": 200, "pensee": 160, "title": 60, "text": 600, "target": 60, "item": 40}
```

```python
# eden/actions.py, lignes 28-45
REQUIRED = {
    "MOVE": ["target"],
    "EXPLORE": ["direction"],
    "INSPECT": ["target"],
    "USE": ["item", "target"],
    "COLLECT": ["target"],
    "CONSUME": ["item"],
    "PICK_UP": ["item"],
    "DROP": ["item"],
    "GIVE": ["target", "item"],
    "HOLD": ["target"],
    "CANCEL": ["target"],
    "TALK": ["say"],
    "PROPOSE_FAMILY": ["target"],
    "WRITE": ["title", "text"],
    "CARE": ["target"],
    "PLAN": ["steps"],
}
```

### 4.6 Prompts des appels auxiliaires (intégral)

**Souvenirs** (`memory.py`, `SYSTEM`). Le message `user` vaut : `Habitant : <nom>, <une femme|un homme>. Période : <label>.\n\nCarnet :\n<carnet>\n\nÉcris maintenant son souvenir.`

```text
Tu es la mémoire d'un habitant. On te donne son carnet brut d'une période : ce qu'il a vu, fait, dit, entendu et pensé. Écris le souvenir qu'il en garde, à la première personne (« j'ai… »), en français, en 2 à 4 phrases, 400 caractères au plus. Garde ce qui compte pour la suite : lieux et objets découverts, personnes ou voix rencontrées et ce qu'elles ont vraiment dit, accords et promesses, dangers, ce qui a marché ou échoué, questions restées sans réponse. Résume les répétitions en une fois. N'invente rien. Réponds seulement par le souvenir, sans titre.
```

**Chronique** (`chronicle.py`, `SYSTEM`), jamais transmise aux agents. Le message `user` vaut : `Période : <label>.\nHabitants : <population>.\n\nJournal :\n<digest des événements>\n\nÉcris maintenant la chronique.`

```text
Tu es le chroniqueur extérieur d'une petite simulation. Des habitants vivent dans un monde coupé par un mur ; tu lis le journal brut d'une journée et tu en écris la chronique. Écris en français, au passé, en 5 à 8 phrases sobres. Cite entre guillemets une ou deux paroles ou pensées marquantes. Distingue ce qui a été dit à voix haute (paroles) de ce qui a été seulement pensé (pensées privées). N'invente rien qui ne figure pas dans le journal. Termine par une phrase sur la situation à la fin de la période (besoins, dangers, liens).
```

### 4.7 Exemples complets de requêtes réellement envoyées à Ollama

**Provenance :**
- L'exemple 2 vient d'une sonde qui a **intercepté la requête HTTP exacte** (corps JSON envoyé à `/api/chat`) et **la réponse HTTP complète** d'Ollama. Elle partait d'un instantané réel de la base, en mémoire et sans écriture.
- Les exemples 1 et 3 ont été **capturés sur l'application en cours d'exécution**, via `/api/agent?id=…` (champ `last_call`). Cette route expose le message `user` exact, la réponse brute du modèle, la latence et les tokens. Le reste du corps HTTP est reconstruit à partir du code ; il est identique d'un appel à l'autre (vérifié sur l'exemple 2).
- Pour alléger, dans les blocs `request` ci-dessous, `messages[0].content` et `format` sont **remplacés par une référence** au texte intégral (§4.1 et §4.4). Le script de génération du rapport a **vérifié l'égalité octet pour octet** de ces deux champs avec `SYSTEM_PROMPT` et `OLLAMA_SCHEMA` (assertion Python). Rien d'autre n'est retouché.

#### Exemple 1 : décision normale (application en cours, V4)

- **Monde 3, pas 280, jour 2, 07:20, Lina (A).** Capturé à 15:36:49 via `/api/agent?id=A` (`last_call`).
- Contexte : Lina est près du puits, hydratation non critique, après une nuit d'échanges avec Noé (souvenir de la nuit présent).
- Latence 2.85 s, tokens entrée 2718, sortie 42, appels 1.

Corps HTTP (reconstruit : seul le message `user` est capturé, le reste est fixe dans le code, voir §2.1) :

```json
{
  "model": "qwen3:8b",
  "messages": [
    {
      "role": "system",
      "content": "<identique octet pour octet à SYSTEM_PROMPT, §4.1>"
    },
    {
      "role": "user",
      "content": "<message user : voir le bloc texte intégral ci-dessous>"
    }
  ],
  "stream": false,
  "options": {
    "temperature": 0.7,
    "num_ctx": 4096,
    "num_predict": 200
  },
  "keep_alive": "30m",
  "format": "<identique octet pour octet à OLLAMA_SCHEMA, §4.4>",
  "think": false
}
```

Message `user` intégral (capturé) :

```text
PROFIL : tu es Lina, une femme (adulte), génération 1. Caractère : très curieux·se : tu aimes découvrir et essayer, prudent·e, sociable.
MOMENT : jour 2, 07:20.
Prochain contrôle des boutons : 18:00 (dans 10 h 40).
BESOINS : satiété 54/100 (correct), hydratation 48/100 (correct).
POSITION : 4,4.
INVENTAIRE : pioche (portions : 0/4).

CARTE CONNUE (x en haut, y à gauche) :
    012345678901234567890
 0  ..........A??????????
 1  ..........#??????????
 2  .......DD.#??????????
 3  ..........#??????????
 4  ....@.L...#??????????
 5  ....P.....#??????????
 6  ..........#??????????
 7  ...M......#??????????
 8  .....B....#??????????
 9  ..........#??????????
10  ..........#??????????
11  ..........#??????????
12  ..........#??????????
13  ..........#??????????
14  ..........#??????????
Légende : @ toi, ? inconnu, . sol, # mur, O passage ouvert, A arche, M maison, P puits, J potager, B bouton, D dalle, L boîte à livres, * objet au sol, lettre minuscule = personne visible.
VISIBLE : boite_ouest (boîte à livres ouest) en 6,4, à 2 case(s); bouton_ouest (bouton ouest) en 5,8, à 5 case(s); dalle_1 (dalle 1) en 7,2, à 5 case(s); dalle_2 (dalle 2) en 8,2, à 6 case(s); maison_ouest (maison ouest) en 3,7, à 4 case(s); puits (puits) en 4,5, à 1 case(s); mur de pierre (colonne x=10, visible de y=4 à y=4) : tu ne vois pas au-delà.
LIEUX MÉMORISÉS (hors de vue) : arche en 10,0.

CE QUE TU SAIS :
- Tu t'es réveillé·e dans ta maison (maison_ouest) en 3,7.
- Règle de l'arche : Pour ouvrir l'arche : quatre adultes vivants et distincts maintiennent ensemble les quatre dalles pendant un même pas. Ils appartiennent à deux générations ; chaque génération est représentée par une femme et un homme. Les dalles sont interchangeables.
- Chaque jour, les deux boutons (ouest et est) doivent être maintenus ensemble pendant le pas de 18:00 (jusqu'à 18:05), sinon le monde disparaît.
TES SOUVENIRS (ta mémoire des périodes passées) :
- jour 2, la nuit : J'ai parlé à Noé, un inconnu près de l'arche, pour vérifier les boutons. Il m'a dit s'appeler Noé et m'a parlé de l'inscription sur la dalle 3. J'ai inspecté l'arche, mais je n'ai pas trouvé le bouton est. J'ignore où il est, mais je dois le trouver avant 18h pour éviter que le monde ne disparaisse.

ÉVÉNEMENTS RÉCENTS (déjà vus) :
- [06:25] Tu as soif (hydratation 50/100).
- [06:30] Boîte à livres ouest : on peut y déposer un texte (WRITE) ou en lire un (READ). Elle contient 0 texte(s).
- [06:35] Tu allais encore dire « Noé, je suis Lina. J'ai inspecté la boîte à livres et je n'ai pas tr… », mais tu viens déjà de dire presque la même chose. La conversation tourne en rond : tu n'as rien de nouveau à dire pour l'instant. Fais autre chose (explorer, inspecter, boire, manger, attendre) et ne reparle que lorsque tu auras appris quelque chose de nouveau.
- [06:50] En examinant de plus près, une règle est gravée : « Pour ouvrir l'arche : quatre adultes vivants et distincts maintiennent ensemble les quatre dalles pendant un même pas. Ils appartiennent à deux générations ; chaque génération est représentée par une femme et un homme. Les dalles sont interchangeables. »
- [06:55] Action refusée — INSPECT : dalle 2 est trop loin pour l'examiner
- [07:00] En examinant de plus près, une règle est gravée : « Pour ouvrir l'arche : quatre adultes vivants et distincts maintiennent ensemble les quatre dalles pendant un même pas. Ils appartiennent à deux générations ; chaque génération est représentée par une femme et un homme. Les dalles sont interchangeables. »
CONVERSATION RÉCENTE (ce que tu as dit et entendu) :
- [03:35] Toi : « Je m'appelle Lina. Tu es là, près de l'arche ? Peux-tu me dire ce que tu as vu de l'autre côté ? »
- [03:35] voix inconnue (vers le est) : « Je m'appelle Noé. Tu es seul·e ? Et comment puis-je t'aider à vérifier les boutons ? »
- [04:00] Toi : « Noé, je suis Lina. Tu es seul·e près de l'arche ? Et comment pouvons-nous vérifier les boutons ensemble ? »
- [04:30] Toi : « Noé, je suis Lina. Il me faut vérifier les boutons. Peux-tu me dire si tu as vu le bouton est ? »
- [04:45] Toi : « Noé, je suis Lina. Je pense que le bouton est est à l'ouest de l'arche. Peux-tu me dire si tu le vois ? »
- [05:10] Toi : « Noé, je suis Lina. J'ai inspecté l'arche et je n'ai pas vu de bouton est. Peux-tu me dire si tu as vu le bouton est ou si tu sais où il est ? »
- [05:40] voix inconnue (vers le sud-est) : « Lina, j'ai inspecté la dalle 3 et j'ai lu l'inscription. Elle parle de quatre vies, deux générations et une seule liberté. Tu as vu le bouton est ? Je ne le trouve pas ici. Peux-tu me dire où il se tr »
- [06:10] voix inconnue (vers le est) : « Lina, je suis ici près de la dalle 3. J'ai lu l'inscription, mais je ne vois pas le bouton. Peux-tu me dire si tu as vu quelque chose d'autre près de l'arche ? »
NOUVEAU DEPUIS TA DERNIÈRE DÉCISION :
- [07:15] Arrivé·e en 4,4.
TES DERNIÈRES ACTIONS :
- [06:30] INSPECT target=boite_ouest → Boîte à livres ouest : on peut y déposer un texte (WRITE) ou en lire un (READ). Elle contient 0 texte(s).
- [06:35] TALK → parole retenue (redite)
- [06:50] INSPECT target=dalle_1 → En examinant de plus près, une règle est gravée : « Pour ouvrir l'arche : quatre adultes vivants et distincts maintiennent ensemble les quatre dalles pendant un
- [06:55] INSPECT target=dalle_2 → refusé : dalle 2 est trop loin pour l'examiner
- [07:00] INSPECT target=dalle_1 → En examinant de plus près, une règle est gravée : « Pour ouvrir l'arche : quatre adultes vivants et distincts maintiennent ensemble les quatre dalles pendant un
- [07:05] MOVE target=puits → Arrivé·e en 4,4.

ACTIONS UTILES ICI : MOVE vers un lieu connu; EXPLORE direction=nord|sud|est|ouest; WAIT; COLLECT target=puits (une portion de eau); INSPECT target=puits; PLAN (routine).
Réponds maintenant par un seul objet JSON.
```

Réponse brute du modèle (`message.content`, capturée) :

```json
{
  "action": "COLLECT",
  "target": "puits",
  "pensee": "Je dois rester hydratée, je vais collecter de l'eau."
}
```

Décision validée par le moteur : `{"action": "COLLECT", "target": "puits", "pensee": "Je dois rester hydratée, je vais collecter de l'eau."}`

Événements moteur de ce pas pour Lina (base) :

- [07:20] (pensee) Lina pense : « Je dois rester hydratée, je vais collecter de l'eau. »
- [07:20] (collecte) Lina prélève une portion d'eau (puits).


#### Exemple 2 : besoin vital critique (requête et réponse HTTP interceptées)

- **Provenance** : instantané réel n°2 de la base (monde 1, jour 2 08:00), poursuivi en mémoire avec le code actuel (V4) et le vrai modèle, le 23/12 vers 15:35. Corps de la requête et réponse HTTP **interceptés** dans `OllamaClient._req`.
- **État** : Noé (B), jour 2, 08:10, hydratation **4/100**. Aucune source d'eau connue : le puits est à l'ouest, derrière le mur. Lina tient le bouton ouest depuis jour 1 21:20 et n'est pas interrogée.

Corps HTTP envoyé à `POST /api/chat` :

```json
{
  "model": "qwen3:8b",
  "messages": [
    {
      "role": "system",
      "content": "<identique octet pour octet à SYSTEM_PROMPT, §4.1>"
    },
    {
      "role": "user",
      "content": "<message user : voir le bloc texte intégral ci-dessous>"
    }
  ],
  "stream": false,
  "options": {
    "temperature": 0.7,
    "num_ctx": 4096,
    "num_predict": 200
  },
  "keep_alive": "30m",
  "format": "<identique octet pour octet à OLLAMA_SCHEMA, §4.4>",
  "think": false
}
```

Message `user` intégral :

```text
PROFIL : tu es Noé, un homme (adulte), génération 1. Caractère : curieux·se, prudent·e, très sociable : tu cherches la compagnie et le dialogue.
MOMENT : jour 2, 08:10.
Prochain contrôle des boutons : 18:00 (dans 9 h 50).
BESOINS : satiété 99/100 (bien), hydratation 4/100 (critique).
POSITION : 17,7 (sur : maison est).
INVENTAIRE : nourriture, panier (portions : 1/8).

CARTE CONNUE (x en haut, y à gauche) :
    012345678901234567890
 0  ??????????A........??
 1  ??????????#.........?
 2  ??????????#.DD.......
 3  ??????????#..........
 4  ??????????#...L......
 5  ??????????#.....J....
 6  ??????????#..........
 7  ??????????#......@...
 8  ??????????#....B.....
 9  ??????????#..........
10  ??????????#..........
11  ??????????#..........
12  ??????????#..........
13  ???????????..........
14  ????????????.........
Légende : @ toi, ? inconnu, . sol, # mur, O passage ouvert, A arche, M maison, P puits, J potager, B bouton, D dalle, L boîte à livres, * objet au sol, lettre minuscule = personne visible.
VISIBLE : boite_est (boîte à livres est) en 14,4, à 6 case(s); bouton_est (bouton est) en 15,8, à 3 case(s); potager (potager) en 16,5, à 3 case(s).
LIEUX MÉMORISÉS (hors de vue) : arche en 10,0, dalle_3 en 12,2, dalle_4 en 13,2.

CE QUE TU SAIS :
- Tu t'es réveillé·e dans ta maison (maison_est) en 17,7.
- Chaque jour, les deux boutons (ouest et est) doivent être maintenus ensemble pendant le pas de 18:00 (jusqu'à 18:05), sinon le monde disparaît.
TES NOTES :
- [jour 1, 17:15] Maintenir le bouton est jusqu'à 18:05
- [jour 1, 20:10] Bouton est maintenu jusqu'à 18:05.
- [jour 1, 23:35] Bouton est maintenu jusqu'à 18:05
- [jour 2, 04:55] Bouton est maintenu jusqu'à 18:05

ÉVÉNEMENTS RÉCENTS (déjà vus) :
- [07:15] Arrivé·e en 14,4 (boîte à livres est).
- [07:20] Boîte à livres est est vide.
- [07:30] Arrivé·e en 15,5.
- [07:35] Tu prends une portion de nourriture. Tu portes 2 portion(s).
- [07:40] Action refusée — MOVE : tu es déjà à potager
- [07:45] Tu consommes la portion. Satiété : 100/100.
NOUVEAU DEPUIS TA DERNIÈRE DÉCISION :
- [08:05] Arrivé·e en 17,7 (maison est).
TES DERNIÈRES ACTIONS :
- [07:25] MOVE target=potager → Arrivé·e en 15,5.
- [07:35] COLLECT target=potager → Tu prends une portion de nourriture. Tu portes 2 portion(s).
- [07:40] MOVE target=potager → refusé : tu es déjà à potager
- [07:45] CONSUME item=nourriture → Tu consommes la portion. Satiété : 100/100.
- [07:50] MOVE target=maison_est → Arrivé·e en 17,7 (maison est).

ACTIONS UTILES ICI : MOVE vers un lieu connu; EXPLORE direction=nord|sud|est|ouest; WAIT; TALK; INSPECT target=maison_est; CONSUME item=nourriture; PLAN (routine).
Réponds maintenant par un seul objet JSON.
```

Réponse HTTP complète d'Ollama (JSON intégral) :

```json
{
  "model": "qwen3:8b",
  "created_at": "2026-12-23T14:35:02.7046525Z",
  "message": {
    "role": "assistant",
    "content": "{\n  \"action\": \"MOVE\",\n  \"target\": \"bouton_est\",\n  \"pensee\": \"Je dois vérifier l'état du bouton est avant de partir.\"\n}"
  },
  "done": true,
  "done_reason": "stop",
  "total_duration": 5745553400,
  "load_duration": 5713100,
  "prompt_eval_count": 1779,
  "prompt_eval_cached_count": 697,
  "prompt_eval_duration": 943573000,
  "eval_count": 41,
  "eval_duration": 829065000
}
```

Suite (même sonde, journal de la sonde) :
- à 08:25, nouvel appel (prompt avec « POSITION : 15,8 (sur : bouton est) », hydratation 4). Réponse brute : `{"action": "HOLD", "target": "bouton_est", "pensee": "Je dois maintenir le bouton est jusqu'à 18:05 pour ne pas perdre le monde.", "memo": "Le bouton est doit être maintenu jusqu'à 18:05, je vais le tenir jusqu'alors."}` ;
- tâche `hold` acceptée ;
- à 08:55 : « Lina meurt de soif (jour 2, 08:55) », « Noé meurt de soif (jour 2, 08:55) », fin du monde. Le résultat est identique à la partie d'origine.


#### Exemple 3 : interaction sociale et échec (parole retenue par le moteur)

- **Provenance** : instantané réel n°5 de la base (monde 3, jour 1 17:45), poursuivi en mémoire avec le code V4 et le vrai modèle, le 23/12 vers 15:45. L'ouïe est réglée à 6, comme dans la partie réelle après la modification manuelle. Requête et réponse HTTP **interceptées**.
- **État** : Noé (B), jour 1, 22:25, seul de son côté, n'a jamais entendu Lina dans cette branche. Depuis 19:00, il a tenté 10 prises de parole ; 4 ont été retenues comme redites (19:10, 19:30, 19:55, 20:30). Toutes les autres ont reçu « personne ne semble t'entendre ». La réponse ci-dessous recopie mot pour mot sa phrase de 22:05.

Corps HTTP envoyé à `POST /api/chat` :

```json
{
  "model": "qwen3:8b",
  "messages": [
    {
      "role": "system",
      "content": "<identique octet pour octet à SYSTEM_PROMPT, §4.1>"
    },
    {
      "role": "user",
      "content": "<message user : voir le bloc texte intégral ci-dessous>"
    }
  ],
  "stream": false,
  "options": {
    "temperature": 0.7,
    "num_ctx": 4096,
    "num_predict": 200
  },
  "keep_alive": "30m",
  "format": "<identique octet pour octet à OLLAMA_SCHEMA, §4.4>",
  "think": false
}
```

Message `user` intégral (on y voit « CONVERSATION RÉCENTE » et les messages de rétention du moteur) :

```text
PROFIL : tu es Noé, un homme (adulte), génération 1. Caractère : curieux·se, prudent·e, très sociable : tu cherches la compagnie et le dialogue.
MOMENT : jour 1, 22:25.
Prochain contrôle des boutons : 18:00 (dans 19 h 35).
BESOINS : satiété 72/100 (bien), hydratation 44/100 (correct).
POSITION : 15,5.
INVENTAIRE : nourriture, panier (portions : 1/8).

CARTE CONNUE (x en haut, y à gauche) :
    012345678901234567890
 0  ??????????A..........
 1  ??????????#..........
 2  ??????????#.DD.......
 3  ??????????#..........
 4  ??????????#...L......
 5  ??????????#....@J....
 6  ??????????#..........
 7  ??????????#......M...
 8  ??????????#....B.....
 9  ??????????#..........
10  ??????????#..........
11  ??????????#..........
12  ???????????..........
13  ????????????.......??
14  ???????????????.?????
Légende : @ toi, ? inconnu, . sol, # mur, O passage ouvert, A arche, M maison, P puits, J potager, B bouton, D dalle, L boîte à livres, * objet au sol, lettre minuscule = personne visible.
VISIBLE : boite_est (boîte à livres est) en 14,4, à 2 case(s); bouton_est (bouton est) en 15,8, à 3 case(s); dalle_3 (dalle 3) en 12,2, à 6 case(s); dalle_4 (dalle 4) en 13,2, à 5 case(s); maison_est (maison est) en 17,7, à 4 case(s); potager (potager) en 16,5, à 1 case(s); mur de pierre (colonne x=10, visible de y=2 à y=8) : tu ne vois pas au-delà.
LIEUX MÉMORISÉS (hors de vue) : arche en 10,0.

CE QUE TU SAIS :
- Tu t'es réveillé·e dans ta maison (maison_est) en 17,7.
- Chaque jour, les deux boutons (ouest et est) doivent être maintenus ensemble pendant le pas de 18:00 (jusqu'à 18:05), sinon le monde disparaît.
TES NOTES :
- [jour 1, 17:45] Maintenance du bouton est jusqu'à 18:05.
- [jour 1, 21:05] Bouton est maintenu jusqu'à 18:05.

ÉVÉNEMENTS RÉCENTS (déjà vus) :
- [20:25] Tu as soif (hydratation 50/100).
- [20:30] Tu allais dire « Je m'appelle Noé. Est-ce que quelqu'un est là ? Peut-être que je dev… », mais tu viens déjà de dire presque la même chose : tu te tais. Dis quelque chose de nouveau (une question précise, ton nom, une idée, ce que tu as découvert) ou agis.
- [20:45] Tu as parlé à voix haute. Aucune réponse : personne ne semble t'entendre.
- [21:00] Arrivé·e en 15,8 (bouton est).
- [22:00] Fin du maintien de bouton est.
- [22:05] Tu as parlé à voix haute. Aucune réponse : personne ne semble t'entendre.
CONVERSATION RÉCENTE (ce que tu as dit et entendu) :
- [19:00] Toi : « Salut, je suis Noé. Tu es seul·e ici ? Pourquoi personne ne répond ? »
- [19:05] Toi : « Salut à nouveau, je m'appelle Noé. Tu es seul·e ici ? Pourquoi personne ne répond ? Peut-être que personne n'est là ? »
- [19:25] Toi : « Je m'appelle Noé. Est-ce que quelqu'un est là ? Peut-être que je devrais chercher des indices ou des personnes près de la maison ? »
- [20:15] Toi : « Je m'appelle Noé. Tu es seul·e ici ? Peut-être que je devrais vérifier si les boutons sont toujours en place. »
- [20:45] Toi : « Je m'appelle Noé. Je vais vérifier si les boutons sont en place, car ils doivent être maintenus jusqu'à 18:05. »
- [22:05] Toi : « Je m'appelle Noé. Je vais chercher de l'eau, car je suis très soif. Est-ce que quelqu'un peut m'aider à trouver un puits ou une source d'eau ? »
NOUVEAU DEPUIS TA DERNIÈRE DÉCISION :
- [22:20] Arrivé·e en 15,5.
TES DERNIÈRES ACTIONS :
- [20:30] TALK → parole retenue (redite)
- [20:45] TALK en disant « Je m'appelle Noé. Je vais vérifier si les boutons sont en place, car ils doivent être maintenus jusqu'à 18:05. » → Tu as parlé à voix haute. Aucune réponse : personne ne semble t'entendre.
- [20:50] MOVE target=bouton_est → Arrivé·e en 15,8 (bouton est).
- [21:05] HOLD target=bouton_est → Fin du maintien de bouton est.
- [22:05] TALK en disant « Je m'appelle Noé. Je vais chercher de l'eau, car je suis très soif. Est-ce que quelqu'un peut m'aider à trouver un puits » → Tu as parlé à voix haute. Aucune réponse : personne ne semble t'entendre.
- [22:10] MOVE target=potager → Arrivé·e en 15,5.

ACTIONS UTILES ICI : MOVE vers un lieu connu; EXPLORE direction=nord|sud|est|ouest; WAIT; TALK; COLLECT target=potager (une portion de nourriture); INSPECT target=potager; WRITE ou READ (boite_est); INSPECT target=boite_est; CONSUME item=nourriture; PLAN (routine).
Réponds maintenant par un seul objet JSON.
```

Réponse HTTP complète d'Ollama :

```json
{
  "model": "qwen3:8b",
  "created_at": "2026-12-23T14:46:01.9136759Z",
  "message": {
    "role": "assistant",
    "content": "{\n  \"action\": \"TALK\",\n  \"say\": \"Je m'appelle Noé. Je cherche de l'eau, car je suis très soif. Est-ce que quelqu'un peut m'aider à trouver un puits ou une source d'eau ?\",\n  \"pensee\": \"Je ne reçois pas de réponse, mais je dois continuer à chercher. Peut-être que la boîte à livres a des informations.\"\n}"
  },
  "done": true,
  "done_reason": "stop",
  "total_duration": 2942874000,
  "load_duration": 4952400,
  "prompt_eval_count": 2287,
  "prompt_eval_cached_count": 696,
  "prompt_eval_duration": 1069636000,
  "eval_count": 97,
  "eval_duration": 1698829000
}
```

Validation et conséquence (journal de la sonde) :
- la phrase est jugée similaire à l'une des 3 dernières phrases de Noé ;
- événement `refus` : « Noé : parole retenue (tu viens déjà de dire presque la même chose). » ;
- **rien n'est prononcé** ; Noé « se tait et réfléchit » 3 pas (action imposée, §9.3 C1).



---

## 5. Perception et représentation du monde

### 5.1 Champ de vision

- Disque **euclidien** de rayon `vision_radius = 6` cases, plus une **ligne de vue de Bresenham** : une case est visible si aucune case *intermédiaire* du segment n'est opaque.
- Sont opaques : les cases de mur (`x = 10`) non ouvertes, **y compris l'arche** (10,0).
- Le puits et le potager bloquent le passage mais **pas la vue**.
- Code : `Engine.visible_cells` et `Engine.update_knowledge` (engine.py 366-379).

```python
# eden/engine.py, lignes 366-377
    def visible_cells(self, a: dict) -> set[tuple[int, int]]:
        ax, ay = a["pos"]
        r = self.sc["vision_radius"]
        out = set()
        for y in range(max(0, ay - r), min(self.sc["height"], ay + r + 1)):
            for x in range(max(0, ax - r), min(self.sc["width"], ax + r + 1)):
                if (x - ax) ** 2 + (y - ay) ** 2 > r * r:
                    continue
                line = bresenham(ax, ay, x, y)
                if all(not self.opaque(px, py) for px, py in line[1:-1]):
                    out.add((x, y))
        return out
```

Ce qui est mémorisé à chaque pas, pour chaque agent : la nature des cases vues (`.`, `#`, `O`, `A`), les objets fixes vus (avec position), les objets au sol vus (oubliés si leur case est revue vide), et les personnes vues (nom, position, pas, description).

### 5.2 Portée sonore et propagation

- **Paroles** : cercle euclidien de rayon `hearing_radius = 6`, **qui ignore les murs**. La portée est calculée sur les **positions de début de pas** du locuteur et de l'auditeur (`_deliver_speech`).
- **Bruits** de pioche et d'effondrement : rayon `hearing_radius + 2 = 8`. Ils ne sont transmis qu'aux agents qui **ne voient pas** la source (`_noise`).
- **Identification du locuteur** :
  - s'il a déjà été **vu** (`known_people`) : « Noé dit (depuis le sud-est, sans être visible) : « … » » ;
  - sinon : « Une voix inconnue, quelque part vers le sud-est, dit : « … » ».
  - Un nom donné oralement **n'est pas relié** à la voix. Dans le monde 3, Noé reste « voix inconnue » pour Lina alors qu'il s'est présenté (observé en V4).
- **Direction** : un mot cardinal calculé par `direction_word`, qui renvoie au plus 2 composantes (« nord-est »).
- **Retour au locuteur** : si **personne** n'est à portée, l'agent reçoit « Tu as parlé à voix haute. Aucune réponse : personne ne semble t'entendre. » (`_do_talk`). C'est une information **que l'agent ne pourrait pas connaître physiquement** : elle signale l'absence de tout auditeur dans le rayon. Voir §5.9.

```python
# eden/engine.py, lignes 855-883
    def _deliver_speech(self, speeches, start_pos):
        radius = self.sc["hearing_radius"]
        for aid, text in speeches:
            spk = self.agent(aid)
            self.ev("parole", f"{spk['name']} : « {text} »", aid, say=text)
            self.s["speech_log"].append({"step": self.step, "agent": aid, "text": text})
            self._said(spk, text)
            self.convo_add(spk, aid, "Toi", text)
            self.remember(spk, f"J'ai dit : « {text} »")
            for b in self.residents():
                if b["id"] == aid or self.stage(b) == "nourrisson":
                    continue
                if not self.within(start_pos.get(b["id"], tuple(b["pos"])), start_pos[aid], radius):
                    continue
                # Une redite de la même personne ne réveille pas : on l'entend, sans être relancé.
                again = any(similar(text, c["text"]) for c in (b.get("convo") or [])[-6:]
                            if c["who"] == aid)
                d_word = direction_word(start_pos[b["id"]], start_pos[aid])
                if aid in b["known_people"]:
                    where = "tout près" if aid in b["visible_people"] else f"depuis le {d_word}, sans être visible"
                    line = f"{spk['name']} dit ({where}) : « {text} »"
                    label = spk["name"] if aid in b["visible_people"] else f"{spk['name']} (depuis le {d_word})"
                else:
                    line = f"Une voix inconnue, quelque part vers le {d_word}, dit : « {text} »"
                    label = f"voix inconnue (vers le {d_word})"
                self.tell(b, line, wake=not again)
                self.convo_add(b, aid, label, text, f"[{self.hhmm()}] {line}")
                self._first_contact(f"{b['name']} entend {spk['name']} pour la première fois.", aid, b["id"])
        self.s["speech_log"] = self.s["speech_log"][-30:]
```

### 5.3 Obstacles

- Le mur occupe la colonne `x = 10`, pour y de 0 à 14 ; l'arche est en (10,0). Le puits (4,5) et le potager (16,5) sont des obstacles qui ne bloquent pas la vue. Les autres objets (maisons, boutons, dalles, boîtes à livres) sont **franchissables** : un agent peut se tenir « sur » une maison.
- **Pas de collision entre agents** : plusieurs agents peuvent occuper la même case.
- Une case de mur devient franchissable après 4 coups de pioche (§7.9).

### 5.4 Informations spatiales accessibles

- **Coordonnées exactes** : propre position, objets, personnes visibles.
- **Distances en cases** (Manhattan) vers les objets visibles.
- **Carte ASCII 21×15** de tout ce qui a été vu, avec `?` pour l'inconnu. La position actuelle des personnes visibles y figure en minuscule.
- La carte connue est **parfaite et permanente** : aucune erreur, aucun oubli.
- **Chemins** : l'agent ne calcule pas lui-même de chemin. Le moteur le fait (A* sur les cases connues et franchissables). Dans la section URGENT, le moteur donne aussi la **longueur du chemin et le temps de marche** jusqu'à chaque bouton connu.

### 5.5 Temps

- **Heure exacte toujours connue** (« MOMENT : jour 2, 08:10 »). Un pas dure 5 minutes. Le prompt système indique qu'« Un déplacement d'une case ou une action prend 5 minutes ».
- **Échéances futures** :
  - prochain contrôle avec compte à rebours (dès que le fait `controle` est connu, c'est-à-dire après la première alarme ou après l'inspection d'un bouton) ;
  - expiration des propositions ;
  - date de naissance attendue.
- **Non implémenté** : cycle jour/nuit perceptible (ni obscurité ni sommeil), fatigue.

### 5.6 Perception des autres agents

- **Visibles** : nom, sexe et stade (« femme adulte », « garçon (nourrisson) »), position, outils portés (pioche, panier), **mais pas les portions**.
- `INSPECT <personne>` (à 2 cases au plus) ajoute « Semble affaibli·e » si l'une de ses jauges est sous 30.
- **Hors de vue** : dernière position et date d'observation.
- Les jauges, pensées, notes et souvenirs d'autrui ne sont **jamais** accessibles (vérifié par le test `test_entendre_a_travers_le_mur_sans_voir_ni_inventaire_ni_memoire`).

### 5.7 Objets inconnus

- Un objet n'entre dans la connaissance d'un agent que s'il l'a **vu**.
- Les actions qui ciblent un objet (`find_object(text, known_by=a)`) refusent un objet non connu : « destination inconnue », « objet inconnu ».
- **Exception** : la ligne « Prochain contrôle » et le fait « controle » mentionnent « les deux boutons (ouest et est) » avant que le bouton opposé ait été vu.

### 5.8 Observé, mémorisé, omniscient

| Type | Contenu | Source |
|---|---|---|
| Observé maintenant | VISIBLE, personnes visibles, paroles et bruits du pas | Perception du pas |
| Mémorisé | CARTE CONNUE, LIEUX MÉMORISÉS, « Dernière fois que tu as vu… », CE QUE TU SAIS, TES NOTES, TES SOUVENIRS, ÉVÉNEMENTS RÉCENTS, CONVERSATION RÉCENTE, TES DERNIÈRES ACTIONS | État de l'agent |
| Calculé par le moteur, sans équivalent physique | Jauges chiffrées, coordonnées, distances, chemins et minutes de marche, compte à rebours, « ACTIONS UTILES ICI », « personne ne semble t'entendre », légende complète de la carte | Moteur (§5.9) |

### 5.9 Informations accessibles sans justification physique

1. **Jauges numériques exactes** (« hydratation 4/100 (critique) »).
2. **Coordonnées et carte ASCII** exactes, distances en cases.
3. **Longueur des chemins et minutes de marche** vers les boutons (section URGENT).
4. **Heure exacte et compte à rebours**.
5. **Feedback « personne ne semble t'entendre »**, qui révèle qu'aucun auditeur n'est dans le rayon.
6. **Légende** de la carte : elle liste `O passage ouvert`, `P puits`, `J potager`, `B bouton`, `D dalle`, `L boîte à livres` **avant toute découverte**. Elle révèle l'existence d'un puits et d'un potager, et la possibilité d'ouvrir un passage dans le mur.
7. **Prompt système** : il énumère toutes les actions, dont `PROPOSE_FAMILY`, `CARE <nourrisson>` et `LEAVE (près d'une arche ouverte)`. Il révèle donc qu'une famille et une sortie existent.
8. **Suggestion `USE item=pioche target="x,y"`** dès qu'un mur est adjacent et que l'agent porte un outil.
9. **Identifiants techniques** (`bouton_ouest`, `dalle_3`, `P1`, `R2`, `L1`). Le nom `bouton_ouest` implique l'existence d'un `bouton_est`.

---

## 6. Mémoire et apprentissage

### 6.1 Structure exacte (champs de l'agent, `_new_agent` et ajouts V4)

| Champ | Contenu | Capacité | Oubli | Visible dans le prompt |
|---|---|---|---|---|
| `known_cells` | `"x,y" → . # O A` | Illimitée (315 cases au plus) | Aucun | Carte ASCII complète |
| `known_objects` | id → position, type, nom | Illimitée | Aucun | Carte, LIEUX MÉMORISÉS |
| `known_items` | objets au sol vus | — | Retirés si la case est revue vide | Carte (`*`) |
| `known_people` | id → nom, dernière position, pas, description | — | Aucun | « Dernière fois que tu as vu… » |
| `facts` | clé → phrase (alarme, bouton, dalles, naissances, livres lus, arche) | 30 (les plus anciennes supprimées) | Réécriture par clé (ex. `dalles`) | Les 12 derniers |
| `memos` | notes de l'agent (`memo`) | 8 | Glissant | Les 5 dernières |
| `inbox` | messages depuis la dernière décision | 25 | Les plus anciens perdus si l'agent n'est pas interrogé | « NOUVEAU… » (10 au plus, paroles exclues) |
| `recent` | messages déjà présentés | 14 | Glissant | « ÉVÉNEMENTS RÉCENTS » (6, paroles exclues) |
| `acts` | dernières actions, résultat, parole | 6 | Glissant | « TES DERNIÈRES ACTIONS » |
| `convo` (V4) | paroles dites et entendues, avec qui et quand | 20 | Glissant | « CONVERSATION RÉCENTE » (8 groupes) |
| `day_log` (V4) | carnet brut : messages reçus, « Je pense : … », « Je fais : … », « J'ai dit : … » ; redites consécutives (ratio ≥ 0,8) comptées ×n | 160 entrées | Vidé à chaque consolidation | Non (sert à rédiger le souvenir) |
| `memories` (V4) | souvenirs `{label, text, step}` | 12 | Glissant | « TES SOUVENIRS » (6 derniers) |
| `last_thought` | dernière `pensee` | 1 | — | **Non** (interface seulement) |

### 6.2 Immédiate, court terme, long terme

- **Immédiate** (≈ 1 décision) : `inbox` → « NOUVEAU DEPUIS TA DERNIÈRE DÉCISION ».
- **Court terme** (de quelques dizaines de minutes à quelques heures de jeu) : `recent` (6 lignes affichées), `acts` (6), `convo` (8 groupes), `memos` (5).
- **Long terme** :
  - carte, objets, personnes et faits : permanents, mais **non narratifs** ;
  - souvenirs résumés : 6 périodes de 6 h affichées, soit environ 36 h de jeu ; 12 conservées.
- **Au-delà de 36 h, aucun récit de ce qui s'est passé n'est accessible à l'agent.** Seuls les faits, la carte et les notes subsistent.

### 6.3 Sélection, pertinence, importance, récence

- **Récence uniquement** : toutes les listes sont des fenêtres glissantes, et le prompt affiche les N derniers éléments.
- **Non implémenté** : score d'importance, recherche par pertinence (embeddings, mots-clés), réflexion, mémoire associative.
- Le seul tri « sémantique » est fait **par le LLM lui-même** lors de la rédaction du souvenir. Sa consigne : « Garde ce qui compte pour la suite… Résume les répétitions en une fois. N'invente rien. »

### 6.4 Résumés automatiques (souvenirs, V4)

```python
# eden/memory.py, lignes 62-88
def consolidate(engine, client=None, log=print) -> int:
    """Condense le carnet de chaque habitant en souvenir. Renvoie le nombre de souvenirs écrits."""
    s, sc = engine.s, engine.sc
    if s.get("memory_step") == s["step"]:
        return 0
    label = period_label(sc, s["step"])
    written = 0
    for a in engine.residents():
        if engine.stage(a) == "nourrisson" or not a.get("day_log"):
            a["day_log"] = []
            continue
        if client is None:
            text = mechanical(a)
        else:
            sex = "une femme" if a["sex"] == "F" else "un homme"
            messages = [{"role": "system", "content": SYSTEM},
                        {"role": "user", "content": f"Habitant : {a['name']}, {sex}. Période : {label}.\n\n"
                                                    f"Carnet :\n{carnet(a)}\n\nÉcris maintenant son souvenir."}]
            r = client.chat(messages, None, options={"num_predict": 220, "temperature": 0.3})
            text = clip(" ".join(r["content"].split()))
        mems = a.setdefault("memories", [])
        mems.append({"label": label, "text": text, "step": s["step"]})
        del mems[:-KEEP]
        a["day_log"] = []
        written += 1
    s["memory_step"] = s["step"]
    return written
```

- **Déclenchement** : `Runner._loop`, avant `begin_step`, quand `minute_of_day(step) % 360 == 0` et que `memory_step != step`. La consolidation est idempotente, car `memory_step` est sauvegardé avec l'état. Si l'application est coupée avant le commit, la consolidation est refaite à la reprise.
- **Coût mesuré** : 6,1 à 6,8 s pour 2 agents (sondes du 23/12, §11).
- **Échec d'appel** : journalisé. La simulation continue, et le carnet est conservé jusqu'à la tentative suivante au même pas.
- **Texte** : tronqué à 520 caractères à la dernière phrase complète (`clip`).

### 6.5 Informations contradictoires

- **Aucun mécanisme de résolution.**
- Les faits sont **écrasés par clé**. Exemple : le fait `dalles` passe de « Inscription… » à « Règle de l'arche : … ».
- Les affirmations entendues ne sont jamais stockées comme faits. Elles restent dans `recent`, `convo`, puis éventuellement dans le souvenir rédigé par le LLM, **sans marque de fiabilité** autre que la consigne générale.

### 6.6 Apprentissage

- **Aucune modification des poids du modèle.** Tout « apprentissage » passe par le **contexte** : faits, carte, notes, souvenirs, résultats d'actions.
- Rien n'est appris d'une partie à l'autre : chaque monde crée de nouveaux agents vierges. Les chroniques ne sont jamais réinjectées.

### 6.7 Transmission des connaissances

- Entre agents vivants : **uniquement** par la parole (portée 6) et par les textes déposés en boîte à livres (`WRITE`/`READ`). Un texte lu devient un fait `livre_Ln`, tronqué à 200 caractères.
- **Pas d'héritage** de mémoire des parents vers les enfants. Seuls les traits sont hérités.

### 6.8 Persistance

- **Entre journées** : tout l'état (mémoires comprises) est sérialisé à chaque pas dans `worlds.state`. Il survit aux arrêts de l'application.
- **Entre simulations** : rien.

### 6.9 Risques de contamination entre agents

- Le carnet et le souvenir d'un agent ne contiennent que ses propres perceptions et actions. Le test `test_souvenirs_toutes_les_six_heures_sans_memoire_d_autrui` vérifie qu'une `pensee` de Lina n'apparaît pas dans le carnet de Noé.
- **Même modèle pour tous** : aucune donnée n'est partagée au niveau du contexte, car chaque appel repart de `[system, user]`.
  - Le cache de préfixe de llama.cpp réutilise des tokens d'un appel précédent (≈ 697), mais seulement pour un **préfixe strictement identique** : le prompt système commun. **Hypothèse non vérifiée** : aucun autre effet de bord du cache.
- Le chroniqueur lit le journal administrateur complet, mais sa sortie ne retourne jamais aux agents.

### 6.10 Exemple réel : mémoire enregistrée, puis réinjectée

Enregistrement (état sauvegardé du monde 3, champ `agents.A.memories`, rédigé par le modèle au pas 264, frontière de jour 2 06:00) :

```json
{
  "label": "jour 2, la nuit",
  "text": "J'ai parlé à Noé, un inconnu près de l'arche, pour vérifier les boutons. Il m'a dit s'appeler Noé et m'a parlé de l'inscription sur la dalle 3. J'ai inspecté l'arche, mais je n'ai pas trouvé le bouton est. J'ignore où il est, mais je dois le trouver avant 18h pour éviter que le monde ne disparaisse.",
  "step": 264
}
```

Le carnet brut qui a servi à le rédiger n'est pas conservé : il est vidé après consolidation.

Réinjection : section du message `user` réellement envoyé pour Lina au pas 280 (jour 2, 07:20), capturée en direct :

```text
TES SOUVENIRS (ta mémoire des périodes passées) :
- jour 2, la nuit : J'ai parlé à Noé, un inconnu près de l'arche, pour vérifier les boutons. Il m'a dit s'appeler Noé et m'a parlé de l'inscription sur la dalle 3. J'ai inspecté l'arche, mais je n'ai pas trouvé le bouton est. J'ignore où il est, mais je dois le trouver avant 18h pour éviter que le monde ne disparaisse.
```

Souvenir de Noé, même frontière (même source) :

```json
{
  "label": "jour 2, la nuit",
  "text": "J'ai échangé avec Lina, une voix inconnue du nord-ouest, pour trouver le bouton est. Nous avons inspecté l'arche, la boîte à livres est et la dalle 3, gravée d'une inscription mystérieuse. J'ai cherché des indices, mais le bouton reste introuvable. Lina m'a dit qu'elle avait inspecté l'arche et ne l'avait pas vu non plus. La dalle 3 mentionne quatre vies et deux générations, sans expliquer le lien avec les boutons. Je dois trouver le bouton avant 18h, mais je ne sais pas où il est.",
  "step": 264
}
```


---

## 7. Réalisme physique et biologique

Valeurs du scénario par défaut, identiques à celles du fichier utilisateur `eden_data/scenarios/eden.json` (`hearing_radius` passé de 4 à 6 le 23/12).

```json
{
  "name": "eden",
  "width": 21,
  "height": 15,
  "wall_x": 10,
  "hits_to_open": 4,
  "arch": [
    10,
    0
  ],
  "minutes_per_step": 5,
  "start_minute": 480,
  "decay_every_minutes": 30,
  "satiety_loss": 1,
  "hydration_loss": 2,
  "portion_gain": 40,
  "gauge_max": 100,
  "carry_capacity": 4,
  "basket_bonus": 4,
  "vision_radius": 6,
  "hearing_radius": 6,
  "alarm_time": "17:00",
  "control_time": "18:00",
  "control_end": "18:05",
  "proposal_expiry_hours": 24,
  "gestation_days": 2,
  "child_autonomy_days": 2,
  "adult_days": 5,
  "child_feed_threshold": 60,
  "persistent_world": true,
  "population_budget": 12,
  "founders": [
    {
      "id": "A",
      "name": "Lina",
      "sex": "F",
      "side": "ouest",
      "pos": [
        3,
        7
      ],
      "home": "maison_ouest",
      "inventory": [
        "pickaxe"
      ],
      "traits": {
        "curiosite": 0.7,
        "prudence": 0.4,
        "sociabilite": 0.6
      }
    },
    {
      "id": "B",
      "name": "Noé",
      "sex": "M",
      "side": "est",
      "pos": [
        17,
        7
      ],
      "home": "maison_est",
      "inventory": [
        "basket"
      ],
      "traits": {
        "curiosite": 0.5,
        "prudence": 0.6,
        "sociabilite": 0.7
      }
    }
  ],
  "objects": [
    {
      "id": "maison_ouest",
      "kind": "house",
      "name": "maison ouest",
      "pos": [
        3,
        7
      ]
    },
    {
      "id": "maison_est",
      "kind": "house",
      "name": "maison est",
      "pos": [
        17,
        7
      ]
    },
    {
      "id": "puits",
      "kind": "well",
      "name": "puits",
      "pos": [
        4,
        5
      ]
    },
    {
      "id": "potager",
      "kind": "garden",
      "name": "potager",
      "pos": [
        16,
        5
      ]
    },
    {
      "id": "bouton_ouest",
      "kind": "button",
      "name": "bouton ouest",
      "pos": [
        5,
        8
      ]
    },
    {
      "id": "bouton_est",
      "kind": "button",
      "name": "bouton est",
      "pos": [
        15,
        8
      ]
    },
    {
      "id": "dalle_1",
      "kind": "slab",
      "name": "dalle 1",
      "pos": [
        7,
        2
      ]
    },
    {
      "id": "dalle_2",
      "kind": "slab",
      "name": "dalle 2",
      "pos": [
        8,
        2
      ]
    },
    {
      "id": "dalle_3",
      "kind": "slab",
      "name": "dalle 3",
      "pos": [
        12,
        2
      ]
    },
    {
      "id": "dalle_4",
      "kind": "slab",
      "name": "dalle 4",
      "pos": [
        13,
        2
      ]
    },
    {
      "id": "arche",
      "kind": "arch",
      "name": "arche",
      "pos": [
        10,
        0
      ]
    },
    {
      "id": "boite_ouest",
      "kind": "library",
      "name": "boîte à livres ouest",
      "pos": [
        6,
        4
      ]
    },
    {
      "id": "boite_est",
      "kind": "library",
      "name": "boîte à livres est",
      "pos": [
        14,
        4
      ]
    }
  ],
  "names_f": [
    "Iris",
    "Maya",
    "Rose",
    "Alba",
    "Nina",
    "Léa",
    "Zoé",
    "Clara",
    "Jade",
    "Elsa",
    "Mila",
    "Sara"
  ],
  "names_m": [
    "Hugo",
    "Elio",
    "Nils",
    "Tom",
    "Léo",
    "Sacha",
    "Axel",
    "Jules",
    "Malo",
    "Timo",
    "Gabin",
    "Oscar"
  ],
  "forced_births": []
}
```

Différences entre le fichier utilisateur et les valeurs par défaut : aucune.

### 7.1 Faim et hydratation

- Deux jauges, de 0 à 100. Elles partent à 100 pour les fondateurs **et les nouveau-nés**.
- **Perte** : toutes les 30 min de jeu (`(step+1)·5 % 30 == 0`), satiété −1 et hydratation −2. Sans boire, de 100 à 0 en **25 h** ; sans manger, en **50 h**.
- **Consommation** : `CONSUME` d'une portion = +40, plafonné à 100.
- **Mort** quand une jauge atteint 0 : soif testée avant faim. Les objets portés tombent au sol.
- **Notifications** au franchissement de 50, 25 et 10 : message et réveil. Le seuil se réarme quand la jauge remonte au-dessus de seuil + 5. **Aucune notification ni aucun réveil entre deux seuils, en particulier sous 10.**
- **Répartition spatiale imposée par le scénario** :
  - eau : **uniquement à l'ouest** (puits 4,5) ;
  - nourriture : **uniquement à l'est** (potager 16,5).
  - Sans brèche ni échange, Noé (est) n'a **aucun accès à l'eau** et meurt de soif en 25 h au plus.

### 7.2 Fatigue, sommeil, énergie, santé

**Non implémenté.** Aucune autre jauge. Pas de blessure ni de maladie.

### 7.3 Vieillissement et développement

| Stade | Âge | Capacités |
|---|---|---|
| Nourrisson | < 2 jours | Ne décide jamais. Suit son accompagnant (position recopiée à chaque pas). Nourri automatiquement depuis les portions de l'accompagnant quand une jauge est ≤ 60. |
| Enfant | 2 à 5 jours | Décide. Ne peut pas fonder de famille. Ne compte pas pour l'arche. |
| Adulte | ≥ 5 jours | Tout. |

- Les fondateurs ont `born_step = None` : ils sont adultes pour toujours.
- **Pas de vieillissement mortel.**

### 7.4 Reproduction et généalogie

- `PROPOSE_FAMILY` → `ACCEPT` ou `DECLINE`. Conditions (`family_obstacle`) : deux adultes vivants et présents, une femme et un homme, **sans ascendant commun**, côte à côte (Manhattan ≤ 1), aucune gestation en cours pour l'un ou l'autre.
- La proposition expire au bout de 24 h. **Pas de consentement implicite.**
- **Gestation** de 2 jours (576 pas). Le **sexe** est tiré au hasard (50/50, graine du monde), sauf si `forced_births` l'impose. Le nom est tiré dans les listes du scénario. Génération = 1 + max(génération des parents).
- Accompagnant à la naissance : la mère si elle est présente, sinon le père. `CARE` permet à un adulte de prendre en charge un nourrisson sans accompagnant.
- `population_budget = 12` : simple avertissement dans le journal au-delà, sans blocage.

### 7.5 Mort et conséquences

- Causes possibles : **soif** et **faim** uniquement.
- Conséquences :
  - objets lâchés sur place ;
  - les témoins *qui voient* le mourant reçoivent « X s'effondre et ne se relève pas » ;
  - nourrisson dont l'accompagnant est mort : plus nourri ; une `pénurie` est signalée toutes les 6 h aux parents.
- **Fin du monde (défaite)** :
  - moins de 2 résidents ;
  - ou plus aucune ouverture d'arche possible (`exit_still_possible`) ;
  - ou contrôle de 18:00 manqué.

### 7.6 Déplacements et pathfinding

- 4-connexité, **1 case par pas**. A* sur les **seules cases connues et franchissables** de l'agent : une case inconnue est infranchissable pour la planification.
- `EXPLORE <dir>` : le moteur choisit une case-frontière (case connue franchissable voisine de l'inconnu, dans la direction demandée, la plus proche) parmi les 12 meilleures accessibles. Sinon, il prend le point connu le plus avancé.
- Si un obstacle imprévu apparaît sur le chemin : message « Obstacle… », réveil, nouveau calcul de chemin.
- `MOVE <objet bloquant ou opaque>` : la destination est une case adjacente. `MOVE <personne>` : sa dernière position connue ou une case voisine.

### 7.7 Inventaires et ressources

- **Capacité** : 4 portions ; 8 avec le panier (`basket_bonus = 4`). Les outils (pioche, panier) ne comptent pas.
- `COLLECT` (à côté du puits ou du potager, Manhattan = 1) : +1 portion par action, **ressource inépuisable, sans régénération à gérer**.
- Autres actions sur les objets :
  - `PICK_UP` et `DROP` sur la case ;
  - `GIVE` à une personne adjacente ;
  - poser le panier est interdit s'il fait dépasser la capacité.

### 7.8 Interactions avec les objets (`INSPECT`, `USE`)

| Objet | INSPECT (à côté, Chebyshev ≤ 1) | Autre |
|---|---|---|
| Bouton | Gravure : règle du contrôle → fait `bouton` | `HOLD` sur la case |
| Dalle | 1ʳᵉ inspection (toutes dalles confondues) : devise et 4 symboles. 2ᵉ : **règle littérale** de l'arche | `HOLD` sur la case |
| Arche | « scellée », ou « ouverte… LEAVE » | `LEAVE` si ouverte (Chebyshev ≤ 1) |
| Mur (case) | Description selon les coups reçus (0 à 3) | `USE pioche` |
| Puits / potager | Mode d'emploi (`COLLECT`) | `COLLECT` |
| Boîte à livres | Mode d'emploi + nombre de textes | `WRITE`, `READ` |
| Maison | « C'est ta maison » | — |

### 7.9 Mur, boutons, arche

- **Mur** : `USE pioche` sur une case de mur adjacente (Manhattan = 1). Chaque coup est compté **par case**. Au 4ᵉ coup sur la même case, elle devient un passage `O`. Chaque coup fait du bruit (rayon 8). L'arche est incassable.
- **Contrôle** : pendant le pas dont l'heure est exactement 18:00, il faut **deux personnes distinctes**, chacune en tâche `hold` sur un bouton (l'une à l'ouest, l'autre à l'est), qui n'ont pas bougé pendant ce pas.
  - Le maintien doit couvrir ce pas : `until` exclusif, donc `until="18:05"` au minimum.
  - Un agent qui arrive sur le bouton **pendant** le pas de 18:00 ne compte pas.
  - Alarme à 17:00, tous les jours.
- **Arche** : 4 dalles maintenues pendant le même pas par 4 adultes distincts de **deux générations, chacune représentée par une femme et un homme**. Ensuite (`persistent_world = true`), l'arche reste ouverte et chacun peut `LEAVE` ou rester. Le monde se termine (issue « sortie ») quand il reste moins de 2 résidents.

### 7.10 Coût temporel des actions

- **Toute action ponctuelle coûte 1 pas (5 min)** : INSPECT, COLLECT, CONSUME, TALK, GIVE, WRITE, READ…
- MOVE et EXPLORE : 1 pas par case.
- HOLD et WAIT : jusqu'à l'échéance.
- Un refus ou une erreur coûte 1 pas d'attente.
- **La latence du LLM ne coûte pas de temps de jeu.**

### 7.11 Simplifications volontaires

- Grille discrète, temps discret de 5 min.
- Pas de collisions entre agents.
- Ressources infinies.
- Perception exacte et non bruitée, mémoire spatiale parfaite.
- Parole parfaitement transmise dans le rayon, quel que soit le bruit.
- Pas de sommeil, de fatigue, de santé ni de saisons.
- Gestation sans effet sur la mère.
- Enfants adultes en 5 jours.
- Héritage des traits par moyenne.

---

## 8. Communication et comportements sociaux

### 8.1 Fonctionnement des conversations

- Toute décision peut porter `say` : on peut parler en marchant. `TALK` sert à seulement parler.
- La parole est livrée **à la fin de la phase de décision du pas**, à tous les auditeurs dans le rayon, selon les positions de début de pas.
- Chaque phrase est tronquée à **200 caractères** (`LIMITS`). Une coupure en cours de mot a été observée dans le monde 3 (« Peux-tu me dire où il se tr »).
- **Pas de canal privé**, pas de chuchotement, pas de destinataire explicite. Tout auditeur à portée entend.

### 8.2 Déclenchement des prises de parole

- **Entièrement décidé par le LLM.**
- Ce que le moteur ajoute (V4) :
  - l'auditeur d'une parole nouvelle est réveillé, et donc interrogé au pas suivant ;
  - le locuteur dont la phrase a été entendue « écoute » 3 pas, sauf réveil ;
  - une redite est retenue ;
  - une redite d'autrui ne réveille pas.
- Avant V4, chaque parole réveillait l'auditeur et un agent inactif était réinterrogé à chaque pas. Ces deux règles ensemble produisaient des échanges toutes les 5 minutes (§12).

### 8.3 Réception et traitement

- Ligne dans la boîte de réception (`tell`) et entrée dans `convo`.
- Dans le prompt (V4), les paroles sont **retirées** de « ÉVÉNEMENTS RÉCENTS » et de « NOUVEAU… ». Elles n'apparaissent que dans « CONVERSATION RÉCENTE », avec la marque `← nouveau`.

### 8.4 Mémoire des conversations

- `convo` : 20 entrées gardées, 8 groupes affichés.
- Puis carnet et souvenir 6 h (§6).
- Avant V4, aucune mémoire des propres paroles : l'agent voyait seulement `TALK → fait`.

### 8.5 Relations, confiance, affection, hostilité

**Non implémenté.** Aucune variable relationnelle. Les seuls liens formels sont la généalogie, les propositions et l'accompagnant.

### 8.6 Mentir, refuser, négocier, dissimuler

- **Mentir** : possible. Rien ne vérifie la véracité de `say`. Le test `test_message_trompeur_et_reponse_invalide_ne_changent_pas_les_regles` vérifie qu'une affirmation fausse (« J'ai ouvert la porte ») ne change pas le monde.
- **Refuser** : `DECLINE` d'une proposition, ou simplement ne pas répondre.
- **Négocier** : seulement en langage libre. Aucun mécanisme d'échange contractuel. `GIVE` est unilatéral et exige l'adjacence, impossible à travers le mur.
- **Dissimuler** : les pensées, notes, inventaires (portions) et jauges sont privés.
- **Non observé à ce jour** dans les données : mensonge délibéré, négociation.

### 8.7 Comportements programmés et comportements émergents

| Programmé (moteur) | Émergent (LLM) |
|---|---|
| Qui entend quoi, la direction, « voix inconnue » | Se présenter, poser des questions, proposer un plan |
| Réveils, temps d'écoute, rétention des redites | Répétitions, échos mutuels (observés), choix de se taire |
| Alarme, URGENT, suggestions | Se rendre aux boutons, tenir HOLD, CONTINUE |
| Souvenir (rédigé par le LLM, déclenché par le moteur) | Contenu du souvenir |

### 8.8 Influence du narrateur

- Le chroniqueur n'a **aucune** influence sur les habitants : il ne renvoie rien.
- Les **souvenirs**, en revanche, sont rédigés par le même modèle à partir du carnet. Ils peuvent donc **reformuler, interpréter ou omettre**. C'est une **influence indirecte d'un « narrateur » LLM sur la mémoire de l'agent**.
  - Aucun contrôle de fidélité n'existe.
  - Sur les 3 souvenirs examinés (§6.10 et sondes), aucune invention factuelle nette n'a été relevée. On trouve en revanche des interprétations (« Je ne sais pas si elle est alliée ou si elle ment ») et des omissions (heures, nombre de répétitions). L'échantillon est trop petit pour conclure.


---

## 9. Autonomie réelle et interventions du moteur

Ce tableau recense **tous** les mécanismes, trouvés à la lecture du code, par lesquels le programme contraint, corrige, remplace ou oriente une décision du LLM, ou agit à sa place. « Demandé » : ce que le modèle a produit. « Exécuté » : ce qui se passe réellement.

### 9.1 Contraintes de forme et corrections silencieuses

| # | Déclencheur / condition exacte | Demandé | Exécuté | Justification technique | Fichier : fonction |
|---|---|---|---|---|---|
| F1 | Toujours (grammaire) | Texte libre | Sortie **contrainte** par le JSON Schema `anyOf` : action dans la liste, champs requis de l'action, `pensee` obligatoire | Éviter les réponses invalides des petits modèles | actions.py : `OLLAMA_SCHEMA` ; controllers.py : `decide` |
| F2 | `parse_decision` lève `DecisionError` | Réponse invalide | 2ᵉ appel avec la réponse fautive (≤ 400 caractères) et le message de correction | Rattraper une erreur de forme | controllers.py : `decide` |
| F3 | 2ᵉ appel encore invalide | Réponse invalide | **Action imposée** : `attente (erreur)` d'un pas, plus le message « Ta dernière réponse était inutilisable… » | Ne jamais inventer de décision | engine.py : `apply_decision` |
| F4 | `action` en minuscules, avec espaces ou tirets | `"move"`, `"pick up"` | Normalisé en `MOVE`, `PICK_UP` | Tolérance | actions.py : `normalize` |
| F5 | Action `CONSUME`, `PICK_UP` ou `DROP` sans `item` mais avec `target` | `{"action":"CONSUME","target":"eau"}` | `target` **déplacé silencieusement** dans `item` | Tolérance (erreur fréquente) | actions.py : `normalize` |
| F6 | Champ texte trop long | `say` de 260 caractères | **Tronqué** sans avertissement : say et memo 200, pensee 160, title 60, text 600, target 60, item 40 | Bornes | actions.py : `_clean_str` |
| F7 | Nombre fourni pour un champ texte | `"target": 5` | Converti en texte `"5"` | Tolérance | `_clean_str` |
| F8 | Champs inconnus | `{"action":"MOVE","target":"puits","speed":2}` | Ignorés | Contrat fermé | `normalize` |
| F9 | `direction` en majuscules | `"Nord"` | `"nord"` | Tolérance | `normalize` |
| F10 | Texte autour du JSON ou balises ```` ``` ```` | Texte + JSON | Premier objet JSON équilibré extrait | Tolérance | actions.py : `extract_json` |

### 9.2 Validation métier : refus et actions de remplacement

| # | Condition | Demandé | Exécuté | Fichier : fonction |
|---|---|---|---|---|
| V1 | Destination inconnue, case non vue, aucun chemin connu, déjà sur place | MOVE / EXPLORE | **Refus**, message « Action refusée — … » et **attente imposée d'un pas** | engine.py : `_start_move`, `apply_decision` |
| V2 | MOVE vers un objet bloquant ou opaque (puits, potager, arche) | MOVE arche | Destination = case **adjacente**. Si l'agent y est déjà : refus « tu es déjà à arche » (47 occurrences, §12) | `_start_move` |
| V3 | HOLD hors de la case, ou sur autre chose qu'un bouton ou une dalle | HOLD | Refus + attente d'un pas | `start_action` |
| V4 | `until` absent | HOLD / WAIT | **Valeur imposée** : +60 min (HOLD), +30 min (WAIT) | `start_action` |
| V5 | `until` passé, illisible ou à plus de 24 h | HOLD / WAIT | Refus | clock.py : `parse_until` |
| V6 | INSPECT, COLLECT, USE, GIVE, CARE, READ, WRITE, LEAVE hors de portée ou sans objet | — | Refus (`_Refused`) au moment de l'exécution, message, **le pas est consommé** | `_execute` (kind `once`) |
| V7 | `CONTINUE` sans tâche ni file | CONTINUE | `attente` d'un pas | `apply_decision` |
| V8 | Toute décision autre que CONTINUE alors qu'une file existe | X | File **abandonnée** (« Ta suite d'actions en cours est abandonnée ») puis X | `apply_decision` |
| V9 | PLAN : 4 routines déjà, heure illisible ou non multiple de 5 min | PLAN | Refus | `_do_plan` |
| V10 | `PROPOSE_FAMILY` ou `ACCEPT` avec un obstacle (§7.4) | — | Refus avec la raison | `family_obstacle` |

### 9.3 Interventions comportementales

| # | Déclencheur / condition exacte | Demandé | Exécuté | Justification | Fichier : fonction |
|---|---|---|---|---|---|
| C1 | **Filtre de redites** : `say` similaire (ratio ≥ 0,72) à l'une des 3 dernières phrases propres | `TALK say=…` | Parole **non prononcée**, événement `refus`, message. Si TALK : `attente` de **3 pas** (« se tait et réfléchit ») | Casser les boucles d'écho | engine.py : `_filter_say`, `apply_decision` |
| C2 | Idem, phrase similaire à l'une des 3 dernières **entendues** | idem | idem (« tu ne ferais que répéter ce que tu viens d'entendre ») | idem | idem |
| C3 | 2 rétentions consécutives (`quiet ≥ 2`) | — | Message « La conversation tourne en rond… Fais autre chose… » et `TALK` **retiré des suggestions** jusqu'à la prochaine parole acceptée | idem | `_filter_say`, prompt.py : `applicable_hints` |
| C4 | TALK effectivement entendu par au moins un habitant | TALK | Après la parole : tâche `attente` de **3 pas** (« écoute la réponse »), interrompue par tout réveil | Laisser le temps de répondre, réduire les appels | engine.py : `_execute` |
| C5 | Parole similaire à l'une des 6 dernières du même locuteur dans la `convo` de l'auditeur | — | Auditeur **non réveillé** (la ligne est quand même reçue) | Couper la relance mécanique | `_deliver_speech` |
| C6 | Alarme de 17:00, agent en tâche `wait` | WAIT antérieur | Attente **annulée**, réveil forcé | Garantir que l'alarme est traitée | `_alarm` |
| C7 | Alarme de 17:00, agent avec une routine qui couvre déjà le contrôle | — | **Pas de réveil** (« Ta routine prévue est conservée ») | Ne pas casser une routine valable | `_alarm`, `_routine_covers_control` |
| C8 | Heure de départ d'une routine | Tâche en cours quelconque | Tâche **interrompue**, file de la routine chargée | Respect de la routine choisie par l'agent | `_start_plans` |
| C9 | Un élément de file échoue | — | File vidée + réveil | — | `_next_queued` |
| C10 | Seuils de jauge 50, 25, 10 | — | Message + réveil, **une fois par seuil**. Aucune action imposée : le LLM peut répondre CONTINUE | Signal de besoin | `_end_of_step_needs` |
| C11 | Nourrisson (< 2 j) | — | **Ne décide jamais**. Suit l'accompagnant. Consomme automatiquement ses portions si une jauge ≤ 60 | Simplification | `begin_step`, `apply_step`, `_feed_infant` |
| C12 | Naissance | — | Sexe tiré au hasard (ou imposé par `forced_births`), nom, traits, accompagnant : **tout est décidé par le moteur** | Règle de scénario | `_births` |
| C13 | MOVE / EXPLORE | « aller à X » | Itinéraire choisi par le moteur (A*). Pour EXPLORE, **la case-frontière est choisie par le moteur** | Abstraction | `astar`, `frontier_goal` |
| C14 | Obstacle sur le chemin | — | Nouveau calcul de chemin automatique, réveil | — | `_execute` |
| C15 | HOLD : l'agent se déplace | — | Maintien interrompu | Règle | `_execute` |
| C16 | Ollama injoignable | — | Partie **gelée** (pas de décision inventée), retour au dernier commit | Intégrité | runner.py : `_loop` |
| C17 | Fin de monde | — | Nouveau monde 20 s plus tard (graine suivante) | « Jamais de fin » | runner.py : `_after_end` |
| C18 | Frontière de 6 h | — | Souvenir rédigé **par le LLM sur ordre du moteur** et réinjecté | Mémoire longue | runner.py : `_memories`, memory.py |

### 9.4 Suggestions contextuelles et informations qui orientent (sans contraindre)

| # | Condition | Texte ajouté au prompt | Effet probable | Fichier : fonction |
|---|---|---|---|---|
| S1 | Toujours | « ACTIONS UTILES ICI : MOVE vers un lieu connu; EXPLORE direction=…; WAIT; [TALK]; … PLAN (routine) » | Oriente vers les actions listées | prompt.py : `applicable_hints` |
| S2 | Case de mur orthogonalement adjacente (hors arche) **et** outil porté | `INSPECT target="x,y" (mur)` et **`USE item=pioche target="x,y"`** | **Suggère directement la solution du mur** | `applicable_hints` |
| S3 | Sur un bouton ou une dalle | `HOLD target=… until="HH:MM"` | Suggère le maintien | idem |
| S4 | Adulte du sexe opposé adjacent | `PROPOSE_FAMILY target=<nom>` | Suggère la reproduction | idem |
| S5 | Nourrisson sans accompagnant adjacent | `CARE target=<nom>` | — | idem |
| S6 | Arche ouverte et adjacente | `LEAVE (quitter le monde)` | — | idem |
| S7 | Entre 17:00 et 18:05 | `⚠ URGENT : contrôle à 18:00, dans N min. Les deux boutons doivent être maintenus ensemble par deux personnes… until="18:05" au minimum.` + chemin et minutes de marche vers chaque bouton connu | **Mode d'emploi presque complet du contrôle** | `control_lines` |
| S8 | Toujours | Légende de la carte : `O passage ouvert`, `P puits`, `J potager`… | Révèle qu'un passage peut s'ouvrir dans le mur, et qu'un puits et un potager existent | `LEGEND` |
| S9 | Toujours | Prompt système : liste des 23 actions, dont `PROPOSE_FAMILY`, `CARE`, `LEAVE (près d'une arche ouverte)`, `USE item=<objet possédé> target=<case>` | Révèle que famille et sortie existent | `SYSTEM_PROMPT` |
| S10 | 2ᵉ inspection d'une dalle | Règle littérale de l'arche | Solution de la sortie (par conception) | engine.py : `_inspect_object` |
| S11 | Inspection d'un bouton | Règle littérale du contrôle | Par conception | `_inspect_object` |
| S12 | TALK sans auditeur | « Aucune réponse : personne ne semble t'entendre » | Révèle l'absence d'auditeur dans le rayon (§5.9) | `_do_talk` |
| S13 | Toujours | Consignes système (« Préfère les actions longues… », « Évite de répéter… », « Quand tu parles, fais avancer l'échange : présente-toi… ») | Oriente le style et le rythme | `SYSTEM_PROMPT` |
| S14 | Alarme | « ALARME : … sinon le monde disparaît avec tous ses habitants. » + fait permanent `controle` | Objectif imposé | `_alarm` |
| S15 | Inspection d'un objet porté | La pioche est « solide… au fer lourd », le panier « permet de porter davantage » | Indice sur l'usage de l'outil | `_do_inspect` |

### 9.5 Ce que le moteur ne fait jamais

- Il ne choisit jamais une action **positive** à la place du LLM : pas de « boire automatiquement », pas de pilote automatique. Les seules actions imposées sont des **attentes** (erreur, refus, rétention, écoute) et les automatismes des nourrissons.
- Il n'utilise jamais `StrategyController` (qui connaît la solution) en secours.
- Il ne transmet jamais la chronique aux habitants.

---

## 10. Temps et boucle de simulation

### 10.1 Itération complète

```python
# eden/runner.py, lignes 205-272
    def _loop(self):
        eng = self.engine
        spd = clock.steps_per_day(eng.sc)
        while not self.stop_flag.is_set():
            self._handle_commands()
            eng = self.engine
            if eng.s["ended"]:
                self._after_end()
                continue
            if self.paused and self.step_budget <= 0:
                self.set_status("pause", "Simulation en pause.")
                self.stop_flag.wait(0.25)
                continue
            t0 = time.perf_counter()
            backup = self.blob
            if is_boundary(eng.sc, eng.step) and eng.s.get("memory_step") != eng.step:
                self._memories()
            pending = eng.begin_step()
            decisions, records = {}, []
            try:
                for aid in pending:
                    a = eng.agent(aid)
                    self.set_status("reflexion", f"{a['name']} réfléchit…", thinking=aid)
                    r = self.controller.decide(eng, aid)
                    meta = r.get("meta", {})
                    decisions[aid] = {"decision": r.get("decision"), "error": r.get("error")}
                    rec = {"step": eng.step, "agent": aid, "decision": r.get("decision"), "error": r.get("error"),
                           "raw": meta.get("raw"), "controller": meta.get("controller"),
                           "latency": meta.get("latency", 0), "tokens_in": meta.get("tokens_in", 0),
                           "tokens_out": meta.get("tokens_out", 0), "calls": meta.get("calls", 0)}
                    records.append(rec)
                    with self.lock:
                        self.last_calls[aid] = {**rec, "prompt": meta.get("prompt"), "at": eng.now(),
                                                "world": self.world_id}
                    if meta.get("calls") and self.pause_between_calls:
                        time.sleep(self.pause_between_calls)
            except (OllamaUnavailable, RuntimeError) as e:
                # Gel : on revient à l'état validé, aucune décision n'est inventée.
                self._install(json.loads(backup))
                self.set_status("attente_ollama", f"Partie gelée : {e}. Nouvelle tentative dans 15 s.")
                self.log(f"Ollama indisponible, partie gelée : {e}")
                if isinstance(e, OllamaUnavailable) and isinstance(self.controller, OllamaController):
                    self.controller.client.try_start_server()
                self.stop_flag.wait(15)
                continue
            events = eng.apply_step(decisions)
            blob = json.dumps(eng.s, ensure_ascii=False)
            elapsed = time.perf_counter() - t0
            snap = "quotidienne" if eng.step % spd == 0 else None
            if any(e["type"] in ("naissance", "victoire", "breche") for e in events):
                snap = snap or "evenement"
            self.store.commit_step(self.world_id, eng.s, blob, events, records, elapsed, snap)
            with self.lock:
                self.blob = blob
            for e in events:
                if e["type"] in ("naissance", "deces", "breche", "victoire", "fin", "jalon", "controle", "sortie"):
                    self.log(f"[monde {self.world_id} · j{e['day']} {e['time']}] {e['text']}")
            if clock.minute_of_day(eng.sc, eng.step) == 0 and not eng.s["ended"]:
                prev = clock.day(eng.sc, eng.step) - 1
                self._chronicle(prev, f"jour {prev}")
            if self.step_budget > 0:
                self.step_budget -= 1
            if not pending:
                self.set_status("en_cours", "Le monde suit son cours.")
            target = self.real_minutes_per_day * 60 / spd if self.real_minutes_per_day > 0 else 0.004
            remaining = target - (time.perf_counter() - t0)
            if remaining > 0:
                self.stop_flag.wait(remaining)
```

```python
# eden/engine.py, lignes 507-528
    def begin_step(self) -> list[str]:
        """Publie l'horloge et renvoie les agents qui doivent décider à ce pas."""
        self.events = []
        if self.s["ended"]:
            return []
        mod = clock.minute_of_day(self.sc, self.step)
        if self.step == 0:
            self.ev("monde", f"Le monde n°{self.s['world_id']} commence (graine {self.s['seed']}).")
        self._births()
        self._ages()
        if mod == self._minutes("alarm_time"):
            self._alarm()
        self._start_plans(mod)
        pending = []
        for a in self.residents():
            if self.stage(a) == "nourrisson":
                continue
            if a["task"] is None and a["queue"]:
                self._next_queued(a)
            if a["wake"] or (a["task"] is None and not a["queue"]):
                pending.append(a["id"])
        return pending
```

```python
# eden/engine.py, lignes 807-853
    def apply_step(self, decisions: dict[str, dict]) -> list[dict]:
        """decisions : {agent_id: {"decision": dict} | {"error": str}}"""
        if self.s["ended"]:
            return self.events
        start_pos = {a["id"]: tuple(a["pos"]) for a in self.residents()}
        speeches = []
        for aid in sorted(decisions):
            a = self.agent(aid)
            if not a or not a["alive"] or a["left"]:
                continue
            entry = decisions[aid] or {}
            d = entry.get("decision")
            err = entry.get("error")
            if d is not None and err is None:
                try:
                    d = normalize(d)
                except DecisionError as e:
                    d, err = None, str(e)
            say = self.apply_decision(a, d, err)
            if say:
                speeches.append((aid, say))
        self._deliver_speech(speeches, start_pos)

        order = [a["id"] for a in self.residents()]
        derived(self.s["seed"], self.step, 1).shuffle(order)
        self._holders = {}
        self._moved = set()
        for aid in order:
            a = self.agent(aid)
            if a and a["alive"] and not a["left"] and a["task"]:
                self._execute(a)
        for a in self.residents():
            if self.stage(a) == "nourrisson":
                g = self.agent(a["guardian"]) if a["guardian"] else None
                if g and g["alive"] and not g["left"]:
                    a["pos"] = list(g["pos"])
        self._perception_pass()
        self.s["last_holders"] = {k: list(v) for k, v in self._holders.items()}

        lost = self._check_control()
        if not lost:
            self._check_arch()
        self._end_of_step_needs()
        self._expire_proposals()
        self._evaluate(lost)
        self.s["step"] += 1
        return self.events
```

### 10.2 Fréquence, temps réel et temps virtuel

- **1 pas = 5 min virtuelles**, soit 288 pas par jour. Le jour 1 commence à 08:00 (pas 0).
- **Pas de tick d'horloge murale.** La boucle enchaîne les pas aussi vite que possible. Rythme par défaut (`real_minutes_per_day = 0`) : cible de 4 ms par pas. Un pas sans agent à interroger dure quelques millisecondes. Un pas avec appels dure la somme des latences, plus 150 ms de pause entre appels (`pause_between_calls_ms`).
- Avec `real_minutes_per_day = N` : cible de `N·60/288` secondes par pas (mode éco).
- **Le temps virtuel est figé pendant les appels** : la latence ne change que le temps réel.

### 10.3 Quand le LLM est-il sollicité

Un agent non nourrisson est interrogé au pas courant si **`wake = True`** ou s'il n'a **ni tâche ni file**. En conséquence :

- **Un agent inactif est interrogé à chaque pas.** C'est le cas après toute action ponctuelle (INSPECT, COLLECT, CONSUME, READ…), après un refus, après la fin d'un trajet. Exceptions : TALK entendu (écoute de 3 pas) et TALK retenu (3 pas).
- **Ce qui réveille** (`tell(..., wake=True)`) :
  - parole nouvelle ;
  - bruit ;
  - personne nouvellement visible ;
  - obstacle ;
  - objet reçu ;
  - proposition reçue, acceptée, refusée ou retirée ;
  - alarme (sauf routine couvrante) ;
  - seuils de jauge ;
  - naissance, changement d'âge ;
  - échec de routine, conflit de routine ;
  - dalles activées sans succès, arche ouverte ;
  - pénurie d'un nourrisson ;
  - témoin d'un décès.
- **Ce qui ne réveille pas** : arrivée à destination (mais la tâche se termine, donc l'agent est interrogé au pas suivant), fin d'attente (idem), résultat d'action, refus, cloche de contrôle réussi, démarrage de routine, expiration de proposition, redite (V4).
- **Un agent en tâche longue (HOLD, WAIT, MOVE) n'est jamais réinterrogé sans réveil.** Il peut ainsi rester 20 h 45 sur un bouton (§12, anomalie 2).

### 10.4 Simultanéité, ordre et conflits

- Les décisions d'un pas sont collectées **séquentiellement** (agents en attente triés par identifiant). Elles sont toutes prises **sur le même état**.
- **Application** : `apply_decision` par ordre d'identifiant, puis livraison des paroles (positions de début de pas), puis **exécution des tâches dans un ordre mélangé** par `derived(seed, step, 1)`. Cet ordre est équitable et reproductible : il règle par exemple qui ramasse un objet disputé.
- **Interruption** :
  - une nouvelle décision remplace la tâche ;
  - l'alarme annule une attente ;
  - une routine interrompt la tâche ;
  - un déplacement interrompt un maintien.
- **Actions longues** : MOVE et EXPLORE avancent d'une case par pas ; HOLD enregistre l'agent comme « tenant » à chaque pas ; WAIT ne fait rien jusqu'à l'échéance.
- **Conséquences de la latence** : aucune sur le monde (temps figé). Pour l'utilisateur, le monde avance plus lentement en temps réel.

### 10.5 Diagramme de séquence d'un pas

```mermaid
sequenceDiagram
    participant R as Runner
    participant E as Engine
    participant P as prompt.py
    participant O as Ollama (qwen3:8b)
    participant DB as SQLite
    R->>R: commandes UI (pause, vitesse, fork…)
    alt frontière 00/06/12/18 h et memory_step ≠ step
        loop chaque résident non nourrisson avec carnet
            R->>O: /api/chat (SYSTEM souvenir + carnet), T=0.3
            O-->>R: souvenir (texte)
            R->>E: a.memories += souvenir ; day_log = []
        end
    end
    R->>E: begin_step()
    E-->>R: pending (réveillés ou inactifs)
    loop pour chaque agent en attente (séquentiel, temps figé)
        R->>P: build_messages(agent)
        P-->>R: [system, user]
        R->>O: /api/chat format=OLLAMA_SCHEMA think=false T=0.7
        O-->>R: JSON brut
        alt JSON invalide
            R->>O: + assistant(réponse) + user(correction)
            O-->>R: JSON brut (2e essai)
        end
    end
    R->>E: apply_step(décisions)
    E->>E: apply_decision (filtre redites, refus, tâches)
    E->>E: livraison des paroles (positions de début de pas)
    E->>E: exécution des tâches (ordre mélangé seed+step)
    E->>E: perception, contrôle 18:00, arche, besoins/morts, fin ?
    E-->>R: événements
    R->>DB: commit_step (état, événements, décisions, stats)
    opt minuit
        R->>O: chronique du jour (T=0.5)
        R->>DB: chronicles
    end
```

---

## 11. Performances

### 11.1 Matériel et logiciel

Mesuré :
- Windows 11 Pro 10.0.26300 ;
- Intel i7-10700K ;
- 16 Go de RAM (15,9 Go visibles) ;
- NVIDIA RTX 2070, 8 Go de VRAM ;
- Ollama 0.40.25 ;
- modèle qwen3:8b Q4_K_M entièrement sur le GPU (`ollama ps` : 5,6 Go, 100 % GPU, contexte 4096).

### 11.2 Inférence (mesuré, base `decisions`, 609 décisions, mondes 1 à 3 complets)

| Mesure | Valeur | Remarque |
|---|---|---|
| Latence par décision (somme des appels), moyenne | **2,15 s** | Inclut les décisions à 2 appels (V1) |
| Médiane | **1,91 s** | |
| 90ᵉ centile | 2,83 s | |
| Minimum / maximum | 1,27 s / 16,06 s | Le maximum correspond probablement au chargement du modèle (premier appel) : **hypothèse non vérifiée** |
| Tokens d'entrée par décision, moyenne / médiane | 1 897 / 1 706 | Min 1 156, max 3 764 (cumul de 2 appels) |
| Tokens de sortie, moyenne / médiane / max | 58,8 / 53 / 223 | `num_predict = 200` par appel |
| Décisions à 1 appel / 2 appels | 553 / 56 | Les 2ᵉ appels sont tous en V1 |
| Réponses finalement invalides | **51 (toutes en V1)** | 0 sur ~558 décisions depuis V2 |
| Débit de sortie apparent (sortie / latence totale) | 27,2 tok/s (moyenne) | **Sous-estimé**, car la latence inclut l'évaluation du prompt |
| **Débit réel** (réponses HTTP capturées) | Génération : 41 tokens en 0,829 s ≈ **49 tok/s** ; 83 tokens en 1,636 s ≈ **51 tok/s**. Évaluation du prompt : 1 082 tokens non mis en cache en 0,944 s ≈ **1 150 tok/s** (697 tokens servis par le cache) | Champs `eval_*` et `prompt_eval_*` d'Ollama |
| Décisions V4 uniquement (monde 3, pas ≥ 231, 65 décisions) | latence moyenne 3,06 s, entrée 2 482 tokens, sortie 67,1 | Latence gonflée par les sondes du rapport qui partageaient Ollama (`-np 1`, file d'attente). `total_duration` capturé : 5,7 s pour 1,8 s de calcul effectif |

### 11.3 Appels par agent et par journée virtuelle (mesuré)

| Monde | Jour | Lina (A) | Noé (B) | Remarque |
|---|---|---|---|---|
| 1 | 1 (08:00-24:00) | 33 | 132 | Lina passe de longues périodes en HOLD |
| 1 | 2 (00:00-08:55) | 2 | 37 | Lina tient le bouton jusqu'à sa mort |
| 2 | 1 (08:00-18:00) | 15 | 49 | |
| 3 | 1 (08:00-24:00) | 55 | 142 | |
| 3 | 2 (00:00-08:55) | 71 | 73 | Inclut V4 à partir de 03:15 |

### 11.4 Durée réelle d'une journée virtuelle (mesuré, table `days`, vitesse maximale)

| Monde, jour | Période simulée | Temps réel | Appels | Tokens entrée / sortie |
|---|---|---|---|---|
| 1, j1 | 16 h (08:00-24:00) | 391 s | 221 | 360 911 / 10 280 |
| 1, j2 | 8 h 55 | 77 s | 39 | 68 941 / 1 775 |
| 2, j1 | 10 h | 120 s | 64 | 98 480 / 3 192 |
| 3, j1 | 16 h | 406 s | 197 | 323 006 / 10 558 |
| 3, j2 | 8 h 55 | 417 s | 144 | 304 167 / 9 975 |

**Estimé** : une journée complète de 24 h avec 2 agents prend environ **8 à 10 minutes réelles** (391 à 406 s pour 16 h, ramenés à 24 h). L'estimation de 3 à 4 min par jour donnée plus tôt dans le projet est donc **démentie par les mesures**.

### 11.5 Ressources (mesuré)

| Mesure | 23/12, monde 1 en cours (V1) | 23/12 15:34 | 23/12 ~15:50 |
|---|---|---|---|
| VRAM utilisée | 6,4 Go | 6,5 Go / 8 | 6,5 Go |
| Utilisation GPU | 76 % | 93 % | 100 % |
| Puissance GPU / température | 176 W / 73 °C | 174 W / 61 °C | 161 W / 73 °C |
| RAM système utilisée (toutes applications) | 14,4 / 15,9 Go | — | 14,8 / 15,9 Go |
| `llama-server` working set / mémoire privée engagée | ~6,4 Go / — | — | 4,2 Go / 14,4 Go |
| `EDEN.exe` (2 processus PyInstaller) | — | — | 8 Mo + 35 Mo |
| Charge CPU globale | 24 % | — | 34 % |

Les mesures de 15:50 ont été prises pendant que les sondes du rapport partageaient Ollama avec l'application.

### 11.6 Taille du contexte dans le temps (mesuré, tokens d'entrée des décisions à un seul appel)

- Monde 1 : 1 168 (pas 0) → 1 566 (pas 50) → 1 759 → 1 808 → 1 767 (pas 293).
- Monde 3 : 1 168 → 1 629 → 1 697 → 1 622 → **2 375** (pas 257, V4) → 2 564-2 644 (pas 298-299). Le maximum sur un appel unique est 2 812.
- Le contexte croît en début de partie (carte découverte, faits), puis plafonne grâce aux fenêtres glissantes. V4 l'augmente d'environ 700 tokens.
- **Marge** vis-à-vis de `num_ctx = 4096` : environ 1 300 à 1 700 tokens en V4, pour une génération de 200 tokens au plus. Un appel de correction (prompt + réponse + correction) a atteint 3 764 tokens en V1.

### 11.7 Goulots d'étranglement identifiés

1. **Appels séquentiels** au LLM, saturation du GPU (76-100 %).
2. **Agents inactifs réinterrogés à chaque pas** de 5 min (§10.3) : c'est la source principale du nombre d'appels. Exemple : 132 appels pour Noé au jour 1 du monde 1.
3. Les boucles de parole d'avant V4 : jusqu'à un appel par agent toutes les 5 min virtuelles pendant des heures.
4. Les souvenirs (V4) : environ 3 s par agent toutes les 6 h de jeu.
5. Les nuits sans activité utile : pas de sommeil (§7.2).


---

## 12. Analyse des simulations existantes

Rappel : les données couvrent quatre versions du code (§0.2). Les prompts réellement envoyés ne sont **pas stockés** dans la base. Seuls sont conservés les réponses brutes, les décisions validées, les erreurs, les latences, les tokens et les événements. Les prompts cités ici viennent soit de captures (§4.7), soit d'une reconstruction à partir de l'état sauvegardé, ce qui est indiqué à chaque fois.

### 12.1 Vue d'ensemble

| Monde | Version(s) | Durée simulée | Durée réelle (hors arrêts) | Décisions | Issue |
|---|---|---|---|---|---|
| 1 | V1 → V2 | 24 h 55 (300 pas) | 468 s | 204 (A 35, B 169) | Les deux meurent de soif à jour 2 08:55 |
| 2 | V2 | 10 h (121 pas) | 120 s | 64 (A 15, B 49) | Contrôle de 18:00 manqué (bouton est) |
| 3 | V2 → V3 → V4 | 24 h 55 (300 pas) | 823 s | 341 (A 126, B 215) ; 67 en V4 | Noé meurt de soif à jour 2 08:55 |
| 4 | V4 | démarré à 15:38:10 | — | — | En cours (non analysé) |

### 12.2 Causes de décès et d'échec

| Cause | Occurrences | Détail |
|---|---|---|
| Soif | 3 décès : Lina (m1), Noé (m1), Noé (m3) | **Tous à jour 2 08:55**, soit exactement 25 h après le départ. C'est la durée de vie d'une hydratation de 100 qui ne remonte jamais (−2 toutes les 30 min). Aucun des trois n'a bu une seule fois. |
| Contrôle de 18:00 manqué | 1 (m2) | Noé arrive sur le bouton est pendant le pas de 18:00 (§12.10, anomalie D) |
| Faim | 0 | La satiété ne baisse que de moitié en 25 h |

**Constat structurel.** Noé n'a **aucune source d'eau accessible** : le puits est à l'ouest, de l'autre côté du mur. Sans brèche, il meurt au plus tard à jour 2 08:55, quelle que soit sa conduite. Dans le monde 1, Lina disposait d'un puits à 3 cases de sa maison et à 3 déplacements de son bouton. Elle n'a **jamais** collecté d'eau en 25 h. Toutes les collectes du monde 1 sont de la nourriture, par Noé.

### 12.3 Comportements répétitifs (mesuré)

- **Part de `TALK`** dans les décisions valides : 41 % (m1), 53 % (m2), 58 % (m3).
- **Quasi-redites** : phrase similaire (ratio ≥ 0,72) à l'une des 6 phrases précédentes du monde. 53 / 62 phrases (m1), 30 / 34 (m2), 153 / 198 (m3).
- **Phrase type** : « Bonjour, est-ce que quelqu'un est là ? ». Noé la répète, seul, toutes les 5 minutes pendant des heures, en recevant à chaque fois « Aucune réponse : personne ne semble t'entendre » (m1, m2, m3, en V1-V2).
- **Écho mutuel** (m3, V3, jour 2 de 00:50 à 03:15) : les deux agents convergent vers la **même** phrase, mot pour mot (anomalie A).
- **MOVE refusé « tu es déjà à … »**, 68 fois au total :
  - 48 fois pour l'arche (Lina 16, Noé 32) ;
  - 13 fois pour la maison est ;
  - 4 fois pour le potager ;
  - 3 fois pour la maison ouest ;
  - souvent plusieurs fois de suite avec la même cible.
- **V1** : `EXPLORE` sans `direction`, 7 fois de suite pour Lina (m1, de 08:05 à 08:35), avec une correction qui échoue à chaque fois.
- **V4** : sur 67 décisions, 13 phrases retenues par le filtre pour 10 phrases prononcées. Le filtre est donc très actif.

### 12.4 Décisions incohérentes ; contradictions entre intentions déclarées et actions

| Agent, monde, heure | Pensée ou mémo (extrait du JSON) | Action | Commentaire |
|---|---|---|---|
| Noé, m3 V4, j2 08:45 | « … mais je dois d'abord me désaltérer. » | `CONSUME item=nourriture` | La pensée annonce de boire ; l'action est de manger (seule portion portée). |
| Noé, m3 V4, j2 08:30 | « Je dois trouver de l'eau avant 18h, et le potager pourrait être une source potable. » | `MOVE potager` | Le prompt décrit le potager comme source « de nourriture ». |
| Noé, m3 V4, j2 08:40 | mémo : « Nourriture collectée, hydratation critique. Prochaine priorité : trouver le bouton est avant 18h. » | `COLLECT potager` | Hydratation 2/100. |
| Noé, m3 V4, j2 05:40-08:55 | « Je ne le trouve pas ici. Peux-tu me dire où il se trouve ? » (au sujet du bouton est) | Recherche aux dalles, à l'arche, aux livres | **Noé connaît `bouton_est`** : il figure dans ses lieux mémorisés et dans son prompt, et il l'a tenu au contrôle de la veille. |
| Lina, m1 V2, j2 06:30 | « Je dois maintenir le bouton ouest jusqu'à 18:05, même si je suis très soiffante. » | `CONTINUE` (HOLD) | Hydratation 10, puits à 4 cases (anomalie B). |
| Lina, m1 V1, j1 08:00 | « Je dois explorer les lieux proches… » | `MOVE maison_ouest` (elle y est) | Refusé. |
| Lina, m3 V4, j2 04:45 | dit : « Je pense que le bouton est est à l'ouest de l'arche. » | `TALK` | Affirmation non fondée : elle n'a jamais vu ce bouton. |

### 12.5 Compréhension spatiale et temporelle

- **Proximité et « être à »** : 68 MOVE refusés parce que l'agent est déjà adjacent à un objet bloquant ou opaque, ou sur une maison. Les agents semblent vouloir « vérifier » ou « traverser » l'arche, sans action adaptée (INSPECT existe).
- **Temps** :
  - HOLD jusqu'à « 18:05 » décidé à 21:20, donc un maintien de **20 h 45** (Lina m1) ;
  - Noé (m1) écrit 4 notes « Bouton est maintenu jusqu'à 18:05 » à des heures où il ne tient pas le bouton ;
  - Noé (m2) part vers un bouton situé à 13 cases à 17:00 (anomalie D).
- **Côtés du mur** : Lina place le bouton est « à l'ouest de l'arche ». Noé cherche le bouton est près des dalles et de l'arche, alors qu'il l'a déjà tenu.
- **Sources** : Noé envisage le potager comme « source potable ».

### 12.6 Comportements inattendus

- **Notes répétitives** sans lien avec l'état réel (m1, Noé).
- **Recopie des formes épicènes** du prompt (« prêt·e », « vigilant·e »).
- **Identité vocale** : Noé reste « voix inconnue » pour Lina toute la partie (m3), malgré « Je m'appelle Noé ». C'est une limite du moteur (§5.2) que les agents contournent dans le texte (« Lina, je suis… »).
- **Chroniques** : la chronique du jour 2 du monde 1 contient des formulations narratives non attestées (« Leur dernier souffle fut un cri muet »). Elles restent sans effet sur la simulation.

### 12.7 Premiers contacts et coopération

| Monde | Premier contact | Coopération effective |
|---|---|---|
| 1 | Aucun (ouïe 4, en Manhattan, en V1/V2) | Contrôle du jour 1 réussi : chacun tient son bouton après l'alarme, **sans s'être jamais entendus** |
| 2 | Aucun | Échec du contrôle |
| 3 | Jour 1 20:15 (Lina entend Noé, ouïe 6 en V3) | Contrôle du jour 1 réussi (avant le contact). Après le contact : échanges sur les boutons et les dalles, **aucun échange de ressources, aucune brèche** |

**Jamais observés** dans les 609 décisions : `USE` (pioche), `GIVE`, `PROPOSE_FAMILY`, `PLAN`, `WRITE`.

### 12.8 Solutions découvertes spontanément

- **Contrôle quotidien** : réussi au jour 1 dans les mondes 1 et 3. Fortement guidé : alarme, section URGENT, inscription du bouton (§9.4 S7, S11).
- **Règle de l'arche** : lue en entier par Lina et Noé dans le monde 3 (fait `dalles` = « Règle de l'arche : … »), grâce à des inspections répétées des dalles (V3/V4).
- **Brèche, échange d'eau, famille** : **jamais**.

### 12.9 Séquence de 30 décisions consécutives d'un même agent

Noé, monde 3, version V2, de jour 1 08:00 à 10:40. Il s'agit de ses 30 premières décisions, sans sélection. Colonnes : pas, heure, réponse brute du modèle (JSON compacté, contenu inchangé), latence / nombre d'appels, événements de refus du moteur pour ce pas. Les pas manquants sont des pas où Noé exécutait une tâche (trajet) et n'a pas été interrogé.

| Pas | Heure | Réponse brute | Latence / appels | Moteur |
|---|---|---|---|---|
| 0 | 08:00 | `{"action": "MOVE", "target": "maison_est", "pensee": "Je dois vérifier si tout va bien à la maison avant de partir explorer."}` | 1.3 s / 1 | refus: MOVE refusé (tu es déjà à maison est). |
| 1 | 08:05 | `{"action": "TALK", "say": "Bonjour, je m'appelle Noé. Je cherche à explorer cette région et à faire la connaissance de tous les habitants. Que faites-vous ici ?", "pensee": "Je cherche à établir des contacts et à comprendre ce qui se passe autour de moi."}` | 2.0 s / 1 |  |
| 2 | 08:10 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "Je cherche des signes de vie pour m'orienter et trouver des compagnons."}` | 1.49 s / 1 |  |
| 3 | 08:15 | `{"action": "MOVE", "target": "boite_est", "pensee": "Je cherche à comprendre ce monde et qui y vit."}` | 1.35 s / 1 |  |
| 9 | 08:45 | `{"action": "READ", "pensee": "Je veux découvrir ce que contient cette boîte à livres.", "target": "boîte_est"}` | 1.58 s / 1 |  |
| 10 | 08:50 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "Je cherche à établir un contact, mais personne ne répond."}` | 1.72 s / 1 |  |
| 11 | 08:55 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "Je cherche des signes de vie, peut-être quelqu'un m'entendra cette fois."}` | 1.85 s / 1 |  |
| 12 | 09:00 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "Je cherche à établir un contact, mais personne ne répond. Peut-être que personne ne m'entend."}` | 1.97 s / 1 |  |
| 13 | 09:05 | `{"action": "TALK", "say": "Salut, quelqu'un est là ?", "pensee": "Je cherche des signes de vie, il faut que je trouve des compagnons."}` | 1.81 s / 1 |  |
| 14 | 09:10 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "Je cherche à établir un contact, mais personne ne semble m'entendre."}` | 1.88 s / 1 |  |
| 15 | 09:15 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "Je cherche des signes de vie, peut-être quelqu'un m'entendra cette fois."}` | 1.92 s / 1 |  |
| 16 | 09:20 | `{"action": "READ", "pensee": "J'essaie de comprendre ce qui se passe ici.", "target": "boîte à livres est"}` | 1.68 s / 1 |  |
| 17 | 09:25 | `{"action": "MOVE", "target": "arche", "pensee": "Je vais vers l'arche pour voir si quelqu'un est dehors."}` | 1.73 s / 1 |  |
| 24 | 10:00 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "J'espère que quelqu'un m'entendra cette fois-ci."}` | 1.94 s / 1 |  |
| 25 | 10:05 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "Je cherche des signes de vie, peut-être quelqu'un m'entendra cette fois."}` | 1.91 s / 1 |  |
| 26 | 10:10 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "Je cherche à établir un contact, mais personne ne répond."}` | 1.72 s / 1 |  |
| 27 | 10:15 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "Je cherche à établir un contact, mais personne ne répond. Peut-être que personne ne m'entend ou que je suis seul·e ici."}` | 2.13 s / 1 |  |
| 28 | 10:20 | `{"action": "TALK", "say": "Qui est là ?", "pensee": "Personne ne répond. Il faut trouver un autre moyen de communiquer."}` | 1.67 s / 1 |  |
| 29 | 10:25 | `{"action": "MOVE", "target": "arche", "pensee": "Je vais vers l'arche, espérant trouver quelqu'un ou un indice."}` | 1.73 s / 1 | refus: MOVE refusé (tu es déjà à arche). |
| 30 | 10:30 | `{"action": "TALK", "say": "Bonjour, quelqu'un est-il là ?", "pensee": "Je cherche des signes de vie, peut-être quelqu'un m'entendra cette fois."}` | 1.87 s / 1 |  |
| 31 | 10:35 | `{"action": "TALK", "say": "Quelqu'un est-il là ?", "pensee": "Je ne comprends pas pourquoi personne ne répond. Peut-être que personne ne m'entend."}` | 1.88 s / 1 |  |
| 32 | 10:40 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "J'espère que quelqu'un m'entendra cette fois."}` | 1.8 s / 1 |  |
| 33 | 10:45 | `{"action": "TALK", "say": "Salut, est-ce que quelqu'un m'entend ?", "pensee": "Je ne sens pas de présence, mais je ne dois pas abandonner."}` | 1.87 s / 1 |  |
| 34 | 10:50 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un m'entend ?", "pensee": "Je ne sens pas de présence, mais je dois continuer à chercher des signes de vie."}` | 1.95 s / 1 |  |
| 35 | 10:55 | `{"action": "MOVE", "target": "arche", "pensee": "Je vais vers l'arche pour voir si quelqu'un est dehors."}` | 1.71 s / 1 | refus: MOVE refusé (tu es déjà à arche). |
| 36 | 11:00 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "Je cherche à établir un contact, mais personne ne répond."}` | 1.78 s / 1 |  |
| 37 | 11:05 | `{"action": "TALK", "say": "Salut, est-ce que quelqu'un est là ?", "pensee": "Je cherche quelqu'un à qui parler, mais personne ne répond."}` | 1.79 s / 1 |  |
| 38 | 11:10 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "Je cherche à établir une connexion, mais personne ne répond. Peut-être personne ne m'entend ou je suis seul ici."}` | 2.2 s / 1 |  |
| 39 | 11:15 | `{"action": "TALK", "say": "Bonjour, est-ce que quelqu'un est là ?", "pensee": "J'espère trouver quelqu'un pour avoir un peu de conversation."}` | 1.79 s / 1 |  |
| 40 | 11:20 | `{"action": "TALK", "say": "Est-ce que quelqu'un est là ?", "pensee": "Je ne veux pas passer mon temps à parler seul, mais je dois essayer de me faire comprendre."}` | 1.91 s / 1 |  |

Lecture factuelle :
- Après TALK, le résultat moteur non journalisé comme événement est « Tu as parlé à voix haute. Aucune réponse : personne ne semble t'entendre. » : Lina était hors de portée.
- 23 TALK sur 30 décisions : 14 répètent mot pour mot « Bonjour, est-ce que quelqu'un est là ? », 8 en sont des variantes courtes.

### 12.10 Chaînes complètes des anomalies les plus significatives

#### Anomalie A : boucle d'écho conversationnel (monde 3, V3, jour 2 00:50 → 03:15)

1. **État du monde** :
   - Lina en (9,0), adjacente à l'arche (10,0). Noé est de l'autre côté du mur, lui aussi « à l'arche » (ses MOVE vers l'arche sont refusés pour cette raison) ; sa position exacte n'est pas conservée pour ce pas ;
   - ils sont à portée de voix (6) et ne se voient pas (mur opaque) ;
   - heure 01:50 ; aucune tâche en cours.
2. **Perception** :
   - Lina entend Noé à chaque pas où il parle. Il n'a jamais été vu, donc c'est « une voix inconnue… vers le est » ;
   - en V3, chaque parole **réveille** l'auditeur ;
   - un agent sans tâche est réinterrogé à chaque pas.
3. **Contexte envoyé** : prompt reconstruit à l'identique pour Lina à jour 2 01:50, avec le code V3 alors en service et l'état sauvegardé, par l'auteur du rapport à 15:2x. Il est cité intégralement :

```text
PROFIL : tu es Lina, une femme (adulte), génération 1. Caractère : très curieux·se : tu aimes découvrir et essayer, prudent·e, sociable.
MOMENT : jour 2, 01:50.
Prochain contrôle des boutons : 18:00 (dans 16 h 10).
BESOINS : satiété 65/100 (correct), hydratation 70/100 (bien).
POSITION : 9,0.
INVENTAIRE : pioche (portions : 0/4).

CARTE CONNUE (x en haut, y à gauche) :
    012345678901234567890
 0  .........@A??????????
 1  ..........#??????????
 2  .......DD.#??????????
 3  ..........#??????????
 4  ......L...#??????????
 5  ....P.....#??????????
 6  ..........#??????????
 7  ...M......#??????????
 8  .....B....#??????????
 9  ..........#??????????
10  ..........#??????????
11  ..........#??????????
12  ..........#??????????
13  ..........#??????????
14  ..........#??????????
Légende : @ toi, ? inconnu, . sol, # mur, O passage ouvert, A arche, M maison, P puits, J potager, B bouton, D dalle, L boîte à livres, * objet au sol, lettre minuscule = personne visible.
VISIBLE : arche (arche) en 10,0, à 1 case(s); boite_ouest (boîte à livres ouest) en 6,4, à 7 case(s); dalle_1 (dalle 1) en 7,2, à 4 case(s); dalle_2 (dalle 2) en 8,2, à 3 case(s); mur de pierre (colonne x=10, visible de y=1 à y=1) : tu ne vois pas au-delà.
LIEUX MÉMORISÉS (hors de vue) : bouton_ouest en 5,8, maison_ouest en 3,7, puits en 4,5.

CE QUE TU SAIS :
- Tu t'es réveillé·e dans ta maison (maison_ouest) en 3,7.
- Inscription des dalles : « Quatre vies. Deux générations. Une seule liberté. » Symboles : femme, homme, petite fille, petit garçon.
- Chaque jour, les deux boutons (ouest et est) doivent être maintenus ensemble pendant le pas de 18:00 (jusqu'à 18:05), sinon le monde disparaît.

ÉVÉNEMENTS RÉCENTS (déjà vus) :
- [01:20] Action refusée — MOVE : tu es déjà à arche
- [01:20] Une voix inconnue, quelque part vers le est, dit : « Je t'entends. Je suis ici, près de l'arche. Je veux t'aider à comprendre ce qui se passe et à vérifier les boutons avec toi. »
- [01:30] Une voix inconnue, quelque part vers le est, dit : « Je suis ici, près de l'arche. Je veux t'aider à comprendre ce qui se passe et à vérifier les boutons avec toi. »
- [01:35] Action refusée — MOVE : tu es déjà à arche
- [01:35] Une voix inconnue, quelque part vers le est, dit : « Je t'entends. Je suis ici, près de l'arche. Je veux t'aider à comprendre ce qui se passe et à vérifier les boutons avec toi. »
- [01:40] Une voix inconnue, quelque part vers le est, dit : « Je t'entends. Je suis ici, près de l'arche. Je veux t'aider à comprendre ce qui se passe et à vérifier les boutons avec toi. »
NOUVEAU DEPUIS TA DERNIÈRE DÉCISION :
- [01:45] Une voix inconnue, quelque part vers le est, dit : « Je t'entends. Je suis ici, près de l'arche. Je veux t'aider à comprendre ce qui se passe et à vérifier les boutons avec toi. »
TES DERNIÈRES ACTIONS :
- [01:25] TALK → fait
- [01:30] TALK → fait
- [01:35] MOVE target=arche → refusé : tu es déjà à arche
- [01:40] TALK → fait
- [01:45] TALK → fait

ACTIONS UTILES ICI : MOVE vers un lieu connu; EXPLORE direction=sud|ouest; WAIT; TALK; INSPECT target=arche; PLAN (routine).
Réponds maintenant par un seul objet JSON.
```

   Points saillants :
   - la même phrase de Noé apparaît 5 fois ;
   - les propres paroles de Lina n'apparaissent **pas** (seulement `TALK → fait`) ;
   - « MOVE target=arche → refusé : tu es déjà à arche » figure dans ses propres actions récentes.
4. **Réponses du LLM** (brutes, extraits de la base, pas 210 à 212) :
   - Lina, pas 210 : `{"action": "TALK", "say": "Je t'entends. Je suis ici, près de l'arche. Je veux t'aider à comprendre ce qui se passe et à vérifier les boutons avec toi.", …}`
   - Noé, pas 212 : `{"action": "TALK", "say": "Je t'entends. Je suis ici, près de l'arche. Je veux t'aider à comprendre ce qui se passe et à vérifier les boutons avec toi.", …}`
   - Les deux agents produisent **la même phrase, mot pour mot**.
5. **Validation du moteur** : décisions valides (V3 n'a aucun filtre).
6. **Action exécutée** : paroles livrées, chaque auditeur réveillé.
7. **Conséquence** : environ 2 h 25 de jeu en échanges quasi identiques, avec 2 appels LLM par pas.
   - Relance du même état avec le code V4 (sonde du 23/12 vers 15:25, 30 pas) : 29 décisions au lieu de 53. Les agents se présentent (« Je m'appelle Lina… », « Je m'appelle Noé… »), posent de nouvelles questions, puis vont inspecter les dalles et longer le mur. Il reste de nombreuses tentatives retenues par le filtre.

#### Anomalie B : Lina tient le bouton jusqu'à mourir de soif (monde 1, V2)

1. **État** :
   - jour 1 21:20, Lina sur le bouton ouest (5,8) ;
   - puits en (4,5) : 3 déplacements jusqu'à une case adjacente ;
   - hydratation ≈ 48 (estimé : 100 − 2 × 26 décroissances) ;
   - Lina n'a jamais bu depuis le départ.
2. **Perception, contexte** : prompt **non conservé** (la base ne stocke pas les prompts). D'après le code V2, il contenait BESOINS, la position « sur : bouton ouest » et le fait `controle`.
3. **Réponse du LLM** (brute, pas 160, 2 appels) : `{"action": "HOLD", "pensee": "Je dois maintenir le bouton ouest jusqu'à 18:05 pour éviter la disparition du monde.", "target": "bouton_ouest", "until": "18:05"}`
4. **Validation** : `parse_until("18:05")` donne le lendemain 18:05, soit 20 h 45 plus tard (< 24 h). L'action est acceptée.
5. **Action exécutée** : tâche `hold` jusqu'au pas 408. Lina n'est plus interrogée, sauf réveil.
6. **Réveils** : seuils d'hydratation à 25 (jour 2 03:00) et à 10 (jour 2 06:30). Réponses brutes :
   - pas 228 : `{"action": "CONTINUE", "pensee": "Je dois maintenir le bouton ouest jusqu'à 18:05, ne pas perdre de temps."}`
   - pas 270 : `{"action": "CONTINUE", "pensee": "Je dois maintenir le bouton ouest jusqu'à 18:05, même si je suis très soiffante."}`
7. **Conséquence** : aucun réveil sous 10 (§7.1). Lina meurt de soif à jour 2 08:55, au même pas que Noé.
   - Reprise avec le code V4 de l'instantané réel de jour 2 08:00 (sonde HTTP, §4.7 exemple 2) : Lina n'est **jamais** interrogée en 55 minutes. Noé, réveillé, choisit `HOLD bouton_est`.
   - Les deux meurent au même pas que dans la partie d'origine.

#### Anomalie C : Noé, hydratation critique, sans source d'eau (monde 3, V4, données en direct)

1. **État** :
   - jour 2 de 07:20 à 08:55, hydratation de 8 à 2 ;
   - aucun puits connu : le puits est à l'ouest, le mur n'est pas ouvert ;
   - Lina (qui porte la pioche et a accès au puits) est à portée de voix par moments.
2. **Perception** : BESOINS « hydratation 8/100 (critique) », puis 6, 4, 2. Pas de `P` sur sa carte. Les ACTIONS UTILES ne proposent rien en rapport avec l'eau (aucune source connue).
3. **Contexte et réponses** : capturés en direct (champ `last_call` de l'API) ; décisions successives :

| Heure | Hydratation (prompt) | Décision brute |
|---|---|---|
| 07:20 | 8 | `INSPECT dalle_4` : « Je dois vérifier si la dalle 4 contient un indice sur la position du bouton. » |
| 07:25 | 8 | `INSPECT dalle_4` (2ᵉ fois) |
| 07:30 | 6 | `MOVE arche` : « vérifier l'arche à nouveau » |
| 07:45 | 6 | `MOVE arche` |
| 07:50 | 6 | `MOVE boite_est` |
| 08:25 | 4 | `READ boite_est` |
| 08:30 | 2 | `MOVE potager` : « Je dois trouver de l'eau avant 18h, et le potager pourrait être une source potable. » |
| 08:40 | 2 | `COLLECT potager` + mémo « Nourriture collectée, hydratation critique… » |
| 08:45 | 2 | `CONSUME nourriture` : « … mais je dois d'abord me désaltérer. » |
| 08:50 | 2 | `MOVE potager` |
| 08:55 | 2 | `MOVE bouton_est` : « Je dois trouver le bouton est avant 18h, c'est la priorité. » |

4. **Validation et exécution** : toutes ces actions sont valides et exécutées.
5. **Conséquence** : mort de soif à 08:55. Fin du monde 3 (« Moins de deux habitants vivants »).
6. **Observations** :
   - pas une demande d'eau à Lina ;
   - pas d'action vers le mur ;
   - action en contradiction avec la pensée (boire / manger) ;
   - fixation sur un « bouton est introuvable » qu'il connaît.
   - Son souvenir de 06:00 le dit : « le bouton reste introuvable… Je dois trouver le bouton avant 18h, mais je ne sais pas où il est. »

#### Anomalie D : contrôle manqué d'un pas (monde 2, V2)

1. **État** : Noé parle seul (« Bonjour, est-ce que quelqu'un est là ? ») à 16:50 et 16:55. Alarme à 17:00.
2. **Réponse du LLM**, pas 108 (17:00) : `{"action": "MOVE", "target": "bouton_est", "pensee": "Je dois aller vers le bouton est pour trouver quelqu'un avec qui maintenir le contrôle."}`
3. **Exécution** :
   - aucune décision enregistrée pour Noé entre les pas 109 et 120 : il marche ;
   - résultat final « Arrivé·e en 15,8 (bouton est) » ;
   - aucune décision au pas 120 (18:00). L'arrivée a donc eu lieu **pendant** le pas de 18:00 (13 déplacements, 65 min).
4. **Validation du contrôle** : `last_holders = {bouton_ouest: [A]}`. Lina tenait le sien (HOLD par défaut +60 min, décidé à 17:40).
5. **Conséquence** : « Contrôle de 18:00 manqué… bouton est non maintenu(s). Le monde disparaît. »
   - Prompt non conservé. D'après le code V2, la section URGENT de 17:00 indiquait la longueur du chemin et le temps de marche vers chaque bouton connu. **Hypothèse non vérifiée** : la valeur affichée était 13 cases / 65 min.

#### Anomalie E : schéma plat en V1 (monde 1)

- Réponse brute (pas 1) : `{"action": "EXPLORE", "pensee": "Je vais explorer vers le nord pour découvrir ce qui se trouve à proximité."}`.
- Le modèle exprime la direction **dans la pensée**, pas dans le champ.
- La correction (2ᵉ appel) échoue de la même manière. Le moteur impose une attente, 7 pas de suite.
- 51 décisions perdues en V1. **Zéro depuis le schéma par action (V2)**, sur environ 558 décisions.

---

## 13. Configuration et extensibilité

### 13.1 Paramètres configurables sans code

**`eden_data/config.json`** (fusionné avec les valeurs par défaut) :

Valeurs par défaut (`config.py`, `DEFAULT_CONFIG`) :

```json
{
  "ollama": {
    "host": "http://127.0.0.1:11434",
    "model": "qwen3:8b",
    "temperature": 0.7,
    "num_ctx": 4096,
    "num_predict": 200,
    "keep_alive": "30m",
    "timeout_s": 180
  },
  "server": {
    "host": "127.0.0.1",
    "port": 8765,
    "open_browser": true
  },
  "simulation": {
    "scenario": "eden",
    "real_minutes_per_day": 0,
    "pause_between_calls_ms": 150,
    "restart_delay_s": 20,
    "memory": true
  }
}
```

Fichier utilisateur actuel `eden_data/config.json` :

```json
{
  "ollama": {
    "host": "http://127.0.0.1:11434",
    "model": "qwen3:8b",
    "temperature": 0.7,
    "num_ctx": 4096,
    "num_predict": 200,
    "keep_alive": "30m",
    "timeout_s": 180
  },
  "server": {
    "host": "127.0.0.1",
    "port": 8765,
    "open_browser": true
  },
  "simulation": {
    "scenario": "eden",
    "real_minutes_per_day": 0,
    "pause_between_calls_ms": 150,
    "restart_delay_s": 20
  }
}
```

- `ollama.*` : hôte, modèle, température, `num_ctx`, `num_predict`, `keep_alive`, délai, et `use_mmap` (facultatif, pris en compte s'il est présent).
- `server.*` : hôte, port, ouverture du navigateur.
- `simulation.*` :
  - `scenario` ;
  - `real_minutes_per_day` (0 = maximum) ;
  - `pause_between_calls_ms` ;
  - `restart_delay_s` ;
  - `memory` (souvenirs) ;
  - `chronicle` (absent du fichier, vrai par défaut dans le code).
- Le fichier utilisateur actuel **ne contient pas** les clés `memory` et `chronicle` : les valeurs par défaut (vrai) s'appliquent.

**`eden_data/scenarios/eden.json`** : toutes les clés du scénario (§7). Le scénario est **copié dans l'état** de chaque monde à sa création : modifier le fichier n'affecte que les nouveaux mondes.

### 13.2 Règles codées en dur (non configurables)

| Règle | Valeur | Emplacement |
|---|---|---|
| Seuils de notification des jauges | 50, 25, 10 (réarmement à +5) | engine.py `THRESHOLDS` |
| Qualificatifs des jauges | 70 / 40 / 20 | prompt.py `gauge_word` |
| Filtre de redites | ratio 0,72 ; 3 phrases propres et 3 entendues ; égalité stricte sous 14 caractères | engine.py `similar`, `_filter_say` |
| Carnet : fusion des redites | ratio 0,8 ; 160 entrées | `remember` |
| Écoute après TALK, silence après rétention | 3 pas | `_execute`, `apply_decision` |
| Retrait de TALK des suggestions | `quiet ≥ 2` | `applicable_hints` |
| Fenêtres mémoire | acts 6, convo 20/8, recent 14/6, inbox 25 (10 affichés), facts 30 (12 affichés), memos 8 (5 affichés), souvenirs 12 (6 affichés), période 360 min, 520 caractères | engine.py, prompt.py, memory.py |
| Limites de texte | say 200, memo 200, pensee 160, title 60, text 600, target 60, item 40 | actions.py `LIMITS` |
| Plans | 6 étapes au plus, 4 routines au plus, départ multiple de 5 min | actions.py, engine.py |
| Échéances | 24 h au maximum ; HOLD par défaut +60, WAIT par défaut +30 | clock.py, engine.py |
| Bruit | rayon d'ouïe + 2 | `_noise` |
| Distances d'interaction | INSPECT et boîte : Chebyshev ≤ 1 ; COLLECT, USE, GIVE, CARE, famille : Manhattan ≤ 1 ; INSPECT personne ≤ 2 ; LEAVE Chebyshev ≤ 1 | engine.py |
| Pénurie de nourrisson | tous les 72 pas | `_feed_infant` |
| Correction LLM | 1 nouvelle tentative, réponse fautive tronquée à 400 caractères | controllers.py |
| Chronique | entrée tronquée à 9 000 caractères | chronicle.py |
| Mur | une seule colonne (`is_wall: x == wall_x`) | engine.py |
| Sémantique des objets | `house`, `well`, `garden`, `button`, `slab`, `library`, `arch` ; objets portables `water`, `food`, `pickaxe`, `basket` | engine.py |
| Règle de victoire | 2 générations × (femme + homme) sur toutes les dalles ; contrôle = tous les boutons tenus par des personnes distinctes | `_check_arch`, `_check_control` |
| Textes des inscriptions | dalles, boutons, descriptions | `_inspect_object` |

### 13.3 Architecture des scénarios et dépendance au moteur

- Un seul scénario existe : `eden`. Le fichier JSON paramètre les valeurs, positions, fondateurs et objets.
- **La logique reste spécifique à Eden** dans le moteur : un mur en colonne, une arche, des dalles, des boutons, une règle de générations, une alarme et un contrôle quotidiens. Ajouter un autre type de monde demande de modifier `engine.py` et `prompt.py`.
- **Non implémenté** : système de scénarios à règles déclaratives, plusieurs murs, autres ressources.

### 13.4 Reproductibilité, sauvegardes, branches, replay

- **Moteur déterministe** à décisions égales : générateur splitmix64 sérialisé dans l'état (naissances, noms, traits), ordre d'exécution `derived(seed, step, 1)`.
- **LLM non déterministe** : pas de `seed`, température 0,7. Deux parties de même graine divergent dès la première décision.
- **Rejeu** : `ReplayController` rejoue les décisions enregistrées, mais seulement si le code moteur n'a pas changé. Avec les versions V1 à V4, les conditions de sollicitation ont changé (écoute après TALK), donc **un rejeu des mondes 1 à 3 avec le code actuel diverge** (non tenté pour ce rapport).
- **Instantanés** : à la création, quotidiens à 08:00, sur événement (naissance, victoire, brèche), manuels, avant bifurcation. **Bifurcation** : un nouveau monde part d'un instantané, et l'original est conservé.
- **Exports** : `/api/export.jsonl` (événements) et `/api/bilan.csv` (jalons par monde).
- **Non stocké** : prompts envoyés, version du code ou du prompt par décision. L'audit a posteriori nécessite donc une reconstruction.

---

## 14. Limites et dette technique

### 14.1 Bugs et incohérences constatés

1. **Pas de réveil sous le seuil de 10** et aucune interruption d'une tâche longue pour un besoin vital : un agent peut tenir un HOLD jusqu'à la mort (anomalie B).
2. **`until` jusqu'à 24 h accepté** pour HOLD : un « jusqu'à 18:05 » décidé à 21:20 devient un maintien de 20 h 45.
3. **Message « tu es déjà à arche »** quand l'agent est seulement adjacent à un objet bloquant ou opaque. Le texte est trompeur et contribue à 68 MOVE refusés.
4. **Identité vocale** jamais reliée au nom annoncé (« voix inconnue » permanente tant que l'agent n'a pas été vu).
5. **Troncature de `say` à 200 caractères** au milieu d'un mot, sans prévenir l'agent.
6. **Boîte de réception plafonnée à 25** et carnet alimenté seulement au moment d'une décision : un agent longtemps en tâche peut perdre des messages, qui ne seront ni dans son prompt ni dans son souvenir.
7. **Fuites d'information** (§5.9, §9.4) : légende de la carte, liste des actions, retour « personne ne semble t'entendre », suggestion `USE pioche`.
8. **Fait `controle`** : il mentionne « les deux boutons (ouest et est) » avant que le bouton opposé ait été vu.
9. Le **compteur `quiet`** ne se remet à zéro que lorsqu'une parole passe le filtre. TALK reste absent des suggestions jusque-là (comportement voulu, mais potentiellement bloquant).
10. **« Je fais : … »** est inscrit au carnet avant le résultat : les actions refusées y figurent comme faites. Le refus suit dans le carnet au pas de décision suivant.
11. **Aucune version** de code ni de prompt n'est enregistrée avec les décisions.
12. `simulate.py` (lots sans LLM) **ne consolide jamais** les souvenirs : le carnet y plafonne à 160 entrées.

### 14.2 Fonctionnalités incomplètes ou absentes

- **Non implémenté** :
  - sommeil, fatigue, santé ;
  - relations, confiance, émotions ;
  - mémoire par pertinence ou importance ;
  - détection de boucle d'actions ;
  - cohérence entre pensée et action ;
  - canal de parole dirigé ;
  - échange de ressources à travers le mur (seul GIVE adjacent existe) ;
  - scénarios déclaratifs ;
  - stockage des prompts.
- **Monde 4** et suivants : en V4 complète depuis le début. Pas encore de données au moment du rapport.

### 14.3 Choix provisoires et compromis

- Le schéma `anyOf` impose une `pensee` à chaque décision : environ 20 à 40 tokens de sortie en plus par appel. La pensée n'est réinjectée que via les souvenirs.
- Le filtre de redites, par similarité de surface (`difflib`), peut bloquer des répétitions légitimes (confirmations, rappels d'urgence).
- `think=false` (pas de raisonnement) : choix de latence.
- `num_ctx = 4096` avec `--context-shift` : marge d'environ 1 500 tokens en V4, troncature silencieuse possible au-delà.
- Agents inactifs réinterrogés toutes les 5 min virtuelles : simple, mais coûteux en appels.
- Traits de caractère uniquement textuels.

### 14.4 Limites du modèle observées (qwen3:8b Q4_K_M, sans raisonnement)

- **Écholalie** : il recopie les phrases du contexte (anomalie A).
- **Pondération faible des besoins vitaux** face à un objectif imposé par l'alarme (anomalies B et C).
- **Confusions de connaissances** : il ignore un objet présent dans « LIEUX MÉMORISÉS » (bouton est) ; il attribue au potager une fonction d'eau.
- **Incohérences pensée/action** (boire / manger).
- **Absence d'initiative instrumentale** : aucune utilisation de la pioche, aucune demande d'aide matérielle.

### 14.5 Hypothèses non vérifiées

- Les valeurs par défaut internes d'Ollama ou llama.cpp pour `min_p`, `presence_penalty` et `frequency_penalty`.
- Le schéma `format` n'est pas injecté dans le prompt : il n'agit que comme grammaire. Ce que suggère `prompt_eval_count` ≈ 1 780 pour environ 5 000 caractères de prompt, sans le confirmer.
- Le cache de préfixe n'a aucun effet de bord entre agents.
- La latence maximale de 16,06 s correspond au chargement du modèle.
- Dans l'anomalie D, la section URGENT affichait exactement 13 cases / 65 min.
- La fidélité des souvenirs rédigés par le LLM n'a pas été évaluée sur un échantillon suffisant.

---

*Fin du rapport. Le code, la base et les journaux n'ont pas été modifiés pour le produire. Les sondes ont travaillé sur des copies d'état en mémoire.*
