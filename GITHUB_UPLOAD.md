# Подготовка и загрузка Decard на GitHub

Локальные файлы уже подготовлены. Команды ниже предназначены для репозитория `https://github.com/montegry/decard`.

## 1. Инициализация и проверка содержимого

```bash
git init
git status --short
git status --ignored
```

В репозиторий не должны попасть `PROGRESS.md`, локальные БД, снапшоты матчей, аудит-логи, `tmp`, `build`, `dist`, `dist_app`, секреты и старый корневой дубликат `card_catalog.json`.

Основной каталог — `data/card_catalog.json`. Скриншоты находятся в `docs/screenshots/` и подключены в README относительными путями.

## 2. Первый коммит

```bash
git add .
git status --short
git commit -m "Decard 1.0.0: public alpha"
git branch -M main
```

Перед коммитом просмотрите список файлов и убедитесь, что размер отдельных файлов не превышает ограничение GitHub 100 МБ.

## 3. Привязка репозитория

Репозиторий должен быть пустым, без README, LICENSE и `.gitignore`, чтобы не получить конфликт первой истории. Команды для HTTPS:

```bash
git remote add origin https://github.com/montegry/decard.git
git push -u origin main
```

Если используете SSH:

```bash
git remote add origin git@github.com:montegry/decard.git
git push -u origin main
```

## 4. Описание репозитория

**About / Description:**

> Decard — ККИ из реального AI-окружения: модели, MCP, субагенты и навыки становятся картами. 250 артов, PvP, бот, Windows/Linux-клиенты и авторитетный сервер.

**Topics:**

```text
card-game tcg ai-agents mcp model-context-protocol python websocket pywebview kimi opencode claude cursor vscode
```

Включите раздел Releases. Ссылку на сайт не добавляйте, пока не появится реальный опубликованный сайт.

## 5. GitHub Release

Проверьте, что существуют `dist/Decard-Setup-1.0.0.exe`, три архива клиентов/сервера и `dist/SHA256SUMS.txt`.

Через GitHub CLI:

```bash
gh auth login
gh release create v1.0.0 \
  dist/Decard-Setup-1.0.0.exe \
  dist/decard-client-windows-1.0.0.zip \
  dist/decard-client-linux-1.0.0.tar.gz \
  dist/decard-server-1.0.0.tar.gz \
  dist/SHA256SUMS.txt \
  --title "Decard 1.0.0 — публичная альфа" \
  --notes-file RELEASE_NOTES.md
```

В Windows PowerShell многострочную команду можно записать одной строкой или использовать обратный апостроф вместо `\`.

Не отмечайте релиз как `latest`, пока не проверена загрузка файлов и их контрольные суммы на вкладке Releases.

## 6. Контроль после публикации

1. Открыть репозиторий в приватной вкладке и проверить README и четыре скриншота.
2. Убедиться, что Actions запустились и прошли.
3. Скачать Windows-установщик именно из Release и сверить SHA-256.
4. Проверить установку на чистой тестовой машине или VM.
5. Проверить Linux-архив и серверный архив на отдельных тестовых машинах.
6. Для публичного сервера настроить домен, TLS и `wss://`.
