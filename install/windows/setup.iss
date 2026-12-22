; Decard — установщик Windows (альфа v1.0.10)
; Сборка: ISCC.exe install/windows/setup.iss
; Полный цикл: установка в %LOCALAPPDATA%\Programs\Decard,
; ярлыки (меню «Пуск» + рабочий стол), деинсталлятор. Без прав админа.

#define AppVersion "1.0.10"
#define GameServer "186.246.61.123:8765"

[Setup]
AppId={{A6E7C1D2-4F3B-4A5E-9C0D-1B2C3D4E5F60}
AppName=Decard
AppVersion={#AppVersion}
AppPublisher=Decard Team
DefaultDirName={localappdata}\Programs\Decard
DefaultGroupName=Decard
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=Decard-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Decard
SetupIconFile=decard.ico
UninstallDisplayIcon={app}\decard.ico

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
; собранное PyInstaller-приложение (exe + _internal с клиентом и данными)
Source: "..\..\dist_app\Decard\*"; DestDir: "{app}"; \
  Flags: ignoreversion recursesubdirs createallsubdirs
; иконка для ярлыков и апплета «Установка и удаление программ»
Source: "decard.ico"; DestDir: "{app}"; Flags: ignoreversion
; руководство по настройке сервера и клиентов в локальной сети
Source: "..\LAN.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Decard"; \
  Filename: "{app}\Decard.exe"; \
  Parameters: "--server {#GameServer}"; \
  IconFilename: "{app}\decard.ico"
Name: "{group}\Decard (свой сервер)"; \
  Filename: "{app}\Decard.exe"; \
  IconFilename: "{app}\decard.ico"
Name: "{group}\Decard (диагностика)"; \
  Filename: "{app}\Decard.exe"; \
  Parameters: "--diagnostics"; \
  IconFilename: "{app}\decard.ico"
Name: "{userdesktop}\Decard"; \
  Filename: "{app}\Decard.exe"; \
  Parameters: "--server {#GameServer}"; \
  IconFilename: "{app}\decard.ico"

[Run]
; предложить запустить сразу после установки
Filename: "{app}\Decard.exe"; \
  Parameters: "--server {#GameServer}"; \
  Description: "Запустить Decard"; \
  Flags: nowait postinstall skipifsilent
