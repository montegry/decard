# Decard 1.0.10 — автономное развёртывание

Этот комплект предназначен для установки сервера и клиентов **без доступа к интернету,
GitHub и PyPI**. Перенесите ZIP на целевые машины через USB или локальную сеть,
распакуйте и сначала проверьте контрольные суммы.

## 1. Состав

```text
packages/Decard-Setup-1.0.10.exe             автономный клиент Windows 10/11
packages/decard-client-windows-1.0.10.zip    альтернативный клиент Windows
packages/decard-client-linux-1.0.10.tar.gz   клиент Linux
packages/decard-server-1.0.10.tar.gz         сервер Linux + все Python wheels
SHA256SUMS.txt                              контрольные суммы пакетов
MANIFEST.json                               машиночитаемый состав комплекта
verify.ps1 / verify.sh                      проверка пакетов
docs/RELEASE_NOTES.md                       изменения и проверки выпуска
```

В комплекте нет рабочих БД, аккаунтов, паролей, токенов, аудита, снапшотов матчей,
журналов разработчика или deploy-ключей. Существующие данные сервера при штатном
обновлении сохраняются.

## 2. Что подготовить до отключения интернета

### Linux-сервер

- Linux x86_64 с systemd.
- CPython 3.10–3.14 и модуль `venv`, установленные средствами ОС.
- sudo/root, открытый TCP-порт 8765 или другой выбранный порт.
- Команды `tar` и `sha256sum`; для распаковки внешнего ZIP достаточно Python.

Серверные wheels для CPython 3.10–3.14 на Linux x86_64 уже включены. Другая
архитектура процессора требует отдельно собранного набора wheels.

### Windows-клиент

- Windows 10/11 x64.
- Microsoft Edge WebView2 Runtime. Он входит в поддерживаемые Windows 10/11, но если
  был удалён, установите его заранее с отдельного носителя.

Для основного EXE Python, Node.js, pip и npm не нужны. Права администратора не нужны.

### Linux-клиент

- Linux с CPython 3.10+, графическим браузером и `xdg-open`.
- pip и дополнительные Python-пакеты не нужны; PyYAML уже встроен в клиентский архив.

Альтернативный Windows ZIP требует Python 3.11+; рекомендуемый EXE — нет.

## 3. Распаковка и проверка комплекта

### Windows

Распакуйте ZIP через «Извлечь всё» либо PowerShell:

```powershell
Expand-Archive .\decard-offline-kit-1.0.10.zip .\decard-offline
cd .\decard-offline\decard-offline-1.0.10
powershell -ExecutionPolicy Bypass -File .\verify.ps1
```

Ожидаемый результат: `OK` для каждого из четырёх пакетов и итоговое сообщение
`Все пакеты прошли проверку`.

### Linux

`unzip` не обязателен — используйте Python:

```bash
mkdir -p "$HOME/decard-offline"
python3 -m zipfile -e "$HOME/decard-offline-kit-1.0.10.zip" \
  "$HOME/decard-offline"
cd "$HOME/decard-offline/decard-offline-1.0.10"
bash verify.sh
```

Ожидаемый результат: `OK` для каждого пакета. Не продолжайте установку при
`FAILED` или несовпадении SHA-256.

## 4. Установка нового Linux-сервера

Из корня распакованного комплекта:

```bash
mkdir -p "$HOME/decard-server-install"
tar -xzf packages/decard-server-1.0.10.tar.gz \
  -C "$HOME/decard-server-install"
cd "$HOME/decard-server-install/decard-server"
sudo bash install.sh 8765
```

Распаковка в домашнем каталоге выполняется без sudo. sudo нужен только для `/opt`,
создания системного пользователя и регистрации службы. Установщик использует pip с
`--no-index` и локальным каталогом wheels; сетевого fallback нет.

Проверка:

```bash
systemctl status decard --no-pager
sudo journalctl -u decard -n 100 --no-pager
cd /opt/decard
sudo .venv/bin/python -c "import sqlite3; c=sqlite3.connect('file:/opt/decard/db/agentcards.db?mode=ro', uri=True); print(c.execute('PRAGMA integrity_check').fetchone()[0])"
hostname -I
```

Ожидаемый результат integrity check — `ok`. Игровой адрес для клиентов:
`<IP-сервера>:8765`.

## 5. Обновление существующего сервера

Сначала создайте собственную резервную копию. Установщик также сделает автоматическую,
но не заменяет независимую копию администратора.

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
printf 'Резервная копия: %s\n' "$backup"
```

Затем распакуйте серверный пакет, как в разделе 4, и выполните:

```bash
cd "$HOME/decard-server-install/decard-server"
sudo bash install.sh 8765
```

Установщик заменяет код сервера и клиента, сохраняет `db`, `data/audit`,
`data/matches` и `logs`, создаёт новый venv из локальных wheels и запускает службу.
После обновления повторите проверки из раздела 4 и войдите в существующий аккаунт.

## 6. Включение прогрессии

Для новых сезонных возможностей, уровней, достижений и серверного профиля:

```bash
sudo systemctl edit decard
```

Добавьте:

```ini
[Service]
Environment=DECARD_PROGRESSION=1
```

Примените:

```bash
sudo systemctl daemon-reload
sudo systemctl restart decard
systemctl show decard -p Environment --no-pager
```

Без этого override сервер сохраняет прежний режим совместимости. Миграции идемпотентны:
повторный запуск не должен менять уже перенесённые данные или дублировать награды.

## 7. Установка Windows-клиента

### Рекомендуемый EXE

1. Скопируйте `packages/Decard-Setup-1.0.10.exe` на компьютер игрока.
2. Запустите установщик; права администратора не требуются.
3. Откройте Decard через ярлык.
4. На экране входа или регистрации выберите **«Свой сервер…»** и укажите `<IP-сервера>:8765`.

Тихая установка в профиль текущего пользователя:

```powershell
.\packages\Decard-Setup-1.0.10.exe /VERYSILENT /CURRENTUSER
```

Windows SmartScreen может предупредить о неизвестном издателе: установщик не подписан.
Сверяйте SHA-256 перед запуском и используйте только комплект из доверенного источника.

### Альтернативный ZIP

Требуется Python 3.11+:

```powershell
Expand-Archive .\packages\decard-client-windows-1.0.10.zip .\client-win
cd .\client-win\decard
powershell -ExecutionPolicy Bypass -File .\install.ps1 -ServerAddr "192.168.1.50:8765"
```

Замените пример IP на адрес своего сервера.

## 8. Установка Linux-клиента

```bash
mkdir -p "$HOME/decard-client-install"
tar -xzf packages/decard-client-linux-1.0.10.tar.gz \
  -C "$HOME/decard-client-install"
cd "$HOME/decard-client-install/decard"
bash install.sh
~/.local/share/decard/decard.sh
```

На экране входа или регистрации выберите **«Свой сервер…»** и укажите `<IP-сервера>:8765`.
Интернет, pip и npm не используются.

## 9. Проверка локальной сети и PvP

1. Убедитесь, что клиенты могут обратиться к серверу по TCP 8765.
2. На двух клиентах зарегистрируйте разные аккаунты.
3. Выберите обнаруженную колоду или общий стек.
4. Нажмите **«В очередь (PvP)»** на обоих клиентах.
5. Дождитесь `match_found`, завершите матч и проверьте отсутствие повторной награды
   после reconnect.
6. Запустите отдельный матч против бота.

Если используется ufw, серверный установщик пытается открыть порт автоматически.
При другом firewall разрешите выбранный TCP-порт вручную. Между компьютерами нужна
локальная сеть, но не интернет.

Статистика сервера:

```bash
cd /opt/decard
sudo .venv/bin/python -m server.alpha_stats --limit 20
sudo .venv/bin/python -m server.alpha_stats --limit 20 --json
```

## 10. Backup и откат

Проверьте восстановление выбранной БД в отдельный файл, не перезаписывая живую:

```bash
sudo install -d -m 700 /opt/decard/db.restore
sudo cp -a /opt/decard/backups/<backup>/db/agentcards.db \
  /opt/decard/db.restore/agentcards.db
sudo /opt/decard/.venv/bin/python -c "import sqlite3; c=sqlite3.connect('file:/opt/decard/db.restore/agentcards.db?mode=ro', uri=True); print(c.execute('PRAGMA integrity_check').fetchone()[0])"
```

Только после `ok` и сверки содержимого выполняйте откат:

1. Остановите службу.
2. Сохраните текущую БД в новый backup.
3. Установите прежний проверенный код.
4. Замените БД уже проверенной копией и назначьте владельца `decard:decard`.
5. Запустите службу и проверьте аккаунты, рейтинги и историю.

Не удаляйте последнюю рабочую копию до завершения проверки отката.

## 11. Диагностика

```bash
systemctl status decard --no-pager
sudo journalctl -u decard -n 200 --no-pager
cd "$HOME"
sudo /opt/decard/.venv/bin/python /opt/decard/collect_server_diagnostics.py
```

На Windows нажмите **«Собрать логи для разработчика»** на экране входа/в лобби.
На Linux-клиенте выполните `~/.local/share/decard/decard.sh --diagnostics`.
Пароль передавать не нужно. Журналы могут содержать IP, логины и локальные пути.

## 12. Ограничения offline-режима

- AI-радио, проверка обновлений GitHub и загрузка новых описаний инструментов требуют
  сети и не нужны для установки или игры.
- Локальный плейлист изначально пуст; собственные музыкальные файлы добавляются вручную.
- Прямой `ws://` подходит только для доверенной LAN. Для открытого интернета нужны
  домен, TLS и `wss://`; их настройка не входит в автономный сценарий.
- Не запускайте несколько экземпляров сервера на одной рабочей БД.
