# -*- coding: utf-8 -*-
"""Контракт обычного бота: решения по view, легальность и детерминизм."""
from __future__ import annotations

import copy
import random
import unittest
from pathlib import Path

from game_core.cards import Catalog
from game_core.state import Minion
from server.match import Match
from simulator.intents import legal_intents
from simulator.normal_bot import NormalBot
from simulator.run_calibration import build_decks

ROOT = Path(__file__).resolve().parents[2]
CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


def make_match(seed: int = 7) -> Match:
    rng = random.Random(seed)
    deck0, deck1 = build_decks(
        rng, CATALOG.ids, mode="sample", deck_size=30, copies=2
    )
    return Match(CATALOG, deck0, deck1, seed=99, match_id=f"normal-{seed}")


def set_minion(match: Match, seat: int, card_id: int, instance_id: int,
               *, attack: int | None = None, health: int | None = None,
               sick: bool = False) -> None:
    card = CATALOG[card_id]
    match.engine.state.players[seat].board.append(Minion(
        instance_id=instance_id,
        card_id=card_id,
        attack=card.attack if attack is None else attack,
        health=card.health if health is None else health,
        keywords=list(card.keywords),
        summoning_sick=sick,
    ))


class NormalBotDecisionTest(unittest.TestCase):
    def test_burn_lethal_goes_to_hero(self):
        match = make_match()
        state = match.engine.state
        state.phase = "play"
        state.players[0].hand = [72]  # SQL Optimization: burn 3 за 2
        state.players[0].mana = 2
        state.players[1].hero_hp = 3
        action = NormalBot(CATALOG, seed=5).choose_intent(match.view(0))
        self.assertEqual(action, {
            "kind": "play_card", "hand_index": 0, "target": {"type": "hero"}
        })

    def test_attack_lethal_beats_available_trade(self):
        match = make_match()
        state = match.engine.state
        state.phase = "attack"
        state.players[0].board = []
        state.players[1].board = []
        state.players[1].hero_hp = 5
        set_minion(match, 0, 21, 100)  # 6/5
        set_minion(match, 1, 21, 200)  # добиваемое существо без taunt
        action = NormalBot(CATALOG, seed=5).choose_intent(match.view(0))
        self.assertEqual(action, {
            "kind": "attack", "attacker_id": 100, "target": {"type": "hero"}
        })

    def test_favourable_trade_and_unfavourable_attack_to_face(self):
        match = make_match()
        state = match.engine.state
        state.phase = "attack"
        state.players[0].board = []
        state.players[1].board = []
        set_minion(match, 0, 9, 100)   # 13/12 убивает и выживает
        set_minion(match, 1, 21, 200)  # 6/5
        view = match.view(0)
        action = NormalBot(CATALOG, seed=5).choose_intent(view)
        self.assertEqual(action["target"], {"type": "minion", "instance_id": 200})

        state.players[1].board = []
        set_minion(match, 1, 9, 201, health=100)  # добить невозможно
        action = NormalBot(CATALOG, seed=5).choose_intent(match.view(0))
        self.assertEqual(action["target"], {"type": "hero"})

    def test_taunt_is_the_only_target_class(self):
        match = make_match()
        state = match.engine.state
        state.phase = "attack"
        state.players[0].board = []
        state.players[1].board = []
        set_minion(match, 0, 9, 100)
        set_minion(match, 1, 22, 200)  # taunt
        set_minion(match, 1, 21, 201)
        for seed in range(5):
            action = NormalBot(CATALOG, seed=seed).choose_intent(match.view(0))
            self.assertEqual(action["target"], {"type": "minion", "instance_id": 200})

    def test_choice_is_deterministic_and_does_not_mutate_match_or_engine_rng(self):
        match = make_match(17)
        view = match.view(0)
        self.assertNotIn("hand", view["players"][1])
        self.assertNotIn("deck", view["players"][1])
        before_view = copy.deepcopy(view)
        before_snapshot = match.snapshot()
        before_rng = match.engine.rng_snapshot()
        first = NormalBot(CATALOG, seed=123).choose_intent(view)
        second = NormalBot(CATALOG, seed=123).choose_intent(view)
        self.assertEqual(first, second)
        self.assertIn(first, legal_intents(CATALOG, view))
        self.assertEqual(view, before_view)
        self.assertEqual(match.snapshot(), before_snapshot)
        self.assertEqual(match.engine.rng_snapshot(), before_rng)

    def test_bot_seed_changes_only_tied_choices(self):
        match = make_match(19)
        view = match.view(0)
        first = NormalBot(CATALOG, seed=1)
        second = NormalBot(CATALOG, seed=2)
        action_a = first.choose_intent(view)
        action_b = second.choose_intent(view)
        self.assertIn(action_a, legal_intents(CATALOG, view))
        self.assertIn(action_b, legal_intents(CATALOG, view))
        self.assertEqual(match.engine.rng_snapshot(), make_match(19).engine.rng_snapshot())

    def test_coin_enables_stronger_card_without_touching_engine_rng(self):
        match = make_match(23)
        state = match.engine.state
        state.active_player = 1
        state.phase = "play"
        state.players[1].hand = [0, 21]  # Монетка + Filesystem за 5
        state.players[1].mana = 4
        bot = NormalBot(CATALOG, seed=5)
        before_rng = match.engine.rng_snapshot()
        coin = bot.choose_intent(match.view(1))
        self.assertEqual(coin, {"kind": "play_card", "hand_index": 0})
        match.apply_intent(1, coin, match.seq)
        creature = bot.choose_intent(match.view(1))
        self.assertEqual(creature, {"kind": "play_card", "hand_index": 0})
        match.apply_intent(1, creature, match.seq)
        self.assertEqual(len(state.players[1].board), 1)
        self.assertEqual(match.engine.rng_snapshot(), before_rng)


if __name__ == "__main__":
    unittest.main()
