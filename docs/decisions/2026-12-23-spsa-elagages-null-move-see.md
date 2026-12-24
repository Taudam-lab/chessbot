# Réglage SPSA des élagages, du null move et des marges SEE : +20 Elo, SPRT accepté

- **Date** : 23/12/2026 (heures en UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue
- **Branche / commit** : `recherche-v40` @ `d3a5e02`, fusionnée avec la v41 : `4b95962` (avance rapide de `nnue`)
- **Version concernée** : `v27-spsa-3` / image `v42`

## Contexte

Les 11 constantes d'élagage, de null move et de LMR dataient du premier SPSA (12/12), fait avec l'ancien réseau net2.
Les 3 marges SEE n'avaient jamais été réglées. S'y ajoutent les 2 constantes de l'élagage des coups calmes perdants
(+4 Elo seul, sans verdict), que le réglage pouvait éteindre.

## Décision / résultat

SPSA (`tools/spsa.py`, 5 000 paires en 10+0.1, `net23-512-s8`, Hash 256, r_end 0,004), VM `spsa-20261223-165406`
(c2d-highcpu-32 Spot), de 15h54 à 21h02, 0 défaite au temps :

| Constante | Avant | θ final | Après |
|---|---|---|---|
| `RFP_MAX_DEPTH` | 6 | 6,50 | 6 |
| `RFP_MARGIN` | 71 | 66,91 | **67** |
| `FUTILITY_MAX_DEPTH` | 4 | 4,70 | **5** |
| `FUTILITY_BASE` | 70 | 60,73 | **61** |
| `FUTILITY_MARGIN` | 99 | 96,49 | **96** |
| `NULL_MOVE_MIN_DEPTH` | 2 | 1,72 | 2 |
| `NULL_MOVE_BASE_REDUCTION` | 2 | 2,53 | **3** |
| `NULL_MOVE_DEPTH_DIVISOR` | 4 | 3,31 | **3** |
| `LMR_MIN_MOVE` | 4 | 4,24 | 4 |
| `LMR_DEEP_MOVE` | 9 | 8,69 | 9 |
| `DELTA_MARGIN` | 236 | 265,19 | **265** |
| `SEE_MAX_DEPTH` | 4 | 4,65 | **5** |
| `SEE_MARGIN` | 100 | 106,59 | **107** |
| `SEE_ORDER_MARGIN` | 50 | 43,81 | **44** |
| `QUIET_SEE_MAX_DEPTH` | 0 (désactivé) | 6,38 | **6** |
| `QUIET_SEE_MARGIN` | 50 (inactif) | 51,49 | **51** |

Validation, valeurs passées en options UCI contre `aed726e`, 10+0.1, Hash 256, ouvertures du livre, SPRT [0 ; 10],
plafond de 2 000 parties, VM `arena-20261223-221045` :

| Match | Parties | Score | Elo (IC 95 %) | SPRT |
|---|---|---|---|---|
| Valeurs du SPSA contre v40 | 618 | 52,8 % (105 V / 443 N / 70 D) | +20 [+5 ; +34] | LLR +2,95, H1 acceptée |

Paires (0 à 2 points) : [3, 48, 174, 77, 6]. Aucune défaite au temps. Nœuds pour atteindre la profondeur 11, contre la
v40, sur 60 positions : ×0,65 [0,59 ; 0,72].

## Lecture honnête

- Un score lu à l'arrêt d'un SPRT accepté est exagéré vers le haut : le vrai gain est sans doute plus petit que +20.
- Une seule cadence, sans réflexion sur le temps adverse, et contre la version précédente seulement.
- Rien ne dit quelle constante apporte le gain. Les changements les plus nets : null move plus fort
  (`3 + profondeur / 3` au lieu de `2 + profondeur / 4`) et élagage des coups calmes activé. Pour la base du null move,
  θ (2,53) hésitait entre 2 et 3.
- Mesuré contre la v40, pas la v41 : la v41 ne change que le temps quand on réfléchit chez l'adversaire.
- Réglé avec `net23` : à revérifier si un autre réseau est déployé (`net23l` est en match le même soir).

## Conséquences et suite

- Déployé le 23/12 à 22:38 (accord de l'utilisateur), par-dessus la v41. Retour arrière : image `v41`.
- Valeurs inscrites par défaut dans `engine/src/search.cpp` : à graine fixe, le moteur fusionné fait la même
  recherche que celui du match sur 60 positions sur 60 ; perft, `check_uci` et `ponderhit` OK.
- Si `net23l` est validé, refaire un court match avec ces réglages : les deux gains ont été mesurés séparément.

## Liens

- Fichiers : `engine/src/search.cpp`, `tools/spsa.py`
- Journaux : `chessbot-v40/data/spsa-20261223-165406-final.log`, `chessbot-v40/data/arena-20261223-221045-final.log`,
  `gs://taudambot-chess-nnue/v40/` (`spsa`, `validation-spsa`)
- Fiches liées : [idées de recherche en match](2026-12-23-mesures-hors-ligne-recherche.md),
  [premier SPSA](2026-12-12-spsa-validation.md), [second SPSA](2026-12-21-spsa-singulieres-aspiration-iir.md)
