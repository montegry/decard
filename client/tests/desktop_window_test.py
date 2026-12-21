# -*- coding: utf-8 -*-
"""Регрессионная проверка параметров нативного окна без запуска WebView."""
from __future__ import annotations

import sys
import types
import unittest
from unittest import mock

import desktop_app


class _Httpd:
    def serve_forever(self):
        return None

    def shutdown(self):
        return None

    def server_close(self):
        return None


class DesktopWindowTest(unittest.TestCase):
    def test_window_starts_maximized_not_fullscreen(self):
        client_agent = types.ModuleType("client_agent")
        client_agent.State = types.SimpleNamespace(store=None)
        client_agent.collect_diagnostics = mock.Mock()
        client_agent.start_server = mock.Mock(return_value=(_Httpd(), 7115))

        webview = types.ModuleType("webview")
        webview.create_window = mock.Mock()
        webview.start = mock.Mock()

        with mock.patch.dict(sys.modules, {
                "client_agent": client_agent, "webview": webview}), \
                mock.patch.object(sys, "argv", ["Decard.exe"]):
            desktop_app.main()

        kwargs = webview.create_window.call_args.kwargs
        self.assertIs(kwargs["maximized"], True)
        self.assertNotEqual(kwargs.get("fullscreen"), True)
        self.assertEqual(kwargs["min_size"], (960, 640))
        webview.start.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
