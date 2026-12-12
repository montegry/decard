# -*- coding: utf-8 -*-
"""Переход на Decard: локальная коллекция прежней установки сохраняется."""
from __future__ import annotations

import importlib.util
import os
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


class ClientMigrationTest(unittest.TestCase):
    def test_frozen_client_copies_legacy_db_without_deleting_it(self):
        with tempfile.TemporaryDirectory() as td:
            local = Path(td)
            legacy = local / "AgentCards" / "db" / "agentcards.db"
            legacy.parent.mkdir(parents=True)
            with closing(sqlite3.connect(legacy)) as conn:
                conn.execute("CREATE TABLE marker (value TEXT)")
                conn.execute("INSERT INTO marker VALUES ('kept')")
                conn.commit()

            had_frozen = hasattr(sys, "frozen")
            old_frozen = getattr(sys, "frozen", None)
            had_meipass = hasattr(sys, "_MEIPASS")
            old_meipass = getattr(sys, "_MEIPASS", None)
            try:
                sys.frozen = True
                sys._MEIPASS = str(ROOT)
                with patch.dict(os.environ, {"LOCALAPPDATA": str(local)}):
                    spec = importlib.util.spec_from_file_location(
                        "client_agent_migration_test", ROOT / "client_agent.py")
                    module = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(module)
                migrated = local / "Decard" / "db" / "agentcards.db"
                self.assertEqual(module.DB_PATH, migrated)
                with closing(sqlite3.connect(migrated)) as conn:
                    self.assertEqual(conn.execute(
                        "SELECT value FROM marker").fetchone()[0], "kept")
                self.assertTrue(legacy.exists())
            finally:
                if had_frozen:
                    sys.frozen = old_frozen
                else:
                    del sys.frozen
                if had_meipass:
                    sys._MEIPASS = old_meipass
                else:
                    del sys._MEIPASS


if __name__ == "__main__":
    unittest.main()
