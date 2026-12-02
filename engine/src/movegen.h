// Generation des coups.
#pragma once

#include "position.h"

namespace chess {

struct MoveList {
    // 218 coups legaux au maximum dans une position d'echecs connue : 256 suffit
    // largement, meme en pseudo-legal.
    Move moves[256];
    int size = 0;

    void add(Move m) { moves[size++] = m; }
    const Move* begin() const { return moves; }
    const Move* end() const { return moves + size; }
};

// Coups pseudo-legaux : ils respectent les regles de deplacement, mais peuvent
// laisser le roi en echec. Les roques, eux, sont deja verifies en entier (roi
// pas en echec, cases traversees non attaquees). Pour obtenir un coup legal :
// make_move, puis was_legal(), puis unmake_move si ce n'est pas le cas.
void generate_pseudo_legal(const Position& pos, MoveList& list);

// Captures pseudo-legales seulement (prises en passant et promotions en
// prenant comprises, promotions sans prise exclues) : ce que cherche la
// quiescence. Meme ensemble que python-chess `generate_legal_captures`, au
// filtrage de legalite pres.
void generate_captures(const Position& pos, MoveList& list);

// Coups legaux, par filtrage des pseudo-legaux. Plus simple que rapide : la
// recherche, elle, filtrera au fil de l'eau sans construire cette liste.
void generate_legal(Position& pos, MoveList& list);

}  // namespace chess
