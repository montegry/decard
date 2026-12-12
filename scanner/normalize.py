# -*- coding: utf-8 -*-
"""T3.5.2 — нормализатор: ToolRef → id карты.

Нормализация source_id: lower, срез префиксов (@scope/, server-,
mcp-server-, mcp_) и суффиксов (-mcp, -server), '_' → '-'.
Модели — по самому длинному префиксу из model_aliases.
Промах → generic-карта типа (data/generic_cards.json). Промаха быть не
может: любой валидный инструмент получает карту (критерий 100%).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .parsers import ToolRef

ROOT = Path(__file__).resolve().parents[1]
ALIASES_PATH = ROOT / "data" / "tool_aliases.json"
GENERIC_PATH = ROOT / "data" / "generic_cards.json"

_STRIP_PREFIX = re.compile(r"^(?:@[\w.-]+/)?(?:mcp[-_])?(?:server[-_])?")
_STRIP_SUFFIX = re.compile(r"(?:[-_]mcp|[-_]server)$")


def normalize_id(source_id: str) -> str:
    """Каноническая форма source_id для поиска по алиасам."""
    s = source_id.strip().lower().replace("_", "-").replace(" ", "-")
    s = _STRIP_PREFIX.sub("", s)
    prev = None
    while prev != s:  # суффиксы могут наслаиваться: notion-mcp-server
        prev = s
        s = _STRIP_SUFFIX.sub("", s)
    return s


class Normalizer:
    def __init__(self, aliases_path: Path = ALIASES_PATH,
                 generic_path: Path = GENERIC_PATH):
        doc = json.loads(aliases_path.read_text(encoding="utf-8"))
        self.aliases = doc["aliases"]
        self.model_aliases = doc["model_aliases"]
        self.generic_by_kind = doc["generic_by_kind"]
        gen = json.loads(generic_path.read_text(encoding="utf-8"))
        self.generic_cards = {c["id"]: c for c in gen["cards"]}

    def map_tool(self, tool: ToolRef) -> dict:
        """ToolRef → запись коллекции {card_id, via, ...}. Промахов нет."""
        key = normalize_id(tool.source_id)
        card_id: int | None = None
        if tool.kind == "model":
            card_id = self._map_model(key)
        else:
            card_id = self.aliases.get(key)
        if card_id is not None:
            via = "alias"
        else:
            card_id = self.generic_by_kind[tool.kind]
            via = "generic"
        return {
            "kind": tool.kind,
            "source_id": tool.source_id,
            "display_name": tool.display_name,
            "origin": tool.origin,
            "card_id": card_id,
            "via": via,
        }

    def _map_model(self, key: str) -> int | None:
        """Самый длинный префикс алиаса, совпадающий с началом имени модели
        (claude-sonnet-4-20250514 → claude-sonnet-4 → карта 4)."""
        best = None
        for alias, cid in self.model_aliases.items():
            if key.startswith(alias) and (best is None or len(alias) > len(best[0])):
                best = (alias, cid)
        return best[1] if best else None

    def map_all(self, tools: list[ToolRef]) -> list[dict]:
        return [self.map_tool(t) for t in tools]
