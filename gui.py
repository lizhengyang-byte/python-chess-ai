#!/usr/bin/env python3
"""国际象棋人机对弈图形界面（tkinter）。

用法：
    python gui.py                # 执白
    python gui.py --color b      # 执黑
    python gui.py --level 4      # 最强难度
"""

from __future__ import annotations

import argparse
import queue
import threading
import tkinter as tk

from chess_ai.board import Board, START_FEN
from main import LEVELS, make_searcher

SQ = 76  # 格子像素
MARGIN = 28

LIGHT = "#f0d9b5"
DARK = "#b58863"
SEL_COLOR = "#f7ec74"
MOVE_COLOR = "#a9c97e"
LAST_COLOR = "#e8c46a"

GLYPH = {"K": "♔", "Q": "♕", "R": "♖", "B": "♗", "N": "♘", "P": "♙",
         "k": "♚", "q": "♛", "r": "♜", "b": "♝", "n": "♞", "p": "♟"}


class ChessGUI:
    def __init__(self, root: tk.Tk, color: str = "w", level: int = 3, fen: str | None = None):
        self.root = root
        self.root.title("Python 国际象棋 AI")
        self.root.resizable(False, False)

        self.start_fen = fen or START_FEN
        self.player_color = color
        self.level = level
        self.board = Board(self.start_fen)

        self.selected = None
        self.targets = []
        self.last_move = None
        self.thinking = False
        self.game_over = False
        self.generation = 0
        self.flipped = color == "b"
        self.sans = []
        self.queue: queue.Queue = queue.Queue()

        self._build_ui()
        self._redraw()
        self.root.after(80, self._poll)

        if self.board.turn != self.player_color:
            self._start_ai()

    # ------------------------------------------------------------ 界面搭建
    def _build_ui(self):
        top = tk.Frame(self.root)
        top.pack(side=tk.TOP, fill=tk.X, padx=8, pady=6)

        tk.Button(top, text="新局", command=self._new_game).pack(side=tk.LEFT)
        tk.Button(top, text="悔棋", command=self._undo).pack(side=tk.LEFT, padx=4)
        tk.Button(top, text="翻转", command=self._flip).pack(side=tk.LEFT)

        tk.Label(top, text="难度").pack(side=tk.LEFT, padx=(12, 2))
        self.level_var = tk.StringVar(value=f"{self.level} - {LEVELS[self.level]['label']}")
        opt = tk.OptionMenu(top, self.level_var,
                            *[f"{k} - {v['label']}" for k, v in LEVELS.items()],
                            command=self._set_level)
        opt.pack(side=tk.LEFT)

        self.status = tk.Label(self.root, text="", anchor="w", font=("", 11))
        self.status.pack(side=tk.TOP, fill=tk.X, padx=10, pady=(0, 4))

        size = SQ * 8 + MARGIN * 2
        self.canvas = tk.Canvas(self.root, width=size, height=size, bg="#333333",
                                highlightthickness=0)
        self.canvas.pack(padx=8, pady=(0, 4))
        self.canvas.bind("<Button-1>", self._on_click)

        self.moves_text = tk.Text(self.root, width=60, height=6, font=("Courier", 10))
        self.moves_text.pack(padx=8, pady=(0, 8), fill=tk.X)

    # ------------------------------------------------------------ 绘制
    def _cell_origin(self, sq: int):
        r, f = divmod(sq, 8)
        if self.flipped:
            d = r
            c = 7 - f
        else:
            d = 7 - r
            c = f
        return MARGIN + c * SQ, MARGIN + d * SQ

    def _square_at(self, x: int, y: int):
        c = (x - MARGIN) // SQ
        d = (y - MARGIN) // SQ
        if not (0 <= c < 8 and 0 <= d < 8):
            return None
        if self.flipped:
            r, f = d, 7 - c
        else:
            r, f = 7 - d, c
        return r * 8 + f

    def _redraw(self):
        cv = self.canvas
        cv.delete("all")
        size = SQ * 8 + MARGIN * 2
        for d in range(8):
            for c in range(8):
                if self.flipped:
                    r, f = d, 7 - c
                else:
                    r, f = 7 - d, c
                sq = r * 8 + f
                x0 = MARGIN + c * SQ
                y0 = MARGIN + d * SQ
                light = (r + f) % 2 == 1
                color = LIGHT if light else DARK
                if sq == self.selected:
                    color = SEL_COLOR
                elif sq in self.targets:
                    color = MOVE_COLOR
                elif self.last_move and sq in (self.last_move[0], self.last_move[1]):
                    color = LAST_COLOR
                cv.create_rectangle(x0, y0, x0 + SQ, y0 + SQ, fill=color, outline="")

                p = self.board.board[sq]
                if p != ".":
                    cx, cy = x0 + SQ / 2, y0 + SQ / 2
                    font = ("DejaVu Sans", int(SQ * 0.62))
                    if p.isupper():
                        cv.create_text(cx, cy, text=GLYPH[p], font=font, fill="#1c1c1c")
                    else:
                        # 黑子加浅色描边阴影，保证在深色格上也有足够对比
                        cv.create_text(cx + 1.5, cy + 1.5, text=GLYPH[p], font=font, fill="#f4f4f4")
                        cv.create_text(cx, cy, text=GLYPH[p], font=font, fill="#1c1c1c")

                # 目标格小圆点
                if sq in self.targets:
                    cv.create_oval(x0 + SQ / 2 - 6, y0 + SQ / 2 - 6,
                                   x0 + SQ / 2 + 6, y0 + SQ / 2 + 6,
                                   fill="#3b5d2b", outline="")

        # 边框字母数字
        for i in range(8):
            # 底部文件字母
            ch = "hgfedcba"[i] if self.flipped else "abcdefgh"[i]
            cv.create_text(MARGIN + i * SQ + SQ / 2, size - MARGIN / 2, text=ch,
                           fill="#dddddd", font=("", 10))
            # 左侧行号
            rank = str(i + 1) if self.flipped else str(8 - i)
            cv.create_text(MARGIN / 2, MARGIN + i * SQ + SQ / 2, text=rank,
                           fill="#dddddd", font=("", 10))

    def _set_status(self, extra: str = ""):
        turn = "白方" if self.board.turn == "w" else "黑方"
        mine = "（你）" if self.board.turn == self.player_color else "（AI）"
        text = f"轮到：{turn}{mine}"
        if self.thinking:
            text = "AI 思考中……"
        if self.game_over:
            text = self.result_text
        if extra:
            text += f"   {extra}"
        self.status.config(text=text)

    # ------------------------------------------------------------ 交互
    def _on_click(self, event):
        if self.thinking or self.game_over:
            return
        if self.board.turn != self.player_color:
            return
        sq = self._square_at(event.x, event.y)
        if sq is None:
            return
        p = self.board.board[sq]

        if self.selected is not None:
            moves = [m for m in self.board.generate_legal_moves()
                     if m[0] == self.selected and m[1] == sq]
            if moves:
                self._play_player_move(moves)
                return

        if p != "." and (p.isupper() == (self.player_color == "w")):
            self.selected = sq
            self.targets = [m[1] for m in self.board.generate_legal_moves() if m[0] == sq]
            self._redraw()
        else:
            self.selected = None
            self.targets = []
            self._redraw()

    def _play_player_move(self, moves):
        if len(moves) == 1:
            self._commit(moves[0])
            return
        # 兵升变：弹窗选择
        self._ask_promotion(moves)

    def _ask_promotion(self, moves):
        dlg = tk.Toplevel(self.root)
        dlg.title("升变")
        dlg.transient(self.root)
        dlg.grab_set()
        tk.Label(dlg, text="选择升变棋子").pack(padx=12, pady=(10, 4))
        frame = tk.Frame(dlg)
        frame.pack(padx=12, pady=(0, 10))
        names = [("q", "后 ♕"), ("r", "车 ♖"), ("b", "象 ♗"), ("n", "马 ♘")]
        for code, label in names:
            def choose(c=code):
                dlg.destroy()
                for m in moves:
                    if m[2] == c:
                        self._commit(m)
                        break
            tk.Button(frame, text=label, width=7, command=choose).pack(side=tk.LEFT, padx=3)

    def _commit(self, move):
        san = self.board.move_to_san(move)
        self.board.make_move(move)
        self.sans.append(san)
        self.last_move = (move[0], move[1])
        self.selected = None
        self.targets = []
        self._update_moves_text()
        self._redraw()
        if self._check_game_over():
            return
        self._set_status()
        if self.board.turn != self.player_color:
            self._start_ai()

    def _update_moves_text(self):
        self.moves_text.delete("1.0", tk.END)
        parts = []
        for i in range(0, len(self.sans), 2):
            num = i // 2 + 1
            white = self.sans[i]
            black = self.sans[i + 1] if i + 1 < len(self.sans) else ""
            parts.append(f"{num:>3}. {white:<8} {black}")
        self.moves_text.insert("1.0", "\n".join(parts))
        self.moves_text.see(tk.END)

    def _check_game_over(self) -> bool:
        result, reason = self.board.game_result()
        if result is None:
            return False
        self.game_over = True
        if result == "1-0":
            self.result_text = f"对局结束：白方胜（{reason}）"
        elif result == "0-1":
            self.result_text = f"对局结束：黑方胜（{reason}）"
        else:
            self.result_text = f"对局结束：和棋（{reason}）"
        self._set_status()
        return True

    # ------------------------------------------------------------ AI 线程
    def _start_ai(self):
        self.thinking = True
        self._set_status()
        self.generation += 1
        gen = self.generation
        fen = self.board.fen()
        level = self.level

        def worker():
            b = Board(fen)
            s = make_searcher(level)
            res = s.search(b)
            self.queue.put((gen, fen, res))

        threading.Thread(target=worker, daemon=True).start()

    def _poll(self):
        try:
            gen, fen, res = self.queue.get_nowait()
        except queue.Empty:
            self.root.after(80, self._poll)
            return

        if gen == self.generation and self.thinking and not self.game_over:
            self.thinking = False
            move = res.best_move
            if move is not None:
                san = self.board.move_to_san(move)
                self.board.make_move(move)
                self.sans.append(san)
                self.last_move = (move[0], move[1])
                self._update_moves_text()
                self._redraw()
                if not self._check_game_over():
                    self._set_status(
                        f"AI：{san}  评估 {res.score_text}  深度 {res.depth}  "
                        f"节点 {res.nodes}  {res.elapsed:.2f}s")
            else:
                self._check_game_over()
        self.root.after(80, self._poll)

    # ------------------------------------------------------------ 按钮
    def _new_game(self):
        self.generation += 1
        self.thinking = False
        self.game_over = False
        self.board = Board(self.start_fen)
        self.selected = None
        self.targets = []
        self.last_move = None
        self.sans = []
        self._update_moves_text()
        self._redraw()
        self._set_status()
        if self.board.turn != self.player_color:
            self._start_ai()

    def _undo(self):
        if self.thinking or not self.board.history:
            return
        # 退回到玩家该走的位置
        steps = 0
        while self.board.history and steps < 2:
            self.board.unmake_move()
            if self.sans:
                self.sans.pop()
            steps += 1
            if self.board.turn == self.player_color:
                break
        self.generation += 1
        self.thinking = False
        self.game_over = False
        self.selected = None
        self.targets = []
        self.last_move = (self.board.history[-1][0][0], self.board.history[-1][0][1]) if self.board.history else None
        self._update_moves_text()
        self._redraw()
        self._set_status()

    def _flip(self):
        self.flipped = not self.flipped
        self._redraw()

    def _set_level(self, choice: str):
        self.level = int(choice.split(" ")[0])


def main(argv=None):
    parser = argparse.ArgumentParser(description="Python 国际象棋 AI 图形界面")
    parser.add_argument("--color", choices=["w", "b"], default="w", help="玩家执棋颜色")
    parser.add_argument("--level", type=int, choices=[1, 2, 3, 4], default=3, help="难度 1-4")
    parser.add_argument("--fen", default=None, help="自定义初始局面")
    args = parser.parse_args(argv)

    root = tk.Tk()
    ChessGUI(root, color=args.color, level=args.level, fen=args.fen)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
