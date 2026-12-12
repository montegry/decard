"""Тесты T2.3: CI-гейт баланса. Критерий: PR с заведомо сломанной картой блокируется.

Запуск: python -m unittest discover -s game_core/tests -v
"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from simulator.balance_report import build_report  # noqa: E402
from simulator.ci_gate import evaluate_gate  # noqa: E402

CATALOG_JSON = json.loads((ROOT / "data" / "card_catalog.json").read_text(encoding="utf-8"))
GAMES = 800  # маленькая выборка: быстро и детерминированно


def card_row(cid, wr, broken=None):
    return {
        "id": cid, "name": f"Card{cid}", "type": "model", "cost": 3,
        "deck_games": 100, "deck_wr": wr,
        "broken": (wr > 60 or wr < 40) if broken is None else broken,
        "role": "creature",
    }


class TestEvaluateGateLogic(unittest.TestCase):
    """Чистая логика сравнения отчётов (синтетика, без симуляции)."""

    def gate(self, cand_rows, base_rows):
        cand = {"cards": cand_rows}
        base = {"cards": base_rows}
        return evaluate_gate(cand, base)

    def test_unchanged_passes(self):
        v, w = self.gate([card_row(1, 50.0)], [card_row(1, 50.0)])
        self.assertEqual(v, [])

    def test_new_broken_card_blocked(self):
        v, w = self.gate([card_row(1, 50.0), card_row(99, 75.0)], [card_row(1, 50.0)])
        self.assertEqual(len(v), 1)
        self.assertIn("новая карта", v[0])

    def test_healthy_card_became_broken_blocked(self):
        v, w = self.gate([card_row(1, 62.0)], [card_row(1, 52.0)])
        self.assertEqual(len(v), 1)
        self.assertIn("стала сломанной", v[0])

    def test_broken_in_baseline_only_warns(self):
        v, w = self.gate([card_row(1, 61.0)], [card_row(1, 61.5)])
        self.assertEqual(v, [])
        self.assertEqual(len(w), 1)

    def test_broken_fixed_passes(self):
        """Нерф сломанной карты до нормы — не блокируется."""
        v, w = self.gate([card_row(1, 55.0)], [card_row(1, 65.0)])
        self.assertEqual(v, [])

    def test_broken_worsened_blocked(self):
        v, w = self.gate([card_row(1, 66.0)], [card_row(1, 61.0)])
        self.assertEqual(len(v), 1)
        self.assertIn("ухудшилась", v[0])

    def test_low_wr_symmetry(self):
        v, w = self.gate([card_row(1, 35.0)], [card_row(1, 45.0)])
        self.assertEqual(len(v), 1)


class TestCiGateIntegration(unittest.TestCase):
    """Сквозной сценарий: реальная симуляция малого объёма, детерминированная."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.tmp_path = Path(cls.tmp.name)
        cat_path = cls.tmp_path / "catalog.json"
        cat_path.write_text(json.dumps(CATALOG_JSON), encoding="utf-8")
        cls.catalog = Catalog.load(cat_path)
        cls.baseline = build_report(GAMES, 7, cls.catalog, matchups=False)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def candidate(self, mutate) -> dict:
        doc = copy.deepcopy(CATALOG_JSON)
        mutate(doc)
        path = self.tmp_path / "candidate.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        return build_report(GAMES, 7, Catalog.load(path), matchups=False)

    def test_gate_passes_on_unchanged_catalog(self):
        v, w = evaluate_gate(self.baseline, self.baseline)
        self.assertEqual(v, [], f"неизменённый каталог не должен блокироваться: {v}")

    def test_gate_blocks_added_broken_card(self):
        """Критерий T2.3: заведомо сломанная карта блокируется."""

        def add_broken(doc):
            doc["cards"].append({
                "id": 9001, "name": "CI Broken", "type": "model",
                "cost": 1, "attack": 30, "health": 30, "keywords": [],
            })

        report = self.candidate(add_broken)
        v, w = evaluate_gate(report, self.baseline)
        self.assertTrue(any("9001" in x for x in v), f"ожидали блок по id 9001: {v}")

    def test_gate_blocks_buffed_existing_card(self):
        """Бафф существующей карты до сломанной — блокируется."""

        def buff_planner(doc):
            for c in doc["cards"]:
                if c["id"] == 41:  # Planner 1/2 за 4 -> 30/30 за 1
                    # на малой выборке (800 партий, 210 карт) умеренный бафф
                    # тонет в шуме и разбавлении колодой — бафф экстремальный,
                    # как в тесте новой сломанной карты
                    c["cost"], c["attack"], c["health"] = 1, 30, 30

        report = self.candidate(buff_planner)
        v, w = evaluate_gate(report, self.baseline)
        self.assertTrue(any("id 41" in x for x in v), f"ожидали блок по Planner: {v}")

    def test_gate_passes_nerf(self):
        """Нерф топ-карты — законная правка баланса, не блокируется."""

        def nerf_orchestrator(doc):
            for c in doc["cards"]:
                if c["id"] == 56:  # Orchestrator 8/5 -> 4/3
                    c["attack"], c["health"] = 4, 3

        report = self.candidate(nerf_orchestrator)
        v, w = evaluate_gate(report, self.baseline)
        self.assertEqual(v, [], f"нерф не должен блокироваться: {v}")


if __name__ == "__main__":
    unittest.main()
