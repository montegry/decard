"""Общая настройка журналов Decard: ротация и маскирование секретов."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re
import sys

_MAX_LOG_BYTES = 5_000_000
_LOG_BACKUPS = 5
_REDACT_RULES = (
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*"), "Bearer [СКРЫТО]"),
    (re.compile(r"(?i)\b(password|passwd|token|authorization)(\s*[:=]\s*)"
                r"(\"[^\"]*\"|'[^']*'|[^\s,;]+)"), r"\1\2[СКРЫТО]"),
    (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
     "[GITHUB-ТОКЕН СКРЫТ]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), "[API-КЛЮЧ СКРЫТ]"),
)


def redact(value: object, limit: int = 8000) -> str:
    """Превращает значение в короткую строку и скрывает типичные секреты."""
    text = str(value)[:limit]
    for pattern, replacement in _REDACT_RULES:
        text = pattern.sub(replacement, text)
    return text


class _RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record), limit=32_000)


def configure_logging(
    logger_name: str,
    log_dir: str | Path,
    file_name: str,
    *,
    level: int = logging.INFO,
    console: bool = True,
) -> logging.Logger:
    """Настраивает root-хендлеры, чтобы попали и ошибки сторонних библиотек.

    Повторный вызов заменяет только хендлеры Decard, не трогая чужие настройки.
    """
    directory = Path(log_dir)
    directory.mkdir(parents=True, exist_ok=True)
    formatter = _RedactingFormatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s")

    file_handler = RotatingFileHandler(
        directory / file_name, maxBytes=_MAX_LOG_BYTES, backupCount=_LOG_BACKUPS,
        encoding="utf-8", delay=True)
    file_handler.setFormatter(formatter)
    file_handler._decard_handler = True  # type: ignore[attr-defined]

    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        if getattr(handler, "_decard_handler", False):
            root.removeHandler(handler)
            handler.close()
    root.addHandler(file_handler)
    if console:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setFormatter(formatter)
        console_handler._decard_handler = True  # type: ignore[attr-defined]
        root.addHandler(console_handler)
    return logging.getLogger(logger_name)
