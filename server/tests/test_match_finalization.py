# Exactly-once фиксация результата матча и восстановление после рестарта (R2).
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
from server.match import Match  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


class FakeSocket:
    def __init__(self):
        self.messages = []

    async def send(self, raw):
        self.messages.append(json.loads(raw))


def finished_match(server: Server, match_id: str = "1") -> Match:
    match = Match(server.deck_catalog, [1] * 30, [6] * 30, seed=7,
                  match_id=match_id, player_ids=("alice", "bob"))
    match.engine.state.players[1].hero_hp = 0
    match.engine.state.phase = "game_over"
    match.engine.state.winner = 0
    match._maybe_finish()
    return match


class MatchFinalizationTest(unittest.TestCase):
    def test_repeated_finish_does_not_duplicate_stats_or_elo(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                server = Server(CATALOG, db_path=Path(tmp) / "test.db",
                                require_auth=False)
                try:
                    match = finished_match(server)
                    server.matches[match.match_id] = match
                    sockets = [FakeSocket(), FakeSocket()]
                    for seat, ws in enumerate(sockets):
                        server.sessions[ws] = {
                            "player_id": match.player_ids[seat], "seat": seat,
                            "match": match}
                    await server._finish_match(match)
                    first_games = server._db.execute(
                        "SELECT games, wins FROM players WHERE player_id = 'alice'"
                    ).fetchone()
                    await server._finish_match(match)
                    second_games = server._db.execute(
                        "SELECT games, wins FROM players WHERE player_id = 'alice'"
                    ).fetchone()
                    self.assertEqual(first_games, (1, 1))
                    self.assertEqual(second_games, first_games)
                    count = server._db.execute(
                        "SELECT COUNT(*) FROM alpha_matches WHERE match_id = '1'"
                    ).fetchone()[0]
                    self.assertEqual(count, 1)
                finally:
                    server.close()
        asyncio.run(scenario())

    def test_over_snapshot_is_finalized_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "test.db"
            matches_dir = root / "matches"
            first = Server(CATALOG, db_path=db_path, matches_dir=matches_dir,
                           require_auth=False)
            match = finished_match(first)
            first.matches[match.match_id] = match
            first._persist(match)
            first.close()

            second = Server(CATALOG, db_path=db_path, matches_dir=matches_dir,
                            require_auth=False)
            try:
                row = second._db.execute(
                    "SELECT games, wins FROM players WHERE player_id = 'alice'"
                ).fetchone()
                self.assertEqual(row, (1, 1))
                count = second._db.execute(
                    "SELECT COUNT(*) FROM alpha_matches WHERE match_id = '1'"
                ).fetchone()[0]
                self.assertEqual(count, 1)
                self.assertNotIn("1", second.matches)
                primary, backup, _ = second._snapshot_paths("1")
                self.assertFalse(primary.exists())
                self.assertFalse(backup.exists())
            finally:
                second.close()
    def test_completed_match_id_is_not_reused_after_restart(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                db_path = root / "test.db"
                matches_dir = root / "matches"
                first = Server(CATALOG, db_path=db_path, matches_dir=matches_dir,
                               require_auth=False)
                match = finished_match(first)
                first.matches[match.match_id] = match
                first._persist(match)
                first.close()

                second = Server(CATALOG, db_path=db_path, matches_dir=matches_dir,
                                seed=7, require_auth=False)
                try:
                    ws = FakeSocket()
                    second.sessions[ws] = {"player_id": "alice", "seat": None,
                                           "match": None}
                    await second._on_play_bot(ws, {})
                    found = next(m for m in ws.messages if m["type"] == "match_found")
                    self.assertEqual(found["match_id"], "2")
                finally:
                    second.close()
        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
