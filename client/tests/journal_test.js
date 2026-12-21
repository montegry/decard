/* P1: текст журнала только из публичных view/actions, без сети и DOM.
   Запуск: node client/tests/journal_test.js */
"use strict";

const assert = require("assert");
const { journalEntriesForEvents } = require("../journal.js");
let checks = 0;
function check(condition, label) {
  assert.ok(condition, label); checks++; console.log("ok -", label);
}

const catalog = {
  21: { id: 21, name: "Filesystem" },
  22: { id: 22, name: "Brave Search" },
  61: { id: 61, name: "Prompt Engineering" },
};
const prevView = { players: [
  { board: [{ instance_id: 1, card_id: 21 }], hero_hp: 25 },
  { board: [{ instance_id: 2, card_id: 22 }], hero_hp: 25 },
] };
const nextView = { players: [
  { board: [{ instance_id: 1, card_id: 21 }], hero_hp: 25 },
  { board: [], hero_hp: 21 },
] };
const events = [
  { type: "play", seat: 0, card_id: 21, iid: 1 },
  { type: "summon", seat: 0, card_id: 21, iid: 1 },
  { type: "effect", seat: 0, card_id: 61, label: "Prompt Engineering · Усиление" },
  { type: "attack", seat: 0, iid: 1, target: 2 },
  { type: "damage", seat: 1, iid: 2, amount: 4 },
  { type: "death", seat: 1, card_id: 22 },
  { type: "damage", seat: 1, iid: "hero", amount: 4, lethal: true },
  { type: "buff", seat: 0, iid: 1, atk: 2, hp: 2 },
  { type: "draw", seat: 0, count: 2 },
  { type: "turn", active: 1, turn: 8 },
];
const entries = journalEntriesForEvents(events,
  { prevView, nextView, catalog, seat: 0, oppName: "Бот" });

check(entries.length === 9 && !entries.some(entry => entry.text.includes("на столе")),
  "summon не дублирует розыгрыш той же карты");
check(entries[0].kind === "action" && entries[0].text === "Вы сыграли Filesystem",
  "действие игрока названо картой");
check(entries[1].kind === "effect" && entries[1].text.includes("Усиление"),
  "триггер отмечен как эффект");
check(entries[2].kind === "combat" && entries[2].text === "Вы: Filesystem → Brave Search",
  "атака восстанавливает имена по предыдущему и следующему view");
check(entries[3].text === "Brave Search: −4 HP" && entries[4].text === "Brave Search погиб",
  "урон и гибель остаются отдельными боевыми записями");
check(entries[5].text.includes("Бот") && entries[5].text.includes("летально"),
  "урон героя и летальный исход видны текстом");
check(entries[6].text === "Filesystem: +2/+2" && entries[7].text === "Вы: добор 2",
  "бафф и добор не зависят от цвета");
check(entries[8].kind === "system" && entries[8].text === "Ход 8: оппонента",
  "смена хода понятна без цветового кодирования");

const partialView = { players: [
  { board: [], hero_hp: 25 },
  { board: [{ instance_id: 2, card_id: 22 }], hero_hp: 25 },
] };
const restored = journalEntriesForEvents(events,
  { prevView: null, nextView: partialView, catalog, seat: 0, oppName: "Бот" });
check(restored[2].text.includes("Существо #1") && restored[2].text.includes("Brave Search"),
  "отсутствие прежнего view не выдумывает имя погибшего атакующего");

console.log(`JOURNAL checks=${checks}`);
