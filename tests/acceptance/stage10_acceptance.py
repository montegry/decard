# -*- coding: utf-8 -*-
"""Сквозная приёмка промта 10 на временных данных и настоящем сервере.

Запуск из корня: python tests/acceptance/stage10_acceptance.py
Рабочая БД и рабочие каталоги matches/audit не используются.
"""
from __future__ import annotations

import asyncio
import copy
import json
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from contextlib import closing, suppress
from datetime import datetime, timezone
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from install import build_release  # noqa: E402
from server import (accounts, alpha_stats, match_results, profile_service,  # noqa: E402
                    progression_config, progression_store as store, ranked,
                    ratings, seasons)
from server.app import Server  # noqa: E402
from server.match import Match  # noqa: E402
import server.app as app_module  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")
CONFIG = progression_config.load_progression()
SEASON = CONFIG["seasons"][0]["id"]
START = ranked._utc_timestamp("2026-12-28T00:00:00Z")
END = ranked._utc_timestamp(CONFIG["seasons"][0]["end_at"])
BOT_DAY = ranked._utc_timestamp("2027-01-15T12:00:00Z")


def init_legacy(conn: sqlite3.Connection) -> None:
    ratings.init_ratings(conn)
    accounts.init_accounts(conn)
    alpha_stats.init_alpha_stats(conn)
    match_results.init_match_results(conn)


def init_db(conn: sqlite3.Connection) -> None:
    init_legacy(conn)
    store.migrate_database(conn)


def finish(conn: sqlite3.Connection, match_id: str, players=("alice", "bob"),
           winner=0, *, mode="rated_pvp", at=START, season_id=SEASON,
           facts=None) -> dict:
    score = 0.5 if winner is None else (1.0 if winner == 0 else 0.0)
    return store.finalize_match(
        conn, match_id, players, winner, score, mode=mode, season_id=season_id,
        started_at=at - 30, finished_at=at, rules_version="1.0.0",
        progression_enabled=True, config=CONFIG, facts=facts)


def rows(conn: sqlite3.Connection, table: str, player_id="alice") -> list[tuple]:
    return conn.execute(
        f"SELECT * FROM {table} WHERE player_id = ? ORDER BY rowid", (player_id,)).fetchall()


class FakeSocket:
    closed = False

    def __init__(self):
        self.messages = []

    async def send(self, raw):
        self.messages.append(json.loads(raw))


class WSClient:
    """Небольшой настоящий WebSocket-клиент с фильтрацией очереди сообщений."""

    def __init__(self):
        self.ws = None
        self.listener = None
        self.inbox = asyncio.Queue()
        self.player_id = None

    async def connect(self, url, player_id, capabilities=None):
        self.player_id = player_id
        self.ws = await websockets.connect(url)
        self.listener = asyncio.create_task(self._listen())
        hello = {"type": "hello", "player_id": player_id, "token": "test"}
        if capabilities is not None:
            hello["capabilities"] = capabilities
        await self.send(hello)
        return await self.next("welcome")

    async def _listen(self):
        try:
            async for raw in self.ws:
                await self.inbox.put(json.loads(raw))
        except websockets.ConnectionClosed:
            pass

    async def send(self, message):
        await self.ws.send(json.dumps(message))

    async def next(self, message_type, timeout=10):
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise TimeoutError(f"не получено {message_type}")
            message = await asyncio.wait_for(self.inbox.get(), remaining)
            if message.get("type") == message_type:
                return message

    async def close(self):
        if self.ws is not None:
            await self.ws.close()
        if self.listener is not None:
            self.listener.cancel()
            with suppress(asyncio.CancelledError):
                await self.listener


class Stage10Acceptance(unittest.TestCase):
    observations = {}

    def record(self, scenario, **values):
        self.observations[scenario] = values

    def test_01_legacy_migration_backup_repeat_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "agentcards.db"
            with closing(sqlite3.connect(db)) as conn:
                init_legacy(conn)
                conn.execute(
                    "INSERT INTO players(player_id, name, rating, games, wins)"
                    " VALUES ('old-player', 'Старое имя', 1187, 40, 19)")
                conn.execute("INSERT INTO accounts VALUES (?, ?, ?, ?, ?)",
                             ("old-player", "Старое имя", "salt", "hash", 123))
                conn.execute("INSERT INTO match_results VALUES (?, ?, ?, ?, ?, ?, ?)",
                             ("legacy-1", "old-player", "other", 0, 1.0, "{}", 100.0))
                conn.commit()
            backup = store.migrate_path(db, root / "backups", now=1000)
            self.assertIsNotNone(backup)
            with closing(sqlite3.connect(db)) as conn:
                before = list(conn.iterdump())
                self.assertEqual(conn.execute(
                    "SELECT rating, games, wins FROM players WHERE player_id='old-player'"
                ).fetchone(), (1187, 40, 19))
                for table in ("season_players", "mode_stats", "profile_progress",
                              "achievements", "grant_ledger"):
                    self.assertEqual(conn.execute(
                        f"SELECT COUNT(*) FROM {table} WHERE player_id='old-player'"
                    ).fetchone()[0], 0)
            self.assertIsNone(store.migrate_path(db, root / "backups", now=1001))
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(list(conn.iterdump()), before)
            restored = root / "separate" / "restored.db"
            store.restore_backup(backup, restored)
            with closing(sqlite3.connect(restored)) as conn:
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(conn.execute(
                    "SELECT rating, games, wins FROM players WHERE player_id='old-player'"
                ).fetchone(), (1187, 40, 19))
                self.assertEqual(conn.execute(
                    "SELECT COUNT(*) FROM match_results WHERE match_id='legacy-1'"
                ).fetchone()[0], 1)
            self.record("01_migration", rating=1187, games=40, wins=19,
                        repeat_changed=False, backup_restored=True)

    def test_02_new_player_four_draws_then_win(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            init_db(conn)
            for index in range(4):
                response = finish(conn, f"draw-{index}",
                                  players=("alice", f"opponent-{index}"),
                                  winner=None, at=START + index * 60)
                personal = response["personal"]["alice"]
                self.assertEqual(personal["rating_before"], 1000)
                self.assertEqual(personal["rating_after"], 1000)
                self.assertFalse(personal["ranked"]["qualified"])
            fifth = finish(conn, "fifth", players=("alice", "opponent-4"),
                           at=START + 240)["personal"]["alice"]
            self.assertEqual(fifth["rating_before"], 1000)
            self.assertEqual(fifth["new_display"], 1016)
            self.assertEqual(fifth["ranked"]["league"], "silver")
            profile = profile_service.profile(conn, "alice", CONFIG, START + 300)
            ranked_info = profile["ranked"]
            self.assertEqual((ranked_info["games"], ranked_info["wins"],
                              ranked_info["losses"], ranked_info["draws"]), (5, 1, 0, 4))
            self.assertEqual(ranked_info["winrate"], 0.2)
            level = profile["level"]
            self.assertEqual((level["xp_total"], level["level"], level["xp_in_level"],
                              level["xp_for_next"]), (220, 2, 120, 125))
            base = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM grant_ledger"
                " WHERE player_id='alice' AND source LIKE 'match:%'"
                " AND item_id='season_points'").fetchone()[0]
            quests = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM grant_ledger"
                " WHERE player_id='alice' AND kind='quest_points'").fetchone()[0]
            self.assertEqual(base, 110)
            self.assertEqual(ranked_info["season_points"], base + quests)
            opened = {row[0] for row in conn.execute(
                "SELECT achievement_id FROM achievements"
                " WHERE player_id='alice' AND opened_at IS NOT NULL")}
            self.assertTrue({"A03", "D01"}.issubset(opened))
            self.record("02_new_player", elo=1016, league="silver", games=5,
                        wins=1, draws=4, winrate=0.2, xp=220, level=2,
                        xp_in_level=120, xp_for_next=125, base_points=base,
                        quest_points=quests, total_points=base + quests,
                        required_achievements_opened=True)

    def test_03_sixth_bot_next_day_and_local_win(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            init_db(conn)
            for index in range(5):
                finish(conn, f"bot-{index}", players=("alice", "bot"),
                       mode="server_bot", at=BOT_DAY + index)
            before = {table: rows(conn, table) for table in
                      ("profile_progress", "season_players", "progress_counters",
                       "achievements", "inventory")}
            rating_before = conn.execute(
                "SELECT rating FROM players WHERE player_id='alice'").fetchone()[0]
            sixth = finish(conn, "bot-sixth", players=("alice", "bot"),
                           mode="server_bot", at=BOT_DAY + 5)["personal"]["alice"]
            self.assertFalse(sixth["credited"])
            self.assertEqual(sixth["reward_reason"], "bot_daily_limit")
            self.assertEqual((sixth["xp_delta"], sixth["season_points_delta"]), (0, 0))
            for table, snapshot in before.items():
                self.assertEqual(rows(conn, table), snapshot, table)
            self.assertEqual(conn.execute(
                "SELECT rating FROM players WHERE player_id='alice'").fetchone()[0],
                rating_before)
            next_day = finish(conn, "bot-next-day", players=("alice", "bot"),
                              mode="server_bot", at=BOT_DAY + 86400)["personal"]["alice"]
            self.assertEqual(next_day["xp_delta"], 20)

            progression_before = {table: rows(conn, table) for table in
                                  ("profile_progress", "season_players", "progress_counters",
                                   "achievements", "inventory", "mode_stats")}
            local = finish(conn, "local-win", players=("alice", "bob"), mode="local",
                           at=BOT_DAY + 86401)["personal"]["alice"]
            self.assertEqual(local["reward_reason"], "mode_not_rewarded")
            self.assertEqual((local["xp_delta"], local["season_points_delta"]), (0, 0))
            self.assertEqual(local["rating_after"], rating_before)
            for table, snapshot in progression_before.items():
                self.assertEqual(rows(conn, table), snapshot, table)
            self.record("03_bot_limit", sixth_xp=0, sixth_points=0,
                        progression_unchanged=True, next_day_xp=20,
                        local_rating=rating_before, local_progression_unchanged=True)

    def test_04_threshold_repeat_reconnect_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "threshold.db"
            with closing(sqlite3.connect(db)) as conn:
                init_db(conn)
                store.ensure_profile(conn, "alice", now=START)
                conn.execute(
                    "INSERT INTO season_players(player_id, season_id, games, wins,"
                    " qualified, peak_league, last_elo, last_display, rating_changed_at,"
                    " season_points) VALUES ('alice', ?, 5, 3, 1, 'silver', 1000, 1000, ?, 249)",
                    (SEASON, START))
                conn.commit()
                first = finish(conn, "threshold")["personal"]["alice"]
                self.assertEqual(first["season_points_before"], 249)
                self.assertEqual(first["season_points_after"], 279)
                track = [item for item in first["unlocked"]
                         if item.get("source") == "season_track"]
                self.assertEqual([item["item_id"] for item in track],
                                 ["void_ascension_title_operator"])
                second = finish(conn, "threshold")["personal"]["alice"]
                self.assertEqual(first, second)
                notices = [profile_service.notifications(conn, "alice") for _ in range(2)]
                self.assertEqual(notices[0], notices[1])
                self.assertEqual(len(notices[0]["rows"]), 1)
            with closing(sqlite3.connect(db)) as conn:
                restarted = store.stored_personal_results(conn, "threshold")["alice"]
                self.assertEqual(restarted, first)
                self.assertEqual(conn.execute(
                    "SELECT season_points FROM season_players"
                    " WHERE player_id='alice' AND season_id=?", (SEASON,)).fetchone()[0], 279)
                self.assertEqual(conn.execute(
                    "SELECT COUNT(*) FROM inventory WHERE player_id='alice'"
                    " AND item_id='void_ascension_title_operator'").fetchone()[0], 1)
                self.assertEqual(conn.execute(
                    "SELECT COUNT(*) FROM grant_ledger WHERE player_id='alice'"
                    " AND source='season_track' AND item_id='void_ascension_title_operator'"
                ).fetchone()[0], 1)
            self.record("04_threshold", before=249, after=279, season_track_grants=1,
                        repeat_same=True, reconnect_same=True, restart_same=True)

    def test_05_atomic_combined_rewards_and_lost_delivery(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                server = Server(CATALOG, root / "combined.db", matches_dir=root / "matches",
                                require_auth=False, progression_enabled=True)
                try:
                    for player_id in ("alice", "bob"):
                        ratings.get_or_create_player(server._db, player_id, player_id)
                        store.ensure_profile(server._db, player_id, now=START - 30)
                        server._db.execute(
                            "UPDATE players SET rating=1090 WHERE player_id=?", (player_id,))
                        server._db.execute(
                            "INSERT INTO season_players(player_id, season_id, games, qualified)"
                            " VALUES (?, ?, 4, 0)", (player_id, SEASON))
                    server._db.execute(
                        "UPDATE profile_progress SET xp_total=40 WHERE player_id='alice'")
                    store.start_match(server._db, "combined", ("alice", "bob"),
                                      mode="rated_pvp", season_id=SEASON,
                                      rules_version="1.0.0", started_at=START - 30)
                    server._db.commit()
                    match = Match(server.deck_catalog, [1] * 30, [6] * 30, seed=7,
                                  match_id="combined", player_ids=("alice", "bob"))
                    match.engine.state.players[1].hero_hp = 0
                    match.engine.state.phase = "game_over"
                    match.engine.state.winner = 0
                    match._maybe_finish()
                    server.matches["combined"] = match
                    server._persist(match)

                    class BrokenSocket:
                        async def send(self, raw):
                            raise RuntimeError("delivery_lost")

                    broken, healthy = BrokenSocket(), FakeSocket()
                    server.sessions[broken] = {"player_id": "alice", "seat": 0, "match": match}
                    server.sessions[healthy] = {"player_id": "bob", "seat": 1, "match": match}
                    statements = []
                    server._db.set_trace_callback(statements.append)
                    await server._finish_match(match, finished_at=START)
                    server._db.set_trace_callback(None)
                    self.assertEqual(statements.count("BEGIN IMMEDIATE"), 1)
                    delivered = [msg for msg in healthy.messages if msg["type"] == "game_over"]
                    self.assertEqual(len(delivered), 1)
                    saved = store.stored_personal_results(server._db, "combined")["alice"]
                    self.assertEqual((saved["level_before"], saved["level_after"]), (1, 2))
                    self.assertEqual(saved["new_display"], 1106)
                    self.assertEqual(saved["ranked"]["league"], "gold")
                    achievement_ids = {item["id"] for item in saved["achievements"]}
                    self.assertTrue({"A03", "D01", "D05"}.issubset(achievement_ids))
                    notices = profile_service.notifications(server._db, "alice")
                    self.assertEqual(len(notices["rows"]), 1)
                    self.assertEqual(notices["rows"][0]["payload"]["personal"], saved)
                    history = profile_service.history(server._db, "alice", {})
                    self.assertEqual(history["total"], 1)
                    self.assertEqual(history["rows"][0]["progression"], saved)
                    counts_before = conn_counts = server._db.execute(
                        "SELECT (SELECT COUNT(*) FROM grant_ledger),"
                        " (SELECT COUNT(*) FROM inventory),"
                        " (SELECT COUNT(*) FROM notifications),"
                        " (SELECT COUNT(*) FROM participant_results)").fetchone()
                    await server._finish_match(match, finished_at=START + 1)
                    self.assertEqual(server._db.execute(
                        "SELECT (SELECT COUNT(*) FROM grant_ledger),"
                        " (SELECT COUNT(*) FROM inventory),"
                        " (SELECT COUNT(*) FROM notifications),"
                        " (SELECT COUNT(*) FROM participant_results)").fetchone(), counts_before)
                    self.record("05_combined_final", transaction_begin_immediate=1,
                                game_over_messages=1, notification_windows=1,
                                level="1→2", league="gold", achievements=sorted(achievement_ids),
                                delivery_lost_recovered=True, history_complete=True,
                                repeat_changed=False)
                finally:
                    server.close()
        asyncio.run(scenario())

    def test_06_close_uses_peak_and_new_season_recalibrates(self):
        config = copy.deepcopy(CONFIG)
        following = copy.deepcopy(config["seasons"][0])
        following.update({"id": "next_season", "name": "Следующий сезон",
                          "start_at": config["seasons"][0]["end_at"],
                          "end_at": "2027-04-12T00:00:00Z"})
        config["seasons"].append(following)
        progression_config.validate_config(config)
        with closing(sqlite3.connect(":memory:")) as conn:
            init_db(conn)
            ratings.get_or_create_player(conn, "alice", "alice")
            conn.execute("UPDATE players SET rating=1090 WHERE player_id='alice'")
            store.ensure_profile(conn, "alice", now=END - 100)
            conn.execute(
                "INSERT INTO season_players(player_id, season_id, games, wins, qualified,"
                " peak_league, last_elo, last_display, rating_changed_at)"
                " VALUES ('alice', ?, 10, 8, 1, 'gold', 1090, 1090, ?)", (SEASON, END - 100))
            for index, elo in enumerate((1000, 1010), 1):
                player = f"other-{index}"
                store.ensure_profile(conn, player, now=END - 100)
                conn.execute(
                    "INSERT INTO season_players(player_id, season_id, games, wins, qualified,"
                    " peak_league, last_elo, last_display, rating_changed_at)"
                    " VALUES (?, ?, 5, 2, 1, 'silver', ?, ?, ?)",
                    (player, SEASON, elo, elo, END - 90 + index))
            conn.commit()
            self.assertEqual(seasons.begin_close(conn, config, END), [SEASON])
            closed = seasons.finalize_season(conn, config, SEASON, END + 1800)
            self.assertEqual(closed["status"], "closed")
            old = conn.execute(
                "SELECT finalized_place, peak_league, last_display FROM season_players"
                " WHERE player_id='alice' AND season_id=?", (SEASON,)).fetchone()
            self.assertEqual(old, (1, "gold", 1090))
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM inventory WHERE player_id='alice'"
                " AND item_id='void_ascension_frame_gold'").fetchone()[0], 1)
            profile = profile_service.profile(conn, "alice", config, END + 1801)
            self.assertEqual(profile["stats"]["rating"], 1090)
            self.assertEqual(profile["ranked"]["season_id"], "next_season")
            self.assertEqual((profile["ranked"]["calibration_games"],
                              profile["ranked"]["calibration_required"]), (0, 5))
            self.assertIsNone(profile["ranked"]["league"])
            conn.commit()  # profile может создать стандартный инвентарь нового игрока
            state_repeat = seasons.finalize_season(conn, config, SEASON, END + 1900)
            self.assertEqual(state_repeat, closed)
            self.assertEqual(conn.execute(
                "SELECT finalized_place FROM season_players"
                " WHERE player_id='alice' AND season_id=?", (SEASON,)).fetchone()[0], 1)
            self.record("06_season_close", old_place=1, old_peak="gold",
                        old_current="silver", frame="void_ascension_frame_gold",
                        new_season_elo=1090, new_calibration="0/5", old_place_changed=False)

    def test_07_real_ws_compatibility_reconnect_and_queue_recovery(self):
        async def scenario():
            old_tick = app_module.MATCHMAKING_TICK_SEC
            app_module.MATCHMAKING_TICK_SEC = 0.02
            clients = []
            mm = None
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                server = Server(CATALOG, root / "ws.db", matches_dir=root / "matches",
                                require_auth=False, progression_enabled=True, seed=7)
                try:
                    async with websockets.serve(server.handle, "127.0.0.1", 0) as wss:
                        url = f"ws://127.0.0.1:{wss.sockets[0].getsockname()[1]}"
                        mm = asyncio.create_task(server.matchmaking_loop())

                        async def make_client(player_id, capabilities):
                            client = WSClient()
                            clients.append(client)
                            welcome = await client.connect(url, player_id, capabilities)
                            return client, welcome

                        async def start_pair(label, caps0, caps1):
                            a, _ = await make_client(f"{label}-a", caps0)
                            b, _ = await make_client(f"{label}-b", caps1)
                            await a.send({"type": "queue_join"})
                            await b.send({"type": "queue_join"})
                            ma, mb = await a.next("match_found"), await b.next("match_found")
                            self.assertEqual(ma["match_id"], mb["match_id"])
                            await a.next("state"), await b.next("state")
                            return a, b, ma, mb

                        completed = []
                        for label, caps0, caps1 in (
                                ("old-old", None, None),
                                ("old-new", None, ["progression_v1"]),
                                ("new-new", ["progression_v1"], ["progression_v1"])):
                            a, b, ma, mb = await start_pair(label, caps0, caps1)
                            first = a if ma["seat"] == 0 else b
                            await first.send({"type": "surrender", "match_id": ma["match_id"]})
                            overs = await a.next("game_over"), await b.next("game_over")
                            self.assertTrue(all(msg["winner_seat"] == 1 for msg in overs))
                            self.assertEqual({msg["progression"]["player_id"] for msg in overs},
                                             {a.player_id, b.player_id})
                            await a.close(), await b.close()
                            completed.append(label)

                        a, b, ma, mb = await start_pair("retry", ["progression_v1"],
                                                       ["progression_v1"])
                        active = a if ma["seat"] == 0 else b
                        other = b if active is a else a
                        original_seq = server.matches[ma["match_id"]].seq
                        action = {"kind": "end_play_phase"}
                        await active.send({"type": "intent", "match_id": ma["match_id"],
                                           "seq_expected": original_seq, "action": action,
                                           "intent_id": "reconnect-only-once"})
                        accepted = await active.next("state")
                        await other.next("state")
                        seq_after = accepted["seq"]
                        turn_after = server.matches[ma["match_id"]].engine.state.turn
                        player_id = active.player_id
                        await active.close()
                        await asyncio.sleep(0.05)
                        restored, welcome = await make_client(player_id, ["progression_v1"])
                        self.assertIn(ma["match_id"],
                                      {item["match_id"] for item in welcome["active_matches"]})
                        await restored.send({"type": "rejoin", "match_id": ma["match_id"],
                                             "last_seq": original_seq})
                        await restored.next("state")
                        await restored.send({"type": "intent", "match_id": ma["match_id"],
                                             "seq_expected": original_seq, "action": action,
                                             "intent_id": "reconnect-only-once"})
                        duplicate = await restored.next("state")
                        self.assertTrue(duplicate["duplicate"])
                        self.assertEqual(duplicate["seq"], seq_after)
                        self.assertEqual(server.matches[ma["match_id"]].engine.state.turn,
                                         turn_after)
                        await other.send({"type": "surrender", "match_id": ma["match_id"]})
                        await restored.next("game_over"), await other.next("game_over")
                        await restored.close(), await other.close()

                        mm.cancel()
                        with suppress(asyncio.CancelledError):
                            await mm
                        mm = None
                        leaving, waiting, replacement = await asyncio.gather(
                            make_client("leaving", None), make_client("waiting", None),
                            make_client("replacement", None))
                        leaving, waiting, replacement = leaving[0], waiting[0], replacement[0]
                        for client in (leaving, waiting, replacement):
                            await client.send({"type": "queue_join"})
                            await client.next("queue_joined")
                        await leaving.close()
                        await asyncio.sleep(0.05)
                        await server._matchmaking_tick(now=time.time() + 3)
                        mw, mr = await waiting.next("match_found"), await replacement.next("match_found")
                        self.assertEqual(mw["match_id"], mr["match_id"])
                        first = waiting if mw["seat"] == 0 else replacement
                        await first.send({"type": "surrender", "match_id": mw["match_id"]})
                        await waiting.next("game_over"), await replacement.next("game_over")
                        await waiting.close(), await replacement.close()
                        self.record("07_ws_compatibility", completed=completed,
                                    duplicate_after_reconnect=True, turn_advanced_twice=False,
                                    queue_recovered_after_departure=True)
                finally:
                    if mm is not None:
                        mm.cancel()
                        with suppress(asyncio.CancelledError):
                            await mm
                    for client in clients:
                        with suppress(Exception):
                            await client.close()
                    server.close()
                    app_module.MATCHMAKING_TICK_SEC = old_tick
        asyncio.run(scenario())

    @unittest.skipIf(shutil.which("bash") is None, "нужен bash для файлового этапа install.sh")
    def test_08_real_archive_clean_upgrade_and_separate_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "decard-server.tar.gz"
            build_release.build_tgz(archive, build_release.SERVER_DIRS,
                                    build_release.SERVER_FILES, extra={}, top="decard-server")
            required = {
                "decard-server/data/progression.json",
                "decard-server/data/generic_cards.json",
                "decard-server/data/card_catalog.json",
                "decard-server/server/progression_store.py",
                "decard-server/client/index.html",
                "decard-server/client/progression.js",
                "decard-server/client/progression.css",
                "decard-server/install/server/vendor",
            }
            with tarfile.open(archive, "r:gz") as tar:
                names = set(tar.getnames())
                for name in required - {"decard-server/install/server/vendor"}:
                    self.assertIn(name, names)
                self.assertTrue(any(name.startswith("decard-server/install/server/vendor/")
                                    for name in names))
                tar.extractall(root / "unpacked", filter="data")
            source = root / "unpacked" / "decard-server"
            code = (
                "import sys; from pathlib import Path; sys.path.insert(0, str(Path.cwd()));"
                " from server import progression_config, progression_store;"
                " from game_core.cards import Catalog;"
                " from scanner.deck_builder import catalog_with_generics;"
                " c=catalog_with_generics(Catalog.load('data/card_catalog.json'));"
                " assert 9000 in c.ids;"
                " cfg=progression_config.load_progression('data/progression.json');"
                " assert len(cfg['seasons'][0]['rewards']) == 8; print('archive imports: ok')"
            )
            imported = subprocess.run([sys.executable, "-I", "-S", "-c", code], cwd=source,
                                      check=True, capture_output=True, text=True, timeout=30)
            self.assertIn("archive imports: ok", imported.stdout)

            script = (ROOT / "install" / "server" / "install.sh").read_text(encoding="utf-8")
            files_block = script.split("# --- файлы ---", 1)[1].split("# --- venv", 1)[0]
            command = 'APP_DIR="$1"\nSRC_DIR="$2"\n' + files_block

            def install_files(app):
                subprocess.run(["bash", "-c", command, "bash",
                                str(app).replace("\\", "/"), str(source).replace("\\", "/")],
                               check=True, capture_output=True, text=True, timeout=60)

            app = root / "clean-install"
            install_files(app)
            for relative in ("data/progression.json", "data/generic_cards.json",
                             "server/progression_store.py", "client/index.html",
                             "client/progression.js", "client/progression.css"):
                self.assertTrue((app / relative).is_file(), relative)

            db = app / "db" / "agentcards.db"
            with closing(sqlite3.connect(db)) as conn:
                init_legacy(conn)
                conn.execute(
                    "INSERT INTO players(player_id, name, rating, games, wins)"
                    " VALUES ('installed-player', 'Установленный', 1187, 40, 19)")
                conn.commit()
            audit = app / "data" / "audit" / "audit.ndjson"
            snapshot = app / "data" / "matches" / "match_7.json"
            audit.write_text('{"event":"keep"}\n', encoding="utf-8")
            snapshot.write_text('{"match":"keep"}', encoding="utf-8")
            (app / "client" / "index.html").write_text("old client", encoding="utf-8")
            db_before = db.read_bytes()
            install_files(app)
            self.assertEqual(db.read_bytes(), db_before)
            self.assertEqual(audit.read_text(encoding="utf-8"), '{"event":"keep"}\n')
            self.assertEqual(snapshot.read_text(encoding="utf-8"), '{"match":"keep"}')
            self.assertNotEqual((app / "client" / "index.html").read_text(encoding="utf-8"),
                                "old client")
            backups = list((app / "backups").glob("*/db/agentcards.db"))
            self.assertEqual(len(backups), 1)
            self.assertTrue(list((app / "backups").glob("*/data/audit/audit.ndjson")))
            self.assertTrue(list((app / "backups").glob("*/data/matches/match_7.json")))
            store.migrate_path(db, root / "post-update-migration-backups", now=END)
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute(
                    "SELECT rating, games, wins FROM players WHERE player_id='installed-player'"
                ).fetchone(), (1187, 40, 19))

            restored = root / "separate-instance" / "agentcards.db"
            store.restore_backup(backups[0], restored)
            migration_backup = store.migrate_path(restored, root / "restore-backups", now=END)
            self.assertIsNotNone(migration_backup)
            with closing(sqlite3.connect(restored)) as conn:
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(conn.execute(
                    "SELECT rating, games, wins FROM players WHERE player_id='installed-player'"
                ).fetchone(), (1187, 40, 19))
            self.record("08_archive_install", archive_bytes=archive.stat().st_size,
                        clean_required_files=True, offline_wheels_present=True,
                        isolated_archive_import=True, db_preserved=True,
                        audit_preserved=True, matches_preserved=True,
                        installer_backup=True, separate_restore=True,
                        linux_systemd_venv_tested=False)


def main():
    output = ROOT / "artifacts" / "stage10" / "acceptance.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Stage10Acceptance)
    cases = list(suite)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    scenarios = []
    for case in cases:
        status = "passed"
        if any(case.id() == item for item in {entry[0].id() for entry in result.failures}):
            status = "failed"
        elif any(case.id() == item for item in {entry[0].id() for entry in result.errors}):
            status = "error"
        elif any(case.id() == item for item in {entry[0].id() for entry in result.skipped}):
            status = "skipped"
        scenarios.append({"test": case.id(), "status": status})
    payload = {
        "suite": "stage10_acceptance", "tests_run": result.testsRun,
        "failures": len(result.failures), "errors": len(result.errors),
        "skipped": len(result.skipped), "scenarios": scenarios,
        "observations": Stage10Acceptance.observations,
        "failure_details": [{"test": case.id(), "traceback": trace}
                            for case, trace in [*result.failures, *result.errors]],
        "limitations": [
            "На Windows проверен файловый этап install.sh; root, systemd, venv и реальный Linux-запуск не проверялись.",
            "Совместимость завершения проверена через настоящий WS и surrender; полный lethal-матч покрыт server.tests.test_ws_integration.",
        ],
    }
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Отчёт: {output}")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
