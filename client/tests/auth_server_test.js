/* Выбор игрового сервера до входа/регистрации и нормализация WS-адреса. */
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const root = path.join(__dirname, "..");
const file = path.join(root, "client.js");
const original = fs.readFileSync(file, "utf8");
const source = original.replace(/\ninit\(\);\s*$/, "\n");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");

class ClassList {
  constructor() { this.values = new Set(); }
  add(...names) { names.forEach(name => this.values.add(name)); }
  remove(...names) { names.forEach(name => this.values.delete(name)); }
  toggle(name, force) {
    const enabled = force === undefined ? !this.values.has(name) : Boolean(force);
    if (enabled) this.values.add(name); else this.values.delete(name);
  }
}
class Element {
  constructor(id) {
    this.id = id; this.textContent = ""; this.hidden = false; this.disabled = false;
    this.required = false; this.value = ""; this.classList = new ClassList();
  }
  focus() { this.focused = true; }
}
const elements = new Map();
const byId = id => {
  if (!elements.has(id)) elements.set(id, new Element(id));
  return elements.get(id);
};
const storage = new Map();
const sockets = [];
const sent = [];
class FakeSocket {
  constructor(url) {
    this.url = url; this.readyState = 0; this.sent = [];
    sockets.push(this);
  }
  send(raw) { this.sent.push(JSON.parse(raw)); sent.push(JSON.parse(raw)); }
  close() { this.readyState = 3; }
}
const context = vm.createContext({
  console, URLSearchParams, URL,
  location: { search: "", hostname: "localhost" },
  window: { addEventListener() {}, ASSETS: { cards: {}, ui: {}, fx: {} } },
  document: { getElementById: byId, addEventListener() {},
    querySelector: () => new Element("query"), querySelectorAll: () => [] },
  localStorage: {
    getItem: key => storage.has(key) ? storage.get(key) : null,
    setItem: (key, value) => storage.set(key, String(value)),
    removeItem: key => storage.delete(key),
  },
  fetch: () => new Promise(() => {}),
  setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
  WebSocket: FakeSocket,
});
vm.runInContext(source, context, { filename: file });

let checks = 0;
function check(condition, label) {
  assert.ok(condition, label); checks++; console.log("ok -", label);
}
function run(code) { return vm.runInContext(code, context); }
function submit() { run('submitAuth({ preventDefault() {} })'); }
function reset(mode, selected, address) {
  run(`session = null; pendingAuth = null; authBusy = false; ws = null;
    wsGreeted = false; authMode = ${JSON.stringify(mode)};`);
  byId("authServerSelect").value = selected;
  byId("authServerAddr").value = address;
  byId("authLogin").value = "alice";
  byId("authPassword").value = "secret1";
  byId("authSubmit").disabled = false;
  byId("authMsg").textContent = "";
}

check(/<form id="authForm"[\s\S]*id="authServerSelect"[\s\S]*id="authServerAddr"[\s\S]*id="authSubmit"/.test(html),
  "сервер и адрес находятся внутри формы входа/регистрации");
check(!html.includes('id="serverSelect"') && !html.includes('id="serverAddr"'),
  "старый выбор сервера удалён из лобби");
check(run('normalizeServerAddress(" 192.168.1.50:8765 ")') === "ws://192.168.1.50:8765",
  "host:port нормализуется в ws://");
check(run('normalizeServerAddress("wss://game.example/ws/")') === "wss://game.example/ws",
  "wss:// и путь reverse proxy сохраняются");
check(run('normalizeServerAddress("[::1]:8765")') === "ws://[::1]:8765",
  "поддерживается IPv6 в скобках");
check(run('(() => { try { normalizeServerAddress("http://127.0.0.1:8765"); return false; } catch (e) { return true; } })()'),
  "неподдерживаемый HTTP-схема отклоняется");
check(run('(() => { try { normalizeServerAddress("bad host:8765"); return false; } catch (e) { return true; } })()'),
  "адрес с пробелами отклоняется");

run("initAuthServerControls()");
byId("authServerSelect").value = "custom";
run("syncAuthServerFields()");
check(!byId("authServerAddrLabel").hidden && byId("authServerAddr").required,
  "для своего сервера показывается обязательное поле адреса");
reset("login", "custom", "");
submit();
check(byId("authMsg").textContent.includes("Укажите адрес") &&
  !run("authBusy") && sockets.length === 0 && !byId("authSubmit").disabled,
  "пустой адрес не запускает подключение и не блокирует форму");

reset("login", "custom", "127.0.0.1:9876");
submit();
check(storage.get("agentcards_server") === "ws://127.0.0.1:9876" &&
  sockets.length === 1 && sockets[0].url === "ws://127.0.0.1:9876",
  "отправка формы сохраняет адрес и открывает WS именно на нём");
sockets[0].readyState = 1;
sockets[0].onopen();
check(sent.length === 1 && sent[0].type === "login" && sent[0].login === "alice",
  "после открытия выбранного WS отправляется вход");
sockets[0].onclose({ code: 1006, reason: "" });
check(!run("authBusy") && run("pendingAuth === null") &&
  !byId("authSubmit").disabled && byId("authMsg").textContent.includes("Сервер недоступен"),
  "недоступный сервер возвращает форму в доступное состояние с ошибкой");

reset("register", "custom", "wss://game.example/ws");
submit();
sockets[1].readyState = 1;
sockets[1].onopen();
check(sent.length === 2 && sent[1].type === "register" &&
  sockets[1].url === "wss://game.example/ws",
  "регистрация использует тот же выбранный сервер");

reset("login", "", "");
submit();
check(!storage.has("agentcards_server") && sockets[2].url === "ws://127.0.0.1:8765",
  "локальный вариант очищает удалённый адрес и использует автоподбор");
console.log(`AUTH_SERVER_CLIENT checks=${checks}`);
