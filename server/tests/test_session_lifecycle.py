# Взаимоисключающие queue/match и очистка заявки при rejoin (R2).
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from server.app import Server  # noqa: E402
from server.match import Match, Reject  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


class FakeSocket:
    closed = False

    def __init__(self):
        self.messages = []

    async def send(self, raw):
        self.messages.append(json.loads(raw))


def make_match(server: Server, match_id: str = "1") -> Match:
    return Match(server.deck_catalog, [1] * 30, [6] * 30, seed=7,
                 match_id=match_id, player_ids=("alice", "bob"))


def queue_entry(ws, player_id="alice"):
    return {"ws": ws, "player_id": player_id, "rating": 1000.0,
            "since": 0.0, "window": 100.0, "deck": None}


class QueueMatchExclusionTest(unittest.TestCase):
    def test_active_match_cannot_join_queue(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                server = Server(CATALOG, db_path=Path(tmp) / "test.db",
                                require_auth=False)
                try:
                    ws = FakeSocket()
                    match = make_match(server)
                    server.matches[match.match_id] = match
                    server.sessions[ws] = {"player_id": "alice", "seat": 0,
                                           "match": match}
                    with self.assertRaises(Reject):
                        await server._on_queue_join(ws, {})
                    self.assertEqual(server.queue, [])
                finally:
                    server.close()
        asyncio.run(scenario())

    def test_starting_bot_removes_queue_entry(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                server = Server(CATALOG, db_path=Path(tmp) / "test.db",
                                seed=7, require_auth=False)
                try:
                    ws = FakeSocket()
                    server.sessions[ws] = {"player_id": "alice", "seat": None,
                                           "match": None}
                    server.queue = [queue_entry(ws)]
                    await server._on_play_bot(ws, {})
                    self.assertEqual(server.queue, [])
                    self.assertIsNotNone(server.sessions[ws]["match"])
                finally:
                    server.close()
        asyncio.run(scenario())

    def test_rejoin_removes_queue_entry(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                server = Server(CATALOG, db_path=Path(tmp) / "test.db",
                                require_auth=False)
                try:
                    ws = FakeSocket()
                    match = make_match(server)
                    server.matches[match.match_id] = match
                    server.sessions[ws] = {"player_id": "alice", "seat": None,
                                           "match": None}
                    server.queue = [queue_entry(ws)]
                    await server._on_rejoin(ws, {"match_id": "1", "last_seq": 0})
                    self.assertEqual(server.queue, [])
                    self.assertIs(server.sessions[ws]["match"], match)
                finally:
                    server.close()
        asyncio.run(scenario())


class SessionCleanupTest(unittest.TestCase):
    def test_disconnect_releases_session_but_keeps_match_for_rejoin(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = Server(CATALOG, db_path=Path(tmp) / "test.db",
                            require_auth=False)
            try:
                ws = FakeSocket()
                match = make_match(server)
                server.matches[match.match_id] = match
                server.sessions[ws] = {"player_id": "alice", "seat": 0,
                                       "match": match}
                server.queue = [queue_entry(ws)]
                server._disconnect(ws)
                self.assertNotIn(ws, server.sessions)
                self.assertEqual(server.queue, [])
                self.assertIs(server.matches[match.match_id], match)
            finally:
                server.close()

    def test_finish_releases_match_and_session_attachments(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                server = Server(CATALOG, db_path=Path(tmp) / "test.db",
                                require_auth=False)
                try:
                    match = make_match(server)
                    match.engine.state.players[1].hero_hp = 0
                    match.engine.state.phase = "game_over"
                    match.engine.state.winner = 0
                    match._maybe_finish()
                    server.matches[match.match_id] = match
                    server._bot_running.add(match.match_id)
                    sockets = [FakeSocket(), FakeSocket()]
                    for seat, ws in enumerate(sockets):
                        server.sessions[ws] = {
                            "player_id": match.player_ids[seat], "seat": seat,
                            "match": match}
                    await server._finish_match(match)
                    self.assertNotIn(match.match_id, server.matches)
                    self.assertEqual(server._bot_running, set())
                    for ws in sockets:
                        self.assertIsNone(server.sessions[ws]["match"])
                        self.assertIsNone(server.sessions[ws]["seat"])
                finally:
                    server.close()
        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
