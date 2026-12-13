# -*- coding: utf-8 -*-
"""Детерминированная проверка NDJSON-replay без записи рабочих данных.

Запуск: python -m server.replay verify data/audit/match_42.ndjson
        [--catalog data/card_catalog.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from server.match import REPLAY_VERSION, Match, Reject  # noqa: E402


class ReplayError(Exception):
    """Формат, версия или каталог не позволяют выполнить replay."""


class ReplayDivergence(Exception):
    """Состояние при повторном проигрывании отличается от журнала."""


def _read_records(path: str | Path) -> list[dict]:
    records = []
    try:
        with Path(path).open(encoding="utf-8") as f:
            for line_no, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError as e:
                    raise ReplayError(f"строка {line_no}: некорректный JSON: {e}") from e
                if not isinstance(rec, dict):
                    raise ReplayError(f"строка {line_no}: запись не является объектом")
                records.append(rec)
    except OSError as e:
        raise ReplayError(f"не удалось прочитать replay: {e}") from e
    if not records:
        raise ReplayError("replay пуст")
    return records


def _matching_catalog(base: Catalog, header: dict) -> Catalog:
    """Подобрать базовый каталог или его вариант с generic-картами."""
    candidates = [base]
    if not any(cid >= 9000 for cid in base.ids):
        try:
            from scanner.deck_builder import catalog_with_generics
            candidates.append(catalog_with_generics(base))
        except ImportError:
            pass
    expected_version = header.get("catalog_version")
    expected_hash = header.get("catalog_sha256")
    for catalog in candidates:
        if (catalog.version == expected_version
                and catalog.fingerprint() == expected_hash):
            return catalog
    raise ReplayError(
        "каталог не совпадает с replay: "
        f"ожидались version={expected_version}, sha256={expected_hash}"
    )


def _require(rec: dict, field: str, index: int):
    if field not in rec:
        raise ReplayError(f"запись {index}: отсутствует поле {field}")
    return rec[field]


def verify_replay(path: str | Path, catalog: Catalog) -> dict:
    """Проиграть журнал и сверить хеш после каждого Intent.

    Функция только читает файл. Match создаётся без audit_dir, поэтому
    проверка не создаёт и не дополняет журналы, БД или снапшоты.
    """
    records = _read_records(path)
    header = records[0]
    if header.get("type") != "match_start":
        raise ReplayError("первая запись не match_start")
    if header.get("replay_version") != REPLAY_VERSION:
        raise ReplayError(
            f"неподдерживаемая replay_version: {header.get('replay_version')!r}"
        )
    if any(r.get("type") == "match_start" for r in records[1:]):
        raise ReplayError("в файле больше одной записи match_start")

    try:
        match_catalog = _matching_catalog(catalog, header)
        decks = _require(header, "decks", 0)
        if not isinstance(decks, list) or len(decks) != 2:
            raise ReplayError("match_start.decks должен содержать две колоды")
        match = Match(
            match_catalog, decks[0], decks[1],
            seed=_require(header, "seed", 0),
            match_id=str(_require(header, "match_id", 0)),
            player_ids=tuple(_require(header, "players", 0)),
            engine_config=_require(header, "engine_config", 0),
            audit_dir=None,
        )
    except ReplayError:
        raise
    except (KeyError, TypeError, ValueError) as e:
        raise ReplayError(f"некорректный match_start: {e}") from e

    # match_start фиксирует состояние до события start, поэтому его seq=0,
    # а после конструктора Match уже имеет seq=1. Хешируем именно контрактную
    # предстартовую точку, не изменяя восстановленное игровое состояние.
    initial_snapshot = match.snapshot()
    initial_snapshot["seq"] = _require(header, "seq", 0)
    initial_payload = json.dumps(
        initial_snapshot, ensure_ascii=False,
        sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    actual_initial_hash = hashlib.sha256(initial_payload).hexdigest()
    if actual_initial_hash != _require(header, "state_hash", 0):
        raise ReplayDivergence("начальное состояние не совпадает с match_start")

    accepted = rejected = 0
    for index, rec in enumerate(records[1:], 2):
        rtype = rec.get("type")
        if rtype not in ("intent", "rejected"):
            continue
        actor = _require(rec, "actor", index)
        action = _require(rec, "action", index)
        seq_expected = _require(rec, "seq_expected", index)
        before_hash = match.state_hash()
        if rtype == "rejected" and "before_state_hash" in rec:
            if rec["before_state_hash"] != before_hash:
                raise ReplayDivergence(
                    f"запись {index}: состояние перед отклонённым Intent не совпадает"
                )
        try:
            match.apply_intent(actor, action, seq_expected)
        except Reject as e:
            if rtype != "rejected":
                raise ReplayDivergence(
                    f"запись {index}: принятый в журнале Intent отклонён: {e.code}"
                ) from e
            if rec.get("code") != e.code:
                raise ReplayDivergence(
                    f"запись {index}: код отказа {e.code}, ожидался {rec.get('code')}"
                )
            rejected += 1
        else:
            if rtype != "intent":
                raise ReplayDivergence(
                    f"запись {index}: отклонённый в журнале Intent неожиданно принят"
                )
            accepted += 1

        expected_seq = _require(rec, "seq", index)
        expected_hash = _require(rec, "state_hash", index)
        if match.seq != expected_seq:
            raise ReplayDivergence(
                f"запись {index}: seq={match.seq}, ожидался {expected_seq}"
            )
        actual_hash = match.state_hash()
        if actual_hash != expected_hash:
            raise ReplayDivergence(
                f"запись {index}: state_hash={actual_hash}, ожидался {expected_hash}"
            )
        if rtype == "rejected" and actual_hash != before_hash:
            raise ReplayDivergence(
                f"запись {index}: отклонённый Intent изменил состояние"
            )

    return {
        "match_id": match.match_id,
        "accepted_intents": accepted,
        "rejected_intents": rejected,
        "seq": match.seq,
        "over": match.over,
        "winner": match.winner,
        "state_hash": match.state_hash(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Проверка детерминированного replay")
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify", help="проиграть NDJSON и сверить все хеши")
    verify.add_argument("path", type=Path)
    verify.add_argument("--catalog", type=Path,
                        default=ROOT / "data" / "card_catalog.json")
    args = parser.parse_args()

    try:
        catalog = Catalog.load(args.catalog)
        result = verify_replay(args.path, catalog)
    except ReplayDivergence as e:
        print(f"REPLAY РАСХОДИТСЯ: {e}", file=sys.stderr)
        return 1
    except (ReplayError, OSError, ValueError) as e:
        print(f"REPLAY НЕВОЗМОЖЕН: {e}", file=sys.stderr)
        return 2

    print(
        "REPLAY СОВПАЛ: "
        f"match={result['match_id']} accepted={result['accepted_intents']} "
        f"rejected={result['rejected_intents']} seq={result['seq']} "
        f"over={result['over']} hash={result['state_hash']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
