"""Verifie que `minimax._legal_captures` produit exactement les captures de
`board.generate_legal_captures()` (memes coups, sans doublon ni oubli).

Le generateur s'appuie sur deux fonctions privees de python-chess
(`_slider_blockers`, `_is_safe`) : a relancer apres toute mise a jour de la
bibliotheque.

Trois sources de positions :
- des parties aleatoires (graine fixe) : echecs, clouages, promotions et prises
  en passant y abondent, bien plus que dans des parties serieuses ;
- des positions pieges ecrites a la main ;
- les positions reellement atteintes par la quiescence d'une courte recherche.

Usage (depuis la racine du projet) :
    python -m tools.check_captures
    python -m tools.check_captures --games 2000
"""

from __future__ import annotations

import argparse
import random
import sys
import time

import chess

from app.bots import minimax

#: Positions ou une generation naive se tromperait.
TRICKY_FENS = {
    # Prise en passant interdite : elle decouvrirait le roi sur la 5e rangee.
    "en passant clouee": "8/8/8/K2pP2r/8/8/8/7k w - d6 0 1",
    # Prise en passant legale, et prise de pion normale a cote.
    "en passant legale": "rnbqkbnr/ppp1p1pp/8/3pPp2/8/8/PPPP1PPP/RNBQKBNR w KQkq f6 0 3",
    # Promotion par capture (les quatre pieces), et promotion bloquee.
    "promotion en prenant": "1r2k3/P7/8/8/8/8/8/4K3 w - - 0 1",
    "promotion noire en prenant": "4k3/8/8/8/8/8/p7/1R2K3 b - - 0 1",
    # Fou cloue sur la diagonale : il ne peut prendre que le long du clouage.
    "piece clouee": "4k3/8/8/1b6/8/3B4/4K3/8 w - - 0 1",
    "cloue mais prend le cloueur": "4k3/8/8/1b6/2B5/8/4K3/8 w - - 0 1",
    # Roi qui ne peut pas prendre une piece defendue.
    "roi et piece defendue": "4k3/8/8/8/8/3r4/3K4/3r4 w - - 0 1",
    # En echec : seules les parades qui capturent sont legales.
    "echec, parade par capture": "4k3/8/8/8/8/8/3q4/4K3 w - - 0 1",
    "echec double": "4k3/8/8/8/1b6/8/4r3/4K3 w - - 0 1",
    # Bords de l'echiquier : un decalage de pion ne doit pas sauter de colonne.
    "pions sur les bords": "k7/8/8/1p5p/P5P1/8/8/K7 w - - 0 1",
    "pions noirs sur les bords": "k7/8/8/1p5p/P5P1/8/8/K7 b - - 0 1",
    "position initiale": chess.STARTING_FEN,
}


def _compare(board: chess.Board) -> str | None:
    """None si identique, sinon une description de l'ecart."""
    expected = sorted(board.generate_legal_captures(), key=lambda m: m.uci())
    got = sorted(minimax._legal_captures(board), key=lambda m: m.uci())
    if expected == got:
        return None
    missing = [m.uci() for m in expected if m not in got]
    extra = [m.uci() for m in got if m not in expected]
    duplicates = len(got) - len(set(got))
    return f"manquantes {missing}, en trop {extra}, doublons {duplicates}"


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


def _quiescence_positions(budget: float):
    positions: list[chess.Board] = []

    def record(board: chess.Board) -> int:
        positions.append(board.copy(stack=False))
        return minimax.evaluate(board)

    for fen in (
        chess.STARTING_FEN,
        "r1bqkb1r/pp1n1ppp/2p1pn2/3p4/2PP4/2N1PN2/PP3PPP/R1BQKB1R w KQkq - 0 6",
        "r2q1rk1/pp2bppp/2n1pn2/3p4/3P4/2NBPN2/PP3PPP/R2Q1RK1 w - - 0 10",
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

    failures = 0
    checked = 0
    in_check = 0
    with_ep = 0

    def check(board: chess.Board, label: str) -> None:
        nonlocal failures, checked, in_check, with_ep
        checked += 1
        in_check += board.is_check()
        with_ep += board.ep_square is not None
        error = _compare(board)
        if error:
            failures += 1
            if failures <= 10:
                print(f"ECART ({label}) {board.fen()} : {error}")

    for name, fen in TRICKY_FENS.items():
        check(chess.Board(fen), name)
    for board in _random_positions(args.games, args.max_plies, args.seed):
        check(board, "partie aleatoire")
    for board in _quiescence_positions(args.search_budget):
        check(board, "quiescence")

    print(
        f"{checked} positions verifiees ({in_check} en echec, {with_ep} avec prise en passant possible) : "
        f"{'OK' if not failures else f'{failures} ECART(S)'}"
    )
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
