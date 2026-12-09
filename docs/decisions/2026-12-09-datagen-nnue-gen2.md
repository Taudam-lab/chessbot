# Données NNUE de 2e génération : ~600 M positions jouées par le bot, sans Stockfish

- **Date** : 09/12/2026 (génération du 08/12 20:17 au 09/12 15:18 UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue
- **Branche / commit** : `nnue` @ `3707b52` (datagen `--openings` : `6483518`)
- **Version concernée** : aucune (données pour un futur net2)

## Contexte

net1 (+305 Elo contre l'éval classique) a été entraîné sur 48,9 M positions, et un réseau de test à 250 k
positions perdait 3-56 : la quantité de données est le facteur limitant. Objectif : ~500 M positions pour
un net2, éventuellement plus large (512 neurones, output buckets).

## Options envisagées

- **Positions de nos parties, notées par notre moteur avec net1** : réseau 100 % maison, coût ~3-4 $.
- **Mêmes positions, notées par Stockfish** (5 000 nœuds) : étiquettes plus justes pour un coût
  comparable, mais l'éval deviendrait en partie une copie de Stockfish. **Écartée par l'utilisateur**
  (garder un réseau entièrement maison).
- **Base d'évals Lichess** : évals profondes, mais positions d'analyse humaine sans résultat de partie.
  Non retenue.

## Décision / résultat

Génération sur 3 VM Spot GCP (c2d-highcpu-16, -8 et -4 = 28 vCPU), 19 h, aucune préemption.

`datagen --net data/nnue/net1.bin --openings data/datagen2/openings.txt --random-plies 4 --max-opening-score 500`
(5 000 nœuds par coup, valeur par défaut)

- Départs : 175 034 positions distinctes, tirées de 847 357 parties de la Lichess Elite Database
  (2025-09 à 2025-11), entre le 6e et le 12e demi-coup (`tools/datagen_openings.py`), suivies de 4 ou
  5 demi-coups au hasard.
- Débit mesuré au démarrage : ~310 positions/s par vCPU, soit ~31 M positions/h. Environ 17 % des parties
  jetées par `--max-opening-score 500`.
- Sortie : 1 063 tranches zstd, 8,41 Gio, dans `gs://taudambot-chess-nnue/gen2/` (une tranche de 30 min
  manque sur la VM de 16 vCPU). Nombre exact de positions : non mesuré ; ~590-600 M estimées
  (débit × durée, ~15 octets par position compressée).

## Lecture honnête

Le volume est estimé, pas compté : à vérifier à la conversion pour l'entraînement. La qualité des données
ne sera connue qu'avec un net2 mesuré dans l'arène contre net1. Les scores sont ceux d'une recherche à
5 000 nœuds avec net1 : moins justes que ceux de Stockfish, par choix.

## Conséquences et suite

- Entraîner net2 sur GCP. Quota `GPUS_ALL_REGIONS` demandé (0 → 1) le 08/12 ; sinon VM CPU.
- Pistes : couche cachée de 512, output buckets, `--wdl` 0,3 à 0,5 ; courbe 100 / 200 / 500 M positions
  contre net1 pour voir si les données saturent.

## Liens

- Fichiers : `engine/src/datagen_main.cpp`, `tools/datagen_openings.py`, `tools/gcp_datagen.sh`
- Journaux de lancement : `data/datagen2/launch-*.log`
- Bucket : `gs://taudambot-chess-nnue/gen2/` (compte de service `chessbot-datagen`, écriture seule)
