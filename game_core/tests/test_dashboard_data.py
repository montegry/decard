"""Тесты T2.2: слой данных дашборда (выбросы, ценность за каст, матчапы).

Запуск: python -m unittest discover -s game_core/tests -v
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from simulator.dashboard_data import (  # noqa: E402
    extreme_matchups,
    load_report,
    matchup_row,
    outliers,
    summary,
    wr_by_cost,
)

REPORT = ROOT / "data" / "balance_report.json"


def synthetic_report() -> dict:
    """Минимальный отчёт с известными выбросами и матчапами."""
    return {
        "games": 100,
        "seed": 1,
        "duration_sec": 0.1,
        "first_player_winrate": 60.0,
        "avg_rounds": 8.0,
        "draws": 0,
        "catalog_version": "0.2.0",
        "cards": [
            {"id": 1, "name": "Broken", "type": "model", "cost": 3, "deck_games": 100,
             "deck_wr": 65.0, "broken": True, "role": "creature", "stat_delta": 4},
            {"id": 2, "name": "Normal", "type": "mcp", "cost": 3, "deck_games": 100,
             "deck_wr": 50.5, "broken": False, "role": "creature", "stat_delta": 0},
            {"id": 3, "name": "Weak", "type": "skill", "cost": 5, "deck_games": 100,
             "deck_wr": 44.0, "broken": False, "role": "spell:burn"},
        ],
        "matchups": {
            "1": {"2": {"games": 50, "wr": 70.0}, "3": {"games": 10, "wr": 90.0}},
            "2": {"1": {"games": 50, "wr": 30.0}},
        },
    }


class TestDashboardDataSynthetic(unittest.TestCase):
    def setUp(self):
        self.report = synthetic_report()

    def test_summary(self):
        s = summary(self.report)
        self.assertEqual(s["games"], 100)
        self.assertEqual(s["first_player_winrate"], 60.0)

    def test_outliers_flags_broken_and_stat_delta(self):
        out = {o["id"]: o for o in outliers(self.report)}
        self.assertIn(1, out)
        self.assertIn("WR>60", out[1]["reasons"])
        self.assertIn("stat_delta=+4", out[1]["reasons"])
        self.assertNotIn(2, out, "нормальная карта не выброс")

    def test_outliers_wr_deviation(self):
        out = {o["id"]: o for o in outliers(self.report)}
        self.assertIn(3, out)  # 44% = отклонение -6 >= 5
        self.assertIn("WR-выброс", out[3]["reasons"])

    def test_outliers_sorted_by_abs_deviation(self):
        devs = [abs(o["deviation"]) for o in outliers(self.report)]
        self.assertEqual(devs, sorted(devs, reverse=True))

    def test_wr_by_cost(self):
        rows = {r["cost"]: r for r in wr_by_cost(self.report)}
        self.assertEqual(rows[3]["cards"], 2)
        self.assertAlmostEqual(rows[3]["avg_deck_wr"], (65.0 + 50.5) / 2, places=2)
        self.assertEqual(rows[5]["avg_deck_wr"], 44.0)

    def test_matchup_row_min_games_filter(self):
        row = matchup_row(self.report, 1)
        self.assertEqual(len(row), 1, "матчап с 10 играми отфильтрован (min 30)")
        self.assertEqual(row[0]["opponent"], "Normal")
        self.assertEqual(row[0]["wr"], 70.0)

    def test_extreme_matchups(self):
        ext = extreme_matchups(self.report, 2)
        self.assertEqual(ext["worst"][0]["wr"], 30.0)


@unittest.skipUnless(REPORT.exists(), "нет data/balance_report.json (запустите balance_report)")
class TestDashboardDataReal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = load_report(REPORT)

    def test_real_report_loads(self):
        catalog = json.loads((ROOT / "data" / "card_catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(len(self.report["cards"]), len(catalog["cards"]))
        self.assertIn("matchups", self.report)

    def test_real_matchups_present_for_all_cards(self):
        for c in self.report["cards"]:
            row = matchup_row(self.report, c["id"])
            self.assertTrue(row, f"у карты {c['name']} нет матчапов")


if __name__ == "__main__":
    unittest.main()
