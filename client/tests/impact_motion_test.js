/* Перенос поведения Decard Impact без изменения GameState.
   Запуск: node client/tests/impact_motion_test.js */
"use strict";

const {
  runAnimations, configureFeedback, cancelAnimations,
  captureLayout, runLayoutAnimations,
} = require("../anim.js");

class FakeClassList {
  constructor(el) { this.el = el; this.values = new Set(); }
  add(...names) { names.forEach(name => this.values.add(name)); this.sync(); }
  remove(...names) { names.forEach(name => this.values.delete(name)); this.sync(); }
  toggle(name, force) {
    const on = force === undefined ? !this.values.has(name) : Boolean(force);
    if (on) this.values.add(name); else this.values.delete(name);
    this.sync(); return on;
  }
  contains(name) { return this.values.has(name); }
  sync() { this.el._className = [...this.values].join(" "); }
}
class FakeElement {
  constructor(tag = "div") {
    this.tagName = tag.toUpperCase();
    this.style = {
      setProperty: (name, value) => { this.style[name] = value; },
    };
    this.dataset = {};
    this.children = [];
    this.parentNode = null;
    this.classList = new FakeClassList(this);
    this.animations = [];
    this.rect = { left: 100, top: 100, width: 80, height: 112 };
    this.offsetWidth = 80;
  }
  set className(value) {
    this._className = value;
    this.classList.values = new Set(String(value || "").split(/\s+/).filter(Boolean));
  }
  get className() { return this._className || ""; }
  appendChild(child) {
    if (child.parentNode) child.remove();
    child.parentNode = this; this.children.push(child); return child;
  }
  remove() {
    if (!this.parentNode) return;
    this.parentNode.children.splice(this.parentNode.children.indexOf(this), 1);
    this.parentNode = null;
  }
  getBoundingClientRect() { return { ...this.rect }; }
  animate(keyframes, options) {
    const animation = {
      keyframes, options, cancelled: false, onfinish: null,
      cancel() { this.cancelled = true; },
    };
    this.animations.push(animation); return animation;
  }
}

const body = new FakeElement("body");
global.document = { body, createElement: tag => new FakeElement(tag) };
global.window = { ASSETS: { cards: {}, ui: {}, fx: {} } };
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let checks = 0;
function check(condition, label) {
  if (!condition) throw new Error(label);
  checks++; console.log("ok -", label);
}
function transients(name) {
  return body.children.filter(el => el.classList.contains(name));
}
function reset() {
  cancelAnimations();
  configureFeedback({ reduceMotion: false, reduceFlash: false, reduceShake: false });
  body.children.slice().forEach(el => el.remove());
}
function makeContext() {
  const attacker = new FakeElement(), target = new FakeElement();
  const hero0 = new FakeElement(), hero1 = new FakeElement(), turn = new FakeElement();
  target.rect = { left: 300, top: 180, width: 80, height: 112 };
  const byIid = { 1: attacker, 2: target };
  return { attacker, target, hero0, hero1, turn, ctx: {
    seat: 0,
    capturePrev: { 2: target.getBoundingClientRect(), hand: [], oppHand: null },
    el: iid => byIid[iid] || null,
    heroEl: seat => seat === 0 ? hero0 : hero1,
    tableEl: () => new FakeElement(),
    turnEl: () => turn,
    actionEls: () => [],
    deckEl: () => null,
    handEls: () => [],
    playCard: () => new FakeElement(),
    deathCard: () => new FakeElement(),
  } };
}

(async () => {
  reset();
  const card = new FakeElement();
  card.dataset.slide = "hand-23-0";
  card.offsetLeft = 100; card.offsetTop = 500;
  const root = { querySelectorAll: selector => selector === "[data-slide]" ? [card] : [] };
  const before = captureLayout(root);
  card.offsetLeft = 40;
  runLayoutAnimations(before, root);
  check(card.animations.length === 1 &&
    card.animations[0].keyframes[0].translate === "60px 0px" &&
    card.animations[0].options.duration === 280,
    "FLIP сохраняет идентичность карты и плавно сдвигает её на новое место");
  const firstSlide = card.animations[0];
  runLayoutAnimations(before, root);
  check(firstSlide.cancelled && card.animations.length === 2,
    "повторная перестановка отменяет прежний FLIP без конкурирующего движения");
  await sleep(420);
  check(card.style.translate === "", "после FLIP не остаётся inline-смещения");

  reset();
  let fixture = makeContext();
  runAnimations([{ type: "attack", seat: 0, iid: 1, target: 2 }], fixture.ctx);
  const lunge = fixture.attacker.animations[0];
  check(lunge.keyframes[1].transform.includes(`${200 * .18}px,${80 * .18}px`) &&
    lunge.keyframes[1].transform.includes("scale(1.05)") &&
    lunge.options.duration === 340,
    "атака повторяет короткий рывок Impact на 18% дистанции");
  check(transients("strike").length === 1 &&
    transients("strike")[0].style["--strike-angle"] !== undefined,
    "между атакующим и целью создаётся направленная линия удара");

  reset();
  fixture = makeContext();
  const hit = { type: "damage", seat: 1, iid: 2, amount: 3 };
  runAnimations([hit], fixture.ctx);
  const firstImpact = transients("impact-burst")[0];
  check(firstImpact && firstImpact.children.length === 15 &&
    fixture.target.classList.contains("anim-damage"),
    "попадание создаёт фиолетовый контакт, 15 осколков и отклик цели");
  runAnimations([{ ...hit, amount: 4 }], fixture.ctx);
  check(firstImpact.parentNode === null && transients("impact-burst").length === 1,
    "быстрый повтор заменяет старую вспышку той же цели");

  reset();
  fixture = makeContext();
  const death = { type: "death", seat: 1, iid: 2, card_id: 23, attack: 1, health: 2 };
  runAnimations([death], fixture.ctx);
  const firstGhost = transients("ghost-death")[0];
  check(firstGhost && firstGhost.animations[0].options.delay === 90 &&
    firstGhost.animations[0].options.duration === 255 &&
    firstGhost.animations[0].keyframes[1].transform === "scale(.72)",
    "гибель использует отдельный клон с задержкой 90 мс и затуханием 255 мс");
  runAnimations([death], fixture.ctx);
  check(firstGhost.parentNode === null && transients("ghost-death").length === 1,
    "повторная гибель не оставляет два ghost-элемента");
  await sleep(550);
  check(transients("ghost-death").length === 0, "ghost гарантированно удаляется по таймеру");

  reset();
  fixture = makeContext();
  runAnimations([{ type: "turn", active: 0, turn: 2 }], fixture.ctx);
  check(transients("turn-banner").length === 0 && fixture.turn.classList.contains("anim-turn"),
    "смена хода обозначается компактной строкой без перекрывающего баннера");
  await sleep(330);
  check(!fixture.turn.classList.contains("anim-turn"), "класс смены хода очищается");

  reset();
  configureFeedback({ reduceMotion: true, reduceFlash: true, reduceShake: true });
  fixture = makeContext();
  runAnimations([{ type: "attack", seat: 0, iid: 1, target: 2 }, hit], fixture.ctx);
  check(fixture.attacker.animations.length === 0 && transients("strike").length === 0 &&
    transients("impact-burst").length === 0 && transients("float-num").length === 1,
    "доступный режим убирает движение и вспышки, но сохраняет число урона");

  reset();
  console.log(`IMPACT_MOTION checks=${checks}`);
})().catch(error => { console.error(error); reset(); process.exitCode = 1; });
