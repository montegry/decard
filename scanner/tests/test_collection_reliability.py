# Транзакционная замена коллекции и сохранение всех источников (R3).
from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scanner.sync import CollectionStore  # noqa: E402


def entry(source_id="github", origin="one.json", card_id=24):
    return {"kind": "mcp", "source_id": source_id, "card_id": card_id,
            "display_name": source_id, "origin": origin, "via": "alias"}


class CollectionTransactionTest(unittest.TestCase):
    def test_duplicates_merge_without_losing_origins(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CollectionStore(Path(tmp) / "collection.db")
            try:
                store.replace_all([
                    entry(origin="one.json"),
                    entry(origin="two.json"),
                    entry("fetch", "three.json", 23),
                ])
                loaded = store.load()
                self.assertEqual(len(loaded), 2)
                github = next(m for m in loaded if m["source_id"] == "github")
                self.assertEqual(github["origins"], ["one.json", "two.json"])
                self.assertEqual(github["origin"], "one.json")
            finally:
                store.close()

    def test_failed_replace_restores_previous_snapshot_and_closes_transaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CollectionStore(Path(tmp) / "collection.db")
            try:
                store.replace_all([entry(origin="old.json")])
                store._conn.execute("""
                    CREATE TRIGGER reject_fetch BEFORE INSERT ON collection
                    WHEN NEW.source_id = 'fetch'
                    BEGIN SELECT RAISE(ABORT, 'injected insert failure'); END
                """)
                store._conn.commit()
                with self.assertRaises(sqlite3.IntegrityError):
                    store.replace_all([
                        entry(origin="new.json"),
                        entry("fetch", "fetch.json", 23),
                    ])
                self.assertFalse(store._conn.in_transaction)
                loaded = store.load()
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0]["origin"], "old.json")
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
