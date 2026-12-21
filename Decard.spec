# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_all


def release_data(source, destination):
    """Не упаковывать локальные матчи, аудит и runtime-данные разработчика."""
    path = Path(source)
    if set(path.parts) & {"audit", "matches", "__pycache__"}:
        return False
    if path.suffix in {".db", ".log", ".ndjson", ".pyc"} or ".bak" in path.name:
        return False
    return True


datas = [('client', 'client'), ('data', 'data'), ('VERSION', '.'),
         ('scanner/_vendor/PyYAML-LICENSE.txt', 'scanner/_vendor')]
datas = [(source, destination) for source, destination in datas
         if release_data(source, destination)]
# scanner._vendor.yaml подключается статическим импортом из scanner.parsers;
# платформенный libyaml не требуется, используется чистый Python fallback.
binaries = []
hiddenimports = []
tmp_ret = collect_all('webview')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('pythonnet')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('clr_loader')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['desktop_app.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# Analysis раскрывает каталоги в отдельные файлы: фильтр применяется повторно
# к итоговому TOC, чтобы data/audit и data/matches не попали в onedir.
a.datas = [(destination, source, kind) for destination, source, kind in a.datas
           if release_data(source, destination)]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Decard',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['install/windows/decard.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Decard',
)
