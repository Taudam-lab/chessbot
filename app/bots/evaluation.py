"""Evaluation statique d'une position.

Volontairement isole du module de recherche : `minimax.py` ne sait rien de la
facon dont un score est calcule, il sait seulement qu'un score positif est bon
pour le camp au trait. Un reseau de neurones pourra donc remplacer ce fichier
sans toucher a l'alpha-beta.

Le bareme est celui de la "Simplified Evaluation Function" (chessprogramming
wiki) : valeur materielle + table piece/case. Deux tables existent pour le roi,
une de milieu de partie (roi a l'abri derriere ses pions) et une de finale (roi
actif au centre) ; on interpole entre les deux selon le materiel restant, sinon
le bot garde son roi dans un coin en finale de pions.

S'y ajoute un terme de securite du roi (abri de pions, colonnes ouvertes
alentour), lui aussi cantonne au milieu de partie, et un terme de structure de
pions : pions passes (bonus croissant avec la rangee, et en finale selon la
distance des deux rois au pion), pions doubles et pions isoles.
"""

import chess

# Le roi vaut 0 : il est toujours present des deux cotes, sa valeur s'annule.
PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}

# Poids de chaque piece dans le calcul de la phase de jeu (24 = position initiale).
_PHASE_WEIGHTS = {
    chess.PAWN: 0,
    chess.KNIGHT: 1,
    chess.BISHOP: 1,
    chess.ROOK: 2,
    chess.QUEEN: 4,
    chess.KING: 0,
}
_TOTAL_PHASE = 24

BISHOP_PAIR_MG = 30
BISHOP_PAIR_EG = 45

# Securite du roi. Ces penalites ne s'appliquent qu'au score de milieu de
# partie : l'interpolation par la phase les fait disparaitre d'elle-meme en
# finale, ou le roi doit au contraire sortir et devenir actif.
#: Par pion manquant devant le roi (trois attendus).
SHIELD_PENALTY_MG = 11
#: Colonne voisine du roi sans pion ami : une tour adverse s'y engouffre.
SEMI_OPEN_FILE_PENALTY_MG = 14
#: Supplement si la colonne n'a plus aucun pion, ni ami ni ennemi.
OPEN_FILE_EXTRA_MG = 10
#: Nombre de pions d'abri attendus devant un roi correctement roque.
_EXPECTED_SHIELD_PAWNS = 3

# Structure de pions. Les tableaux sont indexes par la rangee relative du pion :
# 0 = 1re rangee de son camp, 6 = 7e rangee (juste avant la promotion).
#: Bonus de pion passe. Modere en milieu de partie, ou les pieces l'arretent
#: facilement ; fort en finale, ou il decide souvent la partie. La table
#: piece/case des pions recompense deja l'avance : ces bonus s'y ajoutent.
PASSED_PAWN_MG = (0, 0, 5, 10, 20, 35, 55, 0)
PASSED_PAWN_EG = (0, 5, 10, 20, 40, 65, 100, 0)
#: Finale seulement : poids de la distance des rois a la case devant le pion
#: passe, par rangee relative. Un pion encore sur sa moitie d'echiquier est trop
#: loin de la promotion pour que la course des rois compte deja.
_PASSED_KING_WEIGHT = (0, 0, 0, 1, 2, 3, 4, 0)
#: Par case d'eloignement du roi adverse : il arrivera trop tard pour bloquer.
PASSED_ENEMY_KING_DIST_EG = 3
#: Par case d'eloignement de notre roi : il ne pourra pas escorter le pion.
PASSED_OWN_KING_DIST_EG = 1
#: Par pion en trop sur une colonne.
DOUBLED_PAWN_MG = 10
DOUBLED_PAWN_EG = 20
#: Par pion sans pion ami sur les colonnes voisines : personne ne peut le defendre.
ISOLATED_PAWN_MG = 10
ISOLATED_PAWN_EG = 15

# Tables piece/case, ecrites du point de vue des Blancs et en lecture visuelle :
# la premiere ligne est la 8e rangee (a8..h8), la derniere est la 1re (a1..h1).
# La grille passe par une chaine plutot que par une liste de litteraux : c'est
# le seul moyen de garder les colonnes alignees sans que les outils de style ne
# reformatent l'echiquier en pave illisible.


def _grid(text: str) -> list[int]:
    values = [int(token) for token in text.split()]
    assert len(values) == 64, f"une table doit couvrir 64 cases, recu {len(values)}"
    return values


_PST_PAWN = _grid("""
       0    0    0    0    0    0    0    0
      50   50   50   50   50   50   50   50
      10   10   20   30   30   20   10   10
       5    5   10   25   25   10    5    5
       0    0    0   20   20    0    0    0
       5   -5  -10    0    0  -10   -5    5
       5   10   10  -20  -20   10   10    5
       0    0    0    0    0    0    0    0
""")

_PST_KNIGHT = _grid("""
     -50  -40  -30  -30  -30  -30  -40  -50
     -40  -20    0    0    0    0  -20  -40
     -30    0   10   15   15   10    0  -30
     -30    5   15   20   20   15    5  -30
     -30    0   15   20   20   15    0  -30
     -30    5   10   15   15   10    5  -30
     -40  -20    0    5    5    0  -20  -40
     -50  -40  -30  -30  -30  -30  -40  -50
""")

_PST_BISHOP = _grid("""
     -20  -10  -10  -10  -10  -10  -10  -20
     -10    0    0    0    0    0    0  -10
     -10    0    5   10   10    5    0  -10
     -10    5    5   10   10    5    5  -10
     -10    0   10   10   10   10    0  -10
     -10   10   10   10   10   10   10  -10
     -10    5    0    0    0    0    5  -10
     -20  -10  -10  -10  -10  -10  -10  -20
""")

_PST_ROOK = _grid("""
       0    0    0    0    0    0    0    0
       5   10   10   10   10   10   10    5
      -5    0    0    0    0    0    0   -5
      -5    0    0    0    0    0    0   -5
      -5    0    0    0    0    0    0   -5
      -5    0    0    0    0    0    0   -5
      -5    0    0    0    0    0    0   -5
       0    0    0    5    5    0    0    0
""")

_PST_QUEEN = _grid("""
     -20  -10  -10   -5   -5  -10  -10  -20
     -10    0    0    0    0    0    0  -10
     -10    0    5    5    5    5    0  -10
      -5    0    5    5    5    5    0   -5
       0    0    5    5    5    5    0   -5
     -10    5    5    5    5    5    0  -10
     -10    0    5    0    0    0    0  -10
     -20  -10  -10   -5   -5  -10  -10  -20
""")

_PST_KING_MG = _grid("""
     -30  -40  -40  -50  -50  -40  -40  -30
     -30  -40  -40  -50  -50  -40  -40  -30
     -30  -40  -40  -50  -50  -40  -40  -30
     -30  -40  -40  -50  -50  -40  -40  -30
     -20  -30  -30  -40  -40  -30  -30  -20
     -10  -20  -20  -20  -20  -20  -20  -10
      20   20    0    0    0    0   20   20
      20   30   10    0    0   10   30   20
""")

_PST_KING_EG = _grid("""
     -50  -40  -30  -20  -20  -30  -40  -50
     -30  -20  -10    0    0  -10  -20  -30
     -30  -10   20   30   30   20  -10  -30
     -30  -10   30   40   40   30  -10  -30
     -30  -10   30   40   40   30  -10  -30
     -30  -10   20   30   30   20  -10  -30
     -30  -30    0    0    0    0  -30  -30
     -50  -30  -30  -30  -30  -30  -30  -50
""")


_PST_MG = {
    chess.PAWN: _PST_PAWN,
    chess.KNIGHT: _PST_KNIGHT,
    chess.BISHOP: _PST_BISHOP,
    chess.ROOK: _PST_ROOK,
    chess.QUEEN: _PST_QUEEN,
    chess.KING: _PST_KING_MG,
}


def _build_common(color: chess.Color) -> list[list[int]]:
    """Tableaux [type de piece][case] pour tout le monde sauf le roi.

    On y fusionne la valeur materielle et le bonus positionnel, et on y applique
    le signe : les tables noires sont deja negatives. `evaluate` n'a donc plus
    qu'a additionner des entiers. Ces pieces-la ont la meme table en milieu de
    partie et en finale, d'ou un seul jeu de tables : seul le roi est interpole.

    Le retournement : `chess.A1 == 0` mais nos tables commencent en a8, d'ou le
    `sq ^ 56` pour les Blancs. Pour les Noirs, `sq` brut fait office de miroir
    vertical (la case a8 d'un Noir joue le role de la case a1 d'un Blanc).
    """
    tables: list[list[int]] = [[] for _ in range(len(chess.PIECE_TYPES) + 1)]
    for piece_type in _NON_KING:
        base = PIECE_VALUES[piece_type]
        table = _PST_MG[piece_type]
        if color == chess.WHITE:
            tables[piece_type] = [base + table[sq ^ 56] for sq in range(64)]
        else:
            tables[piece_type] = [-(base + table[sq]) for sq in range(64)]
    return tables


def _build_king(table: list[int], color: chess.Color) -> list[int]:
    if color == chess.WHITE:
        return [table[sq ^ 56] for sq in range(64)]
    return [-table[sq] for sq in range(64)]


_NON_KING = (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)

# Indexes par [couleur][type de piece][case]. `chess.WHITE` vaut True == 1.
_COMMON = [_build_common(chess.BLACK), _build_common(chess.WHITE)]
_KING_MG = [_build_king(_PST_KING_MG, chess.BLACK), _build_king(_PST_KING_MG, chess.WHITE)]
_KING_EG = [_build_king(_PST_KING_EG, chess.BLACK), _build_king(_PST_KING_EG, chess.WHITE)]


def _shield_mask(color: chess.Color, king_square: int) -> int:
    """Cases ou l'on attend les pions d'abri : les trois colonnes autour du roi,
    sur les deux rangees devant lui. Un roi qui a quitte sa base n'a plus de
    cases devant lui, et se retrouve penalise au maximum : c'est voulu.
    """
    file_index = chess.square_file(king_square)
    rank_index = chess.square_rank(king_square)
    files = [f for f in (file_index - 1, file_index, file_index + 1) if 0 <= f <= 7]
    if color == chess.WHITE:
        ranks = [r for r in (rank_index + 1, rank_index + 2) if r <= 7]
    else:
        ranks = [r for r in (rank_index - 1, rank_index - 2) if r >= 0]

    mask = 0
    for file_ in files:
        for rank_ in ranks:
            mask |= chess.BB_SQUARES[chess.square(file_, rank_)]
    return mask


def _neighbour_files(king_square: int) -> tuple[int, ...]:
    """Colonnes du roi et ses voisines, en bitboards."""
    file_index = chess.square_file(king_square)
    return tuple(
        chess.BB_FILES[f]
        for f in (file_index - 1, file_index, file_index + 1)
        if 0 <= f <= 7
    )


_SHIELD = [
    [_shield_mask(chess.BLACK, sq) for sq in range(64)],
    [_shield_mask(chess.WHITE, sq) for sq in range(64)],
]
_KING_FILES = [_neighbour_files(sq) for sq in range(64)]


def _front_mask(color: chess.Color, square: int, files: tuple[int, ...]) -> int:
    """Cases strictement devant `square` (dans le sens de marche de `color`),
    sur les colonnes `files`."""
    rank_index = chess.square_rank(square)
    ranks = range(rank_index + 1, 8) if color == chess.WHITE else range(rank_index)
    mask = 0
    for rank_ in ranks:
        for file_ in files:
            if 0 <= file_ <= 7:
                mask |= chess.BB_SQUARES[chess.square(file_, rank_)]
    return mask


def _passed_span(color: chess.Color, square: int) -> int:
    """Cases ou un pion adverse empecherait le pion d'etre passe : devant lui,
    sur sa colonne (il le bloque) et sur les deux voisines (il le prendrait)."""
    file_index = chess.square_file(square)
    return _front_mask(color, square, (file_index - 1, file_index, file_index + 1))


def _front_file(color: chess.Color, square: int) -> int:
    return _front_mask(color, square, (chess.square_file(square),))


_PASSED_SPAN = [
    [_passed_span(chess.BLACK, sq) for sq in range(64)],
    [_passed_span(chess.WHITE, sq) for sq in range(64)],
]
_FRONT_FILE = [
    [_front_file(chess.BLACK, sq) for sq in range(64)],
    [_front_file(chess.WHITE, sq) for sq in range(64)],
]
_ADJACENT_FILES = [
    (chess.BB_FILES[f - 1] if f > 0 else 0) | (chess.BB_FILES[f + 1] if f < 7 else 0)
    for f in range(8)
]


def _pawn_structure(color: chess.Color, own_pawns: int, enemy_pawns: int) -> tuple[int, int, int]:
    """Structure de pions d'un camp : (score mg, score eg, bitboard des passes).

    Scores positifs = bon pour `color`. Ne depend que des pions, pas des rois :
    la partie qui depend des rois est dans `_passed_king_eg`, d'ou le bitboard
    des pions passes renvoye pour elle.
    """
    mg = 0
    eg = 0
    passed = 0

    for file_index in range(8):
        on_file = own_pawns & chess.BB_FILES[file_index]
        if not on_file:
            continue
        count = chess.popcount(on_file)
        if count > 1:
            mg -= (count - 1) * DOUBLED_PAWN_MG
            eg -= (count - 1) * DOUBLED_PAWN_EG
        if not own_pawns & _ADJACENT_FILES[file_index]:
            mg -= count * ISOLATED_PAWN_MG
            eg -= count * ISOLATED_PAWN_EG

    spans = _PASSED_SPAN[color]
    front_files = _FRONT_FILE[color]
    bb = own_pawns
    while bb:
        lsb = bb & -bb
        bb ^= lsb
        square = lsb.bit_length() - 1
        # Un pion ami devant sur la meme colonne : c'est lui qui est passe, pas
        # celui-ci, sinon un pion passe double compterait deux fois.
        if enemy_pawns & spans[square] or own_pawns & front_files[square]:
            continue
        rank_index = square >> 3
        relative_rank = rank_index if color == chess.WHITE else 7 - rank_index
        mg += PASSED_PAWN_MG[relative_rank]
        eg += PASSED_PAWN_EG[relative_rank]
        passed |= lsb

    return mg, eg, passed


#: Cache de la structure de pions, indexe par les deux bitboards de pions.
#: Elle ne change qu'aux coups de pion et aux captures de pion : d'un noeud a
#: l'autre de la recherche, on retombe presque toujours sur une entree connue.
#: Valeur : (mg, eg, pions passes blancs, pions passes noirs), mg/eg du point de
#: vue des Blancs. Partage entre recherches et threads sans verrou : une entree
#: ne depend que de sa cle, donc une course ne coute au pire qu'un recalcul.
_pawn_cache: dict[tuple[int, int], tuple[int, int, int, int]] = {}
#: Au-dela, on vide tout plutot que de gerer une eviction : c'est plus simple,
#: et le cache se reremplit en quelques milliers de noeuds.
_PAWN_CACHE_MAX = 200_000


def _pawn_terms(white_pawns: int, black_pawns: int) -> tuple[int, int, int, int]:
    key = (white_pawns, black_pawns)
    entry = _pawn_cache.get(key)
    if entry is None:
        w_mg, w_eg, w_passed = _pawn_structure(chess.WHITE, white_pawns, black_pawns)
        b_mg, b_eg, b_passed = _pawn_structure(chess.BLACK, black_pawns, white_pawns)
        entry = (w_mg - b_mg, w_eg - b_eg, w_passed, b_passed)
        if len(_pawn_cache) >= _PAWN_CACHE_MAX:
            _pawn_cache.clear()
        _pawn_cache[key] = entry
    return entry


def _passed_king_eg(color: chess.Color, passed: int, own_king: int, enemy_king: int) -> int:
    """Bonus de finale selon la course des rois vers les pions passes de `color`.

    On mesure la distance a la case juste devant le pion (celle ou le roi
    adverse doit se poster pour le bloquer), ponderee par l'avance du pion.
    """
    bonus = 0
    step = 8 if color == chess.WHITE else -8
    while passed:
        lsb = passed & -passed
        passed ^= lsb
        square = lsb.bit_length() - 1
        rank_index = square >> 3
        relative_rank = rank_index if color == chess.WHITE else 7 - rank_index
        weight = _PASSED_KING_WEIGHT[relative_rank]
        if not weight:
            continue
        block = square + step
        bonus += weight * (
            PASSED_ENEMY_KING_DIST_EG * chess.square_distance(enemy_king, block)
            - PASSED_OWN_KING_DIST_EG * chess.square_distance(own_king, block)
        )
    return bonus


def _king_danger_mg(
    color: chess.Color, king_square: int, own_pawns: int, enemy_pawns: int
) -> int:
    """Penalite de milieu de partie pour un roi mal protege.

    Deux notions distinctes, volontairement cumulables : l'abri immediat (des
    pions juste devant le roi) et les colonnes ouvertes a proximite (par ou
    arrivent les tours et la dame). Un roi peut avoir ses trois pions et rester
    expose si la colonne d'a cote est grande ouverte.
    """
    penalty = 0

    present = chess.popcount(own_pawns & _SHIELD[color][king_square])
    if present < _EXPECTED_SHIELD_PAWNS:
        penalty += (_EXPECTED_SHIELD_PAWNS - present) * SHIELD_PENALTY_MG

    for file_mask in _KING_FILES[king_square]:
        if not own_pawns & file_mask:
            penalty += SEMI_OPEN_FILE_PENALTY_MG
            if not enemy_pawns & file_mask:
                penalty += OPEN_FILE_EXTRA_MG

    return penalty


#: Les 63 premieres cases (a1 a g8) : tout sauf h8. Voir `_psq_sum`.
_LOW63 = (1 << 63) - 1

# Tables piece/case et poids de phase, sortis des dictionnaires une fois pour
# toutes : `evaluate` les lit sans indexation intermediaire.
_W_PAWN, _W_KNIGHT, _W_BISHOP, _W_ROOK, _W_QUEEN = (_COMMON[chess.WHITE][pt] for pt in _NON_KING)
_B_PAWN, _B_KNIGHT, _B_BISHOP, _B_ROOK, _B_QUEEN = (_COMMON[chess.BLACK][pt] for pt in _NON_KING)
_PHASE_PAWN, _PHASE_KNIGHT, _PHASE_BISHOP, _PHASE_ROOK, _PHASE_QUEEN = (
    _PHASE_WEIGHTS[pt] for pt in _NON_KING
)


def _psq_sum(bb: int, table: list[int]) -> int:
    """Somme de `table` sur les cases de `bb`.

    Sous PyPy, un entier dont le bit 63 (la case h8) est a 1 depasse l'entier
    machine signe : il devient un grand entier, alloue a chaque operation. Avec
    une piece en h8, parcourir le bitboard bit par bit devient environ 7 fois
    plus lent. On compte donc h8 a part et on parcourt le reste, qui tient sur
    63 bits. Les bitboards sont parcourus a la main plutot qu'avec
    `chess.scan_forward`, dont le cout d'appel de generateur dominait le profil.
    """
    total = 0
    if bb >> 63:
        total = table[63]
        bb &= _LOW63
    while bb:
        lsb = bb & -bb
        total += table[lsb.bit_length() - 1]
        bb ^= lsb
    return total


def evaluate(board: chess.Board) -> int:
    """Score de la position en centipions, du point de vue du camp au trait.

    Positif = le camp au trait est mieux. C'est la convention attendue par le
    negamax : elle evite d'avoir a manipuler un signe a chaque niveau.

    Fonction la plus chaude du moteur (appelee a chaque feuille). Les bitboards
    sont lus une seule fois, directement dans les attributs du plateau :
    `board.pieces_mask` (un appel de methode et une chaine de tests par type de
    piece) coutait a lui seul pres d'un tiers de l'evaluation sous PyPy.
    `tools/check_evaluate.py` verifie que les scores ne changent pas.
    """
    white = board.occupied_co[chess.WHITE]
    black = board.occupied_co[chess.BLACK]
    pawns = board.pawns
    knights = board.knights
    bishops = board.bishops
    rooks = board.rooks
    queens = board.queens
    white_pawns = pawns & white
    black_pawns = pawns & black
    white_bishops = bishops & white
    black_bishops = bishops & black

    # Materiel et tables piece/case ; les tables noires sont deja negatives.
    common = (
        _psq_sum(white_pawns, _W_PAWN)
        + _psq_sum(knights & white, _W_KNIGHT)
        + _psq_sum(white_bishops, _W_BISHOP)
        + _psq_sum(rooks & white, _W_ROOK)
        + _psq_sum(queens & white, _W_QUEEN)
        + _psq_sum(black_pawns, _B_PAWN)
        + _psq_sum(knights & black, _B_KNIGHT)
        + _psq_sum(black_bishops, _B_BISHOP)
        + _psq_sum(rooks & black, _B_ROOK)
        + _psq_sum(queens & black, _B_QUEEN)
    )
    # La phase compte les pieces des deux camps : un popcount par type suffit.
    popcount = chess.popcount
    phase = (
        _PHASE_PAWN * popcount(pawns)
        + _PHASE_KNIGHT * popcount(knights)
        + _PHASE_BISHOP * popcount(bishops)
        + _PHASE_ROOK * popcount(rooks)
        + _PHASE_QUEEN * popcount(queens)
    )

    white_king = board.king(chess.WHITE)
    black_king = board.king(chess.BLACK)
    mg = common + _KING_MG[chess.WHITE][white_king] + _KING_MG[chess.BLACK][black_king]
    eg = common + _KING_EG[chess.WHITE][white_king] + _KING_EG[chess.BLACK][black_king]

    # Securite du roi : uniquement sur le score de milieu de partie, pour que
    # l'interpolation par la phase la neutralise en finale.
    mg -= _king_danger_mg(chess.WHITE, white_king, white_pawns, black_pawns)
    mg += _king_danger_mg(chess.BLACK, black_king, black_pawns, white_pawns)

    # Structure de pions. La course des rois n'entre que dans le score de
    # finale : en milieu de partie le roi n'a rien a faire pres des pions.
    pawn_mg, pawn_eg, w_passed, b_passed = _pawn_terms(white_pawns, black_pawns)
    mg += pawn_mg
    eg += pawn_eg
    if w_passed:
        eg += _passed_king_eg(chess.WHITE, w_passed, white_king, black_king)
    if b_passed:
        eg -= _passed_king_eg(chess.BLACK, b_passed, black_king, white_king)

    # La paire de fous vaut plus que la somme de ses parties, surtout en finale.
    if popcount(white_bishops) >= 2:
        mg += BISHOP_PAIR_MG
        eg += BISHOP_PAIR_EG
    if popcount(black_bishops) >= 2:
        mg -= BISHOP_PAIR_MG
        eg -= BISHOP_PAIR_EG

    # Une sous-promotion peut faire depasser la phase initiale : on la borne.
    if phase > _TOTAL_PHASE:
        phase = _TOTAL_PHASE
    score = (mg * phase + eg * (_TOTAL_PHASE - phase)) // _TOTAL_PHASE

    return score if board.turn == chess.WHITE else -score
