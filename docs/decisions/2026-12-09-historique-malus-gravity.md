# Pénalité d'historique + gravity : +21 Elo sur 1 200 parties

- **Date** : 09/12/2026 (match de 18:47 à 19:16 UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue, déployée le 13/12/2026 à 20:32 UTC (image `v25`, tag `v11-historique`)
- **Branche / commit** : `ordre-coups` @ `241b643` + modifications non commitées (worktree `H:/Documents/2026/projet/chessbot-ordre`)
- **Version concernée** : aucune (référence : `v7-ponder` / image `v20`)

## Contexte

L'ordre des coups calmes repose sur un historique qui ne fait que monter (`h += depth²`, plafonné à 70 000).
C'est la cause probable de l'échec du LMP (≈ −220 Elo) et du faible gain du LMR logarithmique (+21) sur la
branche `elagage`. Étape 1 d'un plan en cinq étapes : pénalité d'historique, countermove, historique de
continuation, puis LMR logarithmique modulé par l'historique et LMP.

## Décision / résultat

Changement testé (`engine/src/search.cpp`) : à une coupure par un coup calme, bonus
`min(16·d² + 32·d + 16, 1200)` pour ce coup et même malus pour les coups calmes cherchés avant lui (au plus
64). La mise à jour suit la formule gravity `h += bonus − h·|bonus| / 16384`, qui remplace le plafond.

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| étape 1 vs v20, GCP c2d-highcpu-16 (8 parties en parallèle) | 10+0.1 | 400 | 52,9 % (125 V / 173 N / 102 D) | +20 [−6 ; +46] |
| idem, en local sur le portable | 10+0.1 | 400 | 51,2 % (146 V / 118 N / 136 D) | +9 [−20 ; +37] |

Net1 des deux côtés, ouvertures du livre de l'arène. Sur GCP : 0 défaite au temps, P(A plus fort) = 93,7 %.
Nombre de nœuds pour atteindre la profondeur 11 sur 6 positions : 3,78 M contre 3,76 M, sans différence nette.

## Lecture honnête

- L'intervalle à 95 % contient 0 : le gain n'est pas démontré, mais une régression est peu probable.
- Le match local n'est pas exploitable : le portable s'est mis en veille (8 parties perdues au temps avec des
  pendules à −9 470 s) et il était saturé en mémoire (27 autres défaites au temps, contre 0 d'habitude).
- Ce changement sert surtout de base aux étapes suivantes (LMR modulé par l'historique, LMP). Son effet propre
  attendu est faible.

## Conséquences et suite

Le changement reste sur la branche pour la suite. L'étape 1 + 2 (countermove) est mesurée de la même façon sur
une c2d-highcpu-8.

## Suite (09/12/2026) : + countermove

Étape 2 ajoutée par-dessus l'étape 1 : table `counter_[pièce][case d'arrivée]` du dernier coup adverse. Elle
retient le coup calme qui a coupé en réponse, et ce coup est classé juste après les killers (78 000, au-dessus
de tout l'historique).

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| étapes 1 + 2 vs v20, GCP c2d-highcpu-8 (4 parties en parallèle) | 10+0.1 | 400 | 48,6 % (117 V / 155 N / 128 D) | −10 [−36 ; +17] |

0 défaite au temps, P(A plus fort) = 24,1 %. Le countermove n'apporte rien de mesurable et fait peut-être
perdre une partie du gain de l'étape 1. Les deux intervalles se recouvrent, donc l'écart entre les deux matchs
peut venir du hasard. Proposition, pas encore décidée : construire l'historique de continuation (étape 3),
qui contient déjà l'information du countermove, sur l'étape 1 seule. Journal :
`data/arena_ordre_etape12_gcp.log`.

## Suite (10/12/2026) : 800 parties de plus pour l'étape 1

Même protocole (étape 1 seule, net1 des deux côtés, contre v20, GCP c2d-highcpu-16), de 20:39 à 21:37 UTC.

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| étape 1 vs v20, 2e match | 10+0.1 | 800 | 53,2 % (263 V / 325 N / 212 D) | +22 [+4 ; +41] |
| **cumul des deux matchs GCP** | 10+0.1 | 1 200 | 53,1 % (388 V / 498 N / 314 D) | **+21,5 [+6 ; +37]** |

0 défaite au temps, P(étape 1 plus forte) = 99,7 % sur le cumul. Le gain est maintenant significatif, mais
petit. Il reste à vérifier avec net2 avant tout déploiement. Journal : `data/arena_ordre_etape1_gcp_bis.log`.

## Suite (13/12/2026) : par-dessus SPSA, avec net2-512, puis déploiement

Étape 1 fusionnée avec les constantes SPSA (branche `recherche-v24`, commit `02caa65`), contre SPSA seul (moteur de
l'image `v24`). net2-512 des deux côtés, 10+0.1, livre d'ouvertures, GCP c2d-highcpu-16.

| Match | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|
| 1re partie (VM bloquée à 870) | 870 | 52,1 % (231 V / 444 N / 195 D) | +14 [−2 ; +31] |
| complément | 330 | 49,7 % (69 V / 190 N / 71 D) | −2 [−27 ; +22] |
| **cumul** | 1 200 | 51,4 % (300 V / 634 N / 266 D) | **+10 [−4 ; +23]** |

0 défaite au temps, P(plus fort) ≈ 92 %. L'intervalle contient 0 : gain probable mais pas démontré dans cette
configuration. Déployé quand même, à la demande de l'utilisateur, en image `v25` (commit `d3549b3`).

La VM s'est bloquée faute de mémoire : `tools/arena.py` laissait deux moteurs ouverts par partie (corrigé en
`3e915fe`). Sans réflexion sur le temps adverse, ces moteurs sont inactifs : les 870 parties restent valables. Avec
elle (`*-ponder`), ils continuent de calculer et faussent le match.

Journaux : `gs://taudambot-chess-nnue/v24/arena-20261213-193414/` et `gs://taudambot-chess-nnue/v24/arena-20261213-205137/`.

## Liens

- Journaux : `data/arena_ordre_etape1_gcp.log` (GCP), `data/arena_ordre_malus.log` (local)
- Commande : `tools/gcp_arena.sh -y --ref 241b643 -- --bot-a cpp-dev --bot-b cpp --eval-a data/nnue/net1.bin --eval-b data/nnue/net1.bin --tc 10+0.1 --openings --games 400`
- Résultats LMP / LMR log : journaux `data/arena_elagage_*.log`, branche `elagage`
