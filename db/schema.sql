-- Схема БД AgentCards (W3 / T3.1). SQLite для локальной работы;
-- диалект намеренно простой для переноса в PostgreSQL/Neon (AGENTS.md §8.5).
--
-- Принципы:
-- * числа карт живут в данных (§0.4): здесь — в card_versions;
-- * изменение карты = новая запись в card_versions, старое не удаляется (§0.5);
-- * data/*.json с W3 — экспорт/сид, источник истины — БД.

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cards (
    id              INTEGER PRIMARY KEY,           -- стабильный id карты (не reuse)
    name            TEXT NOT NULL,
    type            TEXT NOT NULL CHECK (type IN ('model', 'mcp', 'subagent', 'skill', 'neutral')),
    current_version INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS card_versions (
    card_id    INTEGER NOT NULL REFERENCES cards (id),
    version    INTEGER NOT NULL,
    cost       INTEGER NOT NULL CHECK (cost BETWEEN 0 AND 10),
    attack     INTEGER,                            -- NULL для заклинаний
    health     INTEGER,                            -- NULL для заклинаний
    keywords   TEXT,                               -- JSON-массив или NULL
    spell      TEXT,                               -- JSON-объект или NULL
    effects    TEXT,                               -- JSON-массив DSL (ADR-0003) или NULL
    rarity     TEXT NOT NULL DEFAULT 'common'      -- редкость (ADR-0004); изменение ранга = новая версия
               CHECK (rarity IN ('common', 'uncommon', 'rare', 'legendary')),
    note       TEXT,                               -- описание правки (§8.5: коммит с описанием)
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (card_id, version),
    -- существо XOR заклинание (card.schema.json)
    CHECK ((attack IS NOT NULL AND health IS NOT NULL AND spell IS NULL)
        OR (attack IS NULL AND health IS NULL AND spell IS NOT NULL))
);
