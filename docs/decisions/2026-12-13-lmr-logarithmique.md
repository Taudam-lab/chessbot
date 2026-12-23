# LMR logarithmique modulée par l'historique : +5 Elo [−15 ; +24], non concluant

- **Date** : 13/12/2026 (match de 20:32 à 21:08 UTC environ)
- **Type** : Résultat
- **Statut** : Écartée (version réglée par SPSA rejetée le 23/12/2026 ; premier match du 13/12 non concluant)
- **Branche / commit** : `lmr` @ `d3549b3` + modifications non commitées (worktree `H:/Documents/2026/projet/chessbot-lmr`)
- **Version concernée** : aucune (référence : `nnue` @ `d3549b3`, SPSA + pénalité d'historique)

## Contexte

La LMR réduisait de 1 (index 4 à 8) puis de 2 (index ≥ 9), quelle que soit la profondeur. Une LMR logarithmique
seule avait donné +21 [−6 ; +48] sur la branche `elagage`, avec net1 et avant les autres élagages.

## Décision / résultat

Réduction en demi-coups, arrondie à l'entier inférieur : `0,5 + ln(profondeur) · ln(index + 1) / 2,25`, à partir
de l'index 3 ; −1 en PV, −1 pour un killer, −historique / 8192 (±2), +0,5 si l'éval statique ne s'améliore pas
(`improving`). Plafond : `new_depth − 1`, soit 1 à profondeur 3 (contre 2 avant pour les index ≥ 9).

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| nouvelle LMR vs `d3549b3`, GCP c2d-highcpu-16 | 10+0.1 | 585 | 50,7 % (145 V / 303 N / 137 D) | +5 [−15 ; +24] |

net2-512 des deux côtés, 0 défaite au temps. Nœuds à profondeur 10 sur 150 positions : × 0,923. Avec l'ancienne
formule dans le nouveau code, coups, scores et nœuds sont identiques à la référence.

## Lecture honnête

- Match prévu en 1 000 parties, arrêté à 585 à la demande de l'utilisateur. On ne peut conclure ni à un gain ni
  à une perte.
- Tout est testé ensemble : le match ne dit pas quelle correction aide ou nuit.
- Les réglages sont posés à la main, alors que les seuils de l'ancienne LMR viennent de SPSA.

## Conséquences et suite

Pistes, non décidées : régler les nouvelles constantes par SPSA (elles sont en options UCI), ou retirer le plafond
à profondeur 3. Avant tout SPSA, mettre à jour `PARAMS` dans `tools/spsa.py` : il cite encore `LMR_DEEP_MOVE`,
supprimé ici, et ses valeurs de départ datent d'avant le premier réglage.

## Suite (22/12/2026) : réglage SPSA terminé, match à faire

Formule reprise dans le moteur (`LMR_LOG`, à 0 par défaut, commit `78114fb`), avec un terme en plus aux nœuds où l'on
attend une coupure (`LMR_LOG_CUT`) et un plafond d'un demi-coup plus haut. SPSA de 5 000 paires en 10+0.1, `net23-512-s8`,
table de 256 Mo, `r_end` 0,004, 0 défaite au temps, avec `ROOT_LMR` et `QS_EVASIONS` à 0 :

| Constante (`LMR_LOG_…`) | Départ | Final |
|---|---|---|
| `MIN_MOVE` | 3 | 2,67 → 3 |
| `BASE` | 50 | 39 |
| `DIVISOR` | 225 | 241 |
| `PV` | 100 | 90 |
| `KILLER` | 100 | 121 |
| `HIST` (à l'historique maximal) | 200 | 198 |
| `NOT_IMPROVING` | 50 | 55 |
| `CUT` | 100 | 86 |

Le réglage ne mesure aucun gain : il compare la formule à elle-même, pas à la LMR en ligne. Prochaine étape : SPRT de
`LMR_LOG=1` avec ces valeurs contre la `v39`. Journal : `gs://taudambot-chess-nnue/v39/spsa-20261222-131821/`.

## Suite (23/12/2026) : version réglée rejetée

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| `LMR_LOG=1`, valeurs du SPSA, vs moteur de la `v39` (`55b1830`) | 10+0.1 | 1 037 | 49,4 % (154 V / 716 N / 167 D) | −4 [−16 ; +7] |

SPRT [0 ; 10] : LLR −2,95 après 518 paires [6, 125, 274, 103, 10], H0 acceptée. `net23-512-s8`, table de 256 Mo, sans
réflexion sur le temps adverse, 0 défaite au temps. Nœuds à profondeur 9 : × 1,12 (159 positions).

Un gain de 10 Elo est écarté ; rien ne prouve une perte. `LMR_LOG` reste à 0, la LMR à deux seuils reste en ligne.
Limite : à `LMR_LOG=1`, la racine passe aussi à la formule log, alors que le SPSA avait tourné avec `ROOT_LMR` à 0.
Journal : `gs://taudambot-chess-nnue/v39/arena-20261222-235036/`.

## Liens

- Journal : `data/lmr-match1-final.log` (worktree `chessbot-lmr`), copies dans `gs://taudambot-chess-nnue/lmr/`
- Fiches liées : [SPSA](2026-12-12-spsa-validation.md), [LMP](2026-12-13-diagnostic-lmp-prises-perdantes.md)
