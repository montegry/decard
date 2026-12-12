"""Слой данных дашборда баланса (T2.2). Чистые функции над balance_report.json —
тестируются без Streamlit; UI в simulator/dashboard.py только рисует."""
from __future__ import annotations

import json
from pathlib import Path

WR_NEUTRAL = 50.0
STAT_DELTA_OUTLIER = 3  # |attack+health-(2*cost+1)| >= 3 — подозрительные статы
MIN_MATCHUP_GAMES = 30


def load_report(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def summary(report: dict) -> dict:
    """Ключевые метрики прогона для шапки дашборда."""
    return {
        "games": report["games"],
        "seed": report["seed"],
        "duration_sec": report["duration_sec"],
        "first_player_winrate": report["first_player_winrate"],
        "avg_rounds": report["avg_rounds"],
        "draws": report["draws"],
        "catalog_version": report.get("catalog_version"),
    }


def outliers(report: dict) -> list[dict]:
    """Детектор выбросов: карты, ранжированные по отклонению deck-WR от 50%.

    reason: 'WR>60'/'WR<40' (сломана по §8), 'WR-выброс' (|WR-50| >= 5),
    'stat_delta' (|delta| >= 3 по линтеру §2).
    """
    rows = []
    for c in report["cards"]:
        dev = c["deck_wr"] - WR_NEUTRAL
        reasons = []
        if c["broken"]:
            reasons.append("WR>60" if c["deck_wr"] > 60 else "WR<40")
        elif abs(dev) >= 5:
            reasons.append("WR-выброс")
        sd = c.get("stat_delta")
        if sd is not None and abs(sd) >= STAT_DELTA_OUTLIER:
            reasons.append(f"stat_delta={sd:+d}")
        if reasons:
            rows.append({**c, "deviation": round(dev, 2), "reasons": reasons})
    rows.sort(key=lambda r: -abs(r["deviation"]))
    return rows


def wr_by_cost(report: dict) -> list[dict]:
    """Ценность за каст: средний deck-WR и число карт по каждой стоимости."""
    by_cost: dict[int, list[float]] = {}
    for c in report["cards"]:
        by_cost.setdefault(c["cost"], []).append(c["deck_wr"])
    return [
        {
            "cost": cost,
            "cards": len(wrs),
            "avg_deck_wr": round(sum(wrs) / len(wrs), 2),
            "min": min(wrs),
            "max": max(wrs),
        }
        for cost, wrs in sorted(by_cost.items())
    ]


def matchup_row(report: dict, card_id: int, min_games: int = MIN_MATCHUP_GAMES) -> list[dict]:
    """Строка матрицы матчапов: WR карты card_id против каждой другой карты."""
    row = report.get("matchups", {}).get(str(card_id), {})
    names = {c["id"]: c["name"] for c in report["cards"]}
    out = [
        {"opponent_id": int(b), "opponent": names.get(int(b), str(b)), "games": v["games"], "wr": v["wr"]}
        for b, v in row.items()
        if v["games"] >= min_games
    ]
    out.sort(key=lambda r: r["wr"])
    return out


def extreme_matchups(report: dict, card_id: int, n: int = 5) -> dict:
    """n худших и n лучших матчапов карты."""
    row = matchup_row(report, card_id)
    return {"worst": row[:n], "best": row[-n:][::-1]}
