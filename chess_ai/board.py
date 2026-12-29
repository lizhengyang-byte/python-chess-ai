"""棋盘状态表示、FEN 解析、走法生成与执行。

坐标约定：格子索引 sq = rank * 8 + file，rank=0 对应第 1 行，file=0 对应 a 列。
a1=0，h1=7，a8=56，h8=63。
棋子用字符表示：白方 P N B R Q K，黑方 p n b r q k，空格为 '.'。
"""

from __future__ import annotations

import random
import re

FILES = "abcdefgh"
RANKS = "12345678"

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

# 走法标志
NORMAL, DOUBLE_PUSH, EN_PASSANT, CASTLE, PROMOTION = 0, 1, 2, 3, 4

# 易位权限位掩码
WK, WQ, BK, BQ = 1, 2, 4, 8

KNIGHT_OFFSETS = ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2))
KING_OFFSETS = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))
BISHOP_DIRS = ((1, 1), (1, -1), (-1, 1), (-1, -1))
ROOK_DIRS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _build_tables():
    knight = [[] for _ in range(64)]
    king = [[] for _ in range(64)]
    bishop = [[] for _ in range(64)]
    rook = [[] for _ in range(64)]
    for sq in range(64):
        r, f = divmod(sq, 8)
        for dr, df in KNIGHT_OFFSETS:
            nr, nf = r + dr, f + df
            if 0 <= nr < 8 and 0 <= nf < 8:
                knight[sq].append(nr * 8 + nf)
        for dr, df in KING_OFFSETS:
            nr, nf = r + dr, f + df
            if 0 <= nr < 8 and 0 <= nf < 8:
                king[sq].append(nr * 8 + nf)
        for dirs, table in ((BISHOP_DIRS, bishop), (ROOK_DIRS, rook)):
            for dr, df in dirs:
                ray = []
                nr, nf = r + dr, f + df
                while 0 <= nr < 8 and 0 <= nf < 8:
                    ray.append(nr * 8 + nf)
                    nr += dr
                    nf += df
                table[sq].append(ray)
    return knight, king, bishop, rook


KNIGHT_MOVES, KING_MOVES, BISHOP_RAYS, ROOK_RAYS = _build_tables()


def _build_pawn_attacks():
    """PAWN_ATTACKS[color][sq] = 该颜色兵从 sq 出发能攻击到的格子。"""
    table = {"w": [[] for _ in range(64)], "b": [[] for _ in range(64)]}
    for sq in range(64):
        r, f = divmod(sq, 8)
        for color, dr in (("w", 1), ("b", -1)):
            nr = r + dr
            if 0 <= nr < 8:
                if f > 0:
                    table[color][sq].append(nr * 8 + f - 1)
                if f < 7:
                    table[color][sq].append(nr * 8 + f + 1)
    return table


PAWN_ATTACKS = _build_pawn_attacks()


def square_name(sq):
    return FILES[sq & 7] + RANKS[sq >> 3]


def parse_square(name):
    return (int(name[1]) - 1) * 8 + FILES.index(name[0])


def is_white(piece):
    return piece != "." and piece.isupper()


# ---------------------------------------------------------------------------
# Zobrist 哈希
# ---------------------------------------------------------------------------
_rng = random.Random(0xC0FFEE)
Z_PIECE = {p: [_rng.getrandbits(64) for _ in range(64)] for p in "PNBRQKpnbrqk"}
Z_SIDE = _rng.getrandbits(64)
Z_CASTLE = [_rng.getrandbits(64) for _ in range(16)]
Z_EP = [_rng.getrandbits(64) for _ in range(8)]


class Board:
    """可变棋盘，支持 make/unmake 与合法走法生成。"""

    def __init__(self, fen: str | None = None):
        self.board = ["."] * 64
        self.turn = "w"
        self.castling = 0
        self.ep = -1
        self.halfmove = 0
        self.fullmove = 1
        self.hash = 0
        self.history = []      # 撤销栈
        self.key_history = []  # 每个局面（走子后）的哈希，用于重复局面判断
        self.set_fen(fen or START_FEN)

    # ------------------------------------------------------------------ FEN
    def set_fen(self, fen: str):
        parts = fen.strip().split()
        if len(parts) < 4:
            raise ValueError(f"非法 FEN: {fen!r}")
        rows = parts[0].split("/")
        if len(rows) != 8:
            raise ValueError(f"非法 FEN 棋盘段: {parts[0]!r}")
        board = ["."] * 64
        for i, row in enumerate(rows):
            r = 7 - i
            f = 0
            for ch in row:
                if ch.isdigit():
                    f += int(ch)
                else:
                    if ch not in "PNBRQKpnbrqk" or f > 7:
                        raise ValueError(f"非法 FEN 棋子: {ch!r}")
                    board[r * 8 + f] = ch
                    f += 1
            if f != 8:
                raise ValueError(f"FEN 第 {8 - i} 行格子数不为 8")
        self.board = board
        self.turn = parts[1] if parts[1] in ("w", "b") else "w"
        castling = 0
        rights = parts[2]
        if "K" in rights:
            castling |= WK
        if "Q" in rights:
            castling |= WQ
        if "k" in rights:
            castling |= BK
        if "q" in rights:
            castling |= BQ
        self.castling = castling
        self.ep = -1 if parts[3] == "-" else parse_square(parts[3])
        self.halfmove = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0
        self.fullmove = int(parts[5]) if len(parts) > 5 and parts[5].isdigit() else 1
        self.history = []
        self.key_history = []
        self.hash = self._compute_hash()
        self.key_history.append(self.hash)

    def fen(self) -> str:
        rows = []
        for r in range(7, -1, -1):
            empty = 0
            row = ""
            for f in range(8):
                p = self.board[r * 8 + f]
                if p == ".":
                    empty += 1
                else:
                    if empty:
                        row += str(empty)
                        empty = 0
                    row += p
            if empty:
                row += str(empty)
            rows.append(row)
        rights = ""
        if self.castling & WK:
            rights += "K"
        if self.castling & WQ:
            rights += "Q"
        if self.castling & BK:
            rights += "k"
        if self.castling & BQ:
            rights += "q"
        rights = rights or "-"
        ep = square_name(self.ep) if self.ep >= 0 else "-"
        return f"{'/'.join(rows)} {self.turn} {rights} {ep} {self.halfmove} {self.fullmove}"

    def _compute_hash(self) -> int:
        h = 0
        for sq, p in enumerate(self.board):
            if p != ".":
                h ^= Z_PIECE[p][sq]
        if self.turn == "b":
            h ^= Z_SIDE
        h ^= Z_CASTLE[self.castling]
        if self.ep >= 0:
            h ^= Z_EP[self.ep & 7]
        return h

    # ------------------------------------------------------------ 攻击检测
    def is_attacked(self, sq: int, by_white: bool) -> bool:
        """sq 是否被 by_white 一方攻击。"""
        board = self.board
        # 兵
        for t in PAWN_ATTACKS["b" if by_white else "w"][sq]:
            if board[t] == ("P" if by_white else "p"):
                return True
        # 马
        for t in KNIGHT_MOVES[sq]:
            if board[t] == ("N" if by_white else "n"):
                return True
        # 王
        for t in KING_MOVES[sq]:
            if board[t] == ("K" if by_white else "k"):
                return True
        # 车 / 后（直线）
        rook = "R" if by_white else "r"
        queen = "Q" if by_white else "q"
        for ray in ROOK_RAYS[sq]:
            for t in ray:
                p = board[t]
                if p != ".":
                    if p == rook or p == queen:
                        return True
                    break
        # 象 / 后（斜线）
        bishop = "B" if by_white else "b"
        for ray in BISHOP_RAYS[sq]:
            for t in ray:
                p = board[t]
                if p != ".":
                    if p == bishop or p == queen:
                        return True
                    break
        return False

    def king_square(self, white: bool) -> int:
        target = "K" if white else "k"
        board = self.board
        for sq in range(64):
            if board[sq] == target:
                return sq
        return -1

    def in_check(self, color: str | None = None) -> bool:
        if color is None:
            color = self.turn
        white = color == "w"
        ks = self.king_square(white)
        if ks < 0:
            return False
        return self.is_attacked(ks, not white)

    # ------------------------------------------------------------ 走法生成
    def generate_pseudo_moves(self):
        board = self.board
        color = self.turn
        white = color == "w"
        moves = []

        def enemy(p):
            return p != "." and (p.isupper() != white)

        def own(p):
            return p != "." and (p.isupper() == white)

        # 兵
        step = 8 if white else -8
        start_rank = 1 if white else 6
        promo_rank = 7 if white else 0
        pawn = "P" if white else "p"
        for sq in range(64):
            if board[sq] != pawn:
                continue
            one = sq + step
            if 0 <= one < 64 and board[one] == ".":
                if (one >> 3) == promo_rank:
                    for pr in "qrbn":
                        moves.append((sq, one, pr, PROMOTION))
                else:
                    moves.append((sq, one, "", NORMAL))
                    if (sq >> 3) == start_rank:
                        two = one + step
                        if 0 <= two < 64 and board[two] == ".":
                            moves.append((sq, two, "", DOUBLE_PUSH))
            for tsq in PAWN_ATTACKS[color][sq]:
                tp = board[tsq]
                if enemy(tp):
                    if (tsq >> 3) == promo_rank:
                        for pr in "qrbn":
                            moves.append((sq, tsq, pr, PROMOTION))
                    else:
                        moves.append((sq, tsq, "", NORMAL))
                elif tsq == self.ep:
                    moves.append((sq, tsq, "", EN_PASSANT))

        # 马、王、滑行棋子
        knight_ch = "N" if white else "n"
        king_ch = "K" if white else "k"
        bishop_ch = "B" if white else "b"
        rook_ch = "R" if white else "r"
        queen_ch = "Q" if white else "q"
        for sq in range(64):
            p = board[sq]
            if p == "." or p.isupper() != white:
                continue
            if p == knight_ch:
                for t in KNIGHT_MOVES[sq]:
                    tp = board[t]
                    if tp == "." or enemy(tp):
                        moves.append((sq, t, "", NORMAL))
            elif p == king_ch:
                for t in KING_MOVES[sq]:
                    tp = board[t]
                    if tp == "." or enemy(tp):
                        moves.append((sq, t, "", NORMAL))
            elif p == bishop_ch or p == queen_ch:
                for ray in BISHOP_RAYS[sq]:
                    for t in ray:
                        tp = board[t]
                        if tp == ".":
                            moves.append((sq, t, "", NORMAL))
                        else:
                            if enemy(tp):
                                moves.append((sq, t, "", NORMAL))
                            break
            if p == rook_ch or p == queen_ch:
                for ray in ROOK_RAYS[sq]:
                    for t in ray:
                        tp = board[t]
                        if tp == ".":
                            moves.append((sq, t, "", NORMAL))
                        else:
                            if enemy(tp):
                                moves.append((sq, t, "", NORMAL))
                            break

        # 王车易位
        if white:
            if (self.castling & WK and board[4] == "K" and board[7] == "R"
                    and board[5] == "." and board[6] == "."
                    and not self.is_attacked(4, False)
                    and not self.is_attacked(5, False)
                    and not self.is_attacked(6, False)):
                moves.append((4, 6, "", CASTLE))
            if (self.castling & WQ and board[4] == "K" and board[0] == "R"
                    and board[1] == "." and board[2] == "." and board[3] == "."
                    and not self.is_attacked(4, False)
                    and not self.is_attacked(3, False)
                    and not self.is_attacked(2, False)):
                moves.append((4, 2, "", CASTLE))
        else:
            if (self.castling & BK and board[60] == "k" and board[63] == "r"
                    and board[61] == "." and board[62] == "."
                    and not self.is_attacked(60, True)
                    and not self.is_attacked(61, True)
                    and not self.is_attacked(62, True)):
                moves.append((60, 62, "", CASTLE))
            if (self.castling & BQ and board[60] == "k" and board[56] == "r"
                    and board[57] == "." and board[58] == "." and board[59] == "."
                    and not self.is_attacked(60, True)
                    and not self.is_attacked(59, True)
                    and not self.is_attacked(58, True)):
                moves.append((60, 58, "", CASTLE))
        return moves

    def generate_legal_moves(self):
        """生成全部合法走法（过滤掉走后己方王被将军的走法）。"""
        legal = []
        white = self.turn == "w"
        for move in self.generate_pseudo_moves():
            self.make_move(move)
            if not self.is_attacked(self.king_square(white), not white):
                legal.append(move)
            self.unmake_move()
        return legal

    # ------------------------------------------------------------ 执行/撤销
    def make_move(self, move):
        frm, to, promo, flag = move
        board = self.board
        piece = board[frm]
        white = piece.isupper()
        color = "w" if white else "b"
        captured = ""
        cap_sq = -1
        rook_move = None

        saved_castling = self.castling
        saved_ep = self.ep
        saved_half = self.halfmove
        saved_hash = self.hash

        # 吃子（含过路兵）
        if flag == EN_PASSANT:
            cap_sq = to - 8 if white else to + 8
            captured = board[cap_sq]
            board[cap_sq] = "."
            self.hash ^= Z_PIECE[captured][cap_sq]
        elif flag != CASTLE:
            captured = board[to]
            cap_sq = to
            if captured != ".":
                self.hash ^= Z_PIECE[captured][to]

        # 移动棋子
        board[frm] = "."
        placed = piece
        if flag == PROMOTION:
            placed = promo.upper() if white else promo
        board[to] = placed
        self.hash ^= Z_PIECE[piece][frm] ^ Z_PIECE[placed][to]

        # 王车易位时同步移动车
        if flag == CASTLE:
            r = to >> 3
            if (to & 7) == 6:
                rf, rt = r * 8 + 7, r * 8 + 5
            else:
                rf, rt = r * 8 + 0, r * 8 + 3
            rook = board[rf]
            board[rf] = "."
            board[rt] = rook
            self.hash ^= Z_PIECE[rook][rf] ^ Z_PIECE[rook][rt]
            rook_move = (rf, rt)

        # 易位权限
        rights = self.castling
        if piece == "K":
            rights &= ~(WK | WQ)
        elif piece == "k":
            rights &= ~(BK | BQ)
        if frm == 7 or to == 7:
            rights &= ~WK
        if frm == 0 or to == 0:
            rights &= ~WQ
        if frm == 63 or to == 63:
            rights &= ~BK
        if frm == 56 or to == 56:
            rights &= ~BQ
        if rights != self.castling:
            self.hash ^= Z_CASTLE[self.castling] ^ Z_CASTLE[rights]
            self.castling = rights

        # 过路兵格
        new_ep = (frm + to) >> 1 if flag == DOUBLE_PUSH else -1
        if self.ep >= 0:
            self.hash ^= Z_EP[self.ep & 7]
        if new_ep >= 0:
            self.hash ^= Z_EP[new_ep & 7]
        self.ep = new_ep

        # 半回合计数
        if piece in "Pp" or captured != "":
            self.halfmove = 0
        else:
            self.halfmove += 1

        # 轮换
        self.turn = "b" if white else "w"
        self.hash ^= Z_SIDE
        if not white:
            self.fullmove += 1

        self.history.append((move, piece, captured, cap_sq, saved_castling,
                             saved_ep, saved_half, saved_hash, rook_move))
        self.key_history.append(self.hash)

        # 升变吃子时 captured 可能位于 to，已被覆盖，撤销依赖 cap_sq
        return

    def unmake_move(self):
        if not self.history:
            raise IndexError("没有可撤销的走法")
        (move, piece, captured, cap_sq, saved_castling,
         saved_ep, saved_half, saved_hash, rook_move) = self.history.pop()
        frm, to, promo, flag = move
        board = self.board
        board[to] = "."
        board[frm] = piece
        if flag == CASTLE:
            rf, rt = rook_move
            board[rf] = board[rt]
            board[rt] = "."
        if captured:
            board[cap_sq] = captured
        self.castling = saved_castling
        self.ep = saved_ep
        self.halfmove = saved_half
        self.hash = saved_hash
        self.turn = "b" if self.turn == "w" else "w"
        if self.turn == "b":
            # 撤销的是黑方走的那一步
            self.fullmove -= 1
        self.key_history.pop()

    # ------------------------------------------------------------ 终局判定
    def is_repetition(self, times: int = 3) -> bool:
        """当前局面（含当前）在历史中出现次数 >= times。"""
        return self.key_history.count(self.hash) >= times

    def is_insufficient_material(self) -> bool:
        pieces = [(sq, p) for sq, p in enumerate(self.board) if p != "."]
        non_kings = [(sq, p) for sq, p in pieces if p.upper() != "K"]
        if not non_kings:
            return True
        if len(non_kings) == 1:
            return non_kings[0][1].upper() in "NB"
        if len(non_kings) == 2:
            (s1, p1), (s2, p2) = non_kings
            if p1.upper() == "B" and p2.upper() == "B":
                c1 = (s1 >> 3) + (s1 & 7) & 1
                c2 = (s2 >> 3) + (s2 & 7) & 1
                return c1 == c2
        return False

    def game_result(self, check_legal: bool = True):
        """返回 (结果, 说明)。未结束返回 (None, None)。

        结果取值：'1-0' 白胜，'0-1' 黑胜，'1/2-1/2' 和棋。
        """
        if check_legal:
            legal = self.generate_legal_moves()
            if not legal:
                if self.in_check():
                    winner = "0-1" if self.turn == "w" else "1-0"
                    return winner, "将杀"
                return "1/2-1/2", "逼和"
        if self.halfmove >= 100:
            return "1/2-1/2", "五十回合规则"
        if self.is_repetition(3):
            return "1/2-1/2", "三次重复局面"
        if self.is_insufficient_material():
            return "1/2-1/2", "子力不足"
        return None, None

    # ------------------------------------------------------------ 表示
    def move_to_uci(self, move) -> str:
        frm, to, promo, flag = move
        s = square_name(frm) + square_name(to)
        if promo:
            s += promo
        return s

    def move_to_san(self, move) -> str:
        frm, to, promo, flag = move
        if flag == CASTLE:
            san = "O-O" if (to & 7) == 6 else "O-O-O"
        else:
            piece = self.board[frm].upper()
            if piece == "P":
                san = ""
                if self.board[to] != "." or flag == EN_PASSANT:
                    san += FILES[frm & 7] + "x"
                san += square_name(to)
                if promo:
                    san += "=" + promo.upper()
            elif piece == "K":
                san = "K" + ("x" if self.board[to] != "." else "") + square_name(to)
            else:
                others = []
                for m in self.generate_legal_moves():
                    if m[0] != frm and m[1] == to and self.board[m[0]] == self.board[frm]:
                        others.append(m)
                san = piece
                if others:
                    same_file = any((m[0] & 7) == (frm & 7) for m in others)
                    same_rank = any((m[0] >> 3) == (frm >> 3) for m in others)
                    if not same_file:
                        san += FILES[frm & 7]
                    elif not same_rank:
                        san += RANKS[frm >> 3]
                    else:
                        san += square_name(frm)
                if self.board[to] != ".":
                    san += "x"
                san += square_name(to)
        self.make_move(move)
        if self.in_check():
            san += "#" if not self.generate_legal_moves() else "+"
        self.unmake_move()
        return san

    def ascii(self, unicode: bool = True) -> str:
        if unicode:
            glyph = {"K": "♔", "Q": "♕", "R": "♖", "B": "♗", "N": "♘", "P": "♙",
                     "k": "♚", "q": "♛", "r": "♜", "b": "♝", "n": "♞", "p": "♟"}
            empty = "·"
        else:
            glyph = {p: p for p in "KQRBNPkqrbnp"}
            empty = "."
        lines = []
        for r in range(7, -1, -1):
            cells = []
            for f in range(8):
                p = self.board[r * 8 + f]
                cells.append(glyph[p] if p != "." else empty)
            lines.append(f"{r + 1} " + " ".join(cells))
        lines.append("  a b c d e f g h")
        return "\n".join(lines)

    # ------------------------------------------------------------ 输入解析
    def parse_uci(self, text: str):
        """把 'e2e4'、'e7e8q'、'O-O' 等输入解析为合法走法，找不到返回 None。"""
        t = text.strip().replace(" ", "")
        if not t:
            return None
        if t.lower() in ("o-o", "0-0"):
            for m in self.generate_legal_moves():
                if m[3] == CASTLE and (m[1] & 7) == 6:
                    return m
            return None
        if t.lower() in ("o-o-o", "0-0-0"):
            for m in self.generate_legal_moves():
                if m[3] == CASTLE and (m[1] & 7) == 2:
                    return m
            return None
        m = re.match(r"^([a-h][1-8])[-x]?([a-h][1-8])([qrbnQRBN])?$", t)
        if not m:
            return None
        frm = parse_square(m.group(1))
        to = parse_square(m.group(2))
        promo = (m.group(3) or "").lower()
        candidates = []
        for mv in self.generate_legal_moves():
            if mv[0] == frm and mv[1] == to:
                candidates.append(mv)
        if not candidates:
            return None
        if promo:
            for mv in candidates:
                if mv[2] == promo:
                    return mv
            return None
        # 用户未写升变字母时默认升后
        for mv in candidates:
            if mv[3] == PROMOTION:
                if mv[2] == "q":
                    return mv
            else:
                return mv
        return candidates[0]
