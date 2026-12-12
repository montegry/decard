# -*- coding: utf-8 -*-
"""Тесты ротации, маскирования и серверного диагностического архива."""
from __future__ import annotations

import logging
from pathlib import Path
import tempfile
import unittest
import zipfile

from collect_server_diagnostics import create_server_diagnostics
from log_support import configure_logging


class DiagnosticsTests(unittest.TestCase):
    @staticmethod
    def _close_handlers():
        root = logging.getLogger()
        for handler in list(root.handlers):
            if getattr(handler, "_decard_handler", False):
                root.removeHandler(handler)
                handler.close()

    def tearDown(self):
        self._close_handlers()

    def test_file_log_redacts_secrets(self):
        with tempfile.TemporaryDirectory() as td:
            logger = configure_logging("decard.test", td, "server.log", console=False)
            logger.error("password=supersecret token=abc12345")
            for handler in logging.getLogger().handlers:
                if getattr(handler, "_decard_handler", False):
                    handler.flush()
            text = (Path(td) / "server.log").read_text(encoding="utf-8")
            self.assertNotIn("supersecret", text)
            self.assertNotIn("abc12345", text)
            self.assertIn("[СКРЫТО]", text)
            self._close_handlers()

    def test_server_archive_contains_logs_but_not_database(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            app = root / "app"
            (app / "logs").mkdir(parents=True)
            (app / "db").mkdir()
            (app / "VERSION").write_text("1.0.1\n", encoding="utf-8")
            (app / "logs" / "server.log").write_text(
                "ERROR example\n", encoding="utf-8")
            (app / "db" / "agentcards.db").write_bytes(b"private")
            archive_path = create_server_diagnostics(
                app, root / "out", include_system=False)
            with zipfile.ZipFile(archive_path) as archive:
                names = archive.namelist()
                self.assertIn("logs/server.log", names)
                self.assertIn("server-info.json", names)
                self.assertFalse(any(".db" in name for name in names))


if __name__ == "__main__":
    unittest.main()
