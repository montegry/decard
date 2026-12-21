# Проверки атомарности пакетного импорта каталога (R1).
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from db.catalog_db import CatalogDB  # noqa: E402
from db import import_batch as batch_module  # noqa: E402


class ImportBatchSafetyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.export_path = base / "card_catalog.json"
        self.batch_path = base / "batch.json"
        self.db = CatalogDB(base / "catalog.db")
        self.db.import_catalog({
            "version": "1.0.0",
            "cards": [{"id": 1, "name": "Base", "type": "model", "cost": 1,
                       "attack": 1, "health": 1, "keywords": []}],
        })
        self.export_path.write_text(
            json.dumps(self.db.export_catalog()), encoding="utf-8")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def write_batch(self):
        self.batch_path.write_text(json.dumps({
            "batch": "atomic-test",
            "target_version": "1.1.0",
            "cards": [
                {"id": 2, "name": "First", "type": "model", "cost": 2,
                 "attack": 2, "health": 2, "keywords": []},
                {"id": 3, "name": "Second", "type": "model", "cost": 3,
                 "attack": 3, "health": 3, "keywords": []},
            ],
        }), encoding="utf-8")

    def test_failure_on_second_card_rolls_back_first(self):
        self.write_batch()
        before = self.export_path.read_bytes()
        original_add_card = self.db.add_card

        def fail_on_second(card, **kwargs):
            if card["id"] == 3:
                raise RuntimeError("injected second-card failure")
            return original_add_card(card, **kwargs)

        with patch.object(batch_module, "CATALOG_PATH", self.export_path), \
                patch.object(self.db, "add_card", side_effect=fail_on_second):
            with self.assertRaisesRegex(RuntimeError, "injected"):
                batch_module.import_batch(self.batch_path, self.db)

        self.assertEqual([c["id"] for c in self.db.export_catalog()["cards"]], [1])
        self.assertEqual(self.db.export_catalog()["version"], "1.0.0")
        self.assertEqual(self.export_path.read_bytes(), before)

    def test_successful_batch_commits_all_cards_and_version(self):
        self.write_batch()
        with patch.object(batch_module, "CATALOG_PATH", self.export_path):
            doc = batch_module.import_batch(self.batch_path, self.db)
        self.assertEqual([c["id"] for c in doc["cards"]], [1, 2, 3])
        self.assertEqual(doc["version"], "1.1.0")
        self.assertEqual(json.loads(self.export_path.read_text(encoding="utf-8")), doc)


if __name__ == "__main__":
    unittest.main()
