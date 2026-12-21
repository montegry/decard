/* Этап 09: свежие ответы, личный результат, пустые состояния и клавиатура.
   Запуск: node client/tests/progression_ui_test.js */
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const root = path.join(__dirname, "..");
const progressionSource = fs.readFileSync(path.join(root, "progression.js"), "utf8");
const clientSource = fs.readFileSync(path.join(root, "client.js"), "utf8")
  .replace(/\ninit\(\);\s*$/, "\n");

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
    this.value = ""; this.disabled = false; this.listeners = {}; this.id = "";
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
  appendChild(child) { this.children.push(child); child.parentElement = this; return child; }
  append(...children) { children.forEach(child => this.appendChild(child)); }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name]; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatch(type, event = {}) {
    let prevented = false;
    const payload = { target: this, preventDefault: () => { prevented = true; }, ...event };
    (this.listeners[type] || []).forEach(fn => fn(payload));
    return prevented;
  }
  focus() { document.activeElement = this; }
  closest(selector) { return selector.includes("button") && this.tagName === "BUTTON" ? this : null; }
  querySelectorAll(selector) {
    if (this.id === "overlay" && selector.startsWith("button"))
      return [...elements.values()].filter(el => el.tagName === "BUTTON" && !el.hidden && !el.disabled);
    const result = [];
    const walk = node => node.children.forEach(child => {
      if (selector.startsWith("button") && child.tagName === "BUTTON" &&
          !child.hidden && !child.disabled) result.push(child);
      walk(child);
    });
    walk(this); return result;
  }
}
const elements = new Map();
const byId = id => {
  if (!elements.has(id)) { const el = new Element(id.startsWith("btn") ? "button" : "div"); el.id = id; elements.set(id, el); }
  return elements.get(id);
};
const document = {
  activeElement: null,
  getElementById: byId,
  createElement: tag => new Element(tag),
  addEventListener() {},
  querySelector: () => new Element(),
  querySelectorAll(selector) {
    if (selector === "#resultProgression .result-line")
      return byId("resultProgression").children.filter(el => el.classList.contains("result-line"));
    return [];
  },
  body: new Element("body"),
};
const timers = [];
let timerSeq = 0;
const context = vm.createContext({
  console, URLSearchParams, document,
  location: { search: "", hostname: "localhost" },
  window: { addEventListener() {}, ASSETS: { cards: {}, ui: {}, fx: {} } },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  fetch: () => new Promise(() => {}),
  setTimeout: (fn, delay) => { const item = { id: ++timerSeq, fn, delay, cancelled: false }; timers.push(item); return item.id; },
  clearTimeout: id => { const item = timers.find(value => value.id === id); if (item) item.cancelled = true; },
  setInterval: () => 0, clearInterval() {}, WebSocket: function WebSocket() {},
});
vm.runInContext(progressionSource, context, { filename: "progression.js" });
vm.runInContext(clientSource, context, { filename: "client.js" });
vm.runInContext(`
  this.__sent = [];
  session = { playerId: "alice", token: "secret" };
  ws = { readyState: 1, send(raw) { __sent.push(JSON.parse(raw)); } };
  wsGreeted = true; match = null;
  serverCapabilities = ["profile_v1", "progression_v1"];
  feedbackPreferences = () => ({ reduceMotion: false, reduceFlash: false });
  requestDeckData = async () => null;
  $("profile").hidden = false; $("season").hidden = true;
  $("overlay").hidden = true; $("table").hidden = true;
`, context);

let checks = 0;
function check(condition, label) {
  assert.ok(condition, label); checks++; console.log("ok -", label);
}
function run(code) { return vm.runInContext(code, context); }
function message(msg) {
  vm.runInContext(`handleMessage({ data: ${JSON.stringify(JSON.stringify(msg))} })`, context);
}
function outgoing() { return run("__sent.map(value => ({...value}))"); }
function lastRequest(type) { return outgoing().filter(msg => msg.type === type).at(-1); }
function personal(playerId, xp, result = "win") {
  return { player_id: playerId, result, reason: "normal", credited: true,
    previous_display: 1000, new_display: result === "win" ? 1016 : 984,
    elo_delta: result === "win" ? 16 : -16, xp_delta: xp, season_points_delta: 10,
    level_before: 1, level_after: 1, calculation_id: `result:m:${playerId}`,
    reward_breakdown: { base: { xp, season_points: 10 } }, unlocked: [], achievements: [], quests: [] };
}

// Старый сервер сохраняет прежний запрос без request_id.
run('serverCapabilities = []; profileRequestPending = false; profileUnsupported = false; __sent = []; requestProfile()');
check(lastRequest("profile") && !lastRequest("profile").request_id && !lastRequest("profile_get"),
  "старый клиентский адаптер отправляет legacy profile");
message({ type: "profile", player_id: "alice", stats: { rating: 1000, games: 0, wins: 0 }, record: {}, matches: [] });
check(byId("profileRating").textContent === "1000", "legacy profile отображается");

// Два новых запроса: поздний ответ первого не должен перезаписать второй.
run('serverCapabilities = ["profile_v1", "progression_v1"]; profileRequestPending = false; __sent = []; requestProfile()');
const firstProfile = lastRequest("profile_get");
run("profileRequestPending = false; requestProfile()");
const secondProfile = lastRequest("profile_get");
check(firstProfile.request_id !== secondProfile.request_id, "каждый profile_get имеет собственный request_id");
const profileMessage = (requestId, rating) => ({ type: "profile", request_id: requestId,
  player_id: "alice", stats: { rating, games: 1, wins: 0 }, record: {}, matches: [],
  level: { level: 1, xp_total: 0, xp_in_level: 0, xp_for_next: 100 },
  ranked: { season_id: "s1", qualified: false, calibration_games: 0, calibration_required: 5 } });
message(profileMessage(firstProfile.request_id, 900));
check(byId("profileRating").textContent === "1000" && run("profileRequestPending"),
  "устаревший profile_get отброшен, свежий запрос остаётся активным");
message(profileMessage(secondProfile.request_id, 1100));
check(byId("profileRating").textContent === "1100" && !run("profileRequestPending"),
  "свежий profile_get обновляет рейтинг и завершает ожидание");
message(profileMessage("web-unknown", 500));
check(byId("profileRating").textContent === "1100", "неизвестный request_id игнорируется без исключения");

// История: один рейтинговый результат = одна доступная точка, старая страница игнорируется.
run("__sent = []; requestHistory(); requestHistory()");
const historyRequests = outgoing().filter(msg => msg.type === "history_get");
const historyRow = (rating, opponent) => ({ match_id: `m-${rating}`, mode: "rated_pvp", reason: "normal",
  finished_at: 1700000000, opponent: { public_name: opponent }, calculation_id: `result:m-${rating}:alice`,
  progression: { ...personal("alice", 60), new_display: rating, previous_display: rating - 16 } });
message({ type: "history", request_id: historyRequests[0].request_id,
  rows: [historyRow(900, "Старый ответ")], next_cursor: null, total: 1 });
check(byId("ratingChartText").children.length === 0, "старая история не рисует график");
message({ type: "history", request_id: historyRequests[1].request_id,
  rows: [historyRow(1016, "Соперник")], next_cursor: null, total: 1 });
check(byId("ratingChartText").children.length === 1 &&
  byId("ratingChart").children.filter(el => el.classList.contains("rating-point")).length === 1 &&
  byId("ratingChartDetail").textContent.includes("Одна игра"),
  "одна рейтинговая игра даёт одну точку и текстовую альтернативу");

run("__sent = []; requestInventory()");
message({ type: "inventory", request_id: lastRequest("inventory_get").request_id, items: [], equipment: {} });
check(byId("inventoryGrid").textContent === "Инвентарь пуст.", "пустой инвентарь показан честно");
run("requestLeaderboard()");
message({ type: "leaderboard", request_id: lastRequest("leaderboard_get").request_id,
  rows: [], next_cursor: null, total: 0, own: null, neighbors: [] });
check(byId("leaderboardStatus").textContent.includes("пока нет") && byId("leaderboardRows").children.length === 0,
  "пустая таблица не заполняется фиктивными игроками");

// Результат приходит целиком от сервера: повторная отрисовка не отправляет начислений.
run("__sent = []; this.resultA = " + JSON.stringify(personal("alice", 60)) +
    "; this.resultB = " + JSON.stringify(personal("bob", 25, "loss")) + "; showProgressionResult(resultA); showProgressionResult(resultB)");
check(byId("resultProgression").textContent.includes("+25 XP") &&
  !byId("resultProgression").textContent.includes("+60 XP") && outgoing().length === 0,
  "два личных результата не смешиваются и не создают локальных начислений");
check(timers.filter(timer => !timer.cancelled).every(timer => timer.delay <= 1200),
  "вся последовательность результата укладывается в 1,5 секунды");
run("completeResultSequence()");
check(byId("resultProgression").children.every(line => !line.hidden && line.classList.contains("visible")) &&
  byId("btnResultSkip").hidden && timers.filter(timer => timer.delay <= 1200).every(timer => timer.cancelled),
  "«Показать всё» немедленно раскрывает строки и отменяет таймеры");
const timerCount = timers.length;
run('feedbackPreferences = () => ({ reduceMotion: true, reduceFlash: true }); showProgressionResult(resultA)');
check(timers.length === timerCount && byId("resultProgression").children.every(line => !line.hidden),
  "уменьшение движения показывает результат сразу без таймеров");
run("__sent = []; showProgressionResult(resultA); showProgressionResult(resultA)");
check(outgoing().length === 0 && !byId("btnAgain").hidden && !byId("btnLobby").hidden,
  "повторное открытие не выдаёт награды и оставляет действия видимыми");
run("this.rewardResult = {...resultA, unlocked: [{name: 'Дуэлянт', slot: 'title', item_id: 'title_duelist'}, {name: 'Дуэлянт', slot: 'badge', item_id: 'badge_duelist'}]}; showProgressionResult(rewardResult)");
check(byId("resultProgression").textContent.includes("Дуэлянт (титул)") &&
  byId("resultProgression").textContent.includes("Дуэлянт (значок)"),
  "одноимённые награды различаются по слоту");

// Клик и клавиатура по всей карточке профиля, фокус остаётся в диалоге.
run("this.profileOpens = 0; openProfile = () => { profileOpens++; }; setupProgressionUI()");
byId("lobbyProfileCard").dispatch("click", { target: byId("lobbyProfileCard") });
byId("lobbyProfileCard").dispatch("click", { target: byId("btnLobbyProfile") });
check(run("profileOpens") === 1, "карточка кликабельна, вложенная кнопка не вызывает двойное открытие");
byId("lobbyProfileCard").dispatch("keydown", { key: "Enter", target: byId("lobbyProfileCard") });
byId("lobbyProfileCard").dispatch("keydown", { key: " ", target: byId("btnLobbyProfile") });
check(run("profileOpens") === 2, "Enter открывает профиль, событие вложенной кнопки не дублируется");
run('$("btnResultSkip").hidden = true; $("btnResultDetails").hidden = false; $("btnResultEquip").hidden = true; $("btnAgain").hidden = false; $("btnLobby").hidden = false; $("overlay").hidden = false');
const focusIds = run("resultFocusableElements().map(el => el.id)");
check(focusIds.length >= 3, "в диалоге доступны видимые кнопки");
run(`$("${focusIds.at(-1)}").focus()`);
byId("overlay").dispatch("keydown", { key: "Tab", shiftKey: false });
check(document.activeElement.id === focusIds[0], "Tab с последней кнопки возвращает на первую");
byId("overlay").dispatch("keydown", { key: "Tab", shiftKey: true });
check(document.activeElement.id === focusIds.at(-1), "Shift+Tab с первой кнопки возвращает на последнюю");

// Пропущенный итог подтверждается один раз; acknowledgements не являются выдачей.
run('__sent = []; showProgressionResult(resultA, "notice-1"); showProgressionResult(resultA, "notice-1")');
byId("btnLobby").dispatch("click"); byId("btnLobby").dispatch("click");
const acknowledgements = outgoing().filter(msg => msg.type === "notifications_ack");
check(acknowledgements.length === 1 && acknowledgements[0].notification_ids[0] === "notice-1" &&
  !outgoing().some(msg => msg.xp_delta !== undefined || msg.elo_delta !== undefined),
  "повторный показ и закрытие не дублируют награды, подтверждение отправляется однократно");

check(!/localStorage|xp_total\s*\+|display_elo\s*\+/.test(progressionSource),
  "модуль не хранит и не вычисляет локальные XP/Elo");
check(!/SEASON\s+01/.test(fs.readFileSync(path.join(root, "index.html"), "utf8")),
  "в разметке нет захардкоженного названия сезона");

console.log(`PROGRESSION_UI checks=${checks}`);
