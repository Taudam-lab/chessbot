// Tables d'attaque. Les pieces glissantes (fou, tour, dame) utilisent des
// « magic bitboards » : pour une case donnee, les attaques ne dependent que
// des pieces posees sur quelques cases (le « masque »). On multiplie ces
// pieces par un nombre magique et on garde les bits de poids fort : on obtient
// un indice sans collision dans une table precalculee. Les nombres magiques
// sont cherches au demarrage par tirage aleatoire (quelques millisecondes).
#include "bitboard.h"

namespace chess {

Bitboard KNIGHT_ATTACKS[64];
Bitboard KING_ATTACKS[64];
Bitboard PAWN_ATTACKS[2][64];

namespace {

struct Magic {
    Bitboard mask;
    Bitboard magic;
    Bitboard* attacks;
    int shift;

    unsigned index(Bitboard occupied) const {
        return unsigned(((occupied & mask) * magic) >> shift);
    }
};

Magic BISHOP_MAGICS[64];
Magic ROOK_MAGICS[64];
// Tailles totales connues : somme sur les 64 cases de 2^(bits du masque).
Bitboard BISHOP_TABLE[5248];
Bitboard ROOK_TABLE[102400];

const int BISHOP_DIRECTIONS[4][2] = {{1, 1}, {1, -1}, {-1, 1}, {-1, -1}};
const int ROOK_DIRECTIONS[4][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}};

// Generateur pseudo-aleatoire xorshift64* : graine fixe, donc memes nombres
// magiques a chaque execution.
struct Prng {
    std::uint64_t state;
    std::uint64_t next() {
        state ^= state >> 12;
        state ^= state << 25;
        state ^= state >> 27;
        return state * 2685821657736338717ULL;
    }
    // Peu de bits a 1 : les bons nombres magiques sont creux.
    std::uint64_t sparse() { return next() & next() & next(); }
};

// Attaques d'une piece glissante en suivant les rayons case par case, arret
// sur la premiere piece rencontree (incluse). Lent, sert seulement a remplir
// les tables.
Bitboard sliding_attacks(const int directions[4][2], int sq, Bitboard occupied) {
    Bitboard attacks = 0;
    for (int d = 0; d < 4; ++d) {
        int file = file_of(sq) + directions[d][0];
        int rank = rank_of(sq) + directions[d][1];
        while (file >= 0 && file < 8 && rank >= 0 && rank < 8) {
            int target = make_square(file, rank);
            attacks |= square_bb(target);
            if (occupied & square_bb(target)) break;
            file += directions[d][0];
            rank += directions[d][1];
        }
    }
    return attacks;
}

void init_magics(Magic magics[64], Bitboard* table, const int directions[4][2]) {
    static Bitboard occupancy[4096];
    static Bitboard reference[4096];
    static int epoch[4096];
    int attempt = 0;
    Prng prng{728};
    int previous_size = 0;

    for (int sq = 0; sq < 64; ++sq) {
        Magic& m = magics[sq];
        // Les cases du bord ne changent pas les attaques (une piece qui s'y
        // trouve est de toute facon atteinte), sauf sur la rangee ou la
        // colonne de la piece elle-meme.
        Bitboard rank_bb = RANK_1 << (8 * rank_of(sq));
        Bitboard file_bb = FILE_A << file_of(sq);
        Bitboard edges = ((RANK_1 | RANK_8) & ~rank_bb) | ((FILE_A | FILE_H) & ~file_bb);
        m.mask = sliding_attacks(directions, sq, 0) & ~edges;
        m.shift = 64 - popcount(m.mask);
        m.attacks = sq == 0 ? table : magics[sq - 1].attacks + previous_size;

        // Tous les sous-ensembles du masque (astuce « carry-rippler »).
        int size = 0;
        Bitboard subset = 0;
        do {
            occupancy[size] = subset;
            reference[size] = sliding_attacks(directions, sq, subset);
            ++size;
            subset = (subset - m.mask) & m.mask;
        } while (subset);
        previous_size = size;

        // On tire des nombres jusqu'a en trouver un sans collision genante
        // (deux occupations peuvent partager un indice si leurs attaques sont
        // identiques).
        for (int i = 0; i < size;) {
            do {
                m.magic = prng.sparse();
            } while (popcount((m.magic * m.mask) >> 56) < 6);
            ++attempt;
            for (i = 0; i < size; ++i) {
                unsigned idx = m.index(occupancy[i]);
                if (epoch[idx] < attempt) {
                    epoch[idx] = attempt;
                    m.attacks[idx] = reference[i];
                } else if (m.attacks[idx] != reference[i]) {
                    break;
                }
            }
        }
    }
}

Bitboard step_attacks(int sq, const int steps[][2], int count) {
    Bitboard attacks = 0;
    for (int i = 0; i < count; ++i) {
        int file = file_of(sq) + steps[i][0];
        int rank = rank_of(sq) + steps[i][1];
        if (file >= 0 && file < 8 && rank >= 0 && rank < 8) attacks |= square_bb(make_square(file, rank));
    }
    return attacks;
}

}  // namespace

Bitboard bishop_attacks(int sq, Bitboard occupied) {
    const Magic& m = BISHOP_MAGICS[sq];
    return m.attacks[m.index(occupied)];
}

Bitboard rook_attacks(int sq, Bitboard occupied) {
    const Magic& m = ROOK_MAGICS[sq];
    return m.attacks[m.index(occupied)];
}

void init_bitboards() {
    static bool done = false;
    if (done) return;
    done = true;

    const int knight_steps[8][2] = {{1, 2}, {2, 1}, {2, -1}, {1, -2}, {-1, -2}, {-2, -1}, {-2, 1}, {-1, 2}};
    const int king_steps[8][2] = {{1, 0}, {1, 1}, {0, 1}, {-1, 1}, {-1, 0}, {-1, -1}, {0, -1}, {1, -1}};
    const int white_pawn_steps[2][2] = {{-1, 1}, {1, 1}};
    const int black_pawn_steps[2][2] = {{-1, -1}, {1, -1}};
    for (int sq = 0; sq < 64; ++sq) {
        KNIGHT_ATTACKS[sq] = step_attacks(sq, knight_steps, 8);
        KING_ATTACKS[sq] = step_attacks(sq, king_steps, 8);
        PAWN_ATTACKS[WHITE][sq] = step_attacks(sq, white_pawn_steps, 2);
        PAWN_ATTACKS[BLACK][sq] = step_attacks(sq, black_pawn_steps, 2);
    }
    init_magics(BISHOP_MAGICS, BISHOP_TABLE, BISHOP_DIRECTIONS);
    init_magics(ROOK_MAGICS, ROOK_TABLE, ROOK_DIRECTIONS);
}

}  // namespace chess
