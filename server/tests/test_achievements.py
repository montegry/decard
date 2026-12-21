# -*- coding: utf-8 -*-
"""Все 24 достижения и durable факты принятых действий (промт 06)."""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from game_core.state import Minion  # noqa: E402
from server import achievements, progress_facts, progression_config  # noqa: E402
from server import progression_store as store  # noqa: E402
from server.app import Server  # noqa: E402
from server.match import Match  # noqa: E402

CONFIG = progression_config.load_progression()
CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


def blank_fact():
    return {"history_complete": True, "cards_by_type": {},
            "unique_cards": [], "best_turn_plays": 0, "best_turn_kills": 0,
            "best_match_type_mask": 0, "win_at_one_hp": False,
            "comeback_win": False, "exact_lethal_win": False, "flawless_win": False}


def rich_fact():
    return {"history_complete": True,
            "cards_by_type": {"model": 25, "mcp": 25, "subagent": 25, "skill": 25},
            "unique_cards": list(range(1, 51)), "best_turn_plays": 3,
            "best_turn_kills": 3, "best_match_type_mask": 15,
            "win_at_one_hp": True, "comeback_win": True,
            "exact_lethal_win": True, "flawless_win": True}


def apply(conn, definition, *, positive):
    practice = definition["group"] == "practice"
    rank = definition["group"] == "rank"
    mode = "rated_pvp" if rank or definition["group"] == "arena" else "server_bot"
    result = "win" if positive else "loss"
    fact = rich_fact() if positive else blank_fact()
    ranked = {"calibration_complete": positive, "best_streak": 5 if positive else 0,
              "league": "architect" if positive else "silver"}
    previous, opponent = (1000.0, 1200.0) if positive else (1000.0, 1000.0)
    if not positive:
        condition = definition["condition"]
        if condition == "practice_matches":
            mode = "private"  # завершение вне области зачёта
        if condition in {"best_turn_plays", "best_turn_kills", "best_match_type_mask"}:
            fact[condition] = max(0, definition["target"] - 1)
        if condition.startswith("cards_") and condition[6:] in {
                "model", "mcp", "subagent", "skill"}:
            fact["cards_by_type"] = {condition[6:]: definition["target"] - 1}
        if condition == "unique_cards":
            fact["unique_cards"] = list(range(1, 50))
        if condition == "best_rated_streak":
            ranked["best_streak"] = definition["target"] - 1
        if condition == "underdog_wins":
            opponent = previous + 149
        if condition == "architect_league":
            ranked["league"] = "diamond"
    return achievements.update_achievements(
        conn, "alice", mode=mode, result=result, credited=True, fact=fact,
        ranked=ranked, previous_elo=previous, opponent_previous_elo=opponent,
        config=CONFIG, opened_at=1000)


class AchievementCatalogTest(unittest.TestCase):
    def test_every_id_has_positive_and_negative_case_and_one_time_rewards(self):
        self.assertEqual(len(CONFIG["achievements"]), 24)
        for definition in CONFIG["achievements"]:
            with self.subTest(achievement=definition["id"], case="positive"):
                with closing(sqlite3.connect(":memory:")) as conn:
                    store.migrate_database(conn)
                    store.ensure_profile(conn, "alice", now=1)
                    repeats = (definition["target"] if definition["condition"] in {
                        "arena_matches", "arena_wins"} else 1)
                    for _ in range(repeats):
                        opened = apply(conn, definition, positive=True)
                    self.assertIn(definition["id"], {item["id"] for item in opened})
                    for reward_id in (definition["reward_id"],
                                      definition.get("bonus_reward_id")):
                        if reward_id:
                            self.assertEqual(conn.execute(
                                "SELECT COUNT(*) FROM inventory WHERE player_id = 'alice'"
                                " AND item_id = ?", (reward_id,)).fetchone()[0], 1)
                    repeated = apply(conn, definition, positive=True)
                    self.assertNotIn(definition["id"], {item["id"] for item in repeated})
            with self.subTest(achievement=definition["id"], case="negative"):
                with closing(sqlite3.connect(":memory:")) as conn:
                    store.migrate_database(conn)
                    store.ensure_profile(conn, "alice", now=1)
                    opened = apply(conn, definition, positive=False)
                    self.assertNotIn(definition["id"], {item["id"] for item in opened})
                    row = conn.execute(
                        "SELECT opened_at FROM achievements WHERE player_id = 'alice'"
                        " AND achievement_id = ?", (definition["id"],)).fetchone()
                    self.assertTrue(row is None or row[0] is None)

    def test_uncredited_and_incomplete_history_do_not_unlock_combat_facts(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            store.migrate_database(conn)
            store.ensure_profile(conn, "alice", now=1)
            definition = next(item for item in CONFIG["achievements"]
                              if item["id"] == "B03")
            opened = achievements.update_achievements(
                conn, "alice", mode="rated_pvp", result="win", credited=False,
                fact=rich_fact(), ranked={}, previous_elo=1000,
                opponent_previous_elo=1000, config=CONFIG, opened_at=1000)
            self.assertEqual(opened, [])
            fact = rich_fact()
            fact["history_complete"] = False
            opened = achievements.update_achievements(
                conn, "alice", mode="rated_pvp", result="win", credited=True,
                fact=fact, ranked={}, previous_elo=1000,
                opponent_previous_elo=1000, config=CONFIG, opened_at=1000)
            self.assertNotIn("B03", {item["id"] for item in opened})


class MatchFactsTest(unittest.TestCase):
    def make_match(self, match_id="facts"):
        return Match(CATALOG, [1] * 30, [6] * 30, seed=7, match_id=match_id,
                     player_ids=("alice", "bob"))

    def prepare_play(self, match, hand):
        state = match.engine.state
        state.active_player = 0
        state.phase = "play"
        state.players[0].hand = list(hand)
        state.players[0].mana = 10
        state.players[0].max_mana = 10

    def prepare_attack(self, match, seat, attacker_id, attack, health=5):
        state = match.engine.state
        state.active_player = seat
        state.phase = "attack"
        state.players[seat].board = [Minion(
            instance_id=attacker_id, card_id=21, attack=attack, health=health,
            summoning_sick=False)]
        match.engine._next_instance_id = max(match.engine._next_instance_id, attacker_id + 1)

    def test_duplicate_intent_and_identical_cards_on_different_turns(self):
        match = self.make_match()
        self.prepare_play(match, [21])
        action = {"kind": "play_card", "hand_index": 0}
        match.apply_intent(0, action, match.seq, intent_id="same-intent")
        first = json.dumps(match.progress_facts, sort_keys=True)
        duplicate = match.apply_intent(0, action, 1, intent_id="same-intent")
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(json.dumps(match.progress_facts, sort_keys=True), first)
        for _ in range(2):
            match.engine.state.turn += 2
            self.prepare_play(match, [21])
            match.apply_intent(0, action, match.seq)
        fact = match.progress_facts["players"]["0"]
        self.assertEqual(fact["cards_played"], 3)
        self.assertEqual(fact["unique_cards"], [21])
        self.assertEqual(fact["best_turn_plays"], 1)
        self.assertEqual(fact["cards_by_type"]["mcp"], 3)

    def test_exact_lethal_and_overkill_are_distinct(self):
        exact = self.make_match("exact")
        exact.engine.state.players[0].hero_hp = 1
        exact.engine.state.players[1].hero_hp = 5
        self.prepare_attack(exact, 0, 900, 5)
        exact.apply_intent(0, {"kind": "attack", "attacker_id": 900,
                               "target": {"type": "hero"}}, exact.seq)
        fact = progress_facts.participant_fact(
            exact.progress_facts, 0, exact.engine.state, won=True, normal_finish=True)
        self.assertTrue(fact["exact_lethal_win"])
        self.assertTrue(fact["win_at_one_hp"])

        overkill = self.make_match("overkill")
        overkill.engine.state.players[1].hero_hp = 5
        self.prepare_attack(overkill, 0, 900, 10)
        overkill.apply_intent(0, {"kind": "attack", "attacker_id": 900,
                                  "target": {"type": "hero"}}, overkill.seq)
        fact = progress_facts.participant_fact(
            overkill.progress_facts, 0, overkill.engine.state, won=True, normal_finish=True)
        self.assertFalse(fact["exact_lethal_win"])

    def test_flawless_is_not_awarded_after_lost_hp_is_restored(self):
        match = self.make_match()
        match.engine.state.players[0].board = []
        self.prepare_attack(match, 1, 901, 1)
        match.apply_intent(1, {"kind": "attack", "attacker_id": 901,
                               "target": {"type": "hero"}}, match.seq)
        self.assertEqual(match.engine.state.players[0].hero_hp, 24)
        match.engine.state.players[0].hero_hp = 25  # тестовое восстановление
        match.engine.state.players[1].hero_hp = 1
        self.prepare_attack(match, 0, 900, 1)
        match.apply_intent(0, {"kind": "attack", "attacker_id": 900,
                               "target": {"type": "hero"}}, match.seq)
        fact = progress_facts.participant_fact(
            match.progress_facts, 0, match.engine.state, won=True, normal_finish=True)
        self.assertFalse(fact["flawless_win"])

    def test_turn_kills_count_unique_enemy_instances_including_trade(self):
        match = self.make_match()
        for index in range(3):
            attacker_id = 900 + index * 2
            target_id = attacker_id + 1
            self.prepare_attack(match, 0, attacker_id, 1, health=1)
            match.engine.state.players[1].board = [Minion(
                instance_id=target_id, card_id=21, attack=1, health=1,
                keywords=["taunt"], summoning_sick=False)]
            match.apply_intent(0, {"kind": "attack", "attacker_id": attacker_id,
                                   "target": {"type": "minion", "instance_id": target_id}},
                               match.seq)
        fact = match.progress_facts["players"]["0"]
        self.assertEqual(fact["best_turn_kills"], 3)
        self.assertEqual(len(fact["turn_kills"][str(match.engine.state.turn)]), 3)

    def test_sidecar_restores_facts_without_changing_snapshot_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            server = Server(CATALOG, root / "test.db", matches_dir=root / "matches",
                            require_auth=False, progression_enabled=True,
                            deck_builder=lambda _ids, _rng: ([1] * 30, [6] * 30))
            match = Match(server.deck_catalog, [1] * 30, [6] * 30, seed=7,
                          match_id="persisted", player_ids=("alice", "bob"))
            self.prepare_play(match, [21])
            match.apply_intent(0, {"kind": "play_card", "hand_index": 0}, match.seq)
            server.matches[match.match_id] = match
            server._persist(match)
            expected_hash = match.state_hash()
            server.close()
            restored = Server(CATALOG, root / "test.db", matches_dir=root / "matches",
                              require_auth=False, progression_enabled=True)
            try:
                loaded = restored.matches["persisted"]
                self.assertEqual(loaded.state_hash(), expected_hash)
                self.assertTrue(loaded.progress_facts["complete"])
                self.assertEqual(loaded.progress_facts["players"]["0"]["cards_played"], 1)
                restored._facts_paths("persisted")[0].unlink()
                restored._load_facts(loaded)
                self.assertFalse(loaded.progress_facts["complete"])
            finally:
                restored.close()


if __name__ == "__main__":
    unittest.main()
