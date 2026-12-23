# Vérification du livre d'ouvertures : 45 coups perdants sur les lignes contrôlées, livre corrigé déployé (image v40)

- **Date** : 23/12/2026
- **Type** : Décision + résultat
- **Statut** : Retenue (déployée sans match)
- **Branche / commit** : `nnue` @ `55b1830`, aucun changement de code
- **Version concernée** : livre de la v39 (`lichess-bot-service/book.bin`, 43 262 positions), moteur v39

## Contexte

En `best_move`, le bot joue toujours le coup le plus populaire du livre, sans réfléchir : une erreur s'y répète à
chaque partie. On cherche ces erreurs.

## Décision / résultat

1. Positions que le bot peut atteindre avec son coup préféré : 3 727. Fréquences estimées d'après les poids du livre.
2. Tri par le moteur v39 (1,5 s par recherche, portable) des 2 000 plus fréquentes (99,4 % du total) : même coup
   dans 1 236 cas, 203 suspects à 20 centipions ou plus.
3. Arbitre : évaluations Stockfish publiques de Lichess après chaque coup, sur les suspects et les 300 positions les
   plus fréquentes (472 positions jugées, profondeur 20 au moins exigée).

| Perte selon Stockfish | Coups du livre | Fréquence, Blancs | Fréquence, Noirs |
|---|---|---|---|
| ≥ 20 cp | 45 | 4,17 % | 5,95 % |
| ≥ 30 cp | 22 | 1,15 % | 0,77 % |
| ≥ 50 cp | 8 | 0,44 % | 0,29 % |

- Sur les 300 positions les plus fréquentes : 4 pertes ≥ 20 cp, aucune ≥ 30.
- 125 des 198 suspects jugés perdent moins de 10 cp : le moteur critique à tort plus souvent que le livre ne se trompe.
- Pire coup : 1.d4 Cf6 2.Ff4 d5 3.e3 c5 4.dxc5 e6 5.b4 a5 6.c3 axb4 7.cxb4 **b6** (−213, contre −72 après Fe7).

Livre corrigé `data/book-corrige.bin` : 50 coups remplacés, les 45 ci-dessus et 5 trouvés dans les 91 positions
nouvelles où menaient les corrections.

## Lecture honnête

- Perte moyenne due à ces 45 coups : 1,5 cp par partie. Gain en Elo non mesuré, sans doute invisible en arène.
- Les positions rares que le moteur n'a pas jugées suspectes n'ont pas été soumises à Stockfish.
- La vérification à 10 s par position, interrompue par des dépassements de délai puis arrêtée, n'a pas servi à trancher.

## Conséquences et suite

Déployé le 23/12/2026 à 11:16 UTC, image `v40`, tag `v25-livre-corrige`, à la demande de l'utilisateur. Retour arrière :
image `v39`. Vérification à refaire après chaque reconstruction du livre.

## Liens

- Liste des corrections : `data/book-corrections.json` ; scripts : `data/book-verif/` (hors git)
- `tools/build_book.py`, `tools/book_prefer.py`
