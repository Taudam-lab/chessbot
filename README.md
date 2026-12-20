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
| [`VERSIONS.md`](VERSIONS.md) | versions déployées, images, mesures de chacune |
| [`docs/decisions/`](docs/decisions/README.md) | une fiche par décision ou résultat, échecs compris |

## Le moteur

**Recherche** (`engine/src/search.cpp`) : negamax avec élagage alpha-bêta, sur un seul cœur.

- approfondissement itératif (un coup jouable à tout instant) et recherche à fenêtre nulle (PVS) ;
- table de transposition (256 Mo en production, 16 par défaut ; chaque recherche repart d'une table vide) ;
- tri des coups : coup de la table, captures (MVV-LVA), promotions, killers, heuristique d'historique ;
- élagages : reverse futility, futility, null move adaptatif, Late Move Reductions ;
- extension d'échec, quiescence avec delta pruning ;
- réflexion sur le temps adverse (ponder).

**Évaluation** (`engine/src/nnue.*`) : réseau `768 → 512×2 → 8` (SCReLU, une sortie par tranche de nombre de pièces), chargé par l'option UCI `EvalFile`. Sans réseau, le moteur utilise l'évaluation classique (`engine/src/eval.cpp`) : matériel, tables pièce/case, sécurité du roi et structure de pions, avec les mêmes constantes que `app/bots/evaluation.py`.

**Gestion du temps** : chaque coup dépense une part de la pendule qui grandit au fil de la partie (1/45 au début, 1/25 à partir du coup 40), plus 80 % de l'incrément. La recherche s'allonge si le meilleur coup change ou si le score chute, et se raccourcit s'il est stable.

### Version en production

`v17-nullmove-table` (image `v32`, depuis le 20/12/2026) : réseau `net23-512-s8` (données jouées par le moteur lui-même), constantes réglées par SPSA, pénalité d'historique pour l'ordre des coups, recherche accélérée de 11 %, élagage des prises perdantes, historique de correction, extensions singulières, table de transposition de 256 Mo, null move réduit selon l'avance. Les étapes marquantes, mesurées en arène contre la version précédente :

| Version | Changement | Elo en arène (95 %) |
|---|---|---|
| v4 | moteur réécrit en C++, environ 30 fois plus rapide | au moins +400 (40 parties) |
| v5 | évaluation par réseau NNUE (`net1`) | +305 [+252 ; +372] |
| v6 | élagages et gestion du temps | +191 [+150 ; +238] |
| v7 | réflexion sur le temps adverse | +69 [+42 ; +97] |
| v8 | réseau `net2`, entraîné sur 600 M de positions | +357 [+317 ; +405] |
| v9 | couche cachée de 512 (`net2-512`) | +68 [+42 ; +95] |
| v10 | constantes de recherche réglées par SPSA | +28 [+6 ; +50] en 30+0.3, +21 [−3 ; +45] en 10+0.1 |
| v11 | pénalité d'historique (ordre des coups calmes) | +10 [−4 ; +23] |
| v12 | élagage des prises perdantes | +34 [+17 ; +52] |
| v13 | historique de correction et extensions singulières | +70 [+48 ; +92] |
| v14 | table de transposition de 256 Mo au lieu de 16 | +44 [+23 ; +64] en 60+1 |
| v15 | 8 sorties du réseau selon le nombre de pièces (`net2-512-s8`) | +13 [+3 ; +24] |
| v16 | réseau `net23-512-s8`, entraîné aussi sur des parties du moteur actuel (gen 3) | +68 [+54 ; +82] |
| v17 | null move réduit selon l'avance, coup de la table gardé sur un échec bas | +33 [+20 ; +47] |

Ces écarts sont mesurés entre deux versions du même moteur : ils ne s'additionnent pas, et ils sont plus faibles face aux adversaires variés de Lichess.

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

`engine/build/taudambot` est un moteur UCI ordinaire : il se branche aussi sur une interface graphique, en réglant `EvalFile` sur `lichess-bot-service/net23-512-s8.bin`.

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
| `cpp-dev-ponder` | le même, qui réfléchit sur le temps adverse |

Les bots `cpp*` n'ont pas de réseau par défaut : le donner avec `--eval-a` / `--eval-b`.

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

Un changement de la recherche ou du réseau se juge en arène, à temps égal, avec assez de parties pour que la marge d'erreur ait un sens (400 en général) :

```bash
# cpp = engine/ au dernier commit, cpp-dev = engine/ de l'arbre de travail, même réseau des deux côtés
bash tools/gcp_arena.sh -- --bot-a cpp-dev --bot-b cpp \
  --eval-a lichess-bot-service/net23-512-s8.bin --eval-b lichess-bot-service/net23-512-s8.bin \
  --tc 10+0.1 --openings --games 400
```

Le script crée une VM Spot, joue le match, rapatrie le journal dans `data/` et supprime la VM. Le résultat, bon ou mauvais, donne une fiche dans `docs/decisions/`.

### Entraîner un réseau

Les réseaux en production n'ont vu que des parties du moteur contre lui-même, sans aucune évaluation de Stockfish.

1. **Données** : `engine/build/datagen` joue à nombre de nœuds fixe et garde les positions calmes, avec le score de la recherche et le résultat de la partie. `gcp_datagen.sh` le fait tourner sur GCP ; l'option `--net` de `datagen` fait jouer un réseau existant (génération suivante).
2. **Entraînement** : `train_nnue768` apprend un mélange du score et du résultat ; `gcp_train.sh` le lance sur une VM avec GPU.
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
| `net23-512-s8` (en production) | 512, 8 sorties | gen 2 + gen 3 : 1,26 milliard de positions | 8 |

## Outils

Les scripts Python se lancent depuis la racine avec `python -m tools.<nom>`, les scripts `.sh` avec `bash tools/<nom>.sh` (Git Bash sous Windows). L'en-tête de chaque fichier détaille ses options.

**Matchs et suivi**

| Outil | Rôle |
|---|---|
| `arena` | match entre deux bots du registre : score, écart Elo avec sa marge à 95 %, probabilité que A soit plus fort. `--tc 60+1` (pendule), `--openings` (ouvertures variées, couleurs inversées), `--workers N` (parties en parallèle), `--eval-a/-b` (réseau `.bin` pour un bot `cpp*`, constantes réglées `.json` pour un bot Python), `--book-a/-b` (livre Polyglot) |
| `gcp_arena.sh` | le même match sur une VM Spot GCP éphémère (8 cœurs, environ 0,10 $/h) |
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
lichess-bot-service/  image du bot : Dockerfile, config.yml, book.bin, net23-512-s8.bin
  gcp/                construction (Cloud Build) et démarrage de la VM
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
