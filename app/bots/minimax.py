"""Moteur de recherche : negamax + elagage alpha-beta.

Les briques, dans l'ordre de rentabilite :

- **Approfondissement iteratif** : on cherche a profondeur 1, 2, 3... jusqu'a
  epuisement du budget temps. Le cout des profondeurs abandonnees est marginal
  (l'arbre croit geometriquement) et cela donne deux choses gratuitement : un
  coup jouable a tout instant, et un excellent ordre de coups pour l'iteration
  suivante.
- **Gestion du temps a deux limites** : une limite souple decide si l'on
  entame une profondeur de plus, une limite dure coupe la recherche net. La
  souple est prolongee quand le meilleur coup change ou que le score chute.
- **Tri des coups** : l'alpha-beta ne coupe que si les bons coups arrivent en
  premier. Coup de la table de transposition, puis captures (MVV-LVA), puis
  killers, puis heuristique d'historique.
- **Recherche de quiescence** : on ne s'arrete jamais au milieu d'une sequence
  de captures, sinon le moteur croit gagner une dame juste avant de la reperdre
  (effet d'horizon).
- **Table de transposition** : la meme position est atteinte par plusieurs ordres
  de coups ; on memorise son score.
- **Null move pruning** : si passer son tour laisse quand meme la position
  au-dessus de beta, inutile de la fouiller.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass

import chess

from app.bots.evaluation import PIECE_VALUES, evaluate

MATE_SCORE = 1_000_000
#: Au-dela, un score encode un mat et non une evaluation materielle.
MATE_THRESHOLD = MATE_SCORE - 1_000
INFINITY = MATE_SCORE + 1
MAX_PLY = 64

# Bornes stockees dans la table de transposition.
_EXACT, _LOWER, _UPPER = 0, 1, 2

# Reduction appliquee par le null move pruning.
_NULL_MOVE_REDUCTION = 2
# Profondeur minimale pour tenter un null move. Le seuil garantit que la
# recherche reduite garde au moins un ply reel : si elle tombait a zero,
# elle se resumerait a une evaluation materielle, et un sacrifice gagnant
# passerait pour une catastrophe. C'est exactement ce qui faisait rater a la
# profondeur 4 un mat que la profondeur 3 trouvait.
_NULL_MOVE_MIN_DEPTH = _NULL_MOVE_REDUCTION + 2

# Late Move Reductions : rang a partir duquel un coup calme est sonde moins
# profondement, et rang a partir duquel la reduction passe a deux plies.
_LMR_MIN_MOVE = 3
_LMR_DEEP_MOVE = 6

# Reverse futility pruning : pres des feuilles, une position deja tres
# au-dessus de beta le restera, l'adversaire n'ayant plus le temps de la
# renverser. La marge par demi-coup restant couvre les menaces tactiques que
# l'evaluation statique ne voit pas. Profondeur maximale 0 = desactive.
_RFP_MAX_DEPTH = 0
_RFP_MARGIN = 120

# Ordre de grandeur des scores de tri. L'historique est plafonne sous les
# killers pour ne jamais passer devant eux.
_TT_MOVE_SCORE = 1_000_000
_CAPTURE_SCORE = 100_000
_PROMOTION_SCORE = 90_000
_KILLER_SCORES = (80_000, 79_000)
_HISTORY_CAP = 70_000

#: Valeurs simplifiees pour le tri MVV-LVA (victime la plus grosse, agresseur
#: le plus petit). Un ordre suffit, la precision materielle est inutile ici.
_MVV_LVA = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 20,
}

#: Part de l'increment qu'on accepte de depenser sur un coup ; le reste sert de
#: marge contre la latence reseau.
_INCREMENT_SHARE = 0.8

# Gestion du temps a deux limites. La limite souple decide s'il vaut la peine
# d'entamer une nouvelle profondeur ; la limite dure coupe la recherche net.
# La dure laisse a la derniere iteration lancee le temps de se terminer (une
# profondeur coute 2 a 4 fois la precedente) et de prolonger les positions
# instables, sans jamais devenir un risque pour la pendule.
_HARD_LIMIT_FACTOR = 4.0
#: Cout estime d'une profondeur, en multiple de la precedente (facteur de
#: branchement effectif mesure : 2 a 4). Sert a ne pas entamer une profondeur
#: que la limite dure couperait de toute facon.
_NEXT_DEPTH_COST = 3.0

# Prolongation quand la recherche est instable : la limite souple est
# multipliee par un facteur, borne par _MAX_EXTENSION puis par la limite dure.
#: Poids d'un changement de meilleur coup. Le compteur est divise par deux a
#: chaque profondeur, donc seuls les changements recents pesent.
_BEST_MOVE_CHANGE_WEIGHT = 0.5
#: Ecart de score entre deux profondeurs ignore : le score oscille
#: naturellement entre profondeurs paires et impaires.
_SCORE_DROP_MARGIN = 25
#: Chute (au-dela de la marge) qui double le temps accorde, en centipions.
_SCORE_DROP_SCALE = 100
_MAX_EXTENSION = 2.5

#: Marge de delta pruning : en quiescence, on ignore une capture qui, meme en
#: gagnant la piece prise, ne peut pas remonter jusqu'a alpha.
_DELTA_MARGIN = 200


def _transposition_key(board: chess.Board):
    """Cle identifiant une position pour la table de transposition.

    `Board._transposition_key()` est prefixe d'un underscore mais c'est l'API
    interne stable et rapide de python-chess (un tuple de bitboards, sans
    collision). On retombe sur le hash Zobrist public si elle venait a bouger.
    """
    return board._transposition_key()


try:
    _transposition_key(chess.Board())
except AttributeError:  # pragma: no cover - filet de securite
    from chess.polyglot import zobrist_hash as _transposition_key


_NOT_FILE_A = chess.BB_ALL & ~chess.BB_FILE_A
_NOT_FILE_H = chess.BB_ALL & ~chess.BB_FILE_H
_BACK_RANKS = chess.BB_RANK_1 | chess.BB_RANK_8
#: Meme ordre que python-chess, pour produire exactement les memes coups.
_PROMOTIONS = (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT)


def _legal_captures(board: chess.Board) -> list[chess.Move]:
    """Captures legales, comme `list(board.generate_legal_captures())` mais
    environ 2,5 fois plus vite sous PyPy.

    python-chess passe par sa generation complete avec un masque de cases
    d'arrivee : il chaine plusieurs generateurs et traite les pions un par un.
    Ici, les prises de pions se calculent d'un coup par decalage de bits, et les
    attaques des pieces se lisent directement dans les tables. La legalite se
    juge comme chez python-chess : pieces clouees calculees une fois par noeud
    (`_slider_blockers`), puis `_is_safe` par coup.

    Les parades a un echec et la prise en passant, plus subtiles et rares en
    quiescence, restent confiees a python-chess. `tools/check_captures.py`
    verifie que le resultat est identique a celui de python-chess.
    """
    us = board.turn
    king = board.king(us)
    if king is None or board.attackers_mask(not us, king):
        return list(board.generate_legal_captures())

    blockers = board._slider_blockers(king)
    is_safe = board._is_safe
    occupied = board.occupied
    ours = board.occupied_co[us]
    targets = board.occupied_co[not us]
    squares = chess.BB_SQUARES
    captures: list[chess.Move] = []

    # Prises de pions, par paquets : un decalage par diagonale. `delta` est
    # l'ecart entre case d'arrivee et case de depart.
    pawns = board.pawns & ours
    if us == chess.WHITE:
        pawn_targets = (((pawns & _NOT_FILE_A) << 7) & targets, 7), (((pawns & _NOT_FILE_H) << 9) & targets, 9)
    else:
        pawn_targets = (((pawns & _NOT_FILE_A) >> 9) & targets, -9), (((pawns & _NOT_FILE_H) >> 7) & targets, -7)
    for bb, delta in pawn_targets:
        while bb:
            to_square = bb.bit_length() - 1
            bb ^= squares[to_square]
            from_square = to_square - delta
            if squares[to_square] & _BACK_RANKS:
                for promotion in _PROMOTIONS:
                    move = chess.Move(from_square, to_square, promotion)
                    if is_safe(king, blockers, move):
                        captures.append(move)
            else:
                move = chess.Move(from_square, to_square)
                if is_safe(king, blockers, move):
                    captures.append(move)

    def add(from_square: int, attacks: int) -> None:
        attacks &= targets
        while attacks:
            to_square = attacks.bit_length() - 1
            attacks ^= squares[to_square]
            move = chess.Move(from_square, to_square)
            if is_safe(king, blockers, move):
                captures.append(move)

    bb = board.knights & ours
    while bb:
        from_square = bb.bit_length() - 1
        bb ^= squares[from_square]
        add(from_square, chess.BB_KNIGHT_ATTACKS[from_square])
    # La dame passe dans les deux boucles : diagonales, puis rangees et colonnes.
    bb = (board.bishops | board.queens) & ours
    while bb:
        from_square = bb.bit_length() - 1
        bb ^= squares[from_square]
        add(from_square, chess.BB_DIAG_ATTACKS[from_square][chess.BB_DIAG_MASKS[from_square] & occupied])
    bb = (board.rooks | board.queens) & ours
    while bb:
        from_square = bb.bit_length() - 1
        bb ^= squares[from_square]
        add(
            from_square,
            chess.BB_RANK_ATTACKS[from_square][chess.BB_RANK_MASKS[from_square] & occupied]
            | chess.BB_FILE_ATTACKS[from_square][chess.BB_FILE_MASKS[from_square] & occupied],
        )
    add(king, chess.BB_KING_ATTACKS[king])

    if board.ep_square:
        captures.extend(board.generate_legal_ep())
    return captures


if not all(hasattr(chess.Board, name) for name in ("_slider_blockers", "_is_safe")):  # pragma: no cover

    def _legal_captures(board: chess.Board) -> list[chess.Move]:  # noqa: F811 - filet de securite
        return list(board.generate_legal_captures())


class _TimeUp(Exception):
    """Levee pour interrompre la recherche des que le budget est epuise."""


def _extension(best_move_changes: float, previous_score: int, score: int) -> float:
    """Facteur applique a la limite souple selon l'instabilite de la recherche.

    Deux signaux : le meilleur coup change d'une profondeur a l'autre (le
    moteur hesite encore), ou le score chute (il vient de decouvrir une
    menace). Dans les deux cas une profondeur de plus peut changer le coup
    joue : c'est la que le temps rapporte le plus.
    """
    instability = 1 + _BEST_MOVE_CHANGE_WEIGHT * best_move_changes
    drop = previous_score - score - _SCORE_DROP_MARGIN
    falling = 1 + max(drop, 0) / _SCORE_DROP_SCALE
    return min(instability * falling, _MAX_EXTENSION)


@dataclass(frozen=True)
class SearchInfo:
    """Bilan d'une iteration terminee de l'approfondissement iteratif."""

    depth: int
    #: Score en centipions, du point de vue du camp au trait a la racine.
    score: int
    #: Noeuds cumules depuis le debut de la recherche, toutes iterations.
    nodes: int
    #: Temps ecoule depuis le debut de la recherche, en secondes.
    elapsed: float
    #: Variante principale, a partir du coup a jouer.
    pv: tuple[chess.Move, ...]


@dataclass(frozen=True)
class SearchReport:
    """Bilan d'un coup : le coup choisi et ce que sa recherche a coute."""

    move: chess.Move | None
    #: Limite souple : temps prevu pour le coup, en secondes (0 si le coup
    #: etait force). Une recherche instable peut aller au-dela.
    budget: float
    #: Temps reellement passe a chercher, en secondes.
    elapsed: float
    #: Derniere profondeur entierement terminee (0 si aucune recherche).
    depth: int
    nodes: int
    score: int
    #: Limite dure : la recherche est coupee net au-dela, en secondes.
    hard_limit: float = 0.0
    #: Facteur applique a la limite souple a la derniere profondeur terminee
    #: (1 si la recherche etait stable).
    extension: float = 1.0


class _Search:
    """Etat d'une recherche. Instancie a chaque coup : aucun etat n'est partage
    entre deux recherches, ce qui rend le bot utilisable depuis plusieurs
    threads sans verrou.
    """

    def __init__(
        self,
        board: chess.Board,
        deadline: float,
        max_depth: int,
        use_quiescence: bool = True,
        evaluate_fn: Callable[[chess.Board], int] = evaluate,
        on_iteration: Callable[[SearchInfo], None] | None = None,
        soft_deadline: float | None = None,
    ) -> None:
        """`deadline` est la limite dure (coupure en pleine recherche) ;
        `soft_deadline`, la limite souple (plus de nouvelle profondeur au-dela).
        Sans limite souple, les deux se confondent, comme avant leur separation.
        """
        self.board = board
        self.deadline = deadline
        self.soft_deadline = deadline if soft_deadline is None else min(soft_deadline, deadline)
        self.max_depth = max_depth
        self.use_quiescence = use_quiescence
        self.evaluate_fn = evaluate_fn
        self.on_iteration = on_iteration
        self.started = time.monotonic()

        self.tt: dict[object, tuple[int, int, int, chess.Move | None]] = {}
        # Les extensions d'echec font grimper `ply` au-dela de `max_depth` :
        # on dimensionne large plutot que de borner l'indexation a chaud.
        self.killers: list[list[chess.Move | None]] = [
            [None, None] for _ in range(2 * MAX_PLY + 8)
        ]
        self.history: dict[tuple[bool, int, int], int] = {}

        self.nodes = 0
        self.depth_reached = 0
        self.score = 0
        self.extension = 1.0
        #: Meilleur coup de l'iteration en cours, mis a jour au fil de l'eau
        #: pour etre exploitable si le temps tombe en plein milieu.
        self._partial_best: chess.Move | None = None

    # ------------------------------------------------------------------ API

    def run(self) -> chess.Move | None:
        best_move: chess.Move | None = None
        soft_span = self.soft_deadline - self.started
        best_move_changes = 0.0

        for depth in range(1, self.max_depth + 1):
            iteration_started = time.monotonic()
            self._partial_best = None
            try:
                move, score = self._search_root(depth, best_move)
            except _TimeUp:
                # L'iteration est incomplete, mais les coups deja explores l'ont
                # ete a cette profondeur et le meilleur precedent passait en
                # premier : ce resultat partiel vaut mieux que l'ancien.
                if self._partial_best is not None:
                    best_move = self._partial_best
                break

            previous_move, previous_score = best_move, self.score
            best_move = move
            self.score = score
            self.depth_reached = depth
            if self.on_iteration is not None and move is not None:
                self.on_iteration(
                    SearchInfo(
                        depth=depth,
                        score=score,
                        nodes=self.nodes,
                        elapsed=time.monotonic() - self.started,
                        pv=self._principal_variation(move, depth),
                    )
                )

            # Mat trouve : creuser davantage ne changera rien.
            if abs(score) > MATE_THRESHOLD:
                break

            if depth > 1:
                best_move_changes = best_move_changes / 2 + (move != previous_move)
                self.extension = _extension(best_move_changes, previous_score, score)
            # Limite souple, prolongee si la recherche est instable : au-dela,
            # la profondeur suivante a peu de chances d'aboutir avant la
            # limite dure.
            now = time.monotonic()
            if now >= min(self.started + soft_span * self.extension, self.deadline):
                break
            # Meme avant la limite souple, une profondeur que la limite dure
            # couperait presque surement brulerait du temps pour rien. Sans
            # limite souple distincte (budget fixe), on garde l'ancien
            # comportement : chercher jusqu'a la coupure.
            if self.soft_deadline < self.deadline:
                if now + (now - iteration_started) * _NEXT_DEPTH_COST > self.deadline:
                    break

        return best_move

    # --------------------------------------------------------------- racine

    def _search_root(self, depth: int, previous_best: chess.Move | None):
        board = self.board
        moves = list(board.legal_moves)

        # Melange avant le tri : le tri est stable, donc les coups juges
        # equivalents gardent cet ordre aleatoire. Sans cela le bot rejouerait
        # exactement la meme partie a chaque fois.
        random.shuffle(moves)
        moves.sort(key=lambda m: self._move_score(m, previous_best, 0), reverse=True)

        alpha = -INFINITY
        best_move: chess.Move | None = None
        best_score = -INFINITY

        for index, move in enumerate(moves):
            board.push(move)
            try:
                if index == 0:
                    score = -self._negamax(depth - 1, -INFINITY, -alpha, 1)
                else:
                    # PVS : on parie que le premier coup est le meilleur et on
                    # teste les suivants en fenetre nulle, bien plus rapide.
                    score = -self._negamax(depth - 1, -alpha - 1, -alpha, 1)
                    if score > alpha:
                        score = -self._negamax(depth - 1, -INFINITY, -alpha, 1)
            finally:
                board.pop()

            if score > best_score:
                best_score = score
                best_move = move
                self._partial_best = move
                if score > alpha:
                    alpha = score

        return best_move, best_score

    # -------------------------------------------------------------- negamax

    def _negamax(self, depth: int, alpha: int, beta: int, ply: int) -> int:
        self.nodes += 1
        self._check_time()

        board = self.board

        if self._is_draw():
            return 0
        if ply >= len(self.killers) - 1:
            return self.evaluate_fn(board)

        key = _transposition_key(board)
        entry = self.tt.get(key)
        tt_move: chess.Move | None = None

        if entry is not None:
            entry_depth, entry_score, entry_flag, tt_move = entry
            if entry_depth >= depth:
                score = self._from_tt_score(entry_score, ply)
                if entry_flag == _EXACT:
                    return score
                if entry_flag == _LOWER and score > alpha:
                    alpha = score
                elif entry_flag == _UPPER and score < beta:
                    beta = score
                if alpha >= beta:
                    return score

        # Fige apres l'ajustement par la table : c'est bien cet alpha-la que le
        # score final devra depasser pour etre qualifie d'exact.
        alpha_origin = alpha

        if depth <= 0:
            if self.use_quiescence:
                return self._quiescence(alpha, beta, ply)
            return self.evaluate_fn(board)

        in_check = board.is_check()

        # Reverse futility pruning. Jamais en echec (la position est instable),
        # jamais dans un noeud de la variante principale (fenetre ouverte : une
        # erreur y remonterait jusqu'a la racine), jamais pres d'un score de mat.
        if (
            depth <= _RFP_MAX_DEPTH
            and not in_check
            and beta - alpha == 1
            and abs(beta) < MATE_THRESHOLD
        ):
            static_eval = self.evaluate_fn(board)
            if static_eval - _RFP_MARGIN * depth >= beta:
                return static_eval

        # Null move : on cede le trait. Interdit en echec (illegal), et desactive
        # quand le camp au trait n'a plus que des pions, car en zugzwang passer
        # son tour est un avantage fictif.
        if (
            depth >= _NULL_MOVE_MIN_DEPTH
            and not in_check
            and ply > 0
            and beta < MATE_THRESHOLD
            and self._has_non_pawn_material()
        ):
            board.push(chess.Move.null())
            try:
                score = -self._negamax(
                    depth - 1 - _NULL_MOVE_REDUCTION, -beta, -beta + 1, ply + 1
                )
            finally:
                board.pop()
            if score >= beta:
                return beta

        moves = list(board.legal_moves)
        if not moves:
            # Le mat est mesure en demi-coups : preferer un mat en 3 a un mat
            # en 5, et repousser le sien le plus loin possible.
            return -MATE_SCORE + ply if in_check else 0

        moves.sort(key=lambda m: self._move_score(m, tt_move, ply), reverse=True)

        best_score = -INFINITY
        best_move: chess.Move | None = None

        for index, move in enumerate(moves):
            is_capture = board.is_capture(move)
            board.push(move)
            try:
                # Extension d'echec : une sequence forcee ne doit pas etre
                # tronquee par la limite de profondeur.
                extension = 1 if board.is_check() and ply < MAX_PLY - 8 else 0
                new_depth = depth - 1 + extension

                if index == 0:
                    # Le coup le mieux trie : seul a meriter une fenetre pleine.
                    score = -self._negamax(new_depth, -beta, -alpha, ply + 1)
                else:
                    # LMR : passe les premiers, un coup calme mal classe est
                    # rarement le meilleur. On le sonde en profondeur reduite,
                    # et on ne paie le prix fort que s'il dement le pronostic.
                    reduction = 0
                    if (
                        depth >= 3
                        and index >= _LMR_MIN_MOVE
                        and extension == 0
                        and not in_check
                        and not is_capture
                        and move.promotion is None
                    ):
                        reduction = 1 if index < _LMR_DEEP_MOVE else 2

                    # PVS : on parie que le premier coup est le meilleur et on
                    # teste les suivants en fenetre nulle, bien plus rapide.
                    score = -self._negamax(
                        new_depth - reduction, -alpha - 1, -alpha, ply + 1
                    )
                    if reduction and score > alpha:
                        score = -self._negamax(
                            new_depth, -alpha - 1, -alpha, ply + 1
                        )
                    if alpha < score < beta:
                        score = -self._negamax(new_depth, -beta, -alpha, ply + 1)
            finally:
                board.pop()

            if score > best_score:
                best_score = score
                best_move = move

            if best_score > alpha:
                alpha = best_score

            if alpha >= beta:
                # Coupure : ce coup quiet est bon ici, on s'en souvient pour les
                # positions freres (killer) et pour le tri global (historique).
                if not is_capture and move.promotion is None:
                    self._record_killer(move, ply)
                    history_key = (board.turn, move.from_square, move.to_square)
                    self.history[history_key] = min(
                        self.history.get(history_key, 0) + depth * depth,
                        _HISTORY_CAP,
                    )
                break

        if best_score <= alpha_origin:
            flag = _UPPER
        elif best_score >= beta:
            flag = _LOWER
        else:
            flag = _EXACT
        self.tt[key] = (depth, self._to_tt_score(best_score, ply), flag, best_move)

        return best_score

    # ------------------------------------------------------------ quiescence

    def _quiescence(self, alpha: int, beta: int, ply: int) -> int:
        self.nodes += 1
        self._check_time()

        board = self.board
        stand_pat = self.evaluate_fn(board)

        # On suppose qu'il existe toujours au moins un coup au moins aussi bon
        # que "ne rien faire" : c'est faux en zugzwang, mais l'approximation est
        # standard et evite d'explorer des positions calmes.
        if stand_pat >= beta:
            return stand_pat
        if stand_pat > alpha:
            alpha = stand_pat
        if ply >= MAX_PLY:
            return stand_pat

        # Uniquement les captures : les coups calmes sont l'affaire du negamax.
        # Les promotions non capturantes echappent donc a la quiescence, c'est
        # la simplification assumee du moteur.
        captures = _legal_captures(board)
        captures.sort(key=self._capture_score, reverse=True)

        best_score = stand_pat
        for move in captures:
            # Delta pruning : meme en empochant la piece prise sans contrepartie,
            # ce coup ne remonte pas jusqu'a alpha, inutile de l'explorer.
            victim = (
                chess.PAWN
                if board.is_en_passant(move)
                else board.piece_type_at(move.to_square)
            )
            gain = PIECE_VALUES.get(victim, 0)
            if move.promotion:
                gain += PIECE_VALUES[move.promotion] - PIECE_VALUES[chess.PAWN]
            if stand_pat + gain + _DELTA_MARGIN < alpha:
                continue

            board.push(move)
            try:
                score = -self._quiescence(-beta, -alpha, ply + 1)
            finally:
                board.pop()

            if score > best_score:
                best_score = score
            if best_score > alpha:
                alpha = best_score
            if alpha >= beta:
                break

        return best_score

    # ------------------------------------------------------------- outillage

    def _principal_variation(
        self, first_move: chess.Move, max_length: int
    ) -> tuple[chess.Move, ...]:
        """Variante principale, reconstruite en suivant les meilleurs coups de
        la table de transposition.

        La racine n'est pas stockee dans la table, d'ou le premier coup passe en
        argument. Une autre branche a pu ecraser une entree : on s'arrete au
        premier coup absent ou illegal, la variante est donc parfois plus courte
        que la profondeur.
        """
        board = self.board
        pv: list[chess.Move] = []
        move: chess.Move | None = first_move
        try:
            while move is not None and len(pv) < max_length:
                board.push(move)
                pv.append(move)
                entry = self.tt.get(_transposition_key(board))
                move = entry[3] if entry is not None else None
                if move is not None and not board.is_legal(move):
                    move = None
        finally:
            for _ in pv:
                board.pop()
        return tuple(pv)

    def _move_score(self, move: chess.Move, tt_move: chess.Move | None, ply: int) -> int:
        if tt_move is not None and move == tt_move:
            return _TT_MOVE_SCORE

        board = self.board
        if board.is_capture(move):
            return _CAPTURE_SCORE + self._capture_score(move)
        if move.promotion:
            return _PROMOTION_SCORE + _MVV_LVA[move.promotion]

        killers = self.killers[ply]
        if move == killers[0]:
            return _KILLER_SCORES[0]
        if move == killers[1]:
            return _KILLER_SCORES[1]

        return self.history.get((board.turn, move.from_square, move.to_square), 0)

    def _capture_score(self, move: chess.Move) -> int:
        """MVV-LVA : prendre gros avec petit d'abord."""
        board = self.board
        victim = (
            chess.PAWN
            if board.is_en_passant(move)
            else board.piece_type_at(move.to_square)
        )
        attacker = board.piece_type_at(move.from_square)
        return 10 * _MVV_LVA.get(victim, 0) - _MVV_LVA.get(attacker, 0)

    def _record_killer(self, move: chess.Move, ply: int) -> None:
        killers = self.killers[ply]
        if killers[0] != move:
            killers[1] = killers[0]
            killers[0] = move

    def _has_non_pawn_material(self) -> bool:
        board = self.board
        own = board.occupied_co[board.turn]
        return bool(own & (board.knights | board.bishops | board.rooks | board.queens))

    def _is_draw(self) -> bool:
        board = self.board
        if board.is_insufficient_material():
            return True
        if board.halfmove_clock >= 100:
            return True
        # Il faut au moins 4 demi-coups reversibles pour repeter une position :
        # ce garde-fou evite de parcourir la pile de coups a chaque noeud.
        if board.halfmove_clock >= 4 and board.is_repetition(2):
            return True
        return False

    def _check_time(self) -> None:
        # Un appel a time.monotonic() par noeud couterait cher : on echantillonne.
        if not self.nodes & 1023 and time.monotonic() >= self.deadline:
            raise _TimeUp

    @staticmethod
    def _to_tt_score(score: int, ply: int) -> int:
        """Rend un score de mat independant de la profondeur ou il a ete trouve.

        Un "mat dans 2 coups d'ici" doit se relire correctement depuis une autre
        branche ou la meme position apparait a une autre profondeur.
        """
        if score > MATE_THRESHOLD:
            return score + ply
        if score < -MATE_THRESHOLD:
            return score - ply
        return score

    @staticmethod
    def _from_tt_score(score: int, ply: int) -> int:
        if score > MATE_THRESHOLD:
            return score - ply
        if score < -MATE_THRESHOLD:
            return score + ply
        return score


@dataclass(frozen=True)
class MinimaxBot:
    """Bot alpha-beta a temps borne.

    L'instance ne porte que de la configuration (elle est gelee) : tout l'etat
    mutable vit dans `_Search`, cree a chaque coup. Plusieurs parties peuvent
    donc taper sur le meme bot en parallele.
    """

    name: str
    label: str
    #: Plafond de profondeur. 64 revient a se laisser guider par le temps seul.
    max_depth: int = MAX_PLY
    #: Budget de reflexion nominal, en secondes.
    time_budget: float = 0.6
    #: Desactiver la quiescence rend le bot nettement plus faible : il gaffe sur
    #: les enfilades de captures. C'est ce qui fait un niveau "facile" credible.
    use_quiescence: bool = True
    #: Fraction du temps restant qu'on s'autorise a bruler sur un coup.
    clock_fraction: float = 1 / 30
    #: Fonction d'evaluation statique, injectable pour comparer des eval
    #: alternatives (ex. un modele appris) sans dupliquer la recherche.
    evaluate_fn: Callable[[chess.Board], int] = evaluate

    def choose_move(
        self,
        board: chess.Board,
        ms_left: int | None = None,
        increment_ms: int = 0,
    ) -> chess.Move | None:
        return self.search(board, ms_left, increment_ms).move

    def search(
        self,
        board: chess.Board,
        ms_left: int | None = None,
        increment_ms: int = 0,
        on_iteration: Callable[[SearchInfo], None] | None = None,
        movetime_ms: int | None = None,
    ) -> SearchReport:
        """Comme `choose_move`, mais renvoie aussi le cout de la recherche.

        `on_iteration` est appele apres chaque profondeur terminee : le pont
        UCI s'en sert pour envoyer ses lignes `info` au fil de la recherche.
        `movetime_ms` impose un temps fixe pour ce coup et prime sur `ms_left`.
        """
        legal_moves = list(board.legal_moves)
        if not legal_moves:
            return SearchReport(None, budget=0.0, elapsed=0.0, depth=0, nodes=0, score=0)
        if len(legal_moves) == 1:
            return SearchReport(
                legal_moves[0], budget=0.0, elapsed=0.0, depth=0, nodes=0, score=0
            )

        # Sans pendule (ou avec un temps impose par coup), limites souple et
        # dure se confondent : le bot pense exactement le temps prevu.
        soft = hard = self.time_budget
        if movetime_ms is not None:
            soft = hard = min(self.time_budget, movetime_ms / 1000)
        elif ms_left is not None:
            remaining = ms_left / 1000
            # Une fraction du temps restant, plus l'essentiel de l'increment :
            # il est rendu apres le coup, donc le depenser ne coute rien.
            spend = remaining * self.clock_fraction + _INCREMENT_SHARE * increment_ms / 1000
            # Jamais plus de la moitie du temps restant : en fin de blitz le bot
            # accelere au lieu de tomber au drapeau, meme avec un gros increment.
            hard = min(hard, max(min(spend * _HARD_LIMIT_FACTOR, remaining / 2), 0.05))
            soft = min(max(spend, 0.05), hard)

        # La recherche travaille sur une copie : elle abandonne l'arbre en cours
        # sur _TimeUp sans depiler, et le plateau de l'appelant reste intact.
        now = time.monotonic()
        search = _Search(
            board.copy(),
            deadline=now + hard,
            soft_deadline=now + soft,
            max_depth=self.max_depth,
            use_quiescence=self.use_quiescence,
            evaluate_fn=self.evaluate_fn,
            on_iteration=on_iteration,
        )
        move = search.run() or legal_moves[0]
        return SearchReport(
            move,
            budget=soft,
            elapsed=time.monotonic() - search.started,
            depth=search.depth_reached,
            nodes=search.nodes,
            score=search.score,
            hard_limit=hard,
            extension=search.extension,
        )
