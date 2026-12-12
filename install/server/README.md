# Decard — развёртывание сервера для альфа-теста (Linux)

Авторитетный WebSocket-сервер для Windows/Linux-клиентов Decard.

## Требования

- Linux с systemd (Ubuntu 22.04 проверен реальным деплоем предшествующей версии).
- Python 3.10+ и `python3-venv`.
- Открытый TCP-порт 8765 или другой выбранный порт.
- SSH-доступ с sudo.

## Доставка кода

Из GitHub:
```bash
git clone <URL-репозитория> decard && cd decard
```

Из релизного архива:
```bash
scp dist/decard-server-1.0.0.tar.gz user@server:~/
ssh user@server
tar xzf decard-server-1.0.0.tar.gz && cd decard-server
```

## Установка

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
устанавливает зависимости в отдельное venv-окружение, регистрирует и запускает
`decard.service`, а при наличии ufw открывает выбранный TCP-порт.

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
  `systemctl restart decard`. Каталоги `db`, `audit` и `matches` сохраняются.
- Логи: `journalctl -u decard -n 200`.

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
