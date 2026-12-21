# -*- coding: utf-8 -*-
"""24 достижения: прогресс только из серверных итогов и подтверждённых фактов."""
from __future__ import annotations

import json
import sqlite3

from . import rewards


def _league_at_least(config: dict, league: str | None, minimum: str) -> bool:
    ids = [entry["id"] for entry in config["leagues"]]
    return league in ids and ids.index(league) >= ids.index(minimum)


def _unique_cards(conn: sqlite3.Connection, player_id: str, card_ids: list[int]) -> int:
    row = conn.execute(
        "SELECT data FROM progress_counters WHERE player_id = ? AND scope = 'achievement'"
        " AND period = '' AND counter = 'unique_cards'", (player_id,)).fetchone()
    known = set(json.loads(row[0]).get("card_ids", [])) if row else set()
    known.update(int(card_id) for card_id in card_ids
                 if int(card_id) > 0 and not 9000 <= int(card_id) <= 9099)
    conn.execute(
        "INSERT INTO progress_counters(player_id, scope, period, counter, value, data)"
        " VALUES (?, 'achievement', '', 'unique_cards', ?, ?)"
        " ON CONFLICT(player_id, scope, period, counter) DO UPDATE SET"
        " value = excluded.value, data = excluded.data",
        (player_id, len(known), json.dumps({"card_ids": sorted(known)})))
    return len(known)


def update_achievements(conn: sqlite3.Connection, player_id: str, *, mode: str,
                        result: str, credited: bool, fact: dict | None,
                        ranked: dict | None, previous_elo: float | None,
                        opponent_previous_elo: float | None, config: dict,
                        opened_at: float) -> list[dict]:
    """Обновить lifetime-прогресс и вернуть только впервые открытые достижения."""
    if not credited:
        return []
    fact = fact or {}
    complete = bool(fact.get("history_complete"))
    arena = mode in {"rated_pvp", "casual_pvp"}
    practice = arena or mode == "server_bot"
    rank = mode == "rated_pvp"
    won = result == "win"
    cards = fact.get("cards_by_type", {}) if complete and practice else {}
    ranked = ranked or {}
    underdog = bool(rank and won and previous_elo is not None
                    and opponent_previous_elo is not None
                    and opponent_previous_elo - previous_elo >= 150)

    def flag(name: str, condition: bool) -> int:
        return int(condition and (complete if name in {
            "win_at_one_hp", "comeback_win", "exact_lethal_win", "flawless_win"
        } else True))

    opened = []
    for achievement in config["achievements"]:
        condition = achievement["condition"]
        increment = 0
        maximum = None
        if condition == "practice_matches":
            increment = int(practice)
        elif condition == "practice_wins":
            increment = int(practice and won)
        elif condition == "rated_wins":
            increment = int(rank and won)
        elif condition == "arena_matches":
            increment = int(arena)
        elif condition == "arena_wins":
            increment = int(arena and won)
        elif condition in {"win_at_one_hp", "comeback_win", "exact_lethal_win", "flawless_win"}:
            maximum = flag(condition, arena and won and bool(fact.get(condition)))
        elif condition in {"best_turn_plays", "best_turn_kills", "best_match_type_mask"}:
            maximum = int(fact.get(condition, 0)) if complete and practice else 0
        elif condition.startswith("cards_") and condition[6:] in {"model", "mcp", "subagent", "skill"}:
            increment = int(cards.get(condition[6:], 0))
        elif condition == "unique_cards":
            maximum = _unique_cards(conn, player_id, fact.get("unique_cards", [])) \
                if complete and practice else 0
        elif condition == "calibrations":
            maximum = int(rank and ranked.get("calibration_complete", False))
        elif condition == "best_rated_streak":
            maximum = int(ranked.get("best_streak", 0)) if rank else 0
        elif condition == "underdog_wins":
            maximum = int(underdog)
        elif condition == "gold_or_above":
            maximum = int(rank and ranked.get("calibration_complete", False)
                          and _league_at_least(config, ranked.get("league"), "gold"))
        elif condition == "architect_league":
            maximum = int(rank and ranked.get("calibration_complete", False)
                          and _league_at_least(config, ranked.get("league"), "architect"))
        else:
            raise ValueError(f"неизвестное условие достижения: {condition}")

        row = conn.execute(
            "SELECT progress, opened_at FROM achievements"
            " WHERE player_id = ? AND achievement_id = ?",
            (player_id, achievement["id"])).fetchone()
        previous = int(row[0]) if row else 0
        was_opened = bool(row and row[1] is not None)
        progress = max(previous, maximum) if maximum is not None else previous + increment
        now_opened = progress >= int(achievement["target"])
        conn.execute(
            "INSERT INTO achievements(player_id, achievement_id, progress, opened_at)"
            " VALUES (?, ?, ?, ?)"
            " ON CONFLICT(player_id, achievement_id) DO UPDATE SET"
            " progress = excluded.progress,"
            " opened_at = COALESCE(achievements.opened_at, excluded.opened_at)",
            (player_id, achievement["id"], progress,
             opened_at if now_opened and not was_opened else (row[1] if row else None)))
        if not now_opened or was_opened:
            continue
        items = []
        for reward_id in (achievement["reward_id"], achievement.get("bonus_reward_id")):
            if reward_id is None:
                continue
            item = rewards.grant_item(
                conn, player_id, reward_id, source=f"achievement:{achievement['id']}",
                period="", config=config, granted_at=opened_at,
                payload={"achievement_id": achievement["id"]})
            if item is not None:
                items.append(item)
        opened.append({"id": achievement["id"], "name": achievement["name"],
                       "opened_at": opened_at, "items": items})
    return opened


def list_achievements(conn: sqlite3.Connection, player_id: str, config: dict) -> list[dict]:
    stored = {row[0]: (row[1], row[2]) for row in conn.execute(
        "SELECT achievement_id, progress, opened_at FROM achievements WHERE player_id = ?",
        (player_id,))}
    return [{**achievement, "progress": stored.get(achievement["id"], (0, None))[0],
             "opened_at": stored.get(achievement["id"], (0, None))[1]}
            for achievement in config["achievements"]]
