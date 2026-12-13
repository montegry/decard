"""Тесты критерия готовности T1.1: схемы покрывают 100% карт каталога v0.2.0.

Запуск: python -m unittest discover -s game_core/tests -v
Требует пакет jsonschema (dev-зависимость, сам движок остаётся чистым Python).
"""
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "game_core" / "schemas"
CATALOG_PATH = ROOT / "data" / "card_catalog.json"


def load_json(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def make_validator(schema_name: str) -> Draft202012Validator:
    """Собирает валидатор с резолвом $ref между схемами каталога."""
    resources = []
    for path in SCHEMAS.glob("*.schema.json"):
        schema = load_json(path)
        resources.append((schema["$id"], Resource.from_contents(schema)))
    registry = Registry().with_resources(resources)
    schema = load_json(SCHEMAS / schema_name)
    return Draft202012Validator(schema, registry=registry)


def sample_game_state() -> dict:
    """Минимальное легальное начальное состояние матча (ход 1, фаза добора)."""
    player = {
        "player_id": "bot-a",
        "hero_hp": 25,
        "max_mana": 1,
        "mana": 1,
        "deck": [21, 22, 23],
        "hand": [1, 61],
        "board": [],
    }
    opponent = dict(player, player_id="bot-b")
    return {
        "schema_version": "1.0.0",
        "match_id": "test-match-0001",
        "seed": 7,
        "turn": 1,
        "active_player": 0,
        "phase": "draw",
        "winner": None,
        "players": [player, opponent],
        "effect_stack": [],
    }


class TestCardSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.card_validator = make_validator("card.schema.json")
        cls.catalog_validator = make_validator("catalog.schema.json")
        cls.catalog = load_json(CATALOG_PATH)

    def test_catalog_wrapper_valid(self):
        errors = list(self.catalog_validator.iter_errors(self.catalog))
        self.assertEqual(errors, [], f"Каталог не проходит catalog.schema.json: {errors}")

    def test_all_catalog_cards_valid(self):
        """Критерий T1.1: схема покрывает 100% карт каталога v0.2."""
        bad = []
        for card in self.catalog["cards"]:
            for err in self.card_validator.iter_errors(card):
                bad.append(f"карта id={card.get('id')} ({card.get('name')}): {err.message}")
        self.assertEqual(bad, [], "Карты не покрыты схемой:\n" + "\n".join(bad))
        self.assertGreaterEqual(len(self.catalog["cards"]), 80, "каталог >= ядра v0.2.0 (80 карт)")

    def test_card_ids_unique(self):
        ids = [c["id"] for c in self.catalog["cards"]]
        self.assertEqual(len(ids), len(set(ids)), "id карт должны быть уникальны")

    def test_creature_and_spell_are_mutually_exclusive(self):
        """Карта не может быть одновременно существом и заклинанием."""
        hybrid = {
            "id": 9001, "name": "Hybrid", "type": "skill", "cost": 3,
            "attack": 2, "health": 2, "keywords": [],
            "spell": {"kind": "burn", "dmg": 2},
        }
        errors = list(self.card_validator.iter_errors(hybrid))
        self.assertTrue(errors, "Гибрид существо+заклинание должен отклоняться")

    def test_unknown_keyword_rejected(self):
        card = {
            "id": 9002, "name": "Bad Keyword", "type": "model", "cost": 3,
            "attack": 2, "health": 2, "keywords": ["flying"],
        }
        self.assertTrue(list(self.card_validator.iter_errors(card)))

    def test_unknown_spell_kind_rejected(self):
        """Новый вид эффекта требует расширения DSL/схемы, а не скрытого if (AGENTS.md §8)."""
        card = {
            "id": 9003, "name": "Bad Spell", "type": "skill", "cost": 3,
            "spell": {"kind": "freeze", "n": 1},
        }
        self.assertTrue(list(self.card_validator.iter_errors(card)))

    def test_spell_without_params_rejected(self):
        card = {
            "id": 9004, "name": "Empty Burn", "type": "skill", "cost": 3,
            "spell": {"kind": "burn"},
        }
        self.assertTrue(list(self.card_validator.iter_errors(card)))


class TestGameStateSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.validator = make_validator("game_state.schema.json")

    def test_sample_initial_state_valid(self):
        errors = list(self.validator.iter_errors(sample_game_state()))
        self.assertEqual(errors, [], f"Начальное состояние не проходит схему: {errors}")

    def test_state_with_minion_valid(self):
        state = sample_game_state()
        state["phase"] = "attack"
        state["players"][0]["board"] = [{
            "instance_id": 1,
            "card_id": 23,  # Fetch: 1/2, taunt+charge
            "attack": 1,
            "health": 2,
            "keywords": ["taunt", "charge"],
            "summoning_sick": False,
            "attacks_this_turn": 0,
        }]
        errors = list(self.validator.iter_errors(state))
        self.assertEqual(errors, [], f"Состояние с существом не проходит схему: {errors}")

    def test_turn_limit_60(self):
        state = sample_game_state()
        state["turn"] = 61
        self.assertTrue(list(self.validator.iter_errors(state)), "Ход 61 должен отклоняться (лимит 60)")

    def test_mana_cap_10(self):
        state = sample_game_state()
        state["players"][0]["max_mana"] = 11
        self.assertTrue(list(self.validator.iter_errors(state)), "max_mana 11 должен отклоняться (потолок 10)")

    def test_exactly_two_players(self):
        state = sample_game_state()
        state["players"] = state["players"][:1]
        self.assertTrue(list(self.validator.iter_errors(state)))

    def test_pre_start_turn_zero_valid(self):
        state = sample_game_state()
        state["turn"] = 0
        state["players"][0]["max_mana"] = 0
        state["players"][0]["mana"] = 0
        self.assertEqual(list(self.validator.iter_errors(state)), [])

    def test_coin_allowed_in_hand_but_not_deck(self):
        state = sample_game_state()
        state["players"][1]["hand"].append(0)
        self.assertEqual(list(self.validator.iter_errors(state)), [])
        state["players"][1]["deck"].append(0)
        self.assertTrue(list(self.validator.iter_errors(state)))

    def test_coin_mana_may_exceed_max_mana_but_not_global_cap(self):
        state = sample_game_state()
        state["players"][0]["max_mana"] = 1
        state["players"][0]["mana"] = 2
        self.assertEqual(list(self.validator.iter_errors(state)), [])
        state["players"][0]["mana"] = 11
        self.assertTrue(list(self.validator.iter_errors(state)))


if __name__ == "__main__":
    unittest.main()
