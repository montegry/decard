# -*- coding: utf-8 -*-
"""W4, критерий: хаос-тесты реконнекта 100% (ADR-0005 §7).

Клиент-бот играет ТОЛЬКО через Intent (как настоящий клиент). В случайные
моменты соединение «рвётся»: клиент теряет локальное состояние и делает
rejoin(last_seq). После каждого реконнекта view клиента обязан совпасть с
эталонным санитизированным состоянием сервера. Все матчи доигрываются.
"""
from __future__ import annotations

import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core.cards import Catalog  # noqa: E402
from server.match import Match, Reject  # noqa: E402
from simulator.run_calibration import build_decks  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")
MATCHES = 100  # хаос-прогон: 100 матчей с разрывами
RECONNECT_CHANCE = 0.35  # вероятность разрыва после каждого успешного хода


class ClientBot:
    """Клиент: знает только свой seat, последний seq и view из снапшотов."""

    def __init__(self, seat: int, rng: random.Random):
        self.seat = seat
        self.rng = rng
        self.seq = 0
        self.view: dict | None = None
        self.connected = True

    def sync(self, msg: dict) -> None:
        self.seq = msg["seq"]
        self.view = msg["view"]

    def disconnect(self) -> None:
        self.connected = False
        self.view = None  # локальное состояние потеряно

    def rejoin(self, match: Match) -> None:
        msg = match.rejoin(self.seat, self.seq)
        self.sync(msg)
        self.connected = True

    def take_turn(self, match: Match) -> bool:
        """Один игровой ход через Intent. False — ход не наш."""
        v = self.view
        if v is None or v["active_player"] != self.seat or v["phase"] == "game_over":
            return False
        me = v["players"][self.seat]
        op = v["players"][1 - self.seat]

        def try_intent(action: dict) -> bool:
            try:
                self.sync(match.apply_intent(self.seat, action, self.seq))
                return True
            except Reject:
                return False

        # фаза play: разыграть что получится (жадно по индексу руки)
        if v["phase"] == "play":
            for hi in range(len(me.get("hand", [])) - 1, -1, -1):
                try_intent({"kind": "play_card", "hand_index": hi})
            try_intent({"kind": "end_play_phase"})
            return True
        # фаза attack: бить всем, кто может
        taunts = [m for m in op["board"] if "taunt" in m["keywords"]]
        for m in list(me["board"]):
            if m["summoning_sick"] or m["attack"] <= 0 or m["attacks_this_turn"] > 0:
                continue
            if taunts:
                target = {"type": "minion", "instance_id": taunts[0]["instance_id"]}
            else:
                target = {"type": "hero"}
            if not try_intent({"kind": "attack", "attacker_id": m["instance_id"],
                               "target": target}):
                # таунты могли умереть — пробуем в лицо
                try_intent({"kind": "attack", "attacker_id": m["instance_id"],
                            "target": {"type": "hero"}})
        try_intent({"kind": "end_turn"})
        return True


class ReconnectChaosTest(unittest.TestCase):
    def test_chaos_100_matches(self):
        rng = random.Random(7)
        finished = 0
        with tempfile.TemporaryDirectory() as tmp:
            for game in range(MATCHES):
                deck0, deck1 = build_decks(rng, CATALOG.ids, mode="sample",
                                           deck_size=30, copies=2)
                m = Match(CATALOG, deck0, deck1, seed=rng.randrange(2**31),
                          match_id=f"chaos-{game}", audit_dir=tmp)
                bots = [ClientBot(0, rng), ClientBot(1, rng)]
                for b in bots:
                    b.sync(m.rejoin(b.seat, 0))
                reconnects = 0
                guard = 0
                while not m.over and guard < 500:
                    guard += 1
                    for b in bots:
                        if m.over:
                            break
                        if not b.connected:
                            b.rejoin(m)
                            reconnects += 1
                            # КРИТЕРИЙ: view после реконнекта = эталону сервера
                            self.assertEqual(b.view, m.view(b.seat))
                            self.assertEqual(b.seq, m.seq)
                        elif b.seq != m.seq:
                            # сервер рассылает state обоим после каждого Intent
                            b.sync({"seq": m.seq, "view": m.view(b.seat)})
                        if b.take_turn(m):
                            # хаос: случайный разрыв любого из игроков
                            for victim in bots:
                                if victim.connected and rng.random() < RECONNECT_CHANCE:
                                    victim.disconnect()
                self.assertTrue(m.over, f"матч {game} не завершился за {guard} итераций")
                self.assertGreater(reconnects, 0, f"матч {game}: хаос не сработал")
                # финальный реконнект обоих — состояние сходится
                for b in bots:
                    b.disconnect()
                    b.rejoin(m)
                    self.assertEqual(b.view, m.view(b.seat))
                    self.assertEqual(b.view["phase"], "game_over")
                finished += 1
        self.assertEqual(finished, MATCHES)  # 100% матчей доиграны


if __name__ == "__main__":
    unittest.main()
