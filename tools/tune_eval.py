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

Deux cibles, selon le fichier :
- `cp` (dump Lichess, `tools/prepare_eval_dataset.py`) : l'evaluation de
  Stockfish, passee par la meme sigmoide (echelle fixe de 400).
- `result` (parties du bot, `tools/selfplay.py`) : le resultat final de la
  partie, 1 / 0,5 / 0 du point de vue des Blancs. C'est le Texel tuning
  d'origine. L'echelle de la sigmoide est d'abord calee sur l'evaluation
  actuelle, puis figee : les valeurs reglees restent dans l'echelle actuelle.
  Entrainement et validation sont separes par partie, pas par position : les
  positions d'une meme partie partagent leur resultat, les melanger rendrait
  la validation trop optimiste.

Premier essai, sur la cible `cp` : -63 et -100 Elo en match malgre ~20 % de
loss en moins. Coller a Stockfish n'est pas mieux jouer : valider en match.

`--symmetric` impose des tables symetriques gauche-droite (colonne a = h,
b = g...) : deux fois moins de parametres de table, moins de bruit.

Usage (depuis la racine du projet, avec numpy et scipy installes) :
    python -m tools.tune_eval --data data/eval_1500k.jsonl --mode shared
    python -m tools.tune_eval --data data/selfplay.jsonl --mode shared --symmetric --lam 1e-7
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


def _projection(layout: _Layout, rename) -> tuple[sparse.csr_matrix, _Layout]:
    """Fusionne des parametres : M telle que X_fusionne = X @ M.

    `rename(nom)` donne le nom fusionne (ou le nom lui-meme). La valeur de
    depart d'un parametre fusionne est la moyenne des valeurs fusionnees. Dans
    l'autre sens, `M @ w_fusionne` redonne un parametre par colonne d'origine.
    """
    merged = _Layout()
    values: dict[str, list[float]] = {}
    rows: list[int] = []
    cols: list[int] = []
    for i, (name, value, kind) in enumerate(zip(layout.names, layout.initial, layout.kinds)):
        new_name = rename(name)
        if new_name not in merged.index:
            # Fusionner un parametre de milieu de partie avec son jumeau de
            # finale donne un parametre valable a toute phase.
            merged_kind = "both" if new_name != name and ("_MG[" in name or "_EG[" in name) else kind
            merged.add(new_name, value, merged_kind)
            values[new_name] = []
        values[new_name].append(value)
        rows.append(i)
        cols.append(merged.index[new_name])
    merged.initial = [float(np.mean(values[name])) for name in merged.names]
    projection = sparse.csr_matrix(
        (np.ones(len(rows)), (rows, cols)), shape=(len(layout), len(merged))
    )
    return projection, merged


def _shared_name(name: str) -> str:
    """Une colonne `PAWN_MG[t]` et sa jumelle `PAWN_EG[t]` portent des poids
    phase/24 et (24 - phase)/24 qui somment a 1 : les fusionner redonne le
    simple compte de pieces, exactement comme dans `evaluate()` actuel."""
    if _is_piece_table(name):
        return name.replace("_MG[", "[").replace("_EG[", "[")
    return name


_TABLE_SQUARE = re.compile(r"^((?:PAWN|KNIGHT|BISHOP|ROOK|QUEEN)(?:_MG|_EG)?|KING_MG|KING_EG)\[(\d+)\]$")


def _symmetric_name(name: str) -> str:
    """Case t et son miroir gauche-droite (`t ^ 7`) partagent un parametre."""
    match = _TABLE_SQUARE.match(name)
    if match is None:
        return name
    t = int(match.group(2))
    return f"{match.group(1)}[{min(t, t ^ 7)}]"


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


def _process_chunk(task: tuple[int, list[str]]):
    """Execute dans un worker : renvoie des `array` (compacts, sans numpy).

    La cible est `result` si la ligne en a un, sinon `cp`. Le numero de ligne
    sert a regrouper les positions par partie.
    """
    offset, lines = task
    cols = array("i")
    vals = array("f")
    lengths = array("i")
    targets = array("f")
    statics = array("f")
    line_numbers = array("i")
    for n, line in enumerate(lines, offset):
        record = json.loads(line)
        target = record.get("result", record.get("cp"))
        if target is None:  # mats du dump Lichess : pas de valeur en centipions
            continue
        board = chess.Board(record["fen"])
        static = ev.evaluate(board)
        if not _is_quiet(board, static):
            continue
        feats = _features(board)
        cols.extend(feats.keys())
        vals.extend(feats.values())
        lengths.append(len(feats))
        targets.append(target)
        statics.append(static if board.turn == chess.WHITE else -static)
        line_numbers.append(n)
    return cols, vals, lengths, targets, statics, line_numbers


def _read_chunks(path: str, limit: int | None):
    chunk: list[str] = []
    offset = 0
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f):
            if limit is not None and n >= limit:
                break
            chunk.append(line)
            if len(chunk) == _CHUNK:
                yield offset, chunk
                offset = n + 1
                chunk = []
    if chunk:
        yield offset, chunk


def _game_ids(path: str, limit: int | None) -> np.ndarray:
    """Numero de partie de chaque ligne d'un fichier `tools/selfplay.py`.

    Champ `game` s'il existe ; sinon, une partie commence quand le numero de
    demi-coup redescend (les parties sont ecrites d'un bloc, l'une apres
    l'autre). Deux parties tres courtes peuvent etre confondues : sans
    consequence, cela ne sert qu'a separer entrainement et validation.
    """
    ids = []
    game = -1
    previous_ply = None
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f):
            if limit is not None and n >= limit:
                break
            record = json.loads(line)
            if "game" in record:
                ids.append(record["game"])
                continue
            ply = record["ply"]
            if previous_ply is None or ply <= previous_ply:
                game += 1
            previous_ply = ply
            ids.append(game)
    return np.asarray(ids, dtype=np.int64)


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
    cols, vals, lengths, targets, statics, lines = (np.concatenate([p[k] for p in parts]) for k in range(6))
    indptr = np.zeros(len(lengths) + 1, dtype=np.int64)
    np.cumsum(lengths, out=indptr[1:])
    return indptr, cols, vals, targets, statics, lines


def _load_features(path: str, limit: int | None, workers: int, rebuild: bool):
    stem = os.path.splitext(os.path.basename(path))[0]
    cache = os.path.join(os.path.dirname(path) or ".", f"tune_cache_{stem}_{limit or 'all'}.npz")
    if os.path.exists(cache) and not rebuild:
        data = np.load(cache)
        if data["n_params"] == len(_LAYOUT) and "lines" in data:
            print(f"Caracteristiques lues depuis {cache}")
            return tuple(data[k] for k in ("indptr", "cols", "vals", "targets", "statics", "lines"))
        print("Cache perime (format ou jeu de parametres change), reextraction.")
    print(f"Extraction des caracteristiques de {path} ({workers} process)...")
    indptr, cols, vals, targets, statics, lines = _extract(path, limit, workers)
    np.savez(cache, indptr=indptr, cols=cols, vals=vals, targets=targets, statics=statics, lines=lines,
             n_params=len(_LAYOUT))
    print(f"Cache ecrit : {cache}")
    return indptr, cols, vals, targets, statics, lines


# ---------------------------------------------------------- optimisation


def _sigmoid(cp: np.ndarray, scale: float = _SCALE) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-cp * (_LN10 / scale)))


def _loss(X: sparse.csr_matrix, w: np.ndarray, p_target: np.ndarray, scale: float = _SCALE) -> float:
    return float(np.mean((_sigmoid(X @ w, scale) - p_target) ** 2))


def _fit_scale(predictions: np.ndarray, results: np.ndarray) -> float:
    """Echelle de sigmoide qui colle le mieux l'evaluation actuelle aux
    resultats (section doree : la loss est unimodale en l'echelle)."""

    def loss(scale: float) -> float:
        return float(np.mean((_sigmoid(predictions, scale) - results) ** 2))

    low, high = 50.0, 3000.0
    ratio = (math.sqrt(5) - 1) / 2
    for _ in range(60):
        a, b = high - ratio * (high - low), low + ratio * (high - low)
        if loss(a) < loss(b):
            high = b
        else:
            low = a
    return (low + high) / 2


def _fit(X, p_target, w0, lam, maxiter, scale=_SCALE):
    n = X.shape[0]
    XT = X.T.tocsr()

    def objective(w):
        p = _sigmoid(X @ w, scale)
        r = p - p_target
        loss = np.mean(r * r) + lam * np.sum((w - w0) ** 2)
        grad_pred = (2.0 / n) * r * p * (1.0 - p) * (_LN10 / scale)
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
    parser.add_argument("--symmetric", action="store_true", help="tables symetriques gauche-droite")
    parser.add_argument("--lam", type=float, default=1e-9, help="rappel vers les valeurs actuelles")
    parser.add_argument("--maxiter", type=int, default=500)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--val-share", type=float, default=0.1)
    parser.add_argument("--rebuild", action="store_true", help="ignore le cache de caracteristiques")
    parser.add_argument("--out", default=None,
                        help="prefixe des fichiers produits (defaut : data/tuned_<mode>[_wdl][_sym])")
    args = parser.parse_args()

    with open(args.data, encoding="utf-8") as f:
        on_results = "result" in json.loads(f.readline())

    indptr, cols, vals, targets, statics, lines = _load_features(args.data, args.limit, args.workers, args.rebuild)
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

    # `layout` / `w0` : parametres du mode (ce qu'on exporte), w0 = valeurs
    # actuelles exactes. `fit_layout` : apres fusion eventuelle des cases
    # symetriques, ce que l'optimiseur voit reellement.
    layout = _LAYOUT
    if args.mode == "shared":
        projection, layout = _projection(_LAYOUT, _shared_name)
        X = (X @ projection).tocsr()
        w0 = np.array(layout.initial)
    expand = None
    X_fit, fit_layout = X, layout
    if args.symmetric:
        expand, fit_layout = _projection(layout, _symmetric_name)
        X_fit = (X @ expand).tocsr()
    w0_fit = np.array(fit_layout.initial)

    rng = np.random.default_rng(0)
    if on_results:
        # Separation par partie : toutes les positions d'une partie du meme cote.
        games = _game_ids(args.data, args.limit)[lines]
        is_val = rng.random(int(games.max()) + 1)[games] < args.val_share
        p_target = targets.astype(np.float64)
        scale = _fit_scale(X[~is_val] @ w0, p_target[~is_val])
        print(f"Cible : resultats de {len(np.unique(games)):,d} parties. Echelle de sigmoide calee : {scale:.0f} cp")
    else:
        is_val = rng.random(len(targets)) < args.val_share
        scale = _SCALE
        p_target = _sigmoid(targets.astype(np.float64))
    p_train, p_val = p_target[~is_val], p_target[is_val]
    X_train, X_val = X[~is_val], X[is_val]

    print(f"Mode {args.mode}{' symetrique' if args.symmetric else ''} : {len(fit_layout)} parametres, "
          f"{X_train.shape[0]:,d} positions d'entrainement, {X_val.shape[0]:,d} de validation")
    before = (_loss(X_train, w0, p_train, scale), _loss(X_val, w0, p_val, scale))
    print(f"Loss initiale : entrainement {before[0]:.6f}, validation {before[1]:.6f}")

    started = time.monotonic()
    w_fit = _fit(X_fit[~is_val], p_train, w0_fit, args.lam, args.maxiter, scale)
    w = w_fit if expand is None else expand @ w_fit
    after = (_loss(X_train, w, p_train, scale), _loss(X_val, w, p_val, scale))
    print(f"Loss finale   : entrainement {after[0]:.6f}, validation {after[1]:.6f} "
          f"({time.monotonic() - started:.0f} s)")
    print(f"Gain sur la validation : {100 * (1 - after[1] / before[1]):.1f} %")

    if not on_results:
        clip = 1000
        cp_val = np.clip(targets[is_val], -clip, clip)
        mae0 = np.mean(np.abs(np.clip(X_val @ w0, -clip, clip) - cp_val))
        mae1 = np.mean(np.abs(np.clip(X_val @ w, -clip, clip) - cp_val))
        print(f"Ecart moyen a Stockfish (validation, borne a {clip} cp) : {mae0:.1f} -> {mae1:.1f} cp")

    _report_scalars(layout, w0, w)

    params, snippet = _export(layout, w, args.mode)
    params["loss"] = {"train_before": before[0], "val_before": before[1], "train_after": after[0], "val_after": after[1]}
    params["scale"] = scale
    suffix = ("_wdl" if on_results else "") + ("_sym" if args.symmetric else "")
    prefix = args.out or os.path.join("data", f"tuned_{args.mode}{suffix}")
    with open(prefix + ".json", "w", encoding="utf-8") as f:
        json.dump(params, f, indent=1)
    with open(prefix + ".py.txt", "w", encoding="utf-8") as f:
        f.write(snippet)
    print(f"\nMateriel : {params.get('PIECE_VALUES') or (params['PIECE_VALUES_MG'], params['PIECE_VALUES_EG'])}")
    print(f"Ecrit : {prefix}.json et {prefix}.py.txt")


if __name__ == "__main__":
    main()
