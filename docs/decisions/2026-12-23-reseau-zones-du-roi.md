# Réseau à zones du roi : −12 Elo [−27 ; +3] contre la v39, SPRT rejeté

- **Date** : 23/12/2026 (match du 22/12 de 22:07 à 23:02 UTC environ)
- **Type** : Résultat
- **Statut** : Écartée (non déployée)
- **Branche / commit** : `king-buckets-v39` @ `55b1830` + modifications non commitées (worktree `chessbot-kb39`)
- **Version concernée** : aucune (référence : moteur et réseau de l'image `v39`)

## Contexte

`net23kb-512-s8` a l'architecture et les données de `net23-512-s8`, avec en plus des poids d'entrée par zone du roi (4)
et un miroir horizontal. L'entraînement (8 époques prévues) a été coupé par GCP pendant la dernière : c'est l'époque 7
qui est testée. Erreur de validation 0,01041, contre 0,01054 pour `net23` à la même époque et 0,01052 à la fin.

## Décision / résultat

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| `net23kb-512-s8-e7` vs `net23-512-s8`, même recherche | 10+0.1 | 838 | 48,3 % (155 V / 500 N / 183 D) | −12 [−27 ; +3] |

SPRT [0 ; 10] : LLR −2,98 après 418 paires [18, 104, 197, 85, 14], H0 acceptée. Table de 256 Mo, sans réflexion sur
le temps adverse, 0 défaite au temps. Avant le match : avec `net23`, recherche identique à la `v39` (160 positions) ;
avec le nouveau réseau, scores identiques au calcul numpy (160 positions).

## Lecture honnête

- Un gain de 10 Elo est écarté ; une perte est probable, pas démontrée (l'intervalle contient 0).
- Une meilleure erreur de validation n'a pas donné d'Elo, comme pour `net3` contre `net23`.
- Cause non établie. À vérifier : l'échelle des scores du nouveau réseau, car les marges d'élagage ont été réglées
  avec les réseaux précédents. L'époque manquante explique difficilement l'écart.

## Conséquences et suite

Réseau en ligne inchangé. Piste, non décidée : comparer en local l'échelle des scores des deux réseaux.

## Liens

- Journal : `gs://taudambot-chess-nnue/zones-du-roi/arena-20261222-230503/arena-final.log`
- Réseau : `gs://taudambot-chess-nnue/nets/net23kb-512-s8/net23kb-512-s8-e7.bin`
- Fiches liées : [données gen 3](2026-12-18-gen3-donnees.md)
