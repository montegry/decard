# -*- coding: utf-8 -*-
"""Серверные представления профиля, сезона, истории и уведомлений.

Все функции получают player_id из авторитетной сессии. Возвращаемые структуры
не содержат логинов, токенов, колод и внутренних путей.
"""
from __future__ import annotations

import json
import sqlite3
import time

from . import achievements, ranked, rewards, seasons


class ProfileError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def capabilities(enabled: bool) -> list[str]:
    """Старые сообщения не зависят от согласования; новые версионируются отдельно."""
    return ["profile_v1"] + (["progression_v1"] if enabled else [])


def season_for_display(config: dict, now: float) -> dict | None:
    """Активный сезон, ближайший будущий либо последний архивный."""
    current = ranked.season_at(config, now)
    if current is not None:
        return current
    future = [item for item in config["seasons"]
              if ranked._utc_timestamp(item["start_at"]) > now]
    if future:
        return min(future, key=lambda item: ranked._utc_timestamp(item["start_at"]))
    past = list(config["seasons"])
    return max(past, key=lambda item: ranked._utc_timestamp(item["end_at"])) if past else None


def require_season(config: dict, season_id: str | None, now: float) -> dict | None:
    if season_id is None:
        return season_for_display(config, now)
    if not isinstance(season_id, str):
        raise ProfileError("unknown_season", "некорректный ID сезона")
    return next((item for item in config["seasons"] if item["id"] == season_id), None) or \
        (_raise_unknown_season(season_id))


def _raise_unknown_season(season_id: str):
    raise ProfileError("unknown_season", f"неизвестный сезон: {season_id}")


def _page(cursor, limit, *, default_limit: int, maximum: int = 50) -> tuple[int, int]:
    if isinstance(cursor, bool) or not isinstance(cursor, int) or cursor < 0:
        raise ProfileError("bad_cursor", "cursor должен быть неотрицательным целым")
    if limit is None:
        limit = default_limit
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= maximum:
        raise ProfileError("bad_limit", f"limit должен быть от 1 до {maximum}")
    return cursor, limit


def _season_player(conn: sqlite3.Connection, player_id: str, season_id: str | None,
                   config: dict) -> dict | None:
    if season_id is None:
        return None
    row = conn.execute(
        "SELECT games, wins, losses, draws, season_points, qualified, peak_league,"
        " current_streak, best_streak, last_elo, last_display, rating_changed_at,"
        " finalized_place FROM season_players WHERE player_id = ? AND season_id = ?",
        (player_id, season_id)).fetchone()
    required = int(config["rating"]["calibration_games"])
    if row is None:
        return {"season_id": season_id, "games": 0, "wins": 0, "losses": 0, "draws": 0,
                "season_points": 0, "calibration_games": 0,
                "calibration_required": required, "qualified": False,
                "league": None, "peak_league": None, "current_streak": 0,
                "best_streak": 0, "elo": None, "display_elo": None,
                "place": None, "winrate": None}
    games, wins, losses, draws, points, qualified, peak, streak, best, elo, display, changed, place = row
    league = ranked.league_for(config, int(display))["id"] if qualified and display is not None else None
    return {"season_id": season_id, "games": int(games), "wins": int(wins),
            "losses": int(losses), "draws": int(draws), "season_points": int(points),
            "calibration_games": min(int(games), required), "calibration_required": required,
            "qualified": bool(qualified), "league": league, "peak_league": peak,
            "current_streak": int(streak), "best_streak": int(best),
            "elo": float(elo) if elo is not None else None,
            "display_elo": int(display) if display is not None else None,
            "rating_changed_at": changed, "place": place,
            "winrate": (int(wins) / int(games)) if games else None}


def profile(conn: sqlite3.Connection, player_id: str, config: dict, now: float) -> dict:
    """Приватная сводка владельца; legacy-поля сохранены для старого клиента."""
    from . import match_results, ratings
    player = ratings.get_or_create_player(conn, player_id, player_id)
    row = conn.execute(
        "SELECT xp_total, public_id, public_name, hide_name, created_at"
        " FROM profile_progress WHERE player_id = ?", (player_id,)).fetchone()
    xp_total, public_id, public_name, hide_name, created_at = row
    season = season_for_display(config, now)
    inventory = rewards.list_inventory(conn, player_id, config)
    mode_stats = [{"mode": mode, "season_id": season_id or None, "games": games,
                   "wins": wins, "losses": losses, "draws": draws}
                  for mode, season_id, games, wins, losses, draws in conn.execute(
                      "SELECT mode, season_id, games, wins, losses, draws FROM mode_stats"
                      " WHERE player_id = ? ORDER BY season_id, mode", (player_id,))]
    legacy = match_results.player_history(conn, player_id, limit=8)
    pins = [item[0] for item in conn.execute(
        "SELECT achievement_id FROM achievement_pins WHERE player_id = ? ORDER BY slot",
        (player_id,))]
    return {
        "player_id": player_id, "public_id": public_id, "public_name": public_name,
        "hide_name": bool(hide_name), "created_at": created_at,
        "stats": {"rating": round(player["rating"], 1), "games": player["games"],
                  "wins": player["wins"]},
        "record": legacy["record"], "matches": legacy["matches"],
        "level": rewards.level_progress(config, int(xp_total)),
        "ranked": _season_player(conn, player_id, season["id"] if season else None, config),
        "mode_stats": mode_stats, "equipment": inventory["equipment"],
        "achievement_pins": pins,
    }


def season_overview(conn: sqlite3.Connection, player_id: str, config: dict,
                    season_id: str | None, now: float) -> dict:
    season = require_season(config, season_id, now)
    if season is None:
        return {"server_time": now, "season": None}
    own = _season_player(conn, player_id, season["id"], config)
    track = []
    for entry in season["rewards"]:
        reward_id = entry["reward_id"]
        track.append({"points": int(entry["points"]), "reward_id": reward_id,
                      **config["rewards"][reward_id],
                      "claimed": own["season_points"] >= int(entry["points"])})
    used = rewards.bot_matches_on_day(conn, player_id, now)
    limit = int(config["bot_daily_reward_limit"])
    state = seasons._state(conn, season["id"])
    return {
        "server_time": now,
        "season": {"id": season["id"], "name": season["name"],
                   "start_at": season["start_at"], "end_at": season["end_at"],
                   "status": state.get("status", "open"),
                   "closed_at": state.get("closed_at"),
                   "medal_min_players": int(season["medal_min_players"]),
                   "medals": season["medals"]},
        "own": own, "track": track,
        "next_reward": next((item for item in track if not item["claimed"]), None),
        "quests": seasons.quest_overview(conn, player_id, season["id"], now, config),
        "bot_rewards": {"limit": limit, "used": used, "remaining": max(0, limit - used)},
        "leagues": config["leagues"],
    }


def leaderboard(conn: sqlite3.Connection, player_id: str, config: dict, msg: dict,
                now: float) -> dict:
    season = require_season(config, msg.get("season_id"), now)
    if season is None:
        return {"season_id": None, "rows": [], "next_cursor": None, "total": 0,
                "own": None, "neighbors": []}
    cursor, limit = _page(msg.get("cursor", 0), msg.get("limit"), default_limit=50)
    league = msg.get("league")
    if league is not None and league not in {item["id"] for item in config["leagues"]}:
        raise ProfileError("unknown_league", "неизвестная лига")
    query = msg.get("query")
    if query is not None and (not isinstance(query, str) or len(query) > 80):
        raise ProfileError("bad_query", "поисковый запрос должен быть строкой до 80 символов")
    return seasons.leaderboard(conn, config, season["id"], player_id=player_id,
                               cursor=cursor, limit=limit, league=league, query=query)


def achievement_overview(conn: sqlite3.Connection, player_id: str, config: dict) -> dict:
    pins = {slot: achievement_id for slot, achievement_id in conn.execute(
        "SELECT slot, achievement_id FROM achievement_pins WHERE player_id = ?", (player_id,))}
    return {"catalog_version": config["rules_version"],
            "items": achievements.list_achievements(conn, player_id, config),
            "pins": pins}


def pin_achievement(conn: sqlite3.Connection, player_id: str, achievement_id: str,
                    slot: int, config: dict) -> dict:
    if achievement_id not in {item["id"] for item in config["achievements"]}:
        raise ProfileError("unknown_achievement", "неизвестное достижение")
    if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot <= 2:
        raise ProfileError("bad_pin_slot", "слот закрепления должен быть 0, 1 или 2")
    with conn:
        conn.execute("DELETE FROM achievement_pins WHERE player_id = ? AND achievement_id = ?",
                     (player_id, achievement_id))
        conn.execute(
            "INSERT INTO achievement_pins(player_id, slot, achievement_id) VALUES (?, ?, ?)"
            " ON CONFLICT(player_id, slot) DO UPDATE SET achievement_id = excluded.achievement_id",
            (player_id, slot, achievement_id))
    return {"slot": slot, "achievement_id": achievement_id}


def unpin_achievement(conn: sqlite3.Connection, player_id: str, slot: int) -> dict:
    if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot <= 2:
        raise ProfileError("bad_pin_slot", "слот закрепления должен быть 0, 1 или 2")
    with conn:
        conn.execute("DELETE FROM achievement_pins WHERE player_id = ? AND slot = ?",
                     (player_id, slot))
    return {"slot": slot, "achievement_id": None}


def history(conn: sqlite3.Connection, player_id: str, msg: dict) -> dict:
    cursor, limit = _page(msg.get("cursor", 0), msg.get("limit"), default_limit=20)
    total = conn.execute(
        "SELECT COUNT(*) FROM participant_results WHERE player_id = ?", (player_id,)).fetchone()[0]
    rows = conn.execute(
        "SELECT pr.match_id, pr.response, pm.mode, pm.season_id, pm.started_at,"
        " pm.finished_at, pm.reason, pm.player0, pm.player1"
        " FROM participant_results AS pr JOIN progression_matches AS pm"
        " ON pm.match_id = pr.match_id WHERE pr.player_id = ?"
        " ORDER BY pm.finished_at DESC, pr.match_id DESC LIMIT ? OFFSET ?",
        (player_id, limit + 1, cursor)).fetchall()
    items = []
    for match_id, raw, mode, season_id, started_at, finished_at, reason, player0, player1 in rows[:limit]:
        saved = json.loads(raw)
        personal = saved["personal"]
        opponent_id = player1 if player0 == player_id else player0
        opponent = conn.execute(
            "SELECT public_id, public_name FROM profile_progress WHERE player_id = ?",
            (opponent_id,)).fetchone()
        public = ({"public_id": "bot", "public_name": "Серверный бот"} if opponent_id == "bot"
                  else {"public_id": opponent[0], "public_name": opponent[1]} if opponent
                  else {"public_id": None, "public_name": "Игрок"})
        items.append({"match_id": match_id, "calculation_id": f"result:{match_id}:{player_id}",
                      "mode": mode, "season_id": season_id, "started_at": started_at,
                      "finished_at": finished_at, "reason": reason, "opponent": public,
                      "progression": personal})
    return {"rows": items, "next_cursor": cursor + limit if len(rows) > limit else None,
            "total": total}


def notifications(conn: sqlite3.Connection, player_id: str, cursor=0, limit=20) -> dict:
    cursor, limit = _page(cursor, limit, default_limit=20)
    rows = conn.execute(
        "SELECT notification_id, match_id, payload, created_at FROM notifications"
        " WHERE player_id = ? AND acked_at IS NULL ORDER BY created_at, notification_id"
        " LIMIT ? OFFSET ?", (player_id, limit + 1, cursor)).fetchall()
    items = [{"notification_id": notification_id, "match_id": match_id,
              "payload": json.loads(payload), "created_at": created_at}
             for notification_id, match_id, payload, created_at in rows[:limit]]
    return {"rows": items, "next_cursor": cursor + limit if len(rows) > limit else None}


def acknowledge(conn: sqlite3.Connection, player_id: str, notification_ids, now: float) -> dict:
    if (not isinstance(notification_ids, list) or not notification_ids
            or len(notification_ids) > 100
            or any(not isinstance(item, str) or not item for item in notification_ids)
            or len(set(notification_ids)) != len(notification_ids)):
        raise ProfileError("bad_notification_ids", "нужен список до 100 уникальных ID")
    placeholders = ",".join("?" for _ in notification_ids)
    found = {row[0] for row in conn.execute(
        f"SELECT notification_id FROM notifications WHERE player_id = ?"
        f" AND notification_id IN ({placeholders})", (player_id, *notification_ids))}
    if found != set(notification_ids):
        raise ProfileError("unknown_notification", "уведомление не найдено")
    with conn:
        conn.execute(
            f"UPDATE notifications SET acked_at = ? WHERE player_id = ?"
            f" AND notification_id IN ({placeholders}) AND acked_at IS NULL",
            (now, player_id, *notification_ids))
    return {"acked": list(notification_ids)}
