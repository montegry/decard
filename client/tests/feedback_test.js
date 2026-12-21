/* W5 game-feel: DOM-эффекты не влияют на состояние и не блокируют ввод.
   Запуск: node client/tests/feedback_test.js */
"use strict";

const fs = require("fs");
const path = require("path");
const {
  diffStates, runAnimations, configureFeedback, cancelAnimations,
} = require("../anim.js");

class FakeClassList {
  constructor(el) { this.el = el; this.values = new Set(); }
  add(...names) { names.forEach(name => this.values.add(name)); this.sync(); }
  remove(...names) { names.forEach(name => this.values.delete(name)); this.sync(); }
  toggle(name, force) {
    const on = force === undefined ? !this.values.has(name) : Boolean(force);
    if (on) this.values.add(name); else this.values.delete(name);
    this.sync();
    return on;
  }
  contains(name) { return this.values.has(name); }
  sync() { this.el.className = [...this.values].join(" "); }
  setFromString(value) {
    this.values = new Set(String(value || "").split(/\s+/).filter(Boolean));
    this.el.className = [...this.values].join(" ");
  }
}

let nextElementId = 1;
class FakeElement {
  constructor(tag = "div") {
    this.tagName = tag.toUpperCase();
    this.id = `fake-${nextElementId++}`;
    this.style = {};
    this.dataset = {};
    this.children = [];
    this.parentNode = null;
    this.textContent = "";
    this.disabled = false;
    this.rect = { left: 100, top: 100, width: 80, height: 112 };
    this.classList = new FakeClassList(this);
    this.animations = [];
    this.offsetWidth = 80;
  }
  set className(value) {
    this._className = value;
    if (this.classList)
      this.classList.values = new Set(String(value || "").split(/\s+/).filter(Boolean));
  }
  get className() { return this._className || ""; }
  appendChild(child) {
    if (child.parentNode) child.remove();
    child.parentNode = this;
    this.children.push(child);
    return child;
  }
  remove() {
    if (!this.parentNode) return;
    const at = this.parentNode.children.indexOf(this);
    if (at >= 0) this.parentNode.children.splice(at, 1);
    this.parentNode = null;
  }
  getBoundingClientRect() { return { ...this.rect }; }
  animate(keyframes, options) {
    const animation = {
      keyframes, options, cancelled: false, onfinish: null,
      cancel() { this.cancelled = true; },
    };
    this.animations.push(animation);
    return animation;
  }
}

const body = new FakeElement("body");
global.document = {
  body,
  createElement: tag => new FakeElement(tag),
};
global.window = { ASSETS: { cards: {}, ui: {}, fx: {} } };

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let checks = 0;
function check(condition, label) {
  if (!condition) throw new Error(label);
  checks++;
  console.log("ok -", label);
}
function transients(selector) {
  const cls = selector.replace(/^\./, "");
  return body.children.filter(el => el.classList.contains(cls));
}
function reset() {
  cancelAnimations();
  configureFeedback({ reduceMotion: false, reduceFlash: false, reduceShake: false });
  body.children.slice().forEach(el => el.remove());
}

function makeContext() {
  const attacker = new FakeElement();
  const target = new FakeElement();
  const summoned = new FakeElement();
  const hero0 = new FakeElement(), hero1 = new FakeElement();
  const table = new FakeElement(), turn = new FakeElement(), button = new FakeElement("button");
  target.rect = { left: 300, top: 180, width: 80, height: 112 };
  hero1.rect = { left: 300, top: 20, width: 240, height: 60 };
  const byIid = { 1: attacker, 2: target, 3: summoned };
  return {
    attacker, target, summoned, hero0, hero1, table, turn, button,
    ctx: {
      seat: 0,
      capturePrev: {
        hand: [{ left: 20, top: 500, width: 80, height: 112 }],
        oppHand: { left: 20, top: 20, width: 240, height: 60 },
        2: target.getBoundingClientRect(),
      },
      el: iid => byIid[iid] || null,
      heroEl: seat => seat === 0 ? hero0 : hero1,
      tableEl: () => table,
      turnEl: () => turn,
      actionEls: () => [button],
      deckEl: () => null,
      handEls: () => [],
      playCard: () => new FakeElement(),
      deathCard: () => new FakeElement(),
    },
  };
}

(async () => {
  reset();
  let { ctx, button } = makeContext();
  runAnimations([{ type: "play", seat: 0, card_id: 23, hand_index: 0, iid: 3 }], ctx);
  check(transients(".ghost-play").length === 1, "розыгрыш создаёт перемещающийся DOM-клон");
  check(button.disabled === false, "анимация не блокирует кнопку действия");
  await sleep(450);
  check(transients(".ghost-play").length === 0, "DOM-клон удаляется после завершения");

  reset();
  ({ ctx } = makeContext());
  const hit = { type: "damage", seat: 1, iid: 2, amount: 2 };
  runAnimations([hit], ctx);
  const firstFloat = transients(".float-num")[0];
  await sleep(30);
  runAnimations([{ ...hit, amount: 3 }], ctx);
  const floats = transients(".float-num");
  check(firstFloat.parentNode === null && floats.length === 1 && floats[0].textContent === "-3",
    "быстрый повтор заменяет число урона той же цели");
  await sleep(1050);
  check(transients(".float-num").length === 0, "таймер старого эффекта не удаляет новый преждевременно");

  reset();
  let fixture = makeContext();
  ctx = fixture.ctx;
  const attack = { type: "attack", seat: 0, iid: 1, target: 2 };
  runAnimations([attack], ctx);
  const firstLunge = fixture.attacker.animations[0];
  await sleep(30);
  runAnimations([attack], ctx);
  check(firstLunge.cancelled && fixture.attacker.animations.length === 2,
    "повторная атака отменяет предыдущий WAAPI-запуск");
  await sleep(500);
  check(fixture.attacker.style.transform === "" &&
    !fixture.attacker.classList.contains("anim-attacker") &&
    !fixture.target.classList.contains("anim-target-hit"),
    "после повторов нет смещения и конкурирующих классов");

  reset();
  fixture = makeContext(); ctx = fixture.ctx;
  runAnimations([hit, { type: "effect", seat: 0, iid: 2, card_id: 68, label: "SEO · Урон" },
    { type: "turn", active: 0, turn: 2 }], ctx);
  check(body.children.length > 0, "перед отменой временные эффекты существуют");
  cancelAnimations();
  check(body.children.length === 0 && !fixture.target.classList.contains("anim-damage") &&
    !fixture.turn.classList.contains("anim-turn"), "cancelAnimations полностью очищает FX и классы");

  reset();
  configureFeedback({ reduceMotion: true });
  fixture = makeContext(); ctx = fixture.ctx;
  runAnimations([{ type: "play", seat: 0, card_id: 23, hand_index: 0, iid: 3 },
    attack, { type: "effect", seat: 0, iid: 2, card_id: 68, label: "SEO · Урон" }], ctx);
  check(transients(".ghost-play").length === 0 && fixture.attacker.animations.length === 0,
    "reduce motion отключает перемещение карты и lunge");
  check(transients(".effect-tag").length === 1 && transients(".effect-tag")[0].classList.contains("reduced"),
    "reduce motion сохраняет минимальную текстовую подпись эффекта");

  reset();
  configureFeedback({ reduceFlash: true });
  fixture = makeContext(); ctx = fixture.ctx;
  runAnimations([{ ...hit, iid: "hero", seat: 1 }], ctx);
  check(transients(".fx-sprite").length === 0 && transients(".hit-flash").length === 0 &&
    fixture.hero1.classList.contains("anim-damage") && transients(".float-num").length === 1,
    "reduce flash убирает вспышки и оставляет рамку с числом урона");

  reset();
  configureFeedback({ reduceShake: true });
  fixture = makeContext(); ctx = fixture.ctx;
  runAnimations([{ type: "damage", seat: 1, iid: "hero", amount: 25, lethal: true }], ctx);
  check(!fixture.table.classList.contains("anim-table-shake"),
    "reduce shake запрещает даже летальную тряску");

  reset();
  const minion = (iid, hp, extra = {}) => ({ instance_id: iid, card_id: 21,
    attack: 2, health: hp, keywords: [], attacks_this_turn: 0, ...extra });
  const prev = { turn: 1, active_player: 0, phase: "play", players: [
    { hero_hp: 25, hand: [68], board: [] },
    { hero_hp: 25, hand: null, board: [minion(2, 4)] },
  ] };
  const next = JSON.parse(JSON.stringify(prev));
  next.players[0].hand = [];
  next.players[1].hero_hp = 23;
  const before = JSON.stringify({ prev, next });
  const catalog = { 68: { id: 68, name: "Web Scraping", spell: { kind: "burn", dmg: 2 } } };
  const events = diffStates(prev, next,
    [{ seq: 2, actor: 0, kind: "play_card", card_id: 68 }], catalog);
  const effect = events.find(event => event.type === "effect");
  check(effect && effect.iid === "hero" && effect.effect_seat === 1,
    "эффект burn по герою привязан к герою оппонента");
  check(JSON.stringify({ prev, next }) === before, "diffStates не мутирует авторитетные view");

  const css = fs.readFileSync(path.join(__dirname, "..", "style.css"), "utf8");
  check(/\.ghost-play[\s\S]*?pointer-events:\s*none/.test(css) &&
    /\.float-num[\s\S]*?pointer-events:\s*none/.test(css) &&
    /\.effect-tag[\s\S]*?pointer-events:\s*none/.test(css),
    "временные визуальные слои пропускают ввод мышью");
  const visualCss = fs.readFileSync(path.join(__dirname, "..", "visual.css"), "utf8");
  const damageFrames = visualCss.slice(visualCss.lastIndexOf("@keyframes impact-damage"));
  check(damageFrames.includes("filter: brightness(1.45)") &&
    !damageFrames.includes("translateX"),
    "финальный эффект урона подсвечивает цель без бокового смещения");
  const tableFrames = visualCss.slice(visualCss.lastIndexOf("@keyframes table-impact"));
  check(tableFrames.includes("filter: brightness(1.12)") &&
    !tableFrames.includes("translateX"),
    "финальный летальный отклик не сдвигает игровой стол");
  reset();
  console.log(`FEEDBACK checks=${checks}`);
})().catch(error => { console.error(error); reset(); process.exitCode = 1; });
