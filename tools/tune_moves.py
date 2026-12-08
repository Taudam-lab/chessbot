"""Reglage hybride Texel + classement des coups (facon Bonanza / MMTO).

Le Texel tuning (`tools/tune_eval.py`) colle l'evaluation au score de
Stockfish, position par position. Premier essai : 20 % de loss en moins, mais
-63 Elo en match. Ce qui compte pour jouer, c'est l'ordre entre les coups :
une erreur qui touche tous les coups d'une position de la meme facon ne change
pas le coup choisi. La methode Bonanza (Hoki, 2006) regle donc l'evaluation
pour que le meilleur coup obtienne un meilleur score que les autres.

Donnees : `tools/prepare_move_dataset.py` (meilleurs coups de Stockfish et
score de chaque variante). On ne garde que les positions ou le meilleur coup
est net : au moins `--gap` centipions d'avance sur le deuxieme. Tous les
autres coups legaux sont alors moins bons d'au moins `--gap`.

Pour chaque coup legal, on joue le coup puis la quiescence du moteur (memes
captures, meme ordre, meme delta pruning), et on garde la feuille de sa
variante principale : la valeur du coup pour le camp au trait est
l'evaluation de cette feuille, lineaire en les constantes. Pour un coup `a`
et le meilleur coup `b`, `d = w . D` avec `D = signe * (x_feuille(a) -
x_feuille(b))` est l'ecart de score `v(a) - v(b)`, qu'on veut negatif :

    loss = Texel(w) + mu * moyenne_paires( s(d / k) ) + lambda * |w - w0|^2

avec `s` la sigmoide logistique : une paire bien classee avec de la marge ne
coute presque rien, une paire inversee coute pres de 1. Le terme Texel fixe
l'echelle (sans lui, les seules differences entre coups laisseraient
multiplier tous les poids par une constante) ; `mu = 0` redonne le Texel seul.

Simplification : les feuilles sont calculees une fois, avec les constantes
actuelles. Bonanza refait periodiquement les recherches avec les nouvelles.

Mesure ajoutee : le taux de coups trouves, c'est-a-dire la part des positions
ou le coup le mieux note (1 coup + quiescence) est celui de Stockfish. Plus
proche de la force de jeu que l'ecart en centipions.

Usage (depuis la racine du projet) :
    # mesurer les evaluations existantes
    python -m tools.tune_moves --report data/current_params.json data/tuned_shared.json
    # regler
    python -m tools.tune_moves --mu 0 0.1 0.3 1   # -> data/tuned_moves_mu<mu>.json
"""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from array import array
from multiprocessing import Pool, parent_process

import chess

from app.bots import evaluation as ev
from app.bots.minimax import _DELTA_MARGIN, _MVV_LVA, MAX_PLY
from tools import tune_eval as te

if parent_process() is None:
    import numpy as np
    from scipy import sparse
    from scipy.optimize import minimize

_CHUNK = 2_000
#: Positions dont la quiescence d'un coup depasse ce budget : ecartees.
_NODE_LIMIT = 5_000
#: Au-dela, la partie est jouee : le classement fin des coups importe peu.
_CP_LIMIT = 1_000


class _TooBig(Exception):
    pass


def _capture_score(board: chess.Board, move: chess.Move) -> int:
    victim = chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square)
    attacker = board.piece_type_at(move.from_square)
    return 10 * _MVV_LVA.get(victim, 0) - _MVV_LVA.get(attacker, 0)


def _qsearch(board: chess.Board, alpha: int, beta: int, ply: int, nodes: list[int]):
    """`_Search._quiescence` du moteur, qui renvoie en plus sa variante."""
    nodes[0] += 1
    if nodes[0] > _NODE_LIMIT:
        raise _TooBig
    stand_pat = ev.evaluate(board)
    if stand_pat >= beta:
        return stand_pat, []
    if stand_pat > alpha:
        alpha = stand_pat
    if ply >= MAX_PLY:
        return stand_pat, []
    captures = list(board.generate_legal_captures())
    captures.sort(key=lambda m: _capture_score(board, m), reverse=True)
    best, best_pv = stand_pat, []
    for move in captures:
        victim = chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square)
        gain = ev.PIECE_VALUES.get(victim, 0)
        if move.promotion:
            gain += ev.PIECE_VALUES[move.promotion] - ev.PIECE_VALUES[chess.PAWN]
        if stand_pat + gain + _DELTA_MARGIN < alpha:
            continue
        board.push(move)
        try:
            score, pv = _qsearch(board, -beta, -alpha, ply + 1, nodes)
        finally:
            board.pop()
        score = -score
        if score > best:
            best, best_pv = score, [move, *pv]
        if best > alpha:
            alpha = best
        if alpha >= beta:
            break
    return best, best_pv


def _mover_value(pv: dict, sign: int) -> float | None:
    """Score d'une variante pour le camp au trait ; les mats en +-inf."""
    if pv.get("mate") is not None:
        return math.inf if sign * pv["mate"] > 0 else -math.inf
    if pv.get("cp") is None:
        return None
    return sign * pv["cp"]


def _position_rows(record: dict, gap: int):
    """Lignes `D` de la position (une par coup autre que le meilleur), ou None.

    Renvoie aussi, pour chaque ligne, l'ecart `v(a) - v(b)` donne par la
    quiescence : `main` verifie que `w0 . D` le redonne.
    """
    board = chess.Board(record["fen"])
    sign = 1 if board.turn == chess.WHITE else -1
    pvs = record["pvs"]
    v_best = _mover_value(pvs[0], sign)
    v_second = _mover_value(pvs[1], sign)
    if v_best is None or v_second is None or math.isinf(v_best) or abs(v_best) > _CP_LIMIT:
        return None
    if v_best - v_second < gap:
        return None
    try:
        # `parse_uci` accepte aussi le roque note "roi prend tour" (e1h1) du dump.
        best_move = board.parse_uci(pvs[0]["move"])
    except ValueError:
        return None

    leaves: dict[chess.Move, tuple[dict[int, float], int]] = {}
    nodes = [0]
    for move in board.legal_moves:
        board.push(move)
        try:
            if board.is_checkmate():
                return None  # le moteur le voit, rien a apprendre ici
            nodes[0] = 0
            score, pv = _qsearch(board, -te.INFINITY, te.INFINITY, 0, nodes)
            for m in pv:
                board.push(m)
            feats = te._features(board)
            for _ in pv:
                board.pop()
        except _TooBig:
            return None
        finally:
            board.pop()
        leaves[move] = (feats, -score)

    best_feats, best_value = leaves.pop(best_move)
    rows = []
    for feats, value in leaves.values():
        diff = dict((k, -v * sign) for k, v in best_feats.items())
        for k, v in feats.items():
            diff[k] = diff.get(k, 0.0) + v * sign
        rows.append(({k: v for k, v in diff.items() if v}, value - best_value))
    return rows


def _process_chunk(task):
    gap, lines = task
    cols, vals, lengths, deltas, owners = array("i"), array("f"), array("i"), array("f"), array("i")
    n_positions = 0
    for line in lines:
        rows = _position_rows(json.loads(line), gap)
        if not rows:
            continue
        for diff, delta in rows:
            cols.extend(diff.keys())
            vals.extend(diff.values())
            lengths.append(len(diff))
            deltas.append(delta)
            owners.append(n_positions)
        n_positions += 1
    return cols, vals, lengths, deltas, owners, n_positions


def _read_chunks(path: str, limit: int | None, gap: int):
    chunk: list[str] = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f):
            if limit is not None and n >= limit:
                break
            chunk.append(line)
            if len(chunk) == _CHUNK:
                yield gap, chunk
                chunk = []
    if chunk:
        yield gap, chunk


def _load_moves(path: str, limit: int | None, gap: int, workers: int, rebuild: bool):
    stem = os.path.splitext(os.path.basename(path))[0]
    cache = os.path.join(os.path.dirname(path) or ".", f"moves_cache_{stem}_{limit or 'all'}_g{gap}.npz")
    if os.path.exists(cache) and not rebuild:
        data = np.load(cache)
        if data["n_params"] == len(te._LAYOUT):
            print(f"Coups lus depuis {cache}")
            return tuple(data[k] for k in ("indptr", "cols", "vals", "deltas", "owners"))
    print(f"Extraction des coups de {path} ({workers} process)...")
    started = time.monotonic()
    parts = []
    offset = 0
    read = 0
    # `imap` (ordonne) : les numeros de position restent croissants, ce que
    # le calcul du taux de coups trouves suppose.
    with Pool(workers, maxtasksperchild=20) as pool:
        for cols, vals, lengths, deltas, owners, n_positions in pool.imap(_process_chunk, _read_chunks(path, limit, gap)):
            parts.append((
                np.frombuffer(cols, dtype=np.int32), np.frombuffer(vals, dtype=np.float32),
                np.frombuffer(lengths, dtype=np.int32), np.frombuffer(deltas, dtype=np.float32),
                np.frombuffer(owners, dtype=np.int32) + offset,
            ))
            offset += n_positions
            read += _CHUNK
            print(f"  {read:>8,d} lues, {offset:>7,d} positions gardees ({time.monotonic() - started:4.0f} s)", flush=True)
    cols, vals, lengths, deltas, owners = (np.concatenate([p[k] for p in parts]) for k in range(5))
    indptr = np.zeros(len(lengths) + 1, dtype=np.int64)
    np.cumsum(lengths, out=indptr[1:])
    np.savez(cache, indptr=indptr, cols=cols, vals=vals, deltas=deltas, owners=owners, n_params=len(te._LAYOUT))
    print(f"Cache ecrit : {cache}")
    return indptr, cols, vals, deltas, owners


# ------------------------------------------------------------------ mesures


def _logistic(z):
    return 0.5 * (1.0 + np.tanh(0.5 * z))


def _found_rate(D, w, owners) -> float:
    """Part des positions ou aucun autre coup n'est note au moins aussi bien
    que celui de Stockfish."""
    d = D @ w
    starts = np.flatnonzero(np.r_[True, owners[1:] != owners[:-1]])
    worst = np.maximum.reduceat(d, starts)
    return float(np.mean(worst < 0))


def _params_to_w(params: dict) -> np.ndarray:
    """Un fichier `data/tuned_<mode>.json` exprime dans le layout `tapered`."""
    values = {}
    for name in te._NAMES.values():
        for phase in ("MG", "EG"):
            key = "" if params["mode"] == "shared" else f"_{phase}"
            base = params[f"PIECE_VALUES{key}"][name]
            table = params[f"PST_{name}{key}"]
            for t in range(64):
                values[f"{name}_{phase}[{t}]"] = base + table[t]
    for king in ("KING_MG", "KING_EG"):
        for t in range(64):
            values[f"{king}[{t}]"] = params[f"PST_{king}"][t]
    for name in ("PASSED_PAWN_MG", "PASSED_PAWN_EG"):
        for r in range(8):
            values[f"{name}[{r}]"] = params[name][r]
    for name in te._LAYOUT.names:
        if "[" not in name:
            values[name] = params[name]
    return np.array([values[name] for name in te._LAYOUT.names], dtype=np.float64)


def _split(n: int, share: float, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).random(n) < share


# ---------------------------------------------------------------- reglage


def _fit(X, p_target, D, w0, mu, k, lam, maxiter):
    n_texel, n_pairs = X.shape[0], D.shape[0]
    XT, DT = X.T.tocsr(), D.T.tocsr()
    c = te._LN10 / te._SCALE
    parts = {}

    def objective(w):
        p = te._sigmoid(X @ w)
        r = p - p_target
        texel = np.mean(r * r)
        grad = XT @ ((2.0 / n_texel) * r * p * (1.0 - p) * c)
        s = _logistic((D @ w) / k)
        ranking = np.mean(s)
        grad += DT @ ((mu / (n_pairs * k)) * s * (1.0 - s))
        grad += 2.0 * lam * (w - w0)
        parts["texel"], parts["ranking"] = texel, ranking
        return texel + mu * ranking + lam * np.sum((w - w0) ** 2), grad

    iteration = [0]

    def callback(w):
        iteration[0] += 1
        if iteration[0] % 25 == 0:
            total = objective(w)[0]
            print(f"  iteration {iteration[0]:4d}  loss {total:.6f}  (Texel {parts['texel']:.6f}, "
                  f"classement {parts['ranking']:.4f})", flush=True)

    result = minimize(objective, w0.copy(), jac=True, method="L-BFGS-B", callback=callback,
                      options={"maxiter": maxiter, "ftol": 1e-15, "gtol": 1e-12})
    print(f"  {result.nit} iterations, {result.message}")
    return result.x


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--moves", default="data/moves_300k.jsonl")
    parser.add_argument("--limit", type=int, default=None, help="lignes lues dans --moves (defaut : tout)")
    parser.add_argument("--texel-data", default="data/eval_1500k.jsonl")
    parser.add_argument("--gap", type=int, default=50, help="avance minimale du meilleur coup sur le deuxieme (cp)")
    parser.add_argument("--mu", type=float, nargs="+", default=[0.1],
                        help="poids du classement, une ou plusieurs valeurs (0 : Texel seul)")
    parser.add_argument("--k", type=float, default=50.0, help="largeur de la sigmoide de classement (cp)")
    parser.add_argument("--lam", type=float, default=1e-9)
    parser.add_argument("--maxiter", type=int, default=500)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--val-share", type=float, default=0.1)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--report", nargs="+", default=None, metavar="JSON",
                        help="mesure ces evaluations sans rien regler")
    parser.add_argument("--out", default=None, help="prefixe des fichiers produits")
    args = parser.parse_args()

    indptr, cols, vals, deltas, owners = _load_moves(args.moves, args.limit, args.gap, args.workers, args.rebuild)
    D = sparse.csr_matrix((vals.astype(np.float64), cols, indptr), shape=(len(deltas), len(te._LAYOUT)))
    del indptr, cols, vals
    w0 = np.array(te._LAYOUT.initial)
    drift = float(np.max(np.abs(D @ w0 - deltas)))
    n_positions = int(owners.max()) + 1
    print(f"\n{n_positions:,d} positions, {D.shape[0]:,d} paires (meilleur coup, autre coup). "
          f"Ecart linearisation / quiescence : max {drift:.3f} cp")
    if drift > 2.0 + 1e-6:
        raise SystemExit("La linearisation des feuilles ne colle pas a la quiescence.")

    is_val_pos = _split(n_positions, args.val_share, seed=1)
    pair_val = is_val_pos[owners]
    own_train, own_val = owners[~pair_val], owners[pair_val]

    # Le mode `tapered` ne sert qu'a mesurer des fichiers existants. Pour
    # regler, tout passe en `shared` des le depart : deux fois moins de
    # colonnes de tables, et la machine n'a que 8 Go.
    projection, layout = te._projection(te._LAYOUT, te._shared_name)
    if not args.report:
        D = (D @ projection).tocsr()
    D_train, D_val = D[~pair_val], D[pair_val]
    del D

    def ranking_report(label: str, w: np.ndarray) -> dict:
        out = {
            "found_train": _found_rate(D_train, w, own_train),
            "found_val": _found_rate(D_val, w, own_val),
            "ranking_val": float(np.mean(_logistic((D_val @ w) / args.k))),
        }
        print(f"  {label:34s} coups trouves : entrainement {100 * out['found_train']:5.2f} %, "
              f"validation {100 * out['found_val']:5.2f} %   loss de classement (val.) {out['ranking_val']:.4f}")
        return out

    if args.report:
        print("\nMesures (1 coup + quiescence) :")
        for path in args.report:
            with open(path, encoding="utf-8") as f:
                ranking_report(os.path.basename(path), _params_to_w(json.load(f)))
        return

    # Partie Texel : memes positions, meme separation que tools/tune_eval.py.
    # Le cache est lu directement : `_load_features` refuse les caches ecrits
    # avant l'ajout des numeros de ligne, dont on n'a pas besoin ici.
    stem = os.path.splitext(os.path.basename(args.texel_data))[0]
    cache = os.path.join(os.path.dirname(args.texel_data) or ".", f"tune_cache_{stem}_all.npz")
    if os.path.exists(cache) and int(np.load(cache)["n_params"]) == len(te._LAYOUT):
        data = np.load(cache)
        t_indptr, t_cols, t_vals, targets = (data[k] for k in ("indptr", "cols", "vals", "targets"))
        print(f"Caracteristiques Texel lues depuis {cache}")
    else:
        t_indptr, t_cols, t_vals, targets, _, _ = te._load_features(args.texel_data, None, args.workers, False)
    X = sparse.csr_matrix((t_vals.astype(np.float64), t_cols, t_indptr), shape=(len(targets), len(te._LAYOUT)))
    del t_indptr, t_cols, t_vals
    X = (X @ projection).tocsr()
    is_val = np.random.default_rng(0).random(len(targets)) < args.val_share
    p_target = te._sigmoid(targets.astype(np.float64))
    X_train, X_val = X[~is_val], X[is_val]
    p_train, p_val = p_target[~is_val], p_target[is_val]
    del X
    w0s = np.array(layout.initial)

    print(f"\nMode shared : {len(layout)} parametres. Texel : {X_train.shape[0]:,d} positions ; "
          f"classement : {D_train.shape[0]:,d} paires d'entrainement. k = {args.k}")
    print("Avant :")
    before = ranking_report("constantes actuelles", w0s)
    before["texel_val"] = te._loss(X_val, w0s, p_val)
    print(f"  loss Texel (val.) {before['texel_val']:.6f}")

    for mu in args.mu:
        print(f"\n=== mu = {mu:g}")
        started = time.monotonic()
        ws = _fit(X_train, p_train, D_train, w0s, mu, args.k, args.lam, args.maxiter)
        print(f"Apres ({time.monotonic() - started:.0f} s) :")
        after = ranking_report(f"reglees, mu = {mu:g}", ws)
        after["texel_val"] = te._loss(X_val, ws, p_val)
        print(f"  loss Texel (val.) {after['texel_val']:.6f}  "
              f"({100 * (1 - after['texel_val'] / before['texel_val']):+.1f} %)")

        te._report_scalars(layout, w0s, ws)
        params, snippet = te._export(layout, ws, "shared")
        params["moves"] = {"mu": mu, "k": args.k, "gap": args.gap, "before": before, "after": after}
        prefix = (args.out or os.path.join("data", "tuned_moves")) + f"_mu{mu:g}"
        with open(prefix + ".json", "w", encoding="utf-8") as f:
            json.dump(params, f, indent=1)
        with open(prefix + ".py.txt", "w", encoding="utf-8") as f:
            f.write(snippet)
        print(f"Materiel : {params['PIECE_VALUES']}")
        print(f"Ecrit : {prefix}.json et {prefix}.py.txt", flush=True)

if __name__ == "__main__":
    main()
