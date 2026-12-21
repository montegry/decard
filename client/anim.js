/* Decard — дискретные визуальные события поверх авторитетного GameState.
   Никаких изменений view, RNG или правил: только DOM-клоны, CSS и WAAPI. */
"use strict";

// ---------------------------------------------------------------- дельта
const SPELL_FEEDBACK = {
  burn: "Урон", buff: "Усиление", buff_all: "Усиление всех",
  draw: "Добор карт", removal: "Устранение", gain_mana: "+1 мана",
};

function boardMap(view, seat) {
  const result = {};
  (view.players[seat].board || []).forEach(m => result[m.instance_id] = m);
  return result;
}

function effectLabel(card) {
  if (!card) return "Эффект активирован";
  if (card.spell) {
    const label = SPELL_FEEDBACK[card.spell.kind] || "Эффект";
    return `${card.name} · ${label}`;
  }
  return `${card.name} · Добор при розыгрыше`;
}

function inferSpellTarget(prev, next, seat, card) {
  if (!card || !card.spell) return null;
  const kind = card.spell.kind;
  if (["buff_all", "draw", "gain_mana"].includes(kind)) return "self";
  const targetSeat = kind === "buff" ? seat : 1 - seat;
  if (kind === "burn" && next.players[1 - seat].hero_hp < prev.players[1 - seat].hero_hp)
    return "hero";
  const before = boardMap(prev, targetSeat), after = boardMap(next, targetSeat);
  const ids = Object.keys(before).map(Number);
  if (kind === "buff") {
    const changed = ids.find(iid => after[iid] &&
      (after[iid].attack > before[iid].attack || after[iid].health > before[iid].health));
    return changed || null;
  }
  const hurt = ids.find(iid => after[iid] && after[iid].health < before[iid].health);
  if (hurt) return hurt;
  const removed = ids.find(iid => !after[iid]);
  return removed || null;
}

/* actions — публичные метаданные incremental state из Server._visual_events.
   Без них сохраняется совместимый вывод событий из разницы двух view. */
function diffStates(prev, next, actions = [], catalog = {}) {
  const events = [];
  if (!prev || !next) return events;
  actions = Array.isArray(actions) ? actions : [];
  const attackActions = actions.filter(a => a && a.kind === "attack");
  const playActions = actions.filter(a => a && a.kind === "play_card");
  const deadCombatDamage = [];

  for (let seat = 0; seat < 2; seat++) {
    const pb = prev.players[seat].board || [], nb = next.players[seat].board || [];
    const prevById = boardMap(prev, seat), nextById = boardMap(next, seat);

    nb.forEach(m => {
      if (!prevById[m.instance_id])
        events.push({ type: "summon", seat, iid: m.instance_id,
                      card_id: m.card_id, attack: m.attack, health: m.health,
                      keywords: m.keywords || [] });
    });
    pb.forEach((m, pos) => {
      if (!nextById[m.instance_id])
        events.push({ type: "death", seat, iid: m.instance_id, pos,
                      card_id: m.card_id, attack: m.attack, health: m.health,
                      keywords: m.keywords || [] });
    });
    nb.forEach(m => {
      const old = prevById[m.instance_id];
      if (!old) return;
      if (m.health < old.health)
        events.push({ type: "damage", seat, iid: m.instance_id,
                      amount: old.health - m.health });
      if (m.attack > old.attack || m.health > old.health)
        events.push({ type: "buff", seat, iid: m.instance_id,
                      atk: m.attack - old.attack, hp: m.health - old.health });
      if (m.attacks_this_turn > old.attacks_this_turn) {
        const action = attackActions.find(a => a.actor === seat && a.attacker_id === m.instance_id);
        const opp = 1 - seat;
        const hurt = next.players[opp].board.find(x => {
          const ox = prevById && (prev.players[opp].board || [])
            .find(y => y.instance_id === x.instance_id);
          return ox && x.health < ox.health;
        });
        const heroHurt = next.players[opp].hero_hp < prev.players[opp].hero_hp;
        events.push({ type: "attack", seat, iid: m.instance_id,
                      target: action ? action.target
                           : hurt ? hurt.instance_id : heroHurt ? "hero" : null });
      }
    });
    if (next.players[seat].hero_hp < prev.players[seat].hero_hp)
      events.push({ type: "damage", seat, iid: "hero",
                    amount: prev.players[seat].hero_hp - next.players[seat].hero_hp,
                    lethal: next.phase === "game_over" && next.players[seat].hero_hp <= 0 });

    const ph = prev.players[seat].hand, nh = next.players[seat].hand;
    if (ph && nh && nh.length > ph.length)
      events.push({ type: "draw", seat, count: nh.length - ph.length });

    // Старый сервер без actions: выводим сыгранные карты только из своей руки.
    if (!playActions.some(a => a.actor === seat) && ph && nh) {
      const remaining = nh.slice();
      ph.forEach((cid, handIndex) => {
        const at = remaining.indexOf(cid);
        if (at >= 0) remaining.splice(at, 1);
        else playActions.push({ actor: seat, kind: "play_card", card_id: cid,
                                hand_index: handIndex, inferred: true });
      });
    }
  }

  // Действие атаки остаётся видимым, даже если атакующий погиб ответным уроном
  // или сервер объединил несколько Intent в один state.
  attackActions.forEach(action => {
    if (!events.some(e => e.type === "attack" && e.seat === action.actor
        && e.iid === action.attacker_id))
      events.push({ type: "attack", seat: action.actor,
                    iid: action.attacker_id, target: action.target });
    if (action.target !== "hero") {
      const targetSeat = 1 - action.actor;
      const oldTarget = (prev.players[targetSeat].board || [])
        .find(m => m.instance_id === action.target);
      const newTarget = (next.players[targetSeat].board || [])
        .find(m => m.instance_id === action.target);
      const oldAttacker = (prev.players[action.actor].board || [])
        .find(m => m.instance_id === action.attacker_id);
      const newAttacker = (next.players[action.actor].board || [])
        .find(m => m.instance_id === action.attacker_id);
      if (oldTarget && !newTarget)
        deadCombatDamage.push({ type: "damage", seat: targetSeat, iid: oldTarget.instance_id,
                                amount: oldAttacker ? oldAttacker.attack : oldTarget.health });
      if (oldAttacker && !newAttacker && oldTarget && oldTarget.attack > 0)
        deadCombatDamage.push({ type: "damage", seat: action.actor, iid: oldAttacker.instance_id,
                                amount: oldTarget.attack });
    }
  });

  const usedSummons = new Set(), usedHand = new Set();
  playActions.forEach(action => {
    const seat = action.actor, card = catalog[action.card_id] || null;
    const summon = events.find(e => e.type === "summon" && e.seat === seat
      && !usedSummons.has(e.iid) && (!action.card_id || e.card_id === action.card_id));
    if (summon) usedSummons.add(summon.iid);
    const target = card && card.spell ? inferSpellTarget(prev, next, seat, card) : null;
    let handIndex = action.hand_index;
    const hand = prev.players[seat].hand;
    if (handIndex === undefined && hand) {
      handIndex = hand.findIndex((cid, index) => cid === action.card_id && !usedHand.has(index));
    }
    if (handIndex !== undefined && handIndex >= 0) usedHand.add(handIndex);
    events.push({ type: "play", seat, card_id: action.card_id,
                  hand_index: handIndex, iid: summon ? summon.iid : null,
                  target: target === "self" ? null : target });
    if (card && card.spell) {
      events.push({ type: "effect", seat, card_id: card.id,
                    iid: target === "self" ? "hero" : target,
                    effect_seat: target === "self" ? seat : target === "hero" ? 1 - seat : undefined,
                    label: effectLabel(card) });
      if (card.spell.kind === "burn" && target !== "hero" && target !== null) {
        const targetSeat = 1 - seat;
        const oldTarget = (prev.players[targetSeat].board || [])
          .find(m => m.instance_id === target);
        const newTarget = (next.players[targetSeat].board || [])
          .find(m => m.instance_id === target);
        if (oldTarget && !newTarget)
          deadCombatDamage.push({ type: "damage", seat: targetSeat, iid: target,
                                  amount: card.spell.dmg });
      }
    } else if (card && (card.keywords || []).includes("battlecry_draw")) {
      events.push({ type: "effect", seat, card_id: card.id,
                    iid: summon ? summon.iid : null, label: effectLabel(card) });
    }
  });

  deadCombatDamage.forEach(damage => {
    if (!events.some(e => e.type === "damage" && e.seat === damage.seat && e.iid === damage.iid))
      events.push(damage);
  });
  if (prev.turn !== next.turn || prev.active_player !== next.active_player)
    events.push({ type: "turn", active: next.active_player, turn: next.turn });
  return events;
}

// ------------------------------------------------------- визуальные настройки
const feedbackPrefs = { reduceMotion: false, reduceFlash: false, reduceShake: false };
const ANIM = { play: 320, summon: 360, lunge: 340, float: 900,
               death: 345, effect: 950, slide: 280 };
const transientFx = new Set(), fxByKey = new Map();
const transformRuns = new WeakMap(), animatedElements = new Set();
const classRuns = new WeakMap(), classElements = new Set();
const layoutRuns = new WeakMap(), layoutElements = new Set();

function layoutPoint(el) {
  const r = el.getBoundingClientRect();
  return {
    left: typeof el.offsetLeft === "number" ? el.offsetLeft : r.left,
    top: typeof el.offsetTop === "number" ? el.offsetTop : r.top,
  };
}
function captureLayout(root = document) {
  const result = {};
  if (!root || typeof root.querySelectorAll !== "function") return result;
  root.querySelectorAll("[data-slide]").forEach(el => {
    if (el.dataset.slide) result[el.dataset.slide] = layoutPoint(el);
  });
  return result;
}
function cancelElementLayout(el) {
  const record = layoutRuns.get(el);
  if (!record) return;
  layoutRuns.delete(el); layoutElements.delete(el);
  clearTimeout(record.timer);
  if (record.animation) { try { record.animation.cancel(); } catch (e) {} }
  el.style.translate = "";
}
// FLIP: transform/selected/hover остаются свободны для боевых откликов и CSS.
function runLayoutAnimations(previous, root = document) {
  if (!previous || feedbackPrefs.reduceMotion || !root ||
      typeof root.querySelectorAll !== "function") return;
  root.querySelectorAll("[data-slide]").forEach(el => {
    const old = previous[el.dataset.slide];
    if (!old) return;
    const now = layoutPoint(el);
    const dx = old.left - now.left, dy = old.top - now.top;
    if (Math.abs(dx) < 1 && Math.abs(dy) < 1) return;
    cancelElementLayout(el);
    if (typeof el.animate !== "function") return;
    const record = { animation: null, timer: null };
    layoutRuns.set(el, record); layoutElements.add(el);
    const finish = () => {
      if (layoutRuns.get(el) !== record) return;
      layoutRuns.delete(el); layoutElements.delete(el);
      clearTimeout(record.timer); el.style.translate = "";
    };
    record.animation = el.animate([
      { translate: `${dx}px ${dy}px` }, { translate: "0px 0px" },
    ], { duration: ANIM.slide, easing: "cubic-bezier(.2,.8,.25,1)" });
    record.animation.onfinish = finish;
    record.timer = setTimeout(finish, ANIM.slide + 100);
  });
}
function feedbackPreferences() { return { ...feedbackPrefs }; }
function syncFeedbackClasses() {
  if (typeof document === "undefined" || !document.body) return;
  document.body.classList.toggle("reduce-motion", feedbackPrefs.reduceMotion);
  document.body.classList.toggle("reduce-flash", feedbackPrefs.reduceFlash);
  document.body.classList.toggle("reduce-shake", feedbackPrefs.reduceShake);
}
function configureFeedback(options = {}) {
  let changed = false;
  ["reduceMotion", "reduceFlash", "reduceShake"].forEach(key => {
    if (typeof options[key] === "boolean" && feedbackPrefs[key] !== options[key]) {
      feedbackPrefs[key] = options[key]; changed = true;
    }
  });
  if (changed) cancelAnimations();  // старая полноценная анимация не зависает
  syncFeedbackClasses();
  return feedbackPreferences();
}

function removeTransient(el) {
  if (!el) return;
  const record = el._feedbackRecord;
  if (record) {
    (record.timers || []).forEach(clearTimeout);
    if (record.animation) { try { record.animation.cancel(); } catch (e) {} }
    if (record.key && fxByKey.get(record.key) === el) fxByKey.delete(record.key);
  }
  transientFx.delete(el);
  if (el.remove) el.remove();
}
function spawnTransient(el, key = null, duration = null) {
  if (key && fxByKey.has(key)) removeTransient(fxByKey.get(key));
  const record = { key, timers: [], animation: null };
  el._feedbackRecord = record;
  transientFx.add(el);
  if (key) fxByKey.set(key, el);
  document.body.appendChild(el);
  if (duration !== null) record.timers.push(setTimeout(() => removeTransient(el), duration));
  return record;
}
function scheduleFx(el, callback, delay) {
  const record = el._feedbackRecord;
  const timer = setTimeout(callback, delay);
  if (record) record.timers.push(timer);
  return timer;
}
function cancelElementTransform(el) {
  const record = transformRuns.get(el);
  if (!record) return;
  transformRuns.delete(el); animatedElements.delete(el);
  clearTimeout(record.timer);
  if (record.animation) { try { record.animation.cancel(); } catch (e) {} }
  el.style.transform = "";  // WAAPI не оставляет смещение после отмены
}
function clearElementClasses(el) {
  const runs = classRuns.get(el);
  if (!runs) return;
  runs.forEach((timer, className) => {
    clearTimeout(timer); el.classList.remove(className);
  });
  classRuns.delete(el); classElements.delete(el);
}
function cancelAnimations() {
  Array.from(transientFx).forEach(removeTransient);
  Array.from(animatedElements).forEach(cancelElementTransform);
  Array.from(classElements).forEach(clearElementClasses);
  Array.from(layoutElements).forEach(cancelElementLayout);
}
function restartClass(el, className, duration) {
  if (!el) return;
  let runs = classRuns.get(el);
  if (!runs) { runs = new Map(); classRuns.set(el, runs); classElements.add(el); }
  if (runs.has(className)) {
    clearTimeout(runs.get(className));
    el.classList.remove(className);
  }
  void el.offsetWidth;  // повтор за 30 мс запускает чистый короткий цикл
  el.classList.add(className);
  runs.set(className, setTimeout(() => {
    el.classList.remove(className);
    const current = classRuns.get(el);
    if (current) {
      current.delete(className);
      if (!current.size) { classRuns.delete(el); classElements.delete(el); }
    }
  }, duration));
}
function animateTransform(el, keyframes, options) {
  if (!el || feedbackPrefs.reduceMotion || typeof el.animate !== "function") return null;
  cancelElementTransform(el);
  const record = { animation: null, timer: null };
  transformRuns.set(el, record); animatedElements.add(el);
  const finish = () => {
    if (transformRuns.get(el) !== record) return;
    transformRuns.delete(el); animatedElements.delete(el);
    clearTimeout(record.timer); el.style.transform = "";
  };
  record.animation = el.animate(keyframes, options);
  record.animation.onfinish = finish;
  record.timer = setTimeout(finish, options.duration + 100);
  return record.animation;
}

// ---------------------------------------------------------------- исполнение
function runAnimations(events, ctx) {
  const rects = ctx.capturePrev || {};
  const damaged = new Set(events.filter(e => e.type === "damage").map(e => e.iid));
  for (const ev of events) {
    if (ev.type === "play") {
      playFromHand(ev, ctx, rects);
    } else if (ev.type === "summon") {
      const el = ctx.el(ev.iid);
      if (el) {
        restartClass(el, "anim-summon", ANIM.summon);
        if (!feedbackPrefs.reduceMotion)
          fxSprite("FX-006", el.getBoundingClientRect(), null, `summon:${ev.seat}:${ev.iid}`);
      }
    } else if (ev.type === "draw" && ev.seat === ctx.seat) {
      ctx.handEls(-ev.count).forEach(el => restartClass(el, "anim-draw", 400));
      const deck = ctx.deckEl && ctx.deckEl(ev.seat);
      if (deck) {
        restartClass(deck, "anim-deck", 400);
        if (!feedbackPrefs.reduceMotion)
          fxSprite("FX-004", deck.getBoundingClientRect(), null, `draw:${ev.seat}`);
      }
    } else if (ev.type === "damage") {
      floatNum(ev, `-${ev.amount}`, "dmg", ctx, rects);
      pulseTarget(ev, ctx, rects, "anim-damage", 440);
      const r = anchorRect(ev, ctx, rects);
      if (r && !feedbackPrefs.reduceFlash && !feedbackPrefs.reduceMotion)
        flashAt(r, `hit:${ev.seat}:${ev.iid}`);
      if (ev.lethal && !feedbackPrefs.reduceShake && !feedbackPrefs.reduceMotion)
        restartClass(ctx.tableEl && ctx.tableEl(), "anim-table-shake", 220);
    } else if (ev.type === "buff") {
      floatNum(ev, `+${ev.atk}/+${ev.hp}`, "buf", ctx, rects);
      pulseTarget(ev, ctx, rects, "anim-buff", 420);
      const r = anchorRect(ev, ctx, rects);
      if (r && !feedbackPrefs.reduceMotion) fxSprite("FX-002", r, null, `buff:${ev.seat}:${ev.iid}`);
    } else if (ev.type === "effect") {
      effectTag(ev, ctx, rects);
    } else if (ev.type === "death") {
      ghostDeath(ev, ctx, rects);
      const r = rects[ev.iid];
      if (r && !feedbackPrefs.reduceMotion)
        fxSprite(damaged.has(ev.iid) ? "FX-007" : "FX-005", r, null,
                 `death:${ev.seat}:${ev.iid}`);
    } else if (ev.type === "attack") {
      lunge(ev, ctx, rects);
    } else if (ev.type === "turn") {
      const mine = ev.active === ctx.seat;
      restartClass(ctx.turnEl && ctx.turnEl(), "anim-turn", 280);
      if (mine && ctx.actionEls)
        ctx.actionEls().forEach(el => restartClass(el, "anim-actions", 420));
    }
  }
}

function anchorRect(ev, ctx, rects) {
  const seat = ev.effect_seat === undefined ? ev.seat : ev.effect_seat;
  if (ev.iid === "hero") {
    const hero = ctx.heroEl(seat);
    return hero ? hero.getBoundingClientRect() : null;
  }
  const el = ctx.el(ev.iid);
  if (el) return el.getBoundingClientRect();
  return rects[ev.iid] || null;
}
function pulseTarget(ev, ctx, rects, className, duration) {
  const el = ev.iid === "hero" ? ctx.heroEl(ev.seat) : ctx.el(ev.iid);
  if (el) restartClass(el, className, duration);
  else if (feedbackPrefs.reduceMotion) {
    const r = anchorRect(ev, ctx, rects);
    if (r) flashAt(r, `minimal:${ev.seat}:${ev.iid}`);
  }
}
function floatNum(ev, text, cls, ctx, rects) {
  const r = anchorRect(ev, ctx, rects);
  if (!r) return;
  const n = document.createElement("div");
  n.className = "float-num " + cls + (feedbackPrefs.reduceMotion ? " reduced" : "");
  n.textContent = text;
  n.style.left = (r.left + r.width / 2) + "px";
  n.style.top = r.top + "px";
  spawnTransient(n, `float:${ev.seat}:${ev.iid}`,
                 feedbackPrefs.reduceMotion ? 550 : ANIM.float + 100);
}
function effectTag(ev, ctx, rects) {
  const anchor = ev.iid ? ev : { ...ev, iid: "hero" };
  const r = anchorRect(anchor, ctx, rects);
  if (!r) return;
  const tag = document.createElement("div");
  tag.className = "effect-tag" + (feedbackPrefs.reduceMotion ? " reduced" : "");
  tag.textContent = `✦ ${ev.label}`;
  tag.style.left = (r.left + r.width / 2) + "px";
  tag.style.top = Math.max(8, r.top - 12) + "px";
  spawnTransient(tag, `effect:${ev.seat}:${ev.card_id || 0}:${ev.iid || "hero"}`,
                 feedbackPrefs.reduceMotion ? 650 : ANIM.effect);
}
function playFromHand(ev, ctx, rects) {
  const target = ev.iid ? ctx.el(ev.iid)
    : ev.target ? (ev.target === "hero" ? ctx.heroEl(1 - ev.seat) : ctx.el(ev.target))
    : ctx.heroEl(ev.seat);
  if (!target) return;
  const targetRect = target.getBoundingClientRect();
  const hand = rects.hand || [];
  const sourceRect = ev.seat === ctx.seat
    ? hand[ev.hand_index] || hand[0] : rects.oppHand;
  if (feedbackPrefs.reduceMotion || !sourceRect || !ctx.playCard) {
    restartClass(target, "anim-summon-minimal", 400);
    return;
  }
  const ghost = ctx.playCard(ev);
  ghost.classList.add("ghost-play");
  ghost.style.left = sourceRect.left + "px"; ghost.style.top = sourceRect.top + "px";
  ghost.style.width = sourceRect.width + "px"; ghost.style.height = sourceRect.height + "px";
  const key = `play:${ev.seat}:${ev.iid || ev.card_id || "spell"}`;
  const record = spawnTransient(ghost, key);
  if (typeof ghost.animate !== "function") { removeTransient(ghost); return; }
  const dx = targetRect.left + targetRect.width / 2 - sourceRect.left - sourceRect.width / 2;
  const dy = targetRect.top + targetRect.height / 2 - sourceRect.top - sourceRect.height / 2;
  const scale = Math.min(targetRect.width / sourceRect.width,
                         targetRect.height / sourceRect.height);
  record.animation = ghost.animate([
    { transform: "translate(0,0) scale(1)", opacity: .96 },
    { transform: `translate(${dx}px,${dy}px) scale(${scale})`, opacity: .9 },
  ], { duration: ANIM.play, easing: "cubic-bezier(.2,.8,.2,1)" });
  record.animation.onfinish = () => removeTransient(ghost);
  record.timers.push(setTimeout(() => removeTransient(ghost), ANIM.play + 100));
}
function ghostDeath(ev, ctx, rects) {
  const r = rects[ev.iid];
  if (!r || feedbackPrefs.reduceMotion) return;
  const ghost = ctx.deathCard(ev);
  ghost.classList.add("ghost-death");
  ghost.style.left = r.left + "px"; ghost.style.top = r.top + "px";
  ghost.style.width = r.width + "px"; ghost.style.height = r.height + "px";
  const record = spawnTransient(ghost, `death-ghost:${ev.seat}:${ev.iid}`, ANIM.death + 150);
  if (typeof ghost.animate !== "function") return;
  ghost.style.animation = "none";
  record.animation = ghost.animate([
    { opacity: 1, transform: "scale(1)", filter: "none" },
    { opacity: 0, transform: "scale(.72)",
      filter: feedbackPrefs.reduceFlash ? "blur(4px)" : "brightness(2) blur(4px)" },
  ], { duration: 255, delay: 90, fill: "both", easing: "ease-in" });
  record.animation.onfinish = () => removeTransient(ghost);
}
function setStyleVar(el, name, value) {
  if (el.style.setProperty) el.style.setProperty(name, value);
  else el.style[name] = value;
}
function strikeAt(fromRect, targetRect, key) {
  const from = { x: fromRect.left + fromRect.width / 2,
                 y: fromRect.top + fromRect.height / 2 };
  const to = { x: targetRect.left + targetRect.width / 2,
               y: targetRect.top + targetRect.height / 2 };
  const dx = to.x - from.x, dy = to.y - from.y;
  const beam = document.createElement("div");
  beam.className = "strike";
  beam.style.left = from.x + "px"; beam.style.top = from.y + "px";
  beam.style.width = Math.hypot(dx, dy) + "px";
  setStyleVar(beam, "--strike-angle", `${Math.atan2(dy, dx)}rad`);
  spawnTransient(beam, key, 430);
}
function lunge(ev, ctx, rects) {
  const from = ctx.el(ev.iid);
  if (!from) return;
  restartClass(from, "anim-attacker", ANIM.lunge);
  const targetEl = ev.target === "hero" ? ctx.heroEl(1 - ev.seat) : ctx.el(ev.target);
  if (targetEl) restartClass(targetEl, "anim-target-hit", ANIM.lunge);
  const targetRect = ev.target
    ? anchorRect({ iid: ev.target, seat: 1 - ev.seat }, ctx, rects) : null;
  if (!targetRect || feedbackPrefs.reduceMotion) return;
  const a = from.getBoundingClientRect();
  const dx = (targetRect.left + targetRect.width / 2) - (a.left + a.width / 2);
  const dy = (targetRect.top + targetRect.height / 2) - (a.top + a.height / 2);
  animateTransform(from, [
    { transform: "translate(0,0) scale(1)" },
    { transform: `translate(${dx * .18}px,${dy * .18}px) scale(1.05)`, offset: .35 },
    { transform: "translate(0,0) scale(1)" },
  ], { duration: ANIM.lunge, easing: "ease-in-out" });
  if (!feedbackPrefs.reduceFlash)
    strikeAt(a, targetRect, `strike:${ev.seat}:${ev.iid}`);
}
function flashAt(r, key = null) {
  if (!r) return;
  const f = document.createElement("div");
  const reduced = feedbackPrefs.reduceFlash || feedbackPrefs.reduceMotion;
  f.className = "hit-flash impact-burst" + (reduced ? " reduced" : "");
  f.style.left = (r.left + r.width / 2) + "px";
  f.style.top = (r.top + r.height / 2) + "px";
  if (!reduced) {
    for (let i = 0; i < 15; i++) {
      const spark = document.createElement("i");
      setStyleVar(spark, "--angle", `${i * 24 + (i % 3) * 7}deg`);
      setStyleVar(spark, "--range", `${30 + (i * 37 % 52)}px`);
      setStyleVar(spark, "--life", `${225 + i * 47 % 165}ms`);
      f.appendChild(spark);
    }
  }
  spawnTransient(f, key, reduced ? 300 : 520);
}

// ---------------------------------------------------------------- Tier-2 FX
const FX_FRAME_MS = 110;
const FX_SIZE = { base: 200, big: 300, lethal: 460 };
function fxSprite(key, rect, cls, fxId = null) {
  if (feedbackPrefs.reduceFlash || feedbackPrefs.reduceMotion) return false;
  const A = typeof window !== "undefined" ? window.ASSETS : null;
  const meta = A && A.fx && A.fx[key];
  if (!meta || !rect) return false;
  const m = typeof meta === "string" ? { src: meta } : meta;
  const cx = rect.left + rect.width / 2, cy = rect.top + rect.height / 2;
  let el;
  if (m.animated || (m.cols || 1) * (m.rows || 1) === 1) {
    el = document.createElement("img");
    el.src = m.src; el.alt = ""; el.draggable = false;
  } else {
    el = document.createElement("div");
    el.style.backgroundImage = `url("${m.src}")`;
    el.style.backgroundSize = `${(m.cols || 1) * 100}% ${(m.rows || 1) * 100}%`;
    el.classList.add("sheet");
  }
  el.classList.add("fx-sprite"); if (cls) el.classList.add(cls);
  sizeFx(el, m.animated || !m.cols ? m : { w: m.w / m.cols, h: m.h / m.rows }, cls);
  el.style.left = cx + "px"; el.style.top = cy + "px";
  spawnTransient(el, fxId);
  if (m.animated) fadeRemove(el, (m.dur || 900) + 150);
  else if ((m.cols || 1) * (m.rows || 1) === 1) fadeRemove(el, 700);
  else {
    const cols = m.cols, rows = m.rows, frames = cols * rows;
    let i = 0;
    const step = () => {
      if (!transientFx.has(el)) return;
      const c = i % cols, r = Math.floor(i / cols);
      el.style.backgroundPosition = `${cols > 1 ? c / (cols - 1) * 100 : 0}% ${rows > 1 ? r / (rows - 1) * 100 : 0}%`;
      i++;
      if (i < frames) scheduleFx(el, step, FX_FRAME_MS);
      else fadeRemove(el, 250);
    };
    scheduleFx(el, step, 0);
  }
  return true;
}
function sizeFx(el, frame, cls) {
  const h = FX_SIZE[cls] || FX_SIZE.base;
  el.style.height = h + "px";
  el.style.width = frame.w && frame.h ? Math.round(h * frame.w / frame.h) + "px" : h + "px";
}
function fadeRemove(el, afterMs) {
  scheduleFx(el, () => {
    el.classList.add("fx-fade");
    scheduleFx(el, () => removeTransient(el), 400);
  }, afterMs);
}

if (typeof module !== "undefined" && module.exports)
  module.exports = { diffStates, runAnimations, configureFeedback,
                     cancelAnimations, feedbackPreferences, effectLabel,
                     captureLayout, runLayoutAnimations };
