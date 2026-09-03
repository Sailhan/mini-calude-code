"""游戏配置常量"""


class Config:
    # 窗口尺寸
    WIDTH = 80
    HEIGHT = 25
    # 边框颜色字符
    BORDER_CHAR_H = '─'
    BORDER_CHAR_V = '│'
    BORDER_CHAR_TL = '┌'
    BORDER_CHAR_TR = '┐'
    BORDER_CHAR_BL = '└'
    BORDER_CHAR_BR = '┘'
    # 速度（秒/帧）
    INITIAL_SPEED = 0.15
    MIN_SPEED = 0.05
    SPEED_INCREMENT = 0.005
