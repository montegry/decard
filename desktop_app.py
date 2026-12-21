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
    ap.add_argument("--diagnostics", action="store_true",
                    help="создать ZIP с журналами и выйти")
    args = ap.parse_args()

    from client_agent import State, collect_diagnostics, start_server

    if args.diagnostics:
        archive = collect_diagnostics()
        try:
            import os
            os.startfile(archive.parent)  # type: ignore[attr-defined]
        except OSError:
            pass
        print(archive)
        return

    httpd = None
    try:
        httpd, port = start_server("127.0.0.1", args.port, args.server)
        t = threading.Thread(target=httpd.serve_forever, daemon=True,
                             name="decard-agent")
        t.start()

        import logging
        import webview  # pywebview: окно поверх Edge WebView2
        logger = logging.getLogger("decard.client")
        logger.info("desktop_window_opening port=%d", port)
        webview.create_window(
            "Decard", f"http://127.0.0.1:{port}/",
            width=1366, height=860, min_size=(960, 640),
            maximized=True)
        webview.start()  # блокирует до закрытия окна
        logger.info("desktop_window_closed")
    except Exception:
        import logging
        logging.getLogger("decard.client").exception("desktop_fatal_error")
        raise
    finally:
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        if State.store:
            State.store.close()


if __name__ == "__main__":
    main()
