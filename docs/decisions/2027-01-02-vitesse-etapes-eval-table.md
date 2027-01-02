# Coups générés par étapes et éval gardée dans la table : +8 % de n/s sur t2d

- **Date** : 02/01/2027
- **Type** : Décision + résultat
- **Statut** : Retenue, déployée le 02/01/2027 à 12:00 UTC (image `v49`, tag `v33-vitesse-3`) ; PEXT écarté
- **Branche / commit** : `vitesse-etapes` @ `aa3ab2d` (partie de `5dd0f76`)
- **Version concernée** : `v33-vitesse-3` / image `v49` (retour arrière : image `v48`)

## Contexte

Question : « tu penses qu'on pourrait accélérer le bot ? ». Comptage sur la v48 (`bench 13`) : environ 31 coups calmes
générés et notés par nœud, alors que 36 % de ces nœuds coupent avant d'en essayer un. 7 % des évals statiques tombent
sur une position déjà dans la table.

## Décision / résultat

1. **Génération par étapes** : coup de la table, prises, coups calmes, prises perdantes.
2. **Éval brute dans la table**, dans 16 bits libres (entrée toujours de 24 octets).
3. **PEXT et réglage Zen 3** du compilateur.

t2d-standard-8 Spot (EPYC 7B13, supprimée après), GCC 12.2, LTO + PGO comme en production, `net234m`, `bench 15`, 10 tours
alternés, un moteur à la fois. Changements cumulés, n/s rapportés à la v48, médiane et IC 95 % par bootstrap :

| Variante | n/s médian | Rapport à la v48 | Rapport à la ligne d'avant |
|---|---|---|---|
| v48 | 2 406 941 | 1 | – |
| v48 (témoin) | 2 408 924 | 1,005 [0,994 ; 1,027] | – |
| + étapes | 2 536 280 | 1,058 [1,052 ; 1,075] | 1,058 [1,052 ; 1,075] |
| **+ éval dans la table** | 2 608 998 | **1,083 [1,071 ; 1,105]** | 1,028 [1,015 ; 1,036] |
| + PEXT | 2 608 001 | 1,087 [1,060 ; 1,114] | 0,997 [0,988 ; 1,006] |
| + PEXT, `-mtune=znver3` | 2 647 993 | 1,112 [1,086 ; 1,128] | 1,017 [0,996 ; 1,040] |
| + PEXT, `-march=znver3` | 2 663 566 | 1,104 [1,085 ; 1,127] | 1,025 [1,001 ; 1,034] (contre PEXT seul) |

PEXT est retiré du code. Le Dockerfile n'est pas modifié.

Exactitude : si les coups calmes sont notés au début du nœud, comme avant, recherche identique à la v48 (coup, score,
profondeur, nœuds) sur 200 positions à profondeur 10 avec l'éval dans la table, et sur 396 à profondeur 12 sans elle. `perft etapes 3` : 277 955 positions sans écart.

## Suite (02/01/2027) : match et vraies images

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| branche vs `5dd0f76` | 10+0.1 | 2 808 | 50,87 % (396 V / 2 065 N / 347 D) | +6 [−0,5 ; +12,7] |

`net234m` et Hash 256 des deux côtés, ouvertures du livre, sans ponder, moteurs compilés avec `-flto` sans PGO, 0 défaite au temps. VM Spot
c2d-highcpu-56, 28 parties en parallèle, de 10 h 58 à 11 h 46 UTC. 4 000 parties étaient prévues ; arrêté par l'utilisateur pour déployer.

L'image `v48` ne contenait pas le code multi-cœur de `5dd0f76`, la « v48 » des mesures ci-dessus. Les deux vraies images, dans Cloud Build
(EPYC 7B12), `bench 14`, 14 tours alternés : **×1,072 [1,065 ; 1,086]** (2,18 contre 2,33 M n/s). Ponder, `stop` et chargement du réseau testés.

## Lecture honnête

- Match : gain probable, pas confirmé (0 est dans l'intervalle). Arrêté après avoir vu un score intermédiaire favorable (+5 à 2 739 parties).

- **La recherche n'est pas identique à la v48** : les coups calmes sont notés plus tard, avec un historique plus récent.
  Nœuds à profondeur 12 : ×0,998 [0,960 ; 1,038] sur 396 positions, même coup dans 306 cas. Pas d'effet net visible.
- Au `bench 15` (6 positions), la branche cherche 12 % de nœuds en plus ; à `bench 13`, 1,8 % en moins : trop peu de positions.
- Avec 50 à 70 Elo par doublement, +8 % de vitesse ferait environ +6 à +8 Elo : cohérent avec le match.
- Le réglage Zen 3 n'a été mesuré qu'avec PEXT, et son gain est à la limite du bruit.
- Grandes pages en `always` sur cette VM, `madvise` sur celle du bot.

## Conséquences et suite

Déployé sur décision de l'utilisateur (cf. `VERSIONS.md`). `-mtune=znver3` seul reste à mesurer.

## Liens

- Fichiers : `engine/src/search.cpp` (`next_move`), `engine/src/movegen.cpp`, `engine/src/perft_main.cpp`
- Scripts et journal : `data/vitesse-etapes-20270102/` du dossier principal, `data/arena-20270102-115748-final.log` (hors git)
- Fiches liées : [double balayage](2026-12-24-vitesse-double-balayage.md), [table en quiescence](2026-12-23-table-quiescence.md)
