/* R4: отпечаток источника редактора и объединённая сводка профилей. */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");
const file = path.join(__dirname, "..", "client.js");
const original = fs.readFileSync(file, "utf8");
const source = original.replace(/\ninit\(\);\s*$/, "\n");
const storage = new Map();
const elements = new Map();
function element() {
  return {
    hidden: false, disabled: false, textContent: "", value: "", _innerHTML: "",
    children: [], dataset: {}, style: {}, className: "",
    get innerHTML() { return this._innerHTML; },
    set innerHTML(value) { this._innerHTML = value; if (value === "") this.children = []; },
    classList: { add() {}, toggle() {} },
    setAttribute() {}, appendChild(child) { this.children.push(child); return child; },
    querySelectorAll() { return this.children; }, focus() {}, addEventListener() {},
  };
}
function byId(id) {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
}
let hostsResponse = [];
let deckResponse = {};
let confirmAnswer = true;
let confirmCalls = 0;
const requests = [];
const context = vm.createContext({
  console, URLSearchParams,
  location: { search: "", hostname: "localhost" },
  window: { addEventListener() {}, ASSETS: { cards: {}, ui: {}, fx: {} } },
  document: { getElementById: byId, createElement: element,
    addEventListener() {}, querySelector: () => element(), querySelectorAll: () => [] },
  localStorage: {
    getItem: key => storage.has(key) ? storage.get(key) : null,
    setItem: (key, value) => storage.set(key, String(value)),
    removeItem: key => storage.delete(key),
  },
  fetch: url => {
    requests.push(url);
    const body = url === "/api/hosts" ? hostsResponse : deckResponse;
    return Promise.resolve({ ok: true, json: () => Promise.resolve(body) });
  },
  confirm: () => { confirmCalls++; return confirmAnswer; },
  setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
});
vm.runInContext(source, context, { filename: file });
vm.runInContext(`
  catalog = {};
  for (let id = 1; id <= 30; id++)
    catalog[id] = { id, name: "Card " + id, type: "mcp", cost: 3,
                    attack: 3, health: 3, keywords: [] };
  hideDetail = function hideDetailStub() {};
  renderDeckEditor = function renderDeckEditorStub() {};
`, context);

let checks = 0;
function check(condition, label) {
  if (!condition) throw new Error(label);
  checks++;
  console.log("ok -", label);
}
function run(code) { return vm.runInContext(code, context); }
function ids(start) {
  const deck = [];
  for (let id = start; id < start + 15; id++) deck.push(id, id);
  return deck;
}
function storeSaved(deck, fingerprint) {
  storage.set("agentcards_deck_editor_v1", JSON.stringify({
    all: { deck: deck.slice(), removed: { 1: 1 }, source_fingerprint: fingerprint }
  }));
}
function saved() {
  return JSON.parse(storage.get("agentcards_deck_editor_v1")).all;
}

(async () => {
  const oldDeck = ids(1);
  const newDeck = ids(16);
  deckResponse = { deck: newDeck, found_cards: [], source_fingerprint: "new" };
  storeSaved(oldDeck, "old");
  confirmAnswer = true;
  const rebuilt = await run("myDeck()");
  check(JSON.stringify(rebuilt) === JSON.stringify(newDeck) && confirmCalls === 1,
    "изменённый источник предлагает пересобрать колоду вместо скрытого возврата старой");
  check(saved().source_fingerprint === "new" &&
    JSON.stringify(saved().deck) === JSON.stringify(newDeck),
    "пересборка заменяет сохранённую колоду и отпечаток");

  storeSaved(oldDeck, "old");
  confirmAnswer = false;
  const preserved = await run("myDeck()");
  check(JSON.stringify(preserved) === JSON.stringify(oldDeck),
    "пользователь может явно сохранить локальные правки");
  check(saved().source_fingerprint === "new" && saved().removed[1] === 1,
    "сохранённые правки получают актуальный отпечаток без потери removed");

  confirmCalls = 0;
  await run("myDeck()");
  check(confirmCalls === 0, "совпадающий отпечаток не вызывает повторный вопрос");

  storeSaved(oldDeck, "old");
  confirmAnswer = true;
  await run('openDeckEditor({ id: "", name: "Вся машина" })');
  check(JSON.stringify(run("deckDraft.deck")) === JSON.stringify(newDeck) &&
    run("deckDraft.source_fingerprint") === "new",
    "редактор применяет тот же выбор пересборки к открытому черновику");

  hostsResponse = [
    { id: "kimi", name: "Kimi", tools: 1, cards: 1 },
    { id: "claude", name: "Claude", tools: 1, cards: 1 },
  ];
  deckResponse = { deck: newDeck, collection_size: 2,
    found_cards: [{ card_id: 24, copies: 2 }], source_fingerprint: "union" };
  await run("cardEl = function featuredCardStub(card) { return { _card: card }; }");
  await run("loadDeckChoices()");
  check(run("deckHosts[0].cards") === 1 && run("deckHosts[0].tools") === 2,
    "Вся машина использует объединение ID, а не сумму пересекающихся профилей");
  check(requests.includes("/api/deck"),
    "объединённая сводка получена из авторитетного deck payload");
  check(run("document.getElementById('featuredCards').children.map(item => item.children[0]._card.id).join(',')") === "24",
    "витрина показывает найденные карты вместо захардкоженного набора");

  deckResponse = { deck: oldDeck, collection_size: 1,
    found_cards: [{ card_id: 5, copies: 1 }, { card_id: 9, copies: 1 }],
    source_fingerprint: "kimi" };
  await run("document.getElementById('deckChoices').children[1].onclick()");
  check(requests.includes("/api/deck?host=kimi"),
    "смена профиля запрашивает его найденные карты");
  check(run("document.getElementById('featuredCards').children.map(item => item.children[0]._card.id).join(',')") === "5,9",
    "витрина обновляется при смене профиля колоды");
  console.log(`DECK_SOURCE checks=${checks}`);
})().catch(error => { console.error(error); process.exitCode = 1; });
