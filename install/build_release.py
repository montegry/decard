# -*- coding: utf-8 -*-
"""Сборка релизных архивов Decard v1.0 (кроссплатформенно).

    python install/build_release.py

Кладёт в dist/:
  decard-client-windows-1.0.0.zip  (install.ps1 + код клиентского агента)
  decard-client-linux-1.0.0.tar.gz (install.sh + код клиентского агента)
  decard-server-1.0.0.tar.gz       (install.sh + unit + код сервера)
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
CLIENT_FILES = ("client_agent.py", "VERSION", "AGENTS.md")
SERVER_DIRS = ("server", "game_core", "simulator", "data")
SERVER_FILES = ("VERSION",)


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
    build_zip(DIST / f"decard-client-windows-{VERSION}.zip",
              CLIENT_DIRS, CLIENT_FILES,
              {"install.ps1": read("install/windows/install.ps1"),
               "uninstall.ps1": read("install/windows/uninstall.ps1"),
               "README.txt":
                   "Decard: powershell -ExecutionPolicy Bypass "
                   "-File install.ps1\r\n"})
    build_tgz(DIST / f"decard-client-linux-{VERSION}.tar.gz",
              CLIENT_DIRS, CLIENT_FILES,
              {"install.sh": read("install/linux/install.sh")},
              "decard")
    build_tgz(DIST / f"decard-server-{VERSION}.tar.gz",
              SERVER_DIRS, SERVER_FILES,
              {"install.sh": read("install/server/install.sh"),
               "decard.service": read("install/server/decard.service"),
               "requirements-server.txt":
                   read("install/server/requirements-server.txt"),
               "README.md": read("install/server/README.md")},
              "decard-server")


if __name__ == "__main__":
    main()
