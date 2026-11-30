#!/usr/bin/env python3
"""启动网页界面：python gui.py

会自动打开浏览器。只监听本机 127.0.0.1，不需要装任何第三方包。
按 Ctrl+C 停止。想改端口改 config.py 的 WEBUI_PORT。
"""
from webui import launch

if __name__ == "__main__":
    launch()
