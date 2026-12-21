# -*- coding: utf-8 -*-
"""Headless Chrome приёмка этапа 09 через CDP, без внешних npm/pip-пакетов."""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[2]
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
PASSWORD = "stage09-test"


class CDP:
    def __init__(self, ws):
        self.ws = ws
        self.sequence = 0
        self.exceptions = []

    async def call(self, method, params=None):
        self.sequence += 1
        request_id = self.sequence
        await self.ws.send(json.dumps({"id": request_id, "method": method, "params": params or {}}))
        while True:
            message = json.loads(await self.ws.recv())
            if message.get("method") == "Runtime.exceptionThrown":
                self.exceptions.append(message.get("params", {}))
            if message.get("id") == request_id:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message.get("result", {})

    async def evaluate(self, expression):
        response = await self.call("Runtime.evaluate", {
            "expression": expression, "returnByValue": True, "awaitPromise": True,
            "userGesture": True})
        if "exceptionDetails" in response:
            raise RuntimeError(json.dumps(response["exceptionDetails"], ensure_ascii=False)[:2000])
        return response.get("result", {}).get("value")

    async def wait(self, expression, timeout=20):
        deadline = time.monotonic() + timeout
        last_error = None
        while time.monotonic() < deadline:
            try:
                if await self.evaluate(expression):
                    return
            except Exception as exc:  # документ может перезагружаться
                last_error = exc
            await asyncio.sleep(0.1)
        raise TimeoutError(f"{expression}; last_error={last_error}")

    async def viewport(self, width, height):
        await self.call("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": 1, "mobile": False,
            "screenWidth": width, "screenHeight": height})
        await self.evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")

    async def navigate(self, url):
        await self.call("Page.navigate", {"url": url})
        await self.wait("document.readyState === 'complete' && !!document.getElementById('authForm')")

    async def capture(self, path):
        await self.evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        result = await self.call("Page.captureScreenshot", {
            "format": "png", "fromSurface": True, "captureBeyondViewport": False})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(result["data"]))

    async def layout(self, name):
        value = await self.evaluate(r"""(() => {
          const bad = [...document.querySelectorAll('body *')].filter(el => {
            const r = el.getBoundingClientRect(), s = getComputedStyle(el);
            return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' &&
              (r.left < -1 || r.right > innerWidth + 1);
          }).slice(0, 12).map(el => ({id:el.id, cls:el.className,
            left:Math.round(el.getBoundingClientRect().left), right:Math.round(el.getBoundingClientRect().right)}));
          const actions = ['btnAgain','btnLobby'].filter(id => !document.getElementById(id).hidden)
            .map(id => { const r = document.getElementById(id).getBoundingClientRect();
              return {id, top:r.top, bottom:r.bottom, visible:r.top >= 0 && r.bottom <= innerHeight}; });
          const resultCard = document.querySelector('.result-card');
          const tabs = document.querySelector('.profile-tabs');
          return {width:innerWidth, height:innerHeight, scrollWidth:document.documentElement.scrollWidth,
            bodyWidth:document.body.scrollWidth, overflowing:bad, resultActions:actions,
            resultCard: !document.getElementById('overlay').hidden && resultCard ? {
              clientWidth:resultCard.clientWidth, scrollWidth:resultCard.scrollWidth} : null,
            profileTabs: !document.getElementById('profile').hidden && tabs ? {
              clientWidth:tabs.clientWidth, scrollWidth:tabs.scrollWidth} : null,
            ratingPoints:[...document.querySelectorAll('.rating-point')].map(el => {
              const r = el.getBoundingClientRect(); return {width:r.width, height:r.height}; })};
        })()""")
        return {"name": name, **(value or {})}


async def login(cdp, url, player):
    await cdp.evaluate("localStorage.removeItem('agentcards'); true")
    await cdp.navigate(url)
    await cdp.evaluate(f"""(() => {{
      document.getElementById('authLogin').value = {json.dumps(player)};
      document.getElementById('authPassword').value = {json.dumps(PASSWORD)};
      document.getElementById('authForm').requestSubmit(); return true;
    }})()""")
    await cdp.wait(f"typeof session !== 'undefined' && session && session.playerId === {json.dumps(player)} && !document.getElementById('lobby').hidden")
    await cdp.wait("typeof serverCapabilities !== 'undefined' && serverCapabilities.includes('progression_v1')")


async def run(args):
    import tempfile

    runtime = Path(args.runtime).resolve()
    output = Path(args.output).resolve()
    runtime.mkdir(parents=True, exist_ok=True)
    # Свежий профиль исключает устаревший DevToolsActivePort после аварийного завершения.
    profile_temp = tempfile.TemporaryDirectory(prefix="chrome-capture-", dir=runtime)
    profile = Path(profile_temp.name)
    if not CHROME.is_file():
        raise SystemExit(f"Chrome не найден: {CHROME}")
    process = subprocess.Popen([
        str(CHROME), "--headless=new", "--disable-gpu", "--no-first-run",
        "--disable-background-networking", "--remote-debugging-port=0",
        f"--user-data-dir={profile}", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    report = {"url": args.url, "screenshots": [], "layouts": [], "checks": {}}
    try:
        port_file = profile / "DevToolsActivePort"
        deadline = time.monotonic() + 20
        while not port_file.exists() and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
        port = int(port_file.read_text(encoding="utf-8").splitlines()[0])
        deadline = time.monotonic() + 20
        targets = []
        while time.monotonic() < deadline:
            try:
                targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1))
                if any(item.get("type") == "page" for item in targets):
                    break
            except Exception:
                await asyncio.sleep(0.1)
        target = next(item for item in targets if item.get("type") == "page")
        async with websockets.connect(target["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws:
            cdp = CDP(ws)
            await cdp.call("Page.enable")
            await cdp.call("Runtime.enable")
            await cdp.viewport(1440, 1000)
            await cdp.navigate(args.url)

            if args.verify_equipment_only:
                await login(cdp, args.url, "ui_promotion")
                await cdp.wait("!document.getElementById('overlay').hidden")
                await cdp.evaluate("document.getElementById('btnLobby').click(); openProfile(); showProfileTab('inventory'); true")
                await cdp.wait("inventoryData && inventoryData.items.some(item => item.item_id === 'void_ascension_frame_flow' && item.equipped)")
                report["checks"]["equipment_after_restart"] = await cdp.evaluate(
                    "progressionProfile.equipment.avatar_frame")
                report["checks"]["inventory_count_after_restart"] = await cdp.evaluate(
                    "inventoryData.items.filter(item => item.item_id === 'void_ascension_frame_flow').length")
            else:
                # 1. Лобби новичка.
                await login(cdp, args.url, "ui_test")
                await cdp.wait("progressionProfile && progressionProfile.level && progressionProfile.level.level === 2")
                report["checks"]["lobby"] = await cdp.evaluate("({elo:lobbyProfileRating.textContent, level:lobbyProfileLevel.textContent, xp:lobbyProfileXp.textContent, wins:lobbyProfileWins.textContent, draws:lobbyProfileDraws.textContent})")
                await cdp.viewport(1440, 1500)
                await cdp.capture(output / "lobby-1440.png")
                report["screenshots"].append("lobby-1440.png")
                report["layouts"].append(await cdp.layout("lobby-1440"))
                await cdp.viewport(390, 1100)
                await cdp.evaluate("document.getElementById('lobbyProfileCard').scrollIntoView({block:'center'}); true")
                await cdp.capture(output / "lobby-390.png")
                report["screenshots"].append("lobby-390.png")
                report["layouts"].append(await cdp.layout("lobby-390"))

                # 2. Профиль с реальным графиком пяти игр.
                await cdp.evaluate("openProfile(); document.querySelector('.profile-scroll').scrollTop = 0; true")
                await cdp.wait("historyData.rows.length === 5 && document.querySelectorAll('#ratingChart .rating-point').length === 5")
                await cdp.viewport(1440, 1300)
                await cdp.capture(output / "profile-1440.png")
                report["screenshots"].append("profile-1440.png")
                report["layouts"].append(await cdp.layout("profile-1440"))
                await cdp.viewport(390, 1100)
                await cdp.evaluate("document.querySelector('.profile-scroll').scrollTop = 0; true")
                await cdp.capture(output / "profile-390.png")
                report["screenshots"].append("profile-390.png")
                report["layouts"].append(await cdp.layout("profile-390"))

                # 3. Повышение лиги и полученная сезонная рамка.
                await login(cdp, args.url, "ui_promotion")
                await cdp.wait("!document.getElementById('overlay').hidden && currentResult && currentResult.calculation_id === 'result:demo-promotion:ui_promotion'")
                await cdp.evaluate("completeResultSequence(); true")
                report["checks"]["promotion"] = await cdp.evaluate("({title:overlayMsg.textContent, lines:resultProgression.textContent, equipVisible:!btnResultEquip.hidden, seasonAfter:currentResult.season_points_after})")
                await cdp.viewport(1440, 1100)
                await cdp.capture(output / "promotion-1440.png")
                report["screenshots"].append("promotion-1440.png")
                report["layouts"].append(await cdp.layout("promotion-1440"))
                await cdp.viewport(390, 844)
                await cdp.capture(output / "promotion-390.png")
                report["screenshots"].append("promotion-390.png")
                report["layouts"].append(await cdp.layout("promotion-390"))
                await cdp.evaluate("document.getElementById('btnResultEquip').click(); true")
                await cdp.wait("progressionProfile && progressionProfile.equipment && progressionProfile.equipment.avatar_frame === 'void_ascension_frame_flow'")
                report["checks"]["equipment_before_restart"] = await cdp.evaluate("progressionProfile.equipment.avatar_frame")

                # 4. Поражение: XP и ближайшая цель видны вместе с действиями.
                await login(cdp, args.url, "ui_loss")
                await cdp.wait("!document.getElementById('overlay').hidden && currentResult && currentResult.calculation_id === 'result:demo-loss:ui_loss'")
                await cdp.evaluate("completeResultSequence(); true")
                report["checks"]["loss"] = await cdp.evaluate("({title:overlayMsg.textContent, lines:resultProgression.textContent, seasonAfter:currentResult.season_points_after})")
                await cdp.viewport(1440, 1000)
                await cdp.capture(output / "loss-1440.png")
                report["screenshots"].append("loss-1440.png")
                report["layouts"].append(await cdp.layout("loss-1440"))
                await cdp.viewport(390, 844)
                await cdp.capture(output / "loss-390.png")
                report["screenshots"].append("loss-390.png")
                report["layouts"].append(await cdp.layout("loss-390"))

                # 5. Пустой результат поиска таблицы, без вымышленных имён.
                await login(cdp, args.url, "ui_empty")
                await cdp.evaluate("openSeason(); true")
                await cdp.wait("seasonData && seasonData.season")
                await cdp.evaluate("document.getElementById('leaderboardQuery').value = 'Нет такого игрока'; requestLeaderboard(); true")
                await cdp.wait("document.getElementById('leaderboardStatus').textContent.includes('пока нет')")
                await cdp.viewport(1440, 1250)
                await cdp.evaluate("document.querySelector('.leaderboard-block').scrollIntoView({block:'start'}); true")
                await cdp.capture(output / "empty-leaderboard-1440.png")
                report["screenshots"].append("empty-leaderboard-1440.png")
                report["layouts"].append(await cdp.layout("empty-leaderboard-1440"))
                await cdp.viewport(390, 1000)
                await cdp.evaluate("document.querySelector('.leaderboard-block').scrollIntoView({block:'start'}); true")
                await cdp.capture(output / "empty-leaderboard-390.png")
                report["screenshots"].append("empty-leaderboard-390.png")
                report["layouts"].append(await cdp.layout("empty-leaderboard-390"))

                # 6. Пустой заработанный инвентарь: только четыре стандартных предмета.
                await cdp.evaluate("closeSeason(); openProfile(); showProfileTab('inventory'); true")
                await cdp.wait("inventoryData && inventoryData.items.length === 4 && !!document.querySelector('.inventory-empty')")
                report["checks"]["empty_inventory"] = await cdp.evaluate("({items:inventoryData.items.length, allDefault:inventoryData.items.every(item => item.source === 'default'), message:document.querySelector('.inventory-empty').textContent})")
                await cdp.viewport(1440, 1000)
                await cdp.capture(output / "inventory-empty-1440.png")
                report["screenshots"].append("inventory-empty-1440.png")
                report["layouts"].append(await cdp.layout("inventory-empty-1440"))
                await cdp.viewport(390, 1100)
                await cdp.capture(output / "inventory-empty-390.png")
                report["screenshots"].append("inventory-empty-390.png")
                report["layouts"].append(await cdp.layout("inventory-empty-390"))

            layout_errors = []
            for layout in report["layouts"]:
                name = layout["name"]
                if layout["scrollWidth"] > layout["width"] + 1:
                    layout_errors.append(f"{name}: горизонтальный overflow документа")
                for key in ("resultCard", "profileTabs"):
                    box = layout.get(key)
                    if box and box["scrollWidth"] > box["clientWidth"] + 1:
                        layout_errors.append(f"{name}: горизонтальный overflow {key}")
                if layout.get("resultCard") and any(not item["visible"] for item in layout["resultActions"]):
                    layout_errors.append(f"{name}: действия результата вне viewport")
                if any(abs(point["width"] - point["height"]) > 1 for point in layout.get("ratingPoints", [])):
                    layout_errors.append(f"{name}: точки рейтинга не круглые")
            report["checks"]["layout_errors"] = layout_errors
            report["runtime_exceptions"] = cdp.exceptions
        filename = "equipment-restart.json" if args.verify_equipment_only else "browser-report.json"
        report_path = output / filename
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"report": str(report_path), "screenshots": len(report["screenshots"]),
                          "checks": report["checks"], "runtime_exceptions": len(report["runtime_exceptions"])},
                         ensure_ascii=False, indent=2))
        if report["checks"].get("layout_errors") or report["runtime_exceptions"]:
            raise AssertionError("Браузерная приёмка не пройдена; подробности в JSON-отчёте")
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        profile_temp.cleanup()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:7189/client/?ws=8875")
    parser.add_argument("--runtime", default=str(ROOT / "artifacts" / "stage09" / "runtime"))
    parser.add_argument("--output", default=str(ROOT / "artifacts" / "screenshots" / "stage09"))
    parser.add_argument("--verify-equipment-only", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
