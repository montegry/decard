# -*- coding: utf-8 -*-
"""Тесты критериев W3.5: парсеры, нормализатор, синхронизатор."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scanner.parsers import (ToolRef, parse_mcp_config, parse_models_file,
                             parse_skills_dir, parse_subagents_dir,
                             scan_environment)
from scanner.normalize import Normalizer, normalize_id
from scanner.sync import CollectionStore, sync_once, watch

FIX = Path(__file__).resolve().parent / "fixtures" / "env_reference"


def fixture_roots(base: Path = FIX) -> dict[str, list[Path]]:
    return {
        "mcp": [base / "claude_desktop_config.json", base / ".cursor" / "mcp.json"],
        "skill": [base / "skills"],
        "model": [base / "host_settings.json"],
        "subagent": [base / ".claude" / "agents"],
    }


# ---------------------------------------------------------------- T3.5.1
class TestParsers(unittest.TestCase):
    """Критерий T3.5.1: строго локальный разбор, битые входы не роняют."""

    def test_mcp_configs(self):
        tools = []
        for p in fixture_roots()["mcp"]:
            tools += parse_mcp_config(p)
        ids = {t.source_id for t in tools}
        self.assertEqual(len(tools), 11)
        self.assertEqual(ids, {
            "github", "filesystem", "fetch", "postgres", "brave-search",
            "puppeteer", "memory", "acme-internal-tools",
            "notion", "linear", "vendor-billing-mcp"})
        self.assertTrue(all(t.kind == "mcp" for t in tools))

    def test_skills_dir(self):
        tools = parse_skills_dir(FIX / "skills")
        self.assertEqual({t.source_id for t in tools},
                         {"custom-skill", "prompt-engineering", "rag"})
        self.assertTrue(all(t.kind == "skill" for t in tools))

    def test_models_file(self):
        tools = parse_models_file(FIX / "host_settings.json")
        self.assertEqual({t.source_id for t in tools}, {
            "gpt-4o", "o3", "claude-sonnet-4-20250514",
            "llama-3.3-70b", "gpt-4.1-mini", "qwen2.5-72b-instruct"})

    def test_subagents_dir(self):
        tools = parse_subagents_dir(FIX / ".claude" / "agents")
        self.assertEqual({t.source_id for t in tools},
                         {"custom-agent", "reviewer"})

    def test_scan_environment_total(self):
        tools = scan_environment(fixture_roots())
        self.assertEqual(len(tools), 22)  # 11 mcp + 3 skill + 6 model + 2 subagent

    def test_broken_and_missing_inputs(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            self.assertEqual(parse_mcp_config(bad), [])
            self.assertEqual(parse_models_file(bad), [])
            missing = Path(td) / "nope"
            self.assertEqual(parse_mcp_config(missing), [])
            self.assertEqual(parse_skills_dir(missing), [])
            self.assertEqual(parse_models_file(missing), [])
            self.assertEqual(parse_subagents_dir(missing), [])


# ---------------------------------------------------------------- T3.5.2
class TestNormalizer(unittest.TestCase):
    """Критерий T3.5.2: 100% инструментов эталонного окружения → карта."""

    EXPECTED = {  # source_id → (card_id, via)
        "github": (24, "alias"), "filesystem": (21, "alias"),
        "fetch": (23, "alias"), "postgres": (25, "alias"),
        "brave-search": (22, "alias"), "puppeteer": (28, "alias"),
        "memory": (30, "alias"), "notion": (35, "alias"),
        "linear": (36, "alias"),
        "acme-internal-tools": (9000, "generic"),
        "vendor-billing-mcp": (9000, "generic"),
        "prompt-engineering": (61, "alias"), "rag": (62, "alias"),
        "custom-skill": (9001, "generic"),
        "reviewer": (44, "alias"), "custom-agent": (9003, "generic"),
        "gpt-4o": (1, "alias"), "o3": (3, "alias"),
        "claude-sonnet-4-20250514": (4, "alias"),
        "llama-3.3-70b": (7, "alias"),
        "gpt-4.1-mini": (94, "alias"),
        "qwen2.5-72b-instruct": (13, "alias"),
    }

    def test_normalize_id_cases(self):
        self.assertEqual(normalize_id("notion-mcp-server"), "notion")
        self.assertEqual(normalize_id("@modelcontextprotocol/server-github"),
                         "github")
        self.assertEqual(normalize_id("mcp-server-fetch"), "fetch")
        self.assertEqual(normalize_id("vendor-billing-mcp"), "vendor-billing")
        self.assertEqual(normalize_id("Brave_Search"), "brave-search")

    def test_reference_env_full_mapping(self):
        n = Normalizer()
        mapped = n.map_all(scan_environment(fixture_roots()))
        self.assertEqual(len(mapped), 22)
        for m in mapped:  # критерий: промахов нет, карта есть у каждого
            self.assertIsNotNone(m["card_id"], m)
            self.assertIsInstance(m["card_id"], int)
        got = {m["source_id"]: (m["card_id"], m["via"]) for m in mapped}
        self.assertEqual(got, self.EXPECTED)

    def test_generic_cards_exist(self):
        n = Normalizer()
        for kind, cid in n.generic_by_kind.items():
            self.assertIn(cid, n.generic_cards, kind)


# ---------------------------------------------------------------- T3.5.3
class TestSync(unittest.TestCase):
    """Критерий T3.5.3: конфиг изменился → коллекция ≤5 сек; перезапуск."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        # копия фикстур, чтобы watcher-тест мог их менять
        self.env = self.tmp / "env"
        shutil.copytree(FIX, self.env)
        self.db = self.tmp / "test_collection.db"
        self.store = CollectionStore(self.db)

    def tearDown(self):
        self.store.close()
        self._td.cleanup()

    def test_sync_once_and_restart_persistence(self):
        mapped = sync_once(fixture_roots(self.env), self.store)
        self.assertEqual(len(mapped), 22)
        self.assertTrue(all(m["card_id"] is not None for m in mapped))
        # перезапуск: новый store на том же файле читает кэш без сканирования
        self.store.close()
        self.store = CollectionStore(self.db)
        loaded = self.store.load()
        self.assertEqual(len(loaded), 22)
        by_id = {m["source_id"]: m["card_id"] for m in loaded}
        self.assertEqual(by_id["github"], 24)
        self.assertEqual(by_id["qwen2.5-72b-instruct"], 13)

    def test_first_seen_preserved(self):
        sync_once(fixture_roots(self.env), self.store)
        first = {r[0]: r[1] for r in self.store._conn.execute(
            "SELECT source_id, first_seen FROM collection")}
        time.sleep(0.02)
        sync_once(fixture_roots(self.env), self.store)
        second = {r[0]: r[1] for r in self.store._conn.execute(
            "SELECT source_id, first_seen FROM collection")}
        self.assertEqual(first, second)  # first_seen не сбрасывается

    def test_watcher_updates_within_5s(self):
        roots = fixture_roots(self.env)
        sync_once(roots, self.store)
        updated = threading.Event()
        holder: dict[str, list[dict]] = {}

        def on_update(mapped):
            holder["mapped"] = mapped
            updated.set()

        stop = threading.Event()
        t = watch(roots, self.store, interval=0.2,
                  on_update=on_update, stop=stop)
        try:
            time.sleep(0.1)
            cfg_path = self.env / "claude_desktop_config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["mcpServers"]["slack"] = {
                "command": "npx",
                "args": ["-y", "@modelcontextprotocol/server-slack"]}
            cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
            # критерий: обновление коллекции ≤5 сек после изменения конфига
            self.assertTrue(updated.wait(5.0), "watcher не среагировал за 5 сек")
            by_id = {m["source_id"]: m["card_id"] for m in holder["mapped"]}
            self.assertEqual(by_id.get("slack"), 27)
            self.assertEqual(len(holder["mapped"]), 23)
        finally:
            stop.set()
            t.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
