# Réseau à 8 sorties par nombre de pièces : +13 [+3 ; +24] Elo, déployé

- **Date** : 15/12/2026
- **Type** : Décision + résultat
- **Statut** : Retenue
- **Branche / commit** : `sorties-par-phase` @ `b6e9b17` (basée sur la `v14`)
- **Version concernée** : `v15-sorties-par-phase` / image `v30` (commit `418205e`), tag 22:07 UTC

## Contexte

Essai A d'une série de trois : (A) sorties par phase, (B) nouvelles données jouées par le moteur actuel (gen 3),
(C) couche cachée de 768. Question : une sortie du réseau par tranche de nombre de pièces (1-4, 5-8, …, 29-32)
aide-t-elle, à données et couche cachée égales ?

## Décision / résultat

**Entraînement** : `--hidden 512 --buckets 8 --epochs 8 --shuffle-files 32`, mêmes données (600 405 675 positions),
même graine et même validation que `net2-512`. VM Spot g2-standard-16 (L4), ~350 000 positions/s.
Erreur de validation : 0,00939 contre 0,00948 (−0,9 %), plus basse que `net2-512` à chacune des 8 époques.

| Pièces | `net2-512` | 8 sorties | Écart |
|---|---|---|---|
| 1-4 | 0,00315 | 0,00298 | −5,3 % |
| 5-8 | 0,00401 | 0,00391 | −2,5 % |
| 9-12 | 0,00566 | 0,00558 | −1,3 % |
| 13-16 | 0,00819 | 0,00811 | −0,9 % |
| 17-20 | 0,01054 | 0,01036 | −1,7 % |
| 21-24 | 0,01260 | 0,01257 | −0,2 % |
| 25-28 | 0,01483 | 0,01480 | −0,2 % |
| 29-32 | 0,01514 | 0,01508 | −0,4 % |

**Arène** : même moteur des deux côtés, seul le réseau change. VM Spot c2d-highcpu-16, 8 parties en parallèle.

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| match 1 | 10+0.1, ouvertures du livre | 1 200 | 51,8 % (330 V / 583 N / 287 D) | +12 [−2 ; +27] |
| match 2 (interrompu) | 10+0.1, ouvertures du livre | 854 | 52,1 % (229 V / 432 N / 193 D) | +15 [−2 ; +31] |
| **total** | | 2 054 | 51,9 % (559 V / 1015 N / 480 D) | **+13 [+3 ; +24]** |

Aucune défaite au temps. Pas de perte de vitesse visible au banc local (écart dans le bruit de mesure).

## Lecture honnête

- Le total exclut 0, mais la règle fixée d'avance (décider à 2 400 parties) n'a pas été suivie : déploiement décidé par
  l'utilisateur à 1 601 parties, match 2 arrêté à 854 pour libérer le quota. S'arrêter sur un score favorable rend
  l'intervalle un peu trop optimiste.
- Les deux matchs partent de la même liste d'ouvertures.
- Le progrès de validation est concentré en finale (12 pièces ou moins), comme attendu ; presque rien en ouverture.
- Auto-jeu en cadence rapide : le gain sur Lichess est en général plus petit
  (cf. [arène contre Lichess](2026-12-13-arene-contre-lichess.md)).

## Conséquences et suite

- Essai B lancé le 15/12 : gen 3 jouée par ce réseau et le moteur de la `v15`, 30 h sur 28 vCPU (c2d-highcpu-16, -8 et -4),
  ~216 positions/s par vCPU au démarrage, mêmes réglages que la gen 2, dans `gs://taudambot-chess-nnue/gen3/`.
- Format de réseau version 2 (nombre de sorties dans l'en-tête), illisible par les moteurs antérieurs.
- `gcp_train.sh`, `gcp_arena.sh` et `gcp_datagen.sh` ont un mode `--detach` : la VM continue portable éteint.

## Liens

- Réseau et journaux : `gs://taudambot-chess-nnue/nets/net2-512-s8/` ; arène :
  `gs://taudambot-chess-nnue/sorties/` (`arena-20261215-194828`, `arena-20261215-223116`)
- Fiches liées : [net2-512](2026-12-11-net2-512.md), [datagen gen 2](2026-12-09-datagen-nnue-gen2.md)
