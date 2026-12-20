# LMR logarithmique modulée par l'historique : +5 Elo [−15 ; +24], non concluant

- **Date** : 13/12/2026 (match de 20:32 à 21:08 UTC environ)
- **Type** : Résultat
- **Statut** : Non concluante (pas fusionnée, pas déployée)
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

## Liens

- Journal : `data/lmr-match1-final.log` (worktree `chessbot-lmr`), copies dans `gs://taudambot-chess-nnue/lmr/`
- Fiches liées : [SPSA](2026-12-12-spsa-validation.md), [LMP](2026-12-13-diagnostic-lmp-prises-perdantes.md)
