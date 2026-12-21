# -*- coding: utf-8 -*-
"""Сезонные задания, шкала, таблица и идемпотентное закрытие сезона."""
from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timezone

from . import ranked, rewards


def _season(config: dict, season_id: str) -> dict:
    return next(season for season in config["seasons"] if season["id"] == season_id)


def quest_time(config: dict, season_id: str, finished_at: float) -> float:
    """Переходный матч относится к последней секунде сезона его старта."""
    season = _season(config, season_id)
    return min(finished_at, ranked._utc_timestamp(season["end_at"]) - 1.0)


def period_key(timestamp: float, period: str) -> str:
    value = datetime.fromtimestamp(timestamp, timezone.utc)
    if period == "day":
        return value.date().isoformat()
    monday = value.date().fromordinal(value.date().toordinal() - value.weekday())
    return monday.isoformat()


def _counter(conn: sqlite3.Connection, player_id: str, scope: str, period: str,
             counter: str, increment: int = 0) -> int:
    row = conn.execute(
        "SELECT value FROM progress_counters WHERE player_id = ? AND scope = ?"
        " AND period = ? AND counter = ?", (player_id, scope, period, counter)).fetchone()
    value = (int(row[0]) if row else 0) + increment
    conn.execute(
        "INSERT INTO progress_counters(player_id, scope, period, counter, value)"
        " VALUES (?, ?, ?, ?, ?) ON CONFLICT(player_id, scope, period, counter)"
        " DO UPDATE SET value = excluded.value",
        (player_id, scope, period, counter, value))
    return value


def apply_quests(conn: sqlite3.Connection, player_id: str, season_id: str | None,
                 mode: str, result: str, credited: bool, fact: dict | None,
                 finished_at: float, config: dict) -> list[dict]:
    if not credited or not season_id:
        return []
    fact = fact or {}
    complete = bool(fact.get("history_complete"))
    arena = mode in {"rated_pvp", "casual_pvp"}
    practice = arena or mode == "server_bot"
    timestamp = quest_time(config, season_id, finished_at)
    completed = []
    for quest in config["quests"]:
        period = period_key(timestamp, quest["period"])
        scoped_period = f"{season_id}:{period}"
        condition = quest["condition"]
        increment = 0
        progress = 0
        if condition == "practice_matches":
            increment = int(practice)
        elif condition == "arena_matches":
            increment = int(arena)
        elif condition == "arena_wins":
            increment = int(arena and result == "win")
        elif condition == "cards_played":
            increment = int(fact.get("cards_played", 0)) if complete and practice else 0
        if condition == "cards_each_type":
            types = fact.get("cards_by_type", {}) if complete and practice else {}
            values = [_counter(conn, player_id, "quest", scoped_period,
                               f"card_type:{kind}", int(types.get(kind, 0)))
                      for kind in ("model", "mcp", "subagent", "skill")]
            progress = min(values)
        else:
            progress = _counter(conn, player_id, "quest", scoped_period,
                                condition, increment)
        if progress < int(quest["target"]):
            continue
        source = f"quest:{quest['id']}"
        if not rewards._ledger_insert(
                conn, player_id, source, scoped_period, "season_points", "quest_points",
                int(quest["season_points"]), finished_at,
                {"season_id": season_id, "period": period}):
            continue
        conn.execute(
            "INSERT OR IGNORE INTO season_players(player_id, season_id) VALUES (?, ?)",
            (player_id, season_id))
        conn.execute(
            "UPDATE season_players SET season_points = season_points + ?"
            " WHERE player_id = ? AND season_id = ?",
            (quest["season_points"], player_id, season_id))
        completed.append({"quest_id": quest["id"], "period": period,
                          "season_points": int(quest["season_points"])})
    return completed


def apply_season_track(conn: sqlite3.Connection, player_id: str, season_id: str | None,
                       previous_points: int, config: dict, granted_at: float) -> list[dict]:
    if not season_id:
        return []
    row = conn.execute(
        "SELECT season_points FROM season_players WHERE player_id = ? AND season_id = ?",
        (player_id, season_id)).fetchone()
    current = int(row[0]) if row else 0
    unlocked = []
    for entry in _season(config, season_id)["rewards"]:
        if previous_points < int(entry["points"]) <= current:
            item = rewards.grant_item(
                conn, player_id, entry["reward_id"], source="season_track",
                period=season_id, config=config, granted_at=granted_at,
                payload={"season_id": season_id, "points": entry["points"]})
            if item is not None:
                unlocked.append(item)
    return unlocked


def quest_overview(conn: sqlite3.Connection, player_id: str, season_id: str,
                   now: float, config: dict) -> list[dict]:
    timestamp = quest_time(config, season_id, now)
    result = []
    for quest in config["quests"]:
        period = period_key(timestamp, quest["period"])
        scoped = f"{season_id}:{period}"
        if quest["condition"] == "cards_each_type":
            type_progress = {kind: _counter(conn, player_id, "quest", scoped,
                                            f"card_type:{kind}")
                             for kind in ("model", "mcp", "subagent", "skill")}
            progress = min(type_progress.values())
        else:
            type_progress = None
            progress = _counter(conn, player_id, "quest", scoped, quest["condition"])
        claimed = conn.execute(
            "SELECT 1 FROM grant_ledger WHERE player_id = ? AND source = ?"
            " AND period = ? AND item_id = 'season_points'",
            (player_id, f"quest:{quest['id']}", scoped)).fetchone() is not None
        result.append({**quest, "period_key": period, "progress": progress,
                       "type_progress": type_progress, "claimed": claimed})
    return result


def _public_rows(conn: sqlite3.Connection, config: dict, season_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT sp.player_id, sp.last_elo, sp.last_display, sp.games, sp.wins,"
        " sp.rating_changed_at, sp.finalized_place, pp.public_id, pp.public_name"
        " FROM season_players AS sp JOIN profile_progress AS pp ON pp.player_id = sp.player_id"
        " WHERE sp.season_id = ? AND sp.qualified = 1", (season_id,)).fetchall()
    values = []
    for (player_id, elo, display, games, wins, changed, place,
         public_id, public_name) in rows:
        values.append({
            "player_id": player_id, "public_id": public_id, "public_name": public_name,
            "elo": float(elo), "display_elo": int(display), "games": int(games),
            "wins": int(wins), "rating_changed_at": float(changed),
            "finalized_place": place,
            "league": ranked.league_for(config, int(display))["id"],
            "winrate": (int(wins) / int(games)) if games else None,
        })
    values.sort(key=lambda row: (-row["elo"], -row["wins"], row["rating_changed_at"],
                                 row["public_id"]))
    for index, row in enumerate(values, 1):
        row["place"] = int(row["finalized_place"] or index)
    return values


def leaderboard(conn: sqlite3.Connection, config: dict, season_id: str, *,
                player_id: str | None = None, cursor: int = 0, limit: int = 50,
                league: str | None = None, query: str | None = None) -> dict:
    """Места вычисляются до фильтров; текущий глобальный players.rating не читается."""
    rows = _public_rows(conn, config, season_id)
    cursor = max(0, int(cursor))
    limit = max(1, min(50, int(limit)))
    filtered = [row for row in rows
                if (league is None or row["league"] == league)
                and (not query or query.casefold() in row["public_name"].casefold()
                     or query.casefold() in row["public_id"].casefold())]
    own = next((row for row in rows if row["player_id"] == player_id), None)
    neighbors = []
    if own is not None:
        index = rows.index(own)
        neighbors = rows[max(0, index - 2):index + 3]

    def public(row):
        return {key: value for key, value in row.items() if key != "player_id"}

    return {"season_id": season_id, "rows": [public(row) for row in filtered[cursor:cursor + limit]],
            "next_cursor": cursor + limit if cursor + limit < len(filtered) else None,
            "total": len(filtered), "own": public(own) if own else None,
            "neighbors": [public(row) for row in neighbors],
            "tie_rule": "exact_elo_desc,wins_desc,rating_changed_at_asc,public_id_asc"}


def _state(conn: sqlite3.Connection, season_id: str) -> dict:
    row = conn.execute("SELECT value FROM server_state WHERE key = ?",
                       (f"season:{season_id}",)).fetchone()
    return json.loads(row[0]) if row else {"status": "open"}


def _save_state(conn: sqlite3.Connection, season_id: str, state: dict) -> None:
    conn.execute("INSERT OR REPLACE INTO server_state(key, value) VALUES (?, ?)",
                 (f"season:{season_id}", json.dumps(state, sort_keys=True)))


def begin_close(conn: sqlite3.Connection, config: dict, now: float) -> list[str]:
    """Идемпотентно перевести истёкшие сезоны в closing; вызывается и после рестарта."""
    closing = []
    with conn:
        for season in config["seasons"]:
            if now < ranked._utc_timestamp(season["end_at"]):
                continue
            state = _state(conn, season["id"])
            if state["status"] == "open":
                state = {"status": "closing", "closing_started_at": now}
                _save_state(conn, season["id"], state)
            closing.append(season["id"])
    return closing


def active_matches(conn: sqlite3.Connection, season_id: str) -> list[tuple]:
    return conn.execute(
        "SELECT match_id, player0, player1, mode, started_at, rules_version"
        " FROM progression_matches WHERE season_id = ? AND status IN ('pending', 'active')",
        (season_id,)).fetchall()


def finalize_season(conn: sqlite3.Connection, config: dict, season_id: str,
                    finished_at: float | None = None) -> dict:
    """Один раз закрыть таблицу и выдать рамку пика/медали, включая offline."""
    finished_at = time.time() if finished_at is None else finished_at
    conn.execute("BEGIN IMMEDIATE")
    try:
        state = _state(conn, season_id)
        if state.get("finalized_at") is not None:
            conn.commit()
            return state
        if active_matches(conn, season_id):
            raise ValueError("сезон нельзя закрыть при активных матчах")
        rows = _public_rows(conn, config, season_id)
        qualified = len(rows)
        for place, row in enumerate(rows, 1):
            conn.execute(
                "UPDATE season_players SET finalized_place = ?"
                " WHERE player_id = ? AND season_id = ?",
                (place, row["player_id"], season_id))
        for row in rows:
            player_id = row["player_id"]
            peak = conn.execute(
                "SELECT peak_league FROM season_players WHERE player_id = ? AND season_id = ?",
                (player_id, season_id)).fetchone()[0]
            league = next(item for item in config["leagues"] if item["id"] == peak)
            rewards.grant_item(conn, player_id, league["reward_id"],
                               source=f"season:{season_id}:league", period=season_id,
                               config=config, granted_at=finished_at)
            if qualified >= int(_season(config, season_id)["medal_min_players"]):
                medal = next((item for item in _season(config, season_id)["medals"]
                              if item["place"] == row["place"]), None)
                if medal:
                    rewards.grant_item(conn, player_id, medal["reward_id"],
                                       source=f"season:{season_id}:medal", period=season_id,
                                       config=config, granted_at=finished_at)
            payload = {"type": "season_closed", "season_id": season_id,
                       "place": row["place"], "peak_league": peak}
            conn.execute(
                "INSERT OR IGNORE INTO notifications"
                "(notification_id, player_id, payload, created_at) VALUES (?, ?, ?, ?)",
                (f"season:{season_id}:closed", player_id, json.dumps(payload), finished_at))
        state = {**state, "status": "closed", "closed_at": finished_at,
                 "finalized_at": finished_at, "qualified_players": qualified}
        _save_state(conn, season_id, state)
        conn.commit()
        return state
    except Exception:
        conn.rollback()
        raise
