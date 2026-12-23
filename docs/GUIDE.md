# EDEN — guide d'utilisation

Simulation locale : deux habitants pilotés par un modèle Ollama doivent survivre de part et d'autre d'un mur, se rencontrer et, peut-être, fonder une famille. Vous observez. Aucun compte, aucune clé API, aucun service payant.

**Un dossier par monde.** Au lancement, EDEN demande quel monde charger, ou propose d'en créer un. Chaque monde a sa carte, ses règles, ses réglages et ses parties dans `eden_data\mondes\<nom>\`. Voir [MONDES.md](MONDES.md). Deux modèles servent de point de départ :

- **`pierres`** (par défaut depuis la V5) : plus de contrôle à 18 h. Le puits (ouest) et le potager (est) ne sont ouverts que si leur plaque est chargée ; une pierre repose sur chacune. L'arche, au nord dans le mur, est une grille qui se lève quand ses deux plaques (une par côté) sont chargées. Une plaque se charge avec une pierre ou en se tenant dessus. Déplacer sa pierre vers l'arche ferme sa ressource. Noé n'a pas d'eau de son côté : pour boire, il doit comprendre le mécanisme (ou qu'on casse le mur à la pioche). Rien de tout cela n'est expliqué aux habitants.
- **`eden`** : le scénario de référence V4 (rendez-vous des boutons à 18 h, quatre dalles et sortie par l'arche). Le code de la V4 est conservé dans le dépôt sous l'étiquette git `v4` (témoin de l'audit).

Un monde vit une suite de **parties** : quand une partie s'achève, la suivante démarre dans le même monde.

## Lancer

**Double-cliquez sur `EDEN.exe`.**

- Une fenêtre console s'ouvre (le journal du monde), puis l'interface s'ouvre dans le navigateur : <http://127.0.0.1:8765>.
- **Le monde vit tant que la fenêtre est ouverte.** Fermez-la pour l'arrêter.
- **Au prochain lancement, il reprend au pas exact où il s'était arrêté** : l'état est sauvegardé à chaque pas de 5 minutes virtuelles.
- **Jamais de fin** : si la partie s'achève (moins de deux habitants vivants, ou rendez-vous de 18 h manqué dans le modèle `eden`), elle est archivée et une nouvelle partie démarre 20 s plus tard dans le même monde.
- Relancer l'exe alors qu'il tourne déjà rouvre simplement l'interface.

Ollama doit être installé. EDEN essaie de le démarrer s'il ne répond pas et télécharge le modèle s'il manque. Si Ollama tombe en cours de route, la partie est **gelée** (aucune décision n'est inventée) et reprend dès qu'il revient.

### Démo sans IA

`EDEN.exe --demo` (port 8766, base séparée `eden_demo.db`) : les habitants sont pilotés par un **contrôleur de test qui connaît la solution**. Cela sert à voir une partie complète et gagnante en quelques minutes, et à vérifier le moteur. Ce n'est pas une expérience.

## Interface

- **Bandeau** : monde, jour et heure, prochain contrôle, état des boutons, état de la simulation et modèle utilisé.
- **Carte** : le monde vu de dessus, en pixel art généré par le code, redessiné tout seul (menu « Actualisation » : 0,5 s, 1 s par défaut, 2 s ou 10 s). Les coordonnées (lettres en bas, numéros à gauche) sont celles qu'utilisent les habitants. Le menu permet de voir **ce que perçoit un habitant** (zones inconnues dans le noir, zones mémorisées voilées) ; un clic sur un habitant de la carte bascule sur sa perception. La case « Pensées » affiche ou masque les bulles de pensée. L'état propre au monde (plaques, ressources, grille…) est affiché à droite, sous les jalons.
- **Habitants** : jauges, âge, activité, inventaire, alertes, « réfléchit… » pendant que le modèle décide, et 💭 la dernière **pensée** du personnage.
- **Pensées** : chaque décision contient une phrase intérieure (`pensee`) que personne d'autre dans le monde n'entend. Elles apparaissent dans le journal (type « pensee »). C'est ce que le personnage *dit* penser, pas le raisonnement interne du modèle.
- **Chronique** (onglet par défaut) : à minuit et à la fin de chaque monde, un **chroniqueur hors jeu** (le même modèle) relit le journal de la journée et en écrit un résumé de 5 à 8 phrases. Le bouton « Résumer la journée en cours » en demande un immédiatement. Le chroniqueur n'agit pas sur le monde et rien n'est renvoyé aux habitants. Pour le désactiver : `"chronicle": false` dans la section `simulation` de `config.json`.
- **Mémoire des habitants** : chacun tient un carnet de ce qu'il a lui-même vu, fait, dit, entendu et pensé. Toutes les 6 h de jeu (minuit, 6 h, midi, 18 h), le modèle condense ce carnet en un **souvenir** de 2 à 4 phrases à la première personne. Les 6 derniers souvenirs sont rappelés dans chaque prompt (« TES SOUVENIRS ») et visibles dans l'onglet Habitant. Coût : environ 3 à 7 s par habitant toutes les 6 h. Pour la désactiver : `"memory": false` dans la section `simulation` de `config.json`.
- **Conversation** : chaque habitant voit ce qu'il a dit et entendu récemment (« CONVERSATION RÉCENTE »), les redites étant regroupées, et « aucune réponse entendue depuis HH:MM » quand personne n'a répondu. Toute parole est prononcée et livrée à qui est à portée ; seul le **réveil** est filtré : une redite de la même voix ne réveille pas, et une même voix ne réveille un auditeur qu'une fois par 15 min. Une quantité, une heure ou une négation différente rend deux phrases distinctes. Une voix jamais vue reçoit un alias stable (« voix 1 »), jamais son vrai nom. Après trois redites sans réponse, l'habitant en est informé et TALK sort de ses suggestions pendant 1 h. Parler pendant une tâche (maintien, trajet) ne l'annule pas.
- **Journal** : filtrable par habitant et par type d'événement.
- **Onglets** :
  - Habitant : traits, famille, connaissances, notes, routines, carte mentale, **prompt exact envoyé au modèle et réponse brute**, dernières décisions.
  - Généalogie.
  - Statistiques : appels, latence, tokens, erreurs, temps réel par jour simulé.
  - Parties et branches : historique des parties du monde chargé, export, instantanés et **bifurcation** (la partie d'origine est conservée telle quelle).
  - Règles : le rappel des règles du jeu.
- **Commandes** : pause et reprise, +5 min, +1 h, rythme (de « maximum » à « 1 jour = 3 h »), sauvegarde manuelle, export JSONL, bilan CSV.

## Où changer les paramètres

Tout se trouve dans `eden_data\`, à côté de l'exe. Ce dossier est créé au premier lancement.

| Fichier | Contenu |
|---|---|
| `config.json` | réglages communs : modèle Ollama (`qwen3:8b` par défaut), température, contexte, port, rythme (`real_minutes_per_day`, 0 = maximum), pause entre deux appels, dernier monde lancé |
| `mondes\<nom>\monde.jsonc` | le monde, à modifier à la main (JSON avec commentaires, clés en français) : carte dessinée et sa légende, mécanismes, habitants, temps, corps, sens, règles. Les changements s'appliquent **à la prochaine partie**. Détails dans [MONDES.md](MONDES.md). Le monde « eden » garde l'ancien `monde.json`. |
| `mondes\<nom>\reglages.json` | réglages propres à ce monde, qui priment sur `config.json` (modèle, rythme, port…) |
| `mondes\<nom>\eden.db` | la base SQLite du monde : parties, état courant, instantanés, événements, décisions avec leur prompt, statistiques |
| `mondes\<nom>\eden.log` | le journal console du monde |

Pour un PC plus léger, mettez `"model": "qwen3:4b"` (environ 2,5 Go de VRAM au lieu de 5,6, deux fois plus rapide mais des habitants plus passifs) ou choisissez un rythme « éco » dans l'interface.

## Économiser le PC (RAM, chaleur, bruit)

Mesures du 23/12/2026 (RTX 2070, qwen3:8b, Ollama 0.40.25, prompts réels du monde « pierres »).

- **Cache de prompts d'Ollama (le plus efficace).** Le serveur d'Ollama (`llama-server`) garde par défaut jusqu'à 8 Go d'anciens prompts en RAM (18 prompts, 8,1 Go mesurés). EDEN n'en tire presque rien. On le limite par une variable d'environnement Windows lue au démarrage d'Ollama :
  `[Environment]::SetEnvironmentVariable('LLAMA_ARG_CACHE_RAM', '2048', 'User')`, puis quitter et relancer Ollama.
  Mesuré : mémoire réservée par le serveur **14,8 Go → 6,6 Go**, vitesse inchangée (1,23 s → 1,23 s par décision). Le journal d'Ollama (`%LOCALAPPDATA%\Ollama\server.log`) affiche alors `limits: 2048.000 MiB`. Pour revenir au défaut : supprimer la variable (`… 'LLAMA_ARG_CACHE_RAM', $null, 'User'`) et relancer Ollama.
- **Puissance de la carte graphique.** Dans un PowerShell **administrateur** : `nvidia-smi -pl 140` (limite de 175 W à 140 W ; minimum 125 W). Moins de chaleur et de bruit, un peu moins de vitesse. Annulé au redémarrage du PC, ou par `nvidia-smi -pl 175`.
- **Rythme.** Le menu « Rythme » de l'interface (par exemple « 1 jour = 1 h (éco) ») espace les décisions ; `simulation.pause_between_calls_ms` (150 par défaut) ajoute une pause après chaque appel. Les deux ralentissent la simulation sans changer le comportement des habitants.
- **À ne pas toucher :** `num_ctx` (4096). Le baisser couperait les prompts des habitants.

## Version 5 : corrections issues de l'audit (`Audit_EDEN.md`)

- **Temps disponible** : chaque prompt donne, pour la faim et la soif, l'heure projetée du zéro sans apport (« sans boire, zéro vers jour 2 09:00 (dans 25 h 00) ») ; les messages de seuil aussi. Un habitant engagé dans une tâche longue est réveillé **une fois** quand le zéro tombe dans la dernière demi-heure ; il reste libre de continuer. Les fins de tâche s'affichent avec leur jour, et « durée par défaut » quand `until` manque. Une heure seule déjà passée (« 18:05 » à 21 h 20) est refusée sans consommer de pas : le modèle doit écrire « jour 2 18:05 ».
- **Faits et intentions** : le carnet distingue « Observé » (fait du moteur), « Perçu », « Entendu » (parole d'autrui), « Je pense » et « J'essaie : X → issue » (l'issue est ajoutée après exécution : terminé, refusé, interrompu, arrivé…). Le souvenir est écrit avec la liste des **faits sûrs** (lieux vus de ses yeux) et ne doit pas les contredire. Les lieux mémorisés portent leur dernier état observé et sa date. Un MOVE sans effet explique la géométrie (« tu es en 9,0, juste à côté de arche (10,0) ; sa case est bloquée »). La carte affiche les coordonnées complètes (dizaines et unités). La légende ne cite que les symboles déjà vus (plus de « passage ouvert » avant toute brèche).
- **Parole** : voir « Conversation » ci-dessus ; plus de verdict omniscient « personne ne semble t'entendre ».
- **Indices** : en mode `hints: "neutral"` (scénario `pierres`), USE reste proposé sans association pré-remplie entre la pioche et le mur.
- **Traçabilité** : chaque décision enregistre le **prompt exact** (colonne `decisions.prompt`). Chaque monde enregistre la version du moteur, les empreintes du prompt système et du schéma, le scénario, le modèle et ses options (`state.meta`).

## Analyser une partie

- **Export JSONL** (bouton ou `/api/export.jsonl?world=N`) : tous les événements, puis toutes les décisions avec la réponse brute du modèle, la latence et les tokens.
- **Bilan CSV** (`/api/bilan.csv`) : une ligne par monde, avec le résultat, la cause, les jours, les appels, les tokens, les erreurs et le temps réel par jour.
- **Lot sans modèle** : `python -m eden.simulate --seed 42 --runs 10 --max-days 30 --controller strategie|factice --csv bilan.csv`.
- **SQLite directement** : tables `events`, `decisions`, `snapshots`, `days`, `worlds`.

## Développement

Python 3.11 ou plus récent. Le moteur, le serveur et l'interface n'utilisent que la bibliothèque standard. Vue 3 est embarqué dans `eden/web/vendor`.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m eden            # monde réel (Ollama)
.\.venv\Scripts\python -m eden --demo     # démo sans modèle
.\.venv\Scripts\python -m pytest -q tests # critères d'acceptation
powershell -ExecutionPolicy Bypass -File build_exe.ps1   # reconstruit EDEN.exe (lance aussi les tests)
```

| Module | Rôle |
|---|---|
| `eden/engine.py` | moteur, unique autorité : carte, perception, actions, besoins, contrôle de 18 h, famille, arche |
| `eden/actions.py` | contrat de décision JSON et validation |
| `eden/prompt.py` | observation privée de chaque habitant (prompt) |
| `eden/controllers.py` | Ollama, rejeu, contrôleurs de test |
| `eden/runner.py` | boucle de vie : reprise, gel si Ollama est indisponible, nouvelle partie, rythme |
| `eden/worlds.py` | dossiers de mondes : menu de lancement, création, reprise des anciennes données |
| `eden/storage.py` | SQLite (une transaction par pas) |
| `eden/server.py`, `eden/web/` | API locale et interface Vue |

## Écarts par rapport au cahier des charges

- **Stack** : Python (stdlib) et Vue 3 sans build, à la place de TypeScript, Phaser, React et Zod, à la demande de l'utilisateur. Le contrat de décision est validé en Python (`actions.py`) et un schéma JSON est transmis à Ollama.
- **Pas d'animation des personnages** : la carte est redessinée à intervalle régulier (1 s par défaut), sans animation entre deux images.
- **Monde persistant activé par défaut** (`persistent_world`), avec redémarrage automatique : « jamais de fin ». Avec `false`, tous les vivants sortent ensemble à l'ouverture de l'arche, comme dans le scénario standard du cahier.
- **Modèle par défaut `qwen3:8b`** au lieu de `qwen3:4b` : avec qwen3:4b, les habitants restaient surtout passifs, alors que qwen3:8b explore, trouve les dalles et parle à travers le mur. Il tient entièrement sur la RTX 2070 (5,6 Go de VRAM) pour environ 1,2 à 1,9 s par décision.
- **Les noms des habitants sont visibles dès qu'on les voit.** Une voix jamais vue reste une voix inconnue, avec un alias stable (« voix 1 »).
- **Champ `memo` ajouté** au contrat : une note privée que l'habitant se laisse, réinjectée dans ses prochains prompts.
- **Action `CONTINUE` ajoutée** : poursuivre la tâche en cours (par exemple un maintien) tout en parlant ou après une interruption.
- **Champ `pensee` et chroniqueur**, à la demande de l'utilisateur, alors que le cahier interdisait d'afficher un raisonnement interne. La pensée est une réplique intérieure du personnage, exigée par le schéma envoyé à Ollama : elle ajoute environ 20 tokens par décision. Elle n'est jamais réinjectée aux autres.
- **Prompt plus lisible entre 17 h et 18 h 05** : section « URGENT » avec le compte à rebours, les boutons connus de l'habitant et le temps de marche estimé, et rappel que l'échéance `until` est exclusive. C'est une reformulation des règles déjà annoncées par l'alarme, pas une stratégie.
- **Lot 5 non réalisé**, sauf le monde persistant : paliers de population, seconde famille, salle de contrôle, variante « tradition » et variante à noms fictifs. Le moteur sait déjà vérifier qu'une seconde famille non apparentée peut avoir une descendance (test inclus).

## Tests

`pytest` : 74 tests. `tests/test_world_format.py` couvre le format `monde.jsonc` (commentaires, modèle « pierres », valeurs humaines traduites, erreur de syntaxe avec sa ligne) ; `tests/test_coords.py` la notation C4 et le contournement d'obstacles. `tests/test_worlds.py` (13 tests) couvre les dossiers de mondes : création des mondes de base, un monde en dossier qui joue exactement comme son modèle, reprise des anciennes parties, création par modèle ou par copie, réglages propres, carte personnalisée, messages d'erreur, menu de lancement. `tests/test_v5.py` (19 tests) couvre le scénario `pierres` (plaques, pierres, grille qui ne se referme pas sur quelqu'un, poids d'une personne, ralentissement, mort de soif de Noé sans le mécanisme, absence d'indice) et les corrections de l'audit (projection d'épuisement et dernier réveil, heure seule déjà passée, tentative puis issue dans le carnet, faits sûrs donnés au souvenir, appel répété en entrant à portée, dix redites pour un seul réveil, négations et quantités distinctes, parole pendant un maintien). `tests/test_acceptance.py` couvre les critères d'acceptation de la section 9 du scénario `eden` :
- mur : 3 coups ne suffisent pas, le 4e n'ouvre que la case frappée, pas de contournement ;
- audition à travers le mur sans inventaire ni fuite de mémoire ;
- mort de soif de B en 25 h quelle que soit la latence ;
- rendez-vous de 18 h : réussite, pression décalée, même bouton, arrivée tardive, et il faut recommencer le lendemain ;
- même état final quelle que soit la latence, et rejeu sans modèle ;
- actions inventées et messages trompeurs sans effet, double ramassage impossible ;
- famille : refus, retrait, expiration, minorité, parenté jusqu'aux cousins, seconde famille autorisée ;
- tirages forcés garçon, garçon, fille (et l'inverse) ;
- un adulte qui refuse n'est jamais déplacé, et victoire à quatre ;
- restauration pendant une gestation et un maintien, branche sans effet sur l'original ;
- bilan et lot de 10 parties courtes.

**Les parties gagnantes des tests et de la démo sont scriptées** (`StrategyController`, contrôleur de test qui connaît la solution). Un lot de 10 parties de démo (graines 42 à 51) se termine 10 fois sur 10 par l'ouverture de l'arche, entre les jours 10 et 27.

## Comportements réellement observés avec Ollama (23/12/2026, RTX 2070)

Ce sont de petits échantillons : quelques graines, un ou deux jours simulés. Ce sont des observations, pas des statistiques.

- **Vitesse** : qwen3:8b répond en 1,1 à 1,8 s par décision (environ 1 100 à 1 600 tokens d'entrée, 20 à 60 en sortie), avec 0 JSON invalide sur plusieurs centaines d'appels. Un jour simulé prend 3 à 4 minutes réelles. qwen3:4b répond en 0,6 s.
- **qwen3:4b** : les habitants restent chez eux, examinent leur maison en boucle et attendent.
- **qwen3:8b** : ils explorent, trouvent l'arche et les dalles, se parlent à travers le mur (premier contact entendu vers 9 h 15 sur la graine 42) et lisent la boîte à livres. Noé, très sociable, appelle souvent « Il y a quelqu'un ? ».
- **Contrôle de 18 h, jour 1** : avant la section « URGENT », échec sur les graines 42 et 43 (Lina continue d'explorer, Noé tient une dalle ou lâche à 18 h 00). Après, réussite sur les graines 44 et 45 : chacun rejoint son bouton dès l'alarme et le tient jusqu'à 18 h 05.
- **Le mur** : sur la graine 44 jouée deux jours, personne ne l'a frappé. Noé, sans eau de son côté, meurt de soif le jour 2 à 8 h 55, et le monde s'éteint.

**Conséquence** : avec les règles du cahier, la plupart des mondes devraient s'éteindre le jour 2 au matin, soit environ 5 minutes réelles par monde. EDEN enchaîne alors des centaines de tentatives par jour réel, et les naissances n'arrivent que si un monde découvre la brèche. C'est un résultat valide de l'expérience. Pour l'assouplir, tout se règle dans le fichier du monde (`monde.jsonc`, ou `monde.json` pour « eden »). Par exemple :
- `"hydration_loss": 1` : 50 h sans eau au lieu de 25 ;
- `"hearing_radius": 8` : on s'entend de plus loin (6 par défaut, comme la vue) ;
- `"hits_to_open": 2` : le mur cède plus vite.
