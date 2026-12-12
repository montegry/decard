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
"""


def default_roots(home: Path | None = None) -> dict[str, list[Path]]:
    """Стандартные места конфигов агент-хостов (Windows/macOS/Linux)."""
    home = home or Path.home()
    appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
    mac = home / "Library" / "Application Support"
    xdg = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
    kimi_skills = Path(os.environ.get(
        "KIMI_SKILLS_ROOT",
        appdata / "kimi-desktop" / "daimon-share" / "daimon" / "skills"))
    # скиллы managed-плагинов Kimi: plugins/managed/<plugin>/skills/<skill>
    kimi_code_home = (appdata / "kimi-desktop" / "daimon-share" / "daimon"
                      / "runtime" / "kimi-code" / "home")
    plugin_skill_dirs = sorted(
        p for p in (kimi_code_home / "plugins" / "managed").glob("*/skills")
        if p.is_dir())
    return {
        "mcp": [
            home / ".claude.json",
            appdata / "Claude" / "claude_desktop_config.json",   # win
            mac / "Claude" / "claude_desktop_config.json",       # mac
            xdg / "Claude" / "claude_desktop_config.json",       # linux
            home / ".cursor" / "mcp.json",
            home / ".vscode" / "mcp.json",
        ],
        "skill": [kimi_skills, *plugin_skill_dirs,
                  home / ".claude" / "skills"],
        "model": [home / ".claude" / "settings.json",
                  kimi_code_home / "config.toml"],
        "subagent": [home / ".claude" / "agents"],
    }


class CollectionStore:
    """SQLite-кэш коллекции: переживает перезапуск процесса."""

    def __init__(self, db_path: str | Path = DEFAULT_DB):
        # watcher пишет из своего потока — check_same_thread=False + Lock
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.execute(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def load(self) -> list[dict]:
        """Коллекция из кэша (без сканирования — для старта)."""
        with self._lock:
            cur = self._conn.execute(
                "SELECT kind, source_id, card_id, display_name, origin, via"
                " FROM collection ORDER BY kind, source_id")
            return [{"kind": r[0], "source_id": r[1], "card_id": r[2],
                     "display_name": r[3], "origin": r[4], "via": r[5]}
                    for r in cur.fetchall()]

    def replace_all(self, mapped: list[dict]) -> None:
        """Полная замена снимка; first_seen сохраняется для старых записей."""
        now = time.time()
        with self._lock:
            cur = self._conn
            old = {(r[0], r[1]): r[2] for r in cur.execute(
                "SELECT kind, source_id, first_seen FROM collection")}
            cur.execute("DELETE FROM collection")
            for m in mapped:
                key = (m["kind"], m["source_id"])
                cur.execute(
                    "INSERT INTO collection VALUES (?,?,?,?,?,?,?,?)",
                    (m["kind"], m["source_id"], m["card_id"],
                     m["display_name"], m["origin"], m["via"],
                     old.get(key, now), now))
            cur.commit()


def sync_once(roots: dict[str, list[Path]], store: CollectionStore,
              normalizer: Normalizer | None = None) -> list[dict]:
    """Полное сканирование → нормализация → кэш. Возвращает коллекцию."""
    normalizer = normalizer or Normalizer()
    tools = scan_environment(roots)
    mapped = normalizer.map_all(tools)
    store.replace_all(mapped)
    return mapped


def _mtimes(roots: dict[str, list[Path]]) -> dict[str, float]:
    """Снимок mtime всех отслеживаемых путей (файлы и каталоги рекурсивно)."""
    out = {}
    for paths in roots.values():
        for p in paths:
            p = Path(p)
            if p.is_file():
                out[str(p)] = p.stat().st_mtime
            elif p.is_dir():
                for f in p.rglob("*"):
                    if f.is_file():
                        out[str(f)] = f.stat().st_mtime
    return out


def watch(roots: dict[str, list[Path]], store: CollectionStore,
          interval: float = 2.0, on_update=None,
          stop: threading.Event | None = None) -> threading.Thread:
    """Фоновый watcher: изменение конфига → перескан → коллекция ≤5 сек.

    on_update(mapped) вызывается после каждого обновления. stop — Event
    для остановки; поток daemon."""
    stop = stop or threading.Event()
    state = {"mtimes": _mtimes(roots)}

    def loop():
        normalizer = Normalizer()
        while not stop.wait(interval):
            now = _mtimes(roots)
            if now != state["mtimes"]:
                state["mtimes"] = now
                mapped = sync_once(roots, store, normalizer)
                if on_update:
                    on_update(mapped)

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
