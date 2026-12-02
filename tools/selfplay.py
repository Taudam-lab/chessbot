"""Parties du bot contre lui-meme, pour le Texel tuning sur resultats.

Chaque position jouee est enregistree avec le resultat final de sa partie,
du point de vue des Blancs (1 = victoire blanche, 0,5 = nulle, 0 = defaite).
C'est la cible du Texel tuning d'origine : contrairement aux evaluations
Stockfish du dump Lichess, elle porte sur les positions que le bot rencontre
reellement, et elle ne demande pas a une evaluation statique d'imiter une
recherche de 40 coups.

Diversite : chaque partie part d'une ligne du livre (`tools/build_book.py`)
puis de quelques coups aleatoires. Sans eux, deux parties de la meme ouverture
se ressembleraient trop. Les positions de cette phase ne sont pas enregistrees.

Arbitrage, pour ne pas jouer des finales jouees d'avance :
- victoire quand le score depasse `--win-score` pendant `--win-plies` demi-coups
  d'affilee, du meme cote ;
- nulle quand le score reste sous `--draw-score` pendant `--draw-plies`
  demi-coups d'affilee, apres le coup `--draw-after`.

Les lignes sont ajoutees a la fin de `--out` partie par partie : on peut
interrompre et relancer, les parties deja jouees sont gardees.

Usage (depuis la racine du projet) :
    python -m tools.selfplay --games 4000 --workers 8 --out data/selfplay.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
import random
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

import chess

from app.bots.minimax import MATE_THRESHOLD, MinimaxBot
from tools.build_book import OPENING_LINES


def _play(index: int, seed: int, args: argparse.Namespace) -> list[dict]:
    rng = random.Random(seed * 1_000_003 + index)
    bot = MinimaxBot(name="selfplay", label="selfplay", time_budget=args.time_budget)

    board = chess.Board()
    _name, moves, _weight = OPENING_LINES[index % len(OPENING_LINES)]
    for san in moves:
        board.push_san(san)
    for _ in range(args.random_plies):
        legal = list(board.legal_moves)
        if not legal or board.is_game_over():
            break
        board.push(rng.choice(legal))

    records: list[dict] = []
    win_streak = 0
    draw_streak = 0
    last_sign = 0
    result: float | None = None
    plies = 0
    while plies < args.max_plies:
        outcome = board.outcome(claim_draw=True)
        if outcome is not None:
            result = 0.5 if outcome.winner is None else (1.0 if outcome.winner == chess.WHITE else 0.0)
            break

        report = bot.search(board)
        if report.move is None:
            break
        white_score = report.score if board.turn == chess.WHITE else -report.score
        # `game` : identifiant unique d'un run a l'autre (la graine change),
        # pour que `tools/tune_eval.py` separe entrainement et validation par
        # partie meme quand plusieurs runs sont concatenes dans le meme fichier.
        records.append({"fen": board.fen(), "score": white_score, "ply": board.ply(), "game": seed * 100_000 + index})

        sign = (white_score > 0) - (white_score < 0)
        if abs(white_score) >= args.win_score and sign == last_sign:
            win_streak += 1
        elif abs(white_score) >= args.win_score:
            win_streak = 1
        else:
            win_streak = 0
        last_sign = sign
        if win_streak >= args.win_plies or abs(white_score) >= MATE_THRESHOLD and win_streak >= 2:
            result = 1.0 if sign > 0 else 0.0
            break

        if board.ply() >= args.draw_after and abs(white_score) <= args.draw_score:
            draw_streak += 1
            if draw_streak >= args.draw_plies:
                result = 0.5
                break
        else:
            draw_streak = 0

        board.push(report.move)
        plies += 1

    if result is None:  # limite de longueur : on compte la partie nulle
        result = 0.5
    for record in records:
        record["result"] = result
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--games", type=int, default=1000)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 1) - 1))
    parser.add_argument("--time-budget", type=float, default=0.1, help="secondes par coup")
    parser.add_argument("--random-plies", type=int, default=6, help="coups aleatoires apres l'ouverture")
    parser.add_argument("--max-plies", type=int, default=400)
    parser.add_argument("--win-score", type=int, default=1000)
    parser.add_argument("--win-plies", type=int, default=6)
    parser.add_argument("--draw-score", type=int, default=15)
    parser.add_argument("--draw-plies", type=int, default=16)
    parser.add_argument("--draw-after", type=int, default=80, help="demi-coup a partir duquel on arbitre la nulle")
    parser.add_argument("--seed", type=int, default=None, help="defaut : l'heure, pour ne pas rejouer les memes parties")
    parser.add_argument("--out", default="data/selfplay.jsonl")
    args = parser.parse_args()

    seed = args.seed if args.seed is not None else int(time.time())
    print(f"{args.games} parties, {args.time_budget} s/coup, {args.workers} workers, graine {seed} -> {args.out}")
    started = time.monotonic()
    tally = {1.0: 0, 0.5: 0, 0.0: 0}
    positions = 0
    with ProcessPoolExecutor(max_workers=args.workers) as pool, open(args.out, "a", encoding="utf-8") as out:
        futures = [pool.submit(_play, i, seed, args) for i in range(args.games)]
        for done, future in enumerate(as_completed(futures), 1):
            records = future.result()
            for record in records:
                out.write(json.dumps(record) + "\n")
            out.flush()
            positions += len(records)
            if records:
                tally[records[0]["result"]] += 1
            if done % 50 == 0 or done == args.games:
                elapsed = time.monotonic() - started
                print(
                    f"  {done:>5d}/{args.games} parties, {positions:>8,d} positions "
                    f"(+{tally[1.0]} ={tally[0.5]} -{tally[0.0]}), {elapsed / 60:5.1f} min",
                    flush=True,
                )


if __name__ == "__main__":
    main()
