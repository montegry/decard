# -*- coding: utf-8 -*-
"""Компенсация второму игроку (WR1): карта, монетка, hs_plus (движок)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from game_core.engine import (COIN_CARD_ID, Engine, MANA_CAP,  # noqa: E402
                              RuleError)

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")
DECK = [21, 22, 26, 30, 34, 36, 41, 44, 47, 48] * 3  # 30 дешёвых существ


def make(compensation: str) -> Engine:
    eng = Engine(CATALOG, list(DECK), list(DECK), seed=1,
                 compensation=compensation)
    return eng


class CompensationTest(unittest.TestCase):
    def test_none_baseline_unchanged(self):
        eng = make("none")
        eng.start()
        self.assertEqual(len(eng.state.players[0].hand), 4)  # 3 + добор 1 хода
        self.assertEqual(len(eng.state.players[1].hand), 3)
        self.assertNotIn(COIN_CARD_ID, eng.state.players[1].hand)

    def test_card_gives_extra_card(self):
        eng = make("card")
        eng.start()
        self.assertEqual(len(eng.state.players[1].hand), 4)
        self.assertNotIn(COIN_CARD_ID, eng.state.players[1].hand)

    def test_coin_in_hand_of_second_player(self):
        eng = make("coin")
        eng.start()
        # 3 карты + монетка лежит в той же руке
        self.assertEqual(len(eng.state.players[1].hand), 4)
        self.assertEqual(eng.state.players[1].hand.count(COIN_CARD_ID), 1)
        self.assertNotIn(COIN_CARD_ID, eng.state.players[0].hand)

    def test_coin_card_combo(self):
        eng = make("coin_card")
        eng.start()
        self.assertEqual(len(eng.state.players[1].hand), 5)  # 4 карты + монетка
        self.assertIn(COIN_CARD_ID, eng.state.players[1].hand)

    def test_coin_gives_one_mana_when_played(self):
        eng = make("coin")
        eng.start()
        eng.end_play_phase(0)
        eng.end_turn(0)  # ход игрока 1
        pl = eng.state.players[1]
        idx = pl.hand.index(COIN_CARD_ID)
        mana_before = pl.mana
        eng.play_card(1, idx)
        self.assertEqual(pl.mana, min(MANA_CAP, mana_before + 1))
        self.assertNotIn(COIN_CARD_ID, pl.hand)

    def test_coin_capped_at_mana_cap(self):
        eng = make("coin")
        eng.start()
        pl = eng.state.players[1]
        pl.mana = MANA_CAP  # имитируем поздний ход
        eng.state.phase = "play"
        eng.state.active_player = 1
        idx = pl.hand.index(COIN_CARD_ID)
        eng.play_card(1, idx)
        self.assertEqual(pl.mana, MANA_CAP)

    def test_hs_plus_skips_first_draw_of_first_player(self):
        eng = make("hs_plus")
        eng.start()  # start() включает первый ход игрока 0
        # игрок 0: 3 стартовые БЕЗ добора; игрок 1: 4 + монетка
        self.assertEqual(len(eng.state.players[0].hand), 3)
        self.assertEqual(len(eng.state.players[1].hand), 5)

    def test_unknown_compensation_rejected(self):
        with self.assertRaises(ValueError):
            make("gold_star")

    def test_coin_never_in_deck_validation(self):
        # id 0 не из каталога — колода с ним не должна собираться
        with self.assertRaises(KeyError):
            Engine(CATALOG, [0, 21, 22], list(DECK), seed=1)


if __name__ == "__main__":
    unittest.main()
