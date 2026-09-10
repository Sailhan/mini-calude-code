"""2048 游戏 - 主入口文件"""

import curses
from game_manager import GameManager


def main(stdscr):
    """curses 主函数"""
    gm = GameManager()
    gm.run_game_loop(stdscr)


if __name__ == "__main__":
    curses.wrapper(main)
