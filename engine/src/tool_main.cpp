// Outil de developpement : expose l'evaluation et la recherche en mode lot,
// pour les comparer a la version Python (tools/check_engine.py).
//
// Usage (une FEN par ligne sur l'entree standard, un resultat par ligne) :
//   tool eval                       score d'evaluate() (camp au trait)
//   tool captures                   verifie generate_captures contre la
//                                   generation complete filtree : OK / ECART
//   tool search <prof> [ms] [graine]
//                                   meilleur coup, score, profondeur, noeuds,
//                                   temps (ms) ; ms = 0 : pas de limite de temps
//   tool bench [ms]                 vitesse de recherche sur quelques positions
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
        SearchLimits limits;
        limits.max_depth = depth;
        limits.soft_ms = limits.hard_ms = ms;
        SearchResult r = searcher.search(pos, limits);
        std::printf("%s %d %d %s %.1f\n", r.best == NO_MOVE ? "0000" : move_to_uci(r.best).c_str(), r.score, r.depth,
                    num(r.nodes).c_str(), r.elapsed_ms);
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
    std::fprintf(stderr, "usage : tool eval | captures | search <prof> [ms] [graine] | bench [ms]\n");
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
    if (command == "search" && argc >= 3)
        return run_search(std::atoi(argv[2]), argc > 3 ? std::atof(argv[3]) : 0,
                          argc > 4 ? std::strtoull(argv[4], nullptr, 10) : 1);
    if (command == "bench") return run_bench(argc > 2 ? std::atof(argv[2]) : 1500);
    return usage();
}
