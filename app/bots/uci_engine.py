"""Bot qui fait jouer un moteur UCI externe, par exemple le moteur C++ de
`engine/` : l'arene peut ainsi l'opposer aux bots Python.

Le moteur est lance a la premiere demande de coup puis reutilise (un process
par bot et par process Python), et quitte a la fin du programme. Son journal
(stderr) est coupe : une ligne par coup noierait la sortie de l'arene.
"""

from __future__ import annotations

import atexit
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import chess
import chess.engine

_ROOT = Path(__file__).resolve().parent.parent.parent
#: Moteur C++ compile dans engine/build (surchargeable par variable d'environnement).
DEFAULT_ENGINE_PATH = os.environ.get(
    "CHESSBOT_ENGINE", str(_ROOT / "engine" / "build" / ("taudambot.exe" if os.name == "nt" else "taudambot"))
)


@dataclass
class UciEngineBot:
    name: str
    label: str
    path: str = DEFAULT_ENGINE_PATH
    #: Temps par coup sans pendule, en secondes (comme MinimaxBot).
    time_budget: float = 0.6
    _engine: chess.engine.SimpleEngine | None = field(default=None, init=False, repr=False, compare=False)

    def _get_engine(self) -> chess.engine.SimpleEngine:
        if self._engine is None:
            if not os.path.exists(self.path):
                raise RuntimeError(f"Moteur UCI introuvable : {self.path} (compiler engine/ d'abord)")
            self._engine = chess.engine.SimpleEngine.popen_uci(self.path, stderr=subprocess.DEVNULL)
            atexit.register(self.close)
        return self._engine

    def close(self) -> None:
        if self._engine is not None:
            try:
                self._engine.quit()
            except chess.engine.EngineError:
                pass
            self._engine = None

    def choose_move(
        self,
        board: chess.Board,
        ms_left: int | None = None,
        increment_ms: int = 0,
    ) -> chess.Move | None:
        if board.is_game_over():
            return None
        if ms_left is not None:
            # Seule notre pendule compte pour le moteur ; on ne connait pas celle
            # de l'adversaire, on donne la meme.
            seconds, increment = ms_left / 1000, increment_ms / 1000
            limit = chess.engine.Limit(
                white_clock=seconds, black_clock=seconds, white_inc=increment, black_inc=increment
            )
        else:
            limit = chess.engine.Limit(time=self.time_budget)
        return self._get_engine().play(board, limit).move
