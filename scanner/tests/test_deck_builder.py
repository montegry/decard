# -*- coding: utf-8 -*-
"""Тесты сборки колоды из коллекции окружения (ADR-0007 §4).

Критерии: колода ровно 30 валидных карт; свои карты + только нейтральные
заполнители (чужих карт нет); уравнивание силы с соперником; детерминизм;
партия бот-бот на env-колодах доигрывается; сервер использует deck_builder.
"""
from __future__ import annotations

import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from scanner.deck_builder import (DECK_SIZE, build_deck,
                                  build_match_decks, catalog_with_generics,
                                  collection_pool, deck_power, equalize,
                                  make_env_deck_builder)
from scanner.normalize import Normalizer  # noqa: E402
from scanner.parsers import scan_environment  # noqa: E402
from server.app import Server  # noqa: E402
from server.bot import bot_take_turn  # noqa: E402
from server.match import Match  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "env_reference"
CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")
FULL = catalog_with_generics(CATALOG)


def fixture_roots() -> dict[str, list[Path]]:
    return {
        "mcp": [FIX / "claude_desktop_config.json", FIX / ".cursor" / "mcp.json"],
        "skill": [FIX / "skills"],
        "model": [FIX / "host_settings.json"],
        "subagent": [FIX / ".claude" / "agents"],
    }


def reference_collection() -> list[dict]:
    return Normalizer().map_all(scan_environment(fixture_roots()))


class TestPoolAndDeck(unittest.TestCase):
    def test_pool_copies_limit(self):
        coll = [{"card_id": 24}, {"card_id": 24}, {"card_id": 24},
                {"card_id": 23}]
        pool = collection_pool(coll)
        self.assertEqual(pool.count(24), 2)   # лимит 2 копии
        self.assertEqual(pool.count(23), 1)
        self.assertEqual(len(pool), 3)

    def test_deck_from_reference_collection(self):
        deck, mask = build_deck(collection_pool(reference_collection()), FULL)
        self.assertEqual(len(deck), DECK_SIZE)
        self.assertEqual(len(mask), DECK_SIZE)
        self.assertTrue(all(cid in FULL.ids for cid in deck))
        own = [c for c, f in zip(deck, mask) if not f]
        self.assertGreater(len(own), 0)               # свои карты в колоде
        self.assertIn(24, deck)                       # github → карта 24
        # заполнители — реальные карты общего стека (не generic 9000+)
        fillers = [c for c, f in zip(deck, mask) if f]
        self.assertTrue(all(c < 9000 for c in fillers))
        self.assertTrue(all(not FULL[c].spell for c in fillers))

    def test_empty_collection_playable_fillers(self):
        deck, mask = build_deck([], FULL)
        self.assertEqual(len(deck), DECK_SIZE)
        self.assertTrue(all(mask))                    # вся колода — добор
        costs = sorted(FULL[c].cost for c in deck)
        self.assertLessEqual(costs[0], 2)  # есть что разыграть с 1-го хода

    def test_unknown_ids_ignored(self):
        deck, _mask = build_deck([123456, 24], FULL)
        self.assertNotIn(123456, deck)
        self.assertEqual(len(deck), DECK_SIZE)

    def test_deterministic(self):
        coll = reference_collection()
        d1 = build_match_decks(coll, coll, FULL, random.Random(42))
        d2 = build_match_decks(coll, coll, FULL, random.Random(42))
        self.assertEqual(d1, d2)


class TestEqualize(unittest.TestCase):
    def test_weak_deck_catches_up(self):
        rich, _ = build_deck(collection_pool(reference_collection()), FULL)
        poor, pmask = build_deck(collection_pool([{"card_id": 23}]), FULL)
        self.assertGreater(deck_power(rich, FULL), deck_power(poor, FULL))
        boosted = equalize(poor, pmask, deck_power(rich, FULL), FULL,
                           random.Random(5))
        self.assertGreaterEqual(deck_power(boosted, FULL),
                                deck_power(rich, FULL))
        self.assertLessEqual(deck_power(boosted, FULL) - deck_power(rich, FULL),
                             2)  # без перевеса: апгрейд строго на +1 стоимость
        self.assertIn(23, boosted)  # своя карта не тронута

    def test_equalize_never_touches_own_cards(self):
        own_ids = [23, 24]
        poor, pmask = build_deck(collection_pool(
            [{"card_id": c} for c in own_ids]), FULL)
        boosted = equalize(poor, pmask, deck_power(poor, FULL) + 40, FULL,
                           random.Random(5))
        for cid in own_ids:
            self.assertEqual(boosted.count(cid), poor.count(cid))

    def test_match_decks_parity(self):
        rich = reference_collection()
        poor = [{"card_id": 23, "kind": "mcp"}]
        da, db = build_match_decks(rich, poor, FULL, random.Random(1))
        self.assertEqual(len(da), len(db), DECK_SIZE)
        self.assertLessEqual(
            abs(deck_power(da, FULL) - deck_power(db, FULL)), 3)


class TestEnvMatchE2E(unittest.TestCase):
    def test_bot_match_on_env_decks_completes(self):
        coll = reference_collection()
        da, db = build_match_decks(coll, coll, FULL, random.Random(7))
        m = Match(FULL, da, db, seed=11, match_id="env-e2e", audit_dir=None,
                  player_ids=("bot", "bot"))
        turns = 0
        while not m.over and turns < 200:
            bot_take_turn(m, m.engine.state.active_player)
            turns += 1
        self.assertTrue(m.over)
        self.assertLess(turns, 200)


class FakeStore:
    def __init__(self, collection):
        self._collection = collection

    def load(self):
        return self._collection


class TestServerIntegration(unittest.TestCase):
    def test_server_uses_env_deck_builder(self):
        coll = reference_collection()
        builder = make_env_deck_builder(FakeStore(coll), CATALOG)
        with tempfile.TemporaryDirectory() as tmp:
            srv = Server(builder.catalog, db_path=Path(tmp) / "t.db",
                         deck_builder=builder, seed=3)
            try:
                da, db = srv._build_decks(("hero", "bot"))
            finally:
                srv.close()
        self.assertEqual(len(da), DECK_SIZE)
        self.assertIn(24, da)  # карта из коллекции реально в колоде
        self.assertTrue(all(c in builder.catalog.ids for c in da + db))

    def test_empty_collection_falls_back_to_default(self):
        builder = make_env_deck_builder(FakeStore([]), CATALOG)
        with tempfile.TemporaryDirectory() as tmp:
            srv = Server(builder.catalog, db_path=Path(tmp) / "t.db",
                         deck_builder=builder, seed=3)
            try:
                da, db = srv._build_decks(("hero", "bot"))
            finally:
                srv.close()
        self.assertEqual(len(da), DECK_SIZE)  # дефолтные колоды симулятора


if __name__ == "__main__":
    unittest.main()
