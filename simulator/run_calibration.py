"""Калибровка ядра против эталонных метрик AGENTS.md §4.

Запуск: python -m simulator.run_calibration [--games 3000] [--seed 7]

Эталон v1 (с 2026-12-05) — сам движок game_core при правилах ADR-0002:
бой с ответным уроном (классика ККИ), лимиты стол 7 / рука 10,
мана min(10, ход игрока), колоды split-20, бот — жадный размен (trade).
  first-player winrate = 78.3% | средняя длина = 7.84 раунда (15.7 хода)
  Ключевые карты (deck-WR): Orchestrator (id 56) ~61%, DeepSeek R1 (id 9) ~45%,
  Planner (id 41) ~47%.

Толерантность: ±1.5 п.п. для winrate, ±1.5% для длины.

Детерминизм: master-seed порождает сид каждой партии; колоды и тасовка
определяются сидом партии, поэтому весь прогон воспроизводим.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from game_core.engine import Engine  # noqa: E402
from simulator.greedy_bot import GreedyBot  # noqa: E402

# Замороженные допущения v1 (ADR-0002, решения владельца 2026-12-05:
# ответный урон — классика ККИ, бот — жадный размен, колоды split-20)
DECK_MODE = "split20"  # split20: каталог тасуется, игроки берут непересекающиеся [0:20]/[20:40]
DECK_SIZE = 30  # для режима sample
COPIES = 2
START_HAND = 3
BOT_STYLE = "trade"
# Правило ядра (ADR-0006): компенсация второму игроку по умолчанию в симуляциях
DEFAULT_COMPENSATION = "hs_plus"

# Эталон §4 (v1, game_core, 2026-12-05)
REF_FIRST_WR = 78.3
REF_AVG_ROUNDS = 7.84
REF_CARDS = {56: ("Orchestrator", 61.0), 9: ("DeepSeek R1", 45.3), 41: ("Planner", 47.3)}
TOL_PP = 1.5  # процентных пункта
TOL_REL = 0.015  # относительных


def build_deck(rng: random.Random, card_ids: list[int], deck_size: int, copies: int) -> list[int]:
    pool = card_ids * copies
    return rng.sample(pool, deck_size)


def build_decks(rng: random.Random, card_ids: list[int], mode: str, deck_size: int, copies: int):
    """Обе колоды партии. split20 — непересекающиеся половины тасованного каталога."""
    if mode == "split20":
        pool = card_ids[:]
        rng.shuffle(pool)
        return pool[:20], pool[20:40]
    if mode == "sample":
        return (
            build_deck(rng, card_ids, deck_size, copies),
            build_deck(rng, card_ids, deck_size, copies),
        )
    raise ValueError(f"неизвестный deck_mode: {mode}")


def play_match(
    catalog: Catalog, seed: int, deck_mode: str, deck_size: int, copies: int,
    start_hand: int, style: str, compensation: str = DEFAULT_COMPENSATION,
) -> dict:
    """Одна партия жадных ботов."""
    rng = random.Random(seed)
    deck0, deck1 = build_decks(rng, catalog.ids, deck_mode, deck_size, copies)
    eng = Engine(
        catalog, deck0, deck1, seed=seed, match_id=f"sim-{seed}", start_hand=start_hand,
        compensation=compensation,
    )
    eng.start()
    bot = GreedyBot(style=style)
    while eng.state.phase != "game_over":
        bot.take_turn(eng)
    played = ({0: set(), 1: set()})
    for ev in eng.log:
        if ev[0] == "play":
            played[ev[1]].add(ev[2])
    return {
        "winner": eng.state.winner,
        "turns": eng.state.turn,
        "decks": (deck0, deck1),
        "played": played,
    }


def run(
    games: int,
    seed: int,
    deck_mode: str = DECK_MODE,
    deck_size: int = DECK_SIZE,
    copies: int = COPIES,
    start_hand: int = START_HAND,
    style: str = BOT_STYLE,
    collect_matchups: bool = False,
    catalog: Catalog | None = None,
    compensation: str = DEFAULT_COMPENSATION,
) -> dict:
    if catalog is None:
        catalog = Catalog.load(ROOT / "data" / "card_catalog.json")
    master = random.Random(seed)
    match_seeds = [master.getrandbits(63) for _ in range(games)]

    p0_wins = draws = 0
    total_turns = 0
    deck_games: dict[int, int] = {}
    deck_wins: dict[int, int] = {}
    play_games: dict[int, int] = {}
    play_wins: dict[int, int] = {}
    # матчапы: mu[a][b] = [games, wins_a] — карта a в колоде против карты b
    mu: dict[int, dict[int, list]] = {}

    for s in match_seeds:
        m = play_match(catalog, s, deck_mode, deck_size, copies, start_hand, style,
                       compensation)
        total_turns += m["turns"]
        winner = m["winner"]
        if winner == 0:
            p0_wins += 1
        elif winner == "draw":
            draws += 1
        for pi in (0, 1):
            won = winner == pi
            for cid in set(m["decks"][pi]):
                deck_games[cid] = deck_games.get(cid, 0) + 1
                deck_wins[cid] = deck_wins.get(cid, 0) + won
            for cid in m["played"][pi]:
                play_games[cid] = play_games.get(cid, 0) + 1
                play_wins[cid] = play_wins.get(cid, 0) + won
        if collect_matchups:
            for a in set(m["decks"][0]):
                row = mu.setdefault(a, {})
                for b in set(m["decks"][1]):
                    cell = row.setdefault(b, [0, 0])
                    cell[0] += 1
                    cell[1] += winner == 0
            for b in set(m["decks"][1]):
                row = mu.setdefault(b, {})
                for a in set(m["decks"][0]):
                    cell = row.setdefault(a, [0, 0])
                    cell[0] += 1
                    cell[1] += winner == 1

    def wr_table(games_t, wins_t):
        return {
            cid: {"games": games_t[cid], "wr": round(100.0 * wins_t.get(cid, 0) / games_t[cid], 2)}
            for cid in sorted(games_t)
        }

    result = {
        "games": games,
        "seed": seed,
        "config": {
            "deck_mode": deck_mode,
            "deck_size": deck_size,
            "copies": copies,
            "start_hand": start_hand,
            "bot_style": style,
            "mana_mode": "player",
            "retaliation": True,
            "compensation": compensation,
        },
        "first_player_winrate": round(100.0 * p0_wins / games, 2),
        "avg_turns": round(total_turns / games, 3),
        "avg_rounds": round(total_turns / games / 2, 3),
        "draws": draws,
        "card_winrate_in_deck": wr_table(deck_games, deck_wins),
        "card_winrate_played": wr_table(play_games, play_wins),
    }
    if collect_matchups:
        result["matchups"] = {
            a: {b: {"games": g, "wr": round(100.0 * w / g, 2)} for b, (g, w) in row.items()}
            for a, row in mu.items()
        }
    return result


def check(result: dict) -> list[str]:
    """Сверка с §4. Возвращает список расхождений (пусто = эталон воспроизведён)."""
    problems = []
    wr = result["first_player_winrate"]
    if abs(wr - REF_FIRST_WR) > TOL_PP:
        problems.append(f"first-player WR {wr}% вне {REF_FIRST_WR}±{TOL_PP}")
    rounds = result["avg_rounds"]
    if abs(rounds - REF_AVG_ROUNDS) / REF_AVG_ROUNDS > TOL_REL:
        problems.append(f"средняя длина {rounds} раунда вне {REF_AVG_ROUNDS}±{TOL_REL*100}%")
    for cid, (name, ref_wr) in REF_CARDS.items():
        # каноническая метрика — deck-WR (больший n, стабильнее); played-WR — справочно
        deck_wr = result["card_winrate_in_deck"].get(cid, {}).get("wr")
        if deck_wr is None or abs(deck_wr - ref_wr) > TOL_PP:
            problems.append(f"{name} (id {cid}) deck-WR {deck_wr}% вне ~{ref_wr}±{TOL_PP}")
    return problems


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--deck-mode", default=DECK_MODE, choices=["split20", "sample"])
    ap.add_argument("--deck-size", type=int, default=DECK_SIZE)
    ap.add_argument("--copies", type=int, default=COPIES)
    ap.add_argument("--start-hand", type=int, default=START_HAND)
    ap.add_argument("--style", default=BOT_STYLE, choices=["face", "trade", "trade_any"])
    ap.add_argument("--out", type=Path, default=None, help="куда записать JSON-отчёт")
    ap.add_argument(
        "--catalog", type=Path, default=None,
        help="каталог для калибровки (по умолчанию data/card_catalog.json; "
             "эталон §4 воспроизводится на ядре: data/card_catalog_core.json)",
    )
    args = ap.parse_args()

    catalog = Catalog.load(args.catalog) if args.catalog else None
    result = run(
        args.games, args.seed, args.deck_mode, args.deck_size, args.copies,
        args.start_hand, args.style, catalog=catalog,
    )
    problems = check(result)

    cfg = result["config"]
    print(
        f"Партий: {result['games']} (seed={result['seed']}, колоды {cfg['deck_mode']}, "
        f"рука {cfg['start_hand']}, бот {cfg['bot_style']}, мана {cfg['mana_mode']}, "
        f"ответка {cfg['retaliation']}), ничьих: {result['draws']}"
    )
    print(f"first-player winrate: {result['first_player_winrate']}%  (эталон {REF_FIRST_WR}±{TOL_PP})")
    print(
        f"средняя длина:        {result['avg_turns']} хода = {result['avg_rounds']} раунда  "
        f"(эталон {REF_AVG_ROUNDS}±{TOL_REL*100}%)"
    )
    for cid, (name, ref_wr) in REF_CARDS.items():
        d = result["card_winrate_in_deck"].get(cid, {})
        pl = result["card_winrate_played"].get(cid, {})
        print(
            f"  {name} (id {cid}): deck-WR {d.get('wr')}%(n={d.get('games')})  "
            f"played-WR {pl.get('wr')}%(n={pl.get('games')})  (эталон ~{ref_wr}%)"
        )
    print()
    if problems:
        print("ЭТАЛОН НЕ ВОСПРОИЗВЕДЁН:")
        for p in problems:
            print(" -", p)
    else:
        print("ЭТАЛОН ВОСПРОИЗВЕДЁН в пределах толерантности §4.")

    if args.out:
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Отчёт записан: {args.out}")


if __name__ == "__main__":
    main()
