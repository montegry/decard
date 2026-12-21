# -*- coding: utf-8 -*-
"""XP, уровни и косметический инвентарь; все записи выполняет вызывающая транзакция."""
from __future__ import annotations

import sqlite3
import time
from datetime import datetime, timezone

from .progression_config import DEFAULT_REWARDS, SLOTS


class InventoryError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def xp_cost(config: dict, level: int) -> int:
    rules = config["levels"]
    return min(int(rules["base_xp"]) + int(rules["step_xp"]) * (level - 1),
               int(rules["cap_xp"]))


def level_progress(config: dict, xp_total: int) -> dict:
    """Переносить остаток через уровни; общий XP не обрезать на 50 уровне."""
    remaining = max(0, int(xp_total))
    level = 1
    maximum = int(config["levels"]["max_level"])
    while level < maximum:
        cost = xp_cost(config, level)
        if remaining < cost:
            break
        remaining -= cost
        level += 1
    rewards = config["levels"]["rewards"]
    next_reward = next((entry["level"] for entry in sorted(
        rewards, key=lambda entry: entry["level"]) if entry["level"] > level), None)
    return {
        "xp_total": int(xp_total), "level": level, "xp_in_level": remaining,
        "xp_for_next": xp_cost(config, level) if level < maximum else 0,
        "xp_to_next": xp_cost(config, level) - remaining if level < maximum else 0,
        "next_reward_level": next_reward,
    }


def utc_day_bounds(timestamp: float) -> tuple[float, float]:
    day = datetime.fromtimestamp(timestamp, timezone.utc).date()
    start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp()
    return start, start + 86400.0


def bot_matches_on_day(conn: sqlite3.Connection, player_id: str, timestamp: float) -> int:
    """Все завершённые бот-бои, включая сдачу и нулевые выплаты, кроме отмен."""
    start, end = utc_day_bounds(timestamp)
    return conn.execute(
        "SELECT COUNT(*) FROM participant_results AS pr"
        " JOIN progression_matches AS pm ON pm.match_id = pr.match_id"
        " WHERE pr.player_id = ? AND pm.mode = 'server_bot'"
        " AND pm.status = 'finished' AND pm.finished_at >= ? AND pm.finished_at < ?",
        (player_id, start, end)).fetchone()[0]


def _ledger_insert(conn: sqlite3.Connection, player_id: str, source: str,
                   period: str, item_id: str, kind: str, amount: int,
                   granted_at: float, payload: dict | None = None) -> bool:
    import json
    cursor = conn.execute(
        "INSERT OR IGNORE INTO grant_ledger"
        "(player_id, source, period, item_id, kind, amount, granted_at, payload)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (player_id, source, period, item_id, kind, amount, granted_at,
         json.dumps(payload or {}, ensure_ascii=False, sort_keys=True)))
    return cursor.rowcount == 1


def grant_item(conn: sqlite3.Connection, player_id: str, item_id: str, *,
               source: str, period: str, config: dict,
               granted_at: float | None = None, payload: dict | None = None) -> dict | None:
    """Выдать предмет по устойчивому ключу; вернуть описание только при новом предмете."""
    if item_id not in config["rewards"]:
        raise InventoryError("unknown_item", f"неизвестный предмет: {item_id}")
    granted_at = time.time() if granted_at is None else granted_at
    if not _ledger_insert(conn, player_id, source, period, item_id, "cosmetic", 0,
                          granted_at, payload):
        return None
    cursor = conn.execute(
        "INSERT OR IGNORE INTO inventory(player_id, item_id, source, acquired_at)"
        " VALUES (?, ?, ?, ?)", (player_id, item_id, source, granted_at))
    if cursor.rowcount != 1:
        return None
    return {"item_id": item_id, **config["rewards"][item_id],
            "source": source, "acquired_at": granted_at}


def apply_match_rewards(conn: sqlite3.Connection, player_id: str, match_id: str,
                        mode: str, season_id: str | None, result: str, *,
                        credited: bool, reward_reason: str | None,
                        bot_matches_before: int, finished_at: float,
                        config: dict) -> dict:
    """Начислить базовые XP/очки и награды уровня в текущей внешней транзакции."""
    row = conn.execute(
        "SELECT xp_total FROM profile_progress WHERE player_id = ?", (player_id,)).fetchone()
    if row is None:
        raise sqlite3.DatabaseError("профиль должен существовать до начисления наград")
    xp_before = int(row[0])
    before = level_progress(config, xp_before)
    payout = config["payouts"].get(mode, {}).get(result, {"xp": 0, "season_points": 0})
    base_xp = int(payout["xp"]) if credited else 0
    base_points = int(payout["season_points"]) if credited and season_id else 0
    source = f"match:{match_id}"

    xp_delta = base_xp if base_xp and _ledger_insert(
        conn, player_id, source, "", "xp", "xp", base_xp, finished_at,
        {"mode": mode, "result": result}) else 0
    if xp_delta:
        after_total = xp_before + xp_delta
        after = level_progress(config, after_total)
        conn.execute(
            "UPDATE profile_progress SET xp_total = ?, level = ? WHERE player_id = ?",
            (after_total, after["level"], player_id))
    else:
        after_total = xp_before
        after = before

    points_delta = base_points if base_points and _ledger_insert(
        conn, player_id, source, season_id or "", "season_points", "season_points",
        base_points, finished_at, {"mode": mode, "result": result,
                                  "season_id": season_id}) else 0
    if points_delta:
        conn.execute(
            "INSERT OR IGNORE INTO season_players(player_id, season_id) VALUES (?, ?)",
            (player_id, season_id))
        conn.execute(
            "UPDATE season_players SET season_points = season_points + ?"
            " WHERE player_id = ? AND season_id = ?",
            (points_delta, player_id, season_id))

    unlocked = []
    for entry in sorted(config["levels"]["rewards"], key=lambda item: item["level"]):
        if before["level"] < entry["level"] <= after["level"]:
            item = grant_item(
                conn, player_id, entry["reward_id"], source=f"level:{entry['level']}",
                period="", config=config, granted_at=finished_at,
                payload={"level": entry["level"], "match_id": match_id})
            if item is not None:
                unlocked.append(item)
    return {
        "xp_delta": xp_delta, "season_points_delta": points_delta,
        "xp_before": xp_before, "xp_after": after_total,
        "level_before": before["level"], "level_after": after["level"],
        "level_progress": after, "unlocked": unlocked,
        "reward_breakdown": {
            "base": {"xp": base_xp, "season_points": base_points}, "bonuses": [],
            "bot_matches_before": bot_matches_before,
            "bot_daily_limit": int(config["bot_daily_reward_limit"]),
            "reason": reward_reason,
        },
    }


def list_inventory(conn: sqlite3.Connection, player_id: str, config: dict) -> dict:
    from .progression_store import ensure_profile
    ensure_profile(conn, player_id)
    equipment = dict(conn.execute(
        "SELECT slot, item_id FROM equipment WHERE player_id = ?", (player_id,)))
    items = []
    for item_id, source, acquired_at in conn.execute(
            "SELECT item_id, source, acquired_at FROM inventory WHERE player_id = ?"
            " ORDER BY acquired_at, item_id", (player_id,)):
        if item_id not in config["rewards"]:
            continue
        item = {"item_id": item_id, **config["rewards"][item_id],
                "source": source, "acquired_at": acquired_at,
                "equipped": equipment.get(config["rewards"][item_id]["slot"]) == item_id}
        items.append(item)
    return {"slots": sorted(SLOTS), "equipment": equipment, "items": items}


def equip_item(conn: sqlite3.Connection, player_id: str, slot: str,
               item_id: str | None, config: dict) -> dict:
    """Повторная экипировка идемпотентна; None возвращает бесплатный стандарт."""
    if slot not in SLOTS:
        raise InventoryError("unknown_slot", "неизвестный слот оформления")
    selected = DEFAULT_REWARDS[slot] if item_id is None else item_id
    definition = config["rewards"].get(selected)
    if definition is None or definition["slot"] != slot:
        raise InventoryError("wrong_slot", "предмет не подходит для этого слота")
    with conn:
        from .progression_store import ensure_profile
        ensure_profile(conn, player_id)
        owned = conn.execute(
            "SELECT 1 FROM inventory WHERE player_id = ? AND item_id = ?",
            (player_id, selected)).fetchone()
        if owned is None:
            raise InventoryError("not_owned", "предмет не принадлежит игроку")
        conn.execute(
            "INSERT INTO equipment(player_id, slot, item_id) VALUES (?, ?, ?)"
            " ON CONFLICT(player_id, slot) DO UPDATE SET item_id = excluded.item_id",
            (player_id, slot, selected))
    return {"slot": slot, "item_id": selected, "equipped": True}
