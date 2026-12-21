# Устойчивость цикла PvP-матчмейкинга к ошибке отдельной пары (R2).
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


class StopLoop(Exception):
    pass


class FakeSocket:
    closed = False


class MatchmakingReliabilityTest(unittest.TestCase):
    def test_one_pair_failure_does_not_stop_loop_or_next_pair(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                server = Server(CATALOG, db_path=Path(tmp) / "test.db",
                                require_auth=False)
                try:
                    server.queue = []
                    for player_id in ("a", "b", "c", "d"):
                        ws = FakeSocket()
                        server.sessions[ws] = {"player_id": player_id, "seat": None,
                                               "match": None}
                        server.queue.append({
                            "ws": ws, "player_id": player_id, "rating": 1000.0,
                            "since": 0.0, "window": 100.0, "deck": None})
                    calls = []
                    sleep_count = 0

                    async def fake_create(a, b):
                        calls.append((a["player_id"], b["player_id"]))
                        if a["player_id"] == "a":
                            raise RuntimeError("injected pair failure")

                    async def fake_sleep(_seconds):
                        nonlocal sleep_count
                        if sleep_count:
                            raise StopLoop
                        sleep_count += 1

                    with patch.object(server, "_create_match", new=fake_create), \
                            patch("server.app.asyncio.sleep", new=fake_sleep), \
                            self.assertLogs("decard.server", level="ERROR") as logs:
                        with self.assertRaises(StopLoop):
                            await server.matchmaking_loop()
                    self.assertEqual(calls, [("a", "b"), ("c", "d")])
                    self.assertEqual({q["player_id"] for q in server.queue}, {"a", "b"})
                    self.assertIn("matchmaking_pair_failed", "\n".join(logs.output))
                finally:
                    server.close()
        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
