# Cache d'évals et préchargement de la table avant le coup : +6 % de n/s, recherche identique

- **Date** : 02/01/2027
- **Type** : Décision + résultat
- **Statut** : Retenue (image `v51` construite, mise en ligne le même jour : voir `VERSIONS.md`)
- **Branche / commit** : `cache-evals`, partie de `fausses-nulles` @ `a6a7a0e` (v50) ; prototypes mesurés sur `vitesse-etapes` @ `ee7ffb5`
- **Version concernée** : image `v51` ; prototypes comparés à la `v49`, code final à la `v50`

## Contexte

Question : reste-t-il des choses qui font perdre de la vitesse ? Sur la VM du bot, le moteur a 98,8 % du CPU : la perte est dans le moteur.
Profil (t2d, `perf`) : réseau environ un tiers du temps, attente des lectures atomiques de la table de transposition 11 %.
Comptage : 20 % des évals calculées (bench 16) portent sur une position évaluée peu avant, pour un cache de 2^18 cases.

## Décision / résultat

### Prototypes, contre la v49

VM t2d Spot (EPYC 7B13), LTO + PGO, grandes pages en `madvise` comme sur la VM du bot, Hash 256, `bench 16`, ordre tiré au sort, un moteur à la
fois. Médiane du rapport à la v49, IC 95 % par bootstrap. 8 224 347 nœuds pour toutes les variantes : recherche identique.

| Variante | Rapport | Tours |
|---|---|---|
| témoin (même exécutable) | 1,001 [0,996 ; 1,008] | 12 |
| cache d'évals, 2^14 / 2^16 / 2^18 / 2^20 cases de 8 octets | 1,036 / 1,052 / **1,065** / 1,036 | 9 |
| cache 2^18, seconde mesure | 1,061 [1,054 ; 1,067] | 12 |
| table préchargée juste avant `make_move` au lieu d'après | 1,024 [1,022 ; 1,031] | 12 |
| table préchargée dès le choix du coup | 1,016 [1,011 ; 1,022] | 12 |
| **cache 2^18 + préchargement avant `make_move`** | **1,078 [1,077 ; 1,081]** | 12 |

Sans effet (9 tours) : entrées de table de 32 octets 1,008 [1,000 ; 1,010], préchargement des deux cases 0,998, grandes pages pour les autres tables
0,997, historique en 16 bits 0,997, types de pièces par table 1,002, accumulateur en AVX2 écrit à la main 0,999, `-mtune=znver3` 0,998 [0,990 ; 1,012].
Plus lent : légalité et échec testés avant de jouer chaque coup, 0,976 [0,965 ; 0,991].

### Code final, contre la v50

t2d-standard-4 Spot (EPYC 7B13), mêmes options, `bench 16`, 10 tours dans un ordre tiré au sort :

| Table | Témoin (v50 contre v50) | Code final contre la v50 |
|---|---|---|
| 256 Mo (comme le bot) | 1,005 [0,990 ; 1,007] | **1,061 [1,039 ; 1,081]** (2,63 contre 2,46 M n/s) |
| 16 Mo | 0,996 [0,982 ; 1,011] | 1,058 [1,041 ; 1,068] |

Recherche identique à la v50 (coup, score, profondeur, nœuds) sur 300 positions à profondeur 10, dont 100 avec un moteur gardé d'une position à l'autre.

## Lecture honnête

- **Aucun gain visible entre les vraies images dans Cloud Build** : 1,001 [0,983 ; 1,051] (EPYC 7B12, machine partagée, table de 16 Mo, mesure très
  dispersée). La t2d, processeur du bot, fait foi, mais le gain dépend de la machine.

- 6 positions, un seul processus sur la machine ; le gain en partie, avec la table pleine, peut différer.
- Le code final gagne un peu moins que le prototype (+6,1 contre +7,8 %) ; les intervalles se recoupent. Retenir environ +6 %.
- Elo non mesuré. Avec 50 à 70 Elo par doublement : environ +4 à +6.
- Une collision de clés reste possible, comme dans la table.

## Conséquences et suite

Recherche identique : pas de match, comme pour les `v26`, `v34` et `v43`. Retour arrière : image `v50`.
`-mtune=znver3`, laissé ouvert dans la fiche précédente, est écarté.

## Liens

- Fichiers : `engine/src/search.cpp` (`cached_eval`), `engine/src/search.h` (`prefetch_tt`), `engine/src/position.cpp` (`key_after`)
- Scripts et journaux : `data/vitesse-memoire-20270102/` du dossier principal (hors git)
- Fiche liée : [coups par étapes](2027-01-02-vitesse-etapes-eval-table.md)
