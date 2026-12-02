// FICHIER GENERE par `python -m tools.export_eval_params` a partir de
// app/bots/evaluation.py : ne pas modifier a la main.
//
// Tables piece/case en lecture visuelle, du point de vue des Blancs : la
// premiere ligne est la 8e rangee (a8..h8), la derniere la 1re (a1..h1).
#pragma once

namespace chess {
namespace eval_params {

constexpr int PIECE_VALUE[6] = {100, 320, 330, 500, 900, 0};
constexpr int PHASE_WEIGHT[6] = {0, 1, 1, 2, 4, 0};
constexpr int TOTAL_PHASE = 24;
constexpr int BISHOP_PAIR_MG = 30;
constexpr int BISHOP_PAIR_EG = 45;
constexpr int SHIELD_PENALTY_MG = 11;
constexpr int SEMI_OPEN_FILE_PENALTY_MG = 14;
constexpr int OPEN_FILE_EXTRA_MG = 10;
constexpr int EXPECTED_SHIELD_PAWNS = 3;
constexpr int PASSED_ENEMY_KING_DIST_EG = 3;
constexpr int PASSED_OWN_KING_DIST_EG = 1;
constexpr int DOUBLED_PAWN_MG = 10;
constexpr int DOUBLED_PAWN_EG = 20;
constexpr int ISOLATED_PAWN_MG = 10;
constexpr int ISOLATED_PAWN_EG = 15;
constexpr int PASSED_PAWN_MG[8] = {0, 0, 5, 10, 20, 35, 55, 0};
constexpr int PASSED_PAWN_EG[8] = {0, 5, 10, 20, 40, 65, 100, 0};
constexpr int PASSED_KING_WEIGHT[8] = {0, 0, 0, 1, 2, 3, 4, 0};

constexpr int PST_PAWN[64] = {
       0,    0,    0,    0,    0,    0,    0,    0,
      50,   50,   50,   50,   50,   50,   50,   50,
      10,   10,   20,   30,   30,   20,   10,   10,
       5,    5,   10,   25,   25,   10,    5,    5,
       0,    0,    0,   20,   20,    0,    0,    0,
       5,   -5,  -10,    0,    0,  -10,   -5,    5,
       5,   10,   10,  -20,  -20,   10,   10,    5,
       0,    0,    0,    0,    0,    0,    0,    0,
};

constexpr int PST_KNIGHT[64] = {
     -50,  -40,  -30,  -30,  -30,  -30,  -40,  -50,
     -40,  -20,    0,    0,    0,    0,  -20,  -40,
     -30,    0,   10,   15,   15,   10,    0,  -30,
     -30,    5,   15,   20,   20,   15,    5,  -30,
     -30,    0,   15,   20,   20,   15,    0,  -30,
     -30,    5,   10,   15,   15,   10,    5,  -30,
     -40,  -20,    0,    5,    5,    0,  -20,  -40,
     -50,  -40,  -30,  -30,  -30,  -30,  -40,  -50,
};

constexpr int PST_BISHOP[64] = {
     -20,  -10,  -10,  -10,  -10,  -10,  -10,  -20,
     -10,    0,    0,    0,    0,    0,    0,  -10,
     -10,    0,    5,   10,   10,    5,    0,  -10,
     -10,    5,    5,   10,   10,    5,    5,  -10,
     -10,    0,   10,   10,   10,   10,    0,  -10,
     -10,   10,   10,   10,   10,   10,   10,  -10,
     -10,    5,    0,    0,    0,    0,    5,  -10,
     -20,  -10,  -10,  -10,  -10,  -10,  -10,  -20,
};

constexpr int PST_ROOK[64] = {
       0,    0,    0,    0,    0,    0,    0,    0,
       5,   10,   10,   10,   10,   10,   10,    5,
      -5,    0,    0,    0,    0,    0,    0,   -5,
      -5,    0,    0,    0,    0,    0,    0,   -5,
      -5,    0,    0,    0,    0,    0,    0,   -5,
      -5,    0,    0,    0,    0,    0,    0,   -5,
      -5,    0,    0,    0,    0,    0,    0,   -5,
       0,    0,    0,    5,    5,    0,    0,    0,
};

constexpr int PST_QUEEN[64] = {
     -20,  -10,  -10,   -5,   -5,  -10,  -10,  -20,
     -10,    0,    0,    0,    0,    0,    0,  -10,
     -10,    0,    5,    5,    5,    5,    0,  -10,
      -5,    0,    5,    5,    5,    5,    0,   -5,
       0,    0,    5,    5,    5,    5,    0,   -5,
     -10,    5,    5,    5,    5,    5,    0,  -10,
     -10,    0,    5,    0,    0,    0,    0,  -10,
     -20,  -10,  -10,   -5,   -5,  -10,  -10,  -20,
};

constexpr int PST_KING_MG[64] = {
     -30,  -40,  -40,  -50,  -50,  -40,  -40,  -30,
     -30,  -40,  -40,  -50,  -50,  -40,  -40,  -30,
     -30,  -40,  -40,  -50,  -50,  -40,  -40,  -30,
     -30,  -40,  -40,  -50,  -50,  -40,  -40,  -30,
     -20,  -30,  -30,  -40,  -40,  -30,  -30,  -20,
     -10,  -20,  -20,  -20,  -20,  -20,  -20,  -10,
      20,   20,    0,    0,    0,    0,   20,   20,
      20,   30,   10,    0,    0,   10,   30,   20,
};

constexpr int PST_KING_EG[64] = {
     -50,  -40,  -30,  -20,  -20,  -30,  -40,  -50,
     -30,  -20,  -10,    0,    0,  -10,  -20,  -30,
     -30,  -10,   20,   30,   30,   20,  -10,  -30,
     -30,  -10,   30,   40,   40,   30,  -10,  -30,
     -30,  -10,   30,   40,   40,   30,  -10,  -30,
     -30,  -10,   20,   30,   30,   20,  -10,  -30,
     -30,  -30,    0,    0,    0,    0,  -30,  -30,
     -50,  -30,  -30,  -30,  -30,  -30,  -30,  -50,
};

}  // namespace eval_params
}  // namespace chess
