"""启动本地服务器并自动在浏览器中打开贪吃蛇游戏。

用法:
    python serve.py          # 默认端口 8000
    python serve.py 8080     # 指定端口
"""
import http.server
import functools
import os
import sys
import threading
import webbrowser

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
DIRECTORY = os.path.dirname(os.path.abspath(__file__))

handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=DIRECTORY)

with http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler) as httpd:
    url = f"http://127.0.0.1:{PORT}/"
    print(f"服务器已启动: {url}  (按 Ctrl+C 停止)")
    threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
