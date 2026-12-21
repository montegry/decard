# -*- coding: utf-8 -*-
"""Публичные счётчики online/PvP: уникальные аккаунты и живые сессии."""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from server import protocol  # noqa: E402
from server.app import Server  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


class FakeSocket:
    def __init__(self, *, closed=False):
        self.closed = closed
        self.messages = []

    async def send(self, raw):
        self.messages.append(json.loads(raw))


class PresenceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = Server(
            CATALOG, Path(self.tmp.name) / "presence.db", require_auth=False)

    def tearDown(self):
        self.server.close()
        self.tmp.cleanup()

    def add_session(self, player_id, *, closed=False):
        ws = FakeSocket(closed=closed)
        self.server.sessions[ws] = {
            "player_id": player_id, "seat": None, "match": None}
        return ws

    @staticmethod
    def queue_entry(ws, player_id):
        return {"ws": ws, "player_id": player_id}

    def request(self, ws):
        asyncio.run(self.server._dispatch(ws, {"type": "presence_get"}))
        return ws.messages[-1]

    def test_counts_unique_open_accounts_and_eligible_queue_entries(self):
        alice_a = self.add_session("alice")
        alice_b = self.add_session("alice")
        bob = self.add_session("bob")
        closed = self.add_session("closed", closed=True)
        self.server.queue = [
            self.queue_entry(alice_a, "alice"),
            self.queue_entry(alice_b, "alice"),  # защита от дубликата в памяти
            self.queue_entry(bob, "bob"),
            self.queue_entry(closed, "closed"),
        ]

        response = self.request(alice_a)

        self.assertEqual(response, {"type": "presence", "online": 2, "pvp_queue": 2})
        self.assertNotIn("alice", json.dumps(response))
        self.assertNotIn("bob", json.dumps(response))

    def test_disconnect_removes_last_session_and_queue_entry(self):
        alice = self.add_session("alice")
        bob = self.add_session("bob")
        self.server.queue = [
            self.queue_entry(alice, "alice"), self.queue_entry(bob, "bob")]

        self.server._disconnect(alice)
        response = self.request(bob)

        self.assertEqual(response["online"], 1)
        self.assertEqual(response["pvp_queue"], 1)

    def test_player_with_active_match_is_not_counted_as_queued(self):
        alice = self.add_session("alice")
        bob = self.add_session("bob")
        match = SimpleNamespace(over=False, player_ids=("alice", "charlie"))
        alice_session = self.server.sessions[alice]
        alice_session["match"] = match
        alice_session["seat"] = 0
        self.server.matches["active"] = match
        self.server.queue = [
            self.queue_entry(alice, "alice"), self.queue_entry(bob, "bob")]

        response = self.request(bob)

        self.assertEqual(response["online"], 2)
        self.assertEqual(response["pvp_queue"], 1)

    def test_presence_requires_hello(self):
        ws = FakeSocket()
        with self.assertRaises(protocol.ProtocolError) as caught:
            asyncio.run(self.server._dispatch(ws, {"type": "presence_get"}))
        self.assertEqual(caught.exception.code, "no_session")
        self.assertEqual(ws.messages, [])


if __name__ == "__main__":
    unittest.main()
