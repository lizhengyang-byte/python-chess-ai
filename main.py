#!/usr/bin/env python3
"""国际象棋人机对弈控制台程序。

用法示例：
    python main.py                       # 执白，AI 每步 2 秒
    python main.py --color b --time 3    # 执黑
    python main.py --depth 3 --ascii     # 限制搜索深度、用 ASCII 棋子
"""

from __future__ import annotations

import argparse
import sys

from chess_ai.board import Board, CASTLE, FILES, RANKS, square_name
from chess_ai.search import Searcher

HELP_TEXT = """\
操作命令：
  输入走法        如 e2e4、g1f3、e7e8q（升变）、O-O（王车易位）
  undo            悔棋，退回自己上一手
  hint            让 AI 给当前局面算一步建议
  level N         设置难度 1-4
  fen             显示当前 FEN
  board           重绘棋盘
  help            显示本帮助
  quit / exit     退出
"""

LEVELS = {
    1: dict(time_limit=0.3, max_depth=2, label="入门（深度 2）"),
    2: dict(time_limit=1.0, max_depth=4, label="普通（0.3~1 秒）"),
    3: dict(time_limit=2.5, max_depth=64, label="较强（2.5 秒）"),
    4: dict(time_limit=6.0, max_depth=64, label="最强（6 秒）"),
}


def print_board(board: Board, ascii_mode: bool = False):
    print()
    print(board.ascii(unicode=not ascii_mode))
    print(f"  轮到：{'白方' if board.turn == 'w' else '黑方'}"
          f"  |  FEN: {board.fen()}")
    print()


def make_searcher(level: int) -> Searcher:
    cfg = LEVELS[level]
    return Searcher(time_limit=cfg["time_limit"], max_depth=cfg["max_depth"])


def ai_move(board: Board, searcher: Searcher, verbose: bool = True):
    """让 AI 走一步并返回 (走法, 结果对象)。"""
    result = searcher.search(board)
    move = result.best_move
    if move is None:
        return None, result
    if verbose:
        san = board.move_to_san(move)
        pv_san = []
        tmp = board
        # 逐手生成 PV 的 SAN 展示（仅作展示，不改动实际棋盘）
        made = 0
        for m in result.pv[:6]:
            if m is None:
                break
            try:
                pv_san.append(tmp.move_to_san(m))
                tmp.make_move(m)
                made += 1
            except Exception:
                break
        for _ in range(made):
            tmp.unmake_move()
        print(f"AI 走：{san}  ({board.move_to_uci(move)})"
              f"  评估 {result.score_text}  深度 {result.depth}"
              f"  节点 {result.nodes}  用时 {result.elapsed:.2f}s")
        if pv_san:
            print(f"  预计变化：{' '.join(pv_san)}")
    board.make_move(move)
    return move, result


def announce_result(board: Board):
    result, reason = board.game_result()
    if result is None:
        return False
    if result == "1-0":
        print(f"对局结束：白方胜（{reason}）")
    elif result == "0-1":
        print(f"对局结束：黑方胜（{reason}）")
    else:
        print(f"对局结束：和棋（{reason}）")
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description="Python 国际象棋 AI 人机对弈")
    parser.add_argument("--color", choices=["w", "b"], default="w",
                        help="玩家执棋颜色，默认白方 w")
    parser.add_argument("--time", type=float, default=2.0,
                        help="AI 每步思考时间上限（秒），默认 2.0")
    parser.add_argument("--depth", type=int, default=64,
                        help="AI 最大搜索深度，默认不限制（由时间控制）")
    parser.add_argument("--level", type=int, choices=[1, 2, 3, 4], default=None,
                        help="直接指定难度 1-4，覆盖 --time/--depth")
    parser.add_argument("--fen", default=None, help="自定义初始局面 FEN")
    parser.add_argument("--ascii", action="store_true", help="用 ASCII 字母显示棋子")
    parser.add_argument("--no-unicode", action="store_true", help="同 --ascii")
    args = parser.parse_args(argv)
    ascii_mode = args.ascii or args.no_unicode

    board = Board(args.fen)
    level = args.level if args.level else 3 if args.time >= 2.0 else 2
    if args.level is None:
        searcher = Searcher(time_limit=args.time, max_depth=args.depth)
    else:
        searcher = make_searcher(level)

    print("=" * 56)
    print(" Python 国际象棋  —  你 vs AI")
    print(f" 你执{'白' if args.color == 'w' else '黑'}，"
          f"AI 每步限时 {searcher.time_limit:.1f}s，最大深度 {searcher.max_depth}")
    print("=" * 56)
    print(HELP_TEXT)

    # 玩家执黑时 AI 先行
    if board.turn != args.color:
        announce_result(board)
        move, _ = ai_move(board, searcher)
        if announce_result(board):
            return 0

    while True:
        if board.turn == args.color:
            print_board(board, ascii_mode)
            try:
                text = input("你的走法> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n已退出。")
                return 0
            if not text:
                continue
            cmd = text.lower()
            if cmd in ("quit", "exit", "q"):
                print("已退出。")
                return 0
            if cmd in ("help", "h", "?"):
                print(HELP_TEXT)
                continue
            if cmd in ("board", "show"):
                continue
            if cmd == "fen":
                print(board.fen())
                continue
            if cmd == "undo":
                if len(board.history) >= 2:
                    board.unmake_move()
                    board.unmake_move()
                    print("已悔棋，轮到你走。")
                else:
                    print("没有可悔的棋。")
                continue
            if cmd == "hint":
                hint_searcher = make_searcher(max(level, 3))
                hint_searcher.time_limit = 2.0
                res = hint_searcher.search(board)
                if res.best_move:
                    print(f"建议走法：{board.move_to_san(res.best_move)}"
                          f"（{board.move_to_uci(res.best_move)}）  评估 {res.score_text}")
                continue
            if cmd.startswith("level"):
                parts = cmd.split()
                if len(parts) == 2 and parts[1].isdigit() and int(parts[1]) in LEVELS:
                    level = int(parts[1])
                    searcher = make_searcher(level)
                    print(f"难度已切换为 {LEVELS[level]['label']}")
                else:
                    print("用法：level 1|2|3|4")
                continue

            move = board.parse_uci(text)
            if move is None:
                print("无效或不合法的走法，请输入例如 e2e4、g1f3、O-O，或输入 help。")
                continue
            san = board.move_to_san(move)
            board.make_move(move)
            print(f"你走：{san}  ({board.move_to_uci(move)})")
        else:
            print_board(board, ascii_mode)

        if announce_result(board):
            print_board(board, ascii_mode)
            return 0

        if board.turn != args.color:
            print("AI 思考中……")
            move, _ = ai_move(board, searcher)
            if move is None:
                announce_result(board)
                return 0
            if announce_result(board):
                print_board(board, ascii_mode)
                return 0


if __name__ == "__main__":
    sys.exit(main())
