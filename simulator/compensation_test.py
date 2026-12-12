# -*- coding: utf-8 -*-
"""Замер вариантов компенсации второму игроку против WR1 (повестка баланса).

Варианты: none (база), card (+1 карта), coin (монетка), coin_card (оба).
Конфиг — как у balance_report: split20, рука 3, бот trade, seed=7.

Запуск: python simulator/compensation_test.py [--games 50000] [--seed 7]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from game_core.engine import COMPENSATIONS, Engine  # noqa: E402
from simulator.greedy_bot import GreedyBot  # noqa: E402
from simulator.run_calibration import build_decks  # noqa: E402

TARGET_WR1 = (50.0, 55.0)  # целевой коридор преимущества первого хода


def play_match(catalog: Catalog, seed: int, compensation: str) -> dict:
    rng = random.Random(seed)
    deck0, deck1 = build_decks(rng, catalog.ids, "split20", 30, 2)
    eng = Engine(catalog, deck0, deck1, seed=seed, match_id=f"comp-{seed}",
                 compensation=compensation)
    eng.start()
    bot = GreedyBot(style="trade")
    while eng.state.phase != "game_over":
        bot.take_turn(eng)
    return {"winner": eng.state.winner, "turns": eng.state.turn}


def measure(catalog: Catalog, compensation: str, games: int, seed: int) -> dict:
    master = random.Random(seed)
    seeds = [master.getrandbits(63) for _ in range(games)]
    p0 = draws = turns = 0
    coin_played = 0
    for s in seeds:
        m = play_match(catalog, s, compensation)
        turns += m["turns"]
        if m["winner"] == 0:
            p0 += 1
        elif m["winner"] == "draw":
            draws += 1
    return {
        "compensation": compensation,
        "wr1": round(100.0 * p0 / games, 2),
        "draws_pct": round(100.0 * draws / games, 2),
        "avg_turns": round(turns / games, 2),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Замер компенсации второму игроку")
    ap.add_argument("--games", type=int, default=50000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=str(ROOT / "data" / "compensation_report.json"))
    args = ap.parse_args()

    catalog = Catalog.load(ROOT / "data" / "card_catalog.json")
    results = []
    for comp in COMPENSATIONS:
        t0 = time.time()
        r = measure(catalog, comp, args.games, args.seed)
        r["duration_sec"] = round(time.time() - t0, 1)
        ok = TARGET_WR1[0] <= r["wr1"] <= TARGET_WR1[1]
        r["in_target"] = ok
        results.append(r)
        mark = " ← ЦЕЛЬ 50–55%" if ok else ""
        print(f"{comp:>10}: WR1 {r['wr1']:>6.2f}%  ничьи {r['draws_pct']:>4.1f}%  "
              f"длина {r['avg_turns']:>5.2f}  ({r['duration_sec']}с){mark}")

    doc = {
        "report": "compensation",
        "games": args.games, "seed": args.seed,
        "config": {"deck_mode": "split20", "style": "trade", "start_hand": 3},
        "target_wr1": list(TARGET_WR1),
        "results": results,
    }
    Path(args.out).write_text(json.dumps(doc, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    print(f"\nОтчёт: {args.out}")


if __name__ == "__main__":
    main()
