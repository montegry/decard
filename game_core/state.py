"""Состояние матча Decard. Сериализация соответствует
game_core/schemas/game_state.schema.json (ADR-0001)."""
from __future__ import annotations

from dataclasses import dataclass, field

SCHEMA_VERSION = "1.0.0"


@dataclass
class Minion:
    """Экземпляр существа на столе (MinionInstance в схеме)."""

    instance_id: int
    card_id: int
    attack: int
    health: int
    keywords: list = field(default_factory=list)
    summoning_sick: bool = True
    attacks_this_turn: int = 0

    def to_dict(self) -> dict:
        return {
            "instance_id": self.instance_id,
            "card_id": self.card_id,
            "attack": self.attack,
            "health": self.health,
            "keywords": list(self.keywords),
            "summoning_sick": self.summoning_sick,
            "attacks_this_turn": self.attacks_this_turn,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Minion":
        return cls(
            instance_id=d["instance_id"], card_id=d["card_id"],
            attack=d["attack"], health=d["health"],
            keywords=list(d.get("keywords", [])),
            summoning_sick=d.get("summoning_sick", True),
            attacks_this_turn=d.get("attacks_this_turn", 0),
        )


@dataclass
class PlayerState:
    player_id: str
    hero_hp: int = 25
    max_mana: int = 0
    mana: int = 0
    deck: list = field(default_factory=list)  # id карт; верх колоды — последний элемент
    hand: list = field(default_factory=list)  # id карт
    board: list = field(default_factory=list)  # Minion, в порядке выхода

    def to_dict(self) -> dict:
        return {
            "player_id": self.player_id,
            "hero_hp": self.hero_hp,
            "max_mana": self.max_mana,
            "mana": self.mana,
            "deck": list(self.deck),
            "hand": list(self.hand),
            "board": [m.to_dict() for m in self.board],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PlayerState":
        return cls(
            player_id=d["player_id"], hero_hp=d["hero_hp"],
            max_mana=d.get("max_mana", 0), mana=d.get("mana", 0),
            deck=list(d.get("deck", [])), hand=list(d.get("hand", [])),
            board=[Minion.from_dict(m) for m in d.get("board", [])],
        )


@dataclass
class GameState:
    match_id: str
    seed: int
    players: list  # ровно 2 PlayerState
    turn: int = 0
    active_player: int = 0
    phase: str = "draw"  # draw | play | attack | game_over
    winner: object = None  # 0 | 1 | "draw" | None
    effect_stack: list = field(default_factory=list)  # резерв под DSL (T1.4)

    def to_dict(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "match_id": self.match_id,
            "seed": self.seed,
            "turn": self.turn,
            "active_player": self.active_player,
            "phase": self.phase,
            "winner": self.winner,
            "players": [p.to_dict() for p in self.players],
            "effect_stack": list(self.effect_stack),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "GameState":
        """Восстановление из снапшота (W6: пауза/возобновление, ADR-0005)."""
        return cls(
            match_id=d["match_id"], seed=d["seed"],
            players=[PlayerState.from_dict(p) for p in d["players"]],
            turn=d.get("turn", 0), active_player=d.get("active_player", 0),
            phase=d.get("phase", "draw"), winner=d.get("winner"),
            effect_stack=list(d.get("effect_stack", [])),
        )
