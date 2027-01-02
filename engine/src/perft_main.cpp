// perft : compte les positions atteignables a une profondeur donnee. C'est le
// test de reference d'un generateur de coups : les comptes de positions
// classiques sont connus, la moindre erreur (roque, prise en passant,
// promotion, clouage...) les fausse.
//
// Usage :
//   perft suite [profondeur max]  positions de reference, comptes connus, et
//                                 regle des repetitions
//   perft divide <prof> [FEN]     compte par coup a la racine (pour deboguer)
//   perft batch <prof>            une FEN par ligne sur l'entree standard,
//                                 un compte par ligne en sortie
//   perft hash <prof> [FEN]       verifie la cle Zobrist incrementale a
//                                 chaque noeud contre un recalcul complet
//   perft etapes <prof>           verifie la generation par etapes (captures,
//                                 coups calmes, is_pseudo_legal) a chaque noeud
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>

#include "bitboard.h"
#include "movegen.h"
#include "position.h"

using namespace chess;

namespace {

// Le format printf des entiers de 64 bits n'est pas fiable avec MinGW (vieille
// bibliotheque C de Windows) : on passe par un flux.
std::string num(std::uint64_t value) {
    std::ostringstream out;
    out << value;
    return out.str();
}

const char* START_FEN ="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

std::uint64_t perft(Position& pos, int depth) {
    if (depth == 0) return 1;
    MoveList list;
    generate_pseudo_legal(pos, list);
    std::uint64_t nodes = 0;
    for (Move m : list) {
        pos.make_move(m);
        if (pos.was_legal()) nodes += depth == 1 ? 1 : perft(pos, depth - 1);
        pos.unmake_move(m);
    }
    return nodes;
}

// Comme perft, mais verifie a chaque noeud la cle Zobrist et la restauration
// exacte de la position apres annulation du coup.
std::uint64_t perft_checked(Position& pos, int depth) {
    if (pos.key() != pos.compute_key()) throw std::runtime_error("cle Zobrist incoherente : " + pos.fen());
    if (depth == 0) return 1;
    MoveList list;
    generate_pseudo_legal(pos, list);
    std::uint64_t nodes = 0;
    const std::string before = pos.fen();
    const std::uint64_t key_before = pos.key();
    for (Move m : list) {
        pos.make_move(m);
        if (pos.was_legal()) nodes += perft_checked(pos, depth - 1);
        pos.unmake_move(m);
        if (pos.fen() != before || pos.key() != key_before)
            throw std::runtime_error("position mal restauree apres " + move_to_uci(m) + " depuis " + before);
    }
    return nodes;
}

// Verifie a chaque noeud la generation par etapes : generate_captures puis
// generate_quiets redonnent generate_pseudo_legal, chacun dans le meme ordre, et
// is_pseudo_legal repond juste sur les 65 536 coups codables.
std::uint64_t check_stages(Position& pos, int depth) {
    MoveList all, captures, quiets;
    generate_pseudo_legal(pos, all);
    generate_captures(pos, captures);
    generate_quiets(pos, quiets);
    std::vector<char> expected(65536, 0);
    int c = 0, q = 0;
    for (Move m : all) {
        expected[m] = 1;
        const bool ok = is_capture(m) ? c < captures.size && captures.moves[c++] == m
                                      : q < quiets.size && quiets.moves[q++] == m;
        if (!ok) throw std::runtime_error("etapes differentes : " + move_to_uci(m) + " dans " + pos.fen());
    }
    if (c != captures.size || q != quiets.size) throw std::runtime_error("coups en trop : " + pos.fen());
    for (int m = 0; m < 65536; ++m)
        if (is_pseudo_legal(pos, Move(m)) != bool(expected[m]))
            throw std::runtime_error("is_pseudo_legal faux : coup " + num(m) + " dans " + pos.fen());
    std::uint64_t nodes = 1;
    if (depth > 0)
        for (Move m : all) {
            pos.make_move(m);
            if (pos.was_legal()) nodes += check_stages(pos, depth - 1);
            pos.unmake_move(m);
        }
    return nodes;
}

struct Reference {
    const char* name;
    const char* fen;
    std::uint64_t counts[7];  // profondeurs 1 a 7, 0 = non renseigne
};

// Comptes publies sur le wiki chessprogramming (« Perft Results »).
const Reference REFERENCES[] = {
    {"position initiale", START_FEN, {20, 400, 8902, 197281, 4865609, 119060324, 0}},
    {"kiwipete", "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
     {48, 2039, 97862, 4085603, 193690690, 0, 0}},
    {"position 3", "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
     {14, 191, 2812, 43238, 674624, 11030083, 178633661}},
    {"position 4", "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
     {6, 264, 9467, 422333, 15833292, 0, 0}},
    {"position 5", "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
     {44, 1486, 62379, 2103487, 89941194, 0, 0}},
    {"position 6", "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
     {46, 2079, 89890, 3894594, 164075551, 0, 0}},
};

// Regle des repetitions : la tour blanche et le roi noir font l'aller-retour
// depuis la position de depart, atteinte a nouveau apres 4 puis 8 demi-coups.
int check_repetitions() {
    Position pos;
    pos.set_fen("6k1/8/8/8/8/8/8/R5K1 w - - 0 1");
    const char* cycle[] = {"a1a2", "g8g7", "a2a1", "g7g8"};
    bool ok = !pos.is_repetition();
    for (int ply = 1; ply <= 8; ++ply) {
        MoveList list;
        generate_legal(pos, list);
        for (Move m : list)
            if (move_to_uci(m) == cycle[(ply - 1) % 4]) {
                pos.make_move(m);
                break;
            }
        // Dans la partie, la troisieme occurrence seulement ; dans la recherche,
        // la deuxieme suffit si la premiere n'est pas anterieure a la racine.
        ok = ok && pos.is_repetition() == (ply == 8);
        ok = ok && pos.is_repetition(3) == (ply == 8);
        ok = ok && pos.is_repetition(4) == (ply >= 4);
    }
    std::printf("%-18s         : %s\n", "repetitions", ok ? "OK" : "ECHEC");
    return !ok;
}

int run_suite(int max_depth) {
    int failures = check_repetitions();
    std::uint64_t total_nodes = 0;
    double total_seconds = 0;
    for (const Reference& ref : REFERENCES) {
        Position pos;
        pos.set_fen(ref.fen);
        for (int depth = 1; depth <= max_depth && depth <= 7; ++depth) {
            std::uint64_t expected = ref.counts[depth - 1];
            if (!expected) break;
            auto start = std::chrono::steady_clock::now();
            std::uint64_t got = perft(pos, depth);
            double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
            total_nodes += got;
            total_seconds += seconds;
            bool ok = got == expected;
            failures += !ok;
            std::printf("%-18s prof %d : %12s %s", ref.name, depth, num(got).c_str(), ok ? "OK" : "ECHEC");
            if (!ok) std::printf(" (attendu %s)", num(expected).c_str());
            std::printf("  %.2f s\n", seconds);
            std::fflush(stdout);
        }
    }
    std::printf("\n%s, %.1f millions de positions/s\n", failures ? "ECHECS" : "Tout est OK",
                total_seconds > 0 ? total_nodes / total_seconds / 1e6 : 0.0);
    return failures ? 1 : 0;
}

int run_stages_check(int depth) {
    for (const Reference& ref : REFERENCES) {
        Position pos;
        pos.set_fen(ref.fen);
        std::printf("%-18s OK : %s positions\n", ref.name, num(check_stages(pos, depth)).c_str());
        std::fflush(stdout);
    }
    return 0;
}

std::string fen_from_args(int argc, char** argv, int first) {
    if (argc <= first) return START_FEN;
    std::string fen;
    for (int i = first; i < argc; ++i) {
        if (i > first) fen += ' ';
        fen += argv[i];
    }
    return fen;
}

int run_divide(int depth, const std::string& fen) {
    Position pos;
    pos.set_fen(fen);
    MoveList list;
    generate_legal(pos, list);
    std::uint64_t total = 0;
    for (Move m : list) {
        pos.make_move(m);
        std::uint64_t n = perft(pos, depth - 1);
        pos.unmake_move(m);
        total += n;
        std::printf("%s: %s\n", move_to_uci(m).c_str(), num(n).c_str());
    }
    std::printf("\ntotal: %s\n", num(total).c_str());
    return 0;
}

int run_batch(int depth) {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        Position pos;
        try {
            pos.set_fen(line);
            std::printf("%s\n", num(perft(pos, depth)).c_str());
        } catch (const std::exception& e) {
            std::printf("erreur %s\n", e.what());
        }
        std::fflush(stdout);
    }
    return 0;
}

int run_hash_check(int depth, const std::string& fen) {
    Position pos;
    pos.set_fen(fen);
    std::uint64_t nodes = perft_checked(pos, depth);
    std::printf("OK : %s positions, cle Zobrist et restauration coherentes\n", num(nodes).c_str());
    return 0;
}

int usage() {
    std::fprintf(stderr,
                 "usage : perft suite [prof max] | divide <prof> [FEN] | batch <prof> | hash <prof> [FEN] | etapes <prof>\n");
    return 2;
}

}  // namespace

int main(int argc, char** argv) {
    init_bitboards();
    if (argc < 2) return usage();
    std::string command = argv[1];
    try {
        if (command == "suite") return run_suite(argc > 2 ? std::atoi(argv[2]) : 5);
        if (argc < 3) return usage();
        int depth = std::atoi(argv[2]);
        if (depth < 1) return usage();
        if (command == "etapes") return run_stages_check(depth);
        if (command == "divide") return run_divide(depth, fen_from_args(argc, argv, 3));
        if (command == "batch") return run_batch(depth);
        if (command == "hash") return run_hash_check(depth, fen_from_args(argc, argv, 3));
    } catch (const std::exception& e) {
        std::fprintf(stderr, "erreur : %s\n", e.what());
        return 1;
    }
    return usage();
}
