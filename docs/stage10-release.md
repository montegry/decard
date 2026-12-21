# Decard 1.0.7 — приёмка этапа 10 и обновление

Дата проверки: 2026-12-21. Ветка: `fix/r1-data-safety-new-ui`.

Документ фиксирует фактически выполненные проверки и безопасный порядок обновления.
Во время локальной приёмки рабочая БД разработчика, действующий сервер на порту 8765
и альфа-сервер не изменялись. Последующий реальный деплой описан в разделе 13.

## 1. Статус

Этапы 01–10 `Decard-Kimi.md` реализованы. Сквозные сценарии, полный регресс,
экономическая и matchmaking-симуляции завершены успешно. Прогрессия по умолчанию
выключена и включается только явным серверным флагом `DECARD_PROGRESSION=1`.

**Проверка Linux:** после локальной приёмки версия 1.0.7 установлена на альфа-сервере
с реальными root, systemd, venv и запуском службы. Служба активна, SQLite в состоянии
`ok`, протокольные тесты на сервере прошли. Подробности и backup — в разделе 13.

## 2. Собранные файлы

| Файл | Размер, байт | SHA-256 |
|---|---:|---|
| `dist/Decard-Setup-1.0.7.exe` | 57 868 697 | `bfc5dcb49c473b5f1bcb9b9050de0ad23c03cad5d5f3e943510aad44c97348e7` |
| `dist/decard-server-1.0.7.tar.gz` | 47 241 994 | `f4f0440c981fc4fec51e3f24a0734f1f96f8be9e559e01fbe0e241f17c8692ab` |
| `dist/decard-client-windows-1.0.7.zip` | 46 137 273 | `190cc198b8202242336f63f669d6b4a7798bf8aa53ae72eb5634ff8b3991b298` |
| `dist/decard-client-linux-1.0.7.tar.gz` | 46 047 392 | `ccc60e5d13b3a59525cdcaf17289f23a43dfbc212b34e5e508ec57131f84763a` |

Повторная сборка из корня репозитория:

```bash
python install/build_release.py
sha256sum dist/decard-server-1.0.7.tar.gz \
  dist/decard-client-windows-1.0.7.zip \
  dist/decard-client-linux-1.0.7.tar.gz
```

Серверный архив содержит сервер, классический клиент, каталог и настройки прогрессии,
автономные wheels, `install.sh` и unit-файл. В частности, включены
`data/progression.json`, `server/progression_store.py`, `client/index.html`,
`client/progression.js` и `client/progression.css`.

## 3. Требования к серверу

- Linux x86_64 с systemd.
- CPython 3.10–3.14 и модуль `venv`; системные Python-пакеты устанавливаются заранее.
- Открытый TCP-порт 8765 либо другой выбранный порт.
- SSH-доступ и sudo для установки в `/opt/decard` и регистрации службы.

Доступ к интернету и PyPI во время установки не нужен. `pip` вызывается с
`--no-index --find-links=.../vendor`; сетевого fallback нет. В архиве лежат wheels
`websockets` для CPython 3.10–3.14 на Linux x86_64. Для другой архитектуры нужен
отдельно собранный набор wheels.

## 4. Распаковка без sudo

Скопируйте `decard-server-1.0.7.tar.gz` в домашний каталог сервера, затем:

```bash
mkdir -p "$HOME/decard-release-1.0.7"
tar -xzf "$HOME/decard-server-1.0.7.tar.gz" \
  -C "$HOME/decard-release-1.0.7"
cd "$HOME/decard-release-1.0.7/decard-server"
sha256sum "$HOME/decard-server-1.0.7.tar.gz"
```

Сверьте SHA-256 с таблицей выше. `sudo` для распаковки в собственный домашний
каталог не требуется; он нужен только следующему шагу установки службы.

## 5. Резервная копия перед обновлением

Установщик сам останавливает существующую службу и копирует `db`, `data/audit` и
`data/matches` в `/opt/decard/backups/<дата-время>-<pid>/`. Дополнительно рекомендуется
сделать ручную копию до запуска обновления:

```bash
sudo systemctl stop decard
stamp="$(date +%Y%m%d-%H%M%S)"
backup="/opt/decard/backups/manual-$stamp"
sudo install -d "$backup"
for d in db data/audit data/matches; do
  if [ -e "/opt/decard/$d" ]; then
    sudo install -d "$backup/$(dirname "$d")"
    sudo cp -a "/opt/decard/$d" "$backup/$(dirname "$d")/"
  fi
done
printf 'Ручная копия: %s\n' "$backup"
```

Не запускайте копирование живой SQLite без остановки службы. Не удаляйте прежнюю
копию до проверки аккаунтов, рейтингов, истории и продолжения матчей после обновления.

## 6. Чистая установка или обновление

Из распакованного каталога:

```bash
cd "$HOME/decard-release-1.0.7/decard-server"
sudo bash install.sh          # порт 8765
# sudo bash install.sh 9000   # альтернативный порт
```

Скрипт:

1. находит Python 3.10+ и создаёт системного пользователя `decard`;
2. останавливает существующий `decard.service` и сохраняет данные в backup;
3. заменяет `server`, `client`, `game_core`, `simulator`, `scanner` и файлы данных,
   не удаляя рабочие `db`, `data/audit`, `data/matches`;
4. создаёт `/opt/decard/.venv` и ставит зависимости только из локальных wheels;
5. регистрирует и запускает `decard.service`, при наличии ufw открывает выбранный порт.

Повторный запуск из нового архива является штатным обновлением. Отдельный
`systemctl restart` после успешного установщика не обязателен: служба уже запущена.

## 7. Включение прогрессии

Без явного флага сервер сохраняет прежнее поведение, а новый клиент использует
совместимый fallback. Для включения выполните:

```bash
sudo systemctl edit decard
```

Добавьте в открывшийся override:

```ini
[Service]
Environment=DECARD_PROGRESSION=1
```

Затем:

```bash
sudo systemctl daemon-reload
sudo systemctl restart decard
```

Принимаются значения `1`, `true`, `yes`, `on`; рекомендуемое значение — `1`.
Миграции выполняются сервером идемпотентно. Старые аккаунты и Elo сохраняются,
новые сезонные поля не перезаписывают прежнюю статистику.

Для малой аудитории симуляция подтвердила поддержку
`matchmaking.repeat_pair_limit = 0`: отключается только запрет повторных пар,
Elo-окна и правила исходов сохраняются. Production-конфиг во время приёмки не менялся.

## 8. Проверка после установки

```bash
systemctl status decard --no-pager
sudo journalctl -u decard -n 200 --no-pager
cd /opt/decard
sudo .venv/bin/python -c "import sqlite3; c=sqlite3.connect('file:/opt/decard/db/agentcards.db?mode=ro', uri=True); print(c.execute('PRAGMA integrity_check').fetchone()[0])"
sudo .venv/bin/python -m server.alpha_stats --limit 20
```

Ожидаемый результат integrity check — `ok`. Дополнительно проверьте:

- вход старого аккаунта и сохранение его рейтинга/матчей;
- регистрацию нового аккаунта;
- старый и новый WS-клиент, reconnect и отсутствие повторного начисления итога;
- один PvP-матч и один бот-матч, затем историю и профиль;
- при включённой прогрессии — только одно уведомление и одну запись каждой награды;
- продолжение незавершённого матча после контролируемого перезапуска.

Статистика только читает БД. Пароли, токены и IP-адреса в её служебных таблицах
не сохраняются. Подробности — в `install/server/README.md` внутри архива.

## 9. Проверка backup и откат

Сначала восстановите выбранный backup **в отдельный файл**, не перезаписывая живую БД:

```bash
sudo install -d -m 700 /opt/decard/db.restore
sudo cp -a /opt/decard/backups/<проверенный-backup>/db/agentcards.db \
  /opt/decard/db.restore/agentcards.db
sudo /opt/decard/.venv/bin/python -c "import sqlite3; c=sqlite3.connect('file:/opt/decard/db.restore/agentcards.db?mode=ro', uri=True); print(c.execute('PRAGMA integrity_check').fetchone()[0])"
```

Только после `ok` и сверки содержимого допустим откат:

1. распакуйте прежний проверенный серверный архив и запустите его `sudo bash install.sh`;
2. остановите службу `sudo systemctl stop decard`;
3. сохраните текущую БД в новый каталог `/opt/decard/backups/before-rollback-<дата>/`;
4. скопируйте уже проверенный `/opt/decard/db.restore/agentcards.db` в
   `/opt/decard/db/agentcards.db`, назначьте владельца `decard:decard`;
5. запустите службу и повторите проверки из раздела 8.

Не удаляйте БД, созданную новой версией, до завершения проверки отката. Откат на
отдельном экземпляре файловой установки проверен автоматически; описанные команды
на реальном Linux-сервере 1.0.7 ещё не выполнялись.

## 10. Фактические результаты приёмки

### Регресс

| Проверка | Результат |
|---|---|
| `python -m unittest discover -s server/tests` | **165 тестов, OK**, 212,934 с |
| `python -m unittest discover -s game_core/tests` | **131 тест, OK, 1 skipped**, 8,770 с |
| Все `client/tests/*_test.js` | **16 файлов, OK** |
| `python tests/acceptance/stage10_acceptance.py` | **8/8 OK**, 5,454 с |
| Браузерная приёмка | **12 PNG**, 0 runtime exceptions, `layout_errors=[]` |
| Экипировка после перезапуска | `void_ascension_frame_flow`, инвентарь = 1, ошибок нет |

Skip в game_core относится к `test_dashboard_data.py`, если отсутствует
`data/balance_report.json`; это не скрытый отказ теста. Replay hash остался
`77575d1d61a767bba0f99e98471a9595ef613fca03fb4ab946c506e0bba98a75`.

Сквозные 8 сценариев проверили миграцию и повторную миграцию, новичка после четырёх
ничьих и победы, лимит бот-наград и локальный матч, порог 249→279, атомарный общий
финал, закрытие/новый сезон, старые и новые WS-клиенты, reconnect, дубликат Intent,
восстановление очереди, чистую установку и обновление настоящего архива, сохранение
БД/audit/matches и отдельное восстановление backup.

Отчёты:

- `artifacts/stage10/acceptance.json`;
- `artifacts/screenshots/stage09/browser-report.json`;
- `artifacts/screenshots/stage09/equipment-restart.json`.

### Экономика на 56 дней

Симуляция вызывает настоящий `progression_store.finalize_match`, использует сид
`20261221` и не подменяет начисления расчётом в тесте. Все **9/9** сценариев закрыли
шкалу 2200 очков:

- две тренировки ежедневно: уровни 8–10, шкала на день 45;
- четыре рейтинговые партии в пн/ср/пт: уровни 14–17, шкала на дни 26–31;
- десять рейтинговых партий ежедневно: уровни 47–50, шкала на дни 8–10.

Это сценарная проверка экономики при заданных допущениях, а не обещание темпа живых
игроков. Полные WR, очки, XP и дни восьми порогов:

- `artifacts/stage10/economy-56d.md`;
- `artifacts/stage10/economy-56d.json`.

### Matchmaking

Стресс-тест использует настоящие `Server._matchmaking_tick`, `_pair_mode` и durable
`progression_matches`. Матчи завершаются мгновенно, игроки сразу возвращаются в очередь;
поэтому это не прогноз реального времени ожидания.

| N | Limit | Подобрано | Среднее | p95 | Отказы repeat-limit |
|---:|---:|---:|---:|---:|---:|
| 4 | 3 | 75,0 % | 2,11 с | 2,50 с | 22,9 % |
| 4 | 0 | 91,7 % | 2,09 с | 2,00 с | 0 % |
| 20 | 3 / 0 | 98,3 % | 2,02–2,03 с | 2,00 с | 0 % |
| 100 | 3 / 0 | 100 % | 2,00 с | 2,00 с | 0 % |

Подробности по раундам и неподобранным запросам:

- `artifacts/stage10/matchmaking.md`;
- `artifacts/stage10/matchmaking.json`.

## 11. Повторяемые команды проверки

Из корня репозитория:

```bash
python -m unittest discover -s game_core/tests
python -m unittest discover -s server/tests
for f in client/tests/*_test.js; do node "$f" || exit 1; done
python tests/acceptance/stage10_acceptance.py
python tests/acceptance/economy_56d.py
python tests/acceptance/matchmaking_simulation.py
```

Браузерные снимки создаются `tests/acceptance/browser_capture.py` против изолированного
стенда `tests/acceptance/stage09_demo.py`; тестовые HTTP/WS-порты 7189/8875 не совпадают
с рабочим сервером 8765. После проверки все временные серверы останавливаются.

## 12. Основные изменённые компоненты

- настройки: `data/progression.json`, `server/progression_config.py`;
- атомарный финал и рейтинг: `server/progression_store.py`, `server/match_results.py`,
  `server/ranked.py`, `server/outcomes.py`, `server/ratings.py`;
- награды и факты: `server/rewards.py`, `server/progress_facts.py`,
  `server/achievements.py`;
- сезоны и профиль: `server/seasons.py`, `server/profile_service.py`;
- интеграция: `server/app.py`, `server/match.py`;
- классический клиент: `client/progression.js`, `client/progression.css`,
  `client/client.js`, `client/index.html`;
- ADR: `docs/adr/0009-progression-and-match-finalization.md`,
  `docs/adr/0005-authoritative-server-protocol.md`;
- выпуск: `install/build_release.py`, `install/server/install.sh`,
  `game_core/tests/test_release_archive.py`, `game_core/tests/test_server_install.py`;
- приёмка: `tests/acceptance/stage09_demo.py`, `browser_capture.py`,
  `stage10_acceptance.py`, `economy_56d.py`, `matchmaking_simulation.py`;
- журнал работ: `PROGRESS.md`.

Каталог карт, баланс, правила, RNG, GameState, Intent, сканер, звук и боевые анимации
в этой задаче не менялись. React не добавлялся.


## 13. Реальное обновление альфа-сервера

2026-12-21 альфа-сервер `186.246.61.123` обновлён с 1.0.3 до 1.0.7 штатным
`install.sh 8765` на Ubuntu с Python 3.10.12. Перед установкой служба остановлена,
создан полный архив `/root/decard-pre-1.0.7-20261221-191036.tar.gz`; SHA-256:
`934f902c7c261add389695b5b0f12f35e435872ff782a0207b550cbaa2ebdad4`.
Установщик дополнительно создал `/opt/decard/backups/20261221-191037-3189389`.

- `PRAGMA integrity_check` до и после обновления: `ok`.
- Зарегистрированных аккаунтов осталось 3, уникальных player_id — 6.
- `decard.service`: active + enabled; `/opt/decard/VERSION=1.0.7`.
- `/etc/systemd/system/decard.service.d/progression.conf` включает
  `DECARD_PROGRESSION=1`.
- `client/progression.js` и `data/progression.json` присутствуют в установленной копии.
- `server.tests.test_profile_protocol` и `server.tests.test_ws_integration` на сервере:
  **11/11 OK**, 1,390 с.
- Журнал подтверждает загрузку 257 карт и 7 generic-карт, прослушивание порта 8765.

Windows EXE дополнительно пересобран после этапа 09, чтобы не публиковать устаревший
клиент. Файлы `client.js`, `progression.js`, `progression.css` и `progression.json` в
PyInstaller-пакете побайтно совпали с исходниками. Собранный `Decard.exe` успешно
запущен на временном порту 7197: `/client/` отдал новые ресурсы, `/api/hosts` ответил;
тестовый процесс остановлен. Тест геометрии окна: **1/1 OK**.
