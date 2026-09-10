"""格子类 - 表示棋盘上的一个单元格"""


class Cell:
    def __init__(self):
        self.value = 0  # 0 表示空格
        self.merged = False  # 本回合是否已合并过
        self.new = False  # 是否新生成的

    def is_empty(self):
        """是否为空格"""
        return self.value == 0

    def clear_flags(self):
        """清除状态标记（每回合开始时调用）"""
        self.merged = False
        self.new = False

    def __repr__(self):
        return str(self.value) if self.value else "."
