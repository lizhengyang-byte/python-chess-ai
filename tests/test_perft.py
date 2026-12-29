"""走法生成正确性测试：perft 与已知标准值比对。

运行：python -m tests.test_perft
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from chess_ai.board import Board


def perft(board: Board, depth: int) -> int:
    if depth == 0:
        return 1
    legal = board.generate_legal_moves()
    if depth == 1:
        return len(legal)
    total = 0
    for move in legal:
        board.make_move(move)
        total += perft(board, depth - 1)
        board.unmake_move()
    return total


# 标准测试局面（chessprogramming wiki）
CASES = [
    ("初始局面", "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
     [20, 400, 8902, 197281]),
    ("Kiwipete（易位/吃子/复杂局面）",
     "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
     [48, 2039, 97862, 4085603]),
    ("Position 3（过路兵/钉住）",
     "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
     [14, 191, 2812, 43238, 674624]),
    ("Position 4（升变/易位）",
     "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
     [6, 264, 9467, 422333]),
]


def main():
    ok = True
    for name, fen, expected in CASES:
        board = Board(fen)
        # 只跑到第 4 层，深度 5 耗时较长时跳过
        max_d = len(expected) if name != "Position 3" else len(expected) - 1
        for d in range(1, max_d + 1):
            t0 = time.time()
            got = perft(board, d)
            dt = time.time() - t0
            exp = expected[d - 1]
            status = "PASS" if got == exp else "FAIL"
            if got != exp:
                ok = False
            print(f"[{status}] {name} depth {d}: got {got}, expected {exp}, {dt:.2f}s")
    print("ALL PASS" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
