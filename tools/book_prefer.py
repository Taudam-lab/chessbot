"""Force le coup joue par le livre Polyglot dans une position donnee.

En production, lichess-bot lit le livre avec `selection: best_move` : il joue
toujours le coup de plus gros poids. Pour imposer un autre coup (par exemple
1...e5 plutot que 1...c5 en reponse a 1.e4), ce script donne au coup choisi le
poids maximal de la position plus un, et baisse au besoin les autres coups pour
rester sous la limite de 16 bits des poids Polyglot. Les autres positions du
livre ne changent pas.

A relancer apres chaque reconstruction du livre (tools/build_book.py).

Usage (depuis la racine du projet) :
    python -m tools.book_prefer --moves "e4" --play e5
    python -m tools.book_prefer --book lichess-bot-service/book.bin --moves "e4" --play e5
"""

from __future__ import annotations

import argparse
import struct
from pathlib import Path

import chess
import chess.polyglot

DEFAULT_BOOK = Path("lichess-bot-service/book.bin")
ENTRY = struct.Struct(">QHHI")  # cle, coup, poids, apprentissage
MAX_WEIGHT = 0xFFFF


def prefer(book: Path, moves: str, play: str) -> list[tuple[str, int, int]]:
    """Rend `play` prioritaire apres `moves` (SAN separes par des espaces).

    Renvoie (coup, ancien poids, nouveau poids) pour chaque coup de la position.
    """
    board = chess.Board()
    for san in moves.split():
        board.push_san(san)
    wanted = board.parse_san(play)
    key = chess.polyglot.zobrist_hash(board)

    with chess.polyglot.open_reader(book) as reader:
        entries = list(reader.find_all(board, minimum_weight=0))
    if not any(entry.move == wanted for entry in entries):
        raise SystemExit(f"{play} n'est pas dans le livre apres {moves!r} : rien a forcer")
    raw_by_move = {entry.raw_move: entry.move for entry in entries}

    others = [entry.weight for entry in entries if entry.move != wanted]
    top = max(others, default=0)
    # Le coup choisi passe devant ; les autres sont reduits si le maximum est deja atteint.
    scale = min(1.0, (MAX_WEIGHT - 1) / top) if top else 1.0
    new_wanted = min(MAX_WEIGHT, int(top * scale) + 1)

    data = bytearray(book.read_bytes())
    changes = []
    for offset in range(0, len(data), ENTRY.size):
        entry_key, raw_move, weight, learn = ENTRY.unpack_from(data, offset)
        if entry_key != key or raw_move not in raw_by_move:
            continue
        move = raw_by_move[raw_move]
        new_weight = new_wanted if move == wanted else max(1, int(weight * scale))
        ENTRY.pack_into(data, offset, entry_key, raw_move, new_weight, learn)
        changes.append((board.san(move), weight, new_weight))
    book.write_bytes(bytes(data))
    return changes


def main() -> None:
    parser = argparse.ArgumentParser(description="Force le coup du livre Polyglot dans une position.")
    parser.add_argument("--book", type=Path, default=DEFAULT_BOOK, help="Livre a modifier (defaut : %(default)s)")
    parser.add_argument("--moves", default="", help='Coups depuis la position initiale, en SAN (ex. "e4")')
    parser.add_argument("--play", required=True, help="Coup a jouer dans cette position, en SAN (ex. e5)")
    args = parser.parse_args()

    changes = prefer(args.book, args.moves, args.play)
    print(f"Apres {args.moves or 'la position initiale'!r} :")
    for san, old, new in sorted(changes, key=lambda change: -change[2]):
        print(f"  {san:6s} {old:6d} -> {new:6d}")


if __name__ == "__main__":
    main()
