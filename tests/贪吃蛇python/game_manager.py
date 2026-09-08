"""游戏管理类 - 管理游戏状态、渲染和主循环"""

import curses
from collections import deque
from config import Config
from snake import Snake
from food import Food


class GameManager:
    def __init__(self):
        self.width = Config.WIDTH
        self.height = Config.HEIGHT
        self.food = None
        self.snake = None
        self.score = 0
        self.high_score = 0
        self.speed = Config.INITIAL_SPEED
        self.game_over = False
        self.paused = False
        self.running = False
        self.input_queue = deque()  # 按键缓冲队列

    def setup(self):
        """初始化游戏元素"""
        center_x = self.width // 2 + 1
        center_y = self.height // 2 + 1
        self.snake = Snake(center_x, center_y)
        self.food = Food(self.width, self.height)
        self.food.random_position(self.snake.body.copy())
        self.score = 0
        self.speed = Config.INITIAL_SPEED
        self.game_over = False
        self.paused = False
        self.running = True

    def draw_border(self, stdscr):
        """绘制边框"""
        for i in range(1, self.width - 1):
            try:
                stdscr.addch(0, i, Config.BORDER_CHAR_H)
                stdscr.addch(self.height - 1, i, Config.BORDER_CHAR_H)
            except Exception:
                pass
        for i in range(1, self.height - 1):
            try:
                stdscr.addch(i, 0, Config.BORDER_CHAR_V)
                stdscr.addch(i, self.width - 1, Config.BORDER_CHAR_V)
            except Exception:
                pass
        # 四个角
        corners = [
            (0, 0, Config.BORDER_CHAR_TL),
            (0, self.width - 1, Config.BORDER_CHAR_TR),
            (self.height - 1, 0, Config.BORDER_CHAR_BL),
            (self.height - 1, self.width - 1, Config.BORDER_CHAR_BR),
        ]
        for y, x, ch in corners:
            try:
                stdscr.addch(y, x, ch)
            except Exception:
                pass

    def draw_ui(self, stdscr):
        """绘制UI信息（分数、速度等）"""
        info_text = f" Score: {self.score} | Speed: {self.speed:.3f} "
        high_text = f" High Score: {self.high_score} "
        control_text = " W↑ A↓ S↓ D→ | Space: Pause | R: Restart | Q: Quit "

        start_x = max(0, (self.width - len(info_text)) // 2)
        try:
            stdscr.addstr(0, start_x, info_text)
        except Exception:
            pass

        high_start = max(0, (self.width - len(high_text)) // 2)
        try:
            stdscr.addch(self.height - 3, high_start, ' ')
            stdscr.addstr(self.height - 3, high_start, high_text)
        except Exception:
            pass

        ctrl_start = max(0, (self.width - len(control_text)) // 2)
        try:
            stdscr.addch(self.height - 1, ctrl_start, ' ')
            stdscr.addstr(self.height - 1, ctrl_start, control_text)
        except Exception:
            pass

    def draw_status_message(self, stdscr, message):
        """在屏幕中央显示消息"""
        y = self.height // 2
        x = max(0, (self.width - len(message)) // 2)
        try:
            stdscr.addstr(y, x, message)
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
        if key in (ord(' '), curses.KEY_F5):
            self.paused = not self.paused
            return

        if self.paused or self.game_over:
            return

        # WASD 控制
        if key == ord('w'):
            self.snake.set_direction(0, -1)  # 上
        elif key == ord('s'):
            self.snake.set_direction(0, 1)   # 下
        elif key == ord('a'):
            self.snake.set_direction(-1, 0)  # 左
        elif key == ord('d'):
            self.snake.set_direction(1, 0)   # 右
        # 方向键
        elif key == curses.KEY_UP:
            self.snake.set_direction(0, -1)
        elif key == curses.KEY_DOWN:
            self.snake.set_direction(0, 1)
        elif key == curses.KEY_LEFT:
            self.snake.set_direction(-1, 0)
        elif key == curses.KEY_RIGHT:
            self.snake.set_direction(1, 0)

    def update(self):
        """更新游戏逻辑"""
        if self.game_over or self.paused:
            return

        # 移动蛇
        self.snake.move()

        # 检查是否吃到食物
        head = self.snake.head
        if head == (self.food.x, self.food.y):
            self.snake.grow()
            self.score += 10
            self.speed = max(Config.MIN_SPEED, self.speed - Config.SPEED_INCREMENT)
            # 生成新食物
            self.food.random_position(self.snake.body.copy())
            if self.score > self.high_score:
                self.high_score = self.score

        # 检查碰撞
        self.snake.check_collision(self.width, self.height)
        if not self.snake.alive:
            self.game_over = True

    def render(self, stdscr):
        """渲染一帧"""
        stdscr.clear()
        self.draw_border(stdscr)
        self.food.draw(stdscr)
        self.snake.draw(stdscr)
        self.draw_ui(stdscr)

        if self.paused:
            self.draw_status_message(stdscr, "[ PAUSED - Press Space ]")
        elif self.game_over:
            self.draw_status_message(stdscr, f" GAME OVER! Score: {self.score} | Press R to restart ")

        stdscr.refresh()

    def run_game_loop(self, stdscr):
        """主游戏循环"""
        curses.curs_set(0)       # 隐藏光标
        curses.noecho()          # 不回显输入

        self.setup()

        while self.running:
            # 根据速度设定 getch 超时时间
            stdscr.timeout(int(self.speed * 1000))

            self.render(stdscr)
            self.update()

            # 缓冲所有按键到队列（取最新有效方向）
            self.input_queue.clear()
            while True:
                key = stdscr.getch()
                if key == -1:
                    break
                self.input_queue.append(key)

            # 从队列中反向找最新的有效的方向按键
            for key in reversed(self.input_queue):
                if self.paused or self.game_over:
                    break
                if key in (ord('w'), ord('s'), ord('a'), ord('d'),
                           curses.KEY_UP, curses.KEY_DOWN,
                           curses.KEY_LEFT, curses.KEY_RIGHT):
                    self.handle_input(key)
                    break
                # 其他控制键（q/r/space）仍处理，但不影响方向选择
                if key not in (ord('q'), ord('Q'), ord('r'), ord('R'),
                               ord(' '), curses.KEY_F5):
                    continue
                self.handle_input(key)

            # 根据速度设定 getch 超时时间
            stdscr.timeout(int(self.speed * 1000))

        # 清理
        self.draw_status_message(stdscr, " Thanks for playing! ")
        stdscr.timeout(-1)  # 恢复阻塞
        stdscr.getch()  # 等待任意键退出
