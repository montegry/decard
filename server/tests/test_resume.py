# -*- coding: utf-8 -*-
"""W6, критерий: прерванная партия восстанавливается (рестарт сервера).

1) Матч против бота, несколько ходов, снапшот на диске.
2) «Рестарт»: новый Server на тех же каталогах (память чистая).
3) hello → active_matches; rejoin → состояние идентично снимку;
   партия доигрывается до game_over.
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from server.app import Server  # noqa: E402
from server.match import Match  # noqa: E402
from simulator.run_calibration import build_decks  # noqa: E402
import random  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


class SnapshotUnitTest(unittest.TestCase):
    """Match.snapshot/restore: состояние движка идентично побайтово."""

    def test_roundtrip_midgame(self):
        rng = random.Random(5)
        d0, d1 = build_decks(rng, CATALOG.ids, mode="sample",
                             deck_size=30, copies=2)
        m = Match(CATALOG, d0, d1, seed=99, match_id="snap", audit_dir=None)
        # пара ходов игрока 0 для нестартового состояния
        m.apply_intent(0, {"kind": "end_play_phase"}, m.seq)
        m.apply_intent(0, {"kind": "end_turn"}, m.seq)
        before = m.engine.state.to_dict()

        m2 = Match.restore(CATALOG, m.snapshot())
        self.assertEqual(m2.engine.state.to_dict(), before)
        self.assertEqual(m2.seq, m.seq)
        self.assertEqual(m2.engine._next_instance_id, m.engine._next_instance_id)
        self.assertEqual(m2.engine._turn_counts, m.engine._turn_counts)
        # восстановленный матч играбелен: ход игрока 1 проходит
        m2.apply_intent(1, {"kind": "end_play_phase"}, m2.seq)


class ResumeE2ETest(unittest.TestCase):
    def test_match_survives_server_restart(self):
        asyncio.run(self._scenario())

    async def _scenario(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "t.db"
            mdir = Path(tmp) / "matches"
            adir = Path(tmp) / "audit"

            async def play_some(port):
                async with websockets.connect(f"ws://127.0.0.1:{port}") as ws:
                    async def send(msg):
                        await ws.send(json.dumps(msg))

                    async def recv():
                        return json.loads(await asyncio.wait_for(ws.recv(), 15))

                    await send({"type": "hello", "player_id": "hero", "token": "t"})
                    welcome = await recv()
                    return ws, send, recv, welcome

            # ---- сервер 1: начинаем партию, делаем ход
            srv1 = Server(CATALOG, db_path=db, audit_dir=adir,
                          matches_dir=mdir, seed=7, require_auth=False)
            async with websockets.serve(srv1.handle, "127.0.0.1", 0) as wss1:
                port = wss1.sockets[0].getsockname()[1]
                async with websockets.connect(f"ws://127.0.0.1:{port}") as ws:
                    async def send(msg):
                        await ws.send(json.dumps(msg))

                    async def recv():
                        return json.loads(await asyncio.wait_for(ws.recv(), 15))

                    await send({"type": "hello", "player_id": "hero", "token": "t"})
                    await recv()
                    await send({"type": "play_bot"})
                    mf = await recv()
                    mid = mf["match_id"]
                    state = await recv()
                    # ход игрока 0: завершаем розыгрыш и ход
                    for action in ({"kind": "end_play_phase"}, {"kind": "end_turn"}):
                        await send({"type": "intent", "match_id": mid,
                                    "seq_expected": state["seq"], "action": action})
                        state = await recv()
                    # бот отвечает (broadcast)
                    state = await recv()
                    turn_before = state["view"]["turn"]
                    self.assertIn(mid, srv1.matches)
                # клиент «ушёл работать»; снапшот на диске
                snap = mdir / f"match_{mid}.json"
                self.assertTrue(snap.exists(), "снапшот не записан")
            srv1.close()  # «рестарт»: процесс умер

            # ---- сервер 2: чистая память, те же каталоги
            srv2 = Server(CATALOG, db_path=db, audit_dir=adir,
                          matches_dir=mdir, seed=7, require_auth=False)
            self.assertIn(mid, srv2.matches, "матч не восстановлен со снапшота")
            restored = srv2.matches[mid]
            self.assertEqual(restored.engine.state.turn, turn_before)
            self.assertFalse(restored.over)
            async with websockets.serve(srv2.handle, "127.0.0.1", 0) as wss2:
                port2 = wss2.sockets[0].getsockname()[1]
                async with websockets.connect(f"ws://127.0.0.1:{port2}") as ws:
                    async def send(msg):
                        await ws.send(json.dumps(msg))

                    async def recv():
                        return json.loads(await asyncio.wait_for(ws.recv(), 15))

                    await send({"type": "hello", "player_id": "hero", "token": "t"})
                    welcome = await recv()
                    parked = welcome["active_matches"]
                    self.assertEqual(len(parked), 1)
                    self.assertEqual(parked[0]["match_id"], mid)
                    self.assertEqual(parked[0]["opponent"], "bot")
                    # «Продолжить партию»
                    await send({"type": "rejoin", "match_id": mid, "last_seq": 0})
                    state = await recv()
                    self.assertEqual(state["view"]["turn"], turn_before)
                    self.assertEqual(state["view"]["seat"], 0)
                    # доигрываем до конца
                    over = None
                    guard = 0
                    while over is None and guard < 400:
                        guard += 1
                        view = state["view"]
                        if view["phase"] == "game_over":
                            over = await recv()
                            break
                        if view["active_player"] != 0:
                            state = await recv()
                            continue
                        me = view["players"][0]
                        action = None
                        if view["phase"] == "play":
                            for hi in range(len(me.get("hand", [])) - 1, -1, -1):
                                await send({"type": "intent", "match_id": mid,
                                            "seq_expected": state["seq"],
                                            "action": {"kind": "play_card",
                                                       "hand_index": hi}})
                                msg = await recv()
                                if msg["type"] == "state":
                                    state = msg
                            action = {"kind": "end_play_phase"}
                        else:
                            for mn in me["board"]:
                                if not mn["summoning_sick"] and mn["attack"] > 0:
                                    await send({"type": "intent", "match_id": mid,
                                                "seq_expected": state["seq"],
                                                "action": {"kind": "attack",
                                                           "attacker_id": mn["instance_id"],
                                                           "target": {"type": "hero"}}})
                                    msg = await recv()
                                    if msg["type"] == "state":
                                        state = msg
                                    if state["view"]["phase"] == "game_over":
                                        break
                            action = {"kind": "end_turn"}
                        await send({"type": "intent", "match_id": mid,
                                    "seq_expected": state["seq"],
                                    "action": action})
                        msg = await recv()
                        if msg["type"] == "state":
                            state = msg
                        elif msg["type"] == "game_over":
                            over = msg
                    self.assertIsNotNone(over, "партия после рестарта не доиграна")
                    self.assertEqual(over["type"], "game_over")
            srv2.close()
            # завершённый матч удалён из снапшотов
            self.assertFalse((mdir / f"match_{mid}.json").exists())


if __name__ == "__main__":
    unittest.main()
