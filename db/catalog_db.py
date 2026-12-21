"""Слой работы с каталогом карт в БД (W3 / T3.1).

Источник истины с W3 — БД; data/card_catalog.json становится экспортом/сидом
(AGENTS.md §8.5). Изменение карты = новая запись в card_versions (§0.5).

Критерий T3.1: round-trip JSON -> БД -> JSON идентичен.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "db" / "schema.sql"
DEFAULT_DB_PATH = ROOT / "db" / "agentcards.db"
CATALOG_PATH = ROOT / "data" / "card_catalog.json"

CARD_TYPES = ("model", "mcp", "subagent", "skill", "neutral")
RARITIES = ("common", "uncommon", "rare", "legendary")


def rarity_for_cost(cost: int) -> str:
    """Провизорная редкость по стоимости (ADR-0004), до ручной разметки."""
    if cost <= 4:
        return "common"
    if cost <= 6:
        return "uncommon"
    if cost <= 8:
        return "rare"
    return "legendary"


class CatalogDB:
    """Каталог карт в SQLite. Каждый вызов — короткая транзакция."""

    def __init__(self, path: str | Path = DEFAULT_DB_PATH):
        self.path = str(path)
        self._conn = sqlite3.connect(self.path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self.init_schema()

    def close(self) -> None:
        self._conn.close()

    def init_schema(self) -> None:
        self._conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        self._conn.commit()

    # ------------------------------------------------------------ импорт/сид
    def import_catalog(self, doc: dict) -> None:
        """Полный сид каталога из JSON-документа формата card_catalog.json.

        Требование: БД пустая (сид, а не мердж). Все карты встают версией 1.
        """
        cur = self._conn.cursor()
        if cur.execute("SELECT COUNT(*) FROM cards").fetchone()[0]:
            raise ValueError("import_catalog: БД не пуста — только сид с нуля")
        cur.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('catalog_version', ?)",
            (doc["version"],),
        )
        for c in doc["cards"]:
            self._validate_card(c)
            cur.execute(
                "INSERT INTO cards (id, name, type) VALUES (?, ?, ?)",
                (c["id"], c["name"], c["type"]),
            )
            cur.execute(
                """INSERT INTO card_versions
                   (card_id, version, cost, attack, health, keywords, spell, effects, rarity, note)
                   VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, 'seed from card_catalog.json')""",
                (
                    c["id"],
                    c["cost"],
                    c.get("attack"),
                    c.get("health"),
                    json.dumps(c["keywords"], ensure_ascii=False) if "keywords" in c else None,
                    json.dumps(c["spell"], ensure_ascii=False) if "spell" in c else None,
                    json.dumps(c["effects"], ensure_ascii=False) if "effects" in c else None,
                    c.get("rarity") or rarity_for_cost(c["cost"]),
                ),
            )
        self._conn.commit()

    # ------------------------------------------------------------ экспорт
    def export_catalog(self) -> dict:
        """Экспорт в формат card_catalog.json (актуальные версии карт)."""
        cur = self._conn.cursor()
        version = cur.execute(
            "SELECT value FROM meta WHERE key = 'catalog_version'"
        ).fetchone()
        cards = []
        for row in cur.execute(
            """SELECT c.id, c.name, c.type, v.cost, v.attack, v.health,
                      v.keywords, v.spell, v.effects, v.rarity
               FROM cards c
               JOIN card_versions v
                 ON v.card_id = c.id AND v.version = c.current_version
               ORDER BY c.id"""
        ):
            card = {
                "id": row["id"],
                "name": row["name"],
                "type": row["type"],
                "cost": row["cost"],
            }
            if row["attack"] is not None:
                card["attack"] = row["attack"]
                card["health"] = row["health"]
                card["keywords"] = json.loads(row["keywords"]) if row["keywords"] else []
            else:
                card["spell"] = json.loads(row["spell"])
            if row["effects"]:
                card["effects"] = json.loads(row["effects"])
            card["rarity"] = row["rarity"]
            cards.append(card)
        return {"version": version[0] if version else "0.0.0", "cards": cards}

    # ------------------------------------------------------------ версии (§0.5)
    def add_card_version(
        self,
        card_id: int,
        *,
        cost: int,
        attack: int | None = None,
        health: int | None = None,
        keywords: list | None = None,
        spell: dict | None = None,
        effects: list | None = None,
        rarity: str | None = None,
        note: str = "",
    ) -> int:
        """Новая версия карты. Старая не удаляется. Возвращает номер версии.

        rarity=None — наследуется от текущей версии; изменение ранга =
        явная новая версия с другой rarity (ADR-0004).
        """
        cur = self._conn.cursor()
        if spell is not None and (attack is not None or health is not None):
            raise ValueError("версия не может быть и существом, и заклинанием")
        row = cur.execute(
            "SELECT current_version FROM cards WHERE id = ?", (card_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"карта id={card_id} не найдена")
        new_version = row[0] + 1
        if rarity is None:
            rarity = cur.execute(
                "SELECT rarity FROM card_versions WHERE card_id = ? AND version = ?",
                (card_id, row[0]),
            ).fetchone()[0]
        if rarity not in RARITIES:
            raise ValueError(f"некорректная редкость: {rarity}")
        candidate = {
            "id": card_id, "name": "x", "type": "model", "cost": cost,
        }
        if spell is not None:
            candidate["spell"] = spell
        else:
            candidate.update({"attack": attack, "health": health, "keywords": keywords or []})
        self._validate_card(candidate)
        cur.execute(
            """INSERT INTO card_versions
               (card_id, version, cost, attack, health, keywords, spell, effects, rarity, note)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                card_id, new_version, cost, attack, health,
                json.dumps(keywords, ensure_ascii=False) if keywords is not None else None,
                json.dumps(spell, ensure_ascii=False) if spell is not None else None,
                json.dumps(effects, ensure_ascii=False) if effects is not None else None,
                rarity,
                note,
            ),
        )
        cur.execute(
            "UPDATE cards SET current_version = ? WHERE id = ?", (new_version, card_id)
        )
        self._conn.commit()
        return new_version

    def add_card(self, c: dict, *, commit: bool = True) -> int:
        """Новая карта каталога (версия 1). id обязан быть свободным (§0.5, ADR-0004).

        rarity отсутствует — провизорно по cost (rarity_for_cost).
        commit=False используется только внешней атомарной транзакцией батча.
        Возвращает id карты.
        """
        self._validate_card(c)
        cur = self._conn.cursor()
        if cur.execute("SELECT 1 FROM cards WHERE id = ?", (c["id"],)).fetchone():
            raise ValueError(f"id {c['id']} уже занят")
        cur.execute(
            "INSERT INTO cards (id, name, type) VALUES (?, ?, ?)",
            (c["id"], c["name"], c["type"]),
        )
        cur.execute(
            """INSERT INTO card_versions
               (card_id, version, cost, attack, health, keywords, spell, effects, rarity, note)
               VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                c["id"], c["cost"], c.get("attack"), c.get("health"),
                json.dumps(c["keywords"], ensure_ascii=False) if "keywords" in c else None,
                json.dumps(c["spell"], ensure_ascii=False) if "spell" in c else None,
                json.dumps(c["effects"], ensure_ascii=False) if "effects" in c else None,
                c.get("rarity") or rarity_for_cost(c["cost"]),
                c.get("note", "новая карта"),
            ),
        )
        if commit:
            self._conn.commit()
        return c["id"]

    def set_catalog_version(self, version: str, *, commit: bool = True) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('catalog_version', ?)",
            (version,))
        if commit:
            self._conn.commit()

    def card_history(self, card_id: int) -> list[dict]:
        """Все версии карты, старые первыми."""
        cur = self._conn.cursor()
        return [
            dict(r)
            for r in cur.execute(
                "SELECT * FROM card_versions WHERE card_id = ? ORDER BY version",
                (card_id,),
            )
        ]

    # ------------------------------------------------------------ утилиты
    @staticmethod
    def _validate_card(c: dict) -> None:
        if c["type"] not in CARD_TYPES:
            raise ValueError(f"некорректный тип карты: {c['type']}")
        if not 0 <= c["cost"] <= 10:
            raise ValueError(f"cost вне 0..10: {c['cost']}")
        if "rarity" in c and c["rarity"] not in RARITIES:
            raise ValueError(f"некорректная редкость: {c['rarity']}")
        is_creature = "attack" in c
        is_spell = "spell" in c
        if is_creature == is_spell:
            raise ValueError("карта должна быть существом XOR заклинанием")


def seed_from_json(
    catalog_path: str | Path = ROOT / "data" / "card_catalog.json",
    db_path: str | Path = DEFAULT_DB_PATH,
) -> CatalogDB:
    """Сид через временную БД; ошибка не изменяет существующий каталог."""
    import os
    import shutil
    import tempfile

    db_path = Path(db_path)
    # Разбор выполняется ДО любых операций с рабочей БД.
    doc = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    db_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{db_path.name}.", suffix=".tmp", dir=db_path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    seeded = None
    try:
        seeded = CatalogDB(tmp_path)
        seeded.import_catalog(doc)
        seeded.close()
        seeded = None
        if db_path.exists():
            # Сид — одноразовая миграция, не операция над живой БД сервера.
            shutil.copy2(db_path, Path(f"{db_path}.bak"))
        os.replace(tmp_path, db_path)
    finally:
        if seeded is not None:
            seeded.close()
        tmp_path.unlink(missing_ok=True)
    return CatalogDB(db_path)


def migrate_001_rarity(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    """Миграция 001 (ADR-0004): колонка card_versions.rarity + тип 'neutral'.

    Идемпотентна: если колонка уже есть — выход. Существующие версии
    получают провизорную редкость по cost (ручная разметка — позже,
    новыми версиями карт). История версий не трогается.
    """
    conn = sqlite3.connect(str(db_path))
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(card_versions)")]
        if "rarity" in cols:
            return
        conn.execute(
            "ALTER TABLE card_versions ADD COLUMN rarity TEXT NOT NULL DEFAULT 'common'")
        for rarity, lo, hi in (("common", 0, 4), ("uncommon", 5, 6),
                               ("rare", 7, 8), ("legendary", 9, 10)):
            conn.execute(
                "UPDATE card_versions SET rarity = ? WHERE cost BETWEEN ? AND ?",
                (rarity, lo, hi))
        # CHECK на enum типов в старой таблице cards не знает 'neutral':
        # SQLite не умеет ALTER CHECK — пересоздаём таблицу без потери данных.
        conn.executescript("""
            CREATE TABLE cards_new (
                id              INTEGER PRIMARY KEY,
                name            TEXT NOT NULL,
                type            TEXT NOT NULL CHECK (type IN ('model', 'mcp', 'subagent', 'skill', 'neutral')),
                current_version INTEGER NOT NULL DEFAULT 1,
                created_at      TEXT NOT NULL DEFAULT (datetime('now'))
            );
            INSERT INTO cards_new (id, name, type, current_version)
                SELECT id, name, type, current_version FROM cards;
            DROP TABLE cards;
            ALTER TABLE cards_new RENAME TO cards;
        """)
        conn.commit()
    finally:
        conn.close()
