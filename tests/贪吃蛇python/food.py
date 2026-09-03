"""食物类 - 管理食物的位置"""

import random


class Food:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.x = 0
        self.y = 0
        self.random_position()

    def random_position(self, snake_body=None):
        """随机生成食物位置，避免出现在蛇身上"""
        while True:
            x = random.randint(1, self.width - 2)
            y = random.randint(1, self.height - 2)
            if snake_body is None or (x, y) not in snake_body:
                self.x = x
                self.y = y
                break

    def draw(self, stdscr):
        """在屏幕上绘制食物"""
        try:
            stdscr.addch(self.y, self.x, '◆')
        except Exception:
            pass
