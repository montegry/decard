/* Внешние ссылки поддержки проекта на экране входа и в лобби. */
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");

const root = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const css = fs.readFileSync(path.join(root, "visual.css"), "utf8");
const expected = "https://boosty.to/decardai?share=author_onboarding_link";
const tags = [...html.matchAll(/<a\b[^>]*data-boosty-link[^>]*>/g)].map(match => match[0]);

let checks = 0;
function check(condition, label) {
  assert.ok(condition, label);
  checks++;
  console.log("ok -", label);
}
function attr(tag, name) {
  const match = tag.match(new RegExp(`\\b${name}="([^"]*)"`));
  return match ? match[1] : null;
}

check(tags.length === 2, "ровно две Boosty-ссылки: вход и лобби");
check(tags.some(tag => attr(tag, "id") === "btnAuthBoosty"),
  "ссылка присутствует на экране входа и регистрации");
check(tags.some(tag => attr(tag, "id") === "btnLobbyBoosty"),
  "ссылка присутствует в лобби");
for (const tag of tags) {
  check(attr(tag, "href") === expected, `${attr(tag, "id")}: точный адрес Boosty`);
  check(attr(tag, "target") === "_blank", `${attr(tag, "id")}: новая вкладка или окно`);
  const rel = (attr(tag, "rel") || "").split(/\s+/);
  check(rel.includes("noopener") && rel.includes("noreferrer"),
    `${attr(tag, "id")}: безопасное открытие внешней страницы`);
  check((attr(tag, "aria-label") || "").includes("Decard"),
    `${attr(tag, "id")}: доступное описание внешней ссылки`);
}
check(/<form id="authForm"[\s\S]*id="btnAuthBoosty"[\s\S]*<\/form>/.test(html),
  "Boosty на экране входа находится внутри видимой auth-панели");
check(/<section id="lobby"[\s\S]*id="presenceStats"[\s\S]*id="btnLobbyBoosty"[\s\S]*<main class="lobby-content"/.test(html),
  "Boosty в лобби находится после счётчиков и не сжимает hero-actions");
check(/\.boosty-btn\s*\{[\s\S]*?min-height:\s*44px/.test(css),
  "обе ссылки имеют минимальную высоту цели 44 px");
check(/\.boosty-btn:focus-visible\s*\{/.test(css),
  "для клавиатурной навигации предусмотрен focus-visible");
console.log(`BOOSTY_LINK_CLIENT checks=${checks}`);
