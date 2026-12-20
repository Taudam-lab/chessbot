# Diagnostic du LMP : près de la moitié des bons coups qu'il jette le sont à cause des prises perdantes

- **Date** : 13/12/2026
- **Type** : Résultat
- **Statut** : Écartée (LMP `3 + d²` sur les coups calmes ; diagnostic en nœuds, puis match interrompu)
- **Branche / commit** : copie instrumentée de `nnue` @ `0755146`, hors dépôt
- **Version concernée** : aucune

## Contexte

Le LMP avait perdu environ 220 Elo sur la branche `elagage`. `move_score` classe toutes les prises, même
perdantes, avant les killers et les coups calmes. Or le LMP et la LMR comptent le rang du coup, prises comprises.

## Décision / résultat

150 positions d'ouverture, profondeur 10, net2-512. Coupures comptées hors PV, hors échec, profondeur ≤ 4 :

- coupures par un coup calme sans échec : 650 572, dont 52 218 (8,0 %) que le LMP `3 + d²` aurait jetées ;
- parmi elles, 23 821 (46 %) ne dépassent le seuil que parce que des prises perdantes sont comptées ;
- en ne comptant que les coups calmes, le LMP n'en jetterait plus que 26 772 (4,1 %) ;
- prises perdantes (SEE < 0) cherchées : 1 666 333, dont 55 566 (3,3 %) donnent une coupure.

| Variante | Nœuds à profondeur 10 (moyenne géométrique) |
|---|---|
| référence | 1,000 |
| prises SEE < 0 après les coups calmes | 1,141 |
| LMP, rang du coup | 0,573 |
| LMP, coups calmes seuls | 0,566 |
| prises SEE < 0 ignorées en quiescence | 0,934 |
| prises SEE < −100·d ignorées à profondeur ≤ 4 | 0,986 |
| les deux élagages SEE ensemble | 0,888 |

## Lecture honnête

- Moins de nœuds ne veut pas dire plus d'Elo : le LMP divisait déjà l'arbre avant de perdre son match.
- Classer les prises perdantes en dernier coûte 14 % de nœuds, alors que le premier coup coupe plus souvent
  (90 % contre 78 %). Explication probable, non vérifiée : les calmes remontent en rang et la LMR les réduit moins.
- Seulement des positions d'ouverture, une graine, un moteur compilé en 32 bits.

## Conséquences et suite

Retenter le LMP avec un compteur de coups calmes, et mesurer l'élagage SEE, chacun en arène.

## Suite (13/12/2026) : LMP avec compteur de coups calmes, −23 Elo

LMP jusqu'à la profondeur 4, après `3 + d²` coups calmes cherchés, par-dessus SPSA + pénalité d'historique
(branche `lmp`, worktree `chessbot-lmp`, modification non commitée sur `02caa65`). net2-512 des deux côtés.

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| avec LMP vs sans LMP (`02caa65`), GCP t2d-standard-8 | 10+0.1 | 428 | 46,7 % (86 V / 228 N / 114 D) | −23 [−45 ; 0] |

0 défaite au temps. Match prévu en 1 000 parties, arrêté à 428 à la demande de l'utilisateur, alors que le score
était négatif : l'intervalle est donc indicatif. Nœuds à profondeur 10 : × 0,574. LMP désactivé, la recherche est
identique à la référence sur 150 positions. La relecture indépendante du code a été interrompue avant de conclure.

Conclusion : cette version n'est pas retenue. L'écart avec l'essai à −220 ne peut pas être attribué au seul
compteur, car le réseau et les autres élagages ont changé. Non testé : quota plus large, profondeur plus faible,
condition `improving`. Journal : `data/lmp-match1-final.log` (worktree `chessbot-lmp`).

## Liens

- `engine/src/search.cpp` (`move_score`, `negamax`) ; `see_ge` existe sur `elagage` @ `b0740ef`
- Fiches liées : [historique](2026-12-09-historique-malus-gravity.md), [SPSA](2026-12-12-spsa-validation.md)
