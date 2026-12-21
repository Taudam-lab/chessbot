# Second réglage SPSA (singulières, correction, aspiration, IIR, null move) : +21 Elo, déployé

- **Date** : 21/12/2026 (heures en UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue
- **Branche / commit** : `recherche-v32` @ `153f1a9` (avance rapide de `nnue`)
- **Version concernée** : `v21-spsa-2` / image `v36`

## Contexte

Huit constantes ajoutées depuis le premier réglage SPSA (12/12) n'avaient jamais été réglées : extensions
singulières (profondeur minimale, marge, marge des extensions doubles), diviseur de l'historique de correction,
fenêtre et profondeur de départ de l'aspiration, profondeur minimale de l'IIR, diviseur du null move selon l'avance.

## Décision / résultat

SPSA (`tools/spsa.py`, 5 000 paires en 10+0.1, `net23-512-s8`, Hash 256, r_end 0,004), interrompue par une
préemption Spot à 1 213 paires et reprise depuis θ à 1 200 (VM `spsa-20261220-215054`, puis `spsa-20261221-131343`) :

| Constante | Avant | Après |
|---|---|---|
| `SINGULAR_MIN_DEPTH` | 8 | 6 |
| `SINGULAR_MARGIN` | 2 | 1 |
| `SINGULAR_DOUBLE_MARGIN` | 20 | 19 |
| `CORRECTION_DIVISOR` | 16 | 19 |
| `ASPIRATION_DELTA` | 25 | 26 |
| `ASPIRATION_MIN_DEPTH` | 5 | 5 |
| `IIR_MIN_DEPTH` | 4 | 3 |
| `NULL_MOVE_EVAL_DIVISOR` | 200 | 185 |

Validation, valeurs passées en options UCI contre le moteur de la v33 (`88c4353`), 10+0.1, ouvertures du livre,
SPRT [0 ; 5] plafonné à 3 000 parties, VM `arena-20261221-204113` :

| Match | Cadence | Parties | V / D / N | Elo (IC 95 %) |
|---|---|---|---|---|
| SPSA vs v33 | 10+0.1 | 930 | 211 / 154 / 565 | +21 [+7 ; +35] |

Aucune défaite au temps. LLR +1,89 sur +2,94 quand le match a été arrêté, à la demande de l'utilisateur.

## Lecture honnête

- Le SPRT n'a pas conclu ; l'intervalle classique exclut 0, mais un écart mesuré en cours de match tend à baisser
  ensuite (v33 contre v32 : +48 à 73 parties, +30 à 686).
- Mesuré contre la v33, pas contre la v35 en production (v34 : vitesse ; v35 : nouvelle profondeur jusqu'à 70 % du
  budget). Les valeurs sont appliquées par-dessus la v35 sans match direct.
- Extensions singulières plus précoces : risque d'explosion de la recherche en finale (vu par une autre session) ;
  pas de défaite au temps sur 930 parties.

## Conséquences et suite

Valeurs inscrites par défaut dans `engine/src/search.cpp` (nouveaux défauts = options testées sur 60 positions),
image `v36`. Retour arrière : image `v35`.

Match direct v36 contre v35 (`153f1a9` contre `9d7dbfb`, 10+0.1, SPRT [0 ; 5], VM `arena-20261221-224101`) lancé
puis arrêté à la demande de l'utilisateur après 69 parties : 15 / 11 / 43, +20 [−30 ; +71], sans valeur de preuve.
Le gain de la v36 sur la v35 reste donc non mesuré directement.

## Liens

- Journaux : `chessbot-v32/data/spsa-20261221-131343-final.log`, `chessbot-v32/data/arena-20261221-204113-final.log`,
  `gs://taudambot-chess-nnue/v32/` et `gs://taudambot-chess-nnue/v33/`
- Fiches liées : [Aspiration, IIR, historique](2026-12-20-aspiration-iir-historique.md),
  [Validation du réglage SPSA](2026-12-12-spsa-validation.md)
