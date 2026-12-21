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


# ------------------------------------------------------------------ общие конфиги
def _issue(issues: list[dict] | None, path: Path, code: str, error=None) -> None:
    if issues is not None:
        item = {"path": str(path), "code": code}
        if error is not None:
            item["error"] = type(error).__name__
        issues.append(item)


def _strip_jsonc(text: str) -> str:
    """Удалить комментарии и trailing commas только вне JSON-строк."""
    text = re.sub(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/',
                  lambda m: m[0] if m[0].startswith('"') else ' ', text,
                  flags=re.S)
    return re.sub(r'"(?:\\.|[^"\\])*"|,(?=\s*[}\]])',
                  lambda m: m[0] if m[0].startswith('"') else '', text)


def _read_config(path: Path, issues: list[dict] | None = None) -> dict | None:
    """Прочитать JSON/JSONC/TOML/YAML, не выполняя содержимое конфига."""
    try:
        if not path.is_file():
            return None
        if path.stat().st_size > 2 * 1024 * 1024:
            _issue(issues, path, "file_too_large")
            return None
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    except UnicodeError as exc:
        _issue(issues, path, "invalid_encoding", exc)
        return None
    except OSError as exc:
        _issue(issues, path, "read_error", exc)
        return None
    ext = path.suffix.lower()
    try:
        if ext == ".toml":
            import tomllib
            doc = tomllib.loads(text)
        elif ext in (".yaml", ".yml"):
            # Чистый Python fallback встроен в релиз: site-packages и сеть не нужны.
            from ._vendor import yaml
            try:
                doc = yaml.safe_load(text)
            except yaml.YAMLError as exc:
                _issue(issues, path, "invalid_config", exc)
                return None
        else:
            doc = json.loads(_strip_jsonc(text))
    except (ValueError, RecursionError) as exc:
        _issue(issues, path, "invalid_config", exc)
        return None
    if not isinstance(doc, dict):
        _issue(issues, path, "invalid_root")
        return None
    return doc


# ------------------------------------------------------------------ MCP
def parse_mcp_config(path: str | Path,
                     issues: list[dict] | None = None) -> list[ToolRef]:
    """MCP из mcpServers, servers, mcp или mcp.servers; выключенные пропускаются."""
    path = Path(path)
    doc = _read_config(path, issues)
    if doc is None:
        return []
    servers = doc.get("mcpServers")
    if not isinstance(servers, dict):
        servers = doc.get("servers")
    if not isinstance(servers, dict):
        mcp = doc.get("mcp")
        if isinstance(mcp, dict):
            servers = mcp.get("servers")
            if not isinstance(servers, dict):
                servers = mcp
    if not isinstance(servers, dict):
        return []
    out = []
    for name, cfg in servers.items():
        if isinstance(cfg, dict) and (cfg.get("disabled")
                                      or cfg.get("enabled") is False):
            continue
        display = name
        if isinstance(cfg, dict):
            # package-имя из args/command часто информативнее ключа
            pkg = _package_name(cfg)
            if pkg:
                display = pkg
        out.append(ToolRef("mcp", str(name), str(display), str(path)))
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


# ------------------------------------------------------------------ декларации
_SKIP_DIRS = {".git", ".svn", "node_modules", ".venv", "venv",
              "__pycache__", ".cache", "target", "$recycle.bin"}


def _linked(path: Path) -> bool:
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _markdown_declared_name(path: Path) -> str | None:
    with path.open("rb") as stream:
        header = stream.read(8192).decode("utf-8-sig", errors="replace")
    frontmatter = re.match(r"^---\s*\n(.*?)\n---(?:\s|$)", header, re.S)
    if not frontmatter:
        return None
    match = re.search(r"^name:\s*[\"']?([^\"'#\n]+)",
                      frontmatter.group(1), re.M)
    return match.group(1).strip() if match else None


def _definitions(path: Path, kind: str,
                 issues: list[dict] | None = None) -> list[ToolRef]:
    """Рекурсивно найти SKILL.md либо декларации субагентов."""
    import os
    if _linked(path) or not path.is_dir():
        return []

    def onerror(exc):
        _issue(issues, Path(exc.filename or path), "read_error", exc)

    out = []
    for current, folders, files in os.walk(path, onerror=onerror):
        root = Path(current)
        folders[:] = sorted(f for f in folders
                            if f.lower() not in _SKIP_DIRS
                            and not _linked(root / f))
        for filename in sorted(files):
            file = root / filename
            if kind == "skill":
                if filename.lower() != "skill.md":
                    continue
                fallback = root.name
            else:
                if file.suffix.lower() not in (".md", ".toml", ".json",
                                                ".yaml", ".yml"):
                    continue
                fallback = file.stem.removesuffix(".agent")
                if fallback.lower() in {"agents", "readme", "skill", "changelog",
                                        "license", "index"}:
                    continue
            try:
                if _linked(file) or not file.is_file():
                    continue
                if file.suffix.lower() == ".md":
                    declared = _markdown_declared_name(file)
                else:
                    doc = _read_config(file, issues)
                    if (doc is None or doc.get("disabled")
                            or doc.get("enabled") is False):
                        continue
                    declared = doc.get("name") or doc.get("id")
                name = declared if isinstance(declared, str) else fallback
                name = name.strip()
                if not name or len(name) > 96:
                    continue
                out.append(ToolRef(
                    kind, name, name.replace("-", " ").replace("_", " "),
                    str(file)))
            except OSError as exc:
                _issue(issues, file, "read_error", exc)
    return out


# ------------------------------------------------------------------ скиллы
def parse_skills_dir(path: str | Path,
                     issues: list[dict] | None = None) -> list[ToolRef]:
    """Найти вложенные SKILL.md и использовать front matter name при наличии."""
    return _definitions(Path(path), "skill", issues)


# ------------------------------------------------------------------ модели
_MODEL_RE = re.compile(
    r"(gpt-[\w.-]+|o[134](?:-[\w.]+)?|claude-[\w.-]+|gemini-[\w.-]+|"
    r"llama-[\w.-]+|deepseek-[\w.-]+|qwen[\w.-]*|mistral[\w.-]*|grok-[\w.-]+|"
    r"kimi-k[\w.-]*|k[23][\w.-]*agent|k[23]d\d[\w.-]*|"  # kimi k2/k3 (config.toml)
    r"glm-[\w.-]+|phi-[\w.-]+|ernie[\w.-]*|minimax[\w.-]*|jamba[\w.-]*)",
    re.IGNORECASE)


_MODEL_KEYS = {
    "model", "models", "modelid", "model_id", "modelname", "model_name",
    "defaultmodel", "default_model", "small_model", "fallback_models",
    "goose_model", "main_model", "weak_model",
}


def _model_name(value) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip().strip('"\'')
    match = _MODEL_RE.search(value)
    if match:
        return match.group(0)
    candidate = value.rsplit("/", 1)[-1]
    if (not candidate or len(candidate) > 128 or any(c.isspace() for c in candidate)
            or candidate.lower() in {"default", "auto", "none", "true", "false"}):
        return None
    return candidate


def parse_models_file(path: str | Path,
                      issues: list[dict] | None = None) -> list[ToolRef]:
    """Читать только явные model-поля либо переменные окружения *MODEL*."""
    path = Path(path)
    if path.suffix.lower() in (".json", ".jsonc", ".toml", ".yaml", ".yml"):
        doc = _read_config(path, issues)
        names = _find_model_strings(doc) if doc is not None else []
    else:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            return []
        except UnicodeError as exc:
            _issue(issues, path, "invalid_encoding", exc)
            return []
        except OSError as exc:
            _issue(issues, path, "read_error", exc)
            return []
        names = []
        for line in text.splitlines():
            match = re.match(
                r"\s*(?:export\s+)?([A-Za-z_]\w*)\s*=\s*(.+?)\s*$", line)
            if match and "MODEL" in match.group(1).upper():
                name = _model_name(match.group(2))
                if name:
                    names.append(name)
    seen, out = set(), []
    for name in names:
        key = name.lower()
        if key not in seen:
            seen.add(key)
            out.append(ToolRef("model", key, name, str(path)))
    return out


def _find_model_strings(node, active=False) -> list[str]:
    out = []
    if isinstance(node, dict):
        for key, value in node.items():
            normalized = str(key).lower().replace("-", "_")
            if any(word in normalized for word in
                   ("secret", "token", "password", "apikey", "api_key", "headers")):
                continue
            if active and _MODEL_RE.fullmatch(str(key)):
                out.append(str(key).lower())
            named = active and normalized in {"name", "id", "default"}
            model_key = normalized in _MODEL_KEYS
            if isinstance(value, dict):
                # Внутри описания модели разрешены только её явные name/id/default;
                # capabilities и прочие вложенные списки моделями не являются.
                out += _find_model_strings(value, model_key or active)
            elif isinstance(value, list):
                # Скалярный список — модели только при самом model-ключе
                # (models/fallback_models), но не при произвольном ключе внутри models.
                out += _find_model_strings(value, model_key)
            elif model_key or named:
                name = _model_name(value)
                if name:
                    out.append(name)
    elif isinstance(node, list):
        for value in node:
            if active and not isinstance(value, (dict, list)):
                name = _model_name(value)
                if name:
                    out.append(name)
            else:
                out += _find_model_strings(value, active)
    return out


# ------------------------------------------------------------------ субагенты
def parse_subagents_dir(path: str | Path,
                        issues: list[dict] | None = None) -> list[ToolRef]:
    """Найти вложенные Markdown/JSON/JSONC/TOML/YAML декларации агентов."""
    return _definitions(Path(path), "subagent", issues)


# ------------------------------------------------------------------ сводка
def scan_environment(roots: dict[str, list[Path]],
                     issues: list[dict] | None = None) -> list[ToolRef]:
    """Полный обход; ошибка одного пути не отменяет остальные результаты."""
    out: list[ToolRef] = []
    for kind, parser in (("mcp", parse_mcp_config),
                         ("skill", parse_skills_dir),
                         ("model", parse_models_file),
                         ("subagent", parse_subagents_dir)):
        for path in roots.get(kind, []):
            try:
                out += parser(path, issues=issues)
            except Exception as exc:
                # Путь и тип ошибки доступны диагностике, содержимое файла — нет.
                _issue(issues, Path(path), "parse_error", exc)
    return out
