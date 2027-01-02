#include "search.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <new>

#if defined(__linux__)
#include <sys/mman.h>
#endif

#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

#include "eval.h"
#include "movegen.h"
#include "thread.h"

namespace chess {

namespace {

// Constantes des elagages, du null move et de la LMR : valeurs du reglage SPSA du
// 23/12/2026 (tools/spsa.py, 5000 paires en 10+0.1 avec net23), reglables en options
// UCI : +20 Elo [+5 ; +34] contre celles du 12/12, reglees avec net2 (618 parties, SPRT).
// Singulieres, correction, aspiration, IIR et null move selon l'avance : second
// reglage SPSA du 20-21/12/2026 (5000 paires, net23) : +21 Elo [+7 ; +35] contre
// les valeurs precedentes (930 parties).

// Bornes stockees dans la table de transposition.
enum Bound : std::uint8_t { EXACT = 0, LOWER = 1, UPPER = 2 };

// Null move : reduction 3 + profondeur / 3 (en 3 + profondeur / 4, mesure en arene :
// +52 Elo contre une reduction fixe de 2 a partir de la profondeur 4).
int NULL_MOVE_MIN_DEPTH = 2;
int NULL_MOVE_BASE_REDUCTION = 3;
int NULL_MOVE_DEPTH_DIVISOR = 3;
// Un demi-coup de reduction en plus par tranche de NULL_MOVE_EVAL_DIVISOR
// centipions d'avance sur beta, 3 au plus (0 : desactive). Seul : +20 Elo
// [+6 ; +34] contre la v31 (883 parties en 10+0.1).
int NULL_MOVE_EVAL_DIVISOR = 185;
constexpr int NULL_MOVE_EVAL_MAX = 3;
// TT_EVAL = 1 : pour la reverse futility et le null move, le score de la table
// remplace l'eval statique quand sa borne la contredit (0 : desactive). Pas
// d'effet net sur les noeuds a profondeur fixe : non essaye en arene.
int TT_EVAL = 0;
// TT_KEEP_MOVE = 1 : quand aucun coup n'atteint alpha, la table garde le coup
// qu'elle avait deja : le « meilleur » des coups refutes ne vaut rien. Seul :
// +21 Elo [+6 ; +36] contre la v31 (870 parties en 10+0.1).
int TT_KEEP_MOVE = 1;
// Reverse futility jusqu'a la profondeur 6, marge de 80 par demi-coup (+135 Elo).
int RFP_MAX_DEPTH = 6;
int RFP_MARGIN = 67;
// Centipions de marge en moins quand l'eval du camp au trait monte depuis son
// coup precedent (0 : desactive). A 71 : -11 Elo [-26 ; +4], ecarte.
int RFP_IMPROVING = 0;
// Futility des coups calmes jusqu'a la profondeur 3, marge 80 + 100 par
// demi-coup (+63 Elo). Ensemble, les trois : +199 Elo (VERSIONS.md).
int FUTILITY_MAX_DEPTH = 5;
int FUTILITY_BASE = 61;
int FUTILITY_MARGIN = 96;
// Prises perdantes (echange statique, see_ge). Jusqu'a SEE_MAX_DEPTH, hors PV,
// une prise sans echec qui perd plus de SEE_MARGIN par demi-coup n'est pas
// cherchee (profondeur 0 : desactive). En quiescence, QS_SEE = 1 ignore toute
// prise dont l'echange perd du materiel.
int SEE_MAX_DEPTH = 5;
int SEE_MARGIN = 107;
int QS_SEE = 1;
// Coups calmes perdants : meme regle que pour les prises, jusqu'a
// QUIET_SEE_MAX_DEPTH (0 : desactive), au-dela de QUIET_SEE_MARGIN centipions
// perdus par demi-coup. Seul, a 6 et 50 : +4 Elo [-5 ; +12] contre la v40 (2000
// parties, sans verdict) ; retenu avec le reglage SPSA du 23/12.
int QUIET_SEE_MAX_DEPTH = 6;
int QUIET_SEE_MARGIN = 51;
// SEE_ORDER = 1 : dans la recherche principale, une prise dont l'echange perd
// plus de SEE_ORDER_MARGIN passe apres les coups calmes au lieu d'etre essayee
// avant les killers (0 : desactive, toutes les prises d'abord).
// Contre la v36 : +8 Elo [-4 ; +19] (1261 parties, match arrete sans verdict).
int SEE_ORDER = 1;
int SEE_ORDER_MARGIN = 44;
// Historique de continuation : nombre de coups precedents pris en compte
// (0 : desactive ; 1 : coup adverse ; 2 : et notre coup d'avant). Il compte
// aussi dans l'historique que lisent la LMR et l'elagage par l'historique.
// Avec LMR_LOG = 1 et LMP_DEPTH = 4 : +13 Elo [+3 ; +24] contre la v46 (1081
// parties en 10+0.1, SPRT). Seul, pour le tri des coups : -3 Elo [-25 ; +18].
// CONT_HIST_KEEP_PCT : part gardee d'une recherche a l'autre (0 : efface).
int CONT_HIST_PLIES = 2;
int CONT_HIST_KEEP_PCT = 100;
// Historique de correction de l'eval statique (0 : desactive). La somme des
// entrees est divisee par CORRECTION_DIVISOR pour donner des centipions.
// Seul : +31 Elo [+9 ; +53].
int CORRECTION_HIST = 1;
int CORRECTION_DIVISOR = 19;
// Extensions singulieres : le coup de la table est prolonge si tous les autres
// restent sous son score moins SINGULAR_MARGIN par demi-coup (profondeur
// minimale 0 : desactive). Seules : +36 Elo [+14 ; +58].
int SINGULAR_MIN_DEPTH = 6;
int SINGULAR_MARGIN = 1;
int SINGULAR_DOUBLE_MARGIN = 19;
int LMR_MIN_MOVE = 4;
int LMR_DEEP_MOVE = 9;
// Historique dans la LMR : la reduction baisse d'un demi-coup par tranche de
// LMR_HIST_DIVISOR d'historique favorable, monte d'autant s'il est mauvais
// (0 : desactive). A 8192 : -7 Elo [-20 ; +6], ecarte.
int LMR_HIST_DIVISOR = 0;
constexpr int LMR_MAX_REDUCTION = 4;
// LMR logarithmique (LMR_LOG = 1, a la place des seuils ci-dessus), en centiemes
// de demi-coup : LMR_LOG_BASE + 100 ln(profondeur) ln(rang) / (LMR_LOG_DIVISOR / 100).
// Corrections : moins en PV, pour un killer et pour un bon historique
// (LMR_LOG_HIST a l'historique maximal), plus si l'eval statique ne s'ameliore
// pas depuis le coup precedent du meme camp, et plus aux noeuds ou l'on attend
// une coupure (LMR_LOG_CUT). Valeurs du SPSA du 22/12/2026, sauf LMR_LOG_HIST, divise
// par deux car l'historique peut comprendre la continuation. Seule, sans elle : -4 Elo
// [-16 ; +7] contre la v39 ; avec elle et la LMP, voir CONT_HIST_PLIES.
int LMR_LOG = 1;
int LMR_LOG_MIN_MOVE = 3;
int LMR_LOG_BASE = 39;
int LMR_LOG_DIVISOR = 241;
int LMR_LOG_PV = 90;
int LMR_LOG_KILLER = 121;
int LMR_LOG_HIST = 100;
int LMR_LOG_NOT_IMPROVING = 55;
int LMR_LOG_CUT = 86;
// ROOT_LMR = 1 : la LMR s'applique aussi aux coups calmes tardifs de la racine
// (0 : tous les coups de la racine a pleine profondeur). A 1 : +16 Elo [+4 ; +28]
// contre la v38 (1105 parties en 10+0.1, SPRT).
int ROOT_LMR = 1;
// QS_EVASIONS = 1 : en quiescence, un camp en echec essaie toutes ses parades au
// lieu de pouvoir « ne rien faire », et un mat y est reconnu (0 : desactive).
// Contre la v38 : -9 Elo [-30 ; +11] (447 parties, match arrete sans verdict).
int QS_EVASIONS = 0;
// Memoire entre deux coups d'une meme partie. TT_PERSIST = 1 : la table de
// transposition reste valable d'une recherche a l'autre, et une position peut
// occuper deux cases voisines, la moins utile des deux etant remplacee.
// HISTORY_KEEP_PCT : part de l'historique des coups calmes gardee (0 : efface).
// Ensemble, avec TT_KNOWN_MARGIN : +50 Elo [+24 ; +76] contre la v36 (260
// parties en 10+0.1, SPRT). A 0 tous les deux, recherche de la v36.
int TT_PERSIST = 1;
int HISTORY_KEEP_PCT = 50;
// Avec TT_PERSIST, les premieres profondeurs sortent de la table et redonnent
// le coup deja prevu : ce n'est pas un signe que la position est simple. Une
// profondeur ne compte comme stable qu'a partir de celle du coup precedent
// moins TT_KNOWN_MARGIN.
int TT_KNOWN_MARGIN = 5;
// Une recherche plus ancienne d'une generation vaut TT_AGE_PENALTY demi-coups de moins.
constexpr int TT_AGE_PENALTY = 4;
// Fenetres d'aspiration : a partir de ASPIRATION_MIN_DEPTH, la racine est
// cherchee dans [score precedent - delta ; + delta], fenetre doublee a chaque
// echec (delta 0 : desactive, fenetre infinie). Seules : +31 Elo [+12 ; +51].
int ASPIRATION_DELTA = 26;
int ASPIRATION_MIN_DEPTH = 5;
// Reduction iterative interne (IIR) : sans coup de la table, la position n'a
// sans doute pas ete cherchee, on la cherche un demi-coup moins profond a
// partir de IIR_MIN_DEPTH (0 : desactive). Seule : +38 Elo [+17 ; +60].
int IIR_MIN_DEPTH = 3;
// Elagage par l'historique : pres des feuilles, hors PV, un coup calme dont
// l'historique est sous -HIST_PRUNE_MARGIN par demi-coup n'est pas cherche
// (profondeur 0 : desactive). A 3 : -27 Elo [-49 ; -5], ecarte.
int HIST_PRUNE_DEPTH = 0;
int HIST_PRUNE_MARGIN = 2000;
// Elagage des coups tardifs (LMP) : pres des feuilles, hors PV, les coups calmes
// sans echec sont ignores une fois LMP_BASE + LMP_FACTOR / 100 * profondeur^2
// coups calmes cherches sans coupure (profondeur 0 : desactive). Le quota est
// reduit a LMP_NOT_IMPROVING_PCT % quand l'eval statique ne s'ameliore pas.
// Sans la continuation, a 4 avec un quota de 3 + d^2 : -23 Elo [-45 ; 0]. Avec, voir
// CONT_HIST_PLIES.
int LMP_DEPTH = 4;
int LMP_BASE = 4;
int LMP_FACTOR = 150;
int LMP_NOT_IMPROVING_PCT = 60;

constexpr int TT_MOVE_SCORE = 1000000;
constexpr int CAPTURE_SCORE = 100000;
constexpr int PROMOTION_SCORE = 90000;
constexpr int KILLER_SCORES[2] = {80000, 79000};
// Historique des coups calmes, borne par HISTORY_MAX (sous les killers) :
// la mise a jour « gravity » freine d'autant plus que la valeur s'approche de
// la borne, donc un coup qui se met a echouer redescend vite.
constexpr int HISTORY_MAX = 16384;
constexpr int HISTORY_BONUS_MAX = 1200;
constexpr int MAX_QUIETS_TRACKED = 64;
int DELTA_MARGIN = 265;
constexpr int CORRECTION_LIMIT = 1024;

// Valeurs simplifiees pour le tri MVV-LVA, indexees par type de piece.
constexpr int MVV_LVA[6] = {1, 3, 3, 5, 9, 20};

// Gestion du temps.
constexpr double INCREMENT_SHARE = 0.8;
// Nombre de coups a venir entre lesquels partager la pendule : grand en debut
// de partie, il decroit lineairement jusqu'au coup MOVES_TO_GO_LATE_MOVE. Un
// diviseur fixe (30) faisait fondre la pendule entre les coups 10 et 30 : le
// bot jouait ensuite la fin de partie sur l'increment.
// Reglables en options UCI (TIME_MTG_OPENING, TIME_MTG_LATE) pour l'arene.
int TIME_MTG_OPENING = 45;
int TIME_MTG_LATE = 25;
constexpr int MOVES_TO_GO_LATE_MOVE = 40;
constexpr double HARD_LIMIT_FACTOR = 4.0;
constexpr double NEXT_DEPTH_COST = 3.0;
// Part du budget (prolonge) au-dela de laquelle on ne lance plus de nouvelle
// profondeur : elle couterait 2 a 3 fois la precedente et le depasserait.
// En pourcentage, reglable en option UCI. A 50 %, une recherche ne prenait sur
// Lichess que 49 % de sa limite souple en mediane ; 70 % : +20 Elo [+5 ; +36]
// (629 parties en 30+0.3).
int TIME_NEW_DEPTH_PCT = 70;
// Quand on reflechit sur le temps adverse (en pourcentage, options UCI).
// TIME_PONDER_CREDIT_PCT : part du temps deja reflechi avant le ponderhit que
// compte la limite souple (100 : tout ; sur Lichess, un coup devine ne prenait
// alors que 40 % de son budget sur la pendule).
// TIME_PONDER_BONUS_PCT : budget en plus, paye par les coups devines (0 : aucun).
// A 50 et 25 contre la v39, ponder des deux cotes en 60+0.6 : +5 Elo [-5 ; +16]
// (1000 parties, sans verdict), pendule finale mediane 11 s au lieu de 30.
int TIME_PONDER_CREDIT_PCT = 50;
int TIME_PONDER_BONUS_PCT = 25;
constexpr double BEST_MOVE_CHANGE_WEIGHT = 0.5;
constexpr int SCORE_DROP_MARGIN = 25;
constexpr double SCORE_DROP_SCALE = 100;
constexpr double MAX_EXTENSION = 2.5;
// Meilleur coup inchange depuis plusieurs profondeurs : le coup est sans doute
// evident (reprise forcee...), on raccourcit la limite souple de
// STABLE_STEP par profondeur stable au-dela de STABLE_FREE_DEPTHS, sans
// descendre sous MIN_STABLE_FACTOR. Le temps gagne reste a la pendule et
// profite aux coups difficiles.
constexpr int STABLE_FREE_DEPTHS = 2;
constexpr double STABLE_STEP = 0.1;
constexpr double MIN_STABLE_FACTOR = 0.5;
constexpr double MIN_MOVE_MS = 50;

constexpr int KILLER_SLOTS = 2 * MAX_PLY + 8;

// LOG_TABLE.v[n] = 100 ln(n), pour la LMR logarithmique.
struct LogTable {
    int v[64];
    LogTable() {
        v[0] = 0;
        for (int n = 1; n < 64; ++n) v[n] = int(100 * std::log(double(n)) + 0.5);
    }
};
const LogTable LOG_TABLE;

// Reduction de la LMR logarithmique, en demi-coups, avant plafonnement.
// `index` : rang du coup (0 : le premier).
int log_reduction(int depth, int index, bool pv, bool killer, bool improving, bool cut_node, int history) {
    if (index < LMR_LOG_MIN_MOVE) return 0;
    int r = LMR_LOG_BASE + LOG_TABLE.v[std::min(depth, 63)] * LOG_TABLE.v[std::min(index + 1, 63)] / LMR_LOG_DIVISOR;
    if (pv) r -= LMR_LOG_PV;
    if (killer) r -= LMR_LOG_KILLER;
    if (!improving) r += LMR_LOG_NOT_IMPROVING;
    if (cut_node) r += LMR_LOG_CUT;
    r -= history * LMR_LOG_HIST / HISTORY_MAX;
    return std::max(r, 0) / 100;
}

// Valeurs pour l'echange statique (le roi ne peut pas etre pris).
constexpr int SEE_VALUE[6] = {100, 320, 330, 500, 900, 20000};

Bitboard diagonal_sliders(const Position& pos) {
    return pos.pieces(WHITE, BISHOP) | pos.pieces(BLACK, BISHOP) | pos.pieces(WHITE, QUEEN) | pos.pieces(BLACK, QUEEN);
}

Bitboard straight_sliders(const Position& pos) {
    return pos.pieces(WHITE, ROOK) | pos.pieces(BLACK, ROOK) | pos.pieces(WHITE, QUEEN) | pos.pieces(BLACK, QUEEN);
}

Bitboard attackers_to(const Position& pos, int sq, Bitboard occ) {
    return (PAWN_ATTACKS[BLACK][sq] & pos.pieces(WHITE, PAWN)) | (PAWN_ATTACKS[WHITE][sq] & pos.pieces(BLACK, PAWN)) |
           (KNIGHT_ATTACKS[sq] & (pos.pieces(WHITE, KNIGHT) | pos.pieces(BLACK, KNIGHT))) |
           (KING_ATTACKS[sq] & (pos.pieces(WHITE, KING) | pos.pieces(BLACK, KING))) |
           (bishop_attacks(sq, occ) & diagonal_sliders(pos)) | (rook_attacks(sq, occ) & straight_sliders(pos));
}

// Vrai si l'echange de pieces lance par `m` sur sa case d'arrivee rapporte au
// moins `threshold` au camp qui joue `m`, chaque camp reprenant avec sa piece
// la moins chere et pouvant s'arreter quand il veut (clouages ignores).
bool see_ge(const Position& pos, Move m, int threshold) {
    // Prise en passant, promotion, roque : rares, on suppose l'echange neutre.
    if (move_flag(m) == EN_PASSANT || is_promotion(m) || is_castling(m)) return threshold <= 0;
    const int from = move_from(m), to = move_to(m);
    const int captured = pos.piece_on(to);
    int swap = (captured == NO_PIECE ? 0 : SEE_VALUE[type_of(captured)]) - threshold;
    if (swap < 0) return false;
    swap = SEE_VALUE[type_of(pos.piece_on(from))] - swap;
    if (swap <= 0) return true;

    Bitboard occ = pos.occupied() ^ square_bb(from) ^ square_bb(to);
    Bitboard attackers = attackers_to(pos, to, occ);
    const Bitboard diagonal = diagonal_sliders(pos), straight = straight_sliders(pos);
    Color side = color_of(pos.piece_on(from));
    int result = 1;
    while (true) {
        side = ~side;
        attackers &= occ;
        const Bitboard mine = attackers & pos.pieces(side);
        if (!mine) break;
        result ^= 1;
        int pt = PAWN;
        while (!(mine & pos.pieces(side, PieceType(pt)))) ++pt;
        // Le roi ne reprend que si l'adversaire n'a plus rien sur la case.
        if (pt == KING) return ((attackers & pos.pieces(~side)) ? result ^ 1 : result) != 0;
        swap = SEE_VALUE[pt] - swap;
        if (swap < result) break;
        occ ^= square_bb(lsb(mine & pos.pieces(side, PieceType(pt))));
        if (pt == PAWN || pt == BISHOP || pt == QUEEN) attackers |= bishop_attacks(to, occ) & diagonal;
        if (pt == ROOK || pt == QUEEN) attackers |= rook_attacks(to, occ) & straight;
    }
    return result != 0;
}

// Facteur applique a la limite souple : au-dessus de 1 quand la recherche est
// instable (le meilleur coup change, ou le score chute), en dessous quand le
// meilleur coup n'a pas bouge depuis `stable_depths` profondeurs.
double extension_factor(double best_move_changes, int stable_depths, int previous_score, int score) {
    double instability = 1 + BEST_MOVE_CHANGE_WEIGHT * best_move_changes;
    double drop = double(previous_score - score - SCORE_DROP_MARGIN);
    double falling = 1 + std::max(drop, 0.0) / SCORE_DROP_SCALE;
    double stability = std::max(1 - STABLE_STEP * std::max(stable_depths - STABLE_FREE_DEPTHS, 0), MIN_STABLE_FACTOR);
    return std::min(instability * falling, MAX_EXTENSION) * stability;
}

// Coups restants estimes au coup `fullmove` de la partie.
double moves_to_go(int fullmove) {
    double progress = std::min(std::max(fullmove - 1, 0), MOVES_TO_GO_LATE_MOVE - 1) / double(MOVES_TO_GO_LATE_MOVE - 1);
    return TIME_MTG_OPENING + double(TIME_MTG_LATE - TIME_MTG_OPENING) * progress;
}

// Un score de mat est stocke relativement au noeud ou il a ete trouve, pour
// se relire correctement a une autre profondeur.
int to_tt_score(int score, int ply) {
    if (score > MATE_THRESHOLD) return score + ply;
    if (score < -MATE_THRESHOLD) return score - ply;
    return score;
}

int from_tt_score(int score, int ply) {
    if (score > MATE_THRESHOLD) return score - ply;
    if (score < -MATE_THRESHOLD) return score + ply;
    return score;
}

// Horloge monotone en microsecondes. Sous Windows, steady_clock peut n'avancer
// que toutes les 15,6 ms avec MinGW : on lit directement le compteur haute
// precision du systeme.
std::int64_t now_ticks() {
#if defined(_WIN32)
    static const std::int64_t frequency = [] {
        LARGE_INTEGER f;
        QueryPerformanceFrequency(&f);
        return std::int64_t(f.QuadPart);
    }();
    LARGE_INTEGER counter;
    QueryPerformanceCounter(&counter);
    return std::int64_t(counter.QuadPart / frequency * 1000000 + counter.QuadPart % frequency * 1000000 / frequency);
#else
    return std::chrono::duration_cast<std::chrono::microseconds>(
               std::chrono::steady_clock::now().time_since_epoch())
        .count();
#endif
}

// Trie `list` par score decroissant ; a score egal, l'ordre d'origine est
// garde (comme le tri stable de Python).
void sort_moves(MoveList& list, const int* scores) {
    int order[256];
    for (int i = 0; i < list.size; ++i) order[i] = i;
    std::stable_sort(order, order + list.size, [scores](int a, int b) { return scores[a] > scores[b]; });
    Move sorted[256];
    for (int i = 0; i < list.size; ++i) sorted[i] = list.moves[order[i]];
    std::copy(sorted, sorted + list.size, list.moves);
}

// Prochain coup a chercher : le meilleur score restant et, a egalite, le
// premier genere, soit l'ordre exact de `sort_moves`. La plupart des noeuds
// coupent des les premiers coups : trier toute la liste y serait du temps perdu
// (+10 % de n/s). Le score du coup choisi est ecrase pour ne plus le reprendre.
//
// Score et rang tiennent dans un seul entier (score * 256 + 255 - rang) : le
// maximum se calcule sans branchement, et le compilateur le vectorise. Les
// scores restent sous 2^22 en valeur absolue, une liste a au plus 256 coups.
constexpr int USED_SCORE = -4000000;  // coup deja pris : sous tout autre score
int best_index(const MoveList& list, const int* scores) {
    int best = std::numeric_limits<int>::min();
    const int n = list.size;
    for (int i = 0; i < n; ++i) best = std::max(best, scores[i] * 256 + (255 - i));
    return 255 - (best & 255);
}

Move pick_move(const MoveList& list, int* scores) {
    const int best = best_index(list, scores);
    scores[best] = USED_SCORE;
    return list.moves[best];
}

}  // namespace

SearchLimits plan_time(double time_budget_ms, double ms_left, double increment_ms, double movetime_ms, int fullmove,
                       bool uses_ponder) {
    double soft = time_budget_ms, hard = time_budget_ms;
    if (movetime_ms >= 0) {
        soft = hard = std::min(time_budget_ms, movetime_ms);
    } else if (ms_left >= 0) {
        // Une part du temps restant (selon l'avancement de la partie), plus
        // l'essentiel de l'increment ; jamais plus de la moitie du temps restant.
        double spend = ms_left / moves_to_go(fullmove) + INCREMENT_SHARE * increment_ms;
        if (uses_ponder) spend *= 1 + TIME_PONDER_BONUS_PCT / 100.0;
        hard = std::min(hard, std::max(std::min(spend * HARD_LIMIT_FACTOR, ms_left / 2), MIN_MOVE_MS));
        soft = std::min(std::max(spend, MIN_MOVE_MS), hard);
    }
    SearchLimits limits;
    limits.soft_ms = soft;
    limits.hard_ms = hard;
    return limits;
}

Searcher::Searcher(int tt_megabytes) {
    std::size_t entries = 1;
    std::size_t budget = std::size_t(std::max(tt_megabytes, 1)) * 1024 * 1024 / sizeof(TTEntry);
    while (entries * 2 <= budget) entries *= 2;
    // Avec des pages de 4 Ko, presque chaque sondage d'une grande table rate
    // aussi le TLB. Sous Linux, la table est alignee sur 2 Mo et marquee pour
    // les grandes pages avant d'etre touchee (la VM du bot est en THP
    // « madvise » : sans cette demande, aucune). Remise a zero = entrees vides.
    constexpr std::size_t HUGE_PAGE = 2 * 1024 * 1024;
    const std::size_t bytes = (entries * sizeof(TTEntry) + HUGE_PAGE - 1) / HUGE_PAGE * HUGE_PAGE;
    void* memory = nullptr;
#if defined(__linux__)
    if (posix_memalign(&memory, HUGE_PAGE, bytes) != 0) memory = nullptr;
    if (memory) madvise(memory, bytes, MADV_HUGEPAGE);
#else
    memory = std::malloc(bytes);
#endif
    if (!memory) throw std::bad_alloc();
    std::memset(memory, 0, bytes);
    tt_storage_.reset(static_cast<TTEntry*>(memory));
    tt_ = tt_storage_.get();
    tt_mask_ = entries - 1;
    rng_state_ = std::uint64_t(now_ticks()) | 1;
    init_heuristics();
}

Searcher::Searcher(Searcher& main, int index) : tt_(main.tt_), tt_mask_(main.tt_mask_) {
    // Graines distinctes : l'ordre des coups a la racine differe d'un thread
    // a l'autre, ce qui disperse les recherches.
    rng_state_ = (std::uint64_t(now_ticks()) ^ (0x9E3779B97F4A7C15ULL * std::uint64_t(index + 1))) | 1;
    init_heuristics();
}

Searcher::~Searcher() { stop_helpers(); }

void Searcher::init_heuristics() {
    continuation_.resize(std::size_t(PIECE_SQUARES) * PIECE_SQUARES);
    correction_.resize(std::size_t(CORRECTION_TABLES) * 2 * CORRECTION_SIZE);
    eval_cache_.resize(EVAL_CACHE_SIZE);
    std::memset(history_, 0, sizeof(history_));
}

void Searcher::new_game() {
    std::fill(correction_.begin(), correction_.end(), std::int16_t(0));
    std::fill(eval_cache_.begin(), eval_cache_.end(), std::uint64_t(0));
    std::memset(history_, 0, sizeof(history_));
    std::fill(continuation_.begin(), continuation_.end(), std::int16_t(0));
    oldest_generation_ = generation_ + 1;
    previous_depth_ = 0;
    for (auto& helper : helpers_) helper->new_game();
}

void Searcher::set_threads(int count) {
    stop_helpers();
    helper_threads_.clear();
    helpers_.clear();
    for (int i = 1; i < count; ++i) {
        helpers_.emplace_back(new Searcher(*this, i));
        helper_threads_.emplace_back(new Thread());
    }
}

void Searcher::start_helpers(const Position& root) {
    SearchLimits limits;  // ni temps ni noeuds : arretes par le thread principal
    limits.max_depth = limits_.max_depth;
    limits.use_quiescence = limits_.use_quiescence;
    for (std::size_t i = 0; i < helpers_.size(); ++i) {
        Searcher* helper = helpers_[i].get();
        helper->clear_stop();
        helper->generation_ = generation_;
        helper->oldest_generation_ = oldest_generation_;
        helper->prepare(root, limits);
        const int index = int(i) + 1;
        helper_threads_[i]->start([helper, index]() { helper->helper_search(index); });
    }
}

void Searcher::stop_helpers() {
    for (auto& helper : helpers_) helper->stop();
    for (auto& thread : helper_threads_) thread->join();
}

void Searcher::helper_search(int index) {
    ponder_search_ = false;
    hard_deadline_ms_ = soft_deadline_ms_ = std::numeric_limits<double>::infinity();
    Move best_move = NO_MOVE;
    int best_score = 0;
    // Un thread sur deux part d'une profondeur de plus : les threads ne
    // cherchent pas tous la meme profondeur en meme temps.
    for (int depth = 1 + index % 2; depth <= limits_.max_depth; ++depth) {
        Move move = NO_MOVE;
        int score = 0;
        try {
            search_depth(depth, best_move, best_score, move, score);
        } catch (const TimeUp&) {
            return;
        }
        best_move = move;
        best_score = score;
        if (std::abs(score) > MATE_THRESHOLD) return;
    }
}

std::uint64_t Searcher::next_random() {
    rng_state_ ^= rng_state_ >> 12;
    rng_state_ ^= rng_state_ << 25;
    rng_state_ ^= rng_state_ >> 27;
    return rng_state_ * 2685821657736338717ULL;
}

double Searcher::elapsed_ms() const { return (now_ticks() - start_ticks_) / 1000.0; }

// Limite dure : depuis le debut de la recherche, ou depuis le ponderhit pour
// une recherche lancee en reflexion (le temps d'avant ne coutait rien).
double Searcher::hard_deadline() const {
    return ponder_search_ ? ponderhit_ms_ + hard_deadline_ms_ : hard_deadline_ms_;
}

// Temps ecoule vu par la limite souple : la reflexion d'avant le ponderhit n'y
// compte que pour TIME_PONDER_CREDIT_PCT.
double Searcher::counted_ms() const {
    const double pondered = ponder_search_ && ponderhit_ms_ > 0 ? ponderhit_ms_ : 0;
    return elapsed_ms() - pondered * (1 - TIME_PONDER_CREDIT_PCT / 100.0);
}

// Prend acte d'un ponderhit. Si le temps deja compte depasse la
// limite souple, le coup est pret : on arrete tout de suite.
void Searcher::poll_ponderhit() {
    if (!ponder_search_ || ponderhit_ms_ >= 0 || pondering_) return;
    ponderhit_ms_ = elapsed_ms();
    if (ponderhit_ms_ * (TIME_PONDER_CREDIT_PCT / 100.0) >= soft_deadline_ms_) ponder_stop_ = true;
}

void Searcher::check_time() {
    if (limits_.hard_nodes && nodes_ >= limits_.hard_nodes) throw TimeUp();
    // Lire l'horloge a chaque noeud couterait cher : on echantillonne.
    if (nodes_ & 1023) return;
    if (stop_requested_) throw TimeUp();
    poll_ponderhit();
    if (ponder_stop_) throw TimeUp();
    if (ponder_search_ && ponderhit_ms_ < 0) return;  // encore en reflexion : pas de pendule
    if (elapsed_ms() >= hard_deadline()) throw TimeUp();
}

std::uint64_t Searcher::TTEntry::load(TTData& out) const {
    const std::uint64_t l = low.load(std::memory_order_relaxed), h = high.load(std::memory_order_relaxed);
    out.generation = std::uint32_t(l >> 32);
    out.score = std::int32_t(std::uint32_t(l));
    out.depth = std::int16_t(std::uint16_t(h));
    out.flag = std::uint8_t(h >> 16);
    out.move = Move(h >> 32);
    out.eval = std::int16_t(std::uint16_t(h >> 48));
    return check.load(std::memory_order_relaxed) ^ l ^ h;
}

void Searcher::TTEntry::save(std::uint64_t key, const TTData& data) {
    const std::uint64_t l = (std::uint64_t(data.generation) << 32) | std::uint32_t(data.score);
    const std::uint64_t h = std::uint64_t(std::uint16_t(data.depth)) | (std::uint64_t(data.flag) << 16) |
                            (std::uint64_t(data.move) << 32) |
                            (std::uint64_t(std::uint16_t(data.eval)) << 48);
    low.store(l, std::memory_order_relaxed);
    high.store(h, std::memory_order_relaxed);
    check.store(key ^ l ^ h, std::memory_order_relaxed);
}

bool Searcher::probe(std::uint64_t key, TTData& out) const {
    if (tt_[key & tt_mask_].load(out) == key && out.generation >= oldest_generation_) return true;
    return TT_PERSIST && tt_[(key & tt_mask_) ^ 1].load(out) == key && out.generation >= oldest_generation_;
}

void Searcher::store(std::uint64_t key, int score, int depth, std::uint8_t flag, Move move, int raw_eval) {
    TTEntry* slot = &tt_[key & tt_mask_];
    TTData old, old_other;
    if (TT_PERSIST && slot->load(old) != key) {
        // Deux cases possibles : celle de cette position, sinon la moins utile.
        // Le nouveau resultat est toujours garde, l'entree la plus profonde aussi.
        TTEntry* other = &tt_[(key & tt_mask_) ^ 1];
        const auto worth = [this](const TTData& e) {
            if (e.generation < oldest_generation_) return -1000000;
            return e.depth - TT_AGE_PENALTY * int(std::min(generation_ - e.generation, 1000u));
        };
        if (other->load(old_other) == key || worth(old_other) < worth(old)) slot = other;
    }
    const int eval = std::abs(raw_eval) < -NO_EVAL ? raw_eval : NO_EVAL;
    slot->save(key, TTData{generation_, score, std::int16_t(depth), flag, move, std::int16_t(eval)});
}

bool Searcher::is_draw(int ply) const {
    if (pos_.is_insufficient_material()) return true;
    if (pos_.halfmove_clock() >= 100) return true;
    // Il faut au moins 4 demi-coups reversibles pour repeter une position.
    return pos_.halfmove_clock() >= 4 && pos_.is_repetition(ply);
}

int Searcher::capture_score(Move m) const {
    PieceType victim = move_flag(m) == EN_PASSANT ? PAWN : type_of(pos_.piece_on(move_to(m)));
    PieceType attacker = type_of(pos_.piece_on(move_from(m)));
    return 10 * MVV_LVA[victim] - MVV_LVA[attacker];
}

int Searcher::move_score(Move m, Move tt_move, int ply) const {
    if (tt_move != NO_MOVE && m == tt_move) return TT_MOVE_SCORE;
    if (is_capture(m)) return CAPTURE_SCORE + capture_score(m);
    if (is_promotion(m)) return PROMOTION_SCORE + MVV_LVA[promotion_type(m)];
    if (m == killers_[ply][0]) return KILLER_SCORES[0];
    if (m == killers_[ply][1]) return KILLER_SCORES[1];
    return quiet_history(m, ply);
}

Move Searcher::next_move(MovePicker& p) const {
    // Note les coups de la liste ; le coup de la table, deja joue, en sort.
    const auto score_list = [&] {
        int kept = 0;
        for (int i = 0; i < p.moves.size; ++i) {
            const Move m = p.moves.moves[i];
            if (m == p.tt_move) continue;
            p.moves.moves[kept] = m;
            p.scores[kept++] = move_score(m, NO_MOVE, p.ply);
        }
        p.left = p.moves.size = kept;
    };
    switch (p.stage) {
    case MovePicker::TT_MOVE:
        p.stage = MovePicker::GENERATE_CAPTURES;
        if (p.tt_move != NO_MOVE && is_pseudo_legal(pos_, p.tt_move)) return p.tt_move;
        // fallthrough
    case MovePicker::GENERATE_CAPTURES:
        generate_captures(pos_, p.moves);
        score_list();
        p.stage = MovePicker::CAPTURES;
        // fallthrough
    case MovePicker::CAPTURES:
        // L'echange n'est calcule que pour une prise sur le point d'etre essayee :
        // un noeud qui coupe avant ne paie rien. Perdante, elle attend la fin.
        while (p.left > 0) {
            --p.left;
            const Move m = pick_move(p.moves, p.scores);
            if (!SEE_ORDER || see_ge(pos_, m, -SEE_ORDER_MARGIN)) return m;
            p.losing.add(m);
        }
        p.stage = MovePicker::GENERATE_QUIETS;
        // fallthrough
    case MovePicker::GENERATE_QUIETS:
        generate_quiets(pos_, p.moves);
        score_list();
        p.stage = MovePicker::QUIETS;
        // fallthrough
    case MovePicker::QUIETS:
        if (p.left > 0) {
            --p.left;
            return pick_move(p.moves, p.scores);
        }
        p.stage = MovePicker::LOSING_CAPTURES;
        // fallthrough
    default:
        return p.next_losing < p.losing.size ? p.losing.moves[p.next_losing++] : NO_MOVE;
    }
}

int Searcher::quiet_history(Move m, int ply) const {
    int score = history_[pos_.side_to_move()][move_from(m)][move_to(m)];
    for (int back = 1; back <= CONT_HIST_PLIES; ++back) {
        const int previous = previous_move(ply, back);
        if (previous >= 0) score += continuation_[previous * PIECE_SQUARES + moved_index(m)];
    }
    return score;
}

void Searcher::update_history(Move m, int bonus, int ply) {
    int& h = history_[pos_.side_to_move()][move_from(m)][move_to(m)];
    h += bonus - h * std::abs(bonus) / HISTORY_MAX;
    for (int back = 1; back <= CONT_HIST_PLIES; ++back) {
        const int previous = previous_move(ply, back);
        if (previous < 0) continue;
        std::int16_t& c = continuation_[previous * PIECE_SQUARES + moved_index(m)];
        c = std::int16_t(c + bonus - c * std::abs(bonus) / HISTORY_MAX);
    }
}

// Cases de la table de correction pour la position courante : structure de
// pions, puis pieces blanches, puis pieces noires. Deux positions differentes
// peuvent partager une case : c'est rare et sans gravite.
void Searcher::correction_slots(int (&slots)[CORRECTION_TABLES]) const {
    static constexpr std::uint64_t MIX[5] = {0x9E3779B97F4A7C15ULL, 0xC2B2AE3D27D4EB4FULL, 0x165667B19E3779F9ULL,
                                             0xD6E8FEB86659FD93ULL, 0xA0761D6478BD642FULL};
    std::uint64_t keys[CORRECTION_TABLES];
    keys[0] = pos_.pieces(WHITE, PAWN) * MIX[0] + pos_.pieces(BLACK, PAWN) * MIX[1];
    for (int c = 0; c < 2; ++c) {
        keys[1 + c] = 0;
        for (int pt = KNIGHT; pt <= KING; ++pt)
            keys[1 + c] += pos_.pieces(Color(c), PieceType(pt)) * MIX[pt - KNIGHT];
    }
    for (int t = 0; t < CORRECTION_TABLES; ++t) {
        const std::uint64_t mixed = (keys[t] ^ (keys[t] >> 32)) * MIX[0];
        slots[t] = (t * 2 + pos_.side_to_move()) * CORRECTION_SIZE + int(mixed >> 50);
    }
}

int Searcher::cached_eval() {
    const std::uint64_t key = pos_.key();
    std::uint64_t& slot = eval_cache_[key & (EVAL_CACHE_SIZE - 1)];
    if ((slot ^ key) >> 16 == 0) return std::int16_t(std::uint16_t(slot));
    const int raw = evaluate(pos_);
    if (std::abs(raw) < -NO_EVAL) slot = (key & ~std::uint64_t(0xFFFF)) | std::uint16_t(raw);
    return raw;
}

int Searcher::corrected_eval(int& raw) {
    if (raw == NO_EVAL) raw = cached_eval();
    if (!CORRECTION_HIST) return raw;
    int slots[CORRECTION_TABLES];
    correction_slots(slots);
    int sum = 0;
    for (int slot : slots) sum += correction_[slot];
    return std::min(std::max(raw + sum / CORRECTION_DIVISOR, -MATE_THRESHOLD + 1), MATE_THRESHOLD - 1);
}

// `error` : score de la recherche moins eval statique (deja corrigee). Les
// tables se partagent ainsi l'erreur au lieu de la compter trois fois.
void Searcher::update_correction(int error, int depth) {
    const int capped = std::min(std::max(error, -1000), 1000);
    const int bonus = std::min(std::max(capped * depth / 8, -CORRECTION_LIMIT / 4), CORRECTION_LIMIT / 4);
    int slots[CORRECTION_TABLES];
    correction_slots(slots);
    for (int slot : slots) {
        std::int16_t& entry = correction_[slot];
        entry = std::int16_t(entry + bonus - entry * std::abs(bonus) / CORRECTION_LIMIT);
    }
}

void Searcher::record_killer(Move m, int ply) {
    if (killers_[ply][0] != m) {
        killers_[ply][1] = killers_[ply][0];
        killers_[ply][0] = m;
    }
}

void Searcher::prepare(const Position& root, const SearchLimits& limits) {
    limits_ = limits;
    pos_ = root;
    // Au cas ou le reseau aurait change depuis la construction de `root`.
    pos_.refresh_accumulator();
    nodes_ = 0;
    ponderhit_ms_ = -1;
    ponder_stop_ = false;
    for (auto& slot : killers_) slot[0] = slot[1] = NO_MOVE;
    for (auto& by_from : history_)
        for (auto& by_to : by_from)
            for (int& value : by_to) value = value * HISTORY_KEEP_PCT / 100;
    if (CONT_HIST_PLIES && CONT_HIST_KEEP_PCT < 100)
        for (std::int16_t& value : continuation_) value = std::int16_t(value * CONT_HIST_KEEP_PCT / 100);
}

SearchResult Searcher::search(const Position& root, const SearchLimits& limits,
                              const std::function<void(const SearchInfo&)>& on_iteration) {
    start_ticks_ = now_ticks();
    ponder_search_ = pondering_;
    ++generation_;  // 0 : entree jamais ecrite
    if (!TT_PERSIST) oldest_generation_ = generation_;  // toute la table redevient vide
    prepare(root, limits);

    SearchResult result;
    MoveList legal;
    generate_legal(pos_, legal);
    if (legal.size == 0) return result;
    if (legal.size == 1) {
        result.best = legal.moves[0];
        return result;
    }

    const double infinite = std::numeric_limits<double>::infinity();
    hard_deadline_ms_ = limits.hard_ms > 0 ? limits.hard_ms : infinite;
    double soft_deadline = limits.soft_ms > 0 ? std::min(limits.soft_ms, hard_deadline_ms_) : hard_deadline_ms_;
    soft_deadline_ms_ = soft_deadline;
    start_helpers(root);

    Move best_move = NO_MOVE;
    // Variante de la derniere profondeur terminee : son coup et le suivant.
    Move pv_move = NO_MOVE, ponder_move = NO_MOVE;
    double best_move_changes = 0;
    int stable_depths = 0;  // profondeurs consecutives sans changement du meilleur coup
    const int known_depth = TT_PERSIST ? previous_depth_ - TT_KNOWN_MARGIN : 0;
    for (int depth = 1; depth <= limits.max_depth; ++depth) {
        double iteration_started = elapsed_ms();
        partial_best_ = NO_MOVE;
        Move move = NO_MOVE;
        int score = 0;
        try {
            search_depth(depth, best_move, result.score, move, score);
        } catch (const TimeUp&) {
            // Iteration incomplete : les coups deja explores l'ont ete a cette
            // profondeur et le meilleur precedent passait en premier.
            if (partial_best_ != NO_MOVE) best_move = partial_best_;
            break;
        }

        Move previous_move = best_move;
        int previous_score = result.score;
        best_move = move;
        result.score = score;
        result.depth = depth;
        std::vector<Move> pv = principal_variation(move, depth);
        pv_move = move;
        ponder_move = pv.size() >= 2 ? pv[1] : NO_MOVE;
        if (on_iteration) {
            SearchInfo info{depth, score, nodes_, elapsed_ms(), pv};
            on_iteration(info);
        }

        // Mat trouve : creuser davantage ne changera rien.
        if (std::abs(score) > MATE_THRESHOLD) break;

        if (depth > 1) {
            best_move_changes = best_move_changes / 2 + (move != previous_move ? 1 : 0);
            stable_depths = move != previous_move ? 0 : depth > known_depth ? stable_depths + 1 : stable_depths;
            result.extension = extension_factor(best_move_changes, stable_depths, previous_score, score);
        }
        if (limits.soft_nodes && nodes_ >= limits.soft_nodes) break;
        poll_ponderhit();
        if (ponder_stop_) break;
        // En reflexion, la pendule ne court pas : on approfondit.
        if (ponder_search_ && ponderhit_ms_ < 0) continue;
        double now = elapsed_ms();
        double target = std::min(soft_deadline * result.extension, hard_deadline());
        double counted = counted_ms();
        if (counted >= target) break;
        // Avec une pendule, ne pas lancer une profondeur qui finirait loin
        // apres le budget (avec movetime, on garde tout le temps impose).
        if (soft_deadline < hard_deadline_ms_ && counted >= target * (TIME_NEW_DEPTH_PCT / 100.0)) break;
        // Une profondeur que la limite dure couperait presque surement
        // brulerait du temps pour rien (seulement avec deux limites distinctes).
        if (soft_deadline < hard_deadline_ms_ && now + (now - iteration_started) * NEXT_DEPTH_COST > hard_deadline())
            break;
    }

    result.best = best_move != NO_MOVE ? best_move : legal.moves[0];
    // Le coup de reflexion n'a de sens que dans la variante du coup joue : un
    // meilleur coup trouve en cours de profondeur interrompue n'en a pas de
    // sure (et apres l'interruption, pos_ n'est plus la racine).
    result.ponder = result.best == pv_move ? ponder_move : NO_MOVE;
    stop_helpers();
    result.nodes = nodes_;
    for (const auto& helper : helpers_) result.nodes += helper->nodes_;
    previous_depth_ = result.depth;
    result.elapsed_ms = elapsed_ms();
    if (ponder_search_) result.pondered_ms = ponderhit_ms_ >= 0 ? ponderhit_ms_ : result.elapsed_ms;
    return result;
}

void Searcher::search_depth(int depth, Move first, int previous_score, Move& best_move, int& best_score) {
    root_depth_ = depth;
    int delta = ASPIRATION_DELTA;
    const bool aspiration =
        delta > 0 && depth >= ASPIRATION_MIN_DEPTH && std::abs(previous_score) < MATE_THRESHOLD;
    int alpha = aspiration ? std::max(previous_score - delta, -INFINITE_SCORE) : -INFINITE_SCORE;
    int beta = aspiration ? std::min(previous_score + delta, INFINITE_SCORE) : INFINITE_SCORE;
    for (;;) {
        search_root(depth, first, alpha, beta, best_move, best_score);
        // Score hors de la fenetre : ce n'est qu'une borne, on
        // elargit du cote de l'echec et on recommence.
        if (best_score <= alpha && alpha > -INFINITE_SCORE) {
            alpha = std::max(best_score - delta, -INFINITE_SCORE);
        } else if (best_score >= beta && beta < INFINITE_SCORE) {
            beta = std::min(best_score + delta, INFINITE_SCORE);
            // Le coup qui depasse beta est meilleur que l'ancien : on
            // le cherche en premier a la recherche suivante.
            first = best_move;
        } else {
            break;
        }
        delta *= 2;
        if (delta > 1000) alpha = -INFINITE_SCORE, beta = INFINITE_SCORE;
    }
}

void Searcher::search_root(int depth, Move previous_best, int alpha, int beta, Move& best_move, int& best_score) {
    MoveList moves;
    generate_legal(pos_, moves);

    // Melange avant le tri stable : les coups juges equivalents gardent un
    // ordre aleatoire, sinon le bot rejouerait toujours la meme partie.
    for (int i = moves.size - 1; i > 0; --i) std::swap(moves.moves[i], moves.moves[next_random() % (i + 1)]);
    int scores[256];
    for (int i = 0; i < moves.size; ++i) scores[i] = move_score(moves.moves[i], previous_best, 0);
    sort_moves(moves, scores);

    const bool in_check = pos_.in_check();
    int raw_eval = NO_EVAL;
    static_evals_[0] = (LMR_LOG || RFP_IMPROVING || LMP_DEPTH) && !in_check ? corrected_eval(raw_eval) : -INFINITE_SCORE;

    best_move = NO_MOVE;
    best_score = -INFINITE_SCORE;
    for (int index = 0; index < moves.size; ++index) {
        Move m = moves.moves[index];
        moved_[0] = moved_index(m);
        const bool quiet = !is_capture(m) && !is_promotion(m);
        const int history = quiet ? quiet_history(m, 0) : 0;
        pos_.make_move(m);
        int score;
        if (index == 0) {
            score = -negamax(depth - 1, -beta, -alpha, 1);
        } else {
            // PVS : fenetre nulle d'abord, on ne paie la fenetre pleine que si
            // le coup bat le meilleur.
            int reduction = 0;
            if (ROOT_LMR && depth >= 3 && quiet && !in_check && !pos_.in_check()) {
                if (LMR_LOG) {
                    const bool killer = m == killers_[0][0] || m == killers_[0][1];
                    reduction = std::min(log_reduction(depth, index, true, killer, true, false, history), depth - 1);
                } else if (index >= LMR_MIN_MOVE) {
                    reduction = index < LMR_DEEP_MOVE ? 1 : 2;
                }
            }
            score = -negamax(depth - 1 - reduction, -alpha - 1, -alpha, 1, -1, NO_MOVE, true);
            if (reduction && score > alpha) score = -negamax(depth - 1, -alpha - 1, -alpha, 1, -1, NO_MOVE, true);
            if (score > alpha && score < beta) score = -negamax(depth - 1, -beta, -alpha, 1);
        }
        pos_.unmake_move(m);

        if (score > best_score) {
            best_score = score;
            best_move = m;
            // Sous une fenetre d'aspiration ratee par le bas, les scores ne
            // sont que des majorants : seul le premier coup sert de repli.
            if (index == 0 || score > alpha) partial_best_ = m;
            if (score > alpha) alpha = score;
            if (alpha >= beta) break;
        }
    }
}

int Searcher::negamax(int depth, int alpha, int beta, int ply, int known_check, Move excluded, bool cut_node) {
    ++nodes_;
    check_time();

    if (is_draw(ply)) return 0;
    if (ply >= KILLER_SLOTS - 1) return evaluate(pos_);

    // Noeud PV : fenetre ouverte, son score exact compte. Les elagages
    // risques sont reserves aux autres noeuds (fenetre nulle).
    const bool pv = beta - alpha > 1;
    const std::uint64_t key = pos_.key();
    Move tt_move = NO_MOVE;
    int tt_score = 0, tt_depth = -1;
    int raw_eval = NO_EVAL;
    bool tt_lower = false;  // le score de la table est exact ou un minorant
    bool tt_upper = false;  // le score de la table est exact ou un majorant
    TTData entry;
    if (probe(key, entry)) {
        tt_move = entry.move;
        tt_score = from_tt_score(entry.score, ply);
        tt_depth = entry.depth;
        raw_eval = entry.eval;
        tt_lower = entry.flag != UPPER;
        tt_upper = entry.flag != LOWER;
        // Le score de la table vaut pour tous les coups, pas sans `excluded`.
        // Un noeud PV ne se contente pas d'un score d'un coup precedent : les
        // repetitions possibles ont change depuis.
        if (entry.depth >= depth && excluded == NO_MOVE && !(pv && entry.generation != generation_)) {
            int score = from_tt_score(entry.score, ply);
            if (entry.flag == EXACT) return score;
            if (entry.flag == LOWER && score > alpha) alpha = score;
            else if (entry.flag == UPPER && score < beta) beta = score;
            if (alpha >= beta) return score;
        }
    }
    // Fige apres l'ajustement par la table : c'est cet alpha-la que le score
    // final devra depasser pour etre qualifie d'exact.
    const int alpha_origin = alpha;

    if (depth <= 0) {
        if (!limits_.use_quiescence) return evaluate(pos_);
        return quiescence(alpha, beta, ply, QS_EVASIONS && (known_check >= 0 ? known_check != 0 : pos_.in_check()),
                          raw_eval);
    }

    // IIR : pas de coup de la table, la position est neuve ; un demi-coup de
    // moins suffit a en trouver un pour la recherche suivante.
    if (IIR_MIN_DEPTH && depth >= IIR_MIN_DEPTH && tt_move == NO_MOVE && excluded == NO_MOVE) --depth;

    const bool in_check = known_check >= 0 ? known_check != 0 : pos_.in_check();
    const int static_eval = in_check ? -INFINITE_SCORE : corrected_eval(raw_eval);
    // Estimation pour la reverse futility et le null move : le score de la table
    // vient d'une recherche, il est plus fiable dans le sens que sa borne garantit.
    int eval = static_eval;
    // L'eval du camp au trait monte-t-elle depuis son coup precedent ? S'il etait
    // alors en echec (-INFINITE_SCORE), on suppose que oui.
    static_evals_[ply] = static_eval;
    const bool improving = ply < 2 || static_eval > static_evals_[ply - 2];
    if (TT_EVAL && !in_check && tt_depth >= 0 && std::abs(tt_score) < MATE_THRESHOLD &&
        (tt_score > eval ? tt_lower : tt_upper))
        eval = tt_score;

    // Reverse futility : meme en perdant RFP_MARGIN par demi-coup restant (un peu
    // moins si sa position s'ameliore), le camp au trait resterait au-dessus de beta.
    if (!pv && !in_check && excluded == NO_MOVE && depth <= RFP_MAX_DEPTH && std::abs(beta) < MATE_THRESHOLD &&
        eval - RFP_MARGIN * depth + (improving ? RFP_IMPROVING : 0) >= beta)
        return eval;

    // Null move : on cede le trait. Hors PV, interdit en echec, inutile si
    // l'eval statique est deja sous beta, et desactive quand le camp au trait
    // n'a que des pions (zugzwang).
    if (!pv && depth >= NULL_MOVE_MIN_DEPTH && !in_check && excluded == NO_MOVE && beta < MATE_THRESHOLD &&
        eval >= beta && pos_.has_non_pawn_material()) {
        int reduction = NULL_MOVE_BASE_REDUCTION + depth / NULL_MOVE_DEPTH_DIVISOR;
        if (NULL_MOVE_EVAL_DIVISOR)
            reduction += std::min((eval - beta) / NULL_MOVE_EVAL_DIVISOR, NULL_MOVE_EVAL_MAX);
        moved_[ply] = -1;
        pos_.make_null_move();
        prefetch_tt(pos_.key());
        int score = -negamax(depth - 1 - reduction, -beta, -beta + 1, ply + 1, -1, NO_MOVE, !cut_node);
        pos_.unmake_null_move();
        if (score >= beta) return beta;
    }

    MovePicker picker(tt_move, ply);
    int best_score = -INFINITE_SCORE;
    Move best_move = NO_MOVE;
    int legal_count = 0;
    // Coups calmes cherches sans coupure : penalises si un autre coup coupe.
    Move quiets_tried[MAX_QUIETS_TRACKED];
    int quiet_count = 0;
    // Quota de coups calmes de la LMP (aucune limite si elle ne s'applique pas).
    int quiet_quota = MAX_QUIETS_TRACKED + 1;
    if (depth <= LMP_DEPTH) {
        quiet_quota = LMP_BASE + LMP_FACTOR * depth * depth / 100;
        if (!improving) quiet_quota = quiet_quota * LMP_NOT_IMPROVING_PCT / 100;
    }
    // Pieces qui masquent chaque roi, calculees au premier coup elague du noeud.
    bool blockers_known = false;
    Bitboard own_blockers = 0, their_blockers = 0;
    while (const Move m = next_move(picker)) {
        if (m == excluded) continue;
        const bool capture = is_capture(m);
        // A calculer avant de jouer le coup.
        const bool losing_capture = capture && !pv && !in_check && legal_count > 0 && depth <= SEE_MAX_DEPTH &&
                                    !see_ge(pos_, m, -SEE_MARGIN * depth);

        // Extension singuliere : on recherche les autres coups en profondeur
        // reduite, sous le score de la table. S'ils echouent tous, ce coup est
        // le seul bon et merite un demi-coup de plus (deux s'il l'est de loin).
        int singular = 0;
        if (SINGULAR_MIN_DEPTH && depth >= SINGULAR_MIN_DEPTH && m == tt_move && excluded == NO_MOVE && tt_lower &&
            tt_depth >= depth - 3 && std::abs(tt_score) < MATE_THRESHOLD && ply < 2 * root_depth_ &&
            ply < MAX_PLY - 8) {
            const int target = tt_score - SINGULAR_MARGIN * depth;
            const int others = negamax((depth - 1) / 2, target - 1, target, ply, in_check, m, cut_node);
            if (others < target)
                singular = !pv && others < target - SINGULAR_DOUBLE_MARGIN ? 2 : 1;
            else if (target >= beta && !pv)
                return target;  // plusieurs coups depassent beta : coupure
            else if (tt_score >= beta)
                singular = -1;  // d'autres coups se valent : on creuse moins
        }

        const int moved = moved_index(m);
        const bool quiet = !capture && !is_promotion(m);
        // Futility : pres des feuilles, hors PV, un coup calme sans echec ne
        // remontera pas l'eval statique jusqu'a alpha, meme avec une marge.
        // Seulement apres un premier coup cherche, et si on n'est pas mate.
        const bool prunable = quiet && !pv && !in_check && legal_count > 0 && best_score > -MATE_THRESHOLD;
        const bool futile = prunable && ((depth <= FUTILITY_MAX_DEPTH &&
                                          static_eval + FUTILITY_BASE + FUTILITY_MARGIN * depth <= alpha) ||
                                         quiet_count >= quiet_quota);  // ou coup trop tardif (LMP)
        // Coup calme perdant : l'echange sur sa case d'arrivee coute du materiel.
        const bool losing_quiet = prunable && !futile && depth <= QUIET_SEE_MAX_DEPTH &&
                                  !see_ge(pos_, m, -QUIET_SEE_MARGIN * depth);
        const int history = quiet ? quiet_history(m, ply) : 0;
        // Coup a elaguer : legalite et echec se testent sans le jouer. S'il donne
        // echec, il suit le chemin normal ci-dessous et reste cherche.
        if ((futile || losing_quiet || (losing_capture && best_score > -MATE_THRESHOLD)) && !is_promotion(m) &&
            !is_castling(m) && move_flag(m) != EN_PASSANT) {
            if (!blockers_known) {
                own_blockers = pos_.blockers(pos_.side_to_move());
                their_blockers = pos_.blockers(~pos_.side_to_move());
                blockers_known = true;
            }
            if (!pos_.quick_legal(m, own_blockers)) continue;
            if (!pos_.quick_check(m, their_blockers)) {
                ++legal_count;
                continue;
            }
        }
        prefetch_tt(pos_.key_after(m));
        pos_.make_move(m);
        if (!pos_.was_legal()) {
            pos_.unmake_move(m);
            continue;
        }
        const int index = legal_count++;
        const bool gives_check = pos_.in_check();

        // Un coup calme qui donne echec reste cherche.
        if ((futile || losing_quiet) && !gives_check) {
            pos_.unmake_move(m);
            continue;
        }

        // Historique tres mauvais : ce coup calme a souvent ete refute ailleurs.
        if (!pv && !in_check && quiet && !gives_check && index > 0 && best_score > -MATE_THRESHOLD &&
            depth <= HIST_PRUNE_DEPTH && history < -HIST_PRUNE_MARGIN * depth && m != killers_[ply][0] &&
            m != killers_[ply][1]) {
            pos_.unmake_move(m);
            continue;
        }

        // Prise perdante : un sacrifice qui donne echec reste cherche.
        if (losing_capture && !gives_check && best_score > -MATE_THRESHOLD) {
            pos_.unmake_move(m);
            continue;
        }

        // Extension d'echec : une sequence forcee ne doit pas etre tronquee.
        const int extension = std::max(singular, (gives_check && ply < MAX_PLY - 8) ? 1 : singular);
        moved_[ply] = moved;
        const int new_depth = depth - 1 + extension;
        int score;
        if (index == 0) {
            score = -negamax(new_depth, -beta, -alpha, ply + 1, gives_check, NO_MOVE, !pv && !cut_node);
        } else {
            // LMR : un coup calme mal classe est sonde en profondeur reduite.
            int reduction = 0;
            if (LMR_LOG) {
                // Plafond : le sondage descend au plus jusqu'a la quiescence.
                if (depth >= 3 && extension == 0 && !in_check && quiet)
                    reduction = std::min(log_reduction(depth, index, pv, m == killers_[ply][0] || m == killers_[ply][1],
                                                       improving, cut_node, history),
                                         new_depth);
            } else if (depth >= 3 && index >= LMR_MIN_MOVE && extension == 0 && !in_check && quiet) {
                reduction = index < LMR_DEEP_MOVE ? 1 : 2;
                if (LMR_HIST_DIVISOR) {
                    reduction -= history / LMR_HIST_DIVISOR;
                    reduction = std::min(std::max(reduction, 0), std::min(LMR_MAX_REDUCTION, new_depth - 1));
                }
            }
            score = -negamax(new_depth - reduction, -alpha - 1, -alpha, ply + 1, gives_check, NO_MOVE,
                             reduction > 0 || !cut_node);
            if (reduction && score > alpha)
                score = -negamax(new_depth, -alpha - 1, -alpha, ply + 1, gives_check, NO_MOVE, !cut_node);
            if (alpha < score && score < beta) score = -negamax(new_depth, -beta, -alpha, ply + 1, gives_check);
        }
        pos_.unmake_move(m);

        if (score > best_score) {
            best_score = score;
            best_move = m;
        }
        if (best_score > alpha) alpha = best_score;
        if (alpha >= beta) {
            // Coupure par un coup calme : killer, bonus d'historique pour lui,
            // malus pour les coups calmes essayes avant lui.
            if (quiet) {
                record_killer(m, ply);
                const int bonus = std::min(16 * depth * depth + 32 * depth + 16, HISTORY_BONUS_MAX);
                update_history(m, bonus, ply);
                for (int q = 0; q < quiet_count; ++q) update_history(quiets_tried[q], -bonus, ply);
            }
            break;
        }
        if (quiet && quiet_count < MAX_QUIETS_TRACKED) quiets_tried[quiet_count++] = m;
    }

    // Le mat se mesure en demi-coups : preferer un mat proche, repousser le sien.
    if (legal_count == 0) {
        if (excluded != NO_MOVE) return alpha_origin;  // aucun autre coup : le coup exclu est force
        return in_check ? -MATE_SCORE + ply : 0;
    }
    if (excluded != NO_MOVE) return best_score;  // recherche partielle : rien a retenir

    std::uint8_t flag = best_score <= alpha_origin ? UPPER : (best_score >= beta ? LOWER : EXACT);
    // L'ecart ne renseigne sur l'eval que s'il ne vient pas d'une prise, et
    // dans le sens que la borne garantit.
    if (CORRECTION_HIST && !in_check && std::abs(best_score) < MATE_THRESHOLD &&
        (flag == UPPER ? best_score <= static_eval : best_score > static_eval && !is_capture(best_move)))
        update_correction(best_score - static_eval, depth);

    if (TT_KEEP_MOVE && flag == UPPER && tt_move != NO_MOVE) best_move = tt_move;
    store(key, to_tt_score(best_score, ply), depth, flag, best_move, raw_eval);
    return best_score;
}

int Searcher::quiescence(int alpha, int beta, int ply, bool in_check, int raw_eval) {
    ++nodes_;
    check_time();

    // En echec, on ne peut pas « ne rien faire » : pas d'eval statique, toutes
    // les parades sont essayees. Seules les prises prolongent la quiescence, une
    // suite d'echecs y est donc finie.
    const bool evading = in_check && ply < MAX_PLY;
    const int stand_pat = evading ? -INFINITE_SCORE : corrected_eval(raw_eval);
    // On suppose qu'il existe toujours un coup au moins aussi bon que « ne
    // rien faire » : faux en zugzwang, mais approximation standard.
    if (stand_pat >= beta) return stand_pat;
    if (stand_pat > alpha) alpha = stand_pat;
    if (ply >= MAX_PLY) return stand_pat;

    MoveList moves;
    if (evading) generate_pseudo_legal(pos_, moves);
    else generate_captures(pos_, moves);
    int scores[256];
    for (int i = 0; i < moves.size; ++i)
        scores[i] = evading ? move_score(moves.moves[i], NO_MOVE, ply) : capture_score(moves.moves[i]);

    int best_score = stand_pat;
    int legal_count = 0;
    for (int i = 0; i < moves.size; ++i) {
        Move m = pick_move(moves, scores);
        if (!evading) {
            // Delta pruning : meme en empochant la piece prise, ce coup ne
            // remonte pas jusqu'a alpha.
            PieceType victim = move_flag(m) == EN_PASSANT ? PAWN : type_of(pos_.piece_on(move_to(m)));
            int gain = piece_value(victim);
            if (is_promotion(m)) gain += piece_value(promotion_type(m)) - piece_value(PAWN);
            if (stand_pat + gain + DELTA_MARGIN < alpha) continue;
            // Prise perdante : l'adversaire reprend et le camp au trait y laisse du materiel.
            if (QS_SEE && !see_ge(pos_, m, 0)) continue;
        }

        pos_.make_move(m);
        if (!pos_.was_legal()) {
            pos_.unmake_move(m);
            continue;
        }
        ++legal_count;
        int score = -quiescence(-beta, -alpha, ply + 1, QS_EVASIONS && pos_.in_check());
        pos_.unmake_move(m);

        if (score > best_score) best_score = score;
        if (best_score > alpha) alpha = best_score;
        if (alpha >= beta) break;
    }
    if (evading && legal_count == 0) return -MATE_SCORE + ply;
    return best_score;
}

std::vector<Move> Searcher::principal_variation(Move first, int max_length) {
    // La racine n'est pas dans la table : on part du coup joue, puis on suit
    // les meilleurs coups stockes, en s'arretant au premier absent ou illegal.
    std::vector<Move> pv;
    Move m = first;
    while (m != NO_MOVE && int(pv.size()) < max_length) {
        MoveList legal;
        generate_legal(pos_, legal);
        if (std::find(legal.begin(), legal.end(), m) == legal.end()) break;
        pos_.make_move(m);
        pv.push_back(m);
        TTData entry;
        m = probe(pos_.key(), entry) ? entry.move : NO_MOVE;
    }
    for (auto it = pv.rbegin(); it != pv.rend(); ++it) pos_.unmake_move(*it);
    return pv;
}

const std::vector<TuneParam>& tune_params() {
    static const std::vector<TuneParam> params = {
        {"NULL_MOVE_MIN_DEPTH", &NULL_MOVE_MIN_DEPTH, 1, 8},
        {"NULL_MOVE_BASE_REDUCTION", &NULL_MOVE_BASE_REDUCTION, 1, 6},
        {"NULL_MOVE_DEPTH_DIVISOR", &NULL_MOVE_DEPTH_DIVISOR, 2, 12},
        {"NULL_MOVE_EVAL_DIVISOR", &NULL_MOVE_EVAL_DIVISOR, 0, 1000},
        {"TT_EVAL", &TT_EVAL, 0, 1},
        {"TT_PERSIST", &TT_PERSIST, 0, 1},
        {"TT_KNOWN_MARGIN", &TT_KNOWN_MARGIN, 0, 64},
        {"HISTORY_KEEP_PCT", &HISTORY_KEEP_PCT, 0, 100},
        {"TT_KEEP_MOVE", &TT_KEEP_MOVE, 0, 1},
        {"RFP_MAX_DEPTH", &RFP_MAX_DEPTH, 1, 12},
        {"RFP_MARGIN", &RFP_MARGIN, 10, 300},
        {"FUTILITY_MAX_DEPTH", &FUTILITY_MAX_DEPTH, 1, 8},
        {"FUTILITY_BASE", &FUTILITY_BASE, 0, 400},
        {"FUTILITY_MARGIN", &FUTILITY_MARGIN, 10, 400},
        {"RFP_IMPROVING", &RFP_IMPROVING, 0, 200},
        {"QUIET_SEE_MAX_DEPTH", &QUIET_SEE_MAX_DEPTH, 0, 12},
        {"QUIET_SEE_MARGIN", &QUIET_SEE_MARGIN, 0, 400},
        {"SEE_MAX_DEPTH", &SEE_MAX_DEPTH, 0, 12},
        {"SEE_MARGIN", &SEE_MARGIN, 0, 400},
        {"QS_SEE", &QS_SEE, 0, 1},
        {"SEE_ORDER", &SEE_ORDER, 0, 1},
        {"SEE_ORDER_MARGIN", &SEE_ORDER_MARGIN, 0, 400},
        {"CONT_HIST_PLIES", &CONT_HIST_PLIES, 0, 2},
        {"CONT_HIST_KEEP_PCT", &CONT_HIST_KEEP_PCT, 0, 100},
        {"CORRECTION_HIST", &CORRECTION_HIST, 0, 1},
        {"CORRECTION_DIVISOR", &CORRECTION_DIVISOR, 4, 128},
        {"SINGULAR_MIN_DEPTH", &SINGULAR_MIN_DEPTH, 0, 20},
        {"SINGULAR_MARGIN", &SINGULAR_MARGIN, 0, 20},
        {"SINGULAR_DOUBLE_MARGIN", &SINGULAR_DOUBLE_MARGIN, 0, 400},
        {"LMR_MIN_MOVE", &LMR_MIN_MOVE, 1, 12},
        {"LMR_DEEP_MOVE", &LMR_DEEP_MOVE, 2, 30},
        {"DELTA_MARGIN", &DELTA_MARGIN, 0, 600},
        {"LMR_HIST_DIVISOR", &LMR_HIST_DIVISOR, 0, 65536},
        {"LMR_LOG", &LMR_LOG, 0, 1},
        {"LMR_LOG_MIN_MOVE", &LMR_LOG_MIN_MOVE, 1, 12},
        {"LMR_LOG_BASE", &LMR_LOG_BASE, -200, 300},
        {"LMR_LOG_DIVISOR", &LMR_LOG_DIVISOR, 100, 600},
        {"LMR_LOG_PV", &LMR_LOG_PV, 0, 300},
        {"LMR_LOG_KILLER", &LMR_LOG_KILLER, 0, 300},
        {"LMR_LOG_HIST", &LMR_LOG_HIST, 0, 800},
        {"LMR_LOG_NOT_IMPROVING", &LMR_LOG_NOT_IMPROVING, 0, 300},
        {"LMR_LOG_CUT", &LMR_LOG_CUT, 0, 400},
        {"ROOT_LMR", &ROOT_LMR, 0, 1},
        {"QS_EVASIONS", &QS_EVASIONS, 0, 1},
        {"ASPIRATION_DELTA", &ASPIRATION_DELTA, 0, 500},
        {"ASPIRATION_MIN_DEPTH", &ASPIRATION_MIN_DEPTH, 1, 20},
        {"IIR_MIN_DEPTH", &IIR_MIN_DEPTH, 0, 20},
        {"HIST_PRUNE_DEPTH", &HIST_PRUNE_DEPTH, 0, 12},
        {"HIST_PRUNE_MARGIN", &HIST_PRUNE_MARGIN, 0, 16384},
        {"LMP_DEPTH", &LMP_DEPTH, 0, 12},
        {"LMP_BASE", &LMP_BASE, 1, 30},
        {"LMP_FACTOR", &LMP_FACTOR, 0, 500},
        {"LMP_NOT_IMPROVING_PCT", &LMP_NOT_IMPROVING_PCT, 10, 100},
        {"TIME_MTG_OPENING", &TIME_MTG_OPENING, 5, 100},
        {"TIME_MTG_LATE", &TIME_MTG_LATE, 5, 100},
        {"TIME_NEW_DEPTH_PCT", &TIME_NEW_DEPTH_PCT, 10, 100},
        {"TIME_PONDER_CREDIT_PCT", &TIME_PONDER_CREDIT_PCT, 0, 100},
        {"TIME_PONDER_BONUS_PCT", &TIME_PONDER_BONUS_PCT, 0, 200},
    };
    return params;
}

bool set_tune_param(const std::string& name, int value) {
    for (const TuneParam& p : tune_params()) {
        if (name == p.name) {
            *p.value = std::min(std::max(value, p.min), p.max);
            return true;
        }
    }
    return false;
}

}  // namespace chess
