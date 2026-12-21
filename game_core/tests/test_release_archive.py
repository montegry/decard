# Проверка самодостаточности чистого серверного архива (R1 / ревью №03).
from __future__ import annotations

import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from install import build_release  # noqa: E402


class ServerArchiveTest(unittest.TestCase):
    def test_clean_archive_loads_generic_cards(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            archive = base / "server.tar.gz"
            build_release.build_tgz(
                archive, build_release.SERVER_DIRS, build_release.SERVER_FILES,
                extra={}, top="decard-server")
            with tarfile.open(archive, "r:gz") as t:
                names = set(t.getnames())
                self.assertIn("decard-server/scanner/deck_builder.py", names)
                self.assertIn("decard-server/data/generic_cards.json", names)
                self.assertIn("decard-server/data/card_catalog.json", names)
                self.assertIn("decard-server/data/progression.json", names)
                self.assertIn("decard-server/server/progression_store.py", names)
                self.assertIn("decard-server/client/index.html", names)
                self.assertIn("decard-server/client/progression.js", names)
                self.assertIn("decard-server/client/progression.css", names)
                self.assertIn("decard-server/scanner/_vendor/yaml/__init__.py", names)
                self.assertIn("decard-server/scanner/_vendor/PyYAML-LICENSE.txt", names)
                self.assertFalse(any(n.endswith(".pyd") for n in names))
                self.assertFalse(any("/data/audit/" in n or "/data/matches/" in n
                                     or n.endswith(".db") for n in names))
                t.extractall(base / "unpacked", filter="data")
            server_root = base / "unpacked" / "decard-server"
            # -I/-S исключают внешние site-packages: проверяется только архив.
            code = (
                "import sys; from pathlib import Path; "
                "sys.path.insert(0, str(Path.cwd())); "
                "from game_core.cards import Catalog; "
                "from scanner.deck_builder import catalog_with_generics; "
                "c=catalog_with_generics(Catalog.load('data/card_catalog.json')); "
                "assert 9000 in c.ids; "
                "from scanner.parsers import parse_mcp_config; "
                "Path('offline.yaml').write_text("
                "'mcpServers:\\n  github: {}\\n', encoding='utf-8'); "
                "issues=[]; tools=parse_mcp_config('offline.yaml', issues); "
                "assert [t.source_id for t in tools] == ['github'], issues; "
                "assert not issues, issues; "
                "print(f'clean archive generic cards: {len(c.ids)}; offline YAML: ok')"
            )
            result = subprocess.run(
                [sys.executable, "-I", "-S", "-c", code], cwd=server_root,
                check=True, capture_output=True, text=True, timeout=30)
            self.assertIn("clean archive generic cards:", result.stdout)
            self.assertIn("offline YAML: ok", result.stdout)


if __name__ == "__main__":
    unittest.main()
