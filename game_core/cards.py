"""Загрузка каталога карт Decard. Чистый Python, без зависимостей.

Все игровые числа живут только в data/card_catalog.json (AGENTS.md §0, п.4);
здесь лишь типизированное представление.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Spell:
    """Заклинание одного из 5 видов (AGENTS.md §2)."""

    kind: str  # burn | buff | buff_all | draw | removal
    params: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Card:
    id: int
    name: str
    type: str  # model | mcp | subagent | skill
    cost: int
    attack: int | None = None
    health: int | None = None
    keywords: tuple = ()
    spell: Spell | None = None

    @property
    def is_creature(self) -> bool:
        return self.spell is None


class Catalog:
    """Неизменяемый каталог карт, индексированный по id."""

    def __init__(self, cards: list[Card], version: str):
        self.version = version
        self._by_id = {c.id: c for c in cards}
        if len(self._by_id) != len(cards):
            raise ValueError("В каталоге дублируются id карт")

    @classmethod
    def load(cls, path: str | Path) -> "Catalog":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        cards = []
        for raw in data["cards"]:
            spell = None
            if "spell" in raw:
                spell = Spell(
                    kind=raw["spell"]["kind"],
                    params={k: v for k, v in raw["spell"].items() if k != "kind"},
                )
            cards.append(
                Card(
                    id=raw["id"],
                    name=raw["name"],
                    type=raw["type"],
                    cost=raw["cost"],
                    attack=raw.get("attack"),
                    health=raw.get("health"),
                    keywords=tuple(raw.get("keywords", ())),
                    spell=spell,
                )
            )
        return cls(cards, data["version"])

    def __getitem__(self, card_id: int) -> Card:
        return self._by_id[card_id]

    def __len__(self) -> int:
        return len(self._by_id)

    @property
    def ids(self) -> list[int]:
        return sorted(self._by_id)
