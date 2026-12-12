# -*- coding: utf-8 -*-
"""W6, bake-off: турнир стилей игры (метагейм-анализ).

Каждая пара стилей играет N партий (поровну за первого/второго), считаются
винрейт-матрица и Elo. Вопросы, на которые отвечает отчёт:
- доминирует ли один стиль безответно (>60% против всех) — игра плоская;
- есть ли цикличность (камень-ножницы-бумага) — признак глубины;
- влияние первого хода на каждый стиль.

Запуск: python simulator/bakeoff.py [--games 400] [--seed 7]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from game_core.engine import Engine  # noqa: E402
from simulator.greedy_bot import GreedyBot  # noqa: E402
from simulator.run_calibration import build_decks  # noqa: E402
STYLES = ("face", "trade", "trade_any", "ref35")
ELO_K = 32.0
ELO_START = 1000.0


def play_pair(catalog: Catalog, style0: str, style1: str,
              deck0: list[int], deck1: list[int], seed: int) -> dict:
    """Одна партия style0 (первый) против style1. Возвращает итог."""
    rng = random.Random(seed)
    eng = Engine(catalog, deck0, deck1, seed, match_id="bakeoff")
    bots = [GreedyBot(style0, rng=rng), GreedyBot(style1, rng=rng)]
    eng.start()
    while eng.state.phase != "game_over":
        bots[eng.state.active_player].take_turn(eng)
    return {"winner": eng.state.winner, "turns": eng.state.turn}


def run_bakeoff(catalog: Catalog, games_per_pair: int, seed: int) -> dict:
    rng = random.Random(seed)
    t0 = time.time()
    # матрица: wins[a][b] — победы стиля a над b
    wins = {a: {b: 0.0 for b in STYLES if b != a} for a in STYLES}
    games = {a: {b: 0 for b in STYLES if b != a} for a in STYLES}
    first_wr = {a: {"w": 0, "n": 0} for a in STYLES}
    turns_sum, turns_n = 0, 0
    elo = {a: ELO_START for a in STYLES}

    for a, b in combinations(STYLES, 2):
        for g in range(games_per_pair):
            # чередуем, кто ходит первым
            (s0, s1) = (a, b) if g % 2 == 0 else (b, a)
            deck0, deck1 = build_decks(rng, catalog.ids, mode="sample",
                                       deck_size=30, copies=2)
            r = play_pair(catalog, s0, s1, deck0, deck1, rng.randrange(2**31))
            turns_sum += r["turns"]
            turns_n += 1
            # победитель как стиль
            if r["winner"] in (0, 1):
                wstyle = s0 if r["winner"] == 0 else s1
                lstyle = s1 if r["winner"] == 0 else s0
                wins[wstyle][lstyle] += 1
                if r["winner"] == 0:
                    first_wr[s0]["w"] += 1
                first_wr[s0]["n"] += 1
                score = 1.0
            else:
                wins[a][b] += 0.5
                wins[b][a] += 0.5
                first_wr[s0]["n"] += 1
                score = 0.5
            games[a][b] += 1
            games[b][a] += 1
            # Elo по итогу партии
            ea = 1.0 / (1.0 + 10.0 ** ((elo[b] - elo[a]) / 400.0))
            elo[a] += ELO_K * (score - ea)
            elo[b] += ELO_K * ((1.0 - score) - (1.0 - ea))

    matrix = {}
    for a in STYLES:
        row = {}
        for b in STYLES:
            if a == b:
                continue
            row[b] = round(100.0 * wins[a][b] / games[a][b], 1) if games[a][b] else None
        matrix[a] = row

    overall = {}
    for a in STYLES:
        w = sum(wins[a].values())
        n = sum(games[a].values())
        overall[a] = {
            "winrate": round(100.0 * w / n, 1),
            "games": n,
            "elo": round(elo[a], 1),
            "wr_as_first": round(100.0 * first_wr[a]["w"] / first_wr[a]["n"], 1),
        }

    # выводы
    conclusions = []
    dominant = [a for a in STYLES
                if all(matrix[a][b] > 60 for b in STYLES if b != a)]
    if dominant:
        conclusions.append(f"ДОМИНАНТ: {', '.join(dominant)} >60% против всех — "
                           "игра плоская, нужна правка правил/баланса")
    # цикличность: a бьёт b, b бьёт c, c бьёт a (все >55%)
    cycles = []
    for a, b, c in combinations(STYLES, 3):
        for x, y, z in ((a, b, c), (a, c, b)):
            if matrix[x][y] > 55 and matrix[y][z] > 55 and matrix[z][x] > 55:
                cycles.append(f"{x} > {y} > {z} > {x}")
    if cycles:
        conclusions.append(f"ЦИКЛИЧНОСТЬ (глубина метагейма): {'; '.join(cycles)}")
    if not dominant and not cycles:
        conclusions.append("Явного доминанта и циклов нет: стили близки по силе "
                           "либо глубина определяется картами, а не стилем")
    weak = [a for a in STYLES if overall[a]["winrate"] < 40]
    if weak:
        conclusions.append(f"Слабые стили (<40%): {', '.join(weak)}")

    return {
        "report": "bakeoff",
        "games_per_pair": games_per_pair,
        "seed": seed,
        "total_games": turns_n,
        "avg_turns": round(turns_sum / turns_n, 1),
        "duration_sec": round(time.time() - t0, 1),
        "styles": list(STYLES),
        "matrix_wr": matrix,
        "overall": overall,
        "conclusions": conclusions,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Bake-off стилей игры (W6)")
    ap.add_argument("--games", type=int, default=400,
                    help="партий на пару стилей (по умолч. 400)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=str(ROOT / "data" / "bakeoff_report.json"))
    args = ap.parse_args()

    catalog = Catalog.load(ROOT / "data" / "card_catalog.json")
    rep = run_bakeoff(catalog, args.games, args.seed)
    Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1),
                              encoding="utf-8")

    print(f"Bake-off: {rep['total_games']} партий за {rep['duration_sec']}с, "
          f"средняя длина {rep['avg_turns']} ходов")
    hdr = "стиль \\ против " + "".join(f"{s:>10}" for s in rep["styles"])
    print(hdr)
    for a in rep["styles"]:
        row = f"{a:>15}"
        for b in rep["styles"]:
            row += f"{'—':>10}" if a == b else f"{rep['matrix_wr'][a][b]:>9.1f}%"
        o = rep["overall"][a]
        row += f"  | итог {o['winrate']:>5.1f}%  Elo {o['elo']:>7.1f}  WR1 {o['wr_as_first']}%"
        print(row)
    print("\nВыводы:")
    for c in rep["conclusions"]:
        print(" -", c)
    print(f"\nОтчёт: {args.out}")


if __name__ == "__main__":
    main()
