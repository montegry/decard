# -*- coding: utf-8 -*-
"""T3.5.3 — синхронизатор: коллекция в SQLite, watcher конфигов, refresh.

Критерии: изменение конфига → колода обновлена ≤5 сек (polling 2 сек);
устойчиво к перезапуску (кэш читается без сканирования).
"""
from __future__ import annotations

import os
import sqlite3
import sys
import threading
import time
from pathlib import Path

from .normalize import Normalizer
from .parsers import scan_environment

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "db" / "agentcards.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS collection (
    kind       TEXT NOT NULL,
    source_id  TEXT NOT NULL,
    card_id    INTEGER NOT NULL,
    display_name TEXT NOT NULL,
    origin     TEXT NOT NULL,
    via        TEXT NOT NULL,
    first_seen REAL NOT NULL,
    last_seen  REAL NOT NULL,
    PRIMARY KEY (kind, source_id)
);
CREATE TABLE IF NOT EXISTS collection_origins (
    kind       TEXT NOT NULL,
    source_id  TEXT NOT NULL,
    origin     TEXT NOT NULL,
    first_seen REAL NOT NULL,
    last_seen  REAL NOT NULL,
    PRIMARY KEY (kind, source_id, origin)
);
"""


def default_roots(home: Path | None = None) -> dict[str, list[Path]]:
    """Объединить один discovery всех профилей без повторных обходов."""
    from .hosts import detect_hosts
    hosts = detect_hosts(home)
    return {
        kind: list(dict.fromkeys(
            path for roots in hosts.values() if roots
            for path in roots.get(kind, [])))
        for kind in ("mcp", "skill", "model", "subagent")
    }


class CollectionStore:
    """SQLite-кэш коллекции: переживает перезапуск процесса."""

    def __init__(self, db_path: str | Path = DEFAULT_DB):
        # watcher пишет из своего потока — check_same_thread=False + Lock
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.executescript(_SCHEMA)
        # Старые БД получают первый источник без изменения основной таблицы.
        with self._conn:
            self._conn.execute("""
                INSERT OR IGNORE INTO collection_origins
                SELECT kind, source_id, origin, first_seen, last_seen FROM collection
            """)

    def close(self) -> None:
        self._conn.close()

    def load(self) -> list[dict]:
        """Коллекция из кэша (без сканирования — для старта)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT kind, source_id, card_id, display_name, origin, via"
                " FROM collection ORDER BY kind, source_id").fetchall()
            origins: dict[tuple[str, str], list[str]] = {}
            for kind, source_id, origin in self._conn.execute(
                    "SELECT kind, source_id, origin FROM collection_origins"
                    " ORDER BY kind, source_id, origin"):
                origins.setdefault((kind, source_id), []).append(origin)
            return [{"kind": r[0], "source_id": r[1], "card_id": r[2],
                     "display_name": r[3], "origin": r[4], "via": r[5],
                     "origins": origins.get((r[0], r[1]), [r[4]])}
                    for r in rows]

    def replace_all(self, mapped: list[dict]) -> None:
        """Атомарно заменить снимок, объединив дубли и сохранив все источники."""
        now = time.time()
        merged = _merge_mapped(mapped)
        with self._lock, self._conn:
            cur = self._conn
            old = {(r[0], r[1]): r[2] for r in cur.execute(
                "SELECT kind, source_id, first_seen FROM collection")}
            old_origins = {(r[0], r[1], r[2]): r[3] for r in cur.execute(
                "SELECT kind, source_id, origin, first_seen FROM collection_origins")}
            cur.execute("DELETE FROM collection_origins")
            cur.execute("DELETE FROM collection")
            for m in merged:
                key = (m["kind"], m["source_id"])
                cur.execute("""
                    INSERT INTO collection
                    (kind, source_id, card_id, display_name, origin, via,
                     first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?)
                """, (m["kind"], m["source_id"], m["card_id"],
                      m["display_name"], m["origin"], m["via"],
                      old.get(key, now), now))
                for origin in m["origins"]:
                    cur.execute("""
                        INSERT INTO collection_origins
                        (kind, source_id, origin, first_seen, last_seen)
                        VALUES (?,?,?,?,?)
                    """, (m["kind"], m["source_id"], origin,
                          old_origins.get((*key, origin), now), now))


def _merge_mapped(mapped: list[dict]) -> list[dict]:
    """Один логический инструмент — одна запись и полный набор origins."""
    merged: dict[tuple[str, str], dict] = {}
    for item in mapped:
        key = (item["kind"], item["source_id"])
        current = merged.get(key)
        if current is None:
            current = dict(item)
            current["origins"] = []
            merged[key] = current
        origins = item.get("origins", [item["origin"]])
        for origin in origins:
            if origin not in current["origins"]:
                current["origins"].append(origin)
    return list(merged.values())


def sync_once(roots: dict[str, list[Path]], store: CollectionStore,
              normalizer: Normalizer | None = None,
              issues: list[dict] | None = None) -> list[dict]:
    """Полное сканирование → нормализация → кэш. Возвращает коллекцию."""
    normalizer = normalizer or Normalizer()
    tools = scan_environment(roots, issues=issues)
    mapped = _merge_mapped(normalizer.map_all(tools))
    store.replace_all(mapped)
    return mapped


def _mtimes(roots: dict[str, list[Path]]) -> dict[str, int]:
    """Снимок mtime без следования symlink и без сбоя на исчезнувшем файле."""
    from .parsers import _linked, _SKIP_DIRS
    out = {}
    paths = dict.fromkeys(Path(q) for group in roots.values() for q in group)
    for path in paths:
        try:
            if _linked(path):
                continue
            if path.is_file():
                out[str(path)] = path.stat().st_mtime_ns
                continue
            if not path.is_dir():
                continue
            for current, folders, files in os.walk(path):
                root = Path(current)
                folders[:] = [name for name in folders
                              if name.lower() not in _SKIP_DIRS
                              and not _linked(root / name)]
                for name in files:
                    file = root / name
                    if file.suffix.lower() not in (
                            ".md", ".json", ".jsonc", ".toml", ".yaml", ".yml"):
                        continue
                    try:
                        if not _linked(file) and file.is_file():
                            out[str(file)] = file.stat().st_mtime_ns
                    except OSError:
                        continue
        except OSError:
            continue
    return out


def watch(roots: dict[str, list[Path]], store: CollectionStore,
          interval: float = 2.0, on_update=None,
          stop: threading.Event | None = None, on_error=None) -> threading.Thread:
    """Фоновый watcher: ошибка одного цикла не завершает поток."""
    import logging
    logger = logging.getLogger("decard.scanner")
    stop = stop or threading.Event()
    state = {"mtimes": _mtimes(roots)}

    def report(stage, exc):
        logger.error("watcher_error stage=%s error=%s", stage, type(exc).__name__)
        if on_error:
            try:
                on_error(stage, exc)
            except Exception:
                logger.error("watcher_error stage=error_callback")

    def loop():
        normalizer = Normalizer()
        while not stop.wait(interval):
            try:
                now = _mtimes(roots)
            except Exception as exc:
                report("mtimes", exc)
                continue
            if now == state["mtimes"]:
                continue
            issues = []
            try:
                mapped = sync_once(roots, store, normalizer, issues=issues)
            except Exception as exc:
                # Старая метка сохраняется: то же изменение будет повторено.
                report("sync", exc)
                continue
            state["mtimes"] = now
            for issue in issues:
                logger.warning("scan_skipped code=%s path=%s",
                               issue["code"], issue["path"])
            if on_update:
                try:
                    on_update(mapped)
                except Exception as exc:
                    report("update_callback", exc)

    t = threading.Thread(target=loop, name="env-scanner", daemon=True)
    t.start()
    return t


def main() -> int:
    """CLI: python -m scanner.sync [--watch] [--db PATH]"""
    import argparse
    ap = argparse.ArgumentParser(description="Сканер окружения Decard (W3.5)")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--watch", action="store_true", help="следить за конфигами")
    args = ap.parse_args()

    store = CollectionStore(args.db)
    try:
        mapped = sync_once(default_roots(), store)
        by_kind: dict[str, int] = {}
        for m in mapped:
            by_kind[m["kind"]] = by_kind.get(m["kind"], 0) + 1
        print(f"Коллекция: {len(mapped)} инструментов "
              f"({', '.join(f'{k}: {v}' for k, v in sorted(by_kind.items()))})")
        for m in mapped:
            mark = "→ карта" if m["via"] == "alias" else "→ generic"
            print(f"  [{m['kind']:>8}] {m['source_id']:<30} {mark} {m['card_id']}")
        if args.watch:
            print("Watcher запущен (Ctrl+C — стоп)…")
            watch(default_roots(), store,
                  on_update=lambda mm: print(f"обновлено: {len(mm)}"))
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
