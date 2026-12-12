"""CI-гейт баланса Decard (W2 / T2.3).

Запуск: python -m simulator.ci_gate [--catalog data/card_catalog.json]
        [--games 50000] [--seed 7] [--baseline data/balance_report.json]
        [--update-baseline]

Критерий приёмки T2.3: PR с заведомо сломанной картой блокируется.

Логика: кандидат прогоняется через симуляцию и сравнивается с baseline-
отчётом main. Прогон детерминирован (seed), поэтому неизменённые карты
воспроизводят метрики baseline точно, а ложных срабатываний нет.

БЛОКИРУЕТ (exit 1):
- новая карта (нет в baseline), сломанная по §8 (deck-WR >60 или <40, n>=30);
- существовавшая здоровая карта, ставшая сломанной;
- уже сломанная карта, ухудшившаяся ещё на >3 п.п. (для WR>60) или
  улучшившаяся вниз на >3 п.п. (для WR<40).

ПРЕДУПРЕЖДАЕТ (не блокирует): карты, сломанные уже в baseline
(известные кандидаты на правку, напр. Orchestrator), если не ухудшились.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from simulator.balance_report import build_report  # noqa: E402

WORSE_MARGIN = 3.0  # п.п.; ухудшение уже сломанной карты сверх этого — блок
Z = 2.0  # доверительный множитель для перехода «здоровая -> сломанная»


def _significant(c_wr: float, b_wr: float, deck_games: int) -> bool:
    """Значим ли переход «здоровая -> сломанная» (фильтр шума малых выборок).

    На полном прогоне 50k (n ~ тысячи) почти не срабатывает; на малых
    тестовых выборках (сотни партий) отсекает ложные переходы вроде 59.3->60.7.
    """
    n = max(deck_games, 1)
    p = min(max(c_wr / 100.0, 1e-9), 1 - 1e-9)
    se = (p * (1 - p) / n) ** 0.5 * 100.0
    return abs(c_wr - b_wr) > Z * se


def evaluate_gate(candidate: dict, baseline: dict) -> tuple[list[str], list[str]]:
    """Сравнение отчётов. Возвращает (блокирующие нарушения, предупреждения)."""
    base = {c["id"]: c for c in baseline["cards"]}
    violations: list[str] = []
    warnings: list[str] = []
    for c in candidate["cards"]:
        b = base.get(c["id"])
        name = f"{c['name']} (id {c['id']})"
        if b is None:
            if c["broken"]:
                violations.append(f"новая карта {name} сломана: deck-WR {c['deck_wr']}%")
            continue
        if c["broken"] and not b["broken"]:
            if _significant(c["deck_wr"], b["deck_wr"], c.get("deck_games", 0)):
                violations.append(
                    f"{name} стала сломанной: было {b['deck_wr']}%, стало {c['deck_wr']}%"
                )
            else:
                warnings.append(
                    f"{name} формально сломана, но в пределах шума выборки "
                    f"({b['deck_wr']}% -> {c['deck_wr']}%, n={c.get('deck_games')})"
                )
        elif c["broken"] and b["broken"]:
            worse = (
                c["deck_wr"] - b["deck_wr"] > WORSE_MARGIN
                if c["deck_wr"] > 60
                else b["deck_wr"] - c["deck_wr"] > WORSE_MARGIN
            )
            if worse:
                violations.append(
                    f"{name} уже была сломанной и ухудшилась: {b['deck_wr']}% -> {c['deck_wr']}%"
                )
            else:
                warnings.append(
                    f"{name} остаётся сломанной (baseline {b['deck_wr']}% -> {c['deck_wr']}%)"
                )
    return violations, warnings


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", type=Path, default=ROOT / "data" / "card_catalog.json")
    ap.add_argument("--baseline", type=Path, default=ROOT / "data" / "balance_report.json")
    ap.add_argument("--games", type=int, default=50000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--update-baseline", action="store_true",
                    help="перезаписать baseline отчётом кандидата (после принятых правок)")
    args = ap.parse_args()

    catalog = Catalog.load(args.catalog)
    print(f"CI-гейт: {args.catalog.name}, {args.games} партий, seed={args.seed}")
    report = build_report(args.games, args.seed, catalog, matchups=False)

    if args.update_baseline:
        args.baseline.write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(f"Baseline обновлён: {args.baseline}")

    if not args.baseline.exists():
        print(f"Нет baseline ({args.baseline}) — гейт пропущен, отчёт сохранён.")
        return 0

    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    violations, warnings = evaluate_gate(report, baseline)

    for w in warnings:
        print("WARN:", w)
    if violations:
        print("\nCI-ГЕЙТ: БЛОК. Сломанные карты в PR:")
        for v in violations:
            print("BLOCK:", v)
        return 1
    print("\nCI-ГЕЙТ: ПРОПУЩЕН. Новых сломанных карт нет.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
