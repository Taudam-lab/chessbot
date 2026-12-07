"""Bot qui fait jouer un moteur UCI externe, par exemple le moteur C++ de
`engine/` : l'arene peut ainsi l'opposer aux bots Python.

Dialogue UCI minimal ecrit a la main, sans `chess.engine` : le client de
python-chess fait tourner un thread non « daemon », que Python attend a la
fermeture avant d'executer le moindre nettoyage. Dans les process de l'arene,
le moteur n'etait alors jamais quitte et tout restait bloque en fin de match.
Ici, aucun thread : quand le process Python se termine, ses tuyaux se ferment,
et le moteur quitte de lui-meme en voyant la fin de son entree.

Le moteur est lance a la premiere demande de coup puis reutilise (un process
par bot et par process Python). Son journal (stderr) est coupe : une ligne par
coup noierait la sortie de l'arene.
"""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

import chess

_ROOT = Path(__file__).resolve().parent.parent.parent
#: Moteur C++ compile dans engine/build (surchargeable par variable d'environnement).
DEFAULT_ENGINE_PATH = os.environ.get(
    "CHESSBOT_ENGINE", str(_ROOT / "engine" / "build" / ("taudambot.exe" if os.name == "nt" else "taudambot"))
)
#: Version en cours de test, compilee avec `make BUILD=build-dev`.
ENGINE_DEV_PATH = _ROOT / "engine" / "build-dev" / ("taudambot.exe" if os.name == "nt" else "taudambot")


@dataclass
class UciEngineBot:
    name: str
    label: str
    path: str = DEFAULT_ENGINE_PATH
    #: Temps par coup sans pendule, en secondes (comme MinimaxBot).
    time_budget: float = 0.6
    #: Options UCI envoyees au demarrage (ex. {"EvalFile": "data/nnue/net.bin"}).
    options: dict[str, str] = field(default_factory=dict)
    #: Reflechir sur le temps adverse (avec une pendule seulement), comme
    #: lichess-bot avec `ponder: true` : apres son coup, le moteur cherche
    #: deja dans la position ou l'adversaire a joue la reponse attendue. Il
    #: lui faut un coeur libre pendant que l'adversaire reflechit.
    ponder: bool = False
    _process: subprocess.Popen | None = field(default=None, init=False, repr=False, compare=False)
    #: Position en cours de reflexion (FEN de depart, coups), ou None.
    _pondering: tuple[str, list[str]] | None = field(default=None, init=False, repr=False, compare=False)

    def _send(self, command: str) -> None:
        assert self._process is not None and self._process.stdin is not None
        self._process.stdin.write(command + "\n")
        self._process.stdin.flush()

    def _read_until(self, prefix: str) -> str:
        assert self._process is not None and self._process.stdout is not None
        while True:
            line = self._process.stdout.readline()
            if not line:
                raise RuntimeError(f"Le moteur {self.path} s'est arrete (attendu : {prefix})")
            if line.startswith(prefix):
                return line.strip()

    def _engine(self) -> None:
        if self._process is not None and self._process.poll() is None:
            return
        if not os.path.exists(self.path):
            raise RuntimeError(f"Moteur UCI introuvable : {self.path} (compiler engine/ d'abord)")
        self._process = subprocess.Popen(
            [self.path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        self._pondering = None
        self._send("uci")
        self._read_until("uciok")
        for name, value in self.options.items():
            self._send(f"setoption name {name} value {value}")
        self._send("isready")
        self._read_until("readyok")

    def close(self) -> None:
        if self._process is not None and self._process.poll() is None:
            try:
                self._send("quit")
                self._process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                self._process.kill()
        self._process = None

    def choose_move(
        self,
        board: chess.Board,
        ms_left: int | None = None,
        increment_ms: int = 0,
    ) -> chess.Move | None:
        if board.is_game_over():
            return None
        started = time.monotonic()
        self._engine()
        root = board.root().fen()
        played = [move.uci() for move in board.move_stack]
        reply = None
        if self._pondering is not None:
            if self._pondering == (root, played):
                # L'adversaire a joue le coup attendu : la recherche continue.
                self._send("ponderhit")
                reply = self._read_until("bestmove").split()
            else:
                self._send("stop")
                self._read_until("bestmove")
            self._pondering = None
        if reply is None:
            # La position de depart et les coups joues : le moteur voit
            # l'historique, donc les repetitions.
            self._send(self._position(root, played))
            if ms_left is not None:
                self._send(self._go(ms_left, increment_ms))
            else:
                self._send(f"go movetime {int(self.time_budget * 1000)}")
            reply = self._read_until("bestmove").split()
        if len(reply) < 2 or reply[1] == "0000":
            return None
        move = chess.Move.from_uci(reply[1])
        if self.ponder and ms_left is not None and len(reply) >= 4 and reply[2] == "ponder":
            # Comme python-chess : notre pendule moins le temps pris, plus
            # l'increment rendu apres le coup.
            used_ms = round((time.monotonic() - started) * 1000)
            line = played + [move.uci(), reply[3]]
            self._send(self._position(root, line))
            self._send("go ponder " + self._go(max(ms_left - used_ms + increment_ms, 1), increment_ms)[3:])
            self._pondering = (root, line)
        return move

    @staticmethod
    def _position(root: str, moves: list[str]) -> str:
        return f"position fen {root}" + (f" moves {' '.join(moves)}" if moves else "")

    @staticmethod
    def _go(ms_left: int, increment_ms: int) -> str:
        # Seule notre pendule compte pour le moteur ; on ne connait pas celle
        # de l'adversaire, on donne la meme.
        return f"go wtime {ms_left} btime {ms_left} winc {increment_ms} binc {increment_ms}"
