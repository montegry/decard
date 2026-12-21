# -*- coding: utf-8 -*-
"""Контрольные примеры Elo, лиг и сезонной калибровки (промт 03)."""
from __future__ import annotations

import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from server import (accounts, alpha_stats, match_results, progression_config,  # noqa: E402
                    progression_store as store, ranked, ratings)

CONFIG = progression_config.load_progression()
SEASON = "void_ascension"


class RankedProgressionTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        ratings.init_ratings(self.conn)
        accounts.init_accounts(self.conn)
        alpha_stats.init_alpha_stats(self.conn)
        match_results.init_match_results(self.conn)
        store.migrate_database(self.conn)

    def tearDown(self):
        self.conn.close()

    def set_rating(self, player_id: str, value: float):
        ratings.get_or_create_player(self.conn, player_id, player_id)
        self.conn.execute("UPDATE players SET rating = ? WHERE player_id = ?",
                          (value, player_id))
        self.conn.commit()

    def finish(self, match_id: str, players=("alice", "bob"), winner=0, score0=1.0):
        return store.finalize_match(
            self.conn, match_id, players, winner, score0, mode="rated_pvp",
            started_at=100.0, finished_at=200.0, season_id=SEASON,
            rules_version="1.0.0", progression_enabled=True, config=CONFIG)

    def test_display_rounding_and_every_league_boundary(self):
        self.assertEqual(ratings.display_elo(1099.49), 1099)
        self.assertEqual(ratings.display_elo(1099.5), 1100)
        expected = {
            899: "bronze", 900: "silver", 1099: "silver", 1100: "gold",
            1299: "gold", 1300: "platinum", 1499: "platinum",
            1500: "diamond", 1699: "diamond", 1700: "architect",
        }
        for value, league in expected.items():
            with self.subTest(value=value):
                self.assertEqual(ranked.league_for(CONFIG, value)["id"], league)

    def test_equal_win_draw_and_upset_use_full_precision(self):
        first = self.finish("equal")
        self.assertEqual(first["new_ratings"], {"alice": 1016.0, "bob": 984.0})
        self.assertEqual(first["personal"]["alice"]["previous_display"], 1000)
        self.assertEqual(first["personal"]["alice"]["new_display"], 1016)
        self.assertEqual(first["personal"]["alice"]["elo_delta"], 16)
        total = self.conn.execute("SELECT SUM(rating) FROM players").fetchone()[0]
        self.assertAlmostEqual(total, 2000.0)

        draw = self.finish("draw", players=("carol", "dave"), winner=None, score0=0.5)
        self.assertEqual(draw["new_ratings"], {"carol": 1000.0, "dave": 1000.0})

        self.set_rating("weak", 1000)
        self.set_rating("strong", 1200)
        upset = self.finish("upset", players=("weak", "strong"))
        self.assertEqual(upset["personal"]["weak"]["new_display"], 1024)
        self.assertEqual(upset["personal"]["strong"]["new_display"], 1176)
        self.assertEqual(upset["personal"]["weak"]["elo_delta"], 24)
        self.assertEqual(upset["personal"]["strong"]["elo_delta"], -24)
        self.assertAlmostEqual(self.conn.execute(
            "SELECT rating FROM players WHERE player_id = 'weak'").fetchone()[0]
            + self.conn.execute(
                "SELECT rating FROM players WHERE player_id = 'strong'").fetchone()[0],
            2200.0)

    def test_four_draws_then_win_qualifies_and_start_is_not_peak(self):
        for index in range(4):
            response = self.finish(
                f"cal-{index}", players=("alice", f"opponent-{index}"),
                winner=None, score0=0.5)
            ranked_result = response["personal"]["alice"]["ranked"]
            self.assertEqual(ranked_result["calibration_games"], index + 1)
            self.assertFalse(ranked_result["qualified"])
            self.assertIsNone(ranked_result["league"])
            self.assertIsNone(ranked_result["peak_league"])
        fifth = self.finish("cal-5", players=("alice", "opponent-5"))
        ranked_result = fifth["personal"]["alice"]["ranked"]
        self.assertEqual(fifth["personal"]["alice"]["new_display"], 1016)
        self.assertEqual(ranked_result["calibration_games"], 5)
        self.assertTrue(ranked_result["calibration_complete"])
        self.assertEqual(ranked_result["league"], "silver")
        self.assertEqual(ranked_result["peak_league"], "silver")
        self.assertEqual(self.conn.execute(
            "SELECT games, wins, draws FROM season_players"
            " WHERE player_id = 'alice' AND season_id = ?", (SEASON,)).fetchone(),
            (5, 1, 4))

    def test_qualified_1090_winner_gets_1106_gold_and_peak_survives_demotion(self):
        self.set_rating("alice", 1090)
        self.set_rating("bob", 1090)
        for player_id in ("alice", "bob"):
            self.conn.execute(
                "INSERT INTO season_players"
                "(player_id, season_id, games, qualified) VALUES (?, ?, 4, 0)",
                (player_id, SEASON))
        self.conn.commit()
        result = self.finish("gold")
        self.assertEqual(result["personal"]["alice"]["new_display"], 1106)
        self.assertEqual(result["personal"]["alice"]["ranked"]["league"], "gold")
        self.assertEqual(result["personal"]["alice"]["ranked"]["peak_league"], "gold")

        self.set_rating("carol", 1106)
        demotion = self.finish(
            "demotion", players=("alice", "carol"), winner=1, score0=0.0)
        self.assertEqual(demotion["personal"]["alice"]["new_display"], 1090)
        self.assertEqual(demotion["personal"]["alice"]["ranked"]["league"], "silver")
        self.assertEqual(demotion["personal"]["alice"]["ranked"]["peak_league"], "gold")

    def test_streak_and_repeat_finalize_do_not_count_twice(self):
        first = self.finish("streak")
        repeat = self.finish("streak")
        self.assertEqual(first, repeat)
        row = self.conn.execute(
            "SELECT games, current_streak, best_streak FROM season_players"
            " WHERE player_id = 'alice'").fetchone()
        self.assertEqual(row, (1, 1, 1))

    def test_bot_adds_only_points_and_disabled_progression_touches_no_season(self):
        self.set_rating("alice", 1187)
        store.finalize_match(
            self.conn, "bot", ("alice", "bot"), 0, 1.0, mode="server_bot",
            season_id=SEASON, progression_enabled=True, config=CONFIG)
        store.finalize_match(
            self.conn, "disabled", ("bob", "carol"), 0, 1.0, mode="rated_pvp",
            season_id=SEASON, progression_enabled=False, config=CONFIG)
        self.assertEqual(self.conn.execute(
            "SELECT games, season_points FROM season_players"
            " WHERE player_id = 'alice' AND season_id = ?", (SEASON,)).fetchone(), (0, 5))
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM season_players WHERE player_id IN ('bob', 'carol')"
        ).fetchone()[0], 0)
        self.assertEqual(self.conn.execute(
            "SELECT rating FROM players WHERE player_id = 'alice'").fetchone()[0], 1187)

    def test_season_start_inclusive_and_end_exclusive(self):
        start = ranked._utc_timestamp(CONFIG["seasons"][0]["start_at"])
        end = ranked._utc_timestamp(CONFIG["seasons"][0]["end_at"])
        self.assertIsNone(ranked.season_at(CONFIG, start - 0.001))
        self.assertEqual(ranked.season_at(CONFIG, start)["id"], SEASON)
        self.assertEqual(ranked.season_at(CONFIG, end - 0.001)["id"], SEASON)
        self.assertIsNone(ranked.season_at(CONFIG, end))


if __name__ == "__main__":
    unittest.main()
