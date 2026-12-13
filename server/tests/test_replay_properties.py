# -*- coding: utf-8 -*-
"""Stateful-прогон правил: инварианты, отказы и restore на длинных сериях."""
from __future__ import annotations

import copy
import json
import random
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from game_core.cards import Catalog
from game_core.engine import TARGET_HERO
from server.match import Match, Reject
from simulator.run_calibration import build_decks

ROOT = Path(__file__).resolve().parents[2]
CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")
SCHEMA = json.loads((ROOT / "game_core" / "schemas" / "game_state.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)


def next_action(match: Match) -> dict:
    """Независимый генератор одного легального Intent по публичному состоянию."""
    eng = match.engine
    seat = eng.state.active_player
    me, op = eng.state.players[seat], eng.state.players[1 - seat]
    if eng.state.phase == "play":
        for hand_index, cid in enumerate(me.hand):
            card = eng.get_card(cid)
            if card.cost > me.mana:
                continue
            if card.is_creature:
                if eng.board_limit is not None and len(me.board) >= eng.board_limit:
                    continue
                return {"kind": "play_card", "hand_index": hand_index}
            kind = card.spell.kind
            target = None
            if kind == "burn":
                target = op.board[0].instance_id if op.board else TARGET_HERO
            elif kind == "buff":
                if not me.board:
                    continue
                target = me.board[0].instance_id
            elif kind == "removal":
                if not op.board:
                    continue
                target = op.board[0].instance_id
            action = {"kind": "play_card", "hand_index": hand_index}
            if target is not None:
                action["target"] = ({"type": "hero"} if target == TARGET_HERO
                                    else {"type": "minion", "instance_id": target})
            return action
        return {"kind": "end_play_phase"}
    if eng.state.phase == "attack":
        attacker = next((m for m in me.board
                         if not m.summoning_sick and m.attack > 0
                         and m.attacks_this_turn < 1), None)
        if attacker is None:
            return {"kind": "end_turn"}
        taunt = next((m for m in op.board if "taunt" in m.keywords), None)
        target = ({"type": "minion", "instance_id": taunt.instance_id}
                  if taunt else {"type": "hero"})
        return {"kind": "attack", "attacker_id": attacker.instance_id,
                "target": target}
    raise AssertionError(f"нет Intent для фазы {eng.state.phase}")


def assert_invariants(test: unittest.TestCase, match: Match) -> None:
    state = match.engine.state
    test.assertEqual(len(state.players), 2)
    test.assertLessEqual(state.turn, 60)
    test.assertGreaterEqual(state.turn, 0)
    test.assertIn(state.phase, ("draw", "play", "attack", "game_over"))
    errors = list(VALIDATOR.iter_errors(state.to_dict()))
    test.assertEqual(errors, [], f"состояние не проходит схему: {errors}")

    instance_ids = []
    for player in state.players:
        test.assertLessEqual(len(player.hand), 10)
        test.assertLessEqual(len(player.board), 7)
        test.assertTrue(0 <= player.mana <= 10)
        test.assertTrue(0 <= player.max_mana <= 10)
        test.assertNotIn(0, player.deck)
        instance_ids.extend(m.instance_id for m in player.board)
        for minion in player.board:
            test.assertGreater(minion.health, 0)
    test.assertEqual(len(instance_ids), len(set(instance_ids)))

    # Независимый ledger: карты исчезают только как сгоревшие, разыгранные
    # заклинания или погибшие существа. Монетка создаётся ровно событием coin.
    created = sum(ev[0] == "coin" for ev in match.engine.log)
    consumed = 0
    for ev in match.engine.log:
        if ev[0] in ("burn_card", "death"):
            consumed += 1
        elif ev[0] == "play" and not match.engine.get_card(ev[2]).is_creature:
            consumed += 1
    current = sum(len(p.deck) + len(p.hand) + len(p.board) for p in state.players)
    test.assertEqual(current + consumed, match.initial_card_count + created)


def run_series(test: unittest.TestCase, catalog: Catalog, games: int,
               compensation: str, seed: int) -> None:
    rng = random.Random(seed)
    for game in range(games):
        deck0, deck1 = build_decks(rng, catalog.ids, mode="sample",
                                   deck_size=30, copies=2)
        match = Match(catalog, deck0, deck1, seed=rng.randrange(2**31),
                      match_id=f"property-{seed}-{game}",
                      compensation=compensation)
        match.initial_card_count = len(deck0) + len(deck1)

        # Каждый матч начинается с отклонённого Intent: полный snapshot,
        # seq и event_log обязаны остаться неизменными.
        before = copy.deepcopy(match.snapshot())
        before_events = copy.deepcopy(match.event_log)
        with test.assertRaises(Reject) as rejected:
            match.apply_intent(0, {"kind": "end_turn"}, match.seq - 1)
        test.assertEqual(rejected.exception.code, "stale_seq")
        test.assertEqual(match.snapshot(), before)
        test.assertEqual(match.event_log, before_events)
        assert_invariants(test, match)

        guard = 0
        while not match.over and guard < 500:
            guard += 1
            action = next_action(match)
            match.apply_intent(match.engine.state.active_player, action, match.seq)
            assert_invariants(test, match)
            if action["kind"] == "end_turn" or match.over:
                snapshot = copy.deepcopy(match.snapshot())
                match = Match.restore(catalog, snapshot)
                match.initial_card_count = len(deck0) + len(deck1)
                test.assertEqual(match.snapshot(), snapshot)
        test.assertTrue(match.over, f"матч {game} не завершился")
        test.assertLess(guard, 500)


class ReplayPropertyTest(unittest.TestCase):
    def test_1000_seeded_matches_with_coin_generics_and_restore(self):
        from scanner.deck_builder import catalog_with_generics
        catalog = catalog_with_generics(CATALOG)
        run_series(self, catalog, games=1000, compensation="hs_plus", seed=7)

    def test_core_catalog_without_compensation(self):
        core = Catalog.load(ROOT / "data" / "card_catalog_core.json")
        run_series(self, core, games=25, compensation="none", seed=11)


if __name__ == "__main__":
    unittest.main()
