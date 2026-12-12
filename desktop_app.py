# -*- coding: utf-8 -*-
"""Decard — настольное приложение Windows (альфа v1.0).

Локальный агент (client_agent.start_server) в фоновом потоке + окно
pywebview (Edge WebView2 — встроен в Windows 10/11), без браузера.
Собирается в exe: PyInstaller Decard.spec + install/windows/setup.iss.

Аргументы: [--server host:port] [--port 7100]
"""
from __future__ import annotations

import argparse
import threading


def main() -> None:
    ap = argparse.ArgumentParser(description="Decard — настольный клиент")
    ap.add_argument("--server", default="",
                    help="адрес игрового сервера host:port")
    ap.add_argument("--port", type=int, default=7100)
    args = ap.parse_args()

    from client_agent import start_server

    httpd, port = start_server("127.0.0.1", args.port, args.server)
    t = threading.Thread(target=httpd.serve_forever, daemon=True,
                         name="decard-agent")
    t.start()

    import webview  # pywebview: окно поверх Edge WebView2
    webview.create_window(
        "Decard", f"http://127.0.0.1:{port}/",
        width=1366, height=860, min_size=(960, 640))
    webview.start()  # блокирует до закрытия окна

    httpd.shutdown()
    httpd.server_close()


if __name__ == "__main__":
    main()
