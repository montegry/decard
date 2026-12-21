# -*- coding: utf-8 -*-
"""Парный эксперимент компенсации первого игрока (только simulator, не production).

Все варианты используют одинаковые match-seed, каталог, колоды split20 и бота
trade. A=hs_plus (текущие правила), B=card, C=coin. Отдельного режима «только
пропуск добора» нет: D измеряется как добавление пропуска hs_plus vs coin_card.

Запуск: python -m simulator.compensation_test --games 10000 --seed 7
Результат по умолчанию: data/first_player_experiment.json (не balance_report).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from game_core.engine import COMPENSATIONS, Engine  # noqa: E402
from simulator.greedy_bot import GreedyBot  # noqa: E402
from simulator.run_calibration import build_decks  # noqa: E402

TARGET_WR1 = (50.0, 55.0)  # ориентир, а не единственный критерий выбора
VARIANT_LABELS = {
    "hs_plus": "A_current_hs_plus",
    "card": "B_second_player_extra_card",
    "coin": "C_second_player_coin",
    "coin_card": "reference_coin_card",
    "none": "reference_no_compensation",
}


def play_match(catalog: Catalog, seed: int, compensation: str) -> dict:
    """Одна партия существующего Engine; правила здесь не изменяются."""
    rng = random.Random(seed)
    deck0, deck1 = build_decks(rng, catalog.ids, "split20", 30, 2)
    eng = Engine(catalog, deck0, deck1, seed=seed, match_id=f"comp-{seed}",
                 compensation=compensation)
    eng.start()
    bot = GreedyBot(style="trade")
    while eng.state.phase != "game_over":
        bot.take_turn(eng)
    return {"winner": eng.state.winner, "turns": eng.state.turn}


def seeds_digest(seeds: list[int]) -> str:
    payload = json.dumps(seeds, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(payload).hexdigest()


def wilson95(successes: int, games: int) -> list[float]:
    """Wilson 95% interval для доли побед P0, в процентах."""
    z = 1.96
    p = successes / games
    denominator = 1 + z * z / games
    center = (p + z * z / (2 * games)) / denominator
    half = (z * statistics.sqrt(p * (1 - p) / games + z * z / (4 * games * games))
            / denominator)
    return [round(100 * (center - half), 2), round(100 * (center + half), 2)]


def measure_series(catalog: Catalog, compensation: str, games: int,
                   seed: int) -> tuple[dict, list[dict]]:
    if games < 2:
        raise ValueError("для сравнения длины нужно минимум 2 матча")
    master = random.Random(seed)
    seeds = [master.getrandbits(63) for _ in range(games)]
    outcomes = []
    started = time.perf_counter()
    for match_seed in seeds:
        outcomes.append(play_match(catalog, match_seed, compensation))
    duration = time.perf_counter() - started

    completed = len(outcomes)
    p0_wins = sum(m["winner"] == 0 for m in outcomes)
    p1_wins = sum(m["winner"] == 1 for m in outcomes)
    draws = sum(m["winner"] == "draw" for m in outcomes)
    turns = [m["turns"] for m in outcomes]
    quartiles = statistics.quantiles(turns, n=4, method="inclusive")
    summary = {
        "variant": VARIANT_LABELS[compensation],
        "compensation": compensation,
        "requested_games": games,
        "actual_games": completed,
        "completed_games": completed,
        "unfinished_games": games - completed,
        "p0_wins": p0_wins,
        "p1_wins": p1_wins,
        "wr1": round(100.0 * p0_wins / completed, 2),
        "wr1_wilson95_pct": wilson95(p0_wins, completed),
        "p1_winrate": round(100.0 * p1_wins / completed, 2),
        "draws": draws,
        "draws_pct": round(100.0 * draws / completed, 2),
        "avg_turns": round(statistics.mean(turns), 3),
        "avg_rounds": round(statistics.mean(turns) / 2, 3),
        "median_turns": round(statistics.median(turns), 3),
        "turn_stdev": round(statistics.pstdev(turns), 3),
        "turn_p25": round(quartiles[0], 3),
        "turn_p75": round(quartiles[2], 3),
        "min_turns": min(turns),
        "max_turns": max(turns),
        "seed_set_sha256": seeds_digest(seeds),
        "duration_sec": round(duration, 2),
        "games_per_sec": round(completed / duration, 1),
        "in_target": TARGET_WR1[0] <= 100.0 * p0_wins / completed <= TARGET_WR1[1],
    }
    return summary, outcomes


def measure(catalog: Catalog, compensation: str, games: int, seed: int) -> dict:
    """Совместимый вход для прежних вызовов: только сводка без серии исходов."""
    return measure_series(catalog, compensation, games, seed)[0]


def paired_comparison(name: str, description: str, variant: str, baseline: str,
                      summaries: dict[str, dict],
                      outcomes: dict[str, list[dict]]) -> dict:
    a, b = summaries[variant], summaries[baseline]
    aa, bb = outcomes[variant], outcomes[baseline]
    if len(aa) != len(bb):
        raise ValueError("paired comparison требует одинаковое число матчей")
    winner_changed = sum(x["winner"] != y["winner"] for x, y in zip(aa, bb))
    p0_to_other = sum(x["winner"] != 0 and y["winner"] == 0
                      for x, y in zip(aa, bb))
    other_to_p0 = sum(x["winner"] == 0 and y["winner"] != 0
                      for x, y in zip(aa, bb))
    return {
        "name": name,
        "description": description,
        "variant": variant,
        "baseline": baseline,
        "n_pairs": len(aa),
        "wr1_delta_pp": round(a["wr1"] - b["wr1"], 2),
        "avg_turns_delta": round(a["avg_turns"] - b["avg_turns"], 3),
        "turn_stdev_delta": round(a["turn_stdev"] - b["turn_stdev"], 3),
        "draws_delta": a["draws"] - b["draws"],
        "winner_changed": winner_changed,
        "winner_changed_pct": round(100.0 * winner_changed / len(aa), 2),
        "p0_win_to_other": p0_to_other,
        "other_to_p0_win": other_to_p0,
        "mean_abs_turn_delta": round(statistics.mean(
            abs(x["turns"] - y["turns"]) for x, y in zip(aa, bb)), 3),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Парный замер компенсации первого игрока")
    ap.add_argument("--games", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", type=Path,
                    default=ROOT / "data" / "first_player_experiment.json")
    args = ap.parse_args()

    catalog = Catalog.load(ROOT / "data" / "card_catalog.json")
    summaries: dict[str, dict] = {}
    outcomes: dict[str, list[dict]] = {}
    for compensation in COMPENSATIONS:
        summary, series = measure_series(catalog, compensation, args.games, args.seed)
        summaries[compensation] = summary
        outcomes[compensation] = series
        print(f"{compensation:>10}: WR1 {summary['wr1']:>6.2f}% "
              f"CI95={summary['wr1_wilson95_pct']}  "
              f"длина {summary['avg_turns']:>6.3f}±{summary['turn_stdev']:.3f}  "
              f"ничьи {summary['draws']}  незавершено {summary['unfinished_games']}  "
              f"({summary['duration_sec']}с)")

    digests = {s["seed_set_sha256"] for s in summaries.values()}
    if len(digests) != 1:
        raise AssertionError("варианты получили разные наборы match-seed")

    specs = [
        ("A_current_vs_none", "Текущий hs_plus против отсутствия компенсации",
         "hs_plus", "none"),
        ("B_card_vs_none", "Одна дополнительная карта второму против none",
         "card", "none"),
        ("C_coin_vs_none", "Одноразовая Монетка второму против none",
         "coin", "none"),
        ("D_skip_first_draw_increment",
         "Маргинальный эффект добавления пропуска добора к coin+card; "
         "standalone skip-first-draw в Engine отсутствует",
         "hs_plus", "coin_card"),
    ]
    comparisons = [paired_comparison(*spec, summaries, outcomes) for spec in specs]
    for comparison in comparisons:
        print(f"{comparison['name']}: ΔWR1 {comparison['wr1_delta_pp']:+.2f} п.п.; "
              f"Δдлины {comparison['avg_turns_delta']:+.3f}; "
              f"смена победителя {comparison['winner_changed_pct']:.2f}%")

    document = {
        "report": "first_player_compensation_paired",
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "games": args.games,
        "seed": args.seed,
        "catalog_version": catalog.version,
        "catalog_sha256": catalog.fingerprint(),
        "config": {
            "deck_mode": "split20",
            "deck_size": 30,
            "copies": 2,
            "start_hand": 3,
            "bot_style": "trade",
            "mana_mode": "player",
            "retaliation": True,
            "current_compensation": "hs_plus",
        },
        "definitions": {
            "wr1": "100 * p0_wins / completed_games; ничьи остаются в знаменателе",
            "turn_stdev": "population standard deviation длины в ходах",
            "unfinished_games": "requested_games минус вернувшиеся завершённые play_match",
            "winner_changed": "число пар с одинаковым match-seed, где изменился winner",
        },
        "target_wr1": list(TARGET_WR1),
        "results": list(summaries.values()),
        "paired_comparisons": comparisons,
        "limitations": [
            "D не существует отдельным compensation-режимом: доступен только "
            "paired increment hs_plus против coin_card, без выделения skip против none.",
            "Результат относится к split20 и детерминированным жадным ботам trade, "
            "а не к человеческим решениям или env-колодам.",
            "Таймаута одного матча нет: нули unfinished_games подтверждают только "
            "полностью вернувшийся прогон, а не доказывают защиту от зависаний.",
            f"Один набор из {args.games} match-seed; Wilson interval учитывает выборку, "
            "но не независимую изменчивость между наборами seed.",
        ],
    }
    args.out.write_text(json.dumps(document, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    print(f"Отчёт: {args.out}")


if __name__ == "__main__":
    main()
