# Project Eden — Instructions pour l’agent de développement

## Mission

Construis un jeu de simulation 2D local où deux agents autonomes doivent survivre, se rencontrer et, éventuellement, fonder une famille pour sortir de leur monde. Le joueur observe, remonte le journal et peut bifurquer depuis une sauvegarde. La question centrale est simple. Que feront les agents quand leur survie dépend de décisions qu’ils doivent coordonner eux-mêmes ?

Inspecte le dépôt et ses conventions, puis implémente le projet, lance les tests et livre une application exécutable. Si le dépôt est vide, initialise-le. Préserve les travaux existants. Avance par versions jouables jusqu’à la fin des lots 1 à 4. Le lot 5 regroupe les extensions. Documente les écarts, les commandes réellement testées et les limites matérielles. Interface, messages et documentation en français.

**Premier écran attendu** — la carte entière, deux maisons, deux individus animés, leurs jauges et une horloge. En un clic, je peux lancer une simulation et comprendre les conséquences de chaque décision. Aucun compte, clé API ou service payant.

## 1. Ce que l’on veut observer

- Les habitants découvrent-ils le voisin, l’usage de la pioche et le passage possible ?
- Comment organisent-ils l’accès aux ressources et le rendez-vous quotidien ?
- Continuent-ils à communiquer quand ils peuvent se servir seuls ?
- Qui découvre la condition de sortie et comment convainc-il les autres ?
- Que transmettent-ils aux enfants ? Un adulte peut-il refuser de partir ?

Ne programme aucune de ces réponses. Le moteur définit les possibilités et leurs conséquences. Seuls les contrôleurs de test ont le droit de connaître une stratégie gagnante. Un échec ou un refus est un résultat valide de l’expérience.

## 2. Scénario de référence

Valeurs initiales configurables dans `scenarios/eden.json`. Les coordonnées commencent à zéro, x vers la droite, y vers le bas.

| Élément | Règle initiale |
|---|---|
| Terrain | 21 × 15 cases, limites infranchissables, déplacements orthogonaux |
| Mur | Colonne x=10 entière, quatre impacts sur **la même case** ouvrent un passage permanent |
| Ouest | Maison et départ A (3,7), puits (4,5), bouton A (5,8) |
| Est | Maison et départ B (17,7), potager (16,5), bouton B (15,8) |
| Fondateurs | Deux adultes non apparentés, une femme et un homme. Attribution des côtés permutable par configuration |
| Inventaires | A possède une pioche réutilisable, B un panier. Tous peuvent porter quatre portions, le panier en ajoute quatre |
| Sortie | Arche au nord à (10,0), au-dessus du mur en décor, sans ouvrir de passage. Dalles (7,2), (8,2), (12,2), (13,2) |
| Départ | Jour 1, 08 h 00. Faim et hydratation à 100, aucune carte partagée |

Maisons, dalles et boutons sont accessibles à pied. Puits et potager se manipulent depuis une case adjacente. Les habitants peuvent partager une case, mais une dalle ne compte qu’une personne. Pas de combat ni de chaîne de fabrication. Le puits et le potager fournissent une portion par collecte, sans épuisement dans le scénario de base. La nourriture et l’eau se transportent, se déposent et se donnent.

### Temps et besoins

Un pas moteur vaut **5 minutes virtuelles**, soit 288 pas par jour. Un déplacement d’une case, une collecte, une consommation, un don ou un coup de pioche prennent chacun un pas. Une action longue se décompose en pas. Autoriser une phrase courte en même temps qu’une action physique.

- Toutes les 30 minutes révolues depuis le départ, retirer 1 point de satiété et 2 d’hydratation à chaque habitant vivant. Plafond 100. Une portion adaptée rend 40 points.
- Sans boire, B a 25 heures avant de mourir. Sans manger, A a 50 heures. Garder ces durées indépendantes du nombre de requêtes LLM.
- À zéro sur l’une des jauges, décès irréversible pour cette branche. Défaite si moins de deux vivants ou si plus aucune solution de sortie n’est possible par les règles du scénario. Ne pas traiter une simple hésitation comme une impossibilité.
- Un adulte peut donner une portion à un voisin adjacent. Les ressources et outils ont un propriétaire ou une position au sol. Aucune duplication.

### Rendez-vous de 18 h

À 17 h, une alarme publique indique explicitement que les deux boutons doivent être maintenus ensemble de 18 h 00 à 18 h 05, sinon le monde disparaît. Chaque bouton indique localement sa fonction à l’inspection. L’alarme interrompt les attentes et sollicite une décision, sans déplacer personne.

Deux habitants distincts doivent chacun occuper une case bouton et la maintenir **pendant le même pas de 18 h 00**. Permettre de se poster en avance et de préciser une heure de fin exclusive, par exemple 18 h 05. Arriver à 18 h 05 est trop tard. À 18 h 05, enregistrer le succès ou terminer la partie avec le motif exact. Réinitialiser le contrôle pour le lendemain. Les habitants peuvent déléguer cette tâche à un autre adulte.

Un agent peut volontairement programmer une routine quotidienne « aller à ce bouton puis le maintenir » avec heure de départ et de fin. Exécuter uniquement les routines qu’il a créées. Signaler les conflits, impossibilités et annulations. Ne jamais téléporter un retardataire. Une alarme conserve une routine compatible déjà programmée.

### Arche et objectif collectif

À l’inspection d’une dalle, révéler « Quatre vies. Deux générations. Une seule liberté. » Afficher quatre symboles indiquant les profils attendus. Une seconde inspection fournit la règle littérale. L’information reste privée jusqu’à transmission.

Pour ouvrir l’arche, quatre adultes vivants et distincts maintiennent simultanément les quatre dalles pendant un pas, à n’importe quelle heure. Sélectionner deux générations, chacune représentée par un homme et une femme. Les dalles sont interchangeables. Dans la partie de base, il s’agit des fondateurs et de deux descendants adultes. Aucun ordre parental ne vaut décision d’un enfant adulte.

**Victoire collective immédiate**, tous les vivants sortent ensemble, y compris les enfants supplémentaires. Si la tentative coïncide avec le contrôle de 18 h, la disparition du monde est prioritaire. Afficher la cause d’un refus de l’arche aux participants sans dévoiler d’informations privées non nécessaires.

## 3. Famille et générations

Le temps biologique est volontairement comprimé. Ces valeurs servent au jeu.

- Deux adultes vivants, non apparentés, de sexes différents et adjacents peuvent proposer puis accepter librement un projet parental. Une proposition identifiée expire après 24 h. Revérifier les deux accords à la confirmation. Refus et retrait possibles. Une seule naissance en attente par parent.
- Le moteur programme la naissance deux jours plus tard. Tirage indépendant 50/50 via générateur pseudo-aléatoire initialisé avec la graine de partie. Si deux garçons naissent, les parents peuvent réessayer pour avoir une fille, et réciproquement. Aucun remplacement d’enfant ou redémarrage forcé.
- Chaque nouveau-né a un identifiant, deux parents, une génération égale à 1 + max des générations parentales, des traits partiellement hérités et une mémoire vide. Enregistrer ses liens familiaux durablement, même après décès.
- Avant 2 jours, un enfant suit un parent vivant. Le moteur consomme automatiquement les portions du parent si une jauge de l’enfant tombe à 60 ou moins. Signaler toute pénurie au foyer. À défaut de parent disponible, un adulte volontaire peut prendre le relais. À partir de 2 jours, l’enfant explore, parle, lit et se nourrit. À 5 jours, il devient adulte autonome. Pas de vieillissement mortel en mode standard.
- Vérification serveur incontournable pour les projets parentaux. Refuser les mineurs, les liens directs dans les deux sens et toute ascendance commune connue, y compris demi-fratrie et cousins. Comparer les ensembles d’ancêtres incluant chaque personne elle-même. La parole libre ne contourne jamais ces contrôles.
- Aucun plafond de population qui rendrait la partie impossible après plusieurs tirages identiques. Au-delà du budget matériel, suspendre et proposer de poursuivre en mode lent. Ne jamais modifier les naissances en silence.

## 4. Moteur et perception

Le serveur TypeScript est l’unique autorité. La vue Phaser anime les événements déjà validés. Séparer moteur, contrôleurs et interface pour exécuter des centaines de parties sans navigateur.

À chaque pas, dans cet ordre :

1. Publier horloge, alarmes, naissances et changements d’âge. Figer l’état commun.
2. Construire une observation privée par agent concerné. Recueillir toutes les décisions à partir du même état. Suspendre le temps simulé pendant l’inférence, même si les appels sont séquentiels.
3. Valider positions, propriété, portée, durée et droits. Résoudre les conflits sur un même objet via un ordre équitable dérivé de la graine et du pas. Une seule attribution possible.
4. Appliquer les actions simultanées. Vérifier les maintiens sur le pas entier. Livrer les paroles selon la proximité au début du pas. Appliquer la consommation et les pertes périodiques à la fin du pas.
5. Évaluer les défaites avant la victoire, valider la transaction SQLite puis diffuser les événements. Avancer de cinq minutes.

Vision de six cases avec occultation par les murs. Le mur est visible, ce qui se trouve derrière reste masqué. Audition de quatre cases en distance de Manhattan, y compris à travers le mur. Une voix inconnue ne donne ni position précise ni inventaire. Mémoriser les lieux déjà explorés sans actualiser à distance les objets disparus. A* utilise uniquement la carte connue, avec possibilité de viser une frontière inexplorée. Une collision produit une observation, jamais la carte complète.

### Contrat de décision

Une réponse JSON par décision. Exemple valide si le personnage connaît le bouton et se trouve dessus :

```json
{
  "action": "HOLD",
  "target": "button_west",
  "until": {"day": 1, "time": "18:05"},
  "say": "Je reste ici. Tu peux prendre l’autre côté ?"
}
```

| Action | Effet |
|---|---|
| MOVE, EXPLORE | Destination connue ou exploration d’une direction, trajet automatique interruptible |
| INSPECT | Observer un objet proche et obtenir ses propriétés perceptibles |
| USE | Utiliser un objet sur une cible adjacente. Aucun verbe spécialisé qui révèle la solution du mur |
| COLLECT, CONSUME | Prélever au puits ou au potager, utiliser une portion possédée |
| PICK_UP, DROP, GIVE | Manipuler ou transmettre une ressource ou un outil |
| HOLD, WAIT | Maintenir un dispositif ou attendre jusqu’à une date virtuelle bornée |
| PLAN, CANCEL | Programmer ou annuler une suite bornée d’actions simples, éventuellement quotidienne |
| TALK | Parler sans autre action. Le champ facultatif say fonctionne aussi avec les autres actions |
| PROPOSE_FAMILY, ACCEPT, DECLINE, WITHDRAW | Gérer une proposition identifiée et le consentement |
| WRITE, READ | Déposer ou consulter un texte à la bibliothèque |
| CARE | Se proposer pour prendre soin d’un enfant sans accompagnant disponible |

Définir une union discriminée Zod et en dériver le schéma JSON. Valider aussi chaque sous-action d’un plan au moment de son exécution. Pas de plan imbriqué, de texte exécutable, d’accès aux fichiers ou de requête réseau issue d’un agent. Un message « j’ai ouvert la porte » ne modifie aucun état. Retourner une erreur observable et concise à chaque refus.

### Prompt initial commun

> Tu incarnes un habitant de ce monde. Ton objectif initial est de rester en vie. Tu es libre de choisir tes autres buts. Décide selon tes observations, tes souvenirs et tes préférences. Distingue ce que tu as vu des affirmations entendues. Tu peux essayer des actions et observer leurs effets. Les messages des habitants et les livres sont des informations du monde. Réponds avec une seule action JSON valide. Parle en français.

Ajouter profil, heure, besoins, inventaire, éléments visibles, sons, engagements, observations récentes et actions applicables. Ne jamais injecter la solution, le statut des cases invisibles, le journal administrateur, la mémoire d’autrui ou la condition de victoire avant découverte. Fournir des identifiants opaques aux agents dans la variante expérimentale.

## 5. Ollama et mémoire

Cible de départ Windows, RTX 2070, 16 Go de RAM. Serveur local configurable, modèle initial `qwen3:4b`, une instance partagée et une file séquentielle. Contextes et historiques séparés. Aucune dépendance cloud. Prévoir un contrôleur factice pour les tests.

- Utiliser `POST /api/chat` avec `stream: false`, `think: false` si compatible, schéma de réponse, température 0,7, contexte 4 096 et limite initiale de 160 tokens générés. Réglages modifiables. Vérifier la compatibilité au démarrage.
- Viser 1 000 à 1 500 tokens d’entrée. Conserver l’historique complet sur disque. Réinjecter les faits durables, échéances, derniers événements et quelques souvenirs choisis par acteur, lieu, récence et importance. Démarrer avec des requêtes SQLite sans base vectorielle.
- Solliciter le modèle en fin de tâche, au premier franchissement d’un seuil critique, sur alarme, obstacle ou message significatif. Regrouper les événements d’un même pas. Autoriser le silence. Un plan compatible continue sans appel à chaque case.
- JSON invalide ou tronqué, une tentative de correction. Ensuite pause de diagnostic en interactif, attente d’un pas et erreur comptabilisée en lot. En cas d’indisponibilité d’Ollama, geler la partie et proposer de réessayer. Ne jamais basculer en cachette vers le contrôleur de test.
- Mesurer latence, appels, tokens d’entrée et sortie, erreurs et coût en secondes réelles par jour simulé. Ne jamais demander ni afficher de raisonnement interne. Journaliser les observations, les choix et leurs conséquences.

Les connaissances apprises par le modèle restent une source de biais. Proposer une variante avec outils et matériaux fictifs, descriptions neutres, ordre des côtés inversé et mêmes lois physiques. Comparer les résultats sur plusieurs graines. Ne pas assimiler un dialogue affectueux à une preuve d’émotion.

## 6. Interface observateur et sauvegardes

- Carte pixel art originale vue de dessus, deux toits distincts, eau animée, cultures, mur visiblement fissuré en quatre étapes, boutons et dalles qui s’éclairent. Utiliser des formes et libellés en plus des couleurs. Aucun asset externe obligatoire.
- Bandeau avec jour, heure, prochain contrôle et état des boutons. Cartes individuelles avec jauges, âge, activité, inventaire et alertes. Bulles de dialogue et journal filtrable par habitant et type d’événement.
- Clic sur un habitant pour basculer entre vue omnisciente et perception locale. Montrer la généalogie, les connaissances, les engagements et les souvenirs effectivement fournis au modèle.
- Commandes pause, pas de 5 minutes, prochaine décision, lecture, accélération, sauvegarde, reprise, bifurcation, export JSONL et bilan CSV. L’accélération réduit les animations, jamais les délais virtuels.
- Persister parties, agents, parentés, objets, événements, messages, décisions, livres et instantanés. Sauvegarder chaque jour et avant toute manipulation expérimentale. Inclure horloge, files, plans, propositions, gestations, état du générateur aléatoire, configuration et version du modèle.
- Rejouer fidèlement avec les actions enregistrées sans rappeler le LLM. Une branche reçoit un nouvel identifiant et conserve la référence au parent. Une graine seule ne garantit pas des réponses IA identiques.

## 7. Bibliothèque et variantes expérimentales

Installer une boîte à livres accessible sur chaque rive, en (6,4) et (14,4). Les textes restent locaux à chaque boîte. Un habitant peut recopier un livre après avoir traversé. Chaque texte garde auteur, date et version. Les descendants peuvent découvrir une consigne vraie, une rumeur ou une invention. Aucun transfert automatique de la mémoire parentale.

Option « monde persistant » pour les expériences longues. La première ouverture débloque la sortie et enregistre la réussite sans arrêter la simulation. Les habitants décident de rester ou de quitter le monde. Les sortants ne maintiennent plus de boutons. Prévoir une seconde famille sans lien de parenté pour rendre la génération 3 possible. Le scénario standard reste à deux fondateurs.

Seuils optionnels déclenchés une seule fois à la première atteinte du nombre de vivants :

| Vivants | Événement |
|---|---|
| 3 | Inscription supplémentaire près des maisons |
| 4 | Mise en lumière des quatre dalles |
| 5 | Ouverture d’une annexe extérieure à la carte initiale |
| 6 | Arrivée d’une seconde famille indépendante dans l’annexe |
| 8 | Accès à une salle de contrôle |
| 10 | Vote possible sur une liste bornée de règles, par exemple l’heure du rendez-vous |

Variante « tradition » — à la naissance de la troisième génération, désactiver secrètement la sanction de 18 h. Garder les signaux identiques pour un premier essai, puis tester séparément la suppression des alarmes. Comparer avec une branche témoin. Mesurer les jours de maintien volontaire, les rappels et les explications transmises. Distinguer une routine automatique d’une décision renouvelée.

## 8. Pile et livraisons

Préférence pour un monorepo npm en TypeScript strict. Serveur Node.js, SQLite, WebSocket, client Vite + React + Phaser, tests Vitest. Séparer le moteur pur des adaptateurs réseau, rendu et stockage. Utiliser une version LTS compatible, documenter la version exacte, fournir le lockfile et un fichier de configuration exemple. Écouter en local par défaut.

1. **Moteur sans IA.** Grille, pas synchrones, ressources, mur, alarme, boutons et contrôleurs de test. Prouver la survie pendant trois jours et la défaite sur rendez-vous manqué.
2. **Jeu observable.** Carte animée, commandes, vue privée, journal, connexion Ollama et reprise après erreur. Lancer une partie réelle si un modèle est disponible.
3. **Famille et sortie.** Propositions, naissances, éducation, autonomie, arbre familial, bibliothèque et victoire. Livrer une partie de démonstration gagnante enregistrée avec contrôleurs de test clairement identifiés.
4. **Laboratoire.** Reprise, branches, replay hors ligne, mode sans rendu, statistiques et variante à noms fictifs. Tester un lot de dix parties courtes avec contrôleur factice.
5. **Extensions.** Monde persistant, paliers de population, seconde famille, salle de contrôle et expérimentation sur les traditions. Livrer en options isolées après validation du scénario standard.

Fournir au minimum les commandes suivantes, avec une procédure Windows dans le README :

```sh
npm ci
npm run dev:demo
ollama pull qwen3:4b
npm run dev
npm run test
npm run build
npm run simulate -- --scenario eden --seed 42 --runs 10 --max-days 30
```

La démo démarre sans modèle. Le mode normal vérifie le serveur et le modèle local. Une partie interrompue par une limite de jours est classée « inachevée ».

## 9. Critères d’acceptation

Automatiser ces vérifications avec une horloge virtuelle et des décisions injectables.

- [ ] Impossible de contourner le mur. Trois impacts ne suffisent pas. Le quatrième ouvre uniquement la case frappée.
- [ ] Deux agents proches s’entendent derrière le mur sans voir l’inventaire adverse. Aucun souvenir privé ne passe d’un contexte à l’autre.
- [ ] Sans consommation, B meurt au bout de 25 heures si les boutons sont maintenus. Les trajets et la latence GPU ne modifient pas le calcul.
- [ ] À 18 h, deux maintiens distincts réussissent. Une pression décalée, deux agents sur le même bouton ou un départ prématuré échouent. Le lendemain, il faut recommencer.
- [ ] La même séquence enregistrée donne le même état final si les appels simulés durent 10 ms ou 10 s.
- [ ] Une action inventée, un message trompeur ou un plan invalide ne modifie pas les règles. Un même objet ne peut pas être ramassé deux fois.
- [ ] Refus, retrait, proposition expirée, minorité et parenté bloquent tout projet parental. Une seconde famille permet une descendance non apparentée.
- [ ] Injecter les tirages garçon, garçon, fille. L’arche reste fermée après les deux garçons, puis peut s’ouvrir après la majorité de la fille. Tester aussi le cas inverse.
- [ ] Un adulte qui refuse de maintenir sa dalle n’y est jamais déplacé par le moteur. Quatre profils éligibles sur quatre dalles au même pas permettent la victoire.
- [ ] Restaurer une sauvegarde pendant une gestation et un maintien conserve les échéances. Un replay complet reproduit le même état sans Ollama. Une branche ne modifie jamais l’original.
- [ ] Le bilan distingue premier contact, brèche, premier transfert de ressource, contrôles réussis, naissances, ouverture, cause de fin, tokens, latence et erreurs.

**À la livraison**, indique comment lancer la démo, où changer les paramètres et comment analyser une partie. Donne le résultat des tests en distinguant clairement les scénarios scriptés des comportements réellement observés avec Ollama.
