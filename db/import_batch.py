# Импорт батча новых карт в каталог (W7, ADR-0004).
#
# Батч — JSON-файл в data/batches/: {"batch", "target_version", "cards": [...]}.
# Числа карт живут только в данных (§0.4). Проверки перед вставкой:
#   * каждая карта валидна по card.schema.json;
#   * id свободен и лежит в диапазоне своей категории (ADR-0004);
#   * батч атомарен: любая ошибка — ничего не вставлено.
# После импорта: bump catalog_version и экспорт data/card_catalog.json.
#
# CLI: python -m db.import_batch data/batches/models_batch1.json
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import jsonschema  # noqa: E402

from db.catalog_db import CATALOG_PATH, CatalogDB  # noqa: E402

# Диапазоны id по категориям (ADR-0004)
ID_RANGES = {
    "model": (1, 999),
    "mcp": (1000, 2999),
    "subagent": (3000, 3999),
    "skill": (4000, 5999),
    "neutral": (9000, 9099),
}

CARD_SCHEMA = json.loads(
    (ROOT / "game_core" / "schemas" / "card.schema.json").read_text(encoding="utf-8")
)


def validate_batch(batch: dict, db: CatalogDB) -> list[str]:
    """Ошибки батча списком; пустой список — батч валиден."""
    errors = []
    seen = set()
    for c in batch["cards"]:
        try:
            jsonschema.validate(c, CARD_SCHEMA)
        except jsonschema.ValidationError as e:
            errors.append(f"id {c.get('id')}: схема: {e.message}")
            continue
        lo, hi = ID_RANGES[c["type"]]
        if not lo <= c["id"] <= hi:
            errors.append(f"id {c['id']} вне диапазона {c['type']} ({lo}–{hi})")
        if c["id"] in seen:
            errors.append(f"id {c['id']} дублируется внутри батча")
        seen.add(c["id"])
        if db._conn.execute(
            "SELECT 1 FROM cards WHERE id = ?", (c["id"],)
        ).fetchone():
            errors.append(f"id {c['id']} уже занят в каталоге")
    return errors


def import_batch(batch_path: str | Path, db: CatalogDB) -> dict:
    """Импорт одной транзакцией; экспорт заменяется атомарно."""
    import os
    import tempfile

    batch = json.loads(Path(batch_path).read_text(encoding="utf-8"))
    errors = validate_batch(batch, db)
    if errors:
        raise ValueError("батч отклонён:\n  " + "\n  ".join(errors))
    tmp_path = None
    try:
        with db._conn:
            for c in batch["cards"]:
                db.add_card(c, commit=False)
            if batch.get("target_version"):
                db.set_catalog_version(batch["target_version"], commit=False)
            doc = db.export_catalog()
            CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                prefix=f".{CATALOG_PATH.name}.", suffix=".tmp",
                dir=CATALOG_PATH.parent)
            tmp_path = Path(tmp_name)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
        os.replace(tmp_path, CATALOG_PATH)
        tmp_path = None
        return doc
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="Импорт батча карт в каталог")
    ap.add_argument("batch", help="путь к data/batches/*.json")
    args = ap.parse_args()

    db = CatalogDB()
    try:
        doc = import_batch(args.batch, db)
    finally:
        db.close()
    print(f"Импортировано. Каталог v{doc['version']}: {len(doc['cards'])} карт")
    print(f"Экспорт: {CATALOG_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
