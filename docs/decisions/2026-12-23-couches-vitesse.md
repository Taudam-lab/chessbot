# Couches supplémentaires dans le réseau : erreur −2,9 %, vitesse −16 %, +15 Elo [+3 ; +27] sur le moteur de la v42

- **Date** : 23/12/2026
- **Type** : Décision + résultat
- **Statut** : Retenue
- **Branche / commit** : `net23l-v42` @ `2021cd9`, fusionnée dans `nnue` ; essais sur `couches` (dossier `chessbot-couches`, non commitée)
- **Version concernée** : `v29-net23l` / image `v45`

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
`v42` des deux côtés (VM `arena-20261224-100628`, plafond 4 000 parties).

## Suite du 24/12 : second match, validé sur le moteur de la `v42`

Branche `net23l-v42` (dossier `chessbot-net23l`) : moteur de la `v42` + code des couches. Avec `net23`, même
recherche que la `v42` sur 60 positions sur 60. 10+0.1, Hash 256, 28 parties en parallèle, 0 défaite au temps.

| Match | Parties | Score | Elo (IC 95 %) | SPRT [0 ; 10] |
|---|---|---|---|---|
| `net23l` vs `net23`, moteur `v42` | 1 176 | 52,1 % (242 V / 742 N / 192 D) | +15 [+3 ; +27] | LLR +3,01, H1 acceptée |
| Les deux matchs réunis | 3 176 | 51,2 % (614 V / 2 022 N / 540 D) | +8 [+1 ; +15] | LLR +2,61, juste sous le seuil |

- Le second match s'est arrêté sur un bon score : +15 est exagéré. Les deux réunis (+8) sont l'estimation la plus honnête.
- Réunir suppose que le réseau apporte autant sur les deux moteurs (`v39` et `v42`), ce qui n'est pas vérifié.
- Le match s'est joué sur le moteur de la `v42`. Sur celui de la `v43`, plus rapide, le réseau pèse un peu plus lourd :
  l'effet sur l'Elo n'est pas mesuré.

## Suite du 24/12 : vitesse sur t2d, puis déploiement

Images telles que déployées, en alternance sur des VM Spot t2d-standard-1, deux à la fois, options de `config.yml` (Hash 256),
6 positions × 2 s, 2 manches par VM.

1. Image `v44` (code du match) : 20 à 25 % de n/s en moins que la `v43`. Au-delà de la limite de 20 % : pas déployée.
2. Même calcul, plus rapide (image `v45`) : neurones rangés pour que plus de groupes de 4 entrées soient entièrement
   nuls, donc sautés (`tools/sort_neurons.py` : 54 groupes calculés par évaluation au lieu de 80, relevés pendant de vraies
   recherches) ; produits additionnés deux à deux en 16 bits ; poids alignés sur les lignes de cache.
   **16,2 % de n/s en moins que la `v43`** [15,4 ; 17,0] (2,84 contre 3,39 M n/s).

Exactitude : 20 000 scores identiques avant et après, avec et sans AVX2.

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

Déployé le 24/12 à 11:05 (accord de l'utilisateur), après l'arène Lichess, par-dessus la v43 (image `v45`). Moteur identique à celui du
match sur 60 positions sur 60 avec `net23l`, et à la `v43` sur 60 sur 60 avec `net23` ; perft et `check_uci` OK. Sommes
entières : pire cas à 4,5 % de la limite 32 bits. Le fichier de réseau (version 4) est illisible par les images d'avant,
mais chaque image porte le sien. Retour arrière : image `v43`.

## Liens

- Fichiers (branche) : `engine/src/nnue.cpp` (`evaluate_layers`), `tools/train_nnue768.py`. Premier essai de vitesse :
  `data/couches/essai-vitesse.patch` ; journaux et réseaux : `data/couches/` (hors git)
- Fiches liées : [deux réseaux](2026-12-23-deux-reseaux.md), [zones du roi](2026-12-23-reseau-zones-du-roi.md)
