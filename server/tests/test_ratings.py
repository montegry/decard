# -*- coding: utf-8 -*-
"""W4: рейтинги Elo и таблица players (ADR-0005 §5)."""
from __future__ import annotations

import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from server import ratings  # noqa: E402


class RatingsTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        ratings.init_ratings(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_new_player_defaults(self):
        p = ratings.get_or_create_player(self.conn, "alice", "Alice")
        self.assertEqual(p["rating"], ratings.START_RATING)
        self.assertEqual(p["games"], 0)
        # повторный вызов не дублирует
        p2 = ratings.get_or_create_player(self.conn, "alice", "Alice")
        self.assertEqual(p2["player_id"], "alice")

    def test_equal_ratings_winner_gains_16(self):
        out = ratings.apply_elo(self.conn, "a", "b", 1.0)
        self.assertEqual(out["a"], 1016.0)
        self.assertEqual(out["b"], 984.0)

    def test_draw_equal_ratings_no_change(self):
        out = ratings.apply_elo(self.conn, "a", "b", 0.5)
        self.assertEqual(out["a"], 1000.0)
        self.assertEqual(out["b"], 1000.0)

    def test_upset_gives_more_points(self):
        # слабый (800) обыгрывает сильного (1200): выигрыш > 16
        self.conn.execute("UPDATE players SET rating = 800 WHERE player_id = 'weak'")
        ratings.get_or_create_player(self.conn, "weak", "w")
        ratings.get_or_create_player(self.conn, "strong", "s")
        self.conn.execute("UPDATE players SET rating = 800 WHERE player_id = 'weak'")
        self.conn.execute("UPDATE players SET rating = 1200 WHERE player_id = 'strong'")
        self.conn.commit()
        out = ratings.apply_elo(self.conn, "weak", "strong", 1.0)
        self.assertGreater(out["weak"] - 800, 16)

    def test_games_and_wins_counted(self):
        ratings.apply_elo(self.conn, "a", "b", 1.0)
        ratings.apply_elo(self.conn, "a", "b", 0.0)
        a = ratings.get_or_create_player(self.conn, "a", "a")
        self.assertEqual(a["games"], 2)
        self.assertEqual(a["wins"], 1)


if __name__ == "__main__":
    unittest.main()
