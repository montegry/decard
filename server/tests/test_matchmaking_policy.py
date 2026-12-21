# -*- coding: utf-8 -*-
"""Детерминированные окна и приоритет рейтинговой очереди (промт 03)."""
from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from server.app import Server  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


class FakeSocket:
    closed = False


class MatchmakingPolicyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = Server(CATALOG, db_path=Path(self.tmp.name) / "test.db",
                             require_auth=False, progression_enabled=True)
        self.calls = []

        async def fake_create(a, b):
            self.calls.append((a["player_id"], b["player_id"]))
        self.fake_create = fake_create

    def tearDown(self):
        self.server.close()
        self.tmp.cleanup()

    def add(self, player_id, rating, since):
        ws = FakeSocket()
        self.server.sessions[ws] = {"player_id": player_id, "seat": None, "match": None}
        self.server.queue.append({"ws": ws, "player_id": player_id, "rating": rating,
                                  "since": since, "window": 100.0, "deck": None})

    def tick(self, now):
        with patch.object(self.server, "_create_match", new=self.fake_create):
            asyncio.run(self.server._matchmaking_tick(now))

    def test_initial_window_applies_before_first_expansion(self):
        self.add("a", 1000, 100)
        self.add("b", 1120, 100)
        self.tick(101.999)
        self.assertEqual(self.calls, [])
        self.assertEqual([q["window"] for q in self.server.queue], [100.0, 100.0])
        self.tick(102)
        self.assertEqual(self.calls, [("a", "b")])
        self.assertEqual(self.server.queue, [])

    def test_both_windows_must_allow_pair(self):
        self.add("old", 1000, 0)
        self.add("new", 1150, 100)
        self.tick(101)
        self.assertEqual(self.calls, [])
        self.tick(102)
        self.assertEqual(self.calls, [("old", "new")])

    def test_longest_waiter_chooses_closest_then_older_opponent(self):
        self.add("anchor", 1000, 0)
        self.add("newer-far", 1100, 2)
        self.add("newer-close", 1060, 3)
        self.add("older-close", 1060, 1)
        self.tick(0)
        # Разница 60 у двух соперников: выигрывает более ранний since=1.
        self.assertEqual(self.calls[0], ("anchor", "older-close"))
        # Оставшаяся независимая пара также допустима и обслуживается следом.
        self.assertEqual(self.calls[1], ("newer-far", "newer-close"))
        self.assertEqual(self.server.queue, [])

    def test_oldest_anchor_is_served_before_closer_rating_pair(self):
        self.add("oldest", 1000, 0)
        self.add("nearest", 1040, 10)
        self.add("other-a", 1900, 1)
        self.add("other-b", 1900, 2)
        self.tick(10)
        self.assertEqual(self.calls[0], ("oldest", "nearest"))
        self.assertEqual(self.calls[1], ("other-a", "other-b"))

    def test_duplicate_account_keeps_oldest_and_active_session_leaves_queue(self):
        self.add("duplicate", 1000, 5)
        self.add("duplicate", 1000, 1)
        self.add("active", 1000, 0)
        active = next(q for q in self.server.queue if q["player_id"] == "active")
        self.server.sessions[active["ws"]]["match"] = object()
        self.tick(5)
        self.assertEqual(self.calls, [])
        self.assertEqual(len(self.server.queue), 1)
        self.assertEqual(self.server.queue[0]["since"], 1)

    def test_window_is_capped_at_400(self):
        self.add("a", 1000, 0)
        self.add("b", 1390, 0)
        self.tick(1000)
        self.assertEqual(self.calls, [("a", "b")])


if __name__ == "__main__":
    unittest.main()
