# Réglage SPSA des élagages : +21 Elo en 10+0.1, +28 Elo en 30+0.3

- **Date** : 12/12/2026 (matchs terminés au plus tard à 10:39 UTC pour le 30+0.3 ; fiche écrite le 13/12)
- **Type** : Décision + résultat
- **Statut** : Retenue, déployée le 13/12/2026 à 18:54 UTC (image `v24`, tag `v10-spsa`)
- **Branche / commit** : `spsa` @ `baff157`, fusionnée dans `nnue` @ `7c4360b`
- **Version concernée** : `v10-spsa` / image `v24` (référence et retour arrière : image `v23`)

## Contexte

Les marges des élagages (RFP, futility, null move), les seuils de la LMR et la marge du delta pruning avaient
été posés à la main. SPSA les a réglés ensemble sur 6 000 paires de parties en 10+0.1 avec net2.

## Décision / résultat

| Constante | Avant | Après |
|---|---|---|
| `NULL_MOVE_MIN_DEPTH` | 3 | 2 |
| `NULL_MOVE_BASE_REDUCTION` | 3 | 2 |
| `NULL_MOVE_DEPTH_DIVISOR` | 4 | 4 |
| `RFP_MAX_DEPTH` / `RFP_MARGIN` | 6 / 80 | 6 / 71 |
| `FUTILITY_MAX_DEPTH` / `BASE` / `MARGIN` | 3 / 80 / 100 | 4 / 70 / 99 |
| `LMR_MIN_MOVE` / `LMR_DEEP_MOVE` | 3 / 6 | 4 / 9 |
| `DELTA_MARGIN` | 200 | 236 |

Validation contre le moteur en production, net2-512 des deux côtés, ouvertures du livre :

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| SPSA vs v23, c2d-highcpu-16 | 10+0.1 | 400 | 53,0 % (108 V / 208 N / 84 D) | +21 [−3 ; +45] |
| SPSA vs v23, t2d-standard-8 | 30+0.3 | 400 | 54,0 % (100 V / 232 N / 68 D) | +28 [+6 ; +50] |

0 défaite au temps. P(SPSA plus fort) = 95,8 % et 99,3 %.

## Lecture honnête

- L'intervalle du match 10+0.1 contient 0 ; celui du 30+0.3 non. Les deux vont dans le même sens.
- Le gain ne s'effondre pas à cadence plus longue, mais l'écart entre +21 et +28 n'est pas significatif.
- Le réglage a été fait avec net2, la validation avec net2-512.

## Conséquences et suite

Déployé le 13/12/2026 (cf. `VERSIONS.md`), avec le moteur exactement tel qu'il a été testé : les constantes
restent des options UCI. Les remettre en `constexpr` est possible plus tard (gain de vitesse non mesuré). Elles servent de base aux
essais suivants sur l'élagage : voir [ordre des coups et LMP](2026-12-13-diagnostic-lmp-prises-perdantes.md).

## Liens

- Journaux : `gs://taudambot-chess-nnue/spsa/arena-20261212-095955/` (10+0.1) et
  `gs://taudambot-chess-nnue/spsa/arena-20261212-100000/` (30+0.3) ; les copies locales `.gcs.log` sont tronquées
- SPSA : `data/spsa-20261211-191706-final.log` (worktree `chessbot-spsa`)
