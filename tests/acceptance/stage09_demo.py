# -*- coding: utf-8 -*-
"""Изолированное окружение для браузерной приёмки этапа 09.

Запуск из корня: python tests/acceptance/stage09_demo.py --reset
Остановка: Ctrl+C. Рабочие db/matches/audit не используются.
"""
from __future__ import annotations

import argparse
import asyncio
import functools
import json
import shutil
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import websockets  # noqa: E402
from game_core.cards import Catalog  # noqa: E402
from server import accounts, progression_store, ratings  # noqa: E402
from server.app import Server  # noqa: E402

NOW = 1766880000.0  # фиксированные часы: 2026-12-28T00:00:00Z
PASSWORD = "stage09-test"


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _json(self, value, status=200):
        raw = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path.startswith("/api/hosts"):
            return self._json([{"id": "demo", "name": "Приёмочная колода", "tools": 15, "cards": 15}])
        if self.path.startswith("/api/deck"):
            deck = [1, 1, 3, 3, 6, 6, 7, 7, 11, 11, 14, 14, 21, 21, 22,
                    22, 23, 23, 26, 26, 41, 41, 43, 43, 61, 62, 63, 65, 66, 68]
            return self._json({"deck": deck, "found_cards": [], "source_fingerprint": "stage09"})
        if self.path.startswith("/api/"):
            return self._json({"error": "отключено в изолированной приёмке"}, 404)
        return super().do_GET()

    def do_POST(self):
        self._json({"ok": True})

    def log_message(self, fmt, *args):
        print("HTTP " + fmt % args, flush=True)


def register(server, login):
    try:
        accounts.register(server._db, login, PASSWORD)
    except accounts.AuthError as exc:
        if exc.code != "login_taken":
            raise


def qualified(server, player_id, rating, at, points=0):
    progression_store.ensure_profile(server._db, player_id, now=at)
    ratings.get_or_create_player(server._db, player_id, player_id, commit=False)
    season = server.progression_config["seasons"][0]["id"]
    with server._db:
        server._db.execute("UPDATE players SET rating = ?, games = 5, wins = 5 WHERE player_id = ?",
                           (rating, player_id))
        server._db.execute(
            "INSERT OR REPLACE INTO season_players"
            "(player_id, season_id, games, wins, losses, draws, season_points, qualified,"
            " peak_league, current_streak, best_streak, last_elo, last_display, rating_changed_at)"
            " VALUES (?, ?, 5, 5, 0, 0, ?, 1, 'silver', 0, 0, ?, ?, ?)",
            (player_id, season, points, float(rating), int(rating), at))


def finish(server, match_id, players, winner, at):
    score = 0.5 if winner is None else (1.0 if winner == 0 else 0.0)
    return progression_store.finalize_match(
        server._db, match_id, players, winner, score, mode="rated_pvp",
        season_id=server.progression_config["seasons"][0]["id"],
        started_at=at - 30, finished_at=at, rules_version="1.0.0",
        progression_enabled=True, config=server.progression_config)


def seed(server, marker):
    if marker.exists():
        return
    for login in ("ui_test", "ui_promotion", "ui_loss", "ui_empty"):
        register(server, login)
    # Новичок: четыре ничьи и победа против равных — 1016, 220 XP.
    for index in range(5):
        register(server, f"ui_opp{index}")
        finish(server, f"demo-novice-{index}", ("ui_test", f"ui_opp{index}"),
               0 if index == 4 else None, NOW + index * 60)
    # Повышение из Серебра в Золото и обычное поражение — настоящие сохранённые итоги.
    register(server, "ui_promo_opponent")
    qualified(server, "ui_promotion", 1090, NOW + 400, points=680)
    qualified(server, "ui_promo_opponent", 1090, NOW + 400)
    finish(server, "demo-promotion", ("ui_promotion", "ui_promo_opponent"), 0, NOW + 500)
    register(server, "ui_loss_opponent")
    qualified(server, "ui_loss", 1000, NOW + 600)
    qualified(server, "ui_loss_opponent", 1000, NOW + 600)
    finish(server, "demo-loss", ("ui_loss", "ui_loss_opponent"), 1, NOW + 700)
    with server._db:
        server._db.execute("UPDATE notifications SET acked_at = ? WHERE player_id = 'ui_test'", (NOW + 800,))
    marker.write_text("seeded\n", encoding="utf-8")
    print("Тестовые данные созданы; ui_test/ui_promotion/ui_loss/ui_empty, пароль stage09-test", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", default=str(ROOT / "artifacts" / "stage09" / "runtime"))
    parser.add_argument("--http-port", type=int, default=7189)
    parser.add_argument("--ws-port", type=int, default=8875)
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    runtime = Path(args.runtime).resolve()
    artifacts = (ROOT / "artifacts").resolve()
    if artifacts not in runtime.parents:
        raise SystemExit("--runtime разрешён только внутри artifacts")
    if args.reset and runtime.exists():
        shutil.rmtree(runtime)
    runtime.mkdir(parents=True, exist_ok=True)
    server = Server(Catalog.load(ROOT / "data" / "card_catalog.json"),
                    db_path=runtime / "stage09.db", audit_dir=runtime / "audit",
                    matches_dir=runtime / "matches", seed=7, progression_enabled=True)
    seed(server, runtime / ".seeded")
    handler = functools.partial(Handler, directory=str(ROOT))
    httpd = ThreadingHTTPServer(("127.0.0.1", args.http_port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True, name="stage09-http").start()

    async def run():
        async with websockets.serve(server.handle, "127.0.0.1", args.ws_port):
            print(f"READY http://127.0.0.1:{args.http_port}/client/?ws={args.ws_port}", flush=True)
            await server.matchmaking_loop()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    finally:
        httpd.shutdown()
        httpd.server_close()
        server.close()
        print("STOPPED", flush=True)


if __name__ == "__main__":
    main()
