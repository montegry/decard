# -*- coding: utf-8 -*-
"""Exactly-once журнал результатов матчей и их влияния на рейтинг."""
from __future__ import annotations

import json
import sqlite3
import time

from . import alpha_stats, ratings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS match_results (
    match_id    TEXT PRIMARY KEY,
    player0     TEXT NOT NULL,
    player1     TEXT NOT NULL,
    winner      INTEGER,
    score0      REAL NOT NULL,
    response    TEXT NOT NULL,
    finished_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS server_state (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL
);
"""


def init_match_results(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)
    conn.commit()


def sync_match_counter(conn: sqlite3.Connection, active_ids=()) -> None:
    """Поднять persistent counter над всей известной историей и snapshots."""
    ids = [str(value) for value in active_ids]
    ids.extend(row[0] for row in conn.execute("SELECT match_id FROM match_results"))
    ids.extend(row[0] for row in conn.execute("SELECT match_id FROM alpha_matches"))
    numeric = []
    for value in ids:
        try:
            numeric.append(int(value))
        except (TypeError, ValueError):
            pass
    required = max(numeric, default=0) + 1
    with conn:
        row = conn.execute(
            "SELECT value FROM server_state WHERE key = 'next_match_id'").fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO server_state(key, value) VALUES ('next_match_id', ?)",
                (str(required),))
        elif int(row[0]) < required:
            conn.execute(
                "UPDATE server_state SET value = ? WHERE key = 'next_match_id'",
                (str(required),))


def reserve_match_id(conn: sqlite3.Connection) -> str:
    """Атомарно выделить ID; пропуски после сбоя допустимы, reuse — нет."""
    with conn:
        row = conn.execute(
            "SELECT value FROM server_state WHERE key = 'next_match_id'").fetchone()
        value = int(row[0]) if row is not None else 1
        conn.execute(
            "INSERT OR REPLACE INTO server_state(key, value)"
            " VALUES ('next_match_id', ?)", (str(value + 1),))
    return str(value)


def record_result(conn: sqlite3.Connection, match_id: str,
                  player_ids: tuple[str, str], winner: int | None,
                  score0: float, finished_at: float | None = None,
                  *, commit: bool = True, rated: bool = True) -> dict:
    """Записать результат, статистику и Elo одной транзакцией не более раза.

    Повтор с тем же игровым результатом возвращает сохранённый ответ. Тот же id
    с другими участниками или исходом отклоняется: это признак reuse match_id.
    ``commit=False`` позволяет включить операцию во внешнюю транзакцию финала.
    """
    from contextlib import nullcontext

    a, b = player_ids
    expected = (a, b, winner, float(score0))
    with (conn if commit else nullcontext()):
        row = conn.execute(
            "SELECT response, player0, player1, winner, score0"
            " FROM match_results WHERE match_id = ?", (match_id,)).fetchone()
        if row is not None:
            if tuple(row[1:5]) != expected:
                raise ValueError(f"match_id {match_id!r} уже использован для другого результата")
            return json.loads(row[0])

        finished_at = time.time() if finished_at is None else finished_at
        alpha_stats.record_match(conn, match_id, player_ids, winner,
                                 finished_at=finished_at, commit=False)
        if "bot" in (a, b):
            human = b if a == "bot" else a
            pa = ratings.record_game(conn, human, score0 == 1.0, commit=False)
            new_ratings = {human: round(pa["rating"], 1)}
        elif rated:
            new_ratings = ratings.apply_elo(conn, a, b, score0, commit=False)
        else:
            new_ratings = {}
            for seat, player_id in enumerate((a, b)):
                won = (winner is not None and winner == seat)
                player = ratings.record_game(conn, player_id, won, commit=False)
                new_ratings[player_id] = round(player["rating"], 1)
        stats = {}
        for pid in (a, b):
            if pid == "bot":
                continue
            p = ratings.get_or_create_player(conn, pid, pid, commit=False)
            stats[pid] = {"rating": round(p["rating"], 1),
                          "games": p["games"], "wins": p["wins"]}
        response = {"new_ratings": new_ratings, "stats": stats}
        conn.execute(
            "INSERT INTO match_results"
            "(match_id, player0, player1, winner, score0, response, finished_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (match_id, a, b, winner, float(score0),
             json.dumps(response, ensure_ascii=False, sort_keys=True), finished_at))
    return response


def player_history(conn: sqlite3.Connection, player_id: str, limit: int = 8) -> dict:
    """Публичная история одного игрока без внутреннего response и чужих записей.

    W/L/D считаются только по durable match_results. Общий players.games может
    включать более ранние партии и поэтому намеренно сюда не подмешивается.
    """
    limit = max(1, min(20, int(limit)))
    rows = conn.execute(
        "SELECT match_id, player0, player1, winner, finished_at"
        " FROM match_results WHERE player0 = ? OR player1 = ?"
        " ORDER BY finished_at DESC, rowid DESC", (player_id, player_id)).fetchall()
    matches = []
    record = {"games": len(rows), "wins": 0, "losses": 0, "draws": 0}
    for match_id, player0, player1, winner, finished_at in rows:
        seat = 0 if player0 == player_id else 1
        opponent = player1 if seat == 0 else player0
        result = "draw" if winner is None else ("win" if winner == seat else "loss")
        record[{"win": "wins", "loss": "losses", "draw": "draws"}[result]] += 1
        if len(matches) < limit:
            matches.append({
                "match_id": match_id, "opponent": opponent,
                "mode": "bot" if "bot" in (player0, player1) else "pvp",
                "result": result, "finished_at": finished_at,
            })
    return {"record": record, "matches": matches}
