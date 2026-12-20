# Données gen 3 : +54 Elo seules, +68 Elo avec la gen 2, contre le réseau en production

- **Date** : 18/12/2026 (heures en UTC)
- **Type** : Résultat
- **Statut** : Retenue (`net23-512-s8` déployé)
- **Branche / commit** : `sorties-par-phase` @ `ab126dc` (moteur des deux côtés des matchs) ; réseaux hors dépôt
- **Version concernée** : `v16-donnees-gen3` / image `v31` (commit `34dba81`), tag 10:56 UTC le 19/12

## Contexte

Essai B du plan NNUE : garder l'architecture de l'essai A (`768 → 512×2 → 8`, une sortie par tranche de nombre de
pièces) et changer seulement les données. La gen 2 (600 M de positions) avait été jouée avec `net1` ; la gen 3 est
jouée par le moteur actuel avec `net2-512-s8`. Question : de meilleures données, et plus de données, rendent-elles le
réseau plus fort ?

## Résultat

**Génération gen 3** (`tools/gcp_datagen.sh --detach`, mêmes réglages que la gen 2 : `--openings
data/datagen2/openings.txt --random-plies 4 --max-opening-score 500`, réseau `net2-512-s8`) : 3 VM Spot
(c2d-highcpu-16, -8 et -4, 28 vCPU), 15/12 22:10 → 17/12 04:24, aucune reprise par Google. 1 679 tranches, 10,1 Go,
**661 051 301 positions**, ~216 positions/s par vCPU (310 avec `net1` pour la gen 2).

**Entraînements** (`tools/gcp_train.sh`, `--hidden 512 --buckets 8 --epochs 8 --shuffle-files 32`), à la suite sur
une VM g2-standard-16 (GPU L4), 17/12 23:16 → 18/12 12:17. Validation sur le même fichier de la gen 3 (200 000
positions) pour les deux :

| Réseau | Données | Positions | Validation finale |
|---|---|---|---|
| `net3-512-s8` | gen 3 | 661 051 301 | 0,01025 |
| `net23-512-s8` | gen 2 + gen 3 | 1 261 456 976 | 0,01052 |

**Matchs** (`tools/gcp_arena.sh --detach`, même moteur des deux côtés, seul le réseau change, contre `net2-512-s8`) :

| Match | Machine | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|---|
| `net3-512-s8` vs `net2-512-s8` | c2d-highcpu-16 | 10+0.1, ouvertures du livre | 1 200 | 57,7 % (406 V / 572 N / 222 D) | **+54 [+40 ; +68]** |
| `net23-512-s8` vs `net2-512-s8` | c2d-highcpu-8 | 10+0.1, ouvertures du livre | 1 200 | 59,6 % (414 V / 603 N / 183 D) | **+68 [+54 ; +82]** |

## Lecture honnête

- Les deux gains sont nets : chaque intervalle est loin de 0.
- `net23` devant `net3` (+14) n'est **pas démontré** : la comparaison est indirecte, l'écart a une incertitude
  d'environ ±20, et les deux matchs n'ont pas tourné sur la même machine (8 contre 4 parties en parallèle). Un
  match direct `net23` contre `net3` trancherait.
- L'erreur de validation classe les réseaux à l'envers des matchs : le fichier de validation vient de la gen 3, ce
  qui favorise le réseau entraîné sur la gen 3 seule. Elle ne sert pas à comparer des mélanges de données.
- Les gains d'arène se retrouvent plus petits sur Lichess ([fiche](2026-12-13-arene-contre-lichess.md)).

## Conséquences et suite

- Les données jouées par un moteur plus fort valent plus qu'un changement d'architecture (+54 à +68 contre +13 pour
  l'essai A).
- Garder la gen 2 avec la gen 3 n'a rien coûté et semble aider : la quantité compte encore. Pour une gen 4, viser
  plus de positions.
- `max-run-duration` ne se modifie pas sur une VM en marche : la première VM d'entraînement (lancée pour 6 h) a été
  supprimée et refaite pour 16 h. La VM est ensuite restée inoccupée environ 3 h après la fin.
- `net23-512-s8` déployé le 19/12 (image `v31`, retour arrière : `v30`, cf. `VERSIONS.md`) ; essai C (couche de 768) à préparer, le moteur
  n'accepte aujourd'hui que 256 ou 512.

## Liens

- Réseaux, poids et journaux : `gs://taudambot-chess-nnue/nets/net3-512-s8/`, `gs://taudambot-chess-nnue/nets/net23-512-s8/`
- Données : `gs://taudambot-chess-nnue/gen3/`
- Journaux des matchs : `gs://taudambot-chess-nnue/essai-b/` (`arena-20261218-183826`, `arena-20261218-184102`)
- Fiches liées : [Réseau à 8 sorties par phase](2026-12-15-sorties-par-phase.md)
