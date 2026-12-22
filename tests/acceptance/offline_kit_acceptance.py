# -*- coding: utf-8 -*-
"""Приёмка единого offline-комплекта без использования рабочих данных."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
ARCHIVE = ROOT / "dist" / f"decard-offline-kit-{VERSION}.zip"
KIT_NAME = f"decard-offline-{VERSION}"
WORK = ROOT / "tmp" / "offline-kit-acceptance"
REPORT = ROOT / "artifacts" / f"offline-kit-{VERSION}" / "acceptance.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(command, cwd=None, env=None, timeout=60):
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=timeout,
        check=True,
    )


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main() -> None:
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    process = None
    checks = {}
    command_outputs = {}
    try:
        with zipfile.ZipFile(ARCHIVE) as bundle:
            assert bundle.testzip() is None
            bundle.extractall(WORK / "extracted")
        checks["outer_zip_crc"] = True
        kit = WORK / "extracted" / KIT_NAME
        for name in ("README.md", "MANIFEST.json", "SHA256SUMS.txt", "verify.sh", "verify.ps1"):
            assert (kit / name).is_file(), name
        instructions = (kit / "README.md").read_text(encoding="utf-8")
        assert "DECARD_PROGRESSION=1" in instructions
        assert "python3 -m zipfile" in instructions
        assert "--no-index" in instructions
        checks["instructions_and_verifiers"] = True

        manifest = json.loads((kit / "MANIFEST.json").read_text(encoding="utf-8"))
        assert manifest["internet_required_for_install"] is False
        for package in manifest["packages"]:
            path = kit / package["path"]
            assert path.stat().st_size == package["bytes"]
            assert sha256(path) == package["sha256"]
        checks["manifest_and_package_hashes"] = True

        command_outputs["verify_sh"] = run(["bash", "verify.sh"], cwd=kit).stdout.strip()
        powershell = shutil.which("powershell.exe") or shutil.which("powershell")
        if powershell:
            command_outputs["verify_ps1"] = run([
                powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "verify.ps1"
            ], cwd=kit).stdout.strip()
        checks["verify_sh"] = True
        checks["verify_ps1"] = bool(powershell)

        server_archive = kit / "packages" / f"decard-server-{VERSION}.tar.gz"
        with tarfile.open(server_archive) as package:
            names = package.getnames()
            assert any(name.endswith("client/progression.js") for name in names)
            assert any(name.endswith("data/progression.json") for name in names)
            wheels = [name for name in names if name.endswith(".whl")]
            assert len(wheels) == 5, wheels
            assert not any(name.endswith((".db", ".key", ".pem")) for name in names)
            assert not any("/audit/" in name or "/matches/" in name for name in names)
            package.extractall(WORK / "server")
        server_root = WORK / "server" / "decard-server"
        isolated_code = (
            "import sys;sys.path.insert(0,sys.argv[1]);"
            "import server.progression_store,server.profile_service;"
            "print('isolated_server_modules=ok')"
        )
        command_outputs["isolated_import"] = run([
            sys.executable, "-I", "-S", "-c", isolated_code, str(server_root)
        ]).stdout.strip()
        checks["server_archive_and_isolated_import"] = True
        checks["offline_wheels_count"] = len(wheels)

        client_archive = kit / "packages" / f"decard-client-linux-{VERSION}.tar.gz"
        with tarfile.open(client_archive) as package:
            package.extractall(WORK / "client")
        home = WORK / "home"
        home.mkdir()
        env = os.environ.copy()
        env["HOME"] = str(home)
        env.pop("PYTHONPATH", None)
        install = run(["bash", "install.sh"], cwd=WORK / "client" / "decard", env=env)
        command_outputs["linux_client_install"] = (install.stdout + install.stderr).strip()
        assert "pip " not in command_outputs["linux_client_install"]
        installed = home / ".local" / "share" / "decard"
        assert (installed / "client" / "progression.js").is_file()
        assert (installed / "scanner" / "_vendor" / "yaml" / "__init__.py").is_file()
        checks["linux_client_install_without_pip"] = True

        port = free_port()
        process = subprocess.Popen([
            sys.executable, str(installed / "client_agent.py"),
            "--port", str(port), "--server", "127.0.0.1:8765",
        ], cwd=installed, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        html = ""
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"Клиент завершился: {process.returncode}")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/client/", timeout=2) as response:
                    html = response.read().decode("utf-8")
                break
            except OSError:
                time.sleep(0.25)
        else:
            raise RuntimeError("Установленный клиент не запустился")
        assert "progression.js" in html and "progression.css" in html
        assert 'id="authServerSelect"' in html and 'id="authServerAddr"' in html
        assert 'id="serverSelect"' not in html and 'id="serverAddr"' not in html
        checks["auth_screen_server_selector"] = True
        boosty_url = "https://boosty.to/decardai?share=author_onboarding_link"
        assert 'id="btnAuthBoosty"' in html and 'id="btnLobbyBoosty"' in html
        assert html.count(boosty_url) == 2
        checks["installed_client_boosty_links"] = True
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/hosts", timeout=5) as response:
            hosts = json.load(response)
        assert isinstance(hosts, list)
        checks["installed_client_http_and_api"] = True
        process.terminate()
        process.wait(timeout=10)
        process = None
        checks["test_process_stopped"] = True

        result = {
            "suite": "offline_kit_acceptance",
            "version": VERSION,
            "archive": str(ARCHIVE),
            "archive_bytes": ARCHIVE.stat().st_size,
            "archive_sha256": sha256(ARCHIVE),
            "status": "passed",
            "checks": checks,
            "command_outputs": command_outputs,
            "limitations": [
                "Файловая установка Linux-клиента проверена в изолированном HOME на текущей Windows-машине.",
                f"Реальный systemd-запуск серверного пакета версии {VERSION} в этой приёмке не выполнялся.",
                "Windows EXE собран и проверен по содержимому; полная установка и запуск из внешнего ZIP не повторялись.",
            ],
        }
    except Exception as exc:
        result = {
            "suite": "offline_kit_acceptance",
            "version": VERSION,
            "archive": str(ARCHIVE),
            "status": "failed",
            "error": f"{type(exc).__name__}: {exc}",
            "checks": checks,
            "command_outputs": command_outputs,
        }
        raise
    finally:
        if process is not None:
            process.kill()
            process.wait(timeout=10)
        REPORT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        shutil.rmtree(WORK, ignore_errors=True)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
