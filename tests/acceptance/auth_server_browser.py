# -*- coding: utf-8 -*-
"""Браузерная приёмка выбора сервера на экране входа/регистрации."""
from __future__ import annotations

import asyncio
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

from browser_capture import CHROME, CDP

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "artifacts" / "auth-server" / "runtime"
OUTPUT = ROOT / "artifacts" / "screenshots" / "auth-server"
PLAYER = "auth_browser"
PASSWORD = "auth-browser-test"


class AuthCDP(CDP):
    def __init__(self, ws):
        super().__init__(ws)
        self.console_errors = []
        self.network_errors = []

    async def call(self, method, params=None):
        self.sequence += 1
        request_id = self.sequence
        await self.ws.send(json.dumps({
            "id": request_id, "method": method, "params": params or {}}))
        while True:
            message = json.loads(await self.ws.recv())
            event = message.get("method")
            if event == "Runtime.exceptionThrown":
                self.exceptions.append(message.get("params", {}))
            elif event == "Runtime.consoleAPICalled":
                data = message.get("params", {})
                if data.get("type") == "error":
                    self.console_errors.append(data)
            elif event == "Network.responseReceived":
                response = message.get("params", {}).get("response", {})
                if response.get("status", 0) >= 400:
                    self.network_errors.append({
                        "status": response.get("status"), "url": response.get("url")})
            if message.get("id") == request_id:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message.get("result", {})


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_http(url: str, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Процесс завершился: {process.returncode}")
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status < 400:
                    return
        except OSError:
            time.sleep(0.2)
    raise TimeoutError(url)


def stop(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=8)


async def browser_run(ws_port: int, http_port: int) -> dict:
    profile_temp = tempfile.TemporaryDirectory(prefix="chrome-auth-", dir=RUNTIME)
    profile = Path(profile_temp.name)
    process = subprocess.Popen([
        str(CHROME), "--headless=new", "--disable-gpu", "--no-first-run",
        "--disable-background-networking", "--remote-debugging-port=0",
        f"--user-data-dir={profile}", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    report = {"checks": {}, "screenshots": [], "layouts": []}
    try:
        port_file = profile / "DevToolsActivePort"
        deadline = time.monotonic() + 20
        while not port_file.exists() and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
        debug_port = int(port_file.read_text(encoding="utf-8").splitlines()[0])
        targets = []
        while time.monotonic() < deadline:
            try:
                targets = json.load(urllib.request.urlopen(
                    f"http://127.0.0.1:{debug_port}/json/list", timeout=1))
                if any(item.get("type") == "page" for item in targets):
                    break
            except Exception:
                await asyncio.sleep(0.1)
        target = next(item for item in targets if item.get("type") == "page")
        async with websockets.connect(
            target["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024
        ) as socket_ws:
            cdp = AuthCDP(socket_ws)
            await cdp.call("Page.enable")
            await cdp.call("Runtime.enable")
            await cdp.call("Network.enable")
            url = f"http://127.0.0.1:{http_port}/client/"
            await cdp.viewport(1440, 1000)
            await cdp.navigate(url)
            await cdp.evaluate("localStorage.clear(); true")
            await cdp.navigate(url)
            await cdp.wait("document.getElementById('authServerSelect') && !document.getElementById('auth').hidden")
            await cdp.wait("typeof submitAuth === 'function' && authForm.onsubmit === submitAuth")
            report["checks"]["auth_boosty_link"] = await cdp.evaluate("""(() => {
              const a = document.getElementById('btnAuthBoosty');
              return Boolean(a && a.href === 'https://boosty.to/decardai?share=author_onboarding_link' &&
                a.target === '_blank' && a.rel.includes('noopener') && a.rel.includes('noreferrer') &&
                a.getBoundingClientRect().height >= 44);
            })()""")
            assert report["checks"]["auth_boosty_link"]

            # Неверная схема отклоняется до создания сетевого подключения.
            await cdp.evaluate(f"""(() => {{
              authServerSelect.value = 'custom'; authServerSelect.dispatchEvent(new Event('change'));
              authServerAddr.value = 'http://127.0.0.1:{ws_port}';
              authLogin.value = {json.dumps(PLAYER)}; authPassword.value = {json.dumps(PASSWORD)};
              authForm.requestSubmit(); return true;
            }})()""")
            await cdp.wait("authMsg.textContent.includes('Используйте') && !authBusy && ws === null")
            report["checks"]["invalid_scheme_rejected"] = True

            # Регистрация на явно указанном изолированном сервере.
            await cdp.evaluate(f"""(() => {{
              authRegisterTab.click(); authServerAddr.value = '127.0.0.1:{ws_port}';
              authPassword.value = {json.dumps(PASSWORD)}; authForm.requestSubmit(); return true;
            }})()""")
            await cdp.wait(f"session && session.playerId === {json.dumps(PLAYER)} && !lobby.hidden")
            report["checks"]["registered_on_entered_server"] = await cdp.evaluate(
                "localStorage.getItem('agentcards_server')")
            assert report["checks"]["registered_on_entered_server"] == f"ws://127.0.0.1:{ws_port}"
            report["checks"]["server_controls_removed_from_lobby"] = await cdp.evaluate(
                "!document.getElementById('serverSelect') && !document.getElementById('serverAddr')")
            report["checks"]["lobby_boosty_link"] = await cdp.evaluate("""(() => {
              const a = document.getElementById('btnLobbyBoosty');
              return Boolean(a && a.href === 'https://boosty.to/decardai?share=author_onboarding_link' &&
                a.target === '_blank' && a.rel.includes('noopener') && a.rel.includes('noreferrer') &&
                a.getBoundingClientRect().height >= 44 && !a.closest('.hero-actions'));
            })()""")
            assert report["checks"]["lobby_boosty_link"]
            await cdp.capture(OUTPUT / "boosty-lobby-1440.png")
            report["screenshots"].append("boosty-lobby-1440.png")
            report["layouts"].append(await cdp.layout("boosty-lobby-1440"))

            # Выход возвращает форму с сохранённым адресом; две ключевые ширины.
            await cdp.evaluate("btnLogout.click(); true")
            await cdp.wait("!auth.hidden && lobby.hidden")
            await cdp.capture(OUTPUT / "auth-custom-1440.png")
            report["screenshots"].append("auth-custom-1440.png")
            report["layouts"].append(await cdp.layout("auth-custom-1440"))
            await cdp.viewport(390, 844)
            await cdp.evaluate("authForm.scrollIntoView({block:'start'}); true")
            await cdp.capture(OUTPUT / "auth-custom-390.png")
            report["screenshots"].append("auth-custom-390.png")
            report["layouts"].append(await cdp.layout("auth-custom-390"))
            report["checks"]["mobile_targets"] = await cdp.evaluate("""(() => {
              const ids = ['authServerSelect', 'authServerAddr', 'authSubmit', 'btnAuthBoosty'];
              return ids.map(id => ({id, height:authServerSelect.ownerDocument.getElementById(id)
                .getBoundingClientRect().height}));
            })()""")
            assert all(item["height"] >= 44 for item in report["checks"]["mobile_targets"])

            # Холодная перезагрузка сохраняет выбор, затем тот же аккаунт входит.
            await cdp.viewport(1440, 1000)
            await cdp.navigate(url)
            await cdp.wait("!auth.hidden && authServerSelect.value === 'custom'")
            await cdp.wait("typeof submitAuth === 'function' && authForm.onsubmit === submitAuth")
            report["checks"]["address_after_reload"] = await cdp.evaluate("authServerAddr.value")
            assert report["checks"]["address_after_reload"] == f"ws://127.0.0.1:{ws_port}"
            await cdp.evaluate(f"""(() => {{
              authLogin.value = {json.dumps(PLAYER)}; authPassword.value = {json.dumps(PASSWORD)};
              authForm.requestSubmit(); return true;
            }})()""")
            await cdp.wait(f"session && session.playerId === {json.dumps(PLAYER)} && !lobby.hidden")
            report["checks"]["login_after_reload"] = True
            await cdp.viewport(390, 844)
            report["checks"]["mobile_lobby_boosty_height"] = await cdp.evaluate(
                "btnLobbyBoosty.getBoundingClientRect().height")
            assert report["checks"]["mobile_lobby_boosty_height"] >= 44
            await cdp.capture(OUTPUT / "boosty-lobby-390.png")
            report["screenshots"].append("boosty-lobby-390.png")
            report["layouts"].append(await cdp.layout("boosty-lobby-390"))

            layout_errors = []
            for layout in report["layouts"]:
                if layout["scrollWidth"] > layout["width"] + 1:
                    layout_errors.append(f"{layout['name']}: горизонтальный overflow")
                if layout["overflowing"]:
                    layout_errors.append(f"{layout['name']}: элементы за viewport")
            report["checks"]["layout_errors"] = layout_errors
            report["runtime_exceptions"] = cdp.exceptions
            report["console_errors"] = cdp.console_errors
            report["network_errors"] = cdp.network_errors
            assert not layout_errors, layout_errors
            assert not cdp.exceptions, cdp.exceptions
            assert not cdp.console_errors, cdp.console_errors
            assert not cdp.network_errors, cdp.network_errors
            report["status"] = "passed"
            return report
    finally:
        stop(process)
        profile_temp.cleanup()


def main() -> None:
    if not CHROME.is_file():
        raise SystemExit(f"Chrome не найден: {CHROME}")
    shutil.rmtree(RUNTIME, ignore_errors=True)
    RUNTIME.mkdir(parents=True, exist_ok=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    ws_port, http_port = free_port(), free_port()
    server_process = client_process = None
    server_log = (RUNTIME / "server.log").open("w", encoding="utf-8")
    client_log = (RUNTIME / "client.log").open("w", encoding="utf-8")
    report = None
    try:
        server_process = subprocess.Popen([
            sys.executable, "-m", "server.app", "--host", "127.0.0.1",
            "--port", str(ws_port), "--db", str(RUNTIME / "auth.db"),
            "--audit-dir", str(RUNTIME / "audit"),
            "--matches-dir", str(RUNTIME / "matches")],
            cwd=ROOT, stdout=server_log, stderr=subprocess.STDOUT)
        client_code = (
            "import client_agent,sys;from pathlib import Path;"
            "r=Path(sys.argv[1]);client_agent.DATA_DIR=r;"
            "client_agent.DB_PATH=r/'db'/'agentcards.db';"
            "h,p=client_agent.start_server(port=int(sys.argv[2]),scan=False);"
            "print(p,flush=True);h.serve_forever()")
        client_process = subprocess.Popen([
            sys.executable, "-c", client_code, str(RUNTIME / "client-data"), str(http_port)],
            cwd=ROOT, stdout=client_log, stderr=subprocess.STDOUT)
        wait_http(f"http://127.0.0.1:{http_port}/client/", client_process)
        # WS проверяется самой регистрацией, но ожидание TCP убирает гонку запуска.
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if server_process.poll() is not None:
                raise RuntimeError("WS-сервер завершился")
            try:
                with socket.create_connection(("127.0.0.1", ws_port), timeout=1):
                    break
            except OSError:
                time.sleep(0.2)
        else:
            raise TimeoutError("WS-сервер не запустился")
        report = asyncio.run(browser_run(ws_port, http_port))
        report["ws_port"] = ws_port
        report["http_port"] = http_port
    except Exception as exc:
        report = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
        raise
    finally:
        stop(client_process)
        stop(server_process)
        server_log.close()
        client_log.close()
        report_path = OUTPUT / "browser-report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
    print(json.dumps({"status": report["status"], "report": str(report_path),
                      "screenshots": report.get("screenshots", []),
                      "checks": report.get("checks", {})}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
