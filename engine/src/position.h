// Position : plateau en bitboards, coups joues et annules, hachage Zobrist.
#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include "bitboard.h"
#include "nnue.h"

namespace chess {

// Un coup tient sur 16 bits : case de depart (6 bits), case d'arrivee
// (6 bits) et un drapeau (4 bits) qui dit de quel genre de coup il s'agit.
using Move = std::uint16_t;

enum MoveFlag : int {
    QUIET = 0,
    DOUBLE_PUSH = 1,
    KING_CASTLE = 2,
    QUEEN_CASTLE = 3,
    CAPTURE = 4,
    EN_PASSANT = 5,
    // Promotions : 8 + (piece - CAVALIER), plus 4 si le coup prend.
    PROMOTION = 8,
    PROMOTION_CAPTURE = 12,
};

constexpr Move NO_MOVE = 0;

inline Move encode_move(int from, int to, int flag) { return Move(from | (to << 6) | (flag << 12)); }
inline int move_from(Move m) { return m & 63; }
inline int move_to(Move m) { return (m >> 6) & 63; }
inline int move_flag(Move m) { return m >> 12; }
inline bool is_capture(Move m) { return (move_flag(m) & CAPTURE) != 0; }
inline bool is_promotion(Move m) { return (move_flag(m) & PROMOTION) != 0; }
inline PieceType promotion_type(Move m) { return PieceType(KNIGHT + (move_flag(m) & 3)); }
inline bool is_castling(Move m) { return move_flag(m) == KING_CASTLE || move_flag(m) == QUEEN_CASTLE; }

// Notation UCI : « e2e4 », « e7e8q ».
std::string move_to_uci(Move m);
std::string square_name(int sq);

// Droits de roque, un bit chacun.
enum CastlingRight : int { WHITE_OO = 1, WHITE_OOO = 2, BLACK_OO = 4, BLACK_OOO = 8 };

class Position {
public:
    Position();

    // Leve std::invalid_argument si la FEN est mal formee.
    void set_fen(const std::string& fen);
    std::string fen() const;

    // Joue un coup pseudo-legal. Il peut laisser le roi en echec : c'est a
    // l'appelant de verifier `was_legal()` juste apres, puis d'annuler.
    void make_move(Move m);
    void unmake_move(Move m);

    // Coup nul : on passe son tour (null move pruning). Jamais en echec.
    void make_null_move();
    void unmake_null_move();

    // Nulle par repetition, `plies_from_root` demi-coups sous la racine de la
    // recherche. Une position deja vue depuis la racine compte des sa deuxieme
    // occurrence : le camp qui l'a permise une fois peut la repeter. Une position
    // jouee avant la racine ne compte qu'a sa troisieme occurrence, comme la
    // regle : l'adversaire peut encore s'en ecarter. Hors recherche (0) : la regle.
    bool is_repetition(int plies_from_root = 0) const;
    // Regles de python-chess `is_insufficient_material()` : aucun des deux
    // camps ne peut mater, quelle que soit la suite.
    bool is_insufficient_material() const;
    // Le camp au trait a-t-il autre chose que des pions (et son roi) ?
    bool has_non_pawn_material() const {
        Color c = side_;
        return (pieces_[c][KNIGHT] | pieces_[c][BISHOP] | pieces_[c][ROOK] | pieces_[c][QUEEN]) != 0;
    }
    int halfmove_clock() const { return halfmove_clock_; }
    int fullmove_number() const { return fullmove_number_; }

    // Vrai si le camp qui vient de jouer n'a pas laisse son roi en echec.
    bool was_legal() const { return !is_attacked(king_square(~side_), side_); }
    bool in_check() const { return is_attacked(king_square(side_), ~side_); }
    bool is_attacked(int sq, Color by) const;

    // Pieces, des deux camps, qui masquent seules le roi de `c` a une piece
    // glissante adverse.
    Bitboard blockers(Color c) const;
    // Le coup est-il legal, donne-t-il echec ? Sans le jouer. Valables si le camp
    // au trait n'est pas en echec, et pour un coup qui n'est ni un roque, ni une
    // promotion, ni une prise en passant. `own`, `their` : blockers() du camp au
    // trait et de l'adversaire.
    bool quick_legal(Move m, Bitboard own) const;
    bool quick_check(Move m, Bitboard their) const;

    Color side_to_move() const { return side_; }
    Bitboard pieces(Color c, PieceType pt) const { return pieces_[c][pt]; }
    Bitboard pieces(Color c) const { return occupied_[c]; }
    Bitboard occupied() const { return occupied_[WHITE] | occupied_[BLACK]; }
    int piece_on(int sq) const { return board_[sq]; }
    int king_square(Color c) const { return lsb(pieces_[c][KING]); }
    int castling_rights() const { return castling_; }
    int en_passant_square() const { return en_passant_; }

    // Cle Zobrist, tenue a jour coup par coup. `compute_key` la recalcule de
    // zero : sert a verifier la mise a jour incrementale.
    std::uint64_t key() const { return key_; }
    std::uint64_t compute_key() const;
    // Cle qu'aura la position apres `m`, sans le jouer : sert a precharger la
    // table. Fausse pour un roque, une promotion, une prise en passant ou un coup
    // qui change les droits de roque : le prechargement est alors perdu, sans plus.
    std::uint64_t key_after(Move m) const;

    // Accumulateur NNUE de la position (reseau actif seulement). Chaque coup
    // note les pieces qui changent ; l'accumulateur n'est calcule qu'ici, a
    // partir du dernier deja calcule. `refresh_accumulator` le recalcule de
    // zero : a appeler si le reseau a change depuis la mise en place.
    const nnue::Accumulator& accumulator() const;
    void refresh_accumulator();

private:
    struct Undo {
        int captured;
        int castling;
        int en_passant;
        int halfmove_clock;
        std::uint64_t key;
    };

    bool has_insufficient_material(Color c) const;
    void put_piece(int piece, int sq);
    void remove_piece(int sq);
    void move_piece(int from, int to);

    Bitboard pieces_[2][6];
    Bitboard occupied_[2];
    int board_[64];
    Color side_;
    int castling_;
    int en_passant_;
    int halfmove_clock_;
    int fullmove_number_;
    std::uint64_t key_;
    std::vector<Undo> history_;

    // Pile des accumulateurs, un etage par coup joue (coups nuls compris)
    // depuis le dernier recalcul complet ; l'etage 0 est toujours calcule.
    struct AccumulatorEntry {
        nnue::Accumulator acc;
        nnue::Delta delta;
        bool computed;
    };
    mutable std::vector<AccumulatorEntry> acc_stack_;
    int acc_top_ = 0;
    bool tracking_ = false;  // vrai pendant make_move, reseau actif
    void push_accumulator();
};

}  // namespace chess
