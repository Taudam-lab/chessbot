"""Evaluation construite a partir d'un jeu de constantes reglees par
`tools/tune_eval.py` (fichiers `data/tuned_<mode>.json`).

Meme algorithme que `evaluation.evaluate()`, mais les constantes viennent d'un
dictionnaire au lieu du module. Sert a faire jouer une evaluation reglee dans
l'arene (`tools/arena.py --eval-a ...`) sans toucher a l'evaluation deployee.
Rien dans `app/bots/__init__.py` ne l'importe.

Deux formats, comme l'outil de reglage :
- `shared` : une table piece/case par piece hors roi, valable a toute phase
  (la structure de `evaluation.py`) ;
- `tapered` : une table et une valeur materielle par phase pour chaque piece.

Les deux passent par le meme code : en `shared`, les tables de milieu de partie
et de finale sont simplement identiques. Pour ne pas payer deux lectures de
table par piece, valeurs de milieu de partie et de finale sont empaquetees dans
un seul entier (`mg + eg * 2^16`) : une addition par piece, comme dans
`evaluation.py`, et on depaquette une seule fois a la fin.

`current_params()` exprime les constantes actuelles de `evaluation.py` dans ce
format : `evaluate` construit a partir d'elles doit redonner exactement
`evaluation.evaluate()`, ce que verifie `python -m app.bots.tuned_eval`.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import lru_cache

import chess

from app.bots import evaluation as ev

_PIECES = {
    "PAWN": chess.PAWN,
    "KNIGHT": chess.KNIGHT,
    "BISHOP": chess.BISHOP,
    "ROOK": chess.ROOK,
    "QUEEN": chess.QUEEN,
}
_SHIFT = 16
#: Largement au-dessus de tout score de milieu de partie (quelques milliers de
#: centipions au plus) : le depaquetage reste exact.
_HALF = 1 << (_SHIFT - 1)
_PAWN_CACHE_MAX = 200_000


def current_params() -> dict:
    """Les constantes de `evaluation.py`, au format des fichiers regles."""
    params: dict = {
        "mode": "shared",
        "PIECE_VALUES": {name: ev.PIECE_VALUES[pt] for name, pt in _PIECES.items()},
        "PST_KING_MG": list(ev._PST_KING_MG),
        "PST_KING_EG": list(ev._PST_KING_EG),
        "PASSED_PAWN_MG": list(ev.PASSED_PAWN_MG),
        "PASSED_PAWN_EG": list(ev.PASSED_PAWN_EG),
    }
    for name, pt in _PIECES.items():
        params[f"PST_{name}"] = list(ev._PST_MG[pt])
    for name in (
        "BISHOP_PAIR_MG", "BISHOP_PAIR_EG", "SHIELD_PENALTY_MG", "SEMI_OPEN_FILE_PENALTY_MG",
        "OPEN_FILE_EXTRA_MG", "PASSED_ENEMY_KING_DIST_EG", "PASSED_OWN_KING_DIST_EG",
        "DOUBLED_PAWN_MG", "DOUBLED_PAWN_EG", "ISOLATED_PAWN_MG", "ISOLATED_PAWN_EG",
    ):
        params[name] = getattr(ev, name)
    return params


def _piece_values(params: dict, name: str, suffix: str) -> tuple[int, list[int]]:
    key = "" if params["mode"] == "shared" else suffix
    return params[f"PIECE_VALUES{key}"][name], params[f"PST_{name}{key}"]


def make_evaluate(params: dict) -> Callable[[chess.Board], int]:
    """Construit une fonction d'evaluation (point de vue du camp au trait)."""
    # Tables empaquetees [couleur][type de piece][case], signe deja applique.
    # Meme retournement que `evaluation._build_common` : `sq ^ 56` pour les
    # Blancs, `sq` brut (miroir vertical) pour les Noirs.
    packed: list[list[list[int] | None]] = [[None] * 7, [None] * 7]
    for color in (chess.WHITE, chess.BLACK):
        sign = 1 if color == chess.WHITE else -1
        squares = [sq ^ 56 if color == chess.WHITE else sq for sq in range(64)]
        for name, pt in _PIECES.items():
            mg_base, mg_pst = _piece_values(params, name, "_MG")
            eg_base, eg_pst = _piece_values(params, name, "_EG")
            packed[color][pt] = [
                sign * ((mg_base + mg_pst[t]) + ((eg_base + eg_pst[t]) << _SHIFT)) for t in squares
            ]
        king_mg, king_eg = params["PST_KING_MG"], params["PST_KING_EG"]
        packed[color][chess.KING] = [sign * (king_mg[t] + (king_eg[t] << _SHIFT)) for t in squares]

    bishop_pair_mg = params["BISHOP_PAIR_MG"]
    bishop_pair_eg = params["BISHOP_PAIR_EG"]
    shield_penalty = params["SHIELD_PENALTY_MG"]
    semi_open_penalty = params["SEMI_OPEN_FILE_PENALTY_MG"]
    open_extra = params["OPEN_FILE_EXTRA_MG"]
    passed_mg = tuple(params["PASSED_PAWN_MG"])
    passed_eg = tuple(params["PASSED_PAWN_EG"])
    enemy_dist = params["PASSED_ENEMY_KING_DIST_EG"]
    own_dist = params["PASSED_OWN_KING_DIST_EG"]
    doubled_mg, doubled_eg = params["DOUBLED_PAWN_MG"], params["DOUBLED_PAWN_EG"]
    isolated_mg, isolated_eg = params["ISOLATED_PAWN_MG"], params["ISOLATED_PAWN_EG"]

    non_king = ev._NON_KING
    phase_weights = ev._PHASE_WEIGHTS
    total_phase = ev._TOTAL_PHASE
    expected_shield = ev._EXPECTED_SHIELD_PAWNS
    shield_masks = ev._SHIELD
    king_files = ev._KING_FILES
    passed_spans = ev._PASSED_SPAN
    front_files_all = ev._FRONT_FILE
    adjacent_files = ev._ADJACENT_FILES
    bb_files = chess.BB_FILES
    king_weight = ev._PASSED_KING_WEIGHT
    popcount = chess.popcount
    distance = chess.square_distance

    def king_danger(color, king_square, own_pawns, enemy_pawns):
        penalty = 0
        present = popcount(own_pawns & shield_masks[color][king_square])
        if present < expected_shield:
            penalty += (expected_shield - present) * shield_penalty
        for file_mask in king_files[king_square]:
            if not own_pawns & file_mask:
                penalty += semi_open_penalty
                if not enemy_pawns & file_mask:
                    penalty += open_extra
        return penalty

    def pawn_structure(color, own_pawns, enemy_pawns):
        mg = eg = passed = 0
        for file_index in range(8):
            on_file = own_pawns & bb_files[file_index]
            if not on_file:
                continue
            count = popcount(on_file)
            if count > 1:
                mg -= (count - 1) * doubled_mg
                eg -= (count - 1) * doubled_eg
            if not own_pawns & adjacent_files[file_index]:
                mg -= count * isolated_mg
                eg -= count * isolated_eg
        spans = passed_spans[color]
        front_files = front_files_all[color]
        bb = own_pawns
        while bb:
            lsb = bb & -bb
            bb ^= lsb
            square = lsb.bit_length() - 1
            if enemy_pawns & spans[square] or own_pawns & front_files[square]:
                continue
            rank_index = square >> 3
            relative_rank = rank_index if color == chess.WHITE else 7 - rank_index
            mg += passed_mg[relative_rank]
            eg += passed_eg[relative_rank]
            passed |= lsb
        return mg, eg, passed

    # Cache propre a cet evaluateur : celui d'`evaluation.py` est indexe par
    # les seuls pions, il melangerait les scores de deux jeux de constantes.
    pawn_cache: dict[tuple[int, int], tuple[int, int, int, int]] = {}

    def pawn_terms(white_pawns, black_pawns):
        key = (white_pawns, black_pawns)
        entry = pawn_cache.get(key)
        if entry is None:
            w_mg, w_eg, w_passed = pawn_structure(chess.WHITE, white_pawns, black_pawns)
            b_mg, b_eg, b_passed = pawn_structure(chess.BLACK, black_pawns, white_pawns)
            entry = (w_mg - b_mg, w_eg - b_eg, w_passed, b_passed)
            if len(pawn_cache) >= _PAWN_CACHE_MAX:
                pawn_cache.clear()
            pawn_cache[key] = entry
        return entry

    def passed_king(color, passed, own_king, enemy_king):
        bonus = 0
        step = 8 if color == chess.WHITE else -8
        while passed:
            lsb = passed & -passed
            passed ^= lsb
            square = lsb.bit_length() - 1
            rank_index = square >> 3
            relative_rank = rank_index if color == chess.WHITE else 7 - rank_index
            weight = king_weight[relative_rank]
            if not weight:
                continue
            block = square + step
            bonus += weight * (enemy_dist * distance(enemy_king, block) - own_dist * distance(own_king, block))
        return bonus

    def evaluate(board: chess.Board) -> int:
        total = 0
        phase = 0
        bishops = [0, 0]
        for color in (chess.WHITE, chess.BLACK):
            tables = packed[color]
            for piece_type in non_king:
                bb = board.pieces_mask(piece_type, color)
                if not bb:
                    continue
                table = tables[piece_type]
                count = 0
                while bb:
                    lsb = bb & -bb
                    total += table[lsb.bit_length() - 1]
                    bb ^= lsb
                    count += 1
                phase += phase_weights[piece_type] * count
                if piece_type == chess.BISHOP:
                    bishops[color] = count

        white_king = board.king(chess.WHITE)
        black_king = board.king(chess.BLACK)
        total += packed[chess.WHITE][chess.KING][white_king] + packed[chess.BLACK][chess.KING][black_king]
        eg = (total + _HALF) >> _SHIFT
        mg = total - (eg << _SHIFT)

        white_pawns = board.pawns & board.occupied_co[chess.WHITE]
        black_pawns = board.pawns & board.occupied_co[chess.BLACK]
        mg -= king_danger(chess.WHITE, white_king, white_pawns, black_pawns)
        mg += king_danger(chess.BLACK, black_king, black_pawns, white_pawns)

        pawn_mg, pawn_eg, w_passed, b_passed = pawn_terms(white_pawns, black_pawns)
        mg += pawn_mg
        eg += pawn_eg
        if w_passed:
            eg += passed_king(chess.WHITE, w_passed, white_king, black_king)
        if b_passed:
            eg -= passed_king(chess.BLACK, b_passed, black_king, white_king)

        if bishops[chess.WHITE] >= 2:
            mg += bishop_pair_mg
            eg += bishop_pair_eg
        if bishops[chess.BLACK] >= 2:
            mg -= bishop_pair_mg
            eg -= bishop_pair_eg

        if phase > total_phase:
            phase = total_phase
        score = (mg * phase + eg * (total_phase - phase)) // total_phase
        return score if board.turn == chess.WHITE else -score

    return evaluate


@lru_cache(maxsize=None)
def load_evaluate_fn(path: str) -> Callable[[chess.Board], int]:
    """Evaluation construite depuis un fichier `data/tuned_<mode>.json`.

    Mise en cache par chemin : l'arene la redemande a chaque partie, et le
    cache de structure de pions reste ainsi chaud d'une partie a l'autre.
    """
    with open(path, encoding="utf-8") as f:
        return make_evaluate(json.load(f))


def _self_check(path: str, positions: int) -> None:
    """Compare `make_evaluate(current_params())` a `evaluation.evaluate()`."""
    tuned = make_evaluate(current_params())
    checked = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            board = chess.Board(json.loads(line)["fen"])
            expected, got = ev.evaluate(board), tuned(board)
            if expected != got:
                raise SystemExit(f"Ecart sur {board.fen()} : evaluate()={expected}, tuned={got}")
            checked += 1
            if checked >= positions:
                break
    print(f"OK : identique a evaluate() sur {checked} positions")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Verifie que ce module reproduit evaluation.evaluate().")
    parser.add_argument("--data", default="data/eval_1500k.jsonl")
    parser.add_argument("--positions", type=int, default=50_000)
    args = parser.parse_args()
    _self_check(args.data, args.positions)
