# -*- coding: utf-8 -*-
"""W5: ephemeral events для анимаций не меняют авторитетный snapshot/replay."""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from server.app import Server  # noqa: E402
from server.match import Match  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


class FakeSocket:
    def __init__(self):
        self.messages = []
        self.closed = False

    async def send(self, raw):
        self.messages.append(json.loads(raw))


def played_and_attacked_match(catalog=CATALOG) -> Match:
    """Реальные Intent: на втором ходу существо с charge выходит и атакует."""
    match = Match(catalog, [75] * 30, [75] * 30, seed=5, match_id="41")
    for seat in (0, 1):
        match.apply_intent(seat, {"kind": "end_play_phase"}, match.seq)
        match.apply_intent(seat, {"kind": "end_turn"}, match.seq)
    hand_index = match.engine.state.players[0].hand.index(75)
    match.apply_intent(0, {"kind": "play_card", "hand_index": hand_index}, match.seq)
    match.apply_intent(0, {"kind": "end_play_phase"}, match.seq)
    attacker = match.engine.state.players[0].board[0]
    match.apply_intent(0, {
        "kind": "attack", "attacker_id": attacker.instance_id,
        "target": {"type": "hero"},
    }, match.seq)
    return match


class VisualEventsTest(unittest.TestCase):
    def test_public_incremental_events_and_snapshot_unchanged(self):
        asyncio.run(self._public_incremental_events())

    async def _public_incremental_events(self):
        match = played_and_attacked_match()
        with tempfile.TemporaryDirectory() as tmp:
            server = Server(CATALOG, db_path=Path(tmp) / "t.db", require_auth=False)
            try:
                server.matches[match.match_id] = match
                # seq=1 — start; далее в журнале есть play_card и attack.
                server._visual_seq[match.match_id] = 1
                first, second = FakeSocket(), FakeSocket()
                server.sessions[first] = {"player_id": "player-0", "seat": 0, "match": match}
                server.sessions[second] = {"player_id": "player-1", "seat": 1, "match": match}
                before = json.dumps(match.snapshot(), sort_keys=True, ensure_ascii=False)
                before_hash = match.state_hash()
                before_log = json.dumps(match.event_log, sort_keys=True, ensure_ascii=False)

                await server._broadcast_state(match)
                self.assertEqual(len(first.messages), 1)
                self.assertEqual(len(second.messages), 1)
                for seat, message in enumerate((first.messages[0], second.messages[0])):
                    self.assertEqual(message["type"], "state")
                    self.assertEqual(message["view"]["seat"], seat)
                    events = message["events"]
                    self.assertEqual([event["kind"] for event in events], ["play_card", "attack"])
                    self.assertEqual(events[0], {
                        "seq": 6, "actor": 0, "kind": "play_card", "card_id": 75,
                    })
                    attack = events[1]
                    self.assertEqual(set(attack), {"seq", "actor", "kind", "attacker_id", "target"})
                    self.assertEqual(attack["actor"], 0)
                    self.assertEqual(attack["target"], "hero")
                    serialized = json.dumps(events, ensure_ascii=False)
                    self.assertNotIn("engine_log", serialized)
                    self.assertNotIn("hand", serialized)
                    self.assertNotIn("draw", serialized)

                self.assertEqual(json.dumps(match.snapshot(), sort_keys=True, ensure_ascii=False), before)
                self.assertEqual(match.state_hash(), before_hash)
                self.assertEqual(json.dumps(match.event_log, sort_keys=True, ensure_ascii=False), before_log)

                await server._broadcast_state(match)
                self.assertNotIn("events", first.messages[1], "broadcast без новых действий пуст")
                self.assertNotIn("events", match.rejoin(0, 0), "rejoin не повторяет историю")
            finally:
                server.close()

    def test_restore_starts_visual_cursor_at_current_seq(self):
        asyncio.run(self._restore_cursor())

    async def _restore_cursor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            matches_dir = root / "matches"
            first = Server(CATALOG, db_path=root / "t.db", matches_dir=matches_dir,
                           require_auth=False)
            match = played_and_attacked_match(first.deck_catalog)
            first.matches[match.match_id] = match
            first._persist(match)
            first.close()

            restored_server = Server(CATALOG, db_path=root / "t.db", matches_dir=matches_dir,
                                     require_auth=False)
            try:
                restored = restored_server.matches[match.match_id]
                self.assertEqual(restored_server._visual_seq[match.match_id], match.seq)
                self.assertEqual(restored_server._visual_events(
                    restored, restored_server._visual_seq[match.match_id]), [])
                socket = FakeSocket()
                restored_server.sessions[socket] = {
                    "player_id": "player-0", "seat": 0, "match": restored,
                }
                await restored_server._broadcast_state(restored)
                self.assertNotIn("events", socket.messages[0],
                                 "после рестарта старая история не отправляется как новая")
            finally:
                restored_server.close()


if __name__ == "__main__":
    unittest.main()
