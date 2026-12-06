"""Construit le livre d'ouvertures Polyglot (.bin) lu par lichess-bot.

lichess-bot sait lire un livre Polyglot nativement (voir `polyglot:` dans
lichess-bot-service/config.yml) : il joue un coup du livre, tire au sort selon les
poids, tant que la position y figure, sans lancer la recherche.

Deux sources possibles :

- `--pgn` : des parties PGN, typiquement la Lichess Elite Database
  (https://database.nikonoel.fr/, joueurs 2500+ contre 2300+, sans bullet). C'est
  la source du livre deploye. On descend dans l'arbre des parties tant qu'un coup
  a ete joue au moins `--min-games` fois, sur `--max-plies` demi-coups. Toutes les
  positions frequentes sont gardees, y compris apres un coup adverse mediocre, pour
  avoir une reponse du livre. En revanche, on n'ecrit dans le livre que les coups
  dont le score pour le joueur au trait n'est pas a plus de `--max-score-drop` sous
  la moyenne de la position, et qui representent au moins `--min-share` de ses
  parties (les coups rares ont souvent un score flatteur, joues par des plus forts
  que leur adversaire) : lichess-bot (selection `weighted_random`) ignore
  `min_weight`, le tri doit donc se faire ici. Le poids d'un coup est son nombre de
  parties multiplie par son score.
- sans `--pgn` : les lignes ecrites a la main de `OPENING_LINES` (ancien livre).
  Ces lignes restent les ouvertures de depart de `arena` et `selfplay`.

Usage:
    python -m tools.build_book --pgn data/elite/*.pgn [--out lichess-bot-service/book.bin]
    python -m tools.build_book            # livre des lignes ecrites a la main
"""

from __future__ import annotations

import argparse
import struct
import sys
import time
from collections import defaultdict
from pathlib import Path

import chess
import chess.polyglot

# Chaque ligne est une suite de coups en SAN, avec un poids (popularite relative,
# arbitraire ici). Les positions partagees par plusieurs lignes cumulent les poids
# de chaque coup vu a cette position : c'est normal et voulu pour un livre Polyglot.
OPENING_LINES: list[tuple[str, list[str], int]] = [
    ("Ruy Lopez, Morphy", "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7".split(), 12),
    ("Ruy Lopez, Berlin", "e4 e5 Nf3 Nc6 Bb5 Nf6".split(), 6),
    ("Giuoco Piano", "e4 e5 Nf3 Nc6 Bc4 Bc5".split(), 10),
    ("Two Knights", "e4 e5 Nf3 Nc6 Bc4 Nf6".split(), 6),
    ("Scotch", "e4 e5 Nf3 Nc6 d4 exd4 Nxd4".split(), 6),
    ("Petrov", "e4 e5 Nf3 Nf6".split(), 5),
    ("Vienna", "e4 e5 Nc3 Nf6".split(), 3),
    ("Bishop's Opening", "e4 e5 Bc4 Nf6".split(), 2),
    ("King's Gambit", "e4 e5 f4 exf4".split(), 2),
    ("Sicilian, Open", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3".split(), 14),
    ("Sicilian, Najdorf", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6".split(), 8),
    ("Sicilian, Taimanov", "e4 c5 Nf3 e6".split(), 6),
    ("Sicilian, Rossolimo", "e4 c5 Nf3 Nc6 Bb5".split(), 4),
    ("Sicilian, Closed", "e4 c5 Nc3".split(), 3),
    ("Sicilian, Alapin", "e4 c5 c3".split(), 4),
    ("French, Classical", "e4 e6 d4 d5 Nc3 Nf6".split(), 10),
    ("French, Tarrasch", "e4 e6 d4 d5 Nd2".split(), 4),
    ("Caro-Kann, Classical", "e4 c6 d4 d5 Nc3 dxe4 Nxe4".split(), 8),
    ("Caro-Kann, Advance", "e4 c6 d4 d5 e5 Bf5".split(), 5),
    ("Pirc", "e4 d6 d4 Nf6 Nc3 g6".split(), 4),
    ("Modern Defense", "e4 g6".split(), 2),
    ("Scandinavian", "e4 d5 exd5 Qxd5 Nc3 Qa5".split(), 4),
    ("Alekhine", "e4 Nf6 e5 Nd5 d4 d6".split(), 3),
    ("Queen's Gambit Declined", "d4 d5 c4 e6 Nc3 Nf6".split(), 10),
    ("Queen's Gambit Accepted", "d4 d5 c4 dxc4 Nf3 Nf6".split(), 4),
    ("Slav", "d4 d5 c4 c6 Nf3 Nf6".split(), 8),
    ("King's Indian", "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6".split(), 8),
    ("Nimzo-Indian", "d4 Nf6 c4 e6 Nc3 Bb4".split(), 8),
    ("Queen's Indian", "d4 Nf6 c4 e6 Nf3 b6".split(), 5),
    ("Grunfeld", "d4 Nf6 c4 g6 Nc3 d5".split(), 5),
    ("Dutch", "d4 f5".split(), 3),
    ("Benoni", "d4 Nf6 c4 c5".split(), 3),
    ("London System", "d4 d5 Nf3 Nf6 Bf4".split(), 6),
    ("English, Symmetric", "c4 c5 Nf3 Nf6".split(), 4),
    ("English, Reversed Sicilian", "c4 e5 Nc3 Nf6".split(), 4),
    ("English vs d5", "c4 d5".split(), 2),
    ("Reti", "Nf3 d5 c4".split(), 3),
]

# Format d'une entree Polyglot : cle Zobrist (8o), coup (2o), poids (2o), "learn" (4o).
_ENTRY = struct.Struct(">QHHI")

_PROMOTION_BITS = {
    None: 0,
    chess.KNIGHT: 1,
    chess.BISHOP: 2,
    chess.ROOK: 3,
    chess.QUEEN: 4,
}


def _encode_move(board: chess.Board, move: chess.Move) -> int:
    """Encode un coup au format Polyglot (voir chess.polyglot.MemoryMappedReader)."""
    to_square = move.to_square
    if board.is_castling(move):
        # Polyglot encode le roque comme un roi qui va sur la case de sa propre tour
        # (norme pre-Chess960), pas sur sa case d'arrivee habituelle (g1/c1/g8/c8).
        rook_file = 7 if board.is_kingside_castling(move) else 0
        to_square = chess.square(rook_file, chess.square_rank(move.from_square))
    promotion_bits = _PROMOTION_BITS[move.promotion]
    return (promotion_bits << 12) | (move.from_square << 6) | to_square


def build_entries(lines: list[tuple[str, list[str], int]]) -> list[tuple[int, int, int]]:
    """Rejoue chaque ligne et cumule (cle, coup_encode, poids) par position+coup."""
    weights: dict[tuple[int, int], int] = {}
    for name, sans, weight in lines:
        board = chess.Board()
        for san in sans:
            try:
                move = board.parse_san(san)
            except ValueError as exc:
                raise ValueError(f"{name!r} : coup invalide {san!r} ({exc})") from exc
            key = chess.polyglot.zobrist_hash(board)
            raw_move = _encode_move(board, move)
            weights[(key, raw_move)] = weights.get((key, raw_move), 0) + weight
            board.push(move)
    return [(key, raw_move, weight) for (key, raw_move), weight in weights.items()]


_RESULT_SCORES = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}
_MAX_WEIGHT = 0xFFFF


def read_openings(pgn_paths: list[Path], max_plies: int) -> tuple[list[tuple[str, ...]], list[float]]:
    """Lit les `max_plies` premiers coups (SAN) et le score des blancs de chaque partie.

    Lecteur volontairement minimal (beaucoup plus rapide que chess.pgn) : il suffit
    pour les exports Lichess, sans variantes. Les parties sans resultat sont ignorees.
    """
    openings: list[tuple[str, ...]] = []
    white_scores: list[float] = []
    intern = sys.intern

    def flush(result: str | None, movetext: list[str]) -> None:
        score = _RESULT_SCORES.get(result or "")
        if score is None or not movetext:
            return
        tokens: list[str] = []
        for chunk in movetext:
            for token in chunk.split():
                if token[0].isdigit() and (token.endswith(".") or token in _RESULT_SCORES):
                    continue  # numero de coup ("12." ou "12...") ou resultat final
                if token[0] in "{($;" or token == "*":
                    continue  # commentaires et NAG : absents des exports Elite
                tokens.append(intern(token.rstrip("!?")))
                if len(tokens) == max_plies:
                    break
            if len(tokens) == max_plies:
                break
        openings.append(tuple(tokens))
        white_scores.append(score)

    for path in pgn_paths:
        result: str | None = None
        movetext: list[str] = []
        with path.open(encoding="utf-8", errors="replace") as pgn_file:
            for line in pgn_file:
                if line.startswith("["):
                    if movetext:
                        flush(result, movetext)
                        result, movetext = None, []
                    if line.startswith("[Result "):
                        result = line.split('"')[1]
                elif line.strip():
                    movetext.append(line)
            flush(result, movetext)
    return openings, white_scores


def build_entries_from_games(
    openings: list[tuple[str, ...]],
    white_scores: list[float],
    min_games: int,
    max_score_drop: float,
    min_share: float,
) -> list[tuple[int, int, int]]:
    """Parcourt l'arbre des parties niveau par niveau et renvoie (cle, coup, poids)."""
    # (cle Zobrist, coup encode) -> [parties, somme des scores du joueur au trait].
    # Les transpositions s'additionnent : chaque partie ne suit qu'un chemin.
    stats: dict[tuple[int, int], list[float]] = defaultdict(lambda: [0, 0.0])
    nodes: list[tuple[chess.Board, list[int]]] = [(chess.Board(), list(range(len(openings))))]
    ply = 0
    while nodes:
        next_nodes: list[tuple[chess.Board, list[int]]] = []
        for board, game_indices in nodes:
            by_move: dict[str, list[int]] = defaultdict(list)
            for index in game_indices:
                opening = openings[index]
                if len(opening) > ply:
                    by_move[opening[ply]].append(index)
            key = chess.polyglot.zobrist_hash(board)
            for san, indices in by_move.items():
                if len(indices) < min_games:
                    continue
                move = board.parse_san(san)
                white_total = sum(white_scores[index] for index in indices)
                mover_total = white_total if board.turn == chess.WHITE else len(indices) - white_total
                entry = stats[(key, _encode_move(board, move))]
                entry[0] += len(indices)
                entry[1] += mover_total
                child = board.copy(stack=False)
                child.push(move)
                next_nodes.append((child, indices))
        nodes = next_nodes
        ply += 1

    by_position: dict[int, list[tuple[int, float, float]]] = defaultdict(list)
    for (key, raw_move), (games, mover_total) in stats.items():
        by_position[key].append((raw_move, games, mover_total))

    entries: list[tuple[int, int, int]] = []
    for key, moves in by_position.items():
        position_games = sum(games for _, games, _ in moves)
        position_score = sum(total for _, _, total in moves) / position_games
        kept = [
            (raw_move, games * (total / games))
            for raw_move, games, total in moves
            if total / games >= position_score - max_score_drop and games >= min_share * position_games
        ]
        # Tous les coups gardes peuvent avoir un score nul sur un petit echantillon.
        scale = min(1.0, _MAX_WEIGHT / max(max(weight for _, weight in kept), 1e-9))
        entries.extend((key, raw_move, max(1, round(weight * scale))) for raw_move, weight in kept)
    return entries


def write_book(entries: list[tuple[int, int, int]], out_path: Path) -> None:
    # Un livre Polyglot doit etre trie par cle croissante (recherche par dichotomie).
    entries = sorted(entries, key=lambda entry: entry[0])
    with out_path.open("wb") as book_file:
        for key, raw_move, weight in entries:
            book_file.write(_ENTRY.pack(key, raw_move, weight, 0))


def _print_book_summary(out_path: Path) -> None:
    """Affiche les coups du livre et leur probabilite sur quelques positions connues."""
    with chess.polyglot.open_reader(out_path) as reader:
        for sans in ([], ["e4"], ["d4"], ["e4", "e5"], ["e4", "c5"]):
            board = chess.Board()
            for san in sans:
                board.push_san(san)
            found = list(reader.find_all(board))
            total = sum(entry.weight for entry in found) or 1
            moves = ", ".join(
                f"{board.san(entry.move)} {100 * entry.weight / total:.0f}%"
                for entry in sorted(found, key=lambda entry: -entry.weight)
            )
            print(f"  {' '.join(sans) or 'depart'} -> {moves or '(hors livre)'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("lichess-bot-service/book.bin"),
        help="chemin du fichier .bin genere",
    )
    parser.add_argument("--pgn", type=Path, nargs="+", help="parties PGN sources (sinon : OPENING_LINES)")
    parser.add_argument(
        "--max-plies",
        type=int,
        default=20,
        help="profondeur du livre en demi-coups (lichess-bot : max_depth=10 coups = 20 demi-coups)",
    )
    parser.add_argument("--min-games", type=int, default=10, help="parties minimum pour garder un coup")
    parser.add_argument(
        "--max-score-drop",
        type=float,
        default=0.05,
        help="ecart de score maximal sous la moyenne de la position pour qu'un coup soit joue",
    )
    parser.add_argument(
        "--min-share",
        type=float,
        default=0.02,
        help="part minimale des parties de la position pour qu'un coup soit joue (ecarte 1.g4, 1...h5, etc.)",
    )
    args = parser.parse_args()

    if args.pgn:
        start = time.perf_counter()
        openings, white_scores = read_openings(args.pgn, args.max_plies)
        print(f"{len(openings)} parties lues en {time.perf_counter() - start:.0f} s")
        entries = build_entries_from_games(
            openings, white_scores, args.min_games, args.max_score_drop, args.min_share
        )
        source = f"{len(openings)} parties, min {args.min_games}, {args.max_plies} demi-coups"
    else:
        entries = build_entries(OPENING_LINES)
        source = f"{len(OPENING_LINES)} lignes"
    write_book(entries, args.out)
    positions = len({key for key, _, _ in entries})
    print(f"{args.out} : {len(entries)} coups sur {positions} positions ({source})")
    _print_book_summary(args.out)


if __name__ == "__main__":
    main()
