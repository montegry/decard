# Decard — развёртывание сервера для альфа-теста (Linux)

Авторитетный WebSocket-сервер для Windows/Linux-клиентов Decard.

## Требования

- Linux x86_64 с systemd (Ubuntu 22.04 проверен реальным деплоем предшествующей версии).
- CPython 3.10–3.14 с модулем venv; системные пакеты Python и `python3-venv`
  устанавливаются заранее средствами ОС.
- Открытый TCP-порт 8765 или другой выбранный порт.
- SSH-доступ с sudo.

## Доставка кода

Из GitHub:
```bash
git clone <URL-репозитория> decard && cd decard
```

Из релизного архива:
```bash
scp dist/decard-server-1.0.4.tar.gz user@server:~/
ssh user@server
sudo tar -xzf decard-server-1.0.4.tar.gz
sudo chown -R "$USER:$(id -gn)" decard-server
cd decard-server
```

В домашнем каталоге распаковка обычно работает и без первых двух `sudo`. Команды выше
также подходят для защищённого каталога и оставляют файлы во владении текущего
пользователя для следующих обновлений.

## Автономная установка

Из каталога Git-репозитория:
```bash
sudo bash install/server/install.sh          # порт 8765
sudo bash install/server/install.sh 9000     # другой порт
```

Из распакованного релизного архива:
```bash
sudo bash install.sh
```

Скрипт создаёт системного пользователя `decard`, копирует код в `/opt/decard`,
создаёт отдельное venv-окружение, регистрирует и запускает `decard.service`, а при
наличии ufw открывает выбранный TCP-порт.

Все необходимые Python wheels входят в архив. Установка выполняется pip с
`--no-index --find-links=.../vendor`; интернет и PyPI не используются, сетевого
fallback нет. Сборка содержит wheels `websockets` для CPython 3.10–3.14 на Linux x86_64.
Для другой архитектуры или реализации Python потребуется отдельный набор wheels.

## Проверка

```bash
systemctl status decard
journalctl -u decard -f
```

В лобби клиента выберите «Свой сервер…» и укажите `<ip-сервера>:8765`.
Для интернет-матча между двумя аккаунтами используйте «В очередь (PvP)».

## Данные и обновление

- БД рейтингов и аккаунтов: `/opt/decard/db/agentcards.db` (техническое имя
  сохранено для совместимости).
- Аудит: `/opt/decard/data/audit/`.
- Снапшоты незавершённых матчей: `/opt/decard/data/matches/`.
- Обновление: повторно запустить установщик из нового кода, затем
  `systemctl restart decard`. Каталоги `db`, `audit`, `matches` и `logs` сохраняются.
- Перед заменой кода установщик останавливает службу и копирует `db`, `audit` и
  `matches` в `/opt/decard/backups/<дата-время>-<pid>/`. После копирования служба
  регистрируется и запускается обновлённым unit-файлом.
- Файловые журналы: `/opt/decard/logs/server.log` и до пяти ротированных копий.
- Журнал systemd: `journalctl -u decard -n 200`.

## Статистика альфа-сервера

```bash
cd /opt/decard
sudo .venv/bin/python -m server.alpha_stats --limit 20
```

Явные пути к данным и JSON-вывод:

```bash
cd /opt/decard
sudo .venv/bin/python -m server.alpha_stats \
  --db /opt/decard/db/agentcards.db \
  --audit-dir /opt/decard/data/audit \
  --limit 20 --json
```

Отчёт показывает уникальных игроков и аккаунты, успешные входы с датой и временем,
завершённые PvP/бот-матчи, последних игроков и победителей. Новые записи SQLite
объединяются с прежним NDJSON-аудитом без двойного подсчёта. Отчёт только читает БД.

Число игроков и матчей доступно и за старую историю. Входы начинают записываться
после установки 1.0.3: прежние даты и количество входов восстановить нельзя. В служебных
таблицах хранятся только player_id, время, участники и победитель матча; пароли,
токены и IP-адреса не сохраняются.

## Диагностический архив

```bash
cd ~
sudo /opt/decard/.venv/bin/python /opt/decard/collect_server_diagnostics.py
```

Скрипт создаст `decard-server-diagnostics-YYYYMMDD-HHMMSS.zip` в текущем каталоге и при запуске через sudo назначит архив вызвавшему пользователю. В ZIP входят `logs/server.log*`, VERSION, сведения об ОС/Python, unit-файл, `systemctl status` и последние 1000 строк journal. БД, audit, matches, конфиги и переменные окружения не включаются.

Передайте ZIP разработчику вместе с примерным временем ошибки, шагами воспроизведения и логином игрока. Пароль не нужен. Журналы могут содержать IP-адреса, логины и локальные пути.

### Переход со старой службы AgentCards

Новая служба не переносит и не останавливает прежнюю автоматически. Перед
установкой Decard на том же сервере при необходимости сохраните старую БД:
```bash
sudo systemctl disable --now agentcards
sudo mkdir -p /opt/decard
sudo cp -a /opt/agentcards/db /opt/decard/
```
После этого запустите установку Decard. Старый каталог не удаляйте до проверки
аккаунтов, рейтингов и продолжения матчей.

## TLS для публичного сервера

Для `wss://` через nginx:
```nginx
location /ws {
    proxy_pass http://127.0.0.1:8765;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_read_timeout 3600s;
}
```
В unit-файле используйте `--host 127.0.0.1`, а в клиенте укажите
`wss://ваш-домен/ws`.

## Ограничения альфы

- Прямое подключение `ws://` не шифрует трафик и предназначено только для
  закрытой тестовой группы. Для публичного запуска нужны домен, TLS и `wss://`.
- Это альфа-версия: перед обновлением делайте резервную копию каталога `db`.
