# -*- coding: utf-8 -*-
"""Матч: авторитетная обёртка над Engine (ADR-0005).

Единый счётчик seq, журнал событий, NDJSON-аудит, детерминированный replay
и версионированный снапшот для реконнекта. Engine валидирует правила;
Match валидирует протокол (seq, место, конец игры).
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from game_core.cards import Catalog
from game_core.engine import Engine, RuleError
from game_core.state import GameState

from . import protocol
from .protocol import ProtocolError

REPLAY_VERSION = "1.0.0"
SNAPSHOT_VERSION = "1.0.0"


class Reject(Exception):
    """Отказ Intent: состояние матча не изменилось."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class Match:
    """Один матч двух игроков. seat 0/1 соответствуют игрокам движка."""

    def __init__(
        self,
        catalog: Catalog,
        deck0: list[int],
        deck1: list[int],
        seed: int,
        match_id: str,
        audit_dir: str | Path | None = None,
        player_ids: tuple[str, str] = ("player-0", "player-1"),
        compensation: str = "hs_plus",  # правило ядра, ADR-0006
        engine_config: dict | None = None,
    ):
        self.catalog = catalog
        self.match_id = match_id
        self.player_ids = player_ids
        initial_decks = [list(deck0), list(deck1)]
        if engine_config is None:
            config = {"compensation": compensation}
        else:
            config = dict(engine_config)
            config.setdefault("compensation", compensation)
        self.engine = Engine(catalog, deck0, deck1, seed, match_id=match_id, **config)
        self.seq = 0
        self.event_log: list[dict] = []  # {seq, kind, payload}
        self.over = False
        self.winner: int | None = None  # None = ничья
        self._audit_path: Path | None = None
        if audit_dir is not None:
            d = Path(audit_dir)
            d.mkdir(parents=True, exist_ok=True)
            self._audit_path = d / f"match_{match_id}.ndjson"
        self.engine.start()
        self._audit({
            "type": "match_start",
            "replay_version": REPLAY_VERSION,
            "match_id": match_id,
            "seed": seed,
            "players": list(player_ids),
            "decks": initial_decks,
            "engine_config": self.engine.config,
            "catalog_version": catalog.version,
            "catalog_sha256": catalog.fingerprint(),
            "state_hash": self.state_hash(),
        })
        self._emit("start", {"turn": self.engine.state.turn})

    # ---------------------------------------------------------------- аудит
    def _audit(self, rec: dict) -> None:
        rec = {"ts": round(time.time(), 3), "seq": self.seq, **rec}
        if self._audit_path is not None:
            with self._audit_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def _emit(self, kind: str, payload: dict) -> None:
        self.seq += 1
        self.event_log.append({"seq": self.seq, "kind": kind, "payload": payload})
        self._audit({"type": "event", "kind": kind, "payload": payload})

    def state_hash(self) -> str:
        """SHA256 канонического полного состояния матча."""
        payload = json.dumps(
            self.snapshot(), ensure_ascii=False,
            sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    # ---------------------------------------------------------------- виды
    def view(self, seat: int) -> dict:
        """Санитизированное состояние для клиента seat."""
        self._check_seat(seat)
        return protocol.sanitize_view(self.engine.state, seat)

    def rejoin(self, seat: int, last_seq: int) -> dict:
        """Переподключение: полный снапшот (матч короткий, view компактен)."""
        self._check_seat(seat)
        self._audit({"type": "rejoin", "actor": seat, "last_seq": last_seq})
        return {"type": "state", "seq": self.seq, "view": self.view(seat)}

    # ---------------------------------------------------------------- ходы
    def apply_intent(self, seat: int, action: dict, seq_expected: int) -> dict:
        """Применить Intent и записать его итоговый хеш для replay.

        Любой Reject журналируется вместе с состоянием после отказа. Само
        игровое состояние, seq и event_log при этом не меняются.
        """
        before_hash = self.state_hash()
        try:
            return self._apply_intent(seat, action, seq_expected)
        except Reject as e:
            self._audit({
                "type": "rejected", "actor": seat, "action": action,
                "seq_expected": seq_expected, "code": e.code,
                "message": e.message, "before_state_hash": before_hash,
                "state_hash": self.state_hash(),
            })
            raise

    def _apply_intent(self, seat: int, action: dict, seq_expected: int) -> dict:
        """Внутренняя реализация Intent; отказ единообразно логируется выше."""
        self._check_seat(seat)
        if seq_expected != self.seq:
            raise Reject(protocol.STALE_SEQ,
                         f"устаревший seq: клиент {seq_expected}, сервер {self.seq}")
        if self.over:
            raise Reject(protocol.MATCH_OVER, "матч завершён")
        if seat != self.engine.state.active_player:
            raise Reject(protocol.NOT_YOUR_TURN,
                         f"сейчас ход игрока {self.engine.state.active_player}")
        try:
            kind, kwargs = protocol.parse_action(action)
        except ProtocolError as e:
            raise Reject(e.code, e.message) from e

        before = len(self.engine.log)
        try:
            if kind == "play_card":
                self.engine.play_card(seat, kwargs["hand_index"], kwargs["target"])
            elif kind == "attack":
                self.engine.attack(seat, kwargs["attacker_id"], kwargs["target"])
            elif kind == "end_play_phase":
                self.engine.end_play_phase(seat)
            elif kind == "end_turn":
                self.engine.end_turn(seat)
        except RuleError as e:
            raise Reject(protocol.RULE_VIOLATION, str(e)) from e

        new_entries = [list(t) for t in self.engine.log[before:]]
        self._emit("actions", {"actor": seat, "kind": kind, "engine_log": new_entries})
        self._maybe_finish()
        self._audit({
            "type": "intent", "actor": seat, "action": action,
            "seq_expected": seq_expected, "accepted": True,
            "state_hash": self.state_hash(),
        })
        return {"type": "state", "seq": self.seq, "view": self.view(seat)}

    # ---------------------------------------------------------------- финал
    def _maybe_finish(self) -> None:
        st = self.engine.state
        if st.phase != "game_over":
            return
        self.over = True
        if st.winner in (0, 1):
            self.winner = st.winner
        else:
            self.winner = None  # "draw" или лимит ходов
        self._emit("game_over", {"winner": self.winner})

    def result(self) -> dict:
        """Итог для рейтинга: score игрока 0 (1.0 / 0.5 / 0.0)."""
        if not self.over:
            raise ValueError("матч ещё не завершён")
        score0 = {0: 1.0, None: 0.5}.get(self.winner, 0.0)
        return {"winner": self.winner, "score0": score0}

    # ---------------------------------------------------------------- служебное
    def _check_seat(self, seat: int) -> None:
        if seat not in (0, 1):
            raise Reject(protocol.NOT_IN_MATCH, f"некорректное место: {seat!r}")

    # ------------------------------------------------------- снапшот (W6)
    def snapshot(self) -> dict:
        """Полное версионированное состояние для replay и рестарта сервера."""
        eng = self.engine
        return {
            "snapshot_version": SNAPSHOT_VERSION,
            "match_id": self.match_id,
            "player_ids": list(self.player_ids),
            "compensation": eng.compensation,  # совместимость с прежним форматом
            "engine_config": eng.config,
            "catalog_version": self.catalog.version,
            "catalog_sha256": self.catalog.fingerprint(),
            "seq": self.seq,
            "over": self.over,
            "winner": self.winner,
            "state": eng.state.to_dict(),
            "next_instance_id": eng._next_instance_id,
            "turn_counts": list(eng._turn_counts),
            "plays_this_turn": eng._plays_this_turn,
            "engine_log": [list(t) for t in eng.log],
        }

    @classmethod
    def restore(cls, catalog: Catalog, snap: dict,
                audit_dir: str | Path | None = None) -> "Match":
        """Матч из снапшота с проверкой версии и фактического каталога.

        Отсутствие snapshot_version означает legacy-формат альфы: конфигурация
        восстанавливается по прежним умолчаниям, новые проверки не мешают
        загрузить уже сохранённую партию.
        """
        snapshot_version = snap.get("snapshot_version")
        if snapshot_version is None:
            config = {"compensation": snap.get("compensation", "hs_plus")}
        else:
            if snapshot_version != SNAPSHOT_VERSION:
                raise ValueError(f"неподдерживаемая версия снапшота: {snapshot_version}")
            if snap.get("catalog_version") != catalog.version:
                raise ValueError("версия каталога не совпадает со снапшотом")
            if snap.get("catalog_sha256") != catalog.fingerprint():
                raise ValueError("отпечаток каталога не совпадает со снапшотом")
            config = dict(snap["engine_config"])

        m = cls.__new__(cls)
        m.catalog = catalog
        m.match_id = snap["match_id"]
        m.player_ids = tuple(snap["player_ids"])
        eng = Engine(catalog, [], [], seed=snap["state"]["seed"],
                     match_id=m.match_id, **config)
        eng.state = GameState.from_dict(snap["state"])
        eng._next_instance_id = snap["next_instance_id"]
        eng._turn_counts = list(snap["turn_counts"])
        eng._plays_this_turn = snap["plays_this_turn"]
        eng.log = [tuple(t) for t in snap.get("engine_log", [])]
        m.engine = eng
        m.seq = snap["seq"]
        m.event_log = []
        m.over = snap["over"]
        m.winner = snap["winner"]
        m._audit_path = None
        if audit_dir is not None:
            d = Path(audit_dir)
            d.mkdir(parents=True, exist_ok=True)
            m._audit_path = d / f"match_{m.match_id}.ndjson"
        m._audit({"type": "restored", "seq": m.seq})
        return m
