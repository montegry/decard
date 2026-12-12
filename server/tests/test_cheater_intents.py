# -*- coding: utf-8 -*-
"""W4, критерий: читерский Intent отклоняется, состояние неизменно (ADR-0005 §7)."""
from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from game_core.state import Minion  # noqa: E402
from server import protocol  # noqa: E402
from server.match import Match, Reject  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


def make_match(tmp: str) -> Match:
    deck = [61, 62, 63, 64, 65, 66, 68, 72, 77, 79] * 3  # 30 заклинаний и существ
    creatures = [21, 22, 26, 30, 34, 36, 41, 44, 47, 48] * 2
    return Match(CATALOG, deck + creatures[:10], creatures + deck[:10],
                 seed=42, match_id="cheat-test", audit_dir=tmp)


class CheaterIntentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = make_match(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _snapshot(self) -> dict:
        return copy.deepcopy(self.m.engine.state.to_dict())

    def _assert_rejected(self, code: str, seat: int, action: dict, seq: int):
        before = self._snapshot()
        before_seq = self.m.seq
        with self.assertRaises(Reject) as ctx:
            self.m.apply_intent(seat, action, seq)
        self.assertEqual(ctx.exception.code, code)
        self.assertEqual(self._snapshot(), before, "состояние изменилось после отказа")
        self.assertEqual(self.m.seq, before_seq, "seq сдвинулся после отказа")

    def test_play_not_your_turn(self):
        self._assert_rejected(protocol.NOT_YOUR_TURN, 1,
                              {"kind": "play_card", "hand_index": 0}, self.m.seq)

    def test_stale_seq(self):
        self._assert_rejected(protocol.STALE_SEQ, 0,
                              {"kind": "end_play_phase"}, self.m.seq - 1)

    def test_future_seq_forged(self):
        self._assert_rejected(protocol.STALE_SEQ, 0,
                              {"kind": "end_play_phase"}, self.m.seq + 5)

    def test_bad_hand_index(self):
        # вне лимита руки (0..9) — протокольная ошибка
        self._assert_rejected(protocol.BAD_ACTION, 0,
                              {"kind": "play_card", "hand_index": 99}, self.m.seq)
        self._assert_rejected(protocol.BAD_ACTION, 0,
                              {"kind": "play_card", "hand_index": -1}, self.m.seq)
        # в лимите, но за пределами фактической руки — правило движка
        hand_len = len(self.m.engine.state.players[0].hand)
        self._assert_rejected(protocol.RULE_VIOLATION, 0,
                              {"kind": "play_card", "hand_index": hand_len}, self.m.seq)

    def test_attack_with_enemy_minion(self):
        # даём оппоненту существо, пытаемся атаковать им за себя
        eng = self.m.engine
        eng.state.players[1].board.append(Minion(instance_id=900, card_id=21,
                                                 attack=6, health=5,
                                                 summoning_sick=False))
        eng.state.phase = "attack"
        self._assert_rejected(protocol.RULE_VIOLATION, 0,
                              {"kind": "attack", "attacker_id": 900,
                               "target": {"type": "hero"}}, self.m.seq)

    def test_attack_past_taunt(self):
        eng = self.m.engine
        eng.state.players[0].board.append(Minion(instance_id=901, card_id=21,
                                                 attack=6, health=5,
                                                 summoning_sick=False))
        eng.state.players[1].board.append(Minion(instance_id=902, card_id=22,
                                                 attack=4, health=4,
                                                 keywords=["taunt"],
                                                 summoning_sick=False))
        eng.state.phase = "attack"
        self._assert_rejected(protocol.RULE_VIOLATION, 0,
                              {"kind": "attack", "attacker_id": 901,
                               "target": {"type": "hero"}}, self.m.seq)

    def test_attack_wrong_phase(self):
        self._assert_rejected(protocol.RULE_VIOLATION, 0,
                              {"kind": "attack", "attacker_id": 1,
                               "target": {"type": "hero"}}, self.m.seq)

    def test_bad_target_type(self):
        self._assert_rejected(protocol.BAD_TARGET, 0,
                              {"kind": "attack", "attacker_id": 1,
                               "target": {"type": "deck"}}, self.m.seq)

    def test_unknown_action_kind(self):
        self._assert_rejected(protocol.BAD_ACTION, 0,
                              {"kind": "concede_all_opponent_cards"}, self.m.seq)

    def test_intent_after_match_over(self):
        self.m.over = True
        self._assert_rejected(protocol.MATCH_OVER, 0,
                              {"kind": "end_turn"}, self.m.seq)

    def test_bad_seat(self):
        with self.assertRaises(Reject) as ctx:
            self.m.apply_intent(7, {"kind": "end_turn"}, self.m.seq)
        self.assertEqual(ctx.exception.code, protocol.NOT_IN_MATCH)

    def test_view_hides_opponent_hand(self):
        v0 = self.m.view(0)
        self.assertIn("hand", v0["players"][0])
        self.assertNotIn("hand", v0["players"][1])
        self.assertNotIn("deck", v0["players"][1])
        self.assertEqual(v0["players"][1]["hand_count"],
                         len(self.m.engine.state.players[1].hand))
        # seed не утекает клиенту
        self.assertNotIn("seed", v0)

    def test_audit_written(self):
        self.m.apply_intent(0, {"kind": "end_play_phase"}, self.m.seq)
        audit = Path(self.tmp.name) / "match_cheat-test.ndjson"
        self.assertTrue(audit.exists())
        lines = audit.read_text(encoding="utf-8").strip().splitlines()
        self.assertGreaterEqual(len(lines), 3)  # start + event + intent


if __name__ == "__main__":
    unittest.main()
