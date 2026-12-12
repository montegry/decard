# Ревьюер карт (W3 / T3.3): формула §2 + эвристики + данные баланса.
#
# Пять проверок (skills/game-design-reviewer):
#   1. Стоимость: существа — attack+health ≈ 2*cost+1 (отклонение >25% — flag);
#      заклинания — оценка ценности эффекта vs 2*cost (допущения ниже).
#   2. Идентичность категории: model — поздняя угроза (cost>=6), subagent —
#      существо с триггером (keywords/effects), skill — заклинание.
#   3. Читаемость: >=4 ключевых слов или >=4 вложенных условий в DSL — flag.
#   4. Контр-игра: в каталоге должен быть реалистичный ответ (removal или
#      burn >= health). Ответ ищется только в данных, не выдумывается.
#   5. Фан-фактор (эвристика): ванильное существо строго выше формулы — flag
#      («просто большие цифры»).
# Плюс интеграция с balance_report.json: deck-WR >60% или <40% (n>=30) — flag (§8).
#
# Вердикт approve — только если нет ни одного flag.
# CLI: python -m simulator.card_reviewer  →  data/review_report.json + docs/card_review.md
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CATALOG_PATH = ROOT / "data" / "card_catalog.json"
REPORT_PATH = ROOT / "data" / "balance_report.json"
OUT_JSON = ROOT / "data" / "review_report.json"
OUT_MD = ROOT / "docs" / "card_review.md"

COST_DEV_LIMIT = 0.25          # отклонение от формулы больше 25% — flag
WR_MIN_GAMES = 30              # §8: минимум наблюдений для WR-вердикта
MODEL_MIN_COST = 6             # model — поздняя угроза
MAX_KEYWORDS = 3               # >=4 — читаемость страдает
MAX_DSL_CONDITIONS = 3         # >=4 вложенных условий — flag

# Допущения ценности эффектов (в «статах»; 1 карта ≈ 2, removal ≈ 6,
# buff_all считается по типичному столу в 2.5 существа).
SPELL_VALUE = {
    "burn": lambda s: s["dmg"],
    "buff": lambda s: s["atk"] + s["hp"],
    "buff_all": lambda s: round((s["atk"] + s["hp"]) * 2.5),
    "draw": lambda s: 2 * s["n"],
    "removal": lambda s: 6,
}

# Допущение ценности ключевых слов (в «статах»): battlecry_draw тянет карту (≈2),
# charge/taunt — темповый/защитный бонус (≈1). Ключевые слова учитываются
# отдельно от сырой суммы статов, чтобы дешёвая утилита с ключами
# не флаговалась как недобор.
KEYWORD_VALUE = {"charge": 1, "taunt": 1, "battlecry_draw": 2}


def keyword_value(card: dict) -> int:
    return sum(KEYWORD_VALUE.get(k, 0) for k in card.get("keywords", []))


def stat_target(cost: int) -> int:
    return 2 * cost + 1


def cost_deviation(card: dict, with_keywords: bool = True) -> float:
    """Относительное отклонение от формулы §2 (0.0 — точное попадание).

    По умолчанию учитывает ценность ключевых слов (KEYWORD_VALUE).
    """
    target = stat_target(card["cost"])
    actual = card["attack"] + card["health"]
    if with_keywords:
        actual += keyword_value(card)
    return abs(actual - target) / max(target, 1)


def spell_value(card: dict) -> int:
    kind = card["spell"]["kind"]
    return SPELL_VALUE[kind](card["spell"])


def spell_deviation(card: dict) -> float:
    target = 2 * card["cost"]
    return abs(spell_value(card) - target) / max(target, 1)


def dsl_condition_count(card: dict) -> int:
    """Число условий во всех DSL-эффектах карты."""
    return sum(1 for e in card.get("effects", []) if e.get("condition"))


def find_answers(card: dict, catalog: list[dict]) -> list[str]:
    """Реалистичные ответы на существо — только из данных каталога."""
    answers = []
    for other in catalog:
        if other["id"] == card["id"] or "spell" not in other:
            continue
        kind = other["spell"]["kind"]
        if kind == "removal":
            answers.append(other["name"])
        elif kind == "burn" and other["spell"]["dmg"] >= card.get("health", 0):
            answers.append(other["name"])
    return answers


def review_card(card: dict, catalog: list[dict], report_cards: dict[int, dict]) -> dict:
    """Ревью одной карты. Возвращает вердикт, список проблем и рекомендации."""
    flags: list[str] = []
    notes: list[str] = []
    recs: list[str] = []
    is_creature = "attack" in card

    # 1. Стоимость
    if is_creature:
        dev = cost_deviation(card)
        kw = keyword_value(card)
        delta = card["attack"] + card["health"] + kw - stat_target(card["cost"])
        kw_note = f" + ключи {kw}" if kw else ""
        notes.append(f"статы {card['attack']}/{card['health']}{kw_note} vs формула "
                     f"{stat_target(card['cost'])} (delta {delta:+d})")
        if dev > COST_DEV_LIMIT:
            flags.append(f"стоимость: отклонение {dev:.0%} > 25%")
            if delta > 0:
                recs.append(f"убрать {delta} стат(а) или поднять cost")
            else:
                recs.append(f"добавить {-delta} стат(а) или снизить cost")
    else:
        dev = spell_deviation(card)
        notes.append(f"ценность заклинания ~{spell_value(card)} vs 2*cost={2 * card['cost']}")
        if dev > COST_DEV_LIMIT:
            flags.append(f"стоимость: ценность эффекта отклоняется на {dev:.0%} > 25%")
            recs.append("пересчитать силу эффекта или cost")

    # 2. Идентичность категории
    ctype = card["type"]
    if ctype == "model" and card["cost"] < MODEL_MIN_COST:
        flags.append(f"идентичность: model за cost {card['cost']} < {MODEL_MIN_COST} — не поздняя угроза")
        recs.append("поднять cost/статы до поздней угрозы или сменить категорию")
    if ctype == "subagent" and not card.get("keywords") and not card.get("effects"):
        flags.append("идентичность: subagent без триггеров — ванильное существо")
        recs.append("добавить триггер (DSL) или keyword")
    if ctype == "skill" and is_creature:
        flags.append("идентичность: skill-существо; skill — заклинания")
        recs.append("переделать в заклинание или сменить категорию")

    # 3. Читаемость
    n_kw = len(card.get("keywords", []))
    n_cond = dsl_condition_count(card)
    if n_kw > MAX_KEYWORDS:
        flags.append(f"читаемость: {n_kw} ключевых слов")
        recs.append("сократить число ключевых слов")
    if n_cond > MAX_DSL_CONDITIONS:
        flags.append(f"читаемость: {n_cond} условий в DSL")
        recs.append("упростить текст эффекта")

    # 4. Контр-игра (только данные каталога)
    if is_creature:
        answers = find_answers(card, catalog)
        if answers:
            notes.append(f"ответы: {', '.join(answers)}")
        else:
            flags.append("контр-игра: в каталоге нет ответа (removal/burn >= health)")
            recs.append("снизить health или добавить ответ в каталог")

    # 5. Фан-фактор (эвристика: ваниль строго выше формулы)
    if (is_creature and not card.get("keywords") and not card.get("effects")
            and card["attack"] + card["health"] > stat_target(card["cost"])):
        flags.append("фан-фактор: ванильное существо выше формулы — «просто большие цифры»")
        recs.append("вернуть статы в формулу или дать карте решение (keyword/эффект)")

    # 6. Данные баланса (§8)
    rep = report_cards.get(card["id"])
    if rep and rep.get("deck_games", 0) >= WR_MIN_GAMES:
        wr = rep.get("deck_wr")
        notes.append(f"deck-WR {wr}% (n={rep['deck_games']})")
        if wr is not None and (wr > 60 or wr < 40):
            flags.append(f"баланс: deck-WR {wr}% вне 40–60% (§8)")
            recs.append("правка цифр новой версией в card_versions")

    return {
        "id": card["id"],
        "name": card["name"],
        "type": ctype,
        "cost": card["cost"],
        "verdict": "flag" if flags else "approve",
        "flags": flags,
        "notes": notes,
        "recommendations": recs or ["Оставить в текущем виде"],
    }


def review_catalog(catalog: list[dict], report: dict | None = None) -> list[dict]:
    report_cards = {}
    if report:
        report_cards = {c["id"]: c for c in report.get("cards", [])}
    return [review_card(c, catalog, report_cards) for c in catalog]


def to_markdown(reviews: list[dict], catalog_version: str, report_meta: dict | None) -> str:
    lines = [
        "# Ревью карт Decard (T3.3)",
        "",
        f"Каталог v{catalog_version}, карт: {len(reviews)}. "
        f"Approve: {sum(1 for r in reviews if r['verdict'] == 'approve')}, "
        f"flag: {sum(1 for r in reviews if r['verdict'] == 'flag')}.",
    ]
    if report_meta:
        lines.append(f"Данные баланса: {report_meta['games']} партий, seed={report_meta['seed']}.")
    else:
        lines.append("Данные баланса: data/balance_report.json недоступен — "
                     "WR-проверка пропущена (контр-игра по каталогу).")
    lines += [
        "",
        "| Карта | Вердикт | Причины | Рекомендация |",
        "|---|---|---|---|",
    ]
    for r in reviews:
        reasons = "; ".join(r["flags"]) if r["flags"] else "; ".join(r["notes"][:2])
        lines.append(f"| {r['name']} ({r['type']}, {r['cost']}) | {r['verdict']} | "
                     f"{reasons} | {'; '.join(r['recommendations'])} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Ревьюер карт Decard")
    ap.add_argument("--catalog", default=str(CATALOG_PATH))
    ap.add_argument("--report", default=str(REPORT_PATH))
    ap.add_argument("--out-json", default=str(OUT_JSON))
    ap.add_argument("--out-md", default=str(OUT_MD))
    args = ap.parse_args()

    doc = json.loads(Path(args.catalog).read_text(encoding="utf-8"))
    report = None
    if Path(args.report).exists():
        report = json.loads(Path(args.report).read_text(encoding="utf-8"))

    reviews = review_catalog(doc["cards"], report)
    out = {
        "catalog_version": doc["version"],
        "balance_report": {"games": report["games"], "seed": report["seed"]} if report else None,
        "approve": sum(1 for r in reviews if r["verdict"] == "approve"),
        "flag": sum(1 for r in reviews if r["verdict"] == "flag"),
        "reviews": reviews,
    }
    Path(args.out_json).write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    Path(args.out_md).write_text(
        to_markdown(reviews, doc["version"], out["balance_report"]), encoding="utf-8")

    print(f"Ревью завершено: {out['approve']} approve, {out['flag']} flag "
          f"из {len(reviews)} карт")
    print(f"JSON: {args.out_json}")
    print(f"Отчёт: {args.out_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
