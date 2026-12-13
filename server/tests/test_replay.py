# -*- coding: utf-8 -*-
"""Контракт NDJSON-replay и версионированных снапшотов (W1-R1)."""
from __future__ import annotations

import copy
import json
import random
import tempfile
import unittest
from pathlib import Path

from game_core.cards import Catalog
from server import bot
from server.match import Match, Reject
from server.replay import ReplayDivergence, ReplayError, verify_replay
from simulator.run_calibration import build_decks

ROOT = Path(__file__).resolve().parents[2]
CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")


def decks(seed=7):
    rng = random.Random(seed)
    return build_decks(rng, CATALOG.ids, mode="sample", deck_size=30, copies=2)


def play_full_match(audit_dir, match_id="replay"):
    d0, d1 = decks()
    match = Match(CATALOG, d0, d1, seed=99, match_id=match_id,
                  audit_dir=audit_dir)
    # Отклонённый Intent тоже обязан воспроизводиться без изменения состояния.
    before = match.snapshot()
    try:
        match.apply_intent(0, {"kind": "end_turn"}, match.seq - 1)
    except Reject as e:
        if e.code != "stale_seq":
            raise AssertionError(f"неожиданный код отказа: {e.code}") from e
    else:
        raise AssertionError("stale Intent не был отклонён")
    assert match.snapshot() == before
    guard = 0
    while not match.over and guard < 100:
        bot.bot_take_turn(match, match.engine.state.active_player)
        guard += 1
    if not match.over:
        raise AssertionError("тестовый матч не завершился")
    return match


class ReplayTest(unittest.TestCase):
    def test_full_match_replays_exactly_including_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            match = play_full_match(tmp)
            path = Path(tmp) / "match_replay.ndjson"
            result = verify_replay(path, CATALOG)
            records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            expected_rejected = sum(r.get("type") == "rejected" for r in records)
            self.assertGreater(result["accepted_intents"], 10)
            self.assertGreaterEqual(expected_rejected, 1)
            self.assertEqual(result["rejected_intents"], expected_rejected)
            self.assertTrue(result["over"])
            self.assertEqual(result["state_hash"], match.state_hash())

    def test_modified_state_hash_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            play_full_match(tmp)
            source = Path(tmp) / "match_replay.ndjson"
            records = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()]
            intent = next(r for r in records if r.get("type") == "intent")
            intent["state_hash"] = "0" * 64
            broken = Path(tmp) / "broken.ndjson"
            broken.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
            with self.assertRaisesRegex(ReplayDivergence, r"запись \d+: state_hash"):
                verify_replay(broken, CATALOG)

    def test_other_catalog_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            play_full_match(tmp)
            other = Catalog([CATALOG[cid] for cid in CATALOG.ids], version="other")
            with self.assertRaises(ReplayError):
                verify_replay(Path(tmp) / "match_replay.ndjson", other)

    def test_snapshot_restores_full_engine_config(self):
        d0, d1 = decks(11)
        config = {
            "start_hand": 2,
            "mana_mode": "global",
            "play_limit": 2,
            "retaliation": False,
            "board_limit": 5,
            "hand_limit": 8,
            "compensation": "coin_card",
        }
        match = Match(CATALOG, d0, d1, seed=5, match_id="config",
                      engine_config=config)
        restored = Match.restore(CATALOG, match.snapshot())
        self.assertEqual(restored.engine.config, config)
        self.assertEqual(restored.state_hash(), match.state_hash())

    def test_snapshot_version_and_catalog_are_validated(self):
        d0, d1 = decks(12)
        match = Match(CATALOG, d0, d1, seed=5, match_id="validated")
        bad_version = copy.deepcopy(match.snapshot())
        bad_version["snapshot_version"] = "999.0.0"
        with self.assertRaises(ValueError):
            Match.restore(CATALOG, bad_version)
        bad_catalog = copy.deepcopy(match.snapshot())
        bad_catalog["catalog_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            Match.restore(CATALOG, bad_catalog)

    def test_legacy_snapshot_remains_readable(self):
        d0, d1 = decks(13)
        match = Match(CATALOG, d0, d1, seed=5, match_id="legacy")
        legacy = match.snapshot()
        for key in ("snapshot_version", "engine_config",
                    "catalog_version", "catalog_sha256"):
            legacy.pop(key)
        restored = Match.restore(CATALOG, legacy)
        self.assertEqual(restored.engine.state.to_dict(), match.engine.state.to_dict())
        self.assertEqual(restored.engine.config, match.engine.config)


if __name__ == "__main__":
    unittest.main()
