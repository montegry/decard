# -*- coding: utf-8 -*-
"""Тесты журналов браузера и клиентского диагностического архива."""
from __future__ import annotations

import json
import logging
from pathlib import Path
import tempfile
import unittest
import zipfile

from client_diagnostics import (
    create_client_diagnostics,
    setup_client_logging,
    write_browser_logs,
)


class ClientDiagnosticsTests(unittest.TestCase):
    @staticmethod
    def _close_handlers():
        root = logging.getLogger()
        for handler in list(root.handlers):
            if getattr(handler, "_decard_handler", False):
                root.removeHandler(handler)
                handler.close()

    def setUp(self):
        self._close_handlers()

    def tearDown(self):
        self._close_handlers()

    def test_browser_entries_are_written(self):
        with tempfile.TemporaryDirectory() as td:
            logger = setup_client_logging(td)
            accepted = write_browser_logs(logger, {"entries": [
                {"level": "error", "message": "Не открылась галерея",
                 "source": "window.error", "stack": "Error: test"},
                {"level": "unknown", "message": "Пропустить"},
                "не объект",
            ]})
            self.assertEqual(accepted, 1)
            for handler in logging.getLogger().handlers:
                handler.flush()
            self._close_handlers()
            text = (Path(td) / "logs" / "client.log").read_text(encoding="utf-8")
            self.assertIn("Не открылась галерея", text)
            self.assertIn("window.error", text)
            self.assertIn("Error: test", text)
            self.assertNotIn("Пропустить", text)

    def test_browser_entries_redact_secrets(self):
        with tempfile.TemporaryDirectory() as td:
            logger = setup_client_logging(td)
            write_browser_logs(logger, {"entries": [{
                "level": "error",
                "message": "password=secret123 token=abc12345",
                "stack": "Authorization: Bearer very-secret-value",
            }]})
            for handler in logging.getLogger().handlers:
                handler.flush()
            self._close_handlers()
            text = (Path(td) / "logs" / "client.log").read_text(encoding="utf-8")
            for secret in ("secret123", "abc12345", "very-secret-value"):
                self.assertNotIn(secret, text)
            self.assertIn("[СКРЫТО]", text)

    def test_invalid_browser_payload_is_rejected(self):
        logger = logging.getLogger("decard.test-client")
        for payload in (None, [], {}, {"entries": "нет"}, {"entries": [{}] * 51}):
            with self.subTest(payload=type(payload).__name__):
                with self.assertRaises(ValueError):
                    write_browser_logs(logger, payload)

    def test_archive_contains_info_and_logs_but_not_database(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data = root / "data"
            (data / "logs").mkdir(parents=True)
            (data / "db").mkdir()
            (data / "VERSION").write_text("1.0.1\n", encoding="utf-8")
            (data / "logs" / "client.log").write_text(
                "ERROR example\n", encoding="utf-8")
            (data / "db" / "agentcards.db").write_bytes(b"private")
            archive_path = create_client_diagnostics(
                data, server_addr="localhost:8765", output_dir=root / "out")
            with zipfile.ZipFile(archive_path) as archive:
                names = archive.namelist()
                self.assertIn("client-info.json", names)
                self.assertIn("logs/client.log", names)
                self.assertFalse(any(".db" in name for name in names))
                info = json.loads(archive.read("client-info.json"))
                self.assertEqual(info["version"], "1.0.1")
                self.assertEqual(info["server"], "localhost:8765")


if __name__ == "__main__":
    unittest.main()
