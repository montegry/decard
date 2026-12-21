# -*- coding: utf-8 -*-
"""Сборка релизных архивов Decard (кроссплатформенно).

    python install/build_release.py

Версия и имена файлов в dist/ берутся из корневого VERSION. Клиентские архивы
включают установщик и код клиентского агента, серверный — install.sh и unit.
"""
from __future__ import annotations

import io
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()

CLIENT_DIRS = ("client", "data", "game_core", "scanner")
CLIENT_FILES = ("client_agent.py", "client_diagnostics.py", "client_update.py",
                "log_support.py", "VERSION", "AGENTS.md")
SERVER_DIRS = ("server", "client", "game_core", "simulator", "data", "scanner",
               "install/server/vendor")
SERVER_FILES = ("VERSION", "log_support.py", "collect_server_diagnostics.py")


def _skip(p: Path) -> bool:
    parts = set(p.parts)
    return bool(parts & {"__pycache__", ".git", "audit", "matches"}) \
        or p.suffix in (".pyc", ".log", ".db", ".bak")


def _files(dirs, files):
    for d in dirs:
        for p in sorted((ROOT / d).rglob("*")):
            if p.is_file() and not _skip(p.relative_to(ROOT)):
                yield p, str(p.relative_to(ROOT))
    for f in files:
        p = ROOT / f
        if p.exists():
            yield p, f


def build_zip(out: Path, dirs, files, extra: dict[str, str]) -> None:
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for src, arc in _files(dirs, files):
            z.write(src, f"decard/{arc}")
        for arc, text in extra.items():
            z.writestr(f"decard/{arc}", text)
    print(f"{out.name}: {out.stat().st_size // 1024} КБ")


def build_tgz(out: Path, dirs, files, extra: dict[str, str],
              top: str) -> None:
    with tarfile.open(out, "w:gz") as t:
        for src, arc in _files(dirs, files):
            t.add(src, f"{top}/{arc}")
        for arc, text in extra.items():
            data = text.encode("utf-8")
            info = tarfile.TarInfo(f"{top}/{arc}")
            info.size = len(data)
            info.mode = 0o755 if arc.endswith(".sh") else 0o644
            t.addfile(info, io.BytesIO(data))
    print(f"{out.name}: {out.stat().st_size // 1024} КБ")


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def main() -> None:
    DIST.mkdir(exist_ok=True)
    lan_guide = read("install/LAN.md")
    build_zip(DIST / f"decard-client-windows-{VERSION}.zip",
              CLIENT_DIRS, CLIENT_FILES,
              {"install.ps1": read("install/windows/install.ps1"),
               "uninstall.ps1": read("install/windows/uninstall.ps1"),
               "LAN.md": lan_guide,
               "README.txt":
                   "Decard: powershell -ExecutionPolicy Bypass "
                   "-File install.ps1\r\n"
                   "Установка в локальной сети: LAN.md\r\n"})
    build_tgz(DIST / f"decard-client-linux-{VERSION}.tar.gz",
              CLIENT_DIRS, CLIENT_FILES,
              {"install.sh": read("install/linux/install.sh"),
               "LAN.md": lan_guide},
              "decard")
    build_tgz(DIST / f"decard-server-{VERSION}.tar.gz",
              SERVER_DIRS, SERVER_FILES,
              {"install.sh": read("install/server/install.sh"),
               "decard.service": read("install/server/decard.service"),
               "requirements-server.txt":
                   read("install/server/requirements-server.txt"),
               "LAN.md": lan_guide,
               "README.md": read("install/server/README.md")},
              "decard-server")


if __name__ == "__main__":
    main()
