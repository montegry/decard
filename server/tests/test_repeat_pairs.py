# -*- coding: utf-8 -*-
"""Лимит повторных рейтинговых встреч и явная тренировка (промт 04)."""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from server import progression_store  # noqa: E402
from server.app import Server  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")
NOW = 1_000_000.0
SEASON = "void_ascension"


class FakeSocket:
    closed = False

    def __init__(self):
        self.messages = []

    async def send(self, raw):
        self.messages.append(json.loads(raw))


class RepeatPairsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = Server(
            CATALOG, Path(self.tmp.name) / "test.db", require_auth=False,
            progression_enabled=True,
            deck_builder=lambda _ids, _rng: ([1] * 30, [6] * 30))

    def tearDown(self):
        self.server.close()
        self.tmp.cleanup()

    def add(self, player_id, *, training=False, since=0.0, rating=1000.0):
        ws = FakeSocket()
        self.server.sessions[ws] = {"player_id": player_id, "seat": None, "match": None}
        entry = {"ws": ws, "player_id": player_id, "rating": rating,
                 "since": since, "window": 100.0, "deck": None,
                 "training": training, "repeat_notices": set()}
        self.server.queue.append(entry)
        return entry

    def finish_rated(self, match_id, player0="a", player1="b", *, finished_at=NOW):
        progression_store.start_match(
            self.server._db, match_id, (player0, player1), mode="rated_pvp",
            season_id=SEASON, rules_version="1.0.0", started_at=finished_at - 10)
        progression_store.finalize_match(
            self.server._db, match_id, (player0, player1), 0, 1.0,
            finished_at=finished_at, progression_enabled=True,
            config=self.server.progression_config)

    def test_three_finished_matches_count_in_both_seat_orders(self):
        for index in range(3):
            pair = ("a", "b") if index % 2 == 0 else ("b", "a")
            self.finish_rated(f"rated-{index}", *pair, finished_at=NOW - index)
        self.assertEqual(progression_store.recent_pair_count(
            self.server._db, "a", "b", now=NOW), 3)
        self.assertEqual(progression_store.recent_pair_count(
            self.server._db, "b", "a", now=NOW), 3)

    def test_fourth_regular_pair_gets_one_notice_and_alternative_opponent(self):
        for index in range(3):
            self.finish_rated(f"rated-{index}")
        a = self.add("a", since=0)
        b = self.add("b", since=1)
        self.add("c", since=2)
        calls = []

        async def fake_create(qa, qb):
            calls.append((qa["player_id"], qb["player_id"]))

        with patch.object(self.server, "_create_match", new=fake_create):
            asyncio.run(self.server._matchmaking_tick(NOW))
        self.assertEqual(calls, [("a", "c")])
        self.assertEqual([q["player_id"] for q in self.server.queue], ["b"])
        for entry in (a, b):
            notices = [m for m in entry["ws"].messages if m["type"] == "queue_notice"]
            self.assertEqual(len(notices), 1)
            self.assertEqual(notices[0]["code"], "repeat_pair_limit")
        asyncio.run(self.server._notify_repeat_limits(a, [b], NOW))
        self.assertEqual(sum(m["type"] == "queue_notice" for m in a["ws"].messages), 1)
        self.assertEqual(sum(m["type"] == "queue_notice" for m in b["ws"].messages), 1)

    def test_training_must_be_selected_by_both_players(self):
        for index in range(3):
            self.finish_rated(f"rated-{index}")
        a = self.add("a", training=True)
        b = self.add("b")
        self.assertIsNone(self.server._pair_mode(a, b, NOW))
        self.assertIsNone(self.server._pair_mode(b, a, NOW))
        b["training"] = True
        self.assertEqual(self.server._pair_mode(a, b, NOW), "training")

    def test_training_match_is_unrated_and_has_separate_mode_stats(self):
        for index in range(3):
            self.finish_rated(f"rated-{index}")
        before = dict(self.server._db.execute(
            "SELECT player_id, rating FROM players WHERE player_id IN ('a', 'b')"))
        a = self.add("a", training=True)
        b = self.add("b", training=True, since=1)

        async def scenario():
            with patch("server.app.time.time", return_value=NOW):
                await self.server._create_match(a, b)
            match = next(iter(self.server.matches.values()))
            for entry in (a, b):
                found = next(m for m in entry["ws"].messages if m["type"] == "match_found")
                self.assertEqual(found["mode"], "training")
                self.assertFalse(found["rated"])
                self.assertFalse(found["elo_affected"])
            response = self.server._record_match_result(
                match, reason="surrender", technical_winner=0, finished_at=NOW + 1)
            self.assertFalse(response["personal"]["a"]["credited"])
            self.assertFalse(response["personal"]["b"]["credited"])
            self.assertEqual(response["personal"]["a"]["reward_reason"], "mode_not_rewarded")
            return match.match_id

        match_id = asyncio.run(scenario())
        after = dict(self.server._db.execute(
            "SELECT player_id, rating FROM players WHERE player_id IN ('a', 'b')"))
        self.assertEqual(after, before)
        self.assertEqual(self.server._db.execute(
            "SELECT mode FROM progression_matches WHERE match_id = ?", (match_id,)
        ).fetchone()[0], "training")
        rows = dict(self.server._db.execute(
            "SELECT player_id, games FROM mode_stats WHERE mode = 'training'"))
        self.assertEqual(rows, {"a": 1, "b": 1})

    def test_matches_older_than_24_hours_do_not_count(self):
        self.finish_rated("old", finished_at=NOW - 24 * 3600 - 0.001)
        self.finish_rated("boundary", finished_at=NOW - 24 * 3600)
        self.assertEqual(progression_store.recent_pair_count(
            self.server._db, "a", "b", now=NOW), 1)

    def test_zero_limit_allows_small_audience_but_does_not_mix_queue_modes(self):
        self.server.progression_config["matchmaking"]["repeat_pair_limit"] = 0
        for index in range(3):
            self.finish_rated(f"rated-{index}")
        a = self.add("a")
        b = self.add("b")
        self.assertEqual(self.server._pair_mode(a, b, NOW), "rated_pvp")
        a["training"] = True
        self.assertIsNone(self.server._pair_mode(a, b, NOW))
        b["training"] = True
        self.assertEqual(self.server._pair_mode(a, b, NOW), "training")

    def test_training_does_not_bypass_limit_before_fourth_rated_match(self):
        self.finish_rated("only-one")
        a = self.add("a", training=True)
        b = self.add("b", training=True)
        self.assertIsNone(self.server._pair_mode(a, b, NOW))


if __name__ == "__main__":
    unittest.main()
