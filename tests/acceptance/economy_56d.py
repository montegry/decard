# -*- coding: utf-8 -*-
"""Детерминированная симуляция экономики промта 10 на 56 дней.

Запуск: python tests/acceptance/economy_56d.py
Используется настоящий progression_store.finalize_match со всеми выплатами,
заданиями и сезонной шкалой. Рабочая БД не открывается.
"""
from __future__ import annotations

import json
import random
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from server import (accounts, alpha_stats, match_results, progression_config,  # noqa: E402
                    progression_store as store, ranked, ratings, rewards)

CONFIG = progression_config.load_progression()
SEASON = CONFIG["seasons"][0]["id"]
START = ranked._utc_timestamp(CONFIG["seasons"][0]["start_at"])
SEED = 20261221
DAYS = 56
PROFILES = {
    "practice": {"name": "2 тренировки ежедневно", "bot_per_day": 2,
                 "rated_days": set(), "rated_per_active_day": 0},
    "regular": {"name": "4 рейтинговые партии · пн/ср/пт", "bot_per_day": 0,
                "rated_days": {0, 2, 4}, "rated_per_active_day": 4},
    "intensive": {"name": "10 рейтинговых партий ежедневно", "bot_per_day": 0,
                  "rated_days": set(range(7)), "rated_per_active_day": 10},
}


def init_db(conn):
    ratings.init_ratings(conn)
    accounts.init_accounts(conn)
    alpha_stats.init_alpha_stats(conn)
    match_results.init_match_results(conn)
    store.migrate_database(conn)


def match_plan(profile):
    plan = []
    for day in range(DAYS):
        entries = [("server_bot", index) for index in range(profile["bot_per_day"])]
        if day % 7 in profile["rated_days"]:
            entries.extend(("rated_pvp", index) for index in
                           range(profile["rated_per_active_day"]))
        plan.append(entries)
    return plan


def outcomes_for(plan, target, seed):
    total = sum(len(entries) for entries in plan)
    wins = round(total * target)
    outcomes = [True] * wins + [False] * (total - wins)
    random.Random(seed).shuffle(outcomes)
    iterator = iter(outcomes)
    return [[next(iterator) for _ in entries] for entries in plan]


def simulate(profile_id, target):
    profile = PROFILES[profile_id]
    plan = match_plan(profile)
    outcomes = outcomes_for(plan, target, SEED)
    thresholds = [int(entry["points"]) for entry in CONFIG["seasons"][0]["rewards"]]
    threshold_days = {str(points): None for points in thresholds}
    total = wins = rated_games = rated_wins = bot_games = bot_wins = 0
    with closing(sqlite3.connect(":memory:")) as conn:
        init_db(conn)
        for day, entries in enumerate(plan):
            for index, (mode, _) in enumerate(entries):
                won = outcomes[day][index]
                at = START + day * 86400 + index * 60 + 60
                match_id = f"economy-{profile_id}-{int(target * 100)}-{day}-{index}"
                players = ("player", "bot") if mode == "server_bot" else (
                    "player", f"opponent-{day}-{index}")
                winner = 0 if won else 1
                fact = {"history_complete": True, "cards_played": 8,
                        "cards_by_type": {kind: 2 for kind in
                                          ("model", "mcp", "subagent", "skill")}}
                response = store.finalize_match(
                    conn, match_id, players, winner, 1.0 if won else 0.0,
                    mode=mode, season_id=SEASON, started_at=at - 30, finished_at=at,
                    rules_version=CONFIG["rules_version"], progression_enabled=True,
                    config=CONFIG, facts={"player": fact})
                personal = response["personal"]["player"]
                total += 1
                wins += int(won)
                if mode == "rated_pvp":
                    rated_games += 1
                    rated_wins += int(won)
                else:
                    bot_games += 1
                    bot_wins += int(won)
                for points in thresholds:
                    if threshold_days[str(points)] is None and \
                            personal["season_points_after"] >= points:
                        threshold_days[str(points)] = day + 1
        season_points = conn.execute(
            "SELECT season_points FROM season_players WHERE player_id='player'"
            " AND season_id=?", (SEASON,)).fetchone()[0]
        xp_total = conn.execute(
            "SELECT xp_total FROM profile_progress WHERE player_id='player'").fetchone()[0]
        base_points = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM grant_ledger WHERE player_id='player'"
            " AND source LIKE 'match:%' AND item_id='season_points'").fetchone()[0]
        quest_points = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM grant_ledger WHERE player_id='player'"
            " AND kind='quest_points'").fetchone()[0]
        level = rewards.level_progress(CONFIG, xp_total)
        track_items = conn.execute(
            "SELECT COUNT(DISTINCT item_id) FROM grant_ledger WHERE player_id='player'"
            " AND source='season_track'").fetchone()[0]
    return {
        "profile_id": profile_id, "profile": profile["name"],
        "target_winrate": target, "matches": total, "wins": wins,
        "losses": total - wins, "draws": 0, "actual_winrate": wins / total,
        "rated_games": rated_games, "rated_wins": rated_wins,
        "rated_winrate": rated_wins / rated_games if rated_games else None,
        "bot_games": bot_games, "bot_wins": bot_wins,
        "unique_rated_opponents": rated_games,
        "base_season_points": base_points, "quest_season_points": quest_points,
        "season_points": season_points, "xp_total": xp_total,
        "level": level["level"], "xp_in_level": level["xp_in_level"],
        "xp_for_next": level["xp_for_next"], "threshold_days": threshold_days,
        "track_items_granted": track_items,
        "completed_track": season_points >= max(thresholds),
    }


def markdown(report):
    lines = [
        "# Экономика Decard · 56 дней", "",
        "Расчёт выполнен через настоящий `progression_store.finalize_match`.", "",
        "## Допущения", "",
        f"- Сид: `{SEED}`; начальные XP и очки: `0`; старт: `{CONFIG['seasons'][0]['start_at']}`.",
        "- Ничьих нет; заданное число побед распределено случайно с фиксированным сидом; остальные исходы — поражения.",
        "- Каждый рейтинговый соперник уникален, поэтому лимит повторных встреч не влияет на экономику.",
        "- В каждом бою полная история: 8 карт, по 2 каждого типа. Это закрывает daily_play_eight, а weekly_four_types — после трёх боёв недели.",
        "- Ежедневные и еженедельные задания засчитываются только при фактическом выполнении; победное задание учитывает только рейтинговые победы.",
        "- Профили не смешиваются: тренировочный играет только 2 бот-боя в день; остальные используют только рейтинговые партии по своему расписанию.", "",
        "## Итоги", "",
        "| Профиль | Цель WR | Матчи | Фактический WR | База | Задания | Очки | XP | Уровень | Шкала |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in report["scenarios"]:
        lines.append(
            f"| {row['profile']} | {row['target_winrate']:.0%} | {row['matches']} | "
            f"{row['actual_winrate']:.2%} | {row['base_season_points']} | "
            f"{row['quest_season_points']} | {row['season_points']} | {row['xp_total']} | "
            f"{row['level']} | {'день ' + str(row['threshold_days']['2200']) if row['completed_track'] else 'не закрыта'} |")
    thresholds = [int(entry["points"]) for entry in CONFIG["seasons"][0]["rewards"]]
    lines.extend(["", "## День достижения порога", "",
                  "Пусто означает, что порог не достигнут за 56 дней.", "",
                  "| Профиль | WR | " + " | ".join(map(str, thresholds)) + " |",
                  "|---|---:|" + "---:|" * len(thresholds)])
    for row in report["scenarios"]:
        days = [row["threshold_days"][str(points)] or "—" for points in thresholds]
        lines.append(f"| {row['profile']} | {row['actual_winrate']:.2%} | " +
                     " | ".join(map(str, days)) + " |")
    lines.extend(["", "## Доля закрывших шкалу", "",
                  "| Профиль | Закрыли 2200 очков |",
                  "|---|---:|"])
    for profile_id, summary in report["completion_by_profile"].items():
        lines.append(f"| {PROFILES[profile_id]['name']} | {summary['completed']}/{summary['scenarios']} · {summary['share']:.1%} |")
    lines.append(f"| **Все сценарии** | **{report['completion_overall']['completed']}/{report['completion_overall']['scenarios']} · {report['completion_overall']['share']:.1%}** |")
    lines.extend(["", "Уровень к финалу указан в таблице итогов; остаток XP и детали — в `economy-56d.json`.", ""])
    return "\n".join(lines)


def main():
    scenarios = [simulate(profile_id, target)
                 for profile_id in PROFILES for target in (0.30, 0.50, 0.70)]
    completion = {}
    for profile_id in PROFILES:
        selected = [row for row in scenarios if row["profile_id"] == profile_id]
        done = sum(row["completed_track"] for row in selected)
        completion[profile_id] = {"completed": done, "scenarios": len(selected),
                                  "share": done / len(selected)}
    done = sum(row["completed_track"] for row in scenarios)
    report = {
        "suite": "economy_56d", "seed": SEED, "days": DAYS,
        "season_id": SEASON, "start_at": CONFIG["seasons"][0]["start_at"],
        "end_at": CONFIG["seasons"][0]["end_at"],
        "assumptions": {
            "initial_xp": 0, "initial_season_points": 0, "draws": 0,
            "outcomes": "exact rounded win count, fixed-seed shuffle; all other matches are losses",
            "rated_opponents": "unique for every rated match; repeat limit cannot block a match",
            "facts_per_match": {"history_complete": True, "cards_played": 8,
                                "cards_by_type": {"model": 2, "mcp": 2,
                                                  "subagent": 2, "skill": 2}},
            "profiles": {key: {**value, "rated_days": sorted(value["rated_days"])}
                         for key, value in PROFILES.items()},
            "quest_rule": "only actually completed quests; arena wins count rated wins only",
        },
        "scenarios": scenarios, "completion_by_profile": completion,
        "completion_overall": {"completed": done, "scenarios": len(scenarios),
                               "share": done / len(scenarios)},
    }
    output = ROOT / "artifacts" / "stage10"
    output.mkdir(parents=True, exist_ok=True)
    (output / "economy-56d.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "economy-56d.md").write_text(markdown(report), encoding="utf-8")
    print(f"Сценарии: {len(scenarios)}; шкалу закрыли: {done}/{len(scenarios)}")
    for row in scenarios:
        print(f"{row['profile_id']:9} WR={row['actual_winrate']:.2%} "
              f"points={row['season_points']:4} xp={row['xp_total']:5} "
              f"level={row['level']:2} final_day={row['threshold_days']['2200']}")
    print(f"Отчёты: {output / 'economy-56d.json'}, {output / 'economy-56d.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
