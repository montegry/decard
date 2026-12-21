"""Изолированная проверка обычного бота против неизменённого greedy baseline.

Запуск: python -m simulator.normal_bot_eval --actions 10000 --seed 7
Отчёт не перезаписывает data/balance_report.json и не меняет production-политику.
"""
from __future__ import annotations

import argparse
import json
import random
import time
from collections import Counter
from pathlib import Path

from game_core.cards import Catalog
from server.bot import bot_take_turn
from server.match import Match, Reject
from simulator.normal_bot import NormalBot
from simulator.run_calibration import build_decks

ROOT = Path(__file__).resolve().parents[1]


def make_match(catalog: Catalog, seed: int) -> Match:
    deck_rng = random.Random(seed)
    deck0, deck1 = build_decks(
        deck_rng, catalog.ids, mode="split20", deck_size=30, copies=2
    )
    return Match(
        catalog, deck0, deck1, seed=seed, match_id=f"normal-bot-{seed}",
        compensation="hs_plus",
    )


def normal_match(catalog: Catalog, seed: int) -> dict:
    match = make_match(catalog, seed)
    bots = [NormalBot(catalog, seed=2 * seed + seat) for seat in (0, 1)]
    accepted = 0
    rejected = 0
    kinds: Counter = Counter()
    while not match.over:
        if accepted >= 500:
            raise AssertionError(f"матч {seed} не завершился за 500 Intent")
        seat = match.engine.state.active_player
        action = bots[seat].choose_intent(match.view(seat))
        try:
            match.apply_intent(seat, action, match.seq)
        except Reject as exc:
            rejected += 1
            raise AssertionError(
                f"normal выбрал нелегальный Intent {action}: {exc.code}: {exc.message}"
            ) from exc
        accepted += 1
        kinds[action["kind"]] += 1
    return {
        "seed": seed,
        "winner": match.winner,
        "turns": match.engine.state.turn,
        "accepted": accepted,
        "rejected": rejected,
        "kinds": kinds,
    }


def baseline_match(catalog: Catalog, seed: int) -> dict:
    match = make_match(catalog, seed)
    accepted = 0
    turns = 0
    while not match.over:
        turns += 1
        if turns > 60:
            raise AssertionError(f"baseline матч {seed} не завершился за 60 ходов")
        applied = bot_take_turn(match, match.engine.state.active_player)
        if applied <= 0 and not match.over:
            raise AssertionError(f"baseline матч {seed} не продвинул состояние")
        accepted += applied
    return {
        "seed": seed,
        "winner": match.winner,
        "turns": match.engine.state.turn,
        "accepted": accepted,
    }


def summarize(results: list[dict], duration: float) -> dict:
    games = len(results)
    actions = sum(r["accepted"] for r in results)
    first_wins = sum(r["winner"] == 0 for r in results)
    draws = sum(r["winner"] is None for r in results)
    return {
        "games": games,
        "completed_games": games,
        "unfinished_games": 0,
        "accepted_intents": actions,
        "draws": draws,
        "first_player_wins": first_wins,
        "first_player_winrate": round(100 * first_wins / games, 2),
        "avg_turns": round(sum(r["turns"] for r in results) / games, 3),
        "max_turns": max(r["turns"] for r in results),
        "max_intents_in_match": max(r["accepted"] for r in results),
        "duration_sec": round(duration, 6),
        "games_per_sec": round(games / duration, 3),
        "intents_per_sec": round(actions / duration, 3),
    }


def run(catalog: Catalog, action_target: int, seed: int) -> dict:
    if action_target < 1:
        raise ValueError("action_target должен быть положительным")
    master = random.Random(seed)
    normal_results: list[dict] = []
    kinds: Counter = Counter()
    rejected = 0
    started = time.perf_counter()
    while sum(r["accepted"] for r in normal_results) < action_target:
        match_seed = master.getrandbits(63)
        result = normal_match(catalog, match_seed)
        normal_results.append(result)
        kinds.update(result["kinds"])
        rejected += result["rejected"]
    normal_duration = time.perf_counter() - started

    match_seeds = [r["seed"] for r in normal_results]
    started = time.perf_counter()
    baseline_results = [baseline_match(catalog, s) for s in match_seeds]
    baseline_duration = time.perf_counter() - started

    normal = summarize(normal_results, normal_duration)
    normal["rejected_intents"] = rejected
    normal["action_kinds"] = dict(sorted(kinds.items()))
    baseline = summarize(baseline_results, baseline_duration)
    winner_changes = sum(
        n["winner"] != b["winner"] for n, b in zip(normal_results, baseline_results)
    )
    return {
        "report_version": "1.0.0",
        "report": "normal_bot_vs_greedy_baseline",
        "seed": seed,
        "action_target": action_target,
        "catalog_version": catalog.version,
        "catalog_sha256": catalog.fingerprint(),
        "config": {
            "deck_mode": "split20",
            "start_hand": 3,
            "mana_mode": "player",
            "retaliation": True,
            "board_limit": 7,
            "hand_limit": 10,
            "turn_limit": 60,
            "compensation": "hs_plus",
            "normal_bot_seed": "2 * match_seed + seat",
            "normal_search": "один шаг, только текущие легальные Intent",
        },
        "normal": normal,
        "baseline": {
            "policy": "server.bot.bot_take_turn (неизменённый greedy trade)",
            **baseline,
        },
        "paired_comparison": {
            "same_match_seeds": True,
            "match_seeds_sha256_input": ",".join(map(str, match_seeds)),
            "winner_changed_games": winner_changes,
            "avg_turns_delta_normal_minus_baseline": round(
                normal["avg_turns"] - baseline["avg_turns"], 3
            ),
        },
        "limitations": [
            "Сравнение относится только к split20, hs_plus и зеркальным матчам политик.",
            "Разное число Intent у политик не нормализуется; baseline гоняется на тех же match-seed и том же числе матчей.",
            "Wall time относится к текущей машине и включает Match/snapshot/audit-контракт без файлового NDJSON.",
            "Результат не является баланс-отчётом и не оценивает силу против человека.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--actions", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument(
        "--out", type=Path, default=ROOT / "data" / "normal_bot_report.json"
    )
    args = parser.parse_args()
    catalog = Catalog.load(ROOT / "data" / "card_catalog.json")
    report = run(catalog, args.actions, args.seed)
    args.out.write_text(
        json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    normal = report["normal"]
    baseline = report["baseline"]
    print(
        f"Normal: {normal['games']} матчей, {normal['accepted_intents']} принятых Intent, "
        f"отклонено {normal['rejected_intents']}, незавершено {normal['unfinished_games']}, "
        f"{normal['duration_sec']} с, {normal['intents_per_sec']} Intent/с"
    )
    print(
        f"Baseline: {baseline['games']} матчей на тех же seed, "
        f"{baseline['accepted_intents']} Intent, {baseline['duration_sec']} с"
    )
    print(f"Отчёт: {args.out}")


if __name__ == "__main__":
    main()
