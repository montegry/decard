# -*- coding: utf-8 -*-
"""Протокол прогрессии: сессия, приватность, страницы и повторная доставка."""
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
from server import progression_config, progression_store, profile_service  # noqa: E402
from server.app import Server  # noqa: E402
from server.match import Match  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")
CONFIG = progression_config.load_progression(ROOT / "data" / "progression.json")
SEASON = CONFIG["seasons"][0]["id"]
START = 1766880000.0  # 2026-12-28T00:00:00Z, активный тестовый период


class FakeSocket:
    def __init__(self):
        self.messages = []

    async def send(self, raw):
        self.messages.append(json.loads(raw))


class ProfileProtocolTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = Server(CATALOG, Path(self.tmp.name) / "test.db",
                             matches_dir=Path(self.tmp.name) / "matches",
                             require_auth=False, progression_enabled=True)
        self.ws = FakeSocket()
        self.server.sessions[self.ws] = {"player_id": "alice", "seat": None, "match": None}

    def tearDown(self):
        self.server.close()
        self.tmp.cleanup()

    def request(self, message, ws=None):
        asyncio.run(self.server._dispatch(ws or self.ws, message))
        return (ws or self.ws).messages[-1]

    def finalize(self, match_id, players=("alice", "bob"), winner=0, *, mode="rated_pvp", at=START):
        score = 0.5 if winner is None else (1.0 if winner == 0 else 0.0)
        return progression_store.finalize_match(
            self.server._db, match_id, players, winner, score, mode=mode,
            season_id=SEASON, started_at=at - 30, finished_at=at,
            rules_version="1.0.0", progression_enabled=True,
            config=self.server.progression_config)

    def test_hello_negotiates_without_breaking_old_or_unknown_fields(self):
        ws = FakeSocket()
        asyncio.run(self.server._on_hello(ws, {
            "type": "hello", "player_id": "old", "token": "t", "unknown": {"x": 1}}))
        self.assertEqual(ws.messages[0]["type"], "welcome")
        self.assertIn("profile_v1", ws.messages[0]["capabilities"])
        self.assertIn("progression_v1", ws.messages[0]["capabilities"])
        ws2 = FakeSocket()
        asyncio.run(self.server._on_hello(ws2, {
            "type": "hello", "player_id": "new", "token": "t",
            "capabilities": ["progression_v1", "future_v99"]}))
        self.assertEqual(self.server.sessions[ws2]["capabilities"],
                         ["progression_v1", "future_v99"])

    def test_profile_uses_session_and_reopen_does_not_grant_twice(self):
        with patch("server.app.time.time", return_value=START):
            first = self.request({"type": "profile_get", "request_id": "p1",
                                  "player_id": "bob", "xp": 999999})
            xp = first["level"]["xp_total"]
            count = self.server._db.execute(
                "SELECT COUNT(*) FROM inventory WHERE player_id = 'alice'").fetchone()[0]
            second = self.request({"type": "profile_get", "request_id": "p2",
                                   "unknown_field": True})
        self.assertEqual(first["player_id"], "alice")
        self.assertEqual(first["request_id"], "p1")
        self.assertNotEqual(first["request_id"], second["request_id"])
        self.assertEqual(second["level"]["xp_total"], xp)
        self.assertEqual(self.server._db.execute(
            "SELECT COUNT(*) FROM inventory WHERE player_id = 'alice'").fetchone()[0], count)
        self.assertEqual(second["ranked"]["calibration_games"], 0)

    def test_season_has_real_track_quests_bot_limit_and_bad_id(self):
        with patch("server.app.time.time", return_value=START):
            response = self.request({"type": "season_get", "request_id": "s1"})
            bad = self.request({"type": "season_get", "season_id": "missing",
                                "request_id": "s2"})
        self.assertEqual(response["season"]["id"], SEASON)
        self.assertEqual(len(response["track"]), 8)
        self.assertEqual(len(response["quests"]), 5)
        self.assertIsNotNone(response["quests"][3]["type_progress"])
        self.assertEqual(response["bot_rewards"]["remaining"], 5)
        self.assertEqual(bad["code"], "unknown_season")
        self.assertEqual(bad["request_id"], "s2")

    def test_leaderboard_empty_pages_filters_and_validation(self):
        with patch("server.app.time.time", return_value=START):
            empty = self.request({"type": "leaderboard_get", "cursor": 100,
                                  "limit": 50, "query": "нет такого"})
            bad_cursor = self.request({"type": "leaderboard_get", "cursor": -1})
            bad_league = self.request({"type": "leaderboard_get", "league": "missing"})
        self.assertEqual(empty["rows"], [])
        self.assertIsNone(empty["next_cursor"])
        self.assertIsNone(empty["own"])
        self.assertEqual(bad_cursor["code"], "bad_cursor")
        self.assertEqual(bad_league["code"], "unknown_league")

    def test_achievements_catalog_and_three_pins(self):
        response = self.request({"type": "achievements_get"})
        self.assertEqual(len(response["items"]), 24)
        for slot, achievement_id in enumerate(("A01", "B01", "C01")):
            updated = self.request({"type": "achievement_pin", "slot": slot,
                                    "achievement_id": achievement_id})
            self.assertEqual(updated["achievement_id"], achievement_id)
        self.assertEqual(self.request({"type": "achievements_get"})["pins"],
                         {"0": "A01", "1": "B01", "2": "C01"})
        self.assertEqual(self.request({"type": "achievement_pin", "slot": 3,
                                       "achievement_id": "D01"})["code"], "bad_pin_slot")
        self.assertEqual(self.request({"type": "achievement_unpin", "slot": 1,
                                       "request_id": "u1"})["achievement_id"], None)

    def test_inventory_rejects_foreign_and_wrong_ids_and_repeat_is_safe(self):
        foreign = self.request({"type": "equip_item", "slot": "title",
                                "item_id": "title_duelist"})
        wrong_slot = self.request({"type": "equip_item", "slot": "card_back",
                                   "item_id": "title_default"})
        wrong_slot_id = self.request({"type": "equip_item", "slot": "missing",
                                      "item_id": None})
        self.assertEqual(foreign["code"], "not_owned")
        self.assertEqual(wrong_slot["code"], "wrong_slot")
        self.assertEqual(wrong_slot_id["code"], "unknown_slot")
        rewards = __import__("server.rewards", fromlist=["grant_item"])
        with self.server._db:
            rewards.grant_item(self.server._db, "alice", "title_duelist",
                               source="test", period="", config=CONFIG, granted_at=START)
        first = self.request({"type": "equip_item", "slot": "title",
                              "item_id": "title_duelist", "request_id": "e1"})
        second = self.request({"type": "equip_item", "slot": "title",
                               "item_id": "title_duelist", "request_id": "e2"})
        self.assertEqual(first["equipment"]["title"], "title_duelist")
        self.assertEqual(second["equipment"]["title"], "title_duelist")
        self.assertEqual(self.server._db.execute(
            "SELECT COUNT(*) FROM inventory WHERE player_id = 'alice'"
            " AND item_id = 'title_duelist'").fetchone()[0], 1)

    def test_history_pages_and_personal_rewards(self):
        for index in range(21):
            self.finalize(f"m{index}", players=("alice", f"opp{index}"),
                          winner=index % 2, at=START + index * 60)
        first = self.request({"type": "history_get", "request_id": "h1"})
        second = self.request({"type": "history_get", "cursor": first["next_cursor"],
                               "request_id": "h2"})
        self.assertEqual(len(first["rows"]), 20)
        self.assertEqual(len(second["rows"]), 1)
        self.assertIsNone(second["next_cursor"])
        self.assertEqual(first["total"], 21)
        self.assertTrue(all(row["progression"]["player_id"] == "alice"
                            for row in first["rows"]))
        self.assertNotIn("login", json.dumps(first))
        self.assertNotIn("token", json.dumps(first))
        empty = self.request({"type": "history_get", "cursor": 1000})
        self.assertEqual(empty["rows"], [])

    def test_notifications_recovers_same_result_and_ack_is_idempotent(self):
        saved = self.finalize("missed", winner=0)
        expected = saved["personal"]["alice"]
        notice = self.request({"type": "notifications_get"})
        self.assertEqual(len(notice["rows"]), 1)
        payload = notice["rows"][0]["payload"]
        self.assertEqual(payload["personal"], expected)
        self.assertEqual(payload["personal"]["calculation_id"], "result:missed:alice")
        notification_id = notice["rows"][0]["notification_id"]
        ack = self.request({"type": "notifications_ack",
                            "notification_ids": [notification_id]})
        again = self.request({"type": "notifications_ack",
                              "notification_ids": [notification_id]})
        self.assertEqual(ack["acked"], [notification_id])
        self.assertEqual(again["acked"], [notification_id])
        self.assertEqual(self.request({"type": "notifications_get"})["rows"], [])
        self.assertEqual(self.request({"type": "notifications_ack",
                                       "notification_ids": ["match:other"]})["code"],
                         "unknown_notification")
        history = self.request({"type": "history_get"})["rows"][0]["progression"]
        self.assertEqual(history, expected)
        self.assertEqual(self.server._db.execute(
            "SELECT xp_total FROM profile_progress WHERE player_id = 'alice'").fetchone()[0], 60)
        self.assertEqual((expected["season_points_before"], expected["season_points_after"]), (0, 30))

    def test_game_over_contains_only_recipients_personal_rewards(self):
        async def scenario():
            match = Match(self.server.deck_catalog, [1] * 30, [6] * 30, seed=7,
                          match_id="live", player_ids=("alice", "bob"))
            match.engine.state.players[1].hero_hp = 0
            match.engine.state.phase = "game_over"
            match.engine.state.winner = 0
            match._maybe_finish()
            self.server.matches["live"] = match
            progression_store.start_match(
                self.server._db, "live", ("alice", "bob"), mode="rated_pvp",
                season_id=SEASON, rules_version="1.0.0", started_at=START - 30)
            sockets = [FakeSocket(), FakeSocket()]
            for seat, ws in enumerate(sockets):
                self.server.sessions[ws] = {"player_id": match.player_ids[seat],
                                            "seat": seat, "match": match}
            await self.server._finish_match(match, finished_at=START)
            alice, bob = (ws.messages[-1]["progression"] for ws in sockets)
            self.assertEqual(alice["player_id"], "alice")
            self.assertEqual(bob["player_id"], "bob")
            self.assertEqual((alice["xp_delta"], bob["xp_delta"]), (60, 25))
            self.assertNotEqual(alice["calculation_id"], bob["calculation_id"])
            self.assertNotIn("bob", json.dumps(alice))
            self.assertNotIn("alice", json.dumps(bob))
        asyncio.run(scenario())

    def test_direct_service_season_archive_and_bad_notification_page(self):
        overview = profile_service.season_overview(
            self.server._db, "alice", CONFIG, None, START)
        self.assertEqual(overview["season"]["id"], SEASON)
        with self.assertRaisesRegex(profile_service.ProfileError, "limit"):
            profile_service.notifications(self.server._db, "alice", limit=0)


if __name__ == "__main__":
    unittest.main()
