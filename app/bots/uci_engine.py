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
    _process: subprocess.Popen | None = field(default=None, init=False, repr=False, compare=False)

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
        self._engine()
        # La position de depart et les coups joues : le moteur voit l'historique,
        # donc les repetitions.
        moves = " ".join(move.uci() for move in board.move_stack)
        position = f"position fen {board.root().fen()}" + (f" moves {moves}" if moves else "")
        self._send(position)
        if ms_left is not None:
            # Seule notre pendule compte pour le moteur ; on ne connait pas celle
            # de l'adversaire, on donne la meme.
            self._send(f"go wtime {ms_left} btime {ms_left} winc {increment_ms} binc {increment_ms}")
        else:
            self._send(f"go movetime {int(self.time_budget * 1000)}")
        reply = self._read_until("bestmove").split()
        if len(reply) < 2 or reply[1] == "0000":
            return None
        return chess.Move.from_uci(reply[1])
