/* Настройки обновления: никаких сетевых запросов до явного нажатия. */
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const file = path.join(__dirname, "..", "client.js");
const original = fs.readFileSync(file, "utf8");
const source = original.replace(/\ninit\(\);\s*$/, "\n");
const elements = new Map();
function byId(id) {
  if (!elements.has(id)) elements.set(id, {
    hidden: false, disabled: false, textContent: "", checked: false,
    href: "", style: {}, focus() {}, addEventListener() {},
    querySelectorAll: () => [],
  });
  return elements.get(id);
}
const requests = [];
let getResponse = { current: "1.0.0", latest: "1.1.0", status: "update_available",
  update_available: true, can_install: true,
  release_url: "https://github.com/montegry/decard/releases/tag/v1.1.0" };
let postResponse = { installer_started: true, filename: "Decard-Setup-1.1.0.exe" };
const context = vm.createContext({
  console, URLSearchParams,
  location: { search: "", hostname: "localhost" },
  window: { addEventListener() {}, matchMedia: () => ({ matches: false }) },
  document: { getElementById: byId, addEventListener() {}, activeElement: null },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  configureFeedback: next => ({ reduceMotion: false, reduceFlash: false,
    reduceShake: false, ...next }),
  fetch: (url, options) => {
    requests.push({ url, options });
    const ok = !(getResponse && getResponse.error);
    const body = options ? postResponse : getResponse;
    return Promise.resolve({ ok, json: () => Promise.resolve(body || {}) });
  },
  setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
});
vm.runInContext(source, context, { filename: file });
let checks = 0;
function check(condition, label) {
  if (!condition) throw new Error(label);
  checks++;
  console.log("ok -", label);
}
(async () => {
  vm.runInContext("setupFeedbackSettings()", context);
  const initialRequests = requests.length;
  check(requests.every(request => request.url !== "/api/update" &&
    !String(request.url).includes("github.com")),
    "инициализация не проверяет обновления и не обращается к GitHub");
  await vm.runInContext("checkClientUpdate()", context);
  check(requests.length === initialRequests + 1 &&
    requests[initialRequests].url === "/api/update" && !requests[initialRequests].options,
    "проверка выполняется одним GET после нажатия");
  check(!byId("btnInstallUpdate").hidden && !byId("updateRelease").hidden &&
    byId("updateRelease").href.endsWith("/v1.1.0"),
    "новая версия показывает установку и официальную ссылку");
  await vm.runInContext("installClientUpdate()", context);
  check(requests.length === initialRequests + 2 &&
    requests[initialRequests + 1].options.method === "POST" &&
    JSON.parse(requests[initialRequests + 1].options.body).action === "install",
    "установка отправляется только отдельным явным действием");
  check(byId("btnInstallUpdate").hidden && byId("updateStatus").textContent.includes("проверен"),
    "после запуска скрыта повторная установка и показан результат");

  getResponse = { current: "1.0.4", latest: "1.0.1", status: "newer_than_release",
    update_available: false, can_install: false };
  await vm.runInContext("checkClientUpdate()", context);
  check(byId("btnInstallUpdate").hidden && byId("updateRelease").hidden &&
    byId("updateStatus").textContent.includes("новее"),
    "более старый GitHub-релиз не предлагается как обновление");

  getResponse = { error: "сеть недоступна" };
  await vm.runInContext("checkClientUpdate()", context);
  check(!byId("btnCheckUpdate").disabled && byId("updateStatus").textContent.includes("сеть недоступна"),
    "ошибка сети отображается и кнопка остаётся доступной");
  console.log(`UPDATE_SETTINGS checks=${checks}`);
})().catch(error => { console.error(error); process.exitCode = 1; });
