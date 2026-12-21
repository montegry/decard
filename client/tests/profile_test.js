/* P2: профиль использует только WS stats/history и свежий /api/deck.
   Запуск: node client/tests/profile_test.js */
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const file = path.join(__dirname, "..", "client.js");
const original = fs.readFileSync(file, "utf8");
const source = original.replace(/\ninit\(\);\s*$/, "\n");

class ClassList {
  constructor() { this.values = new Set(); }
  add(...names) { names.forEach(name => this.values.add(name)); }
  remove(...names) { names.forEach(name => this.values.delete(name)); }
  toggle(name, force) {
    const on = force === undefined ? !this.values.has(name) : Boolean(force);
    if (on) this.values.add(name); else this.values.delete(name);
  }
  contains(name) { return this.values.has(name); }
}
class Element {
  constructor(tag = "div") {
    this.tagName = tag.toUpperCase(); this.children = []; this.dataset = {};
    this.attributes = {}; this.style = {}; this.classList = new ClassList();
    this._className = ""; this._text = ""; this._html = ""; this.hidden = false;
    this.value = ""; this.disabled = false;
  }
  set className(value) {
    this._className = value;
    this.classList.values = new Set(String(value).split(/\s+/).filter(Boolean));
  }
  get className() { return this._className; }
  set textContent(value) { this._text = String(value); this.children = []; }
  get textContent() { return this._text + this.children.map(child => child.textContent).join(""); }
  set innerHTML(value) { this._html = String(value); if (!value) this.children = []; }
  get innerHTML() { return this._html; }
  appendChild(child) { this.children.push(child); return child; }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name]; }
  addEventListener() {}
}
const elements = new Map();
const byId = id => {
  if (!elements.has(id)) { const el = new Element(); el.id = id; elements.set(id, el); }
  return elements.get(id);
};
const sent = [];
const context = vm.createContext({
  console, URLSearchParams,
  location: { search: "", hostname: "localhost" },
  window: { addEventListener() {}, ASSETS: { cards: {}, ui: {}, fx: {} } },
  document: {
    getElementById: byId, createElement: tag => new Element(tag),
    addEventListener() {}, querySelector: () => new Element(), querySelectorAll: () => [],
  },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  fetch: () => new Promise(() => {}),
  setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
  WebSocket: function WebSocket() {},
});
vm.runInContext(source, context, { filename: file });
vm.runInContext(`
  session = { playerId: "alice", token: "secret" };
  deckHosts = [{ id: "", name: "Вся машина", cards: 80 }, { id: "kimi", name: "Kimi", cards: 18 }];
  selectedDeckHost = "kimi";
  ws = { readyState: 1, send(raw) { sent.push(JSON.parse(raw)); } };
  wsGreeted = true;
`, context);
vm.runInContext("sent = []", context);
// Массив из внешнего контекста доступен напрямую только через ссылку: присвоим его явно.
vm.runInContext("ws.send = raw => { __sent.push(JSON.parse(raw)); }", context);
vm.runInContext("this.__sent = []", context);

let checks = 0;
function check(condition, label) {
  assert.ok(condition, label); checks++; console.log("ok -", label);
}
function run(code) { return vm.runInContext(code, context); }
function message(msg) {
  vm.runInContext(`handleMessage({ data: ${JSON.stringify(JSON.stringify(msg))} })`, context);
}

(async () => {
  const html = fs.readFileSync(path.join(__dirname, "..", "index.html"), "utf8");
  check(/id="profile"[\s\S]*id="profileRating"[\s\S]*id="profileMatches"/.test(html) &&
    /id="btnNavProfile"/.test(html), "в разметке есть профиль, статистика, история и вход");
  check(/class="arena-setup-grid"[\s\S]*class="lobby-panel"[\s\S]*class="lobby-profile"/.test(html) &&
    /id="lobbyProfileExperience"[\s\S]*id="lobbyProfileLosses"[\s\S]*id="lobbyProfileWinrate"/.test(html) &&
    /id="btnLobbyProfile"/.test(html), "рядом с подготовкой к бою есть профиль с реальными показателями");

  run('profileDeckRequest++; $("profile").hidden = false; requestDeckData = async () => null');
  await run("renderProfileDeck()");
  check(byId("profileDeck").textContent.includes("Локальный агент не ответил") &&
    byId("btnProfileDeckEdit").disabled, "недоступный /api/deck не подменяется сохранённой колодой");

  run(`requestDeckData = async host => ({ deck: Array(30).fill(67), found_cards: Array(18).fill({}) })`);
  await run("renderProfileDeck()");
  check(byId("profileDeck").textContent.includes("Kimi") &&
    byId("profileDeck").textContent.includes("30 карт в колоде") &&
    !byId("btnProfileDeckEdit").disabled,
    "текущая колода берёт название хоста и фактические 30 карт из ответа агента");

  message({ type: "profile", player_id: "alice",
    stats: { rating: 1042.5, games: 5, wins: 3 },
    record: { games: 3, wins: 2, losses: 1, draws: 0 },
    matches: [
      { match_id: "3", opponent: "bot", mode: "bot", result: "win", finished_at: 1700000000 },
      { match_id: "2", opponent: "bob", mode: "pvp", result: "loss", finished_at: 1600000000 },
    ] });
  check(byId("profileRating").textContent === "1042.5" && byId("profileWins").textContent === "2" &&
    byId("profileLosses").textContent === "1" && byId("profileGames").textContent === "5",
    "рейтинг и W/L отображаются из разных авторитетных серверных счётчиков");
  check(byId("lobbyProfileRating").textContent === "1042.5" &&
    byId("lobbyProfileExperience").textContent === "5" &&
    byId("lobbyProfileLosses").textContent === "1" &&
    byId("lobbyProfileDraws").textContent === "0" &&
    byId("lobbyProfileWinrate").textContent === "60%",
    "боковой профиль показывает опыт, W/L/D и винрейт из ответа сервера");
  check(byId("profileRecordNote").textContent.includes("ещё 2 партий"),
    "старые партии вне match_results явно отделены от W/L/D");
  check(byId("profileMatches").children.length === 2 &&
    byId("profileMatches").textContent.includes("✓ Победа") &&
    byId("profileMatches").textContent.includes("✕ Поражение") &&
    byId("profileMatches").textContent.includes("Бот · bot") &&
    byId("profileMatches").textContent.includes("PvP · bob"),
    "история различает исход и режим текстом, не только цветом");

  const before = byId("profileRating").textContent;
  message({ type: "profile", player_id: "bob", stats: { rating: 9999, games: 99, wins: 99 },
    record: {}, matches: [] });
  check(byId("profileRating").textContent === before && byId("profileMatches").children.length === 2,
    "ответ другого player_id игнорируется");

  run("closeProfile()");
  check(byId("profile").hidden && !byId("lobby").hidden,
    "закрытие возвращает доступную арену");
  run("openProfile()");
  const outgoing = run("__sent");
  check(!byId("profile").hidden && outgoing.length === 1 && outgoing[0].type === "profile" &&
    Object.keys(outgoing[0]).length === 1,
    "открытие отправляет только profile без player_id и игрового Intent");
  message({ type: "error", code: "bad_type", message: "неизвестный type: 'profile'" });
  check(run("profileUnsupported") === true && run("profileRequestPending") === false &&
    byId("profileHistoryStatus").textContent.includes("не поддерживает подробный профиль") &&
    !byId("lobbyMsg").textContent.includes("неизвестный type"),
    "старый сервер переводит профиль в ограниченный режим без красной ошибки");
  const unsupportedSent = run("__sent").length;
  run("requestProfile()");
  check(run("__sent").length === unsupportedSent &&
    byId("lobbyProfileNote").textContent.includes("Доступны рейтинг, партии и победы"),
    "неподдерживаемый profile не отправляется повторно, базовая статистика сохраняется");
  run("closeProfile()");
  console.log(`PROFILE checks=${checks}`);
})().catch(error => { console.error(error); process.exitCode = 1; });
