"""游戏管理类 - 管理游戏状态、渲染和主循环"""

import curses
from board import Board
from config import Config


class GameManager:
    def __init__(self):
        self.board = None
        self.game_over = False
        self.won = False
        self.running = False

    def setup(self):
        """初始化游戏"""
        self.board = Board()
        self.game_over = False
        self.won = False
        self.running = True

    def get_color_pair(self, value):
        """根据数值返回颜色对编号"""
        color_map = {
            0: 0,      # 空格
            2: 1,      # 白色
            4: 2,      # 黄色
            8: 3,      # 绿色
            16: 4,     # 青色
            32: 5,     # 蓝色
            64: 6,     # 紫色
            128: 7,    # 红色
            256: 8,
            512: 9,
            1024: 10,
            2048: 11,
        }
        return color_map.get(value, 11)

    def draw_border(self, stdscr):
        """绘制外边框"""
        h, w = Config.HEIGHT, Config.WIDTH
        for i in range(1, w - 1):
            try:
                stdscr.addch(0, i, Config.BORDER_CHAR_H)
                stdscr.addch(h - 1, i, Config.BORDER_CHAR_H)
            except Exception:
                pass
        for i in range(1, h - 1):
            try:
                stdscr.addch(i, 0, Config.BORDER_CHAR_V)
                stdscr.addch(i, w - 1, Config.BORDER_CHAR_V)
            except Exception:
                pass
        corners = [
            (0, 0, Config.BORDER_CHAR_TL),
            (0, w - 1, Config.BORDER_CHAR_TR),
            (h - 1, 0, Config.BORDER_CHAR_BL),
            (h - 1, w - 1, Config.BORDER_CHAR_BR),
        ]
        for y, x, ch in corners:
            try:
                stdscr.addch(y, x, ch)
            except Exception:
                pass

    def draw_grid(self, stdscr):
        """绘制棋盘网格"""
        size = Config.BOARD_SIZE
        cw = Config.CELL_WIDTH
        ch = Config.CELL_HEIGHT
        start_y = 3
        start_x = (Config.WIDTH - size * (cw + 1) - 1) // 2

        # 绘制网格线
        for r in range(size + 1):
            y = start_y + r * (ch + 1)
            for c in range(size + 1):
                x = start_x + c * (cw + 1)
                try:
                    if r == 0 and c == 0:
                        stdscr.addch(y, x, Config.BORDER_CHAR_TL)
                    elif r == 0 and c == size:
                        stdscr.addch(y, x, Config.BORDER_CHAR_TR)
                    elif r == size and c == 0:
                        stdscr.addch(y, x, Config.BORDER_CHAR_BL)
                    elif r == size and c == size:
                        stdscr.addch(y, x, Config.BORDER_CHAR_BR)
                    elif r == 0:
                        stdscr.addch(y, x, Config.BORDER_CHAR_T)
                    elif r == size:
                        stdscr.addch(y, x, Config.BORDER_CHAR_B)
                    elif c == 0:
                        stdscr.addch(y, x, Config.BORDER_CHAR_L)
                    elif c == size:
                        stdscr.addch(y, x, Config.BORDER_CHAR_R)
                    else:
                        stdscr.addch(y, x, Config.BORDER_CHAR_CROSS)
                except Exception:
                    pass
            # 横线
            for c in range(size):
                x = start_x + c * (cw + 1) + 1
                try:
                    for i in range(cw):
                        stdscr.addch(y, x + i, Config.BORDER_CHAR_H)
                except Exception:
                    pass

        # 竖线
        for r in range(size):
            y = start_y + r * (ch + 1) + 1
            for c in range(size + 1):
                x = start_x + c * (cw + 1)
                try:
                    for i in range(ch):
                        stdscr.addch(y + i, x, Config.BORDER_CHAR_V)
                except Exception:
                    pass

        # 填充数字
        for r in range(size):
            for c in range(size):
                cell = self.board.grid[r][c]
                y = start_y + r * (ch + 1) + 1
                x = start_x + c * (cw + 1) + 1
                val_str = str(cell.value) if cell.value else ""
                color = self.get_color_pair(cell.value)
                # 居中显示
                text_x = x + (cw - len(val_str)) // 2
                text_y = y + ch // 2
                try:
                    if cell.value:
                        stdscr.addstr(text_y, text_x, val_str,
                                      curses.color_pair(color) | curses.A_BOLD)
                    else:
                        stdscr.addstr(text_y, text_x, " " * cw)
                except Exception:
                    pass

    def draw_ui(self, stdscr):
        """绘制UI信息"""
        score_text = f" Score: {self.board.score} "
        max_text = f" Max: {self.board.get_max_value()} "
        control_text = " ↑↓←→/WASD: Move | R: Restart | Q: Quit "

        try:
            stdscr.addstr(1, 2, score_text, curses.A_BOLD)
            stdscr.addstr(1, Config.WIDTH - len(max_text) - 2, max_text, curses.A_BOLD)
            ctrl_start = max(0, (Config.WIDTH - len(control_text)) // 2)
            stdscr.addstr(Config.HEIGHT - 2, ctrl_start, control_text)
        except Exception:
            pass

    def draw_status_message(self, stdscr, message):
        """在屏幕中央显示消息"""
        y = Config.HEIGHT // 2
        x = max(0, (Config.WIDTH - len(message)) // 2)
        try:
            stdscr.addstr(y, x, message, curses.A_BOLD)
            stdscr.refresh()
        except Exception:
            pass

    def handle_input(self, key):
        """处理键盘输入"""
        if key in (ord('q'), ord('Q')):
            self.running = False
            return
        if key in (ord('r'), ord('R')):
            self.setup()
            return

        if self.game_over:
            return

        moved = False
        # 方向键
        if key == curses.KEY_UP or key == ord('w'):
            moved = self.board.move_up()
        elif key == curses.KEY_DOWN or key == ord('s'):
            moved = self.board.move_down()
        elif key == curses.KEY_LEFT or key == ord('a'):
            moved = self.board.move_left()
        elif key == curses.KEY_RIGHT or key == ord('d'):
            moved = self.board.move_right()

        if moved:
            self.board.spawn_random()
            if not self.board.can_move():
                self.game_over = True
            if self.board.has_won() and not self.won:
                self.won = True

    def render(self, stdscr):
        """渲染一帧"""
        stdscr.clear()
        self.draw_border(stdscr)
        self.draw_grid(stdscr)
        self.draw_ui(stdscr)

        if self.game_over:
            self.draw_status_message(stdscr, " GAME OVER! Press R to restart ")
        elif self.won:
            self.draw_status_message(stdscr, " YOU WIN! Press R to restart ")

        stdscr.refresh()

    def run_game_loop(self, stdscr):
        """主游戏循环"""
        curses.curs_set(0)
        curses.noecho()
        stdscr.timeout(-1)  # 阻塞等待输入

        # 初始化颜色
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_WHITE, -1)    # 2
        curses.init_pair(2, curses.COLOR_YELLOW, -1)   # 4
        curses.init_pair(3, curses.COLOR_GREEN, -1)    # 8
        curses.init_pair(4, curses.COLOR_CYAN, -1)     # 16
        curses.init_pair(5, curses.COLOR_BLUE, -1)     # 32
        curses.init_pair(6, curses.COLOR_MAGENTA, -1)  # 64
        curses.init_pair(7, curses.COLOR_RED, -1)      # 128
        curses.init_pair(8, curses.COLOR_WHITE, curses.COLOR_YELLOW)   # 256
        curses.init_pair(9, curses.COLOR_WHITE, curses.COLOR_GREEN)    # 512
        curses.init_pair(10, curses.COLOR_WHITE, curses.COLOR_BLUE)    # 1024
        curses.init_pair(11, curses.COLOR_WHITE, curses.COLOR_RED)     # 2048+

        self.setup()

        while self.running:
            self.render(stdscr)
            key = stdscr.getch()
            self.handle_input(key)

        self.draw_status_message(stdscr, " Thanks for playing! ")
        stdscr.getch()
