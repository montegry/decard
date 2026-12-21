/* W5 audio: виртуальные Audio/HTMLAudioElement, без сети и реального звука.
   Запуск: node client/tests/audio_test.js */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

let checks = 0;
function check(condition, label) {
  assert.ok(condition, label); checks++; console.log("ok -", label);
}
function flush() { return new Promise(resolve => setImmediate(() => setImmediate(resolve))); }
function close(actual, expected) { return Math.abs(actual - expected) < 1e-8; }

function harness(music = []) {
  let clock = 0, nextTimer = 1;
  const timers = new Map(), media = [], started = [], fetched = [], storage = new Map();
  function setTimeoutFake(callback, delay) {
    const id = nextTimer++; timers.set(id, { at: clock + delay, callback }); return id;
  }
  function clearTimeoutFake(id) { timers.delete(id); }
  function advance(ms) {
    const target = clock + ms;
    while (true) {
      const due = [...timers.entries()].filter(([, timer]) => timer.at <= target)
        .sort((a, b) => a[1].at - b[1].at)[0];
      if (!due) break;
      const [id, timer] = due; timers.delete(id); clock = timer.at; timer.callback();
    }
    clock = target;
  }
  class FakeAudio {
    constructor() {
      this.listeners = {}; this.src = ""; this.volume = 1; this.currentTime = 0;
      this.duration = 120; this.playCalls = 0; this.pauseCalls = 0; this.loadCalls = 0;
      media.push(this);
    }
    addEventListener(name, callback) { (this.listeners[name] ||= []).push(callback); }
    emit(name) { (this.listeners[name] || []).forEach(callback => callback()); }
    play() { this.playCalls++; return Promise.resolve(); }
    pause() { this.pauseCalls++; }
    removeAttribute(name) { if (name === "src") this.src = ""; }
    load() { this.loadCalls++; }
  }
  class FakeAudioContext {
    constructor() { this.state = "running"; this.destination = {}; }
    createGain() { return { gain: { value: 1 }, connect() {} }; }
    resume() { this.state = "running"; return Promise.resolve(); }
    decodeAudioData(data, resolve) { resolve({ url: data.url }); }
    createBufferSource() {
      const source = {
        buffer: null, stopped: false, onended: null,
        connect() {}, disconnect() {},
        start() { started.push(this); },
        stop() { this.stopped = true; },
      };
      return source;
    }
  }
  class FakeCustomEvent {
    constructor(type, options) { this.type = type; this.detail = options.detail; }
  }
  const document = {
    events: [], addEventListener() {},
    dispatchEvent(event) { this.events.push(event); },
  };
  const window = {
    AUDIO_MANIFEST: {
      music,
      sfx: Object.fromEntries(["play", "summon", "attack", "damage", "hero_damage",
        "buff", "spell", "death", "draw", "turn", "ui", "error", "match_start",
        "victory", "defeat"].map(name => [name, `sfx/${name}.ogg`])),
      radio: [
        { id: "radio-a", title: "Radio A", stream: "https://radio.test/a" },
        { id: "radio-b", title: "Radio B", stream: "https://radio.test/b" },
      ],
    },
    Audio: FakeAudio, AudioContext: FakeAudioContext, CustomEvent: FakeCustomEvent,
    document, performance: { now: () => clock },
    setTimeout: setTimeoutFake, clearTimeout: clearTimeoutFake,
    localStorage: {
      getItem: key => storage.has(key) ? storage.get(key) : null,
      setItem(key, value) { storage.set(key, String(value)); },
    },
    fetch(url) {
      fetched.push(url);
      return Promise.resolve({ ok: true, arrayBuffer: () => Promise.resolve({ url }) });
    },
  };
  const context = vm.createContext({ window, console, Promise, Date, module: undefined });
  const file = path.join(__dirname, "..", "audio.js");
  vm.runInContext(fs.readFileSync(file, "utf8"), context, { filename: file });
  window.initAudio();
  return { window, media, started, fetched, storage, advance };
}

(async () => {
  const empty = harness();
  check(empty.window.audioGetState().status === "empty" &&
    empty.window.audioGetState().title === "Плейлист пуст",
    "пустой локальный плейлист показывает честное состояние");
  check(await empty.window.audioControl("play") === false && empty.media[0].playCalls === 0,
    "Play при пустом плейлисте не создаёт пустой запрос");
  check(empty.fetched.length === 0, "инициализация не загружает звуки или музыку");

  const local = harness([{ title: "A", file: "music/a.ogg" }, { title: "B", file: "music/b.ogg" }]);
  const w = local.window, audio = local.media[0];
  check(await w.audioControl("play") && w.audioGetState().playing &&
    audio.src === "music/a.ogg" && close(audio.volume, 0.2),
    "локальный трек запускается с громкостью 20%");
  w.audioControl("pause");
  check(!w.audioGetState().playing && audio.src === "music/a.ogg",
    "пауза локального трека сохраняет источник");
  await w.audioControl("next");
  check(w.audioGetState().trackIndex === 1 && !w.audioGetState().playing,
    "смена трека на паузе не запускает воспроизведение сама");
  await w.audioControl("play");
  check(w.audioGetState().trackIndex === 1 && audio.src === "music/b.ogg",
    "следующий трек переключает источник");
  audio.currentTime = 4; audio.emit("timeupdate");
  w.audioControl("previous");
  check(w.audioGetState().trackIndex === 1 && audio.currentTime === 0,
    "Previous после трёх секунд перезапускает текущий трек");
  await w.audioControl("previous");
  check(w.audioGetState().trackIndex === 0 && audio.src === "music/a.ogg",
    "Previous в начале возвращает предыдущий трек");
  await w.audioControl("previous");
  check(w.audioGetState().trackIndex === 1, "границы плейлиста замыкаются без ошибки");
  audio.emit("ended"); await flush();
  check(w.audioGetState().trackIndex === 0 && w.audioGetState().playing,
    "завершение трека автоматически запускает следующий");
  w.configureAudio({ musicVolume: 0.65, sfxVolume: 2, uiVolume: -1 });
  check(close(w.audioPreferences().musicVolume, 0.65) && w.audioPreferences().sfxVolume === 1 &&
    w.audioPreferences().uiVolume === 0 && JSON.parse(local.storage.get("agentcards_audio")).musicVolume === 0.65,
    "громкости ограничиваются и сохраняются");

  const radio = harness(), rw = radio.window, ra = radio.media[0];
  rw.configureAudio({ source: "radio" });
  check(await rw.audioControl("play") === false && ra.playCalls === 0 && ra.src === "" &&
    radio.fetched.length === 0 && rw.audioGetState().status === "radio_blocked",
    "без разрешения радио нет сетевого подключения");
  rw.configureAudio({ radioAllowed: true });
  check(await rw.audioControl("play") && ra.src === "https://radio.test/a",
    "разрешённое радио использует только выбранный HTTPS-поток");
  rw.audioControl("pause");
  check(ra.src === "", "пауза радио освобождает live-буфер");
  await rw.audioControl("play");
  check(ra.playCalls === 2 && ra.src === "https://radio.test/a",
    "повторный Play переподключается к эфиру");
  await rw.audioControl("next");
  check(rw.audioPreferences().radioId === "radio-b" && ra.src === "https://radio.test/b",
    "следующая станция не переключается на локальный трек");
  ra.emit("error");
  check(rw.audioGetState().status === "error" && rw.audioGetState().error === "Радио недоступно" &&
    rw.audioPreferences().source === "radio",
    "ошибка радио видна и не вызывает неожиданный fallback");

  const events = harness(), ew = events.window;
  ew.runAudio([
    { type: "play", seat: 0, iid: 1 }, { type: "summon", seat: 0, iid: 1 },
    { type: "attack", seat: 0, iid: 1 }, { type: "damage", seat: 1, iid: "hero" },
    { type: "buff", seat: 0, iid: 1 }, { type: "effect", seat: 0, card_id: 61 },
    { type: "death", seat: 1, iid: 2 }, { type: "draw", seat: 0 },
    { type: "turn", active: 0 },
  ], { seat: 0 });
  await flush();
  check(events.started.length === 8 && !events.fetched.includes("sfx/summon.ogg"),
    "play+summon не дублируются, остальные игровые события озвучиваются");
  check(ew.audioGetState().activeVoices === 6 && events.started[0].stopped &&
    events.started[1].stopped,
    "одновременно звучат не более шести SFX, старые останавливаются");
  const beforeRepeat = events.started.length;
  ew.audioUi(); ew.audioUi(); await flush();
  check(events.started.length === beforeRepeat + 1,
    "повтор в пределах cooldown не создаёт второй голос, включая время 0");
  events.advance(50); ew.audioUi(); await flush();
  check(events.started.length === beforeRepeat + 2, "после cooldown повтор разрешён");
  const beforeCancel = events.started.length;
  ew.audioUi(); ew.cancelAudioSfx(); await flush();
  check(events.started.length === beforeCancel && ew.audioGetState().activeVoices === 0,
    "отмена останавливает текущие и уже загружаемые SFX");

  const duck = harness([{ title: "A", file: "music/a.ogg" }]), dw = duck.window, da = duck.media[0];
  await dw.audioControl("play");
  dw.audioMatchFound(); duck.advance(120);
  check(close(da.volume, 0.04) && close(dw.audioGetState().duckFactor, 0.2),
    "стингер плавно приглушает фон до 20% текущей громкости");
  duck.advance(880); dw.audioGameOver("victory"); duck.advance(1000);
  check(close(dw.audioGetState().duckFactor, 0.2),
    "новый стингер отменяет преждевременное восстановление фона");
  duck.advance(2200);
  check(close(dw.audioGetState().duckFactor, 1) && close(da.volume, 0.2),
    "после финального стингера исходная громкость восстанавливается");
  const src = da.src, plays = da.playCalls;
  dw.audioGameOver("defeat"); dw.cancelAudioSfx();
  check(dw.audioGetState().playing && da.src === src && da.playCalls === plays &&
    close(da.volume, 0.2),
    "очистка SFX не останавливает и не перезапускает фон");
  dw.configureAudio({ enabled: false });
  check(!dw.audioGetState().playing && da.volume === 0, "выключение звука останавливает и глушит фон");
  await dw.audioControl("play");
  check(dw.audioGetState().status === "disabled" && dw.audioGetState().playing === false,
    "отключённый звук не запускается через Play");

  const manifestContext = vm.createContext({ window: {} });
  const manifestPath = path.join(__dirname, "..", "assets", "audio", "manifest.js");
  vm.runInContext(fs.readFileSync(manifestPath, "utf8"), manifestContext);
  const manifest = manifestContext.window.AUDIO_MANIFEST;
  check(manifest.music.length === 0 && manifest.radio.length === 2 &&
    manifest.radio.every(item => item.stream.startsWith("https://")),
    "production-манифест не содержит музыкальных заглушек, радио необязательно");
  const names = Object.entries(manifest.sfx);
  const circuit = {
    play: "place", summon: "place", attack: "swing", damage: "hit",
    hero_damage: "heavy", buff: "spell", spell: "spell", death: "break",
    draw: "draw", turn: "turn", ui: "click", error: "click",
    match_start: "turn", victory: "victory", defeat: "defeat",
  };
  check(names.length === 15 && names.every(([name, file]) =>
    file === `assets/audio/sfx/circuit/${circuit[name]}.wav`),
    "все 15 игровых событий используют только набор Circuit");
  check(names.every(([, file]) => {
    const data = fs.readFileSync(path.join(__dirname, "..", file));
    return data.length > 100 && data.subarray(0, 4).toString() === "RIFF" &&
      data.subarray(8, 12).toString() === "WAVE";
  }), "все production SFX существуют и имеют корректный WAV-заголовок");

  const index = fs.readFileSync(path.join(__dirname, "..", "index.html"), "utf8");
  const controls = fs.readFileSync(path.join(__dirname, "..", "client.js"), "utf8");
  check(index.includes('id="audioPlay"') && index.includes('id="audioPause"') &&
    !index.includes('id="audioPlayIcon"') && !index.includes('id="audioPauseIcon"'),
    "Play и Pause — отдельные постоянные кнопки с собственными значками");
  check(controls.includes('$("audioPlay").onclick = () => audioControl("play");') &&
    controls.includes('$("audioPause").onclick = () => audioControl("pause");'),
    "кнопки вызывают отдельные команды play и pause");
  check(controls.includes('$("audioPlay").disabled = value.playing || value.source === "none" || !hasMedia;') &&
    controls.includes('$("audioPause").disabled = !value.playing;'),
    "доступность Play и Pause соответствует состоянию воспроизведения");

  console.log(`AUDIO checks=${checks}`);
})().catch(error => { console.error(error); process.exitCode = 1; });
