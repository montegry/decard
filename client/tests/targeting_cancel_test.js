/* R1.2: реальные onHandClick/onBoardClick без браузера и без изменения клиента.
   Запуск: node client/tests/targeting_cancel_test.js */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const file = path.join(__dirname, "..", "client.js");
const original = fs.readFileSync(file, "utf8");
// Bootstrap не нужен: тест вызывает production-функции targeting напрямую.
const source = original.replace(/\ninit\(\);\s*$/, "\n");
if (source === original) throw new Error("Не найден финальный вызов init()");

const sent = [];
const element = () => ({ hidden: false, style: {}, value: "", addEventListener() {} });
const context = vm.createContext({
  console,
  URLSearchParams,
  location: { search: "", hostname: "localhost" },
  window: { addEventListener() {}, ASSETS: { cards: {}, ui: {}, fx: {} } },
  document: {
    getElementById: () => element(),
    addEventListener() {},
    querySelector: () => element(),
    querySelectorAll: () => [],
  },
  localStorage: {
    getItem: () => null,
    setItem() {},
    removeItem() {},
  },
  fetch: () => Promise.resolve({ ok: false, json: () => Promise.resolve({}) }),
  setTimeout: () => 0,
  clearTimeout() {},
  setInterval: () => 0,
  clearInterval() {},
  WebSocket: function WebSocket() {},
  __sent: sent,
});
vm.runInContext(source, context, { filename: file });

vm.runInContext(`
  ws = { readyState: 1, send(message) { __sent.push(JSON.parse(message)); } };
  render = function renderStub() {};
  catalog = {
    61: { id: 61, name: "Buff", type: "skill", cost: 1,
          spell: { kind: "buff", atk: 2, hp: 2 } },
  };
  const testMinion = {
    instance_id: 1, card_id: 21, attack: 2, health: 5, keywords: [],
    summoning_sick: false, attacks_this_turn: 0,
  };
  match = {
    id: "cancel-targeting", seat: 0, seq: 7,
    view: {
      active_player: 0, phase: "play",
      players: [
        { mana: 5, hand: [61], board: [testMinion] },
        { mana: 5, board: [] },
      ],
    },
  };
`, context);

function check(condition, label) {
  if (!condition) throw new Error(label);
  console.log("ok -", label);
}

// Повторный клик по заклинанию отменяет выбор цели без Intent и изменения view.
const handBefore = vm.runInContext("JSON.stringify(match.view)", context);
vm.runInContext("onHandClick(0, catalog[61])", context);
check(vm.runInContext("selected && selected.kind === 'hand'", context),
  "заклинание выбрано");
vm.runInContext("onHandClick(0, catalog[61])", context);
check(vm.runInContext("selected === null", context),
  "повторный клик отменил заклинание");
check(sent.length === 0, "отмена заклинания не отправила Intent");
check(vm.runInContext("JSON.stringify(match.view)", context) === handBefore,
  "отмена заклинания не изменила GameState view");

// Повторный клик по атакующему также отменяет targeting без Intent.
vm.runInContext("match.view.phase = 'attack'", context);
const attackBefore = vm.runInContext("JSON.stringify(match.view)", context);
vm.runInContext("onBoardClick(match.view.players[0].board[0])", context);
check(vm.runInContext("selected && selected.kind === 'attacker'", context),
  "атакующий выбран");
vm.runInContext("onBoardClick(match.view.players[0].board[0])", context);
check(vm.runInContext("selected === null", context),
  "повторный клик отменил атакующего");
check(sent.length === 0, "отмена атаки не отправила Intent");
check(vm.runInContext("JSON.stringify(match.view)", context) === attackBefore,
  "отмена атаки не изменила GameState view");
check(vm.runInContext("match.seq", context) === 7,
  "отмена targeting не изменила seq");

console.log("все тесты отмены targeting OK");
