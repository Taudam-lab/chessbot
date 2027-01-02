#include "movegen.h"

namespace chess {

namespace {

inline Bitboard shift(Bitboard b, int delta) { return delta > 0 ? b << delta : b >> -delta; }

// Ajoute un coup par case d'arrivee de `targets`, la case de depart etant a
// `-delta` de l'arrivee.
void add_pawn_moves(MoveList& list, Bitboard targets, int delta, int flag) {
    while (targets) {
        int to = pop_lsb(targets);
        list.add(encode_move(to - delta, to, flag));
    }
}

void add_promotions(MoveList& list, Bitboard targets, int delta, bool capture) {
    int base = capture ? PROMOTION_CAPTURE : PROMOTION;
    while (targets) {
        int to = pop_lsb(targets);
        // Dame d'abord : c'est presque toujours le meilleur choix.
        for (int piece = 3; piece >= 0; --piece) list.add(encode_move(to - delta, to, base + piece));
    }
}

void generate_pawn_moves(const Position& pos, MoveList& list) {
    Color us = pos.side_to_move();
    Bitboard pawns = pos.pieces(us, PAWN);
    Bitboard empty = ~pos.occupied();
    Bitboard enemies = pos.pieces(~us);

    // Sens de marche et prises, vus des Blancs ou des Noirs. Une prise « vers
    // la colonne a » ne peut partir de la colonne a, d'ou le masque.
    int up = us == WHITE ? 8 : -8;
    int capture_west = us == WHITE ? 7 : -9;
    int capture_east = us == WHITE ? 9 : -7;
    Bitboard before_promotion = us == WHITE ? RANK_7 : RANK_2;
    Bitboard double_push_rank = us == WHITE ? RANK_3 : RANK_6;  // apres une premiere avance

    Bitboard normal = pawns & ~before_promotion;
    Bitboard promoting = pawns & before_promotion;

    Bitboard single = shift(normal, up) & empty;
    Bitboard twice = shift(single & double_push_rank, up) & empty;
    add_pawn_moves(list, single, up, QUIET);
    add_pawn_moves(list, twice, 2 * up, DOUBLE_PUSH);

    add_pawn_moves(list, shift(normal & ~FILE_A, capture_west) & enemies, capture_west, CAPTURE);
    add_pawn_moves(list, shift(normal & ~FILE_H, capture_east) & enemies, capture_east, CAPTURE);

    if (promoting) {
        add_promotions(list, shift(promoting, up) & empty, up, false);
        add_promotions(list, shift(promoting & ~FILE_A, capture_west) & enemies, capture_west, true);
        add_promotions(list, shift(promoting & ~FILE_H, capture_east) & enemies, capture_east, true);
    }

    int ep = pos.en_passant_square();
    if (ep != NO_SQUARE) {
        // Nos pions qui attaquent la case de prise en passant.
        Bitboard attackers = PAWN_ATTACKS[~us][ep] & pawns;
        while (attackers) list.add(encode_move(pop_lsb(attackers), ep, EN_PASSANT));
    }
}

void generate_pawn_captures(const Position& pos, MoveList& list) {
    Color us = pos.side_to_move();
    Bitboard pawns = pos.pieces(us, PAWN);
    Bitboard enemies = pos.pieces(~us);
    int capture_west = us == WHITE ? 7 : -9;
    int capture_east = us == WHITE ? 9 : -7;
    Bitboard before_promotion = us == WHITE ? RANK_7 : RANK_2;
    Bitboard normal = pawns & ~before_promotion;
    Bitboard promoting = pawns & before_promotion;

    add_pawn_moves(list, shift(normal & ~FILE_A, capture_west) & enemies, capture_west, CAPTURE);
    add_pawn_moves(list, shift(normal & ~FILE_H, capture_east) & enemies, capture_east, CAPTURE);
    if (promoting) {
        add_promotions(list, shift(promoting & ~FILE_A, capture_west) & enemies, capture_west, true);
        add_promotions(list, shift(promoting & ~FILE_H, capture_east) & enemies, capture_east, true);
    }
    int ep = pos.en_passant_square();
    if (ep != NO_SQUARE) {
        Bitboard attackers = PAWN_ATTACKS[~us][ep] & pawns;
        while (attackers) list.add(encode_move(pop_lsb(attackers), ep, EN_PASSANT));
    }
}

void generate_pawn_quiets(const Position& pos, MoveList& list) {
    Color us = pos.side_to_move();
    Bitboard pawns = pos.pieces(us, PAWN);
    Bitboard empty = ~pos.occupied();
    int up = us == WHITE ? 8 : -8;
    Bitboard before_promotion = us == WHITE ? RANK_7 : RANK_2;
    Bitboard single = shift(pawns & ~before_promotion, up) & empty;
    add_pawn_moves(list, single, up, QUIET);
    add_pawn_moves(list, shift(single & (us == WHITE ? RANK_3 : RANK_6), up) & empty, 2 * up, DOUBLE_PUSH);
    add_promotions(list, shift(pawns & before_promotion, up) & empty, up, false);
}

// `targets_mask` restreint les cases d'arrivee : toutes sauf les notres pour
// la generation complete, les seules pieces adverses pour les captures.
template <typename AttackFn>
void generate_piece_moves(const Position& pos, MoveList& list, PieceType pt, AttackFn attacks,
                          Bitboard targets_mask) {
    Color us = pos.side_to_move();
    Bitboard enemies = pos.pieces(~us);
    Bitboard occupied = pos.occupied();
    Bitboard pieces = pos.pieces(us, pt);
    while (pieces) {
        int from = pop_lsb(pieces);
        Bitboard targets = attacks(from, occupied) & targets_mask;
        while (targets) {
            int to = pop_lsb(targets);
            list.add(encode_move(from, to, (enemies & square_bb(to)) ? CAPTURE : QUIET));
        }
    }
}

void generate_castling(const Position& pos, MoveList& list) {
    Color us = pos.side_to_move();
    int rights = pos.castling_rights();
    if (!(rights & (us == WHITE ? (WHITE_OO | WHITE_OOO) : (BLACK_OO | BLACK_OOO)))) return;
    if (pos.in_check()) return;

    Bitboard occupied = pos.occupied();
    int king = us == WHITE ? 4 : 60;  // e1 / e8 : les droits garantissent que le roi y est
    Color them = ~us;

    if (rights & (us == WHITE ? WHITE_OO : BLACK_OO)) {
        // f et g vides, et le roi ne traverse ni n'arrive sur une case attaquee.
        Bitboard between = square_bb(king + 1) | square_bb(king + 2);
        if (!(occupied & between) && !pos.is_attacked(king + 1, them) && !pos.is_attacked(king + 2, them))
            list.add(encode_move(king, king + 2, KING_CASTLE));
    }
    if (rights & (us == WHITE ? WHITE_OOO : BLACK_OOO)) {
        // b, c et d vides ; seules d et c doivent echapper aux attaques (le roi
        // ne passe pas par b).
        Bitboard between = square_bb(king - 1) | square_bb(king - 2) | square_bb(king - 3);
        if (!(occupied & between) && !pos.is_attacked(king - 1, them) && !pos.is_attacked(king - 2, them))
            list.add(encode_move(king, king - 2, QUEEN_CASTLE));
    }
}

void generate_all_pieces(const Position& pos, MoveList& list, Bitboard targets_mask) {
    generate_piece_moves(pos, list, KNIGHT, [](int sq, Bitboard) { return KNIGHT_ATTACKS[sq]; }, targets_mask);
    generate_piece_moves(pos, list, BISHOP, bishop_attacks, targets_mask);
    generate_piece_moves(pos, list, ROOK, rook_attacks, targets_mask);
    generate_piece_moves(pos, list, QUEEN, queen_attacks, targets_mask);
    generate_piece_moves(pos, list, KING, [](int sq, Bitboard) { return KING_ATTACKS[sq]; }, targets_mask);
}

}  // namespace

void generate_pseudo_legal(const Position& pos, MoveList& list) {
    list.size = 0;
    generate_pawn_moves(pos, list);
    generate_all_pieces(pos, list, ~pos.pieces(pos.side_to_move()));
    generate_castling(pos, list);
}

void generate_captures(const Position& pos, MoveList& list) {
    list.size = 0;
    generate_pawn_captures(pos, list);
    generate_all_pieces(pos, list, pos.pieces(~pos.side_to_move()));
}

void generate_quiets(const Position& pos, MoveList& list) {
    list.size = 0;
    generate_pawn_quiets(pos, list);
    generate_all_pieces(pos, list, ~pos.occupied());
    generate_castling(pos, list);
}

bool is_pseudo_legal(const Position& pos, Move m) {
    const int from = move_from(m), to = move_to(m), flag = move_flag(m);
    const Color us = pos.side_to_move();
    const int piece = pos.piece_on(from);
    if (piece == NO_PIECE || color_of(piece) != us) return false;
    if (flag != QUIET && flag != DOUBLE_PUSH && flag != CAPTURE) {
        // Roque, prise en passant, promotion : rares, on cherche dans la liste.
        MoveList list;
        if (is_capture(m)) generate_captures(pos, list);
        else generate_quiets(pos, list);
        for (Move other : list)
            if (other == m) return true;
        return false;
    }
    const Bitboard target = square_bb(to), occupied = pos.occupied();
    if (!(target & (flag == CAPTURE ? pos.pieces(~us) : ~occupied))) return false;
    const PieceType pt = type_of(piece);
    if (pt == PAWN) {
        if (square_bb(from) & (us == WHITE ? RANK_7 : RANK_2)) return false;  // ce serait une promotion
        const int up = us == WHITE ? 8 : -8;
        if (flag == CAPTURE) return (PAWN_ATTACKS[us][from] & target) != 0;
        if (flag == QUIET) return to == from + up;
        return (square_bb(from) & (us == WHITE ? RANK_2 : RANK_7)) && to == from + 2 * up &&
               !(occupied & square_bb(from + up));
    }
    if (flag == DOUBLE_PUSH) return false;
    switch (pt) {
        case KNIGHT: return (KNIGHT_ATTACKS[from] & target) != 0;
        case BISHOP: return (bishop_attacks(from, occupied) & target) != 0;
        case ROOK: return (rook_attacks(from, occupied) & target) != 0;
        case QUEEN: return (queen_attacks(from, occupied) & target) != 0;
        default: return (KING_ATTACKS[from] & target) != 0;
    }
}

void generate_legal(Position& pos, MoveList& list) {
    MoveList pseudo;
    generate_pseudo_legal(pos, pseudo);
    list.size = 0;
    for (Move m : pseudo) {
        pos.make_move(m);
        if (pos.was_legal()) list.add(m);
        pos.unmake_move(m);
    }
}

}  // namespace chess
