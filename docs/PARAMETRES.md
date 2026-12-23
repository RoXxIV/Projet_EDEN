# Comprendre et régler la réflexion des habitants

Ce document explique **comment un habitant d'EDEN réfléchit**, puis passe en revue **chaque paramètre qui joue sur ses décisions, ses échanges et sa mémoire** : d'abord ceux que tu peux modifier toi-même, ensuite ceux qui sont encore codés en dur. La carte et le code en général ne sont pas traités ici (pour la carte, voir [MONDES.md](MONDES.md)).

Chiffres mesurés le 23/12/2026 sur ton PC (RTX 2070, qwen3:8b).

---

## 1. Comment un habitant « pense »

Un habitant n'est **pas** un programme qui tourne en continu. C'est une **fiche de texte** qu'on envoie au modèle d'IA (qwen3 via Ollama) à certains moments. Le modèle répond par **une seule action**, puis il « oublie » tout. Sa mémoire, c'est uniquement ce qu'on remet dans la fiche suivante.

Le cycle, à chaque pas de 5 minutes du monde :

1. **Le moteur fait avancer le monde** : la soif et la faim progressent, les trajets avancent d'une case, les sons se propagent, les plaques s'enfoncent ou remontent.
2. **Il décide qui doit réfléchir.** Un habitant occupé (en train de marcher, d'attendre, de tenir quelque chose) ne réfléchit pas, sauf si quelque chose le **réveille** (voir §3.3). Un habitant sans occupation réfléchit.
3. **Il écrit la fiche** de chaque habitant qui doit réfléchir (le « prompt ») : qui il est, l'heure, sa soif et sa faim, sa carte connue, ce qu'il voit, ses souvenirs, la conversation en cours, ce qui vient d'arriver, les actions possibles. Elle fait environ **1 400 jetons** au départ, et grossit jusqu'à environ 2 300 au fil de la journée (un jeton correspond à peu près à une syllabe).
4. **Le modèle répond** en JSON : une action (`MOVE`, `TALK`, `COLLECT`…), ses paramètres, et une **pensée** courte. Ça prend environ **1,3 s**.
5. **Le moteur vérifie et applique** l'action. Si elle est impossible, il la refuse et explique pourquoi (« tu es déjà à côté du puits… ») : c'est ce refus que l'habitant lira dans sa prochaine fiche.

À retenir : **le modèle ne voit jamais le monde, seulement la fiche.** Tout ce qui change son comportement passe par trois portes :
- **le modèle et sa façon de répondre** (§2.1) ;
- **ce qu'on met dans la fiche** (les sens, la mémoire, la conversation, les règles qu'on lui explique) ;
- **quand on lui demande de réfléchir** (les réveils).

---

## 2. Ce que tu peux régler

Deux fichiers :
- `eden_data\mondes\<monde>\reglages.json` : réglages **de ce monde** (c'est là qu'il vaut mieux écrire) ;
- `eden_data\config.json` : valeurs communes à tous les mondes, utilisées quand le monde ne précise rien.

Et le fichier du monde, `monde.jsonc` (voir [MONDES.md](MONDES.md)).

**Les changements s'appliquent au prochain lancement d'EDEN.** Ceux de `monde.jsonc` s'appliquent à la prochaine partie.

Exemple de `reglages.json` qui change le cerveau et le rythme d'un monde :

```json
{
  "ollama": { "model": "qwen3:8b", "temperature": 0.5 },
  "simulation": { "real_minutes_per_day": 60 }
}
```

### 2.1 Le cerveau (section `"ollama"`)

| Paramètre | Actuel | Ce que c'est | Ce que ça change |
|---|---|---|---|
| `model` | `llama3.1:8b` (mondes « eden » et « pierres ») | Le modèle d'IA qui joue tous les habitants. | Le plus gros levier. Mesuré sur 3 parties de 6 h : **qwen3:8b** recopie ses propres phrases 40 à 47 % du temps, **llama3.1:8b** 8 à 17 %, et explore davantage ; mais llama3.1 annonce parfois des actions qu'il n'a pas faites. **qwen3:4b** (installé) est plus rapide et plus léger, mais nettement plus passif : dans nos essais, ses habitants restaient chez eux à attendre. Un modèle plus gros réfléchit mieux, mais ne tient pas forcément dans les 8 Go de ta carte graphique. Les noms des modèles s'obtiennent avec `ollama list`. |
| `temperature` | `0.7` | La part de hasard dans le choix des mots. | **Basse (0,2 à 0,4)** : réponses prévisibles et cohérentes, mais répétitives (les mêmes phrases reviennent). **Haute (0,9 à 1,2)** : plus de variété et d'initiatives surprenantes, mais plus d'incohérences et de JSON raté. 0,7 est un compromis. |
| `num_ctx` | `4096` | La taille de la fenêtre de lecture du modèle, en jetons : fiche et réponse comprises. | La fiche monte à environ 2 300 jetons, donc il reste de la marge. **Ne la baisse pas** : une fiche trop longue serait coupée par le début, et l'habitant perdrait ses règles. L'augmenter ne sert à rien aujourd'hui et prend de la mémoire sur la carte graphique. |
| `num_predict` | `200` | La longueur maximale d'une réponse, en jetons. | Une décision fait 40 à 125 jetons. Trop bas (moins de 120 environ), le JSON est coupé et la décision est perdue. Plus haut ne rend pas plus intelligent : ça autorise seulement des phrases plus longues. |
| `think` | `false` | La **réflexion** de qwen3 : avant de répondre, il raisonne longuement (en anglais), puis donne sa décision. | Décisions potentiellement plus logiques, mais environ **10 fois plus lentes** (≈ 30 s au lieu de 3 s, mesuré). Sa réflexion est lisible dans l'onglet Habitant, rubrique « Réponse brute ». Les souvenirs et la chronique restent sans réflexion. Quand elle est activée, `num_ctx_think` (7168) et `num_predict_think` (2500) remplacent `num_ctx` et `num_predict`. |
| `keep_alive` | `30m` | Combien de temps Ollama garde le modèle chargé après le dernier appel. | Ça ne change rien aux décisions. Plus court, la mémoire de la carte graphique se libère plus vite quand EDEN est en pause, mais la reprise coûte 15 à 40 s de rechargement. |
| `timeout_s` | `180` | Délai d'attente maximal d'une réponse. | Ça ne joue que si Ollama plante ou se bloque. |

### 2.2 Le rythme (section `"simulation"`)

| Paramètre | Actuel | Ce que c'est | Ce que ça change |
|---|---|---|---|
| `real_minutes_per_day` | `0` | Durée réelle minimale d'une journée simulée (0 = le plus vite possible). Le menu « Rythme » de l'interface l'écrit ici. | Rien dans la tête des habitants : ils vivent la même journée, juste plus lentement. Ça soulage le PC. |
| `pause_between_calls_ms` | `150` | Pause après chaque appel au modèle. | Pareil : ça soulage le PC sans changer le comportement. |
| `memory` | `true` | Active les **souvenirs** (§3.4). | `false` : les habitants n'ont plus de souvenirs résumés, seulement leurs faits, leurs notes et les derniers événements. Ils oublient vite ce qui s'est passé il y a quelques heures. C'est une bonne expérience pour voir le rôle de la mémoire. |
| `restart_delay_s` | `20` | Délai avant qu'une nouvelle partie démarre, quand la précédente s'éteint. | Rien sur les habitants. |

### 2.3 Le caractère (`monde.jsonc`, `habitants[].caractere`)

Trois traits, de 0 à 1 : `curiosite`, `prudence`, `sociabilite`.

**Comment ça marche vraiment** : les chiffres ne sont pas donnés tels quels au modèle. Ils sont traduits en **mots** dans la fiche (« PROFIL : … Caractère : … »), selon trois paliers :

| Trait | Moins de 0,35 | De 0,35 à 0,64 | 0,65 ou plus |
|---|---|---|---|
| curiosité | « peu curieux·se » | « curieux·se » | « très curieux·se : tu aimes découvrir et essayer » |
| prudence | « plutôt téméraire » | « prudent·e » | « très prudent·e : tu anticipes les risques » |
| sociabilité | « plutôt solitaire » | « sociable » | « très sociable : tu cherches la compagnie et le dialogue » |

Conséquences :
- **0,4 et 0,6 donnent exactement le même habitant.** Seul le changement de palier compte.
- L'effet passe par le modèle : « très sociable » pousse à parler (on l'a vu avec Noé), « très curieux » à explorer. Mais ce n'est qu'une phrase parmi d'autres dans la fiche : la soif ou une conversation en cours pèsent souvent plus lourd.

### 2.4 Les sens (`monde.jsonc`, `"sens"`)

| Paramètre | Actuel | Effet sur la réflexion |
|---|---|---|
| `vue` | 6 cases | Ce qui entre dans « VISIBLE » et sur sa carte connue. La vue ne traverse pas les murs. Une vue plus grande, c'est une carte qui se remplit plus vite, donc moins d'exploration et des trajets plus sûrs. |
| `ouie` | 20 cases | Jusqu'où une parole est entendue, **à travers les murs**. C'est ce qui permet le premier contact sans se voir. La fiche des règles leur dit aussi « ta voix porte à environ 20 cases ; si personne ne répond, l'autre est peut-être trop loin ». Petite ouïe : un contact plus rare et plus tardif ; grande : ils se parlent presque tout le temps. Les coups de pioche s'entendent un peu plus loin que la voix. |

### 2.5 Le corps (`monde.jsonc`, `"corps"`)

La soif et la faim sont le **moteur de l'urgence**. Dans la fiche, chaque besoin est donné avec sa valeur et une projection : « hydratation 62/100 (sans boire, zéro vers jour 2 09:00, dans 17 h) ».

Un chiffre seul ne dit pas l'urgence à un modèle de langage. Dans les mondes récents (« pierres », « eden »), la fiche ajoute donc ce que le corps fait sentir, par palier (ligne `CORPS`) : « tu as la bouche sèche » à 40–60, « tu as mal à la tête et tu te sens faible » à 10–20, « tu sens que tu vas mourir de soif » sous 5. Sous 20, une ligne **URGENCE VITALE** passe en tête de fiche avec l'heure de la mort. Les règles disent aussi qu'à zéro, on meurt. Rien ne leur dit quoi faire : c'est une perception, pas une consigne. Mesuré avec llama3.1 (Lina assoiffée à côté du puits) : sans ces lignes, 1 première décision sur 10 va vers l'eau ; avec, 10 sur 10, et elle boit dans les 2 à 6 décisions.

| Paramètre | Actuel | Effet |
|---|---|---|
| `soif_perte`, `faim_perte`, `toutes_les_minutes` | 2, 1, 30 | Vitesse de l'urgence : 25 h sans boire, 50 h sans manger. Plus lent, ils ont plus de temps pour explorer, parler et comprendre les plaques ; plus rapide, la survie écrase tout le reste. |
| `portion_rend` | 40 | Combien une gorgée ou une portion soulage. Dans « pierres », `COLLECT` au puits ou au potager fait boire ou manger **sur place** quand le besoin est à 60 ou moins (ou quand les mains sont pleines) ; sinon il emporte une portion. |
| `portions_portables`, `bonus_panier` | 4, +4 | Ce qu'ils peuvent emporter, donc combien de temps ils peuvent rester loin d'une source. |

Les alertes qui les **réveillent** (soif ou faim à 50, 25 et 10, puis une dernière dans la demi-heure qui précède le zéro) sont codées en dur (§3.3).

### 2.6 L'aide qu'on leur donne (`monde.jsonc`, `regles.aide_aux_habitants`)

À la fin de chaque fiche, une ligne « ACTIONS UTILES ICI » rappelle ce qui est possible.

- **`"neutre"`** (actuel) : seulement des verbes génériques (« USE item=<objet que tu portes> target=<case ou objet voisin> »). Personne ne leur souffle « utilise la pioche sur le mur ». C'est ce qui permet de voir s'ils **découvrent** les mécanismes eux-mêmes.
- **`"guidee"`** : des actions pré-remplies sur les objets proches. Ils réussissent plus vite, mais on ne sait plus si c'est grâce à eux.

### 2.7 Les livres de départ (`monde.jsonc`, `"livres"`)

Des textes posés dans les boîtes à livres au début de chaque partie, comme laissés par d'anciens habitants. C'est **le seul moyen de leur donner un indice sans le mettre dans leurs règles** : ils doivent aller à la boîte, lire, et comprendre. Un texte lu entre dans « CE QUE TU SAIS » (300 premiers caractères). Tu peux jouer sur le niveau de l'indice (lointain, moyen, clair) ou le partager entre les deux boîtes pour les obliger à se le raconter. Format : voir [MONDES.md](MONDES.md#livres).

### 2.8 Le temps (`monde.jsonc`, `"temps"`)

`minutes_par_pas` (5) : la durée d'une action et d'une case de marche. Plus long, c'est moins de décisions par journée (plus rapide, moins cher) mais des réactions plus grossières, par exemple répondre à quelqu'un 15 minutes après au lieu de 5.

---

## 3. Ce qui est encore codé en dur (de mon ressort)

Ces réglages ne sont pas dans tes fichiers. Si l'un d'eux t'intéresse, je peux le sortir dans `monde.jsonc` ou `reglages.json`.

### 3.1 Les règles qu'on explique aux habitants (le « prompt système »)

Un texte fixe, envoyé avant chaque fiche ([eden/prompt.py](../eden/prompt.py)). Il leur dit, en substance :
- tu incarnes un habitant, ton objectif initial est de rester en vie, tu es libre de tes autres buts ;
- distingue ce que tu as vu de ce qu'on t'a dit, et essaie des choses pour voir leurs effets ;
- la liste des actions et leur format ;
- une action ou une case prend 5 minutes, et il vaut mieux préférer les actions longues quand rien ne presse ;
- évite de répéter une action qui ne t'a rien appris ;
- quand tu parles, fais avancer l'échange (présente-toi, pose une question précise, partage une découverte) ;
- une parole tient en une ou deux phrases courtes, 200 caractères au plus (monde « pierres ») ; au-delà, elle est coupée à la dernière fin de phrase ;
- ta voix porte à environ N cases ;
- les cases se notent comme C4 ;
- réponds seulement par du JSON.

C'est le paramètre le plus puissant après le choix du modèle : une phrase ajoutée ici change le comportement de tous les habitants. C'est aussi là qu'on risque le plus de **souffler la solution** sans le vouloir.

### 3.2 La forme de la réponse

| Réglage | Valeur | Rôle |
|---|---|---|
| Mode « réflexion » de qwen3 (`think`) | désactivé par défaut | **Devenu réglable** : `"think": true` dans la section `"ollama"` de `reglages.json` (voir §2.1). |
| Schéma JSON imposé | une variante par action | Ollama force le modèle à produire un JSON valide, avec les bons champs pour chaque action. C'est ce qui a supprimé les erreurs « MOVE exige le champ target ». |
| Pensée (`pensee`) | obligatoire, une phrase | Ce que tu vois dans les bulles violettes. Elle n'a aucun effet sur le monde, mais elle entre dans leur carnet (§3.4). |
| Réponse invalide | 2 essais | Si le JSON est inutilisable, on redemande une fois en expliquant l'erreur. Au deuxième échec, l'habitant passe son tour (« réponse inutilisable »). Une heure ambiguë (« 18:05 » déjà passée) est redemandée sans faire perdre de temps. |

### 3.3 Quand un habitant réfléchit (les réveils)

Il réfléchit quand il n'a **rien à faire**, ou quand il est **réveillé** par :
- **la soif ou la faim** qui franchit 50, 25 ou 10, puis une dernière alerte dans la demi-heure qui précède le zéro ;
- **une voix** : au plus une fois par voix toutes les **15 minutes**, et jamais pour une phrase répétée ;
- **un bruit** (coup de pioche, grille qui bouge, **clic d'une plaque** à 8 cases au plus) ou un changement qu'il voit (une plaque qui remonte, un couvercle qui se ferme). Dans « pierres », celui qui se tient sur une plaque sent « sous tes pieds, la plaque s'enfonce avec un clic », et une plaque de l'arche fait aussi tressaillir sa grille ;
- **un obstacle** sur son trajet **sans détour possible**. S'il existe un détour, il le prend sans réfléchir de nouveau ;
- **la fin d'une tâche**, un refus, une routine interrompue, une proposition de famille.

Après avoir parlé, il **écoute 15 minutes** (3 pas) avant de redécider, pour laisser à l'autre le temps de répondre.

Ces règles décident **combien de fois il réfléchit**, donc la vitesse de la simulation, mais aussi sa réactivité : trop de réveils, et il papillonne ; pas assez, et il rate des choses.

### 3.4 La mémoire

C'est ce qui donne une continuité à un habitant qui « oublie tout » entre deux appels.

| Couche | Ce qu'elle contient | Dans la fiche |
|---|---|---|
| **Ce que tu sais** | Faits établis (« tu t'es réveillé·e dans ta maison en D8 », texte d'un livre lu…) | les 12 derniers |
| **Carte connue et lieux mémorisés** | Chaque case vue, chaque objet vu et son dernier état observé | tout |
| **Notes** | Ce qu'il choisit d'écrire lui-même (champ `memo`) | les 5 dernières (8 gardées) ; **3** dans « pierres » |
| **Souvenirs** | Toutes les **6 heures de jeu** (minuit, 6 h, midi, 18 h), le modèle relit le **carnet** de la période (ce qu'il a observé, entendu, dit, pensé et tenté) et en écrit un résumé de 2 à 4 phrases, au plus 400 caractères. Ce résumé est écrit avec une température basse (0,3), pour qu'il reste fidèle. | les 6 derniers (12 gardés) ; **3** dans « pierres » |
| **Événements récents** | Ce qui s'est passé autour de lui | les 6 déjà vus (**4** dans « pierres ») et les 10 nouveaux |
| **Conversation récente** | Ce qu'il a dit et entendu, les répétitions regroupées (« ×5 »), avec « aucune réponse entendue depuis HH:MM » | 8 échanges ; **6** dans « pierres » |
| **Dernières actions** | Ce qu'il a tenté et le résultat | 6 ; **4** dans « pierres », sans recopier la phrase dite (déjà dans la conversation) |

Règles importantes :
- **Un habitant n'a jamais accès à la mémoire d'un autre.** Il ne sait de l'autre que ce qu'il en a perçu.
- Les souvenirs sont **présentés comme « parfois inexacts »**. En cas de désaccord, la carte et les faits l'emportent, et le résumé reçoit la liste des lieux vus de ses yeux pour ne pas les contredire.
- Une **voix jamais vue** reste « voix 1 » tant qu'ils ne se sont pas vus, même si elle dit son prénom.
- **Le modèle n'apprend rien au sens propre** : ses poids ne changent jamais. Tout ce qu'un habitant « apprend » tient dans le texte de sa fiche.

### 3.5 Contre les répétitions

Les petits modèles ont tendance à se répéter et à recopier la phrase de l'autre. Plusieurs garde-fous :
- deux phrases sont jugées « presque identiques » au-delà de **72 %** de ressemblance. « J'ai de l'eau » et « je n'ai pas d'eau » ne sont pas confondues : les négations et les nombres comptent ;
- une phrase répétée est quand même prononcée, mais elle ne réveille pas celui qui l'entend ;
- une phrase qui reprend presque mot pour mot ce qu'un autre vient de dire est prononcée, mais l'habitant lit ensuite « ta phrase reprenait presque mot pour mot ce que … avait dit » (monde « pierres ») ;
- après **3 redites sans réponse**, on le lui fait remarquer, et « TALK » disparaît des actions suggérées pendant **1 heure** de jeu (il peut encore parler, mais on ne l'y invite plus) ;
- la consigne « répéter une phrase ne sert que si quelqu'un de nouveau peut l'entendre » figure dans les règles.

### 3.6 Les déplacements

Un `MOVE` calcule le chemin le plus court par les cases **connues**, et à défaut par des cases **jamais vues** (comptées comme deux fois plus longues, pour préférer le connu). Si un obstacle apparaît en route, il prend un détour sans redécider. Il ne redécide que s'il n'y a plus aucun chemin.

### 3.7 La chronique (pour toi, pas pour eux)

Le bouton « Résumer la journée » de l'onglet Chronique demande au modèle un récit de la journée (température 0,5, 500 jetons au plus). Ce récit n'est **jamais** montré aux habitants.

---

## 4. Petites expériences pour apprendre

Change **un seul paramètre à la fois**, repars d'une partie neuve, et compare avec ce que tu as observé avant :

1. **Température** 0,3, puis 1,0 : regarde les phrases (variées ou répétitives) et les décisions (sages ou farfelues).
2. **Noé solitaire** (`sociabilite` à 0,2) : parle-t-il moins ? Trouve-t-il Lina plus tard ?
3. **Ouïe** à 6, puis à 20 : à quelle heure a lieu le premier contact (jalon « Premier contact ») ?
4. **Sans souvenirs** (`"memory": false`) : se répètent-ils davantage ? Oublient-ils le puits ?
5. **qwen3:4b** au lieu de 8b : plus rapide, mais que perd-on en initiative ?
6. **Soif plus lente** (`soif_perte` à 1) : Noé a-t-il le temps de comprendre les pierres avant de mourir ?

Pour comparer proprement : onglet « Parties et branches », export JSONL, ou demande-moi une analyse de la partie.
