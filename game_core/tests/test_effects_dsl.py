"""Тесты критерия T1.4: 10 самых сложных карт каталога записаны в DSL.

Проверяет: (1) валидность DSL-записей по effects.schema.json,
(2) семантический маппинг DSL <-> текущие spell/keywords каталога,
(3) закрытость перечислений (негативные кейсы).

Запуск: python -m unittest discover -s game_core/tests -v
"""
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "game_core" / "schemas"
EFFECTS_PATH = ROOT / "data" / "card_effects_v0.1.json"
CATALOG_PATH = ROOT / "data" / "card_catalog.json"

# Канонический маппинг spell.kind -> действие DSL (ADR-0003)
SPELL_TO_DSL = {
    "burn": {"action": "damage", "target": "chosen_enemy_character", "amount_field": "dmg"},
    "buff": {"action": "buff", "target": "chosen_friendly_minion"},
    "buff_all": {"action": "buff", "target": "all_friendly_minions"},
    "draw": {"action": "draw"},
    "removal": {"action": "destroy", "target": "chosen_enemy_minion"},
}


def load_json(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def make_validator() -> Draft202012Validator:
    resources = []
    effect_schema = None
    for path in SCHEMAS.glob("*.schema.json"):
        schema = load_json(path)
        resources.append((schema["$id"], Resource.from_contents(schema)))
        if path.name == "effects.schema.json":
            effect_schema = schema
    registry = Registry().with_resources(resources)
    return Draft202012Validator(effect_schema, registry=registry)


class TestEffectsDsl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.validator = make_validator()
        cls.effects_doc = load_json(EFFECTS_PATH)
        cls.catalog = {c["id"]: c for c in load_json(CATALOG_PATH)["cards"]}

    def test_criterion_10_cards_covered(self):
        """Критерий T1.4: в DSL записано ровно 10 самых сложных карт."""
        cards = self.effects_doc["cards"]
        self.assertEqual(len(cards), 10, "критерий T1.4 требует 10 карт в DSL")
        self.assertEqual(len({c["id"] for c in cards}), 10, "id не должны повторяться")

    def test_all_effects_valid_against_schema(self):
        bad = []
        for entry in self.effects_doc["cards"]:
            for eff in entry["effects"]:
                for err in self.validator.iter_errors(eff):
                    bad.append(f"карта id={entry['id']}: {err.message}")
        self.assertEqual(bad, [], "DSL-записи не проходят схему:\n" + "\n".join(bad))

    def test_dsl_matches_catalog_semantics(self):
        """Каждая DSL-запись семантически совпадает с полем spell/keywords карты."""
        for entry in self.effects_doc["cards"]:
            card = self.catalog[entry["id"]]
            effects = entry["effects"]
            if "spell" in card:
                kind = card["spell"]["kind"]
                expected = SPELL_TO_DSL[kind]
                self.assertEqual(len(effects), 1, f"{card['name']}: ровно 1 эффект")
                eff = effects[0]
                self.assertEqual(eff["on"], "on_play", card["name"])
                self.assertEqual(len(eff["do"]), 1, card["name"])
                action = eff["do"][0]
                self.assertEqual(action["action"], expected["action"], card["name"])
                if "target" in expected:
                    self.assertEqual(action["target"], expected["target"], card["name"])
                # параметры совпадают с числами каталога
                for k, v in card["spell"].items():
                    if k == "kind":
                        continue
                    dsl_key = "amount" if k == "dmg" else k
                    self.assertEqual(action[dsl_key], v, f"{card['name']}: {k}")
            elif "battlecry_draw" in card.get("keywords", []):
                self.assertEqual(len(effects), 1, card["name"])
                self.assertEqual(
                    effects[0],
                    {"on": "on_play", "do": [{"action": "draw", "n": 1}]},
                    card["name"],
                )
            else:
                # чистые модификаторы боя (taunt/charge) — эффектов нет
                self.assertEqual(effects, [], card["name"])

    def test_condition_is_supported(self):
        """Условие (событие -> условие -> действие) валидно."""
        eff = {
            "on": "on_death",
            "if": {"field": "opponent.board.count", "op": ">=", "value": 2},
            "do": [{"action": "damage", "target": "chosen_enemy_minion", "amount": 2}],
        }
        self.assertEqual(list(self.validator.iter_errors(eff)), [])

    def test_unknown_event_rejected(self):
        eff = {"on": "on_battlecry", "do": [{"action": "draw", "n": 1}]}
        self.assertTrue(list(self.validator.iter_errors(eff)))

    def test_unknown_action_rejected(self):
        eff = {"on": "on_play", "do": [{"action": "freeze"}]}
        self.assertTrue(list(self.validator.iter_errors(eff)))

    def test_unknown_target_rejected(self):
        eff = {"on": "on_play", "do": [{"action": "destroy", "target": "random_minion"}]}
        self.assertTrue(list(self.validator.iter_errors(eff)))

    def test_extra_fields_rejected(self):
        """Схема закрыта: произвольные поля запрещены (§8: никаких сюрпризов)."""
        eff = {"on": "on_play", "do": [{"action": "draw", "n": 1, "secret": True}]}
        self.assertTrue(list(self.validator.iter_errors(eff)))


if __name__ == "__main__":
    unittest.main()
