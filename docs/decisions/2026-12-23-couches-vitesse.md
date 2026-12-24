# Couches supplémentaires dans le réseau : erreur −2,9 %, vitesse −16 %, +4 Elo [−5 ; +13] sans verdict

- **Date** : 23/12/2026
- **Type** : Résultat
- **Statut** : En test (premier match sans verdict, suite en cours sur le moteur de la `v42`)
- **Branche / commit** : `couches` sur `55b1830`, non commitée (dossier `chessbot-couches`)
- **Version concernée** : aucune (moteur de la `v39`)

## Contexte

Idée R2 du carnet : remplacer la sortie linéaire `512×2 → 1` par `512×2 → 16 → 32 → 1` (8 jeux de couches selon le
nombre de pièces). Avant de payer un entraînement, on mesure le coût en vitesse. Limite fixée avant l'essai : 20 %.

## Décision / résultat

Couches codées en AVX2 avec des poids au hasard : produit deux à deux des neurones de chaque camp, couche de 16 en
int8 qui saute les groupes d'entrées nuls, puis 16 (x et x²) → 32 → 1 en flottants. Résultat calculé puis ignoré : la
recherche est identique, seul le temps change. Conforme au calcul simple sur 519 385 évals (0 écart).

119 positions, profondeur 9, portable, meilleur temps de 5 passes, IC 95 % (bootstrap sur les positions) :

| Configuration | Temps |
|---|---|
| Nouvelles couches en plus de la sortie actuelle | ×1,158 [1,146 ; 1,171] |
| Sortie actuelle calculée deux fois | ×1,076 [1,062 ; 1,089] |
| **Nouvelles couches à la place de la sortie actuelle** (déduit) | **×1,083 [1,073 ; 1,093]** (−8 % de n/s) |
| Pareil, sans sauter les zéros (pire cas) | ×1,239 [1,228 ; 1,251] (−19 % de n/s) |

## Suite du 23/12 : vrais réseaux, mini-entraînements

Entraînement (`--layers`), format de fichier version 3 et calcul du moteur écrits, tout en entiers. Moteur et
`--check` Python : scores identiques sur 3 000 positions (AVX2 et version simple). `net23` et `net2` : évals identiques à la
v39 ; recherche identique avec `net23` (119 positions, profondeur 9).

Trois réseaux 512, 8 tranches, 1,5 M positions de la gen 1, 3 époques, sur le portable :

| Réseau | Erreur d'entraînement | Validation | Groupes d'entrées non nuls | Sortie | n/s (profondeur 8) |
|---|---|---|---|---|---|
| Actuel (sortie linéaire) | 0,01096 | 0,01290 | – | 64 ns | 2,255 M |
| Couches | 0,01020 | 0,01318 | 99,8 % | 224 ns | 1,872 M (−17 %) |
| Couches, `--sparsity 0.02` | 0,00919 | 0,01386 | 89,2 % | 210 ns | 1,877 M (−17 %) |

**Le −8 % ci-dessus est donc trop optimiste** : un réseau entraîné n'a presque pas d'entrées nulles, au moins avec si peu
de données. La pénalité essayée n'accélère rien et dégrade la validation.

## Suite du 23/12 : entraînement complet sur GPU

`net23l-512-s8`, mêmes données et réglages que `net23` (1 261 456 976 positions, 8 époques, `--hidden 512 --buckets 8
--shuffle-files 32`), plus `--layers --stop-above 0.01136`. VM Spot L4, 15h48 à 20h14 UTC. Seuil de l'époque 1 passé (−2,6 %).
Format de fichier passé en version 4 (la 3 est celle des zones du roi).

| Époque | Validation `net23` | Validation couches | Écart |
|---|---|---|---|
| 1 | 0,01159 | 0,01129 | −2,6 % |
| 4 | 0,01134 | 0,01096 | −3,4 % |
| 6 | 0,01063 | 0,01030 | −3,1 % |
| 8 | 0,01052 | **0,01021** | **−2,9 %** |

Réseau final, sur le portable : 1,840 contre 2,187 M n/s (−16 %), scores ×0,967 par rapport à `net23`, moteur et Python
identiques sur 3 000 positions.

Match lancé à 20h30 UTC : couches contre `net23` (moteur `55b1830`), 10+0.1, SPRT [0 ; 10], 2 000 parties au plus.

## Suite du 24/12 : premier match terminé, sans verdict

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| `net23l-512-s8` vs `net23-512-s8`, moteur `55b1830` | 10+0.1 | 2 000 (plafond) | 50,6 % (372 V / 1280 N / 348 D) | +4 [−5 ; +13] |

SPRT [0 ; 10] : LLR −0,41 à 1 000 paires, aucune conclusion. 0 défaite au temps. Le match continue sur le moteur de la
`v42` des deux côtés (VM `arena-20261224-100628`, plafond 4 000 parties) : résultat à ajouter ici.

## Lecture honnête

- Seuls 13 % des groupes d'entrées sont non nuls ici (16,7 sur 128), mais les activations sont celles de `net23`, pas
  d'un réseau entraîné pour ce produit. Le vrai coût sera entre les deux lignes, inconnu avant l'entraînement.
- Binaire 32 bits (MinGW), portable bruité (jusqu'à 50 % d'écart entre passes) : à refaire en 64 bits sur une t2d.
- L'intervalle ne couvre que le choix des positions, pas la dérive de la machine.
- Mini-entraînements : les couches apprennent mieux les données vues mais généralisent moins bien, signe de surapprentissage
  sur 1,5 M de positions. Cela ne dit pas ce qu'elles donneraient sur 1,26 Md.
- Rien ne dit encore que le réseau jouera mieux.

## Conséquences et suite

Les deux critères fixés avant l'entraînement sont remplis (erreur au moins 2 % plus basse à l'époque 1, perte de vitesse
sous 20 %). Le match décide : les zones du roi avaient aussi une meilleure validation (−1 %) et ont perdu (−12 Elo).

## Liens

- Fichiers (branche) : `engine/src/nnue.cpp` (`evaluate_layers`), `tools/train_nnue768.py`. Premier essai de vitesse :
  `data/couches/essai-vitesse.patch` ; journaux et réseaux : `data/couches/` (hors git)
- Fiches liées : [deux réseaux](2026-12-23-deux-reseaux.md), [zones du roi](2026-12-23-reseau-zones-du-roi.md)
