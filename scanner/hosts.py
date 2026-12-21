# -*- coding: utf-8 -*-
"""Определение установленных агент-хостов (альфа v1.0, Windows-клиент).

detect_hosts() → {"kimi": roots | None, "opencode": roots | None, ...}
roots — в формате scan_environment (None = хост не найден на машине).
Игроку предлагаются колоды только обнаруженных хостов.

Строго локально: проверяем существование известных путей конфигов,
ничего не исполняем.
"""
from __future__ import annotations

import os
from pathlib import Path

# Отображаемые имена для лобби
HOST_NAMES = {"kimi": "Kimi", "opencode": "OpenCode",
              "claude": "Claude", "cursor": "Cursor", "vscode": "VS Code"}


def kimi_roots(home: Path | None = None) -> dict[str, list[Path]] | None:
    """Kimi (kimi-desktop / Kimi Work): скиллы плагинов + модели конфига."""
    explicit_home = home is not None
    if home is None:
        home = Path.home()
        appdata = Path(os.environ.get("APPDATA",
                                      home / "AppData" / "Roaming"))
    else:  # тесты/перенос: appdata выводим из переданного home
        appdata = home / "AppData" / "Roaming"
    daimon = appdata / "kimi-desktop" / "daimon-share" / "daimon"
    kimi_code_home = daimon / "runtime" / "kimi-code" / "home"
    # KIMI_SKILLS_ROOT — только для реальной машины; при явном home
    # (тесты) env-переменная чужого окружения не должна мешать
    skills_root = (Path(os.environ["KIMI_SKILLS_ROOT"])
                   if not explicit_home and os.environ.get("KIMI_SKILLS_ROOT")
                   else daimon / "skills")
    plugin_skill_dirs = sorted(
        p for p in (kimi_code_home / "plugins" / "managed").glob("*/skills")
        if p.is_dir())
    found = (skills_root.is_dir() or bool(plugin_skill_dirs)
             or (kimi_code_home / "config.toml").is_file()
             or daimon.is_dir())
    if not found:
        return None
    return {
        "mcp": [],
        "skill": [skills_root, *plugin_skill_dirs],
        "model": [kimi_code_home / "config.toml"],
        "subagent": [],
    }


def opencode_roots(home: Path | None = None) -> dict[str, list[Path]] | None:
    """OpenCode: ~/.config/opencode/{opencode.json, skills/, agent/}.

    opencode.json: MCP — {"mcp": {"servers": {...}}}; модели ищутся
    сигнатурами в том же файле и в service.json.
    """
    home = home or Path.home()
    base = home / ".config" / "opencode"
    if not base.is_dir():
        return None
    return {
        "mcp": [base / "opencode.json"],
        "skill": [base / "skills"],
        "model": [base / "opencode.json", base / "service.json"],
        "subagent": [base / "agent", base / "agents"],
    }


def claude_roots(home: Path | None = None) -> dict[str, list[Path]] | None:
    """Claude/Desktop: MCP на трёх ОС, скиллы, модель и субагенты."""
    explicit_home = home is not None
    home = home or Path.home()
    if explicit_home:
        appdata = home / "AppData" / "Roaming"
        xdg = home / ".config"
    else:
        appdata = Path(os.environ.get("APPDATA",
                                      home / "AppData" / "Roaming"))
        xdg = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
    mac = home / "Library" / "Application Support"
    roots = {
        "mcp": [
            home / ".claude.json",
            appdata / "Claude" / "claude_desktop_config.json",
            mac / "Claude" / "claude_desktop_config.json",
            xdg / "Claude" / "claude_desktop_config.json",
        ],
        "skill": [home / ".claude" / "skills"],
        "model": [home / ".claude" / "settings.json"],
        "subagent": [home / ".claude" / "agents"],
    }
    found = (any(p.is_file() for p in roots["mcp"] + roots["model"])
             or any(p.is_dir() for p in roots["skill"] + roots["subagent"]))
    return roots if found else None


def cursor_roots(home: Path | None = None) -> dict[str, list[Path]] | None:
    """Cursor: пользовательский MCP-конфиг ~/.cursor/mcp.json."""
    home = home or Path.home()
    config = home / ".cursor" / "mcp.json"
    if not config.is_file():
        return None
    return {"mcp": [config], "skill": [], "model": [], "subagent": []}


def vscode_roots(home: Path | None = None) -> dict[str, list[Path]] | None:
    """VS Code: пользовательский MCP-конфиг ~/.vscode/mcp.json."""
    home = home or Path.home()
    config = home / ".vscode" / "mcp.json"
    if not config.is_file():
        return None
    return {"mcp": [config], "skill": [], "model": [], "subagent": []}


_DETECTORS = {"kimi": kimi_roots, "opencode": opencode_roots,
              "claude": claude_roots, "cursor": cursor_roots,
              "vscode": vscode_roots}


def detect_hosts(home: Path | None = None
                 ) -> dict[str, dict[str, list[Path]] | None]:
    """Все известные хосты: id → roots (None, если не установлен)."""
    return {hid: fn(home) for hid, fn in _DETECTORS.items()}


def scan_host(host_id: str, home: Path | None = None, *,
              roots: dict[str, list[Path]] | None = None,
              normalizer=None) -> list[dict]:
    """Коллекция хоста; уже найденные roots не требуют повторного discovery."""
    from .normalize import Normalizer
    from .parsers import scan_environment

    roots = _DETECTORS[host_id](home) if roots is None else roots
    if roots is None:
        return []
    normalizer = normalizer or Normalizer()
    return normalizer.map_all(scan_environment(roots))
