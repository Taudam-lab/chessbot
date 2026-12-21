"""Arene bot-vs-bot : fait jouer deux bots du registre l'un contre l'autre et
affiche un score.

Outil de developpement : les bots sont appeles directement en process, sans
passer par UCI ni par le reseau.

Options :
- `--tc 60+1` : une pendule par camp (base en secondes + increment par coup).
  Chaque bot recoit son temps restant comme sur Lichess, son temps reel de
  reflexion est decompte, et une pendule a zero perd la partie. Sans `--tc`,
  chaque bot pense a son budget fixe (`time_budget`, declare dans
  `app/bots/__init__.py`) : la gestion du temps n'est alors pas testee.
- `--openings` : chaque paire de parties part d'une ligne de theorie de
  `tools/build_book.py`, couleurs inversees entre les deux parties de la paire.
  Sans cela toutes les parties partent de la position initiale et se
  ressemblent beaucoup.
- `--opening-prefix "e4 c5"` : avec `--openings`, ne garde que les lignes qui
  commencent par ces coups (ici les Siciliennes), pour mesurer le bot sur une
  famille d'ouvertures.
- `--start-moves "d4 d5"` : toutes les parties partent de ces coups (le livre,
  s'il y en a un, prend le relais), couleurs inversees une partie sur deux.
- `--workers N` : parties en parallele, une par process (la recherche est
  CPU-bound, des fils seraient bloques par le GIL).
- `--book-a FICHIER` / `--book-b FICHIER` : le bot joue d'abord dans un livre
  Polyglot, comme lichess-bot en production (`selection: weighted_random`,
  `max_depth: 10` coups complets) : tant que la position est dans le livre, il
  joue un coup tire au sort selon les poids, sans reflechir (sa pendule ne perd
  presque rien et gagne l'increment). Sert a mesurer l'apport d'un livre :
  `--book-a lichess-bot-service/book.bin` contre le meme bot sans livre.
  `--book-select-a best` (ou `-b`) joue toujours le coup de plus gros poids,
  comme `selection: best_move` dans lichess-bot.
- `--eval-a FICHIER` / `--eval-b FICHIER` : remplace l'evaluation du bot par
  une evaluation reglee (`data/tuned_<mode>.json`, cf. `tools/tune_eval.py`),
  ou, pour un moteur UCI (`cpp`, `cpp-dev`), par un reseau NNUE (`.bin` de
  `tools/train_nnue768.py`, passe en option UCI `EvalFile`).
  Le reste du bot (recherche, gestion du temps) ne change pas : on mesure
  l'effet des seules constantes.

Le bilan donne le score, l'ecart Elo avec sa marge a 95 % et la probabilite
que A soit plus fort que B (voir `tools/match_stats.py`).

- `--sprt 0,10` : test sequentiel (SPRT, alpha = beta = 0,05) entre H0 « A ne
  gagne que 0 Elo » et H1 « A gagne 10 Elo » (Elo logistique). Le match s'arrete
  des que le rapport de vraisemblance (LLR) sort de [-2,94 ; +2,94] ; `--games`
  devient un plafond. Le LLR se calcule sur les paires de parties (meme
  ouverture, couleurs inversees : modele pentanomial, comme Fishtest), ce qui
  retire la part du hasard due a l'ouverture.

Piste non traitee : mode a profondeur ou noeuds fixes, pour des resultats
reproductibles d'un run a l'autre.

Usage (depuis la racine du projet) :
    python -m tools.arena --bot-a random --bot-b normal --games 10
    python -m tools.arena --bot-a normal --bot-b lichess --tc 10+0.1 --openings --games 40 --workers 6
    python -m tools.arena --bot-a cpp --bot-b cpp --book-a lichess-bot-service/book.bin --tc 60+1 --games 200 --workers 6
"""

from __future__ import annotations

import argparse
import math
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, replace

import chess
import chess.polyglot

from app.bots import get_bot
from tools.build_book import OPENING_LINES
from tools.match_stats import match_stats

DEFAULT_GAMES = 10
#: Garde-fou contre une partie qui ne se termine jamais (bug de repetition,
#: bot qui refuse de mater). Une partie humaine depasse rarement 150 coups.
DEFAULT_MAX_PLIES = 300

#: Au-dela, un bot sans pendule reflechit si longtemps par coup que le match
#: devient interminable : c'est le signe qu'il attend une pendule (`--tc`).
_LONG_BUDGET_WARNING = 10.0
#: Coeurs laisses libres quand la pendule tourne : des parties qui se disputent
#: le processeur jouent moins vite que prevu et faussent la gestion du temps.
_FREE_CORES_WITH_CLOCK = 2


@dataclass(frozen=True)
class TimeControl:
    base_ms: int
    increment_ms: int

    @classmethod
    def parse(cls, text: str) -> TimeControl:
        """`60+1` : 60 s plus 1 s par coup. `60` : sans increment."""
        base, _, increment = text.partition("+")
        try:
            return cls(round(float(base) * 1000), round(float(increment or 0) * 1000))
        except ValueError:
            raise argparse.ArgumentTypeError(
                f"cadence invalide : {text!r} (attendu par exemple : 60+1)"
            ) from None

    def __str__(self) -> str:
        return f"{self.base_ms / 1000:g}+{self.increment_ms / 1000:g}"


#: Profondeur du livre dans lichess-bot : `max_depth` (10 coups complets dans
#: lichess-bot-service/config.yml) * 2 - 1 coups deja joues au plus.
BOOK_MAX_PLIES = 10 * 2 - 1


#: Choix du coup dans le livre, comme `polyglot.selection` de lichess-bot :
#: tirage pondere (`weighted_random`) ou coup de plus gros poids (`best_move`).
BOOK_SELECTIONS = ("weighted", "best")


class BookBot:
    """Un bot qui joue d'abord dans un livre Polyglot, comme lichess-bot."""

    def __init__(self, bot, book_path: str, selection: str = "weighted") -> None:
        self.bot = bot
        self.book_path = book_path
        self.selection = selection
        self._reader: chess.polyglot.MemoryMappedReader | None = None

    def __getattr__(self, name: str):
        return getattr(self.bot, name)

    def choose_move(self, board: chess.Board, **kwargs) -> chess.Move | None:
        if len(board.move_stack) <= BOOK_MAX_PLIES:
            if self._reader is None:
                self._reader = chess.polyglot.open_reader(self.book_path)
            try:
                if self.selection == "best":
                    return self._reader.find(board).move
                return self._reader.weighted_choice(board).move
            except IndexError:  # position absente du livre
                pass
        return self.bot.choose_move(board, **kwargs)


@dataclass(frozen=True)
class GameResult:
    #: `chess.WHITE`, `chess.BLACK`, ou None pour une nulle.
    winner: chess.Color | None
    #: Vrai si une pendule est tombee a zero.
    on_time: bool
    #: Temps restant (Blancs, Noirs) en fin de partie, en ms ; None sans pendule.
    clocks: tuple[int, int] | None


@dataclass(frozen=True)
class _GameSpec:
    index: int
    a_plays_white: bool
    opening_name: str | None
    #: Coups de l'ouverture, en SAN, joues avant que les bots prennent la main.
    opening: tuple[str, ...]


@dataclass
class _Score:
    wins_a: int = 0
    wins_b: int = 0
    draws: int = 0
    time_losses_a: int = 0
    time_losses_b: int = 0
    #: Verdict du SPRT ("H1", "H0" ou "" s'il n'a pas conclu).
    sprt_verdict: str = ""
    sprt_llr: float = 0.0

    def record(self, winner: str | None, on_time: bool = False) -> None:
        if winner == "a":
            self.wins_a += 1
            self.time_losses_b += on_time
        elif winner == "b":
            self.wins_b += 1
            self.time_losses_a += on_time
        else:
            # Une pendule tombee face a un camp qui ne peut plus mater donne
            # la nulle : ce n'est pas compte comme une defaite au temps.
            self.draws += 1


def _play_game(
    bot_white,
    bot_black,
    max_plies: int,
    time_control: TimeControl | None = None,
    opening: tuple[str, ...] = (),
) -> GameResult:
    """Joue une partie entre deux bots.

    `claim_draw=True` fait compter les nulles reclamables (repetition, regle
    des 50 coups) : sans ca, une partie moteur-contre-moteur peut boucler bien
    au-dela de `max_plies` avant qu'une nulle "automatique" (mat, pat, materiel
    insuffisant) ne survienne.
    """
    board = chess.Board()
    for san in opening:
        board.push_san(san)

    clocks: dict[chess.Color, int] | None = None
    if time_control is not None:
        clocks = {chess.WHITE: time_control.base_ms, chess.BLACK: time_control.base_ms}

    def clock_pair() -> tuple[int, int] | None:
        return None if clocks is None else (clocks[chess.WHITE], clocks[chess.BLACK])

    plies = 0
    while not board.is_game_over(claim_draw=True) and plies < max_plies:
        color = board.turn
        bot = bot_white if color == chess.WHITE else bot_black
        if clocks is None:
            move = bot.choose_move(board)
        else:
            started = time.monotonic()
            move = bot.choose_move(
                board, ms_left=clocks[color], increment_ms=time_control.increment_ms
            )
            clocks[color] -= round((time.monotonic() - started) * 1000)
            if clocks[color] < 0:
                # Comme sur Lichess : perdre au temps face a un camp qui n'a
                # plus de quoi mater donne la nulle.
                opponent = not color
                winner = None if board.has_insufficient_material(opponent) else opponent
                return GameResult(winner, on_time=True, clocks=clock_pair())
            # L'increment est rendu apres le coup, comme sur une vraie pendule.
            clocks[color] += time_control.increment_ms
        if move is None:
            break
        board.push(move)
        plies += 1

    outcome = board.outcome(claim_draw=True)
    winner = None if outcome is None else outcome.winner
    return GameResult(winner, on_time=False, clocks=clock_pair())


def _opening_lines(prefix: str | None = None) -> list:
    """Lignes de `OPENING_LINES` qui commencent par les coups `prefix` (SAN
    separes par des espaces, ex. "e4 c5"), ou toutes sans prefixe."""
    if not prefix:
        return OPENING_LINES
    wanted = prefix.split()
    lines = [line for line in OPENING_LINES if line[1][: len(wanted)] == wanted]
    if not lines:
        raise SystemExit(f"Aucune ligne d'ouverture ne commence par {prefix!r}")
    return lines


def _game_specs(
    games: int, openings: bool, opening_prefix: str | None = None, start_moves: str | None = None
) -> list[_GameSpec]:
    """Parties appariees : A joue Blancs sur les parties paires, Noirs sur les
    impaires, et les deux parties d'une paire partent de la meme ouverture.
    Sans cela, l'avantage du trait et le choix d'ouverture fausseraient le
    score. `opening_prefix` restreint les ouvertures a une famille ;
    `start_moves` fait partir toutes les parties des memes coups."""
    if start_moves:
        return [_GameSpec(index, index % 2 == 0, start_moves, tuple(start_moves.split())) for index in range(games)]
    lines = _opening_lines(opening_prefix)
    specs = []
    for index in range(games):
        if openings:
            name, moves, _weight = lines[(index // 2) % len(lines)]
            specs.append(_GameSpec(index, index % 2 == 0, name, tuple(moves)))
        else:
            specs.append(_GameSpec(index, index % 2 == 0, None, ()))
    return specs


def _play_spec(bot_a, bot_b, spec: _GameSpec, max_plies: int, time_control) -> GameResult:
    white, black = (bot_a, bot_b) if spec.a_plays_white else (bot_b, bot_a)
    return _play_game(white, black, max_plies, time_control, spec.opening)


def _uci_option(text: str) -> tuple[str, str]:
    """`Hash=256` : option UCI envoyee au demarrage du moteur."""
    name, equal, value = text.partition("=")
    if not (name and equal and value):
        raise argparse.ArgumentTypeError(f"option invalide : {text!r} (attendu par exemple : Hash=256)")
    return name, value


def _resolve_bot(
    name: str,
    eval_path: str | None = None,
    book_path: str | None = None,
    book_select: str = "weighted",
    options: tuple[tuple[str, str], ...] = (),
):
    """Bot du registre, avec au besoin une evaluation reglee a la place de la
    sienne, des options UCI et un livre d'ouvertures. None si le nom est inconnu."""
    bot = get_bot(name)
    if bot is not None and options:
        if not hasattr(bot, "options"):
            raise SystemExit(f"{name} n'est pas un moteur UCI : pas d'options a lui passer")
        bot = replace(bot, options={**bot.options, **dict(options)})
    if bot is not None and book_path is not None:
        if not os.path.exists(book_path):
            raise SystemExit(f"Livre introuvable : {book_path}")
        return BookBot(_resolve_bot(name, eval_path, options=options), book_path, book_select)
    if bot is None or eval_path is None:
        return bot
    if hasattr(bot, "options") and eval_path.endswith(".bin"):
        if not os.path.exists(eval_path):
            raise SystemExit(f"Reseau introuvable : {eval_path}")
        return replace(bot, options={**bot.options, "EvalFile": os.path.abspath(eval_path)})
    if not hasattr(bot, "evaluate_fn"):
        raise SystemExit(f"{name} n'a pas d'evaluation a remplacer")
    # Import tardif : l'arene reste utilisable sans ce module.
    from app.bots.tuned_eval import load_evaluate_fn

    return replace(bot, evaluate_fn=load_evaluate_fn(eval_path))


def _play_spec_by_name(
    name_a: str,
    name_b: str,
    spec: _GameSpec,
    max_plies: int,
    time_control,
    eval_a: str | None = None,
    eval_b: str | None = None,
    book_a: str | None = None,
    book_b: str | None = None,
    book_select_a: str = "weighted",
    book_select_b: str = "weighted",
    options_a: tuple[tuple[str, str], ...] = (),
    options_b: tuple[tuple[str, str], ...] = (),
) -> tuple[_GameSpec, GameResult]:
    """Point d'entree d'un worker. Les bots sont retrouves par leur nom : seuls
    des noms, des chemins et des resultats traversent la frontiere entre
    process."""
    bot_a = _resolve_bot(name_a, eval_a, book_a, book_select_a, options_a)
    bot_b = _resolve_bot(name_b, eval_b, book_b, book_select_b, options_b)
    try:
        return spec, _play_spec(bot_a, bot_b, spec, max_plies, time_control)
    finally:
        # Un bot avec un reseau est recree a chaque partie (`_resolve_bot`), et
        # son moteur avec : sans fermeture, ils s'accumulent (2 par partie,
        # ~20 Mo chacun avec net2-512) jusqu'a saturer la memoire.
        for bot in (bot_a, bot_b):
            close = getattr(bot, "close", None)
            if close is not None:
                close()


def _record_and_print(spec: _GameSpec, result: GameResult, games: int, score: _Score) -> str | None:
    if result.winner is None:
        winner = None
    elif (result.winner == chess.WHITE) == spec.a_plays_white:
        winner = "a"
    else:
        winner = "b"
    score.record(winner, result.on_time)

    outcome = {"a": "A", "b": "B", None: "nulle"}[winner]
    if result.on_time:
        outcome += " (au temps)"
    line = f"Partie {spec.index + 1}/{games} : {'A' if spec.a_plays_white else 'B'} a les Blancs"
    if spec.opening_name:
        line += f", {spec.opening_name}"
    line += f" -> {outcome}"
    if result.clocks is not None:
        white_ms, black_ms = result.clocks
        line += f"  [pendules : Blancs {white_ms / 1000:.1f}s, Noirs {black_ms / 1000:.1f}s]"
    print(line, flush=True)
    return winner


#: Bornes du LLR pour alpha = beta = 0,05.
SPRT_ALPHA = SPRT_BETA = 0.05


def _logistic(elo: float) -> float:
    return 1 / (1 + 10 ** (-elo / 400))


class _Sprt:
    """SPRT pentanomial : chaque paire (meme ouverture, couleurs inversees)
    donne un score moyen de A parmi 0, 1/4, 1/2, 3/4, 1. Avec la moyenne mu et
    la variance var de ces scores sur N paires, l'approximation normale donne
    LLR = N (s1 - s0) (2 mu - s0 - s1) / (2 var), ou s0 et s1 sont les scores
    attendus sous H0 et H1."""

    def __init__(self, elo0: float, elo1: float) -> None:
        self.s0, self.s1 = _logistic(elo0), _logistic(elo1)
        self.lower = math.log(SPRT_BETA / (1 - SPRT_ALPHA))
        self.upper = math.log((1 - SPRT_BETA) / SPRT_ALPHA)
        self.pending: dict[int, float] = {}
        self.counts = [0] * 5  # paires a 0, 1/4, 1/2, 3/4 et 1 point (sur 1) pour A

    def add(self, index: int, score_a: float) -> None:
        pair = index // 2
        if pair in self.pending:
            self.counts[round((self.pending.pop(pair) + score_a) * 2)] += 1
        else:
            self.pending[pair] = score_a

    def llr(self) -> float:
        n = sum(self.counts)
        if n == 0:
            return 0.0
        mu = sum(k / 4 * c for k, c in enumerate(self.counts)) / n
        var = sum((k / 4) ** 2 * c for k, c in enumerate(self.counts)) / n - mu * mu
        if var <= 0:
            return 0.0
        return n * (self.s1 - self.s0) * (2 * mu - self.s0 - self.s1) / (2 * var)

    def verdict(self) -> str:
        llr = self.llr()
        return "H1" if llr >= self.upper else "H0" if llr <= self.lower else ""


def run_match_with_bots(
    bot_a,
    bot_b,
    games: int,
    max_plies: int,
    time_control: TimeControl | None = None,
    openings: bool = False,
    opening_prefix: str | None = None,
    start_moves: str | None = None,
) -> _Score:
    """Comme `run_match`, mais avec des bots deja instancies, en sequence :
    permet de tester un bot hors registre (ex. `tools/arena_nnue.py`) sans
    passer par `get_bot`.
    """
    score = _Score()
    for spec in _game_specs(games, openings, opening_prefix, start_moves):
        result = _play_spec(bot_a, bot_b, spec, max_plies, time_control)
        _record_and_print(spec, result, games, score)
    return score


def run_match(
    name_a: str,
    name_b: str,
    games: int,
    max_plies: int,
    time_control: TimeControl | None = None,
    openings: bool = False,
    workers: int = 1,
    eval_a: str | None = None,
    eval_b: str | None = None,
    book_a: str | None = None,
    book_b: str | None = None,
    book_select_a: str = "weighted",
    book_select_b: str = "weighted",
    opening_prefix: str | None = None,
    start_moves: str | None = None,
    options_a: tuple[tuple[str, str], ...] = (),
    options_b: tuple[tuple[str, str], ...] = (),
    sprt: tuple[float, float] | None = None,
) -> _Score:
    bot_a = _resolve_bot(name_a, eval_a, book_a, book_select_a, options_a)
    bot_b = _resolve_bot(name_b, eval_b, book_b, book_select_b, options_b)
    if bot_a is None:
        raise SystemExit(f"Bot inconnu : {name_a}")
    if bot_b is None:
        raise SystemExit(f"Bot inconnu : {name_b}")

    if time_control is None:
        for name, bot in ((name_a, bot_a), (name_b, bot_b)):
            budget = getattr(bot, "time_budget", 0.0)
            if budget > _LONG_BUDGET_WARNING:
                print(
                    f"Attention : sans --tc, {name} reflechit jusqu'a {budget:g} s par coup "
                    "(il attend une pendule)."
                )

    if workers <= 1 and sprt is None:
        return run_match_with_bots(
            bot_a, bot_b, games, max_plies, time_control, openings, opening_prefix, start_moves
        )

    score = _Score()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(
                _play_spec_by_name, name_a, name_b, spec, max_plies, time_control, eval_a, eval_b, book_a, book_b,
                book_select_a, book_select_b, options_a, options_b,
            )
            for spec in _game_specs(games, openings, opening_prefix, start_moves)
        ]
        test = _Sprt(*sprt) if sprt else None
        reported = 0
        for future in as_completed(futures):
            spec, result = future.result()
            winner = _record_and_print(spec, result, games, score)
            if test is None:
                continue
            test.add(spec.index, {"a": 1.0, "b": 0.0, None: 0.5}[winner])
            score.sprt_llr = test.llr()
            pairs = sum(test.counts)
            score.sprt_verdict = test.verdict()
            if score.sprt_verdict or pairs >= reported + 25:
                reported = pairs
                print(
                    f"SPRT : {pairs} paires {test.counts}, LLR {score.sprt_llr:+.2f} "
                    f"[{test.lower:+.2f} ; {test.upper:+.2f}]",
                    flush=True,
                )
            if score.sprt_verdict:
                # Les parties en cours se terminent (le pool les attend), sans
                # compter : le test a conclu.
                for pending in futures:
                    pending.cancel()
                break
    return score


def _label(
    name: str,
    eval_path: str | None,
    book_path: str | None,
    book_select: str = "weighted",
    options: tuple[tuple[str, str], ...] = (),
) -> str:
    extras = [os.path.basename(path) for path in (eval_path, book_path) if path is not None]
    if book_path is not None:
        extras[-1] += f" {book_select}"
    extras += [f"{option}={value}" for option, value in options]
    return f"{name}[{', '.join(extras)}]" if extras else name


def main() -> None:
    parser = argparse.ArgumentParser(description="Fait jouer deux bots du registre l'un contre l'autre.")
    parser.add_argument("--bot-a", required=True, help="Nom du premier bot (voir app/bots/__init__.py)")
    parser.add_argument("--bot-b", required=True, help="Nom du second bot")
    parser.add_argument("--games", type=int, default=DEFAULT_GAMES, help="Nombre de parties (defaut : %(default)s)")
    parser.add_argument(
        "--max-plies", type=int, default=DEFAULT_MAX_PLIES, help="Limite de demi-coups par partie (defaut : %(default)s)"
    )
    parser.add_argument(
        "--tc", type=TimeControl.parse, default=None, help="Pendule par camp, en secondes : base+increment (ex. 60+1)"
    )
    parser.add_argument(
        "--openings", action="store_true", help="Faire partir chaque paire de parties d'une ligne de theorie"
    )
    parser.add_argument(
        "--opening-prefix",
        default=None,
        help='Avec --openings, ne garder que les lignes qui commencent par ces coups (ex. "e4 c5")',
    )
    parser.add_argument(
        "--start-moves",
        default=None,
        help='Faire partir toutes les parties de ces coups (ex. "d4 d5"), couleurs inversees une partie sur deux',
    )
    parser.add_argument("--workers", type=int, default=1, help="Parties jouees en parallele (defaut : %(default)s)")
    parser.add_argument(
        "--sprt",
        type=lambda text: tuple(float(x) for x in text.split(",")),
        default=None,
        metavar="ELO0,ELO1",
        help="Arret sequentiel entre H0 (ELO0) et H1 (ELO1), ex. 0,10 ; --games devient un plafond",
    )
    parser.add_argument("--eval-a", default=None, help="Evaluation reglee pour A (data/tuned_<mode>.json)")
    parser.add_argument("--eval-b", default=None, help="Evaluation reglee pour B")
    parser.add_argument("--book-a", default=None, help="Livre Polyglot joue par A, comme lichess-bot")
    parser.add_argument("--book-b", default=None, help="Livre Polyglot joue par B")
    for side in ("a", "b"):
        parser.add_argument(
            f"--book-select-{side}",
            choices=BOOK_SELECTIONS,
            default="weighted",
            help=f"Choix du coup dans le livre de {side.upper()} : tirage pondere ou coup de plus gros poids "
            "(defaut : %(default)s)",
        )
        parser.add_argument(
            f"--option-{side}",
            type=_uci_option,
            action="append",
            default=[],
            metavar="NOM=VALEUR",
            help=f"Option UCI du moteur {side.upper()}, repetable (ex. Hash=256)",
        )
    args = parser.parse_args()
    if args.opening_prefix and not args.openings:
        parser.error("--opening-prefix demande --openings")
    if args.start_moves and args.openings:
        parser.error("--start-moves et --openings s'excluent")

    workers = args.workers
    if args.tc is not None:
        max_workers = max(1, (os.cpu_count() or 1) - _FREE_CORES_WITH_CLOCK)
        if workers > max_workers:
            print(
                f"--workers ramene a {max_workers} : avec une pendule, des parties qui se "
                "disputent le processeur fausseraient la gestion du temps."
            )
            workers = max_workers

    cadence = f"pendule {args.tc}" if args.tc is not None else "budget fixe par coup"
    options_a, options_b = tuple(args.option_a), tuple(args.option_b)
    label_a = _label(args.bot_a, args.eval_a, args.book_a, args.book_select_a, options_a)
    label_b = _label(args.bot_b, args.eval_b, args.book_b, args.book_select_b, options_b)
    print(
        f"{label_a} (A) contre {label_b} (B) : {args.games} parties, {cadence}, "
        f"{'ouvertures du livre' if args.openings else 'position initiale'}"
        f"{f' commencant par {args.opening_prefix}' if args.opening_prefix else ''}"
        f"{f', depart apres {args.start_moves}' if args.start_moves else ''}, {workers} worker(s)"
    )
    score = run_match(
        args.bot_a, args.bot_b, args.games, args.max_plies, args.tc, args.openings, workers,
        args.eval_a, args.eval_b, args.book_a, args.book_b, args.book_select_a, args.book_select_b,
        args.opening_prefix, args.start_moves, options_a, options_b, args.sprt,
    )

    total = score.wins_a + score.wins_b + score.draws
    stats = match_stats(score.wins_a, score.wins_b, score.draws)
    print()
    print(f"Score sur {total} parties :")
    print(f"  {label_a} (A) : {score.wins_a}")
    print(f"  {label_b} (B) : {score.wins_b}")
    print(f"  Nulles        : {score.draws}")
    if args.tc is not None:
        print(f"  Defaites au temps : A {score.time_losses_a}, B {score.time_losses_b}")
    print()
    print(f"Score de A : {stats.score:.1%}")
    if 0 < stats.score < 1:
        print(f"Ecart Elo (A - B) : {stats.elo:+.0f}  [95 % : {stats.elo_low:+.0f} a {stats.elo_high:+.0f}]")
    else:
        # A 0 % ou 100 %, la courbe logistique part a l'infini : l'ecart est
        # seulement "tres grand", aucun chiffre n'a de sens.
        print("Ecart Elo (A - B) : non estimable, un bot a remporte toutes les parties")
    print(f"Probabilite que A soit plus fort : {stats.los:.1%}")
    if args.sprt:
        elo0, elo1 = args.sprt
        verdict = {
            "H1": f"H1 acceptee (A gagne au moins ~{elo1:g} Elo)",
            "H0": f"H0 acceptee (A ne gagne pas {elo1:g} Elo)",
            "": "pas de conclusion avant le plafond de parties",
        }[score.sprt_verdict]
        print(f"SPRT [{elo0:g} ; {elo1:g}] : LLR {score.sprt_llr:+.2f}, {verdict}")


if __name__ == "__main__":
    main()
