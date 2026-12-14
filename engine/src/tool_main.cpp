// Outil de developpement : expose l'evaluation et la recherche en mode lot,
// pour les comparer a la version Python (tools/check_engine.py).
//
// Usage (une FEN par ligne sur l'entree standard, un resultat par ligne) :
//   tool eval                       score d'evaluate() (camp au trait)
//   tool captures                   verifie generate_captures contre la
//                                   generation complete filtree : OK / ECART
//   tool search <prof> [ms] [graine] [reseau] [NOM=valeur ...]
//                                   meilleur coup, score, profondeur, noeuds,
//                                   temps (ms) ; ms = 0 : pas de limite de temps ;
//                                   avec un reseau, evaluation NNUE
//   tool bench [ms] [reseau]        vitesse de recherche sur quelques positions
//   tool nnue-eval <reseau>         score du reseau NNUE (camp au trait)
//   tool nnue-check <reseau>        sur chaque position, compare aux feuilles
//                                   d'un arbre de 3 demi-coups l'accumulateur
//                                   mis a jour coup par coup a un recalcul complet :
//                                   OK <noeuds> / ECART
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "bitboard.h"
#include "eval.h"
#include "movegen.h"
#include "nnue.h"
#include "position.h"
#include "search.h"

using namespace chess;

namespace {

std::string num(std::uint64_t value) {
    std::ostringstream out;
    out << value;
    return out.str();
}

template <typename Fn>
int for_each_fen(Fn fn) {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        Position pos;
        try {
            pos.set_fen(line);
        } catch (const std::exception& e) {
            std::printf("erreur %s\n", e.what());
            std::fflush(stdout);
            continue;
        }
        fn(pos);
        std::fflush(stdout);
    }
    return 0;
}

int run_eval() {
    return for_each_fen([](Position& pos) { std::printf("%d\n", evaluate(pos)); });
}

int run_captures() {
    return for_each_fen([](Position& pos) {
        MoveList all, captures;
        generate_pseudo_legal(pos, all);
        generate_captures(pos, captures);
        std::vector<Move> expected, got(captures.begin(), captures.end());
        for (Move m : all)
            if (is_capture(m)) expected.push_back(m);
        std::sort(expected.begin(), expected.end());
        std::sort(got.begin(), got.end());
        std::printf("%s\n", expected == got ? "OK" : "ECART");
    });
}

int run_search(int depth, double ms, std::uint64_t seed) {
    Searcher searcher;
    return for_each_fen([&](Position& pos) {
        if (seed) searcher.set_seed(seed);
        searcher.new_game();  // chaque position se cherche independamment
        SearchLimits limits;
        limits.max_depth = depth;
        limits.soft_ms = limits.hard_ms = ms;
        SearchResult r = searcher.search(pos, limits);
        std::printf("%s %d %d %s %.1f\n", r.best == NO_MOVE ? "0000" : move_to_uci(r.best).c_str(), r.score, r.depth,
                    num(r.nodes).c_str(), r.elapsed_ms);
    });
}

bool load_network(const char* path) {
    std::string error;
    if (nnue::load(path, error)) return true;
    std::fprintf(stderr, "reseau refuse : %s\n", error.c_str());
    return false;
}

// Parcourt l'arbre des coups legaux (coups nuls compris) et compare, aux
// feuilles seulement, l'accumulateur a celui d'une position reconstruite depuis
// sa FEN : les etages intermediaires restent a calculer, ce qui exerce la mise
// a jour differee sur plusieurs coups d'affilee.
bool same_accumulator_tree(Position& pos, int depth, std::uint64_t& nodes) {
    ++nodes;
    if (depth == 0) {
        Position fresh;
        fresh.set_fen(pos.fen());
        const nnue::Accumulator& a = pos.accumulator();
        const nnue::Accumulator& b = fresh.accumulator();
        for (int c = 0; c < 2; ++c)
            for (int i = 0; i < nnue::hidden(); ++i)
                if (a.values[c][i] != b.values[c][i]) return false;
        return true;
    }
    if (!pos.in_check()) {
        pos.make_null_move();
        bool ok = same_accumulator_tree(pos, depth - 1, nodes);
        pos.unmake_null_move();
        if (!ok) return false;
    }
    MoveList moves;
    generate_legal(pos, moves);
    for (Move m : moves) {
        pos.make_move(m);
        bool ok = same_accumulator_tree(pos, depth - 1, nodes);
        pos.unmake_move(m);
        if (!ok) return false;
    }
    return true;
}

int run_nnue_check() {
    return for_each_fen([](Position& pos) {
        std::uint64_t nodes = 0;
        bool ok = same_accumulator_tree(pos, 3, nodes);
        std::printf("%s %s\n", ok ? "OK" : "ECART", num(nodes).c_str());
    });
}

int run_bench(double ms) {
    const char* fens[] = {
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        "r1bqkb1r/pp1n1ppp/2p1pn2/3p4/2PP4/2N1PN2/PP3PPP/R1BQKB1R w KQkq - 0 6",
        "r2q1rk1/pp2bppp/2n1pn2/3p4/3P4/2NBPN2/PP3PPP/R2Q1RK1 w - - 0 10",
        "8/5pk1/3r2p1/p6p/P1R4P/6P1/5PK1/8 w - - 0 40",
    };
    Searcher searcher;
    searcher.set_seed(1);
    std::uint64_t total_nodes = 0;
    double total_ms = 0;
    for (const char* fen : fens) {
        Position pos;
        pos.set_fen(fen);
        SearchLimits limits;
        limits.soft_ms = limits.hard_ms = ms;
        SearchResult r = searcher.search(pos, limits);
        total_nodes += r.nodes;
        total_ms += r.elapsed_ms;
        std::printf("%-72s prof %2d  %10s noeuds  %8.0f noeuds/s  %s\n", fen, r.depth, num(r.nodes).c_str(),
                    r.nodes / (r.elapsed_ms / 1000.0), move_to_uci(r.best).c_str());
    }
    std::printf("\ntotal : %.0f noeuds/s\n", total_nodes / (total_ms / 1000.0));
    return 0;
}

int usage() {
    std::fprintf(stderr,
                 "usage : tool eval | captures | search <prof> [ms] [graine] [reseau] | bench [ms] [reseau]\n"
                 "             | nnue-eval <reseau> | nnue-check <reseau>\n");
    return 2;
}

}  // namespace

int main(int argc, char** argv) {
    init_bitboards();
    init_eval();
    if (argc < 2) return usage();
    std::string command = argv[1];
    if (command == "eval") return run_eval();
    if (command == "captures") return run_captures();
    if (command == "search" && argc >= 3) {
        if (argc > 5 && !load_network(argv[5])) return 1;
        for (int i = 6; i < argc; ++i) {
            const std::string arg = argv[i];
            const std::size_t equal = arg.find('=');
            if (equal == std::string::npos ||
                !set_tune_param(arg.substr(0, equal), std::atoi(arg.c_str() + equal + 1))) {
                std::fprintf(stderr, "parametre inconnu : %s\n", argv[i]);
                return 2;
            }
        }
        return run_search(std::atoi(argv[2]), argc > 3 ? std::atof(argv[3]) : 0,
                          argc > 4 ? std::strtoull(argv[4], nullptr, 10) : 1);
    }
    if (command == "bench") {
        if (argc > 3 && !load_network(argv[3])) return 1;
        return run_bench(argc > 2 ? std::atof(argv[2]) : 1500);
    }
    if ((command == "nnue-eval" || command == "nnue-check") && argc >= 3) {
        if (!load_network(argv[2])) return 1;
        return command == "nnue-eval" ? run_eval() : run_nnue_check();
    }
    return usage();
}
