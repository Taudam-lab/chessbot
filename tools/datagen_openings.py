"""Positions de depart pour la generation de donnees NNUE (`datagen --openings`).

Pour chaque partie de la Lichess Elite Database, on garde la position apres un
nombre de demi-coups tire au hasard entre `--min-plies` et `--max-plies`, puis
on retire les doublons (meme placement, trait, roques et prise en passant).
`datagen` part d'une de ces positions et joue encore quelques demi-coups au
hasard (`--random-plies`) : des ouvertures jouees par des humains forts, mais
des parties toutes differentes.

Les compteurs de coups de la FEN sont remis a « 0 1 » : seule la position compte.

Usage (depuis la racine du projet) :
    python -m tools.datagen_openings --pgn data/elite/*.pgn --out engine/openings.txt
"""

from __future__ import annotations

import argparse
import random
import time
from pathlib import Path

import chess

_RESULTS = {"1-0", "0-1", "1/2-1/2", "*"}


def _first_moves(path: Path, max_plies: int):
    """Les `max_plies` premiers coups (SAN) de chaque partie du fichier."""
    tokens: list[str] = []
    in_moves = False

    def take(line: str) -> None:
        for token in line.split():
            if len(tokens) >= max_plies:
                return
            if token in _RESULTS or token[0] in "{($;":
                continue
            if token[0].isdigit() and token.endswith("."):
                continue  # numero de coup ("12." ou "12...")
            tokens.append(token.rstrip("!?"))

    with path.open(encoding="utf-8", errors="replace") as pgn:
        for line in pgn:
            if line.startswith("["):
                if in_moves:
                    yield tokens
                    tokens, in_moves = [], False
            elif line.strip():
                in_moves = True
                if len(tokens) < max_plies:
                    take(line)
        if in_moves:
            yield tokens


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pgn", nargs="+", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--min-plies", type=int, default=6)
    parser.add_argument("--max-plies", type=int, default=12)
    parser.add_argument("--max-games", type=int, default=0, help="0 : toutes les parties")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    seen: set[str] = set()
    games = skipped = 0
    start = time.time()
    for path in args.pgn:
        for moves in _first_moves(path, args.max_plies):
            if args.max_games and games >= args.max_games:
                break
            games += 1
            plies = rng.randint(args.min_plies, args.max_plies)
            if len(moves) < plies:
                skipped += 1  # partie trop courte
                continue
            board = chess.Board()
            try:
                for san in moves[:plies]:
                    board.push_san(san)
            except ValueError:
                skipped += 1
                continue
            if board.is_game_over():
                skipped += 1
                continue
            seen.add(board.epd())
            if games % 200_000 == 0:
                print(f"{games} parties, {len(seen)} positions ({time.time() - start:.0f} s)", flush=True)

    lines = sorted(seen)
    rng.shuffle(lines)
    args.out.write_text("".join(f"{epd} 0 1\n" for epd in lines), encoding="utf-8", newline="\n")
    print(f"{games} parties ({skipped} ignorees), {len(lines)} positions distinctes -> {args.out}")


if __name__ == "__main__":
    main()
