"""贪吃蛇游戏 - 主入口文件"""

import curses
from game_manager import GameManager


def main(stdscr):
    """curses 主函数"""
    # 设置颜色
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_GREEN, -1)   # 蛇身
    curses.init_pair(2, curses.COLOR_RED, -1)      # 头部
    curses.init_pair(3, curses.COLOR_YELLOW, -1)   # 食物
    curses.init_pair(4, curses.COLOR_WHITE, -1)    # 文字
    curses.init_pair(5, curses.COLOR_CYAN, -1)     # 边框

    gm = GameManager()
    gm.run_game_loop(stdscr)


if __name__ == "__main__":
    curses.wrapper(main)
