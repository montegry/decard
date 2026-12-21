# -*- coding: utf-8 -*-
"""Единая dev-команда Decard: игра одним процессом.

    python dev_server.py [--host 127.0.0.1] [--port 7100] [--ws-port 8765] [--no-env]

HTTP раздаёт статику репозитория (/ → /client/, /data/ доступна клиенту),
в daemon-потоке поднимается авторитетный WS-сервер (server.app).
По умолчанию включён режим env-decks (W3.5): колода строится из коллекции
окружения этой машины; --no-env — дефолтные колоды симулятора.
"""
from __future__ import annotations

import argparse
import asyncio
import functools
import logging
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from client_diagnostics import (create_client_diagnostics,  # noqa: E402
                                setup_client_logging, write_browser_logs)

logger = logging.getLogger("decard.client")


class Handler(SimpleHTTPRequestHandler):
    """Статика репозитория; корень перенаправляет на клиент.

    ws_port — выбранный порт игры; если нестандартный, добавляем ?ws=
    в редирект, чтобы клиент подключился к правильному порту.
    """

    ws_port = 8765
    _store = None  # CollectionStore, если env-режим (ставит run_ws)

    def end_headers(self):
        # dev-режим: никакого кэша — иначе браузер держит старый client.js
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_head(self):
        if self.path in ("/", "/index.html"):
            # порт всегда в URL: клиент запоминает его и не зависает на
            # устаревшем из localStorage
            loc = f"/client/?ws={self.ws_port}"
            self.send_response(302)
            self.send_header("Location", loc)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return None
        return super().send_head()

    def do_POST(self):
        # принудительное пересканирование окружения (кнопка в лобби)
        if self.path.startswith("/api/rescan"):
            try:
                from scanner.sync import (CollectionStore, default_roots,
                                          sync_once)
                if Handler._store is None:
                    Handler._store = CollectionStore(
                        ROOT / "db" / "agentcards.db")
                mapped = sync_once(default_roots(), Handler._store)
                self._json({"tools": len(mapped),
                            "aliases": sum(1 for m in mapped
                                           if m["via"] == "alias")})
            except Exception as e:
                logger.exception("environment_rescan_failed")
                self._json({"error": str(e)}, 500)
            return
        if self.path.startswith("/api/client-log"):
            try:
                import json
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > 256 * 1024:
                    raise ValueError("Недопустимый размер запроса")
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                count = write_browser_logs(logger, payload)
                self._json({"ok": True, "accepted": count})
            except Exception as e:
                logger.warning("browser_log_rejected error=%s", e)
                self._json({"error": "invalid log payload"}, 400)
            return
        if self.path.startswith("/api/diagnostics"):
            try:
                archive = create_client_diagnostics(ROOT)
                logger.info("diagnostics_archive_created file=%s", archive)
                self._json({"archive": str(archive), "bytes": archive.stat().st_size})
            except Exception as e:
                logger.exception("diagnostics_archive_failed")
                self._json({"error": str(e)}, 500)
            return
        self._json({"error": "unknown endpoint"}, 404)

    def do_GET(self):
        # API комнаты игрока (лобби): статистика и коллекция окружения
        if self.path.startswith("/api/stats"):
            return self._api_stats()
        if self.path.startswith("/api/collection"):
            return self._api_collection()
        if self.path.startswith("/api/deck"):
            return self._api_deck()
        if self.path.startswith("/api/hosts"):
            return self._api_hosts()
        return super().do_GET()

    def _api_deck(self):
        """/api/deck?host=kimi|opencode — колода 30 карт (альфа v1.0)."""
        from urllib.parse import urlparse, parse_qs
        from game_core.cards import Catalog
        from scanner.deck_builder import (build_deck, catalog_with_generics,
                                          collection_pool, deck_power,
                                          deck_source_fingerprint,
                                          stable_deck_rng)
        from scanner.hosts import scan_host
        host = parse_qs(urlparse(self.path).query).get("host", [None])[0]
        try:
            if host:
                collection = scan_host(host)
            else:
                collection = Handler._store.load() if Handler._store else []
            cat = catalog_with_generics(
                Catalog.load(ROOT / "data" / "card_catalog.json"))
            fingerprint = deck_source_fingerprint(collection, host or "all",
                                                  cat.version)
            deck, mask = build_deck(collection_pool(collection), cat,
                                    rng=stable_deck_rng(fingerprint))
            grouped = {}
            for entry in collection:
                grouped.setdefault(entry["card_id"], []).append(
                    entry["display_name"])
            found = []
            for cid, tools in sorted(grouped.items()):
                card = cat[cid] if cid in cat.ids else None
                found.append({"card_id": cid,
                              "name": card.name if card else f"Карта {cid}",
                              "type": card.type if card else "neutral",
                              "copies": min(2, len(tools)), "tools": tools})
            self._json({"deck": deck, "power": deck_power(deck, cat),
                        "own_cards": sum(1 for f in mask if not f),
                        "collection_size": len(collection),
                        "found_cards": found, "host": host or "all",
                        "source_fingerprint": fingerprint})
        except Exception as e:
            self._json({"error": str(e)}, 500)

    def _api_hosts(self):
        """/api/hosts — установленные агент-хосты с размером коллекции."""
        from scanner.hosts import HOST_NAMES, detect_hosts, scan_host
        try:
            out = []
            for hid, roots in detect_hosts().items():
                if roots is None:
                    continue
                col = scan_host(hid)
                out.append({"id": hid, "name": HOST_NAMES.get(hid, hid),
                            "tools": len(col),
                            "cards": len({c["card_id"] for c in col})})
            self._json(out)
        except Exception as e:
            self._json({"error": str(e)}, 500)

    def _json(self, obj, code=200):
        import json as _json
        body = _json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _api_stats(self):
        """/api/stats?player=id → рейтинг/партии/победы из таблицы players."""
        import sqlite3
        from urllib.parse import urlparse, parse_qs
        pid = parse_qs(urlparse(self.path).query).get("player", ["player"])[0]
        try:
            conn = sqlite3.connect(str(ROOT / "db" / "agentcards.db"))
            row = conn.execute(
                "SELECT rating, games, wins FROM players WHERE player_id = ?",
                (pid,)).fetchone()
            conn.close()
        except sqlite3.Error:
            row = None
        if row:
            self._json({"player": pid, "rating": round(row[0], 1),
                        "games": row[1], "wins": row[2]})
        else:  # игрока ещё нет — стартовые значения (как в ratings.py)
            self._json({"player": pid, "rating": 1000.0, "games": 0,
                        "wins": 0})

    def _api_collection(self):
        """/api/collection → карты коллекции: [{card_id, name, copies, tools}].

        Инструменты группируются по card_id; имя карты — из каталога
        (с generic-картами); tools — исходные инструменты (для title).
        """
        import sqlite3
        try:
            from game_core.cards import Catalog
            from scanner.deck_builder import catalog_with_generics
            cat = catalog_with_generics(
                Catalog.load(ROOT / "data" / "card_catalog.json"))
            conn = sqlite3.connect(str(ROOT / "db" / "agentcards.db"))
            rows = conn.execute(
                "SELECT card_id, source_id FROM collection"
                " ORDER BY card_id").fetchall()
            conn.close()
        except Exception as e:
            return self._json({"error": str(e)}, 500)
        grouped: dict[int, list[str]] = {}
        for cid, sid in rows:
            grouped.setdefault(cid, []).append(sid)
        out = []
        for cid, tools in sorted(grouped.items(),
                                 key=lambda kv: -len(kv[1])):
            try:
                name = cat[cid].name
            except KeyError:
                name = f"Карта {cid}"
            out.append({"card_id": cid, "name": name,
                        "copies": min(2, len(tools)), "tools": tools})
        self._json(out)

    def log_message(self, *args):  # тихий режим
        pass


def pick_ws_port(base: int) -> int:
    """Первый порт от base, который никто не обслуживает (connect fails).

    Всегда IPv4 127.0.0.1: имя localhost резолвится в ::1, и connect_ex
    по IPv6 «не видит» слушателя на 0.0.0.0 (дашборд Streamlit) — из-за
    этого WS-сервер уезжал на чужой порт.
    """
    import socket
    for p in range(base, base + 10):
        s = socket.socket()
        s.settimeout(0.3)
        try:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p  # соединение отклонено — порт свободен
        finally:
            s.close()
    raise SystemExit(f"нет свободного WS-порта в диапазоне {base}..{base + 9}")


def run_ws(args) -> None:
    """Авторитетный WS-сервер в отдельном потоке (свой event loop)."""
    import websockets

    from game_core.cards import Catalog
    from server.app import Server

    catalog = Catalog.load(ROOT / "data" / "card_catalog.json")
    deck_builder = None
    if not args.no_env:
        from scanner.deck_builder import make_env_deck_builder
        from scanner.sync import (CollectionStore, default_roots,
                                  sync_once)
        store = CollectionStore(ROOT / "db" / "agentcards.db")
        Handler._store = store  # /api/deck без host= берёт кэш окружения
        try:
            mapped = sync_once(default_roots(), store)  # свежий снимок
            print(f"env-scan: {len(mapped)} инструментов "
                  f"({sum(1 for m in mapped if m['via'] == 'alias')} по алиасам)")
        except Exception as e:  # сканирование не должно ронять игру
            print(f"env-scan не удался, берём кэш: {e}")
        deck_builder = make_env_deck_builder(store, catalog)
        catalog = deck_builder.catalog  # + нейтральные карты 9000+
        print(f"env-decks: коллекция {len(store.load())} инструментов")

    server = Server(catalog, db_path=ROOT / "db" / "agentcards.db",
                    audit_dir=ROOT / "data" / "audit",
                    matches_dir=ROOT / "data" / "matches",
                    deck_builder=deck_builder)

    async def run():
        # WS всегда на IPv4 loopback: клиент локальный, а "localhost"
        # непредсказуемо резолвится между ::1 и 127.0.0.1
        async with websockets.serve(server.handle, "127.0.0.1", args.ws_port):
            await server.matchmaking_loop()

    asyncio.run(run())


def run_ws_supervised(args) -> None:
    """WS-поток с перезапуском: порт зафиксирован в URL клиента (?ws=),
    поэтому добиваемся именно его — при падении retry каждые 2 сек
    (TIME_WAIT после kill, гонки портов, транзитные ошибки)."""
    import time
    import traceback
    while True:
        try:
            run_ws(args)
        except Exception:
            err = traceback.format_exc()
            print(f"WS-сервер упал, перезапуск через 2 сек:\n{err}",
                  flush=True)
            try:
                with open(ROOT / "data" / "dev_server_ws.log", "a",
                          encoding="utf-8") as f:
                    f.write(err + "\n")
            except OSError:
                pass
            time.sleep(2)


def ensure_runtime() -> None:
    """Превью может запускать системный Python без зависимостей.
    Если websockets недоступен — подключаем site-packages venv
    рантайма Kimi Work (websockets — чистый Python, совместим)."""
    try:
        import websockets  # noqa: F401
        return
    except ModuleNotFoundError:
        pass
    import os
    venv_sp = (Path(os.environ.get("APPDATA", ""))
               / "kimi-desktop" / "daimon-share" / "daimon" / "runtime"
               / "python" / ".venv" / "Lib" / "site-packages")
    if venv_sp.is_dir():
        sys.path.insert(0, str(venv_sp))
        try:
            import websockets  # noqa: F401
            print(f"websockets подключён из {venv_sp}", flush=True)
            return
        except ModuleNotFoundError:
            pass
    raise SystemExit("не найден пакет websockets "
                     "(нужен pip install websockets)")


def main() -> None:
    ensure_runtime()
    ap = argparse.ArgumentParser(description="Decard dev-сервер")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=7100,
                    help="HTTP-порт статики клиента")
    ap.add_argument("--ws-port", type=int, default=8765,
                    help="порт авторитетного WS-сервера игры")
    ap.add_argument("--no-env", action="store_true",
                    help="дефолтные колоды вместо колоды из окружения")
    args = ap.parse_args()
    global logger
    logger = setup_client_logging(ROOT)
    logger.info("dev_client_starting port=%d ws_port=%d", args.port, args.ws_port)

    args.ws_port = pick_ws_port(args.ws_port)
    if args.ws_port != 8765:
        print(f"порт 8765 занят — игра на ws://{args.host}:{args.ws_port}")
    threading.Thread(target=run_ws_supervised, args=(args,), daemon=True,
                     name="decard-ws").start()
    Handler.ws_port = args.ws_port
    handler = functools.partial(Handler, directory=str(ROOT))
    httpd = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"Decard: http://{args.host}:{args.port}/ "
          f"(игра ws://{args.host}:{args.ws_port})")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
