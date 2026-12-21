# -*- coding: utf-8 -*-
"""Загрузка и строгая валидация правил прогрессии без обращения к БД."""
from __future__ import annotations

import copy
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = ROOT / "data" / "progression.json"
SLOTS = {"title", "avatar_frame", "card_back", "badge"}
DEFAULT_REWARDS = {
    "title": "title_default",
    "avatar_frame": "frame_default",
    "card_back": "back_default",
    "badge": "badge_default",
}


class ConfigError(ValueError):
    """Настройки прогрессии небезопасны для запуска сервера."""


def _object_no_duplicates(pairs: list[tuple[str, Any]]) -> dict:
    value = {}
    for key, item in pairs:
        if key in value:
            raise ConfigError(f"повторный ключ JSON: {key}")
        value[key] = item
    return value


def _time(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ConfigError(f"{field}: требуется UTC в формате YYYY-MM-DDTHH:MM:SSZ")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise ConfigError(f"{field}: некорректная дата") from exc
    return parsed.astimezone(timezone.utc)


def _ids(items: Any, kind: str) -> set[str]:
    if not isinstance(items, list):
        raise ConfigError(f"{kind} должен быть списком")
    result: set[str] = set()
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
            raise ConfigError(f"{kind}: каждый элемент должен иметь непустой id")
        if item["id"] in result:
            raise ConfigError(f"повторный ID {kind}: {item['id']}")
        result.add(item["id"])
    return result


def _nonnegative(value: Any, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ConfigError(f"{field}: требуется неотрицательное число")


def _validate_payouts(config: dict) -> None:
    payouts = config.get("payouts")
    if not isinstance(payouts, dict) or not payouts:
        raise ConfigError("payouts должен быть непустым объектом")
    for mode, outcomes in payouts.items():
        if not isinstance(outcomes, dict) or set(outcomes) != {"win", "draw", "loss"}:
            raise ConfigError(f"payouts.{mode}: нужны win/draw/loss")
        for outcome, payout in outcomes.items():
            if not isinstance(payout, dict):
                raise ConfigError(f"payouts.{mode}.{outcome} должен быть объектом")
            for field in ("xp", "season_points"):
                _nonnegative(payout.get(field), f"payouts.{mode}.{outcome}.{field}")


def _validate_references(config: dict) -> None:
    rewards = config.get("rewards")
    if not isinstance(rewards, dict) or not rewards:
        raise ConfigError("rewards должен быть непустым объектом")
    for reward_id, reward in rewards.items():
        if not reward_id or not isinstance(reward, dict):
            raise ConfigError("каждая награда должна иметь ID и объект настроек")
        if reward.get("slot") not in SLOTS:
            raise ConfigError(f"награда {reward_id}: неизвестный slot")
        if not isinstance(reward.get("name"), str) or not reward["name"].strip():
            raise ConfigError(f"награда {reward_id}: пустое название")
    for slot, reward_id in DEFAULT_REWARDS.items():
        if reward_id not in rewards or rewards[reward_id]["slot"] != slot:
            raise ConfigError(f"отсутствует стандартная награда слота {slot}")

    def ref(reward_id: Any, source: str) -> None:
        if reward_id not in rewards:
            raise ConfigError(f"{source}: ссылка на несуществующую награду {reward_id!r}")

    for league in config.get("leagues", []):
        ref(league.get("reward_id"), f"лига {league.get('id')}")
    for entry in config.get("levels", {}).get("rewards", []):
        ref(entry.get("reward_id"), f"награда уровня {entry.get('level')}")
    for season in config.get("seasons", []):
        for entry in season.get("rewards", []):
            ref(entry.get("reward_id"), f"сезон {season['id']}")
        for entry in season.get("medals", []):
            ref(entry.get("reward_id"), f"медаль сезона {season['id']}")
    for achievement in config.get("achievements", []):
        ref(achievement.get("reward_id"), f"достижение {achievement['id']}")
        if achievement.get("bonus_reward_id") is not None:
            ref(achievement["bonus_reward_id"], f"достижение {achievement['id']}")


def validate_config(raw: Any) -> dict:
    """Вернуть независимую копию настроек либо выбросить ConfigError."""
    if not isinstance(raw, dict):
        raise ConfigError("корень настроек должен быть объектом")
    config = copy.deepcopy(raw)
    if config.get("schema_version") != 1:
        raise ConfigError("поддерживается schema_version=1")
    if not isinstance(config.get("rules_version"), str) or not config["rules_version"]:
        raise ConfigError("rules_version обязателен")
    if not isinstance(config.get("feature_flag"), str) or not config["feature_flag"]:
        raise ConfigError("feature_flag обязателен")
    if not isinstance(config.get("default_enabled"), bool):
        raise ConfigError("default_enabled должен быть boolean")

    rating = config.get("rating", {})
    for field in ("start", "k", "calibration_games"):
        _nonnegative(rating.get(field), f"rating.{field}")
    if rating.get("k", 0) <= 0 or rating.get("calibration_games", 0) < 1:
        raise ConfigError("K и число игр калибровки должны быть положительными")

    leagues = config.get("leagues")
    _ids(leagues, "лиг")
    thresholds = []
    for league in leagues:
        _nonnegative(league.get("min_rating"), f"лига {league['id']}.min_rating")
        thresholds.append(league["min_rating"])
    if thresholds != sorted(thresholds) or len(set(thresholds)) != len(thresholds):
        raise ConfigError("пороги лиг должны строго возрастать")

    levels = config.get("levels", {})
    for field in ("max_level", "base_xp", "step_xp", "cap_xp"):
        _nonnegative(levels.get(field), f"levels.{field}")
    if levels.get("max_level", 0) < 1 or levels.get("base_xp", 0) < 1:
        raise ConfigError("max_level и base_xp должны быть положительными")
    if not isinstance(levels.get("rewards"), list):
        raise ConfigError("levels.rewards должен быть списком")
    seen_levels = set()
    for entry in levels["rewards"]:
        level = entry.get("level")
        if (isinstance(level, bool) or not isinstance(level, int)
                or not 1 < level <= levels["max_level"] or level in seen_levels):
            raise ConfigError(f"некорректный или повторный уровень награды: {level}")
        seen_levels.add(level)

    _validate_payouts(config)
    _nonnegative(config.get("bot_daily_reward_limit"), "bot_daily_reward_limit")
    _ids(config.get("quests"), "заданий")
    for quest in config["quests"]:
        if quest.get("period") not in {"day", "week"}:
            raise ConfigError(f"задание {quest['id']}: неизвестный period")
        _nonnegative(quest.get("target"), f"задание {quest['id']}.target")
        _nonnegative(quest.get("season_points"), f"задание {quest['id']}.season_points")

    _ids(config.get("achievements"), "достижений")
    for achievement in config["achievements"]:
        if achievement.get("group") not in {"arena", "practice", "rank"}:
            raise ConfigError(f"достижение {achievement['id']}: неизвестная группа")
        _nonnegative(achievement.get("target"), f"достижение {achievement['id']}.target")
        if not achievement.get("condition") or not achievement.get("description"):
            raise ConfigError(f"достижение {achievement['id']}: нет условия или описания")

    seasons = config.get("seasons")
    _ids(seasons, "сезонов")
    intervals = []
    for season in seasons:
        start = _time(season.get("start_at"), f"сезон {season['id']}.start_at")
        end = _time(season.get("end_at"), f"сезон {season['id']}.end_at")
        if start.weekday() != 0 or start.time().isoformat() != "00:00:00":
            raise ConfigError(f"сезон {season['id']} должен начинаться в понедельник 00:00 UTC")
        if end <= start:
            raise ConfigError(f"сезон {season['id']}: конец не позже начала")
        intervals.append((start, end, season["id"]))
        if not isinstance(season.get("rewards"), list):
            raise ConfigError(f"сезон {season['id']}: rewards должен быть списком")
        points = []
        for entry in season["rewards"]:
            _nonnegative(entry.get("points"), f"сезон {season['id']}.points")
            points.append(entry["points"])
        if points != sorted(points) or len(set(points)) != len(points):
            raise ConfigError(f"сезон {season['id']}: пороги должны строго возрастать")
        _nonnegative(season.get("medal_min_players"), f"сезон {season['id']}.medal_min_players")
    intervals.sort()
    for previous, current in zip(intervals, intervals[1:]):
        if current[0] < previous[1]:
            raise ConfigError(f"пересекаются сезоны: {previous[2]} и {current[2]}")

    _validate_references(config)
    return config


def load_progression(path: str | Path | None = None) -> dict:
    source = Path(path) if path is not None else DEFAULT_PATH
    try:
        with source.open(encoding="utf-8") as stream:
            raw = json.load(stream, object_pairs_hook=_object_no_duplicates)
    except ConfigError:
        raise
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"не удалось прочитать настройки: {source.name}") from exc
    return validate_config(raw)


def progression_enabled(config: dict, environ: dict[str, str] | None = None) -> bool:
    """Флаг включается только явным серверным значением 1/true/yes/on."""
    env = os.environ if environ is None else environ
    value = env.get(config["feature_flag"])
    if value is None:
        return bool(config["default_enabled"])
    return value.strip().lower() in {"1", "true", "yes", "on"}
