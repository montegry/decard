# -*- coding: utf-8 -*-
"""WebSocket-сервер Decard (ADR-0005): сессии, очередь, матчмейкинг Elo,
маршрутизация Intent в матчи. Запуск: python -m server.app [--port 8765].
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import random
import sqlite3
import time
from pathlib import Path

import websockets
from websockets.protocol import State

from game_core.cards import Catalog
from log_support import configure_logging

from . import (accounts, alpha_stats, bot, deckcheck, match_results, outcomes,
               progress_facts, progression_config, progression_store, profile_service,
               protocol, ranked, ratings, rewards, seasons)
from .match import Match, Reject

ROOT = Path(__file__).resolve().parent.parent
logger = logging.getLogger("decard.server")
MATCHMAKING_WINDOW_START = 100.0
MATCHMAKING_WINDOW_STEP = 50.0
MATCHMAKING_WINDOW_MAX = 400.0
MATCHMAKING_TICK_SEC = 2.0


class Server:
    def __init__(
        self,
        catalog: Catalog,
        db_path: str | Path,
        audit_dir: str | Path | None = None,
        matches_dir: str | Path | None = None,
        deck_builder=None,
        seed: int | None = None,
        require_auth: bool = True,
        progression_path: str | Path | None = None,
        progression_enabled: bool | None = None,
    ):
        self.catalog = catalog
        # Каталог для матчей/валидации клиентских колод: + generic 9000+
        # (env-колоды сканера). Если generics уже внутри — не дублируем.
        # Отсутствие scanner — ошибка развёртывания: не запускаемся молча
        # с каталогом, который будет отклонять штатные клиентские колоды.
        if any(cid >= 9000 for cid in catalog.ids):
            self.deck_catalog = catalog
        else:
            from scanner.deck_builder import catalog_with_generics
            self.deck_catalog = catalog_with_generics(catalog)
        logger.info("deck_catalog_loaded cards=%d generic=%d",
                    len(self.deck_catalog.ids),
                    sum(cid >= 9000 for cid in self.deck_catalog.ids))
        self.audit_dir = audit_dir
        self.matches_dir = Path(matches_dir) if matches_dir else None
        self.rng = random.Random(seed)
        self.require_auth = require_auth
        self.progression_backup = progression_store.migrate_path(db_path)
        self._db = sqlite3.connect(str(db_path))
        self.progression_config = progression_config.load_progression(progression_path)
        self.progression_enabled = (
            progression_config.progression_enabled(self.progression_config)
            if progression_enabled is None else bool(progression_enabled))
        ratings.init_ratings(self._db)
        accounts.init_accounts(self._db)
        alpha_stats.init_alpha_stats(self._db)
        match_results.init_match_results(self._db)
        progression_store.migrate_database(self._db)
        # колоды: по умолчанию — как в калибровке симулятора
        self._deck_builder = deck_builder or self._default_decks
        self.sessions: dict[object, dict] = {}  # ws -> {player_id, seat, match}
        self.queue: list[dict] = []  # {ws, player_id, rating, since, window}
        self.matches: dict[str, Match] = {}
        self._bot_running: set[str] = set()
        self._closed = False
        # Отключения — серверные метаданные, не часть GameState/snapshot hash.
        self.disconnected_at: dict[str, dict[int, float]] = {}
        # Политика — серверные метаданные, не входит в GameState/replay-хеш.
        self._bot_policies: dict[str, str] = {}
        self._load_matches()
        self._restore_presence()
        # Только incremental broadcast содержит визуальные события. После restore
        # журнал считается уже показанным: старая история не проигрывается повторно.
        self._visual_seq: dict[str, int] = {
            match_id: match.seq for match_id, match in self.matches.items()}
        match_results.sync_match_counter(self._db, self.matches)

    # ---------------------------------------------------- персистентность (W6)
    def _snapshot_paths(self, match_id: str) -> tuple[Path, Path, Path]:
        primary = self.matches_dir / f"match_{match_id}.json"
        return primary, Path(f"{primary}.bak"), self.matches_dir / f".match_{match_id}.tmp"

    def _bot_policy_paths(self, match_id: str) -> tuple[Path, Path]:
        primary = self.matches_dir / f"match_{match_id}.bot.json"
        return primary, self.matches_dir / f".match_{match_id}.bot.tmp"

    def _facts_paths(self, match_id: str) -> tuple[Path, Path]:
        primary = self.matches_dir / f"match_{match_id}.facts.json"
        return primary, self.matches_dir / f".match_{match_id}.facts.tmp"

    def _load_facts(self, match: Match) -> None:
        primary, _ = self._facts_paths(match.match_id)
        if not primary.exists():
            match.progress_facts = progress_facts.legacy_match_facts()
            return
        try:
            facts = progress_facts.validate_facts(json.loads(
                primary.read_text(encoding="utf-8")))
            if facts["last_seq"] != match.seq:
                facts["complete"] = False  # рассинхрон sidecar не доказывает условия
            match.progress_facts = facts
        except Exception as exc:
            logger.error("facts_restore_failed match_id=%s error=%s",
                         match.match_id, type(exc).__name__)
            match.progress_facts = progress_facts.legacy_match_facts()

    def _persist_facts(self, match: Match) -> None:
        primary, tmp = self._facts_paths(match.match_id)
        with tmp.open("w", encoding="utf-8") as stream:
            json.dump(match.progress_facts, stream, ensure_ascii=False,
                      sort_keys=True, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(primary)
        self._fsync_directory(self.matches_dir)

    def _load_bot_policy(self, match_id: str) -> str:
        """Старые матчи без sidecar остаются на прежнем базовом боте."""
        primary, _ = self._bot_policy_paths(match_id)
        if not primary.exists():
            return "basic"
        try:
            payload = json.loads(primary.read_text(encoding="utf-8"))
            difficulty = payload["bot_difficulty"]
            if difficulty not in bot.BOT_DIFFICULTIES:
                raise ValueError("unknown_bot_difficulty")
            return difficulty
        except Exception as exc:
            logger.error("bot_policy_restore_failed file=%s error=%s",
                         primary.name, type(exc).__name__)
            return "basic"

    def _load_matches(self) -> None:
        """Поднять primary либо резервную копию, не раскрывая данные в логах."""
        if self.matches_dir is None or not self.matches_dir.exists():
            return
        match_ids = {
            f.name[6:-5] for f in self.matches_dir.glob("match_*.json")
            if not f.name.endswith((".bot.json", ".facts.json"))
        }
        match_ids.update(
            f.name[6:-9] for f in self.matches_dir.glob("match_*.json.bak")
            if not f.name.endswith((".bot.json.bak", ".facts.json.bak")))
        for match_id in sorted(match_ids):
            primary, backup, tmp = self._snapshot_paths(match_id)
            for f in (primary, backup):
                if not f.exists():
                    continue
                try:
                    snap = json.loads(f.read_text(encoding="utf-8"))
                    if not isinstance(snap, dict):
                        raise ValueError("snapshot_not_object")
                    m = Match.restore(self.deck_catalog, snap, audit_dir=self.audit_dir)
                    if m.match_id != match_id:
                        raise ValueError("snapshot_match_id_mismatch")
                    self._load_facts(m)
                    if m.over:
                        # Snapshot сохранён до финализации: восстановление обязано
                        # записать результат, а не просто удалить завершённый матч.
                        self._record_match_result(m)
                        for path in (primary, backup, tmp, *self._bot_policy_paths(match_id),
                                     *self._facts_paths(match_id)):
                            path.unlink(missing_ok=True)
                        self._bot_policies.pop(match_id, None)
                        break
                    self.matches[m.match_id] = m
                    if "bot" in m.player_ids:
                        self._bot_policies[m.match_id] = self._load_bot_policy(m.match_id)
                    break
                except Exception as exc:  # пробуем резервную копию
                    logger.error("snapshot_restore_failed file=%s error=%s",
                                 f.name, type(exc).__name__)

    @staticmethod
    def _fsync_directory(path: Path) -> None:
        """Синхронизировать каталог там, где ОС это поддерживает."""
        try:
            fd = os.open(path, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)

    def _persist_bot_policy(self, match: Match) -> None:
        """Sidecar не входит в snapshot_hash и потому не меняет replay."""
        difficulty = self._bot_policies.get(match.match_id, "basic")
        primary, tmp = self._bot_policy_paths(match.match_id)
        if primary.exists():
            try:
                current = json.loads(primary.read_text(encoding="utf-8"))
                if current == {"bot_difficulty": difficulty}:
                    return
            except (OSError, ValueError):
                pass
        with tmp.open("w", encoding="utf-8") as f:
            f.write(json.dumps({"bot_difficulty": difficulty}, ensure_ascii=False))
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(primary)
        self._fsync_directory(self.matches_dir)

    def _persist(self, match: Match) -> None:
        """Atomic replace с предыдущей исправной копией и fsync файла."""
        if self.matches_dir is None:
            return
        self.matches_dir.mkdir(parents=True, exist_ok=True)
        primary, backup, tmp = self._snapshot_paths(match.match_id)
        payload = json.dumps(match.snapshot(include_hash=True), ensure_ascii=False,
                             allow_nan=False)
        with tmp.open("w", encoding="utf-8") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        if primary.exists():
            primary.replace(backup)
        tmp.replace(primary)
        self._fsync_directory(self.matches_dir)
        if "bot" in match.player_ids:
            self._persist_bot_policy(match)
        self._persist_facts(match)

    def _drop_persisted(self, match: Match) -> None:
        self._bot_policies.pop(match.match_id, None)
        self._visual_seq.pop(match.match_id, None)
        if self.matches_dir is not None:
            paths = (*self._snapshot_paths(match.match_id),
                     *self._bot_policy_paths(match.match_id),
                     *self._facts_paths(match.match_id))
            for path in paths:
                path.unlink(missing_ok=True)

    # ---------------------------------------------------------------- колоды
    def _default_decks(self, player_ids=None, rng=None) -> tuple[list[int], list[int]]:
        from simulator.run_calibration import build_decks
        return build_decks(rng or self.rng, self.catalog.ids, mode="sample",
                           deck_size=30, copies=2)

    def _build_decks(self, player_ids) -> tuple[list[int], list[int]]:
        """Колоды матча через deck_builder; None → откат на дефолт."""
        decks = self._deck_builder(player_ids, self.rng)
        return decks if decks is not None else self._default_decks(
            player_ids, self.rng)

    # ---------------------------------------------------------------- утилиты
    @staticmethod
    def _is_open(ws) -> bool:
        """websockets 17 (asyncio-backend): у соединения нет .closed, есть .state."""
        st = getattr(ws, "state", None)
        if st is not None:
            return st is State.OPEN
        return not getattr(ws, "closed", False)

    @staticmethod
    async def _send(ws, msg: dict) -> None:
        await ws.send(json.dumps(msg, ensure_ascii=False))

    def _match_players(self, match: Match):
        return [(ws, s) for ws, s in self.sessions.items() if s.get("match") is match]

    @staticmethod
    def _visual_events(match: Match, since: int) -> list[dict]:
        """Публичная часть actions для анимации, без карт добора и чужой руки.

        Это временные метаданные ответа, не часть GameState/snapshot/replay.
        Цель заклинания восстанавливается клиентом из публичной дельты view.
        """
        events = []
        for entry in match.event_log:
            if entry["seq"] <= since or entry["kind"] != "actions":
                continue
            payload = entry["payload"]
            kind = payload["kind"]
            if kind not in ("play_card", "attack"):
                continue
            item = {"seq": entry["seq"], "actor": payload["actor"], "kind": kind}
            log_kind = "play" if kind == "play_card" else "attack"
            record = next((r for r in payload["engine_log"] if r[0] == log_kind), None)
            if record is None:
                continue
            if kind == "play_card":
                item["card_id"] = record[2]  # розыгранная карта уже публична
            else:
                item.update({"attacker_id": record[2], "target": record[3]})
            events.append(item)
        return events

    async def _broadcast_state(self, match: Match) -> None:
        since = self._visual_seq.get(match.match_id, 0)
        events = self._visual_events(match, since)
        for ws, s in self._match_players(match):
            try:
                msg = {"type": "state", "seq": match.seq,
                       "view": match.view(s["seat"])}
                if events:
                    msg["events"] = events
                await self._send(ws, msg)
            except websockets.ConnectionClosed:
                pass  # игрок отвалился; реконнект через rejoin
        self._visual_seq[match.match_id] = match.seq

    # ---------------------------------------------------------------- сообщения
    async def handle(self, ws) -> None:
        remote = getattr(ws, "remote_address", None)
        logger.info("client_connected remote=%s", remote)
        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    logger.warning("bad_json remote=%s", remote)
                    await self._send(ws, {"type": "error", "code": "bad_json",
                                          "message": "сообщение не JSON"})
                    continue
                try:
                    await self._dispatch(ws, msg)
                except Reject as e:
                    logger.info("intent_rejected code=%s remote=%s", e.code, remote)
                    await self._send(ws, {"type": "intent_rejected",
                                          "code": e.code, "message": e.message})
                except protocol.ProtocolError as e:
                    logger.warning("protocol_error code=%s remote=%s message=%s",
                                   e.code, remote, e.message)
                    await self._send(ws, {"type": "error",
                                          "code": e.code, "message": e.message})
        except websockets.ConnectionClosed:
            logger.info("client_connection_closed remote=%s", remote)
        except Exception:
            logger.exception("unhandled_connection_error remote=%s", remote)
            try:
                await self._send(ws, {"type": "error", "code": "internal_error",
                                      "message": "внутренняя ошибка сервера"})
            except Exception:
                pass
        finally:
            self._disconnect(ws)
            logger.info("client_disconnected remote=%s", remote)

    async def _dispatch(self, ws, msg: dict) -> None:
        mtype = msg.get("type")
        try:
            if mtype == "register":
                await self._on_auth(ws, msg, register=True)
            elif mtype == "login":
                await self._on_auth(ws, msg, register=False)
            elif mtype == "logout":
                accounts.logout(self._db, msg.get("token"))
                self.sessions.pop(ws, None)
                await self._send(ws, {"type": "logout_ok"})
            elif mtype == "hello":
                await self._on_hello(ws, msg)
            elif mtype == "queue_join":
                await self._on_queue_join(ws, msg)
            elif mtype == "queue_leave":
                self.queue = [q for q in self.queue if q["ws"] is not ws]
            elif mtype == "presence_get":
                await self._on_presence(ws)
            elif mtype == "play_bot":
                await self._on_play_bot(ws, msg)
            elif mtype == "surrender":
                await self._on_surrender(ws, msg)
            elif mtype == "intent":
                await self._on_intent(ws, msg)
            elif mtype == "rejoin":
                await self._on_rejoin(ws, msg)
            elif mtype == "profile":
                await self._on_profile(ws)
            elif mtype in {"profile_get", "season_get", "leaderboard_get",
                           "achievements_get", "achievement_pin", "achievement_unpin",
                           "inventory_get", "equip_item", "history_get",
                           "notifications_get", "notifications_ack"}:
                await self._on_profile_request(ws, msg)
            elif mtype == "ping":
                await self._send(ws, {"type": "pong"})
            else:
                await self._send(ws, {"type": "error", "code": "bad_type",
                                      "message": f"неизвестный type: {mtype!r}"})
        except accounts.AuthError as e:
            logger.warning("auth_error code=%s", e.code)
            await self._send(ws, {"type": "auth_error",
                                  "code": e.code, "message": e.message})
        except (profile_service.ProfileError, rewards.InventoryError) as e:
            await self._send(ws, {"type": "error", "code": e.code,
                                  "message": str(e),
                                  **self._request_fields(msg)})

    async def _on_auth(self, ws, msg: dict, register: bool) -> None:
        """Регистрация/вход до создания игровой сессии."""
        fn = accounts.register if register else accounts.login
        player_id, token = fn(self._db, msg.get("login"), msg.get("password"))
        logger.info("auth_success player=%s register=%s", player_id, register)
        await self._send(ws, {"type": "auth_success",
                              "player_id": player_id, "token": token})

    async def _on_hello(self, ws, msg: dict) -> None:
        token = msg.get("token")
        if self.require_auth:
            player_id = accounts.resolve(self._db, token)
            claimed = msg.get("player_id")
            if claimed is not None and claimed != player_id:
                raise accounts.AuthError(
                    "bad_session", "сессия принадлежит другому игроку")
        else:  # изолированные тесты игрового протокола без аккаунтов
            player_id = msg.get("player_id")
            if (not isinstance(player_id, str) or not player_id
                    or not isinstance(token, str)):
                raise protocol.ProtocolError("bad_hello", "нужны player_id и token")
        player = ratings.get_or_create_player(self._db, player_id, player_id)
        alpha_stats.record_login(self._db, player_id)
        requested_capabilities = msg.get("capabilities", [])
        if not isinstance(requested_capabilities, list):
            requested_capabilities = []
        self.sessions[ws] = {"player_id": player_id, "token": token,
                             "seat": None, "match": None,
                             "capabilities": requested_capabilities}
        # незавершённые матчи игрока — клиент предложит «Продолжить» (W6)
        parked = [
            {"match_id": m.match_id, "turn": m.engine.state.turn,
             "phase": m.engine.state.phase,
             "opponent": m.player_ids[1 - m.player_ids.index(player_id)],
             **({"opponent_label": bot.BOT_DIFFICULTY_LABELS[
                 self._bot_policies.get(m.match_id, "basic")]}
                if "bot" in m.player_ids else {})}
            for m in self.matches.values()
            if player_id in m.player_ids and not m.over
        ]
        await self._send(ws, {"type": "welcome", "player_id": player_id,
                              "rating": player["rating"],
                              "games": player["games"], "wins": player["wins"],
                              "active_matches": parked,
                              "capabilities": profile_service.capabilities(
                                  self.progression_enabled)})

    def _require_session(self, ws) -> dict:
        s = self.sessions.get(ws)
        if s is None:
            raise protocol.ProtocolError("no_session", "сначала hello")
        return s

    async def _on_presence(self, ws) -> None:
        """Публичные счётчики без логинов; аккаунт считается один раз."""
        self._require_session(ws)
        online = len({
            session["player_id"]
            for other_ws, session in self.sessions.items()
            if self._is_open(other_ws)
        })
        pvp_queue = len({
            entry["player_id"] for entry in self.queue
            if self._queue_eligible(entry)
        })
        await self._send(ws, {
            "type": "presence", "online": online, "pvp_queue": pvp_queue})

    @staticmethod
    def _request_fields(msg: dict) -> dict:
        request_id = msg.get("request_id")
        if request_id is None:
            return {}
        if (not isinstance(request_id, str) or not 1 <= len(request_id) <= 128
                or not request_id.isascii()
                or any(not 33 <= ord(ch) <= 126 for ch in request_id)):
            raise protocol.ProtocolError("bad_request_id", "некорректный request_id")
        return {"request_id": request_id}

    async def _profile_reply(self, ws, request: dict, response_type: str, **payload) -> None:
        await self._send(ws, {"type": response_type, **payload,
                              **self._request_fields(request)})

    async def _on_profile_request(self, ws, msg: dict) -> None:
        """Новый API: владелец определяется только текущей серверной сессией."""
        player_id = self._require_session(ws)["player_id"]
        with self._db:
            progression_store.ensure_profile(self._db, player_id)
        now = time.time()
        mtype = msg["type"]
        if mtype == "profile_get":
            data = profile_service.profile(
                self._db, player_id, self.progression_config, now)
            await self._profile_reply(ws, msg, "profile", **data)
        elif mtype == "season_get":
            data = profile_service.season_overview(
                self._db, player_id, self.progression_config, msg.get("season_id"), now)
            await self._profile_reply(ws, msg, "season", **data)
        elif mtype == "leaderboard_get":
            data = profile_service.leaderboard(
                self._db, player_id, self.progression_config, msg, now)
            await self._profile_reply(ws, msg, "leaderboard", **data)
        elif mtype == "achievements_get":
            data = profile_service.achievement_overview(
                self._db, player_id, self.progression_config)
            await self._profile_reply(ws, msg, "achievements", **data)
        elif mtype in {"achievement_pin", "achievement_unpin"}:
            if mtype == "achievement_pin":
                result = profile_service.pin_achievement(
                    self._db, player_id, msg.get("achievement_id"), msg.get("slot"),
                    self.progression_config)
            else:
                result = profile_service.unpin_achievement(
                    self._db, player_id, msg.get("slot"))
            await self._profile_reply(ws, msg, "achievement_pin_updated", **result)
        elif mtype == "inventory_get":
            data = rewards.list_inventory(self._db, player_id, self.progression_config)
            await self._profile_reply(ws, msg, "inventory", **data)
        elif mtype == "equip_item":
            result = rewards.equip_item(
                self._db, player_id, msg.get("slot"), msg.get("item_id"),
                self.progression_config)
            data = rewards.list_inventory(self._db, player_id, self.progression_config)
            await self._profile_reply(ws, msg, "inventory", selection=result, **data)
        elif mtype == "history_get":
            data = profile_service.history(self._db, player_id, msg)
            await self._profile_reply(ws, msg, "history", **data)
        elif mtype == "notifications_get":
            data = profile_service.notifications(
                self._db, player_id, msg.get("cursor", 0), msg.get("limit", 20))
            await self._profile_reply(ws, msg, "notifications", **data)
        elif mtype == "notifications_ack":
            result = profile_service.acknowledge(
                self._db, player_id, msg.get("notification_ids"), now)
            await self._profile_reply(ws, msg, "notifications_ack", **result)

    async def _on_profile(self, ws) -> None:
        """Отдать только данные текущей авторитетной сессии, без player_id из запроса."""
        player_id = self._require_session(ws)["player_id"]
        player = ratings.get_or_create_player(self._db, player_id, player_id)
        history = match_results.player_history(self._db, player_id, limit=8)
        await self._send(ws, {
            "type": "profile", "player_id": player_id,
            "stats": {"rating": round(player["rating"], 1),
                      "games": player["games"], "wins": player["wins"]},
            "record": history["record"], "matches": history["matches"],
        })

    def _parse_deck(self, msg: dict) -> list[int] | None:
        """Опциональная колода клиента; невалидная — ProtocolError."""
        if "deck" not in msg or msg["deck"] is None:
            return None
        try:
            return deckcheck.validate_deck(msg["deck"], self.deck_catalog)
        except deckcheck.DeckError as e:
            raise protocol.ProtocolError(e.code, e.message)

    def _player_has_active_match(self, player_id: str) -> bool:
        return any(not match.over and player_id in match.player_ids
                   for match in self.matches.values())

    def _season_id_at(self, timestamp: float) -> str | None:
        if not self.progression_enabled:
            return None
        season = ranked.season_at(self.progression_config, timestamp)
        return season["id"] if season is not None else None

    async def _on_queue_join(self, ws, msg: dict) -> None:
        s = self._require_session(ws)
        player_id = s["player_id"]
        if s.get("match") is not None or self._player_has_active_match(player_id):
            raise Reject(protocol.NOT_IN_MATCH, "вы уже в матче")
        duplicate = next((q for q in self.queue if q["player_id"] == player_id), None)
        if duplicate is not None:
            if duplicate["ws"] is ws:
                training = duplicate.get("training", False)
                await self._send(ws, {"type": "queue_joined",
                                      "mode": "training" if training else "rated_pvp",
                                      "rated": not training, "elo_affected": not training})
                return
            raise protocol.ProtocolError(
                "already_in_queue", "этот аккаунт уже ожидает матч")
        deck = self._parse_deck(msg)
        player = ratings.get_or_create_player(self._db, player_id, player_id)
        since = time.time()
        season_id = self._season_id_at(since)
        training = msg.get("training") is True
        self.queue.append({"ws": ws, "player_id": player_id,
                           "rating": player["rating"], "since": since,
                           "window": MATCHMAKING_WINDOW_START,
                           "deck": deck, "training": training,
                           "repeat_notices": set()})
        mode = "training" if training else "rated_pvp"
        logger.info("queue_joined player=%s mode=%s deck=%s", player_id, mode,
                    "client" if deck is not None else "server")
        await self._send(ws, {"type": "queue_joined", "mode": mode,
                              "rated": not training, "elo_affected": not training,
                              "season_id": season_id})

    def _pair_mode(self, qa: dict, qb: dict, now: float) -> str | None:
        rules = self.progression_config["matchmaking"]
        limit = int(rules["repeat_pair_limit"])
        if limit <= 0:  # явная настройка для очень малой аудитории
            if qa.get("training") or qb.get("training"):
                return "training" if qa.get("training") and qb.get("training") else None
            return "rated_pvp"
        count = progression_store.recent_pair_count(
            self._db, qa["player_id"], qb["player_id"], now=now,
            hours=float(rules["repeat_window_hours"]))
        training = qa.get("training", False) and qb.get("training", False)
        if count >= limit:
            return "training" if training else None
        return None if qa.get("training") or qb.get("training") else "rated_pvp"

    async def _notify_repeat_limits(self, anchor: dict, candidates: list[dict],
                                    now: float) -> None:
        rules = self.progression_config["matchmaking"]
        limit = int(rules["repeat_pair_limit"])
        if limit <= 0:
            return
        for other in candidates:
            count = progression_store.recent_pair_count(
                self._db, anchor["player_id"], other["player_id"], now=now,
                hours=float(rules["repeat_window_hours"]))
            if count < limit or (anchor.get("training") and other.get("training")):
                continue
            if other["player_id"] in anchor.get("repeat_notices", set()):
                continue
            anchor.setdefault("repeat_notices", set()).add(other["player_id"])
            other.setdefault("repeat_notices", set()).add(anchor["player_id"])
            for target, opponent in ((anchor, other), (other, anchor)):
                try:
                    await self._send(target["ws"], {
                        "type": "queue_notice", "code": "repeat_pair_limit",
                        "opponent": opponent["player_id"], "completed_matches": count,
                        "message": "Повторная встреча возможна только как тренировка без Elo и наград"})
                except Exception:
                    pass

    async def _on_surrender(self, ws, msg: dict) -> None:
        """Сдача — серверный технический исход, не Intent и не изменение Engine."""
        s = self._require_session(ws)
        match = s.get("match")
        if match is None or str(msg.get("match_id")) != match.match_id:
            raise Reject(protocol.NOT_IN_MATCH, "вы не в этом матче")
        if match.over:
            raise Reject(protocol.MATCH_OVER, "матч уже завершён")
        await self._finish_match(match, reason=outcomes.SURRENDER_REASON,
                                 technical_winner=1 - s["seat"])

    async def _on_intent(self, ws, msg: dict) -> None:
        s = self._require_session(ws)
        match = s.get("match")
        if match is None or str(msg.get("match_id")) != match.match_id:
            raise Reject(protocol.NOT_IN_MATCH, "вы не в этом матче")
        result = match.apply_intent(s["seat"], msg.get("action"),
                                    msg.get("seq_expected", -1),
                                    intent_id=msg.get("intent_id"))
        if result.get("duplicate"):
            # Повтор после потери ответа: только актуальный state отправителю.
            await self._send(ws, result)
            return
        self._persist(match)
        await self._broadcast_state(match)
        if match.over:
            await self._finish_match(match)
        elif self._is_bot_turn(match):
            await self._run_bot(match)

    # ---------------------------------------------------------------- бот (W5)
    @staticmethod
    def _is_bot_turn(match: Match) -> bool:
        return (not match.over and "bot" in match.player_ids
                and match.player_ids[match.engine.state.active_player] == "bot")

    async def _on_play_bot(self, ws, msg: dict) -> None:
        """Мгновенный матч против серверного бота: игрок — seat 0.

        Если клиент прислал валидную колоду (deck), играет ею;
        боту достаётся серверная колода."""
        s = self._require_session(ws)
        if s.get("match") is not None:
            raise Reject(protocol.NOT_IN_MATCH, "вы уже в матче")
        difficulty = msg.get("bot_difficulty", "basic")
        if difficulty not in bot.BOT_DIFFICULTIES:
            raise protocol.ProtocolError(
                "bad_bot_difficulty", "допустимые уровни бота: basic, normal")
        deck0 = self._parse_deck(msg)
        if deck0 is None:
            deck0, deck1 = self._build_decks((s["player_id"], "bot"))
        else:
            _, deck1 = self._build_decks(("bot", "bot"))
        if self._player_has_active_match(s["player_id"]):
            raise Reject(protocol.NOT_IN_MATCH, "вы уже в матче")
        # Колода и сложность уже проверены: ошибка выше не выбрасывает из очереди.
        self.queue = [q for q in self.queue if q["ws"] is not ws]
        match_id = match_results.reserve_match_id(self._db)
        started_at = time.time()
        progression_store.start_match(
            self._db, match_id, (s["player_id"], "bot"), mode="server_bot",
            season_id=self._season_id_at(started_at), started_at=started_at,
            rules_version=self.progression_config["rules_version"], ready=False)
        match = Match(self.deck_catalog, deck0, deck1,
                      seed=self.rng.randrange(2**31), match_id=match_id,
                      audit_dir=self.audit_dir,
                      player_ids=(s["player_id"], "bot"))
        self.matches[match_id] = match
        self._bot_policies[match_id] = difficulty
        self._persist(match)
        logger.info("bot_match_started match_id=%s difficulty=%s", match_id, difficulty)
        s["match"], s["seat"] = match, 0
        try:
            await self._send(ws, {"type": "match_found", "match_id": match_id,
                                  "seat": 0, "mode": "server_bot",
                                  "rated": False, "elo_affected": False,
                                  "opponent": {
                                      "player_id": "bot", "rating": None,
                                      "difficulty": difficulty,
                                      "label": bot.BOT_DIFFICULTY_LABELS[difficulty]}})
        except Exception:
            await self._cancel_match(match, reason="ready_cancelled")
            raise
        progression_store.mark_match_started(self._db, match_id)
        await self._broadcast_state(match)
        if self._is_bot_turn(match):
            await self._run_bot(match)

    async def _run_bot(self, match: Match) -> None:
        """Один цикл выбранной политики, включая восстановление после rejoin."""
        if match.match_id in self._bot_running:
            return
        self._bot_running.add(match.match_id)
        try:
            while self._is_bot_turn(match):
                await asyncio.sleep(0.4)
                seat = match.engine.state.active_player
                if self._bot_policies.get(match.match_id, "basic") == "normal":
                    bot.normal_take_turn(match, seat)
                else:
                    bot.bot_take_turn(match, seat)
                self._persist(match)
                await self._broadcast_state(match)
            if match.over:
                await self._finish_match(match)
        finally:
            self._bot_running.discard(match.match_id)

    async def _on_rejoin(self, ws, msg: dict) -> None:
        s = self._require_session(ws)
        match = self.matches.get(str(msg.get("match_id")))
        if match is None:
            raise Reject(protocol.NOT_IN_MATCH, "матч не найден")
        # восстановить привязку сессии к месту по player_id
        seat = None
        for i, pid in enumerate(match.player_ids):
            if pid == s["player_id"]:
                seat = i
        if seat is None:
            raise Reject(protocol.NOT_IN_MATCH, "вы не участник этого матча")
        # Неизвестный или чужой match_id не меняет состояние очереди.
        self.queue = [q for q in self.queue if q["ws"] is not ws]
        s["match"], s["seat"] = match, seat
        presence = self.disconnected_at.get(match.match_id)
        if presence is not None and seat in presence:
            presence.pop(seat, None)
            self._save_presence(match.match_id)
        await self._send(ws, match.rejoin(seat, int(msg.get("last_seq", 0))))
        if self._is_bot_turn(match):
            await self._run_bot(match)

    # ---------------------------------------------------------------- матчмейкинг
    async def matchmaking_loop(self) -> None:
        while True:
            await asyncio.sleep(MATCHMAKING_TICK_SEC)
            await self._season_tick()
            await self._presence_tick()
            await self._matchmaking_tick()

    async def _season_tick(self, now: float | None = None) -> None:
        """Закрытие переживает рестарт; активным матчам даётся настроенный grace."""
        now = time.time() if now is None else now
        for season_id in seasons.begin_close(self._db, self.progression_config, now):
            season = next(item for item in self.progression_config["seasons"]
                          if item["id"] == season_id)
            deadline = (ranked._utc_timestamp(season["end_at"])
                        + float(self.progression_config["matchmaking"]
                                ["season_close_grace_seconds"]))
            for row in seasons.active_matches(self._db, season_id):
                match_id, player0, player1, mode, started_at, rules_version = row
                if now < deadline:
                    continue
                match = self.matches.get(match_id)
                if match is not None:
                    await self._cancel_match(match, reason="season_close_timeout")
                else:
                    progression_store.cancel_match(
                        self._db, match_id, (player0, player1), mode=mode,
                        started_at=started_at, season_id=season_id,
                        rules_version=rules_version, reason="season_close_timeout",
                        finished_at=now)
            if not seasons.active_matches(self._db, season_id):
                seasons.finalize_season(
                    self._db, self.progression_config, season_id, finished_at=now)

    def _queue_eligible(self, q: dict) -> bool:
        s = self.sessions.get(q["ws"])
        return (self._is_open(q["ws"]) and s is not None
                and s.get("player_id") == q["player_id"]
                and s.get("match") is None
                and not self._player_has_active_match(q["player_id"]))

    async def _matchmaking_tick(self, now: float | None = None) -> None:
        """Один детерминированный проход: старший запрос, затем ближайший Elo."""
        now = time.time() if now is None else now
        eligible = []
        seen_players = set()
        for q in sorted(self.queue, key=lambda item: item["since"]):
            if not self._queue_eligible(q) or q["player_id"] in seen_players:
                continue
            seen_players.add(q["player_id"])
            q["window"] = ranked.matchmaking_window(
                self.progression_config, q["since"], now)
            eligible.append(q)
        remaining = list(eligible)
        unmatched = []
        retry = []
        while remaining:
            a = remaining.pop(0)  # приоритет самого долгого ожидания
            opponents = []
            candidates = []
            for b in remaining:
                distance = abs(a["rating"] - b["rating"])
                if (a["player_id"] == b["player_id"]
                        or distance > a["window"] or distance > b["window"]):
                    continue
                candidates.append(b)
                if self._pair_mode(a, b, now) is not None:
                    opponents.append((distance, b["since"], b["player_id"], b))
            # Предупреждаем о запрещённой паре даже при наличии альтернативы.
            await self._notify_repeat_limits(a, candidates, now)
            if not opponents:
                unmatched.append(a)
                continue
            b = min(opponents, key=lambda item: item[:3])[3]
            remaining.remove(b)
            try:
                await self._create_match(a, b)
            except Exception:
                # Одна сломанная пара не останавливает остальную очередь.
                logger.exception("matchmaking_pair_failed")
                for q in (a, b):
                    if self._queue_eligible(q):
                        retry.append(q)
        # Время since никогда не перезаписывается, включая неудачную пару.
        self.queue = sorted(unmatched + remaining + retry,
                            key=lambda item: item["since"])

    async def _create_match(self, qa: dict, qb: dict) -> None:
        if qa["player_id"] == qb["player_id"]:
            raise protocol.ProtocolError("same_player", "нельзя создать матч с собой")
        if not self._queue_eligible(qa) or not self._queue_eligible(qb):
            raise protocol.ProtocolError(
                "queue_race", "игрок отключился или уже участвует в матче")
        player_ids = (qa["player_id"], qb["player_id"])
        started_at = time.time()
        mode = self._pair_mode(qa, qb, started_at)
        if mode is None:
            raise protocol.ProtocolError(
                "repeat_pair_limit", "нужен другой соперник или явная тренировка")
        match_id = match_results.reserve_match_id(self._db)
        season_id = self._season_id_at(started_at)
        progression_store.start_match(
            self._db, match_id, player_ids, mode=mode, season_id=season_id,
            started_at=started_at, rules_version=self.progression_config["rules_version"],
            ready=False)
        # Оба прислали валидные колоды — играют своими; иначе серверная
        # пара (честно: никто не получает преимущества чужой колоды).
        if qa.get("deck") and qb.get("deck"):
            deck0, deck1 = qa["deck"], qb["deck"]
        else:
            deck0, deck1 = self._build_decks(player_ids)
        match = Match(self.deck_catalog, deck0, deck1,
                      seed=self.rng.randrange(2**31), match_id=match_id,
                      audit_dir=self.audit_dir,
                      player_ids=player_ids)
        self.matches[match_id] = match
        self._persist(match)
        ready_seats = set()
        for q, seat, opp in ((qa, 0, qb), (qb, 1, qa)):
            s = self.sessions.get(q["ws"])
            if s is None:
                continue
            s["match"], s["seat"] = match, seat
            try:
                await self._send(q["ws"], {
                    "type": "match_found", "match_id": match_id, "seat": seat,
                    "mode": mode, "rated": mode == "rated_pvp",
                    "elo_affected": mode == "rated_pvp",
                    "season_id": season_id,
                    "opponent": {"player_id": opp["player_id"], "rating": opp["rating"]}})
                # Для старого протокола успешная доставка match_found — подтверждение
                # готовности; отдельное новое handshake-сообщение не требуется.
                ready_seats.add(seat)
            except Exception:
                logger.info("match_ready_delivery_failed match_id=%s seat=%d",
                            match_id, seat)
        if ready_seats != {0, 1}:
            await self._cancel_match(match, reason="ready_cancelled")
            raise protocol.ProtocolError(
                "queue_race", "готовность игроков не подтверждена, матч отменён")
        progression_store.mark_match_started(self._db, match_id)
        await self._broadcast_state(match)

    def _record_match_result(self, match: Match, *, reason: str = outcomes.NORMAL_REASON,
                             technical_winner: int | None = None,
                             finished_at: float | None = None) -> dict:
        if technical_winner is None:
            res = match.result()
            winner = match.winner
        else:
            winner = technical_winner
            res = {"winner": winner, "score0": 1.0 if winner == 0 else 0.0}
        final_state = {
            "result": res, "state": match.engine.state.to_dict(),
            "state_hash": match.state_hash(), "hash_version": match.hash_version,
            "accepted_action_seats": sorted(outcomes.accepted_action_seats(match.event_log)),
        }
        eligible = outcomes.reward_eligibility(
            match.player_ids, reason, winner, match.event_log)
        facts = {
            player_id: progress_facts.participant_fact(
                match.progress_facts, seat, match.engine.state,
                won=winner == seat, normal_finish=reason == outcomes.NORMAL_REASON)
            for seat, player_id in enumerate(match.player_ids) if player_id != "bot"
        }
        return progression_store.finalize_match(
            self._db, match.match_id, match.player_ids, winner, res["score0"],
            finished_at=finished_at, reason=reason,
            rules_version=self.progression_config["rules_version"],
            final_state=final_state, facts=facts,
            progression_enabled=self.progression_enabled,
            config=self.progression_config, reward_eligible=eligible)

    async def _finish_match(self, match: Match, *, reason: str = outcomes.NORMAL_REASON,
                            technical_winner: int | None = None,
                            finished_at: float | None = None) -> None:
        response = self._record_match_result(
            match, reason=reason, technical_winner=technical_winner,
            finished_at=finished_at)
        winner = match.winner if technical_winner is None else technical_winner
        # Только после durable-фиксации результата можно удалить snapshot.
        self._drop_persisted(match)
        new_ratings = response["new_ratings"]
        stats = response["stats"]
        for ws, s in self._match_players(match):
            try:
                await self._send(ws, {
                    "type": "game_over", "winner_seat": winner,
                    "reason": reason, "new_ratings": new_ratings, "stats": stats,
                    "progression": response["personal"].get(s["player_id"])})
            except Exception as exc:
                # Commit уже выполнен: доставку можно повторить из outbox/истории,
                # а сбой одного сокета не должен прерывать очистку остальных сессий.
                logger.info("game_over_delivery_failed match_id=%s error=%s",
                            match.match_id, type(exc).__name__)
            s["match"], s["seat"] = None, None
        # Результат уже в БД; завершённый матч не должен оставаться в памяти.
        if self.matches.get(match.match_id) is match:
            self.matches.pop(match.match_id, None)
        self._bot_running.discard(match.match_id)
        self.disconnected_at[match.match_id] = {}
        self._save_presence(match.match_id)

    async def _cancel_match(self, match: Match, *, reason: str,
                            finished_at: float | None = None) -> None:
        response = progression_store.cancel_match(
            self._db, match.match_id, match.player_ids, reason=reason,
            finished_at=finished_at,
            final_state={"state": match.engine.state.to_dict(),
                         "state_hash": match.state_hash(),
                         "hash_version": match.hash_version})
        self._drop_persisted(match)
        for ws, s in self._match_players(match):
            try:
                await self._send(ws, {
                    "type": "game_over", "winner_seat": None, "reason": reason,
                    "cancelled": True, "new_ratings": response["new_ratings"],
                    "stats": response["stats"],
                    "progression": response["personal"].get(s["player_id"])})
            except Exception as exc:
                logger.info("cancel_delivery_failed match_id=%s error=%s",
                            match.match_id, type(exc).__name__)
            s["match"], s["seat"] = None, None
        if self.matches.get(match.match_id) is match:
            self.matches.pop(match.match_id, None)
        self._bot_running.discard(match.match_id)
        self.disconnected_at[match.match_id] = {}
        self._save_presence(match.match_id)

    def close(self) -> None:
        """Сохранить момент штатной остановки: простой не съедает grace-период."""
        if self._closed:
            return
        self._closed = True
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO server_state(key, value) VALUES"
                " ('presence_clean_shutdown_at', ?)", (str(time.time()),))
        self._db.close()

    # ---------------------------------------------------------------- отключения
    def _save_presence(self, match_id: str) -> None:
        if self._closed:
            return
        key = f"match_presence:{match_id}"
        values = self.disconnected_at.get(match_id, {})
        with self._db:
            if values:
                self._db.execute(
                    "INSERT OR REPLACE INTO server_state(key, value) VALUES (?, ?)",
                    (key, json.dumps(values, sort_keys=True)))
            else:
                self._db.execute("DELETE FROM server_state WHERE key = ?", (key,))
                self.disconnected_at.pop(match_id, None)

    def _restore_presence(self) -> None:
        now = time.time()
        row = self._db.execute(
            "SELECT value FROM server_state WHERE key = 'presence_clean_shutdown_at'"
        ).fetchone()
        downtime = max(0.0, now - float(row[0])) if row is not None else 0.0
        for match_id in self.matches:
            saved = self._db.execute(
                "SELECT value FROM server_state WHERE key = ?",
                (f"match_presence:{match_id}",)).fetchone()
            if saved is None:
                continue
            try:
                values = json.loads(saved[0])
                self.disconnected_at[match_id] = {
                    int(seat): float(timestamp) + downtime
                    for seat, timestamp in values.items() if int(seat) in (0, 1)}
            except (TypeError, ValueError, json.JSONDecodeError):
                logger.error("presence_restore_failed match_id=%s", match_id)
        with self._db:
            self._db.execute(
                "DELETE FROM server_state WHERE key = 'presence_clean_shutdown_at'")

    def _disconnect(self, ws) -> None:
        self.queue = [q for q in self.queue if q["ws"] is not ws]
        session = self.sessions.pop(ws, None)
        # Match остаётся в self.matches и snapshot; новая сессия найдёт его по rejoin.
        if not session:
            return
        match = session.get("match")
        seat = session.get("seat")
        if (match is None or match.over or seat not in (0, 1)
                or "bot" in match.player_ids):
            return
        still_present = any(
            other.get("match") is match and other.get("seat") == seat
            and self._is_open(other_ws)
            for other_ws, other in self.sessions.items())
        if not still_present:
            self.disconnected_at.setdefault(match.match_id, {})[seat] = time.time()
            self._save_presence(match.match_id)

    async def _presence_tick(self, now: float | None = None) -> None:
        """Техническое поражение одному исчезнувшему, отмена при отсутствии обоих."""
        now = time.time() if now is None else now
        grace = float(self.progression_config["matchmaking"]["disconnect_grace_seconds"])
        for match in list(self.matches.values()):
            if match.over or "bot" in match.player_ids:
                continue
            presence = self.disconnected_at.get(match.match_id, {})
            if not presence:
                continue
            for seat in (0, 1):
                present = any(
                    s.get("match") is match and s.get("seat") == seat
                    and self._is_open(ws) for ws, s in self.sessions.items())
                if present and seat in presence:
                    presence.pop(seat, None)
                    self._save_presence(match.match_id)
            if not presence:
                continue
            row = self._db.execute(
                "SELECT status FROM progression_matches WHERE match_id = ?",
                (match.match_id,)).fetchone()
            started = row is None or row[0] == "active"
            expired = [seat for seat, since in presence.items() if now - since >= grace]
            if len(presence) == 2:
                if len(expired) == 2:
                    await self._cancel_match(
                        match, reason="both_disconnected", finished_at=now)
                continue
            if not expired:
                continue
            if not started:
                await self._cancel_match(match, reason="ready_timeout", finished_at=now)
            else:
                await self._finish_match(
                    match, reason=outcomes.DISCONNECT_REASON,
                    technical_winner=1 - expired[0], finished_at=now)


def main() -> None:
    ap = argparse.ArgumentParser(description="Авторитетный сервер Decard (W4)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--catalog", default=str(ROOT / "data" / "card_catalog.json"))
    ap.add_argument("--db", default=str(ROOT / "db" / "agentcards.db"))
    ap.add_argument("--audit-dir", default=str(ROOT / "data" / "audit"))
    ap.add_argument("--matches-dir", default=str(ROOT / "data" / "matches"),
                    help="снапшоты незавершённых матчей (пауза/рестарт, W6)")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--env-decks", action="store_true",
                    help="колоды из коллекции окружения (W3.5, scanner)")
    ap.add_argument("--log-dir", default=str(ROOT / "logs"))
    ap.add_argument("--log-level", default="INFO",
                    choices=("DEBUG", "INFO", "WARNING", "ERROR"))
    args = ap.parse_args()

    global logger
    logger = configure_logging(
        "decard.server", args.log_dir, "server.log",
        level=getattr(logging, args.log_level))
    logger.info("server_starting host=%s port=%s", args.host, args.port)
    catalog = Catalog.load(args.catalog)
    deck_builder = None
    if args.env_decks:
        from scanner.deck_builder import make_env_deck_builder
        from scanner.sync import CollectionStore
        store = CollectionStore(args.db)
        deck_builder = make_env_deck_builder(store, catalog)
        catalog = deck_builder.catalog  # + нейтральные карты 9000+
        n = len(store.load())
        logger.info("env_decks collection=%d", n)

    server = Server(catalog, db_path=args.db,
                    audit_dir=args.audit_dir, matches_dir=args.matches_dir,
                    deck_builder=deck_builder, seed=args.seed)

    async def run():
        async with websockets.serve(server.handle, args.host, args.port):
            logger.info("server_listening host=%s port=%s", args.host, args.port)
            await server.matchmaking_loop()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        logger.info("server_stopped_by_user")
    except Exception:
        logger.exception("server_fatal_error")
        raise
    finally:
        server.close()
        logger.info("server_stopped")


if __name__ == "__main__":
    main()
