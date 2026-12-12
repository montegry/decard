"""Генератор отчёта баланса Decard (W2 / T2.1).

Запуск: python -m simulator.balance_report [--games 50000] [--seed 7]
                                          [--out data/balance_report.json]

Критерий T2.1: 50k партий < 10 минут, детерминизм по seed, отчёт JSON.
Отчёт — единый источник данных для дашборда (T2.2) и CI-гейта (T2.3).

Флаги §8: карта с deck-WR > 60% или < 40% при n >= 30 — кандидат на правку.
Линтер §2: для существ attack+health ≈ 2*cost+1 (delta — отклонение).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from simulator.run_calibration import run  # noqa: E402

BROKEN_HIGH = 60.0
BROKEN_LOW = 40.0
MIN_GAMES = 30
REPORT_VERSION = "1.0.0"


def build_report(games: int, seed: int, catalog: Catalog, matchups: bool = True) -> dict:
    started = time.perf_counter()
    result = run(games, seed, collect_matchups=matchups, catalog=catalog)
    duration = time.perf_counter() - started

    deck_wr = result["card_winrate_in_deck"]
    played_wr = result["card_winrate_played"]

    cards = []
    for cid_s, d in deck_wr.items():
        cid = int(cid_s)
        card = catalog[cid]
        row = {
            "id": cid,
            "name": card.name,
            "type": card.type,
            "cost": card.cost,
            "deck_games": d["games"],
            "deck_wr": d["wr"],
            "broken": d["games"] >= MIN_GAMES and (d["wr"] > BROKEN_HIGH or d["wr"] < BROKEN_LOW),
        }
        p = played_wr.get(cid_s)
        if p:
            row["played"] = p["games"]
            row["played_wr"] = p["wr"]
        if card.is_creature:
            row["role"] = "creature"
            row["stats"] = f"{card.attack}/{card.health}"
            row["stat_delta"] = card.attack + card.health - (2 * card.cost + 1)
        else:
            row["role"] = "spell:" + card.spell.kind
        cards.append(row)
    cards.sort(key=lambda r: -r["deck_wr"])

    return {
        "report_version": REPORT_VERSION,
        "catalog_version": catalog.version,
        "games": result["games"],
        "seed": result["seed"],
        "config": result["config"],
        "duration_sec": round(duration, 2),
        "games_per_sec": round(result["games"] / duration, 1),
        "first_player_winrate": result["first_player_winrate"],
        "avg_turns": result["avg_turns"],
        "avg_rounds": result["avg_rounds"],
        "draws": result["draws"],
        "broken_cards": [
            {"id": c["id"], "name": c["name"], "deck_wr": c["deck_wr"]}
            for c in cards
            if c["broken"]
        ],
        "cards": cards,
        "matchups": result.get("matchups", {}),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=50000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "balance_report.json")
    ap.add_argument("--no-matchups", action="store_true", help="не собирать матрицу матчапов")
    args = ap.parse_args()

    catalog = Catalog.load(ROOT / "data" / "card_catalog.json")
    report = build_report(args.games, args.seed, catalog, matchups=not args.no_matchups)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"Партий: {report['games']} за {report['duration_sec']}с ({report['games_per_sec']}/с)")
    print(f"WR1 {report['first_player_winrate']}% | длина {report['avg_rounds']} раунда | ничьих {report['draws']}")
    if report["broken_cards"]:
        print("Сломанные карты (§8):")
        for c in report["broken_cards"]:
            print(f" - {c['name']} (id {c['id']}): deck-WR {c['deck_wr']}%")
    else:
        print("Сломанных карт не найдено.")
    print(f"Отчёт: {args.out}")


if __name__ == "__main__":
    main()
