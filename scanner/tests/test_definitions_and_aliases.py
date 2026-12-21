# Типизированные алиасы и вложенные декларации навыков/агентов (R3).
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scanner.normalize import Normalizer  # noqa: E402
from scanner.parsers import (ToolRef, parse_skills_dir,  # noqa: E402
                             parse_subagents_dir)


class TypedAliasesTest(unittest.TestCase):
    def test_same_name_does_not_cross_card_types(self):
        normalizer = Normalizer()
        skill = normalizer.map_tool(ToolRef("skill", "github", "github", "test"))
        mcp = normalizer.map_tool(ToolRef("mcp", "github", "github", "test"))
        self.assertEqual((skill["card_id"], skill["via"]), (9001, "generic"))
        self.assertEqual((mcp["card_id"], mcp["via"]), (24, "alias"))

    def test_context7_uses_its_catalog_card_not_salesforce(self):
        mapped = Normalizer().map_tool(
            ToolRef("mcp", "context7", "context7", "test"))
        self.assertEqual((mapped["card_id"], mapped["via"]),
                         (1031, "alias"))


class NestedDefinitionsTest(unittest.TestCase):
    def test_nested_skills_use_metadata_and_skip_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nested = root / "group" / "nested"
            nested.mkdir(parents=True)
            (nested / "SKILL.md").write_text(
                "---\nname: custom-nested\n---\n# Skill", encoding="utf-8")
            simple = root / "simple"
            simple.mkdir()
            (simple / "SKILL.md").write_text("# Simple", encoding="utf-8")
            ignored = root / "node_modules" / "ignored"
            ignored.mkdir(parents=True)
            (ignored / "SKILL.md").write_text("# Ignored", encoding="utf-8")
            tools = parse_skills_dir(root)
            self.assertEqual({t.source_id for t in tools},
                             {"custom-nested", "simple"})

    def test_nested_agents_read_frontmatter_and_structured_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "team").mkdir(parents=True)
            (root / "team" / "reviewer.agent.md").write_text(
                "---\nname: security-auditor\n---\n# Reviewer", encoding="utf-8")
            (root / "team" / "custom.md").write_text("# Custom", encoding="utf-8")
            (root / "README.md").write_text("name: should-not-appear", encoding="utf-8")
            (root / "release.toml").write_text(
                'name = "release-manager"\n', encoding="utf-8")
            tools = parse_subagents_dir(root)
            self.assertEqual({t.source_id for t in tools},
                             {"security-auditor", "custom", "release-manager"})
            mapped = Normalizer().map_all(tools)
            by_id = {m["source_id"]: m["card_id"] for m in mapped}
            self.assertEqual(by_id["security-auditor"], 58)
            self.assertEqual(by_id["release-manager"], 3007)


if __name__ == "__main__":
    unittest.main()
