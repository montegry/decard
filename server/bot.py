# -*- coding: utf-8 -*-
"""Серверный бот-оппонент для режима «игра против бота» (W5).

Бот — доверенная сторона сервера: читает engine-стейт напрямую, но ходит
ТОЛЬКО через Match.apply_intent, как обычный клиент (та же валидация, seq,
аудит). Политика — жадная (ADR-0002, симулятор): разыграть всё доступное,
выгодно разменяться/бить в лицо.
"""
from __future__ import annotations

from game_core.engine import TARGET_HERO

from .match import Match, Reject


def _spell_target(match: Match, seat: int, card) -> object:
    """Цель заклинания: burn — добить/в лицо, buff — своё сильнейшее,
    removal — вражеское сильнейшее, остальным цель не нужна."""
    eng = match.engine
    me, op = eng.state.players[seat], eng.state.players[1 - seat]
    kind = card.spell.kind
    if kind == "burn":
        dmg = card.spell.params["dmg"]
        for m in sorted(op.board, key=lambda m: -m.attack):
            if m.health <= dmg:
                return m.instance_id  # добивание ценнее лица
        return TARGET_HERO
    if kind == "buff":
        if not me.board:
            return None  # некого баффать — карту не разыгрываем
        return max(me.board, key=lambda m: m.attack).instance_id
    if kind == "removal":
        if not op.board:
            return None
        return max(op.board, key=lambda m: m.attack).instance_id
    return None  # buff_all, draw — без цели


def bot_take_turn(match: Match, seat: int) -> int:
    """Один полный ход бота через Intent. Возвращает число принятых Intent."""
    applied = 0
    eng = match.engine
    if match.over or eng.state.active_player != seat:
        return 0

    def try_intent(action: dict) -> bool:
        nonlocal applied
        try:
            match.apply_intent(seat, action, match.seq)
            applied += 1
            return True
        except Reject:
            return False

    # ---- фаза play: жадно разыгрываем по убыванию стоимости
    while eng.state.phase == "play" and not match.over:
        pl = eng.state.players[seat]
        playable = []
        for hi, cid in enumerate(pl.hand):
            card = match.engine.get_card(cid)  # id 0 — Монетка (ADR-0006)
            if card.cost > pl.mana:
                continue
            if card.is_creature and len(pl.board) >= 7:
                continue
            target = None
            if not card.is_creature:
                target = _spell_target(match, seat, card)
                if target is None and card.spell.kind in ("buff", "removal"):
                    continue  # нет легальной цели — пропускаем карту
            playable.append((card.cost, hi, target))
        if not playable:
            break
        playable.sort(reverse=True)  # дорогие сначала
        _, hi, target = playable[0]
        action = {"kind": "play_card", "hand_index": hi}
        if target is not None:
            action["target"] = ({"type": "hero"} if target == TARGET_HERO
                                else {"type": "minion", "instance_id": target})
        if not try_intent(action):
            break  # защита от зацикливания на непроходящей карте
    try_intent({"kind": "end_play_phase"})

    # ---- фаза attack: размен по выгоде, иначе лицо; taunt обязателен
    while eng.state.phase == "attack" and not match.over:
        me, op = eng.state.players[seat], eng.state.players[1 - seat]
        attackers = [m for m in me.board
                     if not m.summoning_sick and m.attack > 0 and m.attacks_this_turn == 0]
        if not attackers:
            break
        att = attackers[0]
        taunts = [m for m in op.board if "taunt" in m.keywords]
        target = None
        if taunts:
            target = {"type": "minion", "instance_id": taunts[0].instance_id}
        else:
            # выгодный размен: убить и выжить; иначе лицо
            for m in sorted(op.board, key=lambda m: -m.attack):
                if att.attack >= m.health and att.health > m.attack:
                    target = {"type": "minion", "instance_id": m.instance_id}
                    break
            if target is None:
                target = {"type": "hero"}
        if not try_intent({"kind": "attack", "attacker_id": att.instance_id,
                           "target": target}):
            break
    try_intent({"kind": "end_turn"})
    return applied


BOT_DIFFICULTIES = ("basic", "normal")
BOT_DIFFICULTY_LABELS = {
    "basic": "Бот · базовый",
    "normal": "Бот · обычный",
}


def _normal_policy(match: Match, seat: int):
    """Новый RNG бота на каждый Intent: состояние восстанавливается из seq.

    Это не RNG движка. Одинаковые snapshot и seq дают тот же bot_seed после
    rejoin/restart, поэтому отдельный snapshot генератора бота не требуется.
    """
    from simulator.normal_bot import NormalBot

    eng = match.engine
    bot_seed = (
        eng.state.seed * 1_000_003 + seat * 1_009 + match.seq
    ) % (2**63)
    return NormalBot(
        match.catalog, seed=bot_seed, board_limit=eng.board_limit,
        hand_limit=eng.hand_limit, retaliation=eng.retaliation,
    )


def normal_take_turn(match: Match, seat: int) -> int:
    """Полный ход обычного бота только через авторитетный apply_intent."""
    applied = 0
    if match.over or match.engine.state.active_player != seat:
        return 0
    while not match.over and match.engine.state.active_player == seat:
        if applied >= 500:
            raise RuntimeError("обычный бот не завершил ход за 500 Intent")
        policy = _normal_policy(match, seat)
        action = policy.choose_intent(match.view(seat))
        match.apply_intent(seat, action, match.seq)
        applied += 1
    return applied
