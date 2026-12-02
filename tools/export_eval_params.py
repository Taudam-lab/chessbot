"""Exporte les constantes de `app/bots/evaluation.py` en en-tete C++ pour le
moteur `engine/` (fichier `engine/src/eval_params.h`).

Les deux evaluations partagent ainsi exactement les memes valeurs : apres un
reglage (Texel tuning) de l'evaluation Python, on relance ce script et on
recompile le moteur. `tools/check_engine.py` verifie ensuite que les deux
evaluations donnent le meme score.

Usage (depuis la racine du projet) :
    python -m tools.export_eval_params
"""

from __future__ import annotations

import os

import chess

from app.bots import evaluation as ev

OUTPUT = os.path.join("engine", "src", "eval_params.h")
_NAMES = {chess.PAWN: "PAWN", chess.KNIGHT: "KNIGHT", chess.BISHOP: "BISHOP", chess.ROOK: "ROOK", chess.QUEEN: "QUEEN"}


def _table(name: str, values) -> str:
    values = list(values)
    if len(values) == 64:
        rows = [", ".join(f"{v:4d}" for v in values[i : i + 8]) for i in range(0, 64, 8)]
        body = ",\n    ".join(rows)
        return f"constexpr int {name}[64] = {{\n    {body},\n}};\n"
    return f"constexpr int {name}[{len(values)}] = {{{', '.join(str(v) for v in values)}}};\n"


def render() -> str:
    lines = [
        "// FICHIER GENERE par `python -m tools.export_eval_params` a partir de",
        "// app/bots/evaluation.py : ne pas modifier a la main.",
        "//",
        "// Tables piece/case en lecture visuelle, du point de vue des Blancs : la",
        "// premiere ligne est la 8e rangee (a8..h8), la derniere la 1re (a1..h1).",
        "#pragma once",
        "",
        "namespace chess {",
        "namespace eval_params {",
        "",
    ]
    order = [chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING]
    lines.append(_table("PIECE_VALUE", [ev.PIECE_VALUES[pt] for pt in order]).rstrip())
    lines.append(_table("PHASE_WEIGHT", [ev._PHASE_WEIGHTS[pt] for pt in order]).rstrip())
    scalars = {
        "TOTAL_PHASE": ev._TOTAL_PHASE,
        "BISHOP_PAIR_MG": ev.BISHOP_PAIR_MG,
        "BISHOP_PAIR_EG": ev.BISHOP_PAIR_EG,
        "SHIELD_PENALTY_MG": ev.SHIELD_PENALTY_MG,
        "SEMI_OPEN_FILE_PENALTY_MG": ev.SEMI_OPEN_FILE_PENALTY_MG,
        "OPEN_FILE_EXTRA_MG": ev.OPEN_FILE_EXTRA_MG,
        "EXPECTED_SHIELD_PAWNS": ev._EXPECTED_SHIELD_PAWNS,
        "PASSED_ENEMY_KING_DIST_EG": ev.PASSED_ENEMY_KING_DIST_EG,
        "PASSED_OWN_KING_DIST_EG": ev.PASSED_OWN_KING_DIST_EG,
        "DOUBLED_PAWN_MG": ev.DOUBLED_PAWN_MG,
        "DOUBLED_PAWN_EG": ev.DOUBLED_PAWN_EG,
        "ISOLATED_PAWN_MG": ev.ISOLATED_PAWN_MG,
        "ISOLATED_PAWN_EG": ev.ISOLATED_PAWN_EG,
    }
    for name, value in scalars.items():
        lines.append(f"constexpr int {name} = {value};")
    lines.append(_table("PASSED_PAWN_MG", ev.PASSED_PAWN_MG).rstrip())
    lines.append(_table("PASSED_PAWN_EG", ev.PASSED_PAWN_EG).rstrip())
    lines.append(_table("PASSED_KING_WEIGHT", ev._PASSED_KING_WEIGHT).rstrip())
    lines.append("")
    for pt in order[:-1]:
        lines.append(_table(f"PST_{_NAMES[pt]}", ev._PST_MG[pt]))
    lines.append(_table("PST_KING_MG", ev._PST_KING_MG))
    lines.append(_table("PST_KING_EG", ev._PST_KING_EG))
    lines += ["}  // namespace eval_params", "}  // namespace chess", ""]
    return "\n".join(lines)


def main() -> None:
    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(render())
    print(f"{OUTPUT} ecrit")


if __name__ == "__main__":
    main()
