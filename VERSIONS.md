# Versions déployées et résultats

Historique des versions du bot Lichess **Taudambot** (compte BOT sur lichess.org), de ce qui a changé
entre elles, de ce qu'on a mesuré et de ce qui reste à prouver. Tous les horaires sont en UTC.

État au **24/12/2026**.

## Résumé

| Version (tag de suivi) | Déployée | Ce qui change | Parties Lichess | Score |
|---|---|---|---|---|
| `v1-uci-launch` | 16/09/2026 (tag 19:47) | Première version : moteur alpha-beta en CPython, évaluation classique, 0,5 vCPU. Le 19/09, le conteneur passe à 1 vCPU sans changer le code | 297 | 33,7 % (84 V / 32 N / 181 D) |
| `v2-pypy-warmup` | 20/09/2026 (image `v5`, tag 15:43) | Moteur sous PyPy, chauffe du JIT, gestion de l'incrément, `move_overhead` 2000 → 1000 ms | 6 | 83,3 % (5 V / 0 N / 1 D) |
| `v3-pions-captures` | 29/11/2026 (image `v8` sur GCP, tag 22:34) | Structure de pions dans l'évaluation, générateur de captures maison pour la quiescence | – | – |
| `v4-moteur-cpp` | 01/12/2026 (image `v9` sur GCP, tag 22:23) | Moteur réécrit en C++ (`engine/`), même algorithme que la v3, environ 30 fois plus rapide | – | – |
| `v4-livre-elite` | 02/12/2026 (image `v10`, 22:14) | Même moteur, livre d'ouvertures tiré de la Lichess Elite Database | – | – |
| `v5-nnue` | 06/12/2026 (image `v11`, tag 12:02) | Évaluation par réseau NNUE (768 → 256×2 → 1) à la place de l'évaluation classique | – | – |
| `v5-livre-best-move` | 06/12/2026 (image `v13`, tag 13:16 UTC) | Même moteur ; le livre joue toujours son coup de plus gros poids (`best_move`) au lieu d'un tirage pondéré | – | – |
| `v6-elagage` | 07/12/2026 (image `v16`, tag 20:47) | Reverse futility, futility et null move adaptatif dans la recherche ; part de la pendule selon l'avancement de la partie. +191 Elo en arène contre la `v15` | – | – |
| `v6-noirs-e5` | 07/12/2026 (image `v17`, tag 21:22 UTC) | Même moteur ; avec les Noirs, le livre répond 1...e5 à 1.e4 au lieu de 1...c5 | – | – |
| `v7-ponder` | 07/12/2026 (image `v20`, tag 22:27 UTC) | Réflexion sur le temps adverse (`go ponder` / `ponderhit`) ; `move_overhead` 500 ms de la `v19`. +69 Elo en arène contre le moteur de la `v16` | – | – |
| `v8-net2` | 09/12/2026 (image `v21`, tag 21:35 UTC) | Réseau NNUE `net2` (600 M positions jouées par le bot avec `net1`) à la place de `net1` ; même moteur, même livre. +357 Elo en arène contre `net1` | – | – |
| `v9-net2-512` | 11/12/2026 (image `v22`, tag 19:49 UTC) | Réseau NNUE `net2-512` (768 → 512×2 → 1, mêmes données que `net2`, 8 époques) ; le moteur lit les réseaux de 256 ou 512. +68 Elo en arène contre `net2` | – | – |
| `v9-avx2` | 11/12/2026 (image `v23`, tag 21:13 UTC) | Même moteur et même réseau que la `v9-net2-512`, compilé en `x86-64-v3` (AVX2) au lieu de `x86-64-v2` : +12,8 % de n/s sur la VM du bot, recherche identique | – | – |
| `v10-spsa` | 13/12/2026 (image `v24`, tag 18:54 UTC) | 11 constantes de recherche (élagages, LMR, delta pruning) réglées par SPSA ; même réseau, même livre. En arène contre la `v23` : +21 Elo [−3 ; +45] en 10+0.1, +28 [+6 ; +50] en 30+0.3 | – | – |
| `v11-historique` | 13/12/2026 (image `v25`, tag 20:32 UTC) | Pénalité d'historique + mise à jour gravity pour l'ordre des coups calmes, par-dessus la `v10-spsa`. +10 Elo [−4 ; +23] en arène contre le moteur de la `v24` (1 200 parties en 10+0.1) : gain probable, pas démontré | – | – |
| `v11-vitesse` | 13/12/2026 (image `v26`, tag 21:19 UTC) | Même jeu que la `v11-historique`, +11,4 % de n/s sur la VM du bot : choix des coups sans tri complet, échec transmis au fils, SCReLU en AVX2. Pas de match d'arène (recherche identique) | – | – |
| `v12-prises-perdantes` | 13/12/2026 (image `v27`, tag 22:04 UTC) | Élagage des prises perdantes (échange statique) en quiescence et dans les 4 derniers demi-coups, par-dessus la `v11-vitesse`. +34 Elo [+17 ; +52] en arène contre le moteur de la `v25` (737 parties en 10+0.1) | – | – |
| `v13-correction-singulieres` | 14/12/2026 (image `v28`, tag 20:09 UTC) | Historique de correction de l'éval statique et extensions singulières (dès la profondeur 8), par-dessus la `v12-prises-perdantes`. +70 Elo [+48 ; +92] en arène contre le moteur de la `v27` (500 parties en 10+0.1) | – | – |
| `v14-hash-256` | 14/12/2026 (image `v29`, tag 22:12 UTC) | Table de transposition de 256 Mo au lieu de 16, non vidée entre les recherches ; sinon jeu identique à la `v13-correction-singulieres`. +44 Elo [+23 ; +64] en arène contre la `v28` en 60+1 (400 parties) | – | – |
| `v15-sorties-par-phase` | 15/12/2026 (image `v30`, tag 22:07 UTC) | Réseau `net2-512-s8` : mêmes données et couche cachée que `net2-512`, mais 8 sorties selon le nombre de pièces ; moteur de la `v14-hash-256`. +13 [+3 ; +24] Elo en arène contre `net2-512` en 10+0.1 (2 054 parties) | – | – |
| `v16-donnees-gen3` | 19/12/2026 (image `v31`, tag 10:56 UTC) | Réseau `net23-512-s8` : même architecture que `net2-512-s8`, entraîné sur la gen 2 et la gen 3 (661 M de positions jouées par la `v15` avec `net2-512-s8`) ; moteur de la `v15`. +68 [+54 ; +82] Elo en arène contre `net2-512-s8` en 10+0.1 (1 200 parties) | – | – |
| `v17-nullmove-table` | 20/12/2026 (image `v32`, tag 19:22 UTC) | Réduction du null move selon l'avance sur beta (un demi-coup par tranche de 200 centipions, 3 au plus) et coup de la table gardé quand aucun coup n'atteint alpha, par-dessus la `v16-donnees-gen3`. +33 [+20 ; +47] Elo en arène contre la `v31` en 10+0.1 (1 000 parties) ; chacun seul : +20 et +21 | – | – |
| `v18-aspiration-iir` | 21/12/2026 (image `v33`, tag 12:39 UTC) | Fenêtres d'aspiration à la racine (±25 centipions dès la profondeur 5, élargies à chaque échec) et IIR (un demi-coup de moins sans coup de la table, dès la profondeur 4), par-dessus la `v17-nullmove-table`. Chacune seule contre la `v31` : +31 [+12 ; +51] et +38 [+17 ; +60] (SPRT) ; les quatre changements des `v17` et `v18` ensemble : +74 [+60 ; +88] contre la `v31` (1 000 parties en 10+0.1). Contre la `v32` directement : +30 [+14 ; +46] (686 parties, match arrêté) | – | – |
| `v19-vitesse-pgo` | 21/12/2026 (image `v34`, tag 19:47 UTC) | Même jeu que la `v18-aspiration-iir`, +16,0 % de n/s sur une t2d comme celle du bot (3,72 M contre 3,21 M, Hash 256) : table de hachage sur grandes pages (le moteur n'en avait aucune) avec prefetch, compilation LTO et guidée par profil (PGO). Pas de match d'arène (recherche identique, mêmes nœuds à profondeur fixe) | – | – |
| `v20-temps-70` | 21/12/2026 (image `v35`, tag 21:00 UTC) | Gestion du temps : une nouvelle profondeur est lancée jusqu'à 70 % du budget au lieu de 50 % (sur Lichess, une recherche ne prenait en médiane que 49 % de sa limite souple) ; moteur de la `v19-vitesse-pgo`, recherche identique à profondeur fixe. +20 [+5 ; +36] Elo contre la `v33` en 30+0.3, sans ponder (629 parties, SPRT) ; budget ×1,5 aussi gagnant (+15 [+3 ; +27]) mais non déployé. Pas de match avec ponder ni à cadence longue | – | – |
| `v21-spsa-2` | 21/12/2026 (image `v36`, tag 21:36 UTC) | Second réglage SPSA de 8 constantes de recherche, par-dessus la `v20-temps-70` : extensions singulières dès la profondeur 6 (marge 1, doubles 19), correction /19, aspiration ±26, IIR dès la profondeur 3, null move /185. +21 [+7 ; +35] Elo en arène contre la `v33` en 10+0.1 (930 parties, SPRT [0 ; 5] non conclu, match arrêté) ; pas de match direct contre la `v35` | – | – |
| `v22-memoire` | 22/12/2026 (image `v37`, en ligne 09:52 UTC) | Mémoire entre les coups d'une partie, par-dessus la `v21-spsa-2` : table de transposition gardée (deux cases par position, la moins utile remplacée), historique des coups calmes divisé par 2 au lieu d'être effacé, profondeurs déjà connues non comptées comme stables. +50 [+24 ; +76] Elo en arène contre la `v36` en 10+0.1, sans ponder (260 parties, SPRT accepté) ; gain sans doute surestimé (arrêt précoce) et plus petit avec ponder, non mesuré | – | – |
| `v23-tri-prises` | 22/12/2026 (image `v38`, en ligne 10:19 UTC) | Prises dont l'échange perd plus de 50 centipions essayées après les coups calmes, par-dessus la `v22-memoire`. Déployé pendant le match contre la `v36` (10+0.1, sans ponder) : +22 [+4 ; +41] Elo à 499 parties, puis +8 [−4 ; +19] à 1 261, match arrêté sans verdict : gain non confirmé. Pas de match contre la `v37` | – | – |
| `v24-lmr-racine` | 22/12/2026 (image `v39`, en ligne 14:51 UTC) | Les coups calmes tardifs sont réduits (LMR) aussi à la racine, par-dessus la `v23-tri-prises`. +16 [+4 ; +28] Elo en arène contre le moteur de la `v38` en 10+0.1, sans ponder (1 105 parties, SPRT accepté) ; gain sans doute un peu surestimé (arrêt sur verdict) | – | – |
| `v25-livre-corrige` | 23/12/2026 (image `v40`, en ligne 11:16 UTC) | Livre corrigé, même moteur que la `v24-lmr-racine` : 50 coups qui perdaient 20 centipions ou plus selon les évaluations Stockfish publiques de Lichess sont remplacés. Aucun match ; gain attendu très faible (fautes rencontrées dans environ 5 % des parties) | – | – |
| `v26-temps-ponder` | 23/12/2026 (image `v41`, en ligne 19:30 UTC) | Plus de temps quand le bot réfléchit sur le temps adverse, par-dessus la `v25-livre-corrige` : le temps réfléchi avant le coup adverse ne compte que pour moitié, budget +25 %. Déployé pendant le match contre le moteur de la `v39` (60+0.6, ponder des deux côtés) : +9 [−3 ; +21] Elo à 746 parties, puis +5 [−5 ; +16] à la fin du match (1 000 parties, SPRT sans verdict) : gain non confirmé ; pendule finale médiane 11 s au lieu de 30 | – | – |
| `v27-spsa-3` | 23/12/2026 (image `v42`, en ligne 22:38 UTC) | Réglage SPSA de 16 constantes de recherche avec `net23`, par-dessus la `v26-temps-ponder` : null move plus fort (3 + profondeur/3), marges de reverse futility, de futility et d'échange statique, élagage des coups calmes perdants jusqu'à la profondeur 6. +20 [+5 ; +34] Elo en arène contre le moteur de la `v40` en 10+0.1, sans ponder (618 parties, SPRT accepté) ; gain sans doute un peu surestimé (arrêt sur verdict), pas de match direct contre la `v41` | – | – |
| `v28-vitesse-2` | 24/12/2026 (image `v43`, en ligne 09:44 UTC) | Même jeu que la `v27-spsa-3`, +22,1 % de n/s sur une t2d comme celle du bot (3,58 M contre 2,94 M, Hash 256) : un seul balayage de la liste par coup au lieu de deux, légalité et échec testés sans jouer les coups élagués. Pas de match d'arène (recherche identique, mêmes nœuds à profondeur fixe) | – | – |
| `v29-net23l` | 24/12/2026 (image `v45`, en ligne 11:05 UTC) | Réseau `net23l-512-s8` : deux petites couches de plus (512×2 → 16 → 32 → 1 pour chacune des 8 tranches de pièces), mêmes données que `net23`, erreur de validation −2,9 %. Neurones rangés par `tools/sort_neurons.py` pour en calculer moins. 16,2 % de n/s en moins sur une t2d comme celle du bot (2,84 M contre 3,39 M, Hash 256). En arène contre `net23` en 10+0.1, sans ponder : +15 [+3 ; +27] Elo sur le moteur de la `v42` (1 176 parties, SPRT accepté), +4 [−5 ; +13] sur celui de la `v39` (2 000 parties), +8 [+1 ; +15] au total. Pas de match sur le moteur de la `v43` | – | – |
| `v30-donnees-gen4` | 26/12/2026 (image `v46`, en ligne 16:23 UTC) | Réseau `net234l-512-s8` : même architecture que `net23l`, entraîné sur gen 2 + 3 + 4 (2,31 milliards de positions au lieu de 1,26), époque 8. En arène contre `net23l` en 10+0.1, sans ponder : +45 [+21 ; +69] Elo (302 parties, SPRT accepté, donc sans doute un peu surestimé). 1,4 % de n/s en moins que la `v45` sur une t2d [0,1 ; 2,8] | – | – |
| `v31-coups-calmes` | 27/12/2026 (image `v47`, en ligne 06:30 UTC) | Coups calmes, trois techniques activées ensemble : historique de continuation lu aussi par la LMR et gardé d'un coup à l'autre (`CONT_HIST_PLIES=2`), LMR logarithmique (`LMR_LOG=1`), élagage des coups tardifs (`LMP_DEPTH=4`). Réseau de la `v30-donnees-gen4`. En arène contre le moteur de la `v46` en 10+0.1, sans ponder : +13 [+3 ; +24] Elo (1 081 parties, SPRT accepté, donc sans doute un peu surestimé). Valeurs de départ, pas encore réglées par SPSA ; rien de mesuré à cadence plus longue | – | – |
| `v32-net234m` | 01/01/2027 (image `v48`, en ligne 19:18 UTC) | Réseau `net234m-512-s8` : `net234l` entraîné 4 époques de plus sur les mêmes 2,31 milliards de positions, avec les parties dispersées sur toute l'époque au lieu de passer d'un bloc. Même architecture, moteur de la `v31-coups-calmes`. En arène contre `net234l` en 10+0.1, sans ponder : +6 [+0 ; +12] Elo (4 000 parties, plafond atteint sans verdict SPRT), gain probable mais non confirmé. Vitesse mesurée dans les deux images : −0,9 % de n/s (1,465 M contre 1,478 M, deux passages chacune), dans le bruit. | – | – |
| `v33-vitesse-3` | 02/01/2027 (image `v49`, en ligne 12:00 UTC) | Coups générés par étapes (coup de la table, prises, coups calmes, prises perdantes) et éval brute gardée dans la table. Réseau et réglages de la `v32-net234m`. +7,2 % [+6,5 ; +8,6] de n/s contre l'image `v48` (Cloud Build, EPYC 7B12), +8,3 % [+7,1 ; +10,5] sur une t2d contre le commit `5dd0f76`. Recherche presque identique : les coups calmes sont notés avec un historique plus récent. En arène contre `5dd0f76` en 10+0.1, sans ponder : +6 [−0,5 ; +12,7] Elo (2 808 parties, match arrêté avant les 4 000 prévues), gain probable mais non confirmé | – | – |
| `v34-fausses-nulles` | 02/01/2027 (image `v50`, en ligne 12:29 UTC) | Une position jouée avant la racine ne compte comme nulle qu'à sa troisième occurrence, comme la règle ; avant, le moteur en position perdante croyait tenir la nulle dès la deuxième. Réseau et réglages de la `v33-vitesse-3`, même recherche quand la partie n'a pas de répétition (5 083 729 nœuds au `bench 15` dans les deux images) et même vitesse. Pas de match (choix de l'utilisateur) ; sur la `v29`, la même correction avait donné +3 [−16 ; +23] Elo | – | – |
| `v35-cache-evals` | 02/01/2027 (image `v51`, en ligne 13:13 UTC) | Cache d'évals de 2 Mo (une éval calculée sur cinq portait sur une position évaluée peu avant) et entrée de la table préchargée avant de jouer le coup au lieu d'après. Réseau et réglages de la `v34-fausses-nulles`, recherche identique. +6,1 % [+3,9 ; +8,1] de n/s contre la `v50` sur une t2d comme celle du bot, table de 256 Mo ; aucun écart visible dans Cloud Build (EPYC 7B12, mesure très dispersée). Pas de match d'arène (recherche identique) | – | – |

**Lecture honnête : il est trop tôt pour conclure sur la v2.** Six parties donnent un intervalle de confiance à
95 % d'environ 44 % à 97 %. Le score de la v1 mélange aussi deux configurations matérielles (voir plus bas).

Classements Lichess relevés le 20/09/2026 : **bullet 1879** (±45, 84 parties), **blitz 1786** (±46, 73 parties,
1782 juste avant les premières parties de la v2). Rapide et classique : pas de partie jouée.

Les images déployées entre la v2 et la v3 (jusqu'à `v7`, première image sur GCP le 27/11) n'ont pas reçu de tag :
leurs parties sont comptées dans `v2-pypy-warmup`, dont le score mélange donc plusieurs versions du moteur.

## Infrastructure

**Depuis le 27/11/2026, le bot tourne sur GCP Compute Engine** : projet `taudambot-chess`, VM `chessbot-lichess-bot`
(e2-medium, europe-west1-b, Container-Optimized OS). L'image est construite par Cloud Build
(`lichess-bot-service/gcp/cloudbuild.yaml`) ; au démarrage, la VM lit le token Lichess dans Secret Manager et lance
l'image indiquée par la métadonnée `chessbot-image` (`lichess-bot-service/gcp/startup.sh`). L'abonnement Azure
ci-dessous a disparu le 23/11/2026.

| Date | Image | Changement |
|---|---|---|
| 27/11 | `v7` (commit `cae88e5`) | Premier déploiement sur GCP |
| 29/11 | `v8` (commit `551db83`) | Version `v3-pions-captures` |
| 01/12 | `v9` (commit `eab0f4d`) | Version `v4-moteur-cpp` : moteur C++, PyPy retiré de l'image |
| 02/12 | `v10` (commit `a26c8aa`) | Version `v4-livre-elite` : livre Lichess Elite |
| 06/12 | `v11` (commit `16ea6cb`) | Version `v5-nnue` : réseau `net1.bin` chargé par l'option UCI `EvalFile` |
| 06/12 | `v12` (commit `021965e`) | Même moteur (`v5-nnue`) ; matchmaking : défi après 1 min d'inactivité au lieu de 5, cadence Rapide ajoutée (10+1, 10+2, 10+5), plus de nouveau défi à un bot qui a refusé |
| 06/12 | `v13` (commit `853dc28`) | Version `v5-livre-best-move` : `polyglot.selection: best_move` (même livre, même moteur, matchmaking de la `v12`) |
| 06/12 | `v14` (commit `28cde81`) | Même moteur et même livre ; parties classées uniquement (`challenge.modes: [rated]`, `matchmaking.challenge_mode: rated`) |
| 06/12 | `v15` | Même moteur ; livre reconstruit avec `--min-games 10` au lieu de 50 |
| 07/12 | `v16` (commit `3a48686`) | Version `v6-elagage` : élagages de la recherche et gestion du temps (voir plus bas) |
| 07/12 | `v17` (commit `9f61901`) | Version `v6-noirs-e5` : même moteur que la `v16`, livre modifié par `tools/book_prefer.py` pour répondre 1...e5 à 1.e4 |
| 07/12 | `v19` | Même moteur et même livre que la `v17` ; `move_overhead` 1000 → 500 ms (voir « Latence et `move_overhead` ») |
| 07/12 | `v20` (commit `5cdd4ac`) | Version `v7-ponder` : réflexion sur le temps adverse (voir plus bas), `move_overhead` 500 ms et livre de la `v19`. Retour arrière : image `v19` |
| 09/12 | `v21` | Version `v8-net2` : réseau `net2.bin` au lieu de `net1.bin`, moteur, livre et réglages de la `v20`. Retour arrière : image `v20` |
| 11/12 | `v22` | Version `v9-net2-512` : réseau `net2-512.bin` au lieu de `net2.bin` ; moteur de la `v21` plus la lecture des réseaux de 512. Retour arrière : image `v21` |
| 11/12 | `v23` | Version `v9-avx2` : moteur compilé en `x86-64-v3` (AVX2), sinon identique à la `v22`. Retour arrière : image `v22` |
| 13/12 | `v24` (commit `7c4360b`) | Version `v10-spsa` : constantes de recherche réglées par SPSA, aussi exposées en options UCI ; sinon identique à la `v23`. Retour arrière : image `v23` |
| 13/12 | `v25` (commit `d3549b3`) | Version `v11-historique` : pénalité d'historique + gravity, sinon identique à la `v24`. Retour arrière : image `v24` |
| 13/12 | `v26` (commit `dcc3a71`) | Version `v11-vitesse` : moteur plus rapide, recherche identique à la `v25`. Retour arrière : image `v25` |
| 13/12 | `v27` (commit `15f5fe8`) | Version `v12-prises-perdantes` : élagage des prises perdantes, sinon identique à la `v26`. Retour arrière : image `v26` |
| 14/12 | `v28` (commit `3ce37f3`) | Version `v13-correction-singulieres` : historique de correction + extensions singulières, sinon identique à la `v27`. Retour arrière : image `v27` |
| 14/12 | `v29` (commit `c4aa5f4`) | Version `v14-hash-256` : `Hash: 256` et table non vidée entre les recherches, sinon identique à la `v28`. Retour arrière : image `v28` |
| 15/12 | `v30` (commit `418205e`) | Version `v15-sorties-par-phase` : réseau `net2-512-s8` (format 2, illisible par les images `v29` et antérieures). Retour arrière : image `v29`, qui contient son propre réseau |
| 19/12 | `v31` (commit `34dba81`) | Version `v16-donnees-gen3` : réseau `net23-512-s8`. Retour arrière : image `v30` |
| 20/12 | `v32` (commit `157414a`) | Version `v17-nullmove-table` : null move selon l'avance, coup de la table gardé sur un échec bas ; même réseau que la `v31`. Retour arrière : image `v31` |
| 21/12 | `v33` (commit `e34a982`) | Version `v18-aspiration-iir` : fenêtres d'aspiration et IIR ; même réseau que la `v32`. Retour arrière : image `v32` |
| 21/12 | `v34` (commit `3bc46aa`) | Version `v19-vitesse-pgo` : grandes pages + prefetch de la table, LTO + PGO dans le Dockerfile ; recherche identique à la `v33`. Retour arrière : image `v33` |
| 21/12 | `v35` (commit `dacb345`) | Version `v20-temps-70` : nouvelle profondeur jusqu'à 70 % du budget. Retour arrière : image `v34` |
| 21/12 | `v36` (commit `153f1a9`) | Version `v21-spsa-2` : constantes du second réglage SPSA, sinon identique à la `v35`. Retour arrière : image `v35` |
| 22/12 | `v37` (commit `e314704`) | Version `v22-memoire` : table et historique gardés d'un coup à l'autre, sinon identique à la `v36`. Retour arrière : image `v36` |
| 22/12 | `v38` (commit `b0b55d0`) | Version `v23-tri-prises` : prises perdantes après les coups calmes, sinon identique à la `v37`. Retour arrière : image `v37` |
| 22/12 | `v39` (commit `78114fb`) | Version `v24-lmr-racine` : LMR à la racine, sinon identique à la `v38`. Retour arrière : image `v38` |
| 23/12 | `v40` (commit `20693ff`) | Version `v25-livre-corrige` : livre corrigé de 50 coups, sinon identique à la `v39`. Retour arrière : image `v39` |
| 23/12 | `v41` (commit `2cf5bf3`) | Version `v26-temps-ponder` : gestion du temps avec ponder, sinon identique à la `v40`. Retour arrière : image `v40` |
| 23/12 | `v42` (commit `4b95962`) | Version `v27-spsa-3` : constantes du réglage SPSA du 23/12, sinon identique à la `v41`. Retour arrière : image `v41` |
| 24/12 | `v43` (commit `65c5c7b`) | Version `v28-vitesse-2` : même recherche que la `v42`, plus rapide. Mise en ligne en mode arène Lichess (sans défis) avant l'arène de 10:00 UTC. Retour arrière : image `v42` |
| 24/12 | `v45` (commit `2021cd9`) | Version `v29-net23l` : réseau `net23l-512-s8-tri` et le code qui le lit, recherche de la `v43`. L'image `v44` (même jeu, réseau calculé moins vite) n'a pas été déployée. Fichier de réseau en version 4, illisible par les moteurs d'avant ; chaque image porte le sien. Retour arrière : image `v43` |
| 26/12 | `v46` (commit `6b57086`, plus le réseau, non commité au moment du déploiement) | Version `v30-donnees-gen4` : réseau `net234l-512-s8-tri`, moteur de la `v45`. Retour arrière : image `v45` |
| 27/12 | `v47` (commit `21d5670` de `recherche-calmes`, plus les trois valeurs par défaut, non commitées au moment du déploiement) | Version `v31-coups-calmes` : réseau et configuration de la `v46`. Retour arrière : image `v46` |
| 01/01 | `v48` (commit `a152ac6`, plus le réseau, non commité au moment du déploiement) | Version `v32-net234m` : réseau `net234m-512-s8-tri`, moteur et réglages de la `v47`. Retour arrière : image `v47` |
| 02/01 | `v49` (commit `5dd0f76`, plus les changements de `vitesse-etapes`, non commités au moment du déploiement) | Version `v33-vitesse-3` : réseau et configuration de la `v48`. Contient aussi le code multi-cœur de la release 1.0 (`Threads`, resté à 1), absent de la `v48`. Retour arrière : image `v48` |
| 02/01 | `v50` (commit `c1c15e4`) | Version `v34-fausses-nulles` : réseau et configuration de la `v49`. Retour arrière : image `v49` |
| 02/01 | `v51` (code du commit `d841d26`) | Version `v35-cache-evals` : réseau et configuration de la `v50`. Retour arrière : image `v50` |

Historique Azure (jusqu'au 23/11/2026) :

- Azure Container Apps, groupe de ressources `rg-chessbot`, région France Central, profil Consumption.
- Conteneur `chessbot-lichess-bot`, un seul réplica en permanence (il doit rester connecté à Lichess).
- Image construite en local et poussée sur `acrchessbot` (le build serveur `az acr build` est bloqué sur cet
  abonnement).

| Date | Révision / image | Ressources | Changement |
|---|---|---|---|
| 16/09 | `v1-uci-launch` (révisions jusqu'à `0000003`, image `v4`) | 0,5 vCPU / 1 Gio (configuration constatée juste avant le 19/09) | Premier déploiement suivi (tag) |
| 19/09 | révision `0000004`, image `v4` | **1 vCPU / 2 Gio** | Redimensionnement, code inchangé |
| 20/09 | révision `0000005`, image `v5` | 1 vCPU / 2 Gio | Version `v2-pypy-warmup` |

L'app web (`chessbot-app`, FastAPI + front) tournait aussi sur Azure (image `chessbot:v16`). Elle a été supprimée
le 19/09/2026, du dépôt comme d'Azure : seul le bot Lichess est visé.

## v1 — `v1-uci-launch`

Le moteur est un bot alpha-beta en Python pur (`app/bots/minimax.py`) : approfondissement itératif, table de
transposition, quiescence, null move, LMR. L'évaluation est celle de `app/bots/evaluation.py` (matériel,
tables pièce/case, sécurité du roi). Il parle UCI à lichess-bot via `app/uci.py`.

**Résultat** : 297 parties, 33,7 % de score.

**Limite** : cette version couvre deux configurations. Jusqu'au 19/09 le moteur tournait sur un demi-cœur, où il
allait à peu près deux fois moins vite (configuration constatée juste avant le 19/09 ; je n'ai pas vérifié les
toutes premières révisions). Comme la recherche est limitée par le temps réel, cela lui faisait
perdre environ un demi-coup à un coup de profondeur. Le tag `v1-uci-launch` n'a pas été recréé lors du
redimensionnement, donc les 297 parties mélangent les deux.

### Le redimensionnement du 19/09 (0,5 → 1 vCPU)

Mesure dans le conteneur, mêmes trois positions, budget de 1,5 s :

| | nœuds/s | profondeur atteinte (initiale / milieu / finale) |
|---|---|---|
| 0,5 vCPU | 18 000 à 23 000 | 6 / 5 / 10 |
| 1 vCPU | 37 000 à 49 000 | 7 / 5 / 12 |
| Référence : un cœur entier sur le PC | 36 000 à 48 000 | 7 / 5 / 11 |

Le moteur est mono-thread : c'est la vitesse d'un cœur qui compte, pas leur nombre. Un demi-cœur partagé entre
lichess-bot et le moteur le bridait de moitié.

## v2 — `v2-pypy-warmup`

Trois changements, tous dans l'image `chessbot-lichess-bot:v5` :

1. **Le moteur tourne sous PyPy** (`lichess-bot-service/Dockerfile`, image PyPy épinglée par digest).
   lichess-bot reste sous CPython. Une fois chaud, PyPy fait environ 2,5 à 3 fois plus de nœuds/s.
2. **Chauffe du JIT** (`app/uci.py`). lichess-bot lance un nouveau moteur à chaque partie, donc le JIT de PyPy
   repart à froid. Pendant que le moteur attend un `go` (par exemple le temps de réflexion de l'adversaire), un
   fil de fond joue de courtes recherches pour le chauffer, et s'arrête dès qu'un `go` arrive.
3. **Gestion du temps** (`app/bots/minimax.py`, `app/uci.py`, `lichess-bot-service/config.yml`). L'incrément est
   passé au moteur au lieu d'être ajouté au temps restant. Le budget par coup est une fraction du temps restant
   plus 80 % de l'incrément, plafonné à la moitié du temps restant. `move_overhead` passe de 2000 à 1000 ms.

### Mesures (Docker, limité à 1 CPU)

| Situation | Milieu de partie | Position initiale |
|---|---|---|
| CPython | ~19 000 nœuds/s | ~25 000 |
| PyPy à froid (premier `go` d'une partie) | 9 400 (profondeur 3) | 30 700 (profondeur 6) |
| PyPy après 10 s de chauffe | 50 500 (profondeur 6) | 82 500 (profondeur 8) |
| PyPy après 30 s de chauffe | 62 300 (profondeur 6) | 81 700 (profondeur 8) |

**Le compromis** : le premier coup d'une partie jouée avec les Blancs part à froid, donc plus faible qu'avec
CPython. Ensuite, le milieu de partie et la finale gagnent un à deux plies. Un livre d'ouvertures (pas encore
fait) réglerait ce point.

**Résultat** : 6 parties, 5 victoires, 1 défaite (83,3 %). Trop peu pour conclure.

### Incident du déploiement

Le déploiement du 20/09 a coupé une partie en cours (`6bbWp848`). J'avais vérifié qu'aucune partie n'était en
cours à partir des logs Azure, qui ont plusieurs minutes de retard. Le nouveau conteneur est resté environ
1 min 30 limité par Lichess (erreur 429 sur le flux d'événements), a repris la partie avec l'horloge très
entamée et a perdu par mat au coup 45. Cette partie est comptée en v1, puisqu'elle a commencé avant le tag.
Avant tout futur déploiement, on vérifie l'API Lichess (`users/status?ids=Taudambot&withGameIds=true`).

Les parties jouées sur `v5` entre le déploiement (15:35) et le tag (15:43) sont aussi comptées en v1.

## v3 — `v3-pions-captures`

Image `chessbot-lichess-bot:v8`, deux changements du moteur depuis la `v7` :

1. **Structure de pions dans l'évaluation** (`app/bots/evaluation.py`, commit `20f5c26`) : pions passés (bonus selon
   la rangée, et en finale selon la distance des rois), pions doublés et isolés, avec un cache indexé par les
   bitboards de pions.
2. **Générateur de captures maison pour la quiescence** (`_legal_captures` dans `app/bots/minimax.py`, commit
   `551db83`). `generate_legal_captures` de python-chess repasse par la génération complète : le nouveau
   générateur calcule les prises de pions par décalage de bits et lit les attaques des pièces dans les tables, avec
   le même test de légalité. `python -m tools.check_captures` vérifie qu'il produit exactement les mêmes coups
   (221 000 positions sous PyPy) : à relancer après toute mise à jour de python-chess.

### Mesures du générateur (PyPy, Docker Desktop en local)

- Génération des captures : 8,2 → 3,2 µs par nœud de quiescence qui génère.
- Recherche à profondeur fixe : 9 à 17 % plus rapide selon les passes, même coup choisi sur les 7 positions de test.
  Le gain vient du milieu de partie ; il est à peu près nul en finale de pions.
- Arène, 0,25 s par coup, 200 parties contre la même version avec l'ancien générateur : 95 V / 29 N / 76 D, soit
  **+33 Elo [−11 ; +79]**. Un gain de vitesse de cet ordre vaut plutôt 10 à 20 Elo : le chiffre est sans doute
  gonflé par le hasard, mais il n'y a pas de régression.

La structure de pions n'a pas été mesurée seule dans l'arène avant ce déploiement.

### Ce que les mesures ont montré en chemin

Sous PyPy, `evaluate()` ne pèse que 4 à 16 % du temps de recherche : l'alléger ne ferait presque rien gagner. Le
temps passe surtout dans python-chess (`push`/`pop`, génération des coups) et dans le tri des coups. Sous PyPy, un
entier de 64 bits dont le bit 63 est à 1 (case h8 occupée) devient un grand entier lent : avec une pièce en h8, le
parcours des bitboards est environ 7 fois plus lent.

En 10+0.1 dans l'arène, avec 6 parties PyPy en parallèle dans Docker Desktop, presque toutes les parties se
terminaient au temps, des deux côtés. C'est peut-être la machine surchargée, mais c'est à vérifier sur Lichess
en bullet.

## v4 — `v4-moteur-cpp`

Image `chessbot-lichess-bot:v9`. Le moteur Python (`app/uci.py` sous PyPy) est remplacé par un moteur C++
(`engine/`, voir `engine/README.md`) qui reprend **le même algorithme et la même évaluation que la v3** :
seule la vitesse change. Le Dockerfile le compile en 64 bits (x86-64-v2) et lance la suite perft pendant la
construction ; lichess-bot lance l'exécutable `taudambot`.

### Vérifications

- Génération des coups : perft exact sur les 6 positions de référence jusqu'à la profondeur 5, identique à
  python-chess sur 9 617 positions de parties aléatoires (`tools/check_perft.py`).
- Évaluation identique au centipion près sur 83 284 positions ; constantes générées depuis `evaluation.py` par
  `tools/export_eval_params.py` (`tools/check_engine.py`).
- Recherche fidèle à la version Python : à profondeur 5, même coup sur 6 positions sur 7, presque le même nombre
  de nœuds. Mats trouvés à la même distance.
- Protocole UCI testé avec le client de python-chess (`tools/check_uci.py`), y compris `stop` et `isready`
  pendant la recherche ; essai dans l'image v9 elle-même avant le déploiement.

### Mesures

| | Version Python (v3) | Moteur C++ (v4) |
|---|---|---|
| Vitesse de recherche | 50 000 à 80 000 nœuds/s (PyPy) | 2,3 millions (32 bits, local) à 2,9 millions (64 bits, image v9) |
| Profondeur en 1,5 s | 6 à 7 | 9 à 16 |

Arène, 40 parties en 30+0.3 avec les ouvertures du livre, moteur C++ contre la version Python (sous CPython,
environ deux fois plus lente que sous PyPy) : **38 V / 1 N / 1 D, 96,2 %**, au moins +400 Elo. Sur Lichess,
face à des adversaires variés, on attend plutôt +200 à +400 Elo : à vérifier sur au moins 100 parties.

## v5 — `v5-nnue`

Image `chessbot-lichess-bot:v11` (commit `16ea6cb`). La recherche est celle de la v4 ; l'évaluation classique est
remplacée par un réseau NNUE, `lichess-bot-service/net1.bin`, chargé par l'option UCI `EvalFile` de `config.yml`.
Si le réseau ne se charge pas, le moteur le dit sur stderr et garde l'évaluation classique.

### Le réseau

- **Architecture** : 768 entrées (pièce × case, plateau retourné pour les Noirs, sans dépendance à la case du
  roi), 256 neurones par perspective aux poids partagés, SCReLU, une sortie. Quantifié en int16 (`engine/src/nnue.*`).
  L'accumulateur est mis à jour de façon différée : chaque coup note les pièces qui changent, le calcul se fait au
  moment d'évaluer.
- **Données** : 64,9 M de positions tirées de parties du moteur v4 contre lui-même, à 5 000 nœuds par coup, après
  8 ou 9 demi-coups au hasard (`engine/build/datagen`). Seules les positions calmes sont gardées, avec le score de
  la recherche et le résultat de la partie. Générées en 4 h sur une VM Spot c2d-highcpu-16
  (`tools/gcp_datagen.sh`, environ 0,50 $).
- **Entraînement** (`tools/train_nnue768.py`) : cible = 0,7 × sigmoid(score / 400) + 0,3 × résultat, 6 époques sur
  48,9 M de positions (les 96 premières tranches), environ 28 000 positions/s sur le CPU du portable.
  Perte de validation : 0,0119 après une époque, **0,0115** à la fin ; l'évaluation classique fait 0,0143 sur la
  même mesure.

### Vérifications

- Évaluation entière du moteur identique à celle recalculée en numpy depuis le fichier exporté (2 438 positions).
- Accumulateur différé identique à un recalcul complet aux feuilles d'arbres de 3 demi-coups, coups nuls compris
  (`tool nnue-check`).
- Sans réseau chargé : perft et `tools/check_engine.py` inchangés.
- Dans l'image v11 : réseau chargé au démarrage par lichess-bot (`reseau NNUE charge`).

### Mesures

Arène en 10+0.1, ouvertures du livre de l'arène, moteur compilé en `-march=native`, réseau contre le même moteur
avec l'évaluation classique :

| Réseau | Parties | Résultat (V / N / D) | Score | Elo |
|---|---|---|---|---|
| Test local, 250 000 positions | 60 | 3 / 1 / 56 | 5,8 % | −483 |
| `net1`, après 1 époque | 60 | 36 / 9 / 15 | 67,5 % | +127 [+47 ; +223] |
| **`net1`, 6 époques (déployé)** | 200 | **158 / 25 / 17** | **85,2 %** | **+305 [+252 ; +372]** |

Le réseau test, entraîné sur 2 500 parties, avait appris ses parties par cœur : c'est le volume de données qui a
fait la différence.

Vitesse : avec le réseau, la recherche est 1,9 fois plus lente sur le portable (`-march=native`), mais seulement
12 % plus lente dans l'image v11 sur la machine de Cloud Build (2,47 M contre 2,81 M nœuds/s, profondeur 12 dans
les deux cas). Le réseau a perdu 3 parties au temps sur 200 dans l'arène en 10+0.1 : à surveiller en bullet sur
Lichess.

### Le premier prototype (septembre, non déployé)

Un réseau HalfKP (128×2-32-32, PyTorch, évalué en Python) entraîné sur 1,5 million d'évaluations Stockfish du dump
Lichess perdait toutes ses parties, même à profondeur égale (10 sur 10 à profondeur 3) : retirer une dame adverse
ne lui faisait gagner que +47 cp en moyenne, contre +898 pour `evaluate()`. Ses entrées dépendaient toutes de la
case du roi, et 1,5 M de positions ne suffisaient pas à apprendre la valeur du matériel pour chaque case. Le
réseau `net1` donne +1 100 cp pour la dame.

## v6 — `v6-elagage`

Image `chessbot-lichess-bot:v16` (commit `3a48686`). Même réseau et même livre que la `v15` ; deux changements
dans `engine/src/search.cpp` :

- **Élagages** : reverse futility (profondeur ≤ 6, marge 80 cp par demi-coup), futility des coups calmes
  (profondeur ≤ 3, marge 80 + 100 cp par demi-coup) et null move adaptatif (R = 3 + profondeur / 4, seulement si
  l'éval statique est au-dessus de beta). Les trois sont réservés aux nœuds hors PV.
- **Gestion du temps** (commit `f2a2e75`) : la part de la pendule dépensée par coup suit l'avancement de la partie
  (1/45 au début, 1/25 à partir du coup 40, au lieu de 1/30 fixe), et la limite souple est raccourcie (jusqu'à ×0,5)
  quand le meilleur coup ne change plus.

### Mesures

Chaque élagage a d'abord été mesuré seul contre la recherche de la `v5` (branche `elagage`, où ils sont activables
un par un ; 400 parties en 10+0.1, NNUE des deux côtés, ouvertures du livre de l'arène, VM c2d-highcpu-8) :

| Technique | Elo | Marge à 95 % |
|---|---|---|
| Reverse futility | **+135** | +105 à +166 |
| Futility | **+63** | +35 à +92 |
| Null move adaptatif | **+52** | +24 à +80 |
| LMR logarithmique | +21 | −6 à +48 |
| Fenêtre d'aspiration | +12 | −15 à +39 |
| SEE en quiescence | +11 | −15 à +38 |
| IIR | −15 | −43 à +13 |
| LMP (3 + profondeur² coups) | environ −220 | arrêté après 168 parties |
| **Les trois premières ensemble** | **+199** | +169 à +232 |

Le LMP coupe trop de coups calmes pour la qualité de notre tri (historique sans malus, pas d'historique de
continuation) : à retenter après avoir amélioré le tri des coups.

Vérification finale, moteur de la `v16` (élagages + gestion du temps) contre celui de la `v15`, 200 parties en
10+0.1 : **121 V / 58 N / 21 D, +191 Elo [+150 ; +238]**, aucune défaite au temps. Journaux :
`data/arena_elagage_*.log` et `data/arena_v16_vs_v15.log`.

## v7 — `v7-ponder`

Image `chessbot-lichess-bot:v20` (commit `5cdd4ac`). Même réseau, même livre et même `move_overhead` que la
`v19`. Le moteur réfléchit pendant que l'adversaire joue (`engine.ponder: true` dans la config de lichess-bot) :

- après son coup, il annonce la réponse attendue (`bestmove X ponder Y`, deuxième coup de la variante
  principale) ; lichess-bot lui fait alors chercher la position après Y (`go ponder`), pendule arrêtée, sans
  limite de profondeur ;
- si l'adversaire joue Y (`ponderhit`), la recherche continue : le coup part aussitôt si le temps déjà réfléchi
  dépasse la limite souple, sinon la limite dure est comptée depuis le `ponderhit` ;
- sinon (`stop`), la recherche repart de la position réelle.

Le processeur de la VM, inoccupé pendant le coup adverse, sert ainsi à chercher. lichess-bot ne réfléchit pas sur
le premier coup de la partie. L'arène sait faire réfléchir un moteur sur le temps adverse (bot `cpp-dev-ponder`,
qui demande un cœur libre par moteur : `--workers` = la moitié des cœurs).

Mesure sur GCP, moteur avec ponder contre le moteur de la `v16` sans ponder, 10+0.1, ouvertures du livre,
4 parties en parallèle (c2d-highcpu-16) : **142 V / 150 N / 71 D sur 363 parties, +69 Elo [+42 ; +97]**, aucune
défaite au temps (match arrêté avant 400 parties, le résultat étant stable depuis 150 parties). Journal :
`data/arena_ponder_vs_v16.log`. Sur Lichess, face à des adversaires qui réfléchissent plus ou moins longtemps,
on attend plutôt +30 à +50 Elo.

Piste liée, non concluante seule : garder la table de transposition d'un coup à l'autre (branche
`tt-persistante`), à égalité après 136 parties contre la `v16`. Avec le ponder, elle pourrait servir quand
l'adversaire ne joue pas le coup attendu.

## v8 — `v8-net2`

Image `chessbot-lichess-bot:v21`. Seul le réseau change : `net2.bin` (même architecture 768 → 256×2 → 1 que
`net1`), entraîné sur 600 405 675 positions de parties jouées par le moteur avec `net1` (19 h sur 28 vCPU),
puis 4 époques sur un GPU L4 (`tools/gcp_train.sh`). Aucune position notée par Stockfish.

Mesure sur GCP, même moteur des deux côtés, `net2` contre `net1`, 400 parties en 10+0.1, ouvertures du livre :
**327 V / 55 N / 18 D, +357 Elo [+317 ; +405]**, aucune défaite au temps. Journal :
`data/arena-20261209-214614.log`. Écart entre deux réseaux de la même lignée : sur Lichess, on attend nettement
moins. Détails : `docs/decisions/2026-12-09-datagen-nnue-gen2.md` et `docs/decisions/2026-12-09-net2-gen2.md`.

## v9 — `v9-net2-512`

Image `chessbot-lichess-bot:v22`. Le réseau passe à une couche cachée de 512 (`net2-512.bin`, 768 → 512×2 → 1),
entraîné sur les mêmes 600 405 675 positions que `net2`, 8 époques sur un GPU L4 (validation 0,00948 contre
0,00976 pour `net2`). Le moteur lit désormais la taille cachée dans l'en-tête du réseau (256 ou 512) ; recherche,
livre et réglages sont ceux de la `v21`. Chaque évaluation coûte plus cher (×0,62 en n/s au banc du portable).

Mesure sur GCP, même moteur des deux côtés, `net2-512` contre `net2`, 400 parties en 10+0.1, ouvertures du
livre : **158 V / 161 N / 81 D, 59,6 %, +68 Elo [+42 ; +95]**, aucune défaite au temps. Journal :
`data/arena-20261211-191510.log`. Détails : `docs/decisions/2026-12-11-net2-512.md`.

## Livre d'ouvertures

lichess-bot lit nativement `lichess-bot-service/book.bin`, un livre Polyglot
(`polyglot.enabled: true` dans `config.yml`, `selection: weighted_random`, `max_depth: 10`,
compté en coups complets, soit 20 demi-coups), et joue un coup du livre sans lancer la
recherche tant que la position y figure.

**Premier livre (déployé depuis la v3, image v8)** : une trentaine de lignes de théorie
usuelle écrites à la main (`OPENING_LINES` dans `tools/build_book.py`). Il visait à épargner
la recherche au moteur PyPy encore froid sur les premiers coups. Trop court et trop étroit :
sur les 400 dernières parties de Taudambot, il ne fournissait que 2,2 coups en moyenne au bot,
et 28 parties sortaient du livre dès le premier coup. Ces lignes restent les ouvertures de
départ de `arena` et `selfplay`.

**Livre actuel (déployé le 2026-12-02 à 22:14 UTC, image v10, tag `v4-livre-elite`)** : image construite
depuis le commit `a26c8aa`, donc moteur v4 inchangé, seul le livre change. Construit à partir de la
[Lichess Elite Database](https://database.nikonoel.fr/) (parties 2500+ contre 2300+, sans
bullet), mois de septembre à novembre 2025, soit 847 357 parties téléchargées dans
`data/elite/` :

```bash
venv\Scripts\python.exe -m tools.build_book --pgn data/elite/lichess_elite_2025-09.pgn data/elite/lichess_elite_2025-10.pgn data/elite/lichess_elite_2025-11.pgn
```

- On descend dans l'arbre des parties sur 20 demi-coups tant qu'un coup a été joué au moins
  50 fois (`--min-games`). Toutes ces positions sont gardées, même après un coup adverse
  médiocre, pour que le bot ait une réponse du livre.
- Dans chaque position, le bot ne joue que les coups qui représentent au moins 2 % des
  parties (`--min-share`, écarte 1.g4, 1…h5, etc., dont le score est flatteur parce que
  joués par le plus fort des deux) et dont le score pour le joueur au trait n'est pas à
  plus de 5 points sous la moyenne de la position (`--max-score-drop`). Ce tri doit se faire
  dans le livre : avec `weighted_random`, lichess-bot ignore `min_weight`.
- Poids d'un coup : nombre de parties × score. Au départ : 1.e4 50 %, 1.d4 33 %, 1.Cf3 11 %,
  1.c4 6 %. Contre 1.e4 : c5 34 %, e5 30 %, e6 12 %, c6 11 %, puis d6, d5, g6, Cf6.

Résultat : 13 129 coups sur 9 522 positions (210 Ko). Toutes les entrées sont légales
(vérifié en parcourant les 9 114 positions atteignables par les coups du livre). Sur les
400 dernières parties de Taudambot, le bot aurait trouvé 4,0 coups en moyenne dans le livre
(médiane 4, aucune partie hors livre au premier coup). Ce chiffre est un peu flatteur, car
ces parties ont été jouées avec l'ancien livre, qui suivait les lignes principales.

Arène (`--book-a`, qui imite lichess-bot), 200 parties en 60+1 depuis la position initiale, moteur C++
de la v4 avec ce livre contre le même moteur sans livre, sur le portable (6 parties en parallèle sur
4 cœurs) : **+98 −57 =45, 60,2 %, +72 Elo [95 % : +30 à +117]**, aucune défaite au temps. Avec les
Blancs, +54 −25 =21 ; avec les Noirs, +44 −32 =24. Le gain mêle la qualité des coups d'ouverture et
le temps gagné à la pendule (un coup du livre ne coûte rien). Reste à mesurer contre l'ancien livre,
qui est la vraie référence en production.

**Choix du coup : `best_move` depuis le 2026-12-06 (image v13, tag `v5-livre-best-move`).** Jusque-là,
lichess-bot tirait au sort parmi les coups du livre selon leurs poids (`weighted_random`) ; il joue
désormais toujours le coup de plus gros poids (parties × score, en pratique le plus joué). Arène
(`--book-select-a best`), 200 parties en 10+0.1 depuis la position initiale, NNUE `net1` des deux côtés,
`best_move` contre `weighted_random` : **+73 −57 =70, 54,0 %, +28 Elo [95 % : −11 à +67]**, probabilité
de 92 % que `best_move` soit meilleur, non significatif. Avec les Blancs, +40 −26 =34 ; avec les Noirs,
+33 −31 =36. Ce que l'arène ne mesure pas : le bot devient prévisible, et un adversaire déterministe
peut rejouer la même partie contre lui. Le livre suivi toujours en tête mène à la Najdorf (des deux
côtés), à l'Espagnole Berlin avec 4.d3, et contre 1.d4 2.c4 à …e6 (plus d'Est-Indienne, qui faisait
0 V / 1 N / 6 D avec les Noirs sur les 400 parties précédentes) ; contre 1.Cf3 le bot retombe toutefois
dans une Est-Indienne en fianchetto.

**1...e5 plutôt que 1...c5 depuis le 2026-12-07 (image v17).** En `best_move`, le livre répondait
toujours 1...c5 à 1.e4 (poids 64 396 contre 55 708 pour 1...e5). Arène en auto-jeu (NNUE contre NNUE,
20+0.2, livre pondéré, départ depuis les lignes `e4 c5` ou `e4 e5` de `OPENING_LINES`, option
`--opening-prefix`) : les Noirs font environ 47 % en Sicilienne contre 51 % en 1.e4 e5 sur environ 250
parties chacune, écart non significatif (marge d'environ ±7 points sur la différence). Sur Lichess, la
Sicilienne paraissait au contraire meilleure avec les Noirs (76 % sur 27 parties), mais ses adversaires
sont nettement plus forts en moyenne. Choix de l'utilisateur. `tools/book_prefer.py --moves "e4" --play e5`
est à relancer après chaque reconstruction du livre.

**Seuil abaissé à 10 parties depuis le 2026-12-06 (image v15).** Même source, `--min-games 10` (nouvelle
valeur par défaut de `tools/build_book.py`) : 56 303 coups sur 43 262 positions (880 Ko). Le seuil limitait
peu le livre : rejoué sur les 400 dernières parties du bot, il en sortait parce que l'adversaire jouait un
coup absent dans 72 parties avec le seuil 50, 46 avec 10 (41 avec 5, pour un livre deux fois plus gros).
Sur les 24 parties jouées en `best_move`, le livre aurait fourni 6,5 coups par partie au lieu de 6,1. Le
coup principal ne change que dans 20 des 3 785 positions déjà couvertes que le bot a rencontrées. Gain
attendu : surtout du temps à la pendule après une déviation rare de l'adversaire ; non mesurable en arène
(qui ne reproduit pas ces déviations). Les coups vraiment exotiques (1.e4 a5, 1.e4 Ca6) restent hors livre.

Bilan des ouvertures sur les 696 dernières parties classées (score comparé au score attendu d'après les
classements) : avant le livre Elite, le moteur choisissait lui-même 1.Cc3 avec les Blancs (48 parties,
−8,5 points) et 1.e4 Cc6 avec les Noirs (64 parties, −16 points). Ces coups ont disparu depuis le livre
Elite, et sur ses 139 parties le bot score au-dessus de l'attendu quel que soit le moment où il sort du livre.

## Latence et `move_overhead`

`move_overhead` est une marge que lichess-bot retire de la pendule annoncée au moteur, en plus du temps écoulé
depuis la réception du coup adverse (déjà décompté). Elle ne s'additionne pas d'un coup à l'autre : elle ne
change le temps de réflexion que d'environ `marge / 25` par coup, et compte surtout quand la pendule est presque
vide, car la limite dure du moteur est la moitié du temps restant.

Mesure du 2026-12-07, sur les journaux Cloud Logging du moteur C++ (424 parties, 18 700 coups depuis le
01/12) : temps facturé par Lichess (écart de pendule entre deux coups + incrément) moins temps de recherche
du moteur. **Médiane 40 ms, 99e centile 100 ms, 99,9e centile 270 ms**, quelques pics isolés de 1 à 2 s.
La marge passe donc de 1 000 à 500 ms (image `v19`). Sur 461 parties depuis le 01/12, 2 défaites au temps
(`BN5t1nAp` le 02/12, `G6FKfiB4` le 04/12), toutes deux avec l'ancienne gestion du temps (le bot jouait sur
l'incrément avec 5 à 9 s à la pendule), pas à cause de la latence.

## Suivre les résultats

```bash
venv\Scripts\python.exe -m tools.lichess_stats stats Taudambot     # score par version
venv\Scripts\python.exe -m tools.lichess_stats tag v3-ma-version   # à faire à chaque déploiement
venv\Scripts\python.exe -m tools.bench_nps                         # nœuds/s et profondeur (en local)
```

Il faut au moins 50 à 100 parties par version avant qu'une différence de score ait un sens, surtout en bullet.

## À faire

- Suivre la v4 sur Lichess (score, défaites au temps en bullet).
- Prochaines améliorations du moteur C++ : table de transposition conservée d'un coup à l'autre, élagages
  (reverse futility, late move pruning, fenêtres d'aspiration), à valider dans l'arène contre la v4.
- Accumuler des parties en v3 et vérifier en bullet que la pendule ne se vide pas (voir les défaites au temps de
  l'arène en 10+0.1).
- Delta pruning global en quiescence (couper avant même de générer les captures quand prendre la dame ne suffit
  pas à remonter jusqu'à alpha), puis tri des coups moins coûteux (`_move_score`).
- Attendre assez de parties en v2 pour comparer à la v1, ou découper le score par cadence et par classement de
  l'adversaire.
- Mesurer l'effet du livre Elite sur Lichess (`lichess_stats stats Taudambot`, version `v4-livre-elite`), et dans
  l'arène contre l'ancien livre.
- Suivre `v5-livre-best-move` sur Lichess : score, parties rejouées à l'identique contre un même bot ; revenir à
  `weighted_random` (ou relever `--min-share`) si le bot se fait piéger dans une ligne.
- Table de transposition conservée d'un coup à l'autre, et profilage de la recherche.
- NNUE : suivre la v5 sur Lichess (défaites au temps en bullet) ; mesurer en cadence plus lente (60+1) sur GCP ;
  deuxième génération de données jouées avec `net1` (`datagen --net`), en ajoutant les 16 M de positions non
  utilisées par `net1`.
