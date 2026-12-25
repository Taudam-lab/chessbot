"""Range les neurones d'un reseau a couches (fichier de version 4) pour que le
moteur aille plus vite, sans changer aucun score.

`evaluate_layers` (engine/src/nnue.cpp) saute les groupes de 4 entrees toutes
nulles, et l'ordre des neurones est libre : on met donc ensemble ceux qui sont
nuls en meme temps. A refaire apres chaque entrainement avec `--layers`.

Les activations sont relevees sur les positions de `--data` (une par ligne, FEN
ou JSON avec un champ "fen"), un quart servant de controle. On part des neurones
tries par frequence d'activite, puis, pour chaque paire de groupes, on garde le
meilleur partage de leurs 8 neurones, jusqu'a ne plus rien gagner.

Usage (depuis la racine du projet) :
    python -m tools.sort_neurons data/nnue/net23l-512-s8.bin data/nnue/net23l-512-s8-tri.bin
"""

from __future__ import annotations

import argparse
import json
import random
from itertools import combinations

import numpy as np

from tools.train_nnue768 import INPUTS, L2, MAX_PIECES, PAD, QA
from tools.train_nnue768 import black_view, fen_features, load_quantized, quantized_eval

HEADER = 28  # octets avant les poids, en version 4
BITS = np.array([bin(i).count("1") for i in range(1 << 16)], dtype=np.uint8)
# Les 35 facons de partager 8 neurones en deux groupes de 4.
SPLITS = np.array([s + tuple(set(range(8)) - set(s)) for s in combinations(range(8), 4) if 0 in s])
PAIRINGS = np.array([[0, 1, 2, 3], [0, 2, 1, 3], [0, 3, 1, 2]])


def read_fens(path: str, count: int) -> list[str]:
    with open(path, encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip()]
    lines = random.Random(1).sample(lines, min(count, len(lines)))
    fens = [json.loads(line)["fen"] if line[0] == "{" else line for line in lines]
    # Le dump d'evaluations Lichess contient quelques positions a plus de 32 pieces.
    return [fen for fen in fens if len(fen_features(fen)[0]) <= MAX_PIECES]


def activity(net, fens: list[str]) -> np.ndarray:
    """Une ligne par position et par camp : quelles entrees de la premiere petite couche sont non nulles."""
    ft, bias = net[0].astype(np.int32), net[1].astype(np.int32)
    ft = np.vstack([ft, np.zeros_like(ft[:1])])  # ligne PAD
    half, rows = len(bias) // 2, []
    for start in range(0, len(fens), 500):
        lists = [fen_features(fen)[0] for fen in fens[start : start + 500]]
        pieces = np.array([features + [PAD] * (MAX_PIECES - len(features)) for features in lists])
        for view in (pieces, black_view(pieces)):
            acc = np.clip(ft[view].sum(1) + bias, 0, QA)
            rows.append(acc[:, :half] * acc[:, half:] >= 512)
    return np.concatenate(rows)


def pack(rows: np.ndarray) -> np.ndarray:
    """Un neurone par ligne, 16 positions par mot."""
    packed = np.packbits(rows[: len(rows) // 16 * 16], axis=0).T
    return np.ascontiguousarray(packed).view(np.uint16)


def costs(columns: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """Nombre de positions ou chaque groupe de neurones est actif."""
    return BITS[np.bitwise_or.reduce(columns[groups], axis=-2)].sum(-1, dtype=np.int64)


def regroup(columns: np.ndarray) -> np.ndarray:
    groups = np.argsort(-BITS[columns].sum(1, dtype=np.int64), kind="stable").reshape(-1, 4)
    current, gain = costs(columns, groups), 1
    while gain:
        gain = 0
        for a, b in combinations(range(len(groups)), 2):
            choices = np.concatenate([groups[a], groups[b]])[SPLITS].reshape(-1, 2, 4)
            totals = costs(columns, choices)
            best = totals.sum(1).argmin()
            if totals[best].sum() < current[a] + current[b]:
                gain += current[a] + current[b] - totals[best].sum()
                groups[[a, b]], current[[a, b]] = choices[best], totals[best]
    return groups


def largest_sums(w1: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """Par tranche, camp et groupe : plus grande somme de deux poids voisins de meme signe. Au-dela de 129, le
    moteur doit calculer le groupe a part."""
    w = np.stack([w1[:, :, groups], w1[:, :, groups + w1.shape[2] // 2]], axis=1)
    w = w.reshape(len(w1), 2, L2, len(groups), 2, 2)
    return np.maximum(np.maximum(w, 0).sum(-1), np.maximum(-w, 0).sum(-1)).max((2, 4))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source")
    parser.add_argument("target")
    parser.add_argument("--data", default="data/eval_sample.jsonl")
    parser.add_argument("--positions", type=int, default=16000)
    args = parser.parse_args()

    net = load_quantized(args.source)
    assert len(net) == 3, "seuls les reseaux a couches (version 4) sont concernes"
    hidden, w1 = len(net[1]), net[2][0]
    fens = read_fens(args.data, args.positions)
    rows = activity(net, fens)
    control = len(rows) // 4
    columns, held_out = pack(rows[control:]), pack(rows[:control])

    groups = regroup(columns)
    by_pairing = np.stack([largest_sums(w1, groups[:, p]) for p in PAIRINGS])  # [ordre, tranche, camp, groupe]
    best = ((by_pairing > 129).sum((1, 2)) * 1000 + by_pairing.max((1, 2))).argmin(0)
    groups = np.take_along_axis(groups, PAIRINGS[best], axis=1)

    before = np.arange(hidden // 2).reshape(-1, 4)
    for name, g in (("avant", before), ("apres", groups)):
        active = 2 * costs(held_out, g).sum() / (held_out.shape[1] * 16)
        wide = (largest_sums(w1, g) > 129).sum((1, 2)).tolist()
        print(f"{name} : {active:.1f} groupes actifs sur {hidden // 4} (controle), a part par tranche : {wide}")

    order = np.concatenate([groups.ravel(), groups.ravel() + hidden // 2])
    with open(args.source, "rb") as f:
        raw = f.read()
    ft_end = HEADER + 2 * (INPUTS + 1) * hidden
    ft = np.frombuffer(raw, "<i2", (INPUTS + 1) * hidden, HEADER).reshape(-1, hidden)
    w1_raw = np.frombuffer(raw, "i1", w1.size, ft_end).reshape(-1, hidden)
    with open(args.target, "wb") as f:
        f.write(raw[:HEADER] + ft[:, order].tobytes() + w1_raw[:, order].tobytes() + raw[ft_end + w1.size :])

    new = load_quantized(args.target)
    for fen in fens[:1000]:
        assert quantized_eval(net, fen) == quantized_eval(new, fen), fen
    print(f"{args.target} : memes scores sur {len(fens[:1000])} positions")


if __name__ == "__main__":
    main()
