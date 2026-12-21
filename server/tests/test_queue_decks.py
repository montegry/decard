# -*- coding: utf-8 -*-
"""Регрессия альфа-PvP: generic-колоды, подтверждение очереди и пакет сервера."""
from __future__ import annotations

import asyncio
import json
import runpy
import sys
import tempfile
import unittest
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
import server.app as app_module  # noqa: E402
from server.app import Server  # noqa: E402
from server.tests.test_ws_integration import WSClient  # noqa: E402

CAT = Catalog.load(ROOT / "data" / "card_catalog.json")


def generic_deck() -> list[int]:
    """30 карт, включая все generic 9000+; не более двух копий."""
    ids = list(range(9000, 9007)) + CAT.ids[:8]
    return [cid for cid in ids for _ in range(2)]


class QueueDeckIntegrationTest(unittest.TestCase):
    def test_rejected_deck_does_not_enter_queue(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                server = Server(CAT, db_path=Path(tmp) / "t.db",
                                audit_dir=tmp, seed=7, require_auth=False)
                async with websockets.serve(server.handle, "127.0.0.1", 0) as wss:
                    port = wss.sockets[0].getsockname()[1]
                    client = WSClient()
                    try:
                        await client.connect(f"ws://127.0.0.1:{port}", "player")
                        deck = generic_deck()
                        await client.ws.send(json.dumps({
                            "type": "queue_join", "deck": deck[:-1]}))
                        error = await client.next("error")
                        self.assertEqual(error["code"], "bad_deck")
                        self.assertIn("30", error["message"])
                        self.assertEqual(server.queue, [])

                        # После ошибки та же сессия может исправить колоду и войти.
                        await client.ws.send(json.dumps({
                            "type": "queue_join", "deck": deck}))
                        await client.next("queue_joined")
                        self.assertEqual(len(server.queue), 1)
                    finally:
                        await client.close()
                        server.close()

        asyncio.run(scenario())

    def test_two_generic_decks_make_one_pvp_match(self):
        async def scenario():
            old_tick = app_module.MATCHMAKING_TICK_SEC
            app_module.MATCHMAKING_TICK_SEC = 0.02
            with tempfile.TemporaryDirectory() as tmp:
                server = Server(CAT, db_path=Path(tmp) / "t.db",
                                audit_dir=tmp, seed=7, require_auth=False)
                self.assertTrue(all(cid in server.deck_catalog.ids
                                    for cid in range(9000, 9007)))
                async with websockets.serve(server.handle, "127.0.0.1", 0) as wss:
                    port = wss.sockets[0].getsockname()[1]
                    url = f"ws://127.0.0.1:{port}"
                    mm = asyncio.create_task(server.matchmaking_loop())
                    a, b = WSClient(), WSClient()
                    try:
                        await a.connect(url, "alice")
                        await b.connect(url, "bob")
                        deck = generic_deck()
                        for client in (a, b):
                            await client.ws.send(json.dumps({
                                "type": "queue_join", "deck": deck}))
                            await client.next("queue_joined")
                        ma, mb = (await a.next("match_found"),
                                  await b.next("match_found"))
                        self.assertEqual(ma["match_id"], mb["match_id"])
                        self.assertEqual(server.queue, [])
                        match = server.matches[ma["match_id"]]
                        for seat in (0, 1):
                            player = match.engine.state.players[seat]
                            # Второму игроку движок добавляет «Монетку» id=0.
                            actual = [cid for cid in player.deck + player.hand
                                      if cid != 0]
                            self.assertEqual(sorted(actual), sorted(deck))
                    finally:
                        await a.close()
                        await b.close()
                        mm.cancel()
                        server.close()
                        app_module.MATCHMAKING_TICK_SEC = old_tick

        asyncio.run(scenario())


class ServerPackageTest(unittest.TestCase):
    @unittest.skipUnless((ROOT / "install" / "build_release.py").exists(),
                         "проверка доступна только в исходном дереве")
    def test_server_release_and_installer_include_scanner(self):
        ns = runpy.run_path(str(ROOT / "install" / "build_release.py"))
        self.assertIn("scanner", ns["SERVER_DIRS"])
        installer = (ROOT / "install" / "server" / "install.sh").read_text(
            encoding="utf-8")
        loop = next(line for line in installer.splitlines()
                    if line.startswith("for d in ") and "game_core" in line)
        self.assertIn("scanner", loop)


if __name__ == "__main__":
    unittest.main()
