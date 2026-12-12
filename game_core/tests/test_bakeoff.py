# -*- coding: utf-8 -*-
"""W6: bake-off — санити-тесты турнира стилей."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from simulator.bakeoff import STYLES, run_bakeoff  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


class BakeoffTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rep = run_bakeoff(CATALOG, games_per_pair=20, seed=7)

    def test_matrix_complete(self):
        for a in STYLES:
            for b in STYLES:
                if a != b:
                    self.assertIsNotNone(self.rep["matrix_wr"][a][b])

    def test_pair_counts_symmetric(self):
        n = self.rep["games_per_pair"]
        for a in STYLES:
            total = sum(v for k, v in self.rep["overall"].items()
                        if k == a for v in [v["games"]])
            self.assertEqual(total, n * (len(STYLES) - 1))

    def test_total_games(self):
        pairs = len(STYLES) * (len(STYLES) - 1) // 2
        self.assertEqual(self.rep["total_games"], pairs * self.rep["games_per_pair"])

    def test_mirror_wr_sums_100(self):
        # WR a против b + WR b против a = 100 (ничьи считаются 0.5 обоим)
        for a in STYLES:
            for b in STYLES:
                if a < b:
                    s = self.rep["matrix_wr"][a][b] + self.rep["matrix_wr"][b][a]
                    self.assertAlmostEqual(s, 100.0, places=0)

    def test_deterministic_seed(self):
        rep2 = run_bakeoff(CATALOG, games_per_pair=20, seed=7)
        self.assertEqual(self.rep["overall"], rep2["overall"])

    def test_conclusions_present(self):
        self.assertTrue(self.rep["conclusions"])


if __name__ == "__main__":
    unittest.main()
