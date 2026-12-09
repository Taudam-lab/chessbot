# Pénalité d'historique + gravity : +20 Elo, non significatif

- **Date** : 09/12/2026 (match de 18:47 à 19:16 UTC)
- **Type** : Résultat
- **Statut** : Non concluante (tendance positive)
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

## Liens

- Journaux : `data/arena_ordre_etape1_gcp.log` (GCP), `data/arena_ordre_malus.log` (local)
- Commande : `tools/gcp_arena.sh -y --ref 241b643 -- --bot-a cpp-dev --bot-b cpp --eval-a data/nnue/net1.bin --eval-b data/nnue/net1.bin --tc 10+0.1 --openings --games 400`
- Résultats LMP / LMR log : journaux `data/arena_elagage_*.log`, branche `elagage`
