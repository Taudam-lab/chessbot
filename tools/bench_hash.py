"""Effet de la taille de la table de transposition (option UCI Hash) sur la recherche.

Pour chaque position et chaque taille, le moteur cherche pendant `--seconds`
secondes (`go infinite` puis `stop`) ; on garde le temps et les noeuds de chaque
profondeur terminee. Le temps compte le vidage de la table, fait au debut de
chaque recherche.

Bilan pour plusieurs temps de reflexion T : sur chaque position, on prend la
profondeur dont le temps moyen, toutes tailles confondues, est le plus proche de
T, et on compare a la reference le temps et les noeuds necessaires pour y arriver.
Choisir la profondeur sur la moyenne des tailles, et non sur la reference seule,
evite d'avantager l'une d'elles. Un rapport de temps de 0,80 se lit « 20 % plus
rapide ». Intervalle a 95 % par bootstrap sur les positions.

Usage (depuis la racine du projet) :
    python -m tools.bench_hash --eval lichess-bot-service/net2-512.bin --fens data/hash_fens.txt --workers 3
"""

from __future__ import annotations

import argparse
import math
import random
import statistics
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

from app.bots.uci_engine import DEFAULT_ENGINE_PATH

#: Au-dela de 10 s, trop de profondeurs ne sont pas finies par tous en 25 s.
BUDGETS = (0.5, 1, 2, 5, 10)
#: Bandes de nombre de pieces (pions et rois compris), bornes incluses.
BANDS = ((2, 11), (12, 19), (20, 27), (28, 32))
#: Profondeur ecartee si son temps moyen s'eloigne de T de plus de ce facteur.
MAX_GAP = 2.0
BOOTSTRAP = 2000

#: {profondeur: (ms, noeuds)}
Depths = dict[int, tuple[float, int]]


def search(engine: str, net: str, megabytes: int, fen: str, seconds: float) -> Depths:
    """Une recherche dans un moteur neuf ; profondeurs terminees avant l'arret."""
    process = subprocess.Popen(
        [engine], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1
    )
    assert process.stdin is not None and process.stdout is not None

    def send(command: str) -> None:
        process.stdin.write(command + "\n")
        process.stdin.flush()

    def read_until(prefix: str) -> list[list[str]]:
        lines = []
        for line in process.stdout:
            if line.startswith(prefix):
                return lines
            lines.append(line.split())
        raise RuntimeError(f"moteur arrete (attendu : {prefix}) sur {fen}")

    try:
        send(f"setoption name Hash value {megabytes}")
        send(f"setoption name EvalFile value {net}")
        # Premiere recherche courte : les pages de la table sont deja allouees
        # et touchees, comme en cours de partie.
        send("isready")
        if any("refuse" in words for words in read_until("readyok")):
            raise RuntimeError(f"reseau refuse : {net}")
        send(f"position fen {fen}")
        send("go depth 1")
        read_until("bestmove")
        send("go infinite")
        time.sleep(seconds)
        send("stop")
        depths: Depths = {}
        for words in read_until("bestmove"):
            if words[:2] != ["info", "depth"]:
                continue
            depths[int(words[2])] = (float(words[words.index("time") + 1]), int(words[words.index("nodes") + 1]))
        send("quit")
        process.wait(timeout=10)
        return depths
    finally:
        if process.poll() is None:
            process.kill()


def geometric_mean(values: list[float]) -> float:
    return math.exp(statistics.fmean(math.log(v) for v in values))


def depth_near(runs: dict[int, list[Depths]], budget_ms: float) -> int | None:
    """Profondeur atteinte par tous les essais, de temps moyen proche de `budget_ms`."""
    common = set.intersection(*(set(run) for tries in runs.values() for run in tries))
    best, best_gap = None, math.log(MAX_GAP)
    for depth in common:
        mean = geometric_mean([run[depth][0] for tries in runs.values() for run in tries])
        gap = abs(math.log(mean / budget_ms))
        if gap <= best_gap:
            best, best_gap = depth, gap
    return best


def summary(ratios: list[float]) -> str:
    """Moyenne geometrique et intervalle a 95 %, a partir des log-rapports."""
    rng = random.Random(1)
    means = sorted(statistics.fmean(rng.choices(ratios, k=len(ratios))) for _ in range(BOOTSTRAP))
    low, high = means[int(0.025 * BOOTSTRAP)], means[int(0.975 * BOOTSTRAP)]
    return f"x{math.exp(statistics.fmean(ratios)):.3f} [{math.exp(low):.3f} ; {math.exp(high):.3f}]"


def piece_count(fen: str) -> int:
    return sum(c.isalpha() for c in fen.split()[0])


def compare(label: str, runs_list: list[dict[int, list[Depths]]], budget: float, mb: int, reference: int) -> None:
    """Une ligne de bilan : `mb` contre `reference`, a la profondeur proche de `budget` s."""
    times, nodes = [], []
    for runs in runs_list:
        depth = depth_near(runs, budget * 1000)
        if depth is None:
            continue
        for column, out in ((0, times), (1, nodes)):
            out.append(
                statistics.fmean(math.log(run[depth][column]) for run in runs[mb])
                - statistics.fmean(math.log(run[depth][column]) for run in runs[reference])
            )
    if len(times) >= 5:
        print(
            f"{label} | T = {budget:>4g} s | {mb:>4d} / {reference} Mo | temps {summary(times)}"
            f" | noeuds {summary(nodes)} | {len(times)} positions"
        )


def report(results: dict[str, dict[int, list[Depths]]], sizes: list[int], tries: int) -> None:
    kept = {fen: runs for fen, runs in results.items() if all(len(runs[mb]) == tries for mb in sizes)}
    complete = list(kept.values())
    print(f"\n{len(complete)} positions completes, {tries} essai(s) chacune")
    for budget in BUDGETS:
        for mb in sizes[1:]:
            compare("toutes", complete, budget, mb, sizes[0])
    print("\nTailles voisines")
    for budget in BUDGETS:
        for smaller, mb in zip(sizes[1:], sizes[2:]):
            compare("toutes", complete, budget, mb, smaller)
    print("\nPar nombre de pieces")
    for low, high in BANDS:
        band = [runs for fen, runs in kept.items() if low <= piece_count(fen) <= high]
        for mb in sizes[1:]:
            compare(f"{low:>2d}-{high} pieces", band, 2, mb, sizes[0])
    print("\nn/s (moyenne geometrique, derniere profondeur terminee)")
    for mb in sizes:
        speeds = []
        for runs in complete:
            for run in runs[mb]:
                ms, count = run[max(run)]
                speeds.append(count / ms * 1000)
        print(f"  {mb:>4d} Mo : {geometric_mean(speeds):,.0f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare des tailles de table de transposition.")
    parser.add_argument("--engine", default=DEFAULT_ENGINE_PATH)
    parser.add_argument("--eval", required=True, help="reseau NNUE (.bin)")
    parser.add_argument("--fens", required=True, help="une position FEN par ligne")
    parser.add_argument("--sizes", type=int, nargs="+", default=[16, 64, 128, 256, 512], help="Mo ; la 1re est la reference")
    parser.add_argument("--seconds", type=float, default=25)
    parser.add_argument("--tries", type=int, default=2, help="essais par position et par taille")
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()

    with open(args.fens, encoding="utf-8") as f:
        fens = [line.strip() for line in f if line.strip()]
    # Essai a blanc : un moteur ou un reseau inutilisable doit tout arreter d'emblee.
    if not search(args.engine, args.eval, args.sizes[0], fens[0], 0.5):
        raise SystemExit(f"{args.engine} : aucune profondeur terminee")
    # Ordre melange : une derive de la machine ne doit pas viser une seule taille.
    jobs = [(fen, mb) for fen in fens for mb in args.sizes for _ in range(args.tries)]
    random.Random(1).shuffle(jobs)
    print(f"{len(fens)} positions, {args.sizes} Mo, {args.seconds:g} s x {args.tries}, {len(jobs)} recherches", flush=True)

    results: dict[str, dict[int, list[Depths]]] = {fen: {mb: [] for mb in args.sizes} for fen in fens}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(search, args.engine, args.eval, mb, fen, args.seconds): (fen, mb) for fen, mb in jobs}
        for done, future in enumerate(as_completed(futures), 1):
            fen, mb = futures[future]
            try:
                depths = future.result()
            except Exception as error:  # une position perdue ne doit pas couter tout le banc
                print(f"Essai {done}/{len(jobs)} : {mb} Mo, ECHEC {error}", flush=True)
                continue
            if not depths:
                print(f"Essai {done}/{len(jobs)} : {mb} Mo, aucune profondeur terminee sur {fen}", flush=True)
                continue
            results[fen][mb].append(depths)
            last = max(depths)
            # « Partie » : mot compte par tools/gcp_arena.sh pour suivre l'avancement.
            print(
                f"Partie {done}/{len(jobs)} : {mb} Mo, profondeur {last}, {depths[last][1]} noeuds,"
                f" {depths[last][0]:.0f} ms | {fen} | "
                + " ".join(f"{depth}:{ms:.0f}:{count}" for depth, (ms, count) in sorted(depths.items())),
                flush=True,
            )
    report(results, args.sizes, args.tries)


if __name__ == "__main__":
    main()
