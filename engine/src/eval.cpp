#include "eval.h"

#include <algorithm>
#include <cstdlib>

#include "eval_params.h"
#include "nnue.h"

namespace chess {

using namespace eval_params;

namespace {

// Tables pretes a l'emploi, indexees [couleur][type][case] : valeur materielle
// et bonus de case fusionnes, signe deja applique (negatif pour les Noirs).
// Les tables Python sont en lecture visuelle (a8 en premier) : pour les
// Blancs, la case sq se lit en sq ^ 56 ; pour les Noirs, sq brut fait office
// de miroir vertical. Meme construction que `_build_common` en Python.
int PSQ[2][6][64];
int KING_MG[2][64];
int KING_EG[2][64];

Bitboard SHIELD[2][64];        // cases des pions d'abri attendus devant le roi
Bitboard KING_FILES[64][3];    // colonne du roi et ses voisines
int KING_FILE_COUNT[64];
Bitboard PASSED_SPAN[2][64];   // un pion adverse ici empeche le pion d'etre passe
Bitboard FRONT_FILE[2][64];    // devant le pion, sur sa colonne
Bitboard ADJACENT_FILES[8];
Bitboard FILE_BB[8];

const int* pst_table(PieceType pt) {
    switch (pt) {
        case PAWN: return PST_PAWN;
        case KNIGHT: return PST_KNIGHT;
        case BISHOP: return PST_BISHOP;
        case ROOK: return PST_ROOK;
        default: return PST_QUEEN;
    }
}

// Cases strictement devant `sq` dans le sens de marche de `c`, sur les
// colonnes [file_lo, file_hi] (bornees a l'echiquier).
Bitboard front_mask(Color c, int sq, int file_lo, int file_hi) {
    Bitboard mask = 0;
    int rank = rank_of(sq);
    for (int r = 0; r < 8; ++r) {
        bool in_front = c == WHITE ? r > rank : r < rank;
        if (!in_front) continue;
        for (int f = std::max(file_lo, 0); f <= std::min(file_hi, 7); ++f) mask |= square_bb(make_square(f, r));
    }
    return mask;
}

int distance(int a, int b) {
    return std::max(std::abs(file_of(a) - file_of(b)), std::abs(rank_of(a) - rank_of(b)));
}

// Division entiere arrondie vers -infini, comme `//` en Python. Le `/` du C++
// arrondit vers zero : les scores negatifs differeraient d'une unite.
int floor_div(int a, int b) {
    int q = a / b;
    if ((a % b != 0) && ((a < 0) != (b < 0))) --q;
    return q;
}

int king_danger_mg(Color c, int king_sq, Bitboard own_pawns, Bitboard enemy_pawns) {
    int penalty = 0;
    int present = popcount(own_pawns & SHIELD[c][king_sq]);
    if (present < EXPECTED_SHIELD_PAWNS) penalty += (EXPECTED_SHIELD_PAWNS - present) * SHIELD_PENALTY_MG;
    for (int i = 0; i < KING_FILE_COUNT[king_sq]; ++i) {
        Bitboard file = KING_FILES[king_sq][i];
        if (!(own_pawns & file)) {
            penalty += SEMI_OPEN_FILE_PENALTY_MG;
            if (!(enemy_pawns & file)) penalty += OPEN_FILE_EXTRA_MG;
        }
    }
    return penalty;
}

// Structure de pions d'un camp, positif = bon pour `c`. Renvoie aussi le
// bitboard de ses pions passes, pour la course des rois.
void pawn_structure(Color c, Bitboard own_pawns, Bitboard enemy_pawns, int& mg, int& eg, Bitboard& passed) {
    mg = eg = 0;
    passed = 0;
    for (int f = 0; f < 8; ++f) {
        Bitboard on_file = own_pawns & FILE_BB[f];
        if (!on_file) continue;
        int count = popcount(on_file);
        if (count > 1) {
            mg -= (count - 1) * DOUBLED_PAWN_MG;
            eg -= (count - 1) * DOUBLED_PAWN_EG;
        }
        if (!(own_pawns & ADJACENT_FILES[f])) {
            mg -= count * ISOLATED_PAWN_MG;
            eg -= count * ISOLATED_PAWN_EG;
        }
    }
    Bitboard bb = own_pawns;
    while (bb) {
        int sq = pop_lsb(bb);
        // Un pion ami devant sur la meme colonne : c'est lui qui est passe.
        if ((enemy_pawns & PASSED_SPAN[c][sq]) || (own_pawns & FRONT_FILE[c][sq])) continue;
        int relative_rank = c == WHITE ? rank_of(sq) : 7 - rank_of(sq);
        mg += PASSED_PAWN_MG[relative_rank];
        eg += PASSED_PAWN_EG[relative_rank];
        passed |= square_bb(sq);
    }
}

int passed_king_eg(Color c, Bitboard passed, int own_king, int enemy_king) {
    int bonus = 0;
    while (passed) {
        int sq = pop_lsb(passed);
        int relative_rank = c == WHITE ? rank_of(sq) : 7 - rank_of(sq);
        int weight = PASSED_KING_WEIGHT[relative_rank];
        if (!weight) continue;
        int block = c == WHITE ? sq + 8 : sq - 8;
        bonus += weight * (PASSED_ENEMY_KING_DIST_EG * distance(enemy_king, block) -
                           PASSED_OWN_KING_DIST_EG * distance(own_king, block));
    }
    return bonus;
}

}  // namespace

int piece_value(PieceType pt) { return PIECE_VALUE[pt]; }

void init_eval() {
    static bool done = false;
    if (done) return;
    done = true;

    for (int sq = 0; sq < 64; ++sq) {
        for (int pt = PAWN; pt <= QUEEN; ++pt) {
            const int* table = pst_table(PieceType(pt));
            PSQ[WHITE][pt][sq] = PIECE_VALUE[pt] + table[sq ^ 56];
            PSQ[BLACK][pt][sq] = -(PIECE_VALUE[pt] + table[sq]);
        }
        PSQ[WHITE][KING][sq] = PSQ[BLACK][KING][sq] = 0;
        KING_MG[WHITE][sq] = PST_KING_MG[sq ^ 56];
        KING_MG[BLACK][sq] = -PST_KING_MG[sq];
        KING_EG[WHITE][sq] = PST_KING_EG[sq ^ 56];
        KING_EG[BLACK][sq] = -PST_KING_EG[sq];
    }

    for (int f = 0; f < 8; ++f) FILE_BB[f] = FILE_A << f;
    for (int f = 0; f < 8; ++f)
        ADJACENT_FILES[f] = (f > 0 ? FILE_BB[f - 1] : 0) | (f < 7 ? FILE_BB[f + 1] : 0);

    for (int sq = 0; sq < 64; ++sq) {
        int file = file_of(sq), rank = rank_of(sq);
        // Abri : trois colonnes autour du roi, deux rangees devant lui. Un roi
        // qui a quitte sa base n'a plus de cases devant lui : penalite maximale.
        for (int c = WHITE; c <= BLACK; ++c) {
            Bitboard mask = 0;
            for (int f = file - 1; f <= file + 1; ++f) {
                if (f < 0 || f > 7) continue;
                for (int step = 1; step <= 2; ++step) {
                    int r = c == WHITE ? rank + step : rank - step;
                    if (r >= 0 && r <= 7) mask |= square_bb(make_square(f, r));
                }
            }
            SHIELD[c][sq] = mask;
            PASSED_SPAN[c][sq] = front_mask(Color(c), sq, file - 1, file + 1);
            FRONT_FILE[c][sq] = front_mask(Color(c), sq, file, file);
        }
        KING_FILE_COUNT[sq] = 0;
        for (int f = file - 1; f <= file + 1; ++f)
            if (f >= 0 && f <= 7) KING_FILES[sq][KING_FILE_COUNT[sq]++] = FILE_BB[f];
    }
}

int evaluate(const Position& pos) {
    if (nnue::active()) return nnue::evaluate(pos.accumulator(), pos.side_to_move(), popcount(pos.occupied()));
    int common = 0;
    int phase = 0;
    for (int c = WHITE; c <= BLACK; ++c) {
        for (int pt = PAWN; pt <= QUEEN; ++pt) {
            Bitboard bb = pos.pieces(Color(c), PieceType(pt));
            phase += PHASE_WEIGHT[pt] * popcount(bb);
            while (bb) common += PSQ[c][pt][pop_lsb(bb)];
        }
    }

    int white_king = pos.king_square(WHITE);
    int black_king = pos.king_square(BLACK);
    int mg = common + KING_MG[WHITE][white_king] + KING_MG[BLACK][black_king];
    int eg = common + KING_EG[WHITE][white_king] + KING_EG[BLACK][black_king];

    // Securite du roi : seulement en milieu de partie.
    Bitboard white_pawns = pos.pieces(WHITE, PAWN);
    Bitboard black_pawns = pos.pieces(BLACK, PAWN);
    mg -= king_danger_mg(WHITE, white_king, white_pawns, black_pawns);
    mg += king_danger_mg(BLACK, black_king, black_pawns, white_pawns);

    // Structure de pions, et course des rois vers les pions passes en finale.
    int w_mg, w_eg, b_mg, b_eg;
    Bitboard w_passed, b_passed;
    pawn_structure(WHITE, white_pawns, black_pawns, w_mg, w_eg, w_passed);
    pawn_structure(BLACK, black_pawns, white_pawns, b_mg, b_eg, b_passed);
    mg += w_mg - b_mg;
    eg += w_eg - b_eg;
    if (w_passed) eg += passed_king_eg(WHITE, w_passed, white_king, black_king);
    if (b_passed) eg -= passed_king_eg(BLACK, b_passed, black_king, white_king);

    if (popcount(pos.pieces(WHITE, BISHOP)) >= 2) {
        mg += BISHOP_PAIR_MG;
        eg += BISHOP_PAIR_EG;
    }
    if (popcount(pos.pieces(BLACK, BISHOP)) >= 2) {
        mg -= BISHOP_PAIR_MG;
        eg -= BISHOP_PAIR_EG;
    }

    if (phase > TOTAL_PHASE) phase = TOTAL_PHASE;
    int score = floor_div(mg * phase + eg * (TOTAL_PHASE - phase), TOTAL_PHASE);
    return pos.side_to_move() == WHITE ? score : -score;
}

}  // namespace chess
