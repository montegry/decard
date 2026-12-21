/* Decard — аудиослой поверх дискретных событий клиента.
   Не читает и не изменяет GameState, Intent, RNG или серверный протокол. */
(function audioModule(root) {
  "use strict";

  const STORAGE_KEY = "agentcards_audio";
  const MAX_VOICES = 6;
  const REPEAT_COOLDOWN_MS = 45;
  const DEFAULTS = {
    enabled: true, musicVolume: 0.2, sfxVolume: 0.7, uiVolume: 0.5,
    source: "local", radioAllowed: false, radioId: "ai-onair-main", trackIndex: 0,
  };
  const manifest = root.AUDIO_MANIFEST || { music: [], sfx: {}, radio: [] };
  const music = Array.isArray(manifest.music) ? manifest.music : [];
  const sfx = manifest.sfx || {};
  const radio = Array.isArray(manifest.radio) ? manifest.radio : [];
  const state = {
    initialized: false, playing: false, playRequested: false,
    status: "stopped", error: "", currentTime: 0, duration: 0,
    activeVoices: 0, duckFactor: 1,
  };
  let prefs = { ...DEFAULTS };
  let media = null, audioContext = null, sfxBus = null, uiBus = null;
  let mediaGeneration = 0, sfxGeneration = 0;
  const bufferCache = new Map(), voices = [], lastPlayed = new Map();
  const duckTimers = new Set();

  function clamp01(value, fallback) {
    return Number.isFinite(Number(value)) ? Math.max(0, Math.min(1, Number(value))) : fallback;
  }
  function now() {
    return root.performance && typeof root.performance.now === "function"
      ? root.performance.now() : Date.now();
  }
  function readPrefs() {
    try {
      const saved = JSON.parse(root.localStorage.getItem(STORAGE_KEY) || "null");
      return saved && typeof saved === "object" ? saved : {};
    } catch (error) { return {}; }
  }
  function savePrefs() {
    try { root.localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs)); } catch (error) {}
  }
  function normalize(next) {
    const result = { ...prefs };
    if (typeof next.enabled === "boolean") result.enabled = next.enabled;
    ["musicVolume", "sfxVolume", "uiVolume"].forEach(key => {
      if (next[key] !== undefined) result[key] = clamp01(next[key], prefs[key]);
    });
    if (["local", "radio", "none"].includes(next.source)) result.source = next.source;
    if (typeof next.radioAllowed === "boolean") result.radioAllowed = next.radioAllowed;
    if (radio.some(station => station.id === next.radioId)) result.radioId = next.radioId;
    if (Number.isInteger(next.trackIndex) && music.length)
      result.trackIndex = ((next.trackIndex % music.length) + music.length) % music.length;
    return result;
  }
  function currentRadio() {
    return radio.find(station => station.id === prefs.radioId) || radio[0] || null;
  }
  function currentTrack() { return music[prefs.trackIndex] || null; }
  function audioTitle() {
    if (prefs.source === "none") return "Фон выключен";
    if (prefs.source === "radio") {
      const station = currentRadio();
      return station ? station.title : "Нет радиостанций";
    }
    const track = currentTrack();
    return track ? (track.title || `Трек ${prefs.trackIndex + 1}`) : "Плейлист пуст";
  }
  function audioPreferences() { return { ...prefs }; }
  function audioGetState() {
    return {
      ...state, ...audioPreferences(), title: audioTitle(),
      trackCount: music.length, radioStations: radio.map(item => ({
        id: item.id, title: item.title, homepage: item.homepage,
      })),
      canPrevious: prefs.source === "radio" ? radio.length > 1 : music.length > 1,
      canNext: prefs.source === "radio" ? radio.length > 1 : music.length > 1,
    };
  }
  function emit() {
    if (!root.document || typeof root.document.dispatchEvent !== "function") return;
    try {
      const EventClass = root.CustomEvent;
      if (EventClass) root.document.dispatchEvent(new EventClass("agentcards:audio", {
        detail: audioGetState(),
      }));
    } catch (error) {}
  }
  function setStatus(status, error = "") {
    state.status = status; state.error = error; emit();
  }
  function applyMediaVolume() {
    if (!media) return;
    media.volume = prefs.enabled ? prefs.musicVolume * state.duckFactor : 0;
  }
  function applyBuses() {
    if (sfxBus) sfxBus.gain.value = prefs.enabled ? prefs.sfxVolume : 0;
    if (uiBus) uiBus.gain.value = prefs.enabled ? prefs.uiVolume : 0;
    applyMediaVolume();
  }
  function clearDuckTimers() {
    duckTimers.forEach(timer => root.clearTimeout(timer));
    duckTimers.clear();
  }
  function later(callback, delay) {
    const timer = root.setTimeout(() => { duckTimers.delete(timer); callback(); }, delay);
    duckTimers.add(timer);
    return timer;
  }
  function rampDuck(target, duration) {
    const start = state.duckFactor;
    const steps = Math.max(1, Math.round(duration / 40));
    for (let step = 1; step <= steps; step++) {
      later(() => {
        state.duckFactor = start + (target - start) * (step / steps);
        applyMediaVolume(); emit();
      }, duration * step / steps);
    }
  }
  function duckForStinger(holdMs) {
    clearDuckTimers();  // новый стингер отменяет преждевременное восстановление
    rampDuck(0.2, 120);
    later(() => rampDuck(1, 500), holdMs);
  }

  function ensureContext() {
    if (audioContext) return audioContext;
    const AudioContextClass = root.AudioContext || root.webkitAudioContext;
    if (!AudioContextClass) return null;
    try {
      audioContext = new AudioContextClass();
      sfxBus = audioContext.createGain(); uiBus = audioContext.createGain();
      sfxBus.connect(audioContext.destination); uiBus.connect(audioContext.destination);
      applyBuses();
      return audioContext;
    } catch (error) { audioContext = null; return null; }
  }
  function unlockAudio() {
    const context = ensureContext();
    if (!context) return Promise.resolve(false);
    if (context.state === "suspended" && typeof context.resume === "function") {
      return Promise.resolve(context.resume()).then(() => true).catch(() => false);
    }
    return Promise.resolve(true);
  }
  function loadBuffer(url) {
    if (bufferCache.has(url)) return bufferCache.get(url);
    const promise = Promise.resolve(root.fetch(url)).then(response => {
      if (!response.ok) throw new Error(`Audio HTTP ${response.status}`);
      return response.arrayBuffer();
    }).then(data => new Promise((resolve, reject) => {
      const context = ensureContext();
      if (!context) { reject(new Error("Web Audio недоступен")); return; }
        // Promise- и callback-варианты decodeAudioData поддерживаются обоими способами.
        const result = context.decodeAudioData(data, resolve, reject);
        if (result && typeof result.then === "function") result.then(resolve, reject);
    }));
    bufferCache.set(url, promise);
    promise.catch(() => bufferCache.delete(url));
    return promise;
  }
  function stopVoice(record) {
    if (!record || record.stopped) return;
    record.stopped = true;
    try { record.source.stop(); } catch (error) {}
    try { record.source.disconnect(); } catch (error) {}
    const index = voices.indexOf(record);
    if (index >= 0) voices.splice(index, 1);
    state.activeVoices = voices.length;
  }
  function playSfx(name, busName = "sfx") {
    const url = sfx[name];
    const volume = busName === "ui" ? prefs.uiVolume : prefs.sfxVolume;
    if (!url || !prefs.enabled || volume <= 0) return Promise.resolve(false);
    const timestamp = now();
    const previous = lastPlayed.has(name) ? lastPlayed.get(name) : -Infinity;
    if (timestamp - previous < REPEAT_COOLDOWN_MS) return Promise.resolve(false);
    lastPlayed.set(name, timestamp);
    const context = ensureContext();
    if (!context) return Promise.resolve(false);
    unlockAudio();
    const generation = sfxGeneration;
    return loadBuffer(url).then(buffer => {
      if (generation !== sfxGeneration || !prefs.enabled) return false;
      while (voices.length >= MAX_VOICES) stopVoice(voices[0]);
      const source = context.createBufferSource(), gain = context.createGain();
      source.buffer = buffer; gain.gain.value = 1;
      source.connect(gain); gain.connect(busName === "ui" ? uiBus : sfxBus);
      const record = { source, gain, name, stopped: false };
      voices.push(record); state.activeVoices = voices.length;
      source.onended = () => stopVoice(record);
      source.start(0); emit();
      return true;
    }).catch(() => false);
  }
  function cancelAudioSfx() {
    sfxGeneration++;
    voices.slice().forEach(stopVoice);
    lastPlayed.clear(); clearDuckTimers();
    state.duckFactor = 1; applyMediaVolume(); emit();
  }

  function detachMedia() {
    if (!media) return;
    mediaGeneration++;
    try { media.pause(); } catch (error) {}
    try { media.removeAttribute("src"); media.load(); } catch (error) {}
    state.playing = false; state.currentTime = 0; state.duration = 0;
  }
  function attachMedia(src) {
    detachMedia();
    const generation = mediaGeneration;
    media.src = src;
    applyMediaVolume();
    return generation;
  }
  function startPlayback() {
    if (!media || !prefs.enabled || prefs.source === "none") {
      setStatus(!prefs.enabled || prefs.source === "none" ? "disabled" : "stopped");
      return Promise.resolve(false);
    }
    state.playRequested = true;
    let src = "";
    if (prefs.source === "radio") {
      if (!prefs.radioAllowed) {
        state.playing = false; setStatus("radio_blocked", "Разрешите радио в настройках");
        return Promise.resolve(false);
      }
      const station = currentRadio();
      if (!station) { setStatus("error", "Нет радиостанций"); return Promise.resolve(false); }
      src = station.stream;
    } else {
      const track = currentTrack();
      if (!track) {
        state.playing = false; setStatus("empty", "Добавьте композиции в локальный плейлист");
        return Promise.resolve(false);
      }
      src = track.file;
    }
    unlockAudio();
    const generation = attachMedia(src);
    setStatus("loading");
    let playResult;
    try { playResult = media.play(); }
    catch (error) {
      state.playRequested = false; setStatus("error", "Браузер заблокировал воспроизведение");
      return Promise.resolve(false);
    }
    return Promise.resolve(playResult).then(() => {
      if (generation !== mediaGeneration) return false;
      state.playing = true; state.playRequested = true; setStatus("playing");
      return true;
    }).catch(() => {
      if (generation !== mediaGeneration) return false;
      state.playing = false; state.playRequested = false;
      setStatus("error", prefs.source === "radio"
        ? "Радио недоступно" : "Нажмите Play ещё раз или проверьте файл трека");
      return false;
    });
  }
  function pausePlayback() {
    state.playRequested = false;
    if (media) {
      try { media.pause(); } catch (error) {}
      if (prefs.source === "radio") detachMedia();  // live-поток не продолжаем из старого буфера
    }
    state.playing = false; setStatus("paused");
  }
  function changeTrack(direction, restart = false) {
    if (prefs.source === "radio") {
      if (radio.length < 2) return false;
      const index = Math.max(0, radio.findIndex(item => item.id === prefs.radioId));
      prefs.radioId = radio[(index + direction + radio.length) % radio.length].id;
    } else {
      if (!music.length) { setStatus("empty", "Плейлист пуст"); return false; }
      if (restart && media && media.currentTime > 3) {
        media.currentTime = 0; state.currentTime = 0; emit(); return true;
      }
      prefs.trackIndex = (prefs.trackIndex + direction + music.length) % music.length;
    }
    savePrefs();
    if (state.playRequested || state.playing) return startPlayback();
    detachMedia(); setStatus("paused");
    return true;
  }
  function audioControl(action) {
    if (action === "toggle") return state.playing ? (pausePlayback(), true) : startPlayback();
    if (action === "play") return startPlayback();
    if (action === "pause") { pausePlayback(); return true; }
    if (action === "next") return changeTrack(1);
    if (action === "previous") return changeTrack(-1, true);
    return false;
  }
  function configureAudio(next = {}) {
    const before = { ...prefs }, wasEnabled = prefs.enabled;
    prefs = normalize(next);
    if (!music.length) prefs.trackIndex = 0;
    const sourceChanged = before.source !== prefs.source || before.radioId !== prefs.radioId
      || before.trackIndex !== prefs.trackIndex;
    savePrefs(); applyBuses();
    if (wasEnabled && !prefs.enabled) {
      if (media) try { media.pause(); } catch (error) {}
      if (prefs.source === "radio") detachMedia();
      state.playing = false; setStatus("disabled");
    } else if (!wasEnabled && prefs.enabled) {
      if (state.playRequested) startPlayback(); else setStatus("paused");
    } else if (!prefs.radioAllowed && prefs.source === "radio") {
      detachMedia(); setStatus("radio_blocked", "Разрешите радио в настройках");
    } else if (sourceChanged) {
      if (state.playRequested && prefs.enabled) startPlayback();
      else { detachMedia(); setStatus("paused"); }
    }
    emit();
    return audioPreferences();
  }

  function runAudio(events, context = {}) {
    if (!Array.isArray(events) || !events.length) return;
    const played = new Set(events.filter(event => event.type === "play" && event.iid !== null)
      .map(event => `${event.seat}:${event.iid}`));
    events.forEach(event => {
      let name = null;
      if (event.type === "play") name = "play";
      else if (event.type === "summon" && !played.has(`${event.seat}:${event.iid}`)) name = "summon";
      else if (event.type === "attack") name = "attack";
      else if (event.type === "damage") name = event.iid === "hero" ? "hero_damage" : "damage";
      else if (event.type === "buff") name = "buff";
      else if (event.type === "effect") name = "spell";
      else if (event.type === "death") name = "death";
      else if (event.type === "draw") name = "draw";
      else if (event.type === "turn" && event.active === context.seat) name = "turn";
      if (name) playSfx(name);
    });
  }
  function audioMatchFound() { duckForStinger(1700); playSfx("match_start"); }
  function audioGameOver(result) {
    if (result === "draw") { duckForStinger(1000); playSfx("turn"); return; }
    duckForStinger(2600); playSfx(result === "victory" ? "victory" : "defeat");
  }
  function audioUi(kind = "click") { return playSfx(kind === "error" ? "error" : "ui", "ui"); }

  function initAudio() {
    if (state.initialized) return audioGetState();
    state.initialized = true;
    prefs = normalize(readPrefs());
    if (typeof root.Audio === "function") {
      media = new root.Audio(); media.preload = "none";
      media.addEventListener("timeupdate", () => {
        state.currentTime = Number(media.currentTime) || 0;
        state.duration = Number.isFinite(media.duration) ? media.duration : 0; emit();
      });
      media.addEventListener("ended", () => {
        state.playing = false;
        if (prefs.source === "local" && state.playRequested && music.length > 1) changeTrack(1);
        else { state.playRequested = false; setStatus("paused"); }
      });
      media.addEventListener("error", () => {
        state.playing = false; state.playRequested = false;
        setStatus("error", prefs.source === "radio" ? "Радио недоступно" : "Трек недоступен");
      });
      applyMediaVolume();
    }
    if (root.document && typeof root.document.addEventListener === "function") {
      root.document.addEventListener("pointerdown", unlockAudio, { passive: true });
      root.document.addEventListener("keydown", unlockAudio);
      root.document.addEventListener("click", event => {
        const target = event.target;
        if (target && typeof target.closest === "function" && target.closest("button")) audioUi();
      });
    }
    if (!music.length && prefs.source === "local") state.status = "empty";
    emit();
    return audioGetState();
  }

  const api = { initAudio, configureAudio, audioPreferences, audioGetState, audioControl,
    unlockAudio, runAudio, audioMatchFound, audioGameOver, audioUi, cancelAudioSfx };
  Object.keys(api).forEach(key => { root[key] = api[key]; });
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
