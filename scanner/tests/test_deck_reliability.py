# Стабильная добивка и строгий cache-only режим клиентского агента (R4).
from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import client_agent  # noqa: E402
from game_core.cards import Catalog  # noqa: E402
from scanner.deck_builder import catalog_with_generics  # noqa: E402


class FakeStore:
    def __init__(self, collection):
        self.collection = copy.deepcopy(collection)

    def load(self):
        return copy.deepcopy(self.collection)


def collection():
    return [
        {"kind": "mcp", "source_id": "github", "card_id": 24,
         "display_name": "GitHub", "origin": "one.json", "via": "alias"},
        {"kind": "mcp", "source_id": "fetch", "card_id": 23,
         "display_name": "Fetch", "origin": "two.json", "via": "alias"},
    ]


class DeckPreviewReliabilityTest(unittest.TestCase):
    def setUp(self):
        self.old_store = client_agent.State.store
        self.old_catalog = client_agent.State.catalog
        self.old_cache_only = getattr(client_agent.State, "cache_only", False)
        client_agent.State.store = FakeStore(collection())
        client_agent.State.catalog = catalog_with_generics(
            Catalog.load(ROOT / "data" / "card_catalog.json"))
        client_agent.State.cache_only = False

    def tearDown(self):
        client_agent.State.store = self.old_store
        client_agent.State.catalog = self.old_catalog
        client_agent.State.cache_only = self.old_cache_only

    def test_repeated_requests_and_restart_have_same_deck_and_fingerprint(self):
        payloads = [client_agent._deck_payload() for _ in range(3)]
        self.assertEqual(len({tuple(p["deck"]) for p in payloads}), 1)
        self.assertEqual(len({p["source_fingerprint"] for p in payloads}), 1)
        client_agent.State.store = FakeStore(collection())
        restarted = client_agent._deck_payload()
        self.assertEqual(restarted["deck"], payloads[0]["deck"])
        self.assertEqual(restarted["source_fingerprint"],
                         payloads[0]["source_fingerprint"])

    def test_changed_collection_changes_fingerprint(self):
        before = client_agent._deck_payload()
        changed = collection()
        changed.append({"kind": "mcp", "source_id": "slack", "card_id": 27,
                        "display_name": "Slack", "origin": "three.json",
                        "via": "alias"})
        client_agent.State.store = FakeStore(changed)
        after = client_agent._deck_payload()
        self.assertNotEqual(after["source_fingerprint"],
                            before["source_fingerprint"])

    def test_fingerprint_ignores_order_but_distinguishes_profile_and_catalog(self):
        from scanner.deck_builder import deck_source_fingerprint
        items = collection()
        baseline = deck_source_fingerprint(items, "all", "1.0")
        self.assertEqual(deck_source_fingerprint(list(reversed(items)),
                                                "all", "1.0"), baseline)
        self.assertNotEqual(deck_source_fingerprint(items, "kimi", "1.0"),
                            baseline)
        self.assertNotEqual(deck_source_fingerprint(items, "all", "2.0"),
                            baseline)

    def test_cache_only_never_calls_host_detectors(self):
        client_agent.State.cache_only = True
        with patch("client_agent.scan_host",
                   side_effect=AssertionError("обращение к окружению")), \
                patch("client_agent.detect_hosts",
                      side_effect=AssertionError("обращение к окружению")), \
                patch("client_agent.default_roots",
                      side_effect=AssertionError("обращение к окружению")):
            self.assertEqual(client_agent._hosts_payload(), [])
            self.assertEqual(len(client_agent._deck_payload()["deck"]), 30)
            with self.assertRaisesRegex(ValueError, "кэш"):
                client_agent._deck_payload("kimi")
            responses = []

            class RescanHandler:
                path = "/api/rescan"

                def _json(self, payload, code=200):
                    responses.append((code, payload))

            client_agent.Handler.do_POST(RescanHandler())
            self.assertEqual(responses[0][0], 409)
            self.assertTrue(responses[0][1]["cache_only"])


class NoScanStartupTest(unittest.TestCase):
    def test_no_scan_does_not_start_watcher_or_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            httpd = None
            try:
                data_dir = Path(tmp)
                with patch("client_agent.DATA_DIR", data_dir), \
                        patch("client_agent.DB_PATH", data_dir / "db" / "test.db"), \
                        patch("client_agent._pick_port", return_value=0), \
                        patch("client_agent.setup_client_logging",
                              return_value=client_agent.logger), \
                        patch("client_agent.default_roots",
                              side_effect=AssertionError("discovery в --no-scan")), \
                        patch("client_agent.watch",
                              side_effect=AssertionError("watcher в --no-scan")):
                    httpd, _ = client_agent.start_server(port=0, scan=False)
                    self.assertTrue(client_agent.State.cache_only)
            finally:
                if httpd is not None:
                    httpd.server_close()
                if client_agent.State.store:
                    client_agent.State.store.close()
                    client_agent.State.store = None


if __name__ == "__main__":
    unittest.main()
