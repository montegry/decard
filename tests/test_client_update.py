# -*- coding: utf-8 -*-
"""Контракт безопасного обновления клиента без обращений к внешней сети."""
from __future__ import annotations

import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from client_update import (API_URL, UpdateError, UpdateInfo, check_for_update,
                           download_installer)

ROOT = Path(__file__).resolve().parents[1]


class Response(io.BytesIO):
    def __init__(self, body, url=API_URL):
        super().__init__(body)
        self._url = url

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class Router:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, request, timeout):
        self.calls.append((request.full_url, timeout))
        response = self.responses[request.full_url]
        if isinstance(response, Exception):
            raise response
        return Response(response, request.full_url)


def release(tag="v1.1.0", body=b"installer", digest=True, assets=None):
    version = tag[1:]
    name = f"Decard-Setup-{version}.exe"
    if assets is None:
        asset = {
            "name": name,
            "size": len(body),
            "browser_download_url":
                f"https://github.com/montegry/decard/releases/download/{tag}/{name}",
        }
        if digest:
            asset["digest"] = "sha256:" + hashlib.sha256(body).hexdigest()
        assets = [asset]
    return json.dumps({"tag_name": tag, "draft": False,
                       "prerelease": False, "assets": assets}).encode()


def info_for(body=b"installer", digest=None):
    return UpdateInfo("1.0.0", "1.1.0", "update_available", True,
                      "https://github.com/montegry/decard/releases/tag/v1.1.0",
                      "win32", "Decard-Setup-1.1.0.exe",
                      "https://github.com/montegry/decard/releases/download/v1.1.0/Decard-Setup-1.1.0.exe",
                      len(body), digest or hashlib.sha256(body).hexdigest(), True)


class UpdateTest(unittest.TestCase):
    def check(self, payload, current="1.0.0", platform="win32"):
        router = Router({API_URL: payload})
        result = check_for_update(current, platform, opener=router)
        return result, router

    def test_numeric_versions_and_no_downgrade(self):
        result, _ = self.check(release("v1.10.0"), current="1.9.9")
        self.assertTrue(result.update_available)
        result, _ = self.check(release("v1.0.1"), current="1.0.4")
        self.assertEqual(result.status, "newer_than_release")
        self.assertFalse(result.update_available)
        result, _ = self.check(release("v1.0.4"), current="1.0.4")
        self.assertEqual(result.status, "current")

    def test_prerelease_is_not_stable(self):
        with self.assertRaisesRegex(UpdateError, "стабильного"):
            self.check(release().replace(b'"prerelease": false', b'"prerelease": true'))

    def test_new_windows_release_has_verified_asset(self):
        result, router = self.check(release())
        self.assertEqual(result.asset_name, "Decard-Setup-1.1.0.exe")
        self.assertTrue(result.can_install)
        self.assertEqual(len(router.calls), 1)
        self.assertEqual(router.calls[0][0], API_URL)  # проверка ничего не скачивает

    def test_linux_release_is_manual(self):
        name = "decard-client-linux-1.1.0.tar.gz"
        assets = [{"name": name, "size": 10, "digest": "sha256:" + "a" * 64,
                   "browser_download_url":
                       "https://github.com/montegry/decard/releases/download/v1.1.0/" + name}]
        result, _ = self.check(release(assets=assets), platform="linux")
        self.assertTrue(result.update_available)
        self.assertFalse(result.can_install)

    def test_missing_asset_and_digest_disable_automatic_install(self):
        result, _ = self.check(release(assets=[]))
        self.assertTrue(result.update_available)
        self.assertFalse(result.can_install)
        result, _ = self.check(release(digest=False))
        self.assertFalse(result.can_install)
        with self.assertRaisesRegex(UpdateError, "недоступна"):
            download_installer(result, launcher=lambda path: None)

    def test_malformed_json_timeout_and_http_error(self):
        from urllib.error import HTTPError
        with self.assertRaisesRegex(UpdateError, "некорректные"):
            self.check(b"not json")
        with self.assertRaisesRegex(UpdateError, "связаться"):
            self.check(TimeoutError("timeout"))
        with self.assertRaisesRegex(UpdateError, "нет опубликованного"):
            self.check(HTTPError(API_URL, 404, "missing", {}, None))
        with self.assertRaisesRegex(UpdateError, "ограничил"):
            self.check(HTTPError(API_URL, 403, "limited", {}, None))

    def test_unexpected_asset_url_is_rejected(self):
        payload = json.loads(release())
        payload["assets"][0]["browser_download_url"] = "https://example.invalid/setup.exe"
        with self.assertRaisesRegex(UpdateError, "неожиданный адрес"):
            self.check(json.dumps(payload).encode())

    def test_valid_download_is_checked_before_launch(self):
        body = b"verified installer"
        update = info_for(body)
        router = Router({update.asset_url: body})
        launched = []
        with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
            path = download_installer(update, opener=router, directory=Path(tmp),
                                      launcher=launched.append)
            self.assertEqual(path.read_bytes(), body)
            self.assertEqual(launched, [path])
            self.assertFalse(Path(str(path) + ".part").exists())

    def test_checksum_mismatch_never_launches(self):
        update = info_for(b"actual", digest="0" * 64)
        router = Router({update.asset_url: b"actual"})
        launched = []
        with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
            with self.assertRaisesRegex(UpdateError, "Контрольная сумма"):
                download_installer(update, opener=router, directory=Path(tmp),
                                   launcher=launched.append)
            self.assertEqual(launched, [])
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_size_mismatch_never_launches(self):
        update = info_for(b"abc")
        router = Router({update.asset_url: b"abcd"})
        launched = []
        with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
            with self.assertRaisesRegex(UpdateError, "больше"):
                download_installer(update, opener=router, directory=Path(tmp),
                                   launcher=launched.append)
            self.assertEqual(launched, [])

    def test_https_downgrade_is_rejected(self):
        update = info_for()
        router = Router({update.asset_url: b"installer"})
        original = router.responses[update.asset_url]
        # Отдельный opener моделирует небезопасный конечный URL redirect.
        def redirected(request, timeout):
            return Response(original, "http://github.invalid/setup.exe")
        with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
            with self.assertRaisesRegex(UpdateError, "незащищённый"):
                download_installer(update, opener=redirected, directory=Path(tmp),
                                   launcher=lambda path: None)


if __name__ == "__main__":
    unittest.main()
