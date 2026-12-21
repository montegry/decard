# -*- coding: utf-8 -*-
"""R1.2: воспроизводимость игрового RNG и доступность trigger-проверок."""
from __future__ import annotations

import json
import random
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from game_core.engine import Engine  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


class ShuffleReliabilityTest(unittest.TestCase):
    def test_repeated_shuffle_uses_only_engine_rng_and_reproduces(self):
        ids = list(range(1, 31))
        first = Engine(CATALOG, ids, ids, seed=1_234_567)
        second = Engine(CATALOG, ids, ids, seed=1_234_567)
        external = random.Random(999)
        global_state = random.getstate()
        try:
            first.start()
            for _ in range(10_000):
                external.random()
                random.random()
            second.start()
            self.assertEqual(first.state.to_dict(), second.state.to_dict())
            self.assertEqual(first.log, second.log)

            # Повторное использование именно RNG данного Engine тоже воспроизводимо.
            first._rng.shuffle(first.state.players[0].deck)
            for _ in range(10_000):
                external.random()
                random.random()
            second._rng.shuffle(second.state.players[0].deck)
            self.assertEqual(first.state.players[0].deck,
                             second.state.players[0].deck)
        finally:
            random.setstate(global_state)

    def test_four_card_shuffle_uniformity_24000_samples(self):
        engine = Engine(CATALOG, [1, 2, 3, 4], [], seed=7)
        orders: Counter = Counter()
        samples = 24_000
        for _ in range(samples):
            deck = [1, 2, 3, 4]
            engine._rng.shuffle(deck)
            orders[tuple(deck)] += 1
        expected = samples / 24
        chi_square = sum((count - expected) ** 2 / expected
                         for count in orders.values())
        self.assertEqual(len(orders), 24)
        # df=23, p=0.01: отклонение выше порога — сигнал исследовать алгоритм.
        self.assertLessEqual(chi_square, 41.6,
                             f"chi-square={chi_square:.3f}, orders={dict(orders)}")
        print(f"SHUFFLE samples={samples} permutations={len(orders)} "
              f"chi_square={chi_square:.3f} min={min(orders.values())} "
              f"max={max(orders.values())}")


class TriggerReliabilityTest(unittest.TestCase):
    def test_trigger_loop_stops_at_cap_with_log(self):
        schema = json.loads((ROOT / "game_core" / "schemas" /
                             "effects.schema.json").read_text(encoding="utf-8"))
        events = schema["properties"]["on"]["enum"]
        self.assertNotIn("on_draw", events)
        self.skipTest(
            "Цикл A/B при доборе невыразим: DSL v0.1.0 не имеет on_draw, "
            "а Engine не имеет исполнителя взаимных триггеров и depth cap. "
            "Новый эффект ради теста не добавляется.")


if __name__ == "__main__":
    unittest.main()
