#!/usr/bin/env bash
# Decard — установщик клиента Linux (альфа v1.0)
# Запуск: bash install.sh
# Ставит клиентского агента в ~/.local/share/decard и ярлык приложения.
set -euo pipefail

APP_DIR="$HOME/.local/share/decard"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# если ставим из распакованного архива клиента — исходники рядом со скриптом
if [ ! -f "$SRC_DIR/client_agent.py" ]; then
  SRC_DIR="$(cd "$SRC_DIR/../.." && pwd)"
fi

echo "Decard: установка клиента в $APP_DIR"

# --- Python 3.10+ ---
PY=""
for c in python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1; then
    v="$("$c" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
    if [ "$(printf '%s\n3.10\n' "$v" | sort -V | head -1)" = "3.10" ]; then PY="$c"; break; fi
  fi
done
if [ -z "$PY" ]; then
  echo "Нужен Python 3.10+ (apt install python3 / dnf install python3)" >&2
  exit 1
fi
echo "Python: $PY"

# --- копирование ---
mkdir -p "$APP_DIR/db"
LEGACY_DB="$HOME/.local/share/agentcards/db/agentcards.db"
if [ ! -f "$APP_DIR/db/agentcards.db" ] && [ -f "$LEGACY_DB" ]; then
  cp "$LEGACY_DB" "$APP_DIR/db/agentcards.db"
fi
for d in client data game_core scanner; do
  [ -d "$SRC_DIR/$d" ] || { echo "Не найдено: $SRC_DIR/$d" >&2; exit 1; }
  rm -rf "$APP_DIR/$d"
  cp -r "$SRC_DIR/$d" "$APP_DIR/"
done
cp "$SRC_DIR/client_agent.py" "$SRC_DIR/client_diagnostics.py" \
   "$SRC_DIR/client_update.py" "$SRC_DIR/log_support.py" "$SRC_DIR/VERSION" "$APP_DIR/"

# --- лаунчер ---
cat > "$APP_DIR/decard.sh" <<EOF
#!/usr/bin/env bash
cd "$APP_DIR"
if [ "\${1:-}" = "--diagnostics" ]; then
  exec $PY client_agent.py --diagnostics
fi
$PY client_agent.py --port 7100 &
sleep 2
xdg-open http://localhost:7100/ 2>/dev/null || true
wait
EOF
chmod +x "$APP_DIR/decard.sh"

# --- ярлык приложения ---
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/decard.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Decard
Comment=Карточная игра из вашего ИИ-окружения
Exec=$APP_DIR/decard.sh
Terminal=false
Categories=Game;
EOF

echo ""
echo "Готово! Запуск: $APP_DIR/decard.sh или из меню приложений."
echo "Адрес игрового сервера укажите на экране входа или регистрации."
