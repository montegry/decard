#!/usr/bin/env bash
# Decard — установка игрового сервера на Linux (альфа v1.0)
# Запуск от root (или через sudo): sudo bash install.sh [PORT]
# Ставит сервер в /opt/decard, службу systemd decard.service.
set -euo pipefail

PORT="${1:-8765}"
APP_DIR="/opt/decard"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# если ставим из распакованного архива сервера — исходники рядом
if [ ! -d "$SRC_DIR/server" ]; then
  SRC_DIR="$(cd "$SRC_DIR/../.." && pwd)"
fi

[ "$(id -u)" = "0" ] || { echo "Запустите через sudo" >&2; exit 1; }

echo "Decard: установка сервера в $APP_DIR (порт $PORT)"

# --- Python 3.10+ (серверный код совместим с 3.10; проверено тестами) ---
PY=""
for c in python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1; then
    v="$("$c" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
    if [ "$(printf '%s\n3.10\n' "$v" | sort -V | head -1)" = "3.10" ]; then PY="$c"; break; fi
  fi
done
if [ -z "$PY" ]; then
  echo "Нужен Python 3.10+: apt install python3 python3-venv" >&2
  exit 1
fi
echo "Python: $PY"

# --- пользователь ---
id decard >/dev/null 2>&1 || useradd --system --no-create-home \
  --shell /usr/sbin/nologin decard

# --- файлы ---
mkdir -p "$APP_DIR"
for d in server game_core simulator data; do
  [ -d "$SRC_DIR/$d" ] || { echo "Не найдено: $SRC_DIR/$d" >&2; exit 1; }
  rm -rf "$APP_DIR/$d"
  cp -r "$SRC_DIR/$d" "$APP_DIR/"
done
for f in VERSION log_support.py collect_server_diagnostics.py; do
  [ -f "$SRC_DIR/$f" ] || { echo "Не найдено: $SRC_DIR/$f" >&2; exit 1; }
  cp "$SRC_DIR/$f" "$APP_DIR/"
done
mkdir -p "$APP_DIR/db" "$APP_DIR/data/audit" "$APP_DIR/data/matches" "$APP_DIR/logs"

# --- venv и зависимости ---
"$PY" -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --quiet --upgrade pip
REQ="$SRC_DIR/install/server/requirements-server.txt"
[ -f "$REQ" ] || REQ="$SRC_DIR/requirements-server.txt"
"$APP_DIR/.venv/bin/pip" install --quiet -r "$REQ" || \
"$APP_DIR/.venv/bin/pip" install --quiet websockets

chown -R decard:decard "$APP_DIR"

# --- systemd ---
UNIT_SRC="$SRC_DIR/install/server/decard.service"
[ -f "$UNIT_SRC" ] || UNIT_SRC="$SRC_DIR/decard.service"
sed "s|--port 8765|--port $PORT|" "$UNIT_SRC" > /etc/systemd/system/decard.service
systemctl daemon-reload
systemctl enable --now decard

# --- firewall (если есть ufw) ---
if command -v ufw >/dev/null 2>&1; then
  ufw allow "$PORT"/tcp || true
fi

echo ""
echo "Готово! Сервер: ws://$(hostname -I | awk '{print $1}'):$PORT"
echo "Проверка: systemctl status decard; journalctl -u decard -f"
