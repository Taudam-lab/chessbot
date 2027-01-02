// Moteur UCI : l'executable que lance lichess-bot (ou toute interface UCI).
//
// Commandes gerees : uci, isready, ucinewgame, setoption (Hash, Threads, EvalFile),
// position (startpos / fen, suivi de moves), go (wtime btime winc binc movestogo
// movetime depth infinite ponder), ponderhit, stop, quit. Hors UCI,
// `taudambot bench [profondeur] [reseau]` mesure la vitesse (voir run_bench).
//
// La recherche tourne dans un thread a part : le moteur repond a isready et
// obeit a stop / quit pendant qu'il reflechit. Une ligne `info` part a chaque
// profondeur terminee, et une ligne de journal par coup sur stderr (pendule,
// budget, temps passe, profondeur, noeuds/s, score), comme app/uci.py.
//
// Gestion du temps : sans pendule, plafond de 120 s par coup (bot « lichess »
// du registre) ; avec pendule, une part du temps restant qui grandit au fil de
// la partie, plus l'essentiel de l'increment (voir plan_time dans search.cpp).
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <iostream>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

#include "bitboard.h"
#include "eval.h"
#include "movegen.h"
#include "nnue.h"
#include "position.h"
#include "search.h"
#include "thread.h"

#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <chrono>
#include <thread>
#endif

using namespace chess;

#if defined(EMBEDDED_NET)
// Contenu du reseau integre (embedded_net.S).
extern "C" const unsigned char taudambot_embedded_net[];
extern "C" const unsigned char taudambot_embedded_net_end[];
#endif

namespace {

// Numero de version des executables publies (tools/build_release.sh) ; absent ailleurs.
#if defined(ENGINE_VERSION)
#define TEXT_OF_(x) #x
#define TEXT_OF(x) TEXT_OF_(x)
const char* ENGINE_NAME = "Taudambot " TEXT_OF(ENGINE_VERSION);
#else
const char* ENGINE_NAME = "Taudambot";
#endif
const char* ENGINE_AUTHOR = "Montaigne";
// Plafond de reflexion sans pendule, en ms (bot « lichess » du registre).
constexpr double TIME_BUDGET_MS = 120000;
constexpr int DEFAULT_HASH_MB = 16;
// Valeur par defaut d'EvalFile. Beaucoup d'interfaces renvoient telle quelle la
// valeur par defaut de chaque option : elle doit laisser le reseau integre.
#if defined(EMBEDDED_NET)
const char* DEFAULT_EVAL_FILE = "<internal>";
constexpr bool HAS_EMBEDDED_NET = true;
#else
const char* DEFAULT_EVAL_FILE = "<empty>";
constexpr bool HAS_EMBEDDED_NET = false;
#endif

// Charge le reseau integre ; faux si l'executable n'en contient pas.
bool load_embedded_net(std::string& error) {
#if defined(EMBEDDED_NET)
    return nnue::load(taudambot_embedded_net, std::size_t(taudambot_embedded_net_end - taudambot_embedded_net), error);
#else
    error = "pas de reseau integre";
    return false;
#endif
}

constexpr int MAX_THREADS = 64;

void sleep_ms(int ms) {
#if defined(_WIN32)
    Sleep(DWORD(ms));
#else
    std::this_thread::sleep_for(std::chrono::milliseconds(ms));
#endif
}

// Une ligne entiere par appel : le verrou interne du flux C garantit que les
// lignes du thread de recherche et du thread principal ne s'entremelent pas.
void send(const std::string& line) {
    std::string out = line + "\n";
    std::fwrite(out.data(), 1, out.size(), stdout);
    std::fflush(stdout);
}

void log_line(const std::string& line) {
    std::string out = "[taudambot] " + line + "\n";
    std::fwrite(out.data(), 1, out.size(), stderr);
    std::fflush(stderr);
}

// Score au format UCI : « cp N », ou « mate N » en coups (negatif si c'est le
// moteur qui se fait mater).
std::string uci_score(int score) {
    std::ostringstream out;
    if (score > MATE_THRESHOLD) out << "mate " << (MATE_SCORE - score + 1) / 2;
    else if (score < -MATE_THRESHOLD) out << "mate " << -((MATE_SCORE + score) / 2);
    else out << "cp " << score;
    return out.str();
}

std::string fixed(double value, int decimals) {
    std::ostringstream out;
    out.setf(std::ios::fixed);
    out.precision(decimals);
    out << value;
    return out.str();
}

class Engine {
public:
    Engine() : searcher_(new Searcher(DEFAULT_HASH_MB)) {}

    void run() {
        std::string line;
        while (std::getline(std::cin, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            std::istringstream in(line);
            std::string cmd;
            if (!(in >> cmd)) continue;
            if (cmd == "uci") {
                send(std::string("id name ") + ENGINE_NAME);
                send(std::string("id author ") + ENGINE_AUTHOR);
                send("option name Hash type spin default " + std::to_string(DEFAULT_HASH_MB) + " min 1 max 1024");
                send("option name Threads type spin default 1 min 1 max " + std::to_string(MAX_THREADS));
                send(std::string("option name EvalFile type string default ") + DEFAULT_EVAL_FILE);
                // Annonce pour les interfaces : la reflexion sur le temps
                // adverse se decide par `go ponder`, l'option ne change rien.
                send("option name Ponder type check default false");
                for (const TuneParam& p : tune_params())
                    send(std::string("option name ") + p.name + " type spin default " + std::to_string(*p.value) +
                         " min " + std::to_string(p.min) + " max " + std::to_string(p.max));
                send("uciok");
            } else if (cmd == "isready") {
                send("readyok");
            } else if (cmd == "ucinewgame") {
                stop_search();
                position_ = Position();
                uses_ponder_ = false;
                searcher_->new_game();
            } else if (cmd == "setoption") {
                stop_search();
                handle_setoption(in);
            } else if (cmd == "position") {
                stop_search();
                handle_position(in);
            } else if (cmd == "go") {
                stop_search();
                handle_go(in);
            } else if (cmd == "stop") {
                stop_search();
            } else if (cmd == "ponderhit") {
                // L'adversaire a joue le coup attendu : la recherche en cours
                // continue, pendule en marche.
                searcher_->ponderhit();
            } else if (cmd == "quit") {
                break;
            }
            // debug, register : sans effet.
        }
        stop_search();
    }

private:
    void stop_search() {
        stop_flag_ = true;
        searcher_->stop();
        thread_.join();
    }

    void handle_setoption(std::istringstream& in) {
        // « setoption name <nom> value <valeur> », nom et valeur pouvant
        // contenir des espaces.
        std::string token, name, value;
        std::string* target = nullptr;
        while (in >> token) {
            if (token == "name") target = &name;
            else if (token == "value") target = &value;
            else if (target) *target += (target->empty() ? "" : " ") + token;
        }
        if (name == "Hash" && !value.empty()) {
            int mb = std::atoi(value.c_str());
            if (mb >= 1 && mb <= 1024) {
                searcher_.reset(new Searcher(mb));
                searcher_->set_threads(threads_);
            }
        } else if (name == "Threads" && !value.empty()) {
            // Lazy SMP : les threads auxiliaires partagent la table de transposition.
            const int count = std::atoi(value.c_str());
            if (count >= 1 && count <= MAX_THREADS) {
                threads_ = count;
                searcher_->set_threads(threads_);
            }
        } else if (!value.empty() && set_tune_param(name, std::atoi(value.c_str()))) {
            return;
        } else if (name == "EvalFile") {
            // Fichier d'un reseau NNUE ; vide, <empty> ou <internal> : le
            // reseau integre (sans lui, l'evaluation classique) ; <classical> :
            // l'evaluation classique.
            const bool internal = value.empty() || value == "<empty>" || value == "<internal>";
            if (value == "<classical>" || (internal && !HAS_EMBEDDED_NET)) {
                nnue::set_enabled(false);
                searcher_->new_game();  // la table et le cache gardent des evals de l'ancienne evaluation
                log_line("evaluation classique");
                return;
            }
            std::string error;
            if (internal ? load_embedded_net(error) : nnue::load(value, error)) {
                nnue::set_enabled(true);
                searcher_->new_game();
                log_line("reseau NNUE charge : " + (internal ? std::string("integre") : value));
            } else {
                log_line("reseau NNUE refuse (" + error + "), evaluation inchangee");
                send("info string reseau NNUE refuse : " + error);
            }
            // La position courante a ete construite avec l'ancienne evaluation.
            position_.refresh_accumulator();
        }
    }

    void handle_position(std::istringstream& in) {
        std::string token;
        if (!(in >> token)) return;
        Position pos;
        if (token == "fen") {
            std::string fen, part;
            while (in >> part && part != "moves") fen += (fen.empty() ? "" : " ") + part;
            try {
                pos.set_fen(fen);
            } catch (const std::exception& e) {
                log_line(std::string("FEN refusee : ") + e.what());
                return;
            }
            token = part;
        } else if (token == "startpos") {
            if (!(in >> token)) token.clear();
        } else {
            return;
        }
        if (token == "moves") {
            std::string text;
            while (in >> text) {
                Move m = parse_move(pos, text);
                if (m == NO_MOVE) {
                    log_line("coup illegal ou inconnu : " + text);
                    break;
                }
                pos.make_move(m);
            }
        }
        position_ = pos;
    }

    static Move parse_move(Position& pos, const std::string& text) {
        MoveList legal;
        generate_legal(pos, legal);
        for (Move m : legal)
            if (move_to_uci(m) == text) return m;
        return NO_MOVE;
    }

    void handle_go(std::istringstream& in) {
        double wtime = -1, btime = -1, winc = 0, binc = 0, movetime = -1;
        int depth = MAX_PLY;
        bool infinite = false, ponder = false;
        std::string token;
        while (in >> token) {
            if (token == "infinite") {
                infinite = true;
                continue;
            }
            if (token == "ponder") {
                ponder = true;
                continue;
            }
            double value;
            if (!(in >> value)) break;
            if (token == "wtime") wtime = value;
            else if (token == "btime") btime = value;
            else if (token == "winc") winc = value;
            else if (token == "binc") binc = value;
            else if (token == "movetime") movetime = value;
            else if (token == "depth") depth = int(value);
            // movestogo, nodes, mate : ignores.
        }

        if (ponder) uses_ponder_ = true;

        bool white = position_.side_to_move() == WHITE;
        double ms_left = white ? wtime : btime;
        double increment = white ? winc : binc;
        SearchLimits limits;
        std::string clock;
        if (infinite) {
            clock = "infini";
        } else if (movetime >= 0) {
            limits = plan_time(TIME_BUDGET_MS, -1, 0, movetime);
            clock = "movetime " + fixed(movetime / 1000, 2) + "s";
        } else if (ms_left >= 0) {
            limits = plan_time(TIME_BUDGET_MS, ms_left, increment, -1, position_.fullmove_number(),
                               uses_ponder_);
            clock = "pendule " + fixed(ms_left / 1000, 1) + "s +" + fixed(increment / 1000, 1) + "s";
        } else if (depth < MAX_PLY) {
            clock = "profondeur " + std::to_string(depth);
        } else {
            limits = plan_time(TIME_BUDGET_MS, -1, 0, -1);
            clock = "pendule inconnue";
        }
        limits.max_depth = std::max(1, std::min(depth, MAX_PLY));
        if (ponder) clock = "reflexion, " + clock;

        stop_flag_ = false;
        searcher_->clear_stop();
        // Avant le lancement du thread : un ponderhit arrive aussitot apres
        // `go ponder` ne doit pas etre perdu.
        searcher_->set_pondering(ponder);
        const Position root = position_;
        Searcher* searcher = searcher_.get();
        thread_.start([this, root, limits, clock, infinite, searcher]() {
            SearchResult r = searcher->search(root, limits, [](const SearchInfo& info) {
                std::ostringstream out;
                double ms = std::max(info.elapsed_ms, 1.0);
                out << "info depth " << info.depth << " score " << uci_score(info.score) << " nodes " << info.nodes
                    << " nps " << std::uint64_t(info.nodes * 1000.0 / ms) << " time " << std::uint64_t(ms) << " pv";
                for (Move m : info.pv) out << ' ' << move_to_uci(m);
                send(out.str());
            });
            // En mode infini, bestmove n'est envoye qu'apres stop ; en
            // reflexion, qu'apres ponderhit ou stop (meme si la recherche a
            // fini avant, par exemple sur un mat).
            while ((infinite || searcher->pondering()) && !stop_flag_) sleep_ms(1);
            std::string reply = "bestmove " + (r.best == NO_MOVE ? std::string("0000") : move_to_uci(r.best));
            if (r.ponder != NO_MOVE) reply += " ponder " + move_to_uci(r.ponder);
            send(reply);
            log_move(root, r, limits, clock);
        });
    }

    static void log_move(const Position& root, const SearchResult& r, const SearchLimits& limits,
                         const std::string& clock) {
        std::ostringstream out;
        // FEN : le numero de coup est le 6e champ.
        std::istringstream fen(root.fen());
        std::string field, number;
        for (int i = 0; i < 6 && fen >> field; ++i) number = field;
        out << "coup " << number << (root.side_to_move() == WHITE ? ". " : "... ")
            << (r.best == NO_MOVE ? "0000" : move_to_uci(r.best)) << " | " << clock;
        if (r.best == NO_MOVE) {
            out << " | aucun coup legal";
        } else if (r.depth == 0) {
            out << " | coup force, sans recherche";
        } else {
            double seconds = r.elapsed_ms / 1000;
            out << " | budget " << fixed(limits.soft_ms / 1000, 2) << "s (max " << fixed(limits.hard_ms / 1000, 2)
                << "s)";
            if (r.extension > 1) out << ", prolonge x" << fixed(r.extension, 2);
            else if (r.extension < 1) out << ", raccourci x" << fixed(r.extension, 2);
            out << " | recherche " << fixed(seconds, 2) << "s";
            if (r.pondered_ms > 0) out << " dont " << fixed(r.pondered_ms / 1000, 2) << "s de reflexion";
            out << " | profondeur " << r.depth << " | " << r.nodes
                << " noeuds";
            if (seconds > 0) out << ", " << std::uint64_t(r.nodes / seconds) << " n/s";
            out << " | score " << uci_score(r.score);
            // Depasser la limite dure de plus de 50 ms n'est pas normal.
            const double on_clock = r.elapsed_ms - r.pondered_ms;
            if (limits.hard_ms > 0 && on_clock > limits.hard_ms + 50)
                out << " | DEPASSEMENT +" << fixed((on_clock - limits.hard_ms) / 1000, 2) << "s";
        }
        log_line(out.str());
    }

    Position position_;
    // Un `go ponder` a ete recu dans cette partie : les coups devines feront
    // gagner du temps, y compris pour les recherches ordinaires.
    bool uses_ponder_ = false;
    std::unique_ptr<Searcher> searcher_;
    Thread thread_;
    std::atomic<bool> stop_flag_{false};
    int threads_ = 1;
};

// `taudambot bench [profondeur] [reseau]` : recherche a profondeur fixe sur
// quelques positions, graine fixe, avec le reseau integre par defaut. Le total
// de noeuds sert de signature (il ne change que si la recherche change) ; la
// compilation guidee par profil (`make pgo`) s'entraine sur cette commande.
int run_bench(int depth, const char* network) {
    if (network) {
        std::string error;
        if (!nnue::load(network, error)) {
            std::fprintf(stderr, "reseau refuse : %s\n", error.c_str());
            return 1;
        }
    }
    const char* fens[] = {
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        "r1bqkb1r/pp1n1ppp/2p1pn2/3p4/2PP4/2N1PN2/PP3PPP/R1BQKB1R w KQkq - 0 6",
        "r2q1rk1/pp2bppp/2n1pn2/3p4/3P4/2NBPN2/PP3PPP/R2Q1RK1 w - - 0 10",
        "r1b2rk1/2q1bppp/p2p1n2/np2p3/3PP3/5N1P/PPBN1PP1/R1BQR1K1 b - - 0 13",
        "2r3k1/pp3pp1/4p2p/3q4/3P4/P4Q1P/1P3PP1/2R3K1 w - - 0 25",
        "8/5pk1/3r2p1/p6p/P1R4P/6P1/5PK1/8 w - - 0 40",
    };
    Searcher searcher(DEFAULT_HASH_MB);
    std::uint64_t total_nodes = 0;
    double total_ms = 0;
    for (const char* fen : fens) {
        Position pos;
        pos.set_fen(fen);
        searcher.set_seed(1);
        searcher.new_game();
        SearchLimits limits;
        limits.max_depth = depth;
        SearchResult r = searcher.search(pos, limits);
        total_nodes += r.nodes;
        total_ms += r.elapsed_ms;
        std::printf("%-72s %-5s %10s noeuds %8.0f ms\n", fen, move_to_uci(r.best).c_str(),
                    std::to_string(r.nodes).c_str(), r.elapsed_ms);
    }
    std::printf("noeuds %s  n/s %.0f\n", std::to_string(total_nodes).c_str(), total_nodes / (total_ms / 1000.0));
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    init_bitboards();
    init_eval();
    // Avant de creer le moteur : sa position initiale calcule l'accumulateur.
    std::string error;
    if (HAS_EMBEDDED_NET && !load_embedded_net(error)) log_line("reseau integre refuse : " + error);
    if (argc > 1 && std::string(argv[1]) == "bench")
        return run_bench(argc > 2 ? std::atoi(argv[2]) : 13, argc > 3 ? argv[3] : nullptr);
    Engine engine;
    engine.run();
    return 0;
}
