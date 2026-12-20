"""Entraine le reseau NNUE du moteur C++ (engine/src/nnue.*) sur les parties
generees par engine/build/datagen, et l'exporte au format que lit le moteur.

Architecture « 768 -> Hx2 -> B », SCReLU, comme engine/src/nnue.h (H : --hidden,
B : --buckets) :
  - entrees : (couleur relative, type de piece, case), 768 par perspective ;
    pour les Noirs, couleurs echangees et plateau retourne verticalement ;
  - accumulateur de H neurones, poids partages entre les deux perspectives ;
  - [accumulateur du camp au trait, accumulateur de l'adversaire] -> SCReLU
    (clamp(x, 0, 1)^2) -> couche lineaire -> score brut ; score brut * 400 = cp ;
  - avec B > 1, une sortie par tranche de nombre de pieces (une phase de jeu
    chacune), l'accumulateur restant commun.

Contrairement au prototype HalfKP (tools/train_nnue.py), les entrees ne
dependent pas de la case du roi : chaque poids voit toutes les positions, ce
qui laisse le reseau apprendre la valeur du materiel avec peu de donnees.

Cible : (1 - lambda) * sigmoid(score / 400) + lambda * resultat, du point de
vue du camp au trait (score de la recherche du datagen et resultat final de la
partie) ; perte : ecart quadratique avec sigmoid(sortie du reseau).

Donnees : fichiers texte de datagen (« FEN | score | resultat », points de vue
des Blancs), bruts ou compresses en .zst. Chaque fichier est converti une fois
pour toutes en .npz a cote de lui (relu tant qu'il est plus recent que la source).
Le melange se fait par groupes de fichiers (--shuffle-files a la fois) pour
borner la memoire : le portable n'a que 8 Go.

Usage (depuis la racine du projet, dans un environnement avec torch) :
    python -m tools.train_nnue768 --data "data/datagen/*/*.zst" --epochs 10 --out data/nnue/net1
      -> data/nnue/net1.bin (pour le moteur : setoption name EvalFile value ...)
         data/nnue/net1.pt  (poids flottants, pour reprendre avec --resume)
    python -m tools.train_nnue768 --check data/nnue/net1.bin < fens.txt
      -> score de chaque FEN selon le reseau quantifie, calcule en numpy : doit
         etre identique a `engine/build/tool nnue-eval data/nnue/net1.bin`.
"""

from __future__ import annotations

import argparse
import glob
import io
import math
import os
import struct
import sys
import time
from array import array
from multiprocessing import Pool

import numpy as np

INPUTS = 768
HIDDEN = 256
PAD = INPUTS  # entree « vide » des positions a moins de 32 pieces
MAX_PIECES = 32
QA, QB, SCALE = 255, 64, 400
WEIGHT_CLIP = 1.98  # garde l'accumulateur et v*v*w dans les entiers du moteur
PHASES = 8  # tranches de 4 pieces pour detailler l'erreur de validation
PIECE_INDEX = {c: i for i, c in enumerate("PNBRQKpnbrqk")}  # couleur * 6 + type, comme le moteur

# Positions de controle : le reseau doit voir la dame d'avance.
SANITY_FENS = [
    ("position initiale", "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"),
    ("sans dame noire, trait aux Blancs", "rnb1kbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"),
    ("sans dame noire, trait aux Noirs", "rnb1kbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR b KQkq - 0 1"),
    ("sans dame blanche, trait aux Blancs", "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNB1KBNR w KQkq - 0 1"),
    ("sans cavalier noir", "r1bqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"),
]


# --- Donnees -----------------------------------------------------------------


def fen_features(fen: str) -> tuple[list[int], int]:
    """Entrees vues des Blancs (piece * 64 + case) et camp au trait (0 / 1)."""
    placement, side = fen.split(" ", 2)[:2]
    features = []
    rank, file = 7, 0
    for c in placement:
        if c == "/":
            rank -= 1
            file = 0
        elif c.isdigit():
            file += int(c)
        else:
            features.append(PIECE_INDEX[c] * 64 + rank * 8 + file)
            file += 1
    return features, 0 if side == "w" else 1


def _open_text(path: str):
    if path.endswith(".zst"):
        import zstandard

        return io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(open(path, "rb")), encoding="utf-8")
    return open(path, encoding="utf-8")


def _convert(path: str) -> str:
    """Convertit un fichier datagen en .npz (une fois) et renvoie son chemin."""
    cache = path + ".npz"
    if os.path.exists(cache) and os.path.getmtime(cache) >= os.path.getmtime(path):
        return cache
    # Tableaux compacts plutot que listes Python : ~500 000 positions par
    # fichier, et plusieurs fichiers convertis en parallele sur 8 Go de memoire.
    pieces, stm, score, result = array("H"), array("B"), array("h"), array("B")
    pad = [PAD] * MAX_PIECES
    with _open_text(path) as f:
        for line in f:
            parts = line.split(" | ")
            if len(parts) != 3:
                continue
            features, side = fen_features(parts[0])
            pieces.extend(features)
            pieces.extend(pad[: MAX_PIECES - len(features)])
            stm.append(side)
            score.append(max(-32000, min(32000, int(parts[1]))))
            result.append(int(round(float(parts[2]) * 2)))
    tmp = cache + ".tmp.npz"
    np.savez(
        tmp,
        pieces=np.frombuffer(pieces, dtype=np.uint16).reshape(-1, MAX_PIECES),
        stm=np.frombuffer(stm, dtype=np.uint8),
        score=np.frombuffer(score, dtype=np.int16),
        result=np.frombuffer(result, dtype=np.uint8),
    )
    os.replace(tmp, cache)
    return cache


def convert_all(paths: list[str], workers: int) -> list[str]:
    todo = [p for p in paths if not (os.path.exists(p + ".npz") and os.path.getmtime(p + ".npz") >= os.path.getmtime(p))]
    if todo:
        print(f"conversion de {len(todo)} fichiers en .npz ({workers} processus)...", flush=True)
        with Pool(workers) as pool:
            pool.map(_convert, todo)
    return [p + ".npz" for p in paths]


def load_npz(path: str) -> dict[str, np.ndarray]:
    with np.load(path) as data:
        return {k: data[k] for k in ("pieces", "stm", "score", "result")}


def concat(parts: list[dict[str, np.ndarray]]) -> dict[str, np.ndarray]:
    return {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}


def batches(caches: list[str], batch_size: int, group: int, rng: np.random.Generator):
    """Parcourt toutes les positions une fois, melangees par groupes de fichiers."""
    order = rng.permutation(len(caches))
    for start in range(0, len(order), group):
        data = concat([load_npz(caches[i]) for i in order[start : start + group]])
        perm = rng.permutation(len(data["stm"]))
        for b in range(0, len(perm) - batch_size + 1, batch_size):
            idx = perm[b : b + batch_size]
            yield {k: v[idx] for k, v in data.items()}


# --- Reseau ------------------------------------------------------------------


def _torch_model():
    import torch
    from torch import nn

    class Net(nn.Module):
        def __init__(self, hidden: int = HIDDEN, buckets: int = 1):
            super().__init__()
            self.buckets = buckets
            self.ft = nn.EmbeddingBag(INPUTS + 1, hidden, mode="sum", padding_idx=PAD)
            # ~20 pieces sommees : petite init, sinon l'accumulateur sature des le depart.
            nn.init.normal_(self.ft.weight, std=0.05)
            with torch.no_grad():
                self.ft.weight[PAD].zero_()
            self.ft_bias = nn.Parameter(torch.zeros(hidden))
            self.out = nn.Linear(2 * hidden, buckets)
            # Toutes les sorties partent des memes poids : elles ne different que
            # par ce que leur phase leur apprend.
            with torch.no_grad():
                self.out.weight.copy_(self.out.weight[:1].expand_as(self.out.weight).clone())
                self.out.bias.copy_(self.out.bias[:1].expand_as(self.out.bias).clone())

        def forward(self, white_idx, black_idx, stm):
            w = self.ft(white_idx) + self.ft_bias
            b = self.ft(black_idx) + self.ft_bias
            black = stm.unsqueeze(1).bool()
            us = torch.where(black, b, w)
            them = torch.where(black, w, b)
            x = torch.cat([us, them], dim=1).clamp(0, 1).pow(2)
            return self.out(x).gather(1, piece_bucket(white_idx, self.buckets).unsqueeze(1)).squeeze(1)

        def clip(self):
            with torch.no_grad():
                self.ft.weight.clamp_(-WEIGHT_CLIP, WEIGHT_CLIP)
                self.ft_bias.clamp_(-WEIGHT_CLIP, WEIGHT_CLIP)
                self.out.weight.clamp_(-WEIGHT_CLIP, WEIGHT_CLIP)

    return Net


def piece_bucket(pieces, buckets: int):
    """Tranche de nombre de pieces de chaque position, comme nnue::evaluate."""
    return ((pieces != PAD).sum(1) - 1) * buckets // MAX_PIECES


def black_view(pieces: np.ndarray) -> np.ndarray:
    """Entrees vues des Noirs a partir de celles vues des Blancs."""
    piece, sq = pieces // 64, pieces % 64
    flipped = ((piece + 6) % 12) * 64 + (sq ^ 56)
    return np.where(pieces == PAD, PAD, flipped)


def to_tensors(batch: dict[str, np.ndarray], wdl: float, device: str = "cpu"):
    import torch

    pieces = batch["pieces"].astype(np.int64)
    stm = batch["stm"].astype(np.int64)
    sign = 1 - 2 * stm  # +1 trait aux Blancs, -1 aux Noirs
    score = batch["score"].astype(np.float32) * sign
    result = batch["result"].astype(np.float32) / 2
    result = np.where(stm == 0, result, 1 - result)
    target = (1 - wdl) / (1 + np.exp(-score / SCALE)) + wdl * result
    arrays = (pieces, black_view(pieces), stm, target.astype(np.float32))
    return tuple(torch.from_numpy(a).to(device, non_blocking=True) for a in arrays)


def float_eval(model, fens: list[str]) -> list[float]:
    import torch

    feats = [fen_features(f) for f in fens]
    pieces = np.array([f + [PAD] * (MAX_PIECES - len(f)) for f, _ in feats], dtype=np.int64)
    stm = np.array([s for _, s in feats], dtype=np.int64)
    with torch.no_grad():
        device = next(model.parameters()).device
        out = model(*(torch.from_numpy(a).to(device) for a in (pieces, black_view(pieces), stm)))
    return (out * SCALE).cpu().tolist()


# --- Export et evaluation quantifiee -----------------------------------------


def export(model, path: str) -> None:
    ft = model.ft.weight.detach().cpu().numpy()[:INPUTS]
    buckets = model.out.weight.shape[0]
    arrays = (
        np.round(ft * QA).astype("<i2"),
        np.round(model.ft_bias.detach().cpu().numpy() * QA).astype("<i2"),
        np.round(model.out.weight.detach().cpu().numpy() * QB).astype("<i2"),
        np.round(model.out.bias.detach().cpu().numpy().astype(np.float64) * QA * QB).astype("<i4"),
    )
    with open(path, "wb") as f:
        # Version 1 (sans nombre de sorties) tant qu'il n'y en a qu'une : les
        # moteurs deja deployes savent la lire.
        header = (1, INPUTS, ft.shape[1]) if buckets == 1 else (2, INPUTS, ft.shape[1], buckets)
        f.write(b"TDNN" + struct.pack(f"<{len(header)}I", *header))
        for a in arrays:
            f.write(a.tobytes())


def load_quantized(path: str):
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:4] != b"TDNN":
        raise ValueError("format de reseau inconnu")
    version, inputs, hidden = struct.unpack("<III", raw[4:16])
    offset, buckets = 16, 1
    if version == 2:
        buckets, offset = struct.unpack("<I", raw[16:20])[0], 20
    ft = np.frombuffer(raw, "<i2", inputs * hidden, offset).reshape(inputs, hidden)
    offset += ft.nbytes
    ft_bias = np.frombuffer(raw, "<i2", hidden, offset)
    offset += ft_bias.nbytes
    out_w = np.frombuffer(raw, "<i2", buckets * 2 * hidden, offset).reshape(buckets, 2 * hidden)
    offset += out_w.nbytes
    out_b = np.frombuffer(raw, "<i4", buckets, offset)
    return ft.astype(np.int64), ft_bias.astype(np.int64), out_w.astype(np.int64), out_b.astype(np.int64)


def quantized_eval(net, fen: str) -> int:
    """Meme calcul entier que nnue::evaluate (engine/src/nnue.cpp)."""
    ft, ft_bias, out_w, out_b = net
    features, stm = fen_features(fen)
    white = np.array(features)
    black = black_view(white)
    # Accumulateurs en int16 dans le moteur : le bridage des poids garantit
    # qu'ils n'y debordent pas, on le verifie quand meme.
    acc = [ft_bias + ft[white].sum(0), ft_bias + ft[black].sum(0)]
    assert all(np.abs(a).max() < 32768 for a in acc), "accumulateur hors int16"
    hidden = len(ft_bias)
    bucket = (len(features) - 1) * len(out_b) // MAX_PIECES
    us, them = np.clip(acc[stm], 0, QA), np.clip(acc[1 - stm], 0, QA)
    total = int((us * us * out_w[bucket, :hidden]).sum() + (them * them * out_w[bucket, hidden:]).sum())
    total = _div_trunc(total, QA) + int(out_b[bucket])
    return _div_trunc(total * SCALE, QA * QB)


def _div_trunc(a: int, b: int) -> int:
    """Division entiere tronquee vers zero, comme en C++ (// arrondit vers -inf)."""
    q = abs(a) // b
    return q if a >= 0 else -q


# --- Entrainement ------------------------------------------------------------


def train(args) -> None:
    import torch

    torch.set_num_threads(args.threads)
    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)

    paths = sorted(p for pattern in args.data for p in glob.glob(pattern) if not p.endswith(".npz"))
    if not paths:
        sys.exit(f"aucun fichier de donnees pour {args.data}")
    caches = convert_all(paths, args.threads)
    sizes = []
    for c in caches:
        with np.load(c) as data:
            sizes.append(len(data["stm"]))
    total = sum(sizes)
    print(f"{len(caches)} fichiers, {total} positions", flush=True)

    # Validation : un fichier entier mis de cote (des parties jamais vues), ou
    # a defaut une tranche du fichier unique.
    if len(caches) >= 2:
        val = load_npz(caches[-1])
        train_caches = caches[:-1]
    else:
        data = load_npz(caches[0])
        cut = int(len(data["stm"]) * 0.95)
        val = {k: v[cut:] for k, v in data.items()}
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        split = args.out + ".train.npz"
        np.savez(split, **{k: v[:cut] for k, v in data.items()})
        train_caches = [split]
    val_n = min(len(val["stm"]), args.val_positions)
    val = {k: v[:val_n] for k, v in val.items()}
    print(f"validation : {val_n} positions", flush=True)

    Net = _torch_model()
    model = Net(args.hidden, args.buckets).to(args.device)
    if args.resume:
        model.load_state_dict(torch.load(args.resume, map_location=args.device))
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.0)
    train_positions = sum(sizes) - (sizes[-1] if len(caches) >= 2 else 0)
    steps_per_epoch = max(1, train_positions // args.batch_size)
    total_steps = steps_per_epoch * args.epochs
    # Decroissance cosinus jusqu'a 1 % du taux de depart.
    scheduler = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda step: 0.01 + 0.99 * 0.5 * (1 + math.cos(math.pi * min(step, total_steps) / total_steps))
    )
    val_t = to_tensors(val, args.wdl, args.device)
    val_phase = piece_bucket(val_t[0], PHASES)

    def val_loss() -> tuple[float, str]:
        """Erreur de validation, globale et par tranche de nombre de pieces."""
        model.eval()
        with torch.no_grad():
            errors = (torch.sigmoid(model(*val_t[:3])) - val_t[3]) ** 2
        model.train()
        phases = []
        for p in range(PHASES):
            part = errors[val_phase == p]
            if len(part):
                phases.append(f"{p * 4 + 1}-{p * 4 + 4} : {float(part.mean()):.5f} ({len(part) / len(errors):.0%})")
        return float(errors.mean()), ", ".join(phases)

    print(f"avant entrainement : validation {val_loss()[0]:.5f}", flush=True)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    for epoch in range(args.epochs):
        start, seen, running = time.time(), 0, 0.0
        for batch in batches(train_caches, args.batch_size, args.shuffle_files, rng):
            white, black, stm, target = to_tensors(batch, args.wdl, args.device)
            pred = torch.sigmoid(model(white, black, stm))
            loss = ((pred - target) ** 2).mean()
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
            scheduler.step()
            model.clip()
            seen += len(target)
            running += loss.item() * len(target)
        elapsed = time.time() - start
        evals = float_eval(model, [f for _, f in SANITY_FENS])
        loss_all, loss_phases = val_loss()
        print(
            f"epoque {epoch + 1}/{args.epochs} : entrainement {running / max(seen, 1):.5f}, "
            f"validation {loss_all:.5f}, {seen / elapsed:.0f} positions/s, "
            f"lr {scheduler.get_last_lr()[0]:.2e}",
            flush=True,
        )
        print("   validation par nombre de pieces  " + loss_phases, flush=True)
        print("   " + ", ".join(f"{name} {cp:+.0f}" for (name, _), cp in zip(SANITY_FENS, evals)), flush=True)
        torch.save(model.state_dict(), args.out + ".pt")
        export(model, args.out + ".bin")
        # Un reseau par epoque, pour mesurer les epoques intermediaires dans l'arene
        # et pouvoir reprendre (--resume) si la VM est interrompue.
        export(model, f"{args.out}-e{epoch + 1}.bin")
        torch.save(model.state_dict(), f"{args.out}-e{epoch + 1}.pt")
    print(f"reseau ecrit : {args.out}.bin", flush=True)


def check(path: str) -> None:
    net = load_quantized(path)
    for line in sys.stdin:
        fen = line.strip()
        if fen:
            print(quantized_eval(net, fen))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", nargs="+", help="fichiers datagen (motifs glob acceptes)")
    parser.add_argument("--out", default="data/nnue/net", help="prefixe des fichiers ecrits (.bin, .pt)")
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=16384)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--wdl", type=float, default=0.3, help="poids du resultat de la partie dans la cible")
    parser.add_argument("--hidden", type=int, default=HIDDEN, help="doit valoir nnue::HIDDEN pour le moteur")
    parser.add_argument("--buckets", type=int, default=1, help="sorties du reseau, une par tranche de nombre de pieces")
    parser.add_argument("--shuffle-files", type=int, default=8, help="fichiers melanges ensemble")
    parser.add_argument("--val-positions", type=int, default=200_000)
    parser.add_argument("--threads", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--device", default="cpu", help="cpu ou cuda (GPU)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--resume", help="poids .pt de depart")
    parser.add_argument("--check", metavar="RESEAU", help="evalue les FEN de l'entree standard avec ce reseau .bin")
    args = parser.parse_args()
    if args.check:
        check(args.check)
    elif args.data:
        train(args)
    else:
        parser.error("--data ou --check requis")


if __name__ == "__main__":
    main()
