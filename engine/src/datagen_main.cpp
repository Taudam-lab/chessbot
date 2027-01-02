// Generation de donnees d'entrainement pour le NNUE : le moteur joue contre
// lui-meme, a nombre de noeuds fixe, et chaque position calme est enregistree
// avec le score de la recherche et le resultat final de la partie.
//
// Usage :
//   datagen --out FICHIER [--games N] [--minutes M] [--seed S] [--nodes 5000]
//           [--random-plies 8] [--net RESEAU] [--openings FICHIER]
//
// --net : evaluation par ce reseau NNUE au lieu de l'evaluation classique
// (generations suivantes, une fois un premier reseau entraine).
//
// --openings : fichier de FEN (une par ligne, tools/datagen_openings.py) ;
// chaque partie part d'une de ces positions tiree au hasard, puis joue les
// demi-coups au hasard. Des positions de vraies parties suivies de quelques
// coups au hasard (--random-plies 4) varient autant les parties que 8 coups au
// hasard depuis la position initiale, avec moins de positions absurdes.
//
// Une ligne par position, au format texte de « bullet » (entraineur NNUE) :
//   <FEN> | <score> | <resultat>
// score en centipions et resultat (1.0 / 0.5 / 0.0) du point de vue des Blancs.
// Le fichier est ouvert en ajout et vide apres chaque partie : on peut lire un
// fichier en cours d'ecriture, ou relancer avec une autre graine sur le meme.
//
// Un processus = un coeur : pour en occuper plusieurs, lancer plusieurs
// processus avec des graines differentes (tools/datagen.sh). Avec la meme
// graine et les memes options, la sortie est identique.
//
// Deroulement d'une partie :
//   1. 8 ou 9 demi-coups tires au hasard depuis la position initiale, ou
//      depuis une position de --openings (la parite change le camp au trait
//      de la premiere position enregistree) ;
//   2. partie a nombre de noeuds fixe ; elle est jetee si la premiere
//      recherche donne plus de --max-opening-score (ouverture deja perdue) ;
//   3. fin par mat, pat, triple repetition, 50 coups, materiel insuffisant, ou
//      adjudication : gain si un camp a au moins --win-score pendant
//      --win-plies demi-coups de suite, nulle si |score| <= --draw-score pendant
//      --draw-plies demi-coups apres le demi-coup --draw-after, nulle aussi au
//      dela de --max-plies.
//
// Positions gardees : ni echec, ni meilleur coup qui prend ou promeut (le
// score d'une position agitee ne dit pas ce que vaut la position elle-meme),
// ni score de mat, ni position a un seul coup legal (la recherche ne la
// regarde pas).
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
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

struct Options {
    std::string out;
    std::string net;
    std::string openings;
    std::uint64_t games = 0;  // 0 : pas de limite
    double minutes = 0;       // 0 : pas de limite
    std::uint64_t seed = 1;
    std::uint64_t nodes = 5000;
    int random_plies = 8;
    int max_opening_score = 1000;
    int win_score = 1500;
    int win_plies = 4;
    int draw_score = 10;
    int draw_plies = 10;
    int draw_after = 80;
    int max_plies = 400;
};

// splitmix64 : petit, rapide, et une graine 0 ne pose pas de probleme.
class Rng {
public:
    explicit Rng(std::uint64_t seed) : state_(seed) {}
    std::uint64_t next() {
        std::uint64_t z = (state_ += 0x9E3779B97F4A7C15ULL);
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
        return z ^ (z >> 31);
    }

private:
    std::uint64_t state_;
};

struct Record {
    std::string fen;
    int score;  // point de vue des Blancs
};

enum Outcome { BLACK_WINS = 0, DRAW = 1, WHITE_WINS = 2, DISCARDED = -1 };

bool is_draw_by_rule(const Position& pos) {
    return pos.halfmove_clock() >= 100 || pos.is_insufficient_material() || pos.is_repetition();
}

Outcome play_game(Searcher& searcher, Rng& rng, const Options& opt, const std::vector<std::string>& openings,
                  std::vector<Record>& records) {
    records.clear();
    searcher.new_game();
    Position pos;
    if (!openings.empty()) pos.set_fen(openings[rng.next() % openings.size()]);

    const int opening_plies = opt.random_plies + int(rng.next() & 1);
    for (int i = 0; i < opening_plies; ++i) {
        MoveList legal;
        generate_legal(pos, legal);
        if (legal.size == 0) return DISCARDED;
        pos.make_move(legal.moves[rng.next() % legal.size]);
    }

    SearchLimits limits;
    limits.soft_nodes = opt.nodes;
    // Garde-fou : une profondeur commencee juste sous la limite souple peut
    // couter plusieurs fois la precedente.
    limits.hard_nodes = opt.nodes * 8;

    int white_streak = 0, black_streak = 0, draw_streak = 0;
    for (int ply = 0; ply < opt.max_plies; ++ply) {
        MoveList legal;
        generate_legal(pos, legal);
        if (legal.size == 0) {
            if (!pos.in_check()) return DRAW;
            return pos.side_to_move() == WHITE ? BLACK_WINS : WHITE_WINS;
        }
        if (is_draw_by_rule(pos)) return ply == 0 ? DISCARDED : DRAW;

        searcher.set_seed(rng.next());
        SearchResult r = searcher.search(pos, limits);
        if (r.depth == 0) {  // un seul coup legal : pas de score
            pos.make_move(r.best);
            continue;
        }
        const int white_score = pos.side_to_move() == WHITE ? r.score : -r.score;
        if (ply == 0 && std::abs(white_score) > opt.max_opening_score) return DISCARDED;

        if (!pos.in_check() && !is_capture(r.best) && !is_promotion(r.best) && std::abs(r.score) < MATE_THRESHOLD)
            records.push_back(Record{pos.fen(), white_score});

        white_streak = white_score >= opt.win_score ? white_streak + 1 : 0;
        black_streak = white_score <= -opt.win_score ? black_streak + 1 : 0;
        if (white_streak >= opt.win_plies) return WHITE_WINS;
        if (black_streak >= opt.win_plies) return BLACK_WINS;
        draw_streak = (ply >= opt.draw_after && std::abs(white_score) <= opt.draw_score) ? draw_streak + 1 : 0;
        if (draw_streak >= opt.draw_plies) return DRAW;

        pos.make_move(r.best);
    }
    return DRAW;
}

double seconds_since(std::chrono::steady_clock::time_point start) {
    return std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
}

int usage() {
    std::fprintf(stderr,
                 "usage : datagen --out FICHIER [--games N] [--minutes M] [--seed S] [--nodes N]\n"
                 "                [--random-plies N] [--max-opening-score CP] [--win-score CP]\n"
                 "                [--win-plies N] [--draw-score CP] [--draw-plies N] [--draw-after N]\n"
                 "                [--max-plies N] [--net RESEAU] [--openings FICHIER]\n");
    return 2;
}

bool parse_args(int argc, char** argv, Options& opt) {
    for (int i = 1; i < argc; ++i) {
        std::string key = argv[i];
        if (i + 1 >= argc) return false;
        const char* value = argv[++i];
        if (key == "--out") opt.out = value;
        else if (key == "--net") opt.net = value;
        else if (key == "--openings") opt.openings = value;
        else if (key == "--games") opt.games = std::strtoull(value, nullptr, 10);
        else if (key == "--minutes") opt.minutes = std::atof(value);
        else if (key == "--seed") opt.seed = std::strtoull(value, nullptr, 10);
        else if (key == "--nodes") opt.nodes = std::strtoull(value, nullptr, 10);
        else if (key == "--random-plies") opt.random_plies = std::atoi(value);
        else if (key == "--max-opening-score") opt.max_opening_score = std::atoi(value);
        else if (key == "--win-score") opt.win_score = std::atoi(value);
        else if (key == "--win-plies") opt.win_plies = std::atoi(value);
        else if (key == "--draw-score") opt.draw_score = std::atoi(value);
        else if (key == "--draw-plies") opt.draw_plies = std::atoi(value);
        else if (key == "--draw-after") opt.draw_after = std::atoi(value);
        else if (key == "--max-plies") opt.max_plies = std::atoi(value);
        else return false;
    }
    return !opt.out.empty() && opt.nodes > 0 && (opt.games > 0 || opt.minutes > 0);
}

}  // namespace

int main(int argc, char** argv) {
    Options opt;
    if (!parse_args(argc, argv, opt)) return usage();
    init_bitboards();
    init_eval();
    if (!opt.net.empty()) {
        std::string error;
        if (!nnue::load(opt.net, error)) {
            std::fprintf(stderr, "reseau refuse : %s\n", error.c_str());
            return 1;
        }
    }

    std::vector<std::string> openings;
    if (!opt.openings.empty()) {
        std::ifstream in(opt.openings);
        if (!in) {
            std::fprintf(stderr, "impossible d'ouvrir %s\n", opt.openings.c_str());
            return 1;
        }
        for (std::string line; std::getline(in, line);) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            if (!line.empty()) openings.push_back(line);
        }
        if (openings.empty()) {
            std::fprintf(stderr, "aucune position dans %s\n", opt.openings.c_str());
            return 1;
        }
    }

    std::FILE* out = std::fopen(opt.out.c_str(), "a");
    if (!out) {
        std::fprintf(stderr, "impossible d'ouvrir %s\n", opt.out.c_str());
        return 1;
    }

    // 1 Mo de table suffit a quelques milliers de noeuds, et la recherche la
    // vide a chaque coup : plus grande, elle couterait plus a vider qu'a servir.
    Searcher searcher(1);
    Rng rng(opt.seed);
    std::vector<Record> records;
    const char* result_text[3] = {"0.0", "0.5", "1.0"};
    std::uint64_t games = 0, discarded = 0, positions = 0, outcomes[3] = {0, 0, 0};
    const auto start = std::chrono::steady_clock::now();
    double last_report = 0;

    while ((opt.games == 0 || games < opt.games) && (opt.minutes <= 0 || seconds_since(start) < opt.minutes * 60)) {
        Outcome outcome = play_game(searcher, rng, opt, openings, records);
        if (outcome == DISCARDED) {
            ++discarded;
            continue;
        }
        for (const Record& rec : records)
            std::fprintf(out, "%s | %d | %s\n", rec.fen.c_str(), rec.score, result_text[outcome]);
        std::fflush(out);
        ++games;
        ++outcomes[outcome];
        positions += records.size();

        double elapsed = seconds_since(start);
        if (elapsed - last_report >= 30 || games == opt.games) {
            last_report = elapsed;
            // Pas de %llu : le printf de MinGW (msvcrt) ne le connait pas.
            std::ostringstream line;
            line << games << " parties (" << discarded << " jetees), " << positions << " positions, "
                 << std::uint64_t(positions / elapsed) << " positions/s, Blancs/nulles/Noirs = "
                 << outcomes[WHITE_WINS] << "/" << outcomes[DRAW] << "/" << outcomes[BLACK_WINS] << "\n";
            std::fputs(line.str().c_str(), stderr);
            std::fflush(stderr);  // redirige vers un fichier, msvcrt le garderait en tampon
        }
    }
    std::fclose(out);
    return 0;
}
