# Historique de correction + extensions singulières : +70 Elo [+48 ; +92], déployés en v28

- **Date** : 14/12/2026 (matchs du 13/12 22:01 au 14/12 00:07 UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue (correction et singulières) ; historique de continuation écarté sous cette forme
- **Branche / commit** : `recherche-v27`, fusionnée dans `nnue` @ `3ce37f3`
- **Version concernée** : `v13-correction-singulieres` / image `v28`

## Contexte

Trois techniques classiques manquaient à la recherche. Chacune est derrière une option UCI, coupée par défaut :
toutes coupées, coups, scores et nœuds sont identiques à la `v26` sur 150 positions (profondeur 10).

## Décision / résultat

- **Correction** (`CORRECTION_HIST=1`) : l'éval statique est corrigée par l'erreur constatée sur les positions de
  mêmes pions, mêmes pièces blanches ou mêmes pièces noires. Gardée d'un coup à l'autre de la partie.
- **Continuation** (`CONT_HIST_PLIES=2`) : tri des coups calmes selon les deux coups précédents. Tri seulement.
- **Singulières** (`SINGULAR_MIN_DEPTH=8`) : +1 ou +2 demi-coups si les autres coups échouent 2 centipions par
  demi-coup sous le score de la table ; coupure ou −1 sinon.

| Match contre la `v26` | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| correction, GCP t2d-standard-8 | 10+0.1 | 500 | 54,4 % (150 V / 244 N / 106 D) | +31 [+9 ; +53] |
| continuation, GCP c2d-highcpu-16 | 10+0.1 | 500 | 49,5 % (127 V / 241 N / 132 D) | −3 [−25 ; +18] |
| singulières, GCP t2d-standard-4 | 10+0.1 | 459 | 55,1 % (136 V / 234 N / 89 D) | +36 [+14 ; +58] |

net2-512 des deux côtés. 0 défaite au temps dans les deux premiers matchs ; non relevé pour le troisième, coupé
avant son bilan. Nœuds à profondeur 10 : × 0,987 (correction), × 0,994 (continuation), × 1,470 (singulières).

## Lecture honnête

- Correction et singulières : gains significatifs, mais intervalles larges. 500 parties au lieu de 1 000, pour
  diviser le coût par deux.
- Le match des singulières a été coupé à 459 parties par la durée maximale de la VM (2 h), pas à cause du score.
- Les gains ne s'additionnent pas forcément, ni entre eux, ni avec l'élagage SEE déployé entre-temps.
- Continuation : un petit gain reste possible. Elle n'a pas été essayée pour moduler la LMR.
- Une seule cadence, courte ; constantes posées à la main.

## Suite (14/12/2026) : les deux ensemble contre la `v27`, puis déploiement

Code reporté sur la `v27` (élagage SEE des deux côtés), correction + singulières activées, continuation coupée.

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| combo contre la `v27` (`2987939`), GCP c2d-highcpu-16 | 10+0.1 | 500 | 59,9 % (183 V / 233 N / 84 D) | **+70 [+48 ; +92]** |

0 défaite au temps. Nœuds à profondeur 10 : × 1,343, contre × 1,513 pour les singulières seules. Le gain est au
niveau de la somme des deux gains séparés (+31 et +36) ; les intervalles ne permettent pas d'en dire plus.

Déployé à 20:09 UTC à la demande de l'utilisateur. Le code livré joue comme le moteur du match sur 300 positions
(profondeur 9). Retour arrière : image `v27`.

Pistes, non décidées : régler par SPSA `SINGULAR_*` et `CORRECTION_DIVISOR` (options UCI) ; essayer la continuation
pour moduler la LMR ; vérifier le gain à une cadence plus longue.

## Liens

- Code : `engine/src/search.cpp`, `engine/src/search.h`
- Journaux : `gs://taudambot-chess-nnue/v27/` (`arena-20261213-230121`, `-230620`, `-230709`, `arena-20261214-203329`), copies dans `data/`
  du worktree `chessbot-v27`
- Fiches liées : [élagage SEE](2026-12-13-elagage-prises-perdantes.md), [historique](2026-12-09-historique-malus-gravity.md)
