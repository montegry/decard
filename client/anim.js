/* Decard — Tier-1 анимации (art/ANIMATION.md): дельта state → события,
   исполнение на CSS/WAAPI. Без ассетов; спрайты (Tier 2) подключатся позже
   с откатом на эти анимации. */
"use strict";

// ---------------------------------------------------------------- дельта
/* Сравнивает предыдущий и новый view, возвращает события анимаций.
   Чистая функция — тестируется в node (tests/anim_diff_test.js). */
function diffStates(prev, next) {
  const events = [];
  if (!prev || !next) return events;

  for (let seat = 0; seat < 2; seat++) {
    const pb = prev.players[seat].board, nb = next.players[seat].board;
    const prevById = {}, nextById = {};
    pb.forEach(m => prevById[m.instance_id] = m);
    nb.forEach(m => nextById[m.instance_id] = m);

    // призыв: новое существо на столе
    nb.forEach(m => {
      if (!prevById[m.instance_id])
        events.push({ type: "summon", seat, iid: m.instance_id });
    });
    // смерть: существо исчезло
    pb.forEach((m, pos) => {
      if (!nextById[m.instance_id])
        events.push({ type: "death", seat, iid: m.instance_id, pos,
                      card_id: m.card_id, attack: m.attack, health: m.health,
                      keywords: m.keywords });
    });
    // урон/бафф по оставшимся
    nb.forEach(m => {
      const o = prevById[m.instance_id];
      if (!o) return;
      if (m.health < o.health)
        events.push({ type: "damage", seat, iid: m.instance_id,
                      amount: o.health - m.health });
      if (m.attack > o.attack || m.health > o.health)
        events.push({ type: "buff", seat, iid: m.instance_id,
                      atk: m.attack - o.attack, hp: m.health - o.health });
      // атакующий: счётчик атак вырос
      if (m.attacks_this_turn > o.attacks_this_turn) {
        // цель: у кого упало здоровье (существо оппонента или герой)
        const opp = 1 - seat;
        const hurt = next.players[opp].board.find(x => {
          const ox = (prev.players[opp].board || [])
            .find(y => y.instance_id === x.instance_id);
          return ox && x.health < ox.health;
        });
        const heroHurt = next.players[opp].hero_hp < prev.players[opp].hero_hp;
        events.push({ type: "attack", seat, iid: m.instance_id,
                      target: hurt ? hurt.instance_id
                           : heroHurt ? "hero" : null });
      }
    });
    // урон по герою
    if (next.players[seat].hero_hp < prev.players[seat].hero_hp)
      events.push({ type: "damage", seat, iid: "hero",
                    amount: prev.players[seat].hero_hp - next.players[seat].hero_hp });
    // добор: рука выросла (только у своего seat видна рука)
    const ph = prev.players[seat].hand, nh = next.players[seat].hand;
    if (ph && nh && nh.length > ph.length)
      events.push({ type: "draw", seat, count: nh.length - ph.length });
  }
  // смена хода
  if (prev.turn !== next.turn || prev.active_player !== next.active_player)
    events.push({ type: "turn", active: next.active_player, turn: next.turn });
  return events;
}

// ---------------------------------------------------------------- исполнение
const ANIM = { summon: 450, lunge: 500, float: 1100, death: 750, banner: 1500 };

/* Запуск анимаций после render(). ctx: {seat, el(iid)->элемент существа|null,
   heroEl(seat), boardEl(seat), deckEl(seat), deathCard(card-like)->HTMLElement} */
function runAnimations(events, ctx) {
  const rects = ctx.capturePrev || {};
  const damaged = new Set(events.filter(e => e.type === "damage")
    .map(e => e.iid));
  for (const ev of events) {
    if (ev.type === "summon") {
      const el = ctx.el(ev.iid);
      if (el) {
        el.classList.add("anim-summon");
        fxSprite("FX-006", el.getBoundingClientRect());   // призвание
      }
    } else if (ev.type === "draw" && ev.seat === ctx.seat) {
      // последние count карт руки — прилетают
      ctx.handEls(-ev.count).forEach(el => el.classList.add("anim-draw"));
      const deck = ctx.deckEl && ctx.deckEl(ev.seat);
      if (deck) fxSprite("FX-004", deck.getBoundingClientRect());
    } else if (ev.type === "damage") {
      floatNum(ev, `-${ev.amount}`, "dmg", ctx, rects);
      if (ev.iid === "hero") {                            // удар по герою
        const r = ctx.heroEl(ev.seat).getBoundingClientRect();
        fxSprite("FX-008", r, "big");
      }
    } else if (ev.type === "buff") {
      floatNum(ev, `+${ev.atk}/+${ev.hp}`, "buf", ctx, rects);
      const r = anchorRect(ev, ctx, rects);
      if (r) fxSprite("FX-002", r);
    } else if (ev.type === "death") {
      ghostDeath(ev, ctx, rects);
      const r = rects[ev.iid];
      // смерть без урона на этом существе — устранение (removal)
      if (r) fxSprite(damaged.has(ev.iid) ? "FX-007" : "FX-005", r);
    } else if (ev.type === "attack") {
      lunge(ev, ctx, rects);
      const from = ctx.el(ev.iid);
      if (from) fxSprite("FX-009", from.getBoundingClientRect());
    } else if (ev.type === "turn") {
      banner(ev.active === ctx.seat ? "Ваш ход" : "Ход оппонента",
             ev.active === ctx.seat);
    }
  }
}

// ---------------------------------------------------------------- Tier-2 FX
/* Спрайт-эффект поверх rect (assets/fx/FX-xxx). Нет ассета → молча откат
   на Tier-1 (CSS-анимации выше продолжают работать). Возвращает bool.
   Манифест: строка (legacy) или {src, cols, rows, w, h} для шита /
   {src, animated, dur, w, h} для gif — тогда кадры играет сам браузер. */
const FX_FRAME_MS = 110;                 // мс на кадр шита
const FX_SIZE = { base: 200, big: 300, lethal: 460 };  // высота кадра, px

function fxSprite(key, rect, cls) {
  const A = window.ASSETS;
  const meta = A && A.fx && A.fx[key];
  if (!meta || !rect) return false;
  const m = typeof meta === "string" ? { src: meta } : meta;
  const cx = rect.left + rect.width / 2;
  const cy = rect.top + rect.height / 2;

  if (m.animated) {                      // gif/webp-анимация: играет сама
    const img = document.createElement("img");
    img.className = "fx-sprite" + (cls ? " " + cls : "");
    img.src = m.src; img.alt = ""; img.draggable = false;
    sizeFx(img, m, cls);
    img.style.left = cx + "px"; img.style.top = cy + "px";
    document.body.appendChild(img);
    fadeRemove(img, (m.dur || 900) + 150);
    return true;
  }

  const cols = m.cols || 1, rows = m.rows || 1;
  if (cols * rows === 1) {               // статичная картинка
    const img = document.createElement("img");
    img.className = "fx-sprite" + (cls ? " " + cls : "");
    img.src = m.src; img.alt = ""; img.draggable = false;
    sizeFx(img, m, cls);
    img.style.left = cx + "px"; img.style.top = cy + "px";
    document.body.appendChild(img);
    fadeRemove(img, 700);
    return true;
  }

  // спрайт-шит: div с background-position, кадры — таймером
  const el = document.createElement("div");
  el.className = "fx-sprite sheet" + (cls ? " " + cls : "");
  el.style.backgroundImage = `url("${m.src}")`;
  el.style.backgroundSize = `${cols * 100}% ${rows * 100}%`;
  sizeFx(el, { w: m.w / cols, h: m.h / rows }, cls);
  el.style.left = cx + "px"; el.style.top = cy + "px";
  document.body.appendChild(el);

  const frames = cols * rows;
  let i = 0;
  const step = () => {
    const c = i % cols, r = Math.floor(i / cols);
    const px = cols > 1 ? (c / (cols - 1)) * 100 : 0;
    const py = rows > 1 ? (r / (rows - 1)) * 100 : 0;
    el.style.backgroundPosition = `${px}% ${py}%`;
    i++;
    if (i < frames) timer = setTimeout(step, FX_FRAME_MS);
    else fadeRemove(el, 250);
  };
  let timer = setTimeout(step, 0);
  return true;
}

/* Высота из FX_SIZE по классу, ширина — по пропорции кадра. */
function sizeFx(el, frame, cls) {
  const h = FX_SIZE[cls] || FX_SIZE.base;
  el.style.height = h + "px";
  el.style.width = (frame.w && frame.h)
    ? Math.round(h * frame.w / frame.h) + "px" : h + "px";
}

function fadeRemove(el, afterMs) {
  setTimeout(() => {
    el.classList.add("fx-fade");
    setTimeout(() => el.remove(), 400);
  }, afterMs);
}

function anchorRect(ev, ctx, rects) {
  if (ev.iid === "hero") return ctx.heroEl(ev.seat).getBoundingClientRect();
  const el = ctx.el(ev.iid);
  if (el) return el.getBoundingClientRect();
  return rects[ev.iid] || null;  // существо могло умереть — старые координаты
}

function floatNum(ev, text, cls, ctx, rects) {
  const r = anchorRect(ev, ctx, rects);
  if (!r) return;
  const n = document.createElement("div");
  n.className = "float-num " + cls;
  n.textContent = text;
  n.style.left = (r.left + r.width / 2) + "px";
  n.style.top = r.top + "px";
  document.body.appendChild(n);
  setTimeout(() => n.remove(), ANIM.float + 100);
}

function ghostDeath(ev, ctx, rects) {
  const r = rects[ev.iid];
  if (!r) return;
  const g = ctx.deathCard(ev);
  g.classList.add("ghost-death");
  g.style.left = r.left + "px";
  g.style.top = r.top + "px";
  g.style.width = r.width + "px";
  document.body.appendChild(g);
  setTimeout(() => g.remove(), ANIM.death + 100);
}

function lunge(ev, ctx, rects) {
  const from = ctx.el(ev.iid);
  if (!from) return;
  const targetRect = ev.target
    ? anchorRect({ iid: ev.target, seat: 1 - ev.seat }, ctx, rects)
    : null;
  if (!targetRect) return;
  const a = from.getBoundingClientRect();
  const dx = (targetRect.left + targetRect.width / 2) - (a.left + a.width / 2);
  const dy = (targetRect.top + targetRect.height / 2) - (a.top + a.height / 2);
  from.animate(
    [{ transform: "translate(0,0)" },
     { transform: `translate(${dx * 0.7}px, ${dy * 0.7}px)` },
     { transform: "translate(0,0)" }],
    { duration: ANIM.lunge, easing: "ease-in-out" });
  flashAt(targetRect);
}

function flashAt(r) {
  const f = document.createElement("div");
  f.className = "hit-flash";
  f.style.left = (r.left + r.width / 2) + "px";
  f.style.top = (r.top + r.height / 2) + "px";
  document.body.appendChild(f);
  setTimeout(() => f.remove(), 500);
}

function banner(text, mine) {
  const b = document.createElement("div");
  b.className = "turn-banner" + (mine ? " mine" : "");
  b.textContent = text;
  document.body.appendChild(b);
  setTimeout(() => b.remove(), ANIM.banner);
}

// экспорт для node-тестов (DOM-функции там не вызываются)
if (typeof module !== "undefined" && module.exports)
  module.exports = { diffStates };
