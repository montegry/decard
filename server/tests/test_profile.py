# Личный кабинет: только серверные статистика и собственная история игрока.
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
from server import match_results, protocol  # noqa: E402
from server.app import Server  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


class FakeSocket:
    closed = False

    def __init__(self):
        self.messages = []

    async def send(self, raw):
        self.messages.append(json.loads(raw))


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = Server(CATALOG, db_path=Path(self.tmp.name) / "profile.db",
                             require_auth=False)
        db = self.server._db
        match_results.record_result(db, "1", ("alice", "bot"), 0, 1.0, 100)
        match_results.record_result(db, "2", ("bob", "alice"), 0, 1.0, 200)
        match_results.record_result(db, "3", ("alice", "bob"), None, 0.5, 300)
        match_results.record_result(db, "4", ("bob", "carol"), 0, 1.0, 400)

    def tearDown(self):
        self.server.close()
        self.tmp.cleanup()

    def test_history_has_own_ordered_matches_and_exact_wld(self):
        history = match_results.player_history(self.server._db, "alice", limit=2)
        self.assertEqual(history["record"],
                         {"games": 3, "wins": 1, "losses": 1, "draws": 1})
        self.assertEqual([item["match_id"] for item in history["matches"]], ["3", "2"])
        self.assertEqual([item["result"] for item in history["matches"]], ["draw", "loss"])
        self.assertEqual(history["matches"][0]["mode"], "pvp")
        self.assertNotIn("response", history["matches"][0])
        self.assertNotIn("player0", history["matches"][0])

    def test_profile_dispatch_uses_authenticated_session_not_client_player_id(self):
        async def scenario():
            ws = FakeSocket()
            self.server.sessions[ws] = {"player_id": "alice", "seat": None, "match": None}
            await self.server._dispatch(ws, {"type": "profile", "player_id": "bob"})
            self.assertEqual(len(ws.messages), 1)
            response = ws.messages[0]
            self.assertEqual(response["type"], "profile")
            self.assertEqual(response["player_id"], "alice")
            self.assertEqual(response["stats"]["games"], 3)
            self.assertEqual(response["record"]["losses"], 1)
            self.assertEqual(len(response["matches"]), 3)
            self.assertTrue(all(item["opponent"] != "carol" for item in response["matches"]))
        asyncio.run(scenario())

    def test_profile_requires_hello(self):
        async def scenario():
            with self.assertRaises(protocol.ProtocolError) as caught:
                await self.server._on_profile(FakeSocket())
            self.assertEqual(caught.exception.code, "no_session")
        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
