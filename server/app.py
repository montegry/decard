# -*- coding: utf-8 -*-
"""WebSocket-сервер Decard (ADR-0005): сессии, очередь, матчмейкинг Elo,
маршрутизация Intent в матчи. Запуск: python -m server.app [--port 8765].
"""
from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import logging
import random
import sqlite3
import time
from pathlib import Path

import websockets
from websockets.protocol import State

from game_core.cards import Catalog
from log_support import configure_logging

from . import accounts, bot, deckcheck, protocol, ratings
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
    ):
        self.catalog = catalog
        # Каталог для матчей/валидации клиентских колод: + generic 9000+
        # (env-колоды сканера). Если generics уже внутри — не дублируем.
        if any(cid >= 9000 for cid in catalog.ids):
            self.deck_catalog = catalog
        else:
            try:
                from scanner.deck_builder import catalog_with_generics
                self.deck_catalog = catalog_with_generics(catalog)
            except Exception:  # нет data/generic_cards.json — живём без них
                self.deck_catalog = catalog
        self.audit_dir = audit_dir
        self.matches_dir = Path(matches_dir) if matches_dir else None
        self.rng = random.Random(seed)
        self.require_auth = require_auth
        self._db = sqlite3.connect(str(db_path))
        ratings.init_ratings(self._db)
        accounts.init_accounts(self._db)
        # колоды: по умолчанию — как в калибровке симулятора
        self._deck_builder = deck_builder or self._default_decks
        self.sessions: dict[object, dict] = {}  # ws -> {player_id, seat, match}
        self.queue: list[dict] = []  # {ws, player_id, rating, since, window}
        self.matches: dict[str, Match] = {}
        self._load_matches()
        max_id = max((int(m) for m in self.matches), default=0)
        self._match_counter = itertools.count(max_id + 1)

    # ---------------------------------------------------- персистентность (W6)
    def _load_matches(self) -> None:
        """Поднять незавершённые матчи со снапшотов после рестарта."""
        if self.matches_dir is None or not self.matches_dir.exists():
            return
        for f in sorted(self.matches_dir.glob("match_*.json")):
            try:
                snap = json.loads(f.read_text(encoding="utf-8"))
                if snap.get("over"):
                    f.unlink(missing_ok=True)
                    continue
                m = Match.restore(self.deck_catalog, snap,
                                  audit_dir=self.audit_dir)
                self.matches[m.match_id] = m
            except Exception:  # битый снапшот не роняет сервер
                logger.exception("snapshot_restore_failed file=%s", f.name)

    def _persist(self, match: Match) -> None:
        if self.matches_dir is None:
            return
        self.matches_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.matches_dir / f".match_{match.match_id}.tmp"
        tmp.write_text(json.dumps(match.snapshot(), ensure_ascii=False),
                       encoding="utf-8")
        tmp.replace(self.matches_dir / f"match_{match.match_id}.json")

    def _drop_persisted(self, match: Match) -> None:
        if self.matches_dir is not None:
            (self.matches_dir / f"match_{match.match_id}.json").unlink(
                missing_ok=True)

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

    async def _broadcast_state(self, match: Match) -> None:
        for ws, s in self._match_players(match):
            try:
                await self._send(ws, {
                    "type": "state", "seq": match.seq, "view": match.view(s["seat"])})
            except websockets.ConnectionClosed:
                pass  # игрок отвалился; реконнект через rejoin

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
                    logger.warning("protocol_error code=%s remote=%s", e.code, remote)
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
                self._on_queue_join(ws, msg)
            elif mtype == "queue_leave":
                self.queue = [q for q in self.queue if q["ws"] is not ws]
            elif mtype == "play_bot":
                await self._on_play_bot(ws, msg)
            elif mtype == "intent":
                await self._on_intent(ws, msg)
            elif mtype == "rejoin":
                await self._on_rejoin(ws, msg)
            elif mtype == "ping":
                await self._send(ws, {"type": "pong"})
            else:
                await self._send(ws, {"type": "error", "code": "bad_type",
                                      "message": f"неизвестный type: {mtype!r}"})
        except accounts.AuthError as e:
            logger.warning("auth_error code=%s", e.code)
            await self._send(ws, {"type": "auth_error",
                                  "code": e.code, "message": e.message})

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
        self.sessions[ws] = {"player_id": player_id, "token": token,
                             "seat": None, "match": None}
        # незавершённые матчи игрока — клиент предложит «Продолжить» (W6)
        parked = [
            {"match_id": m.match_id, "turn": m.engine.state.turn,
             "phase": m.engine.state.phase,
             "opponent": m.player_ids[1 - m.player_ids.index(player_id)]}
            for m in self.matches.values()
            if player_id in m.player_ids and not m.over
        ]
        await self._send(ws, {"type": "welcome", "player_id": player_id,
                              "rating": player["rating"],
                              "games": player["games"], "wins": player["wins"],
                              "active_matches": parked})

    def _require_session(self, ws) -> dict:
        s = self.sessions.get(ws)
        if s is None:
            raise protocol.ProtocolError("no_session", "сначала hello")
        return s

    def _parse_deck(self, msg: dict) -> list[int] | None:
        """Опциональная колода клиента; невалидная — ProtocolError."""
        if "deck" not in msg or msg["deck"] is None:
            return None
        try:
            return deckcheck.validate_deck(msg["deck"], self.deck_catalog)
        except deckcheck.DeckError as e:
            raise protocol.ProtocolError(e.code, e.message)

    def _on_queue_join(self, ws, msg: dict) -> None:
        s = self._require_session(ws)
        if any(q["ws"] is ws for q in self.queue):
            return
        deck = self._parse_deck(msg)
        player = ratings.get_or_create_player(self._db, s["player_id"], s["player_id"])
        self.queue.append({"ws": ws, "player_id": s["player_id"],
                           "rating": player["rating"], "since": time.time(),
                           "window": MATCHMAKING_WINDOW_START,
                           "deck": deck})

    async def _on_intent(self, ws, msg: dict) -> None:
        s = self._require_session(ws)
        match = s.get("match")
        if match is None or str(msg.get("match_id")) != match.match_id:
            raise Reject(protocol.NOT_IN_MATCH, "вы не в этом матче")
        result = match.apply_intent(s["seat"], msg.get("action"),
                                    msg.get("seq_expected", -1))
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
        deck0 = self._parse_deck(msg)
        if deck0 is None:
            deck0, deck1 = self._build_decks((s["player_id"], "bot"))
        else:
            _, deck1 = self._build_decks(("bot", "bot"))
        match_id = str(next(self._match_counter))
        match = Match(self.deck_catalog, deck0, deck1,
                      seed=self.rng.randrange(2**31), match_id=match_id,
                      audit_dir=self.audit_dir,
                      player_ids=(s["player_id"], "bot"))
        self.matches[match_id] = match
        self._persist(match)
        s["match"], s["seat"] = match, 0
        await self._send(ws, {"type": "match_found", "match_id": match_id,
                              "seat": 0, "opponent": {"player_id": "bot",
                                                      "rating": None}})
        await self._broadcast_state(match)
        if self._is_bot_turn(match):
            await self._run_bot(match)

    async def _run_bot(self, match: Match) -> None:
        """Бот ходит, пока его очередь; пауза — чтобы человек видел ход."""
        while self._is_bot_turn(match):
            await asyncio.sleep(0.4)
            bot.bot_take_turn(match, match.engine.state.active_player)
            self._persist(match)
            await self._broadcast_state(match)
        if match.over:
            await self._finish_match(match)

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
        s["match"], s["seat"] = match, seat
        await self._send(ws, match.rejoin(seat, int(msg.get("last_seq", 0))))

    # ---------------------------------------------------------------- матчмейкинг
    async def matchmaking_loop(self) -> None:
        while True:
            await asyncio.sleep(MATCHMAKING_TICK_SEC)
            self.queue = [q for q in self.queue if self._is_open(q["ws"])]
            for q in self.queue:
                q["window"] = min(MATCHMAKING_WINDOW_MAX,
                                  q["window"] + MATCHMAKING_WINDOW_STEP)
            # жадное спаривание ближайших по рейтингу в пределах окна
            self.queue.sort(key=lambda q: q["rating"])
            i = 0
            while i + 1 < len(self.queue):
                a, b = self.queue[i], self.queue[i + 1]
                if abs(a["rating"] - b["rating"]) <= max(a["window"], b["window"]):
                    del self.queue[i:i + 2]
                    await self._create_match(a, b)
                else:
                    i += 1

    async def _create_match(self, qa: dict, qb: dict) -> None:
        match_id = str(next(self._match_counter))
        # Оба прислали валидные колоды — играют своими; иначе серверная
        # пара (честно: никто не получает преимущества чужой колоды).
        if qa.get("deck") and qb.get("deck"):
            deck0, deck1 = qa["deck"], qb["deck"]
        else:
            deck0, deck1 = self._build_decks((qa["player_id"], qb["player_id"]))
        match = Match(self.deck_catalog, deck0, deck1,
                      seed=self.rng.randrange(2**31), match_id=match_id,
                      audit_dir=self.audit_dir,
                      player_ids=(qa["player_id"], qb["player_id"]))
        self.matches[match_id] = match
        self._persist(match)
        for q, seat, opp in ((qa, 0, qb), (qb, 1, qa)):
            s = self.sessions.get(q["ws"])
            if s is None:
                continue
            s["match"], s["seat"] = match, seat
            await self._send(q["ws"], {
                "type": "match_found", "match_id": match_id, "seat": seat,
                "opponent": {"player_id": opp["player_id"], "rating": opp["rating"]}})
        await self._broadcast_state(match)

    async def _finish_match(self, match: Match) -> None:
        res = match.result()
        self._drop_persisted(match)  # завершённый матч не восстанавливаем
        a, b = match.player_ids
        if "bot" in (a, b):
            # рейтинг — только PvP; против бота считаем партии/победы без Elo
            human = b if a == "bot" else a
            pa = ratings.record_game(self._db, human, res["score0"] == 1.0)
            new_ratings = {human: round(pa["rating"], 1)}
        else:
            new_ratings = ratings.apply_elo(self._db, a, b, res["score0"])
        # свежая статистика каждого игрока-человека — для лобби клиента
        stats = {}
        for pid in (a, b):
            if pid == "bot":
                continue
            p = ratings.get_or_create_player(self._db, pid, pid)
            stats[pid] = {"rating": round(p["rating"], 1),
                          "games": p["games"], "wins": p["wins"]}
        for ws, s in self._match_players(match):
            try:
                await self._send(ws, {
                    "type": "game_over", "winner_seat": match.winner,
                    "reason": "lethal_or_limit", "new_ratings": new_ratings,
                    "stats": stats})
            except websockets.ConnectionClosed:
                pass
            s["match"], s["seat"] = None, None

    def close(self) -> None:
        """Освободить ресурсы (соединение с БД)."""
        self._db.close()

    # ---------------------------------------------------------------- отключения
    def _disconnect(self, ws) -> None:
        self.queue = [q for q in self.queue if q["ws"] is not ws]
        s = self.sessions.get(ws)
        if s is not None:
            s["match_detached"] = s.get("match")  # матч живёт, ждёт rejoin
            s["match"], s["seat"] = None, None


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
