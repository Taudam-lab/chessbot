# Moteur C++ de Taudambot

Portage en C++ du moteur Python (`app/bots/`), pour gagner en vitesse. Le
moteur Python reste la reference et l'adversaire de controle dans l'arene.

Avancement :

1. **Generation des coups** (fait) : bitboards, « magic bitboards » pour les
   pieces glissantes, position avec coups joues et annules, hachage Zobrist
   incremental. Validee par perft.
2. **Recherche et evaluation** (fait), portees de la version deployee (v3) :
   - evaluation identique au centipion pres a `app/bots/evaluation.py`, dont
     les constantes sont generees dans `src/eval_params.h` par
     `python -m tools.export_eval_params` (a relancer apres tout reglage) ;
   - recherche : approfondissement iteratif, PVS, table de transposition,
     null move, LMR, extension d'echec, killers, historique, quiescence avec
     delta pruning, gestion du temps a deux limites. Memes constantes que
     `app/bots/minimax.py`. Seuls different l'ordre des coups a egalite de
     tri et la table de transposition (taille fixe, 16 Mo par defaut).
3. Protocole UCI, puis match contre la version Python dans l'arene.
4. **NNUE** (en cours) : evaluation par reseau `768 -> 256x2 -> 1` (`src/nnue.*`),
   chargee par l'option UCI `EvalFile` ; donnees d'entrainement produites par
   `build/datagen` (parties du moteur contre lui-meme), reseau entraine par
   `tools/train_nnue768.py`.

## Compiler

```bash
cd engine
make            # Linux, ou mingw32-make sous Windows (C:\MinGW\bin dans le PATH)
```

L'executable `build/perft` (ou `build/perft.exe`) est produit en C++14, sans
dependance. Sous Windows, il est lie en statique, sinon il ne demarre pas quand
un autre programme le lance (DLL de MinGW introuvables).

## Verifier

```bash
./build/perft suite 5          # positions de reference, comptes publies
./build/perft hash 3 <FEN>     # cle Zobrist et annulation des coups, a chaque noeud
./build/perft divide 3 <FEN>   # compte par coup a la racine, pour deboguer
python -m tools.check_perft    # comparaison a python-chess (depuis la racine du projet)
python -m tools.check_engine   # evaluation et recherche comparees a la version Python
./build/tool bench 1500        # vitesse de recherche
./build/tool bench 1500 net.bin              # idem avec un reseau NNUE
./build/tool nnue-check net.bin < fens.txt   # accumulateur incremental = recalcul complet
./build/tool nnue-eval net.bin < fens.txt    # a comparer a : python -m tools.train_nnue768 --check net.bin
```

Le compilateur MinGW local est en 32 bits et ne vectorise rien par defaut :
pour mesurer la vitesse avec un reseau, compiler avec `-march=native`
(`make BUILD=build-native CXXFLAGS="-O3 -std=c++14 -march=native"`), comme le
font l'image de production (`-march=x86-64-v2`) et l'arene GCP.

`perft` compte les positions atteignables a une profondeur donnee. Un seul coup
oublie ou en trop (roque, prise en passant, promotion, clouage...) fausse le
compte : c'est le test de reference d'un generateur de coups.

## Organisation

| Fichier | Role |
|---|---|
| `src/bitboard.*` | Bitboards, tables d'attaque, magic bitboards |
| `src/position.*` | Plateau, FEN, coups joues et annules, Zobrist |
| `src/movegen.*` | Generation des coups pseudo-legaux et legaux |
| `src/eval.*`, `src/eval_params.h` | Evaluation (constantes generees depuis Python) |
| `src/nnue.*` | Evaluation NNUE (accumulateur incremental, quantification) |
| `src/search.*` | Recherche et gestion du temps |
| `src/perft_main.cpp` | Programme de test `perft` |
| `src/tool_main.cpp` | Outil `tool` : evaluation, recherche et bench en mode lot |
| `src/datagen_main.cpp` | Generation de donnees NNUE (parties du moteur contre lui-meme) |

Les cases sont numerotees comme dans python-chess : a1 = 0, h1 = 7, a8 = 56,
h8 = 63. Un coup tient sur 16 bits : depart, arrivee, et un drapeau (capture,
roque, prise en passant, promotion).
