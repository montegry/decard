# AGENTS.md — проект «Decard»

## 0. Как работать с этим файлом
Ты — ведущий инженер этого проекта. Этот файл — единственный источник истины.
Правила ведения работ:
1. Веди PROGRESS.md в корне: какую задачу берёшь, что сделал, какие тесты прошли.
2. Одна задача за раз. Не начинай следующую, пока не выполнен критерий готовности текущей.
3. Если критерий не достижим без решения пользователя — остановись и задай вопрос, не выдумывай.
4. Все игровые числа карт — только в данных (JSON), никогда не хардкодить в логике.
5. Каждое изменение карты — новая версия в card_versions, старое не удалять.
6. Код, тесты и доки — на русском в комментариях допустимо, имена — английские.
7. Никакой генерации изображений. Арт — промптами в art/prompts/ (см. раздел 7).

## 1. Продукт
Карточная игра внутри AI-агента. Карты — реальные модели ИИ, MCP-серверы, субагенты
и навыки экосистемы. Пользователь играет партию, пока его агент работает над задачей.
Колода игрока автоматически строится из его реального окружения: установленный
инструмент = владение картой. Каталог карт общий для всех, коллекция — производная.
Сборка колоды (решение 2026-12-05, ADR-0004): колода собирается из установленных
у игрока инструментов → сверяется с коллекцией соперника → добивается до паритета
шансов НЕЙТРАЛЬНЫМИ картами-заполнителями (одинаковый у всех набор, не даёт чужие
карты и не обесценивает коллекцию). Зеркальное копирование и гандикап по HP — отклонены.

## 2. Правила игры (ядро, v1)
- Герои: 25 HP. Мана: min(10, номер хода). Ход: добор 1 → розыгрыш → атака.
- Компенсация второму игроку (hs_plus, ADR-0006, WR1 80.9% → 54.9%):
  второй игрок берёт +1 карту в стартовую руку и получает Монетку
  (токен, 0 маны: +1 мана на текущий ход, не из каталога, id 0);
  первый игрок пропускает добор своего первого хода.
- Существа не атакуют в ход выхода, кроме charge. Taunt: атаковать обязаны по taunt.
- Заклинания 5 видов: burn (урон цели), buff (+A/+H существу), buff_all, draw, removal.
  Плюс служебный вид gain_mana — только для токена Монетки, картам каталога недоступен.
- Победа: HP противника <= 0. Лимит 60 ходов = ничья.
- Стоимостная формула существ: attack+health ≈ 2*cost+1 (линтер, не закон).

## 3. Первоисточник: каталог карт v0.2.0
С 2026-12-05 (ADR-0004) каталог v0.2.0 — начальное ядро, а не финальный объём:
- Целевой первый расширенный каталог ~250 карт: model 50 / mcp 100 / subagent 40 / skill 60.
- ID с запасом под расширение: model 1–999, mcp 1000–2999, subagent 3000–3999,
  skill 4000–5999, нейтральные карты-заполнители 9000–9099, резерв 9100+.
  Существующие id 1–80 сохраняются; новые карты занимают свободные id своего диапазона.
- Редкость (common/uncommon/rare/legendary) — версионируемое поле в card_versions:
  изменение ранга = новая версия карты (§0.5). Провизорная формула: cost ≤4 common,
  5–6 uncommon, 7–8 rare, 9+ legendary — до ручной разметки.
- Характеристики новых карт присваиваются ПОСЛЕ проверки на баланс: вход с
  провизорными статами по формуле §2 → прогон симулятора → CI-гейт → фиксация.
Исторический первоисточник (ядро v0.2.0) — снапшот ниже. Актуальный источник
истины — db/agentcards.db; data/card_catalog.json — экспорт (с 2026-12-05 v0.3.0:
добавлено версионируемое поле rarity, тип neutral; статы ядра неизменны):
```json
{
 "version": "0.2.0",
 "cards": [
  {
   "id": 1,
   "name": "GPT-4o",
   "type": "model",
   "cost": 8,
   "attack": 9,
   "health": 7,
   "keywords": [
    "taunt"
   ]
  },
  {
   "id": 2,
   "name": "o1",
   "type": "model",
   "cost": 9,
   "attack": 9,
   "health": 8,
   "keywords": [
    "battlecry_draw"
   ]
  },
  {
   "id": 3,
   "name": "o3",
   "type": "model",
   "cost": 7,
   "attack": 7,
   "health": 7,
   "keywords": [
    "taunt"
   ]
  },
  {
   "id": 4,
   "name": "Claude Sonnet 4",
   "type": "model",
   "cost": 8,
   "attack": 6,
   "health": 10,
   "keywords": [
    "taunt"
   ]
  },
  {
   "id": 5,
   "name": "Claude Opus 4.1",
   "type": "model",
   "cost": 9,
   "attack": 6,
   "health": 11,
   "keywords": [
    "battlecry_draw"
   ]
  },
  {
   "id": 6,
   "name": "Gemini 2.5 Pro",
   "type": "model",
   "cost": 8,
   "attack": 10,
   "health": 7,
   "keywords": []
  },
  {
   "id": 7,
   "name": "Llama 3.3 70B",
   "type": "model",
   "cost": 6,
   "attack": 4,
   "health": 5,
   "keywords": [
    "charge",
    "battlecry_draw"
   ]
  },
  {
   "id": 8,
   "name": "Llama 4 Scout",
   "type": "model",
   "cost": 7,
   "attack": 9,
   "health": 6,
   "keywords": []
  },
  {
   "id": 9,
   "name": "DeepSeek R1",
   "type": "model",
   "cost": 9,
   "attack": 13,
   "health": 12,
   "keywords": []
  },
  {
   "id": 10,
   "name": "DeepSeek V3",
   "type": "model",
   "cost": 7,
   "attack": 9,
   "health": 6,
   "keywords": []
  },
  {
   "id": 11,
   "name": "Mistral Large 2",
   "type": "model",
   "cost": 7,
   "attack": 8,
   "health": 6,
   "keywords": [
    "taunt"
   ]
  },
  {
   "id": 12,
   "name": "Grok 3",
   "type": "model",
   "cost": 7,
   "attack": 4,
   "health": 9,
   "keywords": [
    "charge"
   ]
  },
  {
   "id": 13,
   "name": "Qwen 2.5 72B",
   "type": "model",
   "cost": 7,
   "attack": 8,
   "health": 7,
   "keywords": []
  },
  {
   "id": 14,
   "name": "Kimi K2",
   "type": "model",
   "cost": 7,
   "attack": 6,
   "health": 9,
   "keywords": []
  },
  {
   "id": 15,
   "name": "Command R+",
   "type": "model",
   "cost": 6,
   "attack": 5,
   "health": 8,
   "keywords": []
  },
  {
   "id": 16,
   "name": "GLM-4",
   "type": "model",
   "cost": 6,
   "attack": 8,
   "health": 5,
   "keywords": []
  },
  {
   "id": 17,
   "name": "Phi-4",
   "type": "model",
   "cost": 5,
   "attack": 5,
   "health": 4,
   "keywords": [
    "battlecry_draw"
   ]
  },
  {
   "id": 18,
   "name": "ERNIE 4.5",
   "type": "model",
   "cost": 6,
   "attack": 6,
   "health": 7,
   "keywords": []
  },
  {
   "id": 19,
   "name": "MiniMax-Text-01",
   "type": "model",
   "cost": 6,
   "attack": 8,
   "health": 5,
   "keywords": []
  },
  {
   "id": 20,
   "name": "Jamba 1.5",
   "type": "model",
   "cost": 5,
   "attack": 7,
   "health": 4,
   "keywords": []
  },
  {
   "id": 21,
   "name": "Filesystem",
   "type": "mcp",
   "cost": 5,
   "attack": 6,
   "health": 5,
   "keywords": []
  },
  {
   "id": 22,
   "name": "Brave Search",
   "type": "mcp",
   "cost": 4,
   "attack": 4,
   "health": 4,
   "keywords": [
    "taunt"
   ]
  },
  {
   "id": 23,
   "name": "Fetch",
   "type": "mcp",
   "cost": 2,
   "attack": 1,
   "health": 2,
   "keywords": [
    "taunt",
    "charge"
   ]
  },
  {
   "id": 24,
   "name": "GitHub",
   "type": "mcp",
   "cost": 5,
   "attack": 4,
   "health": 5,
   "keywords": [
    "charge"
   ]
  },
  {
   "id": 25,
   "name": "PostgreSQL",
   "type": "mcp",
   "cost": 5,
   "attack": 7,
   "health": 4,
   "keywords": []
  },
  {
   "id": 26,
   "name": "SQLite",
   "type": "mcp",
   "cost": 3,
   "attack": 2,
   "health": 5,
   "keywords": []
  },
  {
   "id": 27,
   "name": "Slack",
   "type": "mcp",
   "cost": 3,
   "attack": 1,
   "health": 4,
   "keywords": [
    "charge"
   ]
  },
  {
   "id": 28,
   "name": "Puppeteer",
   "type": "mcp",
   "cost": 4,
   "attack": 4,
   "health": 5,
   "keywords": []
  },
  {
   "id": 29,
   "name": "Playwright",
   "type": "mcp",
   "cost": 4,
   "attack": 5,
   "health": 3,
   "keywords": [
    "taunt"
   ]
  },
  {
   "id": 30,
   "name": "Memory Server",
   "type": "mcp",
   "cost": 3,
   "attack": 3,
   "health": 4,
   "keywords": []
  },
  {
   "id": 31,
   "name": "Pinecone",
   "type": "mcp",
   "cost": 4,
   "attack": 5,
   "health": 4,
   "keywords": []
  },
  {
   "id": 32,
   "name": "Docker",
   "type": "mcp",
   "cost": 5,
   "attack": 2,
   "health": 7,
   "keywords": [
    "charge"
   ]
  },
  {
   "id": 33,
   "name": "AWS",
   "type": "mcp",
   "cost": 6,
   "attack": 6,
   "health": 5,
   "keywords": [
    "battlecry_draw"
   ]
  },
  {
   "id": 34,
   "name": "Google Drive",
   "type": "mcp",
   "cost": 3,
   "attack": 2,
   "health": 3,
   "keywords": [
    "charge"
   ]
  },
  {
   "id": 35,
   "name": "Notion",
   "type": "mcp",
   "cost": 3,
   "attack": 1,
   "health": 4,
   "keywords": [
    "battlecry_draw"
   ]
  },
  {
   "id": 36,
   "name": "Linear",
   "type": "mcp",
   "cost": 3,
   "attack": 3,
   "health": 4,
   "keywords": []
  },
  {
   "id": 37,
   "name": "Jira",
   "type": "mcp",
   "cost": 3,
   "attack": 3,
   "health": 3,
   "keywords": [
    "taunt"
   ]
  },
  {
   "id": 38,
   "name": "Gmail",
   "type": "mcp",
   "cost": 3,
   "attack": 3,
   "health": 4,
   "keywords": []
  },
  {
   "id": 39,
   "name": "Calendar",
   "type": "mcp",
   "cost": 3,
   "attack": 1,
   "health": 4,
   "keywords": [
    "charge"
   ]
  },
  {
   "id": 40,
   "name": "Redis",
   "type": "mcp",
   "cost": 4,
   "attack": 4,
   "health": 5,
   "keywords": []
  },
  {
   "id": 41,
   "name": "Planner",
   "type": "subagent",
   "cost": 4,
   "attack": 1,
   "health": 2,
   "keywords": []
  },
  {
   "id": 42,
   "name": "Researcher",
   "type": "subagent",
   "cost": 4,
   "attack": 5,
   "health": 3,
   "keywords": [
    "taunt"
   ]
  },
  {
   "id": 43,
   "name": "Coder",
   "type": "subagent",
   "cost": 5,
   "attack": 5,
   "health": 5,
   "keywords": [
    "taunt"
   ]
  },
  {
   "id": 44,
   "name": "Reviewer",
   "type": "subagent",
   "cost": 4,
   "attack": 4,
   "health": 5,
   "keywords": []
  },
  {
   "id": 45,
   "name": "Executor",
   "type": "subagent",
   "cost": 4,
   "attack": 3,
   "health": 6,
   "keywords": []
  },
  {
   "id": 46,
   "name": "Critic",
   "type": "subagent",
   "cost": 3,
   "attack": 2,
   "health": 3,
   "keywords": [
    "battlecry_draw"
   ]
  },
  {
   "id": 47,
   "name": "Summarizer",
   "type": "subagent",
   "cost": 3,
   "attack": 3,
   "health": 4,
   "keywords": []
  },
  {
   "id": 48,
   "name": "Translator",
   "type": "subagent",
   "cost": 2,
   "attack": 2,
   "health": 3,
   "keywords": []
  },
  {
   "id": 49,
   "name": "Data Analyst",
   "type": "subagent",
   "cost": 4,
   "attack": 4,
   "health": 5,
   "keywords": []
  },
  {
   "id": 50,
   "name": "Debugger",
   "type": "subagent",
   "cost": 4,
   "attack": 5,
   "health": 3,
   "keywords": [
    "taunt"
   ]
  },
  {
   "id": 51,
   "name": "Architect",
   "type": "subagent",
   "cost": 5,
   "attack": 7,
   "health": 4,
   "keywords": []
  },
  {
   "id": 52,
   "name": "Tester",
   "type": "subagent",
   "cost": 3,
   "attack": 1,
   "health": 3,
   "keywords": [
    "taunt",
    "battlecry_draw"
   ]
  },
  {
   "id": 53,
   "name": "Doc Writer",
   "type": "subagent",
   "cost": 2,
   "attack": 2,
   "health": 3,
   "keywords": []
  },
  {
   "id": 54,
   "name": "Scout",
   "type": "subagent",
   "cost": 3,
   "attack": 3,
   "health": 4,
   "keywords": []
  },
  {
   "id": 55,
   "name": "Monitor",
   "type": "subagent",
   "cost": 3,
   "attack": 4,
   "health": 3,
   "keywords": []
  },
  {
   "id": 56,
   "name": "Orchestrator",
   "type": "subagent",
   "cost": 3,
   "attack": 8,
   "health": 5,
   "keywords": []
  },
  {
   "id": 57,
   "name": "Memory Keeper",
   "type": "subagent",
   "cost": 3,
   "attack": 3,
   "health": 4,
   "keywords": []
  },
  {
   "id": 58,
   "name": "Security Auditor",
   "type": "subagent",
   "cost": 4,
   "attack": 2,
   "health": 5,
   "keywords": [
    "charge"
   ]
  },
  {
   "id": 59,
   "name": "Optimizer",
   "type": "subagent",
   "cost": 4,
   "attack": 3,
   "health": 4,
   "keywords": [
    "battlecry_draw"
   ]
  },
  {
   "id": 60,
   "name": "Chat Manager",
   "type": "subagent",
   "cost": 2,
   "attack": 3,
   "health": 2,
   "keywords": []
  },
  {
   "id": 61,
   "name": "Prompt Engineering",
   "type": "skill",
   "cost": 1,
   "spell": {
    "kind": "buff",
    "atk": 2,
    "hp": 2
   }
  },
  {
   "id": 62,
   "name": "RAG",
   "type": "skill",
   "cost": 3,
   "spell": {
    "kind": "draw",
    "n": 2
   }
  },
  {
   "id": 63,
   "name": "Fine-tuning",
   "type": "skill",
   "cost": 4,
   "spell": {
    "kind": "buff",
    "atk": 3,
    "hp": 3
   }
  },
  {
   "id": 64,
   "name": "Evals",
   "type": "skill",
   "cost": 3,
   "spell": {
    "kind": "removal"
   }
  },
  {
   "id": 65,
   "name": "Agent Orchestration",
   "type": "skill",
   "cost": 4,
   "spell": {
    "kind": "buff_all",
    "atk": 1,
    "hp": 1
   }
  },
  {
   "id": 66,
   "name": "Context Management",
   "type": "skill",
   "cost": 1,
   "spell": {
    "kind": "draw",
    "n": 1
   }
  },
  {
   "id": 67,
   "name": "Tool Calling",
   "type": "skill",
   "cost": 3,
   "attack": 4,
   "health": 3,
   "keywords": []
  },
  {
   "id": 68,
   "name": "Web Scraping",
   "type": "skill",
   "cost": 1,
   "spell": {
    "kind": "burn",
    "dmg": 2
   }
  },
  {
   "id": 69,
   "name": "Code Refactoring",
   "type": "skill",
   "cost": 3,
   "attack": 1,
   "health": 3,
   "keywords": [
    "charge",
    "battlecry_draw"
   ]
  },
  {
   "id": 70,
   "name": "Unit Testing",
   "type": "skill",
   "cost": 3,
   "attack": 3,
   "health": 4,
   "keywords": []
  },
  {
   "id": 71,
   "name": "Data Visualization",
   "type": "skill",
   "cost": 3,
   "attack": 4,
   "health": 2,
   "keywords": [
    "taunt"
   ]
  },
  {
   "id": 72,
   "name": "SQL Optimization",
   "type": "skill",
   "cost": 2,
   "spell": {
    "kind": "burn",
    "dmg": 3
   }
  },
  {
   "id": 73,
   "name": "Document Analysis",
   "type": "skill",
   "cost": 2,
   "attack": 1,
   "health": 3,
   "keywords": [
    "charge"
   ]
  },
  {
   "id": 74,
   "name": "API Integration",
   "type": "skill",
   "cost": 3,
   "attack": 4,
   "health": 3,
   "keywords": []
  },
  {
   "id": 75,
   "name": "i18n",
   "type": "skill",
   "cost": 2,
   "attack": 1,
   "health": 2,
   "keywords": [
    "taunt",
    "charge"
   ]
  },
  {
   "id": 76,
   "name": "Accessibility",
   "type": "skill",
   "cost": 2,
   "attack": 3,
   "health": 2,
   "keywords": []
  },
  {
   "id": 77,
   "name": "SEO",
   "type": "skill",
   "cost": 3,
   "spell": {
    "kind": "burn",
    "dmg": 4
   }
  },
  {
   "id": 78,
   "name": "DevOps",
   "type": "skill",
   "cost": 6,
   "spell": {
    "kind": "buff_all",
    "atk": 2,
    "hp": 2
   }
  },
  {
   "id": 79,
   "name": "ML Pipelines",
   "type": "skill",
   "cost": 5,
   "spell": {
    "kind": "draw",
    "n": 3
   }
  },
  {
   "id": 80,
   "name": "Math Reasoning",
   "type": "skill",
   "cost": 4,
   "spell": {
    "kind": "burn",
    "dmg": 5
   }
  }
 ]
}
```

## 4. Эталонные метрики (калибровка движка)
Эталон v1 (с 2026-12-05) = движок game_core при правилах ADR-0002: бой с
ответным уроном (классика ККИ), лимиты стол 7 / рука 10, мана min(10, номер
хода игрока), колоды split-20 (непересекающиеся половины тасованного
каталога), бот — жадный размен. Прогон: `python -m simulator.run_calibration`
(3000 партий, seed=7, отчёт data/calibration_w1.json). Эталон относится к ядру
из 80 карт: с расширением каталога (v0.4.0+, ADR-0004) калибровка идёт по
снапшоту `--catalog data/card_catalog_core.json`, а баланс-базой расширенного
каталога служит data/balance_report.json (W2):
- first-player winrate = 78.3% | средняя длина = 7.84 раунда (15.7 хода)
- Каноническая метрика карты — deck-WR (доля побед колод, содержащих карту,
  n>=30); played-WR — справочная.
- Известные сломанные карты (должны быть пойманы метриками):
  Orchestrator 8/5 за 3 (deck-WR ~61% > 60 — кандидат на правку по §8).
Твой движок считается корректным, ТОЛЬКО если воспроизводит эти цифры ±1.5% при seed=7.
История: прежний эталон (прототип docs/reference/reference_simulator.py:
75.4% / 7.8 раунда / Orch ~76 / R1 ~62 / Plan ~43) отменён 2026-12-05 решением
владельца — бой без ответного урона, баг отложенного летала, случайная
политика боя, отсутствие лимитов и валидации.

## 5. Фазы и критерии готовности
| Фаза | Задачи | Критерий перехода дальше |
|---|---|---|
| W1 Ядро | schemas (Card, GameState), game_core (движок+тесты), DSL эффектов | эталон цифр из §4 воспроизведён; покрытие >90% |
| W2 Баланс | simulator (50k партий <10 мин), отчёт JSON, дашборд Streamlit, CI-гейт | PR с заведомо сломанной картой блокируется |
| W3 Контент | перенос каталога в БД, ревьюер карт (формула+LLM), art-промпты | round-trip JSON→БД→JSON идентичен |
| W3.5 Environment Scanner | scanner (парсеры конфигов MCP/скиллов/моделей), нормализатор (алиасы→id карты, generic-карты), синхронизатор (старт, watcher, refresh, SQLite-кэш) | 100% инструментов эталонного окружения маппятся без ручной правки; изменение конфига → колода ≤5 сек, устойчиво к перезапуску |
| W4 Сервер | авторитетный WS-сервер, матчмейкинг Elo, снапшоты+реконнект, аудит-лог | читерский Intent отклоняется; хаос-тесты реконнекта 100% |
| W5 Клиент | стол/рука/мана, подсветка легальных действий, анимации (отдельно) | полная партия против бота проходима |
| W6 Интеграция | bake-off моделей, связка с циклом агента | e2e: задача+прерванная партия восстанавливаются |

W2 и W3 можно вести параллельно после W1. Минимальный playable: W1 + simulator + сервер + простой клиент.

## 6. Структура репозитория
```
game_core/    # движок правил (чистый Python, без зависимостей)
simulator/    # самоиграющие боты + метрики
scanner/      # сканер окружения: колода из установленных инструментов (W3.5)
server/       # авторитетный сервер (W4)
client/       # UI (W5)
data/         # каталог, отчёты баланса
db/           # схемы и миграции (W3)
art/prompts/  # ТОЛЬКО текстовые промпты, изображения делает пользователь
docs/         # ADR, протоколы, прогресс
PROGRESS.md   # обязательный лог работы
```

## 7. Арт: что делать и чего не делать
НЕ генерировать изображения. Вместо этого создай art/prompts/{type}.txt по 4 категориям
(стили: model — футуристичный портрет-существо; mcp — технологический артефакт;
subagent — фигура в действии; skill — абстрактная энергия/символ).

Концепция v2 (2026-12-06): карта собирается из ДВУХ слоёв.
1) Арт — чистая иллюстрация без рамки. Общий блок стиля в каждом промпте:
"trading card game illustration, consistent art direction, vibrant digital
painting, dark gradient background, full-bleed artwork filling the canvas edge
to edge, main subject centered with breathing room near the borders, no frame,
no border, no text, no letters, vertical 3:4".
Промпт для конкретной карты = описание сущности карты + общий блок.
2) Рамка — отдельный слой поверх арта, 4 вида по классам карт
(art/prompts/frames.txt), с пустыми плашками под ману, значок класса, описание,
имя, атаку и здоровье; центр рамки прозрачный (окно под арт). Текст и цифры
клиент рисует сам поверх рамки.
Редкость кодируется ЦВЕТОМ РАМКИ (common — серебристо-синяя, uncommon —
бирюзовая, rare — фиолетовая, legendary — золотая), а не свечением арта.

ЖЁСТКОЕ ПРАВИЛО (2026-12-12): при использовании ЛЮБОЙ картинки проверять,
что чёрные края/поля/углы убраны. Никаких непрозрачных чёрных прямоугольников
вокруг кнопок, иконок, рамок, плашек, FX и аватаров. Проверка обязательна
при каждом подключении нового ассета и после каждого прогона конвейера:
автогейт `python art/check_black_edges.py` (сканирует client/assets/{ui,fx,frames},
падает с кодом 1 при непрозрачной почти-чёрной кайме; полнокровные фоны —
в белом списке FULLBLEED). Лечение: corners_to_alpha / black_to_alpha в
art/build_client_assets.py, а не ручная правка готовых webp (затрётся).

## 8. Правила качества
- Движок: сервер валидирует всё, клиенту не доверяем ничему.
- Баланс: любая карта WR>60% или <40% (n>=30) — кандидат на правку цифр в JSON.
- Симуляция детерминирована по seed; любой баг воспроизводим.
- Никаких заклинаний-сюрпризов: новый вид эффекта = расширение DSL, а не if в движке.

## 8.5. Плагины проекта (доступны в Kimi Work, Kimi подключает автоматически)
Плагины вызывай сам, не жди, пока Kimi угадает. Правила:
- GitHub: код и каталог карт версионируются здесь. Любая правка карты = коммит
  с описанием изменённых цифр. PR с картами ждёт результат balance-гейта (W2).
- Neon (PostgreSQL): каталог карт, рейтинги игроков, инвентарь — с W3 данные живут
  здесь, data/*.json становится экспортом/сидом, а не источником истины.
- Cloudflare: хостинг дашборда баланса и клиента (W4-W5).
- Notion: GDD-вики и журнал дизайн-решений по картам — веди параллельно с кодом.
Не подключай лишние плагины (финансы, право) — они недоступны проекту.
