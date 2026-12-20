# Null move selon l'avance et coup de la table gardé sur un échec bas : +33 Elo [+20 ; +47], déployés en v32

- **Date** : 20/12/2026 (matchs de 17:06 à 20:43 UTC ; déploiement à 19:22 UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue (les deux) ; score de la table comme éval statique écarté sans match
- **Branche / commit** : `nmp-table`, fusionnée dans `nnue` @ `157414a`
- **Version concernée** : `v17-nullmove-table` / image `v32`

## Contexte

Deux idées peu coûteuses relevées à la lecture de `search.cpp`. La réduction du null move ne dépend que de la
profondeur, alors qu'une grosse avance sur beta permet de réduire davantage. Et quand aucun coup n'atteint alpha, la
table stocke le « meilleur » des coups réfutés, presque arbitraire, à la place du coup qu'elle avait déjà. Une
troisième idée a été écrite en même temps : prendre le score de la table comme éval quand sa borne contredit l'éval
statique, pour la reverse futility et le null move.

Chacune est derrière une option UCI entière ; toutes à 0, coups, scores et nœuds sont identiques à la `v31` (60
positions avec `net2-512`, puis 40 avec `net23-512-s8`, profondeur 10).

## Décision / résultat

- `NULL_MOVE_EVAL_DIVISOR=200` : un demi-coup de réduction en plus par tranche de 200 centipions d'avance sur beta,
  3 au plus.
- `TT_KEEP_MOVE=1` : sur un échec bas, l'entrée garde le coup de la table s'il y en avait un.
- `TT_EVAL` : reste à 0.

**Sondage à profondeur fixe** (15/12, portable, `net2-512`, 60 positions de partie, profondeur 13, nœuds par
position en moyenne géométrique, IC 95 % par bootstrap ; accord = même coup que la production en profondeur 16) :

| Réglage | Nœuds | Accord |
|---|---|---|
| production | × 1 | 50/60 |
| `TT_KEEP_MOVE=1` | × 0,82 [0,66 ; 0,98] | 49/60 |
| `NULL_MOVE_EVAL_DIVISOR=200` | × 0,84 [0,69 ; 1,01] | 45/60 |
| `NULL_MOVE_EVAL_DIVISOR=120` | × 0,78 [0,58 ; 0,97] | 37/60 |
| `TT_EVAL=1` | × 0,94 [0,79 ; 1,11] | 45/60 |

Le diviseur 120 changeait trop de coups, et `TT_EVAL` n'avait pas d'effet net : ni l'un ni l'autre n'est allé en arène.

**Matchs** contre le moteur de la `v31` (`73d15c4`), 10+0.1, ouvertures du livre jouées avec les deux couleurs,
`net23-512-s8` et `Hash=256` des deux côtés, sans réflexion sur le temps adverse, VM c2d-highcpu-8 Spot (4 parties en
parallèle) :

| Match | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|
| `TT_KEEP_MOVE=1` | 870 (arrêté) | 53,0 % (211 V / 501 N / 158 D) | +21 [+6 ; +36] |
| `NULL_MOVE_EVAL_DIVISOR=200` | 883 (arrêté) | 52,9 % (199 V / 536 N / 148 D) | +20 [+6 ; +34] |
| les deux ensemble | 1 000 | 54,8 % (244 V / 607 N / 149 D) | **+33 [+20 ; +47]** |

0 défaite au temps dans les trois matchs. Les deux premiers ont été arrêtés à la demande de l'utilisateur, pour
libérer le quota de vCPU et lancer le match combiné.

## Lecture honnête

- Chaque changement seul donne un gain net, mais modeste (bornes basses à +6).
- Ensemble : +33, sous la somme des deux (+41). Les intervalles se chevauchent largement : on ne peut dire ni que les
  gains s'additionnent, ni qu'ils se recouvrent en partie.
- Une seule cadence, courte, en auto-jeu. Les gains d'arène se sont jusqu'ici retrouvés réduits sur Lichess
  ([arène contre Lichess](2026-12-13-arene-contre-lichess.md)).
- Le sondage à profondeur fixe utilisait `net2-512`, pas le réseau de production ; il n'a servi qu'à choisir quoi
  jouer en arène.

## Conséquences et suite

- Déployé à 19:22 UTC à la demande de l'utilisateur, à 197 parties du match combiné (+44 [+13 ; +76] à ce moment-là).
  Les valeurs par défaut du code sont celles du match ; le moteur livré joue comme celui du match sur 40 positions.
  Retour arrière : image `v31`. Voir `VERSIONS.md`.
- **Explosion de la recherche relevée pendant le sondage** : sur `8/1Kp3P1/5p1B/1P6/8/6r1/8/4k3 b - - 0 20`, la
  production met entre 0,9 et 845 millions de nœuds pour finir la profondeur 13, selon la graine du mélange à la
  racine. Sans extensions singulières : 109 000. Avec `SINGULAR_DOUBLE_MARGIN=400` : 0,8 million. Une seule position
  sur 60. Piste : plafonner les doubles extensions par branche, puis match à part.
- Autres pistes : régler par SPSA `NULL_MOVE_EVAL_DIVISOR` et les constantes posées à la main ; garder l'historique
  d'un coup à l'autre (divisé par deux au lieu de remis à zéro).

## Liens

- Code : `engine/src/search.cpp`
- Journaux : `data/arena-20261220-180649-final.log`, `-180652-final.log`, `-194830-final.log` du worktree
  `chessbot-nmp-table` ; journal final du combiné : `gs://taudambot-chess-nnue/nmp-table/arena-20261220-194830/arena-20261220-204346.log`
- Commande : `tools/gcp_arena.sh --machine c2d-highcpu-8 --ref 73d15c4 --detach ... -- --bot-a cpp-dev --bot-b cpp
  --tc 10+0.1 --openings --games 1000 --eval-a lichess-bot-service/net23-512-s8.bin --eval-b <idem>
  --option-a Hash=256 --option-b Hash=256 --option-a TT_KEEP_MOVE=1 --option-a NULL_MOVE_EVAL_DIVISOR=200`
- Fiches liées : [correction et singulières](2026-12-14-correction-continuation-singulieres.md),
  [table de transposition](2026-12-14-taille-table-transposition.md)
