# -*- coding: utf-8 -*-
"""Серверные факты принятых Intent; не входят в GameState и replay-хеш."""
from __future__ import annotations

import copy

FACTS_VERSION = 1
CARD_TYPES = ("model", "mcp", "subagent", "skill")


def _player_facts():
    return {
        "cards_played": 0,
        "cards_by_type": {kind: 0 for kind in CARD_TYPES},
        "unique_cards": [],
        "turn_plays": {},
        "turn_kills": {},
        "best_turn_plays": 0,
        "best_turn_kills": 0,
        "best_match_type_mask": 0,
        "hero_hp_lost": 0,
        "comeback_opportunity": False,
        "exact_lethal": False,
    }


def new_match_facts() -> dict:
    return {"facts_version": FACTS_VERSION, "complete": True, "last_seq": 1,
            "players": {"0": _player_facts(), "1": _player_facts()}}


def legacy_match_facts() -> dict:
    value = new_match_facts()
    value["complete"] = False
    value["last_seq"] = 0
    return value


def validate_facts(value: dict) -> dict:
    if (not isinstance(value, dict) or value.get("facts_version") != FACTS_VERSION
            or not isinstance(value.get("complete"), bool)
            or not isinstance(value.get("last_seq"), int)
            or not isinstance(value.get("players"), dict)):
        raise ValueError("повреждён sidecar фактов матча")
    copied = copy.deepcopy(value)
    for seat in ("0", "1"):
        player = copied["players"].get(seat)
        if not isinstance(player, dict):
            raise ValueError("в фактах отсутствует игрок")
        for field in ("cards_played", "best_turn_plays", "best_turn_kills",
                      "best_match_type_mask", "hero_hp_lost"):
            if not isinstance(player.get(field), int) or player[field] < 0:
                raise ValueError("некорректный счётчик фактов")
        if not isinstance(player.get("unique_cards"), list):
            raise ValueError("некорректный набор карт")
    return copied


def update_after_intent(catalog, facts: dict, seat: int, kind: str,
                        before_state, after_state, engine_entries: list,
                        seq: int) -> None:
    """Обновить факты один раз после принятого Intent и возможного game_over."""
    if not facts.get("complete") or seq <= facts.get("last_seq", 0):
        return
    turn = str(after_state.turn)
    for player_seat in (0, 1):
        player = facts["players"][str(player_seat)]
        before_hp = before_state.players[player_seat].hero_hp
        after_hp = after_state.players[player_seat].hero_hp
        player["hero_hp_lost"] += max(0, before_hp - after_hp)
        own_hp = after_state.players[player_seat].hero_hp
        opponent_hp = after_state.players[1 - player_seat].hero_hp
        if 1 <= own_hp <= 5 and opponent_hp >= 15:
            player["comeback_opportunity"] = True

    if kind == "play_card":
        player = facts["players"][str(seat)]
        played = []
        for entry in engine_entries:
            if len(entry) >= 3 and entry[0] == "play" and entry[1] == seat:
                card_id = int(entry[2])
                # Монетка, токены и generic-карты сканера не участвуют в B05/C.
                if card_id <= 0 or 9000 <= card_id <= 9099:
                    continue
                card = catalog[card_id]
                played.append(card_id)
                player["cards_played"] += 1
                player["cards_by_type"][card.type] += 1
                if card_id not in player["unique_cards"]:
                    player["unique_cards"].append(card_id)
        if played:
            player["turn_plays"][turn] = player["turn_plays"].get(turn, 0) + len(played)
            player["best_turn_plays"] = max(
                player["best_turn_plays"], player["turn_plays"][turn])
            mask = 0
            types = {catalog[card_id].type for card_id in player["unique_cards"]}
            for index, card_type in enumerate(CARD_TYPES):
                if card_type in types:
                    mask |= 1 << index
            player["best_match_type_mask"] = mask

    owners = {}
    for state in (before_state, after_state):
        for owner in (0, 1):
            for minion in state.players[owner].board:
                owners[int(minion.instance_id)] = owner
    dead_enemies = {
        int(entry[1]) for entry in engine_entries
        if len(entry) >= 2 and entry[0] == "death"
        and owners.get(int(entry[1])) == 1 - seat
    }
    if dead_enemies:
        player = facts["players"][str(seat)]
        known = set(player["turn_kills"].get(turn, []))
        known.update(dead_enemies)
        player["turn_kills"][turn] = sorted(known)
        player["best_turn_kills"] = max(player["best_turn_kills"], len(known))

    opponent = 1 - seat
    before_hp = before_state.players[opponent].hero_hp
    after_hp = after_state.players[opponent].hero_hp
    if before_hp > 0 and after_hp == 0:
        raw_damage = before_hp - after_hp
        actual_damage = before_hp - max(after_hp, 0)
        facts["players"][str(seat)]["exact_lethal"] = raw_damage == actual_damage
    facts["last_seq"] = seq


def participant_fact(facts: dict, seat: int, final_state, *, won: bool,
                     normal_finish: bool) -> dict:
    """Публичная для сервера выжимка одного участника, без чужой руки."""
    player = facts["players"][str(seat)]
    return {
        "history_complete": bool(facts.get("complete")),
        "cards_played": player["cards_played"],
        "cards_by_type": dict(player["cards_by_type"]),
        "unique_cards": list(player["unique_cards"]),
        "best_turn_plays": player["best_turn_plays"],
        "best_turn_kills": player["best_turn_kills"],
        "best_match_type_mask": player["best_match_type_mask"],
        "hero_hp_lost": player["hero_hp_lost"],
        "comeback_opportunity": player["comeback_opportunity"],
        "win_at_one_hp": bool(won and normal_finish
                              and final_state.players[seat].hero_hp == 1),
        "comeback_win": bool(won and normal_finish and player["comeback_opportunity"]),
        "exact_lethal_win": bool(won and normal_finish and player["exact_lethal"]),
        "flawless_win": bool(won and normal_finish and player["hero_hp_lost"] == 0),
    }
