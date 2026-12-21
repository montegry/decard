# -*- coding: utf-8 -*-
"""Локальная статистика альфа-сервера: входы, игроки и завершённые матчи.

Запуск на сервере:
    python -m server.alpha_stats --db /opt/decard/db/agentcards.db \
        --audit-dir /opt/decard/data/audit
Пароли, токены и IP-адреса в таблицы статистики не записываются.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent

_SCHEMA = """
CREATE TABLE IF NOT EXISTS alpha_logins (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id  TEXT NOT NULL,
    logged_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_alpha_logins_player_time
    ON alpha_logins(player_id, logged_at);
CREATE INDEX IF NOT EXISTS idx_alpha_logins_time
    ON alpha_logins(logged_at);
CREATE TABLE IF NOT EXISTS alpha_matches (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id    TEXT NOT NULL,
    player0     TEXT NOT NULL,
    player1     TEXT NOT NULL,
    winner      INTEGER,
    finished_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_alpha_matches_time
    ON alpha_matches(finished_at);
CREATE INDEX IF NOT EXISTS idx_alpha_matches_id
    ON alpha_matches(match_id);
"""


def init_alpha_stats(conn: sqlite3.Connection) -> None:
    """Создать только служебные таблицы; игровой snapshot в них не входит."""
    conn.executescript(_SCHEMA)
    conn.commit()


def record_login(conn: sqlite3.Connection, player_id: str,
                 logged_at: float | None = None) -> None:
    conn.execute("INSERT INTO alpha_logins(player_id, logged_at) VALUES (?, ?)",
                 (player_id, time.time() if logged_at is None else logged_at))
    conn.commit()


def record_match(conn: sqlite3.Connection, match_id: str,
                 player_ids: tuple[str, str], winner: int | None,
                 finished_at: float | None = None, *, commit: bool = True) -> None:
    """Одна запись на матч, а не две записи участников PvP."""
    conn.execute(
        "INSERT INTO alpha_matches(match_id, player0, player1, winner, finished_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (match_id, player_ids[0], player_ids[1], winner,
         time.time() if finished_at is None else finished_at))
    if commit:
        conn.commit()


def _exists(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,)).fetchone() is not None


def _connect_readonly(path: str | Path) -> sqlite3.Connection:
    db = Path(path).resolve()
    if not db.is_file():
        raise FileNotFoundError(f"БД не найдена: {db}")
    uri = f"file:{quote(db.as_posix(), safe='/:')}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def _audit_matches(audit_dir: str | Path | None) -> tuple[list[dict], int]:
    """Прочитать прежние завершения без изменения audit-файлов."""
    if audit_dir is None:
        return [], 0
    directory = Path(audit_dir)
    if not directory.is_dir():
        return [], 0
    records, errors = [], 0
    for path in sorted(directory.glob("match_*.ndjson")):
        players = None
        try:
            with path.open(encoding="utf-8") as source:
                for line in source:
                    entry = json.loads(line)
                    if entry.get("type") == "match_start":
                        players = entry.get("players")
                    elif (entry.get("type") == "event"
                          and entry.get("kind") == "game_over"):
                        match_id = path.name[6:-7]
                        pair = players if isinstance(players, list) and len(players) == 2 \
                            else [f"{match_id}:player0", f"{match_id}:player1"]
                        records.append({
                            "match_id": match_id,
                            "players": pair,
                            "winner_seat": entry.get("payload", {}).get("winner"),
                            "finished_at": float(entry["ts"]),
                            "source": "audit",
                        })
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            errors += 1
    return records, errors


def build_report(db_path: str | Path, audit_dir: str | Path | None = None,
                 limit: int = 20) -> dict:
    """Собрать отчёт read-only; старые БД без alpha-таблиц поддерживаются."""
    limit = max(0, min(int(limit), 1000))
    with closing(_connect_readonly(db_path)) as conn:
        has_logins = _exists(conn, "alpha_logins")
        has_matches = _exists(conn, "alpha_matches")
        has_players = _exists(conn, "players")
        has_accounts = _exists(conn, "accounts")
        players = []
        if has_players:
            for row in conn.execute(
                    "SELECT player_id, rating, games, wins FROM players"
                    " WHERE player_id != 'bot' ORDER BY player_id"):
                item = dict(row)
                if has_logins:
                    login_row = conn.execute(
                        "SELECT COUNT(*) AS count, MIN(logged_at) AS first,"
                        " MAX(logged_at) AS last FROM alpha_logins WHERE player_id = ?",
                        (item["player_id"],)).fetchone()
                    item.update(logins=login_row["count"],
                                first_login=login_row["first"], last_login=login_row["last"])
                else:
                    item.update(logins=0, first_login=None, last_login=None)
                players.append(item)
        recent_logins = []
        if has_logins:
            recent_logins = [dict(row) for row in conn.execute(
                "SELECT player_id, logged_at FROM alpha_logins"
                " ORDER BY logged_at DESC, id DESC LIMIT ?", (limit,))]
        db_matches = []
        if has_matches:
            for row in conn.execute(
                    "SELECT match_id, player0, player1, winner, finished_at"
                    " FROM alpha_matches ORDER BY finished_at DESC, id DESC"):
                db_matches.append({
                    "match_id": row["match_id"], "players": [row["player0"], row["player1"]],
                    "winner_seat": row["winner"], "finished_at": row["finished_at"],
                    "source": "database",
                })
        registered_accounts = conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] \
            if has_accounts else 0

    audit_matches, audit_errors = _audit_matches(audit_dir)
    # После обновления одно завершение есть и в БД, и в audit. Совпадение по id
    # и окну времени исключает дубль, но сохраняет повторно использованный id
    # после рестарта сервера как отдельную партию.
    matches = list(db_matches)
    for candidate in audit_matches:
        duplicate = any(
            current["match_id"] == candidate["match_id"]
            and abs(current["finished_at"] - candidate["finished_at"]) <= 5.0
            for current in db_matches)
        if not duplicate:
            matches.append(candidate)
    matches.sort(key=lambda item: item["finished_at"], reverse=True)
    for match in matches:
        match["mode"] = "bot" if "bot" in match["players"] else "pvp"
        winner = match["winner_seat"]
        match["winner"] = match["players"][winner] if winner in (0, 1) else None

    return {
        "unique_players": len(players),
        "registered_accounts": registered_accounts,
        "logins_recorded": sum(player["logins"] for player in players),
        "login_history_available": has_logins,
        "completed_matches": len(matches),
        "pvp_matches": sum(match["mode"] == "pvp" for match in matches),
        "bot_matches": sum(match["mode"] == "bot" for match in matches),
        "player_games": sum(player["games"] for player in players),
        "players": players,
        "recent_logins": recent_logins,
        "recent_matches": matches[:limit],
        "audit_errors": audit_errors,
    }


def _time(value: float | int | None) -> str:
    if value is None:
        return "—"
    return datetime.fromtimestamp(value, timezone.utc).isoformat(
        timespec="seconds").replace("+00:00", "Z")


def format_text(report: dict) -> str:
    lines = [
        "Decard — статистика альфа-сервера",
        f"Уникальных игроков за всю историю БД: {report['unique_players']}",
        f"Зарегистрированных аккаунтов: {report['registered_accounts']}",
        f"Входов, записанных новой версией: {report['logins_recorded']}",
        f"Завершено матчей: {report['completed_matches']}"
        f" (PvP: {report['pvp_matches']}; с ботом: {report['bot_matches']})",
        f"Игроко-матчей в таблице рейтинга: {report['player_games']}",
        "",
        "Последние входы (UTC):",
    ]
    if report["recent_logins"]:
        lines.extend(f"{_time(item['logged_at'])}  {item['player_id']}"
                     for item in report["recent_logins"])
    else:
        lines.append("—")
    lines.extend(["", "Игроки: логин | матчи | победы | входы | последний вход (UTC)"])
    if report["players"]:
        lines.extend(
            f"{p['player_id']} | {p['games']} | {p['wins']} | {p['logins']} | "
            f"{_time(p['last_login'])}" for p in report["players"])
    else:
        lines.append("—")
    lines.extend(["", "Последние матчи (UTC): время | id | режим | игроки | победитель"])
    if report["recent_matches"]:
        lines.extend(
            f"{_time(m['finished_at'])} | {m['match_id']} | {m['mode']} | "
            f"{m['players'][0]} vs {m['players'][1]} | {m['winner'] or 'ничья'}"
            for m in report["recent_matches"])
    else:
        lines.append("—")
    if report["audit_errors"]:
        lines.extend(["", f"Предупреждение: повреждённых audit-файлов: {report['audit_errors']}"])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Статистика альфа-сервера Decard")
    parser.add_argument("--db", default=str(ROOT / "db" / "agentcards.db"))
    parser.add_argument("--audit-dir", default=str(ROOT / "data" / "audit"))
    parser.add_argument("--limit", type=int, default=20,
                        help="число последних входов и матчей, 0–1000")
    parser.add_argument("--json", action="store_true", help="машиночитаемый JSON")
    args = parser.parse_args(argv)
    report = build_report(args.db, args.audit_dir, args.limit)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    else:
        print(format_text(report))


if __name__ == "__main__":
    main()
