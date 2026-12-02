"""Compare le moteur C++ (`engine/`) a la version Python : evaluation et
recherche.

1. Evaluation : `tool eval` doit donner exactement le score de
   `app.bots.evaluation.evaluate()` sur toutes les positions (parties
   aleatoires et positions atteintes par une vraie recherche).
2. Generateur de captures de la quiescence : identique aux captures de la
   generation complete.
3. Mats : la recherche C++ trouve chaque mat, a la meme distance que Python.
4. Recherche a profondeur fixe contre `minimax._Search` : part des positions
   ou les deux choisissent le meme coup et donnent le meme score. Les deux
   recherches ne sont pas identiques au noeud pres (l'ordre des coups a
   egalite de tri et la table de transposition different) : c'est un
   indicateur de fidelite du portage, pas un test binaire.
5. Temps : une recherche limitee a N ms ne deborde pas.

Prealable : compiler le moteur (`mingw32-make` ou `make` dans `engine/`).

Usage (depuis la racine du projet) :
    python -m tools.check_engine
"""

from __future__ import annotations

import argparse
import os
import random
import subprocess
import sys
import time

import chess

from app.bots import minimax as mm
from app.bots.evaluation import evaluate

DEFAULT_TOOL = os.path.join("engine", "build", "tool.exe" if os.name == "nt" else "tool")

MATES = {
    "mat du couloir": "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1",
    "coup du berger": "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4",
    "mat etouffe": "6rk/6pp/8/6N1/8/8/8/6K1 w - - 0 1",
    "mat de Legal": "r2qkb1r/pp2nppp/3p4/2pNN1B1/2BnP3/3P4/PPP2PPP/R2bK2R w KQkq - 1 10",
    "deux tours": "6k1/8/8/8/8/8/R7/1R4K1 w - - 0 1",
    # Mat trop lointain pour la profondeur 6 : les deux doivent le voir.
    "dame et roi (pas de mat)": "8/8/8/4k3/8/8/8/4K2Q w - - 0 1",
}
SEARCH_POSITIONS = [
    chess.STARTING_FEN,
    "r1bqkb1r/pp1n1ppp/2p1pn2/3p4/2PP4/2N1PN2/PP3PPP/R1BQKB1R w KQkq - 0 6",
    "r2q1rk1/pp2bppp/2n1pn2/3p4/3P4/2NBPN2/PP3PPP/R2Q1RK1 w - - 0 10",
    "r1b1k2r/ppppqppp/2n2n2/2b1p3/2B1P3/2NP1N2/PPP2PPP/R1BQK2R w KQkq - 3 6",
    "r1bqkb1r/pp2pppp/2np1n2/8/3NP3/2N5/PPP2PPP/R1BQKB1R w KQkq - 2 6",
    "8/5pk1/3r2p1/p6p/P1R4P/6P1/5PK1/8 w - - 0 40",
    "8/5pk1/6p1/7p/7P/6P1/5PK1/8 w - - 0 1",
]


def run_tool(tool: str, args: list[str], fens: list[str]) -> list[str]:
    out = subprocess.run([tool, *args], input="\n".join(fens) + "\n", capture_output=True, text=True, check=True)
    return out.stdout.splitlines()[: len(fens)]


def random_positions(games: int, max_plies: int, seed: int) -> list[str]:
    rng = random.Random(seed)
    fens = []
    for _ in range(games):
        board = chess.Board()
        for _ in range(max_plies):
            fens.append(board.fen())
            moves = list(board.legal_moves)
            if not moves:
                break
            board.push(rng.choice(moves))
    return fens


def search_positions(budget: float) -> list[str]:
    fens: list[str] = []

    def record(board: chess.Board) -> int:
        fens.append(board.fen())
        return evaluate(board)

    for fen in SEARCH_POSITIONS[:3]:
        mm._Search(chess.Board(fen), deadline=time.monotonic() + budget, max_depth=64, evaluate_fn=record).run()
    return fens


def python_search(fen: str, depth: int) -> tuple[str, int, int, float]:
    random.seed(1)
    search = mm._Search(chess.Board(fen), deadline=time.monotonic() + 3600, max_depth=depth)
    started = time.perf_counter()
    move = search.run()
    return move.uci() if move else "0000", search.score, search.nodes, time.perf_counter() - started


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tool", default=DEFAULT_TOOL)
    parser.add_argument("--games", type=int, default=300, help="Parties aleatoires pour l'evaluation")
    parser.add_argument("--depth", type=int, default=5, help="Profondeur de la comparaison de recherche")
    args = parser.parse_args()
    if not os.path.exists(args.tool):
        raise SystemExit(f"Outil introuvable : {args.tool} (compiler d'abord engine/)")
    # La version portee est celle deployee (v3), sans reverse futility pruning.
    if hasattr(mm, "_RFP_MAX_DEPTH"):
        mm._RFP_MAX_DEPTH = 0
    failures = 0

    print("1. Evaluation")
    fens = random_positions(args.games, 200, 0) + search_positions(1.0)
    got = run_tool(args.tool, ["eval"], fens)
    bad = [(f, g) for f, g in zip(fens, got) if g.strip() != str(evaluate(chess.Board(f)))]
    for fen, g in bad[:5]:
        print(f"   ECART {fen} : python {evaluate(chess.Board(fen))}, moteur {g}")
    print(f"   {len(fens)} positions : {'OK' if not bad else f'{len(bad)} ECART(S)'}")
    failures += bool(bad)

    print("2. Generateur de captures")
    got = run_tool(args.tool, ["captures"], fens)
    bad_caps = [f for f, g in zip(fens, got) if g.strip() != "OK"]
    print(f"   {len(fens)} positions : {'OK' if not bad_caps else f'{len(bad_caps)} ECART(S), ex. {bad_caps[0]}'}")
    failures += bool(bad_caps)

    print("3. Mats (profondeur 6) : meme score que Python, donc meme distance au mat")
    mate_lines = run_tool(args.tool, ["search", "6", "0", "1"], list(MATES.values()))
    for (label, fen), line in zip(MATES.items(), mate_lines):
        move, score = line.split()[:2]
        py_move, py_score, _, _ = python_search(fen, 6)
        ok = int(score) == py_score
        failures += not ok
        print(f"   {label:24s} moteur {move} {score:>8s} | python {py_move} {py_score:>8d}  {'OK' if ok else 'ECART'}")

    print(f"4. Recherche a profondeur {args.depth}, contre Python")
    lines = run_tool(args.tool, ["search", str(args.depth), "0", "1"], SEARCH_POSITIONS)
    same_move = same_score = 0
    py_nodes = cpp_nodes = 0
    py_time = cpp_time = 0.0
    for fen, line in zip(SEARCH_POSITIONS, lines):
        move, score, _, nodes, ms = line.split()
        py_move, py_score, py_n, py_t = python_search(fen, args.depth)
        same_move += move == py_move
        same_score += int(score) == py_score
        py_nodes += py_n
        cpp_nodes += int(nodes)
        py_time += py_t
        cpp_time += float(ms) / 1000
        print(f"   moteur {move} {int(score):6d} {int(nodes):>9,} noeuds | python {py_move} {py_score:6d} {py_n:>9,} noeuds")
    n = len(SEARCH_POSITIONS)
    print(f"   meme coup : {same_move}/{n}, meme score : {same_score}/{n}")
    print(f"   noeuds : moteur {cpp_nodes:,}, python {py_nodes:,} ; "
          f"vitesse : moteur {cpp_nodes / max(cpp_time, 1e-9):,.0f} n/s, python {py_nodes / py_time:,.0f} n/s")

    print("5. Respect du temps (300 ms par recherche)")
    lines = run_tool(args.tool, ["search", "64", "300", "1"], SEARCH_POSITIONS)
    worst = max(float(line.split()[4]) for line in lines)
    ok = worst < 300 + 50
    failures += not ok
    print(f"   recherche la plus longue : {worst:.0f} ms  {'OK' if ok else 'DEBORDEMENT'}")

    print("\n" + ("Tout est OK" if not failures else f"{failures} probleme(s)"))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
