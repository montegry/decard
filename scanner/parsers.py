# -*- coding: utf-8 -*-
"""T3.5.1 — парсеры окружения: MCP-конфиги, скиллы, модели, субагенты.

Строго локально, без сети; конфиги читаются, команды НЕ исполняются.
Каждый найденный инструмент — ToolRef(kind, source_id, display_name, origin).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

KINDS = ("mcp", "skill", "model", "subagent")


@dataclass(frozen=True)
class ToolRef:
    """Найденный в окружении инструмент (до нормализации в карту)."""
    kind: str          # mcp | skill | model | subagent
    source_id: str     # как назван в конфиге ("github", "@mcp/server-github")
    display_name: str  # человекочитаемое имя
    origin: str        # файл/каталог-источник


# ------------------------------------------------------------------ MCP
def parse_mcp_config(path: str | Path) -> list[ToolRef]:
    """MCP-конфиги двух форматов:
    Claude/Cursor/VSCode: {"mcpServers": {"<name>": {...}}}
    OpenCode:             {"mcp": {"servers": {"<name>": {...}}}}
    """
    path = Path(path)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    servers = doc.get("mcpServers")
    if not isinstance(servers, dict):
        mcp = doc.get("mcp")
        servers = mcp.get("servers") if isinstance(mcp, dict) else None
    if not isinstance(servers, dict):
        return []
    out = []
    for name, cfg in servers.items():
        display = name
        if isinstance(cfg, dict):
            # package-имя из args/command часто информативнее ключа
            pkg = _package_name(cfg)
            if pkg:
                display = pkg
        out.append(ToolRef("mcp", str(name), display, str(path)))
    return out


def _package_name(cfg: dict) -> str | None:
    """@modelcontextprotocol/server-github из args (Claude) или command
    (OpenCode: command — список argv либо строка)."""
    argv = cfg.get("args")
    if not isinstance(argv, list):
        cmd = cfg.get("command")
        argv = cmd if isinstance(cmd, list) else (
            cmd.split() if isinstance(cmd, str) else [])
    for a in argv:
        if isinstance(a, str) and ("server-" in a or a.startswith("@")):
            return a
    return None


# ------------------------------------------------------------------ скиллы
def parse_skills_dir(path: str | Path) -> list[ToolRef]:
    """Каталог скиллов: <dir>/<skill>/SKILL.md → skill <skill>."""
    path = Path(path)
    if not path.is_dir():
        return []
    out = []
    for child in sorted(path.iterdir()):
        if child.is_dir() and (child / "SKILL.md").is_file():
            out.append(ToolRef("skill", child.name,
                               child.name.replace("-", " ").replace("_", " "),
                               str(child)))
    return out


# ------------------------------------------------------------------ модели
_MODEL_RE = re.compile(
    r"(gpt-[\w.-]+|o[134](?:-[\w.]+)?|claude-[\w.-]+|gemini-[\w.-]+|"
    r"llama-[\w.-]+|deepseek-[\w.-]+|qwen[\w.-]*|mistral[\w.-]*|grok-[\w.-]+|"
    r"kimi-k[\w.-]*|k[23][\w.-]*agent|k[23]d\d[\w.-]*|"  # kimi k2/k3 (config.toml)
    r"glm-[\w.-]+|phi-[\w.-]+|ernie[\w.-]*|minimax[\w.-]*|jamba[\w.-]*)",
    re.IGNORECASE)


def parse_models_file(path: str | Path) -> list[ToolRef]:
    """Модели хоста: settings.json со списками строк, env-файлы с MODEL=...

    Формат JSON: {"models": [...]} или любые строковые значения с именами
    моделей. Текст/env: строки вида KEY=model-name.
    """
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    names: list[str] = []
    if path.suffix.lower() == ".json":
        try:
            doc = json.loads(text)
        except json.JSONDecodeError:
            doc = None
        if doc is not None:
            names = _find_model_strings(doc)
    if not names:  # env/текст или JSON без моделей — ищем сигнатуры в сыром тексте
        names = _MODEL_RE.findall(text)
    seen, out = set(), []
    for n in names:
        key = n.lower()
        if key not in seen:
            seen.add(key)
            out.append(ToolRef("model", key, n, str(path)))
    return out


def _find_model_strings(node) -> list[str]:
    out = []
    if isinstance(node, dict):
        for v in node.values():
            out += _find_model_strings(v)
    elif isinstance(node, list):
        for v in node:
            out += _find_model_strings(v)
    elif isinstance(node, str):
        m = _MODEL_RE.search(node)
        if m:
            out.append(m.group(0))
    return out


# ------------------------------------------------------------------ субагенты
def parse_subagents_dir(path: str | Path) -> list[ToolRef]:
    """Каталог субагентов: <dir>/*.md → subagent <stem>."""
    path = Path(path)
    if not path.is_dir():
        return []
    return [
        ToolRef("subagent", f.stem,
                f.stem.replace("-", " ").replace("_", " "), str(f))
        for f in sorted(path.glob("*.md"))
    ]


# ------------------------------------------------------------------ сводка
def scan_environment(roots: dict[str, list[Path]]) -> list[ToolRef]:
    """Полный обход: roots = {"mcp": [конфиги], "skill": [каталоги],
    "model": [файлы], "subagent": [каталоги]}."""
    out: list[ToolRef] = []
    for p in roots.get("mcp", []):
        out += parse_mcp_config(p)
    for p in roots.get("skill", []):
        out += parse_skills_dir(p)
    for p in roots.get("model", []):
        out += parse_models_file(p)
    for p in roots.get("subagent", []):
        out += parse_subagents_dir(p)
    return out
