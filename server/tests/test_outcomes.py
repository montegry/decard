# -*- coding: utf-8 -*-
"""Сдача, reconnect grace и технические отмены без изменения Engine (промт 04)."""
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
from game_core.state import Minion  # noqa: E402
from server import progression_store  # noqa: E402
from server.app import Server  # noqa: E402
from server.match import Match  # noqa: E402
from server.protocol import ProtocolError  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")
SEASON = "void_ascension"


class FakeSocket:
    closed = False

    def __init__(self, fail=False):
        self.messages = []
        self.fail = fail

    async def send(self, raw):
        if self.fail:
            raise RuntimeError("connection_lost")
        self.messages.append(json.loads(raw))


def make_match(server, match_id="m1"):
    match = Match(server.deck_catalog, [1] * 30, [6] * 30, seed=7,
                  match_id=match_id, player_ids=("alice", "bob"))
    server.matches[match_id] = match
    progression_store.start_match(
        server._db, match_id, match.player_ids, mode="rated_pvp",
        season_id=SEASON, rules_version="1.0.0", started_at=50)
    sockets = [FakeSocket(), FakeSocket()]
    for seat, ws in enumerate(sockets):
        server.sessions[ws] = {"player_id": match.player_ids[seat], "seat": seat,
                               "match": match}
    return match, sockets


def accepted_attack(match, seat, instance_id):
    state = match.engine.state
    state.active_player = seat
    state.phase = "attack"
    state.players[seat].board.append(Minion(
        instance_id=instance_id, card_id=21, attack=1, health=5,
        summoning_sick=False))
    match.engine._next_instance_id = max(match.engine._next_instance_id, instance_id + 1)
    match.apply_intent(seat, {"kind": "attack", "attacker_id": instance_id,
                              "target": {"type": "hero"}}, match.seq)


class OutcomeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.server = Server(CATALOG, self.root / "test.db",
                             matches_dir=self.root / "matches",
                             require_auth=False, progression_enabled=True)

    def tearDown(self):
        self.server.close()
        self.tmp.cleanup()

    def rating(self, player_id):
        row = self.server._db.execute(
            "SELECT rating, games, wins FROM players WHERE player_id = ?",
            (player_id,)).fetchone()
        return row

    def test_first_turn_surrender_changes_elo_but_not_game_state_or_rewards(self):
        async def scenario():
            match, sockets = make_match(self.server)
            before = match.snapshot(include_hash=True)
            ws = next(ws for ws in sockets
                      if self.server.sessions[ws]["player_id"] == "alice")
            await self.server._dispatch(ws, {
                "type": "surrender", "match_id": "m1",
                "winner_seat": 0, "xp": 999999})  # клиентские claims игнорируются
            self.assertEqual(match.snapshot(include_hash=True), before)
            self.assertEqual(self.rating("alice"), (984.0, 1, 0))
            self.assertEqual(self.rating("bob"), (1016.0, 1, 1))
            rows = dict(self.server._db.execute(
                "SELECT player_id, credited FROM participant_results WHERE match_id = 'm1'"))
            self.assertEqual(rows, {"alice": 0, "bob": 0})
            messages = [m for ws in sockets for m in ws.messages if m["type"] == "game_over"]
            self.assertTrue(all(m["winner_seat"] == 1 for m in messages))
            self.assertTrue(all(m["reason"] == "surrender" for m in messages))
        asyncio.run(scenario())

    def test_rewarded_win_requires_actions_from_both_and_survives_restore(self):
        async def scenario():
            match, _ = make_match(self.server)
            accepted_attack(match, 0, 900)
            accepted_attack(match, 1, 901)
            restored = Match.restore(self.server.deck_catalog,
                                     match.snapshot(include_hash=True))
            self.server.matches["m1"] = restored
            for ws, session in self.server.sessions.items():
                session["match"] = restored
            ws = next(ws for ws, s in self.server.sessions.items() if s["seat"] == 0)
            await self.server._on_surrender(ws, {"match_id": "m1"})
            rows = dict(self.server._db.execute(
                "SELECT player_id, credited FROM participant_results WHERE match_id = 'm1'"))
            self.assertEqual(rows, {"alice": 0, "bob": 1})
            alice = self.server._db.execute(
                "SELECT current_streak FROM season_players WHERE player_id = 'alice'"
            ).fetchone()[0]
            bob = self.server._db.execute(
                "SELECT current_streak FROM season_players WHERE player_id = 'bob'"
            ).fetchone()[0]
            self.assertEqual((alice, bob), (0, 1))
        asyncio.run(scenario())

    def test_rejoin_within_90_seconds_restores_same_match_and_clears_timer(self):
        async def scenario():
            match, sockets = make_match(self.server)
            alice_ws = next(ws for ws, s in self.server.sessions.items() if s["seat"] == 0)
            with patch("server.app.time.time", return_value=100):
                self.server._disconnect(alice_ws)
            self.assertEqual(self.server.disconnected_at["m1"], {0: 100})
            self.server.sessions[alice_ws] = {"player_id": "alice", "seat": None,
                                               "match": None}
            with patch("server.app.time.time", return_value=150):
                await self.server._on_rejoin(alice_ws, {"match_id": "m1", "last_seq": 0})
            self.assertNotIn("m1", self.server.disconnected_at)
            await self.server._presence_tick(now=189)
            self.assertIs(self.server.matches["m1"], match)
            self.assertIsNone(self.rating("alice"))  # без финала players ещё не создан
        asyncio.run(scenario())

    def test_single_disconnect_after_90_is_technical_loss(self):
        async def scenario():
            make_match(self.server)
            alice_ws = next(ws for ws, s in self.server.sessions.items() if s["seat"] == 0)
            with patch("server.app.time.time", return_value=100):
                self.server._disconnect(alice_ws)
            await self.server._presence_tick(now=189.999)
            self.assertIn("m1", self.server.matches)
            await self.server._presence_tick(now=190)
            self.assertNotIn("m1", self.server.matches)
            self.assertEqual(self.rating("alice"), (984.0, 1, 0))
            self.assertEqual(self.rating("bob"), (1016.0, 1, 1))
            reason = self.server._db.execute(
                "SELECT reason FROM progression_matches WHERE match_id = 'm1'").fetchone()[0]
            self.assertEqual(reason, "disconnect_timeout")
        asyncio.run(scenario())

    def test_both_absent_cancel_only_after_both_deadlines_and_repeat_is_safe(self):
        async def scenario():
            make_match(self.server)
            sockets = list(self.server.sessions)
            with patch("server.app.time.time", return_value=100):
                self.server._disconnect(sockets[0])
            with patch("server.app.time.time", return_value=110):
                self.server._disconnect(sockets[1])
            await self.server._presence_tick(now=190)
            self.assertIn("m1", self.server.matches)
            await self.server._presence_tick(now=200)
            self.assertNotIn("m1", self.server.matches)
            self.assertEqual(self.rating("alice"), (1000.0, 0, 0))
            self.assertEqual(self.rating("bob"), (1000.0, 0, 0))
            row = self.server._db.execute(
                "SELECT status, reason FROM progression_matches WHERE match_id = 'm1'"
            ).fetchone()
            self.assertEqual(row, ("cancelled", "both_disconnected"))
            match = Match(self.server.deck_catalog, [1] * 30, [6] * 30, seed=7,
                          match_id="m1", player_ids=("alice", "bob"))
            first = progression_store.cancel_match(
                self.server._db, "m1", match.player_ids, reason="both_disconnected")
            second = progression_store.cancel_match(
                self.server._db, "m1", match.player_ids, reason="both_disconnected")
            self.assertEqual(first, second)
        asyncio.run(scenario())

    def test_clean_server_downtime_does_not_consume_reconnect_grace(self):
        async def scenario():
            match, _ = make_match(self.server)
            self.server._persist(match)
            alice_ws = next(ws for ws, s in self.server.sessions.items() if s["seat"] == 0)
            with patch("server.app.time.time", return_value=100):
                self.server._disconnect(alice_ws)
            with patch("server.app.time.time", return_value=110):
                self.server.close()
            with patch("server.app.time.time", return_value=500):
                restored_server = Server(
                    CATALOG, self.root / "test.db", matches_dir=self.root / "matches",
                    require_auth=False, progression_enabled=True)
            try:
                self.assertEqual(restored_server.disconnected_at["m1"], {0: 490})
                await restored_server._presence_tick(now=579.999)
                self.assertIn("m1", restored_server.matches)
                await restored_server._presence_tick(now=580)
                self.assertNotIn("m1", restored_server.matches)
            finally:
                restored_server.close()
            self.server._closed = True  # БД уже закрыта первым close в этом сценарии.
        asyncio.run(scenario())

    def test_server_error_and_ready_failure_cancel_without_elo(self):
        async def scenario():
            match, _ = make_match(self.server)
            await self.server._cancel_match(match, reason="server_error")
            self.assertEqual(self.rating("alice"), (1000.0, 0, 0))
            self.assertEqual(self.server._db.execute(
                "SELECT COUNT(*) FROM match_results WHERE match_id = 'm1'").fetchone()[0], 0)
            self.assertEqual(self.server._db.execute(
                "SELECT status FROM progression_matches WHERE match_id = 'm1'"
            ).fetchone()[0], "cancelled")

            good, broken = FakeSocket(), FakeSocket(fail=True)
            for ws, player_id in ((good, "carol"), (broken, "dave")):
                self.server.sessions[ws] = {"player_id": player_id, "seat": None,
                                            "match": None}
            qa = {"ws": good, "player_id": "carol", "rating": 1000, "since": 1,
                  "window": 100, "deck": None}
            qb = {"ws": broken, "player_id": "dave", "rating": 1000, "since": 2,
                  "window": 100, "deck": None}
            with self.assertRaises(ProtocolError):
                await self.server._create_match(qa, qb)
            status = self.server._db.execute(
                "SELECT status FROM progression_matches WHERE player0 = 'carol'"
            ).fetchone()[0]
            self.assertEqual(status, "cancelled")
            self.assertIsNone(self.server.sessions[good]["match"])
            self.assertTrue(self.server._queue_eligible(qa))
            self.assertEqual(self.rating("carol"), (1000.0, 0, 0))
        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
