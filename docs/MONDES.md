# Créer et modifier un monde

Chaque monde est un dossier dans `eden_data/mondes/`. Au lancement, EDEN affiche la liste des mondes et demande lequel charger. Le dernier monde lancé est proposé par défaut : appuyez sur Entrée pour le reprendre.

```
eden_data/
  config.json              réglages communs à tous les mondes
  mondes/
    pierres/
      monde.json           carte, objets, habitants et règles
      reglages.json        réglages propres à ce monde (facultatif)
      eden.db, eden.log    ses parties, instantanés et journaux
    eden/
      ...
```

Un **monde** est une définition : une carte et des règles. Il vit une suite de **parties**. Quand une partie s'achève, par exemple quand il reste moins de deux habitants, la suivante démarre dans le même monde avec une nouvelle graine. L'onglet « Parties et branches » de l'interface liste les parties du monde chargé.

## Créer un monde

Dans le menu de lancement, choisissez « Créer un nouveau monde », donnez un nom (lettres, chiffres, `-` et `_`) puis un point de départ :

- **un modèle** : `pierres` (plaques, pierres et arche-grille) ou `eden` (boutons de 18 h, dalles, sortie) ;
- **la copie d'un monde existant** : ses `monde.json` et `reglages.json` sont copiés, pas ses parties.

Vous pouvez lancer le monde aussitôt, ou d'abord modifier ses fichiers puis relancer EDEN. Pour lancer un monde sans passer par le menu : `EDEN.exe --monde nom_du_monde`.

## `monde.json`

Le fichier commence par les champs que l'on modifie le plus :

```json
{
  "name": "mon_monde",
  "modele": "pierres",
  "description": "Texte affiché dans le menu",
  "carte": [
    "..........A..........",
    "..........#..........",
    "..........#..........",
    ...
  ],
  ...
}
```

- **`modele`** : le préréglage de base. Tout champ absent du fichier prend la valeur de ce modèle.
- **`carte`** : une ligne par rangée y, de haut en bas ; chaque caractère est une case x, de gauche à droite. Toutes les lignes ont la même longueur. La taille du monde se déduit de la carte.
  - `.` : sol ;
  - `#` : mur. Il bloque le passage et la vue, mais pas le son. Quatre coups de pioche sur une même case l'ouvrent ;
  - `A` : l'arche. Une seule par carte, toujours dans un mur. Sa position remplace celle de l'objet `arche`.
- **`objects`** : les objets, chacun avec `id`, `kind`, `name` et `pos` ([x, y]). Les types sont `house`, `well` (puits), `garden` (potager), `plate` (plaque), `button`, `slab` (dalle), `library` (boîte à livres) et `arch`.
  - `"plate": "plaque_1"` sur un puits ou un potager : la ressource n'est ouverte que si cette plaque est chargée.
  - `"plates": ["plaque_2", "plaque_3"]` sur l'arche (modèle `pierres`) : la grille se lève quand toutes ces plaques sont chargées.
  - Un objet ne peut pas être posé dans un mur, sauf l'arche.
- **`stones`** : les positions des pierres au départ.
- **`founders`** : les habitants de départ, avec leur nom, leur sexe, leur position, leur inventaire (`pickaxe`, `basket`, `water`, `food`) et leurs traits de caractère (`curiosite`, `prudence`, `sociabilite`, de 0 à 1).
- **Règles optionnelles** :

  | Champ | Effet |
  |---|---|
  | `daily_control` | contrôle quotidien des boutons à 18 h |
  | `arch_mode` | `"slabs"` (dalles et sortie) ou `"plates"` (grille entre les rives) |
  | `hints` | `"neutral"` ou `"guided"` (actions pré-remplies) |
  | `plates_weight_people` | une personne debout charge une plaque |
  | `stone_steps_per_cell` | lenteur d'une pierre roulée |
  | `speech_wake_gap_steps` | délai minimal entre deux réveils par la même voix |
  | `last_warning_minutes` | dernier réveil avant l'épuisement |

- **Besoins et biologie** : `hydration_loss`, `satiety_loss`, `decay_every_minutes`, `portion_gain`, `vision_radius`, `hearing_radius`, `hits_to_open`, `gestation_days`, `adult_days`…
- **Notation des cases** : `coords` = `"lettres"` (les habitants lisent et écrivent les cases comme C4 : colonne en lettre, ligne à partir de 1) ou `"xy"` (ancienne notation 10,0).

Si le fichier est mal formé, EDEN l'indique au lancement avec un message précis (ligne de carte trop courte, objet dans un mur, plaque inexistante…) et vous laisse choisir un autre monde.

**Les modifications s'appliquent à la prochaine partie.** Une partie en cours garde les règles avec lesquelles elle a commencé.

## `reglages.json`

Mêmes sections que `eden_data/config.json` (`ollama`, `simulation`, `server`). Seules les valeurs écrites ici priment, pour ce monde uniquement. Par exemple, un monde plus rapide avec un autre modèle :

```json
{
  "ollama": { "model": "qwen3:4b" },
  "simulation": { "real_minutes_per_day": 0, "memory": false }
}
```

Le rythme choisi dans l'interface est enregistré ici. Pour faire tourner deux mondes en même temps, donnez à l'un un autre port : `"server": { "port": 8775 }`.

## Reprise des anciennes données

Au premier lancement de cette version, EDEN crée les mondes `pierres` et `eden`. L'ancienne base `eden_data/eden.db` est copiée dans le monde dont relevait sa dernière partie, et l'original n'est pas supprimé. Les anciens fichiers `eden_data/scenarios/*.json` servent de point de départ aux `monde.json`.
