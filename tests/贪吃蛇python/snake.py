"""蛇类 - 管理蛇的位置、方向和移动"""


class Snake:
    def __init__(self, start_x, start_y):
        # 蛇的身体，每个元素是一个坐标元组 (x, y)
        self.body = [(start_x, start_y), (start_x - 1, start_y), (start_x - 2, start_y)]
        # 初始方向：向右
        self.direction = (1, 0)
        # 下一个方向（防止快速按键导致自撞）
        self.next_direction = (1, 0)
        self.growing = False
        self.alive = True

    @property
    def head(self):
        return self.body[0]

    @property
    def length(self):
        return len(self.body)

    def set_direction(self, dx, dy):
        """设置移动方向，防止反向移动"""
        # 不能直接掉头
        if self.direction[0] + dx == 0 and self.direction[1] + dy == 0:
            return
        self.next_direction = (dx, dy)

    def move(self):
        """移动蛇，返回是否吃到食物"""
        self.direction = self.next_direction
        head_x, head_y = self.head
        new_head = (head_x + self.direction[0], head_y + self.direction[1])

        # 插入新头部
        self.body.insert(0, new_head)

        if not self.growing:
            # 如果没有成长，移除尾部
            self.body.pop()
        else:
            self.growing = False

    def grow(self):
        """标记蛇需要生长"""
        self.growing = True

    def check_collision(self, width, height):
        """检查是否撞到墙壁或自己"""
        new_head = self.body[0]

        # 撞墙检测
        hx, hy = new_head
        if hx < 1 or hx >= width - 1 or hy < 1 or hy >= height - 1:
            self.alive = False
            return True

        # 撞自己检测（只检查身体部分，不包含头部）
        for i in range(1, len(self.body)):
            if self.body[i] == new_head:
                self.alive = False
                return True

        return False

    def draw(self, stdscr):
        """在屏幕上绘制蛇"""
        for i, (bx, by) in enumerate(self.body):
            if i == 0:
                ch = '█'  # 头部
            else:
                ch = '●'  # 身体
            try:
                stdscr.addch(by, bx, ch)
            except Exception:
                pass

    def reset(self, start_x, start_y):
        """重置蛇"""
        self.body = [(start_x, start_y), (start_x - 1, start_y), (start_x - 2, start_y)]
        self.direction = (1, 0)
        self.next_direction = (1, 0)
        self.growing = False
        self.alive = True
