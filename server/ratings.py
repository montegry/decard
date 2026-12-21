# -*- coding: utf-8 -*-
"""Рейтинги игроков: таблица players в SQLite + Elo (ADR-0005 §5)."""
from __future__ import annotations

import sqlite3
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

START_RATING = 1000.0
ELO_K = 32.0


def display_elo(value: float) -> int:
    """Ближайшее целое, половины вверх; внутренний REAL не округляется."""
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


_SCHEMA = """
CREATE TABLE IF NOT EXISTS players (
    player_id TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    rating    REAL NOT NULL DEFAULT 1000.0,
    games     INTEGER NOT NULL DEFAULT 0,
    wins      INTEGER NOT NULL DEFAULT 0
);
"""


def init_ratings(conn: sqlite3.Connection) -> None:
    conn.execute(_SCHEMA)
    conn.commit()


def get_or_create_player(conn: sqlite3.Connection, player_id: str, name: str,
                         *, commit: bool = True) -> dict:
    row = conn.execute(
        "SELECT player_id, name, rating, games, wins FROM players WHERE player_id = ?",
        (player_id,),
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO players (player_id, name) VALUES (?, ?)", (player_id, name))
        if commit:
            conn.commit()
        return {"player_id": player_id, "name": name,
                "rating": START_RATING, "games": 0, "wins": 0}
    return {"player_id": row[0], "name": row[1],
            "rating": row[2], "games": row[3], "wins": row[4]}


def elo_expectation(ra: float, rb: float) -> float:
    return 1.0 / (1.0 + 10.0 ** ((rb - ra) / 400.0))


def record_game(conn: sqlite3.Connection, player_id: str, win: bool,
                *, commit: bool = True) -> dict:
    """Учесть партию без изменения рейтинга (игры против бота)."""
    get_or_create_player(conn, player_id, player_id, commit=False)
    conn.execute(
        "UPDATE players SET games = games + 1, wins = wins + ? WHERE player_id = ?",
        (1 if win else 0, player_id))
    if commit:
        conn.commit()
    return get_or_create_player(conn, player_id, player_id, commit=False)


def apply_elo(
    conn: sqlite3.Connection, a_id: str, b_id: str, score_a: float,
    *, commit: bool = True
) -> dict:
    """score_a: 1.0 победа a, 0.5 ничья, 0.0 поражение. Возвращает новые рейтинги."""
    a = get_or_create_player(conn, a_id, a_id, commit=False)
    b = get_or_create_player(conn, b_id, b_id, commit=False)
    ea = elo_expectation(a["rating"], b["rating"])
    new_a = a["rating"] + ELO_K * (score_a - ea)
    new_b = b["rating"] + ELO_K * ((1.0 - score_a) - (1.0 - ea))
    conn.execute(
        "UPDATE players SET rating = ?, games = games + 1, wins = wins + ? WHERE player_id = ?",
        (new_a, 1 if score_a == 1.0 else 0, a_id))
    conn.execute(
        "UPDATE players SET rating = ?, games = games + 1, wins = wins + ? WHERE player_id = ?",
        (new_b, 1 if score_a == 0.0 else 0, b_id))
    if commit:
        conn.commit()
    return {a_id: round(new_a, 1), b_id: round(new_b, 1)}
