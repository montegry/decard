# -*- coding: utf-8 -*-
"""Проверка стабильных релизов Decard на GitHub и обновление Windows.

Сетевой адрес репозитория фиксирован в коде: клиент не может передать URL
загрузки. Проверка и установка выполняются только по явным действиям UI.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API_URL = "https://api.github.com/repos/montegry/decard/releases/latest"
RELEASE_ROOT = "https://github.com/montegry/decard/releases"
USER_AGENT = "Decard-Client-Updater/1"
MAX_RELEASE_BYTES = 2 * 1024 * 1024
MAX_INSTALLER_BYTES = 512 * 1024 * 1024
_VERSION_RE = re.compile(
    r"^v?(?P<release>\d+(?:\.\d+){0,3})"
    r"(?:(?P<pre>a|b|rc)(?P<pre_n>\d*))?$", re.IGNORECASE)


class UpdateError(RuntimeError):
    """Безопасное для отображения описание ошибки обновления."""


@dataclass(frozen=True)
class UpdateInfo:
    current: str
    latest: str
    status: str
    update_available: bool
    release_url: str
    platform: str
    asset_name: str = ""
    asset_url: str = ""
    asset_size: int = 0
    sha256: str = ""
    can_install: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


def _version_key(value: str) -> tuple:
    match = _VERSION_RE.fullmatch(value.strip())
    if not match:
        raise UpdateError("GitHub вернул некорректный номер версии")
    release = tuple(int(part) for part in match.group("release").split("."))
    release = (release + (0, 0, 0, 0))[:4]
    pre = (match.group("pre") or "").lower()
    # Стабильный релиз новее любого prerelease той же версии.
    pre_rank = 3 if not pre else {"a": 0, "b": 1, "rc": 2}[pre]
    return release, pre_rank, int(match.group("pre_n") or 0)


def _read_limited(response, limit: int) -> bytes:
    data = response.read(limit + 1)
    if len(data) > limit:
        raise UpdateError("Ответ GitHub превышает допустимый размер")
    return data


def _request(url: str, opener, timeout: float):
    request = Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        return opener(request, timeout=timeout)
    except HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("На GitHub пока нет опубликованного стабильного релиза") from exc
        if exc.code == 403:
            raise UpdateError("GitHub временно ограничил проверку; попробуйте позже") from exc
        raise UpdateError(f"GitHub ответил ошибкой HTTP {exc.code}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise UpdateError("Не удалось связаться с GitHub; проверьте сеть") from exc


def _asset_name(version: str, platform_name: str) -> str:
    if platform_name == "win32":
        return f"Decard-Setup-{version}.exe"
    if platform_name.startswith("linux"):
        return f"decard-client-linux-{version}.tar.gz"
    return ""


def check_for_update(current_version: str | None = None,
                     platform_name: str | None = None,
                     opener=urlopen, timeout: float = 8.0) -> UpdateInfo:
    """Прочитать последний стабильный релиз; файлы здесь не загружаются."""
    if current_version is None:
        current_version = (Path(__file__).resolve().parent / "VERSION").read_text(
            encoding="utf-8").strip()
    current_key = _version_key(current_version)
    platform_name = platform_name or sys.platform
    with _request(API_URL, opener, timeout) as response:
        final_url = response.geturl() if hasattr(response, "geturl") else API_URL
        if not final_url.startswith("https://"):
            raise UpdateError("GitHub перенаправил проверку на незащищённый адрес")
        try:
            payload = json.loads(_read_limited(response, MAX_RELEASE_BYTES))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise UpdateError("GitHub вернул некорректные данные релиза") from exc
    if not isinstance(payload, dict) or payload.get("draft") or payload.get("prerelease"):
        raise UpdateError("Ответ GitHub не содержит стабильного релиза")
    tag = payload.get("tag_name", "")
    latest_key = _version_key(tag)
    latest = tag[1:] if tag.lower().startswith("v") else tag
    release_url = f"{RELEASE_ROOT}/tag/{tag}"
    if latest_key <= current_key:
        status = "current" if latest_key == current_key else "newer_than_release"
        return UpdateInfo(current_version, latest, status, False, release_url,
                          platform_name)

    expected_name = _asset_name(latest, platform_name)
    assets = payload.get("assets")
    if not isinstance(assets, list):
        raise UpdateError("GitHub не вернул список файлов релиза")
    asset = next((item for item in assets if isinstance(item, dict)
                  and item.get("name") == expected_name), None)
    if not expected_name or asset is None:
        return UpdateInfo(current_version, latest, "update_available", True,
                          release_url, platform_name)
    expected_url = f"{RELEASE_ROOT}/download/{tag}/{expected_name}"
    if asset.get("browser_download_url") != expected_url:
        raise UpdateError("Файл релиза имеет неожиданный адрес загрузки")
    digest = asset.get("digest", "")
    sha256 = digest[7:] if isinstance(digest, str) and digest.startswith("sha256:") else ""
    if sha256 and not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise UpdateError("GitHub вернул некорректную контрольную сумму")
    size = asset.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_INSTALLER_BYTES:
        raise UpdateError("GitHub вернул недопустимый размер файла релиза")
    return UpdateInfo(current_version, latest, "update_available", True,
                      release_url, platform_name, expected_name, expected_url,
                      size, sha256, platform_name == "win32" and bool(sha256))


def download_installer(info: UpdateInfo, opener=urlopen, timeout: float = 30.0,
                       directory: Path | None = None, launcher=None) -> Path:
    """Скачать, проверить и только затем запустить Windows-установщик."""
    if not info.update_available or not info.can_install or not info.asset_name:
        raise UpdateError("Для этого клиента безопасная автоматическая установка недоступна")
    if info.platform != sys.platform and launcher is None:
        raise UpdateError("Windows-установщик можно запустить только в Windows")
    target_dir = directory or Path(tempfile.mkdtemp(prefix="decard-update-"))
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / info.asset_name
    partial = target_dir / (info.asset_name + ".part")
    digest = hashlib.sha256()
    size = 0
    try:
        with _request(info.asset_url, opener, timeout) as response:
            final_url = response.geturl() if hasattr(response, "geturl") else info.asset_url
            if not final_url.startswith("https://"):
                raise UpdateError("Загрузка перенаправлена на незащищённый адрес")
            with partial.open("xb") as output:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > info.asset_size or size > MAX_INSTALLER_BYTES:
                        raise UpdateError("Загруженный файл больше заявленного размера")
                    digest.update(chunk)
                    output.write(chunk)
        if size != info.asset_size:
            raise UpdateError("Размер загруженного установщика не совпадает с релизом")
        if not hmac.compare_digest(digest.hexdigest(), info.sha256):
            raise UpdateError("Контрольная сумма установщика не совпадает с GitHub")
        os.replace(partial, target)
    except Exception:
        partial.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        raise
    if launcher is None:
        launcher = lambda path: os.startfile(str(path))  # type: ignore[attr-defined]
    launcher(target)
    return target


def install_latest(opener=urlopen, launcher=None) -> dict:
    # Релиз проверяется заново: устаревший ответ предыдущей проверки не используется.
    info = check_for_update(opener=opener)
    path = download_installer(info, opener=opener, launcher=launcher)
    return {"ok": True, "version": info.latest, "installer_started": True,
            "filename": path.name}
