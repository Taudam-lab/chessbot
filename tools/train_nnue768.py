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

Avec --layers, la sortie lineaire est remplacee par des petites couches
« Hx2 -> 16 -> 32 -> 1 », propres a chaque tranche de nombre de pieces (version 4
du fichier, voir engine/src/nnue.h).

Par defaut les entrees ne dependent pas de la case du roi. Avec --king-zones,
chaque zone du roi (KING_ZONES) a ses propres poids d'entree et le plateau est
retourne horizontalement quand le roi de la perspective est sur les colonnes
e-h : l'accumulateur sait alors ou est le roi que les pieces entourent.

Cible : (1 - lambda) * sigmoid(score / 400) + lambda * resultat, du point de
vue du camp au trait (score de la recherche du datagen et resultat final de la
partie) ; perte : ecart quadratique avec sigmoid(sortie du reseau).

Donnees : fichiers texte de datagen (« FEN | score | resultat », points de vue
des Blancs), bruts ou compresses en .zst. Chaque fichier est converti une fois
pour toutes en .pos a cote de lui (relu tant qu'il est plus recent que la source).

Melange : une partie donne environ 80 positions qui se ressemblent et ont le meme
resultat. Vues dans le meme groupe, elles sont apprises par coeur puis oubliees.
Chaque fichier est donc melange a la conversion et coupe en --slices tranches ;
a chaque epoque, les tranches sont tirees dans tous les fichiers, par groupes
aussi gros en memoire que --shuffle-files fichiers (le portable n'a que 8 Go).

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
import queue
import struct
import sys
import threading
import time
from array import array
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from multiprocessing import Pool

import numpy as np

INPUTS = 768
HIDDEN = 256
PAD = INPUTS  # entree « vide » des positions a moins de 32 pieces
MAX_PIECES = 32
QA, QB, SCALE = 255, 64, 400
WEIGHT_CLIP = 1.98  # garde l'accumulateur et v*v*w dans les entiers du moteur
# Petites couches (--layers) : memes tailles et echelles que engine/src/nnue.h.
L2, L3 = 16, 32
Q1, Q2 = 64, 512
UNIT = 127 * Q1  # valeur 1 d'une activation
PAIR_SCALE = 255 * 255 / 512 / 127  # le moteur calcule (a * b) >> 9, a l'echelle 127
SQUARE_SCALE = UNIT / 8192  # et (x * x) >> 13, a l'echelle UNIT
LAYER_CLIP = 7.9  # les sommes de 32 produits tiennent sur 32 bits
PHASES = 8  # tranches de 4 pieces pour detailler l'erreur de validation
# Fichiers convertis : une position fait 68 octets, donc une tranche se lit d'un bloc.
CACHE = ".pos"
ROW = np.dtype([("pieces", "<i2", (MAX_PIECES,)), ("score", "<i2"), ("stm", "u1"), ("result", "u1")])
READERS = 8  # lectures en parallele
KING = 5  # type de piece du roi : dans chaque vue, son propre roi est la piece 5
# Zone du roi selon sa case, vue par sa perspective et apres miroir (roi toujours
# sur les colonnes a-d). Ecrite dans le reseau : le moteur la lit, elle peut
# changer sans toucher au C++. Rangee 1 en premier.
KING_ZONES = [
    0, 0, 0, 1,  # roque (a-c, soit f-h par miroir) ; centre (d, e)
    2, 2, 2, 2,  # deuxieme rangee
] + [3] * 24  # roi avance
KING_ZONE_COUNT = max(KING_ZONES) + 1
# Table sur 64 cases ; les colonnes e-h ne servent pas, le miroir les evite.
KING_ZONE_TABLE = np.array([KING_ZONES[sq // 8 * 4 + min(sq % 8, 7 - sq % 8)] for sq in range(64)], dtype=np.uint8)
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
    for i, text in enumerate(placement.split("/")):
        features += _rank_features(7 - i, text)
    return features, 0 if side == "w" else 1


@lru_cache(maxsize=1 << 18)
def _rank_features(rank: int, text: str) -> tuple[int, ...]:
    """Entrees d'une rangee de FEN ; les memes rangees reviennent sans cesse."""
    features, file = [], 0
    for c in text:
        if c.isdigit():
            file += int(c)
        else:
            features.append(PIECE_INDEX[c] * 64 + rank * 8 + file)
            file += 1
    return tuple(features)


def _open_text(path: str):
    if path.endswith(".zst"):
        import zstandard

        return io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(open(path, "rb")), encoding="utf-8")
    return open(path, encoding="utf-8")


def _convert(path: str) -> str:
    """Convertit un fichier datagen (une fois) et renvoie le chemin du resultat."""
    cache = path + CACHE
    if os.path.exists(cache) and os.path.getmtime(cache) >= os.path.getmtime(path):
        return cache
    # Tableaux compacts plutot que listes Python : ~500 000 positions par
    # fichier, et plusieurs fichiers convertis en parallele sur 8 Go de memoire.
    pieces, stm, score, result = array("h"), array("B"), array("h"), array("B")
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
    write_shuffled(
        cache,
        {
            "pieces": np.frombuffer(pieces, dtype=np.int16).reshape(-1, MAX_PIECES),
            "stm": np.frombuffer(stm, dtype=np.uint8),
            "score": np.frombuffer(score, dtype=np.int16),
            "result": np.frombuffer(result, dtype=np.uint8),
        },
    )
    return cache


def file_order(n: int) -> np.ndarray:
    """Ordre des n positions d'un fichier converti. Fixe : `read_in_order` le defait."""
    return np.random.default_rng(0).permutation(n)


def write_shuffled(path: str, data) -> None:
    """Ecrit les positions (dictionnaire de colonnes ou tableau de ROW) dans `file_order`."""
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        # Par morceaux : plusieurs conversions tournent en meme temps.
        for part in np.array_split(file_order(len(data["stm"])), 16):
            rows = np.empty(len(part), ROW)
            for name in ROW.names:
                rows[name] = data[name][part]
            rows.tofile(f)
    os.replace(tmp, path)


def read_in_order(path: str) -> np.ndarray:
    """Un fichier converti en entier, ses parties a la suite comme dans la source."""
    shuffled = np.fromfile(path, ROW)
    rows = np.empty_like(shuffled)
    rows[file_order(len(rows))] = shuffled
    return rows


def convert_all(paths: list[str], workers: int) -> list[str]:
    todo = [p for p in paths if not (os.path.exists(p + CACHE) and os.path.getmtime(p + CACHE) >= os.path.getmtime(p))]
    if todo:
        print(f"conversion de {len(todo)} fichiers en {CACHE} ({workers} processus)...", flush=True)
        with Pool(workers) as pool:
            pool.map(_convert, todo)
    return [p + CACHE for p in paths]


def columns(rows: np.ndarray) -> dict[str, np.ndarray]:
    return {name: np.ascontiguousarray(rows[name]) for name in ROW.names}


def read_slices(files: list[tuple[str, int]], picks: np.ndarray, slices: int, pool: ThreadPoolExecutor) -> np.ndarray:
    """Charge des tranches a la suite ; la tranche t est la t % slices du fichier t // slices."""
    spans, total = [], 0
    for t in picks.tolist():
        path, n = files[t // slices]
        first, last = n * (t % slices) // slices, n * (t % slices + 1) // slices
        spans.append((path, first, total, last - first))
        total += last - first
    rows = np.empty(total, ROW)

    def read(span) -> None:
        path, first, at, count = span
        with open(path, "rb") as f:
            f.seek(first * ROW.itemsize)
            if f.readinto(rows[at : at + count].view(np.uint8)) != count * ROW.itemsize:
                raise OSError(f"{path} : lecture incomplete")

    list(pool.map(read, spans))
    return rows


def batches(files: list[tuple[str, int]], batch_size: int, group: int, slices: int, rng: np.random.Generator):
    """Parcourt toutes les positions une fois, par groupes de tranches de tous les fichiers.

    `files` : (fichier converti, nombre de positions). Un groupe tient autant de
    memoire que `group` fichiers entiers.
    """
    order = rng.permutation(len(files) * slices)
    with ThreadPoolExecutor(READERS) as pool:
        for start in range(0, len(order), group * slices):
            rows = read_slices(files, order[start : start + group * slices], slices, pool)
            perm = rng.permutation(len(rows))
            for b in range(0, len(perm) - batch_size + 1, batch_size):
                yield columns(rows.take(perm[b : b + batch_size]))
            del rows  # avant de charger le groupe suivant


def prefetch(iterator, size: int = 16):
    """Prepare les lots dans un thread, dans le meme ordre, pendant que le GPU calcule."""
    lots, end = queue.Queue(maxsize=size), object()

    def work():
        try:
            for item in iterator:
                lots.put(item)
            lots.put(end)
        except BaseException as error:  # a relever dans le thread principal
            lots.put(error)

    threading.Thread(target=work, daemon=True).start()
    while (item := lots.get()) is not end:
        if isinstance(item, BaseException):
            raise item
        yield item


# --- Reseau ------------------------------------------------------------------


def _torch_model(layered: bool = False):
    import torch
    from torch import nn

    class Net(nn.Module):
        def __init__(self, hidden: int = HIDDEN, buckets: int = 1, king_zones: bool = False):
            super().__init__()
            self.buckets = buckets
            self.king_zones = king_zones
            zones = KING_ZONE_COUNT if king_zones else 1
            self.pad = INPUTS * zones
            self.register_buffer("zone_table", torch.from_numpy(KING_ZONE_TABLE.astype(np.int64)), persistent=False)
            self.ft = nn.EmbeddingBag(self.pad + 1, hidden, mode="sum", padding_idx=self.pad)
            # ~20 pieces sommees : petite init, sinon l'accumulateur sature des le depart.
            nn.init.normal_(self.ft.weight, std=0.05)
            with torch.no_grad():
                # Toutes les zones partent des memes poids, comme les sorties.
                self.ft.weight[: self.pad] = self.ft.weight[:INPUTS].repeat(zones, 1)
                self.ft.weight[self.pad].zero_()
            self.ft_bias = nn.Parameter(torch.zeros(hidden))
            self.out = nn.Linear(2 * hidden, buckets)
            # Toutes les sorties partent des memes poids : elles ne different que
            # par ce que leur phase leur apprend.
            with torch.no_grad():
                self.out.weight.copy_(self.out.weight[:1].expand_as(self.out.weight).clone())
                self.out.bias.copy_(self.out.bias[:1].expand_as(self.out.bias).clone())

        def orient(self, idx):
            """Entrees d'une perspective, placees dans la zone de son roi."""
            if not self.king_zones:
                return idx
            king = ((idx % 64) * (idx // 64 == KING)).sum(1, keepdim=True)
            mirror = (king % 8 >= 4) * 7
            zone = self.zone_table[king ^ mirror]
            return torch.where(idx == PAD, self.pad, (idx ^ mirror) + zone * INPUTS)

        def forward(self, white_idx, black_idx, stm):
            w = self.ft(self.orient(white_idx)) + self.ft_bias
            b = self.ft(self.orient(black_idx)) + self.ft_bias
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

    class LayeredNet(nn.Module):
        """« Hx2 -> 16 -> 32 -> 1 » apres l'accumulateur (--layers)."""

        def __init__(self, hidden: int = HIDDEN, buckets: int = 1):
            super().__init__()
            self.buckets = buckets
            base = Net(hidden, 1)
            self.ft, self.ft_bias = base.ft, base.ft_bias
            self.pad, self.king_zones = base.pad, False
            self.l1 = nn.Linear(hidden, L2 * buckets)
            self.l2 = nn.Linear(2 * L2, L3 * buckets)
            self.l3 = nn.Linear(L3, buckets)
            # Comme Net : toutes les tranches partent des memes poids.
            with torch.no_grad():
                for layer in (self.l1, self.l2, self.l3):
                    size = layer.out_features // buckets
                    layer.weight.copy_(layer.weight[:size].repeat(buckets, 1).clone())
                    layer.bias.copy_(layer.bias[:size].repeat(buckets).clone())

        def forward(self, white_idx, black_idx, stm):
            w = (self.ft(white_idx) + self.ft_bias).clamp(0, 1)
            b = (self.ft(black_idx) + self.ft_bias).clamp(0, 1)
            half = w.shape[1] // 2
            w = w[:, :half] * w[:, half:]
            b = b[:, :half] * b[:, half:]
            black = stm.unsqueeze(1).bool()
            x = torch.cat([torch.where(black, b, w), torch.where(black, w, b)], dim=1) * PAIR_SCALE
            bucket = piece_bucket(white_idx, self.buckets)

            def pick(out):  # sorties de la tranche de chaque position
                out = out.view(len(out), self.buckets, -1)
                return out[torch.arange(len(out), device=out.device), bucket]

            x = pick(self.l1(x))
            x = torch.cat([x.clamp(0, 1), x.clamp(-1, 1).pow(2) * SQUARE_SCALE], dim=1)
            return pick(self.l3(pick(self.l2(x)).clamp(0, 1))).squeeze(1)

        def clip(self):
            with torch.no_grad():
                for weights in (self.ft.weight, self.ft_bias, self.l1.weight):
                    weights.clamp_(-WEIGHT_CLIP, WEIGHT_CLIP)
                for weights in (self.l2.weight, self.l3.weight):
                    weights.clamp_(-LAYER_CLIP, LAYER_CLIP)

    return LayeredNet if layered else Net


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

    # Envoi des donnees brutes (compactes) ; tous les calculs se font sur `device`.
    data = {k: torch.from_numpy(v).to(device) for k, v in batch.items()}
    pieces, stm = data["pieces"].long(), data["stm"].long()
    # Vue des Noirs, comme black_view.
    black = torch.where(pieces == PAD, PAD, ((pieces // 64 + 6) % 12 * 64 + pieces % 64) ^ 56)
    score = data["score"].double() * (1 - 2 * stm)  # point de vue du camp au trait
    result = data["result"].double() / 2
    result = torch.where(stm == 0, result, 1 - result)
    target = (1 - wdl) / (1 + torch.exp(-score / SCALE)) + wdl * result
    return pieces, black, stm, target.float()


def active_groups(model, tensors, count: int = 4096) -> float:
    """Part des groupes de 4 entrees de la petite couche que le moteur doit calculer."""
    import torch

    with torch.no_grad():
        acc = torch.round((model.ft(tensors[0][:count]) + model.ft_bias).clamp(0, 1) * QA).long()
        half = acc.shape[1] // 2
        groups = (acc[:, :half] * acc[:, half:] >> 9).view(len(acc), -1, 4)
        return float((groups.amax(2) > 0).float().mean())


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
    ft = model.ft.weight.detach().cpu().numpy()[: model.pad]
    buckets = model.buckets
    accumulator = (
        np.round(ft * QA).astype("<i2"),
        np.round(model.ft_bias.detach().cpu().numpy() * QA).astype("<i2"),
    )
    if hasattr(model, "l1"):
        arrays = accumulator
        for layer, scale, kind in ((model.l1, Q1, "<i1"), (model.l2, Q2, "<i2"), (model.l3, Q2, "<i2")):
            weight = layer.weight.detach().cpu().numpy().astype(np.float64)
            bias = layer.bias.detach().cpu().numpy().astype(np.float64)
            arrays += (np.round(weight * scale).astype(kind), np.round(bias * UNIT * (scale if layer is not model.l1 else 1)).astype("<i4"))
        with open(path, "wb") as f:
            f.write(b"TDNN" + struct.pack("<6I", 4, INPUTS, ft.shape[1], buckets, L2, L3))
            for a in arrays:
                f.write(a.tobytes())
        return
    arrays = accumulator + (
        np.round(model.out.weight.detach().cpu().numpy() * QB).astype("<i2"),
        np.round(model.out.bias.detach().cpu().numpy().astype(np.float64) * QA * QB).astype("<i4"),
    )
    with open(path, "wb") as f:
        # Version 1 (sans nombre de sorties) tant qu'il n'y en a qu'une : les
        # moteurs deja deployes savent la lire.
        if model.king_zones:
            header = (3, INPUTS, ft.shape[1], buckets, KING_ZONE_COUNT, 1)
        else:
            header = (1, INPUTS, ft.shape[1]) if buckets == 1 else (2, INPUTS, ft.shape[1], buckets)
        f.write(b"TDNN" + struct.pack(f"<{len(header)}I", *header))
        if model.king_zones:
            f.write(KING_ZONE_TABLE.tobytes())
        for a in arrays:
            f.write(a.tobytes())


def load_quantized(path: str):
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:4] != b"TDNN":
        raise ValueError("format de reseau inconnu")
    version, inputs, hidden = struct.unpack("<III", raw[4:16])
    offset, buckets = 16, 1
    zones, mirror, table = 1, 0, np.zeros(64, dtype=np.uint8)
    if version >= 2:
        buckets, offset = struct.unpack("<I", raw[16:20])[0], 20
    if version == 4:
        assert struct.unpack("<II", raw[20:28]) == (L2, L3), "tailles de couches inattendues"
        offset = 28
    if version == 3:
        zones, mirror = struct.unpack("<II", raw[20:28])
        table, offset = np.frombuffer(raw, "u1", 64, 28), 92
    ft = np.frombuffer(raw, "<i2", zones * inputs * hidden, offset).reshape(zones * inputs, hidden)
    offset += ft.nbytes
    ft_bias = np.frombuffer(raw, "<i2", hidden, offset)
    offset += ft_bias.nbytes
    if version == 4:
        layers = []
        for kind, shape in (
            ("<i1", (buckets, L2, hidden)),
            ("<i4", (buckets, L2)),
            ("<i2", (buckets, L3, 2 * L2)),
            ("<i4", (buckets, L3)),
            ("<i2", (buckets, L3)),
            ("<i4", (buckets,)),
        ):
            layers.append(np.frombuffer(raw, kind, math.prod(shape), offset).reshape(shape).astype(np.int64))
            offset += layers[-1].size * int(kind[-1])
        assert offset == len(raw), "taille de fichier inattendue"
        return ft.astype(np.int64), ft_bias.astype(np.int64), layers
    out_w = np.frombuffer(raw, "<i2", buckets * 2 * hidden, offset).reshape(buckets, 2 * hidden)
    offset += out_w.nbytes
    out_b = np.frombuffer(raw, "<i4", buckets, offset)
    weights = tuple(a.astype(np.int64) for a in (ft, ft_bias, out_w, out_b))
    return weights + ((mirror, table.astype(np.int64)),)


def orient_quantized(features: np.ndarray, king_view) -> np.ndarray:
    """Net.orient pour une seule position, selon la table du fichier."""
    mirror_on, table = king_view
    king = int(features[features // 64 == KING][0]) % 64
    mirror = 7 if mirror_on and king % 8 >= 4 else 0
    return (features ^ mirror) + table[king ^ mirror] * INPUTS


def quantized_eval(net, fen: str) -> int:
    """Meme calcul entier que nnue::evaluate (engine/src/nnue.cpp)."""
    if len(net) == 3:
        return _layered_quantized_eval(net, fen)
    ft, ft_bias, out_w, out_b, king_view = net
    features, stm = fen_features(fen)
    white = np.array(features)
    black = orient_quantized(black_view(white), king_view)
    white = orient_quantized(white, king_view)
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


def _layered_quantized_eval(net, fen: str) -> int:
    ft, ft_bias, layers = net
    features, stm = fen_features(fen)
    white = np.array(features)
    acc = [ft_bias + ft[view].sum(0) for view in (white, black_view(white))]
    assert all(np.abs(a).max() < 32768 for a in acc), "accumulateur hors int16"
    return _layers_eval(layers, np.clip(acc[stm], 0, QA), np.clip(acc[1 - stm], 0, QA), len(features))


def _layers_eval(layers, us: np.ndarray, them: np.ndarray, piece_count: int) -> int:
    """Petites couches (version 4), comme evaluate_layers dans engine/src/nnue.cpp."""
    w1, b1, w2, b2, w3, b3 = layers
    bucket = (piece_count - 1) * len(b3) // MAX_PIECES
    half = len(us) // 2
    x = np.concatenate([(us[:half] * us[half:]) >> 9, (them[:half] * them[half:]) >> 9])
    x = w1[bucket] @ x + b1[bucket]
    x = np.concatenate([np.clip(x, 0, UNIT), np.minimum(np.abs(x), UNIT) ** 2 >> 13])
    x = w2[bucket] @ x + b2[bucket]
    assert np.abs(x).max() < 2**31, "petite couche hors int32"
    x = np.clip(x, 0, UNIT * Q2) >> 9
    return _div_trunc(int(w3[bucket] @ x + b3[bucket]) * SCALE, UNIT * Q2)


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

    paths = sorted(p for pattern in args.data for p in glob.glob(pattern) if not p.endswith((CACHE, ".tmp", ".npz")))
    if not paths:
        sys.exit(f"aucun fichier de donnees pour {args.data}")
    caches = convert_all(paths, args.threads)
    sizes = [os.path.getsize(c) // ROW.itemsize for c in caches]
    total = sum(sizes)
    print(f"{len(caches)} fichiers, {total} positions", flush=True)

    # Validation : un fichier entier mis de cote (des parties jamais vues), ou
    # a defaut une tranche du fichier unique.
    if len(caches) >= 2:
        val = read_in_order(caches[-1])
        train_files = list(zip(caches, sizes))[:-1]
    else:
        rows = read_in_order(caches[0])
        cut = int(len(rows) * 0.95)
        val = rows[cut:]
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        split = args.out + ".train" + CACHE
        write_shuffled(split, rows[:cut])
        train_files = [(split, cut)]
    val = val[: args.val_positions]
    print(f"validation : {len(val)} positions", flush=True)
    print(f"melange : {args.slices} tranche(s) par fichier, groupes de {args.shuffle_files * args.slices}", flush=True)

    Net = _torch_model(args.layers)
    model = (Net(args.hidden, args.buckets) if args.layers else Net(args.hidden, args.buckets, args.king_zones)).to(args.device)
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
    if args.start_epoch:
        # Reprise apres interruption : optimiseur et taux de la fin de cette epoque.
        state = torch.load(args.resume[: -len(".pt")] + ".opt.pt", map_location=args.device)
        optimizer.load_state_dict(state["optimizer"])
        scheduler.load_state_dict(state["scheduler"])
        for _ in range(args.start_epoch):
            rng = np.random.default_rng(rng.integers(1 << 63))  # autre ordre que la premiere epoque
    val_t = to_tensors(columns(val), args.wdl, args.device)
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
    for epoch in range(args.start_epoch, args.epochs):
        start, seen, running = time.time(), 0, 0.0
        last_print = start
        for batch in prefetch(batches(train_files, args.batch_size, args.shuffle_files, args.slices, rng)):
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
            if time.time() - last_print > 600:  # point toutes les 10 min
                last_print = time.time()
                print(f"   {seen / 1e6:.0f} M positions, {seen / (last_print - start):.0f} positions/s", flush=True)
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
        if args.layers:
            print(f"   groupes de 4 entrees non nuls : {active_groups(model, val_t):.1%}", flush=True)
        print("   " + ", ".join(f"{name} {cp:+.0f}" for (name, _), cp in zip(SANITY_FENS, evals)), flush=True)
        torch.save(model.state_dict(), args.out + ".pt")
        export(model, args.out + ".bin")
        # Un reseau par epoque, pour mesurer les epoques intermediaires dans l'arene
        # et pouvoir reprendre (--resume) si la VM est interrompue.
        export(model, f"{args.out}-e{epoch + 1}.bin")
        torch.save(model.state_dict(), f"{args.out}-e{epoch + 1}.pt")
        torch.save(
            {"optimizer": optimizer.state_dict(), "scheduler": scheduler.state_dict()},
            f"{args.out}-e{epoch + 1}.opt.pt",
        )
        if epoch == 0 and args.stop_above and loss_all > args.stop_above:
            print(f"arret : validation {loss_all:.5f} au-dessus de {args.stop_above} apres l'epoque 1", flush=True)
            return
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
    parser.add_argument("--layers", action="store_true", help="petites couches 16 -> 32 -> 1 au lieu d'une sortie lineaire")
    parser.add_argument("--stop-above", type=float, help="arrete apres l'epoque 1 si la validation depasse ce seuil")
    parser.add_argument("--king-zones", action="store_true", help="poids d'entree par zone du roi, avec miroir")
    parser.add_argument("--shuffle-files", type=int, default=8, help="memoire d'un groupe, en nombre de fichiers")
    parser.add_argument(
        "--slices", type=int, default=64, help="tranches par fichier, tirees dans tous les fichiers (1 : fichiers entiers)"
    )
    parser.add_argument("--val-positions", type=int, default=200_000)
    parser.add_argument("--threads", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--device", default="cpu", help="cpu ou cuda (GPU)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--resume", help="poids .pt de depart")
    parser.add_argument(
        "--start-epoch", type=int, default=0, help="reprend apres cette epoque (--resume NOM-eN.pt, avec NOM-eN.opt.pt)"
    )
    parser.add_argument("--check", metavar="RESEAU", help="evalue les FEN de l'entree standard avec ce reseau .bin")
    args = parser.parse_args()
    if args.layers and args.king_zones:
        parser.error("--layers et --king-zones ne se combinent pas")
    if min(args.slices, args.shuffle_files) < 1:
        parser.error("--slices et --shuffle-files doivent valoir au moins 1")
    if args.start_epoch and not (args.resume or "").endswith(".pt"):
        parser.error("--start-epoch demande --resume NOM-eN.pt")
    if args.check:
        check(args.check)
    elif args.data:
        train(args)
    else:
        parser.error("--data ou --check requis")


if __name__ == "__main__":
    main()
