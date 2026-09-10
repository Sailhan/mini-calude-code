"""游戏配置常量"""


class Config:
    # 棋盘尺寸
    BOARD_SIZE = 4
    # 窗口尺寸
    WIDTH = 60
    HEIGHT = 24
    # 每个格子的显示宽度和高度
    CELL_WIDTH = 8
    CELL_HEIGHT = 3
    # 边框字符
    BORDER_CHAR_H = '─'
    BORDER_CHAR_V = '│'
    BORDER_CHAR_TL = '┌'
    BORDER_CHAR_TR = '┐'
    BORDER_CHAR_BL = '└'
    BORDER_CHAR_BR = '┘'
    BORDER_CHAR_CROSS = '┼'
    BORDER_CHAR_T = '┬'
    BORDER_CHAR_B = '┴'
    BORDER_CHAR_L = '├'
    BORDER_CHAR_R = '┤'
    # 新数字生成概率（生成2的概率）
    SPAWN_PROBABILITY_2 = 0.9
    # 胜利目标值
    WIN_VALUE = 2048
