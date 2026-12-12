"""Тесты T2.1: отчёт баланса — детерминизм по seed, структура, флаги §8.

Запуск: python -m unittest discover -s game_core/tests -v
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from simulator.balance_report import (  # noqa: E402
    BROKEN_HIGH,
    BROKEN_LOW,
    MIN_GAMES,
    build_report,
)

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")
GAMES = 500  # маленькая выборка для скорости тестов


def strip_timing(report: dict) -> dict:
    r = dict(report)
    r.pop("duration_sec", None)
    r.pop("games_per_sec", None)
    return r


class TestBalanceReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = build_report(GAMES, 7, CATALOG)

    def test_deterministic_by_seed(self):
        """§8: симуляция детерминирована по seed — два прогона идентичны."""
        again = build_report(GAMES, 7, CATALOG)
        self.assertEqual(strip_timing(self.report), strip_timing(again))

    def test_different_seed_different_report(self):
        other = build_report(GAMES, 8, CATALOG)
        self.assertNotEqual(
            [c["deck_wr"] for c in self.report["cards"]],
            [c["deck_wr"] for c in other["cards"]],
        )

    def test_structure(self):
        r = self.report
        self.assertEqual(r["games"], GAMES)
        self.assertEqual(r["seed"], 7)
        catalog = json.loads((ROOT / "data" / "card_catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(len(r["cards"]), len(catalog["cards"]), "отчёт покрывает весь каталог")
        for c in r["cards"]:
            for key in ("id", "name", "type", "cost", "deck_games", "deck_wr", "broken", "role"):
                self.assertIn(key, c)
            self.assertGreaterEqual(c["deck_games"], MIN_GAMES, "split-20: каждая карта играет достаточно")

    def test_sorted_by_deck_wr_desc(self):
        wrs = [c["deck_wr"] for c in self.report["cards"]]
        self.assertEqual(wrs, sorted(wrs, reverse=True))

    def test_broken_flag_matches_rule(self):
        """§8: broken <=> n>=30 и (WR>60 или WR<40) — без исключений."""
        for c in self.report["cards"]:
            expected = c["deck_games"] >= MIN_GAMES and (
                c["deck_wr"] > BROKEN_HIGH or c["deck_wr"] < BROKEN_LOW
            )
            self.assertEqual(c["broken"], expected, c["name"])
        flagged = {c["id"] for c in self.report["broken_cards"]}
        self.assertEqual(flagged, {c["id"] for c in self.report["cards"] if c["broken"]})

    def test_stat_delta_linter(self):
        """Линтер §2: stat_delta = attack+health-(2*cost+1) для всех существ."""
        for c in self.report["cards"]:
            card = CATALOG[c["id"]]
            if card.is_creature:
                self.assertEqual(c["stat_delta"], card.attack + card.health - (2 * card.cost + 1))
            else:
                self.assertNotIn("stat_delta", c)


if __name__ == "__main__":
    unittest.main()
