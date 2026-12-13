# Choix des coups sans tri complet, échec transmis, SCReLU en AVX2 : +11,4 % de n/s à jeu identique

- **Date** : 13/12/2026
- **Type** : Décision + résultat
- **Statut** : Retenue, déployée le 13/12/2026 à 21:19 UTC (image `v26`, tag `v11-vitesse`)
- **Branche / commit** : `vitesse` @ `0403c4f`, fusionnée dans `nnue` @ `dcc3a71`
- **Version concernée** : `v11-vitesse` / image `v26` (référence et retour arrière : image `v25`, commit `a516670`)

## Contexte

Relecture du moteur à la recherche de calculs inutiles. Chaque nœud triait toute la liste des coups, alors que la
plupart coupent dès les premiers ; l'échec était calculé deux fois (par le père, puis par le fils) ; le compilateur
vectorisait mal `screlu_dot`.

## Décision / résultat

VM Spot t2d-standard-1 (AMD EPYC 7B13, comme le bot), g++ en `-O3 -march=x86-64-v3`, net2-512, `tool search 14` à
graine fixe sur 10 positions (45,4 M de nœuds), 5 mesures alternées. Chaque ligne s'ajoute à la précédente :

| Version | Commit | n/s (moyenne) | Écart avec la v25 |
|---|---|---|---|
| v25 | `a516670` | 3 540 050 | – |
| + choix des coups au fur et à mesure | `1eacfa6` | 3 787 810 | +7,0 % |
| + échec transmis au fils | `016ff98` | 3 820 390 | +7,9 % |
| + SCReLU en AVX2 | `0403c4f` | 3 945 075 | **+11,4 %** |

Jeu identique : coup, score, profondeur et nœuds égaux sur 60 positions à profondeur 11 et 10 à profondeur 14 ;
évaluations égales sur 3 000 FEN ; `nnue-check` OK sur 200 positions ; perft OK.

## Lecture honnête

- Le total est net (les plages de mesure de la v25 et de la version finale ne se recoupent pas). L'apport de
  l'échec transmis (+0,9 point) est de l'ordre du bruit.
- Gain d'Elo non mesuré, estimé à une dizaine. À recherche identique, seul le temps change.
- Sur Intel (Cloud Build), le même ensemble donnait environ +13 %, dont +10,5 % pour le choix des coups.

## Conséquences et suite

Déployé en image `v26` (cf. `VERSIONS.md`). Autre piste relevée : ne noter la case de prise en
passant que si un pion adverse peut prendre (−6,3 % de nœuds à profondeur 14 sur 10 positions) ; elle change le
jeu, donc à valider en arène.

## Liens

- `engine/src/search.cpp` (`pick_move`, `negamax`), `engine/src/nnue.cpp` (`screlu_dot`)
- Fiche liée : [Compilation AVX2](2026-12-11-compilation-avx2.md)
