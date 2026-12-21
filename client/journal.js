/* Decard — компактный журнал публичных событий матча.
   Не хранит скрытые карты и не изменяет GameState: только текстовое представление. */
"use strict";

const JOURNAL_KINDS = {
  action: "Действие", combat: "Бой", effect: "Эффект", system: "Ход",
};

function journalEntriesForEvents(events, context) {
  const { prevView, nextView, catalog = {}, seat = 0, oppName = "Оппонент" } = context;
  const units = new Map();
  [prevView, nextView].forEach(view => {
    if (!view || !Array.isArray(view.players)) return;
    view.players.forEach(player => (player.board || []).forEach(minion => {
      units.set(minion.instance_id, minion.card_id);
    }));
  });
  const cardName = cardId => catalog[cardId] && catalog[cardId].name
    ? catalog[cardId].name : `Карта #${cardId == null ? "?" : cardId}`;
  const unitName = iid => units.has(iid) ? cardName(units.get(iid)) : `Существо #${iid}`;
  const actor = eventSeat => eventSeat === seat ? "Вы" : oppName;
  const targetName = (event, targetSeat) => event.target === "hero"
    ? `герой (${actor(targetSeat)})` : unitName(event.target);
  const played = new Set(events.filter(event => event.type === "play" && event.iid != null)
    .map(event => event.iid));
  const entries = [];
  const add = (kind, text) => entries.push({ kind, text });

  events.forEach(event => {
    const who = actor(event.seat);
    switch (event.type) {
      case "play":
        add("action", event.seat === seat
          ? `Вы сыграли ${cardName(event.card_id)}`
          : `${who} сыграл ${cardName(event.card_id)}`);
        break;
      case "summon":
        if (!played.has(event.iid)) add("action", `${who}: ${cardName(event.card_id)} на столе`);
        break;
      case "attack":
        add("combat", `${who}: ${unitName(event.iid)} → ${targetName(event, 1 - event.seat)}`);
        break;
      case "damage": {
        const target = event.iid === "hero" ? `Герой (${actor(event.seat)})` : unitName(event.iid);
        add("combat", `${target}: −${event.amount} HP${event.lethal ? " · летально" : ""}`);
        break;
      }
      case "death":
        add("combat", `${cardName(event.card_id)} погиб`);
        break;
      case "buff":
        add("effect", `${unitName(event.iid)}: +${event.atk}/+${event.hp}`);
        break;
      case "effect":
        add("effect", event.label || cardName(event.card_id));
        break;
      case "draw":
        add("action", `${who}: добор ${event.count || 1}`);
        break;
      case "turn":
        add("system", `Ход ${event.turn}: ${event.active === seat ? "ваш" : "оппонента"}`);
        break;
    }
  });
  return entries;
}

function renderMatchJournal(entries) {
  const latest = document.getElementById("matchLogLatest");
  const list = document.getElementById("matchLogEntries");
  const count = document.getElementById("matchLogCount");
  if (!latest || !list || !count) return;
  const last = entries[entries.length - 1];
  latest.textContent = last ? `${JOURNAL_KINDS[last.kind] || "Событие"}: ${last.text}`
    : "События появятся после действий";
  count.textContent = String(entries.length);
  list.innerHTML = "";
  entries.slice().reverse().forEach(entry => {
    const item = document.createElement("li");
    item.className = `journal-entry journal-${entry.kind}`;
    const kind = document.createElement("span");
    kind.className = "journal-kind";
    kind.textContent = JOURNAL_KINDS[entry.kind] || "Событие";
    const text = document.createElement("span");
    text.className = "journal-text";
    text.textContent = entry.text;
    item.appendChild(kind);
    item.appendChild(text);
    list.appendChild(item);
  });
}

if (typeof module !== "undefined" && module.exports)
  module.exports = { journalEntriesForEvents, renderMatchJournal, JOURNAL_KINDS };
