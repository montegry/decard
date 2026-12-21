# -*- coding: utf-8 -*-
"""Матч: авторитетная обёртка над Engine (ADR-0005).

Единый счётчик seq, журнал событий, NDJSON-аудит, детерминированный replay,
версионированный snapshot и идемпотентность Intent по необязательному intent_id.
"""
from __future__ import annotations

import copy
import hashlib
import json
import time
from pathlib import Path

from game_core.cards import Catalog
from game_core.engine import Engine, RuleError
from game_core.state import SCHEMA_VERSION as GAME_STATE_SCHEMA_VERSION
from game_core.state import GameState

from . import progress_facts, protocol
from .protocol import ProtocolError

REPLAY_VERSION = "2.0.0"
SNAPSHOT_VERSION = "2.0.0"
HASH_VERSION = "2.0.0"
LEGACY_REPLAY_VERSION = "1.0.0"
LEGACY_HASH_VERSION = "1.0.0"
SUPPORTED_REPLAY_VERSIONS = {LEGACY_REPLAY_VERSION, REPLAY_VERSION}
SUPPORTED_HASH_VERSIONS = {LEGACY_HASH_VERSION, HASH_VERSION}
RNG_ALGORITHM = "python-random-mt19937"


def _canonical(value: dict) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


def _digest(value: dict) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _intent_request_hash(seat: int, action: dict, seq_expected: int) -> str:
    return _digest({"seat": seat, "action": action, "seq_expected": seq_expected})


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
        compensation: str = "hs_plus",
        engine_config: dict | None = None,
        replay_version: str = REPLAY_VERSION,
        hash_version: str = HASH_VERSION,
    ):
        self._check_replay_contract(replay_version, hash_version)
        self.catalog = catalog
        self.match_id = match_id
        self.player_ids = player_ids
        self.replay_version = replay_version
        self.hash_version = hash_version
        initial_decks = [list(deck0), list(deck1)]
        if engine_config is None:
            config = {"compensation": compensation}
        else:
            config = dict(engine_config)
            config.setdefault("compensation", compensation)
        self.engine = Engine(catalog, deck0, deck1, seed, match_id=match_id, **config)
        self.seq = 0
        self.event_log: list[dict] = []
        self.intent_receipts: dict[str, dict] = {}
        self.progress_facts = progress_facts.new_match_facts()
        self.over = False
        self.winner: int | None = None
        self._audit_path: Path | None = None
        if audit_dir is not None:
            d = Path(audit_dir)
            d.mkdir(parents=True, exist_ok=True)
            self._audit_path = d / f"match_{match_id}.ndjson"
        self.engine.start()
        self._audit({
            "type": "match_start",
            "replay_version": self.replay_version,
            "hash_version": self.hash_version,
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

    @staticmethod
    def _check_replay_contract(replay_version: str, hash_version: str) -> None:
        if replay_version not in SUPPORTED_REPLAY_VERSIONS:
            raise ValueError(f"неподдерживаемая версия replay: {replay_version}")
        if hash_version not in SUPPORTED_HASH_VERSIONS:
            raise ValueError(f"неподдерживаемая версия хеша: {hash_version}")
        expected_hash = (LEGACY_HASH_VERSION if replay_version == LEGACY_REPLAY_VERSION
                         else HASH_VERSION)
        if hash_version != expected_hash:
            raise ValueError("версии replay и state_hash несовместимы")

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
        """SHA256 версионированного состояния для replay."""
        value = self._snapshot_v1() if self.hash_version == LEGACY_HASH_VERSION else self.snapshot()
        return _digest(value)

    def snapshot_hash(self) -> str:
        """Integrity-хеш полного snapshot v2 без самого поля snapshot_hash."""
        return _digest(self.snapshot())

    # ---------------------------------------------------------------- виды
    @staticmethod
    def _check_seat(seat: int) -> None:
        if seat not in (0, 1):
            raise Reject(protocol.NOT_IN_MATCH, "игрок не участвует в матче")

    def view(self, seat: int) -> dict:
        self._check_seat(seat)
        return protocol.sanitize_view(self.engine.state, seat)

    def rejoin(self, seat: int, last_seq: int) -> dict:
        self._check_seat(seat)
        self._audit({"type": "rejoin", "actor": seat, "last_seq": last_seq})
        return {"type": "state", "seq": self.seq, "view": self.view(seat)}

    # ---------------------------------------------------------------- ходы
    @staticmethod
    def _receipt_key(seat: int, intent_id: str) -> str:
        return f"{seat}:{intent_id}"

    def apply_intent(self, seat: int, action: dict, seq_expected: int,
                     intent_id: str | None = None) -> dict:
        """Применить Intent не более одного раза для одного (seat, intent_id).

        Отказ по-прежнему не меняет snapshot, seq, event_log, RNG или receipts.
        Повтор принятого Intent возвращает актуальный view без нового события.
        """
        before_hash = self.state_hash()
        try:
            return self._apply_intent(seat, action, seq_expected, intent_id)
        except Reject as e:
            record = {
                "type": "rejected", "actor": seat, "action": action,
                "seq_expected": seq_expected, "code": e.code,
                "message": e.message, "before_state_hash": before_hash,
                "state_hash": self.state_hash(), "hash_version": self.hash_version,
            }
            if isinstance(intent_id, str) and len(intent_id) <= 128:
                record["intent_id"] = intent_id
            self._audit(record)
            raise

    def _apply_intent(self, seat: int, action: dict, seq_expected: int,
                      intent_id: str | None) -> dict:
        self._check_seat(seat)
        try:
            kind, kwargs = protocol.parse_action(action)
            intent_id = protocol.parse_intent_id(intent_id)
        except ProtocolError as e:
            raise Reject(e.code, e.message) from e

        request_hash = _intent_request_hash(seat, action, seq_expected)
        receipt_key = None
        if intent_id is not None:
            receipt_key = self._receipt_key(seat, intent_id)
            previous = self.intent_receipts.get(receipt_key)
            if previous is not None:
                if previous["request_hash"] != request_hash:
                    raise Reject(protocol.INTENT_CONFLICT,
                                 "intent_id уже использован для другого действия")
                self._audit({
                    "type": "duplicate", "actor": seat, "intent_id": intent_id,
                    "state_hash": self.state_hash(), "hash_version": self.hash_version,
                })
                return {"type": "state", "seq": self.seq, "view": self.view(seat),
                        "duplicate": True}

        if seq_expected != self.seq:
            raise Reject(protocol.STALE_SEQ,
                         f"устаревший seq: клиент {seq_expected}, сервер {self.seq}")
        if self.over:
            raise Reject(protocol.MATCH_OVER, "матч завершён")
        if seat != self.engine.state.active_player:
            raise Reject(protocol.NOT_YOUR_TURN,
                         f"сейчас ход игрока {self.engine.state.active_player}")

        before = len(self.engine.log)
        before_state = copy.deepcopy(self.engine.state)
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
        progress_facts.update_after_intent(
            self.catalog, self.progress_facts, seat, kind, before_state,
            self.engine.state, new_entries, self.seq)
        if receipt_key is not None:
            self.intent_receipts[receipt_key] = {
                "seat": seat,
                "intent_id": intent_id,
                "request_hash": request_hash,
                "action": copy.deepcopy(action),
                "seq_expected": seq_expected,
                "result_seq": self.seq,
            }
        record = {
            "type": "intent", "actor": seat, "action": action,
            "seq_expected": seq_expected, "accepted": True,
            "state_hash": self.state_hash(), "hash_version": self.hash_version,
        }
        if intent_id is not None:
            record["intent_id"] = intent_id
        self._audit(record)
        return {"type": "state", "seq": self.seq, "view": self.view(seat)}

    # ---------------------------------------------------------------- финал
    def _maybe_finish(self) -> None:
        st = self.engine.state
        if st.phase != "game_over":
            return
        self.over = True
        self.winner = st.winner if st.winner in (0, 1) else None
        self._emit("game_over", {"winner": self.winner})

    def result(self) -> dict:
        if not self.over:
            raise ValueError("матч ещё не завершён")
        score0 = {0: 1.0, None: 0.5}.get(self.winner, 0.0)
        return {"winner": self.winner, "score0": score0}

    # ------------------------------------------------------- снапшоты и хеши
    def snapshot(self, include_hash: bool = False) -> dict:
        """Полный snapshot v2; optional snapshot_hash предназначен для файла."""
        eng = self.engine
        value = {
            "snapshot_version": SNAPSHOT_VERSION,
            "replay_version": self.replay_version,
            "hash_version": self.hash_version,
            "match_id": self.match_id,
            "player_ids": list(self.player_ids),
            "compensation": eng.compensation,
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
            "rng": eng.rng_snapshot(),
            "engine_log": [list(t) for t in eng.log],
            "event_log": copy.deepcopy(self.event_log),
            "intent_receipts": [copy.deepcopy(self.intent_receipts[key])
                                for key in sorted(self.intent_receipts)],
        }
        if include_hash:
            value["snapshot_hash"] = _digest(value)
        return value

    def _snapshot_v1(self) -> dict:
        """Точная проекция старого state_hash для чтения replay v1."""
        eng = self.engine
        return {
            "snapshot_version": LEGACY_HASH_VERSION,
            "match_id": self.match_id,
            "player_ids": list(self.player_ids),
            "compensation": eng.compensation,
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

    # ------------------------------------------------------- миграции
    @classmethod
    def _migrate_snapshot(cls, catalog: Catalog, raw: dict) -> dict:
        if not isinstance(raw, dict):
            raise ValueError("snapshot должен быть JSON-объектом")
        snap = copy.deepcopy(raw)
        version = snap.get("snapshot_version")
        if version is None:
            snap = cls._migrate_legacy_to_v1(catalog, snap)
            version = LEGACY_HASH_VERSION
        if version == LEGACY_HASH_VERSION:
            snap = cls._migrate_v1_to_v2(snap)
        elif version != SNAPSHOT_VERSION:
            raise ValueError(f"неподдерживаемая версия снапшота: {version}")
        return snap

    @staticmethod
    def _migrate_legacy_to_v1(catalog: Catalog, snap: dict) -> dict:
        """Legacy альфы: прежние defaults, отсутствующий RNG не выдумываем."""
        snap["snapshot_version"] = LEGACY_HASH_VERSION
        snap["engine_config"] = {"compensation": snap.get("compensation", "hs_plus")}
        snap["catalog_version"] = catalog.version
        snap["catalog_sha256"] = catalog.fingerprint()
        return snap

    @staticmethod
    def _migrate_v1_to_v2(snap: dict) -> dict:
        snap["snapshot_version"] = SNAPSHOT_VERSION
        snap["replay_version"] = LEGACY_REPLAY_VERSION
        snap["hash_version"] = LEGACY_HASH_VERSION
        snap["rng"] = {
            "algorithm": RNG_ALGORITHM,
            "state": None,
            "legacy_unavailable": True,
        }
        snap["event_log"] = []
        snap["intent_receipts"] = []
        return snap

    # ------------------------------------------------------- валидация/load
    @classmethod
    def _validate_snapshot(cls, catalog: Catalog, snap: dict) -> None:
        required = {
            "snapshot_version", "replay_version", "hash_version", "match_id",
            "player_ids", "engine_config", "catalog_version", "catalog_sha256",
            "seq", "over", "winner", "state", "next_instance_id", "turn_counts",
            "plays_this_turn", "rng", "engine_log", "event_log", "intent_receipts",
        }
        missing = sorted(required - set(snap))
        if missing:
            raise ValueError(f"в snapshot отсутствуют поля: {', '.join(missing)}")
        try:
            _canonical(snap)
        except (TypeError, ValueError) as exc:
            raise ValueError("snapshot содержит несериализуемые данные") from exc
        if snap["snapshot_version"] != SNAPSHOT_VERSION:
            raise ValueError("миграция snapshot не завершена")
        cls._check_replay_contract(snap["replay_version"], snap["hash_version"])
        if snap["catalog_version"] != catalog.version:
            raise ValueError("версия каталога не совпадает со снапшотом")
        if snap["catalog_sha256"] != catalog.fingerprint():
            raise ValueError("отпечаток каталога не совпадает со снапшотом")
        if not isinstance(snap["match_id"], str) or not snap["match_id"]:
            raise ValueError("некорректный match_id")
        if (not isinstance(snap["player_ids"], list) or len(snap["player_ids"]) != 2
                or not all(isinstance(pid, str) and pid for pid in snap["player_ids"])):
            raise ValueError("player_ids должен содержать двух игроков")
        if not isinstance(snap["seq"], int) or isinstance(snap["seq"], bool) or snap["seq"] < 0:
            raise ValueError("некорректный seq")
        if not isinstance(snap["over"], bool):
            raise ValueError("over должен быть boolean")
        if snap["winner"] not in (0, 1, None):
            raise ValueError("некорректный winner матча")

        state_data = snap["state"]
        if not isinstance(state_data, dict):
            raise ValueError("state должен быть объектом")
        if state_data.get("schema_version") != GAME_STATE_SCHEMA_VERSION:
            raise ValueError("неподдерживаемая версия GameState")
        if state_data.get("match_id") != snap["match_id"]:
            raise ValueError("match_id в state и snapshot различается")
        try:
            state = GameState.from_dict(state_data)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("повреждённый GameState") from exc
        if len(state.players) != 2 or state.active_player not in (0, 1):
            raise ValueError("некорректные игроки GameState")
        if state.phase not in ("draw", "play", "attack", "game_over"):
            raise ValueError("некорректная фаза GameState")
        if not isinstance(state.turn, int) or isinstance(state.turn, bool) or not 0 <= state.turn <= 60:
            raise ValueError("некорректный номер хода")
        if state.winner not in (0, 1, "draw", None):
            raise ValueError("некорректный winner GameState")
        if snap["over"] != (state.phase == "game_over"):
            raise ValueError("over не соответствует фазе GameState")
        expected_winner = state.winner if state.winner in (0, 1) else None
        if snap["winner"] != expected_winner:
            raise ValueError("winner в state и snapshot различается")

        def require_card(card_id: int) -> None:
            try:
                catalog[card_id]
            except KeyError as exc:
                raise ValueError("неизвестная карта в GameState") from exc

        instance_ids = []
        for player in state.players:
            if not isinstance(player.player_id, str) or not player.player_id:
                raise ValueError("некорректный player_id")
            if not isinstance(player.hero_hp, int) or isinstance(player.hero_hp, bool):
                raise ValueError("некорректный HP")
            for value, name in ((player.mana, "mana"), (player.max_mana, "max_mana")):
                if (not isinstance(value, int) or isinstance(value, bool)
                        or not 0 <= value <= 10):
                    raise ValueError(f"некорректное поле {name}")
            if len(player.hand) > 10 or len(player.board) > 7:
                raise ValueError("превышен лимит руки или стола")
            if any(not isinstance(cid, int) or isinstance(cid, bool) or cid < 1
                   for cid in player.deck):
                raise ValueError("некорректная карта в колоде")
            if any(not isinstance(cid, int) or isinstance(cid, bool) or cid < 0
                   for cid in player.hand):
                raise ValueError("некорректная карта в руке")
            for cid in player.deck:
                require_card(cid)
            for cid in player.hand:
                if cid != 0:
                    require_card(cid)
            for minion in player.board:
                if minion.instance_id < 1 or minion.card_id < 1 or minion.health <= 0:
                    raise ValueError("некорректный экземпляр существа")
                require_card(minion.card_id)
                instance_ids.append(minion.instance_id)
        if len(instance_ids) != len(set(instance_ids)):
            raise ValueError("instance_id существа продублирован")
        if (not isinstance(snap["next_instance_id"], int)
                or isinstance(snap["next_instance_id"], bool)
                or snap["next_instance_id"] <= max(instance_ids, default=0)):
            raise ValueError("некорректный next_instance_id")
        counts = snap["turn_counts"]
        if (not isinstance(counts, list) or len(counts) != 2
                or any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in counts)):
            raise ValueError("некорректные turn_counts")
        if (not isinstance(snap["plays_this_turn"], int)
                or isinstance(snap["plays_this_turn"], bool)
                or snap["plays_this_turn"] < 0):
            raise ValueError("некорректный plays_this_turn")
        if not isinstance(snap["engine_log"], list) or not isinstance(snap["event_log"], list):
            raise ValueError("журналы должны быть списками")
        if any(not isinstance(effect, dict) for effect in state.effect_stack):
            raise ValueError("effect_stack должен содержать только plain-data объекты")

        previous_event_seq = 0
        for event in snap["event_log"]:
            if (not isinstance(event, dict)
                    or not isinstance(event.get("seq"), int)
                    or isinstance(event.get("seq"), bool)
                    or not isinstance(event.get("kind"), str)
                    or not isinstance(event.get("payload"), dict)):
                raise ValueError("повреждённый event_log")
            if event["seq"] <= previous_event_seq or event["seq"] > snap["seq"]:
                raise ValueError("нарушен порядок seq в event_log")
            previous_event_seq = event["seq"]
        if snap["event_log"] and previous_event_seq != snap["seq"]:
            raise ValueError("event_log не соответствует seq матча")

        if not isinstance(snap["intent_receipts"], list):
            raise ValueError("intent_receipts должен быть списком")
        receipt_keys = set()
        for receipt in snap["intent_receipts"]:
            if not isinstance(receipt, dict):
                raise ValueError("повреждённый intent receipt")
            seat = receipt.get("seat")
            intent_id = receipt.get("intent_id")
            try:
                protocol.parse_intent_id(intent_id)
            except ProtocolError as exc:
                raise ValueError("некорректный intent_id в receipt") from exc
            if seat not in (0, 1) or not isinstance(receipt.get("action"), dict):
                raise ValueError("некорректный intent receipt")
            key = cls._receipt_key(seat, intent_id)
            if key in receipt_keys:
                raise ValueError("intent receipt продублирован")
            receipt_keys.add(key)
            expected = _intent_request_hash(seat, receipt["action"], receipt.get("seq_expected"))
            if receipt.get("request_hash") != expected:
                raise ValueError("request_hash в receipt не совпадает")
            result_seq = receipt.get("result_seq")
            if (not isinstance(result_seq, int) or isinstance(result_seq, bool)
                    or not 0 <= result_seq <= snap["seq"]):
                raise ValueError("некорректный result_seq в receipt")

    @classmethod
    def restore(cls, catalog: Catalog, snap: dict,
                audit_dir: str | Path | None = None) -> "Match":
        """Мигрировать, валидировать и восстановить авторитетный матч."""
        if not isinstance(snap, dict):
            raise ValueError("snapshot должен быть JSON-объектом")
        raw = copy.deepcopy(snap)
        expected_snapshot_hash = raw.pop("snapshot_hash", None)
        snap = cls._migrate_snapshot(catalog, raw)
        cls._validate_snapshot(catalog, snap)

        m = cls.__new__(cls)
        m.catalog = catalog
        m.match_id = snap["match_id"]
        m.player_ids = tuple(snap["player_ids"])
        m.replay_version = snap["replay_version"]
        m.hash_version = snap["hash_version"]
        eng = Engine(catalog, [], [], seed=snap["state"]["seed"],
                     match_id=m.match_id, **dict(snap["engine_config"]))
        eng.state = GameState.from_dict(snap["state"])
        eng._next_instance_id = snap["next_instance_id"]
        eng._turn_counts = list(snap["turn_counts"])
        eng._plays_this_turn = snap["plays_this_turn"]
        eng.restore_rng_snapshot(snap["rng"])
        eng.log = [tuple(t) for t in snap["engine_log"]]
        m.engine = eng
        m.seq = snap["seq"]
        m.event_log = copy.deepcopy(snap["event_log"])
        m.intent_receipts = {
            cls._receipt_key(receipt["seat"], receipt["intent_id"]): copy.deepcopy(receipt)
            for receipt in snap["intent_receipts"]
        }
        m.over = snap["over"]
        m.winner = snap["winner"]
        # Старый snapshot без sidecar не подтверждает боевые достижения.
        m.progress_facts = progress_facts.legacy_match_facts()
        m._audit_path = None
        if expected_snapshot_hash is not None and m.snapshot_hash() != expected_snapshot_hash:
            raise ValueError("integrity-хеш snapshot не совпадает")
        if audit_dir is not None:
            d = Path(audit_dir)
            d.mkdir(parents=True, exist_ok=True)
            m._audit_path = d / f"match_{m.match_id}.ndjson"
        m._audit({"type": "restored", "seq": m.seq, "hash_version": m.hash_version})
        return m
