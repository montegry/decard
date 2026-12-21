# -*- coding: utf-8 -*-
"""Серверные исходы вне Engine; GameState и replay-хеш не изменяются."""
from __future__ import annotations

NORMAL_REASON = "lethal_or_limit"
SURRENDER_REASON = "surrender"
DISCONNECT_REASON = "disconnect_timeout"
TECHNICAL_DEFEATS = {SURRENDER_REASON, DISCONNECT_REASON}


def accepted_action_seats(event_log: list[dict]) -> set[int]:
    """Только успешно принятые движком play_card/attack из durable event_log."""
    return {
        entry["payload"]["actor"]
        for entry in event_log
        if entry.get("kind") == "actions"
        and entry.get("payload", {}).get("kind") in {"play_card", "attack"}
        and entry.get("payload", {}).get("actor") in (0, 1)
    }


def reward_eligibility(player_ids: tuple[str, str], reason: str,
                       winner: int | None, event_log: list[dict]) -> dict[str, bool]:
    """Ушедший и победитель без двусторонних игровых действий не награждаются."""
    eligible = {player_id: True for player_id in player_ids if player_id != "bot"}
    if reason not in TECHNICAL_DEFEATS or winner not in (0, 1):
        return eligible
    both_acted = accepted_action_seats(event_log) == {0, 1}
    for seat, player_id in enumerate(player_ids):
        if player_id != "bot":
            eligible[player_id] = seat == winner and both_acted
    return eligible
