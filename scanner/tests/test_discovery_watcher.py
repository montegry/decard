# Общий discovery и устойчивость фонового наблюдателя (R3).
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scanner.hosts import scan_host  # noqa: E402
from scanner.parsers import scan_environment  # noqa: E402
from scanner.sync import (CollectionStore, _mtimes, default_roots,  # noqa: E402
                          sync_once, watch)


def write_mcp(path: Path, name="github"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"mcpServers": {name: {}}}), encoding="utf-8")


class CommonDiscoveryTest(unittest.TestCase):
    def test_default_roots_include_opencode_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            config = home / ".config" / "opencode" / "opencode.json"
            write_mcp(config, "playwright")
            roots = default_roots(home)
            self.assertIn(config, roots["mcp"])
            tools = scan_environment(roots)
            self.assertIn("playwright", {t.source_id for t in tools})

    def test_scan_host_reuses_already_discovered_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            write_mcp(config, "playwright")
            roots = {"mcp": [config], "skill": [], "model": [], "subagent": []}

            def unexpected(_home=None):
                raise AssertionError("повторный discovery")

            with patch.dict("scanner.hosts._DETECTORS", {"opencode": unexpected}):
                found = scan_host("opencode", roots=roots)
            self.assertEqual({m["source_id"] for m in found}, {"playwright"})

    def test_mtime_file_disappearance_is_isolated(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            write_mcp(config)
            with patch.object(Path, "is_file", return_value=True), \
                    patch.object(Path, "stat", side_effect=FileNotFoundError):
                self.assertEqual(_mtimes({"mcp": [config]}), {})


class WatcherRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config = self.root / "config.json"
        write_mcp(self.config)
        self.roots = {"mcp": [self.config], "skill": [],
                      "model": [], "subagent": []}
        self.store = CollectionStore(self.root / "collection.db")
        sync_once(self.roots, self.store)
        self.stop = threading.Event()
        self.thread = None

    def tearDown(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=2)
        self.store.close()
        self.tmp.cleanup()

    def change(self, name):
        time.sleep(0.02)
        write_mcp(self.config, name)

    def test_sync_failure_retries_same_change(self):
        first_error = threading.Event()
        succeeded = threading.Event()
        real_sync = sync_once
        attempts = []

        def flaky(*args, **kwargs):
            attempts.append(1)
            if len(attempts) == 1:
                first_error.set()
                raise sqlite3.OperationalError("injected")
            result = real_sync(*args, **kwargs)
            succeeded.set()
            return result

        with patch("scanner.sync.sync_once", new=flaky):
            self.thread = watch(self.roots, self.store, interval=0.05,
                                stop=self.stop)
            self.change("fetch")
            self.assertTrue(first_error.wait(2))
            self.assertTrue(succeeded.wait(2), "изменение не повторено после сбоя")
        self.assertTrue(self.thread.is_alive())
        self.assertEqual(self.store.load()[0]["source_id"], "fetch")

    def test_callback_failure_does_not_stop_later_updates(self):
        calls = []
        first = threading.Event()
        second = threading.Event()

        def callback(_mapped):
            calls.append(1)
            if len(calls) == 1:
                first.set()
                raise RuntimeError("injected callback failure")
            second.set()

        self.thread = watch(self.roots, self.store, interval=0.05,
                            on_update=callback, stop=self.stop)
        self.change("fetch")
        self.assertTrue(first.wait(2))
        self.change("slack")
        self.assertTrue(second.wait(2), "watcher остановился после callback")
        self.assertTrue(self.thread.is_alive())


if __name__ == "__main__":
    unittest.main()
