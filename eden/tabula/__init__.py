"""Tabula Rasa : un modèle seul face à un fichier texte vide, avec une seule phrase (« Tu peux écrire. »).

Chaque itération est un appel indépendant : aucun historique de conversation, aucun compteur visible,
aucun résumé, aucun garde-fou contre les répétitions. Sa seule mémoire est ce qu'il écrit dans le fichier.
Tout le reste (réponses brutes, actions, tailles) est enregistré à part, invisible pour lui.
"""
