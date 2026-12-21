# -*- coding: utf-8 -*-
"""XP, уровни, суточный лимит бота и косметический инвентарь (промт 05)."""
from __future__ import annotations

import copy
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from server import (accounts, alpha_stats, match_results, progression_config,  # noqa: E402
                    progression_store as store, ratings, rewards)

CONFIG = progression_config.load_progression()
DAY = 1_800_000_000.0
SEASON = "void_ascension"


def init_db(conn):
    ratings.init_ratings(conn)
    accounts.init_accounts(conn)
    alpha_stats.init_alpha_stats(conn)
    match_results.init_match_results(conn)
    store.migrate_database(conn)


class RewardsTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        init_db(self.conn)

    def tearDown(self):
        self.conn.close()

    def finalize(self, match_id, *, mode="rated_pvp", players=("alice", "bob"),
                 winner=0, score0=1.0, finished_at=DAY, reason="lethal_or_limit",
                 eligible=None, config=None):
        return store.finalize_match(
            self.conn, match_id, players, winner, score0, mode=mode,
            started_at=finished_at - 10, finished_at=finished_at, season_id=SEASON,
            rules_version="1.0.0", reason=reason, progression_enabled=True,
            config=config or CONFIG, reward_eligible=eligible)

    def xp(self, player="alice"):
        return self.conn.execute(
            "SELECT xp_total, level FROM profile_progress WHERE player_id = ?",
            (player,)).fetchone()

    def test_level_control_points_and_total_xp_above_cap(self):
        for total, level in ((0, 1), (99, 1), (100, 2), (225, 3),
                             (550, 5), (1800, 10)):
            with self.subTest(total=total):
                self.assertEqual(rewards.level_progress(CONFIG, total)["level"], level)
        at_two = rewards.level_progress(CONFIG, 100)
        self.assertEqual((at_two["xp_in_level"], at_two["xp_to_next"]), (0, 125))
        capped = rewards.level_progress(CONFIG, 1_000_000)
        self.assertEqual(capped["level"], 50)
        self.assertEqual(capped["xp_total"], 1_000_000)
        self.assertEqual(capped["xp_to_next"], 0)

    def test_rated_win_draw_loss_use_configured_payouts(self):
        cases = (("win", 0, 1.0, 60, 30), ("draw", None, 0.5, 40, 20),
                 ("loss", 1, 0.0, 25, 10))
        for index, (result, winner, score, xp, points) in enumerate(cases):
            with self.subTest(result=result):
                response = self.finalize(f"rated-{index}", winner=winner, score0=score)
                personal = response["personal"]["alice"]
                self.assertEqual(personal["result"], result)
                quest_points = 15 if index == 1 else 0  # второй бой закрывает дневное задание
                self.assertEqual((personal["xp_delta"], personal["season_points_delta"]),
                                 (xp, points + quest_points))
                self.assertEqual(personal["reward_breakdown"]["base"],
                                 {"xp": xp, "season_points": points})
        self.assertEqual(self.xp(), (125, 2))
        self.assertEqual(self.conn.execute(
            "SELECT season_points FROM season_players WHERE player_id = 'alice'"
        ).fetchone()[0], 75)

    def test_crossing_multiple_levels_grants_every_item_exactly_once(self):
        store.ensure_profile(self.conn, "alice", now=DAY)
        self.conn.execute("UPDATE profile_progress SET xp_total = 90 WHERE player_id = 'alice'")
        self.conn.commit()
        config = copy.deepcopy(CONFIG)
        config["payouts"]["rated_pvp"]["win"]["xp"] = 500
        first = self.finalize("multi-level", config=config)["personal"]["alice"]
        second = self.finalize("multi-level", config=config)["personal"]["alice"]
        self.assertEqual(first, second)
        self.assertEqual((first["xp_after"], first["level_after"]), (590, 5))
        self.assertEqual(first["level_progress"]["xp_in_level"], 40)
        self.assertTrue({"badge_first_launch", "back_grid"}.issubset(
            {item["item_id"] for item in first["unlocked"]}))
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM inventory WHERE player_id = 'alice'"
            " AND item_id IN ('badge_first_launch', 'back_grid')").fetchone()[0], 2)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM grant_ledger WHERE player_id = 'alice'"
            " AND source LIKE 'level:%'").fetchone()[0], 2)

    def test_sixth_bot_match_is_free_and_next_utc_day_restores_rewards(self):
        sixth = None
        for index in range(6):
            response = self.finalize(f"bot-{index}", mode="server_bot",
                                     players=("alice", "bot"), finished_at=DAY + index)
            if index == 5:
                sixth = response["personal"]["alice"]
        self.assertEqual(sixth["xp_delta"], 0)
        self.assertEqual(sixth["season_points_delta"], 0)
        self.assertEqual(sixth["reward_reason"], "bot_daily_limit")
        self.assertEqual(rewards.bot_matches_on_day(self.conn, "alice", DAY + 5), 6)
        self.assertEqual(self.xp(), (100, 2))
        next_day = self.finalize("bot-next-day", mode="server_bot",
                                 players=("alice", "bot"), finished_at=DAY + 86400)
        self.assertEqual(next_day["personal"]["alice"]["xp_delta"], 20)
        self.assertEqual(self.xp(), (120, 2))
        self.assertEqual(self.conn.execute(
            "SELECT rating FROM players WHERE player_id = 'alice'").fetchone()[0], 1000.0)

    def test_outcome_exception_precedes_payout_and_zero_modes_explain_reason(self):
        surrendered = self.finalize(
            "surrender", mode="server_bot", players=("alice", "bot"), winner=1,
            score0=0.0, reason="surrender", eligible={"alice": False})
        self.assertEqual(surrendered["personal"]["alice"]["xp_delta"], 0)
        self.assertEqual(surrendered["personal"]["alice"]["reward_reason"], "left_match")
        for mode in ("private", "local", "test", "training"):
            with self.subTest(mode=mode):
                response = self.finalize(f"zero-{mode}", mode=mode)
                self.assertEqual(response["personal"]["alice"]["xp_delta"], 0)
                self.assertEqual(response["personal"]["alice"]["reward_reason"],
                                 "mode_not_rewarded")

    def test_failure_after_reward_rolls_back_everything_and_can_resume(self):
        store.start_match(self.conn, "rollback", ("alice", "bob"), mode="rated_pvp",
                          season_id=SEASON, rules_version="1.0.0", started_at=DAY - 10)
        original = rewards.apply_match_rewards

        def crash_after_rewards(*args, **kwargs):
            result = original(*args, **kwargs)
            raise RuntimeError("after_xp")

        with mock.patch("server.progression_store.rewards.apply_match_rewards",
                        side_effect=crash_after_rewards):
            with self.assertRaisesRegex(RuntimeError, "after_xp"):
                self.finalize("rollback")
        self.assertEqual(self.xp(), (0, 1))
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM grant_ledger").fetchone()[0], 0)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM match_results WHERE match_id = 'rollback'").fetchone()[0], 0)
        recovered = self.finalize("rollback")["personal"]["alice"]
        self.assertEqual(recovered["xp_delta"], 60)
        self.assertEqual(self.xp(), (60, 1))


class InventoryTest(unittest.TestCase):
    def test_equipment_is_owned_idempotent_and_persistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "inventory.db"
            with closing(sqlite3.connect(db)) as conn:
                init_db(conn)
                store.ensure_profile(conn, "alice", now=DAY)
                item = rewards.grant_item(
                    conn, "alice", "frame_azure", source="level:10", period="",
                    config=CONFIG, granted_at=DAY)
                self.assertEqual(item["name"], "Лазурь")
                conn.commit()
                self.assertIsNone(rewards.grant_item(
                    conn, "alice", "frame_azure", source="level:10", period="",
                    config=CONFIG, granted_at=DAY + 1))
                for _ in range(2):
                    equipped = rewards.equip_item(
                        conn, "alice", "avatar_frame", "frame_azure", CONFIG)
                    self.assertEqual(equipped["item_id"], "frame_azure")
                with self.assertRaisesRegex(rewards.InventoryError, "не принадлежит"):
                    rewards.equip_item(conn, "alice", "avatar_frame", "frame_pulsar", CONFIG)
                with self.assertRaises(rewards.InventoryError):
                    rewards.equip_item(conn, "alice", "badge", "frame_azure", CONFIG)
                rewards.equip_item(conn, "alice", "avatar_frame", None, CONFIG)
                rewards.equip_item(conn, "alice", "avatar_frame", "frame_azure", CONFIG)
            with closing(sqlite3.connect(db)) as conn:
                inventory = rewards.list_inventory(conn, "alice", CONFIG)
                self.assertEqual(inventory["equipment"]["avatar_frame"], "frame_azure")
                frame = next(item for item in inventory["items"]
                             if item["item_id"] == "frame_azure")
                self.assertTrue(frame["equipped"])
                self.assertEqual(frame["source"], "level:10")
                self.assertEqual(frame["acquired_at"], DAY)
                self.assertEqual(len([item for item in inventory["items"]
                                      if item["item_id"] == "frame_default"]), 1)


if __name__ == "__main__":
    unittest.main()
