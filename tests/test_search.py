"""搜索与哈希一致性测试。运行：python -m tests.test_search"""

from __future__ import annotations

import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from chess_ai.board import Board
from chess_ai.search import Searcher


def test_mate_in_one():
    board = Board("7k/6pp/8/8/8/8/8/R6K w - - 0 1")
    res = Searcher(time_limit=2.0, max_depth=4).search(board)
    assert board.move_to_san(res.best_move) == "Ra8#", res
    assert res.score > 90000


def test_win_hanging_queen():
    board = Board("4k3/8/8/q7/8/8/8/R3K3 w - - 0 1")
    res = Searcher(time_limit=2.0, max_depth=6).search(board)
    assert board.move_to_san(res.best_move).startswith("Rxa5"), res


def test_hash_and_undo_roundtrip():
    random.seed(1)
    board = Board()
    for _ in range(50):
        legal = board.generate_legal_moves()
        if not legal:
            break
        fen, h = board.fen(), board.hash
        move = random.choice(legal)
        board.move_to_san(move)
        board.make_move(move)
        assert board.hash == board._compute_hash(), "make 后哈希不一致"
        board.unmake_move()
        assert board.fen() == fen and board.hash == h, "unmake 后局面不一致"
        board.make_move(move)


def test_selfplay_no_crash():
    board = Board()
    searcher = Searcher(time_limit=0.2, max_depth=3)
    for _ in range(10):
        result, _ = board.game_result()
        if result:
            break
        res = searcher.search(board)
        assert res.best_move is not None
        assert board.hash == board._compute_hash()
        board.make_move(res.best_move)
    assert board.hash == board._compute_hash()
    # 撤销到底，应回到初始局面
    while board.history:
        board.unmake_move()
    assert board.fen() == Board().fen()


def main():
    tests = [
        test_mate_in_one,
        test_win_hanging_queen,
        test_hash_and_undo_roundtrip,
        test_selfplay_no_crash,
    ]
    for fn in tests:
        fn()
        print(f"[PASS] {fn.__name__}")
    print("ALL PASS")


if __name__ == "__main__":
    main()
