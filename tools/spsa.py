"""Reglage des constantes de recherche par SPSA, comme Fishtest pour Stockfish.

Chaque parametre reglable du moteur (option UCI entiere, cf. `tune_params()`
dans engine/src/search.cpp) a une valeur courante theta. A chaque iteration k,
on tire un signe +-1 par parametre (vecteur Delta), on construit deux moteurs
theta + c_k*Delta et theta - c_k*Delta, et on leur fait jouer une paire de
parties (meme ouverture, couleurs inversees). Avec r = victoires - defaites de
theta+ sur la paire (-2 a +2) :

    theta_i += a_k / c_k * r * Delta_i

Les pas suivent les formules de Fishtest : c_k = c_end * N^g / (k+1)^g et
a_k = r_end * c_end^2 * (A+N)^alpha / (A+k+1)^alpha, avec g = 0,101,
alpha = 0,602, A = N/10 ; c_end (amplitude de la perturbation a la fin) se
donne par parametre, dans l'unite du parametre.

Les paires se jouent en parallele (`--workers`), chacune avec la valeur de
theta au moment ou elle est lancee (mise a jour asynchrone, comme Fishtest).

Le journal ecrit une ligne `Paire k/N : ...` par paire et, toutes les
`--report` paires, une ligne `THETA k {...}` : `--resume JOURNAL` repart de la
derniere (utile si la VM Spot est reprise par Google).

Usage (depuis la racine, moteur compile dans engine/build-dev) :
    python -m tools.spsa --eval data/nnue/net2.bin --pairs 6000 --tc 10+0.1 --workers 8
    python -m tools.spsa --report-log data/spsa.log      # bilan d'un journal
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import dataclass

import chess

from app.bots.uci_engine import ENGINE_DEV_PATH, UciEngineBot
from tools.arena import DEFAULT_MAX_PLIES, TimeControl, _play_game
from tools.build_book import OPENING_LINES

ALPHA = 0.602
GAMMA = 0.101


@dataclass(frozen=True)
class Param:
    name: str
    start: float
    min: int
    max: int
    #: Amplitude de la perturbation en fin de reglage.
    c_end: float


#: Valeurs de depart = constantes actuelles de engine/src/search.cpp.
#: Reglage 1 (10-12/12/2026) : elagages, null move, LMR, delta (valeurs
#: retenues dans search.cpp). Reglage 2 (20/12/2026) : les constantes ajoutees
#: depuis. Reglage 3 (22/12/2026) : la LMR logarithmique, en centiemes de demi-coup
#: (rejetee en match). Reglage 4 (23/12/2026) : celles du reglage 1, faites avec
#: net2, et les marges de l'echange statique, jamais reglees (+20 Elo, retenues).
#: Reglage 5 (prepare le 26/12/2026) : les coups calmes en bloc (continuation, LMR
#: logarithmique, LMP), avec les marges d'elagage qui en dependent.
PARAMS = (
    Param("LMR_LOG_MIN_MOVE", 3, 1, 12, 1.0),
    Param("LMR_LOG_BASE", 39, -200, 300, 20.0),
    Param("LMR_LOG_DIVISOR", 241, 100, 600, 20.0),
    Param("LMR_LOG_PV", 90, 0, 300, 25.0),
    Param("LMR_LOG_KILLER", 121, 0, 300, 25.0),
    Param("LMR_LOG_HIST", 100, 0, 800, 25.0),
    Param("LMR_LOG_NOT_IMPROVING", 55, 0, 300, 20.0),
    Param("LMR_LOG_CUT", 86, 0, 400, 25.0),
    Param("LMP_DEPTH", 4, 0, 12, 1.0),
    Param("LMP_BASE", 4, 1, 30, 1.0),
    Param("LMP_FACTOR", 150, 0, 500, 25.0),
    Param("LMP_NOT_IMPROVING_PCT", 60, 10, 100, 8.0),
    Param("FUTILITY_BASE", 61, 0, 400, 15.0),
    Param("FUTILITY_MARGIN", 96, 10, 400, 15.0),
    Param("QUIET_SEE_MARGIN", 51, 0, 400, 10.0),
)
#: Options fixes des deux moteurs : table de la production, bloc a regler allume.
FIXED_OPTIONS = {"Hash": "256", "CONT_HIST_PLIES": "2", "LMR_LOG": "1"}


def schedule(k: int, total: int, r_end: float) -> tuple[list[float], list[float]]:
    """(c_k, a_k / c_k) par parametre a l'iteration k."""
    big_a = total / 10
    cs, steps = [], []
    for p in PARAMS:
        c_k = p.c_end * total**GAMMA / (k + 1) ** GAMMA
        a_k = r_end * p.c_end**2 * (big_a + total) ** ALPHA / (big_a + k + 1) ** ALPHA
        cs.append(c_k)
        steps.append(a_k / c_k)
    return cs, steps


def engine_values(theta: list[float], signs: list[int], cs: list[float], sign: int) -> dict[str, int]:
    values = {}
    for p, t, s, c in zip(PARAMS, theta, signs, cs):
        values[p.name] = min(max(round(t + sign * s * c), p.min), p.max)
    return values


def play_pair(plus: dict[str, int], minus: dict[str, int], opening: tuple[str, ...], eval_path: str, tc: TimeControl):
    """Deux parties theta+ contre theta-, couleurs inversees. Renvoie
    (victoires - defaites de theta+, defaites au temps)."""
    result = 0
    time_losses = 0
    for plus_white in (True, False):
        bots = []
        for values in (plus, minus):
            options = {"EvalFile": eval_path, **FIXED_OPTIONS, **{k: str(v) for k, v in values.items()}}
            bots.append(UciEngineBot(name="spsa", label="spsa", path=str(ENGINE_DEV_PATH), options=options))
        white, black = (bots[0], bots[1]) if plus_white else (bots[1], bots[0])
        try:
            game = _play_game(white, black, DEFAULT_MAX_PLIES, tc, opening)
        finally:
            for bot in bots:
                bot.close()
        time_losses += game.on_time
        if game.winner is not None:
            result += 1 if (game.winner == chess.WHITE) == plus_white else -1
    return result, time_losses


def last_theta(log_path: str) -> tuple[int, list[float]]:
    k, theta = 0, None
    with open(log_path, encoding="utf-8") as f:
        for line in f:
            m = re.match(r"THETA (\d+) (\{.*\})", line)
            if m:
                k = int(m.group(1))
                values = json.loads(m.group(2))
                theta = [values[p.name] for p in PARAMS]
    if theta is None:
        raise SystemExit(f"Aucune ligne THETA dans {log_path}")
    return k, theta


def format_theta(theta: list[float]) -> str:
    return json.dumps({p.name: round(t, 3) for p, t in zip(PARAMS, theta)})


def report(log_path: str) -> None:
    rows = []
    with open(log_path, encoding="utf-8") as f:
        for line in f:
            m = re.match(r"THETA (\d+) (\{.*\})", line)
            if m:
                rows.append((int(m.group(1)), json.loads(m.group(2))))
    if not rows:
        raise SystemExit("Aucune ligne THETA")
    picks = [rows[0]] + rows[len(rows) // 4 :: max(len(rows) // 4, 1)][:3] + [rows[-1]]
    print(f"{'parametre':26s}" + "".join(f"{k:>9d}" for k, _ in picks) + "   depart")
    for p in PARAMS:
        print(f"{p.name:26s}" + "".join(f"{v[p.name]:9.2f}" for _, v in picks) + f"{p.start:9g}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--eval", help="Reseau NNUE (EvalFile) des deux moteurs")
    parser.add_argument("--pairs", type=int, default=6000, help="Nombre total de paires N (defaut : %(default)s)")
    parser.add_argument("--tc", type=TimeControl.parse, default=TimeControl.parse("10+0.1"))
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--r-end", type=float, default=0.002, help="Pas final relatif (Fishtest : 0,002)")
    parser.add_argument("--report", type=int, default=20, help="Ligne THETA toutes les N paires")
    parser.add_argument("--resume", help="Journal d'un reglage interrompu : repart de sa derniere ligne THETA")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--report-log", help="Affiche l'evolution de theta dans ce journal et quitte")
    args = parser.parse_args()

    if args.report_log:
        report(args.report_log)
        return
    if not args.eval:
        parser.error("--eval est obligatoire")
    import os

    eval_path = os.path.abspath(args.eval)
    rng = random.Random(args.seed)
    start_k, theta = (0, [float(p.start) for p in PARAMS])
    if args.resume:
        start_k, theta = last_theta(args.resume)
    print(f"SPSA : {len(PARAMS)} parametres, {args.pairs} paires, {args.tc}, {args.workers} en parallele, "
          f"r_end {args.r_end}, depart k={start_k}", flush=True)
    print(f"THETA {start_k} {format_theta(theta)}", flush=True)

    total = args.pairs
    next_k = start_k
    done = start_k
    score = [0, 0, 0]  # paires gagnees / nulles / perdues par theta+
    time_losses = 0
    pending = {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:

        def submit() -> None:
            nonlocal next_k
            k = next_k
            next_k += 1
            cs, steps = schedule(k, total, args.r_end)
            signs = [rng.choice((-1, 1)) for _ in PARAMS]
            name, moves, _weight = OPENING_LINES[rng.randrange(len(OPENING_LINES))]
            plus = engine_values(theta, signs, cs, +1)
            minus = engine_values(theta, signs, cs, -1)
            future = pool.submit(play_pair, plus, minus, tuple(moves), eval_path, args.tc)
            pending[future] = (k, signs, cs, steps, name)

        while next_k < total and len(pending) < args.workers:
            submit()
        while pending:
            finished, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in finished:
                k, signs, cs, steps, name = pending.pop(future)
                try:
                    result, losses = future.result()
                except Exception as error:  # moteur plante : on saute la paire
                    print(f"Paire {k + 1}/{total} : erreur {error!r}", flush=True)
                    result, losses = 0, 0
                time_losses += losses
                score[0 if result > 0 else 1 if result == 0 else 2] += 1
                for i, p in enumerate(PARAMS):
                    theta[i] += steps[i] * result * signs[i]
                    theta[i] = min(max(theta[i], p.min), p.max)
                done += 1
                print(f"Paire {done}/{total} (k={k}) : {result:+d}, {name}"
                      f"{f', {losses} au temps' if losses else ''}", flush=True)
                if done % args.report == 0 or done == total:
                    print(f"THETA {done} {format_theta(theta)}", flush=True)
                    print(f"  bilan theta+ : {score[0]} gagnees / {score[1]} egales / {score[2]} perdues, "
                          f"{time_losses} defaites au temps", flush=True)
                if next_k < total:
                    submit()
    print("Termine.", flush=True)
    print(f"THETA {done} {format_theta(theta)}", flush=True)
    print("Valeurs arrondies : " + " ".join(f"{p.name}={round(t)}" for p, t in zip(PARAMS, theta)), flush=True)
    sys.exit(0)


if __name__ == "__main__":
    main()
