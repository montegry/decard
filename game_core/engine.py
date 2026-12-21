"""Headless-движок правил Decard, ядро v1 (AGENTS.md §2).

Чистый Python, без зависимостей. Движок авторитетен: каждое действие
валидируется, недоверенным клиентам нельзя присылать сырой GameState
как команды (AGENTS.md §8). Правила приняты в ADR-0002.
"""
from __future__ import annotations

import random

from .cards import Card, Catalog, Spell
from .state import GameState, Minion, PlayerState

HERO_HP = 25
MANA_CAP = 10
TURN_LIMIT = 60
BOARD_LIMIT = 7
HAND_LIMIT = 10
START_HAND = 3

TARGET_HERO = "hero"  # цель-атаки/заклинания: вражеский герой

PHASES = ("draw", "play", "attack", "game_over")

# Компенсация второму игроку (борьба с преимуществом первого хода, WR1):
#   "none"      — без компенсации;
#   "card"      — второй игрок берёт +1 карту в стартовую руку (MTG-стиль);
#   "coin"      — второй игрок получает «Монетку» (Hearthstone-стиль);
#   "coin_card" — и монетка, и +1 карта (Hearthstone полностью);
#   "hs_plus"   — coin_card + первый игрок пропускает добор 1-го хода (MTG).
COMPENSATIONS = ("none", "card", "coin", "coin_card", "hs_plus")

COIN_CARD_ID = 0
_COIN = Card(
    id=COIN_CARD_ID, name="The Coin", type="token", cost=0,
    keywords=(), spell=Spell(kind="gain_mana", params={"n": 1}),
)


class RuleError(Exception):
    """Нарушение правил: действие отклонено движком."""


class Engine:
    """Авторитетный движок одной партии. Детерминирован по seed."""

    def __init__(
        self,
        catalog: Catalog,
        deck_p0: list[int],
        deck_p1: list[int],
        seed: int,
        match_id: str = "match",
        start_hand: int = START_HAND,
        mana_mode: str = "player",
        play_limit: int | None = None,
        retaliation: bool = True,
        board_limit: int | None = BOARD_LIMIT,
        hand_limit: int | None = HAND_LIMIT,
        compensation: str = "none",
    ):
        if mana_mode not in ("player", "global"):
            raise ValueError(f"неизвестный mana_mode: {mana_mode}")
        if compensation not in COMPENSATIONS:
            raise ValueError(f"неизвестная компенсация: {compensation}")
        self.catalog = catalog
        self.compensation = compensation
        self.start_hand = start_hand
        self.mana_mode = mana_mode
        self.play_limit = play_limit  # лимит розыгрышей карт за ход (None — без лимита)
        self.retaliation = retaliation  # ответный урон существа при атаке (ADR-0002)
        self.board_limit = board_limit  # None — без лимита (режим совместимости)
        self.hand_limit = hand_limit  # None — без лимита (режим совместимости)
        self._plays_this_turn = 0
        for deck in (deck_p0, deck_p1):
            for cid in deck:
                catalog[cid]  # неизвестная карта — ошибка на старте
        self.state = GameState(
            match_id=match_id,
            seed=seed,
            players=[
                PlayerState(player_id="player-0", hero_hp=HERO_HP, deck=list(deck_p0)),
                PlayerState(player_id="player-1", hero_hp=HERO_HP, deck=list(deck_p1)),
            ],
        )
        self._rng = random.Random(seed)
        self._turn_counts = [0, 0]  # сколько ходов сделал каждый игрок (для маны)
        self._next_instance_id = 1
        self.log: list[tuple] = []  # аудит-лог событий (основа W4)

    # ------------------------------------------------------------------ старт
    def start(self) -> None:
        """Тасовка колод и стартовые руки, затем первый ход игрока 0.

        Компенсация второму игроку: +1 карта в руку ("card"/"coin_card")
        и/или Монетка в руку ("coin"/"coin_card").
        """
        for pl in self.state.players:
            self._rng.shuffle(pl.deck)
        for p in (0, 1):
            draws = self.start_hand
            if p == 1 and self.compensation in ("card", "coin_card", "hs_plus"):
                draws += 1
            for _ in range(draws):
                self._draw(p)
        if self.compensation in ("coin", "coin_card", "hs_plus"):
            self.state.players[1].hand.append(COIN_CARD_ID)
            self.log.append(("coin", 1))
        self._begin_turn()

    # ------------------------------------------------------------------ карты
    def get_card(self, card_id: int) -> Card:
        """Карта по id; id 0 — Монетка (токен, не из каталога)."""
        if card_id == COIN_CARD_ID:
            return _COIN
        return self.catalog[card_id]

    # ------------------------------------------------------------------ ход
    def end_play_phase(self, p: int) -> None:
        self._require_active(p)
        if self.state.phase != "play":
            raise RuleError(f"нельзя завершить фазу play из фазы {self.state.phase}")
        self.state.phase = "attack"

    def end_turn(self, p: int) -> None:
        self._require_active(p)
        if self.state.phase not in ("play", "attack"):
            raise RuleError(f"нельзя завершить ход из фазы {self.state.phase}")
        self.state.active_player = 1 - p
        self._begin_turn()

    def _begin_turn(self) -> None:
        st = self.state
        if st.turn >= TURN_LIMIT:
            st.phase = "game_over"
            st.winner = "draw"
            self.log.append(("draw_game",))
            return
        st.turn += 1
        p = st.active_player
        self._turn_counts[p] += 1
        self._plays_this_turn = 0
        pl = st.players[p]
        # §2: min(10, номер хода); режим player — ход игрока, global — ход матча (ADR-0002)
        turn_no = self._turn_counts[p] if self.mana_mode == "player" else st.turn
        pl.max_mana = min(MANA_CAP, turn_no)
        pl.mana = pl.max_mana
        for m in pl.board:
            m.summoning_sick = False
            m.attacks_this_turn = 0
        st.phase = "draw"
        # hs_plus: первый игрок пропускает добор своего первого хода (MTG)
        if not (self.compensation == "hs_plus" and st.turn == 1 and p == 0):
            self._draw(p)  # §2: ход начинается с добора 1
        st.phase = "play"
        self.log.append(("begin_turn", st.turn, p, pl.max_mana))

    # ------------------------------------------------------------------ добор
    def _draw(self, p: int) -> int | None:
        """Добор 1 карты. Пустая колода — нет добора; полная рука — карта сгорает."""
        pl = self.state.players[p]
        if not pl.deck:
            self.log.append(("draw_empty", p))
            return None
        cid = pl.deck.pop()  # верх колоды — последний элемент
        if self.hand_limit is not None and len(pl.hand) >= self.hand_limit:
            self.log.append(("burn_card", p, cid))
            return None
        pl.hand.append(cid)
        self.log.append(("draw", p, cid))
        return cid

    @property
    def plays_left(self) -> int | None:
        """Сколько карт ещё можно разыграть в этот ход (None — без лимита)."""
        if self.play_limit is None:
            return None
        return self.play_limit - self._plays_this_turn

    @property
    def config(self) -> dict:
        """Полная конфигурация правил, необходимая для replay и restore."""
        return {
            "start_hand": self.start_hand,
            "mana_mode": self.mana_mode,
            "play_limit": self.play_limit,
            "retaliation": self.retaliation,
            "board_limit": self.board_limit,
            "hand_limit": self.hand_limit,
            "compensation": self.compensation,
        }

    # ------------------------------------------------------- сохранение RNG
    def rng_snapshot(self) -> dict:
        """Состояние MT19937 как plain data; живой Random не сериализуется."""
        def jsonable(value):
            if isinstance(value, tuple):
                return [jsonable(item) for item in value]
            return value

        return {
            "algorithm": "python-random-mt19937",
            "state": (jsonable(self._rng.getstate())
                      if self._rng is not None else None),
            "legacy_unavailable": self._rng is None,
        }

    def restore_rng_snapshot(self, payload: dict) -> None:
        """Восстановить точное состояние RNG либо честный legacy-маркер."""
        if not isinstance(payload, dict) or payload.get("algorithm") != "python-random-mt19937":
            raise ValueError("неподдерживаемый формат RNG")
        state = payload.get("state")
        if state is None:
            if not payload.get("legacy_unavailable"):
                raise ValueError("состояние RNG отсутствует")
            # В legacy-снимке исходное состояние невосстановимо. Текущие
            # правила не используют RNG после start; None не маскирует это под
            # искусственно созданный новый генератор.
            self._rng = None
            return

        def tuplify(value):
            if isinstance(value, list):
                return tuple(tuplify(item) for item in value)
            return value

        try:
            restored = random.Random()
            restored.setstate(tuplify(state))
        except (TypeError, ValueError) as exc:
            raise ValueError("повреждённое состояние RNG") from exc
        self._rng = restored

    # ------------------------------------------------------------------ розыгрыш
    def play_card(self, p: int, hand_index: int, target=None) -> None:
        self._require_active(p)
        if self.state.phase != "play":
            raise RuleError(f"розыгрыш только в фазу play, сейчас {self.state.phase}")
        pl = self.state.players[p]
        if self.play_limit is not None and self._plays_this_turn >= self.play_limit:
            raise RuleError(f"лимит розыгрышей за ход: {self.play_limit}")
        if not 0 <= hand_index < len(pl.hand):
            raise RuleError(f"некорректный индекс руки: {hand_index}")
        card = self.get_card(pl.hand[hand_index])
        if card.cost > pl.mana:
            raise RuleError(f"не хватает маны: {card.cost} > {pl.mana}")
        if card.is_creature:
            if self.board_limit is not None and len(pl.board) >= self.board_limit:
                raise RuleError(f"стол полон (лимит {self.board_limit})")
        else:
            self._validate_spell_target(p, card, target)

        pl.hand.pop(hand_index)
        pl.mana -= card.cost
        self._plays_this_turn += 1
        self.log.append(("play", p, card.id))

        if card.is_creature:
            minion = Minion(
                instance_id=self._new_instance_id(),
                card_id=card.id,
                attack=card.attack,
                health=card.health,
                keywords=list(card.keywords),
                summoning_sick="charge" not in card.keywords,  # §2: кроме charge
            )
            pl.board.append(minion)
            if "battlecry_draw" in card.keywords:
                self._draw(p)
        else:
            self._resolve_spell(p, card, target)
        self._cleanup_deaths()
        self._check_lethal()

    # ------------------------------------------------------------------ заклинания
    def _validate_spell_target(self, p: int, card, target) -> None:
        kind = card.spell.kind
        if kind in ("buff_all", "draw", "gain_mana"):
            return  # цели нет
        if kind == "buff":
            self._find_minion(p, target, "buff: цель должна быть своим существом")
        elif kind == "burn":
            if target != TARGET_HERO:
                self._find_minion(1 - p, target, "burn: цель — вражеское существо или hero")
        elif kind == "removal":
            self._find_minion(1 - p, target, "removal: цель должна быть вражеским существом")
        else:
            raise RuleError(f"неизвестный вид заклинания: {kind}")

    def _resolve_spell(self, p: int, card, target) -> None:
        kind = card.spell.kind
        prm = card.spell.params
        pl, op = self.state.players[p], self.state.players[1 - p]
        if kind == "burn":
            if target == TARGET_HERO:
                op.hero_hp -= prm["dmg"]
            else:
                self._find_minion(1 - p, target).health -= prm["dmg"]
        elif kind == "buff":
            m = self._find_minion(p, target)
            m.attack += prm["atk"]
            m.health += prm["hp"]
        elif kind == "buff_all":
            for m in pl.board:
                m.attack += prm["atk"]
                m.health += prm["hp"]
        elif kind == "draw":
            for _ in range(prm["n"]):
                self._draw(p)
        elif kind == "gain_mana":
            pl.mana = min(MANA_CAP, pl.mana + prm["n"])  # Монетка, кап 10
        elif kind == "removal":
            m = self._find_minion(1 - p, target)
            m.health = 0  # уничтожение; снимется в _cleanup_deaths
        else:
            raise RuleError(f"неизвестный вид заклинания: {kind}")

    # ------------------------------------------------------------------ бой
    def attack(self, p: int, attacker_id: int, target) -> None:
        self._require_active(p)
        if self.state.phase != "attack":
            raise RuleError(f"атака только в фазу attack, сейчас {self.state.phase}")
        pl, op = self.state.players[p], self.state.players[1 - p]
        att = self._find_minion(p, attacker_id, "атакующее существо не на столе")
        if att.attacks_this_turn >= 1:
            raise RuleError("существо уже атаковало в этот ход")
        if att.summoning_sick:
            raise RuleError("болезнь вызова: существо не атакует в ход выхода")
        if att.attack <= 0:
            raise RuleError("существо с атакой 0 не атакует")
        taunts = [m for m in op.board if "taunt" in m.keywords]
        if target == TARGET_HERO:
            if taunts:
                raise RuleError("taunt: атаковать героя нельзя, пока жив taunt")
            op.hero_hp -= att.attack
        else:
            tgt = self._find_minion(1 - p, target, "цель атаки не на столе")
            if taunts and "taunt" not in tgt.keywords:
                raise RuleError("taunt: обязаны атаковать существо с taunt")
            tgt.health -= att.attack
            if self.retaliation:
                att.health -= tgt.attack  # ответный урон
        att.attacks_this_turn += 1
        self.log.append(("attack", p, attacker_id, target))
        self._cleanup_deaths()
        self._check_lethal()

    # ------------------------------------------------------------------ сервис
    def _require_active(self, p: int) -> None:
        if self.state.phase == "game_over":
            raise RuleError("матч завершён")
        if p not in (0, 1):
            raise RuleError(f"некорректный игрок: {p}")
        if p != self.state.active_player:
            raise RuleError(f"сейчас ход игрока {self.state.active_player}, не {p}")

    def _find_minion(self, p: int, instance_id: int, err: str = "существо не найдено") -> Minion:
        for m in self.state.players[p].board:
            if m.instance_id == instance_id:
                return m
        raise RuleError(err)

    def _new_instance_id(self) -> int:
        iid = self._next_instance_id
        self._next_instance_id += 1
        return iid

    def _cleanup_deaths(self) -> None:
        for pl in self.state.players:
            dead = [m for m in pl.board if m.health <= 0]
            for m in dead:
                self.log.append(("death", m.instance_id))
            pl.board = [m for m in pl.board if m.health > 0]

    def _check_lethal(self) -> None:
        st = self.state
        for i, pl in enumerate(st.players):
            if pl.hero_hp <= 0:
                st.winner = 1 - i  # §2: победа при HP противника <= 0
                st.phase = "game_over"
                self.log.append(("win", st.winner))
                return
