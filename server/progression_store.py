# -*- coding: utf-8 -*-
"""Версионируемое хранилище результатов и прогрессии Decard.

Миграции только добавляют структуры. Старые players/accounts/match_results не
перезаписываются; все операции финала выполняются в одной транзакции SQLite.
"""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from . import achievements, match_results, ratings, rewards, seasons

SCHEMA_VERSION = 1

_MIGRATION_1 = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     INTEGER PRIMARY KEY,
    applied_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS progression_matches (
    match_id        TEXT PRIMARY KEY,
    mode            TEXT NOT NULL,
    player0         TEXT NOT NULL,
    player1         TEXT NOT NULL,
    started_at      REAL NOT NULL,
    finished_at     REAL,
    season_id       TEXT,
    rules_version   TEXT NOT NULL,
    reason          TEXT,
    final_state     TEXT,
    status          TEXT NOT NULL,
    created_at      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_progression_matches_pair_time
    ON progression_matches(player0, player1, finished_at);
CREATE INDEX IF NOT EXISTS idx_progression_matches_status
    ON progression_matches(status, finished_at);
CREATE TABLE IF NOT EXISTS participant_results (
    match_id            TEXT NOT NULL REFERENCES progression_matches(match_id),
    player_id           TEXT NOT NULL,
    seat                INTEGER NOT NULL,
    previous_elo        REAL,
    new_elo             REAL,
    previous_display    INTEGER,
    new_display         INTEGER,
    elo_delta           INTEGER,
    xp_delta            INTEGER NOT NULL DEFAULT 0,
    season_points_delta INTEGER NOT NULL DEFAULT 0,
    result              TEXT NOT NULL,
    credited            INTEGER NOT NULL DEFAULT 0,
    facts               TEXT NOT NULL DEFAULT '{}',
    response            TEXT NOT NULL,
    PRIMARY KEY(match_id, player_id)
);
CREATE INDEX IF NOT EXISTS idx_participant_results_player_time
    ON participant_results(player_id, match_id);
CREATE TABLE IF NOT EXISTS profile_progress (
    player_id       TEXT PRIMARY KEY,
    xp_total        INTEGER NOT NULL DEFAULT 0,
    level           INTEGER NOT NULL DEFAULT 1,
    public_id       TEXT NOT NULL UNIQUE,
    public_name     TEXT NOT NULL,
    hide_name       INTEGER NOT NULL DEFAULT 0,
    created_at      REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS mode_stats (
    player_id   TEXT NOT NULL,
    mode        TEXT NOT NULL,
    season_id   TEXT NOT NULL DEFAULT '',
    games       INTEGER NOT NULL DEFAULT 0,
    wins        INTEGER NOT NULL DEFAULT 0,
    losses      INTEGER NOT NULL DEFAULT 0,
    draws       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(player_id, mode, season_id)
);
CREATE TABLE IF NOT EXISTS season_players (
    player_id           TEXT NOT NULL,
    season_id           TEXT NOT NULL,
    games               INTEGER NOT NULL DEFAULT 0,
    wins                INTEGER NOT NULL DEFAULT 0,
    losses              INTEGER NOT NULL DEFAULT 0,
    draws               INTEGER NOT NULL DEFAULT 0,
    season_points       INTEGER NOT NULL DEFAULT 0,
    qualified           INTEGER NOT NULL DEFAULT 0,
    peak_league         TEXT,
    current_streak      INTEGER NOT NULL DEFAULT 0,
    best_streak         INTEGER NOT NULL DEFAULT 0,
    last_elo            REAL,
    last_display        INTEGER,
    rating_changed_at   REAL,
    finalized_place     INTEGER,
    PRIMARY KEY(player_id, season_id)
);
CREATE INDEX IF NOT EXISTS idx_season_players_board
    ON season_players(season_id, qualified, last_elo DESC, wins DESC);
CREATE TABLE IF NOT EXISTS progress_counters (
    player_id   TEXT NOT NULL,
    scope       TEXT NOT NULL,
    period      TEXT NOT NULL,
    counter     TEXT NOT NULL,
    value       INTEGER NOT NULL DEFAULT 0,
    data        TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY(player_id, scope, period, counter)
);
CREATE TABLE IF NOT EXISTS grant_ledger (
    player_id   TEXT NOT NULL,
    source      TEXT NOT NULL,
    period      TEXT NOT NULL,
    item_id     TEXT NOT NULL,
    kind        TEXT NOT NULL,
    amount      INTEGER NOT NULL DEFAULT 0,
    granted_at  REAL NOT NULL,
    payload     TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY(player_id, source, period, item_id)
);
CREATE TABLE IF NOT EXISTS inventory (
    player_id   TEXT NOT NULL,
    item_id     TEXT NOT NULL,
    source      TEXT NOT NULL,
    acquired_at REAL NOT NULL,
    PRIMARY KEY(player_id, item_id)
);
CREATE TABLE IF NOT EXISTS equipment (
    player_id   TEXT NOT NULL,
    slot        TEXT NOT NULL,
    item_id     TEXT NOT NULL,
    PRIMARY KEY(player_id, slot)
);
CREATE TABLE IF NOT EXISTS achievements (
    player_id       TEXT NOT NULL,
    achievement_id  TEXT NOT NULL,
    progress        INTEGER NOT NULL DEFAULT 0,
    opened_at       REAL,
    PRIMARY KEY(player_id, achievement_id)
);
CREATE TABLE IF NOT EXISTS achievement_pins (
    player_id       TEXT NOT NULL,
    slot            INTEGER NOT NULL,
    achievement_id  TEXT NOT NULL,
    PRIMARY KEY(player_id, slot),
    UNIQUE(player_id, achievement_id)
);
CREATE TABLE IF NOT EXISTS notifications (
    notification_id TEXT NOT NULL,
    player_id       TEXT NOT NULL,
    match_id        TEXT,
    payload         TEXT NOT NULL,
    created_at      REAL NOT NULL,
    acked_at        REAL,
    PRIMARY KEY(player_id, notification_id)
);
CREATE INDEX IF NOT EXISTS idx_notifications_unread
    ON notifications(player_id, acked_at, created_at);
"""


def migrate_database(conn: sqlite3.Connection, *, now: float | None = None) -> list[int]:
    """Применить недостающие миграции; повторный запуск ничего не меняет."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations"
        " (version INTEGER PRIMARY KEY, applied_at REAL NOT NULL)")
    applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    done = []
    if 1 not in applied:
        conn.executescript(_MIGRATION_1)
        conn.execute("INSERT INTO schema_migrations(version, applied_at) VALUES (1, ?)",
                     (time.time() if now is None else now,))
        done.append(1)
    conn.commit()
    return done


def create_backup(db_path: str | Path, backup_path: str | Path) -> Path:
    """Согласованная SQLite-копия без изменения исходной БД."""
    source_path, target_path = Path(db_path), Path(backup_path)
    if source_path.resolve() == target_path.resolve():
        raise ValueError("резервная копия должна быть отдельным файлом")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(source_path))) as source, closing(
            sqlite3.connect(str(target_path))) as target:
        source.backup(target)
        check = target.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise sqlite3.DatabaseError(f"повреждённая резервная копия: {check}")
    return target_path


def restore_backup(backup_path: str | Path, db_path: str | Path) -> Path:
    """Восстановить копию в отдельный/подготовленный путь без удаления источника."""
    backup, target_path = Path(backup_path), Path(db_path)
    if backup.resolve() == target_path.resolve():
        raise ValueError("нельзя восстанавливать файл сам в себя")
    if not backup.is_file():
        raise FileNotFoundError(backup)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(backup))) as source, closing(
            sqlite3.connect(str(target_path))) as target:
        source.backup(target)
        check = target.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise sqlite3.DatabaseError(f"повреждённое восстановление: {check}")
    return target_path


def migrate_path(db_path: str | Path, backup_dir: str | Path | None = None,
                 *, now: float | None = None) -> Path | None:
    """Перед первой миграцией существующего файла создать проверенный backup."""
    path = Path(db_path)
    backup = None
    if path.is_file():
        with closing(sqlite3.connect(str(path))) as conn:
            row = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table'"
                " AND name = 'schema_migrations'").fetchone()
            applied = set()
            if row is not None:
                applied = {value[0] for value in conn.execute(
                    "SELECT version FROM schema_migrations")}
        if 1 not in applied:
            directory = Path(backup_dir) if backup_dir else path.parent / "backups"
            stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime(now))
            candidate = directory / f"{path.stem}-before-progression-v1-{stamp}.db"
            suffix = 0
            while candidate.exists():
                suffix += 1
                candidate = directory / (
                    f"{path.stem}-before-progression-v1-{stamp}-{suffix}.db")
            backup = create_backup(path, candidate)
    with closing(sqlite3.connect(str(path))) as conn:
        migrate_database(conn, now=now)
    return backup


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def ensure_profile(conn: sqlite3.Connection, player_id: str, *,
                   now: float | None = None) -> None:
    """Создать только производный профиль; players и account остаются прежними."""
    import hashlib
    public_id = hashlib.sha256(player_id.encode("utf-8")).hexdigest()[:16]
    conn.execute(
        "INSERT OR IGNORE INTO profile_progress"
        "(player_id, public_id, public_name, created_at) VALUES (?, ?, ?, ?)",
        (player_id, public_id, f"Игрок-{public_id[:6]}",
         time.time() if now is None else now))
    for slot, item_id in (("title", "title_default"),
                          ("avatar_frame", "frame_default"),
                          ("card_back", "back_default"),
                          ("badge", "badge_default")):
        conn.execute(
            "INSERT OR IGNORE INTO inventory(player_id, item_id, source, acquired_at)"
            " VALUES (?, ?, 'default', ?)",
            (player_id, item_id, time.time() if now is None else now))
        conn.execute(
            "INSERT OR IGNORE INTO equipment(player_id, slot, item_id) VALUES (?, ?, ?)",
            (player_id, slot, item_id))


def start_match(conn: sqlite3.Connection, match_id: str,
                player_ids: tuple[str, str], *, mode: str, season_id: str | None,
                rules_version: str, started_at: float | None = None,
                ready: bool = True) -> None:
    """Зафиксировать метаданные до первого Intent; pending ещё не начал рейтинг."""
    started_at = time.time() if started_at is None else started_at
    with conn:
        conn.execute(
            "INSERT INTO progression_matches"
            "(match_id, mode, player0, player1, started_at, season_id, rules_version,"
            " status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (match_id, mode, player_ids[0], player_ids[1], started_at,
             season_id, rules_version, "active" if ready else "pending", started_at))
        for player_id in player_ids:
            if player_id != "bot":
                ensure_profile(conn, player_id, now=started_at)


def mark_match_started(conn: sqlite3.Connection, match_id: str,
                       started_at: float | None = None) -> None:
    """Старт наступает после подтверждения готовности обоих клиентов."""
    started_at = time.time() if started_at is None else started_at
    with conn:
        cursor = conn.execute(
            "UPDATE progression_matches SET started_at = ?, status = 'active'"
            " WHERE match_id = ? AND status = 'pending'", (started_at, match_id))
        if cursor.rowcount != 1:
            row = conn.execute(
                "SELECT status FROM progression_matches WHERE match_id = ?",
                (match_id,)).fetchone()
            if row is None or row[0] != "active":
                raise ValueError(f"матч {match_id!r} нельзя перевести в active")


def _participant_response(base: dict, player_id: str, previous: float | None,
                          new: float | None, result: str,
                          ranked_result: dict | None = None) -> dict:
    previous_display = None if previous is None else ratings.display_elo(previous)
    new_display = None if new is None else ratings.display_elo(new)
    return {
        "new_ratings": base["new_ratings"], "stats": base["stats"],
        "personal": {
            "player_id": player_id, "result": result,
            "rating_before": previous, "rating_after": new,
            "previous_display": previous_display, "new_display": new_display,
            "elo_delta": (None if previous_display is None or new_display is None
                          else new_display - previous_display),
            "xp_delta": 0, "season_points_delta": 0, "unlocked": [],
            "ranked": ranked_result,
        },
    }


def finalize_match(conn: sqlite3.Connection, match_id: str,
                   player_ids: tuple[str, str], winner: int | None, score0: float,
                   *, mode: str | None = None, started_at: float | None = None,
                   finished_at: float | None = None, season_id: str | None = None,
                   rules_version: str = "legacy", reason: str = "lethal_or_limit",
                   final_state: dict | None = None, facts: dict | None = None,
                   progression_enabled: bool = False, config: dict | None = None,
                   reward_eligible: dict[str, bool] | None = None) -> dict:
    """Единый exactly-once финал. Возвращает base response и personal results.

    Все таблицы, включая прежний match_results и рейтинг, фиксируются одним
    BEGIN IMMEDIATE. Повтор не изменяет счётчики и возвращает сохранённые ответы.
    """
    finished_at = time.time() if finished_at is None else finished_at
    started_at = finished_at if started_at is None else started_at
    mode = mode or ("server_bot" if "bot" in player_ids else "rated_pvp")
    conn.execute("BEGIN IMMEDIATE")
    try:
        existing = conn.execute(
            "SELECT mode, player0, player1, started_at, season_id, rules_version, status"
            " FROM progression_matches WHERE match_id = ?", (match_id,)).fetchone()
        if existing is not None:
            if (existing[1], existing[2]) != player_ids:
                raise ValueError(f"match_id {match_id!r} уже использован другими игроками")
            mode, started_at, season_id, rules_version = (
                existing[0], existing[3], existing[4], existing[5])
            if existing[6] == "cancelled":
                raise ValueError(f"матч {match_id!r} уже аннулирован")
            if existing[6] == "finished":
                rows = conn.execute(
                    "SELECT player_id, response FROM participant_results WHERE match_id = ?",
                    (match_id,)).fetchall()
                personal = {pid: json.loads(response) for pid, response in rows}
                base_row = conn.execute(
                    "SELECT response, player0, player1, winner, score0"
                    " FROM match_results WHERE match_id = ?", (match_id,)).fetchone()
                if base_row is None or len(personal) != sum(pid != "bot" for pid in player_ids):
                    raise sqlite3.DatabaseError("неполный сохранённый финал матча")
                if tuple(base_row[1:5]) != (player_ids[0], player_ids[1], winner, float(score0)):
                    raise ValueError(f"match_id {match_id!r} уже использован для другого результата")
                base = json.loads(base_row[0])
                conn.commit()
                return {"new_ratings": base["new_ratings"], "stats": base["stats"],
                        "personal": {pid: value["personal"] for pid, value in personal.items()}}

        legacy_result = existing is None and conn.execute(
            "SELECT 1 FROM match_results WHERE match_id = ?", (match_id,)).fetchone() is not None
        if legacy_result:
            # Старый durable итог архивируется, но никогда не считается заново.
            mode, rules_version = "legacy", "legacy"
        previous = {}
        for player_id in player_ids:
            if player_id == "bot":
                continue
            ensure_profile(conn, player_id, now=finished_at)
            player = ratings.get_or_create_player(conn, player_id, player_id, commit=False)
            previous[player_id] = None if legacy_result else float(player["rating"])

        if progression_enabled and config is None:
            from . import progression_config
            config = progression_config.load_progression()
        base = match_results.record_result(
            conn, match_id, player_ids, winner, score0,
            finished_at=finished_at, commit=False, rated=(mode == "rated_pvp"))
        if existing is None:
            conn.execute(
                "INSERT INTO progression_matches"
                "(match_id, mode, player0, player1, started_at, finished_at, season_id,"
                " rules_version, reason, final_state, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'finished', ?)",
                (match_id, mode, player_ids[0], player_ids[1], started_at, finished_at,
                 season_id, rules_version, reason, _json(final_state or {}), finished_at))
        else:
            conn.execute(
                "UPDATE progression_matches SET finished_at = ?, reason = ?,"
                " final_state = ?, status = 'finished' WHERE match_id = ?",
                (finished_at, reason, _json(final_state or {}), match_id))

        personal = {}
        for seat, player_id in enumerate(player_ids):
            if player_id == "bot":
                continue
            result = "draw" if winner is None else ("win" if winner == seat else "loss")
            player = ratings.get_or_create_player(conn, player_id, player_id, commit=False)
            new = float(player["rating"])
            eligible = (mode not in {"legacy", "local", "test", "private", "training"}
                        and (reward_eligible or {}).get(player_id, True))
            bot_before = (rewards.bot_matches_on_day(conn, player_id, finished_at)
                          if progression_enabled and mode == "server_bot" else 0)
            credited = progression_enabled and eligible
            reward_reason = None
            if not progression_enabled:
                credited = False
                reward_reason = "progression_disabled"
            elif mode in {"legacy", "local", "test", "private", "training"}:
                credited = False
                reward_reason = "mode_not_rewarded"
            elif not eligible:
                credited = False
                reward_reason = ("left_match" if reason in {"surrender", "disconnect_timeout"}
                                 and seat != winner else "insufficient_actions")
            elif (mode == "server_bot"
                  and bot_before >= int(config["bot_daily_reward_limit"])):
                credited = False
                reward_reason = "bot_daily_limit"
            ranked_result = None
            if progression_enabled and mode == "rated_pvp" and season_id:
                from . import ranked
                ranked_result = ranked.update_season_result(
                    conn, player_id, season_id, previous[player_id], new, result,
                    finished_at, config, rewarded=credited)
            points_row = conn.execute(
                "SELECT season_points FROM season_players WHERE player_id = ? AND season_id = ?",
                (player_id, season_id or "")).fetchone()
            points_before = int(points_row[0]) if points_row else 0
            reward_result = {"xp_delta": 0, "season_points_delta": 0, "unlocked": [],
                             "reward_breakdown": {"base": {"xp": 0, "season_points": 0},
                                                  "bonuses": []}}
            completed_quests = []
            season_track = []
            if progression_enabled:
                reward_result = rewards.apply_match_rewards(
                    conn, player_id, match_id, mode, season_id, result,
                    credited=credited, reward_reason=reward_reason,
                    bot_matches_before=bot_before, finished_at=finished_at, config=config)
                completed_quests = seasons.apply_quests(
                    conn, player_id, season_id, mode, result, credited,
                    (facts or {}).get(player_id), finished_at, config)
                quest_points = sum(item["season_points"] for item in completed_quests)
                reward_result["season_points_delta"] += quest_points
                reward_result["season_points_before"] = points_before
                reward_result["season_points_after"] = points_before + reward_result["season_points_delta"]
                reward_result["reward_breakdown"]["bonuses"].extend(completed_quests)
                season_track = seasons.apply_season_track(
                    conn, player_id, season_id, points_before, config, finished_at)
            opened_achievements = []
            if progression_enabled:
                opened_achievements = achievements.update_achievements(
                    conn, player_id, mode=mode, result=result, credited=credited,
                    fact=(facts or {}).get(player_id), ranked=ranked_result,
                    previous_elo=previous.get(player_id),
                    opponent_previous_elo=previous.get(player_ids[1 - seat]),
                    config=config, opened_at=finished_at)
            response = _participant_response(
                base, player_id, previous.get(player_id), new, result, ranked_result)
            response["personal"].update(reward_result)
            response["personal"]["quests"] = completed_quests
            response["personal"]["achievements"] = opened_achievements
            response["personal"]["unlocked"].extend(season_track)
            for achievement in opened_achievements:
                response["personal"]["unlocked"].extend(achievement["items"])
            response["personal"]["credited"] = credited
            response["personal"]["reward_reason"] = reward_reason
            response["personal"].update({
                "match_id": match_id, "calculation_id": f"result:{match_id}:{player_id}",
                "mode": mode, "season_id": season_id, "reason": reason,
                "started_at": started_at, "finished_at": finished_at,
            })
            personal[player_id] = response
            conn.execute(
                "INSERT INTO participant_results"
                "(match_id, player_id, seat, previous_elo, new_elo, previous_display,"
                " new_display, elo_delta, xp_delta, season_points_delta, result,"
                " credited, facts, response) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (match_id, player_id, seat, previous.get(player_id), new,
                 response["personal"]["previous_display"], response["personal"]["new_display"],
                 response["personal"]["elo_delta"], reward_result["xp_delta"],
                 reward_result["season_points_delta"], result, int(credited),
                 _json((facts or {}).get(player_id, {})), _json(response)))
            if mode not in {"legacy", "local", "test", "private"}:
                conn.execute(
                    "INSERT INTO mode_stats"
                    "(player_id, mode, season_id, games, wins, losses, draws)"
                    " VALUES (?, ?, ?, 1, ?, ?, ?)"
                    " ON CONFLICT(player_id, mode, season_id) DO UPDATE SET"
                    " games = games + 1, wins = wins + excluded.wins,"
                    " losses = losses + excluded.losses, draws = draws + excluded.draws",
                    (player_id, mode, season_id or "", int(result == "win"),
                     int(result == "loss"), int(result == "draw")))
            conn.execute(
                "INSERT OR IGNORE INTO notifications"
                "(notification_id, player_id, match_id, payload, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (f"match:{match_id}", player_id, match_id, _json(response), finished_at))
        conn.commit()
        return {"new_ratings": base["new_ratings"], "stats": base["stats"],
                "personal": {pid: value["personal"] for pid, value in personal.items()}}
    except Exception:
        conn.rollback()
        raise


def cancel_match(conn: sqlite3.Connection, match_id: str,
                 player_ids: tuple[str, str], *, reason: str,
                 finished_at: float | None = None, mode: str = "rated_pvp",
                 started_at: float | None = None, season_id: str | None = None,
                 rules_version: str = "legacy", final_state: dict | None = None) -> dict:
    """Аннулировать без Elo/XP/статистики исходов; повтор возвращает тот же итог."""
    finished_at = time.time() if finished_at is None else finished_at
    started_at = finished_at if started_at is None else started_at
    conn.execute("BEGIN IMMEDIATE")
    try:
        existing = conn.execute(
            "SELECT mode, player0, player1, started_at, season_id, rules_version, status"
            " FROM progression_matches WHERE match_id = ?", (match_id,)).fetchone()
        if existing is not None:
            if (existing[1], existing[2]) != player_ids:
                raise ValueError(f"match_id {match_id!r} уже использован другими игроками")
            mode, started_at, season_id, rules_version = (
                existing[0], existing[3], existing[4], existing[5])
            if existing[6] == "finished":
                raise ValueError(f"матч {match_id!r} уже завершён и не может быть аннулирован")
            if existing[6] == "cancelled":
                rows = conn.execute(
                    "SELECT response FROM participant_results WHERE match_id = ?",
                    (match_id,)).fetchall()
                if not rows:
                    raise sqlite3.DatabaseError("неполный сохранённый отменённый матч")
                saved = [json.loads(row[0]) for row in rows]
                conn.commit()
                return {"new_ratings": saved[0]["new_ratings"],
                        "stats": saved[0]["stats"],
                        "personal": {value["personal"]["player_id"]: value["personal"]
                                     for value in saved}}
        else:
            conn.execute(
                "INSERT INTO progression_matches"
                "(match_id, mode, player0, player1, started_at, season_id, rules_version,"
                " status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
                (match_id, mode, player_ids[0], player_ids[1], started_at,
                 season_id, rules_version, started_at))

        new_ratings, stats = {}, {}
        personal = {}
        for seat, player_id in enumerate(player_ids):
            if player_id == "bot":
                continue
            ensure_profile(conn, player_id, now=finished_at)
            player = ratings.get_or_create_player(conn, player_id, player_id, commit=False)
            rating = float(player["rating"])
            display = ratings.display_elo(rating)
            new_ratings[player_id] = round(rating, 1)
            stats[player_id] = {"rating": round(rating, 1), "games": player["games"],
                                "wins": player["wins"]}
            personal[player_id] = {
                "player_id": player_id, "result": "cancelled", "credited": False,
                "reward_reason": reason, "rating_before": rating, "rating_after": rating,
                "previous_display": display, "new_display": display, "elo_delta": 0,
                "xp_delta": 0, "season_points_delta": 0, "unlocked": [], "ranked": None,
                "match_id": match_id, "calculation_id": f"result:{match_id}:{player_id}",
                "mode": mode, "season_id": season_id, "reason": reason,
                "started_at": started_at, "finished_at": finished_at,
                "quests": [], "achievements": [],
                "reward_breakdown": {"base": {"xp": 0, "season_points": 0},
                                     "bonuses": [], "reason": reason},
            }
        base = {"new_ratings": new_ratings, "stats": stats}
        conn.execute(
            "UPDATE progression_matches SET finished_at = ?, reason = ?, final_state = ?,"
            " status = 'cancelled' WHERE match_id = ?",
            (finished_at, reason, _json(final_state or {}), match_id))
        for seat, player_id in enumerate(player_ids):
            if player_id == "bot":
                continue
            response = {**base, "personal": personal[player_id]}
            conn.execute(
                "INSERT INTO participant_results"
                "(match_id, player_id, seat, previous_elo, new_elo, previous_display,"
                " new_display, elo_delta, result, credited, facts, response)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'cancelled', 0, '{}', ?)",
                (match_id, player_id, seat, personal[player_id]["rating_before"],
                 personal[player_id]["rating_after"],
                 personal[player_id]["previous_display"],
                 personal[player_id]["new_display"], _json(response)))
            conn.execute(
                "INSERT OR IGNORE INTO notifications"
                "(notification_id, player_id, match_id, payload, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (f"match:{match_id}", player_id, match_id, _json(response), finished_at))
        conn.commit()
        return {**base, "personal": personal}
    except Exception:
        conn.rollback()
        raise


def recent_pair_count(conn: sqlite3.Connection, player0: str, player1: str, *,
                      now: float, hours: float = 24.0) -> int:
    """Число завершённых рейтинговых встреч пары независимо от мест игроков."""
    return conn.execute(
        "SELECT COUNT(*) FROM progression_matches"
        " WHERE mode = 'rated_pvp' AND status = 'finished' AND finished_at >= ?"
        " AND ((player0 = ? AND player1 = ?) OR (player0 = ? AND player1 = ?))",
        (now - hours * 3600.0, player0, player1, player1, player0)).fetchone()[0]


def stored_personal_results(conn: sqlite3.Connection, match_id: str) -> dict:
    rows = conn.execute(
        "SELECT player_id, response FROM participant_results WHERE match_id = ?",
        (match_id,)).fetchall()
    return {player_id: json.loads(response)["personal"] for player_id, response in rows}
