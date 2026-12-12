# Тесты ревьюера карт (W3 / T3.3).
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from simulator.card_reviewer import (  # noqa: E402
    cost_deviation, find_answers, review_card, review_catalog, spell_value,
)

CATALOG = json.loads((ROOT / "data" / "card_catalog.json").read_text(encoding="utf-8"))
CARDS = CATALOG["cards"]
BY_ID = {c["id"]: c for c in CARDS}


class FormulaTest(unittest.TestCase):
    def test_exact_formula_hit(self):
        # Brave Search 4/4 за 4: 8 = 2*4+1=9? нет; возьмём точную: Coder 5/5 за 5 → 10 vs 11
        self.assertAlmostEqual(cost_deviation({"cost": 5, "attack": 5, "health": 6}), 0.0)

    def test_orchestrator_deviation_flagged(self):
        orc = BY_ID[56]  # 8/5 за 3: 13 vs 7
        self.assertGreater(cost_deviation(orc), 0.25)

    def test_fair_card_not_flagged(self):
        # Qwen 8/7 за 7: 15 = 15 → 0
        self.assertEqual(cost_deviation(BY_ID[13]), 0.0)

    def test_spell_values(self):
        self.assertEqual(spell_value(BY_ID[68]), 2)      # burn 2
        self.assertEqual(spell_value(BY_ID[62]), 4)      # draw 2 → 4
        self.assertEqual(spell_value(BY_ID[64]), 6)      # removal → 6
        self.assertEqual(spell_value(BY_ID[61]), 4)      # buff +2/+2 → 4


class IdentityTest(unittest.TestCase):
    def test_skill_creature_flagged(self):
        r = review_card(BY_ID[67], CARDS, {})  # Tool Calling: skill-существо
        self.assertEqual(r["verdict"], "flag")
        self.assertTrue(any("skill-существо" in f for f in r["flags"]))

    def test_cheap_model_flagged(self):
        r = review_card(BY_ID[17], CARDS, {})  # Phi-4: model за 5
        self.assertTrue(any("не поздняя угроза" in f for f in r["flags"]))

    def test_vanilla_subagent_flagged(self):
        r = review_card(BY_ID[56], CARDS, {})  # Orchestrator: ваниль
        self.assertTrue(any("ванильное существо" in f for f in r["flags"]))


class CounterplayTest(unittest.TestCase):
    def test_every_creature_has_answer_in_core_catalog(self):
        # В ядре есть Evals (removal) — ответ на любое существо
        for c in CARDS:
            if "attack" in c:
                self.assertTrue(find_answers(c, CARDS), c["name"])

    def test_no_answer_without_removal(self):
        # убираем ВСЕ removal-заклинания каталога (Evals, Code Review, …)
        no_removal = [
            c for c in CARDS
            if not ("spell" in c and c["spell"]["kind"] == "removal")
        ]
        # 14 HP нет ни у кого, burn макс 7 < 12 → R1 12 HP остаётся без ответа
        self.assertEqual(find_answers(BY_ID[9], no_removal), [])


class BalanceIntegrationTest(unittest.TestCase):
    def test_wr_flag(self):
        report = {56: {"deck_games": 100, "deck_wr": 65.0}}
        r = review_card(BY_ID[41], CARDS, report)  # карта без отчёта — не флагается по WR
        self.assertFalse(any("баланс" in f for f in r["flags"]))
        report2 = {41: {"deck_games": 100, "deck_wr": 65.0}}
        r2 = review_card(BY_ID[41], CARDS, report2)
        self.assertTrue(any("баланс" in f for f in r2["flags"]))

    def test_wr_ignored_below_n30(self):
        report = {41: {"deck_games": 10, "deck_wr": 90.0}}
        r = review_card(BY_ID[41], CARDS, report)
        self.assertFalse(any("баланс" in f for f in r["flags"]))


class FullCatalogTest(unittest.TestCase):
    def test_real_report_integration(self):
        report = json.loads((ROOT / "data" / "balance_report.json").read_text(encoding="utf-8"))
        reviews = review_catalog(CARDS, report)
        self.assertEqual(len(reviews), len(CARDS))
        by_id = {r["id"]: r for r in reviews}
        # Orchestrator: отклонение 86% — обязан быть flag
        self.assertEqual(by_id[56]["verdict"], "flag")
        # Qwen 8/7 за 7 ровно по формуле, есть keywords? нет, но не выше формулы;
        # subagent? нет, model за 7 — ок. Ожидаем approve.
        self.assertEqual(by_id[13]["verdict"], "approve")

    def test_verdict_approve_requires_no_flags(self):
        r = review_card(BY_ID[13], CARDS, {})
        self.assertEqual(r["verdict"], "approve")
        self.assertEqual(r["recommendations"], ["Оставить в текущем виде"])


if __name__ == "__main__":
    unittest.main()
