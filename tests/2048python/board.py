"""棋盘类 - 管理 4x4 格子，实现移动合并逻辑"""

import random
from cell import Cell
from config import Config


class Board:
    def __init__(self):
        self.size = Config.BOARD_SIZE
        self.grid = [[Cell() for _ in range(self.size)] for _ in range(self.size)]
        self.score = 0
        self.spawn_random()
        self.spawn_random()

    def clear_flags(self):
        """清除所有格子的状态标记"""
        for row in self.grid:
            for cell in row:
                cell.clear_flags()

    def spawn_random(self):
        """在随机空位生成新数字（90%为2，10%为4）"""
        empty_cells = [(r, c) for r in range(self.size) for c in range(self.size)
                       if self.grid[r][c].is_empty()]
        if not empty_cells:
            return False
        r, c = random.choice(empty_cells)
        cell = self.grid[r][c]
        cell.value = 2 if random.random() < Config.SPAWN_PROBABILITY_2 else 4
        cell.new = True
        return True

    def _merge_line(self, line):
        """
        合并一行/列（向左合并）
        返回 (合并后的列表, 本行得分)
        """
        # 1. 移除空格
        values = [c.value for c in line if not c.is_empty()]
        # 2. 合并相同数字
        merged = []
        score = 0
        i = 0
        while i < len(values):
            if i + 1 < len(values) and values[i] == values[i + 1]:
                merged_val = values[i] * 2
                merged.append(merged_val)
                score += merged_val
                i += 2
            else:
                merged.append(values[i])
                i += 1
        # 3. 补零
        merged.extend([0] * (self.size - len(merged)))
        return merged, score

    def _apply_line(self, line, merged_values):
        """将合并后的值应用到格子上"""
        for i, val in enumerate(merged_values):
            line[i].value = val

    def move_left(self):
        """向左移动"""
        self.clear_flags()
        total_score = 0
        moved = False
        for r in range(self.size):
            row = self.grid[r]
            original = [c.value for c in row]
            merged, score = self._merge_line(row)
            if merged != original:
                moved = True
            self._apply_line(row, merged)
            total_score += score
        self.score += total_score
        return moved

    def move_right(self):
        """向右移动"""
        self.clear_flags()
        total_score = 0
        moved = False
        for r in range(self.size):
            row = self.grid[r]
            original = [c.value for c in row]
            # 反转后按左移处理，再反转回来
            reversed_row = list(reversed(row))
            merged, score = self._merge_line(reversed_row)
            merged = list(reversed(merged))
            if merged != original:
                moved = True
            self._apply_line(row, merged)
            total_score += score
        self.score += total_score
        return moved

    def move_up(self):
        """向上移动"""
        self.clear_flags()
        total_score = 0
        moved = False
        for c in range(self.size):
            col = [self.grid[r][c] for r in range(self.size)]
            original = [cell.value for cell in col]
            merged, score = self._merge_line(col)
            if merged != original:
                moved = True
            for r, val in enumerate(merged):
                self.grid[r][c].value = val
            total_score += score
        self.score += total_score
        return moved

    def move_down(self):
        """向下移动"""
        self.clear_flags()
        total_score = 0
        moved = False
        for c in range(self.size):
            col = [self.grid[r][c] for r in range(self.size)]
            original = [cell.value for cell in col]
            reversed_col = list(reversed(col))
            merged, score = self._merge_line(reversed_col)
            merged = list(reversed(merged))
            if merged != original:
                moved = True
            for r, val in enumerate(merged):
                self.grid[r][c].value = val
            total_score += score
        self.score += total_score
        return moved

    def can_move(self):
        """检查是否还能移动"""
        # 有空格则可以移动
        for row in self.grid:
            for cell in row:
                if cell.is_empty():
                    return True
        # 检查相邻是否有相同数字
        for r in range(self.size):
            for c in range(self.size):
                val = self.grid[r][c].value
                if r + 1 < self.size and self.grid[r + 1][c].value == val:
                    return True
                if c + 1 < self.size and self.grid[r][c + 1].value == val:
                    return True
        return False

    def has_won(self):
        """检查是否达成胜利条件"""
        for row in self.grid:
            for cell in row:
                if cell.value >= Config.WIN_VALUE:
                    return True
        return False

    def get_max_value(self):
        """获取当前最大值"""
        max_val = 0
        for row in self.grid:
            for cell in row:
                max_val = max(max_val, cell.value)
        return max_val
