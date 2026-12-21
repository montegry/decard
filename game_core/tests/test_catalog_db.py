# Тесты слоя БД каталога (W3 / T3.1).
# Критерий готовности: round-trip JSON -> БД -> JSON идентичен.
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from db.catalog_db import CatalogDB, seed_from_json  # noqa: E402

CATALOG_PATH = ROOT / "data" / "card_catalog.json"


class RoundTripTest(unittest.TestCase):
    """JSON -> БД -> JSON должен дать документ, идентичный исходному."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        self.doc = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        self.db = seed_from_json(CATALOG_PATH, self.db_path)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_roundtrip_identical(self):
        exported = self.db.export_catalog()
        self.assertEqual(exported, self.doc)

    def test_all_cards_present(self):
        exported = self.db.export_catalog()
        self.assertEqual(len(exported["cards"]), len(self.doc["cards"]))
        self.assertEqual(
            [c["id"] for c in exported["cards"]],
            [c["id"] for c in self.doc["cards"]],
        )

    def test_catalog_version_preserved(self):
        exported = self.db.export_catalog()
        self.assertEqual(exported["version"], self.doc["version"])

    def test_creature_keywords_roundtrip(self):
        exported = self.db.export_catalog()
        by_id = {c["id"]: c for c in exported["cards"]}
        # GPT-4o: существо с taunt
        self.assertEqual(by_id[1]["keywords"], ["taunt"])
        # Gemini 2.5 Pro: существо без ключевых слов
        self.assertEqual(by_id[6]["keywords"], [])
        # Web Scraping: заклинание, полей существа нет
        self.assertNotIn("attack", by_id[68])
        self.assertEqual(by_id[68]["spell"], {"kind": "burn", "dmg": 2})


class VersioningTest(unittest.TestCase):
    """Изменение карты = новая версия, старое не удаляется (AGENTS.md §0.5)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        self.db = seed_from_json(CATALOG_PATH, self.db_path)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_creature_version_keeps_old(self):
        # нерф Orchestrator (id 56): attack на 1 ниже текущего из каталога
        # (v0.7.1: 5/5 за 3 — после реального нерфа W7; сид отражает текущую версию)
        seeded = next(
            c for c in json.loads(CATALOG_PATH.read_text(encoding="utf-8"))["cards"]
            if c["id"] == 56
        )
        old_atk, old_hp, old_cost = seeded["attack"], seeded["health"], seeded["cost"]
        new_atk = old_atk - 1
        v = self.db.add_card_version(
            56, cost=old_cost, attack=new_atk, health=old_hp, keywords=[],
            note=f"нерф: attack {old_atk} -> {new_atk}",
        )
        self.assertEqual(v, 2)

        history = self.db.card_history(56)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["version"], 1)
        self.assertEqual(history[0]["attack"], old_atk)  # старая версия сохранена
        self.assertEqual(history[1]["attack"], new_atk)
        self.assertEqual(history[1]["note"], f"нерф: attack {old_atk} -> {new_atk}")

        cur = self.db._conn.execute(
            "SELECT current_version FROM cards WHERE id = 56"
        ).fetchone()
        self.assertEqual(cur[0], 2)

        # экспорт отражает новые числа
        exported = self.db.export_catalog()
        orc = next(c for c in exported["cards"] if c["id"] == 56)
        self.assertEqual(orc["attack"], new_atk)

        # остальные карты не тронуты
        other = next(c for c in exported["cards"] if c["id"] == 1)
        self.assertEqual(other["attack"], 9)

    def test_spell_version(self):
        # бафф Web Scraping (id 68): dmg 2 -> 3
        v = self.db.add_card_version(
            68, cost=1, spell={"kind": "burn", "dmg": 3},
            note="бафф: dmg 2 -> 3",
        )
        self.assertEqual(v, 2)
        history = self.db.card_history(68)
        self.assertEqual(len(history), 2)
        self.assertEqual(json.loads(history[0]["spell"])["dmg"], 2)
        self.assertEqual(json.loads(history[1]["spell"])["dmg"], 3)
        exported = self.db.export_catalog()
        ws = next(c for c in exported["cards"] if c["id"] == 68)
        self.assertEqual(ws["spell"], {"kind": "burn", "dmg": 3})
        self.assertNotIn("attack", ws)

    def test_effects_roundtrip_via_version(self):
        # версия с DSL-эффектами (ADR-0003)
        effects = [{"event": "on_death", "actions": [{"type": "draw", "n": 1}]}]
        self.db.add_card_version(
            57, cost=3, attack=3, health=4, keywords=[],
            effects=effects, note="добавлен on_death draw",
        )
        exported = self.db.export_catalog()
        mk = next(c for c in exported["cards"] if c["id"] == 57)
        self.assertEqual(mk["effects"], effects)


class NegativeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_version_unknown_card(self):
        db = seed_from_json(CATALOG_PATH, self.db_path)
        try:
            with self.assertRaises(ValueError):
                db.add_card_version(999, cost=1, attack=1, health=1)
        finally:
            db.close()

    def test_import_into_nonempty_db(self):
        db = seed_from_json(CATALOG_PATH, self.db_path)
        try:
            doc = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
            with self.assertRaises(ValueError):
                db.import_catalog(doc)
        finally:
            db.close()

    def test_hybrid_creature_spell_rejected(self):
        db = seed_from_json(CATALOG_PATH, self.db_path)
        try:
            with self.assertRaises(ValueError):
                db.add_card_version(
                    1, cost=8, attack=9, health=7,
                    spell={"kind": "burn", "dmg": 1},
                )
        finally:
            db.close()

    def test_neither_creature_nor_spell_rejected(self):
        db = CatalogDB(self.db_path)
        try:
            with self.assertRaises(ValueError):
                db.import_catalog(
                    {"version": "9.9.9",
                     "cards": [{"id": 1, "name": "Bad", "type": "model", "cost": 1}]}
                )
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()


class RarityTest(unittest.TestCase):
    """Редкость — версионируемое поле (ADR-0004)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        self.db = seed_from_json(CATALOG_PATH, self.db_path)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_rarity_in_export_and_formula(self):
        exported = self.db.export_catalog()
        by_id = {c["id"]: c for c in exported["cards"]}
        self.assertEqual(by_id[1]["rarity"], "rare")        # GPT-4o, cost 8
        self.assertEqual(by_id[2]["rarity"], "legendary")   # o1, cost 9
        self.assertEqual(by_id[56]["rarity"], "common")     # Orchestrator, cost 3
        self.assertEqual(by_id[21]["rarity"], "uncommon")   # Filesystem, cost 5

    def test_rarity_inherited_on_new_version(self):
        self.db.add_card_version(56, cost=3, attack=7, health=5, keywords=[])
        history = self.db.card_history(56)
        self.assertEqual(history[1]["rarity"], "common")  # наследуется

    def test_rank_change_is_new_version(self):
        # повышение ранга Orchestrator до legendary — отдельная версия, старая цела
        self.db.add_card_version(56, cost=3, attack=8, health=5, keywords=[],
                                 rarity="legendary", note="ранг: common -> legendary")
        history = self.db.card_history(56)
        self.assertEqual(history[0]["rarity"], "common")     # старое не удаляется
        self.assertEqual(history[1]["rarity"], "legendary")
        exported = self.db.export_catalog()
        orc = next(c for c in exported["cards"] if c["id"] == 56)
        self.assertEqual(orc["rarity"], "legendary")

    def test_invalid_rarity_rejected(self):
        with self.assertRaises(ValueError):
            self.db.add_card_version(1, cost=8, attack=9, health=7, rarity="mythic")


class MigrationTest(unittest.TestCase):
    """Миграция 001: rarity + тип neutral на существующей БД."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_migrate_old_db(self):
        import sqlite3
        from db.catalog_db import migrate_001_rarity

        # БД «старого формата»: без колонки rarity, без 'neutral' в CHECK
        conn = sqlite3.connect(str(self.db_path))
        conn.executescript("""
            CREATE TABLE cards (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                type TEXT NOT NULL CHECK (type IN ('model', 'mcp', 'subagent', 'skill')),
                current_version INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE card_versions (
                card_id INTEGER NOT NULL, version INTEGER NOT NULL,
                cost INTEGER NOT NULL, attack INTEGER, health INTEGER,
                keywords TEXT, spell TEXT, effects TEXT, note TEXT,
                PRIMARY KEY (card_id, version));
            INSERT INTO cards VALUES (1, 'Old', 'model', 1);
            INSERT INTO card_versions VALUES (1, 1, 9, 9, 9, '[]', NULL, NULL, 'v1');
        """)
        conn.commit()
        conn.close()

        migrate_001_rarity(self.db_path)
        migrate_001_rarity(self.db_path)  # идемпотентность

        conn = sqlite3.connect(str(self.db_path))
        rarity = conn.execute("SELECT rarity FROM card_versions WHERE card_id = 1").fetchone()[0]
        self.assertEqual(rarity, "legendary")  # cost 9 → legendary
        # тип neutral теперь разрешён
        conn.execute("INSERT INTO cards (id, name, type) VALUES (9000, 'Filler', 'neutral')")
        conn.commit()
        conn.close()


class SeedSafetyTest(unittest.TestCase):
    """Неуспешный сид не имеет права изменять существующий каталог."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.db_path = base / "agentcards.db"
        self.bad_catalog = base / "bad_catalog.json"
        db = seed_from_json(CATALOG_PATH, self.db_path)
        self.expected = db.export_catalog()
        db.close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_malformed_json_preserves_existing_db(self):
        before = self.db_path.read_bytes()
        self.bad_catalog.write_text("{", encoding="utf-8")
        with self.assertRaises(json.JSONDecodeError):
            seed_from_json(self.bad_catalog, self.db_path)
        self.assertEqual(self.db_path.read_bytes(), before)
        db = CatalogDB(self.db_path)
        try:
            self.assertEqual(db.export_catalog(), self.expected)
        finally:
            db.close()

    def test_invalid_card_preserves_existing_db(self):
        before = self.db_path.read_bytes()
        self.bad_catalog.write_text(json.dumps({
            "version": "9.9.9",
            "cards": [{"id": 999, "name": "Bad", "type": "model", "cost": 1}],
        }), encoding="utf-8")
        with self.assertRaises(ValueError):
            seed_from_json(self.bad_catalog, self.db_path)
        self.assertEqual(self.db_path.read_bytes(), before)
        db = CatalogDB(self.db_path)
        try:
            self.assertEqual(db.export_catalog(), self.expected)
        finally:
            db.close()
