# -*- coding: utf-8 -*-
"""Snapshot v2: RNG, миграции, dedup Intent и аварийное восстановление."""
from __future__ import annotations

import asyncio
import copy
import json
import random
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import websockets

from game_core.cards import Catalog
from server import bot as bot_module
from server.app import Server
from server.match import HASH_VERSION, LEGACY_HASH_VERSION, Match, Reject
from server.replay import verify_replay
from server.tests.test_reliability import legal_actions
from server.tests.test_ws_integration import WSClient
from simulator.run_calibration import build_decks

ROOT = Path(__file__).resolve().parents[2]
CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


def decks(catalog: Catalog, seed: int = 7) -> tuple[list[int], list[int]]:
    rng = random.Random(seed)
    return build_decks(rng, catalog.ids, mode="sample", deck_size=30, copies=2)


def make_match(catalog: Catalog = CATALOG, match_id: str = "snapshot", **kwargs) -> Match:
    deck0, deck1 = decks(catalog, kwargs.pop("deck_seed", 7))
    return Match(catalog, deck0, deck1, seed=99, match_id=match_id, **kwargs)


def as_v1(match: Match) -> dict:
    """Синтетический fixture прежнего snapshot_version=1.0.0."""
    snap = match.snapshot()
    for key in ("replay_version", "hash_version", "rng", "event_log",
                "intent_receipts", "snapshot_hash"):
        snap.pop(key, None)
    snap["snapshot_version"] = LEGACY_HASH_VERSION
    return snap


class SnapshotRoundTripTest(unittest.TestCase):
    def test_roundtrip_including_hash_rng_and_effect_stack(self):
        match = make_match()
        match.apply_intent(0, {"kind": "end_play_phase"}, match.seq,
                           intent_id="roundtrip-1")
        match.engine.state.effect_stack = [
            {"kind": "pending", "payload": {"values": [1, 2, 3]}},
        ]
        snap = match.snapshot(include_hash=True)
        restored = Match.restore(CATALOG, snap)

        self.assertEqual(restored.snapshot(include_hash=True), snap)
        self.assertEqual(restored.engine.state.effect_stack,
                         match.engine.state.effect_stack)
        self.assertEqual(restored.engine.rng_snapshot(), match.engine.rng_snapshot())
        expected = [match.engine._rng.random() for _ in range(5)]
        actual = [restored.engine._rng.random() for _ in range(5)]
        self.assertEqual(actual, expected)

    def test_corrupt_and_newer_states_are_rejected(self):
        match = make_match()
        corrupt = match.snapshot()
        corrupt["state"]["players"][0]["hero_hp"] = "25"
        with self.assertRaises(ValueError):
            Match.restore(CATALOG, corrupt)

        unknown_card = match.snapshot()
        unknown_card["state"]["players"][0]["deck"][0] = 999_999
        with self.assertRaises(ValueError):
            Match.restore(CATALOG, unknown_card)

        newer_snapshot = match.snapshot()
        newer_snapshot["snapshot_version"] = "999.0.0"
        with self.assertRaises(ValueError):
            Match.restore(CATALOG, newer_snapshot)

        newer_state = match.snapshot()
        newer_state["state"]["schema_version"] = "999.0.0"
        with self.assertRaises(ValueError):
            Match.restore(CATALOG, newer_state)

        broken_integrity = match.snapshot(include_hash=True)
        broken_integrity["state"]["players"][0]["hero_hp"] = 24
        with self.assertRaises(ValueError):
            Match.restore(CATALOG, broken_integrity)

    def test_legacy_and_v1_migrate_without_inventing_rng(self):
        match = make_match()
        v1 = as_v1(match)
        restored_v1 = Match.restore(CATALOG, v1)
        self.assertEqual(restored_v1.engine.state.to_dict(), match.engine.state.to_dict())
        self.assertEqual(restored_v1.engine.config, match.engine.config)
        self.assertIsNone(restored_v1.engine._rng)
        self.assertTrue(restored_v1.engine.rng_snapshot()["legacy_unavailable"])

        legacy = copy.deepcopy(v1)
        for key in ("snapshot_version", "engine_config",
                    "catalog_version", "catalog_sha256"):
            legacy.pop(key)
        restored_legacy = Match.restore(CATALOG, legacy)
        self.assertEqual(restored_legacy.engine.state.to_dict(), match.engine.state.to_dict())
        self.assertEqual(restored_legacy.engine.config, match.engine.config)
        self.assertIsNone(restored_legacy.engine._rng)
        self.assertEqual(restored_legacy.hash_version, LEGACY_HASH_VERSION)


class IntentDeduplicationTest(unittest.TestCase):
    def test_duplicate_and_conflicting_reuse_are_atomic(self):
        match = make_match()
        action = {"kind": "end_play_phase"}
        expected_seq = match.seq
        first = match.apply_intent(0, action, expected_seq, intent_id="intent-1")
        after_first = match.snapshot()

        duplicate = match.apply_intent(0, action, expected_seq, intent_id="intent-1")
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(duplicate["seq"], first["seq"])
        self.assertEqual(match.snapshot(), after_first)

        with self.assertRaises(Reject) as conflict:
            match.apply_intent(0, {"kind": "end_turn"}, expected_seq,
                               intent_id="intent-1")
        self.assertEqual(conflict.exception.code, "intent_conflict")
        self.assertEqual(match.snapshot(), after_first)

        restored = Match.restore(CATALOG, after_first)
        duplicate_after_restore = restored.apply_intent(
            0, action, expected_seq, intent_id="intent-1")
        self.assertTrue(duplicate_after_restore["duplicate"])
        self.assertEqual(restored.snapshot(), after_first)

    def test_duplicate_is_accepted_after_game_over_without_new_event(self):
        match = make_match()
        state = match.engine.state
        state.phase = "attack"
        state.players[1].hero_hp = 1
        from game_core.state import Minion
        state.players[0].board.append(Minion(
            instance_id=900, card_id=21, attack=6, health=5,
            summoning_sick=False))
        action = {"kind": "attack", "attacker_id": 900, "target": {"type": "hero"}}
        seq = match.seq
        match.apply_intent(0, action, seq, intent_id="lethal-1")
        self.assertTrue(match.over)
        after = match.snapshot()

        duplicate = match.apply_intent(0, action, seq, intent_id="lethal-1")
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(match.snapshot(), after)


class RestoreEveryIntentTest(unittest.TestCase):
    def test_restored_branch_matches_uninterrupted_match(self):
        uninterrupted = make_match(match_id="twin")
        restored = Match.restore(CATALOG, uninterrupted.snapshot(include_hash=True))
        chooser = random.Random(12026)
        required = ["play_card", "end_play_phase", "attack", "end_turn"]
        kinds: Counter = Counter()
        actions_count = 0

        while not uninterrupted.over and actions_count < 500:
            self.assertEqual(restored.snapshot(include_hash=True),
                             uninterrupted.snapshot(include_hash=True))
            actions = legal_actions(uninterrupted)
            selected = None
            for kind in required:
                if kinds[kind] == 0:
                    selected = next((a for a in actions if a["kind"] == kind), None)
                    if selected is not None:
                        break
            action = selected or chooser.choice(actions)
            seat = uninterrupted.engine.state.active_player
            seq = uninterrupted.seq
            intent_id = f"twin-{actions_count}"
            expected = uninterrupted.apply_intent(
                seat, copy.deepcopy(action), seq, intent_id=intent_id)
            actual = restored.apply_intent(
                seat, copy.deepcopy(action), seq, intent_id=intent_id)

            self.assertEqual(actual, expected)
            self.assertEqual(restored.snapshot(include_hash=True),
                             uninterrupted.snapshot(include_hash=True))
            self.assertEqual(restored.state_hash(), uninterrupted.state_hash())
            self.assertEqual(restored.event_log, uninterrupted.event_log)
            self.assertEqual(restored.view(0), uninterrupted.view(0))
            self.assertEqual(restored.view(1), uninterrupted.view(1))
            kinds[action["kind"]] += 1
            actions_count += 1
            # Следующий разрыв происходит уже после этого принятого Intent.
            restored = Match.restore(CATALOG, restored.snapshot(include_hash=True))

        self.assertTrue(uninterrupted.over)
        self.assertTrue(restored.over)
        self.assertEqual(restored.winner, uninterrupted.winner)
        self.assertEqual(set(required), set(kinds), "покрыты не все типы Intent")
        print(f"SNAPSHOT_RESTORE actions={actions_count} "
              f"kinds={dict(sorted(kinds.items()))} "
              f"final_hash={uninterrupted.state_hash()}")


class ReplayV1CompatibilityTest(unittest.TestCase):
    def test_explicit_v1_fixture_still_verifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            match = make_match(match_id="v1-replay", audit_dir=tmp,
                               replay_version="1.0.0", hash_version=HASH_VERSION.replace("2", "1"))
            match.apply_intent(0, {"kind": "end_play_phase"}, match.seq)
            match.apply_intent(0, {"kind": "end_turn"}, match.seq)
            path = Path(tmp) / "match_v1-replay.ndjson"
            records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            for record in records:
                record.pop("hash_version", None)  # точный вид раннего NDJSON v1
            path.write_text("\n".join(json.dumps(r) for r in records) + "\n",
                            encoding="utf-8")
            result = verify_replay(path, CATALOG)
            self.assertEqual(result["accepted_intents"], 2)
            self.assertEqual(result["state_hash"], match.state_hash())


class FakeWebSocket:
    def __init__(self):
        self.sent = []

    async def send(self, raw):
        self.sent.append(json.loads(raw))


class ServerPersistenceTest(unittest.TestCase):
    def test_corrupt_primary_falls_back_to_backup_and_backup_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            matches = root / "matches"
            db = root / "test.db"
            server = Server(CATALOG, db_path=db, matches_dir=matches,
                            seed=7, require_auth=False)
            match = make_match(server.deck_catalog, match_id="1",
                               player_ids=("secret-player", "other-player"))
            server.matches["1"] = match
            server._persist(match)
            first = match.snapshot(include_hash=True)
            match.apply_intent(0, {"kind": "end_play_phase"}, match.seq,
                               intent_id="persist-1")
            server._persist(match)
            primary, backup, _ = server._snapshot_paths("1")
            self.assertEqual(json.loads(backup.read_text(encoding="utf-8")), first)
            server.close()

            primary.write_text("{broken json", encoding="utf-8")
            with self.assertLogs("decard.server", level="ERROR") as captured:
                restored_server = Server(CATALOG, db_path=db, matches_dir=matches,
                                         seed=7, require_auth=False)
            self.assertIn("1", restored_server.matches)
            self.assertEqual(restored_server.matches["1"].snapshot(include_hash=True), first)
            log_text = "\n".join(captured.output)
            self.assertIn("match_1.json", log_text)
            self.assertIn("JSONDecodeError", log_text)
            self.assertNotIn("secret-player", log_text)
            self.assertNotIn("end_play_phase", log_text)
            self.assertNotIn("rng", log_text.lower())
            restored_server.close()

            primary.unlink()
            backup_only_server = Server(CATALOG, db_path=db, matches_dir=matches,
                                        seed=7, require_auth=False)
            self.assertEqual(
                backup_only_server.matches["1"].snapshot(include_hash=True), first)
            backup_only_server.close()

    def test_client_snapshot_is_bad_type_and_cannot_change_authority(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                server = Server(CATALOG, db_path=Path(tmp) / "test.db",
                                seed=7, require_auth=False)
                try:
                    match = make_match(server.deck_catalog, match_id="1",
                                       player_ids=("alice", "bob"))
                    server.matches["1"] = match
                    ws = FakeWebSocket()
                    server.sessions[ws] = {"player_id": "alice", "seat": 0,
                                           "match": match}
                    before = match.snapshot()
                    forged = copy.deepcopy(before)
                    forged["state"]["players"][1]["hero_hp"] = 0
                    await server._dispatch(ws, {"type": "snapshot", "snapshot": forged})
                    self.assertEqual(ws.sent[-1]["type"], "error")
                    self.assertEqual(ws.sent[-1]["code"], "bad_type")
                    self.assertEqual(match.snapshot(), before)
                finally:
                    server.close()

        asyncio.run(scenario())

    def test_websocket_duplicate_after_restart_and_rejoin(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                matches = root / "matches"
                db = root / "test.db"
                first_server = Server(CATALOG, db_path=db, matches_dir=matches,
                                      seed=7, require_auth=False)
                match = make_match(first_server.deck_catalog, match_id="1",
                                   player_ids=("alice", "bob"))
                first_server.matches["1"] = match
                first_server._persist(match)
                async with websockets.serve(first_server.handle, "127.0.0.1", 0) as wss:
                    port = wss.sockets[0].getsockname()[1]
                    client = WSClient()
                    try:
                        await client.connect(f"ws://127.0.0.1:{port}", "alice")
                        await client.ws.send(json.dumps({
                            "type": "rejoin", "match_id": "1", "last_seq": 0}))
                        state = await client.next("state")
                        original_seq = state["seq"]
                        await client.ws.send(json.dumps({
                            "type": "intent", "match_id": "1",
                            "seq_expected": original_seq, "intent_id": "ws-1",
                            "action": {"kind": "end_play_phase"}}))
                        accepted = await client.next("state")
                        self.assertNotIn("duplicate", accepted)
                        after_first = match.snapshot()
                    finally:
                        await client.close()
                first_server.close()

                second_server = Server(CATALOG, db_path=db, matches_dir=matches,
                                       seed=7, require_auth=False)
                restored = second_server.matches["1"]
                self.assertEqual(restored.snapshot(), after_first)
                async with websockets.serve(second_server.handle, "127.0.0.1", 0) as wss:
                    port = wss.sockets[0].getsockname()[1]
                    client = WSClient()
                    try:
                        await client.connect(f"ws://127.0.0.1:{port}", "alice")
                        await client.ws.send(json.dumps({
                            "type": "rejoin", "match_id": "1", "last_seq": 0}))
                        await client.next("state")
                        await client.ws.send(json.dumps({
                            "type": "intent", "match_id": "1",
                            "seq_expected": original_seq, "intent_id": "ws-1",
                            "action": {"kind": "end_play_phase"}}))
                        duplicate = await client.next("state")
                        self.assertTrue(duplicate["duplicate"])
                        self.assertEqual(restored.snapshot(), after_first)
                    finally:
                        await client.close()
                second_server.close()

        asyncio.run(scenario())

    def test_restart_on_bot_turn_runs_exactly_one_bot_loop(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                matches = root / "matches"
                db = root / "test.db"
                first_server = Server(CATALOG, db_path=db, matches_dir=matches,
                                      seed=7, require_auth=False)
                match = make_match(first_server.deck_catalog, match_id="1",
                                   player_ids=("hero", "bot"))
                match.apply_intent(0, {"kind": "end_play_phase"}, match.seq)
                match.apply_intent(0, {"kind": "end_turn"}, match.seq)
                self.assertTrue(first_server._is_bot_turn(match))
                first_server.matches["1"] = match
                first_server._persist(match)
                first_server.close()

                server = Server(CATALOG, db_path=db, matches_dir=matches,
                                seed=7, require_auth=False)
                restored = server.matches["1"]
                ws1, ws2 = FakeWebSocket(), FakeWebSocket()
                for ws in (ws1, ws2):
                    server.sessions[ws] = {"player_id": "hero", "seat": None,
                                           "match": None}
                started = asyncio.Event()
                release = asyncio.Event()
                real_sleep = asyncio.sleep
                real_take_turn = bot_module.bot_take_turn
                calls = []

                async def pause(_seconds):
                    started.set()
                    await release.wait()

                def take_turn(current, seat):
                    calls.append(seat)
                    return real_take_turn(current, seat)

                try:
                    with patch("server.app.asyncio.sleep", new=pause), \
                            patch("server.app.bot.bot_take_turn", new=take_turn):
                        first_rejoin = asyncio.create_task(server._on_rejoin(
                            ws1, {"match_id": "1", "last_seq": 0}))
                        await asyncio.wait_for(started.wait(), 2)
                        second_rejoin = asyncio.create_task(server._on_rejoin(
                            ws2, {"match_id": "1", "last_seq": 0}))
                        await real_sleep(0)
                        await real_sleep(0)
                        self.assertEqual(calls, [])
                        release.set()
                        await asyncio.wait_for(
                            asyncio.gather(first_rejoin, second_rejoin), 2)
                    self.assertEqual(calls, [1])
                    self.assertEqual(restored.engine.state.active_player, 0)
                    self.assertEqual(server._bot_running, set())
                finally:
                    release.set()
                    server.close()

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
