# Форматы конфигов, строгие поля моделей и диагностика пропусков (R3).
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scanner.parsers import (parse_mcp_config, parse_models_file,  # noqa: E402
                             scan_environment)


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class McpFormatsTest(unittest.TestCase):
    def test_supported_server_containers_and_disabled_entries(self):
        variants = [
            {"mcpServers": {"github": {}, "off": {"disabled": True}}},
            {"servers": {"github": {}, "off": {"enabled": False}}},
            {"mcp": {"github": {}, "off": {"disabled": True}}},
            {"mcp": {"servers": {"github": {}, "off": {"enabled": False}}}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for index, doc in enumerate(variants):
                path = Path(tmp) / f"{index}.json"
                path.write_text(json.dumps(doc), encoding="utf-8")
                self.assertEqual([t.source_id for t in parse_mcp_config(path)],
                                 ["github"])

    def test_jsonc_toml_and_yaml(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jsonc = write(root / "config.jsonc", '''{
              // комментарий
              "mcpServers": {"github": {},},
            }''')
            toml = write(root / "config.toml", '[mcpServers.github]\ncommand = "github"\n')
            yaml = write(root / "config.yaml", 'mcpServers:\n  github: {}\n')
            for path in (jsonc, toml, yaml):
                self.assertEqual([t.source_id for t in parse_mcp_config(path)],
                                 ["github"], path.suffix)


class ParserDiagnosticsTest(unittest.TestCase):
    def test_bad_files_do_not_hide_valid_file_and_report_reasons(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            array = write(root / "array.json", "[]")
            invalid = root / "invalid.json"
            invalid.write_bytes(b"\xff")
            valid = write(root / "valid.json", '{"mcpServers": {"github": {}}}')
            issues = []
            tools = scan_environment(
                {"mcp": [array, invalid, valid], "skill": [],
                 "model": [], "subagent": []}, issues=issues)
            self.assertEqual([t.source_id for t in tools], ["github"])
            self.assertEqual({i["code"] for i in issues},
                             {"invalid_root", "invalid_encoding"})
            self.assertEqual({Path(i["path"]).name for i in issues},
                             {"array.json", "invalid.json"})

    def test_yaml_works_without_site_packages(self):
        """Релиз не должен зависеть от глобально установленного PyYAML."""
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            config = write(Path(tmp) / "config.yaml",
                           "mcpServers:\n  github: {}\n")
            code = (
                f"import sys; sys.path.insert(0, {str(ROOT)!r}); "
                "from scanner.parsers import parse_mcp_config; "
                f"issues=[]; found=parse_mcp_config({str(config)!r}, issues); "
                "assert [t.source_id for t in found] == ['github'], issues; "
                "assert not issues, issues; print('offline yaml: ok')"
            )
            result = subprocess.run(
                [sys.executable, "-I", "-S", "-c", code],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0,
                             result.stdout + result.stderr)
            self.assertIn("offline yaml: ok", result.stdout)


class ExplicitModelsTest(unittest.TestCase):
    def test_note_is_not_a_model_but_explicit_fields_are(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            note = write(root / "note.json",
                         '{"note": "previously used gpt-4o"}')
            self.assertEqual(parse_models_file(note), [])
            config = write(root / "models.json", json.dumps({
                "model": "openai/gpt-4o",
                "models": ["o3", "local-custom-model"],
                "nested": {"default_model": "claude-sonnet-4-5"},
            }))
            self.assertEqual({t.source_id for t in parse_models_file(config)},
                             {"gpt-4o", "o3", "local-custom-model",
                              "claude-sonnet-4-5"})

    def test_model_capabilities_are_not_model_names(self):
        """Значения возможностей внутри models не являются отдельными моделями."""
        with tempfile.TemporaryDirectory() as tmp:
            config = write(Path(tmp) / "models.json", json.dumps({
                "models": {
                    "k3-agent": {
                        "capabilities": [
                            "thinking", "image_in", "video_in",
                            "dynamically_loaded_tools", "tool_use",
                            "low", "high", "max",
                        ],
                    },
                    "custom-local": {"id": "local-custom-model"},
                },
            }))
            self.assertEqual({t.source_id for t in parse_models_file(config)},
                             {"k3-agent", "local-custom-model"})

    def test_env_requires_model_variable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(Path(tmp) / "settings.env",
                         'NOTE="previous gpt-4o"\nDEFAULT_MODEL="o3"\n')
            self.assertEqual([t.source_id for t in parse_models_file(path)], ["o3"])


if __name__ == "__main__":
    unittest.main()
