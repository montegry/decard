"""Создаёт ZIP с серверной диагностикой Decard без БД и историй матчей."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import platform
import subprocess
import zipfile


def _command_output(command: list[str]) -> str:
    try:
        result = subprocess.run(
            command, text=True, capture_output=True, timeout=20, check=False)
        return (result.stdout + result.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"Команда недоступна: {exc}"


def create_server_diagnostics(
    app_dir: str | Path,
    output_dir: str | Path,
    *,
    include_system: bool = True,
) -> Path:
    app = Path(app_dir).resolve()
    destination = Path(output_dir).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = destination / f"decard-server-diagnostics-{stamp}.zip"
    version_file = app / "VERSION"
    info = {
        "product": "Decard server",
        "version": version_file.read_text(encoding="utf-8").strip()
        if version_file.exists() else "unknown",
        "created_at": datetime.now().astimezone().isoformat(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "app_dir": str(app),
        "privacy": "БД, audit, matches, конфиги и переменные окружения не включены",
    }
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("server-info.json", json.dumps(
            info, ensure_ascii=False, indent=2) + "\n")
        for log in sorted((app / "logs").glob("server.log*")):
            if log.is_file():
                archive.write(log, f"logs/{log.name}")
        unit = Path("/etc/systemd/system/decard.service")
        if unit.is_file():
            archive.write(unit, "service/decard.service")
        if include_system:
            archive.writestr("service/status.txt", _command_output(
                ["systemctl", "status", "decard", "--no-pager"]) + "\n")
            archive.writestr("service/journal.txt", _command_output(
                ["journalctl", "-u", "decard", "-n", "1000", "--no-pager"]) + "\n")
    if os.name == "posix" and os.environ.get("SUDO_UID"):
        try:
            os.chown(target, int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))
        except (OSError, ValueError):
            pass
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="Диагностический архив сервера Decard")
    parser.add_argument("--app-dir", default=str(Path(__file__).resolve().parent))
    parser.add_argument("--output-dir", default=str(Path.cwd()))
    args = parser.parse_args()
    path = create_server_diagnostics(args.app_dir, args.output_dir)
    print(f"Диагностический архив создан: {path}")
    print("Передайте этот ZIP разработчику. БД и истории матчей в него не входят.")


if __name__ == "__main__":
    main()
