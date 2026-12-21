/* Счётчики лобби: серверные значения, polling и fallback для старого сервера. */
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
    this.classList = new ClassList(); this.children = []; this.value = "";
  }
  focus() {}
}
const elements = new Map();
const byId = id => {
  if (!elements.has(id)) elements.set(id, new Element(id));
  return elements.get(id);
};
const intervals = [];
const sent = [];
const context = vm.createContext({
  console, URLSearchParams,
  location: { search: "", hostname: "localhost" },
  window: { addEventListener() {}, ASSETS: { cards: {}, ui: {}, fx: {} } },
  document: { getElementById: byId, addEventListener() {},
    querySelector: () => new Element("query"), querySelectorAll: () => [] },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  fetch: () => new Promise(() => {}),
  setTimeout: () => 0, clearTimeout() {},
  setInterval: (fn, delay) => { intervals.push({ fn, delay }); return intervals.length; },
  clearInterval() {}, WebSocket: function WebSocket() {}, __sent: sent,
});
vm.runInContext(source, context, { filename: file });
vm.runInContext(`
  session = { playerId: "alice", token: "secret" };
  ws = { readyState: 1, send(raw) { __sent.push(JSON.parse(raw)); } };
  match = null;
  loadDeckChoices = function () {};
  syncAudioMode = function () {};
  requestProfile = function () {};
  setLobbyStats = function () {};
`, context);

let checks = 0;
function check(condition, label) {
  assert.ok(condition, label); checks++; console.log("ok -", label);
}
function run(code) { return vm.runInContext(code, context); }
function message(msg) {
  vm.runInContext(`handleMessage({ data: ${JSON.stringify(JSON.stringify(msg))} })`, context);
}
function requests(type) { return sent.filter(msg => msg.type === type); }

check(html.includes('id="onlineCount">—</strong>') &&
  html.includes('id="pvpQueueCount">—</strong>'),
  "разметка содержит оба счётчика с нейтральным начальным значением");
check(intervals.some(item => item.delay === 10000), "polling настроен каждые 10 секунд");

message({ type: "welcome", player_id: "alice", rating: 1000, games: 0, wins: 0,
  active_matches: [], capabilities: [] });
check(requests("presence_get").length === 1 && run("presenceRequestPending"),
  "welcome запрашивает серверную статистику");
run("requestPresence()");
check(requests("presence_get").length === 1, "одновременно разрешён только один запрос");

message({ type: "presence", online: 3, pvp_queue: 2 });
check(byId("onlineCount").textContent === "3" && byId("pvpQueueCount").textContent === "2" &&
  !run("presenceRequestPending"), "ответ сервера отображается без локальных вычислений");

run("requestPresence()");
message({ type: "presence", online: -1, pvp_queue: 2 });
check(byId("onlineCount").textContent === "—" && byId("pvpQueueCount").textContent === "—",
  "невалидные значения не показываются как достоверные");

message({ type: "presence", online: 3, pvp_queue: 2 });
message({ type: "queue_joined" });
check(requests("presence_get").length === 3, "подтверждение входа в очередь обновляет статистику");
message({ type: "presence", online: 3, pvp_queue: 3 });
check(byId("pvpQueueCount").textContent === "3", "новый размер очереди приходит от сервера");

message({ type: "match_found", match_id: "m1", seat: 0,
  opponent: { player_id: "bob" } });
check(requests("presence_get").length === 4, "match_found запускает обновление очереди");
message({ type: "presence", online: 3, pvp_queue: 2 });
const beforeInterval = requests("presence_get").length;
intervals.find(item => item.delay === 10000).fn();
check(requests("presence_get").length === beforeInterval + 1,
  "периодический запрос работает и во время матча");
message({ type: "presence", online: 2, pvp_queue: 1 });

byId("hint").textContent = "без изменений";
byId("lobbyMsg").textContent = "без изменений";
run("requestPresence()");
const beforeOldServer = requests("presence_get").length;
message({ type: "error", code: "bad_type", message: "неизвестный type: 'presence_get'" });
check(run("presenceUnsupported") && !run("presenceRequestPending") &&
  byId("onlineCount").textContent === "—" && byId("pvpQueueCount").textContent === "—" &&
  byId("hint").textContent === "без изменений" && byId("lobbyMsg").textContent === "без изменений",
  "старый сервер даёт нейтральный fallback без ошибки в интерфейсе");
run("requestPresence()");
check(requests("presence_get").length === beforeOldServer,
  "после bad_type не отправляются повторные presence_get");

check(/send\(\{ type: "queue_leave" \}\);\s+requestPresence\(\);/.test(original),
  "выход из очереди также запрашивает свежее значение");
console.log(`PRESENCE_CLIENT checks=${checks}`);
