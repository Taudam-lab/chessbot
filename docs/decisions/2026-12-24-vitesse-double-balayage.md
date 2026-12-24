# Choix du coup balayé deux fois et coups élagués joués pour rien : −28 % de cycles à recherche identique

- **Date** : 24/12/2026
- **Type** : Résultat
- **Statut** : En test (prototype mesuré sur le portable, rien dans `engine/`, rien de déployé)
- **Branche / commit** : prototype à partir de `nnue` @ `840824b`, patch hors git
- **Version concernée** : aucune (référence : moteur de l'image `v42`)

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

## Conséquences et suite

Prochaine étape, avec l'accord de l'utilisateur : coder 1 et 4 sur une branche, mesurer les n/s sur une t2d-standard-1
contre l'image `v42`, puis déployer.

## Liens

- Patch (1 et 4) : `data/vitesse/choix-coup-et-elagage-avant-coup.patch` (hors git)
- Fichiers : `engine/src/search.cpp` (`best_index`, `pick_move`, `negamax`), `engine/src/position.cpp`
- Fiches liées : [choix des coups](2026-12-13-vitesse-choix-des-coups.md),
  [compilation et table](2026-12-21-vitesse-compilation-table.md), [tri des prises](2026-12-22-tri-prises-perdantes.md)
