# Exécutables Windows et Linux prêts pour une release, calcul du réseau 14 fois plus rapide sans AVX2

- **Date** : 27/12/2026
- **Type** : Décision + résultat
- **Statut** : En test (fichiers prêts, rien de publié)
- **Branche / commit** : `smp-v47`, non commité, à partir de `a152ac6`
- **Version concernée** : `Taudambot 1.0` (numéro proposé), moteur de la `v47` avec l'option `Threads`

## Contexte

Les testeurs du CCRL ont besoin d'un exécutable qui se lance seul. `engine/Makefile` intégrait encore `net23l` au lieu de
`net234l`, et aucun exécutable Windows 64 bits n'avait été essayé.

## Décision / résultat

- Réseau intégré : `net234l-512-s8-tri`.
- `tools/build_release.sh` et `tools/release.yaml` : 4 fichiers sans dépendance, compilés avec profil (PGO) et LTO sur Cloud Build.
- Nom UCI avec version (`Taudambot 1.0`) pour ces fichiers seulement.
- Sans AVX2, le réseau à couches se calculait nombre par nombre. Nouvelle version SSE4.1, même résultat exact.

| Fichier (`dist/`) | `bench 13` | n/s sur Cloud Build |
|---|---|---|
| Linux avx2 | 1 660 078 | 1,81 M |
| Linux sse42 | 1 660 078 | 1,69 M (0,12 M avant) |
| Windows avx2 (sous Wine) | 1 660 078 | 1,94 M |
| Windows sse42 (sous Wine) | 1 660 078 | 1,72 M (0,10 M avant) |

Chaque fichier passe `tools/check_threads.sh` avec 8 threads (positions, ponder, stop, pendule courte). Les deux fichiers
Windows le passent aussi sur le portable, sous Windows 11.

Contrôles du code à plusieurs threads, avant le match à 2 cœurs : `Threads=1` contre la v47, même recherche et même vitesse
(3 passages de `bench 13` alternés : 2,07 M n/s en moyenne pour la v47, 2,05 M pour la branche) ; ThreadSanitizer à 4 threads, aucune alerte.

Repère au CCRL Blitz du 25/12 : 8 cœurs rapportent +74 en médiane aux 43 moteurs classés entre 3500 et 3600 sur un cœur.

## Lecture honnête

- Vitesses relevées pendant que d'autres essais tournaient : elles valent à 10 ou 20 % près.
- Pas d'essai sur un vrai processeur sans AVX2. Parties sous interface et force à 8 threads : voir la suite.

## Suite (27/12/2026) : parties sous Cute Chess, 8 cœurs contre 1

Cute Chess 1.5.1 (`cutechess-cli`), Windows 11, les deux fichiers Windows l'un contre l'autre en 5+0.05, Hash 64 : 6 parties
terminées normalement (1 mat, 5 nulles), dont 4 à 8 threads de chaque côté (703 coups), sans avertissement ni défaite
au temps. Non essayés : la fenêtre graphique, Arena, les fichiers Linux sous une interface.

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| 8 threads contre `a152ac6` (1 thread) | 10+0.1 | 300 | 73,0 % (139 V / 160 N / 1 D) | +173 [+148 ; +199] |

`net234l-512-s8` et table de 256 Mo des deux côtés, sans ponder, 0 défaite au temps, nombre de parties fixé d'avance, paires
[0, 0, 41, 80, 29]. VM Spot c2d-highcpu-56, 3 parties en parallèle, un cœur physique par thread. Moteur compilé sur la VM à
partir du même code, pas le fichier publié. Vitesse : 17 599 922 n/s à 8 threads contre 2 286 966 à 1 (×7,7).

C'est le moteur contre lui-même, à cadence courte : le gain au CCRL sera nettement plus faible (médiane +74).

## Conséquences et suite

Choisir le numéro de version, commiter, puis release GitHub et annonce sur TalkChess. `EMBED_NET` est à changer dans
`engine/Makefile`, et `NET` dans `tools/build_release.sh`, à chaque nouveau réseau de production.

## Liens

- Fichiers : `dist/` (non suivi par git), copie dans `gs://taudambot-chess-nnue/release/1.0/`
- Fiches liées : [réseau intégré](2026-12-25-reseau-integre.md), [deux cœurs](2026-12-27-deux-coeurs.md)
