#include "position.h"

#include <sstream>
#include <stdexcept>

namespace chess {

namespace {

const char PIECE_CHARS[] = "PNBRQKpnbrqk";

// Cles Zobrist : un nombre aleatoire par (piece, case), par combinaison de
// droits de roque, par colonne de prise en passant, et pour le trait. La cle
// d'une position est le XOR des nombres de ce qui s'y trouve.
struct Zobrist {
    std::uint64_t piece_square[12][64];
    std::uint64_t castling[16];
    std::uint64_t en_passant_file[8];
    std::uint64_t black_to_move;

    Zobrist() {
        std::uint64_t state = 0x9E3779B97F4A7C15ULL;
        auto next = [&state]() {
            // splitmix64
            std::uint64_t z = (state += 0x9E3779B97F4A7C15ULL);
            z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
            z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
            return z ^ (z >> 31);
        };
        for (auto& row : piece_square)
            for (auto& value : row) value = next();
        for (auto& value : castling) value = next();
        for (auto& value : en_passant_file) value = next();
        black_to_move = next();
    }
};

const Zobrist& zobrist() {
    static const Zobrist keys;
    return keys;
}

// Droits de roque conserves quand une piece part de, ou arrive sur, une case :
// bouger le roi ou une tour (ou la prendre) fait perdre les droits concernes.
int castling_mask(int sq) {
    switch (sq) {
        case 0: return ~WHITE_OOO & 15;               // a1
        case 4: return ~(WHITE_OO | WHITE_OOO) & 15;  // e1
        case 7: return ~WHITE_OO & 15;                // h1
        case 56: return ~BLACK_OOO & 15;              // a8
        case 60: return ~(BLACK_OO | BLACK_OOO) & 15; // e8
        case 63: return ~BLACK_OO & 15;               // h8
        default: return 15;
    }
}

int parse_square(const std::string& text) {
    if (text.size() != 2 || text[0] < 'a' || text[0] > 'h' || text[1] < '1' || text[1] > '8')
        throw std::invalid_argument("case invalide : " + text);
    return make_square(text[0] - 'a', text[1] - '1');
}

}  // namespace

std::string square_name(int sq) {
    std::string name;
    name += char('a' + file_of(sq));
    name += char('1' + rank_of(sq));
    return name;
}

std::string move_to_uci(Move m) {
    std::string text = square_name(move_from(m)) + square_name(move_to(m));
    if (is_promotion(m)) text += "nbrq"[promotion_type(m) - KNIGHT];
    return text;
}

Position::Position() { set_fen("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"); }

void Position::set_fen(const std::string& fen) {
    std::istringstream in(fen);
    std::string placement, side, castling, en_passant;
    int halfmove = 0, fullmove = 1;
    if (!(in >> placement >> side >> castling >> en_passant)) throw std::invalid_argument("FEN incomplete : " + fen);
    if (!(in >> halfmove)) halfmove = 0;
    if (!(in >> fullmove)) fullmove = 1;

    for (auto& by_color : pieces_)
        for (auto& bb : by_color) bb = 0;
    occupied_[WHITE] = occupied_[BLACK] = 0;
    for (int& piece : board_) piece = NO_PIECE;
    history_.clear();
    key_ = 0;
    tracking_ = false;

    int file = 0, rank = 7;
    for (char c : placement) {
        if (c == '/') {
            if (file != 8) throw std::invalid_argument("rangee incomplete : " + fen);
            file = 0;
            --rank;
        } else if (c >= '1' && c <= '8') {
            file += c - '0';
        } else {
            const char* found = nullptr;
            for (const char* p = PIECE_CHARS; *p; ++p)
                if (*p == c) found = p;
            if (!found || file > 7 || rank < 0) throw std::invalid_argument("placement invalide : " + fen);
            put_piece(int(found - PIECE_CHARS), make_square(file, rank));
            ++file;
        }
    }
    if (rank != 0 || file != 8) throw std::invalid_argument("placement invalide : " + fen);
    if (popcount(pieces_[WHITE][KING]) != 1 || popcount(pieces_[BLACK][KING]) != 1)
        throw std::invalid_argument("il faut exactement un roi de chaque couleur : " + fen);

    if (side != "w" && side != "b") throw std::invalid_argument("trait invalide : " + fen);
    side_ = side == "w" ? WHITE : BLACK;

    castling_ = 0;
    if (castling != "-") {
        for (char c : castling) {
            if (c == 'K') castling_ |= WHITE_OO;
            else if (c == 'Q') castling_ |= WHITE_OOO;
            else if (c == 'k') castling_ |= BLACK_OO;
            else if (c == 'q') castling_ |= BLACK_OOO;
            else throw std::invalid_argument("droits de roque invalides : " + fen);
        }
    }

    en_passant_ = en_passant == "-" ? NO_SQUARE : parse_square(en_passant);
    halfmove_clock_ = halfmove;
    fullmove_number_ = fullmove;

    if (side_ == BLACK) key_ ^= zobrist().black_to_move;
    key_ ^= zobrist().castling[castling_];
    if (en_passant_ != NO_SQUARE) key_ ^= zobrist().en_passant_file[file_of(en_passant_)];
    refresh_accumulator();
}

std::string Position::fen() const {
    std::string out;
    for (int rank = 7; rank >= 0; --rank) {
        int empty = 0;
        for (int file = 0; file < 8; ++file) {
            int piece = board_[make_square(file, rank)];
            if (piece == NO_PIECE) {
                ++empty;
                continue;
            }
            if (empty) out += char('0' + empty);
            empty = 0;
            out += PIECE_CHARS[piece];
        }
        if (empty) out += char('0' + empty);
        if (rank) out += '/';
    }
    out += side_ == WHITE ? " w " : " b ";
    if (!castling_) out += '-';
    if (castling_ & WHITE_OO) out += 'K';
    if (castling_ & WHITE_OOO) out += 'Q';
    if (castling_ & BLACK_OO) out += 'k';
    if (castling_ & BLACK_OOO) out += 'q';
    out += ' ';
    out += en_passant_ == NO_SQUARE ? "-" : square_name(en_passant_);
    out += ' ' + std::to_string(halfmove_clock_) + ' ' + std::to_string(fullmove_number_);
    return out;
}

void Position::put_piece(int piece, int sq) {
    Bitboard bb = square_bb(sq);
    pieces_[color_of(piece)][type_of(piece)] |= bb;
    occupied_[color_of(piece)] |= bb;
    board_[sq] = piece;
    key_ ^= zobrist().piece_square[piece][sq];
    if (tracking_) acc_stack_[acc_top_].delta.add(piece, sq);
}

void Position::remove_piece(int sq) {
    int piece = board_[sq];
    Bitboard bb = square_bb(sq);
    pieces_[color_of(piece)][type_of(piece)] &= ~bb;
    occupied_[color_of(piece)] &= ~bb;
    board_[sq] = NO_PIECE;
    key_ ^= zobrist().piece_square[piece][sq];
    if (tracking_) acc_stack_[acc_top_].delta.sub(piece, sq);
}

void Position::move_piece(int from, int to) {
    int piece = board_[from];
    Bitboard both = square_bb(from) | square_bb(to);
    pieces_[color_of(piece)][type_of(piece)] ^= both;
    occupied_[color_of(piece)] ^= both;
    board_[from] = NO_PIECE;
    board_[to] = piece;
    key_ ^= zobrist().piece_square[piece][from] ^ zobrist().piece_square[piece][to];
    if (tracking_) {
        acc_stack_[acc_top_].delta.sub(piece, from);
        acc_stack_[acc_top_].delta.add(piece, to);
    }
}

void Position::refresh_accumulator() {
    acc_top_ = 0;
    if (acc_stack_.empty()) acc_stack_.resize(1);
    acc_stack_[0].computed = nnue::active();
    if (nnue::active()) nnue::refresh(acc_stack_[0].acc, board_);
}

void Position::push_accumulator() {
    if (++acc_top_ == int(acc_stack_.size())) acc_stack_.emplace_back();
    AccumulatorEntry& entry = acc_stack_[acc_top_];
    entry.delta.adds = entry.delta.subs = 0;
    entry.computed = false;
}

const nnue::Accumulator& Position::accumulator() const {
    int i = acc_top_;
    while (i > 0 && !acc_stack_[i].computed) --i;
    for (++i; i <= acc_top_; ++i) {
        nnue::apply(acc_stack_[i - 1].acc, acc_stack_[i].acc, acc_stack_[i].delta);
        acc_stack_[i].computed = true;
    }
    return acc_stack_[acc_top_].acc;
}

bool Position::is_attacked(int sq, Color by) const {
    Bitboard occ = occupied();
    // Un pion de `by` attaque sq s'il se trouve sur une case qu'un pion de
    // l'autre couleur, place en sq, attaquerait.
    if (PAWN_ATTACKS[~by][sq] & pieces_[by][PAWN]) return true;
    if (KNIGHT_ATTACKS[sq] & pieces_[by][KNIGHT]) return true;
    if (KING_ATTACKS[sq] & pieces_[by][KING]) return true;
    Bitboard queens = pieces_[by][QUEEN];
    if (bishop_attacks(sq, occ) & (pieces_[by][BISHOP] | queens)) return true;
    if (rook_attacks(sq, occ) & (pieces_[by][ROOK] | queens)) return true;
    return false;
}

Bitboard Position::blockers(Color c) const {
    const int k = king_square(c);
    const Color by = ~c;
    const Bitboard occ = occupied();
    const Bitboard diag = pieces_[by][BISHOP] | pieces_[by][QUEEN], line = pieces_[by][ROOK] | pieces_[by][QUEEN];
    Bitboard result = 0;
    const Bitboard near_d = bishop_attacks(k, occ) & occ, near_l = rook_attacks(k, occ) & occ;
    Bitboard snipers = bishop_attacks(k, occ ^ near_d) & diag & ~near_d;
    while (snipers) result |= bishop_attacks(pop_lsb(snipers), occ) & near_d;
    snipers = rook_attacks(k, occ ^ near_l) & line & ~near_l;
    while (snipers) result |= rook_attacks(pop_lsb(snipers), occ) & near_l;
    return result;
}

bool Position::quick_legal(Move m, Bitboard own) const {
    const int from = move_from(m), to = move_to(m);
    const Color by = ~side_;
    const Bitboard diag = pieces_[by][BISHOP] | pieces_[by][QUEEN], line = pieces_[by][ROOK] | pieces_[by][QUEEN];
    const Bitboard occ = (occupied() ^ square_bb(from)) | square_bb(to), alive = ~square_bb(to);
    if (type_of(board_[from]) == KING) {
        return !(PAWN_ATTACKS[side_][to] & pieces_[by][PAWN]) && !(KNIGHT_ATTACKS[to] & pieces_[by][KNIGHT]) &&
               !(KING_ATTACKS[to] & pieces_[by][KING]) && !(bishop_attacks(to, occ) & diag) &&
               !(rook_attacks(to, occ) & line);
    }
    if (!(own & square_bb(from))) return true;
    const int k = king_square(side_);
    return !(bishop_attacks(k, occ) & diag & alive) && !(rook_attacks(k, occ) & line & alive);
}

bool Position::quick_check(Move m, Bitboard their) const {
    const int from = move_from(m), to = move_to(m), k = king_square(~side_);
    const Bitboard occ = (occupied() ^ square_bb(from)) | square_bb(to), king = square_bb(k);
    switch (type_of(board_[from])) {
        case PAWN: if (PAWN_ATTACKS[side_][to] & king) return true; break;
        case KNIGHT: if (KNIGHT_ATTACKS[to] & king) return true; break;
        case BISHOP: if (bishop_attacks(to, occ) & king) return true; break;
        case ROOK: if (rook_attacks(to, occ) & king) return true; break;
        case QUEEN: if (queen_attacks(to, occ) & king) return true; break;
        case KING: break;
    }
    if (!(their & square_bb(from))) return false;
    const Bitboard gone = ~square_bb(from);
    const Bitboard diag = pieces_[side_][BISHOP] | pieces_[side_][QUEEN], line = pieces_[side_][ROOK] | pieces_[side_][QUEEN];
    return (bishop_attacks(k, occ) & diag & gone) || (rook_attacks(k, occ) & line & gone);
}

void Position::make_move(Move m) {
    const Zobrist& z = zobrist();
    history_.push_back(Undo{NO_PIECE, castling_, en_passant_, halfmove_clock_, key_});
    Undo& undo = history_.back();
    if (nnue::active()) {
        push_accumulator();
        tracking_ = true;
    }

    int from = move_from(m), to = move_to(m), flag = move_flag(m);
    Color us = side_;
    bool pawn_move = type_of(board_[from]) == PAWN;

    if (en_passant_ != NO_SQUARE) key_ ^= z.en_passant_file[file_of(en_passant_)];
    en_passant_ = NO_SQUARE;

    if (flag == EN_PASSANT) {
        int captured_sq = us == WHITE ? to - 8 : to + 8;
        undo.captured = board_[captured_sq];
        remove_piece(captured_sq);
    } else if (is_capture(m)) {
        undo.captured = board_[to];
        remove_piece(to);
    }
    halfmove_clock_ = (pawn_move || undo.captured != NO_PIECE) ? 0 : halfmove_clock_ + 1;

    move_piece(from, to);

    if (is_promotion(m)) {
        remove_piece(to);
        put_piece(make_piece(us, promotion_type(m)), to);
    } else if (flag == KING_CASTLE) {
        move_piece(to + 1, to - 1);  // tour h -> f
    } else if (flag == QUEEN_CASTLE) {
        move_piece(to - 2, to + 1);  // tour a -> d
    } else if (flag == DOUBLE_PUSH) {
        en_passant_ = (from + to) / 2;
        key_ ^= z.en_passant_file[file_of(en_passant_)];
    }

    key_ ^= z.castling[castling_];
    castling_ &= castling_mask(from) & castling_mask(to);
    key_ ^= z.castling[castling_];

    if (us == BLACK) ++fullmove_number_;
    side_ = ~us;
    key_ ^= z.black_to_move;
    tracking_ = false;
}

void Position::unmake_move(Move m) {
    const Undo undo = history_.back();
    history_.pop_back();
    if (acc_top_ > 0) --acc_top_;

    side_ = ~side_;
    Color us = side_;
    if (us == BLACK) --fullmove_number_;

    int from = move_from(m), to = move_to(m), flag = move_flag(m);
    if (is_promotion(m)) {
        remove_piece(to);
        put_piece(make_piece(us, PAWN), to);
    } else if (flag == KING_CASTLE) {
        move_piece(to - 1, to + 1);
    } else if (flag == QUEEN_CASTLE) {
        move_piece(to + 1, to - 2);
    }
    move_piece(to, from);
    if (undo.captured != NO_PIECE) {
        int captured_sq = flag == EN_PASSANT ? (us == WHITE ? to - 8 : to + 8) : to;
        put_piece(undo.captured, captured_sq);
    }

    castling_ = undo.castling;
    en_passant_ = undo.en_passant;
    halfmove_clock_ = undo.halfmove_clock;
    key_ = undo.key;  // les put/remove ci-dessus ont modifie la cle : on la restaure
}

std::uint64_t Position::key_after(Move m) const {
    const Zobrist& z = zobrist();
    const int from = move_from(m), to = move_to(m), piece = board_[from], captured = board_[to];
    std::uint64_t key = key_ ^ z.black_to_move ^ z.piece_square[piece][from] ^ z.piece_square[piece][to];
    if (captured != NO_PIECE) key ^= z.piece_square[captured][to];
    if (en_passant_ != NO_SQUARE) key ^= z.en_passant_file[file_of(en_passant_)];
    if (move_flag(m) == DOUBLE_PUSH) key ^= z.en_passant_file[file_of(to)];
    return key;
}

void Position::make_null_move() {
    const Zobrist& z = zobrist();
    history_.push_back(Undo{NO_PIECE, castling_, en_passant_, halfmove_clock_, key_});
    if (nnue::active()) push_accumulator();  // aucune piece ne bouge : copie du parent
    if (en_passant_ != NO_SQUARE) key_ ^= z.en_passant_file[file_of(en_passant_)];
    en_passant_ = NO_SQUARE;
    // Remis a zero (python-chess l'incremente) : une repetition « a travers »
    // un coup nul n'a pas de sens, et ceci arrete la recherche de repetitions.
    halfmove_clock_ = 0;
    side_ = ~side_;
    key_ ^= z.black_to_move;
}

void Position::unmake_null_move() {
    const Undo undo = history_.back();
    history_.pop_back();
    if (acc_top_ > 0) --acc_top_;
    side_ = ~side_;
    en_passant_ = undo.en_passant;
    halfmove_clock_ = undo.halfmove_clock;
    key_ = undo.key;
}

bool Position::is_repetition(int plies_from_root) const {
    // history_[i].key est la cle de la position avant le i-eme coup. Une meme
    // position a le meme camp au trait : on remonte de deux en deux, sans
    // depasser le dernier coup irreversible (pion ou prise).
    int n = int(history_.size());
    int seen_before_root = 0;
    for (int back = 2; back <= halfmove_clock_ && back <= n; back += 2) {
        if (history_[n - back].key != key_) continue;
        if (back <= plies_from_root || ++seen_before_root == 2) return true;
    }
    return false;
}

bool Position::has_insufficient_material(Color c) const {
    // Portage de python-chess `has_insufficient_material`.
    Bitboard own = occupied_[c];
    Bitboard pawns = pieces_[WHITE][PAWN] | pieces_[BLACK][PAWN];
    Bitboard knights = pieces_[WHITE][KNIGHT] | pieces_[BLACK][KNIGHT];
    Bitboard bishops = pieces_[WHITE][BISHOP] | pieces_[BLACK][BISHOP];
    Bitboard rooks = pieces_[WHITE][ROOK] | pieces_[BLACK][ROOK];
    Bitboard queens = pieces_[WHITE][QUEEN] | pieces_[BLACK][QUEEN];
    Bitboard kings = pieces_[WHITE][KING] | pieces_[BLACK][KING];
    if (own & (pawns | rooks | queens)) return false;
    if (own & knights) {
        // Un seul cavalier, et l'adversaire n'a que roi et dames (sinon un
        // mat aide reste possible).
        return popcount(own) <= 2 && !(occupied_[~c] & ~kings & ~queens);
    }
    if (own & bishops) {
        const Bitboard dark = 0xAA55AA55AA55AA55ULL;
        const Bitboard light = ~dark;
        bool same_color = !(bishops & dark) || !(bishops & light);
        return same_color && !pawns && !knights;
    }
    return true;
}

bool Position::is_insufficient_material() const {
    return has_insufficient_material(WHITE) && has_insufficient_material(BLACK);
}

std::uint64_t Position::compute_key() const {
    const Zobrist& z = zobrist();
    std::uint64_t key = 0;
    for (int sq = 0; sq < 64; ++sq)
        if (board_[sq] != NO_PIECE) key ^= z.piece_square[board_[sq]][sq];
    if (side_ == BLACK) key ^= z.black_to_move;
    key ^= z.castling[castling_];
    if (en_passant_ != NO_SQUARE) key ^= z.en_passant_file[file_of(en_passant_)];
    return key;
}

}  // namespace chess
