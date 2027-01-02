// Bitboards et tables d'attaque.
//
// Un bitboard est un entier de 64 bits, un bit par case. Numerotation des
// cases identique a python-chess : a1 = 0, b1 = 1, ..., h1 = 7, a2 = 8, ...,
// h8 = 63. Le bit n est donc la case de colonne n % 8 et de rangee n / 8.
#pragma once

#include <cstdint>

#if defined(_MSC_VER)
#include <intrin.h>
#endif

namespace chess {

using Bitboard = std::uint64_t;

enum Color : int { WHITE = 0, BLACK = 1 };

inline Color operator~(Color c) { return Color(c ^ 1); }

enum PieceType : int { PAWN = 0, KNIGHT = 1, BISHOP = 2, ROOK = 3, QUEEN = 4, KING = 5 };

// Une piece = couleur * 6 + type. NO_PIECE marque une case vide.
constexpr int NO_PIECE = 12;
inline int make_piece(Color c, PieceType pt) { return int(c) * 6 + int(pt); }
inline Color color_of(int piece) { return Color(piece / 6); }
inline PieceType type_of(int piece) { return PieceType(piece % 6); }

constexpr int NO_SQUARE = 64;

inline int file_of(int sq) { return sq & 7; }
inline int rank_of(int sq) { return sq >> 3; }
inline int make_square(int file, int rank) { return rank * 8 + file; }
inline Bitboard square_bb(int sq) { return Bitboard(1) << sq; }

constexpr Bitboard FILE_A = 0x0101010101010101ULL;
constexpr Bitboard FILE_H = FILE_A << 7;
constexpr Bitboard RANK_1 = 0xFFULL;
constexpr Bitboard RANK_2 = RANK_1 << 8;
constexpr Bitboard RANK_3 = RANK_1 << 16;
constexpr Bitboard RANK_6 = RANK_1 << 40;
constexpr Bitboard RANK_7 = RANK_1 << 48;
constexpr Bitboard RANK_8 = RANK_1 << 56;

inline int popcount(Bitboard b) {
#if defined(_MSC_VER)
    return int(__popcnt64(b));
#else
    return __builtin_popcountll(b);
#endif
}

// Indice du bit de poids faible. `b` ne doit pas etre nul.
inline int lsb(Bitboard b) {
#if defined(_MSC_VER)
    unsigned long index;
    _BitScanForward64(&index, b);
    return int(index);
#else
    return __builtin_ctzll(b);
#endif
}

// Retire le bit de poids faible de `b` et renvoie sa case.
inline int pop_lsb(Bitboard& b) {
    int sq = lsb(b);
    b &= b - 1;
    return sq;
}

extern Bitboard KNIGHT_ATTACKS[64];
extern Bitboard KING_ATTACKS[64];
// PAWN_ATTACKS[c][sq] : cases attaquees par un pion de couleur c en sq.
extern Bitboard PAWN_ATTACKS[2][64];

// Attaques d'une piece glissante : voir bitboard.cpp. Definies ici pour etre
// integrees a l'appel meme sans -flto.
struct Magic {
    Bitboard mask;
    Bitboard magic;
    Bitboard* attacks;
    int shift;

    unsigned index(Bitboard occupied) const {
        return unsigned(((occupied & mask) * magic) >> shift);
    }
};
extern Magic BISHOP_MAGICS[64];
extern Magic ROOK_MAGICS[64];

inline Bitboard bishop_attacks(int sq, Bitboard occupied) {
    const Magic& m = BISHOP_MAGICS[sq];
    return m.attacks[m.index(occupied)];
}
inline Bitboard rook_attacks(int sq, Bitboard occupied) {
    const Magic& m = ROOK_MAGICS[sq];
    return m.attacks[m.index(occupied)];
}
inline Bitboard queen_attacks(int sq, Bitboard occupied) {
    return bishop_attacks(sq, occupied) | rook_attacks(sq, occupied);
}

// A appeler une fois au demarrage, avant toute generation de coups.
void init_bitboards();

}  // namespace chess
