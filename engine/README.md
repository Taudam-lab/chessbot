# Moteur C++ de Taudambot

Le moteur de production : un executable UCI en C++14, sans dependance, lance par
lichess-bot. Il a commence comme un portage du moteur Python (`app/bots/`), qui
reste la reference et l'adversaire de controle dans l'arene, puis s'en est
ecarte : reseau NNUE, elagages, gestion du temps, reflexion sur le temps adverse.

- **Generation des coups** : bitboards, « magic bitboards » pour les pieces
  glissantes, hachage Zobrist incremental. Validee par perft.
- **Recherche** : approfondissement iteratif, fenetres d'aspiration, PVS, table de
  transposition gardee entre les coups, reverse futility, futility, null move
  adaptatif, echange statique, LMR logarithmique, LMP, IIR, extensions d'echec
  et singulieres, killers, historique et continuation, correction de l'eval statique, quiescence avec delta
  pruning, gestion du temps a deux limites, ponder. Un thread par defaut,
  plusieurs avec l'option `Threads` (Lazy SMP : table de transposition partagee sans verrou).
  Les mesures de chaque elagage sont dans `VERSIONS.md`.
- **Evaluation NNUE** : reseau `768 -> Hx2 -> B` (SCReLU, entiers 16 bits), B = 1 ou
  une sortie par tranche de nombre de pieces, H = 256
  ou 512, lu dans l'en-tete du fichier. Les fichiers de version 4 ont deux petites
  couches de plus par tranche, `768 -> Hx2 -> 16 -> 32 -> 1`. Le reseau en
  production est de ce type : `lichess-bot-service/net234m-512-s8-tri.bin`, dont les
  neurones sont ranges par `tools/sort_neurons.py` (memes scores, plus rapide).
- **Evaluation classique**, utilisee quand aucun reseau n'est charge ni integre : identique
  au centipion pres a `app/bots/evaluation.py`. Ses constantes sont generees dans
  `src/eval_params.h` par `python -m tools.export_eval_params`, a relancer apres
  tout reglage.

## Options UCI

| Option | Defaut | Role |
|---|---|---|
| `EvalFile` | `<internal>` | reseau NNUE a charger ; en cas d'echec, le moteur le dit sur stderr et garde l'evaluation precedente. `<internal>`, `<empty>` ou vide : le reseau integre a l'executable. `<classical>` : l'evaluation classique |
| `Hash` | 16 | table de transposition, en Mo ; gardee d'un coup a l'autre, videe a chaque nouvelle partie |
| `Threads` | 1 | threads de recherche, de 1 a 64 ; ne pas depasser le nombre de coeurs physiques. 2 au lieu de 1 : +63 Elo [+52 ; +75] en 10+0.1 ([fiche](../docs/decisions/2026-12-27-deux-coeurs.md)) |
| `Ponder` | false | declaree pour l'interface ; c'est `go ponder` / `ponderhit` qui commande la reflexion |

## Compiler

```bash
cd engine
make            # Linux, ou mingw32-make sous Windows (C:\MinGW\bin dans le PATH)
```

Le reseau de production est copie dans `taudambot` (`src/embedded_net.S`), qui le
charge tout seul : l'executable suffit pour jouer. `make EMBED_NET=<fichier>` en
integre un autre, `make EMBED_NET=` aucun (apres un `make clean`). Si seul `engine/`
est present, comme dans l'image Docker et sur les VM de `tools/gcp_*.sh`, rien n'est
integre : `EvalFile` vaut alors `<empty>` par defaut, soit l'evaluation classique.
`tool` et `datagen` n'ont jamais de reseau integre.

Quatre executables sont produits dans `build/` (`.exe` sous Windows) :

| Executable | Role |
|---|---|
| `taudambot` | le moteur UCI (bot `cpp` de l'arene) |
| `perft` | test du generateur de coups |
| `tool` | evaluation, recherche et bench en ligne de commande |
| `datagen` | donnees d'entrainement NNUE : le moteur joue contre lui-meme |

`make BUILD=build-dev` compile a part la version en cours de test (bot `cpp-dev`),
sans toucher a la reference. Sous Windows, les executables sont lies en statique,
sinon ils ne demarrent pas quand un autre programme les lance (DLL de MinGW
introuvables).

## Verifier

```bash
./build/perft suite 5          # positions de reference, comptes publies
./build/perft hash 3 <FEN>     # cle Zobrist et annulation des coups, a chaque noeud
./build/perft etapes 2         # generation par etapes : captures puis coups calmes, a chaque noeud
./build/perft divide 3 <FEN>   # compte par coup a la racine, pour deboguer
python -m tools.check_perft    # comparaison a python-chess (depuis la racine du projet)
python -m tools.check_engine   # evaluation classique et recherche comparees a la version Python
python -m tools.check_uci      # protocole UCI, pendule, parties completes
bash tools/check_threads.sh engine/build-dev/taudambot 2   # dialogue UCI avec 2 threads (depuis la racine, 25 s)
./build/tool bench 1500        # vitesse de recherche
./build/tool bench 1500 net.bin              # idem avec un reseau NNUE
./build/tool nnue-check net.bin < fens.txt   # accumulateur incremental = recalcul complet
./build/tool nnue-eval net.bin < fens.txt    # a comparer a : python -m tools.train_nnue768 --check net.bin
```

Le compilateur MinGW local est en 32 bits et ne vectorise rien par defaut :
pour mesurer la vitesse avec un reseau, compiler avec `-march=native`
(`make BUILD=build-native CXXFLAGS="-O3 -std=c++14 -march=native"`), comme le
fait l'arene GCP. L'image de production est compilee en `-march=x86-64-v3` (AVX2) :
+12,8 % de noeuds/s par rapport a `x86-64-v2` sur la VM du bot.

`check_engine` compare la recherche a celle de Python a titre indicatif : depuis
les elagages de la v6, propres au C++, les deux n'explorent plus le meme arbre.
L'evaluation classique, elle, doit rester identique.

`perft` compte les positions atteignables a une profondeur donnee. Un seul coup
oublie ou en trop (roque, prise en passant, promotion, clouage...) fausse le
compte : c'est le test de reference d'un generateur de coups.

## Generer des donnees NNUE

```bash
./build/datagen --out parties.txt --games 100 --nodes 5000 --net ../lichess-bot-service/net23-512-s8.bin
```

Une ligne par position calme : `<FEN> | <score> | <resultat>`, du point de vue des
Blancs. Sans `--net`, les parties sont jouees avec l'evaluation classique. Un
processus occupe un coeur ; a graine (`--seed`) et options egales, la sortie est
identique. A grande echelle : `tools/gcp_datagen.sh`. L'entrainement est decrit
dans le [README principal](../README.md#entraîner-un-réseau).

## Organisation

| Fichier | Role |
|---|---|
| `src/bitboard.*` | Bitboards, tables d'attaque, magic bitboards |
| `src/position.*` | Plateau, FEN, coups joues et annules, Zobrist |
| `src/movegen.*` | Generation des coups pseudo-legaux et legaux |
| `src/eval.*`, `src/eval_params.h` | Evaluation (constantes generees depuis Python) |
| `src/nnue.*` | Evaluation NNUE (accumulateur incremental, quantification) |
| `src/embedded_net.S` | Reseau copie dans l'executable `taudambot` |
| `src/search.*` | Recherche et gestion du temps |
| `src/thread.h` | Thread minimal (Windows et Linux), pour l'interface UCI et la recherche a plusieurs threads |
| `src/uci_main.cpp` | Moteur UCI `taudambot` |
| `src/perft_main.cpp` | Programme de test `perft` |
| `src/tool_main.cpp` | Outil `tool` : evaluation, recherche et bench en mode lot |
| `src/datagen_main.cpp` | Generation de donnees NNUE (parties du moteur contre lui-meme) |

Les cases sont numerotees comme dans python-chess : a1 = 0, h1 = 7, a8 = 56,
h8 = 63. Un coup tient sur 16 bits : depart, arrivee, et un drapeau (capture,
roque, prise en passant, promotion).
