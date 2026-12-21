# -*- coding: utf-8 -*-
"""Замер matchmaking на настоящем Server._matchmaking_tick и durable-истории.

Модель намеренно когортная: матчи завершаются мгновенно, игроки сразу возвращаются
в очередь, один раунд равен двум виртуальным секундам. Это повторяемый стресс-тест
лимита повторных встреч, а не прогноз реального времени ожидания живой очереди.
"""
from __future__ import annotations

import asyncio
import json
import random
import statistics
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from server import progression_store as store, ranked  # noqa: E402
from server.app import Server  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")
SEED = 20261221
ROUNDS = 12
TICK = 2.0
START = ranked._utc_timestamp("2026-12-28T00:00:00Z")


class FakeSocket:
    closed = False

    def __init__(self):
        self.messages = []

    async def send(self, raw):
        self.messages.append(json.loads(raw))


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


async def simulate(player_count, repeat_limit):
    rng = random.Random(SEED + player_count * 100 + repeat_limit)
    with tempfile.TemporaryDirectory() as tmp:
        server = Server(CATALOG, Path(tmp) / "matchmaking.db", require_auth=False,
                        progression_enabled=False, seed=SEED)
        server.progression_config["matchmaking"]["repeat_pair_limit"] = repeat_limit
        players = [f"player-{index:03}" for index in range(player_count)]
        sockets = {}
        initial_ratings = {}
        try:
            for index, player_id in enumerate(players):
                ws = FakeSocket()
                sockets[player_id] = ws
                server.sessions[ws] = {"player_id": player_id, "seat": None, "match": None}
                rating = 900 + rng.randrange(201)
                initial_ratings[player_id] = rating
                ratings_row = store.ratings.get_or_create_player(
                    server._db, player_id, player_id, commit=False)
                server._db.execute("UPDATE players SET rating=? WHERE player_id=?",
                                   (rating, player_id))
            server._db.commit()

            def entry(player_id, since):
                rating = server._db.execute(
                    "SELECT rating FROM players WHERE player_id=?", (player_id,)).fetchone()[0]
                return {"ws": sockets[player_id], "player_id": player_id,
                        "rating": float(rating), "since": since,
                        "window": float(server.progression_config["matchmaking"]["initial_window"]),
                        "deck": None, "training": False, "repeat_notices": set()}

            server.queue = [entry(player_id, START) for player_id in players]
            waits = []
            repeat_refusals = 0
            other_unmatched = 0
            matches_completed = 0
            rounds_with_matches = 0
            per_round = []
            for round_index in range(ROUNDS):
                now = START + (round_index + 1) * TICK
                before = {q["player_id"]: q for q in server.queue}
                all_blocked = {}
                for player_id, q in before.items():
                    q_window = ranked.matchmaking_window(
                        server.progression_config, q["since"], now)
                    candidates = []
                    for other_id, other in before.items():
                        if other_id == player_id:
                            continue
                        other_window = ranked.matchmaking_window(
                            server.progression_config, other["since"], now)
                        if abs(q["rating"] - other["rating"]) <= min(q_window, other_window):
                            candidates.append(other_id)
                    all_blocked[player_id] = bool(candidates) and repeat_limit > 0 and all(
                        store.recent_pair_count(
                            server._db, player_id, other_id, now=now,
                            hours=float(server.progression_config["matchmaking"]
                                        ["repeat_window_hours"])) >= repeat_limit
                        for other_id in candidates)

                with patch("server.app.time.time", return_value=now):
                    await server._matchmaking_tick(now=now)
                unmatched_ids = {q["player_id"] for q in server.queue}
                repeat_refusals += sum(all_blocked[player_id] for player_id in unmatched_ids)
                other_unmatched += sum(not all_blocked[player_id] for player_id in unmatched_ids)

                new_matches = list(server.matches.values())
                if new_matches:
                    rounds_with_matches += 1
                for match in new_matches:
                    player0, player1 = match.player_ids
                    waits.extend((now - before[player0]["since"],
                                  now - before[player1]["since"]))
                    winner = rng.randrange(2)
                    store.finalize_match(
                        server._db, match.match_id, match.player_ids, winner,
                        1.0 if winner == 0 else 0.0, mode="rated_pvp",
                        started_at=now - 1, finished_at=now, season_id=None,
                        rules_version="matchmaking-simulation", progression_enabled=False)
                    matches_completed += 1
                    for player_id in match.player_ids:
                        session = server.sessions[sockets[player_id]]
                        session["match"], session["seat"] = None, None
                server.matches.clear()
                unmatched = {q["player_id"]: q for q in server.queue}
                next_queue = []
                for player_id in players:
                    if player_id in unmatched:
                        q = unmatched[player_id]
                        q["rating"] = server._db.execute(
                            "SELECT rating FROM players WHERE player_id=?",
                            (player_id,)).fetchone()[0]
                        next_queue.append(q)
                    else:
                        next_queue.append(entry(player_id, now))
                server.queue = next_queue
                per_round.append({"round": round_index + 1, "virtual_time": now,
                                  "matches": len(new_matches), "unmatched": len(unmatched_ids),
                                  "repeat_refusals": sum(all_blocked[player_id]
                                                         for player_id in unmatched_ids)})
            player_rounds = player_count * ROUNDS
            return {
                "active_players": player_count, "repeat_pair_limit": repeat_limit,
                "rounds": ROUNDS, "tick_seconds": TICK, "player_rounds": player_rounds,
                "matches_completed": matches_completed,
                "rounds_with_matches": rounds_with_matches,
                "matched_player_rounds": len(waits),
                "matched_share": len(waits) / player_rounds,
                "repeat_refusal_player_rounds": repeat_refusals,
                "repeat_refusal_share": repeat_refusals / player_rounds,
                "other_unmatched_player_rounds": other_unmatched,
                "other_unmatched_share": other_unmatched / player_rounds,
                "successful_wait_seconds": {
                    "mean": statistics.fmean(waits) if waits else None,
                    "p50": percentile(waits, 0.50), "p95": percentile(waits, 0.95),
                    "max": max(waits) if waits else None,
                },
                "initial_rating_range": [min(initial_ratings.values()),
                                         max(initial_ratings.values())],
                "per_round": per_round,
            }
        finally:
            server.close()


def markdown(report):
    lines = [
        "# Matchmaking · повторные встречи", "",
        "Замер использует настоящие `Server._matchmaking_tick`, `_pair_mode` и durable `progression_matches`.", "",
        "## Модель и ограничения", "",
        f"- Сид: `{SEED}`; когорты: 4, 20 и 100 активных игроков; `{ROUNDS}` раундов по `{TICK:.0f}` виртуальные секунды.",
        "- Начальный Elo каждого игрока: детерминированное целое значение 900–1100; далее используется реальный Elo после каждого матча.",
        "- Каждый найденный матч мгновенно завершается и оба игрока сразу возвращаются в очередь. Поэтому это повторяемый стресс-тест алгоритма, не прогноз живой очереди.",
        "- Отказ из-за repeat-limit засчитывается только если у оставшегося игрока были допустимые по Elo кандидаты, но все они были закрыты лимитом.",
        "- Среднее и p95 считаются по успешно подобранным player-round; неподобранные запросы отдельно видны в долях отказов.", "",
        "| Игроки | Limit | Матчи | Подобрано | Среднее, с | p95, с | Отказы repeat-limit | Прочие неподобранные |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in report["scenarios"]:
        wait = row["successful_wait_seconds"]
        mean = "—" if wait["mean"] is None else f"{wait['mean']:.2f}"
        p95 = "—" if wait["p95"] is None else f"{wait['p95']:.2f}"
        lines.append(
            f"| {row['active_players']} | {row['repeat_pair_limit']} | {row['matches_completed']} | "
            f"{row['matched_share']:.1%} | {mean} | {p95} | "
            f"{row['repeat_refusal_share']:.1%} | {row['other_unmatched_share']:.1%} |")
    lines.extend(["", "## Проверяемая настройка для малой аудитории", "",
                  "`matchmaking.repeat_pair_limit = 0` отключает запрет повторных рейтинговых пар; окно Elo и все правила исходов сохраняются.",
                  "Настройку следует включать только при недостатке соперников, потому что частые встречи одной пары уменьшают разнообразие и повышают влияние взаимных стилей игры.",
                  "Разница измерена в парах сценариев с одинаковым числом игроков; подробности по раундам — в JSON.", ""])
    return "\n".join(lines)


def main():
    scenarios = []
    for count in (4, 20, 100):
        for limit in (3, 0):
            row = asyncio.run(simulate(count, limit))
            scenarios.append(row)
            wait = row["successful_wait_seconds"]
            print(f"N={count:3} limit={limit}: matches={row['matches_completed']:3}, "
                  f"mean={wait['mean']}, p95={wait['p95']}, "
                  f"repeat_refusals={row['repeat_refusal_share']:.1%}")
    report = {
        "suite": "matchmaking_repeat_limit", "seed": SEED, "rounds": ROUNDS,
        "tick_seconds": TICK, "scenarios": scenarios,
        "small_audience_setting": {
            "path": "data/progression.json → matchmaking.repeat_pair_limit",
            "suggested_value_for_small_audience": 0,
            "effect": "repeat rated pairs allowed; Elo windows and outcome rules unchanged",
            "tradeoff": "less opponent diversity; enable only when repeat limit blocks the queue",
        },
        "limitations": [
            "Cohorts complete matches instantly and immediately rejoin; waits are virtual ticks, not live-user latency.",
            "All players remain active for all 12 rounds; arrivals, leaves and match duration are outside this stress model.",
        ],
    }
    output = ROOT / "artifacts" / "stage10"
    output.mkdir(parents=True, exist_ok=True)
    (output / "matchmaking.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "matchmaking.md").write_text(markdown(report), encoding="utf-8")
    print(f"Отчёты: {output / 'matchmaking.json'}, {output / 'matchmaking.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
