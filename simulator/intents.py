"""Генератор легальных Intent по sanitized view, без изменения GameState.

Это перенос существующего тестового генератора ``legal_actions`` в общий
интерфейс ботов. Правила по-прежнему исполняет и проверяет Engine/Match.
"""
from __future__ import annotations

from game_core.cards import Card, Catalog
from game_core.engine import (
    BOARD_LIMIT,
    COIN_CARD_ID,
    TARGET_HERO,
    _COIN,
)


def target_json(instance_id: int | str) -> dict:
    if instance_id == TARGET_HERO:
        return {"type": "hero"}
    return {"type": "minion", "instance_id": instance_id}


def view_card(catalog: Catalog, card_id: int) -> Card:
    """Карта руки, включая существующий токен Монетки из Engine."""
    return _COIN if card_id == COIN_CARD_ID else catalog[card_id]


def legal_intents(
    catalog: Catalog,
    view: dict,
    board_limit: int | None = BOARD_LIMIT,
) -> list[dict]:
    """Перечислить легальные Intent активного места по разрешённому view.

    Чужие hand/deck не читаются: у оппонента используются только публичные
    hero_hp и board. Порядок действий сохранён совместимым с прежним
    ``server.tests.test_reliability.legal_actions``.
    """
    seat = view["seat"]
    if view["active_player"] != seat or view["phase"] == "game_over":
        return []
    me, op = view["players"][seat], view["players"][1 - seat]
    actions: list[dict] = []
    phase = view["phase"]

    if phase == "play":
        for hand_index, cid in enumerate(me["hand"]):
            card = view_card(catalog, cid)
            if card.cost > me["mana"]:
                continue
            if card.is_creature:
                if board_limit is None or len(me["board"]) < board_limit:
                    actions.append({"kind": "play_card", "hand_index": hand_index})
                continue
            kind = card.spell.kind
            targets: list[int | str] | None
            if kind in ("buff_all", "draw", "gain_mana"):
                targets = None
            elif kind == "buff":
                targets = [m["instance_id"] for m in me["board"]]
            elif kind == "burn":
                targets = [TARGET_HERO] + [m["instance_id"] for m in op["board"]]
            elif kind == "removal":
                targets = [m["instance_id"] for m in op["board"]]
            else:
                raise AssertionError(f"неизвестный вид заклинания: {kind}")
            if targets is None:
                actions.append({"kind": "play_card", "hand_index": hand_index})
            else:
                for target in targets:
                    actions.append({
                        "kind": "play_card",
                        "hand_index": hand_index,
                        "target": target_json(target),
                    })
        actions.append({"kind": "end_play_phase"})
        return actions

    if phase == "attack":
        taunts = [m for m in op["board"] if "taunt" in m["keywords"]]
        targets = (
            [m["instance_id"] for m in taunts]
            if taunts else [TARGET_HERO] + [m["instance_id"] for m in op["board"]]
        )
        for minion in me["board"]:
            if (
                not minion["summoning_sick"]
                and minion["attack"] > 0
                and minion["attacks_this_turn"] < 1
            ):
                for target in targets:
                    actions.append({
                        "kind": "attack",
                        "attacker_id": minion["instance_id"],
                        "target": target_json(target),
                    })
        actions.append({"kind": "end_turn"})
        return actions

    raise AssertionError(f"нет легальных Intent для фазы {phase}")
