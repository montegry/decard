"""Журналы браузерного клиента и безопасный диагностический ZIP Decard."""
from __future__ import annotations

from datetime import datetime
import json
import logging
import os
from pathlib import Path
import platform
import zipfile

from log_support import configure_logging, redact

_BROWSER_LEVELS = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}


def setup_client_logging(data_dir: str | Path) -> logging.Logger:
    return configure_logging(
        "decard.client", Path(data_dir) / "logs", "client.log")


def write_browser_logs(logger: logging.Logger, payload: object) -> int:
    """Принимает только короткие диагностические поля, не произвольные объекты."""
    if not isinstance(payload, dict) or not isinstance(payload.get("entries"), list):
        raise ValueError("Ожидается объект с массивом entries")
    entries = payload["entries"]
    if len(entries) > 50:
        raise ValueError("За один запрос допускается не более 50 записей")
    accepted = 0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        level = _BROWSER_LEVELS.get(str(entry.get("level", "error")).lower())
        if level is None:
            continue
        message = redact(entry.get("message", ""), limit=4000).strip()
        if not message:
            continue
        source = redact(entry.get("source", "browser"), limit=200)
        stack = redact(entry.get("stack", ""), limit=8000).strip()
        suffix = f"\n{stack}" if stack else ""
        logger.log(level, "browser source=%s message=%s%s",
                   source, message, suffix)
        accepted += 1
    return accepted


def create_client_diagnostics(
    data_dir: str | Path,
    *,
    server_addr: str = "",
    output_dir: str | Path | None = None,
) -> Path:
    data = Path(data_dir).resolve()
    destination = (Path(output_dir).resolve() if output_dir else Path(
        os.environ.get("DECARD_DIAGNOSTICS_DIR",
                       str(Path.home() / "Decard-Diagnostics"))).resolve())
    destination.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = destination / f"decard-client-diagnostics-{stamp}.zip"
    candidates = (data / "VERSION", Path(__file__).resolve().with_name("VERSION"))
    version = "unknown"
    for candidate in candidates:
        if candidate.is_file():
            version = candidate.read_text(encoding="utf-8").strip()
            break
    info = {
        "product": "Decard client",
        "version": version,
        "created_at": datetime.now().astimezone().isoformat(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "server": redact(server_addr, limit=300),
        "privacy": "БД, localStorage, пароли, токены и исходные конфиги не включены",
    }
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("client-info.json", json.dumps(
            info, ensure_ascii=False, indent=2) + "\n")
        for log in sorted((data / "logs").glob("client.log*")):
            if log.is_file():
                archive.write(log, f"logs/{log.name}")
    return target
