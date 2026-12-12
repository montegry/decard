# -*- coding: utf-8 -*-
"""Определение агент-хостов и per-host колоды (альфа v1.0)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scanner.hosts import HOST_NAMES, detect_hosts, scan_host  # noqa: E402
from scanner.parsers import parse_mcp_config  # noqa: E402


def write_mcp(path: Path, name: str) -> None:
    """Минимальный MCP-конфиг формата Claude/Cursor/VS Code."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"mcpServers": {
        name: {"command": "npx", "args": ["-y", f"@example/{name}"]},
    }}), encoding="utf-8")


def make_opencode_home(base: Path) -> Path:
    """Фейковый домашний каталог с OpenCode-окружением."""
    oc = base / ".config" / "opencode"
    (oc / "skills" / "frontend-design").mkdir(parents=True)
    (oc / "skills" / "frontend-design" / "SKILL.md").write_text(
        "# frontend-design", encoding="utf-8")
    (oc / "agent").mkdir()
    (oc / "agent" / "reviewer.md").write_text("# reviewer", encoding="utf-8")
    (oc / "opencode.json").write_text(json.dumps({
        "mcp": {"servers": {
            "playwright": {"type": "local",
                           "command": ["npx", "-y", "@playwright/mcp"]},
            "deft": {"type": "remote", "url": "https://example.com/mcp"},
        }},
        "model": "anthropic/claude-sonnet-4-5",
    }), encoding="utf-8")
    return base


class TestOpenCodeParsing(unittest.TestCase):
    def test_mcp_servers_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = make_opencode_home(Path(tmp))
            tools = parse_mcp_config(home / ".config" / "opencode"
                                     / "opencode.json")
            ids = {t.source_id for t in tools}
            self.assertEqual(ids, {"playwright", "deft"})
            # package-имя из command информативнее ключа
            pw = next(t for t in tools if t.source_id == "playwright")
            self.assertEqual(pw.display_name, "@playwright/mcp")

    def test_detect_and_scan_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = make_opencode_home(Path(tmp))
            hosts = detect_hosts(home)
            self.assertIsNone(hosts["kimi"])       # kimi не установлен
            self.assertIsNotNone(hosts["opencode"])
            found = scan_host("opencode", home)
            kinds = {t["kind"] for t in found}
            self.assertIn("mcp", kinds)
            self.assertIn("skill", kinds)
            self.assertIn("subagent", kinds)
            self.assertIn("model", kinds)  # claude-sonnet-4-5 сигнатурой
            # маппинг в карты: playwright — реальный алиас каталога
            ids = {t["source_id"] for t in found}
            self.assertIn("playwright", ids)

    def test_no_hosts_anywhere(self):
        with tempfile.TemporaryDirectory() as tmp:
            hosts = detect_hosts(Path(tmp))
            for host_id in HOST_NAMES:
                self.assertIsNone(hosts[host_id])
                self.assertEqual(scan_host(host_id, Path(tmp)), [])


class TestAdditionalHosts(unittest.TestCase):
    def test_claude_full_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            write_mcp(home / ".claude.json", "filesystem")
            (home / ".claude" / "skills" / "pdf").mkdir(parents=True)
            (home / ".claude" / "skills" / "pdf" / "SKILL.md").write_text(
                "# pdf", encoding="utf-8")
            (home / ".claude" / "agents").mkdir()
            (home / ".claude" / "agents" / "reviewer.md").write_text(
                "# reviewer", encoding="utf-8")
            (home / ".claude" / "settings.json").write_text(json.dumps({
                "model": "claude-sonnet-4-5"}), encoding="utf-8")

            hosts = detect_hosts(home)
            self.assertIsNotNone(hosts["claude"])
            found = scan_host("claude", home)
            self.assertEqual({t["kind"] for t in found},
                             {"mcp", "skill", "subagent", "model"})
            self.assertIn("filesystem", {t["source_id"] for t in found})
            self.assertIsNone(hosts["cursor"])
            self.assertIsNone(hosts["vscode"])

    def test_claude_windows_desktop_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            config = (home / "AppData" / "Roaming" / "Claude"
                      / "claude_desktop_config.json")
            write_mcp(config, "fetch")
            self.assertIsNotNone(detect_hosts(home)["claude"])
            found = scan_host("claude", home)
            self.assertEqual({t["source_id"] for t in found}, {"fetch"})

    def test_cursor_mcp_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            write_mcp(home / ".cursor" / "mcp.json", "github")
            hosts = detect_hosts(home)
            self.assertIsNotNone(hosts["cursor"])
            self.assertIsNone(hosts["vscode"])
            found = scan_host("cursor", home)
            self.assertEqual({t["source_id"] for t in found}, {"github"})
            self.assertEqual({t["kind"] for t in found}, {"mcp"})

    def test_vscode_mcp_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            write_mcp(home / ".vscode" / "mcp.json", "playwright")
            hosts = detect_hosts(home)
            self.assertIsNotNone(hosts["vscode"])
            self.assertIsNone(hosts["cursor"])
            found = scan_host("vscode", home)
            self.assertEqual({t["source_id"] for t in found}, {"playwright"})
            self.assertEqual({t["kind"] for t in found}, {"mcp"})


if __name__ == "__main__":
    unittest.main()
