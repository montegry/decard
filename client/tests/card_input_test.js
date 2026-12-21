/* P1: клавиатура, contextmenu и долгое touch-нажатие карты без action/Intent.
   Запуск: node client/tests/card_input_test.js */
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const file = path.join(__dirname, "..", "client.js");
const original = fs.readFileSync(file, "utf8");
const source = original.replace(/\ninit\(\);\s*$/, "\n");
let checks = 0;
function check(condition, label) {
  assert.ok(condition, label); checks++; console.log("ok -", label);
}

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
    this.tagName = tag.toUpperCase(); this.children = []; this.attributes = {};
    this.style = {}; this.dataset = {}; this.classList = new ClassList();
    this.hidden = false; this.textContent = ""; this._innerHTML = "";
  }
  set className(value) {
    this._className = value;
    this.classList.values = new Set(String(value).split(/\s+/).filter(Boolean));
  }
  get className() { return this._className || ""; }
  set innerHTML(value) { this._innerHTML = String(value); if (!value) this.children = []; }
  get innerHTML() { return this._innerHTML; }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name]; }
  appendChild(child) { child.parentNode = this; this.children.push(child); return child; }
  contains(other) { return other === this || this.children.some(child => child.contains(other)); }
}
const elements = new Map();
const byId = id => {
  if (!elements.has(id)) { const el = new Element(); el.id = id; elements.set(id, el); }
  return elements.get(id);
};
const timers = [];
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
  setTimeout(fn, ms) { const timer = { fn, ms, cleared: false }; timers.push(timer); return timer; },
  clearTimeout(timer) { if (timer) timer.cleared = true; },
  setInterval: () => 0, clearInterval() {}, WebSocket: function WebSocket() {},
  __actions: 0,
});
vm.runInContext(source, context, { filename: file });
vm.runInContext(`
  LAYOUT = null;
  testCard = { id: 21, name: "Filesystem", type: "mcp", cost: 5,
    attack: 6, health: 5, keywords: [] };
  testStats = { attack: 6, health: 5, keywords: [] };
  el = cardEl(testCard, testStats);
  bindMatchCard(el, () => { __actions++; });
`, context);
const el = vm.runInContext("el", context);
const detail = byId("cardDetail");
const key = value => ({ key: value, preventDefault() { this.prevented = true; } });
const fire = ms => timers.filter(timer => !timer.cleared && timer.ms === ms)
  .forEach(timer => { timer.cleared = true; timer.fn(); });

check(el.getAttribute("role") === "button" && el.tabIndex === 0 &&
  el.getAttribute("aria-label").includes("Filesystem") &&
  el.getAttribute("aria-keyshortcuts") === "i",
  "карта имеет роль, фокус, доступное имя и подсказку клавиши");
el.onkeydown(key("Enter"));
el.onkeydown(key(" "));
check(vm.runInContext("__actions", context) === 2,
  "Enter и пробел вызывают исходное действие");
el.onkeydown(key("i"));
check(vm.runInContext("__actions", context) === 2 && !detail.hidden &&
  detail.classList.contains("pinned") && detail.getAttribute("role") === "dialog" &&
  detail.children.some(child => child.id === "btnCardDetailClose"),
  "I открывает доступный inspector без действия");
detail.children.find(child => child.id === "btnCardDetailClose").onclick();
check(detail.hidden && !detail.classList.contains("pinned"),
  "inspector имеет явное закрытие");

let prevented = false;
el.oncontextmenu({ preventDefault() { prevented = true; } });
check(prevented && !detail.hidden && vm.runInContext("__actions", context) === 2,
  "contextmenu открывает подробности без действия");
vm.runInContext("hideDetail()", context);
el.onpointerdown({ pointerType: "touch", clientX: 20, clientY: 20 });
fire(480);
check(!detail.hidden && vm.runInContext("__actions", context) === 2,
  "долгое touch-нажатие открывает inspector без действия");
el.onpointerup({ pointerType: "touch", clientX: 20, clientY: 20 });
el.onclick();
check(vm.runInContext("__actions", context) === 2,
  "click после долгого нажатия подавлен один раз");
el.onclick();
check(vm.runInContext("__actions", context) === 3,
  "следующий обычный click снова выполняет действие");

vm.runInContext("hideDetail()", context);
el.onpointerdown({ pointerType: "touch", clientX: 20, clientY: 20 });
el.onpointermove({ pointerType: "touch", clientX: 50, clientY: 20 });
fire(480);
check(detail.hidden && vm.runInContext("__actions", context) === 3,
  "движение пальца отменяет долгое нажатие и не открывает inspector");
check(source.includes('document.querySelectorAll("#myHand .card, #myBoard .card, #oppBoard .card")'),
  "обёртка применяется ко всем картам руки и обеих сторон стола");

console.log(`CARD_INPUT checks=${checks}`);
