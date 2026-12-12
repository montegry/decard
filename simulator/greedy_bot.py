"""Жадный бот для калибровки ядра (AGENTS.md §4: эталон собран на жадных ботах).

Политика детерминированна и зафиксирована в ADR-0002:
- Фаза play: всегда разыгрывается самая дорогая доступная карта
  (ничья по стоимости -> большая атака -> меньший id). Заклинание играется,
  только если имеет осмысленную цель.
- Фаза attack: существа атакуют по очереди, начиная с самого сильного.
  Есть taunt — бьём taunt (добиваемый с максимальной атакой, иначе самый
  тонкий); нет taunt — всегда в лицо.
"""
from __future__ import annotations

from game_core.engine import COIN_CARD_ID, HAND_LIMIT, TARGET_HERO, Engine


class GreedyBot:
    """Одинаково играет за обоих игроков; без состояния между ходами.

    style="face" — всегда в лицо (кроме taunt).
    style="trade" — выгодный размен, если есть (убить и выжить), иначе в лицо.
    style="trade_any" — любой размен не в минус, иначе в лицо.
    style="ref35" — семантика эталонного прототипа (docs/reference): существа
        по убыванию стоимости, потом заклинания; атаки в порядке стола;
        taunt — только первый по порядку; без taunt — 35% случайное
        существо, 65% лицо. Требует rng.
    """

    def __init__(self, style: str = "face", rng=None):
        if style not in ("face", "trade", "trade_any", "ref35"):
            raise ValueError(f"неизвестный стиль бота: {style}")
        if style == "ref35" and rng is None:
            raise ValueError("стиль ref35 требует rng (случайные размены 35%)")
        self.style = style
        self.rng = rng

    def take_turn(self, eng: Engine) -> None:
        p = eng.state.active_player
        if self.style == "ref35":
            self._play_phase_ref35(eng, p)
        else:
            self._play_phase(eng, p)
        if eng.state.phase == "game_over":  # летал заклинанием в фазу play
            return
        eng.end_play_phase(p)
        if self.style == "ref35":
            self._attack_phase_ref35(eng, p)
        else:
            self._attack_phase(eng, p)
        if eng.state.phase != "game_over":
            eng.end_turn(p)

    # ---------------------------------------------------- прототип-режим ref35
    def _play_phase_ref35(self, eng: Engine, p: int) -> None:
        """Семантика эталонного прототипа: сначала все существа, потом заклинания."""
        for want_creature in (True, False):
            while eng.state.phase == "play":
                if eng.plays_left is not None and eng.plays_left <= 0:
                    return
                pl = eng.state.players[p]
                choice = None  # (cost, hand_index, target)
                for idx, cid in enumerate(pl.hand):
                    card = eng.get_card(cid)
                    if card.is_creature != want_creature or card.cost > pl.mana:
                        continue
                    if want_creature:
                        if eng.board_limit is not None and len(pl.board) >= eng.board_limit:
                            continue
                        target = None
                    else:
                        target = self._spell_target_ref35(eng, p, card)
                        if target is False:
                            continue
                    if choice is None or card.cost > choice[0]:
                        choice = (card.cost, idx, target)
                if choice is None:
                    break
                eng.play_card(p, choice[1], choice[2])

    def _spell_target_ref35(self, eng: Engine, p: int, card):
        """Политика целей эталонного прототипа (max-cost вместо max-attack)."""
        kind = card.spell.kind
        prm = card.spell.params
        pl, op = eng.state.players[p], eng.state.players[1 - p]
        cat = eng.catalog
        if kind == "burn":
            killable = [m for m in op.board if m.health <= prm["dmg"]]
            if op.hero_hp <= prm["dmg"] or not killable:
                return TARGET_HERO
            return max(killable, key=lambda m: cat[m.card_id].cost).instance_id
        if kind == "removal":
            if not op.board:
                return False
            return max(op.board, key=lambda m: cat[m.card_id].cost).instance_id
        if kind == "buff":
            if not pl.board:
                return False
            return max(pl.board, key=lambda m: (m.attack, m.health)).instance_id
        if kind == "buff_all":
            return None if pl.board else False
        if kind == "draw":
            return None
        return False

    def _attack_phase_ref35(self, eng: Engine, p: int) -> None:
        """Атаки в порядке стола; taunt — первый; иначе 35% случайный размен."""
        while eng.state.phase == "attack":
            pl, op = eng.state.players[p], eng.state.players[1 - p]
            attackers = [
                m
                for m in pl.board
                if not m.summoning_sick and m.attacks_this_turn < 1 and m.attack > 0
            ]
            if not attackers:
                return
            att = attackers[0]  # порядок выхода на стол
            taunts = [m for m in op.board if "taunt" in m.keywords]
            if taunts:
                target = taunts[0].instance_id
            elif op.board and self.rng.random() < 0.35:
                target = self.rng.choice(op.board).instance_id
            else:
                target = TARGET_HERO
            eng.attack(p, att.instance_id, target)

    # ------------------------------------------------------------- фаза play
    def _play_phase(self, eng: Engine, p: int) -> None:
        while eng.state.phase == "play":
            if eng.plays_left is not None and eng.plays_left <= 0:
                return  # лимит розыгрышей за ход
            choice = self._choose_play(eng, p)
            if choice is None:
                return
            hand_index, target = choice
            eng.play_card(p, hand_index, target)

    def _choose_play(self, eng: Engine, p: int):
        pl = eng.state.players[p]
        # Монетка: эффективная мана +1; играем её, только если она открывает
        # строго более сильный розыгрыш (иначе бережём на поздние ходы).
        coin_idx = None
        for idx, cid in enumerate(pl.hand):
            if cid == COIN_CARD_ID:
                coin_idx = idx
                break
        eff_mana = pl.mana + (1 if coin_idx is not None else 0)
        best = None  # (ключ жадности, hand_index, target, нужна_монетка)
        for idx, cid in enumerate(pl.hand):
            if cid == COIN_CARD_ID:
                continue
            card = eng.get_card(cid)
            if card.cost > eff_mana:
                continue
            needs_coin = card.cost > pl.mana
            if card.is_creature:
                if len(pl.board) >= 7:  # BOARD_LIMIT
                    continue
                target = None
            else:
                target = self._spell_target(eng, p, card)
                if target is False:
                    continue  # нет осмысленной цели — не тратим карту
            key = (card.cost, card.attack or 0, -card.id)
            if best is None or key > best[0]:
                best = (key, idx, target, needs_coin)
        if best is None:
            return None
        if best[3]:  # лучший ход доступен только через Монетку
            return coin_idx, None
        return best[1], best[2]

    def _spell_target(self, eng: Engine, p: int, card):
        """Возвращает цель заклинания или False, если играть бессмысленно."""
        kind = card.spell.kind
        prm = card.spell.params
        pl, op = eng.state.players[p], eng.state.players[1 - p]
        if kind == "burn":
            killable = [m for m in op.board if m.health <= prm["dmg"]]
            if killable:
                return max(killable, key=lambda m: (m.attack, m.health)).instance_id
            return TARGET_HERO  # жадно: урон всегда полезен, идём в лицо
        if kind == "removal":
            if not op.board:
                return False
            return max(op.board, key=lambda m: (m.attack, m.health)).instance_id
        if kind == "buff":
            if not pl.board:
                return False
            return max(pl.board, key=lambda m: (m.attack, m.health)).instance_id
        if kind == "buff_all":
            return None if pl.board else False
        if kind == "draw":
            return None if len(pl.hand) < HAND_LIMIT else False
        return False

    # ------------------------------------------------------------- фаза attack
    def _attack_phase(self, eng: Engine, p: int) -> None:
        while eng.state.phase == "attack":
            pl, op = eng.state.players[p], eng.state.players[1 - p]
            attackers = [
                m
                for m in pl.board
                if not m.summoning_sick and m.attacks_this_turn < 1 and m.attack > 0
            ]
            if not attackers:
                return
            att = max(attackers, key=lambda m: (m.attack, -m.instance_id))
            taunts = [m for m in op.board if "taunt" in m.keywords]
            if taunts:
                killable = [t for t in taunts if t.health <= att.attack]
                if killable:
                    target = max(killable, key=lambda m: (m.attack, m.health)).instance_id
                else:
                    target = min(taunts, key=lambda m: m.health).instance_id
            elif self.style == "trade":
                # выгодный размен: убиваем цель и выживаем сами
                good = [
                    m
                    for m in op.board
                    if m.health <= att.attack and m.attack < att.health
                ]
                if good:
                    target = max(good, key=lambda m: (m.attack, m.health)).instance_id
                else:
                    target = TARGET_HERO
            elif self.style == "trade_any":
                # любой размен: убить и выжить, либо смертельный размен
                # с существом не слабее атакующего
                good = [
                    m
                    for m in op.board
                    if m.health <= att.attack
                    and (m.attack < att.health or m.attack >= att.attack)
                ]
                if good:
                    target = max(good, key=lambda m: (m.attack, m.health)).instance_id
                else:
                    target = TARGET_HERO
            else:
                target = TARGET_HERO
            eng.attack(p, att.instance_id, target)
