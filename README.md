# ChessBot

Un moteur d'échecs écrit en Python, fait pour jouer sur Lichess :

- **sur Lichess** : le moteur, exposé en UCI et branché sur [lichess-bot](https://github.com/lichess-bot-devs/lichess-bot) ;
- **en laboratoire** : des outils pour mesurer sa force (arène bot contre bot, suivi des parties Lichess par version) et pour entraîner une évaluation apprise (prototype NNUE).

Le moteur repose sur [`python-chess`](https://python-chess.readthedocs.io/) pour les règles ; toute la recherche et l'évaluation sont écrites ici.

## Le moteur

**Recherche** (`app/bots/minimax.py`) : negamax avec élagage alpha-bêta, à temps borné.

- approfondissement itératif (un coup jouable à tout instant) ;
- table de transposition ;
- tri des coups : coup de la table, captures (MVV-LVA), killers, heuristique d'historique ;
- recherche de quiescence, avec delta pruning ;
- null move pruning et Late Move Reductions.

**Évaluation** (`app/bots/evaluation.py`) : valeur matérielle + tables pièce/case (« Simplified Evaluation Function »), avec interpolation milieu de partie / finale selon le matériel restant, un terme de sécurité du roi (abri de pions, colonnes ouvertes) et un terme de structure de pions (pions passés avec bonus par rangée et, en finale, selon la distance des rois ; pions doublés et isolés, mis en cache par structure de pions). Le score est toujours du point de vue du camp au trait.

L'évaluation est isolée de la recherche : `MinimaxBot.evaluate_fn` est injectable, ce qui permet de comparer une autre évaluation (par exemple un réseau appris) sans dupliquer l'alpha-bêta.

**Bots** (registre dans `app/bots/__init__.py`, utilisé par l'arène) :

| Nom | Description |
|---|---|
| `random` | coups aléatoires |
| `easy` | profondeur 2, sans quiescence (gaffe comme un débutant) |
| `normal` (défaut) | budget de 0,6 s par coup |
| `hard` | budget de 1,5 s par coup |
| `lichess` | le moteur déployé (`app/uci.py` le prend dans le registre) : plafond de 120 s, c'est la pendule qui limite, donc à utiliser avec `--tc` dans l'arène |

Chaque bot adapte son temps de réflexion au temps restant sur la pendule (`clock_fraction` : une fraction du temps restant par coup), pour ne pas tomber au drapeau.

## Lancer en local

```bash
python -m venv venv
source venv/bin/activate        # Windows : venv\Scripts\activate
pip install -r requirements.txt
python -m tools.arena --bot-a random --bot-b normal --games 10
```

## Jouer sur Lichess

`app/uci.py` est un pont UCI : il lit les commandes sur stdin, appelle `MinimaxBot` directement (sans HTTP) et répond sur stdout. `lichess-bot-service/` l'empaquette avec une version épinglée de lichess-bot.

Pendant la recherche, le moteur envoie une ligne `info` UCI par profondeur terminée (profondeur, score, nœuds, nœuds/s, variante principale). Après chaque coup, il écrit sur stderr une ligne préfixée `[chessbot]` : pendule, budget, temps réellement passé, profondeur, nœuds/s, attente de l'arrêt de la chauffe. Un drapeau `DEPASSEMENT` apparaît quand la recherche dépasse son budget de plus de 50 ms.

```bash
# .env à la racine (ignoré par git) :
#   LICHESS_BOT_TOKEN=<jeton API d'un compte Lichess converti en bot>
docker compose up --build lichess-bot
```

La configuration (défis acceptés, cadences, etc.) est dans `lichess-bot-service/config.yml`. L'historique des versions déployées et leurs résultats sont dans [`VERSIONS.md`](VERSIONS.md).

**Suivi par version.** Lichess ne connaît pas la notion de version du moteur ; `tools/lichess_stats.py` garde donc son propre repère dans `tools/lichess_versions.json` :

```bash
python -m tools.lichess_stats tag v2-ma-version        # à chaque déploiement d'une nouvelle version
python -m tools.lichess_stats stats <compte_bot>       # score par version
```

## Outils de développement

Tous se lancent depuis la racine du projet avec `python -m tools.<nom>`.

| Outil | Rôle |
|---|---|
| `arena` | fait jouer deux bots du registre l'un contre l'autre et affiche le score, l'écart Elo avec sa marge à 95 % et la probabilité que A soit plus fort (`--bot-a random --bot-b normal --games 10`). Options : `--tc 60+1` (pendule par camp, défaites au temps comprises), `--openings` (paires de parties partant des lignes écrites à la main de `build_book`, couleurs inversées), `--workers N` (parties en parallèle), `--eval-a/--eval-b data/tuned_<mode>.json` (remplace l'évaluation du bot par une évaluation réglée, recherche inchangée) |
| `lichess_stats` | performances réelles sur Lichess, par version du moteur |
| `prepare_eval_dataset` | extrait un échantillon du dump Lichess d'évaluations Stockfish |
| `train_baseline_eval` | baselines de comparaison : moyenne, régression sur le matériel, `evaluate()` actuel |
| `selfplay` | fait jouer le bot contre lui-même (ligne d'ouverture écrite à la main de `build_book` + coups aléatoires, arbitrage des parties jouées d'avance) et enregistre chaque position avec le résultat final, pour `tune_eval` (`--games 6000 --time-budget 0.05 --out data/selfplay.jsonl`) |
| `tune_eval` | Texel tuning : règle les constantes de `evaluation.py` sur les positions calmes d'un fichier, soit contre l'évaluation Stockfish (`cp`, dump Lichess), soit contre le résultat des parties (`result`, fichier de `selfplay`). `--mode shared` garde la structure actuelle, `--mode tapered` sépare milieu de partie et finale pour toutes les pièces, `--symmetric` impose des tables symétriques gauche-droite. Écrit `data/tuned_<mode>[_wdl][_sym].json` et `.py.txt` ; ne modifie pas `evaluation.py`. Pour tester le résultat : `arena --bot-a normal --eval-a data/tuned_shared_wdl_sym.json --bot-b normal --openings`. Contre Stockfish, le résultat perdait 63 à 100 Elo en match |
| `train_nnue768` | entraîne le NNUE du moteur C++ (768 → 256×2 → 1, SCReLU) sur les parties de `datagen`, et l'exporte au format du moteur (`--data "data/datagen/*/*.zst" --out data/nnue/net1` → `net1.bin`) ; `--check net1.bin` évalue des FEN avec le réseau quantifié, pour comparer au moteur (`engine/build/tool nnue-eval`) |
| `gcp_datagen.sh` | fait tourner `engine/build/datagen` (le moteur contre lui-même, à nombre de nœuds fixe) sur une VM Spot GCP éphémère, un processus par vCPU, et rapatrie les données par tranches compressées dans `data/datagen/<vm>/` (`bash tools/gcp_datagen.sh --hours 4`) |
| `train_nnue` | entraîne l'ancien prototype NNUE (HalfKP 128×2-32-32, PyTorch, évalué en Python) |
| `arena_nnue` | fait jouer le NNUE contre un bot du registre, à temps égal ou à profondeur fixe (`--depth`) |
| `diagnose_nnue_speed` | mesure nœuds et profondeur atteints par `evaluate()` et par le NNUE au même budget |
| `bench_nps` | mesure nœuds/s et profondeur atteinte sur 3 positions (comparer CPython/PyPy ou des tailles de conteneur) |
| `build_book` | génère `lichess-bot-service/book.bin`, le livre d'ouvertures Polyglot (lu par lichess-bot, pas par notre moteur), à partir de parties de la [Lichess Elite Database](https://database.nikonoel.fr/) (`--pgn data/elite/*.pgn`, options `--min-games`, `--min-share`, `--max-score-drop`, `--max-plies`) ; sans `--pgn`, à partir des lignes écrites à la main qui servent d'ouvertures à `arena` et `selfplay` |
| `gcp_arena.sh` | joue un match `arena` sur une VM Spot GCP éphémère (c2d-highcpu-16 : 8 cœurs, ~0,10 $/h), supprimée à la fin : `cpp` = moteur au commit `--ref` (HEAD), `cpp-dev` = moteur de l'arbre de travail (`bash tools/gcp_arena.sh -- --bot-a cpp-dev --bot-b cpp --tc 60+1 --openings --games 400`, journal dans `data/`) |

Ces outils ont des dépendances absentes de `requirements.txt`, car le bot déployé n'en a pas besoin : `scikit-learn` (et donc `numpy`, `scipy`), `torch`, `zstandard` et `azure-storage-blob` selon l'outil.

### Données d'entraînement

Le dump complet des évaluations Lichess (~22 Go compressés, une position analysée par Stockfish par ligne) est stocké sur Azure Blob Storage et n'est jamais téléchargé en entier : `prepare_eval_dataset` le lit en streaming et s'arrête après N positions.

```bash
export AZURE_STORAGE_KEY=<clé du compte de stockage>    # jamais en argument de commande
python tools/prepare_eval_dataset.py --count 300000 --out data/eval_sample.jsonl
```

Le dossier `data/` est ignoré par git.

### Où en est le NNUE

Le premier prototype (HalfKP, évalué en PyTorch, entraîné sur les évaluations Stockfish du dump Lichess) perdait même à profondeur égale : il n'avait pas appris la valeur du matériel (voir `VERSIONS.md`).

Deuxième essai, dans le moteur C++ :

1. **Données** : `engine/build/datagen` fait jouer le moteur contre lui-même à nombre de nœuds fixe et enregistre chaque position calme avec le score de la recherche et le résultat final (`tools/gcp_datagen.sh` pour le faire sur GCP).
2. **Réseau** : 768 entrées (pièce × case, sans dépendance à la case du roi), 256 neurones par perspective, SCReLU ; entraîné par `tools/train_nnue768.py` sur un mélange du score et du résultat.
3. **Moteur** : `engine/src/nnue.*`, accumulateur tenu à jour à chaque pose ou retrait de pièce, évaluation en entiers ; activé par l'option UCI `EvalFile`. Sans réseau chargé, le moteur garde l'évaluation classique.
4. **Mesure** : arène `--bot-a cpp-dev --eval-a data/nnue/net1.bin --bot-b cpp`, puis éventuellement une deuxième génération de données jouée avec le réseau (`datagen --net`).

## Déploiement

Le bot Lichess tourne sur Azure Container Apps (image construite en local, poussée sur Azure Container Registry) :

```bash
docker build --no-cache -f lichess-bot-service/Dockerfile -t <registre>.azurecr.io/chessbot-lichess-bot:vN .
az acr login --name <registre>
docker push <registre>.azurecr.io/chessbot-lichess-bot:vN
az containerapp update -n <app> -g <groupe-de-ressources> --image <registre>.azurecr.io/chessbot-lichess-bot:vN
```

Incrémenter `N` à chaque déploiement, puis `python -m tools.lichess_stats tag <version>`. Le conteneur reste en permanence à 1 réplica pour garder la connexion à Lichess ; le mettre à jour redémarre le bot, à faire entre deux parties.

## Structure

```
app/
  uci.py             pont UCI pour lichess-bot
  bots/
    base.py          interface Bot
    minimax.py       recherche alpha-bêta
    evaluation.py    évaluation statique
    nnue_eval.py     évaluation par réseau HalfKP (prototype, dépend de torch)
    tuned_eval.py    évaluation construite depuis des constantes réglées (arène seulement)
    random_bot.py
lichess-bot-service/ Dockerfile + config de lichess-bot + book.bin (livre d'ouvertures)
tools/               arène, suivi Lichess, entraînement (voir ci-dessus)
.claude/agents/      sous-agents de dev (coder, verifier, cleaner)
```
