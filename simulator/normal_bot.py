"""Обычный бот: детерминированная эвристика одного Intent без поиска.

Бот получает только ``Match.view(seat)`` и не изменяет GameState. Исполнение
и повторная проверка легальности остаются за существующим Match/Engine.
Жадные политики simulator.greedy_bot и server.bot этим классом не заменяются.
"""
from __future__ import annotations

import copy
import random

from game_core.cards import Card, Catalog
from game_core.engine import (
    BOARD_LIMIT,
    HAND_LIMIT,
    MANA_CAP,
    TARGET_HERO,
)

from .intents import legal_intents, view_card


class NormalBot:
    """Конечная оценка текущих легальных Intent с отдельным seed бота.

    Случайность используется только для равных по эвристике вариантов. Свой
    ``random.Random`` не связан с RNG движка. Дерево поиска и клонирование
    движка не используются; перебор ограничен картами руки и существами стола.
    """

    def __init__(
        self,
        catalog: Catalog,
        seed: int = 0,
        *,
        board_limit: int | None = BOARD_LIMIT,
        hand_limit: int | None = HAND_LIMIT,
        retaliation: bool = True,
    ):
        self.catalog = catalog
        self.seed = seed
        self.rng = random.Random(seed)
        self.board_limit = board_limit
        self.hand_limit = hand_limit
        self.retaliation = retaliation

    def choose_intent(self, view: dict) -> dict:
        """Вернуть один легальный Intent; view и GameState не изменяются."""
        if view["active_player"] != view["seat"]:
            raise ValueError("бот может выбирать Intent только для активного места")
        actions = legal_intents(self.catalog, view, self.board_limit)
        if not actions:
            raise ValueError("для текущего view нет легальных Intent")
        scored = [(self._score(view, action), action) for action in actions]
        best_score = max(score for score, _ in scored)
        best = [action for score, action in scored if score == best_score]
        return copy.deepcopy(self.rng.choice(best))

    def _score(self, view: dict, action: dict) -> int:
        kind = action["kind"]
        if kind == "end_play_phase":
            return 0
        if kind == "end_turn":
            # Если доступна атака, не завершаем её без действия.
            return -10_000
        if kind == "play_card":
            return self._score_play(view, action)
        if kind == "attack":
            return self._score_attack(view, action)
        raise AssertionError(f"неизвестный Intent: {kind}")

    # ------------------------------------------------------------- розыгрыш
    def _card(self, view: dict, action: dict) -> Card:
        seat = view["seat"]
        cid = view["players"][seat]["hand"][action["hand_index"]]
        return view_card(self.catalog, cid)

    def _score_play(self, view: dict, action: dict) -> int:
        seat = view["seat"]
        me, op = view["players"][seat], view["players"][1 - seat]
        card = self._card(view, action)
        if card.is_creature:
            score = 100 + 10 * card.cost + 3 * card.attack + 2 * card.health
            if "charge" in card.keywords:
                score += 4 * card.attack
            if "battlecry_draw" in card.keywords:
                score += 8
            if "taunt" in card.keywords:
                score += 4
            return score

        kind = card.spell.kind
        params = card.spell.params
        if kind == "gain_mana":
            return self._coin_score(view, action)
        if kind == "draw":
            if not me["deck"] or (
                self.hand_limit is not None and len(me["hand"]) >= self.hand_limit
            ):
                return -100
            return 40 + 5 * params["n"]
        if kind == "buff_all":
            if not me["board"]:
                return -100
            return 50 + len(me["board"]) * (4 * params["atk"] + 2 * params["hp"])

        target = action["target"]
        if kind == "buff":
            minion = self._minion(me, target["instance_id"])
            ready = not minion["summoning_sick"] and minion["attacks_this_turn"] < 1
            return (
                70 + 4 * params["atk"] + 2 * params["hp"]
                + (3 * minion["attack"] if ready else 0)
            )
        if kind == "removal":
            minion = self._minion(op, target["instance_id"])
            return 120 + self._minion_value(minion)
        if kind == "burn":
            damage = params["dmg"]
            if target["type"] == "hero":
                if damage >= op["hero_hp"]:
                    return 1_000_000 + damage
                return 10 + damage
            minion = self._minion(op, target["instance_id"])
            if minion["health"] <= damage:
                return 150 + self._minion_value(minion) + damage
            return 20 + damage + minion["attack"]
        raise AssertionError(f"неизвестный вид заклинания: {kind}")

    def _coin_score(self, view: dict, action: dict) -> int:
        """Тратить Монетку только ради более ценного недоступного розыгрыша."""
        current = max(
            (
                self._score_play(view, candidate)
                for candidate in legal_intents(self.catalog, view, self.board_limit)
                if candidate["kind"] == "play_card" and candidate != action
                and getattr(self._card(view, candidate).spell, "kind", None) != "gain_mana"
            ),
            default=0,
        )
        unlocked_view = copy.deepcopy(view)
        me = unlocked_view["players"][view["seat"]]
        me["mana"] = min(MANA_CAP, me["mana"] + 1)
        unlocked = max(
            (
                self._score_play(unlocked_view, candidate)
                for candidate in legal_intents(
                    self.catalog, unlocked_view, self.board_limit
                )
                if candidate["kind"] == "play_card"
                and getattr(
                    self._card(unlocked_view, candidate).spell, "kind", None
                ) != "gain_mana"
            ),
            default=0,
        )
        return unlocked + 1 if unlocked > current else -50

    # ------------------------------------------------------------------ бой
    def _score_attack(self, view: dict, action: dict) -> int:
        seat = view["seat"]
        me, op = view["players"][seat], view["players"][1 - seat]
        attacker = self._minion(me, action["attacker_id"])
        taunts = [m for m in op["board"] if "taunt" in m["keywords"]]
        ready_damage = sum(
            m["attack"] for m in me["board"]
            if not m["summoning_sick"] and m["attacks_this_turn"] < 1
        )
        target = action["target"]
        if target["type"] == "hero":
            if attacker["attack"] >= op["hero_hp"]:
                return 1_000_000 + attacker["attack"]
            if not taunts and ready_damage >= op["hero_hp"]:
                return 500_000 + attacker["attack"]
            return 25 + attacker["attack"]

        defender = self._minion(op, target["instance_id"])
        killed = defender["health"] <= attacker["attack"]
        survives = not self.retaliation or attacker["health"] > defender["attack"]
        defender_value = self._minion_value(defender)
        attacker_value = self._minion_value(attacker)
        is_taunt = "taunt" in defender["keywords"]
        if killed:
            score = 60 + defender_value - (0 if survives else attacker_value)
            if not survives and defender_value < attacker_value:
                score -= 50
            return score + (25 if is_taunt else 0)
        # Без taunt бесполезно терять существо; при taunt выбор ограничен правилами.
        return attacker["attack"] + (0 if is_taunt else -100)

    def _minion_value(self, minion: dict) -> int:
        card = self.catalog[minion["card_id"]]
        return 2 * minion["attack"] + minion["health"] + card.cost

    @staticmethod
    def _minion(player: dict, instance_id: int) -> dict:
        return next(m for m in player["board"] if m["instance_id"] == instance_id)
