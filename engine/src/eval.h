// Evaluation statique : portage exact de `app/bots/evaluation.py`.
//
// Meme bareme, memes constantes (generees dans eval_params.h), memes arrondis :
// sur toute position, `evaluate` doit rendre exactement le score de la version
// Python. `tools/check_engine.py` le verifie. Quand un reseau NNUE est charge
// et actif (nnue.h), `evaluate` rend son score a la place.
#pragma once

#include "position.h"

namespace chess {

// Score en centipions, du point de vue du camp au trait (positif = il est
// mieux), comme le veut le negamax.
int evaluate(const Position& pos);

// Valeur materielle d'une piece (roi = 0), pour le tri et le delta pruning.
int piece_value(PieceType pt);

// A appeler une fois au demarrage, apres init_bitboards().
void init_eval();

}  // namespace chess
