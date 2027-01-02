# ChessBot

**Taudambot**, un moteur d'échecs fait pour jouer sur Lichess, et les outils qui servent à le faire progresser :

- **le moteur** (`engine/`) : écrit en C++, sans dépendance, il parle UCI et évalue les positions avec un petit réseau de neurones (NNUE) entraîné sur ses propres parties ;
- **le bot Lichess** (`lichess-bot-service/`) : le moteur, son réseau et son livre d'ouvertures, empaquetés avec [lichess-bot](https://github.com/lichess-bot-devs/lichess-bot) dans une image Docker qui tourne sur GCP ;
- **le laboratoire** (`tools/`) : arène bot contre bot, génération de données, entraînement du réseau, suivi des résultats sur Lichess ;
- **le moteur Python d'origine** (`app/`) : remplacé en production par le C++ depuis la v4, il reste la référence et l'adversaire de contrôle dans l'arène.

Où trouver quoi :

| Document | Contenu |
|---|---|
| [`engine/README.md`](engine/README.md) | compiler, vérifier et utiliser le moteur C++ |
| [Progression du bot](#progression-du-bot) | toutes les versions, de la v1 à celle en production, et leur gain |
| [`VERSIONS.md`](VERSIONS.md) | versions déployées, images, mesures de chacune |
| [`docs/decisions/`](docs/decisions/README.md) | une fiche par décision ou résultat, échecs compris |

## Le moteur

**Recherche** (`engine/src/search.cpp`) : negamax avec élagage alpha-bêta, sur un cœur en production ; l'option UCI `Threads` en utilise plusieurs ([mesure](#jouer-sur-plusieurs-cœurs)).

- approfondissement itératif (un coup jouable à tout instant), fenêtres d'aspiration et recherche à fenêtre nulle (PVS) ;
- table de transposition (256 Mo en production, 16 par défaut), gardée d'un coup à l'autre pendant la partie ;
- tri des coups : coup de la table, captures (MVV-LVA), promotions, killers, coups calmes selon leur historique et les deux coups précédents (continuation), puis prises perdantes ;
- élagages : reverse futility, futility, null move selon la profondeur et l'avance, coups perdants à l'échange statique (prises et coups calmes), coups calmes tardifs (LMP) ;
- réductions : Late Move Reductions logarithmiques, y compris à la racine, et réduction des positions sans coup de la table (IIR) ;
- extensions d'échec et singulières, quiescence avec delta pruning ;
- correction de l'évaluation statique selon les erreurs passées (historique de correction) ;
- réflexion sur le temps adverse (ponder).

**Évaluation** (`engine/src/nnue.*`) : réseau `768 → 512×2 → 16 → 32 → 1` (les petites couches existent en 8 jeux, un par tranche de nombre de pièces), chargé par l'option UCI `EvalFile`. Sans réseau, le moteur utilise l'évaluation classique (`engine/src/eval.cpp`) : matériel, tables pièce/case, sécurité du roi et structure de pions, avec les mêmes constantes que `app/bots/evaluation.py`.

**Gestion du temps** : chaque coup dépense une part de la pendule qui grandit au fil de la partie (1/45 au début, 1/25 à partir du coup 40), plus 80 % de l'incrément, et 25 % de budget en plus quand le bot réfléchit sur le temps adverse. Une nouvelle profondeur ne se lance que si moins de 70 % du budget est dépensé. La recherche s'allonge si le meilleur coup change ou si le score chute, et se raccourcit s'il est stable.

### Version en production

`v35-cache-evals` (image `v51`, depuis le 02/01/2027) : réseau `net234m-512-s8`, entraîné sur des parties du moteur contre lui-même, constantes de recherche réglées trois fois par SPSA, table de 256 Mo et historique gardés entre les coups, moteur compilé avec LTO et PGO, livre d'ouvertures corrigé.

## Progression du bot

Toutes les versions suivies sur Lichess, de la première à celle en production. Le numéro de version (`v35-cache-evals`) désigne ce qui change dans le jeu ; celui de l'image (`v51`) avance à chaque image Docker déployée, même pour un simple réglage de `config.yml`. L'Elo est mesuré en arène, avec son intervalle à 95 %.

| Version | Image | Date | Changement | Elo en arène |
|---|---|---|---|---|
| `v1-uci-launch` | `v4` (Azure) | 16/09 | première version : moteur Python, évaluation classique | – |
| `v2-pypy-warmup` | `v5` (Azure) | 20/09 | moteur sous PyPy, gestion de l'incrément | non mesuré |
| `v3-pions-captures` | `v8` | 29/11 | structure de pions, générateur de captures pour la quiescence | non mesuré |
| `v4-moteur-cpp` | `v9` | 01/12 | **moteur réécrit en C++**, environ 30 fois plus rapide | au moins +400 en 30+0.3, sur 40 parties, contre le moteur Python sous CPython |
| `v4-livre-elite` | `v10` | 02/12 | livre d'ouvertures tiré de la Lichess Elite Database | +72 [+30 ; +117] contre le moteur sans livre, en 60+1 |
| `v5-nnue` | `v11` | 06/12 | **évaluation par réseau NNUE** (`net1`) | +305 [+252 ; +372] |
| `v5-livre-best-move` | `v13` | 06/12 | le livre joue toujours son coup de plus gros poids | +28 [−11 ; +67], non confirmé |
| `v6-elagage` | `v16` | 07/12 | reverse futility, futility, null move adaptatif, gestion du temps | +191 [+150 ; +238] |
| `v6-noirs-e5` | `v17` | 07/12 | le livre répond 1...e5 à 1.e4 au lieu de 1...c5 | écart non significatif |
| `v7-ponder` | `v20` | 07/12 | réflexion sur le temps adverse | +69 [+42 ; +97] |
| `v7-ponder-t2d` | `v20` | 08/12 | même image sur une VM plus rapide (t2d-standard-1) : environ 2,6 fois plus de nœuds/s en partie | non mesuré |
| `v8-net2` | `v21` | 09/12 | **réseau `net2`**, entraîné sur 600 M de positions | +357 [+317 ; +405] |
| `v9-net2-512` | `v22` | 11/12 | couche cachée de 512 (`net2-512`) | +68 [+42 ; +95] |
| `v9-avx2` | `v23` | 11/12 | compilation AVX2 : +12,8 % de nœuds/s | recherche identique, pas de match |
| `v10-spsa` | `v24` | 13/12 | 11 constantes de recherche réglées par SPSA | +28 [+6 ; +50] en 30+0.3, +21 [−3 ; +45] en 10+0.1 |
| `v11-historique` | `v25` | 13/12 | pénalité d'historique (ordre des coups calmes) | +10 [−4 ; +23], non confirmé |
| `v11-vitesse` | `v26` | 13/12 | choix des coups sans tri complet : +11,4 % de nœuds/s | recherche identique, pas de match |
| `v12-prises-perdantes` | `v27` | 13/12 | élagage des prises perdantes | +34 [+17 ; +52] contre l'image `v25` |
| `v13-correction-singulieres` | `v28` | 14/12 | historique de correction et extensions singulières | +70 [+48 ; +92] |
| `v14-hash-256` | `v29` | 14/12 | table de transposition de 256 Mo au lieu de 16 | +44 [+23 ; +64] en 60+1 |
| `v15-sorties-par-phase` | `v30` | 15/12 | 8 sorties du réseau selon le nombre de pièces (`net2-512-s8`) | +13 [+3 ; +24] |
| `v16-donnees-gen3` | `v31` | 19/12 | **réseau `net23-512-s8`**, entraîné aussi sur des parties plus récentes (gen 3) | +68 [+54 ; +82] |
| `v17-nullmove-table` | `v32` | 20/12 | null move réduit selon l'avance, coup de la table gardé sur un échec bas | +33 [+20 ; +47] |
| `v18-aspiration-iir` | `v33` | 21/12 | fenêtres d'aspiration et réduction sans coup de la table (IIR) | +30 [+14 ; +46] |
| `v19-vitesse-pgo` | `v34` | 21/12 | grandes pages, LTO et PGO : +16 % de nœuds/s | recherche identique, pas de match |
| `v20-temps-70` | `v35` | 21/12 | une nouvelle profondeur se lance jusqu'à 70 % du budget de temps, au lieu de 50 % | +20 [+5 ; +36] contre l'image `v33`, en 30+0.3 |
| `v21-spsa-2` | `v36` | 21/12 | second réglage SPSA (8 constantes) | +21 [+7 ; +35] contre l'image `v33` |
| `v22-memoire` | `v37` | 22/12 | table et historique gardés d'un coup à l'autre | +50 [+24 ; +76] |
| `v23-tri-prises` | `v38` | 22/12 | prises perdantes essayées après les coups calmes | +8 [−4 ; +19] contre l'image `v36`, non confirmé |
| `v24-lmr-racine` | `v39` | 22/12 | réduction des coups tardifs (LMR) aussi à la racine | +16 [+4 ; +28] |
| `v25-livre-corrige` | `v40` | 23/12 | 50 coups du livre corrigés | non mesuré |
| `v26-temps-ponder` | `v41` | 23/12 | plus de temps par coup quand le bot réfléchit sur le temps adverse | +5 [−5 ; +16] contre l'image `v39`, en 60+0.6, non confirmé |
| `v27-spsa-3` | `v42` | 23/12 | troisième réglage SPSA (16 constantes) | +20 [+5 ; +34] contre l'image `v40` |
| `v28-vitesse-2` | `v43` | 24/12 | même recherche, 22 % de nœuds par seconde en plus | non mesuré |
| `v29-net23l` | `v45` | 24/12 | **réseau `net23l-512-s8`** : deux petites couches de plus | +15 [+3 ; +27] sur le moteur `v42`, +8 [+1 ; +15] avec le premier match |
| `v30-donnees-gen4` | `v46` | 26/12 | **réseau `net234l-512-s8`** : gen 4 ajoutée, 2,31 milliards de positions | +45 [+21 ; +69] |
| `v31-coups-calmes` | `v47` | 27/12 | **coups calmes** : historique de continuation, LMR logarithmique et élagage des coups tardifs (LMP), ensemble | +13 [+3 ; +24] |
| `v32-net234m` | `v48` | 01/01 | **réseau `net234m-512-s8`** : `net234l` entraîné 4 époques de plus sur les mêmes données, mieux mélangées | +6 [+0 ; +12], non confirmé |
| `v33-vitesse-3` | `v49` | 02/01 | coups générés par étapes et éval gardée dans la table : 7 % de nœuds par seconde en plus | +6 [−0,5 ; +12,7], non confirmé |
| `v34-fausses-nulles` | `v50` | 02/01 | une position déjà jouée ne compte comme nulle qu'à sa troisième occurrence | non mesuré |
| `v35-cache-evals` (en production) | `v51` | 02/01 | même recherche, 6 % de nœuds par seconde en plus : cache d'évals, table préchargée plus tôt | non mesuré |

- Sauf mention contraire, les matchs opposent une version à la précédente, en 10+0.1. Le nombre de parties et le détail sont dans [`VERSIONS.md`](VERSIONS.md) et [`docs/decisions/`](docs/decisions/README.md).
- « Non confirmé » : l'intervalle contient 0, le gain peut être nul.
- Ces écarts sont mesurés entre deux versions du même moteur : ils ne s'additionnent pas, et ils sont plus faibles face aux adversaires variés de Lichess ([comparaison](docs/decisions/2026-12-13-arene-contre-lichess.md)).

### Jouer sur plusieurs cœurs

Avec `Threads` à 2 ou plus, des recherches auxiliaires tournent en parallèle et partagent la table de transposition (Lazy SMP). Même moteur (`v47`), même réseau, 1000 parties en 10+0.1, sans ponder :

| Match | Score | Victoires / nulles / défaites | Elo |
|---|---|---|---|
| 2 cœurs contre 1 cœur | 59,0 % | 238 / 704 / 58 | **+63 [+52 ; +75]** |

Ce n'est pas en production : la VM du bot (t2d-standard-1) n'a qu'un cœur. Détail et limites dans la [fiche](docs/decisions/2026-12-27-deux-coeurs.md).

## Lancer en local

Dépendances Python (3.11) :

```bash
python -m venv venv
source venv/bin/activate        # Windows : venv\Scripts\activate
pip install -r requirements.txt
python -m tools.arena --bot-a random --bot-b normal --games 10    # bots Python, rien à compiler
```

Moteur C++ (g++ et make ; sous Windows, MinGW et `mingw32-make`) :

```bash
cd engine && make && cd ..
python -m tools.arena --bot-a cpp --eval-a lichess-bot-service/net23-512-s8.bin --bot-b hard --games 10
```

`engine/build/taudambot` est un moteur UCI ordinaire : il se branche aussi sur une interface graphique, sans réglage : il contient le réseau de production. `EvalFile` permet d'en charger un autre.

### Les bots de l'arène

Registre dans `app/bots/__init__.py` :

| Nom | Description |
|---|---|
| `random` | coups aléatoires |
| `easy` | moteur Python, profondeur 2, sans quiescence (gaffe comme un débutant) |
| `normal` (défaut) | moteur Python, 0,6 s par coup |
| `hard` | moteur Python, 1,5 s par coup |
| `lichess` | moteur Python tel qu'il était déployé jusqu'à la v3 : c'est la pendule qui limite, à utiliser avec `--tc` |
| `cpp` | moteur C++ de `engine/build` |
| `cpp-dev` | moteur C++ de `engine/build-dev` (`make BUILD=build-dev`), la version en cours de test |
| `cpp-ponder`, `cpp-dev-ponder` | les deux mêmes, qui réfléchissent sur le temps adverse |

Les bots `cpp*` jouent avec le réseau intégré à leur exécutable, s'il y en a un ; `--eval-a` / `--eval-b` en imposent un autre. À préciser toujours pour un match : un moteur compilé sans `lichess-bot-service/` (VM de `gcp_arena.sh`) ou avant le 25/12/2026 n'en contient pas.

## Jouer sur Lichess

lichess-bot lance `taudambot` et lui transmet les parties. L'image (`lichess-bot-service/Dockerfile`) compile le moteur en `x86-64-v3` (un processeur avec AVX2 est nécessaire), vérifie la génération des coups par perft, et installe une version épinglée de lichess-bot.

```bash
# .env à la racine (ignoré par git) :
#   LICHESS_BOT_TOKEN=<jeton API d'un compte Lichess converti en bot>
docker compose up --build lichess-bot
```

Tout se règle dans `lichess-bot-service/config.yml` : défis acceptés, cadences, matchmaking, livre, réseau, ponder. Aujourd'hui, le bot ne joue que des parties classées, une à la fois, et lance lui-même un défi après une minute d'inactivité.

**Livre d'ouvertures** : `lichess-bot-service/book.bin`, au format Polyglot, est lu par lichess-bot et non par le moteur. Il est construit par `build_book` à partir de la [Lichess Elite Database](https://database.nikonoel.fr/), puis retouché par `book_prefer` (1...e5 en réponse à 1.e4), à relancer après chaque reconstruction.

**Journaux** : le moteur envoie une ligne `info` par profondeur terminée et, après chaque coup, une ligne sur stderr (pendule, budget, temps passé, profondeur, nœuds/s, score).

**Suivi par version** : Lichess ne connaît pas la version du moteur ; `lichess_stats` garde donc la date de chaque déploiement dans `tools/lichess_versions.json`.

```bash
python -m tools.lichess_stats tag v10-ma-version       # à chaque déploiement
python -m tools.lichess_stats stats Taudambot          # score par version
```

## Déploiement

Le bot tourne sur une VM Compute Engine (`chessbot-lichess-bot`, t2d-standard-1, europe-west1-b, projet `taudambot-chess`). Au démarrage, `lichess-bot-service/gcp/startup.sh` lit le jeton Lichess dans Secret Manager et lance l'image indiquée par la métadonnée `chessbot-image`.

```bash
REPO=europe-west1-docker.pkg.dev/taudambot-chess/chessbot/chessbot-lichess-bot

# 1. Choisir le numéro suivant : réutiliser un tag existant l'écraserait sans prévenir.
gcloud artifacts docker images list $REPO --include-tags

# 2. Construire l'image avec Cloud Build (envoie l'arbre de travail, modifications non commitées comprises).
gcloud builds submit . --project taudambot-chess --region europe-west1 \
  --config lichess-bot-service/gcp/cloudbuild.yaml --substitutions _TAG=vN

# 3. Vérifier qu'aucune partie n'est en cours : le redémarrage la couperait.
curl -s "https://lichess.org/api/users/status?ids=Taudambot&withGameIds=true"

# 4. Changer d'image.
gcloud compute instances add-metadata chessbot-lichess-bot --project taudambot-chess \
  --zone europe-west1-b --metadata chessbot-image=$REPO:vN
gcloud compute ssh chessbot-lichess-bot --project taudambot-chess --zone europe-west1-b \
  --command "sudo google_metadata_script_runner startup"

# 5. Marquer la version, puis compléter VERSIONS.md.
python -m tools.lichess_stats tag <version>
```

Pour revenir en arrière, refaire les étapes 3 à 5 avec l'image précédente.

## Améliorer le moteur

### Mesurer un changement

Un changement de la recherche ou du réseau se juge en arène, à temps égal, avec assez de parties pour que la marge d'erreur ait un sens. Un test séquentiel (`--sprt`) arrête le match dès que le résultat est clair, `--games` fixe le plafond :

```bash
# cpp = engine/ au dernier commit, cpp-dev = engine/ de l'arbre de travail, même réseau des deux côtés
bash tools/gcp_arena.sh -- --bot-a cpp-dev --bot-b cpp \
  --eval-a lichess-bot-service/net23-512-s8.bin --eval-b lichess-bot-service/net23-512-s8.bin \
  --tc 10+0.1 --openings --sprt 0,10 --games 2000
```

Le script crée une VM Spot, joue le match, rapatrie le journal dans `data/` et supprime la VM. Le résultat, bon ou mauvais, donne une fiche dans `docs/decisions/`.

### Entraîner un réseau

Les réseaux en production n'ont vu que des parties du moteur contre lui-même, sans aucune évaluation de Stockfish.

1. **Données** : `engine/build/datagen` joue à nombre de nœuds fixe et garde les positions calmes, avec le score de la recherche et le résultat de la partie. `gcp_datagen.sh` le fait tourner sur GCP ; l'option `--net` de `datagen` fait jouer un réseau existant (génération suivante).
2. **Entraînement** : `train_nnue768` apprend un mélange du score et du résultat, en dispersant les positions d'une même partie dans toute l'époque (`--slices`) ; `gcp_train.sh` le lance sur une VM avec GPU.
3. **Vérification** : `train_nnue768 --check` et `engine/build/tool nnue-eval` doivent donner les mêmes évaluations.
4. **Mesure** : arène entre le nouveau réseau et l'ancien, avec le même moteur des deux côtés.

```bash
bash tools/gcp_train.sh --name net3 -- --hidden 512 --epochs 8 --shuffle-files 32
```

| Réseau | Couche cachée | Données | Époques |
|---|---|---|---|
| `net1` | 256 | 48,9 M de positions, jouées avec l'évaluation classique | 6 |
| `net2` | 256 | 600 M de positions, jouées avec `net1` | 4 |
| `net2-512` | 512 | les mêmes que `net2` | 8 |
| `net2-512-s8` | 512, 8 sorties | les mêmes que `net2` | 8 |
| `net3-512-s8` | 512, 8 sorties | 661 M de positions (gen 3), jouées avec `net2-512-s8` | 8 |
| `net23-512-s8` | 512, 8 sorties | gen 2 + gen 3 : 1,26 milliard de positions | 8 |
| `net23l-512-s8` | 512, puis 16 et 32, 8 tranches | les mêmes que `net23-512-s8` | 8 |
| `net234l-512-s8` | 512, puis 16 et 32, 8 tranches | gen 2 + gen 3 + gen 4 : 2,31 milliards de positions | 8 |
| `net234m-512-s8` (en production) | 512, puis 16 et 32, 8 tranches | les mêmes que `net234l-512-s8`, dont il repart | 8, puis 4 de plus |

## Outils

Les scripts Python se lancent depuis la racine avec `python -m tools.<nom>`, les scripts `.sh` avec `bash tools/<nom>.sh` (Git Bash sous Windows). L'en-tête de chaque fichier détaille ses options.

**Matchs et suivi**

| Outil | Rôle |
|---|---|
| `arena` | match entre deux bots du registre : score, écart Elo avec sa marge à 95 %, probabilité que A soit plus fort. `--tc 60+1` (pendule), `--openings` (ouvertures variées, couleurs inversées), `--workers N` (parties en parallèle), `--sprt 0,10` (arrêt dès que le résultat est clair), `--eval-a/-b` (réseau `.bin` pour un bot `cpp*`, constantes réglées `.json` pour un bot Python), `--book-a/-b` (livre Polyglot) |
| `gcp_arena.sh` | le même match sur une VM Spot GCP éphémère (8 cœurs, environ 0,10 $/h) |
| `arena_queue` | plusieurs matchs à la suite sur une même machine |
| `spsa` | réglage des constantes de recherche par SPSA, en parties jouées |
| `bench_hash` | effet de la taille de la table de transposition |
| `lichess_stats` | résultats réels sur Lichess, par version |
| `scaling` | Elo gagné à chaque doublement du nombre de nœuds (moteur Python) |
| `bench_nps` | nœuds/s et profondeur du moteur Python (pour le C++ : `engine/build/tool bench`) |

**Réseau NNUE**

| Outil | Rôle |
|---|---|
| `gcp_datagen.sh` | génère des données sur une VM Spot, un processus par vCPU, déposées en local ou dans un bucket GCS |
| `datagen_openings` | extrait de parties réelles des positions de départ pour `datagen --openings` |
| `train_nnue768` | entraîne le réseau (PyTorch) et l'exporte au format du moteur |
| `gcp_train.sh` | le même entraînement sur une VM Spot avec GPU L4, données lues dans GCS |
| `sort_neurons` | range les neurones d'un réseau à couches pour que le moteur en calcule moins (mêmes scores) |

**Livre d'ouvertures**

| Outil | Rôle |
|---|---|
| `build_book` | construit `book.bin` à partir de parties PGN (`--pgn data/elite/*.pgn`) |
| `book_prefer` | impose un coup dans une position du livre (`--moves "e4" --play e5`) |

**Vérifications**

| Outil | Rôle |
|---|---|
| `check_perft` | génération des coups du C++ comparée à python-chess |
| `check_engine` | évaluation classique et recherche du C++ comparées à la version Python |
| `check_uci` | protocole UCI, pendule et parties complètes du moteur C++ |
| `check_evaluate`, `check_captures` | évaluation et générateur de captures du moteur Python |

**Évaluation classique** (celle du moteur Python, et du C++ sans réseau)

| Outil | Rôle |
|---|---|
| `tune_eval` | Texel tuning des constantes, sur des évaluations Stockfish ou sur le résultat de parties |
| `tune_moves` | réglage sur le classement des coups, en plus du score |
| `selfplay` | parties du moteur Python contre lui-même, données pour `tune_eval` |
| `prepare_move_dataset` | données pour `tune_moves`, lues en streaming sur database.lichess.org |
| `prepare_eval_dataset` | échantillon du dump d'évaluations Lichess, lu sur Azure Blob Storage ; l'abonnement Azure a disparu le 23/11/2026, le script est donc sans doute inutilisable tel quel |
| `train_baseline_eval` | erreurs de référence : moyenne, matériel seul, `evaluate()` |
| `export_eval_params` | recopie les constantes de `evaluation.py` dans `engine/src/eval_params.h` |

**Premier prototype NNUE**, abandonné (HalfKP, évalué en Python, voir `VERSIONS.md`) : `train_nnue`, `train_nnue_curves`, `plot_nnue_curves`, `arena_nnue`, `diagnose_nnue_speed`.

`requirements.txt` ne contient que `python-chess`. Selon l'outil, il faut aussi `numpy`, `scipy`, `scikit-learn`, `torch`, `zstandard`, `matplotlib` ou `azure-storage-blob`. Les données, les réseaux d'essai et les journaux vont dans `data/`, ignoré par git.

## Structure

```
engine/               moteur C++ (production)
lichess-bot-service/  image du bot : Dockerfile, config.yml, book.bin, net234m-512-s8-tri.bin (net23-512-s8.bin : génération de données)
  gcp/                construction (Cloud Build), démarrage de la VM, arènes Lichess (arene.py)
app/
  uci.py              pont UCI du moteur Python
  bots/
    __init__.py       registre des bots
    base.py           interface Bot
    minimax.py        recherche alpha-bêta (Python)
    evaluation.py     évaluation classique
    tuned_eval.py     évaluation construite depuis des constantes réglées (arène)
    uci_engine.py     pilote un moteur UCI externe (bots cpp*)
    nnue_eval.py      réseau HalfKP du premier prototype (torch)
    random_bot.py
tools/                arène, entraînement, vérifications (voir ci-dessus)
docs/decisions/       journal des décisions et des résultats
VERSIONS.md           historique des versions déployées
.claude/              sous-agents et skills de développement
```

## Licence

Code sous licence [MIT](LICENSE). Les dépendances gardent la leur, notamment [lichess-bot](https://github.com/lichess-bot-devs/lichess-bot) (AGPL v3), installé dans l'image Docker, et [python-chess](https://github.com/niklasf/python-chess) (GPL v3), utilisé par `app/` et `tools/`.
