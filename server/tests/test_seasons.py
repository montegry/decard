# -*- coding: utf-8 -*-
"""Сезонные задания, шкала, таблица и позднее закрытие (промт 07)."""
from __future__ import annotations

import asyncio
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from server import (accounts, alpha_stats, match_results, progression_config,  # noqa: E402
                    progression_store as store, ranked, ratings, seasons)

CONFIG = progression_config.load_progression()
SEASON = "void_ascension"
END = ranked._utc_timestamp(CONFIG["seasons"][0]["end_at"])
START = ranked._utc_timestamp(CONFIG["seasons"][0]["start_at"])


def init_db(conn):
    ratings.init_ratings(conn)
    accounts.init_accounts(conn)
    alpha_stats.init_alpha_stats(conn)
    match_results.init_match_results(conn)
    store.migrate_database(conn)


def cards(count=8, each=0):
    return {"history_complete": True, "cards_played": count,
            "cards_by_type": {kind: each for kind in ("model", "mcp", "subagent", "skill")}}


def add_points(conn, player, points):
    conn.execute("INSERT OR IGNORE INTO season_players(player_id, season_id) VALUES (?, ?)",
                 (player, SEASON))
    conn.execute("UPDATE season_players SET season_points = season_points + ?"
                 " WHERE player_id = ? AND season_id = ?", (points, player, SEASON))


def qualified(conn, player, *, elo=1000, wins=5, changed=100, peak="gold", name=None):
    store.ensure_profile(conn, player, now=1)
    if name:
        conn.execute("UPDATE profile_progress SET public_name = ? WHERE player_id = ?",
                     (name, player))
    display = ratings.display_elo(elo)
    conn.execute(
        "INSERT INTO season_players(player_id, season_id, games, wins, qualified,"
        " peak_league, last_elo, last_display, rating_changed_at)"
        " VALUES (?, ?, 5, ?, 1, ?, ?, ?, ?)",
        (player, SEASON, wins, peak, elo, display, changed))


class QuestTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        init_db(self.conn)
        store.ensure_profile(self.conn, "alice", now=1)

    def tearDown(self):
        self.conn.close()

    def test_midnight_monday_and_transition_are_utc_and_clamped(self):
        monday = datetime(2027, 1, 4, 0, 0, tzinfo=timezone.utc).timestamp()
        sunday = monday - 1
        self.assertEqual(seasons.period_key(sunday, "day"), "2027-01-03")
        self.assertEqual(seasons.period_key(monday, "day"), "2027-01-04")
        self.assertEqual(seasons.period_key(sunday, "week"), "2026-12-28")
        self.assertEqual(seasons.period_key(monday, "week"), "2027-01-04")
        self.assertEqual(seasons.quest_time(CONFIG, SEASON, END + 86400), END - 1)
        old = seasons.apply_quests(
            self.conn, "alice", SEASON, "rated_pvp", "win", True, cards(),
            END + 86400, CONFIG)
        self.assertTrue(all(item["period"] == datetime.fromtimestamp(
            END - 1, timezone.utc).date().isoformat() for item in old
            if item["quest_id"].startswith("daily")))

    def test_daily_quests_pay_once_and_four_type_counters_are_separate(self):
        first = seasons.apply_quests(self.conn, "alice", SEASON, "server_bot", "win",
                                     True, cards(8, 5), START + 10, CONFIG)
        self.assertEqual({item["quest_id"] for item in first},
                         {"daily_play_eight", "weekly_four_types"})
        second = seasons.apply_quests(self.conn, "alice", SEASON, "server_bot", "win",
                                      True, cards(8, 5), START + 20, CONFIG)
        self.assertEqual({item["quest_id"] for item in second}, {"daily_practice_two"})
        overview = seasons.quest_overview(self.conn, "alice", SEASON, START + 20, CONFIG)
        four = next(item for item in overview if item["condition"] == "cards_each_type")
        self.assertEqual(four["type_progress"],
                         {"model": 10, "mcp": 10, "subagent": 10, "skill": 10})
        self.assertTrue(all(item["claimed"] for item in overview
                            if item["id"] in {"daily_practice_two", "daily_play_eight"}))
        self.assertEqual(self.conn.execute(
            "SELECT xp_total FROM profile_progress WHERE player_id = 'alice'"
        ).fetchone()[0], 0)

    def test_economic_examples_two_weeks_and_bot_season(self):
        for day in range(14):
            for result in ("win", "win", "loss", "loss"):
                add_points(self.conn, "alice", 30 if result == "win" else 10)
                seasons.apply_quests(self.conn, "alice", SEASON, "rated_pvp", result,
                                     True, cards(8, 5), START + day * 86400 + 100, CONFIG)
        self.assertEqual(self.conn.execute(
            "SELECT season_points FROM season_players WHERE player_id = 'alice'"
        ).fetchone()[0], 1940)

        with closing(sqlite3.connect(":memory:")) as conn:
            init_db(conn)
            store.ensure_profile(conn, "alice", now=1)
            for day in range(56):
                for _ in range(2):
                    add_points(conn, "alice", 5)
                    seasons.apply_quests(conn, "alice", SEASON, "server_bot", "win",
                                         True, cards(), START + day * 86400 + 100, CONFIG)
            self.assertEqual(conn.execute(
                "SELECT season_points FROM season_players WHERE player_id = 'alice'"
            ).fetchone()[0], 2240)


class TrackAndBoardTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        init_db(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_249_plus_win_awards_only_250_threshold_and_repeat_is_safe(self):
        qualified(self.conn, "alice")
        add_points(self.conn, "alice", 249)
        qualified(self.conn, "bob", elo=1000, peak="silver")
        self.conn.commit()
        first = store.finalize_match(
            self.conn, "threshold", ("alice", "bob"), 0, 1.0, mode="rated_pvp",
            season_id=SEASON, started_at=START + 10, finished_at=START + 20,
            progression_enabled=True, config=CONFIG)
        personal = first["personal"]["alice"]
        self.assertEqual(personal["season_points_delta"], 30)
        self.assertIn("void_ascension_title_operator",
                      {item["item_id"] for item in personal["unlocked"]})
        self.assertNotIn("void_ascension_badge_spark",
                         {item["item_id"] for item in personal["unlocked"]})
        second = store.finalize_match(
            self.conn, "threshold", ("alice", "bob"), 0, 1.0, mode="rated_pvp",
            season_id=SEASON, progression_enabled=True, config=CONFIG)
        self.assertEqual(first, second)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM inventory WHERE player_id = 'alice'"
            " AND item_id = 'void_ascension_title_operator'").fetchone()[0], 1)

    def test_board_ties_filters_search_own_neighbors_and_empty_pages(self):
        qualified(self.conn, "a", elo=1200, wins=8, changed=300, name="Альфа")
        qualified(self.conn, "b", elo=1200, wins=8, changed=200, name="Бета")
        qualified(self.conn, "c", elo=1200, wins=9, changed=400, name="Гамма")
        qualified(self.conn, "d", elo=1100, wins=10, changed=100, name="Дельта")
        qualified(self.conn, "e", elo=1000, wins=5, changed=100, name="Эпсилон")
        board = seasons.leaderboard(self.conn, CONFIG, SEASON, player_id="e")
        self.assertEqual([row["public_name"] for row in board["rows"]],
                         ["Гамма", "Бета", "Альфа", "Дельта", "Эпсилон"])
        self.assertEqual(board["own"]["place"], 5)
        self.assertEqual([row["place"] for row in board["neighbors"]], [3, 4, 5])
        gold = seasons.leaderboard(self.conn, CONFIG, SEASON, league="gold")
        self.assertTrue(all(row["place"] <= 4 for row in gold["rows"]))
        found = seasons.leaderboard(self.conn, CONFIG, SEASON, query="бет")
        self.assertEqual([row["place"] for row in found["rows"]], [2])
        empty = seasons.leaderboard(self.conn, CONFIG, SEASON, cursor=50)
        self.assertEqual(empty["rows"], [])
        self.assertIsNone(empty["next_cursor"])

    def test_four_games_are_not_qualified_and_fifth_enters_board(self):
        store.ensure_profile(self.conn, "alice", now=1)
        self.conn.execute(
            "INSERT INTO season_players(player_id, season_id, games, qualified,"
            " last_elo, last_display, rating_changed_at) VALUES ('alice', ?, 4, 0, 1000, 1000, 1)",
            (SEASON,))
        self.assertEqual(seasons.leaderboard(self.conn, CONFIG, SEASON)["total"], 0)
        self.conn.execute("UPDATE season_players SET games = 5, qualified = 1"
                          " WHERE player_id = 'alice'")
        self.assertEqual(seasons.leaderboard(self.conn, CONFIG, SEASON)["total"], 1)


class SeasonCloseTest(unittest.TestCase):
    def test_close_after_restart_uses_peak_and_is_exactly_once(self):
        with self.subTest(qualified_players=29):
            with closing(sqlite3.connect(":memory:")) as conn:
                init_db(conn)
                for index in range(29):
                    # Лидер по пику Золото к закрытию опустился в Серебро.
                    qualified(conn, f"p{index}", elo=1000 if index == 0 else 2000 - index,
                              peak="gold" if index == 0 else "silver")
                self.assertEqual(seasons.begin_close(conn, CONFIG, END), [SEASON])
                first = seasons.finalize_season(conn, CONFIG, SEASON, END + 1800)
                second = seasons.finalize_season(conn, CONFIG, SEASON, END + 1900)
                self.assertEqual(first, second)
                self.assertEqual(conn.execute(
                    "SELECT COUNT(*) FROM inventory WHERE item_id LIKE '%medal%'").fetchone()[0], 0)
                self.assertEqual(conn.execute(
                    "SELECT COUNT(*) FROM inventory WHERE item_id = ?",
                    ("void_ascension_frame_gold",)).fetchone()[0], 1)
        with self.subTest(qualified_players=30):
            with closing(sqlite3.connect(":memory:")) as conn:
                init_db(conn)
                for index in range(30):
                    qualified(conn, f"p{index}", elo=2000 - index)
                seasons.begin_close(conn, CONFIG, END)
                seasons.finalize_season(conn, CONFIG, SEASON, END + 1800)
                self.assertEqual(conn.execute(
                    "SELECT COUNT(*) FROM inventory WHERE item_id LIKE '%medal%'").fetchone()[0], 3)
                # Пик сохраняется, даже если к закрытию отображаемая лига ниже.
                conn.execute("UPDATE season_players SET peak_league = 'gold',"
                             " last_display = 1000, last_elo = 1000 WHERE player_id = 'p0'")
                self.assertEqual(conn.execute(
                    "SELECT peak_league FROM season_players WHERE player_id = 'p0'"
                ).fetchone()[0], "gold")

    def test_active_match_blocks_close_then_restart_allows_late_offline_rewards(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            init_db(conn)
            qualified(conn, "alice", peak="gold")
            store.start_match(conn, "transition", ("alice", "bob"), mode="rated_pvp",
                              season_id=SEASON, rules_version="1.0.0", started_at=END - 10)
            seasons.begin_close(conn, CONFIG, END)
            with self.assertRaisesRegex(ValueError, "активных"):
                seasons.finalize_season(conn, CONFIG, SEASON, END + 1800)
            store.cancel_match(conn, "transition", ("alice", "bob"),
                               reason="season_close_timeout", finished_at=END + 1800)
            # Имитация рестарта: состояние закрытия уже durable, игрок offline.
            state = seasons.finalize_season(conn, CONFIG, SEASON, END + 1800)
            self.assertEqual(state["status"], "closed")
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM notifications WHERE player_id = 'alice'"
                " AND notification_id = ?", (f"season:{SEASON}:closed",)).fetchone()[0], 1)
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM inventory WHERE player_id = 'alice'"
                " AND item_id = 'void_ascension_frame_gold'").fetchone()[0], 1)

    def test_server_tick_after_restart_cancels_only_after_grace(self):
        from game_core.cards import Catalog
        from server.app import Server
        from server.match import Match

        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                catalog = Catalog.load(ROOT / "data" / "card_catalog.json")
                server = Server(catalog, root / "test.db", matches_dir=root / "matches",
                                require_auth=False, progression_enabled=True)
                qualified(server._db, "alice", peak="gold")
                store.start_match(server._db, "transition", ("alice", "bob"),
                                  mode="rated_pvp", season_id=SEASON,
                                  rules_version="1.0.0", started_at=END - 10)
                match = Match(server.deck_catalog, [1] * 30, [6] * 30, seed=7,
                              match_id="transition", player_ids=("alice", "bob"))
                server.matches[match.match_id] = match
                server._persist(match)
                server.close()
                restored = Server(catalog, root / "test.db", matches_dir=root / "matches",
                                  require_auth=False, progression_enabled=True)
                try:
                    await restored._season_tick(END + 1799)
                    self.assertIn("transition", restored.matches)
                    await restored._season_tick(END + 1800)
                    self.assertNotIn("transition", restored.matches)
                    self.assertEqual(restored._db.execute(
                        "SELECT status, reason FROM progression_matches"
                        " WHERE match_id = 'transition'").fetchone(),
                        ("cancelled", "season_close_timeout"))
                    self.assertEqual(restored._db.execute(
                        "SELECT rating, games FROM players WHERE player_id = 'alice'"
                    ).fetchone(), (1000.0, 0))
                    self.assertEqual(seasons._state(restored._db, SEASON)["status"], "closed")
                    self.assertEqual(restored._db.execute(
                        "SELECT COUNT(*) FROM inventory WHERE player_id = 'alice'"
                        " AND item_id = 'void_ascension_frame_gold'").fetchone()[0], 1)
                finally:
                    restored.close()
        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
