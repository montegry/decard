# -*- coding: utf-8 -*-
from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from server import accounts, match_results, progression_store as store, ratings  # noqa: E402
from server.app import Server  # noqa: E402
from server.match import Match  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


def init_old(conn):
    from server import alpha_stats
    ratings.init_ratings(conn)
    accounts.init_accounts(conn)
    alpha_stats.init_alpha_stats(conn)
    match_results.init_match_results(conn)


def finalize(conn, match_id="m1", winner=0, score0=1.0):
    return store.finalize_match(
        conn, match_id, ("alice", "bob"), winner, score0,
        mode="rated_pvp", started_at=100.0, finished_at=200.0,
        season_id="void_ascension", rules_version="1.0.0",
        final_state={"winner": winner}, progression_enabled=True)


class MigrationTest(unittest.TestCase):
    def test_backup_repeat_migration_and_verified_restore_preserve_old_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "agentcards.db"
            with closing(sqlite3.connect(db)) as conn:
                init_old(conn)
                conn.execute(
                    "UPDATE players SET rating = 1187, games = 40, wins = 19"
                    " WHERE player_id = 'unused'")
                conn.execute(
                    "INSERT INTO players(player_id, name, rating, games, wins)"
                    " VALUES ('old-player', 'Старое имя', 1187, 40, 19)")
                conn.execute(
                    "INSERT INTO accounts VALUES (?, ?, ?, ?, ?)",
                    ("old-player", "Старое имя", "salt", "hash", 123))
                conn.execute(
                    "INSERT INTO match_results VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ("legacy-1", "old-player", "other", 0, 1.0, "{}", 100.0))
                conn.commit()
            backup = store.migrate_path(db, root / "backups", now=1000)
            self.assertIsNotNone(backup)
            self.assertTrue(backup.is_file())
            self.assertIsNone(store.migrate_path(db, root / "backups", now=1001))
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute(
                    "SELECT rating, games, wins FROM players WHERE player_id = 'old-player'"
                ).fetchone(), (1187, 40, 19))
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0], 1)
                self.assertEqual(conn.execute(
                    "SELECT COUNT(*) FROM match_results WHERE match_id = 'legacy-1'"
                ).fetchone()[0], 1)
                self.assertEqual(conn.execute(
                    "SELECT COUNT(*) FROM schema_migrations").fetchone()[0], 1)
            restored = root / "restored.db"
            store.restore_backup(backup, restored)
            with closing(sqlite3.connect(restored)) as conn:
                self.assertEqual(conn.execute(
                    "SELECT rating, games, wins FROM players WHERE player_id = 'old-player'"
                ).fetchone(), (1187, 40, 19))
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")


class FinalizeTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        init_old(self.conn)
        store.migrate_database(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_exactly_once_records_both_players_and_separate_mode_stats(self):
        first = finalize(self.conn)
        second = finalize(self.conn)
        self.assertEqual(first, second)
        with self.assertRaisesRegex(ValueError, "другого результата"):
            finalize(self.conn, winner=1, score0=0.0)
        self.assertEqual(first["new_ratings"], {"alice": 1016.0, "bob": 984.0})
        self.assertEqual(self.conn.execute(
            "SELECT games, wins FROM players WHERE player_id = 'alice'").fetchone(), (1, 1))
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM participant_results").fetchone()[0], 2)
        self.assertEqual(self.conn.execute(
            "SELECT games, wins, losses, draws FROM mode_stats"
            " WHERE player_id = 'alice' AND mode = 'rated_pvp'").fetchone(), (1, 1, 0, 0))
        self.assertEqual(self.conn.execute(
            "SELECT games, wins, losses, draws FROM mode_stats"
            " WHERE player_id = 'bob' AND mode = 'rated_pvp'").fetchone(), (1, 0, 1, 0))
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM notifications").fetchone()[0], 2)
        self.assertEqual(self.conn.execute(
            "SELECT rules_version, status FROM progression_matches").fetchone(),
            ("1.0.0", "finished"))

    def test_transaction_rolls_back_rating_and_participants_on_midpoint_crash(self):
        store.start_match(self.conn, "m1", ("alice", "bob"), mode="rated_pvp",
                          season_id="void_ascension", rules_version="1.0.0", started_at=100)
        original = match_results.record_result
        def crash_after_old_result(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError("crash_after_rating")
        with mock.patch("server.progression_store.match_results.record_result",
                        side_effect=crash_after_old_result):
            with self.assertRaisesRegex(RuntimeError, "crash_after_rating"):
                finalize(self.conn)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM players WHERE player_id = 'alice'").fetchone()[0], 0)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM match_results").fetchone()[0], 0)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM participant_results").fetchone()[0], 0)
        self.assertEqual(self.conn.execute(
            "SELECT status FROM progression_matches").fetchone()[0], "active")
        recovered = finalize(self.conn)
        self.assertEqual(recovered["new_ratings"]["alice"], 1016.0)
        self.assertEqual(self.conn.execute(
            "SELECT games FROM players WHERE player_id = 'alice'").fetchone()[0], 1)

    def test_legacy_durable_result_is_archived_without_second_count(self):
        match_results.record_result(self.conn, "old", ("alice", "bob"), 0, 1.0,
                                    finished_at=100)
        before = self.conn.execute(
            "SELECT rating, games, wins FROM players WHERE player_id = 'alice'").fetchone()
        store.finalize_match(self.conn, "old", ("alice", "bob"), 0, 1.0,
                             finished_at=200)
        after = self.conn.execute(
            "SELECT rating, games, wins FROM players WHERE player_id = 'alice'").fetchone()
        self.assertEqual(after, before)
        self.assertEqual(self.conn.execute(
            "SELECT mode FROM progression_matches WHERE match_id = 'old'").fetchone()[0],
            "legacy")
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM mode_stats").fetchone()[0], 0)
        self.assertEqual(self.conn.execute(
            "SELECT credited FROM participant_results WHERE match_id = 'old'"
            " AND player_id = 'alice'").fetchone()[0], 0)

    def test_concurrent_calls_do_not_duplicate_rewards_or_elo(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "test.db"
            with closing(sqlite3.connect(db)) as conn:
                init_old(conn)
                store.migrate_database(conn)
                store.start_match(conn, "m1", ("alice", "bob"), mode="rated_pvp",
                                  season_id="void_ascension", rules_version="1.0.0",
                                  started_at=100)
            barrier = threading.Barrier(2)
            errors = []
            def worker():
                try:
                    with closing(sqlite3.connect(db, timeout=10)) as conn:
                        barrier.wait(timeout=5)
                        finalize(conn)
                except Exception as exc:
                    errors.append(exc)
            threads = [threading.Thread(target=worker) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=15)
            self.assertFalse(errors)
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute(
                    "SELECT games FROM players WHERE player_id = 'alice'").fetchone()[0], 1)
                self.assertEqual(conn.execute(
                    "SELECT COUNT(*) FROM participant_results").fetchone()[0], 2)
                self.assertEqual(conn.execute(
                    "SELECT COUNT(*) FROM notifications").fetchone()[0], 2)


class DeliveryRecoveryTest(unittest.TestCase):
    def test_snapshot_survives_failed_commit_and_delivery_failure_is_recoverable(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                server = Server(CATALOG, root / "test.db", matches_dir=root / "matches",
                                require_auth=False, progression_enabled=True)
                try:
                    match = Match(server.deck_catalog, [1] * 30, [6] * 30, seed=7,
                                  match_id="1", player_ids=("alice", "bob"))
                    match.engine.state.players[1].hero_hp = 0
                    match.engine.state.phase = "game_over"
                    match.engine.state.winner = 0
                    match._maybe_finish()
                    server.matches["1"] = match
                    server._persist(match)
                    primary, _, _ = server._snapshot_paths("1")
                    with mock.patch.object(server, "_record_match_result",
                                           side_effect=RuntimeError("before_commit")):
                        with self.assertRaisesRegex(RuntimeError, "before_commit"):
                            await server._finish_match(match)
                    self.assertTrue(primary.exists())

                    class BrokenSocket:
                        async def send(self, raw):
                            raise RuntimeError("delivery_lost")
                    broken = BrokenSocket()
                    server.sessions[broken] = {"player_id": "alice", "seat": 0,
                                               "match": match}
                    await server._finish_match(match)  # доставка падает, commit сохраняется
                    self.assertFalse(primary.exists())
                    await server._finish_match(match)
                    self.assertEqual(server._db.execute(
                        "SELECT games FROM players WHERE player_id = 'alice'").fetchone()[0], 1)
                    self.assertEqual(server._db.execute(
                        "SELECT COUNT(*) FROM participant_results").fetchone()[0], 2)
                finally:
                    server.close()
        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
