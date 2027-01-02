// Recherche : portage de `app/bots/minimax.py` (version deployee v3).
//
// Approfondissement iteratif, negamax alpha-beta avec PVS, table de
// transposition, null move, LMR, extension d'echec, killers et historique,
// quiescence avec delta pruning, gestion du temps a deux limites. Lazy SMP :
// avec plusieurs threads, des recherches auxiliaires tournent en parallele et
// remplissent la table de transposition partagee ; seul le thread principal
// gere le temps et choisit le coup. Memes
// constantes et memes regles que la version Python ; seuls l'ordre des coups a
// egalite de tri et la table de transposition (taille fixe ici) different.
#pragma once

#include <atomic>
#include <cstdint>
#include <cstdlib>
#include <functional>
#include <memory>
#include <string>
#include <vector>

#include "movegen.h"
#include "position.h"

namespace chess {

class Thread;

constexpr int MATE_SCORE = 1000000;
constexpr int MATE_THRESHOLD = MATE_SCORE - 1000;  // au-dela, le score encode un mat
constexpr int INFINITE_SCORE = MATE_SCORE + 1;
constexpr int MAX_PLY = 64;

struct SearchLimits {
    int max_depth = MAX_PLY;
    // Limite souple : pas de nouvelle profondeur au-dela. Limite dure : la
    // recherche est coupee net. En millisecondes ; <= 0 = pas de limite.
    double soft_ms = 0;
    double hard_ms = 0;
    // Memes limites en noeuds (0 = pas de limite) : une recherche limitee
    // ainsi joue pareil quelle que soit la charge de la machine, ce que veut
    // la generation de donnees (`datagen`).
    std::uint64_t soft_nodes = 0;
    std::uint64_t hard_nodes = 0;
    bool use_quiescence = true;
};

// Budget d'un coup (meme principe que `MinimaxBot.search` en Python).
// `time_budget_ms` : plafond du bot ; `ms_left` < 0 : pas de pendule ;
// `movetime_ms` >= 0 : temps impose pour ce coup ; `fullmove` : numero du coup
// dans la partie, qui regle la part de la pendule a depenser ; `uses_ponder` :
// on reflechit aussi sur le temps adverse dans cette partie.
SearchLimits plan_time(double time_budget_ms, double ms_left, double increment_ms, double movetime_ms,
                       int fullmove = 1, bool uses_ponder = false);

struct SearchInfo {
    int depth;
    int score;  // centipions, du point de vue du camp au trait a la racine
    std::uint64_t nodes;
    double elapsed_ms;
    std::vector<Move> pv;
};

struct SearchResult {
    Move best = NO_MOVE;
    Move ponder = NO_MOVE;  // reponse attendue de l'adversaire (2e coup de la variante principale)
    int score = 0;
    int depth = 0;  // derniere profondeur terminee
    std::uint64_t nodes = 0;
    double elapsed_ms = 0;
    double pondered_ms = 0;  // part de elapsed_ms passee en reflexion, pendule arretee
    double extension = 1.0;  // facteur applique a la limite souple (< 1 : coup stable)
};

class Searcher {
public:
    explicit Searcher(int tt_megabytes = 16);
    ~Searcher();
    Searcher(const Searcher&) = delete;
    Searcher& operator=(const Searcher&) = delete;

    // Nombre total de threads de recherche (1 = pas de thread auxiliaire).
    // A appeler hors recherche.
    void set_threads(int count);

    // Cherche le meilleur coup de `pos` (la position n'est pas modifiee).
    // `on_iteration` est appele a chaque profondeur terminee.
    SearchResult search(const Position& pos, const SearchLimits& limits,
                        const std::function<void(const SearchInfo&)>& on_iteration = {});

    // Interrompt la recherche en cours au plus vite (commande UCI `stop`).
    // Le drapeau n'est pas remis a zero par `search` : un stop arrive avant
    // le demarrage effectif du thread de recherche serait perdu. C'est a
    // l'appelant de le baisser avec `clear_stop` avant de lancer la recherche.
    void stop() { stop_requested_ = true; }
    void clear_stop() { stop_requested_ = false; }

    // Reflexion sur le temps adverse (UCI `go ponder`). A poser avant de
    // lancer la recherche : la pendule ne court pas, la recherche approfondit
    // sans limite de temps. `ponderhit` (l'adversaire a joue le coup attendu)
    // met la pendule en marche : la limite souple compte le temps deja
    // reflechi, la limite dure part du ponderhit.
    void set_pondering(bool on) { pondering_ = on; }
    void ponderhit() { pondering_ = false; }
    bool pondering() const { return pondering_; }

    // Graine du melange des coups a la racine : fixe pour des essais
    // reproductibles, sinon tiree de l'horloge.
    void set_seed(std::uint64_t seed) { rng_state_ = seed ? seed : 1; }

    // Nouvelle partie : oublie ce qui est garde d'un coup a l'autre
    // (historiques, table de transposition).
    void new_game();

private:
    // Contenu d'une entree de la table.
    struct TTData {
        // Recherche qui a ecrit l'entree. Une entree plus ancienne que
        // oldest_generation_ compte comme vide : la table se vide sans cout.
        std::uint32_t generation;
        std::int32_t score;
        std::int16_t depth;
        std::uint8_t flag;
        Move move;
        std::int16_t eval;  // evaluate() de la position, avant correction ; NO_EVAL si inconnue
    };
    static constexpr int NO_EVAL = -32768;
    // Entree en memoire, partagee entre threads sans verrou : `check` vaut
    // cle ^ low ^ high. Une entree melangee par deux ecritures simultanees ne
    // repond plus a sa cle et passe pour vide. Acces atomiques sans ordre
    // impose : sur x86-64, de simples lectures et ecritures.
    struct TTEntry {
        std::atomic<std::uint64_t> check;
        std::atomic<std::uint64_t> low;   // generation (32 bits hauts), score (32 bas)
        std::atomic<std::uint64_t> high;  // eval (16 bits hauts), coup (16), libre (8), borne (8), profondeur (16)

        std::uint64_t load(TTData& out) const;  // rend la cle
        void save(std::uint64_t key, const TTData& data);
    };
    static_assert(sizeof(TTEntry) == 24, "taille d'une entree de la table");

    struct TimeUp {};

    // `known_check` : le camp au trait est-il en echec (1 / 0), si l'appelant
    // l'a deja calcule ; -1 sinon.
    // `excluded` : coup a ignorer, pour verifier que le coup de la table est
    // nettement meilleur que les autres (extensions singulieres).
    // `cut_node` : on s'attend a ce qu'un coup depasse beta (fenetre nulle, apres
    // un noeud ou l'on attendait l'inverse) ; ne sert qu'a la LMR logarithmique.
    int negamax(int depth, int alpha, int beta, int ply, int known_check = -1, Move excluded = NO_MOVE,
                bool cut_node = false);
    // `raw_eval` : evaluate() de la position si l'appelant la connait.
    int quiescence(int alpha, int beta, int ply, bool in_check, int raw_eval = NO_EVAL);

    // Coups d'un noeud, generes par etapes : coup de la table, prises, coups
    // calmes, prises perdantes. Un noeud qui coupe tot ne genere pas le reste.
    struct MovePicker {
        enum Stage { TT_MOVE, GENERATE_CAPTURES, CAPTURES, GENERATE_QUIETS, QUIETS, LOSING_CAPTURES };
        MovePicker(Move tt, int node_ply) : tt_move(tt), ply(node_ply) {}
        int stage = TT_MOVE;
        Move tt_move;
        int ply;
        int left = 0;  // coups encore a prendre a cette etape
        MoveList moves;
        int scores[256];
        MoveList losing;  // prises perdantes (SEE_ORDER), dans l'ordre ou elles seront cherchees
        int next_losing = 0;
    };
    // Prochain coup pseudo-legal a chercher, NO_MOVE quand il n'y en a plus.
    Move next_move(MovePicker& picker) const;
    // Une profondeur entiere : recherche a la racine dans la fenetre d'aspiration
    // autour de `previous_score`, elargie tant que le score en sort.
    void search_depth(int depth, Move first, int previous_score, Move& best_move, int& best_score);
    void search_root(int depth, Move previous_best, int alpha, int beta, Move& best_move, int& best_score);
    int move_score(Move m, Move tt_move, int ply) const;
    int capture_score(Move m) const;
    // Historique d'un coup calme : (camp, depart, arrivee), plus la continuation.
    int quiet_history(Move m, int ply) const;
    bool is_draw(int ply) const;
    void check_time();
    void poll_ponderhit();
    double hard_deadline() const;
    double elapsed_ms() const;
    double counted_ms() const;
    std::vector<Move> principal_variation(Move first, int max_length);
    void record_killer(Move m, int ply);
    void update_history(Move m, int bonus, int ply);
    // Eval statique corrigee. `raw` : evaluate() de la position, calculee ici si
    // elle vaut NO_EVAL.
    int corrected_eval(int& raw);
    // evaluate() de la position, lue dans eval_cache_ si elle y est : une eval sur
    // cinq porte sur une position evaluee peu avant (+6 % de n/s).
    int cached_eval();
    void update_correction(int error, int depth);
    // Numero « piece, case d'arrivee » du coup joue `back` demi-coups avant le
    // noeud `ply` ; -1 si inconnu (avant la racine) ou coup nul.
    int previous_move(int ply, int back) const { return ply >= back ? moved_[ply - back] : -1; }
    int moved_index(Move m) const { return pos_.piece_on(move_from(m)) * 64 + move_to(m); }
    std::uint64_t next_random();

    // Thread auxiliaire : partage la table de `main`, a ses propres killers,
    // historiques et graine.
    Searcher(Searcher& main, int index);
    void init_heuristics();
    // Mise en place commune a tous les threads au debut d'une recherche.
    void prepare(const Position& root, const SearchLimits& limits);
    // Boucle d'un thread auxiliaire : approfondit jusqu'a `stop`.
    void helper_search(int index);
    void start_helpers(const Position& root);
    void stop_helpers();

    bool probe(std::uint64_t key, TTData& out) const;
    void store(std::uint64_t key, int score, int depth, std::uint8_t flag, Move move, int raw_eval);
    // Charge en cache l'entree de la position de cle `key`. Appele avant de jouer
    // un coup (Position::key_after) : le chargement se fait pendant le coup et les
    // tests de legalite et d'echec, avant le sondage du noeud fils. Le faire juste
    // apres le coup coute 2 % de n/s.
    void prefetch_tt(std::uint64_t key) const {
#if defined(__GNUC__)
        __builtin_prefetch(&tt_[key & tt_mask_]);
#else
        (void)key;
#endif
    }

    Position pos_;
    SearchLimits limits_;
    // Table de transposition, allouee a la main (voir le constructeur) pour
    // pouvoir l'aligner et demander des grandes pages.
    struct FreeDeleter {
        void operator()(void* p) const { std::free(p); }
    };
    std::unique_ptr<TTEntry[], FreeDeleter> tt_storage_;  // vide pour un thread auxiliaire
    TTEntry* tt_ = nullptr;
    std::vector<std::unique_ptr<Searcher>> helpers_;
    std::vector<std::unique_ptr<Thread>> helper_threads_;
    std::uint64_t tt_mask_ = 0;
    std::uint32_t generation_ = 0;
    std::uint32_t oldest_generation_ = 1;
    int previous_depth_ = 0;  // profondeur atteinte au coup precedent (0 : debut de partie)
    Move killers_[2 * MAX_PLY + 8][2];
    int history_[2][64][64];
    // Historique de continuation : valeur d'un coup calme (piece, arrivee)
    // sachant un coup precedent (piece, arrivee). Table a plat, par coup precedent.
    static constexpr int PIECE_SQUARES = 12 * 64;
    std::vector<std::int16_t> continuation_;
    int moved_[2 * MAX_PLY + 8];  // coup joue a chaque demi-coup de la branche
    // Historique de correction : erreur habituelle de l'eval statique, par camp
    // au trait, selon les pions puis les pieces de chaque camp.
    static constexpr int CORRECTION_SIZE = 1 << 14;
    static constexpr int CORRECTION_TABLES = 3;
    std::vector<std::int16_t> correction_;
    void correction_slots(int (&slots)[CORRECTION_TABLES]) const;
    // Dernieres evals calculees, une case par position : 48 bits hauts de la cle,
    // puis l'eval sur 16 bits. 2 Mo : plus petit, moins de doublons evites ; 8 Mo
    // n'est pas plus rapide.
    static constexpr std::size_t EVAL_CACHE_SIZE = std::size_t(1) << 18;
    std::vector<std::uint64_t> eval_cache_;
    int static_evals_[2 * MAX_PLY + 8];  // eval statique a chaque demi-coup (-INFINITE_SCORE en echec)
    int root_depth_ = 0;
    std::uint64_t nodes_ = 0;
    Move partial_best_ = NO_MOVE;
    std::atomic<bool> stop_requested_{false};
    std::uint64_t rng_state_;
    // Horloge en millisecondes depuis le debut de la recherche.
    std::int64_t start_ticks_ = 0;
    double hard_deadline_ms_ = 0;
    double soft_deadline_ms_ = 0;
    // Ecrit par le thread UCI ; le reste n'est lu que par la recherche.
    std::atomic<bool> pondering_{false};
    bool ponder_search_ = false;  // recherche lancee par `go ponder`
    double ponderhit_ms_ = -1;    // instant du ponderhit vu par la recherche (< 0 : pas encore)
    bool ponder_stop_ = false;    // au ponderhit, le temps prevu etait deja ecoule
};

// Constantes de recherche reglables sans recompiler : options UCI entieres,
// pour le reglage automatique par SPSA (tools/spsa.py).
struct TuneParam {
    const char* name;
    int* value;
    int min;
    int max;
};
const std::vector<TuneParam>& tune_params();
// Vrai si `name` est un parametre reglable ; la valeur est bornee a [min, max].
bool set_tune_param(const std::string& name, int value);

}  // namespace chess
