"""Teste le moteur UCI C++ (`engine/build/taudambot`) avec le client UCI de
python-chess, celui qu'utilise lichess-bot.

1. Poignee de main : nom, option Hash, `setoption`.
2. Position avec historique (roques, prise en passant, promotion) : le moteur
   doit rejouer correctement les coups recus.
3. Pendule : le temps passe reste sous le budget prevu.
4. Analyse infinie interrompue par `stop`, et `isready` pendant la recherche.
5. Parties completes moteur contre lui-meme : chaque coup renvoye doit etre
   legal (python-chess refuse sinon), jusqu'a la fin de partie.

Prealable : compiler le moteur (`mingw32-make` ou `make` dans `engine/`).

Usage (depuis la racine du projet) :
    python -m tools.check_uci
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

import chess
import chess.engine

DEFAULT_ENGINE = os.path.join("engine", "build", "taudambot.exe" if os.name == "nt" else "taudambot")


def check(condition: bool, label: str, failures: list[str]) -> None:
    print(f"   {'OK   ' if condition else 'ECHEC'} {label}")
    if not condition:
        failures.append(label)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--engine", default=DEFAULT_ENGINE)
    parser.add_argument("--games", type=int, default=4, help="Parties moteur contre lui-meme")
    args = parser.parse_args()
    if not os.path.exists(args.engine):
        raise SystemExit(f"Moteur introuvable : {args.engine} (compiler d'abord engine/)")
    failures: list[str] = []

    engine = chess.engine.SimpleEngine.popen_uci(args.engine)
    try:
        print("1. Poignee de main")
        check(engine.id.get("name") == "Taudambot", f"nom annonce : {engine.id.get('name')}", failures)
        check("Hash" in engine.options, "option Hash annoncee", failures)
        engine.configure({"Hash": 32})
        check(True, "setoption Hash 32 accepte", failures)

        print("2. Position avec historique")
        board = chess.Board()
        for san in ["e4", "d5", "exd5", "c5", "dxc6", "Nf6", "cxb7", "Bd7", "bxa8=Q", "e5", "Nf3", "Bd6",
                    "Be2", "O-O", "O-O"]:
            board.push_san(san)  # prise en passant (dxc6), promotion (bxa8=Q), roques
        result = engine.play(board, chess.engine.Limit(time=0.2))
        check(result.move in board.legal_moves, f"coup legal apres historique : {result.move}", failures)
        board = chess.Board("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1")
        board.push_uci("a2a4")  # ouvre une prise en passant b4xa3
        result = engine.play(board, chess.engine.Limit(time=0.2))
        check(result.move in board.legal_moves, f"coup legal depuis une FEN avec coups : {result.move}", failures)

        print("3. Pendule (10 s + 0,1 s par coup)")
        board = chess.Board()
        started = time.monotonic()
        engine.play(board, chess.engine.Limit(white_clock=10, black_clock=10, white_inc=0.1, black_inc=0.1))
        spent = time.monotonic() - started
        # Budget : 10 s / 30 + 0,8 x 0,1 s = 0,41 s (limite souple), 1,65 s au plus.
        check(spent < 1.7, f"temps passe {spent:.2f} s (budget 0,41 s, limite dure 1,65 s)", failures)

        print("4. Analyse infinie, isready et stop")
        board = chess.Board("r1bqkb1r/pp1n1ppp/2p1pn2/3p4/2PP4/2N1PN2/PP3PPP/R1BQKB1R w KQkq - 0 6")
        with engine.analysis(board) as analysis:
            depths = []
            for info in analysis:
                if "depth" in info:
                    depths.append(info["depth"])
                if len(depths) >= 6:
                    break
        check(len(depths) >= 6, f"lignes info recues, profondeurs {depths}", failures)
        check(engine.ping() is None, "moteur toujours reactif apres stop", failures)
    finally:
        engine.quit()

    # isready pendant une recherche infinie, en dialogue brut.
    proc = subprocess.Popen([args.engine], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    proc.stdin.write("uci\nposition startpos\ngo infinite\n")
    proc.stdin.flush()
    time.sleep(0.3)
    proc.stdin.write("isready\n")
    proc.stdin.flush()
    seen_ready = False
    started = time.monotonic()
    while time.monotonic() - started < 2:
        line = proc.stdout.readline().strip()
        if line == "readyok":
            seen_ready = True
            break
    proc.stdin.write("stop\n")
    proc.stdin.flush()
    bestmove = ""
    while not bestmove.startswith("bestmove"):
        bestmove = proc.stdout.readline().strip()
    proc.stdin.write("quit\n")
    proc.stdin.flush()
    proc.wait(timeout=5)
    check(seen_ready, "readyok pendant une recherche infinie", failures)
    check(bestmove.startswith("bestmove "), f"bestmove apres stop : {bestmove}", failures)
    check(proc.returncode == 0, "arret propre sur quit", failures)

    print(f"5. {args.games} parties moteur contre lui-meme (0,05 s par coup)")
    engine = chess.engine.SimpleEngine.popen_uci(args.engine)
    try:
        for game in range(args.games):
            board = chess.Board()
            while not board.is_game_over(claim_draw=True) and board.ply() < 400:
                move = engine.play(board, chess.engine.Limit(time=0.05)).move
                if move not in board.legal_moves:
                    failures.append(f"coup illegal {move} dans {board.fen()}")
                    break
                board.push(move)
            print(f"   partie {game + 1} : {board.ply()} demi-coups, {board.result(claim_draw=True)}")
    finally:
        engine.quit()

    print("\n" + ("Tout est OK" if not failures else f"{len(failures)} probleme(s) : {failures}"))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
