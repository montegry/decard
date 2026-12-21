# -*- coding: utf-8 -*-
"""Чистые правила отображения Elo, лиг, сезонов и окон подбора."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from . import ratings


def league_for(config: dict, display_rating: int) -> dict:
    """Лига определяется только уже округлённым серверным рейтингом."""
    leagues = config["leagues"]
    return next(league for league in reversed(leagues)
                if display_rating >= league["min_rating"])


def league_rank(config: dict, league_id: str | None) -> int:
    if league_id is None:
        return -1
    return next((index for index, league in enumerate(config["leagues"])
                 if league["id"] == league_id), -1)


def _utc_timestamp(value: str) -> float:
    return datetime.fromisoformat(value[:-1] + "+00:00").astimezone(
        timezone.utc).timestamp()


def season_at(config: dict, timestamp: float) -> dict | None:
    """Сезон старта: интервал включает начало и исключает конец."""
    for season in config["seasons"]:
        if _utc_timestamp(season["start_at"]) <= timestamp < _utc_timestamp(season["end_at"]):
            return season
    return None


def matchmaking_window(config: dict, since: float, now: float) -> float:
    """Окно вычисляется от исходного времени входа, а не от прошлого tick."""
    rules = config["matchmaking"]
    elapsed = max(0.0, now - since)
    steps = int(elapsed // rules["tick_seconds"])
    return min(float(rules["window_max"]),
               float(rules["initial_window"]) + steps * float(rules["window_step"]))


def update_season_result(conn: sqlite3.Connection, player_id: str, season_id: str,
                         previous_elo: float, new_elo: float, result: str,
                         finished_at: float, config: dict,
                         rewarded: bool = True) -> dict:
    """Обновить сезонные W/L/D, калибровку, серию и пик внешней транзакции."""
    row = conn.execute(
        "SELECT games, wins, losses, draws, peak_league, current_streak, best_streak"
        " FROM season_players WHERE player_id = ? AND season_id = ?",
        (player_id, season_id)).fetchone()
    games, wins, losses, draws, peak, streak, best = row or (0, 0, 0, 0, None, 0, 0)
    games += 1
    wins += int(result == "win")
    losses += int(result == "loss")
    draws += int(result == "draw")
    streak = streak + 1 if result == "win" and rewarded else 0
    best = max(best, streak)

    required = int(config["rating"]["calibration_games"])
    qualified = games >= required
    display = ratings.display_elo(new_elo)
    league = league_for(config, display)["id"] if qualified else None
    # До квалификации стартовый и промежуточный рейтинг не становятся пиком.
    if qualified and league_rank(config, league) > league_rank(config, peak):
        peak = league
    previous_qualified = games - 1 >= required
    previous_league = (league_for(config, ratings.display_elo(previous_elo))["id"]
                       if previous_qualified else None)

    conn.execute(
        "INSERT INTO season_players"
        "(player_id, season_id, games, wins, losses, draws, qualified, peak_league,"
        " current_streak, best_streak, last_elo, last_display, rating_changed_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(player_id, season_id) DO UPDATE SET"
        " games = excluded.games, wins = excluded.wins, losses = excluded.losses,"
        " draws = excluded.draws, qualified = excluded.qualified,"
        " peak_league = excluded.peak_league, current_streak = excluded.current_streak,"
        " best_streak = excluded.best_streak, last_elo = excluded.last_elo,"
        " last_display = excluded.last_display,"
        " rating_changed_at = excluded.rating_changed_at",
        (player_id, season_id, games, wins, losses, draws, int(qualified), peak,
         streak, best, new_elo, display, finished_at))
    return {
        "season_id": season_id,
        "calibration_games": min(games, required),
        "calibration_required": required,
        "calibration_complete": qualified,
        "qualified": qualified,
        "previous_league": previous_league,
        "league": league,
        "peak_league": peak,
        "current_streak": streak,
        "best_streak": best,
    }
