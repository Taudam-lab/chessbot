// Evaluation par reseau NNUE, entraine par tools/train_nnue768.py.
//
// Architecture « 768 -> Hx2 -> B » avec SCReLU, H = 256 ou 512 et B sorties (lus
// dans le fichier) :
//   - 768 entrees par perspective : (couleur relative, type de piece, case),
//     le plateau etant retourne verticalement pour la perspective des Noirs ;
//   - une couche de H neurones (l'accumulateur), aux poids partages entre
//     les deux perspectives ; Position note les pieces qui changent a chaque
//     coup et ne met l'accumulateur a jour qu'au moment d'evaluer ;
//   - sortie : accumulateur du camp au trait puis celui de l'adversaire,
//     SCReLU (clamp(x, 0, 1)^2), puis une couche lineaire vers un score. Avec
//     B > 1, chaque sortie a ses propres poids et le nombre de pieces sur
//     l'echiquier choisit laquelle sert (une phase de jeu par sortie).
//
// Variante a couches (fichier de version 4) « 768 -> Hx2 -> 16 -> 32 -> 1 », la
// partie apres l'accumulateur etant propre a chaque tranche de nombre de pieces :
//   - H entrees dans [0, 127] : pour chaque camp, neurone i borne fois neurone
//     i + H/2 borne ;
//   - 16 neurones, dont on garde clamp(x, 0, 1) et min(x^2, 1), soit 32 valeurs ;
//   - 32 neurones, clamp(x, 0, 1), puis le score.
// Les entrees nulles sont sautees par groupes de 4 : `tools/sort_neurons.py` range
// les neurones pour qu'il y en ait le plus possible, sans changer la fonction.
// Tout est calcule en entiers : meme score avec tout compilateur, et que
// l'export Python (`--check`).
//
// Quantification (identique a l'export Python) : accumulateur en int16 a
// l'echelle QA = 255, poids de sortie a l'echelle QB = 64, score final
// multiplie par SCALE = 400 (le score brut du reseau vaut cp / 400).
//
// Tant qu'aucun reseau n'est charge, `active()` est faux et le moteur utilise
// l'evaluation classique (eval.cpp).
#pragma once

#include <cstddef>
#include <cstdint>
#include <string>

#include "bitboard.h"

namespace chess {
namespace nnue {

constexpr int INPUTS = 768;
// Taille de la couche cachee : lue dans le fichier du reseau, 256 ou 512
// (`hidden()`). Les accumulateurs sont dimensionnes pour la plus grande.
constexpr int MAX_HIDDEN = 512;
constexpr int QA = 255;
constexpr int QB = 64;
constexpr int SCALE = 400;
// Variante a couches : tailles fixes, echelles des poids et des activations.
constexpr int L2 = 16, L3 = 32;
constexpr int Q1 = 64;           // poids 16 neurones, int8
constexpr int Q2 = 512;          // poids des deux dernieres couches, int16
constexpr int UNIT = 127 * Q1;   // valeur 1 d'une activation

// Un accumulateur par perspective (indice = couleur).
struct Accumulator {
    std::int16_t values[2][MAX_HIDDEN];
};

// Neurones caches du reseau charge (0 sans reseau). Seules les `hidden()`
// premieres valeurs d'un accumulateur servent.
int hidden();

// Charge un reseau exporte par tools/train_nnue768.py. En cas d'echec, renvoie
// faux, explique pourquoi dans `error` et laisse le reseau precedent en place.
bool load(const std::string& path, std::string& error);
// Le meme, depuis le contenu du fichier deja en memoire (reseau integre).
bool load(const unsigned char* data, std::size_t size, std::string& error);
namespace detail {
extern bool active_flag;
}
// Un reseau est charge et l'evaluation NNUE est active. En ligne : Position
// le teste a chaque piece posee ou retiree.
inline bool active() { return detail::active_flag; }
// Bascule entre NNUE et evaluation classique (sans effet sans reseau charge).
void set_enabled(bool enabled);

// Pieces posees et retirees par un coup : au plus 2 poses (piece arrivee,
// piece de promotion ou tour du roque) et 3 retraits (piece partie, piece
// prise, pion promu).
struct Delta {
    int adds = 0, subs = 0;
    std::uint8_t add_piece[4], add_square[4], sub_piece[4], sub_square[4];

    void add(int piece, int sq) {
        add_piece[adds] = std::uint8_t(piece);
        add_square[adds++] = std::uint8_t(sq);
    }
    void sub(int piece, int sq) {
        sub_piece[subs] = std::uint8_t(piece);
        sub_square[subs++] = std::uint8_t(sq);
    }
};

// Accumulateur recalcule de zero : `board[sq]` = piece ou NO_PIECE.
void refresh(Accumulator& acc, const int* board);
// `dst` = `src` mis a jour par `delta`, en une passe.
void apply(const Accumulator& src, Accumulator& dst, const Delta& delta);

// Score en centipions, du point de vue de `side_to_move`. `piece_count` (rois
// compris) choisit la sortie du reseau.
int evaluate(const Accumulator& acc, Color side_to_move, int piece_count);

}  // namespace nnue
}  // namespace chess
