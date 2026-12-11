# Moteur de production compilé en x86-64-v3 (AVX2) : +12,8 % de n/s

- **Date** : 11/12/2026 (heures en UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue, déployée le 11/12/2026 à 21:13 UTC (image `v23`, tag `v9-avx2`)
- **Branche / commit** : `nnue` @ `770f634`
- **Version concernée** : `v9-avx2` / image `v23` (retour arrière : `v22`)

## Contexte

L'image de production compilait le moteur en `-march=x86-64-v2` (SSE4.2), par prudence vis-à-vis du processeur
de la VM. L'arène et la datagen compilent déjà en `-march=native` : la production était la seule à se priver
d'AVX2, alors que le calcul du réseau NNUE, vectorisé par le compilateur, en profite directement, et d'autant
plus avec la couche de 512.

## Options envisagées

- **`-march=native`** : écarté, il dépendrait du processeur de la machine Cloud Build.
- **`-march=x86-64-v3`** (AVX2, FMA, BMI2) : retenu. Toutes les machines GCP actuelles l'ont, dont la
  t2d-standard-1 du bot (AMD EPYC 7B13, Milan). Sur une machine sans AVX2, le moteur s'arrêterait au lancement.

## Décision / résultat

Mesure sur une VM Spot t2d-standard-1 (même processeur que le bot), g++ 12.2, `tool bench 3000 net2-512.bin`,
3 mesures alternées :

| Compilation | n/s (3 mesures) | Moyenne |
|---|---|---|
| x86-64-v2 | 3 714 220 / 3 763 023 / 3 696 158 | 3 724 467 |
| x86-64-v3 | 4 230 899 / 4 200 409 / 4 173 984 | 4 201 764 (+12,8 %) |

Comportement identique : évaluations NNUE identiques sur 2 000 FEN (VM t2d) ; recherches à graine fixe
identiques (coup, score, profondeur, nœuds) sur 40 positions, `nnue-check` OK sur 200 positions (portable).
`tool search` accepte pour cela un réseau en 5e argument.

## Lecture honnête

+12,8 % de vitesse à comportement identique, soit de l'ordre de +10 Elo selon la règle usuelle (un doublement
de vitesse vaut quelques dizaines d'Elo à ces cadences) : moins que les +20 à +50 estimés avant la mesure. Pas
de match d'arène : à recherche identique, seul le temps change, l'effet est sûr mais petit. Le compilateur
vectorise mal une partie du calcul ; des intrinsèques AVX2 écrites à la main dans `nnue.cpp` pourraient
gagner davantage (non mesuré).

## Conséquences et suite

- Déployé en image `v23` (commit `770f634`), cf. `VERSIONS.md`.
- Piste : `screlu_dot` et la mise à jour de l'accumulateur en intrinsèques AVX2.

## Liens

- Fichiers : `lichess-bot-service/Dockerfile`, `engine/src/tool_main.cpp`
- Fiches liées : [Réseau NNUE 512](2026-12-11-net2-512.md)
