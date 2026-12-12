# Ревью карт Decard (T3.3)

Каталог v0.7.0, карт: 250. Approve: 217, flag: 33.
Данные баланса: 50000 партий, seed=7.

| Карта | Вердикт | Причины | Рекомендация |
|---|---|---|---|
| GPT-4o (model, 8) | approve | статы 9/7 + ключи 1 vs формула 17 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| o1 (model, 9) | approve | статы 9/8 + ключи 2 vs формула 19 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| o3 (model, 7) | approve | статы 7/7 + ключи 1 vs формула 15 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| Claude Sonnet 4 (model, 8) | approve | статы 6/10 + ключи 1 vs формула 17 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Claude Opus 4.1 (model, 9) | approve | статы 6/11 + ключи 2 vs формула 19 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Gemini 2.5 Pro (model, 8) | approve | статы 10/7 vs формула 17 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| Llama 3.3 70B (model, 6) | approve | статы 4/5 + ключи 3 vs формула 13 (delta -1); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Llama 4 Scout (model, 7) | approve | статы 9/6 vs формула 15 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| DeepSeek R1 (model, 9) | flag | стоимость: отклонение 32% > 25%; фан-фактор: ванильное существо выше формулы — «просто большие цифры» | убрать 6 стат(а) или поднять cost; вернуть статы в формулу или дать карте решение (keyword/эффект) |
| DeepSeek V3 (model, 7) | approve | статы 9/6 vs формула 15 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Mistral Large 2 (model, 7) | approve | статы 8/6 + ключи 1 vs формула 15 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Grok 3 (model, 7) | approve | статы 4/9 + ключи 1 vs формула 15 (delta -1); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Qwen 2.5 72B (model, 7) | approve | статы 8/7 vs формула 15 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| Kimi K2 (model, 7) | approve | статы 6/9 vs формула 15 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Command R+ (model, 6) | approve | статы 5/8 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| GLM-4 (model, 6) | approve | статы 8/5 vs формула 13 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Phi-4 (model, 5) | flag | идентичность: model за cost 5 < 6 — не поздняя угроза | поднять cost/статы до поздней угрозы или сменить категорию |
| ERNIE 4.5 (model, 6) | approve | статы 6/7 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| MiniMax-Text-01 (model, 6) | approve | статы 8/5 vs формула 13 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Jamba 1.5 (model, 5) | flag | идентичность: model за cost 5 < 6 — не поздняя угроза | поднять cost/статы до поздней угрозы или сменить категорию |
| Filesystem (mcp, 5) | approve | статы 6/5 vs формула 11 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Brave Search (mcp, 4) | approve | статы 4/4 + ключи 1 vs формула 9 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Fetch (mcp, 2) | approve | статы 1/2 + ключи 2 vs формула 5 (delta +0); ответы: Evals, Web Scraping, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Performance Profiling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Data Cleaning, JSON Mode, Self-Critique | Оставить в текущем виде |
| GitHub (mcp, 5) | approve | статы 4/5 + ключи 1 vs формула 11 (delta -1); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| PostgreSQL (mcp, 5) | approve | статы 7/4 vs формула 11 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| SQLite (mcp, 3) | approve | статы 2/5 vs формула 7 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Slack (mcp, 3) | approve | статы 1/4 + ключи 1 vs формула 7 (delta -1); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Puppeteer (mcp, 4) | approve | статы 4/5 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Playwright (mcp, 4) | approve | статы 5/3 + ключи 1 vs формула 9 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Memory Server (mcp, 3) | approve | статы 3/4 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Pinecone (mcp, 4) | approve | статы 5/4 vs формула 9 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Docker (mcp, 5) | approve | статы 2/7 + ключи 1 vs формула 11 (delta -1); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| AWS (mcp, 6) | approve | статы 6/5 + ключи 2 vs формула 13 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Google Drive (mcp, 3) | approve | статы 2/3 + ключи 1 vs формула 7 (delta -1); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Notion (mcp, 3) | approve | статы 1/4 + ключи 2 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Linear (mcp, 3) | approve | статы 3/4 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Jira (mcp, 3) | approve | статы 3/3 + ключи 1 vs формула 7 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Gmail (mcp, 3) | approve | статы 3/4 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Calendar (mcp, 3) | approve | статы 1/4 + ключи 1 vs формула 7 (delta -1); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Redis (mcp, 4) | approve | статы 4/5 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Planner (subagent, 4) | flag | стоимость: отклонение 67% > 25%; идентичность: subagent без триггеров — ванильное существо | добавить 6 стат(а) или снизить cost; добавить триггер (DSL) или keyword |
| Researcher (subagent, 4) | approve | статы 5/3 + ключи 1 vs формула 9 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Coder (subagent, 5) | approve | статы 5/5 + ключи 1 vs формула 11 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Reviewer (subagent, 4) | flag | идентичность: subagent без триггеров — ванильное существо | добавить триггер (DSL) или keyword |
| Executor (subagent, 4) | flag | идентичность: subagent без триггеров — ванильное существо | добавить триггер (DSL) или keyword |
| Critic (subagent, 3) | approve | статы 2/3 + ключи 2 vs формула 7 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Summarizer (subagent, 3) | flag | идентичность: subagent без триггеров — ванильное существо | добавить триггер (DSL) или keyword |
| Translator (subagent, 2) | flag | идентичность: subagent без триггеров — ванильное существо | добавить триггер (DSL) или keyword |
| Data Analyst (subagent, 4) | flag | идентичность: subagent без триггеров — ванильное существо | добавить триггер (DSL) или keyword |
| Debugger (subagent, 4) | approve | статы 5/3 + ключи 1 vs формула 9 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Architect (subagent, 5) | flag | идентичность: subagent без триггеров — ванильное существо | добавить триггер (DSL) или keyword |
| Tester (subagent, 3) | approve | статы 1/3 + ключи 3 vs формула 7 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Doc Writer (subagent, 2) | flag | идентичность: subagent без триггеров — ванильное существо | добавить триггер (DSL) или keyword |
| Scout (subagent, 3) | flag | идентичность: subagent без триггеров — ванильное существо | добавить триггер (DSL) или keyword |
| Monitor (subagent, 3) | flag | идентичность: subagent без триггеров — ванильное существо | добавить триггер (DSL) или keyword |
| Orchestrator (subagent, 3) | flag | стоимость: отклонение 86% > 25%; идентичность: subagent без триггеров — ванильное существо; фан-фактор: ванильное существо выше формулы — «просто большие цифры»; баланс: deck-WR 60.97% вне 40–60% (§8) | убрать 6 стат(а) или поднять cost; добавить триггер (DSL) или keyword; вернуть статы в формулу или дать карте решение (keyword/эффект); правка цифр новой версией в card_versions |
| Memory Keeper (subagent, 3) | flag | идентичность: subagent без триггеров — ванильное существо | добавить триггер (DSL) или keyword |
| Security Auditor (subagent, 4) | approve | статы 2/5 + ключи 1 vs формула 9 (delta -1); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Optimizer (subagent, 4) | approve | статы 3/4 + ключи 2 vs формула 9 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Chat Manager (subagent, 2) | flag | идентичность: subagent без триггеров — ванильное существо | добавить триггер (DSL) или keyword |
| Prompt Engineering (skill, 1) | flag | стоимость: ценность эффекта отклоняется на 100% > 25% | пересчитать силу эффекта или cost |
| RAG (skill, 3) | flag | стоимость: ценность эффекта отклоняется на 33% > 25% | пересчитать силу эффекта или cost |
| Fine-tuning (skill, 4) | approve | ценность заклинания ~6 vs 2*cost=8; deck-WR 50.6% (n=9397) | Оставить в текущем виде |
| Evals (skill, 3) | approve | ценность заклинания ~6 vs 2*cost=6; deck-WR 50.39% (n=9418) | Оставить в текущем виде |
| Agent Orchestration (skill, 4) | flag | стоимость: ценность эффекта отклоняется на 38% > 25% | пересчитать силу эффекта или cost |
| Context Management (skill, 1) | approve | ценность заклинания ~2 vs 2*cost=2; deck-WR 48.71% (n=9446) | Оставить в текущем виде |
| Tool Calling (skill, 3) | flag | идентичность: skill-существо; skill — заклинания | переделать в заклинание или сменить категорию |
| Web Scraping (skill, 1) | approve | ценность заклинания ~2 vs 2*cost=2; deck-WR 50.58% (n=9560) | Оставить в текущем виде |
| Code Refactoring (skill, 3) | flag | идентичность: skill-существо; skill — заклинания | переделать в заклинание или сменить категорию |
| Unit Testing (skill, 3) | flag | идентичность: skill-существо; skill — заклинания | переделать в заклинание или сменить категорию |
| Data Visualization (skill, 3) | flag | идентичность: skill-существо; skill — заклинания | переделать в заклинание или сменить категорию |
| SQL Optimization (skill, 2) | approve | ценность заклинания ~3 vs 2*cost=4; deck-WR 50.08% (n=9648) | Оставить в текущем виде |
| Document Analysis (skill, 2) | flag | идентичность: skill-существо; skill — заклинания | переделать в заклинание или сменить категорию |
| API Integration (skill, 3) | flag | идентичность: skill-существо; skill — заклинания | переделать в заклинание или сменить категорию |
| i18n (skill, 2) | flag | идентичность: skill-существо; skill — заклинания | переделать в заклинание или сменить категорию |
| Accessibility (skill, 2) | flag | идентичность: skill-существо; skill — заклинания | переделать в заклинание или сменить категорию |
| SEO (skill, 3) | flag | стоимость: ценность эффекта отклоняется на 33% > 25% | пересчитать силу эффекта или cost |
| DevOps (skill, 6) | approve | ценность заклинания ~10 vs 2*cost=12; deck-WR 47.74% (n=9496) | Оставить в текущем виде |
| ML Pipelines (skill, 5) | flag | стоимость: ценность эффекта отклоняется на 40% > 25% | пересчитать силу эффекта или cost |
| Math Reasoning (skill, 4) | flag | стоимость: ценность эффекта отклоняется на 38% > 25% | пересчитать силу эффекта или cost |
| GPT-5.6 Sol (model, 9) | approve | статы 10/9 vs формула 19 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Claude Opus 4.8 (model, 9) | approve | статы 8/11 + ключи 1 vs формула 19 (delta +1); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Gemini 3.1 Pro (model, 9) | approve | статы 11/8 vs формула 19 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Kimi K3 (model, 9) | approve | статы 9/10 + ключи 2 vs формула 19 (delta +2); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| DeepSeek R2 (model, 9) | approve | статы 10/9 vs формула 19 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Grok 4.5 (model, 9) | approve | статы 12/7 vs формула 19 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| GPT-5.6 Terra (model, 8) | approve | статы 7/8 vs формула 17 (delta -2); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Claude Sonnet 5 (model, 8) | approve | статы 7/8 vs формула 17 (delta -2); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| o3-pro (model, 8) | approve | статы 6/9 + ключи 1 vs формула 17 (delta -1); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| DeepSeek V4 Pro (model, 8) | approve | статы 8/7 vs формула 17 (delta -2); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| GLM-5.3 (model, 8) | approve | статы 8/7 vs формула 17 (delta -2); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| Qwen 3.6 (model, 8) | approve | статы 7/8 + ключи 2 vs формула 17 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Mistral Large 4 (model, 8) | approve | статы 9/6 vs формула 17 (delta -2); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| GPT-4.1 (model, 7) | approve | статы 7/8 vs формула 15 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Claude Haiku 5.5 (model, 7) | approve | статы 8/7 + ключи 1 vs формула 15 (delta +1); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| Gemini 3.8 Flash (model, 7) | approve | статы 7/8 + ключи 1 vs формула 15 (delta +1); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Grok 4.1 (model, 7) | approve | статы 6/9 vs формула 15 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| DeepSeek V3.2 (model, 7) | approve | статы 8/7 vs формула 15 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| Kimi K2 Thinking (model, 7) | approve | статы 7/8 + ключи 2 vs формула 15 (delta +2); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Llama 4 Maverick (model, 7) | approve | статы 8/7 vs формула 15 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| o4-mini (model, 6) | approve | статы 6/7 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| GPT-5.6 Luna (model, 6) | approve | статы 7/6 + ключи 1 vs формула 13 (delta +1); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Gemini 4 Argon (model, 6) | approve | статы 6/7 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| Mistral Large 3 (model, 6) | approve | статы 7/6 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| MiniMax M2 (model, 6) | approve | статы 6/7 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| ERNIE 5.0 (model, 6) | approve | статы 7/6 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Command A (model, 6) | approve | статы 6/7 + ключи 2 vs формула 13 (delta +2); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| Phi-5 (model, 5) | flag | идентичность: model за cost 5 < 6 — не поздняя угроза | поднять cost/статы до поздней угрозы или сменить категорию |
| GLM-5.3 Flash (model, 5) | flag | идентичность: model за cost 5 < 6 — не поздняя угроза | поднять cost/статы до поздней угрозы или сменить категорию |
| Qwen 3.5 0.8B (model, 5) | flag | идентичность: model за cost 5 < 6 — не поздняя угроза | поднять cost/статы до поздней угрозы или сменить категорию |
| Kubernetes (mcp, 6) | approve | статы 6/7 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| Terraform (mcp, 6) | approve | статы 5/8 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Snowflake (mcp, 6) | approve | статы 7/6 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Google Cloud (mcp, 6) | approve | статы 6/7 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| Azure (mcp, 6) | approve | статы 7/6 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| BigQuery (mcp, 6) | approve | статы 6/7 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| Datadog (mcp, 6) | approve | статы 5/8 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| ServiceNow (mcp, 6) | approve | статы 6/7 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| SAP (mcp, 6) | approve | статы 5/8 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Chaos Engineering | Оставить в текущем виде |
| Salesforce (mcp, 6) | approve | статы 7/6 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Elasticsearch (mcp, 6) | approve | статы 7/6 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Databricks (mcp, 6) | approve | статы 6/7 vs формула 13 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| MongoDB (mcp, 5) | approve | статы 5/6 vs формула 11 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| MySQL (mcp, 5) | approve | статы 6/5 vs формула 11 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Neo4j (mcp, 5) | approve | статы 5/6 vs формула 11 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Qdrant (mcp, 5) | approve | статы 4/7 vs формула 11 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| Weaviate (mcp, 5) | approve | статы 5/6 vs формула 11 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Vercel (mcp, 5) | approve | статы 6/5 vs формула 11 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Supabase (mcp, 5) | approve | статы 5/6 vs формула 11 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Stripe (mcp, 5) | approve | статы 6/5 vs формула 11 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| HubSpot (mcp, 5) | approve | статы 5/6 vs формула 11 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Zendesk (mcp, 4) | approve | статы 3/5 + ключи 1 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Okta (mcp, 4) | approve | статы 3/5 + ключи 1 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Snyk (mcp, 5) | approve | статы 6/5 vs формула 11 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Grafana (mcp, 5) | approve | статы 5/6 vs формула 11 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| New Relic (mcp, 5) | approve | статы 5/6 vs формула 11 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| ClickHouse (mcp, 5) | approve | статы 6/5 vs формула 11 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Milvus (mcp, 5) | approve | статы 5/6 vs формула 11 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Confluence (mcp, 5) | approve | статы 4/7 vs формула 11 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering | Оставить в текущем виде |
| SharePoint (mcp, 5) | approve | статы 5/6 vs формула 11 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Shopify (mcp, 5) | approve | статы 6/5 vs формула 11 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Context7 (mcp, 4) | approve | статы 3/4 + ключи 2 vs формула 9 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Sentry (mcp, 4) | approve | статы 4/5 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| GitLab (mcp, 4) | approve | статы 5/4 vs формула 9 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Bitbucket (mcp, 4) | approve | статы 4/5 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| CircleCI (mcp, 4) | approve | статы 3/6 vs формула 9 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Jenkins (mcp, 4) | approve | статы 5/4 vs формула 9 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Prometheus (mcp, 4) | approve | статы 4/5 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| PagerDuty (mcp, 4) | approve | статы 3/5 + ключи 1 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Cloudflare (mcp, 4) | approve | статы 5/4 vs формула 9 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Firebase (mcp, 4) | approve | статы 4/5 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Chroma (mcp, 4) | approve | статы 4/5 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Hugging Face (mcp, 4) | approve | статы 5/4 vs формула 9 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Replicate (mcp, 4) | approve | статы 4/5 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Twilio (mcp, 4) | approve | статы 3/6 vs формула 9 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| SendGrid (mcp, 4) | approve | статы 4/5 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Discord (mcp, 4) | approve | статы 5/4 vs формула 9 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Teams (mcp, 4) | approve | статы 3/6 vs формула 9 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Airtable (mcp, 4) | approve | статы 4/5 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Trello (mcp, 4) | approve | статы 3/6 vs формула 9 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Asana (mcp, 4) | approve | статы 4/5 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Exa (mcp, 3) | approve | статы 3/4 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Tavily (mcp, 3) | approve | статы 2/5 vs формула 7 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Firecrawl (mcp, 3) | approve | статы 3/3 + ключи 1 vs формула 7 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Apify (mcp, 3) | approve | статы 3/4 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Browserbase (mcp, 3) | approve | статы 3/4 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| SerpAPI (mcp, 3) | approve | статы 2/5 vs формула 7 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Algolia (mcp, 3) | approve | статы 4/3 vs формула 7 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Monday.com (mcp, 3) | approve | статы 3/4 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| ClickUp (mcp, 3) | approve | статы 3/4 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Intercom (mcp, 3) | approve | статы 2/5 vs формула 7 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Mailchimp (mcp, 3) | approve | статы 3/4 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Telegram (mcp, 3) | approve | статы 4/3 vs формула 7 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Zoom (mcp, 3) | approve | статы 2/5 vs формула 7 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| OneDrive (mcp, 3) | approve | статы 3/4 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Dropbox (mcp, 3) | approve | статы 3/4 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Box (mcp, 3) | approve | статы 2/5 vs формула 7 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| WordPress (mcp, 3) | approve | статы 4/3 vs формула 7 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Webflow (mcp, 3) | approve | статы 3/4 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Auth0 (mcp, 3) | approve | статы 2/4 + ключи 1 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Semgrep (mcp, 3) | approve | статы 4/3 vs формула 7 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Perplexity (mcp, 2) | approve | статы 3/2 vs формула 5 (delta +0); ответы: Evals, Web Scraping, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Performance Profiling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Data Cleaning, JSON Mode, Self-Critique | Оставить в текущем виде |
| Plaid (mcp, 2) | approve | статы 2/3 vs формула 5 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| PayPal (mcp, 2) | approve | статы 2/3 vs формула 5 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| QuickBooks (mcp, 2) | approve | статы 1/4 vs формула 5 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Xero (mcp, 2) | approve | статы 2/3 vs формула 5 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Canva (mcp, 2) | approve | статы 3/2 vs формула 5 (delta +0); ответы: Evals, Web Scraping, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Performance Profiling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Data Cleaning, JSON Mode, Self-Critique | Оставить в текущем виде |
| Framer (mcp, 2) | approve | статы 2/3 vs формула 5 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| 1Password (mcp, 2) | approve | статы 1/3 + ключи 1 vs формула 5 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| SonarQube (mcp, 2) | approve | статы 3/2 vs формула 5 (delta +0); ответы: Evals, Web Scraping, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Performance Profiling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Data Cleaning, JSON Mode, Self-Critique | Оставить в текущем виде |
| Prompt Engineer (subagent, 4) | approve | статы 3/4 + ключи 2 vs формула 9 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Web Researcher (subagent, 3) | approve | статы 2/3 + ключи 2 vs формула 7 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Fact Checker (subagent, 3) | approve | статы 2/4 + ключи 1 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Editor (subagent, 3) | approve | статы 2/3 + ключи 2 vs формула 7 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| UX Designer (subagent, 4) | approve | статы 4/4 + ключи 1 vs формула 9 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Product Manager (subagent, 5) | approve | статы 4/5 + ключи 2 vs формула 11 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| QA Lead (subagent, 4) | approve | статы 3/5 + ключи 1 vs формула 9 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Release Manager (subagent, 5) | approve | статы 5/5 + ключи 1 vs формула 11 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| Incident Responder (subagent, 4) | approve | статы 4/4 + ключи 1 vs формула 9 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Log Analyst (subagent, 3) | approve | статы 2/3 + ключи 2 vs формула 7 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Migration Specialist (subagent, 5) | approve | статы 4/6 + ключи 1 vs формула 11 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Integration Builder (subagent, 4) | approve | статы 4/4 + ключи 1 vs формула 9 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Schema Designer (subagent, 3) | approve | статы 2/4 + ключи 1 vs формула 7 (delta +0); ответы: Evals, SEO, Math Reasoning, Code Review, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Benchmark Runner (subagent, 3) | approve | статы 3/3 + ключи 1 vs формула 7 (delta +0); ответы: Evals, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Self-Critique | Оставить в текущем виде |
| Cost Analyst (subagent, 2) | approve | статы 1/2 + ключи 2 vs формула 5 (delta +0); ответы: Evals, Web Scraping, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Performance Profiling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Data Cleaning, JSON Mode, Self-Critique | Оставить в текущем виде |
| Compliance Officer (subagent, 4) | approve | статы 2/6 + ключи 1 vs формула 9 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Onboarding Guide (subagent, 2) | approve | статы 1/2 + ключи 2 vs формула 5 (delta +0); ответы: Evals, Web Scraping, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Performance Profiling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Data Cleaning, JSON Mode, Self-Critique | Оставить в текущем виде |
| Ticket Triage (subagent, 2) | approve | статы 2/2 + ключи 1 vs формула 5 (delta +0); ответы: Evals, Web Scraping, SQL Optimization, SEO, Math Reasoning, Code Review, Static Analysis, Penetration Testing, Threat Modeling, Performance Profiling, Load Testing, Chaos Engineering, Accessibility Audit, SEO Audit, Data Cleaning, JSON Mode, Self-Critique | Оставить в текущем виде |
| DevOps Engineer (subagent, 5) | approve | статы 5/5 + ключи 1 vs формула 11 (delta +0); ответы: Evals, Math Reasoning, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Accessibility Audit, Self-Critique | Оставить в текущем виде |
| SRE (subagent, 5) | approve | статы 4/6 + ключи 1 vs формула 11 (delta +0); ответы: Evals, Code Review, Penetration Testing, Load Testing, Chaos Engineering, Self-Critique | Оставить в текущем виде |
| Memory Management (skill, 2) | approve | ценность заклинания ~4 vs 2*cost=4 | Оставить в текущем виде |
| Token Optimization (skill, 1) | approve | ценность заклинания ~2 vs 2*cost=2 | Оставить в текущем виде |
| Code Review (skill, 3) | approve | ценность заклинания ~6 vs 2*cost=6 | Оставить в текущем виде |
| Static Analysis (skill, 2) | approve | ценность заклинания ~3 vs 2*cost=4 | Оставить в текущем виде |
| Test Generation (skill, 3) | approve | ценность заклинания ~6 vs 2*cost=6 | Оставить в текущем виде |
| Refactoring Patterns (skill, 2) | approve | ценность заклинания ~4 vs 2*cost=4 | Оставить в текущем виде |
| API Design (skill, 4) | approve | ценность заклинания ~8 vs 2*cost=8 | Оставить в текущем виде |
| Database Design (skill, 3) | approve | ценность заклинания ~6 vs 2*cost=6 | Оставить в текущем виде |
| Git Workflows (skill, 1) | approve | ценность заклинания ~2 vs 2*cost=2 | Оставить в текущем виде |
| CI/CD (skill, 4) | approve | ценность заклинания ~10 vs 2*cost=8 | Оставить в текущем виде |
| Docker Mastery (skill, 3) | approve | ценность заклинания ~6 vs 2*cost=6 | Оставить в текущем виде |
| Kubernetes Ops (skill, 5) | approve | ценность заклинания ~10 vs 2*cost=10 | Оставить в текущем виде |
| Cloud Architecture (skill, 5) | approve | ценность заклинания ~10 vs 2*cost=10 | Оставить в текущем виде |
| Security Hardening (skill, 4) | approve | ценность заклинания ~8 vs 2*cost=8 | Оставить в текущем виде |
| Penetration Testing (skill, 3) | approve | ценность заклинания ~6 vs 2*cost=6 | Оставить в текущем виде |
| Threat Modeling (skill, 2) | approve | ценность заклинания ~4 vs 2*cost=4 | Оставить в текущем виде |
| Log Analysis (skill, 2) | approve | ценность заклинания ~4 vs 2*cost=4 | Оставить в текущем виде |
| Performance Profiling (skill, 1) | approve | ценность заклинания ~2 vs 2*cost=2 | Оставить в текущем виде |
| Load Testing (skill, 4) | approve | ценность заклинания ~7 vs 2*cost=8 | Оставить в текущем виде |
| Chaos Engineering (skill, 4) | approve | ценность заклинания ~6 vs 2*cost=8 | Оставить в текущем виде |
| Documentation (skill, 1) | approve | ценность заклинания ~2 vs 2*cost=2 | Оставить в текущем виде |
| Technical Writing (skill, 2) | approve | ценность заклинания ~4 vs 2*cost=4 | Оставить в текущем виде |
| UX Writing (skill, 1) | approve | ценность заклинания ~2 vs 2*cost=2 | Оставить в текущем виде |
| Localization QA (skill, 2) | approve | ценность заклинания ~4 vs 2*cost=4 | Оставить в текущем виде |
| Accessibility Audit (skill, 3) | approve | ценность заклинания ~5 vs 2*cost=6 | Оставить в текущем виде |
| SEO Audit (skill, 2) | approve | ценность заклинания ~4 vs 2*cost=4 | Оставить в текущем виде |
| Content Strategy (skill, 3) | approve | ценность заклинания ~5 vs 2*cost=6 | Оставить в текущем виде |
| Data Cleaning (skill, 1) | approve | ценность заклинания ~2 vs 2*cost=2 | Оставить в текущем виде |
| Feature Engineering (skill, 4) | approve | ценность заклинания ~8 vs 2*cost=8 | Оставить в текущем виде |
| Model Evaluation (skill, 1) | approve | ценность заклинания ~2 vs 2*cost=2 | Оставить в текущем виде |
| Prompt Optimization (skill, 3) | approve | ценность заклинания ~6 vs 2*cost=6 | Оставить в текущем виде |
| Chain-of-Thought (skill, 4) | approve | ценность заклинания ~6 vs 2*cost=8 | Оставить в текущем виде |
| Few-shot Prompting (skill, 1) | approve | ценность заклинания ~2 vs 2*cost=2 | Оставить в текущем виде |
| Structured Output (skill, 2) | approve | ценность заклинания ~4 vs 2*cost=4 | Оставить в текущем виде |
| JSON Mode (skill, 1) | approve | ценность заклинания ~2 vs 2*cost=2 | Оставить в текущем виде |
| Function Calling Patterns (skill, 3) | approve | ценность заклинания ~6 vs 2*cost=6 | Оставить в текущем виде |
| Agent Planning (skill, 4) | approve | ценность заклинания ~8 vs 2*cost=8 | Оставить в текущем виде |
| Multi-Agent Coordination (skill, 6) | approve | ценность заклинания ~15 vs 2*cost=12 | Оставить в текущем виде |
| Self-Critique (skill, 3) | approve | ценность заклинания ~6 vs 2*cost=6 | Оставить в текущем виде |
| Context Compression (skill, 3) | approve | ценность заклинания ~6 vs 2*cost=6 | Оставить в текущем виде |
