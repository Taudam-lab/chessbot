# Table et historique gardés d'un coup à l'autre : +50 Elo contre la v36, SPRT accepté

- **Date** : 21/12/2026 (heures en UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue
- **Branche / commit** : `memoire-coups` @ `e314704`, fusionnée dans `nnue`
- **Version concernée** : `v22-memoire` / image `v37` (référence : image `v36`)

## Contexte

À chaque coup, la v36 périme toute sa table de 256 Mo et efface l'historique des coups calmes. Un premier essai de table
gardée (branche `tt-persistante`, contre la v16) avait été arrêté sans conclure après 136 parties.

## Résultat

Quatre changements essayés ensemble :

1. table valable pendant toute la partie (`TT_PERSIST=1`) ; un nœud PV refuse un score venu d'un coup précédent ;
2. deux cases voisines par position, la moins utile (peu profonde ou ancienne) est remplacée ;
3. historique divisé par 2 à chaque coup (`HISTORY_KEEP_PCT=50`) ;
4. les profondeurs déjà connues du coup précédent ne comptent pas comme stables (`TT_KNOWN_MARGIN=5`).

| Match | Cadence | Parties | Score | Elo [IC 95 %] | SPRT [0 ; 10] |
|---|---|---|---|---|---|
| mémoire contre v36 | 10+0.1 | 260 | 57,1 % (67 V / 163 N / 30 D) | +50 [+24 ; +76] | LLR +2,95, H1 acceptée |

Aucune défaite au temps. `net23-512-s8`, Hash 256, ouvertures du livre, sans réflexion sur le temps adverse.

En local, 306 coups rejoués avec 250 ms de budget : profondeur 10,81 contre 10,14, même facteur de temps (0,99), mais
304 ms par coup contre 271. Sans le changement 4, le facteur baissait d'environ 10 %. Options éteintes : recherche
identique à la v36 (37 positions, profondeur 10).

## Lecture honnête

- Un SPRT arrêté tôt sur un succès surestime l'écart : le gain réel est sans doute plus petit que +50.
- Les changements n'ont pas été séparés. L'historique gardé seul coûte 6 % de nœuds à profondeur fixe : son apport est
  douteux.
- Match sans réflexion sur le temps adverse, alors que le bot l'utilise : le gain sera plus petit quand l'adversaire joue
  le coup attendu. Une seule cadence, courte.

## Conséquences et suite

Déployé le 22/12/2026 à 09:52 UTC (image `v37`, tag `v22-memoire`), options actives par défaut, à la demande de
l'utilisateur. Retour arrière : image `v36`. Non mesuré : le gain avec réflexion des deux côtés.

## Liens

- Fichiers : `engine/src/search.cpp` (`probe`, `store`, `TT_PERSIST`), worktree `chessbot-memoire`
- Journal : `gs://taudambot-chess-nnue/memoire/arena-20261221-225646/`
- Fiches liées : [Taille de la table](2026-12-14-taille-table-transposition.md)
