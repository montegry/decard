# -*- coding: utf-8 -*-
"""Авторитетная проверка колоды, присланной клиентом (альфа v1.0).

Клиент не доверен (AGENTS.md §8): колода с машины игрока принимается
только после полной валидации — сервер перепроверяет каждое правило.
Невалидная колода отклоняется; без колоды — серверные дефолтные.
"""
from __future__ import annotations

from game_core.cards import Catalog

DECK_SIZE = 30
MAX_COPIES = 2


class DeckError(ValueError):
    """Невалидная колода. code — машиночитаемая причина."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def validate_deck(raw, catalog: Catalog) -> list[int]:
    """Привести и проверить колоду клиента. Возвращает list[int] из 30 id.

    Правила: список из 30 целых card_id; не более 2 копий карты;
    каждый id существует в каталоге сервера (включая generic 9000+).
    """
    if not isinstance(raw, list):
        raise DeckError("bad_deck", "deck должен быть списком id карт")
    if len(raw) != DECK_SIZE:
        raise DeckError("bad_deck",
                        f"в колоде должно быть {DECK_SIZE} карт, "
                        f"получено {len(raw)}")
    deck: list[int] = []
    for cid in raw:
        # bool — подмножество int в Python, отсекаем явно
        if not isinstance(cid, int) or isinstance(cid, bool):
            raise DeckError("bad_deck", f"id карты не целое число: {cid!r}")
        deck.append(cid)
    counts: dict[int, int] = {}
    for cid in deck:
        if cid not in catalog.ids:
            raise DeckError("bad_deck", f"неизвестная карта id={cid}")
        counts[cid] = counts.get(cid, 0) + 1
        if counts[cid] > MAX_COPIES:
            raise DeckError(
                "bad_deck",
                f"больше {MAX_COPIES} копий карты «{catalog[cid].name}»")
    return deck
