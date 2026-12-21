# -*- coding: utf-8 -*-
"""W5, критерий: полная партия против бота проходима (play_bot по WS).

Клиент играет жадно через тот же протокол, что и client.js; бот отвечает
серверной политикой. Партия обязана дойти до game_over; рейтинг не меняется
(PvE), аудит матча существует.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from server import ratings  # noqa: E402
from server.app import Server  # noqa: E402


class VsBotTest(unittest.TestCase):
    def test_full_game_vs_bot(self):
        asyncio.run(self._scenario("basic"))

    def test_full_game_vs_normal_bot(self):
        asyncio.run(self._scenario("normal"))

    async def _scenario(self, difficulty):
        with tempfile.TemporaryDirectory() as tmp:
            server = Server(Catalog.load(ROOT / "data" / "card_catalog.json"),
                            db_path=Path(tmp) / "t.db", audit_dir=tmp, seed=11,
                            require_auth=False)
            async with websockets.serve(server.handle, "127.0.0.1", 0) as wss:
                port = wss.sockets[0].getsockname()[1]
                try:
                    async with websockets.connect(f"ws://127.0.0.1:{port}") as ws:
                        async def send(msg):
                            await ws.send(json.dumps(msg))

                        async def recv():
                            return json.loads(await asyncio.wait_for(ws.recv(), 15))

                        await send({"type": "hello", "player_id": "hero", "token": "t"})
                        self.assertEqual((await recv())["type"], "welcome")
                        await send({"type": "play_bot", "bot_difficulty": difficulty})
                        mf = await recv()
                        self.assertEqual(mf["type"], "match_found")
                        self.assertEqual(mf["opponent"]["player_id"], "bot")
                        self.assertEqual(mf["opponent"]["difficulty"], difficulty)
                        state = await recv()
                        self.assertEqual(state["type"], "state")

                        over = None
                        intents = 0
                        self._pending_over = None
                        while over is None:
                            view = state["view"]
                            if view["phase"] == "game_over":
                                # game_over мог уже прийти внутри _intent (летал)
                                while self._pending_over is None:
                                    msg = await recv()
                                    if msg["type"] == "game_over":
                                        self._pending_over = msg
                                over = self._pending_over
                                break
                            if view["active_player"] != 0:
                                state = await recv()  # ход бота (broadcast)
                                continue
                            me = view["players"][0]
                            action = None
                            if view["phase"] == "play":
                                for hi in range(len(me.get("hand", [])) - 1, -1, -1):
                                    action = {"kind": "play_card", "hand_index": hi}
                                    st = await self._intent(ws, send, recv, mf, state, action)
                                    if st: state, intents = st, intents + 1
                                action = {"kind": "end_play_phase"}
                            elif view["phase"] == "attack":
                                op = view["players"][1]
                                taunts = [m for m in op["board"]
                                          if "taunt" in m["keywords"]]
                                for mn in me["board"]:
                                    if mn["summoning_sick"] or mn["attack"] <= 0:
                                        continue
                                    tgt = ({"type": "minion",
                                            "instance_id": taunts[0]["instance_id"]}
                                           if taunts else {"type": "hero"})
                                    action = {"kind": "attack",
                                              "attacker_id": mn["instance_id"],
                                              "target": tgt}
                                    st = await self._intent(ws, send, recv, mf, state, action)
                                    if st: state, intents = st, intents + 1
                                action = {"kind": "end_turn"}
                            st = await self._intent(ws, send, recv, mf, state, action)
                            if st: state, intents = st, intents + 1
                            else: state = await recv()  # rejected? берём свежий state

                        self.assertEqual(over["type"], "game_over")
                        self.assertIn(over["winner_seat"], (0, 1, None))
                        self.assertGreater(intents, 4, "партия подозрительно короткая")
                        # PvE: рейтинг без изменений
                        self.assertEqual(over["new_ratings"]["hero"], 1000.0)
                        # статистика PvE ведётся: 1 партия, победа по итогу
                        st = over["stats"]["hero"]
                        self.assertEqual(st["games"], 1)
                        self.assertEqual(st["wins"],
                                         1 if over["winner_seat"] == 0 else 0)
                finally:
                    server.close()
            # аудит матча записан
            audits = list(Path(tmp).glob("match_*.ndjson"))
            self.assertEqual(len(audits), 1)
            text = audits[0].read_text(encoding="utf-8")
            self.assertIn('"game_over"', text)

    async def _intent(self, ws, send, recv, mf, state, action):
        """Intent; при успехе возвращает свой новый state (broadcast бота
        и оппонента вычитываем по ходу). При отказе — None. game_over
        прячем в _pending_over — основной цикл заберёт."""
        await send({"type": "intent", "match_id": mf["match_id"],
                    "seq_expected": state["seq"], "action": action})
        while True:
            msg = await recv()
            if msg["type"] == "state":
                # первый state после моего Intent — мой; сохраняем и ждём,
                # не придёт ли ещё (ход бота придёт позже основным циклом)
                if msg["seq"] > state["seq"]:
                    return msg
            elif msg["type"] == "intent_rejected":
                return None
            elif msg["type"] == "game_over":
                self._pending_over = msg
                return state  # матч окончен; основной цикл доберёт


if __name__ == "__main__":
    unittest.main()
