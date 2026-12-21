/* Выбор сложности: сообщение и отложенная отправка сохраняют уровень. */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const root = path.join(__dirname, "..", "..");
const file = path.join(root, "client", "client.js");
const original = fs.readFileSync(file, "utf8");
const source = original.replace(/\ninit\(\);\s*$/, "\n");
const html = fs.readFileSync(path.join(root, "client", "index.html"), "utf8");
const sent = [];
const context = vm.createContext({
  console, URLSearchParams,
  location: { search: "", hostname: "localhost" },
  window: { addEventListener() {}, ASSETS: { cards: {}, ui: {}, fx: {} } },
  document: { getElementById: () => ({}), addEventListener() {},
    querySelector: () => ({}), querySelectorAll: () => [] },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  fetch: () => Promise.resolve({ ok: false, json: () => Promise.resolve({}) }),
  setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
  WebSocket: function WebSocket() {}, __sent: sent,
});
vm.runInContext(source, context, { filename: file });

function check(condition, label) {
  if (!condition) throw new Error(label);
  console.log("ok -", label);
}

(async () => {
  check(html.includes('id="botDifficulty"'), "в лобби есть селектор сложности");
  check(html.includes('value="basic"') && html.includes('value="normal"'),
    "доступны базовый и обычный уровни");
  vm.runInContext(`
    session = { playerId: "hero", token: "t" };
    wsGreeted = true;
    ws = { readyState: 1, send(message) { __sent.push(JSON.parse(message)); } };
    myDeck = async function myDeckStub() { return null; };
  `, context);
  await vm.runInContext(
    `sendWithDeck("play_bot", { bot_difficulty: "normal" })`, context);
  check(sent.length === 1 && sent[0].type === "play_bot"
    && sent[0].bot_difficulty === "normal", "play_bot отправляет normal");

  await vm.runInContext(`
    wsGreeted = false;
    connect = function connectStub() {};
    sendWithDeck("play_bot", { bot_difficulty: "basic" });
  `, context);
  const pending = vm.runInContext("pendingGameMessage", context);
  check(pending && pending.bot_difficulty === "basic",
    "отложенный play_bot сохраняет basic");
  console.log("BOT_DIFFICULTY_CLIENT checks=4");
})().catch(error => { console.error(error); process.exitCode = 1; });
