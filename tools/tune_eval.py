"""Texel tuning : regle les constantes de `app/bots/evaluation.py` sur les
evaluations Stockfish du dump Lichess.

Principe. `evaluate()` est lineaire en ses constantes : chaque terme (piece sur
une case, pion isole, paire de fous...) est compte, pondere par la phase de jeu
s'il n'existe qu'en milieu de partie ou qu'en finale, puis multiplie par sa
valeur. On ecrit donc chaque position comme un vecteur de comptes `x`, et
l'evaluation (point de vue des Blancs) devient `w . x`. Regler `w` revient a
une regression :

    min_w  moyenne( (sig(w . x) - sig(cp_stockfish))^2 ) + lambda * |w - w0|^2

avec `sig(cp) = 1 / (1 + 10^(-cp/400))`. Comparer des probabilites de gain
plutot que des centipions evite que les positions deja gagnees (+800) dominent
la loss. Le terme `lambda` retient vers les valeurs actuelles les parametres
que les donnees voient peu (une dame blanche en a8...).

Seules les positions calmes sont gardees : pas en echec, et la quiescence du
moteur ne change pas le score statique. Ailleurs, une evaluation statique ne
peut pas coller a Stockfish et ne ferait qu'ajouter du bruit.

Deux modes :
- `shared` : la structure actuelle (une seule table piece/case pour les pieces
  hors roi). Les valeurs produites se copient telles quelles dans
  `evaluation.py`.
- `tapered` : tables et valeurs materielles distinctes en milieu de partie et
  en finale pour toutes les pieces (la pratique standard). Plus de liberte,
  mais `evaluate()` doit etre adapte pour s'en servir.

Avant d'optimiser, l'outil verifie que `w0 . x` redonne exactement `evaluate()`
sur toutes les positions retenues : si la linearisation derive du code, on le
voit tout de suite.

Les caracteristiques sont mises en cache dans `data/` : un second lancement
(autre mode, autre lambda) ne repaie pas l'extraction.

Usage (depuis la racine du projet, avec numpy et scipy installes) :
    python -m tools.tune_eval --data data/eval_1500k.jsonl --mode shared
    python -m tools.tune_eval --data data/eval_1500k.jsonl --mode tapered --workers 8
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import time
from array import array
from multiprocessing import Pool, parent_process

import chess

from app.bots import evaluation as ev
from app.bots.minimax import INFINITY, _Search, _TimeUp

# Les workers d'extraction n'ont besoin que de python-chess : leur epargner
# numpy et scipy (plusieurs centaines de Mo chacun sous Windows) laisse la RAM
# au process principal, qui accumule les caracteristiques.
if parent_process() is None:
    import numpy as np
    from scipy import sparse
    from scipy.optimize import minimize

_NON_KING = ev._NON_KING
_NAMES = {
    chess.PAWN: "PAWN",
    chess.KNIGHT: "KNIGHT",
    chess.BISHOP: "BISHOP",
    chess.ROOK: "ROOK",
    chess.QUEEN: "QUEEN",
}
#: Echelle de la sigmoide : 400 cp d'avance = 10 contre 1, comme l'Elo.
_SCALE = 400.0
_LN10 = math.log(10.0)
_CHUNK = 20_000
#: Au-dela, la quiescence de filtrage abandonne et la position est ecartee.
#: Sans borne, les positions bourrees de captures possibles (plusieurs dames,
#: pieces en prise partout) font exploser l'arbre : un premier run a bloque
#: trois workers pendant 45 minutes sur ces positions-la.
_QUIET_NODE_LIMIT = 5_000
_PIECE_TABLE = re.compile(r"^(PAWN|KNIGHT|BISHOP|ROOK|QUEEN)(_MG|_EG)?\[")


def _is_piece_table(name: str) -> bool:
    """Colonne d'une table piece/case hors roi (`BISHOP_PAIR_MG` n'en est pas une)."""
    return _PIECE_TABLE.match(name) is not None


# --------------------------------------------------------------- parametres


class _Layout:
    """Liste ordonnee des parametres : nom, valeur actuelle, et genre.

    Genre `mg` : n'existe qu'en milieu de partie (pondere par phase/24) ;
    `eg` : qu'en finale (pondere par (24 - phase)/24) ; `both` : partout.
    """

    def __init__(self) -> None:
        self.names: list[str] = []
        self.initial: list[float] = []
        self.kinds: list[str] = []
        self.index: dict[str, int] = {}

    def add(self, name: str, value: float, kind: str) -> None:
        self.index[name] = len(self.names)
        self.names.append(name)
        self.initial.append(float(value))
        self.kinds.append(kind)

    def __len__(self) -> int:
        return len(self.names)


def _tapered_layout() -> _Layout:
    """Le jeu de parametres le plus fin. Le mode `shared` en derive par fusion
    des colonnes milieu de partie / finale des pieces hors roi.

    Les tables sont indexees comme dans `evaluation.py` : en lecture visuelle,
    indice 0 = a8. Valeur materielle et table sont fusionnees (elles sont
    redondantes pour la regression) puis resepareees a l'export.
    """
    layout = _Layout()
    for piece_type in _NON_KING:
        base = ev.PIECE_VALUES[piece_type]
        table = ev._PST_MG[piece_type]
        for phase_name in ("MG", "EG"):
            for t in range(64):
                layout.add(f"{_NAMES[piece_type]}_{phase_name}[{t}]", base + table[t], phase_name.lower())
    for t in range(64):
        layout.add(f"KING_MG[{t}]", ev._PST_KING_MG[t], "mg")
    for t in range(64):
        layout.add(f"KING_EG[{t}]", ev._PST_KING_EG[t], "eg")

    layout.add("BISHOP_PAIR_MG", ev.BISHOP_PAIR_MG, "mg")
    layout.add("BISHOP_PAIR_EG", ev.BISHOP_PAIR_EG, "eg")
    layout.add("SHIELD_PENALTY_MG", ev.SHIELD_PENALTY_MG, "mg")
    layout.add("SEMI_OPEN_FILE_PENALTY_MG", ev.SEMI_OPEN_FILE_PENALTY_MG, "mg")
    layout.add("OPEN_FILE_EXTRA_MG", ev.OPEN_FILE_EXTRA_MG, "mg")
    for r in range(8):
        layout.add(f"PASSED_PAWN_MG[{r}]", ev.PASSED_PAWN_MG[r], "mg")
    for r in range(8):
        layout.add(f"PASSED_PAWN_EG[{r}]", ev.PASSED_PAWN_EG[r], "eg")
    layout.add("PASSED_ENEMY_KING_DIST_EG", ev.PASSED_ENEMY_KING_DIST_EG, "eg")
    layout.add("PASSED_OWN_KING_DIST_EG", ev.PASSED_OWN_KING_DIST_EG, "eg")
    layout.add("DOUBLED_PAWN_MG", ev.DOUBLED_PAWN_MG, "mg")
    layout.add("DOUBLED_PAWN_EG", ev.DOUBLED_PAWN_EG, "eg")
    layout.add("ISOLATED_PAWN_MG", ev.ISOLATED_PAWN_MG, "mg")
    layout.add("ISOLATED_PAWN_EG", ev.ISOLATED_PAWN_EG, "eg")
    return layout


_LAYOUT = _tapered_layout()


def _shared_projection(layout: _Layout) -> tuple[sparse.csr_matrix, _Layout]:
    """Matrice M telle que X_shared = X_tapered @ M, et le layout `shared`.

    Une colonne `PAWN_MG[t]` et sa jumelle `PAWN_EG[t]` portent des poids
    phase/24 et (24 - phase)/24 qui somment a 1 : les fusionner redonne le
    simple compte de pieces, exactement comme dans `evaluate()` actuel.
    """
    shared = _Layout()
    rows: list[int] = []
    cols: list[int] = []
    for i, (name, value, kind) in enumerate(zip(layout.names, layout.initial, layout.kinds)):
        if _is_piece_table(name):
            merged = name.replace("_MG[", "[").replace("_EG[", "[")
            if merged not in shared.index:
                shared.add(merged, value, "both")
            target = shared.index[merged]
        else:
            shared.add(name, value, kind)
            target = shared.index[name]
        rows.append(i)
        cols.append(target)
    projection = sparse.csr_matrix(
        (np.ones(len(rows)), (rows, cols)), shape=(len(layout), len(shared))
    )
    return projection, shared


# ------------------------------------------------------------ extraction


def _features(board: chess.Board) -> dict[int, float]:
    """Comptes ponderes de chaque parametre, point de vue des Blancs.

    Reproduit terme a terme `evaluation.evaluate()` : toute modification de
    celle-ci doit etre repercutee ici (la verification de `main` le signale).
    """
    idx = _LAYOUT.index
    counts: dict[str, float] = {}

    def add(name: str, amount: float) -> None:
        counts[name] = counts.get(name, 0.0) + amount

    phase = 0
    bishops = [0, 0]
    for piece_type in _NON_KING:
        for color in (chess.WHITE, chess.BLACK):
            n = 0
            for square in chess.scan_forward(board.pieces_mask(piece_type, color)):
                t = square ^ 56 if color == chess.WHITE else square
                add(f"{_NAMES[piece_type]}[{t}]", 1.0 if color == chess.WHITE else -1.0)
                n += 1
            phase += ev._PHASE_WEIGHTS[piece_type] * n
            if piece_type == chess.BISHOP:
                bishops[color] = n
    phase = min(phase, ev._TOTAL_PHASE)
    mg_w = phase / ev._TOTAL_PHASE
    eg_w = 1.0 - mg_w

    kings = {color: board.king(color) for color in (chess.WHITE, chess.BLACK)}
    pawns = {color: board.pawns & board.occupied_co[color] for color in (chess.WHITE, chess.BLACK)}

    for color in (chess.WHITE, chess.BLACK):
        sign = 1.0 if color == chess.WHITE else -1.0
        king = kings[color]
        t = king ^ 56 if color == chess.WHITE else king
        add(f"KING_MG[{t}]", sign)
        add(f"KING_EG[{t}]", sign)

        own, enemy = pawns[color], pawns[not color]

        # Securite du roi (penalites : elles se soustraient).
        present = chess.popcount(own & ev._SHIELD[color][king])
        missing = max(0, ev._EXPECTED_SHIELD_PAWNS - present)
        add("SHIELD_PENALTY_MG", -sign * missing)
        for file_mask in ev._KING_FILES[king]:
            if not own & file_mask:
                add("SEMI_OPEN_FILE_PENALTY_MG", -sign)
                if not enemy & file_mask:
                    add("OPEN_FILE_EXTRA_MG", -sign)

        # Structure de pions.
        for file_index in range(8):
            on_file = own & chess.BB_FILES[file_index]
            if not on_file:
                continue
            count = chess.popcount(on_file)
            if count > 1:
                add("DOUBLED_PAWN_MG", -sign * (count - 1))
                add("DOUBLED_PAWN_EG", -sign * (count - 1))
            if not own & ev._ADJACENT_FILES[file_index]:
                add("ISOLATED_PAWN_MG", -sign * count)
                add("ISOLATED_PAWN_EG", -sign * count)

        step = 8 if color == chess.WHITE else -8
        for square in chess.scan_forward(own):
            if enemy & ev._PASSED_SPAN[color][square] or own & ev._FRONT_FILE[color][square]:
                continue
            rank_index = square >> 3
            relative_rank = rank_index if color == chess.WHITE else 7 - rank_index
            add(f"PASSED_PAWN_MG[{relative_rank}]", sign)
            add(f"PASSED_PAWN_EG[{relative_rank}]", sign)
            weight = ev._PASSED_KING_WEIGHT[relative_rank]
            if weight:
                block = square + step
                add("PASSED_ENEMY_KING_DIST_EG", sign * weight * chess.square_distance(kings[not color], block))
                add("PASSED_OWN_KING_DIST_EG", -sign * weight * chess.square_distance(king, block))

        if bishops[color] >= 2:
            add("BISHOP_PAIR_MG", sign)
            add("BISHOP_PAIR_EG", sign)

    # Projection sur le layout `tapered` : les pieces hors roi alimentent leurs
    # deux colonnes, chaque colonne recoit le poids de sa phase.
    out: dict[int, float] = {}
    for name, amount in counts.items():
        if not amount:
            continue
        piece, rest = name.split("[", 1) if "[" in name else (name, "")
        if piece in _NAMES.values():
            out[idx[f"{piece}_MG[{rest}"]] = amount * mg_w
            out[idx[f"{piece}_EG[{rest}"]] = amount * eg_w
        else:
            i = idx[name]
            weight = mg_w if _LAYOUT.kinds[i] == "mg" else eg_w
            if weight:
                out[i] = amount * weight
    return out


class _BoundedSearch(_Search):
    """Recherche limitee en noeuds plutot qu'en temps : le filtrage reste
    reproductible d'une machine a l'autre."""

    def _check_time(self) -> None:
        if self.nodes > _QUIET_NODE_LIMIT:
            raise _TimeUp


def _is_quiet(board: chess.Board, static: int) -> bool:
    if board.is_check():
        return False
    search = _BoundedSearch(board, deadline=math.inf, max_depth=0)
    try:
        return search._quiescence(-INFINITY, INFINITY, 0) == static
    except _TimeUp:
        return False


def _process_chunk(lines: list[str]):
    """Execute dans un worker : renvoie des `array` (compacts, sans numpy)."""
    cols = array("i")
    vals = array("f")
    lengths = array("i")
    targets = array("f")
    statics = array("f")
    for line in lines:
        record = json.loads(line)
        if record.get("cp") is None:  # mats : pas de valeur en centipions
            continue
        board = chess.Board(record["fen"])
        static = ev.evaluate(board)
        if not _is_quiet(board, static):
            continue
        feats = _features(board)
        cols.extend(feats.keys())
        vals.extend(feats.values())
        lengths.append(len(feats))
        targets.append(record["cp"])
        statics.append(static if board.turn == chess.WHITE else -static)
    return cols, vals, lengths, targets, statics


def _read_chunks(path: str, limit: int | None):
    chunk: list[str] = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f):
            if limit is not None and n >= limit:
                break
            chunk.append(line)
            if len(chunk) == _CHUNK:
                yield chunk
                chunk = []
    if chunk:
        yield chunk


def _extract(path: str, limit: int | None, workers: int):
    parts = []
    read = 0
    started = time.monotonic()
    kept = 0
    # L'ordre des paquets importe peu : `imap_unordered` evite qu'un paquet
    # lent fasse attendre les resultats deja prets. `maxtasksperchild` recycle
    # les workers, dont la memoire ne redescend jamais d'elle-meme.
    with Pool(workers, maxtasksperchild=10) as pool:
        for part in pool.imap_unordered(_process_chunk, _read_chunks(path, limit)):
            parts.append(tuple(np.frombuffer(a, dtype=np.int32 if a.typecode == "i" else np.float32) for a in part))
            read += _CHUNK
            kept += len(part[3])
            print(f"  {read:>9,d} lues, {kept:>9,d} gardees ({time.monotonic() - started:5.0f} s)", flush=True)
    cols, vals, lengths, targets, statics = (np.concatenate([p[k] for p in parts]) for k in range(5))
    indptr = np.zeros(len(lengths) + 1, dtype=np.int64)
    np.cumsum(lengths, out=indptr[1:])
    return indptr, cols, vals, targets, statics


def _load_features(path: str, limit: int | None, workers: int, rebuild: bool):
    stem = os.path.splitext(os.path.basename(path))[0]
    cache = os.path.join(os.path.dirname(path) or ".", f"tune_cache_{stem}_{limit or 'all'}.npz")
    if os.path.exists(cache) and not rebuild:
        data = np.load(cache)
        if data["n_params"] == len(_LAYOUT):
            print(f"Caracteristiques lues depuis {cache}")
            return data["indptr"], data["cols"], data["vals"], data["targets"], data["statics"]
        print("Cache perime (le jeu de parametres a change), reextraction.")
    print(f"Extraction des caracteristiques de {path} ({workers} process)...")
    indptr, cols, vals, targets, statics = _extract(path, limit, workers)
    np.savez(cache, indptr=indptr, cols=cols, vals=vals, targets=targets, statics=statics, n_params=len(_LAYOUT))
    print(f"Cache ecrit : {cache}")
    return indptr, cols, vals, targets, statics


# ---------------------------------------------------------- optimisation


def _sigmoid(cp: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-cp * (_LN10 / _SCALE)))


def _loss(X: sparse.csr_matrix, w: np.ndarray, p_target: np.ndarray) -> float:
    return float(np.mean((_sigmoid(X @ w) - p_target) ** 2))


def _fit(X, p_target, w0, lam, maxiter):
    n = X.shape[0]
    XT = X.T.tocsr()

    def objective(w):
        p = _sigmoid(X @ w)
        r = p - p_target
        loss = np.mean(r * r) + lam * np.sum((w - w0) ** 2)
        grad_pred = (2.0 / n) * r * p * (1.0 - p) * (_LN10 / _SCALE)
        grad = XT @ grad_pred + 2.0 * lam * (w - w0)
        return loss, grad

    iteration = [0]

    def callback(w):
        iteration[0] += 1
        if iteration[0] % 25 == 0:
            print(f"  iteration {iteration[0]:4d}  loss {objective(w)[0]:.6f}", flush=True)

    result = minimize(objective, w0.copy(), jac=True, method="L-BFGS-B", callback=callback,
                      options={"maxiter": maxiter, "ftol": 1e-15, "gtol": 1e-12})
    print(f"  {result.nit} iterations, {result.message}")
    return result.x


# ---------------------------------------------------------------- export


def _grid_text(values) -> str:
    rows = []
    for r in range(8):
        rows.append("    " + " ".join(f"{int(round(v)):4d}" for v in values[r * 8:(r + 1) * 8]))
    return "\n".join(rows)


def _export(layout: _Layout, w: np.ndarray, mode: str) -> tuple[dict, str]:
    """Separe valeur materielle et table, et met tout en forme.

    La valeur materielle est la moyenne de la table fusionnee sur les cases
    jouables (rangees 2 a 7 pour les pions) : la table garde alors un centre
    a zero, comme les tables ecrites a la main.
    """
    values = dict(zip(layout.names, w.tolist()))
    params: dict = {"mode": mode}
    lines = [f"# Constantes reglees par tools/tune_eval.py (mode {mode}).", ""]

    phases = ("",) if mode == "shared" else ("_MG", "_EG")
    for suffix in phases:
        material = {}
        for piece_type in _NON_KING:
            name = _NAMES[piece_type]
            table = np.array([values[f"{name}{suffix}[{t}]"] for t in range(64)])
            squares = range(8, 56) if piece_type == chess.PAWN else range(64)
            base = float(np.mean(table[list(squares)]))
            pst = table - base
            if piece_type == chess.PAWN:
                pst[:8] = 0
                pst[56:] = 0
            material[name] = int(round(base))
            params[f"PST_{name}{suffix}"] = [int(round(v)) for v in pst]
            lines += [f'_PST_{name}{suffix} = _grid("""', _grid_text(pst), '""")', ""]
        params[f"PIECE_VALUES{suffix}"] = material
        lines.insert(2, f"PIECE_VALUES{suffix} = {material}")

    for king in ("KING_MG", "KING_EG"):
        table = [values[f"{king}[{t}]"] for t in range(64)]
        params[f"PST_{king}"] = [int(round(v)) for v in table]
        lines += [f'_PST_{king} = _grid("""', _grid_text(table), '""")', ""]

    scalars = [n for n in layout.names if "[" not in n]
    for name in scalars:
        params[name] = int(round(values[name]))
        lines.append(f"{name} = {params[name]}")
    for name in ("PASSED_PAWN_MG", "PASSED_PAWN_EG"):
        row = [int(round(values[f"{name}[{r}]"])) for r in range(8)]
        row[0] = row[7] = 0  # rangees impossibles pour un pion
        params[name] = row
        lines.append(f"{name} = {tuple(row)}")
    return params, "\n".join(lines) + "\n"


def _report_scalars(layout: _Layout, w0: np.ndarray, w: np.ndarray) -> None:
    print("\nTermes hors tables (avant -> apres) :")
    for i, name in enumerate(layout.names):
        if _is_piece_table(name) or name.startswith("KING_"):
            continue
        if name.startswith("PASSED_PAWN_") and name[-2] in "07":
            continue
        print(f"  {name:28s} {w0[i]:7.1f} -> {w[i]:7.1f}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", default="data/eval_1500k.jsonl")
    parser.add_argument("--limit", type=int, default=None, help="nombre de lignes lues (defaut : tout)")
    parser.add_argument("--mode", choices=("shared", "tapered"), default="shared")
    parser.add_argument("--lam", type=float, default=1e-9, help="rappel vers les valeurs actuelles")
    parser.add_argument("--maxiter", type=int, default=500)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--val-share", type=float, default=0.1)
    parser.add_argument("--rebuild", action="store_true", help="ignore le cache de caracteristiques")
    parser.add_argument("--out", default=None, help="prefixe des fichiers produits (defaut : data/tuned_<mode>)")
    args = parser.parse_args()

    indptr, cols, vals, targets, statics = _load_features(args.data, args.limit, args.workers, args.rebuild)
    X = sparse.csr_matrix((vals.astype(np.float64), cols, indptr), shape=(len(targets), len(_LAYOUT)))
    w0 = np.array(_LAYOUT.initial)

    # La linearisation doit redonner evaluate() a l'arrondi pres (division
    # entiere dans le code, flottants ici).
    drift = (X @ w0) - statics
    worst = float(np.max(np.abs(drift)))
    print(f"\n{len(targets):,d} positions calmes. Ecart linearisation / evaluate() : max {worst:.3f} cp")
    if worst > 1.0 + 1e-6:
        bad = int(np.argmax(np.abs(drift)))
        raise SystemExit(f"La linearisation ne colle plus a evaluate() (position {bad}) : corriger _features().")

    layout = _LAYOUT
    if args.mode == "shared":
        projection, layout = _shared_projection(_LAYOUT)
        X = (X @ projection).tocsr()
        w0 = np.array(layout.initial)

    rng = np.random.default_rng(0)
    is_val = rng.random(len(targets)) < args.val_share
    X_train, X_val = X[~is_val], X[is_val]
    p_target = _sigmoid(targets.astype(np.float64))
    p_train, p_val = p_target[~is_val], p_target[is_val]

    print(f"Mode {args.mode} : {len(layout)} parametres, {X_train.shape[0]:,d} positions d'entrainement, "
          f"{X_val.shape[0]:,d} de validation")
    before = (_loss(X_train, w0, p_train), _loss(X_val, w0, p_val))
    print(f"Loss initiale : entrainement {before[0]:.6f}, validation {before[1]:.6f}")

    started = time.monotonic()
    w = _fit(X_train, p_train, w0, args.lam, args.maxiter)
    after = (_loss(X_train, w, p_train), _loss(X_val, w, p_val))
    print(f"Loss finale   : entrainement {after[0]:.6f}, validation {after[1]:.6f} "
          f"({time.monotonic() - started:.0f} s)")
    print(f"Gain sur la validation : {100 * (1 - after[1] / before[1]):.1f} %")

    clip = 1000
    cp_val = np.clip(targets[is_val], -clip, clip)
    mae0 = np.mean(np.abs(np.clip(X_val @ w0, -clip, clip) - cp_val))
    mae1 = np.mean(np.abs(np.clip(X_val @ w, -clip, clip) - cp_val))
    print(f"Ecart moyen a Stockfish (validation, borne a {clip} cp) : {mae0:.1f} -> {mae1:.1f} cp")

    _report_scalars(layout, w0, w)

    params, snippet = _export(layout, w, args.mode)
    params["loss"] = {"train_before": before[0], "val_before": before[1], "train_after": after[0], "val_after": after[1]}
    prefix = args.out or os.path.join("data", f"tuned_{args.mode}")
    with open(prefix + ".json", "w", encoding="utf-8") as f:
        json.dump(params, f, indent=1)
    with open(prefix + ".py.txt", "w", encoding="utf-8") as f:
        f.write(snippet)
    print(f"\nMateriel : {params.get('PIECE_VALUES') or (params['PIECE_VALUES_MG'], params['PIECE_VALUES_EG'])}")
    print(f"Ecrit : {prefix}.json et {prefix}.py.txt")


if __name__ == "__main__":
    main()
