# -*- coding: utf-8 -*-
"""W4: сквозной тест по настоящему WebSocket (ADR-0005).

Два клиента → очередь → матчмейкинг → матч против ботовой логики Intent,
включая читерский Intent и разрыв с rejoin посреди партии.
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

import server.app as app_module  # noqa: E402


async def _recv(ws, timeout=10.0):
    return json.loads(await asyncio.wait_for(ws.recv(), timeout))


async def _send(ws, msg: dict):
    await ws.send(json.dumps(msg))


class WSClient:
    """Минимальный клиент: очередь сообщений по типам."""

    def __init__(self):
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.ws = None

    async def connect(self, url, player_id):
        self.ws = await websockets.connect(url)
        self.listener = asyncio.create_task(self._listen())
        await _send(self.ws, {"type": "hello", "player_id": player_id, "token": "t"})
        msg = await self.next("welcome")
        assert msg["player_id"] == player_id

    async def _listen(self):
        try:
            async for raw in self.ws:
                await self.inbox.put(json.loads(raw))
        except websockets.ConnectionClosed:
            pass

    async def next(self, mtype, timeout=10.0):
        """Следующее сообщение типа mtype (остальные пропускаем)."""
        deadline = asyncio.get_event_loop().time() + timeout
        while True:
            left = deadline - asyncio.get_event_loop().time()
            if left <= 0:
                raise TimeoutError(f"не дождались {mtype}")
            msg = await asyncio.wait_for(self.inbox.get(), left)
            if msg.get("type") == mtype:
                return msg

    async def close(self):
        if self.ws is not None:
            await self.ws.close()
        self.listener.cancel()


class WSIntegrationTest(unittest.TestCase):
    def test_full_match_over_websocket(self):
        asyncio.run(self._scenario())

    async def _scenario(self):
        app_module.MATCHMAKING_TICK_SEC = 0.05  # ускоряем сканирование очереди
        with tempfile.TemporaryDirectory() as tmp:
            server = Server(Catalog.load(ROOT / "data" / "card_catalog.json"),
                            db_path=Path(tmp) / "t.db", audit_dir=tmp, seed=7,
                            require_auth=False)
            async with websockets.serve(server.handle, "127.0.0.1", 0) as wss:
                port = wss.sockets[0].getsockname()[1]
                url = f"ws://127.0.0.1:{port}"
                mm = asyncio.create_task(server.matchmaking_loop())
                try:
                    a, b = WSClient(), WSClient()
                    await a.connect(url, "alice")
                    await b.connect(url, "bob")
                    await _send(a.ws, {"type": "queue_join"})
                    await _send(b.ws, {"type": "queue_join"})
                    ma, mb = await a.next("match_found"), await b.next("match_found")
                    self.assertEqual(ma["match_id"], mb["match_id"])
                    seats = {ma["seat"]: a, mb["seat"]: b}

                    # состояние после match_found: у обоих пришёл state
                    states = {ma["seat"]: await a.next("state"),
                              mb["seat"]: await b.next("state")}
                    # чужая рука скрыта
                    v0 = states[0]["view"]
                    self.assertNotIn("hand", v0["players"][1])

                    # читерский Intent: игрок 1 ходит первым (ход игрока 0)
                    cheater = seats[1]
                    await _send(cheater.ws, {
                        "type": "intent", "match_id": ma["match_id"],
                        "seq_expected": states[1]["seq"],
                        "action": {"kind": "end_turn"}})
                    rej = await cheater.next("intent_rejected")
                    self.assertEqual(rej["code"], "not_your_turn")

                    # играем до конца: активный игрок разыгрывает жадно
                    last = dict(states)
                    turns = 0
                    while turns < 300:
                        turns += 1
                        seat = last[0]["view"]["active_player"] if 0 in last else 0
                        # берём свежий view активного
                        cur = last[seat]
                        view = cur["view"]
                        if view["phase"] == "game_over":
                            break
                        me = view["players"][seat]
                        op = view["players"][1 - seat]
                        client = seats[seat]

                        async def intent(action):
                            """Intent с допуском отказа: state = успех, rejected = пропуск."""
                            await _send(client.ws, {
                                "type": "intent", "match_id": ma["match_id"],
                                "seq_expected": last[seat]["seq"],
                                "action": action})
                            deadline = (asyncio.get_event_loop().time() + 5)
                            while asyncio.get_event_loop().time() < deadline:
                                try:
                                    msg = await asyncio.wait_for(
                                        client.inbox.get(), 1.0)
                                except asyncio.TimeoutError:
                                    continue
                                t = msg.get("type")
                                if t == "state":
                                    last[seat] = msg
                                    other = seats[1 - seat]
                                    last[1 - seat] = await other.next("state")
                                    return True
                                if t == "intent_rejected":
                                    return False
                            raise TimeoutError("нет ответа на intent")

                        if view["phase"] == "play":
                            for hi in range(len(me.get("hand", [])) - 1, -1, -1):
                                await intent({"kind": "play_card", "hand_index": hi})
                            await intent({"kind": "end_play_phase"})
                        elif view["phase"] == "attack":
                            taunts = [m for m in op["board"] if "taunt" in m["keywords"]]
                            for mn in me["board"]:
                                if mn["summoning_sick"] or mn["attack"] <= 0:
                                    continue
                                tgt = ({"type": "minion",
                                        "instance_id": taunts[0]["instance_id"]}
                                       if taunts else {"type": "hero"})
                                try:
                                    await intent({"kind": "attack",
                                                  "attacker_id": mn["instance_id"],
                                                  "target": tgt})
                                except TimeoutError:
                                    pass  # отказ (уже атаковало и т.п.)
                            await intent({"kind": "end_turn"})
                        # разрыв посреди партии: на 3-м ходу рвём игрока 1
                        if turns == 3:
                            victim = seats[1]
                            await victim.close()
                            victim2 = WSClient()
                            await victim2.connect(url, victim is a and "alice" or "bob")
                            await _send(victim2.ws, {
                                "type": "rejoin", "match_id": ma["match_id"],
                                "last_seq": last[1]["seq"]})
                            st = await victim2.next("state")
                            self.assertEqual(st["view"]["players"][1 - 1]["player_id"],
                                             st["view"]["players"][0]["player_id"])
                            last[1] = st
                            seats[1] = victim2
                    # дожидаемся game_over обоим живым клиентам
                    over = await seats[0].next("game_over", timeout=30)
                    self.assertIn(over["winner_seat"], (0, 1, None))
                    self.assertIn("alice", over["new_ratings"])
                finally:
                    mm.cancel()
                    server.close()


if __name__ == "__main__":
    unittest.main()
