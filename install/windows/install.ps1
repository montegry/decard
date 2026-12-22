# Decard — установщик клиента Windows (альфа v1.0)
# Запуск: powershell -ExecutionPolicy Bypass -File install.ps1
# Ставит клиентского агента в %LOCALAPPDATA%\Decard и ярлык на рабочий стол.
# Автоматически находит агент-хосты (Kimi, OpenCode, Claude, Cursor, VS Code)
# и предлагает указать адрес игрового сервера.
# Параметры: -ServerAddr "host:port" — сервер без интерактивного вопроса.
param([string]$ServerAddr = "")
$ErrorActionPreference = "Stop"

$AppDir = Join-Path $env:LOCALAPPDATA "Decard"
$SrcDir = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
# если ставим из распакованного архива клиента — исходники лежат рядом со скриптом
if (Test-Path (Join-Path $PSScriptRoot "client_agent.py")) { $SrcDir = $PSScriptRoot }

Write-Host "Decard: установка клиента в $AppDir" -ForegroundColor Cyan

# --- определение агент-хостов (колоды строятся из их инструментов) ---
$hostChecks = @(
    @{ Name = "Kimi"; Path = (Join-Path $env:APPDATA "kimi-desktop") },
    @{ Name = "OpenCode"; Path = (Join-Path $env:USERPROFILE ".config\opencode") },
    @{ Name = "Claude"; Path = (Join-Path $env:USERPROFILE ".claude.json") },
    @{ Name = "Claude"; Path = (Join-Path $env:APPDATA "Claude\claude_desktop_config.json") },
    @{ Name = "Cursor"; Path = (Join-Path $env:USERPROFILE ".cursor\mcp.json") },
    @{ Name = "VS Code"; Path = (Join-Path $env:USERPROFILE ".vscode\mcp.json") }
)
$foundHosts = @($hostChecks | Where-Object { Test-Path $_.Path } |
                ForEach-Object { $_.Name } | Select-Object -Unique)
if ($foundHosts.Count) {
    Write-Host ("Найдены агент-хосты: " + ($foundHosts -join ", ") +
                " — их инструменты станут вашими колодами") -ForegroundColor Green
} else {
    Write-Host "Поддерживаемые агент-хосты не найдены — колода соберётся" -ForegroundColor Yellow
    Write-Host "из общего стека карт; установите хост и обновите колоду позже." -ForegroundColor Yellow
}

# --- адрес игрового сервера ---
if (-not $ServerAddr) {
    $ServerAddr = Read-Host "Адрес игрового сервера host:port (Enter — указать на экране входа)"
}

# --- Python 3.11+ ---
$py = $null
foreach ($cmd in @("py -3.12", "py -3.11", "py -3", "python")) {
    $exe, $arg = $cmd.Split(" ", 2)
    try {
        $ver = & $exe $arg -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
        if ($ver -and [version]$ver -ge [version]"3.11") { $py = $cmd; break }
    } catch {}
}
if (-not $py) {
    Write-Host "Нужен Python 3.11+ (https://www.python.org/downloads/)" -ForegroundColor Red
    exit 1
}
Write-Host "Python: $py ($ver)"

# --- копирование ---
$dirs = @("client", "data", "game_core", "scanner")
New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
foreach ($d in $dirs) {
    $src = Join-Path $SrcDir $d
    if (-not (Test-Path $src)) { Write-Host "Не найдено: $src" -ForegroundColor Red; exit 1 }
    Copy-Item -Recurse -Force $src $AppDir
}
Copy-Item -Force (Join-Path $SrcDir "client_agent.py") $AppDir
Copy-Item -Force (Join-Path $SrcDir "client_diagnostics.py") $AppDir
Copy-Item -Force (Join-Path $SrcDir "client_update.py") $AppDir
Copy-Item -Force (Join-Path $SrcDir "log_support.py") $AppDir
Copy-Item -Force (Join-Path $SrcDir "VERSION") $AppDir
New-Item -ItemType Directory -Force -Path (Join-Path $AppDir "db") | Out-Null
$legacyDb = Join-Path $env:LOCALAPPDATA "AgentCards\db\agentcards.db"
$currentDb = Join-Path $AppDir "db\agentcards.db"
if ((Test-Path $legacyDb) -and (-not (Test-Path $currentDb))) {
    Copy-Item -Force $legacyDb $currentDb
}

# --- лаунчер (сервер задан при установке — пробрасываем в агент) ---
$serverArg = ""
if ($ServerAddr) { $serverArg = " --server $ServerAddr" }
$launcher = Join-Path $AppDir "Decard.bat"
@"
@echo off
cd /d "$AppDir"
start "Decard" $py client_agent.py --port 7100$serverArg
timeout /t 3 >nul
rem агент мог выбрать соседний порт (7100 занят превью) — читаем фактический
if exist db\client_agent.port (
  set /p ACP=<db\client_agent.port
) else (
  set ACP=7100
)
start http://localhost:%ACP%/
"@ | Set-Content -Encoding ASCII $launcher

$diagnosticsLauncher = Join-Path $AppDir "Decard-Diagnostics.bat"
@"
@echo off
cd /d "$AppDir"
$py client_agent.py --diagnostics
explorer "%USERPROFILE%\Decard-Diagnostics"
"@ | Set-Content -Encoding ASCII $diagnosticsLauncher

# --- ярлык на рабочий стол ---
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut("$env:USERPROFILE\Desktop\Decard.lnk")
$lnk.TargetPath = $launcher
$lnk.WorkingDirectory = $AppDir
$lnk.Description = "Decard — карточная игра из вашего ИИ-окружения"
$lnk.Save()

Write-Host ""
Write-Host "Готово! Ярлык 'Decard' на рабочем столе." -ForegroundColor Green
if ($ServerAddr) { Write-Host "Игровой сервер: $ServerAddr" }
Write-Host "Колоду можно сменить в лобби, сервер — на экране входа после выхода из аккаунта."
Write-Host "Удаление: uninstall.ps1"
