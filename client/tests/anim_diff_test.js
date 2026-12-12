/* Тест diffStates (W5-anim): node client/tests/anim_diff_test.js */
"use strict";
const { diffStates } = require("../anim.js");

const M = (iid, atk, hp, extra = {}) =>
  ({ instance_id: iid, card_id: 21, attack: atk, health: hp,
     keywords: [], summoning_sick: false, attacks_this_turn: 0, ...extra });
const view = (p0, p1, turn = 1, active = 0, hp0 = 25, hp1 = 25) =>
  ({ turn, active_player: active, phase: "play",
     players: [
       { hero_hp: hp0, board: p0, hand: [1, 2] },
       { hero_hp: hp1, board: p1, hand: [3, 4] },
     ] });

let failed = 0;
function eq(actual, expected, label) {
  const a = JSON.stringify(actual), e = JSON.stringify(expected);
  if (a === e) console.log("ok -", label);
  else { failed++; console.log("FAIL -", label, "\n  ждали:", e, "\n  есть:", a); }
}
const types = (evs) => evs.map(e => e.type);

// 1. призыв существа
let evs = diffStates(view([], []), view([M(1, 2, 3)], []));
eq(types(evs), ["summon"], "призыв: одно событие summon");

// 2. смерть существа
evs = diffStates(view([], [M(5, 4, 4)]), view([], []));
eq(types(evs), ["death"], "смерть: одно событие death");
eq(evs[0].seat, 1, "смерть: seat оппонента");

// 3. урон по существу + атакующий
evs = diffStates(
  view([M(1, 3, 3)], [M(2, 2, 5)]),
  view([M(1, 3, 3, { attacks_this_turn: 1 })], [M(2, 2, 2)]));
eq(types(evs).sort(), ["attack", "damage"], "размен: attack + damage");
eq(evs.find(e => e.type === "attack").target, 2, "цель атаки — пострадавшее существо");
eq(evs.find(e => e.type === "damage").amount, 3, "урон = потеря HP");

// 4. урон по герою
evs = diffStates(
  view([M(1, 4, 4)], [], 1, 0, 25, 25),
  view([M(1, 4, 4, { attacks_this_turn: 1 })], [], 1, 0, 25, 21));
eq(types(evs).sort(), ["attack", "damage"], "лицо: attack + damage по герою");
eq(evs.find(e => e.type === "attack").target, "hero", "цель — hero");

// 5. бафф
evs = diffStates(view([M(1, 2, 3)], []), view([M(1, 4, 5)], []));
eq(types(evs), ["buff"], "бафф: одно событие buff");
eq([evs[0].atk, evs[0].hp], [2, 2], "бафф +2/+2");

// 6. добор
evs = diffStates(
  view([], []), { ...view([], []), players: [
    { hero_hp: 25, board: [], hand: [1, 2, 3] },
    { hero_hp: 25, board: [], hand: [3, 4] }] });
eq(types(evs), ["draw"], "добор: одно событие draw");

// 7. смена хода
evs = diffStates(view([], [], 1, 0), view([], [], 2, 1));
eq(types(evs), ["turn"], "смена хода: одно событие turn");
eq(evs[0].active, 1, "активен игрок 1");

// 8. без изменений — без событий
const v = view([M(1, 2, 3)], [M(2, 3, 2)]);
eq(diffStates(v, JSON.parse(JSON.stringify(v))), [], "нет дельты — нет событий");

// 9. null-предыдущий — без событий (первый state)
eq(diffStates(null, v), [], "первый state без анимаций");

console.log(failed ? `\n${failed} FAIL` : "\nвсе тесты diffStates OK");
process.exit(failed ? 1 : 0);
