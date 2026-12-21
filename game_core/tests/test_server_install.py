# Изолированная проверка файлового этапа обновления Linux-сервера (R1).
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

INSTALL_SCRIPT = ROOT / "install" / "server" / "install.sh"


@unittest.skipIf(shutil.which("bash") is None, "нужен bash")
class ServerUpgradeSafetyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.app = base / "app"
        self.src = base / "src"
        for directory in ("server", "client", "game_core", "simulator", "data", "scanner"):
            (self.src / directory).mkdir(parents=True)
        for name in ("VERSION", "log_support.py", "collect_server_diagnostics.py"):
            (self.src / name).write_text("new", encoding="utf-8")
        (self.src / "data" / "card_catalog.json").write_text(
            "new catalog", encoding="utf-8")
        (self.src / "server" / "app.py").write_text("new server", encoding="utf-8")
        (self.src / "client" / "index.html").write_text("new client", encoding="utf-8")
        self.persistent = {
            "db/agentcards.db": b"accounts and ratings",
            "data/audit/audit.ndjson": b"audit history",
            "data/matches/match_7.json": b"active match",
        }
        for name, content in self.persistent.items():
            path = self.app / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        (self.app / "data" / "card_catalog.json").write_text(
            "old catalog", encoding="utf-8")
        (self.app / "server").mkdir(parents=True, exist_ok=True)
        (self.app / "server" / "app.py").write_text("old server", encoding="utf-8")
        (self.app / "client").mkdir(parents=True, exist_ok=True)
        (self.app / "client" / "index.html").write_text("old client", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_file_stage(self):
        script = INSTALL_SCRIPT.read_text(encoding="utf-8")
        files_block = script.split("# --- файлы ---", 1)[1].split("# --- venv", 1)[0]
        command = 'APP_DIR="$1"\nSRC_DIR="$2"\n' + files_block
        subprocess.run(
            ["bash", "-c", command, "bash",
             str(self.app).replace("\\", "/"), str(self.src).replace("\\", "/")],
            check=True, capture_output=True, text=True, timeout=30)

    def test_upgrade_preserves_and_backs_up_persistent_data(self):
        self.run_file_stage()
        for name, content in self.persistent.items():
            with self.subTest(name=name):
                self.assertEqual((self.app / name).read_bytes(), content)
                backups = list((self.app / "backups").glob(f"*/{name}"))
                self.assertEqual(len(backups), 1)
                self.assertEqual(backups[0].read_bytes(), content)
        self.assertEqual((self.app / "server" / "app.py").read_text(encoding="utf-8"),
                         "new server")
        self.assertEqual((self.app / "data" / "card_catalog.json").read_text(encoding="utf-8"),
                         "new catalog")
        self.assertEqual((self.app / "client" / "index.html").read_text(encoding="utf-8"),
                         "new client")


if __name__ == "__main__":
    unittest.main()
