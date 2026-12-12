"""Юнит-тесты правил ядра game_core (AGENTS.md §2, ADR-0002).

Запуск: python -m unittest discover -s game_core/tests -v
Тесты белого ящика: состояние для сценария собирается напрямую,
колода из одинаковых карт делает тасовку безразличной.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from game_core import Catalog, Engine, Minion, RuleError, TARGET_HERO  # noqa: E402

CATALOG = Catalog.load(ROOT / "data" / "card_catalog.json")

# Карты-фикстуры из каталога v0.2.0
FETCH = 23  # mcp 2 маны, 1/2, taunt+charge
SQLITE = 26  # mcp 3 маны, 2/5, без ключевых
SLACK = 27  # mcp 3 маны, 1/4, charge
BRAVE = 22  # mcp 4 маны, 4/4, taunt
CRITIC = 46  # subagent 3 маны, 2/3, battlecry_draw
PROMPT_ENG = 61  # skill 1 мана, buff +2/+2
RAG = 62  # skill 3 маны, draw 2
FINETUNE = 63  # skill 4 маны, buff +3/+3
EVALS = 64  # skill 3 маны, removal
AGENT_ORCH = 65  # skill 4 маны, buff_all +1/+1
CONTEXT_MGMT = 66  # skill 1 мана, draw 1
SQL_OPT = 72  # skill 2 маны, burn 3


def make_engine(deck_card: int = SQLITE, seed: int = 1) -> Engine:
    """Партия, где обе колоды — 30 одинаковых карт (детерминированный добор)."""
    eng = Engine(CATALOG, [deck_card] * 30, [deck_card] * 30, seed=seed)
    eng.start()
    return eng


def add_minion(eng: Engine, p: int, card_id: int, sick: bool = False) -> Minion:
    card = CATALOG[card_id]
    m = Minion(
        instance_id=eng._new_instance_id(),
        card_id=card.id,
        attack=card.attack,
        health=card.health,
        keywords=list(card.keywords),
        summoning_sick=sick,
    )
    eng.state.players[p].board.append(m)
    return m


class TestManaAndTurns(unittest.TestCase):
    def test_first_turn_one_mana(self):
        eng = make_engine()
        self.assertEqual(eng.state.turn, 1)
        self.assertEqual(eng.state.players[0].max_mana, 1)
        self.assertEqual(eng.state.players[0].mana, 1)

    def test_mana_grows_and_caps_at_10(self):
        eng = make_engine()
        seen = []
        for _ in range(24):  # 12 полных раундов
            p = eng.state.active_player
            seen.append(eng.state.players[p].max_mana)
            eng.end_turn(p)
        # §2: min(10, номер хода игрока) — у каждого свой счётчик (ADR-0002)
        self.assertEqual(seen[:6], [1, 1, 2, 2, 3, 3])
        self.assertEqual(seen[-2:], [10, 10])

    def test_turn_starts_with_draw(self):
        eng = make_engine()
        p0 = eng.state.players[0]
        hand_after_start = len(p0.hand)  # 3 стартовые + 1 добор хода
        eng.end_turn(0)
        eng.end_turn(1)
        self.assertEqual(len(p0.hand), hand_after_start + 1)

    def test_turn_limit_60_is_draw(self):
        eng = make_engine()
        eng.state.turn = 59
        eng.end_turn(0)  # ход 60 — ещё играется
        self.assertEqual(eng.state.phase, "play")
        self.assertEqual(eng.state.turn, 60)
        eng.end_turn(1)  # сверх лимита — ничья
        self.assertEqual(eng.state.phase, "game_over")
        self.assertEqual(eng.state.winner, "draw")


class TestSummoningSicknessAndCharge(unittest.TestCase):
    def test_creature_cannot_attack_on_play_turn(self):
        eng = make_engine()
        pl = eng.state.players[0]
        pl.mana = 5
        pl.hand.append(SQLITE)
        eng.play_card(0, len(pl.hand) - 1)
        eng.end_play_phase(0)
        m = pl.board[0]
        with self.assertRaises(RuleError):
            eng.attack(0, m.instance_id, TARGET_HERO)

    def test_charge_attacks_on_play_turn(self):
        eng = make_engine()
        pl = eng.state.players[0]
        pl.mana = 5
        pl.hand.append(SLACK)
        eng.play_card(0, len(pl.hand) - 1)
        eng.end_play_phase(0)
        eng.attack(0, pl.board[0].instance_id, TARGET_HERO)
        self.assertEqual(eng.state.players[1].hero_hp, 25 - 1)

    def test_sickness_wears_off_next_turn(self):
        eng = make_engine()
        pl = eng.state.players[0]
        pl.mana = 5
        pl.hand.append(SQLITE)
        eng.play_card(0, len(pl.hand) - 1)
        m = pl.board[0]
        eng.end_turn(0)
        eng.end_turn(1)
        self.assertFalse(m.summoning_sick)
        eng.end_play_phase(0)
        eng.attack(0, m.instance_id, TARGET_HERO)
        self.assertEqual(eng.state.players[1].hero_hp, 25 - 2)


class TestTaunt(unittest.TestCase):
    def test_must_attack_taunt_not_hero(self):
        eng = make_engine()
        add_minion(eng, 1, BRAVE)  # taunt у оппонента
        att = add_minion(eng, 0, SQLITE)
        eng.end_play_phase(0)
        with self.assertRaises(RuleError):
            eng.attack(0, att.instance_id, TARGET_HERO)

    def test_must_attack_taunt_not_other_minion(self):
        eng = make_engine()
        add_minion(eng, 1, BRAVE)  # taunt
        other = add_minion(eng, 1, SQLITE)  # обычное
        att = add_minion(eng, 0, SQLITE)
        eng.end_play_phase(0)
        with self.assertRaises(RuleError):
            eng.attack(0, att.instance_id, other.instance_id)

    def test_combat_trades_damage_both_ways(self):
        eng = make_engine()
        tgt = add_minion(eng, 1, BRAVE)  # 4/4
        att = add_minion(eng, 0, SQLITE)  # 2/5
        eng.end_play_phase(0)
        eng.attack(0, att.instance_id, tgt.instance_id)
        self.assertEqual(tgt.health, 4 - 2)
        self.assertEqual(att.health, 5 - 4)

    def test_dead_minions_leave_board(self):
        eng = make_engine()
        tgt = add_minion(eng, 1, BRAVE)  # 4/4
        att = add_minion(eng, 0, FETCH)  # 1/2 — умрёт от ответки
        eng.end_play_phase(0)
        eng.attack(0, att.instance_id, tgt.instance_id)
        self.assertEqual(len(eng.state.players[0].board), 0)
        self.assertEqual(len(eng.state.players[1].board), 1)


class TestBattlecryDraw(unittest.TestCase):
    def test_battlecry_draws_card(self):
        eng = make_engine()
        pl = eng.state.players[0]
        pl.mana = 5
        before = len(pl.hand)
        pl.hand.append(CRITIC)
        eng.play_card(0, len(pl.hand) - 1)
        self.assertEqual(len(pl.hand), before + 1)  # +1 добавили, -1 розыгрыш, +1 battlecry


class TestSpells(unittest.TestCase):
    def test_burn_on_minion(self):
        eng = make_engine()
        tgt = add_minion(eng, 1, BRAVE)  # 4/4
        pl = eng.state.players[0]
        pl.mana = 5
        pl.hand.append(SQL_OPT)  # burn 3
        eng.play_card(0, len(pl.hand) - 1, target=tgt.instance_id)
        self.assertEqual(tgt.health, 1)

    def test_burn_lethal_on_hero(self):
        eng = make_engine()
        eng.state.players[1].hero_hp = 3
        pl = eng.state.players[0]
        pl.mana = 5
        pl.hand.append(SQL_OPT)  # burn 3
        eng.play_card(0, len(pl.hand) - 1, target=TARGET_HERO)
        self.assertEqual(eng.state.phase, "game_over")
        self.assertEqual(eng.state.winner, 0)

    def test_buff_single_minion(self):
        eng = make_engine()
        m = add_minion(eng, 0, SQLITE)  # 2/5
        pl = eng.state.players[0]
        pl.mana = 5
        pl.hand.append(FINETUNE)  # +3/+3
        eng.play_card(0, len(pl.hand) - 1, target=m.instance_id)
        self.assertEqual((m.attack, m.health), (5, 8))

    def test_buff_all(self):
        eng = make_engine()
        m1 = add_minion(eng, 0, SQLITE)
        m2 = add_minion(eng, 0, FETCH)
        pl = eng.state.players[0]
        pl.mana = 5
        pl.hand.append(AGENT_ORCH)  # +1/+1 всем
        eng.play_card(0, len(pl.hand) - 1)
        self.assertEqual((m1.attack, m1.health), (3, 6))
        self.assertEqual((m2.attack, m2.health), (2, 3))

    def test_draw_spell(self):
        eng = make_engine()
        pl = eng.state.players[0]
        pl.mana = 5
        before = len(pl.hand)
        pl.hand.append(RAG)  # draw 2
        eng.play_card(0, len(pl.hand) - 1)
        self.assertEqual(len(pl.hand), before + 2)  # +1 добавили, -1 розыгрыш, +2 добор

    def test_removal(self):
        eng = make_engine()
        tgt = add_minion(eng, 1, BRAVE)
        pl = eng.state.players[0]
        pl.mana = 5
        pl.hand.append(EVALS)
        eng.play_card(0, len(pl.hand) - 1, target=tgt.instance_id)
        self.assertEqual(len(eng.state.players[1].board), 0)

    def test_buff_cannot_target_enemy(self):
        eng = make_engine()
        enemy = add_minion(eng, 1, SQLITE)
        pl = eng.state.players[0]
        pl.mana = 5
        pl.hand.append(PROMPT_ENG)
        with self.assertRaises(RuleError):
            eng.play_card(0, len(pl.hand) - 1, target=enemy.instance_id)


class TestLimitsAndValidation(unittest.TestCase):
    def test_board_limit_7(self):
        eng = make_engine()
        pl = eng.state.players[0]
        for _ in range(7):
            add_minion(eng, 0, SQLITE)
        pl.mana = 10
        pl.hand.append(SQLITE)
        with self.assertRaises(RuleError):
            eng.play_card(0, len(pl.hand) - 1)

    def test_hand_limit_burns_card(self):
        eng = make_engine()
        pl = eng.state.players[0]
        while len(pl.hand) < 10:
            pl.hand.append(SQLITE)
        drawn = eng._draw(0)
        self.assertIsNone(drawn)
        self.assertEqual(len(pl.hand), 10)

    def test_not_your_turn(self):
        eng = make_engine()
        with self.assertRaises(RuleError):
            eng.play_card(1, 0)

    def test_attack_only_in_attack_phase(self):
        eng = make_engine()
        att = add_minion(eng, 0, SQLITE)
        with self.assertRaises(RuleError):  # сейчас фаза play
            eng.attack(0, att.instance_id, TARGET_HERO)

    def test_one_attack_per_turn(self):
        eng = make_engine()
        att = add_minion(eng, 0, SQLITE)
        eng.end_play_phase(0)
        eng.attack(0, att.instance_id, TARGET_HERO)
        with self.assertRaises(RuleError):
            eng.attack(0, att.instance_id, TARGET_HERO)

    def test_not_enough_mana(self):
        eng = make_engine()
        pl = eng.state.players[0]
        pl.mana = 1
        pl.hand.append(EVALS)  # 3 маны
        with self.assertRaises(RuleError):
            eng.play_card(0, len(pl.hand) - 1)

    def test_no_actions_after_game_over(self):
        eng = make_engine()
        eng.state.players[1].hero_hp = 3
        pl = eng.state.players[0]
        pl.mana = 5
        pl.hand.append(SQL_OPT)
        eng.play_card(0, len(pl.hand) - 1, target=TARGET_HERO)
        with self.assertRaises(RuleError):
            eng.end_turn(0)


class TestDeterminism(unittest.TestCase):
    def test_same_seed_same_shuffle(self):
        ids = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] * 3
        a = Engine(CATALOG, ids, ids, seed=42)
        b = Engine(CATALOG, ids, ids, seed=42)
        a.start()
        b.start()
        self.assertEqual(a.state.players[0].deck, b.state.players[0].deck)
        self.assertEqual(a.state.players[0].hand, b.state.players[0].hand)

    def test_different_seed_different_shuffle(self):
        ids = list(range(1, 31))
        a = Engine(CATALOG, ids, ids, seed=1)
        b = Engine(CATALOG, ids, ids, seed=2)
        a.start()
        b.start()
        self.assertNotEqual(a.state.players[0].deck, b.state.players[0].deck)


class TestStateSerialization(unittest.TestCase):
    def test_mid_game_state_matches_schema(self):
        try:
            from referencing import Registry, Resource
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest("jsonschema не установлен (dev-зависимость)")
        eng = make_engine()
        pl = eng.state.players[0]
        pl.mana = 5
        pl.hand.append(SQLITE)
        eng.play_card(0, len(pl.hand) - 1)
        eng.end_play_phase(0)
        import json

        schema_dir = ROOT / "game_core" / "schemas"
        resources = []
        for path in schema_dir.glob("*.schema.json"):
            s = json.loads(path.read_text(encoding="utf-8"))
            resources.append((s["$id"], Resource.from_contents(s)))
            if path.name == "game_state.schema.json":
                schema = s
        registry = Registry().with_resources(resources)
        validator = Draft202012Validator(schema, registry=registry)
        errors = list(validator.iter_errors(eng.state.to_dict()))
        self.assertEqual(errors, [], f"снапшот не проходит game_state.schema.json: {errors}")


if __name__ == "__main__":
    unittest.main()
