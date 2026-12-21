# Grandes pages, prefetch de la table, LTO et PGO : +16 % de n/s sans changer la recherche (image v34)

- **Date** : 21/12/2026 (vers 15 h UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue (déployée en image `v34`)
- **Branche / commit** : `vitesse-pgo` @ `3bc46aa` (fusionnée dans `nnue`), mesures initiales sur `1dc5677`
- **Version concernée** : image `v34` (`v19-vitesse-pgo`), mesurée contre `v33`

## Contexte

Question : « il y a des trucs qui ralentissent le bot ? ». Sur la VM du bot (t2d-standard-1), un seul moteur
tourne à ~90 % du CPU, sans processus orphelin. En revanche, la VM est en THP `madvise` et le moteur
en ligne a **0 kB d'AnonHugePages** (RSS 204 Mo) : sa table de hachage tient sur des pages de 4 Ko, donc
presque chaque sondage rate aussi le TLB. Autre constat : la table « 256 Mo » n'en utilise que **192**
(entrées de 24 octets, nombre d'entrées arrondi à la puissance de 2 inférieure : 8 M entrées).

## Décision / résultat

Protocole : Cloud Build (`E2_HIGHCPU_8`, AMD EPYC 7B12), GCC 12.2 (bookworm, comme le Dockerfile),
`-O3 -march=x86-64-v3`, réseau `net23-512-s8`, UCI `Hash 256`, 6 positions × `go movetime 3000` dans une
même session, 3 manches en alternant les variantes. Variante « hp » : table alignée sur 2 Mo +
`madvise(MADV_HUGEPAGE)`, et `__builtin_prefetch` de l'entrée de la table juste après `make_move` (et le
coup nul). La recherche est identique dans toutes les variantes (mêmes coups et mêmes nœuds à profondeur
12, graine 1, sur les 6 positions).

| Variante | Manche 1 | Manche 2 | Manche 3 | Moyenne | Écart |
|---|---|---|---|---|---|
| base (prod) | 2 434 305 | 2 328 942 | 2 398 759 | 2 387 335 | — |
| `-flto` | 2 491 262 | 2 522 592 | 2 392 491 | 2 468 782 | +3,4 % |
| hp | 2 574 088 | 2 456 957 | 2 549 380 | 2 526 808 | +5,8 % |
| hp + `-flto` | 2 770 773 | 2 398 011 | 2 502 286 | 2 557 023 | +7,1 % |
| hp + `-flto` + PGO | 2 808 271 | 2 626 979 | 2 677 127 | 2 704 126 | +13,3 % |

(n/s moyens des 6 recherches.) PGO : profil pris par 6 recherches de 1,5 s, puis `-fprofile-use
-fprofile-correction`.

## Lecture honnête

- Bruit de ±4 % d'une manche à l'autre (machine partagée) : seuls PGO (meilleur des 5 à chaque manche) et
  hp (au-dessus de la base à chaque manche, +5 à +6 %) sortent nettement ; LTO seul (+3 %) est dans le bruit.
- Sur Cloud Build, la THP est en `always` : la base y avait **déjà** ses grandes pages. Les +6 % de hp n'y
  mesurent donc que le prefetch ; sur la VM du bot (THP `madvise`), le gain des grandes pages viendra en
  plus, **non mesuré** ici.
- Machine EPYC 7B12 (Rome), pas la t2d (Milan 7B13) de la prod : à refaire sur une t2d avant déploiement.

## Conséquences et suite

Piste ouverte, sans risque pour le jeu (recherche identique, pas besoin de match Elo) : coder hp sur une
branche, ajouter LTO + PGO au Dockerfile (étape de profil pendant le build), vérifier n/s et
`AnonHugePages` sur une t2d, puis déployer avec l'accord de l'utilisateur. Pistes voisines non mesurées :
entrées de table de 16 octets (256 Mo réels au lieu de 192, change le comportement donc à tester en arène),
futility avant `make_move` (les coups élagués paient aujourd'hui `make_move` + 2 tests d'échec).

## Suite (21/12/2026, vers 15 h 45 UTC) : codé et mesuré sur une t2d

Codé sur la branche `vitesse-pgo` (worktree `chessbot-pgo`, partie de `nnue` @ `7dd6b4c`, **non commitée**) :
table alignée sur 2 Mo + `madvise(MADV_HUGEPAGE)` sous Linux, `prefetch_tt()` après chaque coup et le coup
nul, commande `taudambot bench [profondeur] [reseau]` (signature : 4 158 717 nœuds à profondeur 13), cible
`make pgo`, et Dockerfile en `-flto=auto` + `make pgo PGO_NET=net23-512-s8`. Image de test
`test-vitesse-pgo` (build Cloud Build `a42cd384`, perft OK), aucun tag `vN`, rien de déployé.

Mesure sur une VM t2d-standard-1 temporaire (EPYC 7B13, comme le bot, THP `madvise`), Hash 256,
6 positions × 3 s, 4 manches en alternance :

| Image | Manche 1 | Manche 2 | Manche 3 | Manche 4 | Moyenne | AnonHugePages |
|---|---|---|---|---|---|---|
| v33 (prod) | 3 201 871 | 3 198 597 | 3 216 475 | 3 205 497 | 3 205 610 | 0 kB |
| test-vitesse-pgo | 3 748 550 | 3 681 161 | 3 707 671 | 3 730 276 | 3 716 915 | 196 608 kB |

**+16,0 %** de n/s, écart entre manches sous 1 %. Recherche identique : mêmes coups, scores et nœuds à
profondeur 11 (graine 1) entre `nnue` et `vitesse-pgo` sur 3 positions.

## Suite (21/12/2026, 19 h 40 UTC) : déployé

Commit `3bc46aa` (branche `vitesse-pgo`, `nnue` avancé dessus), image `v34` construite depuis un `git archive`
du commit (build Cloud Build `b2d1f12a`, signature du bench 4 158 717 nœuds, perft OK), version
`v19-vitesse-pgo`, voir `VERSIONS.md`. Gain attendu en jeu : environ +10 Elo (règle d'environ 50 à 70 Elo par
doublement de vitesse en cadence rapide), non mesuré. Retour arrière : image `v33`.

## Liens

- Fichiers : `engine/src/search.cpp` (constructeur de `Searcher`, `negamax`), `lichess-bot-service/Dockerfile`
- Script : `bench.sh` et `cloudbuild.yaml` dans le scratchpad de la session (build Cloud Build
  `977ef8a3-3f01-48ad-bf65-e48601b0f0be`)
- Fiches liées : [Vitesse, choix des coups](2026-12-13-vitesse-choix-des-coups.md)
