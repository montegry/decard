/* W5: правая панель галереи, игровые поля и провенанс документации.
   Запуск: node client/tests/gallery_panel_test.js */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const file = path.join(__dirname, "..", "client.js");
const original = fs.readFileSync(file, "utf8");
const source = original.replace(/\ninit\(\);\s*$/, "\n");
if (source === original) throw new Error("Не найден финальный вызов init()");

class ClassList {
  constructor(el) { this.el = el; this.values = new Set(); }
  add(...names) { names.forEach(name => this.values.add(name)); }
  remove(...names) { names.forEach(name => this.values.delete(name)); }
  toggle(name, force) {
    const on = force === undefined ? !this.values.has(name) : Boolean(force);
    if (on) this.values.add(name); else this.values.delete(name);
  }
  contains(name) { return this.values.has(name); }
}

let nextId = 1;
class Element {
  constructor(tag = "div") {
    this.tagName = tag.toUpperCase();
    this.id = `el-${nextId++}`;
    this.children = [];
    this.parentNode = null;
    this.dataset = {};
    this.attributes = {};
    this.style = {};
    this.classList = new ClassList(this);
    this._className = "";
    this._text = "";
    this._html = "";
    this.hidden = false;
    this.value = "";
  }
  set className(value) {
    this._className = value;
    this.classList.values = new Set(String(value).split(/\s+/).filter(Boolean));
  }
  get className() { return this._className; }
  set textContent(value) { this._text = String(value); this.children = []; }
  get textContent() {
    return this._text + this.children.map(child => child.textContent).join("");
  }
  set innerHTML(value) { this._html = String(value); if (!value) this.children = []; }
  get innerHTML() { return this._html; }
  appendChild(child) { child.parentNode = this; this.children.push(child); return child; }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name]; }
  addEventListener() {}
  closest() { return null; }
  contains() { return false; }
}

const elements = new Map();
const byId = id => {
  if (!elements.has(id)) {
    const el = new Element();
    el.id = id;
    elements.set(id, el);
  }
  return elements.get(id);
};
const descendants = root => root.children.flatMap(child => [child, ...descendants(child)]);
const context = vm.createContext({
  console,
  URLSearchParams,
  location: { search: "", hostname: "localhost" },
  window: { addEventListener() {}, ASSETS: { cards: {}, ui: {}, fx: {} } },
  document: {
    getElementById: byId,
    createElement: tag => new Element(tag),
    addEventListener() {},
    querySelector: () => new Element(),
    querySelectorAll: selector => selector === "#galBody .gal-item"
      ? descendants(byId("galBody")).filter(el => el.classList.contains("gal-item")) : [],
  },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  fetch: () => new Promise(() => {}),
  setTimeout: () => 0,
  clearTimeout() {},
  setInterval: () => 0,
  clearInterval() {},
  WebSocket: function WebSocket() {},
});
vm.runInContext(source, context, { filename: file });
vm.runInContext(`
  catalog = {
    1: { id: 1, name: "Creature", type: "model", cost: 8, attack: 9, health: 7,
         keywords: ["taunt"], rarity: "rare" },
    21: { id: 21, name: "Plain MCP", type: "mcp", cost: 5, attack: 6, health: 5,
          keywords: [], rarity: "uncommon" },
    61: { id: 61, name: "Removal spell", type: "skill", cost: 3,
          spell: { kind: "removal" }, rarity: "common" },
  };
  CARD_DESCR = { "1": "Каталог: существо", "21": "Каталог: MCP", "61": "Каталог: заклинание" };
  CARD_DOCS = { "1": {
    description_ru: "Редакционная русская справка", verified: true, card_specific: true,
    source_url: "https://example.com/docs", source_title: "Официальная документация ↗",
    official_excerpt: "Official documentation excerpt."
  } };
  CARD_LINKS = { "21": { url: "https://example.com/tool", label: "Сайт инструмента ↗" } };
  galOwned = new Set([1]);
`, context);

let checks = 0;
function check(condition, label) {
  if (!condition) throw new Error(label);
  checks++;
  console.log("ok -", label);
}
function panel() { return byId("galPanelContent"); }
function text() { return panel().textContent; }
function run(code) { return vm.runInContext(code, context); }

const html = fs.readFileSync(path.join(__dirname, "..", "index.html"), "utf8");
check(/<meta\s+name="viewport"\s+content="width=device-width,\s*initial-scale=1"\s*\/?>/.test(html),
  "viewport не разворачивает мобильную галерею до desktop-ширины");

run('renderGallery("")');
check(run("galSelectedId") === 1, "при открытии выбрана первая видимая карта");
check(panel().children.some(el => el.className === "gal-panel-art"),
  "в панели используется отдельный чистый арт");
check(!panel().children.some(el => el.classList.contains("card")),
  "в панели нет игровой рамки и чисел поверх арта");
check(text().includes("Редкая") && text().includes("8 маны") &&
  text().includes("Атака9") && text().includes("Защита (здоровье)7"),
  "редкость стоимость атака и здоровье существа видны");
check(text().includes("Провокация") && text().includes("Редакционная русская справка"),
  "способность и подробное описание присутствуют");
check(panel().children.some(el => el.tagName === "BLOCKQUOTE" &&
  el.textContent === "Official documentation excerpt."),
  "официальная выдержка отделена от русского описания");
check(text().indexOf("Official documentation excerpt.") <
  text().indexOf("Редакционная русская справка") &&
  text().includes("русское краткое описание — редакционная справка Decard"),
  "происхождение официального и редакционного текстов указано явно");
check(panel().children.some(el => el.tagName === "A" && el.href === "https://example.com/docs"),
  "ссылка ведёт на официальную документацию");

run("selectGalleryCard(catalog[61], true)");
check(!text().includes("Атака9") && text().includes("Уничтожает выбранное существо"),
  "заклинание показывает эффект без характеристик существа");
check(byId("galPanel").classList.contains("mobile-open"),
  "выбор открывает мобильную панель");
check(text().includes("официальный источник текста пока не подтверждён"),
  "непроверенное описание не выдаётся за официальное");

run('renderGallery("plain")');
check(run("galSelectedId") === 21 && text().includes("Каталог: MCP"),
  "поиск переносит выбор на видимую карту");
check(panel().children.some(el => el.tagName === "A" && el.href === "https://example.com/tool"),
  "без проверенной записи сохраняется навигационная ссылка");
run('renderGallery("нет такой карты")');
check(run("galSelectedId") === null && text().includes("Выберите карту"),
  "пустой поиск оставляет понятное состояние панели");

run('renderGallery("removal")');
const wrap = descendants(byId("galBody")).find(el => el.dataset.cardId === "61");
wrap.onkeydown({ key: " ", preventDefault() {} });
check(run("galSelectedId") === 61 && wrap.getAttribute("aria-pressed") === "true",
  "выбор карты доступен с клавиатуры и имеет aria-pressed");

run('galFilters.cost = "3"; galFilters.type = "skill"; galFilters.owned = "missing"; renderGallery("")');
const filtered = descendants(byId("galBody")).filter(el => el.classList.contains("gal-item"));
check(filtered.length === 1 && filtered[0].dataset.cardId === "61" &&
  byId("galResultCount").textContent === "1 из 3 карт",
  "мана, класс и отсутствие в коллекции применяются совместно");
run('renderGallery("creature")');
check(!descendants(byId("galBody")).some(el => el.classList.contains("gal-item")) &&
  byId("galBody").textContent.includes("и выбранным фильтрам"),
  "поиск не сбрасывает фильтры и пустой результат объяснён");
run('galFilters.cost = "10plus"; renderGallery("")');
check(!descendants(byId("galBody")).some(el => el.classList.contains("gal-item")),
  "фильтр 10+ не подменяется стоимостью 10");
run("resetGalleryFilters()");
check(run('galFilters.cost === "all" && galFilters.type === "all" && galFilters.owned === "all"') &&
  byId("galSearch").value === "" &&
  descendants(byId("galBody")).filter(el => el.classList.contains("gal-item")).length === 3,
  "сброс восстанавливает весь каталог и очищает поиск");
run('galFilters.owned = "owned"; renderGallery("")');
const ownedOnly = descendants(byId("galBody")).filter(el => el.classList.contains("gal-item"));
check(ownedOnly.length === 1 && ownedOnly[0].dataset.cardId === "1",
  "фильтр владения оставляет только установленные карты");
run('galCompact = true; renderGallery("")');
check(byId("galBody").classList.contains("compact") &&
  byId("galCompact").getAttribute("aria-pressed") === "true" &&
  byId("galCompact").textContent.includes("Обычный вид"),
  "компактный вид имеет состояние и доступное переключение");
check(/id="galCost"[\s\S]*id="galType"[\s\S]*id="galOwnedFilter"[\s\S]*id="galCompact"/.test(html),
  "фильтры и переключатель присутствуют в разметке");
console.log(`GALLERY_PANEL checks=${checks}`);
