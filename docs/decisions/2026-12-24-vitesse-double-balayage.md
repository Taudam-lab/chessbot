# Choix du coup balayé deux fois et coups élagués joués pour rien : +22 % de n/s sur t2d à recherche identique

- **Date** : 24/12/2026
- **Type** : Décision + résultat
- **Statut** : Retenue, déployée le 24/12/2026 à 09:44 UTC (image `v43`, tag `v28-vitesse-2`)
- **Branche / commit** : `vitesse-choix-coup` @ `197d1d5`, fusionnée dans `nnue` @ `65c5c7b`
- **Version concernée** : `v28-vitesse-2` / image `v43` (référence et retour arrière : image `v42`)

## Contexte

Question : « tu saurais trouver des endroits dans le code qui permettent d'accélérer le bot ? ». Profil `perf` de
`taudambot bench 13` avec `net23-512-s8` (sans PGO) : `negamax` 33 %, mise à jour de l'accumulateur 14 %, sortie du
réseau 9 %. Dans `negamax`, le balayage des scores (`best_index`) est le premier poste de calcul.

## Décision / résultat

GCC 12.2, `-O3 -march=x86-64-v3 -flto` + PGO comme en production, conteneur Docker sur le portable (i5-1135G7). Cycles
CPU, démarrage déduit, 7 manches entrelacées, médiane [quartiles] par rapport à la base.

| Changements (cumulés) | Cycles, profondeur 11 | Cycles, profondeur 13 |
|---|---|---|
| 1. Un seul balayage par coup, maximum sans branchement | ×0,791 [0,726 ; 0,800] | ×0,738 [0,676 ; 0,753] |
| 2. + entrées de table de 32 octets alignées | ×0,795 [0,713 ; 0,797] | non mesuré |
| 3. + accumulateur aligné, pas de copie au coup nul, Zobrist sans garde | ×0,808 [0,748 ; 0,821] | non mesuré |
| 4. + légalité et échec testés avant `make_move` pour les coups élagués | ×0,715 [0,654 ; 0,738] | non mesuré |
| **1 et 4 seulement** | non mesuré | **×0,718 [0,696 ; 0,736]** |

1. Depuis `SEE_ORDER` (v38), la boucle appelle `best_index`, puis `pick_move` refait le même balayage.
4. Un coup futile ou perdant paie `make_move`, deux tests d'échec et `unmake_move` avant d'être écarté.

Recherche identique pour 1 et 4 : 3 544 225 nœuds au bench 13, et mêmes coup, score, profondeur et nœuds sur 60 positions
de `data/eval_sample.jsonl` à profondeur 12.

## Lecture honnête

- Portable très bruité ; les cycles évitent l'effet de la fréquence, pas celui de la charge. Le changement 1 est
  net ; l'apport de 4 en plus de 1 est petit à profondeur 13 (les quartiles se recoupent).
- ×0,718 en cycles ferait environ +39 % de n/s ici. Processeur Intel : le gain sur la t2d (AMD Milan) est inconnu.
- 2 et 3 n'apportent rien de visible. Le bench est court : 2 pourrait compter avec une table pleine, non testé.
- Elo non mesuré.

## Suite (24/12/2026, 09 h 30 UTC) : mesuré sur une t2d

Changements 1 et 4 codés sur la branche. VM Spot t2d-standard-1 (EPYC 7B13, comme le bot), GCC 12.2, options et PGO du
Dockerfile, référence recompilée depuis `840824b` (moteur de la `v42`), mesures alternées.

| Mesure | Référence (n/s) | Branche (n/s) | Écart |
|---|---|---|---|
| UCI, `Hash 256`, 6 positions × 3 s, moyenne de 4 manches | 2 936 573 | 3 584 966 | **+22,1 %** |
| `bench 13`, moyenne de 5 passes | 3 286 834 | 4 036 779 | +22,8 % |

Les plages ne se recoupent pas (UCI : 2,90 à 2,97 M contre 3,56 à 3,63 M). Une passe du bench de la branche est basse
(3,59 M contre 4,07 à 4,20 M), sans cause connue.

Recherche identique : 3 544 225 nœuds au bench 13 ; mêmes coup, score, profondeur et nœuds sur 100 positions à
profondeur 12. Tests de légalité et d'échec sans jouer le coup : 0 écart sur 11 069 676 coups. perft OK.

Elo non mesuré ; environ +15 à +20 selon la règle de 50 à 70 Elo par doublement de vitesse.

## Conséquences et suite

Déployé en image `v43` (cf. `VERSIONS.md`), sans match : seul le temps change. L'arène Lichess de 10 h 00 UTC se joue avec.

## Liens

- Patch (1 et 4) : `data/vitesse/choix-coup-et-elagage-avant-coup.patch` (hors git)
- Fichiers : `engine/src/search.cpp` (`best_index`, `pick_move`, `negamax`), `engine/src/position.cpp`
- Fiches liées : [choix des coups](2026-12-13-vitesse-choix-des-coups.md),
  [compilation et table](2026-12-21-vitesse-compilation-table.md), [tri des prises](2026-12-22-tri-prises-perdantes.md)
