# -*- coding: utf-8 -*-
"""Собрать единый offline-комплект Decard из проверенных release-файлов."""
from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
KIT_NAME = f"decard-offline-{VERSION}"
OUT = DIST / f"decard-offline-kit-{VERSION}.zip"
PACKAGES = (
    f"Decard-Setup-{VERSION}.exe",
    f"decard-client-windows-{VERSION}.zip",
    f"decard-client-linux-{VERSION}.tar.gz",
    f"decard-server-{VERSION}.tar.gz",
)
VERIFY_PS1 = r'''$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$lines = Get-Content (Join-Path $root "SHA256SUMS.txt")
foreach ($line in $lines) {
    if ($line -notmatch '^([0-9a-f]{64})  (.+)$') { throw "Неверная строка SHA256SUMS" }
    $expected = $Matches[1]
    $relative = $Matches[2].Replace('/', '\')
    $actual = (Get-FileHash -Algorithm SHA256 (Join-Path $root $relative)).Hash.ToLowerInvariant()
    if ($actual -ne $expected) { throw "FAILED: $relative" }
    Write-Host "$relative`: OK"
}
Write-Host "Все пакеты прошли проверку" -ForegroundColor Green
'''
VERIFY_SH = '''#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
sha256sum -c SHA256SUMS.txt
'''


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    release_sums = DIST / "SHA256SUMS.txt"
    expected = {}
    for line in release_sums.read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        expected[name] = digest
    for name in PACKAGES:
        path = DIST / name
        if not path.is_file():
            raise FileNotFoundError(path)
        actual = sha256(path)
        if expected.get(name) != actual:
            raise RuntimeError(f"SHA-256 исходного пакета не совпал: {name}")

    staging = ROOT / "build" / "offline-kit"
    shutil.rmtree(staging, ignore_errors=True)
    kit = staging / KIT_NAME
    (kit / "packages").mkdir(parents=True)
    (kit / "docs").mkdir()
    for name in PACKAGES:
        shutil.copy2(DIST / name, kit / "packages" / name)
    shutil.copy2(ROOT / "install" / "OFFLINE.md", kit / "README.md")
    shutil.copy2(ROOT / "RELEASE_NOTES.md", kit / "docs" / "RELEASE_NOTES.md")
    (kit / "verify.ps1").write_text(VERIFY_PS1, encoding="utf-8-sig")
    (kit / "verify.sh").write_text(VERIFY_SH, encoding="utf-8", newline="\n")
    (kit / "verify.sh").chmod(0o755)

    package_manifest = []
    sums = []
    for name in PACKAGES:
        path = kit / "packages" / name
        digest = sha256(path)
        package_manifest.append({
            "path": f"packages/{name}",
            "bytes": path.stat().st_size,
            "sha256": digest,
        })
        sums.append(f"{digest}  packages/{name}")
    (kit / "SHA256SUMS.txt").write_text(
        "\n".join(sums) + "\n", encoding="utf-8", newline="\n"
    )
    manifest = {
        "schema_version": 1,
        "product": "Decard offline deployment kit",
        "version": VERSION,
        "internet_required_for_install": False,
        "packages": package_manifest,
        "system_prerequisites": {
            "server": "Linux x86_64, systemd, CPython 3.10–3.14 with venv",
            "windows_client": "Windows 10/11 x64 with Edge WebView2 Runtime",
            "linux_client": "Linux, CPython 3.10+, browser, xdg-open",
        },
        "offline_limitations": [
            "AI radio and GitHub update checks require a network",
            "OS runtimes are prerequisites and are not bundled",
        ],
    }
    (kit / "MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        for path in sorted(kit.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(staging).as_posix())
    with zipfile.ZipFile(OUT) as archive:
        broken = archive.testzip()
        if broken:
            raise RuntimeError(f"CRC ошибка в {broken}")
        names = set(archive.namelist())
        for required in (
            "README.md", "MANIFEST.json", "SHA256SUMS.txt", "verify.sh", "verify.ps1"
        ):
            if f"{KIT_NAME}/{required}" not in names:
                raise RuntimeError(f"В ZIP отсутствует {required}")
    digest = sha256(OUT)
    sha_path = OUT.with_suffix(OUT.suffix + ".sha256")
    sha_path.write_text(f"{digest}  {OUT.name}\n", encoding="utf-8", newline="\n")
    print(json.dumps({
        "archive": str(OUT),
        "bytes": OUT.stat().st_size,
        "sha256": digest,
        "packages": package_manifest,
        "crc_check": "ok",
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
