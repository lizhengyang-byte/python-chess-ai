"""搜索：迭代加深 + Negamax + Alpha-Beta 剪枝 + 置换表 + 静止搜索 + 走法排序。"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field

from .board import Board, CASTLE, EN_PASSANT, PROMOTION
from .eval import PIECE_VALUES, evaluate

MATE = 100000
MATE_BOUND = 90000
INF = 10**9
MAX_PLY = 128

TT_EXACT, TT_LOWER, TT_UPPER = 0, 1, 2


class TimeUp(Exception):
    pass


@dataclass
class SearchResult:
    best_move: tuple | None
    score: int                 # 当前行棋方视角，单位厘兵
    depth: int                 # 完成的最大深度
    nodes: int
    elapsed: float
    pv: list = field(default_factory=list)

    @property
    def score_text(self) -> str:
        if self.score > MATE_BOUND:
            return f"+M{-self.score + MATE}"
        if self.score < -MATE_BOUND:
            return f"-M{self.score + MATE}"
        return f"{self.score / 100:+.2f}"


class Searcher:
    def __init__(self, time_limit: float = 2.0, max_depth: int = 64, tt_size: int = 300000):
        self.time_limit = time_limit
        self.max_depth = max_depth
        self.tt_size = tt_size
        self.tt = {}
        self.killers = [[None, None] for _ in range(MAX_PLY)]
        self.history = {}
        self.pv = [[] for _ in range(MAX_PLY + 2)]
        self.nodes = 0
        self.deadline = 0.0

    # ------------------------------------------------------------------ 入口
    def search(self, board: Board) -> SearchResult:
        start = time.time()
        self.nodes = 0
        self.deadline = start + self.time_limit
        self.tt.clear()
        self.history.clear()
        self.killers = [[None, None] for _ in range(MAX_PLY)]
        self.pv = [[] for _ in range(MAX_PLY + 2)]

        root_moves = board.generate_legal_moves()
        if not root_moves:
            return SearchResult(None, 0, 0, 0, 0.0, [])

        best_move = root_moves[0]
        best_score = 0
        completed_depth = 0
        pv = []

        for depth in range(1, self.max_depth + 1):
            try:
                score, move, line = self._search_root(board, depth)
            except TimeUp:
                break
            if move is not None:
                best_move, best_score = move, score
                pv = line
                completed_depth = depth
            if abs(score) > MATE_BOUND:
                break
            if time.time() - start > self.time_limit * 0.5:
                break

        return SearchResult(best_move, best_score, completed_depth,
                            self.nodes, time.time() - start, pv)

    # 根节点
    def _search_root(self, board: Board, depth: int):
        moves = self._order_moves(board, board.generate_legal_moves(), 0, None)
        alpha, beta = -INF, INF
        best_score = -INF
        best_move = None
        best_line = []
        for m in moves:
            board.make_move(m)
            try:
                score = -self._negamax(board, depth - 1, -beta, -alpha, 1)
            finally:
                board.unmake_move()
            if score > best_score:
                best_score = score
                best_move = m
                best_line = [m] + self.pv[1]
            if score > alpha:
                alpha = score
        return best_score, best_move, best_line

    # ------------------------------------------------------------ 主搜索
    def _negamax(self, board: Board, depth: int, alpha: int, beta: int, ply: int) -> int:
        self.nodes += 1
        if not (self.nodes & 1023) and time.time() > self.deadline:
            raise TimeUp
        self.pv[ply] = []
        if ply >= MAX_PLY - 2:
            return self._eval_for_side(board)

        if ply > 0:
            if board.is_repetition(2) or board.halfmove >= 100 or board.is_insufficient_material():
                return 0

        in_check = board.in_check()
        if in_check:
            depth += 1  # 将军延伸

        if depth <= 0:
            return self._quiescence(board, alpha, beta, ply)

        key = board.hash
        entry = self.tt.get(key)
        tt_move = None
        alpha_orig = alpha
        if entry is not None:
            e_depth, e_score, e_flag, e_move = entry
            tt_move = e_move
            if e_depth >= depth and ply > 0:
                score = self._from_tt(e_score, ply)
                if e_flag == TT_EXACT:
                    return score
                if e_flag == TT_LOWER and score > alpha:
                    alpha = score
                elif e_flag == TT_UPPER and score < beta:
                    beta = score
                if alpha >= beta:
                    return score

        legal = board.generate_legal_moves()
        if not legal:
            if in_check:
                return -MATE + ply
            return 0

        moves = self._order_moves(board, legal, ply, tt_move)
        best_score = -INF
        best_move = None

        for m in moves:
            board.make_move(m)
            try:
                score = -self._negamax(board, depth - 1, -beta, -alpha, ply + 1)
            finally:
                board.unmake_move()

            if score > best_score:
                best_score = score
                best_move = m
            if score > alpha:
                alpha = score
                self.pv[ply] = [m] + self.pv[ply + 1]
            if alpha >= beta:
                if not self._is_tactical(board, m):
                    if self.killers[ply][0] != m:
                        self.killers[ply][1] = self.killers[ply][0]
                        self.killers[ply][0] = m
                    self.history[m] = self.history.get(m, 0) + depth * depth
                break

        if best_score <= alpha_orig:
            flag = TT_UPPER
        elif best_score >= beta:
            flag = TT_LOWER
        else:
            flag = TT_EXACT
        if len(self.tt) < self.tt_size or key in self.tt:
            self.tt[key] = (depth, self._to_tt(best_score, ply), flag, best_move)
        return best_score

    # ------------------------------------------------------------ 静止搜索
    def _quiescence(self, board: Board, alpha: int, beta: int, ply: int) -> int:
        self.nodes += 1
        if not (self.nodes & 1023) and time.time() > self.deadline:
            raise TimeUp
        if ply >= MAX_PLY - 2:
            return self._eval_for_side(board)

        in_check = board.in_check()
        if not in_check:
            stand_pat = self._eval_for_side(board)
            if stand_pat >= beta:
                return beta
            if stand_pat > alpha:
                alpha = stand_pat

        legal = board.generate_legal_moves()
        if not legal:
            if in_check:
                return -MATE + ply
            return 0

        if in_check:
            candidates = legal
        else:
            candidates = [m for m in legal if self._is_tactical(board, m)]

        candidates = self._order_moves(board, candidates, 0, None)
        for m in candidates:
            board.make_move(m)
            try:
                score = -self._quiescence(board, -beta, -alpha, ply + 1)
            finally:
                board.unmake_move()
            if score >= beta:
                return beta
            if score > alpha:
                alpha = score
        return alpha

    # ------------------------------------------------------------ 工具函数
    def _eval_for_side(self, board: Board) -> int:
        score = evaluate(board)
        return score if board.turn == "w" else -score

    @staticmethod
    def _is_tactical(board: Board, move) -> bool:
        frm, to, promo, flag = move
        return board.board[to] != "." or flag == EN_PASSANT or flag == PROMOTION

    @staticmethod
    def _to_tt(score: int, ply: int) -> int:
        if score > MATE_BOUND:
            return score + ply
        if score < -MATE_BOUND:
            return score - ply
        return score

    @staticmethod
    def _from_tt(score: int, ply: int) -> int:
        if score > MATE_BOUND:
            return score - ply
        if score < -MATE_BOUND:
            return score + ply
        return score

    def _order_moves(self, board: Board, moves, ply: int, tt_move):
        board_arr = board.board
        killers = self.killers[ply] if ply < MAX_PLY else (None, None)
        history = self.history

        def key(m):
            if tt_move is not None and m == tt_move:
                return 10 ** 8
            frm, to, promo, flag = m
            victim = board_arr[to]
            mover = board_arr[frm]
            if victim != ".":
                return 10 ** 7 + PIECE_VALUES[victim.upper()] * 16 - PIECE_VALUES[mover.upper()]
            if flag == EN_PASSANT:
                return 10 ** 7 + 100 * 16 - 100
            if flag == PROMOTION:
                return 10 ** 7 - 1000 + PIECE_VALUES[promo.upper()]
            if m == killers[0]:
                return 9 * 10 ** 6
            if m == killers[1]:
                return 8 * 10 ** 6
            return history.get(m, 0)

        return sorted(moves, key=key, reverse=True)
