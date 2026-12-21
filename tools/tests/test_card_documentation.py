# -*- coding: utf-8 -*-
"""Offline-контракт справочника галереи; сетевые запросы не выполняются."""
import json
import re
import unittest
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]


class CardDocumentationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads(
            (ROOT / "data/card_catalog.json").read_text(encoding="utf-8"))
        cls.docs = json.loads(
            (ROOT / "data/card_documentation.json").read_text(encoding="utf-8"))
        cls.ids = {str(card["id"]) for card in cls.catalog["cards"]
                   if 0 < card["id"] < 9000}

    def test_exact_catalog_coverage_and_meta(self):
        self.assertEqual(self.ids, set(self.docs) - {"_meta"})
        self.assertEqual(len(self.ids), self.docs["_meta"]["cards"])
        self.assertEqual(sum(self.docs[key]["verified"] for key in self.ids),
                         self.docs["_meta"]["verified"])
        urls = {self.docs[key]["source_url"] for key in self.ids
                if self.docs[key]["verified"]}
        self.assertEqual(len(urls), self.docs["_meta"]["verified_sources"])

    def test_entries_have_safe_provenance(self):
        html = re.compile(r"</?[A-Za-z][^>]*>")
        for key in sorted(self.ids, key=int):
            with self.subTest(card_id=key):
                entry = self.docs[key]
                self.assertIsInstance(entry["description_ru"], str)
                self.assertTrue(entry["description_ru"].strip())
                self.assertIsInstance(entry["verified"], bool)
                self.assertIsInstance(entry["card_specific"], bool)
                if not entry["verified"]:
                    self.assertTrue(entry.get("source_error", "").strip())
                    continue
                url = entry.get("source_url", "")
                parsed = urlparse(url)
                self.assertEqual(parsed.scheme, "https")
                self.assertTrue(parsed.netloc)
                self.assertTrue(entry.get("source_title", "").strip())
                excerpt = entry.get("official_excerpt", "")
                self.assertTrue(excerpt.strip())
                self.assertLessEqual(len(excerpt), 1200)
                self.assertIsNone(html.search(excerpt))


if __name__ == "__main__":
    unittest.main()
