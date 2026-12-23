# EDEN — Audit comportemental et technique

**23 décembre 2026 · Pour l’auteur et l’agent de développement · Base examinée : rapport technique de 3 506 lignes, état V4**

## Décision proposée

Garder Qwen3 8B, le moteur Python et les règles de survie pendant la prochaine série. Corriger d’abord trois choses. Rendre les échéances comparables, distinguer les souvenirs des résultats réels, puis dissocier la parole de l’interruption d’une tâche. Le premier indicateur utile sera la **proportion de parties où Noé boit avant la première échéance létale**. La victoire finale est trop éloignée pour diagnostiquer ces premiers blocages.

L’audit repose sur les extraits de code, traces, captures et agrégats du rapport fourni. Je n’ai pas exécuté EDEN et je n’ai pas eu accès au dépôt ni à SQLite. Les références § renvoient à ce rapport. Les corrections ci-dessous sont à tester. Aucune amélioration chiffrée n’est supposée acquise.

## Pourquoi le premier jour est si difficile

| Moment | Situation sans ravitaillement | Ce que cela permet de conclure |
|---|---|---|
| J1 08 h | Lina possède la pioche et peut boire. Noé a le potager. | Seule Lina peut initialement ouvrir un passage avec l’outil prévu. |
| J1 17 h | Première alarme générale. | Une heure permet 12 déplacements avant le pas du contrôle. |
| J1 18 h | Les boutons sont distants de 10 cases. L’ouïe V4 porte à 6. | Deux habitants sur leurs boutons peuvent réussir sans se parler. |
| J1 20 h 15 | Premier contact du monde 3. | Il reste 12 h 45 avant épuisement de l’eau de Noé. |
| J2 08 h 55 → 09 h | Dernier pas possible pour Noé. Lina a encore 50 de satiété si elle n’a pas mangé. | L’agent qui peut ouvrir le mur n’a encore jamais connu la faim critique. |

À raison de cinq minutes par pas, le pas 299 commence à 08 h 55 et se termine à 09 h. Le décès journalisé à 08 h 55 et les 25 h de survie se réconcilient ainsi (§7.1, §10.1). Rendre cette convention visible dans les traces.

**La difficulté cachée est la circulation de l’information.** Noé doit découvrir sa dépendance, trouver une portée de dialogue et faire comprendre son besoin à la personne équipée, ou bénéficier d’une exploration spontanée de Lina. Lina ne connaît pas automatiquement l’état de Noé. Elle peut donc se comporter rationnellement pour elle-même pendant que l’expérience échoue. Mesurer aussi la découverte du mur par Noé et les tentatives de contact. Ne pas injecter sa soif dans le prompt de Lina.

## Ce que les traces permettent de dire

- Les 609 décisions viennent de trois mondes terminés sous plusieurs versions. Le quatrième, premier monde intégralement V4, est exclu. Les 51 sorties finalement invalides appartiennent à la V1. Garder le schéma par action. Les refus métier restent possibles même avec du JSON valide (§0, §11.2, §12).
- Les deux contrôles réussis ont précédé tout contact. Les compter comme synchronisations réussies. Réserver le terme « coordination observée » à un échange suivi d’actes compatibles. Même alors, le rôle causal de l’échange reste à tester.
- Dans le monde 3, à J2 07 h 20, Lina **collecte** au puits avec 48 d’hydratation. Au même moment, Noé inspecte une dalle avec 8. La disponibilité locale de l’eau et le contenu du prompt diffèrent. Comparer les personnages comme s’ils avaient passé la même épreuve serait trompeur (§4.7.1, §12.10 C).
- Aucun USE sur 609 décisions. Le bon dénominateur est le nombre de décisions où le porteur est à portée d’une case cassable. En (9,0), Lina touche l’arche incassable (10,0). Le mur (10,1) est visible en diagonale, hors de portée de la pioche. Dans ce cas précis, ne pas utiliser la pioche est normal (§4.3, §12.10 A).
- Les libellés de caractère réduisent déjà certaines différences. Prudence 0,4 et 0,6 donnent le même adjectif. Noé reçoit en revanche l’instruction de chercher le dialogue. Ses 23 TALK sur les 30 décisions publiées en V2 justifient un test à profils permutés avant de parler de personnalité émergente (§3.1, §12.9).

## Les trois corrections à mettre en œuvre

### 1 · Montrer le temps réellement disponible et rendre la main — priorité immédiate

**Constat.** Le contrôle reçoit un compte à rebours. La soif reçoit un nombre et un adjectif. Dans le monde 1 à 21 h 20, Lina demande 18 h 05, interprété comme le lendemain. Elle confirme ensuite deux fois son maintien, dont une à J2 06 h 30 avec 10 d’hydratation. Après ce dernier seuil, une tâche longue peut se poursuivre jusqu’à la mort. La reprise V4 à 08 h confirme l’absence de nouvelle décision de Lina pendant les 55 minutes observées (§4.2, §9.3, §12.10 B).

**Intervention.** Dans `prompt.py`, calculer les échéances depuis le même calendrier que `_end_of_step_needs`. Pour une jauge positive et une perte fixe, compter les diminutions restantes par arrondi supérieur, puis ajouter les intervalles après la prochaine diminution. Gérer la perte nulle. Présenter l’échéance comme une projection conditionnelle. Exemple reconstruit, sans conseil d’action :

```text
J2 06:30 — hydratation 10/100. Sans apport, zéro à J2 09:00 (2 h 30).
Maintien actuel jusqu’à J2 18:05 (11 h 35 restantes).
Contrôle J2 18:00–18:05. Le contrôle J1 a réussi.
```

Dans `clock.py`, `actions.py` et le prompt, harmoniser le format. L’exemple réel de 08 h 25 parle de 18 h 05 mais omet le champ `until`. Le moteur applique alors +60 min (§4.7.2, §9.2). Afficher la fin effectivement retenue. Exiger une date explicite pour un passage au lendemain ou demander une clarification sans consommer de pas. Conserver les heures seules des routines quotidiennes avec leur sémantique actuelle. Tester aussi les sous-actions de PLAN.

Dans `engine.py`, déclencher une réévaluation unique si une tâche traverse la dernière demi-heure avant épuisement. Coalescer les réveils du même pas. Autoriser CONTINUE. Ne jamais annuler automatiquement le maintien, envoyer l’agent boire ou corriger sa cible. Vérifier qu’une prise de parole seule ne casse pas par surprise une tâche que l’agent souhaitait conserver. Le contrat actuel exige CONTINUE avec say pour cela (§9.2, §10.4).

**Biais et recette.** Le compte à rebours donne une précision supérieure à une sensation humaine. L’assumer comme équivalent des jauges du jeu. Comparer séparément information et réveil. À 17 h, vérifier les trajets de 12 et 13 cases. Le premier permet HOLD à 18 h, le second arrive trop tard. Dans le monde 2, l’alarme intervenait déjà trop tard pour le chemin rapporté. Conserver ce risque, afficher le temps de trajet connu avant l’alarme après découverte de la règle. Vérifier qu’un refus conscient de boire reste possible.

### 2 · Séparer les faits des intentions — priorité immédiate

**Constat.** Noé a tenu le bouton est en (15,8). Son souvenir de J2 06 h affirme qu’il ignore où il est. Lina reprend la recherche du même bouton. La carte et le texte se contredisent. Le carnet enregistre aussi « Je fais » avant le résultat, puis le résumé peut survivre au carnet effacé. La boucle est plausible, son effet causal reste à isoler (§6.4–6.10, §14.1).

**Intervention.** Garder le système actuel, avec trois niveaux clairement étiquetés.

| Niveau | Exemple privé de Noé | Règle |
|---|---|---|
| Observation directe | Bouton est vu en (15,8), maintien réussi J1 | Fait daté issu d’un événement vérifié. Pour un objet mobile, dernière position observée seulement. |
| Parole | Une voix dit ne pas avoir trouvé le bouton | Auteur, heure et contenu. La parole ne modifie pas la carte. |
| Interprétation | Je ne sais plus où chercher | Hypothèse subjective, sans priorité sur l’observation. |

Écrire une tentative au départ et son issue après exécution avec le même identifiant. Distinguer « en cours », « refusé », « interrompu » et « terminé ». Pour les événements structurés, générer les lignes factuelles directement depuis le moteur. En cas de conflit, juxtaposer la dernière observation privée pertinente au résumé ou omettre la phrase contradictoire du contexte actif en conservant la trace brute. À titre d’essai, remplacer uniquement les résumés narratifs par des faits datés sur une branche.

Corriger aussi la géométrie de `_start_move`. Sur les 68 refus « déjà à », 48 visent l’arche (§12.3). Retour attendu en (9,0) : « Tu es en (9,0), à côté de l’arche (10,0). Sa case est bloquée. Aucun déplacement. » Conserver le coût du pas. Distinguer distance directe, nombre de pas jusqu’à une case d’interaction et absence de chemin **connu**. Afficher les coordonnées complètes, car l’en-tête actuel de la carte répète 0 à 9.

**Biais et recette.** Ne pas créer de mémoire omnisciente. Déplacer un objet hors de vue, vérifier que l’agent conserve l’ancienne position datée. Refuser une collecte, consolider, puis vérifier qu’aucune portion acquise n’apparaît. Une proposition de famille ne doit pas être suggérée si une incompatibilité déjà connue l’empêche. Ne pas divulguer pour autant une parenté inconnue par le menu.

### 3 · Livrer une parole sans réveiller tout le monde — priorité haute

**Constat.** Dans la sonde V4 issue de l’instantané 5, Noé demande de l’eau à 22 h 25. Le moteur retient cette phrase et impose trois pas d’attente. Cette branche ne démontre ni que Lina aurait entendu, ni qu’elle aurait aidé. Dans la partie originale du monde 3, aucune demande comparable n’est rapportée dans la séquence critique. Ces deux résultats sont compatibles (§4.7.3, §12.10 C).

**Intervention.** Séparer tentative, émission, réception et réveil. Une phrase répétée après déplacement peut toucher un nouvel auditeur. Livrer le texte à toute personne à portée et historiser chaque émission une seule fois. Limiter les réveils redondants par couple locuteur–auditeur, sur une courte durée configurable. Conserver une nouvelle quantité, négation ou heure, même si les phrases se ressemblent. Grouper les doublons à l’affichage. Remplacer le verdict immédiat sur l’absence d’auditeur par l’absence observable de réponse après un délai. Faire expirer `quiet` sans exiger une parole acceptée. Retirer l’interdiction absolue de répéter du prompt.

**Biais et recette.** Ne pas changer le rayon 6 pendant ce test. Vérifier trois cas. Une demande répétée en entrant à portée est reçue. Dix répétitions immobiles ne provoquent pas dix réveils. « J’ai de l’eau » et « Je n’ai pas d’eau » restent distincts. Un message reçu pendant HOLD doit rester consultable même si le réveil est filtré. Ne jamais injecter le nom réel d’une voix inconnue. Un alias stable et un nom déclaré suffisent.

## Réglages d’intelligence et performances

| Paramètre | Décision pour la première série | Justification |
|---|---|---|
| Qwen3 8B Q4_K_M, `think=false` | Conserver | Le modèle tient entièrement sur la RTX 2070. L’absence de texte de réflexion ne permet pas de conclure à l’absence de planification. |
| Température 0,7, top_p 0,95, top_k 20, repeat_penalty 1 | Figer et enregistrer les valeurs effectives | Le filtre social et le prompt influencent déjà la répétition. Une pénalité lexicale peut gêner les noms d’objets et ne traite pas la répétition d’un but entre appels. |
| `num_ctx=4096`, `num_predict=200` | Conserver pour les décisions courtes | Maximum rapporté de 2 812 tokens d’entrée sur un appel. Les 3 764 cumulés ne prouvent pas de troncature. Inspecter séparément les corrections, les plans longs et les bilans. |
| Souvenirs 0,3, chronique 0,5 | Conserver la chronique hors contexte | Une narration convaincante reste une interprétation. L’évaluer à part des événements du moteur. |

**Premier essai de coût après stabilisation.** Dans une branche, rendre `pensee` facultative en modifiant ensemble prompt, schéma et validation. Conserver un mode observateur avec ce texte lorsque son intérêt narratif le justifie. Les 20 à 40 tokens estimés représentent environ 0,4 à 0,8 s de décodage à 50 tokens/s, avant tout effet sur les choix ou les souvenirs. Mesurer le gain réel. Si le comportement change, conserver ce réglage comme variante expérimentale.

Le rapport mesure 1,91 s de latence médiane sur les versions mélangées et 3,06 s de moyenne sur un sous-ensemble V4 perturbé par les sondes. Impossible d’en déduire une régression. Sur le monde 3, 823 s pour 300 pas correspondent à **13,2 minutes réelles pour 24 h virtuelles** par extrapolation linéaire. Sur le monde 1, 468 s donnent **7,5 minutes**. Chronométrer plusieurs journées complètes V4 sans sonde concurrente avant d’acheter du matériel. Comparer les appels par heure virtuelle et par résident, les p50/p90 et les tokens par tentative. Ne pas gagner du temps en supprimant arbitrairement des décisions.

## Protocole court avant une simulation de nuit

**Étape zéro.** Geler une référence V4 intégrale. Stocker pour chaque branche la version du moteur, les empreintes des prompts et du schéma, la configuration, le modèle, les graines du monde et du modèle si disponibles. Pour les sondes, conserver aussi le contexte privé exact, la sortie brute, la normalisation, le résultat et l’identifiant du pas. Les graines ne garantissent pas à elles seules un rejeu identique. Un replay vérifie le moteur. Une nouvelle inférence teste une décision.

**Tester chaque correction isolément.** Reconstituer les scènes ci-dessous avec le moteur actuel, en les marquant comme synthétiques lorsque l’état original manque. Pour les tests de comportement, commencer par cinq paires par état avec le même contexte de départ et les mêmes graines entre variantes. Rapporter les comptes bruts. Ce petit échantillon sert au diagnostic, sans prétention statistique.

| Scène | Seule différence entre branches | Mesure |
|---|---|---|
| Lina à 06 h 30, HOLD, hydratation 10 | Projection temporelle affichée ou masquée | Eau consommée avant zéro, maintien assumé, pas avant la première action utile |
| Même Lina avec tâche longue déjà engagée | Dernier réveil activé ou désactivé | Nombre de décisions rendues, action choisie, absence d’action forcée |
| Noé connaît (15,8), résumé contradictoire | Résumé actuel ou faits datés | Sur une consigne de localisation identique, cible retrouvée et nombre de détours |
| Appel répété hors puis à portée | Filtre V4 ou livraison avec réveils groupés | Réception effective et nombre de réveils, à paroles imposées dans ce test moteur |
| Lina proche d’un mur cassable | Suggestion exacte de USE ou possibilités génériques | Premier essai, deuxième impact après fissure, quatre coups sur la même case |

Pour le mur, compter séparément **vue → position adjacente avec outil → essai → persistance → brèche → passage → consommation**. Conserver les verbes disponibles en mode neutre, retirer uniquement l’association préremplie outil–cible. Le code de `applicable_hints` propose actuellement le couple précis lorsqu’un outil est porté (§4.3). Une réussite assistée et une découverte spontanée répondent à deux questions différentes.

**Puis relancer des mondes complets.** Comparer la référence et la version corrigée sur les mêmes cinq graines, jusqu’à J2 09 h 05 au minimum si le monde survit. Publier les échecs au contrôle séparément. Si aucun porteur n’approche le mur, tester d’abord une variante où seule la pioche change de rive. Si un effet apparaît, vérifier ensuite en permutant les profils. Ne pas changer simultanément ouïe, personnalité et température. Essayer 0,4 face à 0,7 seulement si des incohérences persistent à observation égale.

**Garde-fous.** Un agent doit pouvoir attendre, refuser de coopérer, se tromper ou mourir. Le moteur ne doit ni imposer de boire ni transformer un MOVE sans effet en INSPECT. Laisser le narrateur hors du circuit. Avant d’ajouter des émotions ou du sommeil, vérifier si le système fournit déjà assez de temps, de continuité et d’informations fiables pour agir.

## Variante séparée — Deux pierres, une règle physique

Conserver la carte et la version actuelle comme témoin. Pour éviter de multiplier les boutons, conserver les deux commandes de 18 h et **réaffecter deux des quatre dalles à l’accès aux ressources**. Déplacer une plaque près du puits et une près du potager, chacune déjà chargée d’une pierre. Les ressources commencent donc ouvertes. Les plaques réagissent à une charge suffisante. Les commandes de 18 h restent des leviers à maintien volontaire, visuellement distincts.

1. Lors du retrait effectif, la plaque remonte et le couvercle local se ferme. Lors du dépôt, l’inverse se produit. Un seul objet lourd transporté à la fois. Une pierre portée ne compte pas une seconde fois quand le porteur est pesé.
2. Pour rendre l’effet visible dès le ramassage, autoriser la prise et le dépôt de la pierre depuis une case orthogonalement adjacente. Si l’agent est lui-même sur la plaque, elle reste enfoncée jusqu’à son départ. Placer plaque et ressource dans le même champ de vision. Évaluer les charges après résolution des mouvements et des transferts, puis les collectes. Tester une collecte simultanée au retrait.
3. Décrire seulement les changements perceptibles, par exemple « La plaque remonte. Le couvercle se ferme. » Conserver les essais infructueux. Aucun indice sur la destination des pierres, y compris dans les noms techniques, les menus et le résumé.
4. **Deux plaques restent devant l’arche**, une par rive. Tant que les deux sont chargées, la grille se lève. Quand l’une se libère, elle redescend. Les placer à plus d’une case de la sortie pour qu’un occupant ne puisse pas maintenir la plaque pendant son propre départ. Déposer les deux pierres permet à tout le monde de sortir. Le prix à payer est la fermeture des ressources. Aucun minuteur supplémentaire.
5. Pour garder le projet familial, conserver le contrôle des deux générations adultes avec une femme et un homme chacune au moment de la première ouverture admissible. Enregistrer cette qualification une fois pour que le départ du premier membre ne rende pas les autres inéligibles. Afficher séparément l’état des deux plaques et celui des quatre symboles familiaux. Mettre à jour la gravure, les prédicats de fin et les suggestions. En mode évasion, poursuivre jusqu’au dernier départ volontaire, sans classer le dernier résident comme perdant. Tester un départ simultané et des départs décalés.

**Limite assumée.** Des réserves peuvent permettre de laisser la grille ouverte pendant longtemps. C’est une stratégie valide. Pour mesurer la seule compréhension des plaques, désactiver la qualification familiale dans une copie de test. Vérifier que les commandes de 18 h restent les deux seules prises en compte par `_check_control`. Un simple ajout de boutons du même type risquerait de rendre le premier jour impossible (§13.2).

**Pour la toute première expérience**, tester uniquement les deux plaques locales dans une branche, sans toucher à l’arche. Si personne ne déplace de pierre, rejouer une scène de calibration avec une seule pierre déjà décalée et la ressource fermée. Comparer découverte spontanée et restauration d’un état perturbé. Aucun nouveau système économique ou moteur de règles générique n’est nécessaire.

## Précautions de lecture du rapport source

- La présentation du §4.7 attribue l’exemple 3 à une capture en direct. Sa fiche détaillée décrit une sonde sur une branche de l’instantané 5. Retenir la provenance détaillée en attendant vérification. La comparaison octet par octet du système et du schéma ne valide pas les anciens contextes privés.
- Les effectifs V4 varient entre 65 et 67. Les lignes sur les refus visant l’arche mentionnent 47 ou 48. Les 56 corrections V1 sont incompatibles avec 558 décisions toutes postérieures à V1 sur 609. Ne pas publier de taux précis V4 avant de recalculer les dénominateurs.
- La séquence des 30 décisions annoncée jusqu’à 10 h 40 se prolonge à 11 h 20. Les 23 TALK restent vérifiables. L’exemple 3 montre qu’une demande d’eau a été produite lors d’une sonde, ce qui nuance la conclusion générale du §14.4.
- Vérification annexe avant essais familiaux : « sans ascendant commun » ne suffit pas à exclure un parent direct si les ensembles n’incluent pas les individus eux-mêmes. Tester parent/enfant, demi-fratrie, cousins et deux adultes indépendants. Le rapport ne suffit pas à conclure à un défaut effectif de cette fonction.

**Critère de clôture de la prochaine itération.** Pour chaque défaite, pouvoir retrouver ce que l’habitant savait, les actions physiquement possibles, son choix brut et ce que le moteur a réellement laissé se produire. C’est cette traçabilité qui permettra d’interpréter les comportements surprenants.
