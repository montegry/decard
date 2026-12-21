/* P0: регрессии финального CSS-каскада и безопасной зоны плеера.
   Запуск: node client/tests/responsive_layout_test.js */
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");

const root = path.join(__dirname, "..");
const css = fs.readFileSync(path.join(root, "visual.css"), "utf8");
const js = fs.readFileSync(path.join(root, "client.js"), "utf8");
const marker = "/* P0: единая адаптивность галереи, безопасная зона плеера и мобильный стол. */";
const p0 = css.slice(css.indexOf(marker));
let checks = 0;

function check(condition, label) {
  assert.ok(condition, label);
  checks++;
  console.log("ok -", label);
}

check(p0.length > marker.length, "P0-правила находятся в конце финального каскада");
check(p0.includes("@media (max-width: 1000px)") &&
  p0.includes("#galWorkspace { display: block; }") &&
  p0.includes("#galPanel.mobile-open { display: block; }"),
  "галерея переключается в мобильную компоновку на всей ширине до 1000 px");
check(/#btnGalPanelClose\s*\{[^}]*display:\s*block;/s.test(p0),
  "кнопка закрытия панели не перезаписывается базовым display:none");

check(p0.includes(".audio-player:not(.in-match)") &&
  p0.includes("width: min(560px, 100vw)") &&
  p0.includes("body.audio-docked #galPanel { bottom: 84px; }") &&
  p0.includes("body.audio-docked #gallery") &&
  p0.includes("body.audio-docked #deckEditor") &&
  p0.includes("body.audio-docked #lobby { bottom: 84px; padding-bottom: 30px; }"),
  "плеер и нижняя безопасная зона отделены от прокручиваемого содержимого");
check(js.includes('document.body.classList.toggle("audio-docked", !player.hidden && !inMatch)'),
  "безопасная зона плеера синхронизируется с auth и матчем");

check(p0.includes(".hand { width: 100%; max-width: 100%; gap: 5px; padding: 10px 8px; }") &&
  p0.includes("width: clamp(64px, calc((100vw - 47px) / 4), 94px)"),
  "четыре карты руки масштабируются по доступной ширине");
check(p0.includes(".board { width: 100%; max-width: 100%; }"),
  "мобильное поле ограничено контейнером стола");
check(/#midBar \.header-icon,[^}]*\{/s.test(p0) &&
  /width:\s*44px;[\s\S]*?min-width:\s*44px;[\s\S]*?height:\s*44px;[\s\S]*?min-height:\s*44px;/.test(p0) &&
  p0.includes("#midBar #btnEndPlay") && p0.includes("flex: 1 1 0"),
  "сенсорные цели 44 px помещаются в одной строке действий");
check(p0.includes(".audio-icon { width: 44px; min-width: 44px; height: 44px; }"),
  "сенсорные кнопки плеера имеют высоту 44 px");

check(css.includes(".auth-intro { min-width: 0; container-type: inline-size; }") &&
  css.includes("font: italic 800 clamp(42px, 15cqw, 104px)/.96 var(--title);"),
  "заголовок входа масштабируется от колонки и не уходит под форму");
check(css.includes(".auth-intro h1 { font-size: clamp(48px, 12vw, 72px); }"),
  "мобильный размер заголовка входа сохранён");

check(css.includes(".deck-choice img { width: 104px; height: 104px; }") &&
  css.includes("#deckChoices .deck-choice { min-height: 156px; gap: 4px; }"),
  "портреты колод увеличены вместе с карточкой выбора");
check(css.includes("width: clamp(84px, calc((96vw - 86px) / 7), 108px)") &&
  css.includes("width: clamp(88px, calc((96vw - 70px) / 6), 118px)"),
  "карты стола и небольшой руки увеличены с учётом доступной ширины");
check(css.includes("#table .card.fr .z-name-xl { font-size: 9.2cqw; }") &&
  css.includes("#table .card.fr .z-atk,") &&
  css.includes("font-size: 11.5cqw;"),
  "подписи и характеристики боевых карт масштабируются с увеличенной картой");
check(css.includes(".hand:has(.card:nth-child(7)) .card") &&
  css.includes(".hand:has(.card:nth-child(9)) { justify-content: flex-start; overflow-x: auto; overflow-y: hidden; }"),
  "полная рука сохраняет доступ к картам без выхода за экран");

check(css.includes(":root { --page-gutter: clamp(16px, 3vw, 56px); }") &&
  css.includes("#lobby { align-items: stretch; }") &&
  /\.app-head\s*\{[^}]*width:\s*100%;[^}]*margin:\s*0;[^}]*padding:\s*0 var\(--page-gutter\);/s.test(css) &&
  /\.hero-content\s*\{[^}]*width:\s*100%;[^}]*margin:\s*0;[^}]*padding:\s*0 var\(--page-gutter\) 12px;/s.test(css) &&
  /\.lobby-content\s*\{[^}]*width:\s*100%;[^}]*margin:\s*0;[^}]*padding:\s*34px var\(--page-gutter\) 100px;/s.test(css),
  "арена использует всю ширину окна с небольшими управляемыми отступами");
check(css.includes("@media (max-width: 850px)") &&
  css.includes(".app-head { padding: 8px var(--page-gutter) 0; }") &&
  css.includes(".lobby-content { width: 100%; padding-top: 25px; }") &&
  css.includes(":root { --page-gutter: 16px; }"),
  "полноширинная арена сохраняет мобильные отступы");

check(/\.arena-setup-grid\s*\{[^}]*grid-template-columns:\s*minmax\(0, 1fr\) minmax\(280px, 340px\)/s.test(css) &&
  css.includes(".lobby-profile {") && css.includes("#btnLobbyProfile { width: 100%; min-height: 44px;"),
  "профиль занимает соседнюю колонку и сохраняет доступную кнопку");
check(css.includes("@media (max-width: 1000px)") &&
  css.includes(".arena-setup-grid { grid-template-columns: 1fr; }") &&
  css.includes("@media (max-width: 420px)") &&
  css.includes(".lobby-profile-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }"),
  "профиль переносится под панель на узком экране без фиксированной ширины");

console.log(`RESPONSIVE_LAYOUT checks=${checks}`);
