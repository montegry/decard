# -*- coding: utf-8 -*-
"""Регистрация, вход и обязательная серверная проверка сессии."""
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
from server import accounts  # noqa: E402
from server.app import Server  # noqa: E402


class AccountsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(str(Path(self.tmp.name) / "accounts.db"))
        accounts.init_accounts(self.db)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_register_login_and_logout(self):
        login, token = accounts.register(self.db, "Player.One", "secret7")
        self.assertEqual(login, "player.one")
        self.assertEqual(accounts.resolve(self.db, token), "player.one")
        self.assertNotEqual(token, "secret7")
        row = self.db.execute(
            "SELECT password_salt, password_hash FROM accounts").fetchone()
        self.assertNotIn("secret7", row)
        accounts.logout(self.db, token)
        with self.assertRaises(accounts.AuthError):
            accounts.resolve(self.db, token)
        _, new_token = accounts.login(self.db, "PLAYER.ONE", "secret7")
        self.assertEqual(accounts.resolve(self.db, new_token), "player.one")

    def test_duplicate_and_wrong_password(self):
        accounts.register(self.db, "alice", "secret7")
        with self.assertRaises(accounts.AuthError) as duplicate:
            accounts.register(self.db, "ALICE", "other77")
        self.assertEqual(duplicate.exception.code, "login_taken")
        with self.assertRaises(accounts.AuthError) as wrong:
            accounts.login(self.db, "alice", "wrong77")
        self.assertEqual(wrong.exception.code, "bad_credentials")

    def test_validation(self):
        for bad in ("", "x", "two words", "a" * 25, "логин"):
            with self.assertRaises(accounts.AuthError):
                accounts.register(self.db, bad, "secret7")
        with self.assertRaises(accounts.AuthError):
            accounts.register(self.db, "valid", "123")


class AuthWebSocketTest(unittest.TestCase):
    def test_auth_required_for_match_session(self):
        asyncio.run(self._scenario())

    async def _scenario(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = Server(Catalog.load(ROOT / "data" / "card_catalog.json"),
                            db_path=Path(tmp) / "t.db", audit_dir=tmp, seed=5)
            async with websockets.serve(server.handle, "127.0.0.1", 0) as wss:
                port = wss.sockets[0].getsockname()[1]
                try:
                    async with websockets.connect(f"ws://127.0.0.1:{port}") as ws:
                        async def call(msg):
                            await ws.send(json.dumps(msg))
                            return json.loads(await asyncio.wait_for(ws.recv(), 5))

                        denied = await call({"type": "hello", "player_id": "hero",
                                             "token": "forged-token-forged-token"})
                        self.assertEqual(denied["type"], "auth_error")
                        registered = await call({
                            "type": "register", "login": "hero", "password": "secret7"})
                        self.assertEqual(registered["type"], "auth_success")
                        welcomed = await call({
                            "type": "hello", "player_id": "hero",
                            "token": registered["token"]})
                        self.assertEqual(welcomed["type"], "welcome")
                        self.assertEqual(welcomed["player_id"], "hero")
                        logged_out = await call({
                            "type": "logout", "token": registered["token"]})
                        self.assertEqual(logged_out["type"], "logout_ok")
                        denied_again = await call({
                            "type": "hello", "player_id": "hero",
                            "token": registered["token"]})
                        self.assertEqual(denied_again["type"], "auth_error")
                finally:
                    server.close()


if __name__ == "__main__":
    unittest.main()
