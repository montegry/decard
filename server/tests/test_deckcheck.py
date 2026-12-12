# -*- coding: utf-8 -*-
"""Альфа v1.0: сервер авторитетно валидирует клиентскую колоду.

Критерии: валидная колода принята и использована в матче; читерская
(не 30 карт, 3 копии, чужой id, не-числа) отклонена с bad_deck;
без колоды — откат на серверные колоды (обратная совместимость).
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
from server import deckcheck  # noqa: E402
from server.app import Server  # noqa: E402

CAT = Catalog.load(ROOT / "data" / "card_catalog.json")


def good_deck() -> list[int]:
    """30 валидных id: 15 карт по 2 копии из каталога."""
    ids = CAT.ids[:15]
    return [cid for cid in ids for _ in range(2)]


class ValidateUnitTest(unittest.TestCase):
    def test_valid_deck_passes(self):
        deck = deckcheck.validate_deck(good_deck(), CAT)
        self.assertEqual(len(deck), 30)

    def test_wrong_size_rejected(self):
        with self.assertRaises(deckcheck.DeckError):
            deckcheck.validate_deck(good_deck()[:29], CAT)

    def test_three_copies_rejected(self):
        deck = good_deck()
        deck[2] = deck[0]  # третья копия
        with self.assertRaises(deckcheck.DeckError):
            deckcheck.validate_deck(deck, CAT)

    def test_unknown_card_rejected(self):
        deck = good_deck()
        deck[0] = 424242
        with self.assertRaises(deckcheck.DeckError):
            deckcheck.validate_deck(deck, CAT)

    def test_non_int_rejected(self):
        deck = good_deck()
        deck[0] = "1"
        with self.assertRaises(deckcheck.DeckError):
            deckcheck.validate_deck(deck, CAT)
        deck = good_deck()
        deck[0] = True
        with self.assertRaises(deckcheck.DeckError):
            deckcheck.validate_deck(deck, CAT)

    def test_not_a_list_rejected(self):
        with self.assertRaises(deckcheck.DeckError):
            deckcheck.validate_deck({"cards": []}, CAT)


class ServerDeckTest(unittest.TestCase):
    def test_play_bot_deck_flows(self):
        asyncio.run(self._scenario())

    async def _scenario(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = Server(CAT, db_path=Path(tmp) / "t.db",
                            audit_dir=tmp, seed=3, require_auth=False)
            async with websockets.serve(server.handle, "127.0.0.1", 0) as wss:
                port = wss.sockets[0].getsockname()[1]
                try:
                    async with websockets.connect(
                            f"ws://127.0.0.1:{port}") as ws:

                        async def send(msg):
                            await ws.send(json.dumps(msg))

                        async def recv():
                            return json.loads(
                                await asyncio.wait_for(ws.recv(), 10))

                        await send({"type": "hello", "player_id": "p",
                                    "token": "t"})
                        self.assertEqual((await recv())["type"], "welcome")

                        # 1. читерская колода — ошибка bad_deck, матча нет
                        cheat = good_deck()[:29] + [424242]
                        await send({"type": "play_bot", "deck": cheat})
                        err = await recv()
                        self.assertEqual(err["type"], "error")
                        self.assertEqual(err["code"], "bad_deck")

                        # 2. валидная колода — матч создан именно с ней
                        deck = good_deck()
                        await send({"type": "play_bot", "deck": deck})
                        mf = await recv()
                        self.assertEqual(mf["type"], "match_found")
                        state = await recv()
                        self.assertEqual(state["type"], "state")
                        match = server.matches[mf["match_id"]]
                        mine = match.engine.state.players[0].deck
                        hand = match.engine.state.players[0].hand
                        got = sorted(mine + hand)
                        self.assertEqual(got, sorted(deck))

                        # 3. без колоды — серверная (обратная совместимость)
                        # открепляем сессию от матча напрямую и просим новый
                        s = next(s for s in server.sessions.values()
                                 if s["player_id"] == "p")
                        s["match"], s["seat"] = None, None
                        server.matches.pop(mf["match_id"])
                        await send({"type": "play_bot"})
                        mf2 = await recv()
                        self.assertEqual(mf2["type"], "match_found")
                        await recv()  # state
                        match2 = server.matches[mf2["match_id"]]
                        m2deck = match2.engine.state.players[0].deck
                        m2hand = match2.engine.state.players[0].hand
                        self.assertEqual(len(m2deck) + len(m2hand), 30)
                finally:
                    server.close()


if __name__ == "__main__":
    unittest.main()
