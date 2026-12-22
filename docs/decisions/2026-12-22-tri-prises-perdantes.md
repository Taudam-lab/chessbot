# Prises perdantes après les coups calmes : +8 Elo [−4 ; +19], match arrêté sans verdict, déployé en v38

- **Date** : 22/12/2026 (heures en UTC)
- **Type** : Décision + résultat
- **Statut** : Non concluante (match arrêté avant verdict ; v38 en ligne)
- **Branche / commit** : `tri-prises` @ `b0b55d0`, fusionnée dans `nnue`
- **Version concernée** : `v23-tri-prises` / image `v38` (référence du match : image `v36`)

## Contexte

Le moteur essayait toutes les prises avant les killers et les coups calmes, même celles dont l'échange perd du matériel.
Avec `SEE_ORDER=1`, une prise qui perd plus de `SEE_ORDER_MARGIN` (50) centipions passe après les coups calmes. L'échange
n'est calculé que pour une prise sur le point d'être essayée.

## Résultat

- Option éteinte : recherche identique à la v36 (200 positions) et à la v37 (151 positions), profondeur 9.
- Nœuds à profondeur 11, 200 positions : ×1,05 [1,00 ; 1,11] avec la marge 50, ×1,08 [1,02 ; 1,14] avec la marge 0.
- Match contre la v36, 10+0.1, `net23-512-s8`, Hash 256, sans ponder, SPRT [0 ; 10], plafond 2 000 parties, arrêté à la demande
  de l'utilisateur vers 10:52 :

| Point | Parties | V / N / D | Elo [IC 95 %] | LLR |
|---|---|---|---|---|
| 10:04 (vu avant le déploiement) | 499 | 110 / 311 / 78 | +22 [+4 ; +41] | +1,30 |
| 10:14 (vu après) | 665 | 133 / 413 / 119 | +7 [−9 ; +24] | +0,61 |
| **Final (arrêté)** | **1 261** | **251 / 788 / 222** | **+8 [−4 ; +19]** | **+0,95** à 625 paires (seuils ±2,94) |

Aucune défaite au temps.

## Lecture honnête

- Déployé à la demande de l'utilisateur avant le verdict. Le score a nettement baissé entre-temps : l'intervalle contient 0.
- Score final 51,1 % : ni gain ni perte prouvés ; une perte de plus de 4 Elo est peu probable.
- Le match est fait sur la base v36. L'association avec la mémoire entre les coups (v37) n'a pas été jouée en match.
- L'arbre grossit au lieu de rétrécir, sans doute parce que les coups calmes remontés sont moins réduits par la LMR.

## Conséquences et suite

En ligne depuis le 22/12/2026 à 10:19 UTC. Retour arrière : image `v37`. Le SPRT n'a ni accepté ni rejeté le gain : la
`v38` reste en ligne. Piste ouverte : réduire aussi les prises perdantes dans la LMR.

## Liens

- Fichiers : `engine/src/search.cpp` (`SEE_ORDER`, `SEE_ORDER_MARGIN`), worktree `chessbot-tri`
- Journal : `gs://taudambot-chess-nnue/tri-prises/arena-20261222-103300/arena-final.log`
- Fiches liées : [Élagage des prises perdantes](2026-12-13-elagage-prises-perdantes.md),
  [Mémoire entre les coups](2026-12-21-memoire-entre-coups.md)
