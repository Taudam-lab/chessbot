# LMR apprise sur données : meilleure hors ligne, mais la mesure ne prédit pas les matchs

- **Date** : 23/12/2026
- **Type** : Résultat
- **Statut** : Non concluante (arrêtée avant intégration au moteur, aucun match)
- **Branche / commit** : `lmr-apprise` sur `55b1830`, non commitée (dossier `chessbot-lmr-apprise`)
- **Version concernée** : aucune (moteur de la `v39`)

## Contexte

Remplacer les seuils de la LMR (1 demi-coup dès le 5e coup, 2 dès le 10e) par un petit modèle appris sur des
réductions vérifiées. Critère fixé avant l'essai : continuer seulement si le modèle tire parti d'informations que la
LMR logarithmique, rejetée en match, n'utilise pas.

## Décision / résultat

Moteur v39 avec `net23-512-s8`, sur 343 positions de la gen 3 (|score| ≤ 400 cp), profondeur 13. Sur un échantillon
de coups calmes : réduction tirée au hasard de 0 à 3, puis recherche complète. 1 528 452 cas, 115 positions gardées
pour le test. Raté = le sondage réduit reste sous alpha alors que la recherche complète le dépasse. Prix d'un raté
réglé par profondeur pour viser le même coût que la règle actuelle. Intervalles à 95 %, par bootstrap sur les positions.

| Règle, par rapport à l'actuelle | Coût en nœuds | Ratés |
|---|---|---|
| Modèle, informations de la LMR log seulement | ×0,903 [0,837 ; 0,976] | ×0,712 [0,556 ; 0,911] |
| Modèle, avec 21 entrées de plus (marge à alpha, SEE, pièce, table…) | ×0,912 [0,836 ; 0,990] | ×0,734 [0,582 ; 0,902] |
| `LMR_LOG=1`, valeurs du SPSA (−4 Elo [−16 ; +7] en match) | ×0,831 [0,765 ; 0,904] | ×0,939 [0,761 ; 1,166] |

Sans `-DLMR_SAMPLES`, la recherche est identique à la v39 (5 392 901 nœuds sur 12 positions).

## Lecture honnête

- Les informations en plus n'apportent rien de visible : le critère n'est pas rempli.
- La formule logarithmique paraît nettement moins chère ici, à ratés comparables, alors qu'elle n'a rien gagné en
  match : cette mesure ne suffit pas à prédire un gain d'Elo.
- Limites : coups isolés (l'effet d'une règle sur tout l'arbre n'est pas mesuré), réduction plafonnée à 3, profondeur
  13, historiques vides au début de chaque position, table partagée avec les sondages. Peu de ratés au-delà de la
  profondeur 8 : intervalles très larges.

## Conséquences et suite

- Pas d'intégration ni de match. L'outil de collecte reste sur la branche.
- Un modèle plus riche n'aurait d'intérêt qu'avec une mesure sur l'arbre entier.

## Liens

- Fichiers (branche) : `engine/src/search.cpp`, `engine/src/tool_main.cpp` (`tool lmr-samples`), `tools/lmr_learn.py`,
  `data/lmr/resultat.txt`
- Fiches liées : [LMR logarithmique](2026-12-13-lmr-logarithmique.md), [LMR à la racine](2026-12-22-lmr-racine.md)
