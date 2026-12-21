/* W5 UX: единый селектор доступности и причины без Intent/изменения состояния.
   Запуск: node client/tests/action_availability_test.js */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const file = path.join(__dirname, "..", "client.js");
const original = fs.readFileSync(file, "utf8");
const source = original.replace(/\ninit\(\);\s*$/, "\n");
if (source === original) throw new Error("Не найден финальный вызов init()");

const sent = [];
const elements = new Map();
const element = () => ({ hidden: false, style: {}, value: "", textContent: "",
  addEventListener() {} });
const context = vm.createContext({
  console,
  URLSearchParams,
  location: { search: "", hostname: "localhost" },
  window: { addEventListener() {}, ASSETS: { cards: {}, ui: {}, fx: {} } },
  document: {
    getElementById: (id) => {
      if (!elements.has(id)) elements.set(id, element());
      return elements.get(id);
    },
    addEventListener() {},
    querySelector: () => element(),
    querySelectorAll: () => [],
  },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  fetch: () => Promise.resolve({ ok: false, json: () => Promise.resolve({}) }),
  setTimeout: () => 0,
  clearTimeout() {},
  setInterval: () => 0,
  clearInterval() {},
  WebSocket: function WebSocket() {},
  __sent: sent,
});
vm.runInContext(source, context, { filename: file });
elements.set("hint", element());

vm.runInContext(`
  ws = { readyState: 1, send(message) { __sent.push(JSON.parse(message)); } };
  render = function renderStub() {};
  catalog = {
    21: { id: 21, name: "Creature 5", type: "mcp", cost: 5,
          attack: 6, health: 5, keywords: [] },
    23: { id: 23, name: "Creature 2", type: "mcp", cost: 2,
          attack: 1, health: 2, keywords: [] },
    61: { id: 61, name: "Buff", type: "skill", cost: 1,
          spell: { kind: "buff", atk: 2, hp: 2 } },
    64: { id: 64, name: "Removal", type: "skill", cost: 3,
          spell: { kind: "removal" } },
  };
  match = { id: "availability", seat: 0, seq: 11, view: null };
`, context);

function check(condition, label) {
  if (!condition) throw new Error(label);
  console.log("ok -", label);
}

function reset({ phase = "play", active = 0, mana = 5,
                 myBoard = [], oppBoard = [] } = {}) {
  const payload = JSON.stringify({ phase, active, mana, myBoard, oppBoard });
  vm.runInContext(`
    selected = null;
    match.seq = 11;
    match.view = (() => {
      const x = ${payload};
      return {
        active_player: x.active, phase: x.phase,
        players: [
          { mana: x.mana, hand: [21, 23, 61, 64], board: x.myBoard },
          { mana: 5, board: x.oppBoard },
        ],
      };
    })();
  `, context);
  sent.length = 0;
  elements.get("hint").textContent = "";
}

function minion(instanceId, overrides = {}) {
  return Object.assign({ instance_id: instanceId, card_id: 21, attack: 2,
    health: 5, keywords: [], summoning_sick: false, attacks_this_turn: 0 }, overrides);
}

function reason(expression) {
  return vm.runInContext(expression, context);
}

reset({ active: 1, mana: 5 });
check(reason("playAvailability(catalog[23]).reason") === "Сейчас ход оппонента",
  "чужой ход имеет отдельную причину");
vm.runInContext("onHandClick(1, catalog[23])", context);
check(elements.get("hint").textContent === "Сейчас ход оппонента" && sent.length === 0,
  "клик в чужой ход показывает причину без Intent");

reset({ phase: "attack" });
check(reason("playAvailability(catalog[23]).reason") ===
  "Розыгрыш доступен только в фазе розыгрыша", "неверная фаза розыгрыша объяснена");

reset({ mana: 1 });
check(reason("playAvailability(catalog[21]).reason") === "Не хватает маны: 5 > 1",
  "причина маны совпадает с проверкой движка");
const manaBefore = reason("JSON.stringify(match.view)");
vm.runInContext("onHandClick(0, catalog[21])", context);
check(elements.get("hint").textContent === "Не хватает маны: 5 > 1" &&
  reason("JSON.stringify(match.view)") === manaBefore && reason("match.seq") === 11 &&
  sent.length === 0, "отказ по мане атомарен и виден пользователю");

reset({ myBoard: Array.from({ length: 7 }, (_, i) => minion(i + 1)) });
check(reason("playAvailability(catalog[23]).reason") === "Стол полон (лимит 7)",
  "полный стол имеет точную причину");

reset();
check(reason("playAvailability(catalog[61]).reason") ===
  "Для этого заклинания нет легальной цели", "buff без своих существ объяснён");
check(reason("playAvailability(catalog[64]).reason") ===
  "Для этого заклинания нет легальной цели", "removal без вражеских существ объяснён");

reset({ myBoard: [minion(1)] });
check(reason("canPlay(catalog[61]) === playAvailability(catalog[61]).legal") &&
  reason("canPlay(catalog[23]) === playAvailability(catalog[23]).legal"),
  "подсветка и причина используют один селектор");
vm.runInContext("onHandClick(2, catalog[61])", context);
check(reason("selected && selected.kind === 'hand'") && sent.length === 0,
  "легальное заклинание по-прежнему переходит к выбору цели");

reset({ phase: "attack", myBoard: [minion(1, { attacks_this_turn: 1 })] });
vm.runInContext("onBoardClick(match.view.players[0].board[0])", context);
check(elements.get("hint").textContent === "Существо уже атаковало в этот ход" &&
  sent.length === 0, "повторная атака объяснена без Intent");

reset({ phase: "attack", myBoard: [minion(1, { summoning_sick: true })] });
vm.runInContext("onBoardClick(match.view.players[0].board[0])", context);
check(elements.get("hint").textContent ===
  "Болезнь вызова: существо не атакует в ход выхода", "болезнь вызова объяснена");

reset({ phase: "attack", myBoard: [minion(1, { attack: 0 })] });
check(reason("attackAvailability(match.view.players[0].board[0]).reason") ===
  "Существо с атакой 0 не атакует", "нулевая атака объяснена");

reset({ phase: "attack", myBoard: [minion(1)],
  oppBoard: [minion(2, { keywords: ["taunt"] })] });
vm.runInContext("onBoardClick(match.view.players[0].board[0])", context);
const targetBefore = reason("JSON.stringify(match.view)");
vm.runInContext("onTargetClick('hero')", context);
check(elements.get("hint").textContent === "Эта цель недоступна для выбранного действия" &&
  reason("JSON.stringify(match.view)") === targetBefore && reason("match.seq") === 11 &&
  sent.length === 0 && reason("selected !== null"),
  "нелегальная цель объяснена без Intent и отмены выбора");

console.log("все тесты доступности действий OK");
