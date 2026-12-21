# -*- coding: utf-8 -*-
"""R1.2: stateful-надёжность существующего Match/Engine без parallel engine.

Ledger использует доступную модель: multiset card_id в deck/hand/board плюс
терминальные события burn/play spell/death. До появления instance_id у карт
в руке и колоде строгая проверка каждой физической копии невозможна.
"""
from __future__ import annotations

import copy
import hashlib
import json
import random
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from game_core.engine import TARGET_HERO  # noqa: E402
from game_core.state import Minion  # noqa: E402
from scanner.deck_builder import catalog_with_generics  # noqa: E402
from server.match import Match, Reject  # noqa: E402
from simulator.intents import legal_intents  # noqa: E402
from simulator.run_calibration import build_decks  # noqa: E402

CATALOG = catalog_with_generics(Catalog.load(ROOT / "data" / "card_catalog.json"))
ACTION_TARGET = 10_000


def game_state_hash(match: Match) -> str:
    """SHA-256 именно GameState, без метаданных snapshot Match."""
    payload = json.dumps(
        match.engine.state.to_dict(), ensure_ascii=False,
        sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def legal_actions(match: Match) -> list[dict]:
    """Совместимая обёртка над общим генератором по sanitized view."""
    seat = match.engine.state.active_player
    return legal_intents(
        match.catalog, match.view(seat), board_limit=match.engine.board_limit
    )


class CardLedger:
    """Независимый наблюдатель журнала Engine, а не вторая реализация правил."""

    def __init__(self, test: unittest.TestCase, match: Match,
                 initial_cards: list[int]):
        self.test = test
        self.match = match
        self.initial = Counter(initial_cards)
        self.created: Counter = Counter()
        self.consumed: Counter = Counter()
        self.instance_cards: dict[int, int] = {}
        self.log_pos = 0
        self._observe_board()

    def _observe_board(self) -> None:
        instance_ids = []
        for player in self.match.engine.state.players:
            for minion in player.board:
                instance_ids.append(minion.instance_id)
                previous = self.instance_cards.setdefault(
                    minion.instance_id, minion.card_id)
                self.test.assertEqual(previous, minion.card_id,
                                      "instance_id сменил card_id")
        self.test.assertEqual(len(instance_ids), len(set(instance_ids)),
                              "один instance_id находится в двух местах стола")

    def active_cards(self) -> Counter:
        active: Counter = Counter()
        for player in self.match.engine.state.players:
            active.update(player.deck)
            active.update(player.hand)
            active.update(m.card_id for m in player.board)
        return active

    def check(self, label: str) -> None:
        eng = self.match.engine
        for event in eng.log[self.log_pos:]:
            kind = event[0]
            if kind == "coin":
                self.created[0] += 1
            elif kind == "burn_card":
                self.consumed[event[2]] += 1
            elif kind == "play" and not eng.get_card(event[2]).is_creature:
                self.consumed[event[2]] += 1
            elif kind == "death":
                instance_id = event[1]
                self.test.assertIn(
                    instance_id, self.instance_cards,
                    f"{label}: death неизвестного instance_id {instance_id}")
                self.consumed[self.instance_cards[instance_id]] += 1
        self.log_pos = len(eng.log)
        self._observe_board()

        expected = self.initial + self.created
        accounted = self.active_cards() + self.consumed
        self.test.assertEqual(
            accounted, expected,
            f"{label}: расхождение deck/hand/board/terminal ledger; "
            f"active={self.active_cards()}, consumed={self.consumed}, "
            f"expected={expected}")
        self.test.assertEqual(sum(accounted.values()), sum(expected.values()), label)


class RandomLegalActionsTest(unittest.TestCase):
    def test_10000_random_legal_actions_preserve_card_ledger(self):
        rng = random.Random(12_013)
        action_count = 0
        game_count = 0
        action_kinds: Counter = Counter()

        while action_count < ACTION_TARGET:
            deck0, deck1 = build_decks(
                rng, CATALOG.ids, mode="sample", deck_size=30, copies=2)
            match = Match(CATALOG, deck0, deck1, seed=rng.randrange(2**31),
                          match_id=f"r1-ledger-{game_count}", compensation="hs_plus")
            ledger = CardLedger(self, match, deck0 + deck1)
            ledger.check(f"game={game_count} start")
            game_count += 1
            guard = 0
            while not match.over and action_count < ACTION_TARGET:
                actions = legal_actions(match)
                self.assertTrue(actions)
                action = rng.choice(actions)
                seat = match.engine.state.active_player
                match.apply_intent(seat, action, match.seq)
                action_count += 1
                action_kinds[action["kind"]] += 1
                ledger.check(f"game={game_count - 1} action={action_count}")
                guard += 1
                self.assertLess(guard, 500, "матч не завершился за 500 Intent")

        self.assertEqual(action_count, ACTION_TARGET)
        print(f"LEDGER actions={action_count} games={game_count} "
              f"kinds={dict(sorted(action_kinds.items()))}")


class AtomicRejectTest(unittest.TestCase):
    def make_match(self, seed: int = 42) -> Match:
        deck = [61, 62, 63, 64, 65, 66, 68, 72, 77, 79] * 3
        creatures = [21, 22, 26, 30, 34, 36, 41, 44, 47, 48] * 2
        return Match(CATALOG, deck + creatures[:10], creatures + deck[:10],
                     seed=seed, match_id=f"atomic-{seed}", compensation="none")

    def assert_rejected_atomically(self, match: Match, action: dict,
                                   code: str = "rule_violation") -> None:
        before_snapshot = copy.deepcopy(match.snapshot())
        before_events = copy.deepcopy(match.event_log)
        before_hash = match.state_hash()
        before_game_hash = game_state_hash(match)
        before_rng = match.engine._rng.getstate()
        with self.assertRaises(Reject) as rejected:
            match.apply_intent(0, action, match.seq)
        self.assertEqual(rejected.exception.code, code)
        self.assertEqual(match.snapshot(), before_snapshot)
        self.assertEqual(match.event_log, before_events)
        self.assertEqual(match.state_hash(), before_hash)
        self.assertEqual(game_state_hash(match), before_game_hash)
        self.assertEqual(match.engine._rng.getstate(), before_rng)

    def test_insufficient_mana_is_fully_atomic(self):
        match = self.make_match()
        player = match.engine.state.players[0]
        player.hand = [9]  # DeepSeek R1, 9 маны
        player.mana = 0
        self.assert_rejected_atomically(
            match, {"kind": "play_card", "hand_index": 0})

    def test_enemy_buff_target_is_fully_atomic(self):
        match = self.make_match()
        player = match.engine.state.players[0]
        player.hand = [61]
        player.mana = 5
        match.engine.state.players[1].board.append(Minion(
            instance_id=900, card_id=21, attack=6, health=5,
            summoning_sick=False))
        self.assert_rejected_atomically(
            match, {"kind": "play_card", "hand_index": 0,
                    "target": {"type": "minion", "instance_id": 900}})

    def test_missing_removal_target_is_fully_atomic(self):
        match = self.make_match()
        player = match.engine.state.players[0]
        player.hand = [64]
        player.mana = 5
        self.assert_rejected_atomically(
            match, {"kind": "play_card", "hand_index": 0,
                    "target": {"type": "minion", "instance_id": 999}})

    def test_attack_past_taunt_is_fully_atomic(self):
        match = self.make_match()
        eng = match.engine
        eng.state.phase = "attack"
        eng.state.players[0].board.append(Minion(
            instance_id=901, card_id=21, attack=6, health=5,
            summoning_sick=False))
        eng.state.players[1].board.append(Minion(
            instance_id=902, card_id=22, attack=4, health=4,
            keywords=["taunt"], summoning_sick=False))
        self.assert_rejected_atomically(
            match, {"kind": "attack", "attacker_id": 901,
                    "target": {"type": "hero"}})


class DeterministicActionsTest(unittest.TestCase):
    def test_same_seed_and_actions_have_same_final_game_state_hash(self):
        deck_rng = random.Random(77)
        deck0, deck1 = build_decks(
            deck_rng, CATALOG.ids, mode="sample", deck_size=30, copies=2)
        seed = 12_120_026
        first = Match(CATALOG, deck0, deck1, seed=seed,
                      match_id="deterministic-actions", compensation="hs_plus")
        second = Match(CATALOG, deck0, deck1, seed=seed,
                       match_id="deterministic-actions", compensation="hs_plus")
        chooser = random.Random(991)
        actions = 0
        while not first.over and actions < 500:
            action = chooser.choice(legal_actions(first))
            seat = first.engine.state.active_player
            first.apply_intent(seat, copy.deepcopy(action), first.seq)
            second.apply_intent(seat, copy.deepcopy(action), second.seq)
            actions += 1
            self.assertEqual(game_state_hash(first), game_state_hash(second))
            self.assertEqual(first.state_hash(), second.state_hash())
        self.assertTrue(first.over, "серия не завершила матч за 500 Intent")
        self.assertTrue(second.over)
        self.assertEqual(first.engine.state.to_dict(), second.engine.state.to_dict())
        print(f"REPLAY actions={actions} final_game_state_sha256={game_state_hash(first)}")


if __name__ == "__main__":
    unittest.main()
