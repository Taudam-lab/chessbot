// Moteur UCI : l'executable que lance lichess-bot (ou toute interface UCI).
//
// Commandes gerees : uci, isready, ucinewgame, setoption (Hash, EvalFile), position
// (startpos / fen, suivi de moves), go (wtime btime winc binc movestogo
// movetime depth infinite ponder), ponderhit, stop, quit.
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

namespace {

const char* ENGINE_NAME = "Taudambot";
const char* ENGINE_AUTHOR = "Montaigne";
// Plafond de reflexion sans pendule, en ms (bot « lichess » du registre).
constexpr double TIME_BUDGET_MS = 120000;
constexpr int DEFAULT_HASH_MB = 16;

// Thread minimal. Le MinGW de developpement (modele de threads win32) ne
// fournit pas std::thread : on passe alors par l'API Windows.
class Thread {
public:
    void start(std::function<void()> fn) {
        join();
        fn_ = std::move(fn);
#if defined(_WIN32)
        handle_ = CreateThread(nullptr, 0, &Thread::trampoline, this, 0, nullptr);
#else
        thread_.reset(new std::thread(fn_));
#endif
    }

    void join() {
#if defined(_WIN32)
        if (handle_) {
            WaitForSingleObject(handle_, INFINITE);
            CloseHandle(handle_);
            handle_ = nullptr;
        }
#else
        if (thread_ && thread_->joinable()) thread_->join();
        thread_.reset();
#endif
    }

    ~Thread() { join(); }

private:
    std::function<void()> fn_;
#if defined(_WIN32)
    HANDLE handle_ = nullptr;
    static DWORD WINAPI trampoline(LPVOID self) {
        static_cast<Thread*>(self)->fn_();
        return 0;
    }
#else
    std::unique_ptr<std::thread> thread_;
#endif
};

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
                send("option name EvalFile type string default <empty>");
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
            if (mb >= 1 && mb <= 1024) searcher_.reset(new Searcher(mb));
        } else if (!value.empty() && set_tune_param(name, std::atoi(value.c_str()))) {
            return;
        } else if (name == "EvalFile") {
            // Reseau NNUE ; vide (ou <empty>) : evaluation classique.
            if (value.empty() || value == "<empty>") {
                nnue::set_enabled(false);
                log_line("evaluation classique");
                return;
            }
            std::string error;
            if (nnue::load(value, error)) {
                nnue::set_enabled(true);
                log_line("reseau NNUE charge : " + value);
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
            limits = plan_time(TIME_BUDGET_MS, ms_left, increment, -1, position_.fullmove_number());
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
    std::unique_ptr<Searcher> searcher_;
    Thread thread_;
    std::atomic<bool> stop_flag_{false};
};

}  // namespace

int main() {
    init_bitboards();
    init_eval();
    Engine engine;
    engine.run();
    return 0;
}
