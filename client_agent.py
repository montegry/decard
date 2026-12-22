# -*- coding: utf-8 -*-
"""Decard — клиентский агент (альфа v1.0).

Лёгкий локальный процесс на машине игрока:
  * отдаёт статику веб-клиента (client/, data/, art-ассеты);
  * /api/collection — коллекция инструментов этого компьютера (W3.5);
  * /api/deck       — боевая колода 30 карт, собранная из коллекции
                      (реальные карты общего стека, мана-кривая, ≤2 копий);
  * /api/stats      — статистика игрока (если есть локальная БД).

Игрового WS здесь НЕТ: клиент подключается к удалённому авторитетному
серверу (адрес задаётся на экране входа или через --server) и шлёт ему свою колоду;
сервер перепроверяет её (server/deckcheck.py).

Запуск: python client_agent.py [--port 7100] [--server host:8765]
"""
from __future__ import annotations

import argparse
import functools
import json
import logging
import sqlite3
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
# Режим exe (PyInstaller): ресурсы — из _MEIPASS (только чтение),
# записываемые данные (БД коллекции) — в %LOCALAPPDATA%\Decard.
if getattr(sys, "frozen", False):
    import os as _os
    ROOT = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    local_app_data = Path(_os.environ.get(
        "LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    DATA_DIR = local_app_data / "Decard"
    legacy_db = (local_app_data / "AgentCards" / "db" / "agentcards.db")
    current_db = DATA_DIR / "db" / "agentcards.db"
    # Сохраняем коллекцию игроков прежних версий; старый каталог не удаляем.
    if not current_db.exists() and legacy_db.exists():
        current_db.parent.mkdir(parents=True, exist_ok=True)
        src = sqlite3.connect(f"file:{legacy_db.as_posix()}?mode=ro", uri=True)
        dst = sqlite3.connect(current_db)
        try:
            src.backup(dst)
            dst.commit()
        finally:
            dst.close()
            src.close()
else:
    DATA_DIR = ROOT
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from client_diagnostics import (create_client_diagnostics,  # noqa: E402
                                setup_client_logging, write_browser_logs)
from scanner.deck_builder import (build_deck, catalog_with_generics,  # noqa: E402
                                  collection_pool, deck_power,
                                  deck_source_fingerprint, stable_deck_rng)
from scanner.hosts import HOST_NAMES, detect_hosts, scan_host  # noqa: E402
from scanner.sync import CollectionStore, default_roots, sync_once, watch  # noqa: E402

DB_PATH = DATA_DIR / "db" / "agentcards.db"
logger = logging.getLogger("decard.client")


class State:
    """Разделяемое состояние агента (потокобезопасно через store._lock)."""
    store: CollectionStore | None = None
    catalog: Catalog | None = None      # каталог + generic 9000+
    server_addr: str = ""               # host:port игрового сервера
    cache_only: bool = False            # --no-scan запрещает любое обращение к окружению


def _found_cards(collection: list[dict]) -> list[dict]:
    """Найденные карты по классам для предпросмотра колоды в лобби."""
    grouped: dict[int, list[str]] = {}
    for entry in collection:
        grouped.setdefault(entry["card_id"], []).append(entry["display_name"])
    found = []
    for cid, tools in sorted(grouped.items()):
        card = State.catalog[cid] if cid in State.catalog.ids else None
        found.append({"card_id": cid,
                      "name": card.name if card else f"Карта {cid}",
                      "type": card.type if card else "neutral",
                      "copies": min(2, len(tools)), "tools": tools})
    return found


def _deck_payload(host: str | None = None) -> dict:
    """Детерминированный предпросмотр колоды из коллекции или кэша."""
    if host:
        if State.cache_only:
            raise ValueError("Колода отдельного хоста недоступна в режиме только кэша")
        collection = scan_host(host)
    else:
        collection = State.store.load()
    fingerprint = deck_source_fingerprint(
        collection, host or "all", State.catalog.version)
    deck, mask = build_deck(collection_pool(collection), State.catalog,
                            rng=stable_deck_rng(fingerprint))
    own = sum(1 for f in mask if not f)
    return {"deck": deck, "power": deck_power(deck, State.catalog),
            "own_cards": own, "collection_size": len(collection),
            "found_cards": _found_cards(collection), "host": host or "all",
            "source_fingerprint": fingerprint, "cache_only": State.cache_only}


def _hosts_payload() -> list[dict]:
    """Установленные агент-хосты с размером коллекции (для выбора колоды)."""
    if State.cache_only:
        return []
    from scanner.normalize import Normalizer
    normalizer = Normalizer()
    out = []
    for hid, roots in detect_hosts().items():
        if roots is None:
            continue
        collection = scan_host(hid, roots=roots, normalizer=normalizer)
        out.append({"id": hid, "name": HOST_NAMES.get(hid, hid),
                    "tools": len(collection),
                    "cards": len({c["card_id"] for c in collection})})
    return out


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        # Статику не журналируем, а ошибочные HTTP-ответы сохраняем.
        if len(args) > 1 and str(args[1]).startswith(("4", "5")):
            logger.warning("http_error status=%s request=%s", args[1], args[0])

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        # без кэша: клиент всегда получает свежие client.js/ассеты
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 256 * 1024:
            raise ValueError("Недопустимый размер запроса")
        value = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("Ожидается JSON-объект")
        return value

    def do_POST(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/api/rescan":
            if State.cache_only:
                self._json({"error": "Пересканирование отключено: агент запущен с --no-scan",
                            "cache_only": True}, 409)
                return
            try:
                logger.info("environment_rescan_started")
                mapped = sync_once(default_roots(), State.store)
                logger.info("environment_rescan_finished tools=%d", len(mapped))
                self._json({"tools": len(mapped),
                            "aliases": sum(1 for m in mapped
                                           if m["via"] == "alias")})
            except Exception as e:
                logger.exception("environment_rescan_failed")
                self._json({"error": str(e)}, 500)
            return
        if path == "/api/client-log":
            try:
                count = write_browser_logs(logger, self._read_json_body())
                self._json({"ok": True, "accepted": count})
            except (ValueError, json.JSONDecodeError) as e:
                logger.warning("browser_log_rejected error=%s", e)
                self._json({"error": "invalid log payload"}, 400)
            except Exception:
                logger.exception("browser_log_failed")
                self._json({"error": "log write failed"}, 500)
            return
        if path == "/api/diagnostics":
            try:
                archive = create_client_diagnostics(
                    DATA_DIR, server_addr=State.server_addr)
                logger.info("diagnostics_archive_created file=%s", archive)
                self._json({"archive": str(archive), "bytes": archive.stat().st_size})
            except Exception as e:
                logger.exception("diagnostics_archive_failed")
                self._json({"error": str(e)}, 500)
            return
        if path == "/api/update":
            try:
                # JSON + same-origin: чужая web-страница не должна запускать
                # загрузку исполняемого файла через локальный агент.
                content_type = self.headers.get("Content-Type", "").split(";", 1)[0]
                origin = self.headers.get("Origin", "").rstrip("/")
                expected_origin = "http://" + self.headers.get("Host", "")
                if content_type != "application/json" or (
                        origin and origin != expected_origin):
                    raise ValueError("Недопустимый источник запроса обновления")
                if self._read_json_body().get("action") != "install":
                    raise ValueError("Ожидается действие install")
                from client_update import install_latest
                logger.info("client_update_install_requested")
                self._json(install_latest())
            except ValueError as e:
                self._json({"error": str(e)}, 400)
            except Exception as e:
                from client_update import UpdateError
                if isinstance(e, UpdateError):
                    logger.warning("client_update_failed error=%s", e)
                    self._json({"error": str(e)}, 503)
                else:
                    logger.exception("client_update_unexpected_failure")
                    self._json({"error": "Не удалось запустить обновление"}, 500)
            return
        self._json({"error": "unknown endpoint"}, 404)

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/":
            q = f"?server={quote(State.server_addr)}" if State.server_addr else ""
            self.send_response(302)
            self.send_header("Location", f"/client/{q}")
            self.end_headers()
            return
        if path == "/api/update":
            try:
                from client_update import check_for_update
                self._json(check_for_update().as_dict())
            except Exception as e:
                from client_update import UpdateError
                if isinstance(e, UpdateError):
                    logger.warning("client_update_check_failed error=%s", e)
                    self._json({"error": str(e)}, 503)
                else:
                    logger.exception("client_update_check_unexpected_failure")
                    self._json({"error": "Не удалось проверить обновление"}, 500)
            return
        if path == "/api/deck":
            from urllib.parse import parse_qs, urlparse
            host = parse_qs(urlparse(self.path).query).get("host", [None])[0]
            try:
                self._json(_deck_payload(host or None))
            except Exception as e:
                logger.exception("api_get_failed path=%s", path)
                self._json({"error": str(e)}, 500)
            return
        if path == "/api/hosts":
            try:
                self._json(_hosts_payload())
            except Exception as e:
                logger.exception("api_get_failed path=%s", path)
                self._json({"error": str(e)}, 500)
            return
        if path == "/api/collection":
            self._json(self._collection())
            return
        if path == "/api/stats":
            self._json(self._stats())
            return
        super().do_GET()

    def _collection(self) -> list:
        """[{card_id, name, copies, tools}] — формат dev_server (клиент)."""
        grouped: dict[int, list[str]] = {}
        for e in State.store.load():
            grouped.setdefault(e["card_id"], []).append(e["display_name"])
        out = []
        for cid, tools in sorted(grouped.items(), key=lambda kv: -len(kv[1])):
            c = State.catalog[cid] if cid in State.catalog.ids else None
            out.append({"card_id": cid,
                        "name": c.name if c else f"Карта {cid}",
                        "copies": min(2, len(tools)), "tools": tools})
        return out

    def _stats(self) -> dict:
        """/api/stats?player=id → {player, rating, games, wins}."""
        from urllib.parse import parse_qs, urlparse
        pid = parse_qs(urlparse(self.path).query).get("player", ["player"])[0]
        row = None
        if DB_PATH.exists():
            try:
                conn = sqlite3.connect(str(DB_PATH))
                row = conn.execute(
                    "SELECT rating, games, wins FROM players"
                    " WHERE player_id = ?", (pid,)).fetchone()
                conn.close()
            except sqlite3.Error:
                row = None
        if row:
            return {"player": pid, "rating": round(row[0], 1),
                    "games": row[1], "wins": row[2]}
        return {"player": pid, "rating": 1000.0, "games": 0, "wins": 0}


def _pick_port(base: int) -> int:
    """Первый свободный порт от base (превью dev-сервера может держать
    7100 — не конфликтуем)."""
    import socket
    for p in range(base, base + 10):
        s = socket.socket()
        s.settimeout(0.3)
        try:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
        finally:
            s.close()
    raise SystemExit(f"нет свободного порта в диапазоне {base}..{base + 9}")


def collect_diagnostics() -> Path:
    """Собрать диагностику без запуска HTTP/окна (для ярлыка и CLI)."""
    global logger
    logger = setup_client_logging(DATA_DIR)
    logger.info("diagnostics_requested")
    archive = create_client_diagnostics(DATA_DIR)
    logger.info("diagnostics_archive_created file=%s", archive)
    return archive


def start_server(host: str = "127.0.0.1", port: int = 7100,
                 server_addr: str = "", scan: bool = True
                 ) -> tuple[ThreadingHTTPServer, int]:
    """Поднять локальный агент (статика + API). Возвращает (httpd, порт).
    Вызывающая сторона решает, как крутить: serve_forever() или поток
    (desktop_app.py — окно pywebview поверх этого сервера)."""
    global logger
    logger = setup_client_logging(DATA_DIR)
    State.server_addr = server_addr
    logger.info("client_starting host=%s port=%d server=%s",
                host, port, server_addr or "выбирается на экране входа")
    base_catalog = Catalog.load(ROOT / "data" / "card_catalog.json")
    State.catalog = catalog_with_generics(base_catalog)
    (DATA_DIR / "db").mkdir(parents=True, exist_ok=True)
    State.cache_only = not scan
    State.store = CollectionStore(DB_PATH)

    if scan:
        try:
            roots = default_roots()
        except Exception:
            logger.exception("environment_discovery_failed_using_cache")
            roots = None
        if roots is not None:
            try:
                mapped = sync_once(roots, State.store)
                logger.info("environment_scan tools=%d aliases=%d", len(mapped),
                            sum(1 for m in mapped if m["via"] == "alias"))
            except Exception:  # сканирование не должно ронять клиент
                logger.exception("environment_scan_failed_using_cache")
            watch(roots, State.store,
                  on_update=lambda mm: logger.info(
                      "collection_updated tools=%d", len(mm)))
    else:
        logger.info("environment_cache_only")

    port = _pick_port(port)
    # лаунчер читает фактический порт из файла (мог быть автоподбор)
    try:
        (DATA_DIR / "db" / "client_agent.port").write_text(
            str(port), encoding="ascii")
    except OSError:
        logger.exception("client_port_file_write_failed")
    handler = functools.partial(Handler, directory=str(ROOT))
    httpd = ThreadingHTTPServer((host, port), handler)
    logger.info("client_listening url=http://%s:%d/ server=%s",
                host, port, server_addr or "выбирается на экране входа")
    return httpd, port


def main() -> None:
    ap = argparse.ArgumentParser(description="Decard — клиентский агент")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=7100)
    ap.add_argument("--server", default="",
                    help="адрес игрового сервера host:port "
                         "(пусто — выбирается на экране входа)")
    ap.add_argument("--no-scan", action="store_true",
                    help="не сканировать окружение при старте (только кэш)")
    ap.add_argument("--diagnostics", action="store_true",
                    help="создать ZIP с журналами и выйти")
    args = ap.parse_args()

    if args.diagnostics:
        print(collect_diagnostics())
        return
    httpd, _ = start_server(args.host, args.port, args.server,
                            scan=not args.no_scan)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        logger.info("client_stopped_by_user")
    except Exception:
        logger.exception("client_fatal_error")
        raise
    finally:
        httpd.server_close()
        if State.store:
            State.store.close()
        logger.info("client_stopped")


if __name__ == "__main__":
    main()
