# -*- coding: utf-8 -*-
"""Статистика альфы: входы, уникальные игроки, матчи и legacy audit."""
from __future__ import annotations

import asyncio
import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from game_core.state import Minion  # noqa: E402
from server import alpha_stats, ratings  # noqa: E402
from server.app import Server  # noqa: E402
from server.match import Match  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


class AlphaReportTest(unittest.TestCase):
    def test_report_combines_db_and_legacy_audit_without_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "stats.db"
            conn = sqlite3.connect(db_path)
            ratings.init_ratings(conn)
            alpha_stats.init_alpha_stats(conn)
            ratings.get_or_create_player(conn, "alice", "alice")
            ratings.get_or_create_player(conn, "bob", "bob")
            alpha_stats.record_login(conn, "alice", 100)
            alpha_stats.record_login(conn, "bob", 200)
            alpha_stats.record_login(conn, "alice", 300)
            alpha_stats.record_match(conn, "new-pvp", ("alice", "bob"), 0, 1000)
            alpha_stats.record_match(conn, "new-bot", ("alice", "bot"), 1, 1100)
            ratings.apply_elo(conn, "alice", "bob", 1.0)
            ratings.record_game(conn, "alice", False)
            conn.close()

            audit = root / "audit"
            audit.mkdir()
            (audit / "match_legacy.ndjson").write_text(
                '{"ts": 10, "type": "match_start", "players": ["old-a", "old-b"]}\n'
                '{"ts": 100, "type": "event", "kind": "game_over",'
                ' "payload": {"winner": 1}}\n', encoding="utf-8")
            # Тот же новый матч уже есть в alpha_matches: второй раз не считаем.
            (audit / "match_new-pvp.ndjson").write_text(
                '{"ts": 900, "type": "match_start", "players": ["alice", "bob"]}\n'
                '{"ts": 1001, "type": "event", "kind": "game_over",'
                ' "payload": {"winner": 0}}\n', encoding="utf-8")

            report = alpha_stats.build_report(db_path, audit, limit=10)
            self.assertEqual(report["unique_players"], 2)
            self.assertEqual(report["logins_recorded"], 3)
            self.assertEqual(report["completed_matches"], 3)
            self.assertEqual(report["pvp_matches"], 2)
            self.assertEqual(report["bot_matches"], 1)
            self.assertEqual(report["player_games"], 3)
            self.assertEqual([m["match_id"] for m in report["recent_matches"]],
                             ["new-bot", "new-pvp", "legacy"])
            self.assertEqual(report["recent_logins"][0]["player_id"], "alice")
            self.assertIn("Уникальных игроков за всю историю БД: 2",
                          alpha_stats.format_text(report))

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                alpha_stats.main(["--db", str(db_path), "--audit-dir", str(audit),
                                  "--limit", "10", "--json"])
            cli = json.loads(output.getvalue())
            self.assertEqual(cli["completed_matches"], 3)
            self.assertNotIn("token", output.getvalue())
            self.assertNotIn("password", output.getvalue())

    def test_old_database_without_alpha_tables_is_readable(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "old.db"
            conn = sqlite3.connect(db_path)
            ratings.init_ratings(conn)
            ratings.get_or_create_player(conn, "legacy", "legacy")
            conn.close()
            report = alpha_stats.build_report(db_path, Path(tmp) / "missing-audit")
            self.assertEqual(report["unique_players"], 1)
            self.assertFalse(report["login_history_available"])
            self.assertEqual(report["logins_recorded"], 0)
            self.assertEqual(report["completed_matches"], 0)


class FakeSocket:
    def __init__(self):
        self.messages = []

    async def send(self, raw):
        self.messages.append(json.loads(raw))


class AlphaServerIntegrationTest(unittest.TestCase):
    def test_hello_and_finished_match_are_recorded_once_per_event(self):
        asyncio.run(self._scenario())

    async def _scenario(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            server = Server(CATALOG, db_path=root / "server.db", audit_dir=root / "audit",
                            require_auth=False)
            try:
                socket = FakeSocket()
                for _ in range(2):
                    await server._on_hello(socket, {"player_id": "hero", "token": "t"})
                match = Match(server.deck_catalog, [75] * 30, [75] * 30,
                              seed=5, match_id="alpha", audit_dir=root / "audit")
                state = match.engine.state
                state.phase = "attack"
                state.players[1].hero_hp = 1
                state.players[0].board.append(Minion(
                    instance_id=900, card_id=21, attack=6, health=5,
                    summoning_sick=False))
                server.matches[match.match_id] = match
                server.sessions[socket]["match"] = match
                server.sessions[socket]["seat"] = 0
                match.apply_intent(0, {"kind": "attack", "attacker_id": 900,
                                       "target": {"type": "hero"}}, match.seq)
                await server._finish_match(match)
                self.assertEqual(server._db.execute(
                    "SELECT COUNT(*) FROM alpha_logins").fetchone()[0], 2)
                self.assertEqual(server._db.execute(
                    "SELECT COUNT(*) FROM alpha_matches").fetchone()[0], 1)
                db_path = root / "server.db"
            finally:
                server.close()
            report = alpha_stats.build_report(db_path, root / "audit")
            self.assertEqual(report["logins_recorded"], 2)
            self.assertEqual(report["completed_matches"], 1,
                             "DB + audit одного завершения не должны давать два матча")
            self.assertEqual(report["bot_matches"], 0)
            self.assertEqual(report["pvp_matches"], 1)


if __name__ == "__main__":
    unittest.main()
