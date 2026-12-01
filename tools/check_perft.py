"""Compare le generateur de coups du moteur C++ (`engine/`) a python-chess.

Pour chaque position, on compte les positions atteignables a la profondeur
demandee (perft) avec les deux generateurs : un seul coup oublie ou en trop
(roque, prise en passant, promotion, clouage...) fausse le compte. En cas
d'ecart, on compare coup par coup (divide) pour designer le coupable.

Les positions viennent de parties aleatoires (graine fixe) : promotions,
pieces en surnombre, echecs et prises en passant y sont bien plus frequents
que dans de vraies parties.

Prealable : compiler le moteur (`mingw32-make` ou `make` dans `engine/`).

Usage (depuis la racine du projet) :
    python -m tools.check_perft
    python -m tools.check_perft --games 200 --depth 3
"""

from __future__ import annotations

import argparse
import os
import random
import subprocess
import sys
import time

import chess

DEFAULT_ENGINE = os.path.join("engine", "build", "perft.exe" if os.name == "nt" else "perft")


def perft(board: chess.Board, depth: int) -> int:
    if depth == 1:
        return board.legal_moves.count()
    nodes = 0
    for move in board.legal_moves:
        board.push(move)
        nodes += perft(board, depth - 1)
        board.pop()
    return nodes


def divide(board: chess.Board, depth: int) -> dict[str, int]:
    result = {}
    for move in board.legal_moves:
        board.push(move)
        result[move.uci()] = perft(board, depth - 1) if depth > 1 else 1
        board.pop()
    return result


def random_positions(games: int, max_plies: int, every: int, seed: int) -> list[str]:
    rng = random.Random(seed)
    fens = []
    for _ in range(games):
        board = chess.Board()
        for ply in range(max_plies):
            if ply % every == 0:
                fens.append(board.fen())
            moves = list(board.legal_moves)
            if not moves:
                break
            board.push(rng.choice(moves))
    return fens


def engine_batch(engine: str, depth: int, fens: list[str]) -> list[str]:
    out = subprocess.run(
        [engine, "batch", str(depth)], input="\n".join(fens) + "\n", capture_output=True, text=True, check=True
    )
    return out.stdout.split("\n")[: len(fens)]


def engine_divide(engine: str, depth: int, fen: str) -> dict[str, int]:
    out = subprocess.run([engine, "divide", str(depth), *fen.split()], capture_output=True, text=True, check=True)
    result = {}
    for line in out.stdout.splitlines():
        move, sep, count = line.partition(": ")
        if sep and move != "total":
            result[move] = int(count)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--engine", default=DEFAULT_ENGINE, help="Executable perft (defaut : %(default)s)")
    parser.add_argument("--games", type=int, default=150, help="Parties aleatoires (defaut : %(default)s)")
    parser.add_argument("--max-plies", type=int, default=200)
    parser.add_argument("--every", type=int, default=3, help="Une position tous les N demi-coups")
    parser.add_argument("--depth", type=int, default=3)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    if not os.path.exists(args.engine):
        raise SystemExit(f"Moteur introuvable : {args.engine} (compiler d'abord engine/)")

    fens = random_positions(args.games, args.max_plies, args.every, args.seed)
    started = time.perf_counter()
    engine_counts = engine_batch(args.engine, args.depth, fens)
    engine_seconds = time.perf_counter() - started

    failures = 0
    total_nodes = 0
    started = time.perf_counter()
    for fen, got in zip(fens, engine_counts):
        board = chess.Board(fen)
        expected = perft(board, args.depth)
        total_nodes += expected
        if got.strip() == str(expected):
            continue
        failures += 1
        if failures <= 5:
            print(f"ECART {fen} : python-chess {expected}, moteur {got.strip()}")
            ours = engine_divide(args.engine, args.depth, fen)
            theirs = divide(board, args.depth)
            for move in sorted(set(ours) | set(theirs)):
                if ours.get(move) != theirs.get(move):
                    print(f"    {move}: python-chess {theirs.get(move, 'absent')}, moteur {ours.get(move, 'absent')}")
    python_seconds = time.perf_counter() - started

    print(
        f"{len(fens)} positions, perft {args.depth}, {total_nodes:,} positions comptees : "
        f"{'OK' if not failures else f'{failures} ECART(S)'}"
    )
    print(f"temps : moteur {engine_seconds:.2f} s (lancement compris), python-chess {python_seconds:.1f} s")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
