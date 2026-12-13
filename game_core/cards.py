"""Загрузка каталога карт Decard. Чистый Python, без зависимостей.

Все игровые числа живут только в data/card_catalog.json (AGENTS.md §0, п.4);
здесь лишь типизированное представление.
"""
from __future__ import annotations

import hashlib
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
        self._fingerprint: str | None = None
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

    def canonical_gameplay(self) -> dict:
        """Каноническое описание всех карт, влияющих на replay.

        Generic-карты, добавленные сканером к базовому каталогу, также входят
        в список: replay обязан различать фактический набор правил матча.
        """
        cards = []
        for cid in self.ids:
            c = self._by_id[cid]
            raw = {
                "id": c.id, "name": c.name, "type": c.type, "cost": c.cost,
                "keywords": list(c.keywords),
            }
            if c.is_creature:
                raw.update({"attack": c.attack, "health": c.health})
            else:
                raw["spell"] = {"kind": c.spell.kind, **c.spell.params}
            cards.append(raw)
        return {"version": self.version, "cards": cards}

    def fingerprint(self) -> str:
        """SHA256 канонического игрового каталога (вычисляется один раз)."""
        if self._fingerprint is None:
            payload = json.dumps(
                self.canonical_gameplay(), ensure_ascii=False,
                sort_keys=True, separators=(",", ":"),
            ).encode("utf-8")
            self._fingerprint = hashlib.sha256(payload).hexdigest()
        return self._fingerprint
