# Créer et modifier un monde

Chaque monde est un dossier dans `eden_data/mondes/`. Au lancement, EDEN affiche la liste des mondes et demande lequel charger. Le dernier monde lancé est proposé par défaut : appuyez sur Entrée pour le reprendre.

```
eden_data/
  config.json              réglages communs à tous les mondes
  mondes/
    pierres/
      monde.jsonc          le monde : carte, légende, mécanismes, habitants, règles (à modifier à la main)
      reglages.json        réglages propres à ce monde : modèle d'IA, rythme… (facultatif)
      eden.db, eden.log    ses parties, instantanés et journaux
    eden/
      monde.json           ancien format (référence V4, figée)
      ...
```

Un **monde** est une définition : une carte et des règles. Il vit une suite de **parties**. Quand une partie s'achève (moins de deux habitants), la suivante démarre dans le même monde avec une nouvelle graine.

**Une modification du fichier s'applique à la prochaine partie.** Une partie en cours garde les règles avec lesquelles elle a commencé : pour repartir tout de suite, supprimez `eden.db` (et `eden.db-wal`, `eden.db-shm`, `eden.log`) dans le dossier du monde, EDEN fermé.

## Créer un monde

Dans le menu de lancement, choisissez « Créer un nouveau monde », donnez un nom (lettres, chiffres, `-` et `_`) puis un point de départ :

- **un modèle** : `pierres` (nouveau format) ou `eden` (ancien format, référence V4) ;
- **la copie d'un monde existant** : son fichier de monde et `reglages.json` sont copiés, pas ses parties.

Pour lancer un monde sans passer par le menu : `EDEN.exe --monde nom_du_monde`.

## `monde.jsonc` : le format

C'est du JSON **avec commentaires** (`// …` ou `/* … */`) ; une virgule en trop avant `}` ou `]` est tolérée. VS Code le colore correctement grâce à l'extension `.jsonc`. Le modèle complet et commenté est [eden/modeles/pierres.jsonc](../eden/modeles/pierres.jsonc).

**Tout ce qui n'est pas écrit garde sa valeur par défaut** (colonne « Défaut » ci-dessous). Une clé mal orthographiée n'est pas ignorée : EDEN la signale et liste les clés possibles.

### Positions

Toutes les positions s'écrivent comme sur la carte de l'interface et comme les habitants les lisent : **lettre de colonne + numéro de ligne**, par exemple `"C4"`. La colonne A est à gauche, la ligne 1 en haut.

### Identité

| Clé | Défaut | Rôle |
|---|---|---|
| `nom` | nom du dossier | nom affiché |
| `description` | — | texte du menu de lancement |

### `carte` et `legende`

La carte se **dessine** : une chaîne par ligne, toutes de la même longueur ; sa taille donne celle du monde. Chaque caractère est un symbole que la `legende` explique. `.` (sol), `#` (mur) et `A` (arche) sont connus d'office ; les autres symboles sont libres.

```jsonc
"carte": [
  "..........A..........",
  "....P.....#.....J....",
  "...M......#......N..."
],
"legende": {
  "P": "puits",
  "J": "potager",
  "M": { "type": "maison", "nom": "maison ouest" },
  "X": { "type": "plaque", "pierre": true }
}
```

Une entrée de légende est soit un **type**, soit `{ "type": …, "nom": …, "pierre": true }`.

| Type | Effet |
|---|---|
| `sol` | case praticable |
| `mur` | bloque le passage et la vue, pas le son ; cassable à la pioche (voir `regles.mur`) |
| `arche` | une seule par carte, dans un mur ; s'ouvre selon son mécanisme |
| `maison` | maison d'un habitant (on peut s'y tenir) |
| `puits` | source d'eau ; on puise depuis les 4 cases voisines |
| `potager` | source de nourriture ; même principe |
| `boite_a_livres` | les habitants peuvent y écrire et y lire des textes ; vide au départ |
| `plaque` | s'enfonce sous une pierre (ou une personne, voir `regles`) ; `"pierre": true` en pose une dessus au départ |
| `pierre` | une pierre posée au sol, sans plaque |

### `noms`

Noms donnés à des cases précises : `"noms": { "G5": "boîte à livres ouest" }`. Sans cela, une plaque porte le nom de sa case (« plaque G7 »), et les autres objets du même type sont numérotés dans l'ordre de lecture (« maison 1 », « maison 2 »…). Les habitants voient ces noms.

### `mecanismes`

Qui commande quoi. On désigne les objets par leur case.

| Forme | Sens |
|---|---|
| `{ "objet": "E6", "marche_si": ["G7"] }` | le puits ou potager en E6 ne fonctionne que si la plaque G7 est enfoncée (une seule plaque par ressource pour l'instant) |
| `{ "objet": "K1", "s_ouvre_si": ["I3", "M3"] }` | la grille de l'arche se lève quand toutes ces plaques sont enfoncées en même temps |

Une ressource sans mécanisme fonctionne toujours. L'arche doit avoir un mécanisme.

### `habitants`

Les habitants de départ (au moins un).

| Clé | Rôle |
|---|---|
| `nom` | prénom |
| `sexe` | `"F"` ou `"M"` |
| `depart` | case de départ (sol ou maison) |
| `maison` | case de sa maison (facultatif) |
| `objets` | parmi `pioche` (casse le mur), `panier` (porte plus), `eau`, `nourriture` |
| `caractere` | `curiosite`, `prudence`, `sociabilite`, de 0 à 1 (défaut 0,5) |

### `temps`

| Clé | Défaut | Rôle |
|---|---|---|
| `debut` | `"08:00"` | heure du réveil au jour 1 |
| `minutes_par_pas` | 5 | durée d'une action simple ou d'une case de marche |

### `corps`

| Clé | Défaut | Rôle |
|---|---|---|
| `jauge_max` | 100 | maximum de la soif et de la faim |
| `toutes_les_minutes` | 30 | rythme auquel elles progressent |
| `soif_perte` | 2 | points perdus à chaque fois (2 → 25 h sans boire) |
| `faim_perte` | 1 | idem (1 → 50 h sans manger) |
| `portion_rend` | 40 | points rendus par une gorgée ou une portion |
| `portions_portables` | 4 | portions portées sur soi |
| `bonus_panier` | 4 | portions en plus avec un panier |

### `sens`

| Clé | Défaut | Rôle |
|---|---|---|
| `vue` | 6 | en cases ; ne traverse pas les murs |
| `ouie` | 20 | en cases ; traverse les murs. Les habitants savent que leur voix porte à environ cette distance |

### `regles`

| Clé | Défaut | Rôle |
|---|---|---|
| `mur.cassable` | `true` | `false` : aucun mur ne cède |
| `mur.coups` | 4 | coups de pioche sur la même case pour ouvrir un passage |
| `pierres.pas_par_case` | 2 | lenteur d'une pierre roulée (2 pas = 10 min par case) |
| `plaque_enfoncee_par_une_personne` | `true` | une personne debout enfonce une plaque |
| `famille.gestation_jours` | 2 | délai entre l'accord et la naissance |
| `famille.autonomie_jours` | 2 | âge où l'enfant cesse de suivre un parent |
| `famille.adulte_jours` | 5 | âge adulte |
| `famille.population_max` | 12 | plafond de population |
| `aide_aux_habitants` | `"neutre"` | `"neutre"` : verbes seuls ; `"guidee"` : actions pré-remplies sur les objets proches |
| `tour_de_parole` | `true` | Quand plusieurs habitants décident au même moment, ils décident l'un après l'autre (l'ordre alterne à chaque pas) : le second entend la phrase du premier avant de choisir. `false` : ils décident ensemble et se parlent par-dessus. Aucun appel au modèle en plus. |

### `livres`

Livres posés dans les boîtes à livres au début de chaque partie, comme laissés par d'anciens habitants. Les habitants les trouvent avec `READ`, à côté de la boîte.

```jsonc
"livres": [
  { "boite": "G5", "titre": "Le porteur d'eau", "auteur": "un ancien habitant",
    "texte": "Ce qui pèse sur la dalle garde la source ouverte." }
]
```

| Clé | Rôle |
|---|---|
| `boite` | case d'une boîte à livres de la carte (sinon : erreur au lancement) |
| `titre`, `texte` | obligatoires ; 600 caractères au plus par texte (l'habitant retient les 300 premiers) |
| `auteur` | facultatif (« un ancien habitant » par défaut) |

`"livres": []` ou section absente : boîtes vides.

### `prenoms`

`"prenoms": { "filles": […], "garcons": […] }` : prénoms donnés aux enfants, dans l'ordre.

## Messages d'erreur

Si le fichier est mal formé, EDEN l'indique au lancement et vous ramène au menu. Exemples :

- `monde.jsonc, ligne 12 : ce n'est pas du JSON valide (Expecting ',' delimiter)` ;
- `« carte », ligne 4 : 22 caractères au lieu de 21` ;
- `« carte » : symbole(s) sans légende : Z` ;
- `« mecanismes », n° 1, marche_si : A1 n'est pas une plaque` ;
- `« sens » : clé(s) inconnue(s) ouïe. Clés possibles : ouie, vue`.

## `reglages.json`

Mêmes sections que `eden_data/config.json` (`ollama`, `simulation`, `server`). Seules les valeurs écrites ici priment, pour ce monde uniquement :

```json
{
  "ollama": { "model": "qwen3:4b" },
  "simulation": { "real_minutes_per_day": 0, "memory": false }
}
```

Le rythme choisi dans l'interface est enregistré ici. Pour faire tourner deux mondes en même temps, donnez à l'un un autre port : `"server": { "port": 8775 }`.

## Le monde « eden » (ancien format)

Le monde `eden` reste dans l'ancien format `monde.json` (clés internes en anglais : `objects`, `founders`, `daily_control`…), comme référence figée de la V4 : boutons à tenir à 18 h, dalles et sortie par l'arche. Ces mécanismes n'existent pas dans le nouveau format.

## Mondes de type « agora »

Un `monde.jsonc` qui contient `"type": "agora"` lance l'**Agora** au lieu d'une carte : des habitants (2 à 12,
six dans le modèle), sans besoin physique, qui jouent chacun leur tour. Ils peuvent parler dans la salle commune,
s'écrire en privé, afficher une annonce, tenir un carnet, lire ou publier dans la bibliothèque, et lancer,
rejoindre ou faire avancer des projets. Modèle commenté : [eden/agora/modele.jsonc](../eden/agora/modele.jsonc).

| Clé | Rôle | Par défaut |
|---|---|---|
| `objectif` | la seule phrase dite aux habitants (en plus du mode d'emploi technique des actions) | « Vous pouvez parler. » |
| `habitants` | liste de `{ "nom", "caractere" }` (à l'écran : la première moitié à gauche, l'autre à droite) | — |
| `memoire_tous_les_tours` | toutes les N actions d'un habitant, son vécu devient un souvenir court | 8 |
| `souvenirs_dans_la_fiche` | souvenirs relus à chaque tour | 4 |
| `salle_dans_la_fiche` | répliques de la salle commune visibles | 12 |
| `livres` | textes présents au départ : `{ "titre", "texte", "auteur" }` | aucun |

Dans `reglages.json` : `"agora": { "pause_entre_tours_s": 2 }` (pause entre deux tours, pour ménager le PC).
La partie est dans `agora.db` : la supprimer fait repartir l'Agora de zéro.

## Mondes de type « tabula » (Tabula Rasa)

Un `monde.jsonc` qui contient `"type": "tabula"` lance **Tabula Rasa** : un modèle seul face à un fichier texte
vide, `world.txt`, dans le dossier du monde. À chaque itération (un appel indépendant, sans mémoire de
conversation ni compteur visible), il reçoit la consigne, le mode d'emploi des 4 actions (WRITE, DELETE, REPLACE,
WAIT) et le contenu du fichier. Tout le reste est enregistré à part, sans qu'il le voie : `history.jsonl`
(réponse brute, action, fichier avant et après, durée, jetons), `snapshots/` et `etat.json`.
Modèle commenté : [eden/tabula/modele.jsonc](../eden/tabula/modele.jsonc).

| Clé | Rôle | Par défaut |
|---|---|---|
| `consigne` | la seule phrase qu'on lui dit (`""` : aucune) | « Tu peux écrire. » |
| `iterations_max` | arrêt après N itérations (0 = sans fin) | 500 |
| `taille_max_caracteres` | au-delà, le fichier ne tient plus dans la fenêtre du modèle : l'expérience est suspendue | 9000 |
| `instantane_tous_les` | une copie du fichier dans `snapshots/` toutes les N itérations | 50 |
| `pause_entre_iterations_s` | pause entre deux itérations | 1 |
| `fichier_initial` | contenu du fichier au départ | vide |

Interface : le fichier en grand (les lignes ajoutées s'allument un instant), les mesures, la courbe de taille et
l'historique (un clic montre la réponse brute et le fichier avant/après). Boutons : pause, +1 itération,
réinitialiser (l'expérience en cours est rangée dans `archives/`, jamais effacée).
