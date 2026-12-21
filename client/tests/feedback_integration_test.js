/* W5: production handleMessage — snapshot/rejoin/duplicate без повторной истории.
   Запуск: node client/tests/feedback_integration_test.js */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const file = path.join(__dirname, "..", "client.js");
const original = fs.readFileSync(file, "utf8");
const source = original.replace(/\ninit\(\);\s*$/, "\n");
if (source === original) throw new Error("Не найден финальный вызов init()");

function element() {
  const classes = new Set();
  return {
    hidden: false, style: {}, value: "", textContent: "", checked: false,
    children: [], dataset: {}, disabled: false,
    classList: {
      add(...names) { names.forEach(name => classes.add(name)); },
      remove(...names) { names.forEach(name => classes.delete(name)); },
      toggle(name, force) {
        const enabled = force === undefined ? !classes.has(name) : Boolean(force);
        if (enabled) classes.add(name); else classes.delete(name);
        return enabled;
      },
      contains(name) { return classes.has(name); },
    },
    addEventListener() {}, focus() { this.focused = true; },
    querySelectorAll: () => [],
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 80, height: 112 }),
  };
}
const elements = new Map();
const byId = id => {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
};
const storage = new Map();
const diffCalls = [], animationCalls = [], audioCalls = [], matchStingers = [], gameStingers = [];
const journalEventCalls = [], journalRenderCalls = [];
const audioTimeline = [];
let cancelCalls = 0, audioCancelCalls = 0, audioErrors = 0;
let configured = { reduceMotion: false, reduceFlash: false, reduceShake: false };
const context = vm.createContext({
  console, URLSearchParams,
  location: { search: "", hostname: "localhost" },
  window: {
    addEventListener() {}, ASSETS: { cards: {}, ui: {}, fx: {} },
    matchMedia: () => ({ matches: false }),
  },
  document: {
    getElementById: byId, addEventListener() {}, activeElement: null,
    querySelector: () => element(), querySelectorAll: () => [],
  },
  localStorage: {
    getItem: key => storage.has(key) ? storage.get(key) : null,
    setItem(key, value) { storage.set(key, String(value)); },
    removeItem(key) { storage.delete(key); },
  },
  fetch: () => Promise.resolve({ ok: false, json: () => Promise.resolve({}) }),
  setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
  WebSocket: function WebSocket() {},
  diffStates(prev, next, events) {
    diffCalls.push({ prev, next, events });
    return events.length ? [{ type: "attack", iid: 1, target: "hero" }] : [];
  },
  runAnimations(events, ctx) { animationCalls.push({ events, ctx }); },
  cancelAnimations() { cancelCalls++; },
  runAudio(events, ctx) { audioCalls.push({ events, ctx }); },
  cancelAudioSfx() { audioCancelCalls++; audioTimeline.push("cancel"); },
  audioMatchFound() { matchStingers.push("start"); audioTimeline.push("start"); },
  audioGameOver(result) { gameStingers.push(result); },
  audioUi(kind) { if (kind === "error") audioErrors++; },
  journalEntriesForEvents(events, ctx) {
    journalEventCalls.push({ events, ctx });
    return events.map(event => ({ kind: "action", text: `server:${event.kind || event.type}` }));
  },
  renderMatchJournal(entries) { journalRenderCalls.push(entries.map(entry => ({ ...entry }))); },
  configureFeedback(next) { configured = { ...configured, ...next }; return { ...configured }; },
  feedbackPreferences: () => ({ ...configured }),
  __diffCalls: diffCalls, __animationCalls: animationCalls,
});
vm.runInContext(source, context, { filename: file });
vm.runInContext(`
  render = function renderStub() {};
  session = { playerId: "hero", token: "t" };
  match = { id: "visual-contract", seat: 0, seq: -1, view: null, oppName: "bot" };
`, context);

let checks = 0;
function check(condition, label) {
  if (!condition) throw new Error(label);
  checks++;
  console.log("ok -", label);
}
function view(hp = 25) {
  return { seat: 0, turn: 1, active_player: 0, phase: "play", players: [
    { hero_hp: 25, hand: [23], board: [], mana: 1 },
    { hero_hp: hp, hand: null, board: [], mana: 1 },
  ] };
}
function state(msg) {
  vm.runInContext(`handleMessage({ data: ${JSON.stringify(JSON.stringify(msg))} })`, context);
}

state({ type: "match_found", match_id: "visual-contract", seat: 0,
  opponent: { label: "bot", player_id: "bot" } });
check(matchStingers.length === 0, "match_found ждёт первый авторитетный snapshot");

const oldHistory = [
  { seq: 2, actor: 0, kind: "play_card", card_id: 23 },
  { seq: 3, actor: 0, kind: "attack", attacker_id: 1, target: "hero" },
];
state({ type: "state", seq: 0, view: view(), events: oldHistory });
check(diffCalls.length === 0 && animationCalls.length === 0 && audioCalls.length === 0 &&
  matchStingers.length === 1 && audioTimeline.join(",") === "cancel,start",
  "первый snapshot очищает старые SFX до стингера и не озвучивает историю");
check(journalEventCalls.length === 0 && journalRenderCalls.length === 1 &&
  journalRenderCalls[0].length === 1 && journalRenderCalls[0][0].kind === "system" &&
  journalRenderCalls[0][0].text.startsWith("Матч начался"),
  "первый snapshot журналирует только системную запись, не старую историю");

state({ type: "state", seq: 1, view: view(23), events: [oldHistory[1]] });
check(diffCalls.length === 1 && diffCalls[0].events.length === 1 &&
  diffCalls[0].events[0].kind === "attack" && animationCalls.length === 1 &&
  audioCalls.length === 1,
  "incremental state один раз передаёт новые server events визуальному и аудиослою");
check(journalEventCalls.length === 1 && journalEventCalls[0].events.length === 1 &&
  journalRenderCalls.length === 2 && journalRenderCalls[1].length === 2,
  "incremental state один раз форматирует и добавляет событие в журнал");

state({ type: "state", seq: 1, view: view(23), duplicate: true, events: oldHistory });
check(diffCalls.length === 1 && animationCalls.length === 1 && audioCalls.length === 1,
  "duplicate state не проигрывает последний Intent повторно");
check(journalEventCalls.length === 1 && journalRenderCalls.length === 2,
  "duplicate state не дублирует записи журнала");

vm.runInContext("match.restore = true", context);
state({ type: "state", seq: 2, view: view(20), events: oldHistory });
check(diffCalls.length === 1 && animationCalls.length === 1 && audioCalls.length === 1 &&
  vm.runInContext("match.restore", context) === false,
  "rejoin применяет актуальный snapshot без старой истории");
check(journalEventCalls.length === 1 && journalRenderCalls.length === 3 &&
  journalRenderCalls[2].length === 3 &&
  journalRenderCalls[2][2].text.startsWith("Синхронизировано"),
  "rejoin добавляет только системную синхронизацию без старой истории");
check(cancelCalls >= 3 && audioCancelCalls >= 3,
  "snapshot, duplicate и rejoin отменяют устаревшие FX и SFX");

state({ type: "state", seq: 2, view: view(20), events: oldHistory });
check(diffCalls.length === 1 && animationCalls.length === 1 && audioCalls.length === 1 &&
  audioCancelCalls === 4,
  "неинкрементальный seq не создаёт повторных событий");
check(journalEventCalls.length === 1 && journalRenderCalls.length === 3,
  "неинкрементальный seq не меняет журнал");
state({ type: "intent_rejected", code: "not_your_turn", message: "Не ваш ход" });
check(audioErrors === 1, "отклонённое действие даёт звуковой сигнал ошибки");

storage.set("agentcards_feedback", JSON.stringify({ reduceMotion: true, reduceShake: true }));
vm.runInContext("setupFeedbackSettings()", context);
check(configured.reduceMotion && configured.reduceShake && !configured.reduceFlash &&
  byId("reduceMotion").checked && byId("reduceShake").checked,
  "сохранённые настройки применяются к визуальному слою и контролам");
byId("reduceFlash").checked = true;
byId("reduceFlash").onchange();
check(configured.reduceFlash && JSON.parse(storage.get("agentcards_feedback")).reduceFlash,
  "изменение настройки сохраняется в localStorage");

const journalRendersBeforeOver = journalRenderCalls.length;
vm.runInContext(`configured = { reduceMotion: true, reduceFlash: true, reduceShake: true };
  match = { id: "visual-contract", seat: 0, seq: 2, view: null, oppName: "bot" };`, context);
state({ type: "game_over", winner_seat: 0 });
check(byId("overlay").hidden === false && byId("overlayMsg").textContent === "Победа!" &&
  byId("overlay").classList.contains("victory") && byId("btnLobby").focused &&
  gameStingers.join(",") === "victory",
  "финал показывает доступный экран победы, фокус и один стингер");
check(journalRenderCalls.length === journalRendersBeforeOver + 1 &&
  journalRenderCalls[journalRenderCalls.length - 1][0].text === "Матч завершён · победа",
  "финал добавляет ровно одну итоговую запись");
const cancelsAfterOver = cancelCalls;
state({ type: "game_over", winner_seat: 1 });
check(cancelCalls === cancelsAfterOver && byId("overlayMsg").textContent === "Победа!" &&
  gameStingers.length === 1 && journalRenderCalls.length === journalRendersBeforeOver + 1,
  "повторный game_over не создаёт конкурирующий экран, звук или запись");

console.log(`FEEDBACK_INTEGRATION checks=${checks}`);
