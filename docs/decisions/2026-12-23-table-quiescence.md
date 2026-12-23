# Table de transposition en quiescence : pas de gain de temps à profondeur 10 et 12

- **Date** : 23/12/2026
- **Type** : Résultat
- **Statut** : Non concluante (aucun gain visible, pas de match lancé)
- **Branche / commit** : prototype jetable à partir de `nnue` @ `55b1830`, non versionné
- **Version concernée** : aucune

## Contexte

`quiescence()` ne lit ni n'écrit la table de transposition, et l'éval NNUE est recalculée à chaque nœud. Beaucoup
de moteurs font l'inverse. L'entrée de la table a 2 octets libres, l'éval y tient sans l'agrandir.

## Décision / résultat

Deux options : `EVAL_TT` (éval brute gardée dans la table) et `QS_TT` (lecture, coupures et écriture en quiescence).
80 positions de `data/eval_sample.jsonl`, réseau `net23-512-s8`, table de 64 Mo vidée à chaque position, portable.
Rapports à la recherche actuelle (moyenne géométrique, IC 95 %) :

| Options | Profondeur | Nœuds | Temps |
|---|---|---|---|
| aucune | 10 | ×1,000 (identique sur 80/80) | ×0,975 [0,935 ; 1,018] |
| `EVAL_TT` | 10 | ×1,000 (identique sur 80/80) | ×1,003 [0,966 ; 1,042] |
| `EVAL_TT` + `QS_TT` | 10 | ×1,057 [0,975 ; 1,147] | ×0,966 [0,881 ; 1,062] |
| `EVAL_TT` + `QS_TT` | 12 | ×1,090 [0,999 ; 1,186] | ×0,988 [0,902 ; 1,085] |

## Lecture honnête

- Les nœuds coûtent un peu moins cher, mais il en faut un peu plus : le temps ne bouge pas de façon visible.
- Binaire 32 bits, 4 recherches en parallèle : les temps sont bruités (±4 % entre deux recherches identiques).
- Pas de match : un gain ou une perte d'Elo de quelques points reste possible.

## Conséquences et suite

Pas de match d'arène proposé. Le moteur du dépôt n'est pas modifié.

## Liens

- Fichiers : `engine/src/search.cpp` (`negamax`, `quiescence`, `store`)
- Fiche liée : [parades en quiescence](2026-12-22-parades-quiescence.md)
