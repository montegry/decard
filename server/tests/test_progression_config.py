# -*- coding: utf-8 -*-
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from server import progression_config as pc  # noqa: E402


class ProgressionConfigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.valid = pc.load_progression()

    def setUp(self):
        self.config = copy.deepcopy(self.valid)

    def test_repository_config_is_complete(self):
        self.assertEqual(self.valid["rules_version"], "1.0.0")
        self.assertEqual(len(self.valid["achievements"]), 24)
        self.assertEqual(len(self.valid["seasons"][0]["rewards"]), 8)
        self.assertFalse(pc.progression_enabled(self.valid, {}))
        self.assertTrue(pc.progression_enabled(self.valid, {"DECARD_PROGRESSION": "1"}))

    def test_duplicate_ids_are_rejected(self):
        for kind in ("achievements", "quests", "leagues", "seasons"):
            with self.subTest(kind=kind):
                config = copy.deepcopy(self.valid)
                config[kind].append(copy.deepcopy(config[kind][0]))
                with self.assertRaisesRegex(pc.ConfigError, "повторный ID"):
                    pc.validate_config(config)

    def test_duplicate_json_keys_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "progression.json"
            path.write_text('{"schema_version":1,"schema_version":1}', encoding="utf-8")
            with self.assertRaisesRegex(pc.ConfigError, "повторный ключ"):
                pc.load_progression(path)

    def test_overlapping_seasons_are_rejected(self):
        self.config["seasons"].append(copy.deepcopy(self.config["seasons"][0]))
        self.config["seasons"][1]["id"] = "second"
        self.config["seasons"][1]["start_at"] = "2027-02-01T00:00:00Z"
        self.config["seasons"][1]["end_at"] = "2027-03-29T00:00:00Z"
        with self.assertRaisesRegex(pc.ConfigError, "пересекаются сезоны"):
            pc.validate_config(self.config)

    def test_negative_payout_is_rejected(self):
        self.config["payouts"]["rated_pvp"]["win"]["xp"] = -1
        with self.assertRaisesRegex(pc.ConfigError, "неотрицательное"):
            pc.validate_config(self.config)

    def test_missing_reward_references_are_rejected(self):
        mutations = (
            lambda c: c["achievements"][0].update(reward_id="missing"),
            lambda c: c["levels"]["rewards"][0].update(reward_id="missing"),
            lambda c: c["seasons"][0]["rewards"][0].update(reward_id="missing"),
            lambda c: c["leagues"][0].update(reward_id="missing"),
        )
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                config = copy.deepcopy(self.valid)
                mutate(config)
                with self.assertRaisesRegex(pc.ConfigError, "несуществующую награду"):
                    pc.validate_config(config)

    def test_invalid_season_start_is_rejected(self):
        self.config["seasons"][0]["start_at"] = "2026-12-22T00:00:00Z"
        with self.assertRaisesRegex(pc.ConfigError, "понедельник"):
            pc.validate_config(self.config)

    def test_result_is_an_independent_copy(self):
        result = pc.validate_config(self.valid)
        result["rating"]["start"] = 1
        self.assertEqual(self.valid["rating"]["start"], 1000)


if __name__ == "__main__":
    unittest.main()
