# -*- coding: utf-8 -*-
"""Протокол клиент↔сервер (ADR-0005): разбор Intent, целей, санитизация
состояния. Сервер валидирует всё, клиенту не доверяем ничему (AGENTS.md §8).
"""
from __future__ import annotations

from game_core.engine import TARGET_HERO
from game_core.state import GameState

# Коды отказов Intent (ADR-0005 §2)
NOT_YOUR_TURN = "not_your_turn"
RULE_VIOLATION = "rule_violation"
BAD_TARGET = "bad_target"
STALE_SEQ = "stale_seq"
NOT_IN_MATCH = "not_in_match"
MATCH_OVER = "match_over"
BAD_ACTION = "bad_action"
INTENT_CONFLICT = "intent_conflict"


class ProtocolError(Exception):
    """Некорректное сообщение протокола (не игровое правило)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def parse_intent_id(raw) -> str | None:
    """Необязательный ключ идемпотентности; None сохраняет протокол v1."""
    if raw is None:
        return None
    if (not isinstance(raw, str) or not 1 <= len(raw) <= 128
            or not raw.isascii() or any(not 33 <= ord(ch) <= 126 for ch in raw)):
        raise ProtocolError(BAD_ACTION, "некорректный intent_id")
    return raw


def parse_target(raw) -> object:
    """{"type": "hero"} -> "hero"; {"type": "minion", "instance_id": N} -> N."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ProtocolError(BAD_TARGET, f"цель должна быть объектом, получено: {raw!r}")
    ttype = raw.get("type")
    if ttype == "hero":
        return TARGET_HERO
    if ttype == "minion":
        iid = raw.get("instance_id")
        if not isinstance(iid, int) or iid < 1:
            raise ProtocolError(BAD_TARGET, f"некорректный instance_id: {iid!r}")
        return iid
    raise ProtocolError(BAD_TARGET, f"неизвестный тип цели: {ttype!r}")


def parse_action(raw) -> tuple[str, dict]:
    """Разбор и валидация action из Intent. Возвращает (kind, kwargs)."""
    if not isinstance(raw, dict):
        raise ProtocolError(BAD_ACTION, "action должен быть объектом")
    kind = raw.get("kind")
    if kind == "play_card":
        hi = raw.get("hand_index")
        if not isinstance(hi, int) or hi < 0 or hi >= 10:  # HAND_LIMIT
            raise ProtocolError(BAD_ACTION, f"некорректный hand_index: {hi!r}")
        return kind, {"hand_index": hi, "target": parse_target(raw.get("target"))}
    if kind == "attack":
        aid = raw.get("attacker_id")
        if not isinstance(aid, int) or aid < 1:
            raise ProtocolError(BAD_ACTION, f"некорректный attacker_id: {aid!r}")
        return kind, {"attacker_id": aid, "target": parse_target(raw.get("target"))}
    if kind in ("end_play_phase", "end_turn"):
        return kind, {}
    raise ProtocolError(BAD_ACTION, f"неизвестный kind: {kind!r}")


def sanitize_view(state: GameState, seat: int) -> dict:
    """Состояние для клиента seat: чужая рука/колода — только количества."""
    full = state.to_dict()
    players = []
    for i, p in enumerate(full["players"]):
        if i == seat:
            players.append(p)
        else:
            players.append({
                "player_id": p["player_id"],
                "hero_hp": p["hero_hp"],
                "max_mana": p["max_mana"],
                "mana": p["mana"],
                "deck_count": len(p["deck"]),
                "hand_count": len(p["hand"]),
                "board": p["board"],
            })
    return {
        "schema_version": full["schema_version"],
        "match_id": full["match_id"],
        "turn": full["turn"],
        "active_player": full["active_player"],
        "phase": full["phase"],
        "winner": full["winner"],
        "seat": seat,
        "players": players,
    }
