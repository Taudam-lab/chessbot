"""Courbe d'echelle : combien d'Elo rapporte chaque doublement de calcul ?

Fait jouer le bot contre lui-meme avec N puis 2N noeuds par coup, pour
plusieurs valeurs de N, et donne l'Elo gagne a chaque doublement. Prolonger la
courbe estime ce que rapporterait un moteur plus rapide (par exemple en C) avec
le meme algorithme : aller 30 fois plus vite revient a peu pres a chercher 30
fois plus de noeuds.

Le budget est un nombre de noeuds, pas un temps : le resultat ne depend ni de
la charge de la machine ni du nombre de parties jouees en parallele. La
recherche et l'evaluation sont exactement celles de `MinimaxBot` ; seule la
condition d'arret change.

Les resultats sont ajoutes au fil de l'eau a un fichier JSONL : on peut
interrompre puis relancer (les parties deja jouees sont sautees), ou lire un
bilan partiel avec `--report`.

Usage (depuis la racine du projet) :
    python -m tools.scaling --budgets 5000 10000 20000 40000 80000 --games 200 --workers 7
    python -m tools.scaling --report
"""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import chess

from app.bots.evaluation import evaluate
from app.bots.minimax import MAX_PLY, _Search, _TimeUp
from tools.arena import DEFAULT_MAX_PLIES, _game_specs, _play_game
from tools.match_stats import match_stats

DEFAULT_OUT = Path("data/scaling.jsonl")


class _NodeLimitedSearch(_Search):
    """`_Search` arretee a un nombre de noeuds au lieu d'une heure limite."""

    def __init__(self, board: chess.Board, max_nodes: int) -> None:
        super().__init__(board, deadline=math.inf, max_depth=MAX_PLY, evaluate_fn=evaluate)
        self.max_nodes = max_nodes

    def _check_time(self) -> None:
        if self.nodes >= self.max_nodes:
            raise _TimeUp


class NodeBot:
    """Meme interface que `MinimaxBot.choose_move`, budget en noeuds."""

    def __init__(self, max_nodes: int) -> None:
        self.max_nodes = max_nodes

    def choose_move(self, board: chess.Board, ms_left=None, increment_ms=0):
        legal_moves = list(board.legal_moves)
        if len(legal_moves) <= 1:
            return legal_moves[0] if legal_moves else None
        search = _NodeLimitedSearch(board.copy(), self.max_nodes)
        return search.run() or legal_moves[0]

    def depth_on(self, fen: str) -> int:
        search = _NodeLimitedSearch(chess.Board(fen), self.max_nodes)
        search.run()
        return search.depth_reached


def _play(budget: int, spec, max_plies: int) -> dict:
    """Une partie : A cherche `2 * budget` noeuds par coup, B `budget`."""
    strong, weak = NodeBot(2 * budget), NodeBot(budget)
    white, black = (strong, weak) if spec.a_plays_white else (weak, strong)
    started = time.monotonic()
    result = _play_game(white, black, max_plies, None, spec.opening)
    if result.winner is None:
        winner = None
    else:
        winner = "a" if (result.winner == chess.WHITE) == spec.a_plays_white else "b"
    return {
        "budget": budget,
        "game": spec.index,
        "winner": winner,
        "seconds": round(time.monotonic() - started, 1),
    }


def _load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def report(path: Path, plot: Path | None = None) -> None:
    rows = _load(path)
    if not rows:
        print(f"Aucun resultat dans {path}")
        return
    by_budget: dict[int, list[dict]] = defaultdict(list)
    for row in rows:
        by_budget[row["budget"]].append(row)

    print()
    print(f"{'N contre 2N':>20s} {'parties':>8s} {'score 2N':>9s} {'Elo du doublement':>26s} {'s/partie':>9s}")
    cumulative, cumulative_var = 0.0, 0.0
    points = []
    for budget in sorted(by_budget):
        games = by_budget[budget]
        wins = sum(g["winner"] == "a" for g in games)
        losses = sum(g["winner"] == "b" for g in games)
        draws = len(games) - wins - losses
        stats = match_stats(wins, losses, draws)
        seconds = sum(g["seconds"] for g in games) / len(games)
        label = f"{budget:,} / {2 * budget:,}".replace(",", " ")
        if 0 < stats.score < 1:
            half_width = (stats.elo_high - stats.elo_low) / 2
            elo_text = f"{stats.elo:+5.0f}  [{stats.elo_low:+.0f} a {stats.elo_high:+.0f}]"
            cumulative += stats.elo
            cumulative_var += (half_width / 1.96) ** 2
            points.append((budget, stats.elo, half_width))
        else:
            elo_text = "non estimable"
        print(f"{label:>20s} {len(games):8d} {stats.score:9.1%} {elo_text:>26s} {seconds:9.0f}")

    if points:
        print()
        print(
            f"Cumul sur {len(points)} doublement(s) : {cumulative:+.0f} Elo "
            f"(+/- {1.96 * math.sqrt(cumulative_var):.0f} a 95 %)"
        )
        if len(points) >= 2:
            # Droite des moindres carres ponderes : Elo du doublement en
            # fonction de log2(N). Une pente negative = rendements decroissants.
            xs = [math.log2(b) for b, _, _ in points]
            ws = [1 / max(h, 1) ** 2 for _, _, h in points]
            ys = [e for _, e, _ in points]
            sw = sum(ws)
            mx = sum(w * x for w, x in zip(ws, xs)) / sw
            my = sum(w * y for w, y in zip(ws, ys)) / sw
            sxx = sum(w * (x - mx) ** 2 for w, x in zip(ws, xs))
            slope = sum(w * (x - mx) * (y - my) for w, x, y in zip(ws, xs, ys)) / sxx if sxx else 0.0
            print(f"Tendance : {slope:+.1f} Elo par doublement, a chaque doublement de N")

    if plot is not None and points:
        _plot(points, plot)
        print(f"Graphique : {plot}")


def _plot(points: list[tuple[int, float, float]], path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7, 4.2))
    xs = [b for b, _, _ in points]
    ys = [e for _, e, _ in points]
    errs = [h for _, _, h in points]
    ax.errorbar(xs, ys, yerr=errs, fmt="o-", color="#2a6fdb", capsize=4, linewidth=1.5)
    ax.axhline(0, color="#999", linewidth=0.8)
    ax.set_xscale("log", base=2)
    ax.set_xticks(xs)
    ax.set_xticklabels([f"{b // 1000}k" for b in xs])
    ax.set_xlabel("N noeuds par coup (match N contre 2N)")
    ax.set_ylabel("Elo gagne par le doublement")
    ax.set_title("Elo par doublement du nombre de noeuds (marge a 95 %)")
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--budgets", type=int, nargs="+", default=[5000, 10000, 20000, 40000])
    parser.add_argument("--games", type=int, default=200, help="Parties par doublement (paires d'ouvertures)")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    parser.add_argument("--max-plies", type=int, default=DEFAULT_MAX_PLIES)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--plot", type=Path, default=Path("data/scaling.png"))
    parser.add_argument("--report", action="store_true", help="Bilan des resultats deja enregistres, sans jouer")
    parser.add_argument("--depths", action="store_true", help="Profondeur atteinte par budget, sur 3 positions")
    args = parser.parse_args()

    if args.depths:
        from tools.bench_nps import _POSITIONS

        for budget in sorted({b for n in args.budgets for b in (n, 2 * n)}):
            bot = NodeBot(budget)
            depths = " / ".join(str(bot.depth_on(fen)) for fen in _POSITIONS.values())
            print(f"{budget:>9,} noeuds : profondeur {depths}  ({' / '.join(_POSITIONS)})".replace(",", " "))
        return

    if args.report:
        report(args.out, args.plot)
        return

    done = {(r["budget"], r["game"]) for r in _load(args.out)}
    specs = _game_specs(args.games, openings=True)
    # Budgets croissants : les doublements les moins chers aboutissent en
    # premier, et un bilan partiel est disponible tot.
    todo = [(b, s) for b in sorted(args.budgets) for s in specs if (b, s.index) not in done]
    print(
        f"{len(todo)} parties a jouer ({len(done)} deja faites), budgets {args.budgets}, "
        f"{args.workers} workers -> {args.out}",
        flush=True,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)

    finished: dict[int, int] = defaultdict(int)
    for budget, _ in todo:
        finished[budget] += 0
    remaining = {b: sum(1 for bb, _ in todo if bb == b) for b in finished}
    started = time.monotonic()
    with ProcessPoolExecutor(max_workers=args.workers) as pool, args.out.open("a", encoding="utf-8") as out:
        futures = [pool.submit(_play, budget, spec, args.max_plies) for budget, spec in todo]
        for count, future in enumerate(as_completed(futures), 1):
            row = future.result()
            out.write(json.dumps(row) + "\n")
            out.flush()
            finished[row["budget"]] += 1
            if finished[row["budget"]] == remaining[row["budget"]]:
                print(f"[{time.monotonic() - started:7.0f} s] doublement {row['budget']} termine", flush=True)
                report(args.out, None)
            elif count % 20 == 0:
                print(f"[{time.monotonic() - started:7.0f} s] {count}/{len(todo)} parties", flush=True)

    report(args.out, args.plot)


if __name__ == "__main__":
    main()
