# -*- coding: utf-8 -*-
"""Выбор политики бота, совместимость протокола и восстановление уровня."""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from game_core.cards import Catalog
from server import bot as bot_module
from server.app import Server
from server.match import Match
from server.protocol import ProtocolError

ROOT = Path(__file__).resolve().parents[2]
CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


class FakeWebSocket:
    def __init__(self):
        self.sent = []

    async def send(self, raw):
        self.sent.append(json.loads(raw))


def session(ws, match=None):
    return {"player_id": "hero", "seat": None if match is None else 0,
            "match": match}


class BotDifficultyTest(unittest.TestCase):
    def test_default_and_invalid_difficulty(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                server = Server(CATALOG, db_path=Path(tmp) / "test.db",
                                seed=7, require_auth=False)
                try:
                    ws = FakeWebSocket()
                    server.sessions[ws] = session(ws)
                    await server._on_play_bot(ws, {"type": "play_bot"})
                    match = ws.sent[0]
                    self.assertEqual(match["type"], "match_found")
                    self.assertEqual(match["opponent"]["difficulty"], "basic")
                    self.assertEqual(server._bot_policies[match["match_id"]], "basic")

                    bad_ws = FakeWebSocket()
                    server.sessions[bad_ws] = session(bad_ws)
                    before = set(server.matches)
                    with self.assertRaises(ProtocolError) as rejected:
                        await server._on_play_bot(bad_ws, {
                            "type": "play_bot", "bot_difficulty": "impossible"})
                    self.assertEqual(rejected.exception.code, "bad_bot_difficulty")
                    self.assertEqual(set(server.matches), before)
                    self.assertIsNone(server.sessions[bad_ws]["match"])
                finally:
                    server.close()

        asyncio.run(scenario())

    def test_normal_policy_snapshot_and_restart(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                matches = root / "matches"
                db = root / "test.db"
                first = Server(CATALOG, db_path=db, matches_dir=matches,
                               seed=7, require_auth=False)
                ws = FakeWebSocket()
                first.sessions[ws] = session(ws)
                await first._on_play_bot(ws, {
                    "type": "play_bot", "bot_difficulty": "normal"})
                found = ws.sent[0]
                self.assertEqual(found["opponent"]["difficulty"], "normal")
                self.assertEqual(found["opponent"]["label"], "Бот · обычный")
                match = first.matches[found["match_id"]]
                match.apply_intent(0, {"kind": "end_play_phase"}, match.seq)
                match.apply_intent(0, {"kind": "end_turn"}, match.seq)
                first._persist(match)
                before = match.snapshot(include_hash=True)
                twin = Match.restore(first.deck_catalog, before)
                bot_module.normal_take_turn(match, 1)
                bot_module.normal_take_turn(twin, 1)
                self.assertEqual(match.snapshot(include_hash=True),
                                 twin.snapshot(include_hash=True))
                first.close()

                second = Server(CATALOG, db_path=db, matches_dir=matches,
                                seed=8, require_auth=False)
                try:
                    restored = second.matches[found["match_id"]]
                    self.assertEqual(second._bot_policies[restored.match_id], "normal")
                    calls = []
                    real_normal = bot_module.normal_take_turn

                    def tracked(current, seat):
                        calls.append(seat)
                        return real_normal(current, seat)

                    async def no_sleep(_seconds):
                        return None

                    # Snapshot сохранён непосредственно перед ходом бота.
                    self.assertEqual(restored.engine.state.active_player, 1)
                    with patch("server.app.bot.normal_take_turn", new=tracked), \
                            patch("server.app.asyncio.sleep", new=no_sleep):
                        await second._run_bot(restored)
                    self.assertEqual(calls, [1])
                    policy_path, _ = second._bot_policy_paths(restored.match_id)
                    self.assertEqual(json.loads(policy_path.read_text(encoding="utf-8")),
                                     {"bot_difficulty": "normal"})
                finally:
                    second.close()

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
