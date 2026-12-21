# -*- coding: utf-8 -*-
"""Сборка боевой колоды из коллекции окружения (ADR-0007 §4).

Колода 30 карт = конкретные карты коллекции (до 2 копий на card_id,
сильнейшие первыми) + добивка РЕАЛЬНЫМИ картами общего каталога по
мана-кривой (решение 2026-12-06: заполнители — не «никакие» нейтралы,
а популярные инструменты стека с артом и описанием — колода знакомит
игрока с экосистемой). Generic 9000+ остаются только для
нераспознанных инструментов пользователя.

Уравнивание шансов с соперником («добить до паритета», ADR-0004):
сила колоды = суммарная стоимость (стоимостная формула §2: сила ≈
2*cost+1 у всех карт). Более слабая колода усиливается заменой своих
карт-заполнителей на более дорогие карты каталога (свои карты
коллекции не трогаем). Чужих карт никто не получает; сильная
коллекция не наказывается.
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

from game_core.cards import Card, Catalog, Spell

ROOT = Path(__file__).resolve().parents[1]
GENERIC_PATH = ROOT / "data" / "generic_cards.json"

DECK_SIZE = 30
MAX_COPIES = 2            # классика ККИ: не более 2 копий карты
FILL_CURVE = (2, 2, 3, 3, 3, 4, 4, 5, 5, 6)  # мана-кривая добора


def deck_source_fingerprint(collection: list[dict], profile: str = "all",
                            catalog_version: str = "") -> str:
    """Стабильный отпечаток источника предпросмотра, не игрового состояния.

    Пути origins не входят: перенос конфига без изменения инструментов не должен
    менять колоду. Порядок сканирования также не влияет на результат.
    """
    tools = sorted((str(entry.get("kind", "")),
                    str(entry.get("source_id", "")),
                    type(entry.get("card_id")).__name__,
                    str(entry.get("card_id", "")))
                   for entry in collection)
    document = {"profile": profile or "all",
                "catalog_version": str(catalog_version), "tools": tools}
    encoded = json.dumps(document, ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def stable_deck_rng(fingerprint: str) -> random.Random:
    """Локальный RNG добивки предпросмотра; RNG матча сюда не передаётся."""
    return random.Random(int(fingerprint[:16], 16))


# ---------------------------------------------------------------- каталог
def load_generic_cards(path: str | Path = GENERIC_PATH) -> list[Card]:
    """Нейтральные карты 9000+ из data/generic_cards.json."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    cards = []
    for raw in doc["cards"]:
        spell = None
        if "spell" in raw:
            spell = Spell(kind=raw["spell"]["kind"],
                          params={k: v for k, v in raw["spell"].items()
                                  if k != "kind"})
        cards.append(Card(id=raw["id"], name=raw["name"], type=raw["type"],
                          cost=raw["cost"], attack=raw.get("attack"),
                          health=raw.get("health"),
                          keywords=tuple(raw.get("keywords", ())),
                          spell=spell))
    return cards


def catalog_with_generics(catalog: Catalog,
                          path: str | Path = GENERIC_PATH) -> Catalog:
    """Каталог + нейтральные карты (подмешиваются только для env-колод)."""
    cards = [catalog[cid] for cid in catalog.ids] + load_generic_cards(path)
    return Catalog(cards, f"{catalog.version}+generic")


# ---------------------------------------------------------------- колода
def collection_pool(collection: list[dict],
                    max_copies: int = MAX_COPIES) -> list[int]:
    """Коллекция → пул card_id: min(max_copies, число инструментов) копий."""
    counts: dict[int, int] = {}
    for entry in collection:
        cid = entry["card_id"]
        counts[cid] = counts.get(cid, 0) + 1
    pool: list[int] = []
    for cid, n in sorted(counts.items()):
        pool += [cid] * min(n, max_copies)
    return pool


def deck_power(deck: list[int], catalog: Catalog) -> int:
    """Сила колоды = суммарная стоимость (стоимостная кривая §2)."""
    return sum(catalog[cid].cost for cid in deck)


MAX_SPELL_SHARE = 3  # заклинаний не больше 1/3 колоды — иначе пустой стол


# ------------------------------------------------- добор из общего стека
def _creature_buckets(catalog: Catalog) -> dict[int, list[int]]:
    """Существа каталога по стоимости (без generic 9000+ и заклинаний)."""
    buckets: dict[int, list[int]] = {}
    for cid in catalog.ids:
        if cid >= 9000:
            continue
        c = catalog[cid]
        if c.spell:
            continue
        buckets.setdefault(c.cost, []).append(cid)
    for ids in buckets.values():
        ids.sort()
    return buckets


def _pick(buckets: dict[int, list[int]], want: int,
          counts: dict[int, int], rng: random.Random) -> int | None:
    """Случайное существо ~стоимости want с лимитом копий."""
    costs = sorted(buckets, key=lambda c: (abs(c - want), c))
    for cost in costs:
        if abs(cost - want) > 2:
            break
        cands = [cid for cid in buckets[cost]
                 if counts.get(cid, 0) < MAX_COPIES]
        if cands:
            cid = rng.choice(cands)
            counts[cid] = counts.get(cid, 0) + 1
            return cid
    return None


def _fillers(n: int, catalog: Catalog, counts: dict[int, int],
             rng: random.Random) -> list[int]:
    """n реальных карт каталога по мана-кривой (знакомство со стеком)."""
    buckets = _creature_buckets(catalog)
    out = []
    for i in range(n):
        cid = _pick(buckets, FILL_CURVE[i % len(FILL_CURVE)], counts, rng)
        if cid is None:  # каталог исчерпан лимитом копий (не должно случаться)
            break
        out.append(cid)
    return out


def build_deck(pool: list[int], catalog: Catalog,
               size: int = DECK_SIZE,
               rng: random.Random | None = None
               ) -> tuple[list[int], list[bool]]:
    """Сильнейшие size карт из пула + добивка картами общего стека.

    Возвращает (deck, is_filler): is_filler[i] — карта-заполнитель
    (её можно апгрейдить при уравнивании, свои карты не трогаем).
    Заклинания ограничены третью колоды (классика ККИ ~2/3 существ).
    """
    rng = rng or random.Random(0)
    known = [cid for cid in pool if cid in catalog.ids]
    creatures = sorted((c for c in known if not catalog[c].spell),
                       key=lambda cid: (-catalog[cid].cost, cid))
    spells = sorted((c for c in known if catalog[c].spell),
                    key=lambda cid: (-catalog[cid].cost, cid))
    spell_cap = size // MAX_SPELL_SHARE
    deck = spells[:spell_cap]
    deck += creatures[:size - len(deck)]
    mask = [False] * len(deck)
    counts: dict[int, int] = {}
    for cid in deck:
        counts[cid] = counts.get(cid, 0) + 1
    need = size - len(deck)
    if need:
        deck += _fillers(need, catalog, counts, rng)
        mask += [True] * (len(deck) - len(mask))
    return deck, mask


def _pick_upgrade(buckets: dict[int, list[int]], old_cost: int,
                  counts: dict[int, int], rng: random.Random) -> int | None:
    """Ближайшая СТРОГО более дорогая карта (минимальный перевес)."""
    for cost in sorted(buckets):
        if cost <= old_cost:
            continue
        cands = [cid for cid in buckets[cost]
                 if counts.get(cid, 0) < MAX_COPIES]
        if cands:
            cid = rng.choice(cands)
            counts[cid] = counts.get(cid, 0) + 1
            return cid
    return None


def equalize(deck: list[int], mask: list[bool], target_power: int,
             catalog: Catalog, rng: random.Random) -> list[int]:
    """Усилить колоду заменой заполнителей на более дорогие карты стека
    до power >= target (или пока есть что менять)."""
    deck = deck[:]
    counts: dict[int, int] = {}
    for cid in deck:
        counts[cid] = counts.get(cid, 0) + 1
    buckets = _creature_buckets(catalog)
    guard = 0
    while deck_power(deck, catalog) < target_power and guard < len(deck) * 4:
        guard += 1
        fillers = [i for i, f in enumerate(mask) if f]
        if not fillers:
            break
        i = min(fillers, key=lambda j: (catalog[deck[j]].cost, j))
        old = deck[i]
        new = _pick_upgrade(buckets, catalog[old].cost, counts, rng)
        if new is None:
            break  # некуда апгрейдить
        counts[old] -= 1
        deck[i] = new
    return deck


def build_match_decks(collection_a: list[dict], collection_b: list[dict],
                      catalog: Catalog, rng: random.Random,
                      size: int = DECK_SIZE) -> tuple[list[int], list[int]]:
    """Две уравненные колоды из двух коллекций.

    Каждый играет своими картами; слабая сторона добирается силой
    заполнителей общего стека до паритета (ADR-0004). Детерминированно
    по rng (тасовка итоговых списков; сам Engine тасует по своему seed).
    """
    deck_a, mask_a = build_deck(collection_pool(collection_a), catalog,
                                size, rng)
    deck_b, mask_b = build_deck(collection_pool(collection_b), catalog,
                                size, rng)
    pa, pb = deck_power(deck_a, catalog), deck_power(deck_b, catalog)
    if pa > pb:
        deck_b = equalize(deck_b, mask_b, pa, catalog, rng)
    elif pb > pa:
        deck_a = equalize(deck_a, mask_a, pb, catalog, rng)
    rng.shuffle(deck_a)
    rng.shuffle(deck_b)
    return deck_a, deck_b


# ---------------------------------------------------------------- сервер
def make_env_deck_builder(store, catalog: Catalog,
                          generic_path: str | Path = GENERIC_PATH,
                          size: int = DECK_SIZE):
    """deck_builder(player_ids, rng) для server.app.Server.

    MVP (локальная игра): колода строится из ЛОКАЛЬНОЙ коллекции этой
    машины; оба участника получают колоду из неё (зеркало честно),
    слабой стороны не возникает. PvP с удалёнными коллекциями — отдельная
    архитектура (клиент не доверен, AGENTS.md §8).
    Пустая коллекция → None (сервер откатывается на дефолтные колоды).
    """
    full_catalog = catalog_with_generics(catalog, generic_path)

    def build(player_ids, rng: random.Random):
        collection = store.load()
        if not collection:
            return None
        return build_match_decks(collection, collection, full_catalog,
                                 rng, size)

    build.catalog = full_catalog  # сервер должен работать на этом каталоге
    return build
