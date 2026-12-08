"""Extrait du dump Lichess evaluations des positions avec les meilleurs coups
de Stockfish et leur score (plusieurs variantes, "multipv").

`tools/prepare_eval_dataset.py` ne garde que le score de la premiere variante :
assez pour le Texel tuning, pas pour apprendre a classer les coups
(`tools/tune_moves.py`). Ici, on garde pour chaque position le premier coup et
le score de chaque variante, et seulement les positions qui en ont au moins
deux (sinon on ne sait pas de combien les autres coups sont moins bons).

Le dump est lu en streaming directement sur database.lichess.org, avec une
seule connexion (le serveur limite les requetes paralleles), et la lecture
s'arrete des qu'on a assez de positions : seul un prefixe du fichier de 22 Go
est telecharge.

`--skip` saute les premieres lignes du dump : `data/eval_1500k.jsonl` en est
le prefixe de 1,5 million de lignes, les sauter evite que les positions de
validation du classement aient servi a l'entrainement Texel.

Format de sortie (scores du point de vue des Blancs, comme le dump) :
    {"fen": ..., "depth": 40, "pvs": [{"move": "e2e4", "cp": 31, "mate": null}, ...]}

Usage :
    python -m tools.prepare_move_dataset --skip 1500000 --count 300000 --out data/moves_300k.jsonl
"""

from __future__ import annotations

import argparse
import io
import json
import os

import requests
import zstandard as zstd

URL = "https://database.lichess.org/lichess_db_eval.jsonl.zst"


def _richest_eval(evals: list) -> dict | None:
    """L'analyse qui a le plus de variantes, la plus profonde a egalite."""
    if not evals:
        return None
    return max(evals, key=lambda e: (len(e.get("pvs", [])), e.get("depth", 0)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skip", type=int, default=1_500_000, help="lignes du dump a sauter")
    parser.add_argument("--count", type=int, default=300_000, help="positions a garder")
    parser.add_argument("--min-pvs", type=int, default=2)
    parser.add_argument("--out", default="data/moves_300k.jsonl")
    args = parser.parse_args()

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    kept = 0
    with requests.get(URL, stream=True, timeout=60) as response:
        response.raise_for_status()
        reader = zstd.ZstdDecompressor().stream_reader(response.raw)
        lines = io.TextIOWrapper(reader, encoding="utf-8")
        with open(args.out, "w", encoding="utf-8") as out:
            for n, line in enumerate(lines):
                if n < args.skip:
                    if n and n % 500_000 == 0:
                        print(f"  {n:,d} lignes sautees", flush=True)
                    continue
                record = json.loads(line)
                best = _richest_eval(record.get("evals", []))
                if not best or len(best.get("pvs", [])) < args.min_pvs:
                    continue
                pvs = []
                for pv in best["pvs"]:
                    moves = pv.get("line", "").split()
                    if not moves:
                        break
                    pvs.append({"move": moves[0], "cp": pv.get("cp"), "mate": pv.get("mate")})
                if len(pvs) < args.min_pvs:
                    continue
                out.write(json.dumps({"fen": record["fen"], "depth": best.get("depth"), "pvs": pvs}) + "\n")
                kept += 1
                if kept % 20_000 == 0:
                    print(f"{kept:,d}/{args.count:,d} (ligne {n:,d})", flush=True)
                if kept >= args.count:
                    break
    print(f"Fini : {kept:,d} positions -> {args.out}", flush=True)


if __name__ == "__main__":
    main()
