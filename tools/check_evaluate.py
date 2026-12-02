"""Verifie que `evaluation.evaluate()` donne exactement le meme score qu'une
implementation de reference du meme bareme.

La reference est `tuned_eval.make_evaluate(current_params())` : les constantes
de `evaluation.py`, mais un code ecrit autrement (tables empaquetees,
`board.pieces_mask`, comptage des pieces dans la boucle). A relancer apres toute
optimisation d'`evaluate()` qui ne doit pas changer les scores.

Trois sources de positions :
- des parties aleatoires (graine fixe) : promotions, pieces en surnombre, phase
  qui deborde, pieces de toutes sortes en h8 ;
- des positions pieges ecrites a la main ;
- les positions reellement evaluees par une courte recherche.

Usage (depuis la racine du projet) :
    python -m tools.check_evaluate
    python -m tools.check_evaluate --games 2000
"""

from __future__ import annotations

import argparse
import random
import sys
import time

import chess

from app.bots import evaluation, minimax
from app.bots.tuned_eval import current_params, make_evaluate

#: Positions ou une optimisation du parcours des bitboards se tromperait.
TRICKY_FENS = {
    "position initiale (tour noire en h8)": chess.STARTING_FEN,
    "dame blanche en h8": "rnbqkbn1/pppppppQ/8/8/8/8/PPPPPPP1/RNB1KBNR b KQq - 0 1",
    "fou noir en h8, roi blanc en a1": "7b/8/8/3k4/8/8/8/K7 w - - 0 1",
    "cavalier blanc en h8": "4k2N/8/8/8/8/8/8/4K3 w - - 0 1",
    "roi noir en h8": "7k/8/8/8/8/8/8/R3K3 w - - 0 1",
    "roi blanc en h8": "7K/8/8/8/8/8/8/k6r b - - 0 1",
    "h8 vide": "rnbqkbr1/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQq - 0 1",
    "phase debordante (cinq dames)": "QQQQk3/8/8/8/8/8/8/Q3K3 w - - 0 1",
    "trois fous, deux de meme couleur de case": "4k3/8/8/8/8/8/8/BBB1K3 w - - 0 1",
    "paire de fous des deux cotes": "2b1kb2/8/8/8/8/8/8/2B1KB2 w - - 0 1",
    "rois seuls": "4k3/8/8/8/8/8/8/4K3 w - - 0 1",
    "trait aux Noirs": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1",
}


def _random_positions(games: int, max_plies: int, seed: int):
    rng = random.Random(seed)
    for _ in range(games):
        board = chess.Board()
        for _ in range(max_plies):
            yield board
            moves = list(board.legal_moves)
            if not moves:
                break
            board.push(rng.choice(moves))


def _search_positions(budget: float):
    positions: list[chess.Board] = []

    def record(board: chess.Board) -> int:
        positions.append(board.copy(stack=False))
        return evaluation.evaluate(board)

    for fen in (
        chess.STARTING_FEN,
        "r1bqkb1r/pp1n1ppp/2p1pn2/3p4/2PP4/2N1PN2/PP3PPP/R1BQKB1R w KQkq - 0 6",
        "8/5pk1/3r2p1/p6p/P1R4P/6P1/5PK1/8 w - - 0 40",
    ):
        minimax._Search(
            chess.Board(fen), deadline=time.monotonic() + budget, max_depth=64, evaluate_fn=record
        ).run()
    return positions


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--games", type=int, default=300, help="Parties aleatoires (defaut : %(default)s)")
    parser.add_argument("--max-plies", type=int, default=200)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--search-budget", type=float, default=1.0, help="Secondes de recherche par position")
    args = parser.parse_args()

    reference = make_evaluate(current_params())
    failures = 0
    checked = 0
    h8_occupied = 0

    def check(board: chess.Board, label: str) -> None:
        nonlocal failures, checked, h8_occupied
        checked += 1
        h8_occupied += board.piece_at(chess.H8) is not None
        expected = reference(board)
        got = evaluation.evaluate(board)
        if expected != got:
            failures += 1
            if failures <= 10:
                print(f"ECART ({label}) {board.fen()} : reference {expected}, evaluate {got}")

    for name, fen in TRICKY_FENS.items():
        check(chess.Board(fen), name)
    for board in _random_positions(args.games, args.max_plies, args.seed):
        check(board, "partie aleatoire")
    for board in _search_positions(args.search_budget):
        check(board, "recherche")

    print(
        f"{checked} positions verifiees ({h8_occupied} avec une piece en h8) : "
        f"{'OK' if not failures else f'{failures} ECART(S)'}"
    )
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
