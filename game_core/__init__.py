"""game_core — headless-движок правил Decard (ядро v1). Чистый Python."""
from .cards import Card, Catalog, Spell
from .engine import (
    BOARD_LIMIT,
    HAND_LIMIT,
    HERO_HP,
    MANA_CAP,
    START_HAND,
    TARGET_HERO,
    TURN_LIMIT,
    Engine,
    RuleError,
)
from .state import GameState, Minion, PlayerState

__all__ = [
    "Card",
    "Catalog",
    "Spell",
    "Engine",
    "RuleError",
    "GameState",
    "Minion",
    "PlayerState",
    "TARGET_HERO",
    "HERO_HP",
    "MANA_CAP",
    "TURN_LIMIT",
    "BOARD_LIMIT",
    "HAND_LIMIT",
    "START_HAND",
]
