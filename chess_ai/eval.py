"""局面静态评估：子力价值 + 位置分值表 + 常用棋形修正，返回白方视角分值（厘兵）。"""

from __future__ import annotations

PIECE_VALUES = {"P": 100, "N": 320, "B": 330, "R": 500, "Q": 900, "K": 0}


def _table(rows):
    """rows 为从第 8 行到第 1 行的 8x8 表，转成 sq(0=a1) 索引的一维表。"""
    out = [0] * 64
    for i, row in enumerate(rows):
        r = 7 - i
        for f in range(8):
            out[r * 8 + f] = row[f]
    return out


PAWN_TABLE = _table([
    [0, 0, 0, 0, 0, 0, 0, 0],
    [50, 50, 50, 50, 50, 50, 50, 50],
    [10, 10, 20, 30, 30, 20, 10, 10],
    [5, 5, 10, 25, 25, 10, 5, 5],
    [0, 0, 0, 20, 20, 0, 0, 0],
    [5, -5, -10, 0, 0, -10, -5, 5],
    [5, 10, 10, -20, -20, 10, 10, 5],
    [0, 0, 0, 0, 0, 0, 0, 0],
])

KNIGHT_TABLE = _table([
    [-50, -40, -30, -30, -30, -30, -40, -50],
    [-40, -20, 0, 0, 0, 0, -20, -40],
    [-30, 0, 10, 15, 15, 10, 0, -30],
    [-30, 5, 15, 20, 20, 15, 5, -30],
    [-30, 0, 15, 20, 20, 15, 0, -30],
    [-30, 5, 10, 15, 15, 10, 5, -30],
    [-40, -20, 0, 5, 5, 0, -20, -40],
    [-50, -40, -30, -30, -30, -30, -40, -50],
])

BISHOP_TABLE = _table([
    [-20, -10, -10, -10, -10, -10, -10, -20],
    [-10, 0, 0, 0, 0, 0, 0, -10],
    [-10, 0, 5, 10, 10, 5, 0, -10],
    [-10, 5, 5, 10, 10, 5, 5, -10],
    [-10, 0, 10, 10, 10, 10, 0, -10],
    [-10, 10, 10, 10, 10, 10, 10, -10],
    [-10, 5, 0, 0, 0, 0, 5, -10],
    [-20, -10, -10, -10, -10, -10, -10, -20],
])

ROOK_TABLE = _table([
    [0, 0, 0, 0, 0, 0, 0, 0],
    [5, 10, 10, 10, 10, 10, 10, 5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [0, 0, 0, 5, 5, 0, 0, 0],
])

QUEEN_TABLE = _table([
    [-20, -10, -10, -5, -5, -10, -10, -20],
    [-10, 0, 0, 0, 0, 0, 0, -10],
    [-10, 0, 5, 5, 5, 5, 0, -10],
    [-5, 0, 5, 5, 5, 5, 0, -5],
    [0, 0, 5, 5, 5, 5, 0, -5],
    [-10, 5, 5, 5, 5, 5, 0, -10],
    [-10, 0, 5, 0, 0, 0, 0, -10],
    [-20, -10, -10, -5, -5, -10, -10, -20],
])

KING_MID_TABLE = _table([
    [-30, -40, -40, -50, -50, -40, -40, -30],
    [-30, -40, -40, -50, -50, -40, -40, -30],
    [-30, -40, -40, -50, -50, -40, -40, -30],
    [-30, -40, -40, -50, -50, -40, -40, -30],
    [-20, -30, -30, -40, -40, -30, -30, -20],
    [-10, -20, -20, -20, -20, -20, -20, -10],
    [20, 20, 0, 0, 0, 0, 20, 20],
    [20, 30, 10, 0, 0, 10, 30, 20],
])

KING_END_TABLE = _table([
    [-50, -40, -30, -20, -20, -30, -40, -50],
    [-30, -20, -10, 0, 0, -10, -20, -30],
    [-30, -10, 20, 30, 30, 20, -10, -30],
    [-30, -10, 30, 40, 40, 30, -10, -30],
    [-30, -10, 30, 40, 40, 30, -10, -30],
    [-30, -10, 20, 30, 30, 20, -10, -30],
    [-30, -30, 0, 0, 0, 0, -30, -30],
    [-50, -30, -30, -30, -30, -30, -30, -50],
])

TABLES = {
    "P": PAWN_TABLE, "N": KNIGHT_TABLE, "B": BISHOP_TABLE,
    "R": ROOK_TABLE, "Q": QUEEN_TABLE, "K": KING_MID_TABLE,
}

# 兵到达第几横线（0 起始 rank）的升变期望奖励
PASSED_PAWN_BONUS = [0, 10, 20, 35, 60, 100, 150, 0]


def evaluate(board) -> int:
    """白方视角分值，正数利好白方。"""
    squares = board.board

    # 统计子力与阶段
    counts = {"P": 0, "N": 0, "B": 0, "R": 0, "Q": 0, "K": 0}
    bishops = {"w": 0, "b": 0}
    pawn_files = {"w": [0] * 8, "b": [0] * 8}
    pawn_ranks = {"w": [[] for _ in range(8)], "b": [[] for _ in range(8)]}
    score = 0

    for sq, p in enumerate(squares):
        if p == ".":
            continue
        up = p.upper()
        white = p.isupper()
        idx = sq if white else sq ^ 56
        counts[up] += 1
        val = PIECE_VALUES[up] + TABLES[up][idx]
        if up == "B":
            bishops["w" if white else "b"] += 1
        if up == "P":
            f = sq & 7
            pawn_files["w" if white else "b"][f] += 1
            pawn_ranks["w" if white else "b"][f].append(sq >> 3)
        score += val if white else -val

    # 双象加分
    if bishops["w"] >= 2:
        score += 35
    if bishops["b"] >= 2:
        score -= 35

    # 兵形：叠兵惩罚、通路兵奖励
    for color in ("w", "b"):
        sign = 1 if color == "w" else -1
        files = pawn_files[color]
        ranks_by_file = pawn_ranks[color]
        enemy_files = pawn_files["b" if color == "w" else "w"]
        enemy_ranks = pawn_ranks["b" if color == "w" else "w"]
        for f in range(8):
            n = files[f]
            if n > 1:
                score -= sign * 12 * (n - 1)
            for r in ranks_by_file[f]:
                passed = True
                for ef in (f - 1, f, f + 1):
                    if 0 <= ef < 8:
                        for er in enemy_ranks[ef]:
                            if (color == "w" and er > r) or (color == "b" and er < r):
                                passed = False
                                break
                    if not passed:
                        break
                if passed:
                    idx = (r if color == "w" else 7 - r)
                    score += sign * PASSED_PAWN_BONUS[min(idx, 7)]

    # 残局阶段切换王表：非兵子力总和较少时改用残局王表
    non_pawn = sum(PIECE_VALUES[k] * counts[k] for k in ("N", "B", "R", "Q"))
    if non_pawn <= 1300:
        for sq, p in enumerate(squares):
            if p == "K":
                score += KING_END_TABLE[sq] - KING_MID_TABLE[sq]
            elif p == "k":
                score -= KING_END_TABLE[sq ^ 56] - KING_MID_TABLE[sq ^ 56]

    return score