/* Decard client (W5): стол/рука/мана, подсветка легальных действий,
   реконнект по token + last_seq (ADR-0005). Сервер: python -m server.app */
"use strict";

// Диагностика альфы: ошибки страницы и сети уходят только в локальный агент.
// Пароли, токены, колоды и содержимое WS-сообщений сюда не передаются.
const CLIENT_LOG_QUEUE = [];
let clientLogTimer = null;
let clientLogFlush = null;
function cleanLogText(value, limit = 4000) {
  return String(value == null ? "" : value).slice(0, limit)
    .replace(/Bearer\s+[A-Za-z0-9._~+/=-]+/gi, "Bearer [СКРЫТО]")
    .replace(/(password|passwd|token|authorization)(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;]+)/gi,
      "$1$2[СКРЫТО]")
    .replace(/\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,})/g,
      "[СЕКРЕТ СКРЫТ]");
}
function clientLog(level, source, message, error = null) {
  let stack = "";
  if (error && error.stack) stack = cleanLogText(error.stack, 8000);
  else if (error) {
    try { stack = cleanLogText(JSON.stringify(error), 4000); }
    catch (e) { stack = cleanLogText(error, 1000); }
  }
  CLIENT_LOG_QUEUE.push({ level, source: cleanLogText(source, 200),
    message: cleanLogText(message), stack });
  if (CLIENT_LOG_QUEUE.length > 100) CLIENT_LOG_QUEUE.shift();
  clearTimeout(clientLogTimer);
  clientLogTimer = setTimeout(flushClientLogs, 1200);
}
function flushClientLogs() {
  if (clientLogFlush) return clientLogFlush;
  if (!CLIENT_LOG_QUEUE.length) return Promise.resolve();
  const entries = CLIENT_LOG_QUEUE.splice(0, 50);
  clientLogFlush = fetch("/api/client-log", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ entries })
  }).catch(() => {}).finally(() => {
    clientLogFlush = null;
    if (CLIENT_LOG_QUEUE.length) flushClientLogs();
  });
  return clientLogFlush;
}
window.addEventListener("error", (event) => {
  clientLog("error", "window", event.message, event.error || {
    file: event.filename, line: event.lineno, column: event.colno });
});
window.addEventListener("unhandledrejection", (event) => {
  clientLog("error", "promise", "Необработанный отказ Promise", event.reason);
});
const originalConsoleError = console.error.bind(console);
console.error = (...args) => {
  clientLog("error", "console", args.map(String).join(" "));
  originalConsoleError(...args);
};

// WS: автоподбор порта. Стартовый — из ?ws= (запоминается), иначе
// сохранённый, иначе 8765. Если welcome не пришёл за 3 сек — порт чужой
// (streamlit и т.п.) или сервер переехал: перебираем кандидатов.
// Хост: localhost → всегда IPv4 127.0.0.1 (резолв ::1 непредсказуем).
const _wsParam = new URLSearchParams(location.search).get("ws");
if (_wsParam) localStorage.setItem("agentcards_ws", _wsParam);
// Удалённый игровой сервер (альфа v1.0): ?server=host:port или поле в лобби.
// Пусто — локальный режим с автоподбором порта.
const _srvParam = new URLSearchParams(location.search).get("server");
if (_srvParam) localStorage.setItem("agentcards_server", _srvParam);
const _wsHost = ["localhost", "127.0.0.1", "[::1]", "::1", ""]
  .includes(location.hostname) ? "127.0.0.1" : location.hostname;
const _wsStart = _wsParam || localStorage.getItem("agentcards_ws") || "8765";
const WS_CANDIDATES = [...new Set([_wsStart, "8765", "8766", "8767", "8768"])];
let wsPortIndex = 0, wsGreeted = false;
let inQueue = false;  // стою в PvP-очереди (кнопка превращается в «Выйти»)
const wsUrl = () => {
  const custom = localStorage.getItem("agentcards_server");
  if (custom) return custom.includes("://") ? custom : `ws://${custom}`;
  return `ws://${_wsHost}:${WS_CANDIDATES[wsPortIndex]}`;
};
const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------- ассеты (Tier 2)
// manifest.js генерируется art/build_client_assets.py; без него — откат на текст
const A = (typeof window.ASSETS === "object" && window.ASSETS)
  || { cards: {}, ui: {}, fx: {} };
const uiImg = (key) => A.ui[key] || null;
const cardArt = (cid) => A.cards[String(cid)] || A.cards._placeholder || null;
const ICON_KEYS = { taunt: "UI-008", charge: "UI-009", battlecry_draw: "UI-010",
                    sword: "UI-006", heart: "UI-007" };
function icoImg(kind) {
  const src = uiImg(ICON_KEYS[kind]);
  return src ? `<img src="${src}" alt="${kind}" draggable="false">` : "";
}

// ------------------------------------------------- рамки карт (концепция v2)
// Контракт зон: data/frame_layout.json (единый источник, см. AGENTS.md §7).
let LAYOUT = null;         // zones из frame_layout.json; null → старый рендер
fetch("../data/frame_layout.json").then(r => r.ok ? r.json() : null)
  .then(d => { if (d && d.zones) LAYOUT = d; })
  .catch(() => fetch("/data/frame_layout.json").then(r => r.json())
    .then(d => { LAYOUT = d; }).catch(() => {}));

const FRAME_TYPES = { model: "MODEL", mcp: "MCP", subagent: "SUBAGENT",
                      skill: "SKILL" };
function frameKey(card) {
  const t = FRAME_TYPES[card.type];
  if (!t || !A.frames) return null;
  const r = card.rarity || "common";
  if (A.frames[`FRAME-${t}-${r}`]) return `FRAME-${t}-${r}`;
  if (A.frames[`FRAME-${t}-common`]) return `FRAME-${t}-common`;
  return null;
}
function frameImg(card) {
  const k = frameKey(card);
  return k ? A.frames[k] : null;
}
// зона с учётом overrides: общие ← класс (MODEL) ← конкретная рамка
let _curFrameKey = null;
function zoneRect(z) {
  const cls = _curFrameKey ? _curFrameKey.split("-")[1] : null;
  const o = (LAYOUT && LAYOUT.overrides) || {};
  return Object.assign({}, LAYOUT.zones[z],
    (cls && o[cls] && o[cls].zones && o[cls].zones[z]) || {},
    (_curFrameKey && o[_curFrameKey] && o[_curFrameKey].zones
      && o[_curFrameKey].zones[z]) || {});
}
function zoneStyle(z) {
  const r = zoneRect(z);
  return `left:${r.x * 100}%;top:${r.y * 100}%;` +
         `width:${r.w * 100}%;height:${r.h * 100}%`;
}
// короткий текст эффекта на плашке описания (полная версия — в hover-панели);
// формы сверхкороткие: зона description в layout пользователя — узкая лента
const KW_SHORT = { taunt: "Провокация", charge: "Рывок",
                   battlecry_draw: "Добор" };
const SPELL_SHORT = {
  burn: sp => `Урон ${sp.dmg}`,
  buff: sp => `+${sp.atk}/+${sp.hp}`,
  buff_all: sp => `Всем +${sp.atk}/+${sp.hp}`,
  draw: sp => `Добор ${sp.n}`,
  removal: () => "Убить цель",
  gain_mana: sp => `+${sp.n} маны`,
};
function descText(card, kws) {
  if (card.spell) {
    const f = SPELL_SHORT[card.spell.kind];
    return f ? f(card.spell) : "";
  }
  return (kws || []).map(k => KW_SHORT[k]).filter(Boolean).join(". ")
    + ((kws || []).some(k => KW_SHORT[k]) ? "." : "");
}

let ws = null;
let catalog = {};          // id -> карта из data/card_catalog.json
let session = null;        // {playerId, token}
let match = null;          // {id, seat, seq, view}
let selected = null;       // {kind: "hand"|"attacker", index|instanceId, card?}
let reconnectTimer = null;

// ---------------------------------------------------------------- helpers
const oppSeat = () => 1 - match.seat;
const me = () => match.view.players[match.seat];
const op = () => match.view.players[oppSeat()];
const myTurn = () => match.view.active_player === match.seat;
const phase = () => match.view.phase;

function send(msg) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(msg)); }

function intent(action) {
  send({ type: "intent", match_id: match.id, seq_expected: match.seq, action });
}

// ------------------------------------------------------- легальные действия
// Клиентская подсветка: дублирует правила §2 (сервер всё равно валидирует).
function legalHandTargets(card) {
  // null — цель не нужна; массив — легальные цели заклинания
  if (!card.spell) return null;
  const k = card.spell.kind;
  if (k === "buff_all" || k === "draw") return null;
  if (k === "buff") return me().board.map(m => m.instance_id);
  if (k === "burn") return ["hero", ...op().board.map(m => m.instance_id)];
  if (k === "removal") return op().board.map(m => m.instance_id);
  return null;
}

function canPlay(card) {
  if (!myTurn() || phase() !== "play") return false;
  if (card.cost > me().mana) return false;
  if (!card.spell && me().board.length >= 7) return false;
  const t = legalHandTargets(card);
  if (Array.isArray(t) && t.length === 0) return false; // некуда целить
  return true;
}

function canAttack(mn) {
  return myTurn() && phase() === "attack" && !mn.summoning_sick
    && mn.attack > 0 && mn.attacks_this_turn === 0;
}

function legalAttackTargets() {
  const taunts = op().board.filter(m => m.keywords.includes("taunt"));
  if (taunts.length) return taunts.map(m => m.instance_id);
  return ["hero", ...op().board.map(m => m.instance_id)];
}

// Остались ли у игрока осмысленные действия в этом ходу:
// в розыгрыше — хоть одна играбельная карта, в атаке — хоть один боец.
// Если нет — «Конец хода» подсвечивается красным (пора заканчивать).
function hasActions() {
  if (!match || !match.view || !myTurn()) return true;
  if (phase() === "play")
    return (me().hand || []).some(cid => canPlay(catalog[cid]));
  if (phase() === "attack") return me().board.some(canAttack);
  return true;
}

// ---------------------------------------------------------------- рендер
const TYPE_LABELS = { model: "МОДЕЛЬ", mcp: "MCP", skill: "НАВЫК",
                      subagent: "АГЕНТ", token: "ЖЕТОН", neutral: "НЕЙТР." };
// крупный водяной знак типа на placeholder-е, пока нет сгенерированного арта
const PH_MARKS = { model: "◉", mcp: "⚙", subagent: "♟", skill: "✦",
                   token: "●", neutral: "◆" };

function cardEl(card, stats) {
  const el = document.createElement("div");
  el.className = "card" + (card.spell ? " spell" : "");
  if (card.rarity) el.classList.add("r-" + card.rarity);
  const noArt = !A.cards[String(card.id)];
  const art = cardArt(card.id);
  const kws = stats ? stats.keywords : (card.keywords || []);

  // ----- режим v2: рамка-оверлей по классу+редкости, текст по зонам контракта
  _curFrameKey = LAYOUT ? frameKey(card) : null;
  const frame = _curFrameKey ? A.frames[_curFrameKey] : null;
  if (frame) {
    el.classList.add("fr");
    let html = art
      ? `<img class="art2${noArt ? ` ph-${card.type}` : ""}" src="${art}" ` +
        `style="${zoneStyle("art_window")}" alt="" draggable="false">` : "";
    html += `<img class="frame" src="${frame}" alt="" draggable="false">`;
    html += `<div class="z z-mana" style="${zoneStyle("mana")}">${card.cost}</div>`;
    const tp = TYPE_LABELS[card.type];
    if (tp) html += `<div class="z z-class tp-${card.type}" ` +
      `style="${zoneStyle("class_icon")}">${tp}</div>`;
    const kwIcons = kws.filter(k => ICON_KEYS[k]).map(icoImg).join("");
    if (kwIcons)
      html += `<div class="z z-kw" style="${zoneStyle("keywords")}">${kwIcons}</div>`;
    const desc = descText(card, kws);
    if (desc) html += `<div class="z z-desc" style="${zoneStyle("description")}">${desc}</div>`;
    const nl = card.name.length;
    html += `<div class="z z-name${nl > 17 ? " z-name-xl" : nl > 12 ? " z-name-lg" : ""}" ` +
      `style="${zoneStyle("name")}">${card.name}</div>`;
    if (stats) {
      const buffed = card.attack != null
        && (stats.attack > card.attack || stats.health > card.health);
      html += `<div class="z z-atk${buffed ? " buffed" : ""}" ` +
        `style="${zoneStyle("attack")}">${stats.attack}</div>` +
        `<div class="z z-hp${buffed ? " buffed" : ""}" ` +
        `style="${zoneStyle("health")}">${stats.health}</div>`;
    }
    el.innerHTML = html;
    el._card = card;
    el._stats = stats || null;
    return el;
  }

  // ----- старый режим (нет рамки/контракта: token, neutral, недогруженный layout)
  // placeholder тонируется по типу карты — generic-карты не «все одинаковые»
  let html = art
    ? `<img class="art${noArt ? ` ph-${card.type}` : ""}" src="${art}" alt="" draggable="false">` : "";
  if (noArt && art)
    html += `<div class="ph-mark">${PH_MARKS[card.type] || "◈"}</div>`;
  const tp = TYPE_LABELS[card.type];
  if (tp) html += `<div class="tp tp-${card.type}">${tp}</div>`;
  const costBg = uiImg("UI-004");
  html += `<div class="cost"${costBg
    ? ` style="background-image:url('${costBg}')"` : ""}>${card.cost}</div>`;
  const kwIcons = kws.filter(k => ICON_KEYS[k]).map(icoImg).join("");
  if (kwIcons) html += `<div class="kw">${kwIcons}</div>`;
  html += `<div class="nm">${card.name}</div>`;
  // служебный текст заклинания на лице карты не показываем — он есть в hover-панели
  if (stats) {
    const buffed = card.attack != null
      && (stats.attack > card.attack || stats.health > card.health);
    // сгенерированные плашки статов (T3), если есть — вместо CSS-градиента
    const atkBg = uiImg("UI-021"), hpBg = uiImg("UI-022");
    const atkStyle = atkBg ? ` style="background-image:url('${atkBg}')"` : "";
    const hpStyle = hpBg ? ` style="background-image:url('${hpBg}')"` : "";
    html += `<div class="st">` +
      `<span class="atk${buffed ? " buffed" : ""}"${atkStyle}>${icoImg("sword")}<b>${stats.attack}</b></span>` +
      `<span class="hpv${buffed ? " buffed" : ""}"${hpStyle}>${icoImg("heart")}<b>${stats.health}</b></span>` +
      `</div>`;
  }
  el.innerHTML = html;
  el._card = card;              // для панели деталей (hover)
  el._stats = stats || null;
  return el;
}

// ---------------------------------------------------------------- детали карты
// hover ≥0.5с → панель: «В игре» (эффект) + «В реальном ИИ-стеке» (описание)
let CARD_DESCR = {};
fetch("../data/card_descriptions.json").then(r => r.ok ? r.json() : {})
  .then(d => { CARD_DESCR = d; })
  .catch(() => fetch("/data/card_descriptions.json").then(r => r.json())
    .then(d => { CARD_DESCR = d; }).catch(() => {}));

// ссылки «установить/подробнее» для галереи (tools/build_card_links.py)
let CARD_LINKS = {};
fetch("../data/card_links.json").then(r => r.ok ? r.json() : {})
  .then(d => { CARD_LINKS = d; })
  .catch(() => fetch("/data/card_links.json").then(r => r.json())
    .then(d => { CARD_LINKS = d; }).catch(() => {}));

const KW_DESCR = {
  taunt: "Провокация: враги обязаны атаковать это существо первым.",
  charge: "Рывок: атакует сразу в ход выхода.",
  battlecry_draw: "При розыгрыше: вы берёте карту.",
};
const SPELL_DESCR = {
  burn: sp => `Наносит ${sp.dmg} урона выбранной цели.`,
  buff: sp => `Даёт выбранному существу +${sp.atk}/+${sp.hp}.`,
  buff_all: sp => `Даёт всем вашим существам +${sp.atk}/+${sp.hp}.`,
  draw: sp => `Вы берёте ${sp.n} карт(ы).`,
  removal: sp => `Уничтожает выбранное существо.`,
  gain_mana: sp => `+${sp.n} маны на этот ход.`,
};

function gameTextLines(card, stats) {
  const lines = [`Стоимость: ${card.cost} маны.`];
  if (card.spell) {
    const f = SPELL_DESCR[card.spell.kind];
    lines.push("Заклинание." + (f ? " " + f(card.spell) : ""));
  } else {
    const a = stats ? stats.attack : card.attack;
    const h = stats ? stats.health : card.health;
    lines.push(`Существо — атака ${a}, здоровье ${h}.`);
    for (const k of (stats ? stats.keywords : card.keywords) || [])
      if (KW_DESCR[k]) lines.push(KW_DESCR[k]);
  }
  return lines;
}

function showDetail(el) {
  const card = el._card, stats = el._stats;
  if (!card) return;
  const d = $("cardDetail");
  d.innerHTML = "";
  const big = cardEl(card, stats);
  d.appendChild(big);
  const info = document.createElement("div");
  info.className = "cd-info";
  const real = CARD_DESCR[String(card.id)] || "";
  info.innerHTML =
    `<div class="cd-sec">В игре</div>` +
    gameTextLines(card, stats).map(t => `<p>${t}</p>`).join("") +
    (real ? `<div class="cd-sec">В реальном ИИ-стеке</div><p>${real}</p>` : "");
  d.appendChild(info);
  d.hidden = false;
}

function hideDetail() {
  if (hoverTimer) { clearTimeout(hoverTimer); hoverTimer = null; }
  hoverEl = null;
  const d = $("cardDetail");
  if (d) d.hidden = true;
}
let hoverTimer = null, hoverEl = null;
document.addEventListener("mouseover", (e) => {
  const c = e.target.closest(".card");
  if (c === hoverEl) return;
  hideDetail();
  if (!c || !c._card || $("cardDetail").contains(c)) return;
  hoverEl = c;
  hoverTimer = setTimeout(() => showDetail(c), 500);
});
document.addEventListener("mouseout", (e) => {
  if (hoverEl && !hoverEl.contains(e.relatedTarget)) hideDetail();
});
document.addEventListener("mousedown", hideDetail);
document.addEventListener("wheel", hideDetail, { passive: true });

function renderMana(elId, mana, maxMana) {
  const el = $(elId); el.innerHTML = "";
  el.title = "Мана: тратится автоматически при розыгрыше карт. " +
    "Каждый ход +1 кристалл (максимум 10), в начале хода кристаллы " +
    "восстанавливаются.";
  const full = uiImg("UI-004"), empty = uiImg("UI-005");
  if (!full) { el.textContent = `${mana}/${maxMana} маны`; return; }
  for (let i = 0; i < maxMana; i++) {
    const img = document.createElement("img");
    img.className = "mana-orb" + (i < mana ? "" : " empty");
    img.src = i < mana ? full : (empty || full);
    img.alt = ""; img.draggable = false;
    el.appendChild(img);
  }
  const n = document.createElement("span");
  n.className = "mana-num"; n.textContent = `${mana}/${maxMana}`;
  el.appendChild(n);
}

function renderOppHand(count) {
  const el = $("oppHand"); el.innerHTML = "";
  const back = uiImg("UI-002");
  if (!back) { el.textContent = `карт: ${count}`; return; }
  for (let i = 0; i < count; i++) {
    const img = document.createElement("img");
    img.src = back; img.alt = ""; img.draggable = false;
    el.appendChild(img);
  }
}

function render() {
  if (!match) return;
  const v = match.view;
  $("table").hidden = false;
  $("lobby").hidden = true;

  // панели
  $("oppName").textContent = match.oppName;
  $("oppHp").textContent = op().hero_hp;
  renderMana("oppMana", op().mana, op().max_mana);
  renderOppHand(op().hand_count || 0);
  $("oppDeck").textContent = op().deck_count;
  $("myName").textContent = session.playerId;
  $("myHp").textContent = me().hero_hp;
  renderMana("myMana", me().mana, me().max_mana);
  $("myDeck").textContent = me().deck_count ??
    (Array.isArray(me().deck) ? me().deck.length : 0);

  const PHASE_RU = { play: "розыгрыш карт", attack: "атака",
                     game_over: "конец" };
  const turnTxt = v.phase === "game_over" ? "матч окончен"
    : myTurn() ? `ваш ход — ${PHASE_RU[v.phase] || v.phase}`
    : "ход оппонента…";
  $("turnInfo").textContent = `ход ${v.turn}: ${turnTxt}`;
  // индикатор активного игрока на барах
  $("myBar").classList.toggle("active",
    v.phase !== "game_over" && myTurn());
  $("oppBar").classList.toggle("opp-active",
    v.phase !== "game_over" && !myTurn());
  $("btnEndPlay").disabled = !(myTurn() && phase() === "play");
  $("btnEndTurn").disabled = !(myTurn() && (phase() === "play" || phase() === "attack"));
  // действия исчерпаны — красная рамка «Конец хода»
  $("btnEndTurn").classList.toggle("btn-danger",
    !$("btnEndTurn").disabled && !hasActions());

  // столы
  const ob = $("oppBoard"); ob.innerHTML = "";
  op().board.forEach(mn => {
    const el = cardEl(catalog[mn.card_id], mn);
    el.dataset.iid = mn.instance_id;
    if (selected && selected.kind === "hand" && selected.targets.includes(mn.instance_id))
      el.classList.add("target");
    if (selected && selected.kind === "attacker" && selected.targets.includes(mn.instance_id))
      el.classList.add("target");
    el.onclick = () => onTargetClick(mn.instance_id);
    ob.appendChild(el);
  });
  $("oppBar").classList.toggle("hero", true);
  $("oppBar").classList.toggle("target",
    !!selected && selected.targets.includes("hero"));
  $("oppBar").onclick = () => onTargetClick("hero");

  const mb = $("myBoard"); mb.innerHTML = "";
  me().board.forEach(mn => {
    const el = cardEl(catalog[mn.card_id], mn);
    el.dataset.iid = mn.instance_id;
    if (selected && selected.kind === "attacker" && selected.instanceId === mn.instance_id)
      el.classList.add("selected");
    else if (canAttack(mn)) el.classList.add("legal");
    if (selected && selected.kind === "hand" && selected.targets.includes(mn.instance_id))
      el.classList.add("target");
    el.onclick = () => onBoardClick(mn);
    mb.appendChild(el);
  });

  // рука
  const hd = $("myHand"); hd.innerHTML = "";
  me().hand.forEach((cid, hi) => {
    const card = catalog[cid];
    const el = cardEl(card, card.spell ? null : { attack: card.attack, health: card.health, keywords: card.keywords || [] });
    if (selected && selected.kind === "hand" && selected.index === hi)
      el.classList.add("selected");
    else if (canPlay(card)) el.classList.add("legal");
    el.onclick = () => onHandClick(hi, card);
    hd.appendChild(el);
  });

  $("hint").textContent = hintText();
}

function hintText() {
  if (!match || phase() === "game_over") return "";
  if (!myTurn()) return "ждём хода оппонента…";
  if (selected) {
    if (selected.kind === "attacker") return "выберите цель атаки (подсвечено красным) или кликните существо снова для отмены";
    return "выберите цель заклинания (подсвечено красным) или кликните карту снова для отмены";
  }
  if (phase() === "play") return "зелёным подсвечены карты, которые можно разыграть";
  if (phase() === "attack") return "зелёным подсвечены существа, которые могут атаковать";
  return "";
}

// контекст для Tier-1 анимаций (anim.js)
function animCtx(capturePrev) {
  return {
    seat: match.seat,
    capturePrev,
    el: (iid) => document.querySelector(`.board .card[data-iid="${iid}"]`),
    heroEl: (seat) => $(seat === match.seat ? "myBar" : "oppBar"),
    boardEl: (seat) => $(seat === match.seat ? "myBoard" : "oppBoard"),
    deckEl: (seat) => document.querySelector(
      seat === match.seat ? "#myBar .deck-wrap" : "#oppBar .deck-wrap"),
    handEls: (n) => {
      const kids = [...$("myHand").children];
      return n < 0 ? kids.slice(n) : kids.slice(0, n);
    },
    deathCard: (ev) => {
      const card = catalog[ev.card_id] || { name: "?", type: "?", cost: 0 };
      return cardEl(card, { attack: ev.attack, health: ev.health,
                            keywords: ev.keywords || [] });
    },
  };
}

// ---------------------------------------------------------------- клики
function onHandClick(hi, card) {
  if (!myTurn() || phase() !== "play" || !canPlay(card)) return;
  if (selected && selected.kind === "hand" && selected.index === hi) {
    selected = null; render(); return;           // отмена выбора
  }
  const targets = legalHandTargets(card);
  if (targets === null) {                        // цель не нужна — играем сразу
    intent({ kind: "play_card", hand_index: hi });
    selected = null; return;
  }
  selected = { kind: "hand", index: hi, targets };
  render();
}

function onBoardClick(mn) {
  // клик по своему существу: выбор атакующего ИЛИ цель баффа
  if (selected && selected.kind === "hand" && selected.targets.includes(mn.instance_id)) {
    onTargetClick(mn.instance_id); return;
  }
  if (!canAttack(mn) && !(selected && selected.kind === "attacker"
      && selected.instanceId === mn.instance_id)) return;
  if (selected && selected.kind === "attacker" && selected.instanceId === mn.instance_id) {
    selected = null;                              // отмена
  } else {
    selected = { kind: "attacker", instanceId: mn.instance_id,
                 targets: legalAttackTargets() };
  }
  render();
}

function onTargetClick(t) {
  if (!selected || !selected.targets.includes(t)) return;
  const target = t === "hero" ? { type: "hero" } : { type: "minion", instance_id: t };
  if (selected.kind === "hand")
    intent({ kind: "play_card", hand_index: selected.index, target });
  else
    intent({ kind: "attack", attacker_id: selected.instanceId, target });
  selected = null;
}

// ---------------------------------------------------------------- очередь PvP
function setQueueUI(on) {
  inQueue = on;
  const b = $("btnQueue");
  if (!b) return;
  b.textContent = on ? "Выйти из очереди" : "В очередь (PvP)";
  b.classList.toggle("btn-danger", on);
}

// ---------------------------------------------------------------- сообщения
function onMessage(ev) {
  try { handleMessage(ev); }
  catch (error) { clientLog("error", "protocol", "Ошибка обработки ответа сервера", error); }
}
function handleMessage(ev) {
  if (ev.target && ws && ev.target !== ws) return;  // игнорируем старый сокет
  const msg = JSON.parse(ev.data);
  switch (msg.type) {
    case "auth_success":
      authBusy = false;
      pendingAuth = null;
      session = { playerId: msg.player_id, token: msg.token };
      localStorage.setItem("agentcards", JSON.stringify(session));
      $("authPassword").value = "";
      showLobby(true);
      send({ type: "hello", player_id: session.playerId, token: session.token });
      break;
    case "auth_error": {
      clientLog("warning", "auth", `Ошибка входа: ${cleanLogText(msg.code, 100)}`);
      authBusy = false;
      // Смена сервера: аккаунт есть на другом сервере. Если пароль ещё в
      // памяти вкладки, пробуем войти автоматически; постоянно его не храним.
      if (msg.code === "bad_session" && session) {
        session = null;
        localStorage.removeItem("agentcards");
        if (authCredentials) {
          pendingAuth = { type: "login", ...authCredentials };
          send(pendingAuth);
          return;
        }
      }
      pendingAuth = null;
      showAuth(msg.message || "не удалось войти");
      break;
    }
    case "logout_ok":
      break;
    case "welcome":
      wsGreeted = true;
      showLobby(false);
      setLobbyStats({ rating: msg.rating, games: msg.games, wins: msg.wins });
      localStorage.setItem("agentcards_ws", WS_CANDIDATES[wsPortIndex]);
      $("conn").textContent = "online"; $("conn").classList.add("on");
      if (match) send({ type: "rejoin", match_id: match.id, last_seq: match.seq });
      if (pendingGameMessage) {
        send(pendingGameMessage);
        pendingGameMessage = null;
      }
      // незавершённые партии (W6): предложить продолжить
      const parked = msg.active_matches || [];
      const btnResume = $("btnResume");
      if (parked.length && !match) {
        const pm = parked[0];
        btnResume.hidden = false;
        btnResume.textContent =
          `Продолжить партию vs ${pm.opponent} (ход ${pm.turn})`;
        btnResume.onclick = () => {
          match = { id: pm.match_id, seat: null, seq: 0, view: null,
                    oppName: pm.opponent };
          send({ type: "rejoin", match_id: pm.match_id, last_seq: 0 });
          btnResume.hidden = true;
        };
      } else {
        btnResume.hidden = true;
      }
      break;
    case "match_found":
      match = { id: msg.match_id, seat: msg.seat, seq: -1, view: null,
                oppName: msg.opponent.player_id };
      selected = null;
      setQueueUI(false);
      $("lobbyMsg").textContent = "";
      break;
    case "state": {
      if (!match) break;
      const prevView = match.view;
      // захват координат ДО перерисовки — для анимаций смерти/рывка
      const capturePrev = {};
      document.querySelectorAll(".board .card[data-iid]").forEach(el => {
        capturePrev[el.dataset.iid] = el.getBoundingClientRect();
      });
      match.seq = msg.seq; match.view = msg.view;
      if (match.seat === null || match.seat === undefined)
        match.seat = msg.view.seat;  // восстановление после rejoin (W6)
      const events = (typeof diffStates === "function" && prevView)
        ? diffStates(prevView, match.view) : [];
      render();
      if (events.length && typeof runAnimations === "function")
        runAnimations(events, animCtx(capturePrev));
      break;
    }
    case "intent_rejected":
      clientLog("info", "game", `Действие отклонено: ${cleanLogText(msg.code, 100)}`);
      $("hint").textContent = `отклонено: ${msg.message}`;
      if (msg.code === "stale_seq" && match)
        send({ type: "rejoin", match_id: match.id, last_seq: match.seq });
      break;
    case "game_over": {
      const w = msg.winner_seat;
      const won = w !== null && w === match.seat;
      if (msg.stats && msg.stats[session.playerId])
        setLobbyStats(msg.stats[session.playerId]);
      const showOverlay = () => {
        $("overlayMsg").textContent =
          w === null ? "Ничья!" : (won ? "Победа!" : "Поражение");
        const banner = w === null ? null : uiImg(won ? "UI-017" : "UI-018");
        const bEl = $("overlayBanner");
        if (banner) { bEl.src = banner; bEl.hidden = false; }
        else bEl.hidden = true;
        $("overlay").hidden = false;
      };
      if (w !== null && typeof fxSprite === "function") {
        // сначала летал-взрыв поверх стола, потом полупрозрачный оверлей
        fxSprite("FX-010", { left: innerWidth / 2 - 1, top: innerHeight / 2 - 60,
                             width: 2, height: 2 }, "lethal");
        setTimeout(showOverlay, 1000);
      } else showOverlay();
      match = null; selected = null;
      break;
    }
    case "error":
      clientLog("warning", "server", `Ошибка сервера: ${cleanLogText(msg.code, 100)}`);
      if (msg.code === "no_session") { showAuth("нужен вход в аккаунт"); break; }
      $("hint").textContent = `ошибка: ${msg.message}`;
      // в лобби hint не виден — показываем причину (напр., отклонённая колода)
      if ($("table").hidden) $("lobbyMsg").textContent = `ошибка: ${msg.message}`;
      break;
  }
}

// ---------------------------------------------------------------- вход и лобби
let authMode = "login";
let pendingAuth = null;       // login/register, ожидающий открытия WS
let authCredentials = null;   // только память вкладки, НЕ localStorage
let authBusy = false;
let pendingGameMessage = null;
let deckHosts = [];
let selectedDeckHost = localStorage.getItem("agentcards_deck_host") || "";

function setAuthMode(mode) {
  authMode = mode;
  const login = mode === "login";
  $("authLoginTab").classList.toggle("active", login);
  $("authRegisterTab").classList.toggle("active", !login);
  $("authTitle").textContent = login ? "С возвращением" : "Создать аккаунт";
  $("authSubmit").textContent = login ? "Войти" : "Зарегистрироваться";
  $("authPassword").autocomplete = login ? "current-password" : "new-password";
  $("authMsg").textContent = "";
}

function showAuth(message = "") {
  session = null;
  pendingGameMessage = null;
  authBusy = false;
  localStorage.removeItem("agentcards");
  $("auth").hidden = false;
  $("lobby").hidden = true;
  $("table").hidden = true;
  $("gallery").hidden = true;
  $("overlay").hidden = true;
  closeDeckEditor();
  setAuthMode(authMode);
  $("authSubmit").disabled = false;
  $("authMsg").textContent = message;
}

function showLobby(refreshDecks = false) {
  if (!session) { showAuth(); return; }
  const wasHidden = $("lobby").hidden;
  $("auth").hidden = true;
  if (!match) {
    $("table").hidden = true;
    $("lobby").hidden = false;
  }
  $("lobbyUser").textContent = session.playerId;
  if (refreshDecks || wasHidden) loadDeckChoices();
}

// ---------------------------------------------------------------- подключение
function connect() {
  clearTimeout(reconnectTimer);
  if (!session && !pendingAuth) return;
  wsGreeted = false;
  const target = wsUrl();
  const safeTarget = cleanLogText(target.replace(/[?].*$/, ""), 300);
  let socket;
  try { socket = new WebSocket(target); }
  catch (error) {
    clientLog("error", "websocket", `Не удалось открыть ${safeTarget}`, error);
    reconnectTimer = setTimeout(connect, 3000);
    return;
  }
  ws = socket;
  socket.onopen = () => {
    if (socket !== ws) return;
    clientLog("info", "websocket", `Соединение открыто: ${safeTarget}`);
    if (pendingAuth) send(pendingAuth);
    else if (session)
      send({ type: "hello", player_id: session.playerId, token: session.token });
    // Нет welcome: возможно, порт занят чужой программой или сервер переехал.
    setTimeout(() => {
      if (socket === ws && !wsGreeted && (session || pendingAuth)) {
        clientLog("warning", "websocket", `Нет welcome от ${safeTarget}`);
        try { socket.close(); } catch (e) {}
      }
    }, 3000);
  };
  socket.onmessage = onMessage;
  socket.onerror = () => {
    clientLog("warning", "websocket", `Ошибка соединения: ${safeTarget}`);
  };
  socket.onclose = (event) => {
    if (socket !== ws) return;
    clientLog("warning", "websocket",
      `Соединение закрыто: ${safeTarget}; code=${event.code}; reason=${cleanLogText(event.reason, 300)}`);
    $("conn").textContent = "offline"; $("conn").classList.remove("on");
    setQueueUI(false);
    if (!wsGreeted && !localStorage.getItem("agentcards_server")
        && wsPortIndex < WS_CANDIDATES.length - 1) wsPortIndex++;
    if (session || pendingAuth)
      reconnectTimer = setTimeout(connect, 1200);  // авто-реконнект (ADR-0005)
  };
}

// ---------------------------------------------------------- колоды и редактор
const DECK_EDIT_KEY = "agentcards_deck_editor_v1";
const DECK_HOST_ICONS = {
  kimi: "UI-036", opencode: "UI-037", claude: "UI-039",
  cursor: "UI-040", vscode: "UI-041"
};
const DECK_HOST_FALLBACKS = { kimi: "UI-015", opencode: "UI-016" };
let deckDraft = null;
let deckEditorRequest = 0;

function deckHostKey(host) { return host || "all"; }
function readDeckEdits() {
  try {
    const value = JSON.parse(localStorage.getItem(DECK_EDIT_KEY) || "{}");
    return value && typeof value === "object" ? value : {};
  } catch (e) { return {}; }
}
function validDeckEdit(value) {
  if (!value || !Array.isArray(value.deck) || value.deck.length !== 30)
    return false;
  const counts = {};
  for (const cid of value.deck) {
    if (!Number.isInteger(cid) || !catalog[cid]) return false;
    counts[cid] = (counts[cid] || 0) + 1;
    if (counts[cid] > 2) return false;
  }
  return true;
}
function savedDeckForHost(host) {
  const value = readDeckEdits()[deckHostKey(host)];
  return validDeckEdit(value) ? value : null;
}
function saveDeckDraft() {
  if (!deckDraft || deckDraft.deck.length !== 30) return;
  const all = readDeckEdits();
  all[deckHostKey(deckDraft.host)] = {
    deck: deckDraft.deck.slice(), removed: { ...deckDraft.removed } };
  localStorage.setItem(DECK_EDIT_KEY, JSON.stringify(all));
}

async function loadDeckChoices() {
  const box = $("deckChoices");
  if (!box) return;
  box.innerHTML = "<div class=\"deck-preview-empty\">Сканируем агентов…</div>";
  let hosts = [];
  try {
    const r = await fetch("/api/hosts");
    if (r.ok) hosts = await r.json();
  } catch (e) {}
  deckHosts = [{ id: "", name: "Вся машина", tools: 0, cards: 0,
                 icon: "UI-038" }];
  for (const h of hosts) {
    deckHosts.push({ ...h, icon: DECK_HOST_ICONS[h.id] || "UI-003" });
    deckHosts[0].tools += h.tools || 0;
    deckHosts[0].cards += h.cards || 0;
  }
  if (!deckHosts.some(h => h.id === selectedDeckHost)) selectedDeckHost = "";
  box.innerHTML = "";
  for (const host of deckHosts) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "deck-choice" + (host.id === selectedDeckHost ? " selected" : "");
    b.dataset.host = host.id;
    b.setAttribute("aria-label", `Колода ${host.name}`);
    b.title = "Один клик — выбрать; двойной клик — изменить колоду";
    const fallback = DECK_HOST_FALLBACKS[host.id] || "UI-003";
    const icon = uiImg(host.icon) || uiImg(fallback);
    b.innerHTML = `${icon ? `<img src="${icon}" alt="" draggable="false">` : ""}
      <span class="deck-name">${host.name}</span>
      <span class="deck-meta">${host.cards} карт</span>`;
    b.onclick = () => {
      selectedDeckHost = host.id;
      if (host.id) localStorage.setItem("agentcards_deck_host", host.id);
      else localStorage.removeItem("agentcards_deck_host");
      box.querySelectorAll(".deck-choice").forEach(el =>
        el.classList.toggle("selected", el.dataset.host === host.id));
    };
    b.ondblclick = (e) => { e.preventDefault(); openDeckEditor(host); };
    box.appendChild(b);
  }
}

function deckIdCounts(ids) {
  const counts = {};
  for (const cid of ids) counts[cid] = (counts[cid] || 0) + 1;
  return counts;
}
function deckReplacement(draft, removedId) {
  const counts = deckIdCounts(draft.deck);
  const removed = new Set(Object.keys(draft.removed)
    .filter(cid => draft.removed[cid] > 0).map(Number));
  removed.add(removedId);
  const spells = draft.deck.filter(cid => catalog[cid] && catalog[cid].spell).length;
  const ownedCopies = {};
  for (const found of draft.found || [])
    ownedCopies[found.card_id] = Math.min(2, found.copies || 1);
  const usable = cid => {
    const c = catalog[cid];
    const limit = ownedCopies[cid] || 2;
    return cid > 0 && c && !removed.has(cid) && (counts[cid] || 0) < limit
      && (!c.spell || spells < 10);
  };
  // Сначала карты исходной колоды, затем найденные на машине, затем общий стек.
  for (const cid of draft.base) if (usable(cid)) return cid;
  const owned = [...new Set((draft.found || []).map(f => f.card_id))]
    .filter(usable).sort((a, b) => catalog[b].cost - catalog[a].cost || a - b);
  if (owned.length) return owned[0];
  const oldCost = catalog[removedId] ? catalog[removedId].cost : 3;
  const common = Object.keys(catalog).map(Number)
    .filter(cid => cid < 9000 && usable(cid))
    .sort((a, b) => Number(!!catalog[a].spell) - Number(!!catalog[b].spell)
      || Math.abs(catalog[a].cost - oldCost) - Math.abs(catalog[b].cost - oldCost)
      || a - b);
  return common.length ? common[0] : null;
}
function removeDeckCard(cid) {
  if (!deckDraft) return;
  const index = deckDraft.deck.indexOf(cid);
  if (index < 0) return;
  const replacement = deckReplacement(deckDraft, cid);
  if (replacement === null) return;
  deckDraft.deck.splice(index, 1);
  deckDraft.deck.push(replacement);
  deckDraft.removed[cid] = (deckDraft.removed[cid] || 0) + 1;
  saveDeckDraft();
  renderDeckEditor();
}
function returnDeckCard(cid) {
  if (!deckDraft || !deckDraft.removed[cid]) return;
  const owned = new Set((deckDraft.found || []).map(f => f.card_id));
  // Возврат вытесняет карту-добивку; если все карты свои — последнюю другую.
  let index = -1;
  for (let i = deckDraft.deck.length - 1; i >= 0; i--) {
    if (deckDraft.deck[i] !== cid && !owned.has(deckDraft.deck[i])) { index = i; break; }
  }
  if (index < 0) index = deckDraft.deck.findIndex(id => id !== cid);
  if (index < 0) return;
  const displaced = deckDraft.deck.splice(index, 1)[0];
  deckDraft.deck.push(cid);
  deckDraft.removed[cid]--;
  if (!deckDraft.removed[cid]) delete deckDraft.removed[cid];
  deckDraft.removed[displaced] = (deckDraft.removed[displaced] || 0) + 1;
  saveDeckDraft();
  renderDeckEditor();
}

function deckEditorItems(ids, removedMode, query) {
  const counts = removedMode ? ids : deckIdCounts(ids);
  return Object.keys(counts).map(Number).filter(cid => {
    const c = catalog[cid];
    if (!c || !counts[cid]) return false;
    const hay = `${c.name} ${c.type} ${CARD_DESCR[String(cid)] || ""}`.toLowerCase();
    return !query || hay.includes(query);
  }).sort((a, b) => catalog[a].type.localeCompare(catalog[b].type)
    || catalog[a].name.localeCompare(catalog[b].name));
}
function appendDeckEditorSection(body, title, cids, counts, removedMode) {
  const heading = document.createElement("div");
  heading.className = "gal-sec";
  const copies = cids.reduce((sum, cid) => sum + counts[cid], 0);
  heading.textContent = `${title} · ${copies}`;
  body.appendChild(heading);
  const grid = document.createElement("div");
  grid.className = "deck-edit-grid";
  for (const cid of cids) {
    const card = catalog[cid];
    const item = document.createElement("div");
    item.className = "deck-edit-item" + (removedMode ? " removed" : "");
    item.dataset.cardId = cid;
    item.appendChild(cardEl(card, card.spell ? null : {
      attack: card.attack, health: card.health, keywords: card.keywords || [] }));
    const name = document.createElement("div");
    name.className = "deck-edit-name"; name.textContent = card.name;
    item.appendChild(name);
    const copies = document.createElement("div");
    copies.className = "deck-edit-copy"; copies.textContent = `×${counts[cid]}`;
    item.appendChild(copies);
    const button = document.createElement("button");
    button.type = "button";
    button.className = "deck-edit-action";
    button.textContent = removedMode ? "+ Вернуть" : "− Убрать";
    button.onclick = () => removedMode ? returnDeckCard(cid) : removeDeckCard(cid);
    item.appendChild(button);
    grid.appendChild(item);
  }
  body.appendChild(grid);
}
function renderDeckEditor() {
  if (!deckDraft) return;
  const query = $("deckEditSearch").value.trim().toLowerCase();
  $("deckEditorTitle").textContent = `Колода: ${deckDraft.name}`;
  $("deckEditorCount").textContent = `${deckDraft.deck.length}/30`;
  const body = $("deckEditorBody");
  body.innerHTML = "";
  const current = deckEditorItems(deckDraft.deck, false, query);
  const removedIds = deckEditorItems(deckDraft.removed, true, query);
  const currentCounts = deckIdCounts(deckDraft.deck);
  if (current.length)
    appendDeckEditorSection(body, "В колоде", current, currentCounts, false);
  if (removedIds.length)
    appendDeckEditorSection(body, "Убранные — можно вернуть", removedIds,
      deckDraft.removed, true);
  if (!current.length && !removedIds.length)
    body.innerHTML = "<div class=\"deck-preview-empty\">Карты не найдены.</div>";
}

async function openDeckEditor(host) {
  const seq = ++deckEditorRequest;
  hideDetail();
  $("deckEditor").hidden = false;
  $("deckEditorTitle").textContent = `Колода: ${host.name}`;
  $("deckEditorCount").textContent = "—";
  $("deckEditSearch").value = "";
  $("deckEditorBody").innerHTML =
    "<div class=\"deck-preview-empty\">Собираем колоду…</div>";
  let data = null;
  try {
    const r = await fetch("/api/deck" + (host.id ? `?host=${host.id}` : ""));
    if (r.ok) data = await r.json();
  } catch (e) {}
  if (seq !== deckEditorRequest) return;
  if (!data || !Array.isArray(data.deck) || data.deck.length !== 30) {
    $("deckEditorBody").innerHTML =
      "<div class=\"deck-preview-empty\">Локальный агент не отвечает. Нажми «Готово» и пересканируй окружение.</div>";
    return;
  }
  const saved = savedDeckForHost(host.id);
  deckDraft = { host: host.id, name: host.name,
    base: data.deck.slice(), found: data.found_cards || [],
    deck: saved ? saved.deck.slice() : data.deck.slice(),
    removed: saved ? { ...saved.removed } : {} };
  saveDeckDraft();
  renderDeckEditor();
}
function closeDeckEditor() {
  deckEditorRequest++;
  $("deckEditor").hidden = true;
  deckDraft = null;
  hideDetail();
}

async function myDeck() {
  const saved = savedDeckForHost(selectedDeckHost);
  if (saved) return saved.deck.slice();
  try {
    const r = await fetch("/api/deck" +
      (selectedDeckHost ? `?host=${selectedDeckHost}` : ""));
    if (r.ok) {
      const d = await r.json();
      if (Array.isArray(d.deck) && d.deck.length === 30) return d.deck;
    }
  } catch (e) {}
  return null;
}

async function sendWithDeck(type) {
  if (!session) { showAuth("сначала войдите в аккаунт"); return; }
  const msg = { type };
  const deck = await myDeck();
  if (deck) msg.deck = deck;
  if (ws && ws.readyState === 1 && wsGreeted) send(msg);
  else {
    pendingGameMessage = msg;
    try { if (ws) ws.close(); } catch (e) {}
    connect();
  }
}

async function collectDiagnostics() {
  const buttons = [$("btnDiagnostics"), $("btnAuthDiagnostics")].filter(Boolean);
  const output = $("lobby").hidden ? $("authMsg") : $("lobbyMsg");
  buttons.forEach(button => { button.disabled = true; });
  output.textContent = "Собираю журналы в ZIP…";
  try {
    await flushClientLogs();
    const response = await fetch("/api/diagnostics", { method: "POST" });
    const data = await response.json();
    if (!response.ok || !data.archive) throw new Error(data.error || "агент не отвечает");
    output.textContent = `Архив создан: ${data.archive}. Передайте этот ZIP разработчику.`;
    clientLog("info", "diagnostics", "Диагностический ZIP создан");
  } catch (error) {
    clientLog("error", "diagnostics", "Не удалось создать диагностический ZIP", error);
    output.textContent = `Не удалось собрать логи: ${cleanLogText(error.message, 300)}`;
  } finally {
    buttons.forEach(button => { button.disabled = false; });
  }
}

// ---------------------------------------------------------------- старт
async function init() {
  const cat = await fetch("../data/card_catalog.json").then(r => r.json())
    .catch(() => fetch("/data/card_catalog.json").then(r => r.json()));
  cat.cards.forEach(c => catalog[c.id] = c);
  await fetch("../data/generic_cards.json").then(r => r.json())
    .then(gen => gen.cards.forEach(c => catalog[c.id] = c))
    .catch(() => {});
  catalog[0] = { id: 0, name: "Монетка", type: "token", cost: 0,
                 spell: { kind: "gain_mana", n: 1 } };

  const lobbyBg = uiImg("UI-019");
  if (lobbyBg) {
    $("lobby").style.background = `url("${lobbyBg}") center / cover no-repeat`;
    $("auth").style.background = `url("${lobbyBg}") center / cover no-repeat`;
  }
  const tableBg = uiImg("UI-001");
  if (tableBg) $("table").style.background =
    `url("${tableBg}") center / cover no-repeat fixed`;
  const logo = uiImg("UI-003");
  if (logo) { $("lobbyLogo").src = logo; $("authLogo").src = logo; }
  else { $("lobbyLogo").style.display = "none"; $("authLogo").style.display = "none"; }
  const icoMap = { heart: "UI-007", deckback: "UI-002" };
  document.querySelectorAll("img[data-ico]").forEach(img => {
    const src = uiImg(icoMap[img.dataset.ico]);
    if (src) img.src = src;
  });
  const myAva = uiImg("UI-015"), oppAva = uiImg("UI-016");
  if (myAva) $("myAvatar").src = myAva;
  if (oppAva) $("oppAvatar").src = oppAva;

  $("authLoginTab").onclick = () => setAuthMode("login");
  $("authRegisterTab").onclick = () => setAuthMode("register");
  $("btnDiagnostics").onclick = collectDiagnostics;
  $("btnAuthDiagnostics").onclick = collectDiagnostics;
  $("authForm").onsubmit = (e) => {
    e.preventDefault();
    if (authBusy) return;
    const login = $("authLogin").value.trim();
    const password = $("authPassword").value;
    authCredentials = { login, password };
    pendingAuth = { type: authMode, login, password };
    authBusy = true;
    $("authSubmit").disabled = true;
    $("authMsg").textContent = authMode === "login"
      ? "Входим…" : "Создаём аккаунт…";
    if (ws && ws.readyState === 1) send(pendingAuth);
    else connect();
  };
  $("btnLogout").onclick = () => {
    if (session) send({ type: "logout", token: session.token });
    const old = ws;
    ws = null;
    try { if (old) old.close(); } catch (e) {}
    authCredentials = null;
    pendingAuth = null;
    match = null;
    showAuth("Вы вышли из аккаунта");
  };

  const srv = $("serverAddr"), srvSelect = $("serverSelect");
  const storedServer = localStorage.getItem("agentcards_server") || "";
  srvSelect.value = !storedServer ? "" :
    (storedServer === "186.246.61.123:8765" ? storedServer : "custom");
  srv.hidden = srvSelect.value !== "custom";
  srv.value = srvSelect.value === "custom" ? storedServer : "";
  const applyServer = (value) => {
    if (value) localStorage.setItem("agentcards_server", value);
    else localStorage.removeItem("agentcards_server");
    wsPortIndex = 0;
    $("lobbyMsg").textContent = "подключаемся к серверу…";
    try { if (ws) ws.close(); } catch (e) {}
    if (session || pendingAuth) connect();
  };
  srvSelect.onchange = () => {
    srv.hidden = srvSelect.value !== "custom";
    if (srvSelect.value === "custom") { srv.focus(); return; }
    applyServer(srvSelect.value);
  };
  srv.addEventListener("change", () => {
    const value = srv.value.trim();
    if (value) applyServer(value);
  });

  $("btnRescan").onclick = async () => {
    $("btnRescan").disabled = true;
    $("lobbyMsg").textContent = "сканирую окружение…";
    try {
      const r = await fetch("/api/rescan", { method: "POST" });
      const d = r.ok ? await r.json() : null;
      $("lobbyMsg").textContent = d && d.tools !== undefined
        ? `найдено инструментов: ${d.tools} (по алиасам: ${d.aliases})`
        : "агент не отвечает — колода из кэша";
    } catch (e) {
      $("lobbyMsg").textContent = "агент не отвечает — колода из кэша";
    }
    $("btnRescan").disabled = false;
    loadDeckChoices();
  };
  $("btnBot").onclick = () => sendWithDeck("play_bot");
  $("btnQueue").onclick = () => {
    if (inQueue) {
      send({ type: "queue_leave" });
      setQueueUI(false);
      $("lobbyMsg").textContent = "вы вышли из очереди";
      return;
    }
    sendWithDeck("queue_join");
    setQueueUI(true);
    $("lobbyMsg").textContent = "в очереди…";
  };
  $("btnEndPlay").onclick = () => { intent({ kind: "end_play_phase" }); selected = null; };
  $("btnEndTurn").onclick = () => { intent({ kind: "end_turn" }); selected = null; };
  $("btnLobby").onclick = () => {
    $("overlay").hidden = true;
    showLobby(true);
    if (session && (!ws || ws.readyState !== 1)) connect();
  };
  const rulesToggle = (show) => { $("rules").hidden = !show; };
  $("btnRules").onclick = tutShow;
  $("btnRules2").onclick = tutShow;
  $("btnRulesClose").onclick = () => rulesToggle(false);
  $("tutPrev").onclick = () => { if (tutIndex > 0) { tutIndex--; tutRender(); } };
  $("tutNext").onclick = () => {
    if (tutIndex < TUT_STEPS.length - 1) { tutIndex++; tutRender(); }
    else rulesToggle(false);
  };
  $("rules").onclick = (e) => { if (e.target.id === "rules") rulesToggle(false); };
  $("btnGallery").onclick = openGallery;
  $("btnGalleryClose").onclick = closeGallery;
  $("galSearch").addEventListener("input",
    (e) => renderGallery(e.target.value.trim().toLowerCase()));
  $("btnDeckEditorClose").onclick = closeDeckEditor;
  $("deckEditSearch").addEventListener("input", renderDeckEditor);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("gallery").hidden) closeGallery();
    if (e.key === "Escape" && !$("deckEditor").hidden) closeDeckEditor();
  });

  try { session = JSON.parse(localStorage.getItem("agentcards") || "null"); }
  catch (e) { session = null; }
  if (session && session.playerId && session.token) {
    $("authLogin").value = session.playerId;
    showLobby(true);
    connect();
  } else {
    session = null;
    showAuth();
  }
}

// ---------------------------------------------------------------- галерея карт
// Все карты каталога: сначала установленные у игрока, потом остальные.
// Описание из card_descriptions.json, ссылки — card_links.json.
let galOwned = new Set();
const GAL_TYPE_ORDER = { model: 0, mcp: 1, subagent: 2, skill: 3 };

async function openGallery() {
  hideDetail();
  $("lobby").hidden = true;
  $("gallery").hidden = false;
  const col = await fetch("/api/collection")
    .then(r => r.ok ? r.json() : []).catch(() => []);
  galOwned = new Set(col.map(e => e.card_id));
  renderGallery($("galSearch").value.trim().toLowerCase());
}

function closeGallery() {
  hideDetail();
  $("gallery").hidden = true;
  $("lobby").hidden = false;
}

function galCardEntry(card) {
  const wrap = document.createElement("div");
  wrap.className = "gal-item" + (galOwned.has(card.id) ? " owned" : "");
  const el = cardEl(card, card.spell ? null : {
    attack: card.attack, health: card.health, keywords: card.keywords || [] });
  wrap.appendChild(el);
  const link = CARD_LINKS[String(card.id)];
  const info = document.createElement("div");
  info.innerHTML =
    (galOwned.has(card.id)
      ? `<div class="gal-own-mark">✓ установлено</div>` : "") +
    `<div class="gal-desc">${CARD_DESCR[String(card.id)] || ""}</div>` +
    (link ? `<a class="gal-link" href="${link.url}" target="_blank" ` +
      `rel="noopener noreferrer">${link.label}</a>` : "");
  wrap.appendChild(info);
  return wrap;
}

function renderGallery(q) {
  const body = $("galBody");
  body.innerHTML = "";
  const all = Object.values(catalog)
    .filter(c => c.id > 0 && c.id < 9000 && FRAME_TYPES[c.type])
    .filter(c => !q || c.name.toLowerCase().includes(q))
    .sort((a, b) => (GAL_TYPE_ORDER[a.type] - GAL_TYPE_ORDER[b.type])
      || (a.cost - b.cost) || a.name.localeCompare(b.name));
  const own = all.filter(c => galOwned.has(c.id));
  const rest = all.filter(c => !galOwned.has(c.id));
  const mkSection = (title, cards) => {
    if (!cards.length) return;
    const h = document.createElement("div");
    h.className = "gal-sec";
    h.textContent = `${title} (${cards.length})`;
    body.appendChild(h);
    const grid = document.createElement("div");
    grid.className = "gal-grid";
    cards.forEach(c => grid.appendChild(galCardEntry(c)));
    body.appendChild(grid);
  };
  mkSection("Установлено у вас", own);
  mkSection(own.length ? "Остальные карты" : "Все карты", rest);
  if (!own.length && !rest.length)
    body.innerHTML = `<div class="gal-sec">Ничего не найдено по запросу «${q}»</div>`;
}

// ---------------------------------------------------------------- статистика лобби
// Источник — игровой сервер (welcome + game_over по WS), а не локальная БД:
// партии идут на сервере, локальная /api/stats всегда была пустой.
function setLobbyStats(s) {
  if (!s) return;
  const el = $("lobbyStats");
  if (!el) return;
  const wr = s.games ? Math.round(100 * s.wins / s.games) : 0;
  el.innerHTML = `рейтинг <b>${s.rating}</b> • партий <b>${s.games}</b> • ` +
    `побед <b>${s.wins}</b> (${wr}%)`;
}

// ---------------------------------------------------------------- туториал
// Пошаговый иллюстрированный «Как играть» (кнопки «?» в лобби и на столе).
// Иллюстрации — из настоящих ассетов игры (иконки, аватары, карты, баннеры).
const TUT_ART = {
  heroes: () => `<div class="tut-heroes">
    <div class="tut-hero"><img src="${uiImg("UI-015")}" alt="вы">
      <span class="tut-hp">${icoImg("heart")}25</span></div>
    <div class="tut-vs">VS</div>
    <div class="tut-hero"><img src="${uiImg("UI-016")}" alt="оппонент">
      <span class="tut-hp">${icoImg("heart")}25</span></div></div>`,
  mana: () => `<div class="tut-mana">
    <img src="${uiImg("UI-004")}"><img src="${uiImg("UI-004")}">
    <img src="${uiImg("UI-004")}"><img src="${uiImg("UI-005")}">
    <img src="${uiImg("UI-005")}"><b>3/5</b></div>`,
  phases: () => `<div class="tut-phases">
    <span>1. Добор карты</span><i>→</i><span>2. Розыгрыш</span><i>→</i>
    <span>3. Атака</span><i>→</i><span>4. «Конец хода»</span></div>`,
  card: (s) => `<div class="tut-card-anatomy">
    <img class="tut-card-img" src="${cardArt(s.card_id || 1)}" alt="карта">
    <div class="tut-callouts">
      <p>${icoImg("sword")}<b>Атака</b> — урон в бою</p>
      <p>${icoImg("heart")}<b>Здоровье</b> — сколько урона выдержит</p>
      <p><span class="tut-cost">8</span><b>Цена</b> — мана за розыгрыш</p>
    </div></div>`,
  keywords: () => `<div class="tut-keywords">
    <p><img src="${uiImg("UI-008")}"><b>Провокация</b><br>враг обязан бить это существо</p>
    <p><img src="${uiImg("UI-009")}"><b>Рывок</b><br>атакует сразу при выходе</p>
    <p><img src="${uiImg("UI-010")}"><b>Добор</b><br>+1 карта при розыгрыше</p></div>`,
  spells: (s) => `<div class="tut-spells">
    <img class="tut-card-img" src="${cardArt(s.card_id || 62)}" alt="заклинание">
    <div class="tut-callouts">
      <p><b>Урон</b> — в цель</p><p><b>Усиление</b> — +атака/+здоровье</p>
      <p><b>Добор</b> — карты в руку</p><p><b>Устранение</b> — убить существо</p>
    </div></div>`,
  logo: () => `<img class="tut-logo" src="${uiImg("UI-003")}" alt="Decard">`,
  banner: () => `<img class="tut-banner" src="${uiImg("UI-017")}" alt="победа">`,
};
// Контент туториала — client/content/tutorial.json. Правится визуально в
// tools/tutorial_editor.html (тексты и раскладка). Здесь — запасные тексты
// на случай, если JSON не прочитался.
let TUT_LAYOUT = { panel_width: 640, art_height: 190, art_scale: 1,
  text_first: false, text_font_size: 15, text_align: "center",
  text_width: 480, text_height: 96, text_margin_top: 0 };
let TUT_STEPS = [
  { art: "heroes", title: "Цель игры",
    text: "У каждого героя 25 здоровья. Побеждает тот, кто первым снизит здоровье соперника до нуля." },
  { art: "mana", title: "Мана — ресурс хода",
    text: "Мана растёт каждый ход (максимум 10) и тратится на розыгрыш карт." },
  { art: "phases", title: "Порядок хода",
    text: "Добор карты → розыгрыш карт за ману → атака существами → «Конец хода»." },
  { art: "card", card_id: 1, title: "Анатомия карты",
    text: "Меч — атака, сердце — здоровье, кристалл — цена в мане." },
  { art: "keywords", title: "Атака и ключевые слова",
    text: "Кликните своё существо, затем цель. Провокацию бьют первой, Рывок атакует сразу." },
  { art: "spells", card_id: 62, title: "Заклинания",
    text: "Карты-навыки — разовые эффекты: урон, усиление, добор, устранение." },
  { art: "logo", title: "Колода — ваш компьютер",
    text: "Колода собирается из реальных инструментов этого компьютера." },
  { art: "banner", title: "Победа!",
    text: "Снизьте здоровье соперника до нуля. Удачи!" },
];
let tutIndex = 0;
fetch("content/tutorial.json").then(r => r.ok ? r.json() : null)
  .then(cfg => {
    if (!cfg) return;
    if (cfg.layout) TUT_LAYOUT = Object.assign(TUT_LAYOUT, cfg.layout);
    if (Array.isArray(cfg.steps) && cfg.steps.length) TUT_STEPS = cfg.steps;
  }).catch(() => {});
function tutApplyLayout() {
  const L = TUT_LAYOUT;
  const card = document.querySelector(".rules-card.tutorial");
  card.style.maxWidth = L.panel_width + "px";
  card.style.width = `min(${L.panel_width}px, 92vw)`;
  card.style.display = "flex"; card.style.flexDirection = "column";
  $("tutTitle").style.order = 0;
  const art = $("tutArt"), txt = $("tutText");
  art.style.order = L.text_first ? 2 : 1;
  txt.style.order = L.text_first ? 1 : 2;
  $("tutDots").style.order = 3;
  document.querySelector(".tut-nav").style.order = 4;
  art.style.minHeight = L.art_height + "px";
  art.style.transform = L.art_scale !== 1 ? `scale(${L.art_scale})` : "";
  txt.style.fontSize = L.text_font_size + "px";
  txt.style.textAlign = L.text_align;
  const textH = Number(L.text_height) || Number(L.text_min_height) || 96;
  txt.style.width = (Number(L.text_width) || 480) + "px";
  txt.style.maxWidth = "100%";
  txt.style.height = textH + "px";
  txt.style.minHeight = textH + "px";
  txt.style.flex = "0 0 auto";
  txt.style.alignSelf = "center";
  txt.style.boxSizing = "border-box";
  txt.style.overflow = "auto";
  txt.style.marginTop = L.text_margin_top + "px";
}
function tutRender() {
  const s = TUT_STEPS[tutIndex];
  $("tutTitle").textContent = `${tutIndex + 1}/${TUT_STEPS.length}. ${s.title}`;
  $("tutArt").innerHTML = (TUT_ART[s.art] || TUT_ART.logo)(s);
  $("tutText").textContent = s.text;
  $("tutDots").innerHTML = TUT_STEPS.map((_, i) =>
    `<span class="tut-dot${i === tutIndex ? " on" : ""}"></span>`).join("");
  $("tutPrev").disabled = tutIndex === 0;
  $("tutNext").textContent =
    tutIndex === TUT_STEPS.length - 1 ? "Играть!" : "Далее →";
}
function tutShow() {
  tutIndex = 0;
  tutApplyLayout();
  tutRender();
  $("rules").hidden = false;
}

init();
