/* Decard: серверный профиль, сезон и результат матча. Без локального начисления. */
"use strict";

let serverCapabilities = [];
let progressionProfile = null;
let seasonData = null;
let achievementData = null;
let inventoryData = null;
let historyData = { rows: [], next_cursor: null, total: 0 };
let leaderboardData = { rows: [], next_cursor: null };
let progressionRequestSeq = 0;
const progressionPending = new Map();
const progressionLatestByType = new Map();
let activeProfileTab = "overview";
let resultTimers = [];
let currentResult = null;
let currentResultNotification = null;

function progressionCapable(name) { return serverCapabilities.includes(name); }
function pgNode(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = String(text);
  return el;
}
function progressionSend(type, fields = {}) {
  const requestId = `web-${++progressionRequestSeq}`;
  const previous = progressionLatestByType.get(type);
  if (previous) progressionPending.delete(previous);
  progressionPending.set(requestId, type);
  progressionLatestByType.set(type, requestId);
  send({ type, ...fields, request_id: requestId });
  return requestId;
}
function progressionResponseAccepted(msg) {
  if (!msg.request_id) return true; // старый сервер / старый ответ
  const expected = progressionPending.get(msg.request_id);
  if (!expected || progressionLatestByType.get(expected) !== msg.request_id) return false;
  progressionPending.delete(msg.request_id);
  progressionLatestByType.delete(expected);
  return true;
}
function requestSeason() {
  if (progressionCapable("progression_v1")) progressionSend("season_get");
}
function requestAchievements() {
  if (progressionCapable("progression_v1")) progressionSend("achievements_get");
}
function requestInventory() {
  if (progressionCapable("progression_v1")) progressionSend("inventory_get");
}
function requestHistory(cursor = 0, append = false) {
  if (!progressionCapable("progression_v1")) return;
  if (!append) historyData = { rows: [], next_cursor: null, total: 0 };
  progressionSend("history_get", { cursor, limit: 20, append });
}
function requestNotifications() {
  if (progressionCapable("progression_v1")) progressionSend("notifications_get", { limit: 20 });
}
function requestLeaderboard(cursor = 0, append = false) {
  if (!progressionCapable("progression_v1")) return;
  if (!append) leaderboardData = { rows: [], next_cursor: null };
  progressionSend("leaderboard_get", {
    season_id: seasonData && seasonData.season ? seasonData.season.id : undefined,
    league: $("leaderboardLeague").value || undefined,
    query: $("leaderboardQuery").value.trim() || undefined,
    cursor, limit: 50, append,
  });
}

function leagueName(id) {
  const names = { bronze: "Бронза", silver: "Серебро", gold: "Золото",
    platinum: "Платина", diamond: "Алмаз", architect: "Архитектор" };
  return names[id] || "Калибровка";
}
function resultName(result) {
  return { win: "Победа", loss: "Поражение", draw: "Ничья", cancelled: "Матч аннулирован" }[result] || "Результат уточняется";
}
function modeName(mode) {
  return { rated_pvp: "Рейтинговый PvP", casual_pvp: "Обычный PvP", server_bot: "Серверный бот",
    training: "Тренировка", private: "Приватный бой", local: "Локальный бой", legacy: "Архив" }[mode] || mode || "Матч";
}
function localDateTime(timestamp) {
  const date = new Date(Number(timestamp) * 1000);
  return Number.isFinite(date.getTime()) ? date.toLocaleString("ru-RU") : "—";
}
function isoLocal(value) {
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? date.toLocaleString("ru-RU") : "—";
}

function renderProgressionLobby() {
  const profile = progressionProfile;
  if (!profile) return;
  const level = profile.level || {}, ranked = profile.ranked || {};
  $("lobbyProfileLevel").textContent = `Уровень ${level.level ?? "—"}`;
  $("lobbyProfileXp").textContent = level.xp_for_next
    ? `${level.xp_in_level || 0} / ${level.xp_for_next} XP` : `${level.xp_total || 0} XP · максимум`;
  const ratio = level.xp_for_next ? Math.min(100, 100 * (level.xp_in_level || 0) / level.xp_for_next) : 100;
  $("lobbyXpFill").style.width = `${ratio}%`;
  if (ranked.season_id) {
    $("lobbyProfileLeague").textContent = ranked.qualified ? leagueName(ranked.league) : `Калибровка ${ranked.calibration_games || 0}/${ranked.calibration_required || 5}`;
    if (ranked.display_elo !== null && ranked.display_elo !== undefined)
      $("lobbyProfileRating").textContent = String(ranked.display_elo);
  }
  const mode = seasonData && seasonData.bot_rewards;
  if (mode) $("queueModeInfo").textContent = `Рейтинговый PvP · Elo изменяется · награждаемых боёв с ботом сегодня: ${mode.remaining}/${mode.limit}`;
}

function renderProgressionProfile(msg) {
  progressionProfile = msg;
  const level = msg.level || {}, ranked = msg.ranked || {};
  $("profileLevel").textContent = String(level.level ?? "—");
  $("profileXp").textContent = level.xp_for_next
    ? `${level.xp_in_level || 0} / ${level.xp_for_next} XP` : `${level.xp_total || 0} XP`;
  $("profileXpFill").style.width = `${level.xp_for_next ? Math.min(100, 100 * (level.xp_in_level || 0) / level.xp_for_next) : 100}%`;
  $("profileLeague").textContent = ranked.qualified
    ? `${leagueName(ranked.league)} · пик ${leagueName(ranked.peak_league)}`
    : ranked.season_id ? `Калибровка ${ranked.calibration_games || 0}/${ranked.calibration_required || 5}` : "Сезон не активен";
  if (ranked.display_elo !== null && ranked.display_elo !== undefined) {
    $("profileRating").textContent = String(ranked.display_elo);
    $("profileRatingLabel").textContent = "Сезонное Elo";
  }
  renderProgressionLobby();
}

function showProfileTab(name) {
  activeProfileTab = name;
  document.querySelectorAll("[data-profile-tab]").forEach(button => {
    const active = button.dataset.profileTab === name;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
  for (const panel of ["Overview", "Achievements", "Inventory", "History"])
    $(`profilePanel${panel}`).hidden = panel.toLowerCase() !== name;
  if (name === "achievements") requestAchievements();
  if (name === "inventory") requestInventory();
  if (name === "history" && !historyData.rows.length) requestHistory();
  const tab = $(`profileTab${name[0].toUpperCase()}${name.slice(1)}`);
  if (tab) tab.focus();
}

function renderAchievementPins() {
  const box = $("profilePins");
  box.innerHTML = "";
  const pins = progressionProfile && progressionProfile.achievement_pins || [];
  const items = achievementData && achievementData.items || [];
  if (!pins.length) {
    box.textContent = "Закрепите до трёх целей во вкладке «Достижения».";
    return;
  }
  pins.forEach(id => {
    const item = items.find(value => value.id === id) || { id, name: id, progress: 0, target: "—" };
    const row = pgNode("div", "profile-pin");
    row.append(pgNode("strong", "", item.name), pgNode("span", "", `${Math.min(item.progress, item.target)} / ${item.target}`));
    box.appendChild(row);
  });
}

function renderAchievements() {
  if (!achievementData) return;
  const group = $("achievementGroup").value, state = $("achievementState").value;
  const grid = $("achievementGrid");
  grid.innerHTML = "";
  const pins = new Set(Object.values(achievementData.pins || {}));
  const items = achievementData.items.filter(item =>
    (group === "all" || item.group === group) &&
    (state === "all" || (state === "open") === Boolean(item.opened_at)));
  items.forEach(item => {
    const card = pgNode("article", `achievement-card${item.opened_at ? " opened" : ""}`);
    const head = pgNode("div", "achievement-head");
    head.append(pgNode("span", "achievement-badge", item.opened_at ? "✓" : "◇"), pgNode("strong", "", `${item.id} · ${item.name}`));
    card.appendChild(head);
    card.appendChild(pgNode("p", "achievement-condition", item.description));
    if (item.condition === "best_match_type_mask") {
      const types = pgNode("div", "type-checks");
      [["model", 1, "Модели"], ["mcp", 2, "MCP"], ["subagent", 4, "Субагенты"], ["skill", 8, "Навыки"]].forEach(([id, bit, label]) =>
        types.appendChild(pgNode("span", (item.progress & bit) ? "done" : "", `${(item.progress & bit) ? "✓" : "○"} ${label}`)));
      card.appendChild(types);
      card.appendChild(pgNode("small", "", "Отметки — из одного лучшего боя, не из разных матчей."));
    }
    const progress = Math.min(Number(item.progress || 0), Number(item.target));
    card.appendChild(pgNode("span", "achievement-progress", `${progress} / ${item.target}`));
    const track = pgNode("div", "mini-track");
    const fill = pgNode("span"); fill.style.width = `${Math.min(100, 100 * progress / item.target)}%`;
    track.appendChild(fill); card.appendChild(track);
    card.appendChild(pgNode("time", "", item.opened_at ? `Открыто: ${localDateTime(item.opened_at)}` : "Ещё не открыто"));
    const pin = pgNode("button", "btn-secondary", pins.has(item.id) ? "Открепить" : "Закрепить");
    pin.type = "button";
    pin.onclick = () => {
      if (pins.has(item.id)) {
        const entry = Object.entries(achievementData.pins || {}).find(([, id]) => id === item.id);
        if (entry) progressionSend("achievement_unpin", { slot: Number(entry[0]) });
      } else {
        const used = new Set(Object.keys(achievementData.pins || {}).map(Number));
        const slot = [0, 1, 2].find(value => !used.has(value));
        if (slot === undefined) { pin.textContent = "Можно закрепить только три"; return; }
        progressionSend("achievement_pin", { achievement_id: item.id, slot });
      }
    };
    card.appendChild(pin); grid.appendChild(card);
  });
  if (!items.length) grid.textContent = "По выбранным фильтрам достижений нет.";
  renderAchievementPins();
}

function renderInventory() {
  if (!inventoryData) return;
  const grid = $("inventoryGrid"); grid.innerHTML = "";
  const slotNames = { title: "Титул", avatar_frame: "Рамка аватара", card_back: "Рубашка", badge: "Значок" };
  if (inventoryData.items.length && inventoryData.items.every(item => item.source === "default"))
    grid.appendChild(pgNode("p", "inventory-empty", "Полученных наград пока нет. Можно использовать стандартное оформление."));
  inventoryData.items.forEach(item => {
    const card = pgNode("article", `inventory-card slot-${item.slot}${item.equipped ? " equipped" : ""}`);
    const preview = pgNode("div", `cosmetic-preview preview-${item.preview}`, item.slot === "card_back" ? "◈" : item.slot === "avatar_frame" ? "◎" : item.slot === "badge" ? "◇" : "Aa");
    preview.setAttribute("aria-hidden", "true"); card.appendChild(preview);
    card.appendChild(pgNode("span", "inventory-slot", slotNames[item.slot] || item.slot));
    card.appendChild(pgNode("strong", "", item.name));
    card.appendChild(pgNode("small", "", `Источник: ${item.source} · ${localDateTime(item.acquired_at)}`));
    const button = pgNode("button", "btn-secondary", item.equipped ? (item.item_id.endsWith("_default") ? "Выбрано" : "Снять") : "Надеть");
    button.type = "button"; button.disabled = item.equipped && item.item_id.endsWith("_default");
    button.onclick = () => progressionSend("equip_item", { slot: item.slot,
      item_id: item.equipped ? null : item.item_id });
    card.appendChild(button); grid.appendChild(card);
  });
  if (!inventoryData.items.length) grid.textContent = "Инвентарь пуст.";
}

function progressionLines(p) {
  const lines = [];
  if (p.previous_display !== null && p.previous_display !== undefined)
    lines.push(`${p.previous_display} → ${p.new_display} · ${p.elo_delta >= 0 ? "+" : ""}${p.elo_delta} Elo`);
  if (p.ranked && p.ranked.league && p.ranked.league !== p.ranked.previous_league)
    lines.push(`Новая лига · ${leagueName(p.ranked.league)}`);
  lines.push(`+${p.xp_delta || 0} XP`);
  lines.push(`+${p.season_points_delta || 0} очков сезона`);
  if (p.result === "loss" && seasonData && Array.isArray(seasonData.track)
      && p.season_points_after !== null && p.season_points_after !== undefined) {
    const next = seasonData.track.find(item => item.points > p.season_points_after);
    if (next) lines.push(`Ближайшая цель · «${next.name}» через ${next.points - p.season_points_after} очков`);
    else lines.push("Сезонная шкала полностью пройдена");
  }
  if (p.level_after > p.level_before) lines.push(`Новый уровень · ${p.level_after}`);
  const rewardSlots = { title: "титул", avatar_frame: "рамка аватара", card_back: "рубашка", badge: "значок" };
  (p.unlocked || []).forEach(item => lines.push(`Награда · ${item.name}${item.slot ? ` (${rewardSlots[item.slot] || item.slot})` : ""}`));
  if (!p.credited) lines.push(`Без начислений · ${p.reward_reason || "режим не награждается"}`);
  return lines;
}

function renderHistory() {
  const list = $("historyList"); list.innerHTML = "";
  historyData.rows.forEach(row => {
    const p = row.progression || {};
    const article = pgNode("article", `history-row history-${p.result || "draw"}`);
    const main = pgNode("div", "history-main");
    main.append(pgNode("strong", "", `${resultName(p.result)} · ${row.opponent ? row.opponent.public_name : "Соперник"}`),
      pgNode("span", "", `${modeName(row.mode)} · ${localDateTime(row.finished_at)}`),
      pgNode("small", "", `Причина: ${row.reason || p.reason || "—"} · ${p.calculation_id || row.calculation_id}`));
    article.appendChild(main);
    const values = pgNode("div", "history-values");
    values.append(pgNode("span", "", p.elo_delta === null || p.elo_delta === undefined ? "Elo —" : `${p.elo_delta >= 0 ? "+" : ""}${p.elo_delta} Elo`),
      pgNode("span", "", `+${p.xp_delta || 0} XP`), pgNode("span", "", `+${p.season_points_delta || 0} очков`));
    article.appendChild(values);
    const details = pgNode("details");
    details.appendChild(pgNode("summary", "", "Начисления и награды"));
    const content = pgNode("div", "history-detail");
    progressionLines(p).forEach(line => content.appendChild(pgNode("div", "", line)));
    const base = p.reward_breakdown && p.reward_breakdown.base;
    if (base) content.appendChild(pgNode("small", "", `База: ${base.xp} XP, ${base.season_points} очков; бонусы перечислены отдельно.`));
    details.appendChild(content); article.appendChild(details); list.appendChild(article);
  });
  if (!historyData.rows.length) list.textContent = "Завершённых матчей пока нет.";
  $("btnHistoryMore").hidden = historyData.next_cursor === null || historyData.next_cursor === undefined;
  renderRatingChart();
  renderProfile(msgFromProfile());
}
function msgFromProfile() { return progressionProfile || { player_id: session ? session.playerId : "—", stats: {}, record: {}, matches: [] }; }

function renderRatingChart() {
  const chart = $("ratingChart"), alternative = $("ratingChartText");
  chart.innerHTML = ""; alternative.innerHTML = "";
  const rows = historyData.rows.filter(row => row.mode === "rated_pvp" && row.progression && row.progression.new_display !== null && row.progression.new_display !== undefined).slice(0, 20).reverse();
  chart.setAttribute("aria-label", rows.length ? `График последних ${rows.length} рейтинговых игр` : "Рейтинговых игр пока нет");
  if (!rows.length) { chart.textContent = "Рейтинговых игр пока нет."; return; }
  const values = rows.map(row => Number(row.progression.new_display));
  const min = Math.min(...values), max = Math.max(...values), spread = Math.max(1, max - min);
  rows.forEach((row, index) => {
    const p = row.progression;
    const x = rows.length === 1 ? 50 : 4 + 92 * index / (rows.length - 1);
    const y = rows.length === 1 ? 50 : 10 + 70 * (max - p.new_display) / spread;
    const point = pgNode("button", `rating-point rating-${p.result}`, "");
    point.type = "button"; point.style.left = `${x}%`; point.style.bottom = `${100 - y}%`;
    point.title = `${row.opponent.public_name}: ${resultName(p.result)}, ${p.previous_display} → ${p.new_display}`;
    point.setAttribute("aria-label", point.title);
    point.onclick = () => { chart.setAttribute("aria-label", point.title); $("ratingChartDetail").textContent = point.title; };
    chart.appendChild(point);
    alternative.appendChild(pgNode("li", "", point.title));
  });
  let detail = $("ratingChartDetail");
  if (!detail) { detail = pgNode("output", "rating-chart-detail"); detail.id = "ratingChartDetail"; chart.appendChild(detail); }
  detail.textContent = rows.length === 1 ? "Одна игра — одна точка. Выберите её для подробностей." : "Выберите точку, чтобы увидеть соперника, исход и изменение Elo.";
}

function renderSeason() {
  if (!seasonData || !seasonData.season) return;
  const data = seasonData, season = data.season, own = data.own || {};
  $("seasonName").textContent = season.name;
  $("seasonDates").textContent = `${isoLocal(season.start_at)} — ${isoLocal(season.end_at)} · ${season.status}`;
  const end = new Date(season.end_at).getTime(), now = Number(data.server_time) * 1000;
  const days = Math.max(0, Math.ceil((end - now) / 86400000));
  $("seasonTimer").textContent = season.status === "closed" ? "Сезон завершён" : `До закрытия: ${days} дн.`;
  $("lobbySeasonKicker").textContent = `СЕЗОН · ${season.name}`;
  $("seasonPoints").textContent = String(own.season_points || 0);
  $("seasonNextReward").textContent = data.next_reward ? `До «${data.next_reward.name}»: ${Math.max(0, data.next_reward.points - (own.season_points || 0))} очков` : "Вся шкала получена";
  const track = $("seasonTrack"); track.innerHTML = "";
  data.track.forEach(item => {
    const node = pgNode("div", `season-reward${item.claimed ? " claimed" : ""}`);
    node.append(pgNode("span", "season-reward-icon", item.claimed ? "✓" : "◇"), pgNode("strong", "", item.name), pgNode("small", "", `${item.points} очков`));
    track.appendChild(node);
  });
  const quests = $("seasonQuests"); quests.innerHTML = "";
  const periodNames = { day: "День", week: "Неделя" };
  data.quests.forEach(quest => {
    const row = pgNode("article", `quest${quest.claimed ? " claimed" : ""}`);
    row.append(pgNode("span", "quest-period", periodNames[quest.period]), pgNode("strong", "", questDescription(quest)),
      pgNode("span", "", `${Math.min(quest.progress, quest.target)} / ${quest.target} · +${quest.season_points} очков`));
    if (quest.type_progress) {
      const types = pgNode("div", "type-checks");
      Object.entries(quest.type_progress).forEach(([kind, value]) => types.appendChild(pgNode("span", value >= quest.target ? "done" : "", `${kind}: ${Math.min(value, quest.target)}/${quest.target}`)));
      row.appendChild(types);
    }
    if (quest.claimed) row.appendChild(pgNode("span", "quest-claimed", "✓ Бонус получен"));
    quests.appendChild(row);
  });
  $("seasonBotRewards").textContent = `Награждаемые бои с ботом сегодня: ${data.bot_rewards.remaining}/${data.bot_rewards.limit}. Бот доступен и после лимита, но без прогресса.`;
  const leagues = $("seasonLeagues"); leagues.innerHTML = "";
  data.leagues.forEach(league => {
    const row = pgNode("div", "league-row");
    row.append(pgNode("strong", "", league.name), pgNode("span", "", `от ${league.min_rating} Elo`),
      pgNode("small", "", own.peak_league === league.id ? "Лучший результат сезона" : own.league === league.id ? "Текущая лига" : ""));
    leagues.appendChild(row);
  });
  $("seasonMedalRule").textContent = `После закрытия квалифицированные игроки получают рамку высшей лиги. При ${season.medal_min_players}+ участниках первые три места получают разные медали. До закрытия такая рамка — только ожидаемая награда.`;
  renderProgressionLobby();
}
function questDescription(quest) {
  return { daily_practice_two: "Завершить 2 боя практики", daily_play_eight: "Разыграть 8 обычных карт",
    weekly_arena_eight: "Завершить 8 боёв арены", weekly_four_types: "По 5 карт каждого из четырёх типов",
    weekly_arena_three_wins: "Победить в 3 боях арены" }[quest.id] || quest.id;
}

function publicLeaderboardRow(row) {
  const tr = pgNode("tr", row.own ? "own" : "");
  [row.place, row.public_name, leagueName(row.league), row.display_elo, row.games,
    row.winrate === null ? "—" : `${Math.round(row.winrate * 100)}%`].forEach(value => tr.appendChild(pgNode("td", "", value)));
  return tr;
}
function renderLeaderboard() {
  const body = $("leaderboardRows"); body.innerHTML = "";
  leaderboardData.rows.forEach(row => body.appendChild(publicLeaderboardRow(row)));
  const own = leaderboardData.own;
  const ownBox = $("leaderboardOwn"); ownBox.innerHTML = "";
  if (own && !leaderboardData.rows.some(row => row.public_id === own.public_id)) {
    ownBox.appendChild(pgNode("strong", "", `Ваше место: ${own.place}`));
    const table = pgNode("table", "leaderboard-table"); table.appendChild(publicLeaderboardRow(own)); ownBox.appendChild(table);
    if (leaderboardData.neighbors && leaderboardData.neighbors.length)
      ownBox.appendChild(pgNode("small", "", `Соседи: ${leaderboardData.neighbors.map(row => `${row.place}. ${row.public_name}`).join(" · ")}`));
  }
  $("leaderboardStatus").textContent = leaderboardData.rows.length ? `Показано ${leaderboardData.rows.length} из ${leaderboardData.total}` : "Квалифицированных игроков по этому запросу пока нет.";
  $("btnLeaderboardMore").hidden = leaderboardData.next_cursor === null || leaderboardData.next_cursor === undefined;
}

function openSeason() {
  if (!session) { showAuth(); return; }
  hideDetail(); $("lobby").hidden = true; $("profile").hidden = true; $("season").hidden = false;
  requestSeason(); requestLeaderboard(); $("btnSeasonClose").focus();
}
function closeSeason() { $("season").hidden = true; $("lobby").hidden = false; $("btnLobbySeason").focus(); }

function clearResultTimers() { resultTimers.forEach(clearTimeout); resultTimers = []; }
function renderResultDetails() {
  const box = $("resultDetails"); box.innerHTML = "";
  if (!currentResult) return;
  const p = currentResult;
  box.appendChild(pgNode("strong", "", `Расчёт: ${p.calculation_id || "ещё не подтверждён"}`));
  const base = p.reward_breakdown && p.reward_breakdown.base;
  if (base) box.appendChild(pgNode("p", "", `Базовая выплата: ${base.xp} XP и ${base.season_points} очков.`));
  (p.quests || []).forEach(quest => box.appendChild(pgNode("p", "", `Задание ${quest.quest_id}: +${quest.season_points} очков.`)));
  (p.achievements || []).forEach(item => box.appendChild(pgNode("p", "", `Достижение: ${item.name}.`)));
  box.appendChild(pgNode("p", "", `Причина исхода: ${p.reason || "—"}. Все значения подтверждены сервером; повторное открытие не выдаёт награды.`));
}
function completeResultSequence() {
  clearResultTimers();
  document.querySelectorAll("#resultProgression .result-line").forEach(line => { line.hidden = false; line.classList.add("visible"); });
  $("btnResultSkip").hidden = true;
}
function showProgressionResult(p, notificationId = null) {
  if (!p) return;
  clearResultTimers(); currentResult = p; currentResultNotification = notificationId;
  const box = $("resultProgression"); box.innerHTML = ""; $("resultDetails").hidden = true;
  $("resultDetails").textContent = ""; $("btnResultDetails").textContent = "Подробнее";
  const lines = progressionLines(p);
  lines.forEach((text, index) => {
    const line = pgNode("div", "result-line", text); line.dataset.step = String(index); line.hidden = true;
    box.appendChild(line);
  });
  if (notificationId) {
    $("overlayMsg").textContent = resultName(p.result);
    const overlay = $("overlay"); overlay.classList.remove("victory", "defeat", "draw");
    overlay.classList.add(p.result === "win" ? "victory" : p.result === "loss" ? "defeat" : "draw");
    $("overlayBanner").hidden = true; overlay.hidden = false;
  }
  const frame = (p.unlocked || []).find(item => item.slot === "avatar_frame");
  $("btnResultEquip").hidden = !frame;
  $("btnResultEquip").textContent = frame ? `Надеть рамку «${frame.name}»` : "Надеть рамку";
  $("btnResultEquip").onclick = frame ? () => progressionSend("equip_item", { slot: "avatar_frame", item_id: frame.item_id }) : null;
  const reduced = typeof feedbackPreferences === "function" && feedbackPreferences().reduceMotion;
  if (reduced || !lines.length) completeResultSequence();
  else {
    $("btnResultSkip").hidden = false;
    lines.forEach((_, index) => resultTimers.push(setTimeout(() => {
      const line = box.children[index]; if (line) { line.hidden = false; line.classList.add("visible"); }
      if (index === lines.length - 1) $("btnResultSkip").hidden = true;
    }, Math.min(1200, index * 260))));
  }
  renderResultDetails();
  if (notificationId) $("btnLobby").focus();
}
function acknowledgeCurrentResult() {
  if (!currentResultNotification) return;
  progressionSend("notifications_ack", { notification_ids: [currentResultNotification] });
  currentResultNotification = null;
}

function handleProgressionMessage(msg) {
  if (!progressionResponseAccepted(msg)) return true;
  switch (msg.type) {
    case "season":
      seasonData = msg; renderSeason(); break;
    case "leaderboard": {
      const append = Boolean(msg.rows && leaderboardData.rows.length && msg.request_id && leaderboardData.append);
      leaderboardData = { ...msg, rows: append ? leaderboardData.rows.concat(msg.rows) : msg.rows };
      leaderboardData.append = false; renderLeaderboard(); break;
    }
    case "achievements":
      achievementData = msg; renderAchievements(); break;
    case "achievement_pin_updated":
      requestAchievements(); requestProfile(); break;
    case "inventory":
      inventoryData = msg; renderInventory();
      if (currentResult) { $("btnResultEquip").hidden = true; requestProfile(); }
      break;
    case "history": {
      const append = Boolean(historyData.append);
      historyData = { ...msg, rows: append ? historyData.rows.concat(msg.rows) : msg.rows };
      historyData.append = false; renderHistory(); break;
    }
    case "notifications": {
      const missed = msg.rows.find(item => item.match_id && item.payload && item.payload.personal);
      if (missed && !match && $("overlay").hidden) showProgressionResult(missed.payload.personal, missed.notification_id);
      break;
    }
    default: return false;
  }
  return true;
}
function handleProgressionError(msg) {
  if (!msg.request_id) return false;
  const expected = progressionPending.get(msg.request_id);
  if (!expected) return msg.request_id.startsWith("web-"); // поздний ответ уже заменён
  if (!progressionResponseAccepted(msg)) return true;
  if (expected === "profile_get") {
    profileRequestPending = false;
    profileUnsupported = true;
    renderLobbyProfile();
  }
  if (!$("season").hidden) $("leaderboardStatus").textContent = `Ошибка: ${msg.message}`;
  if (!$("profile").hidden) $("profileHistoryStatus").textContent = `Ошибка: ${msg.message}`;
  return true;
}
function resultFocusableElements() {
  return [...$("overlay").querySelectorAll("button:not([hidden]):not([disabled])")]
    .filter(button => !button.hidden && !button.disabled);
}

function setupProgressionUI() {
  document.querySelectorAll("[data-profile-tab]").forEach(button => {
    button.onclick = () => showProfileTab(button.dataset.profileTab);
  });
  $("achievementGroup").onchange = renderAchievements;
  $("achievementState").onchange = renderAchievements;
  $("btnHistoryMore").onclick = () => { historyData.append = true; requestHistory(historyData.next_cursor, true); };
  $("btnLeaderboardMore").onclick = () => { leaderboardData.append = true; requestLeaderboard(leaderboardData.next_cursor, true); };
  $("btnLeaderboardSearch").onclick = () => requestLeaderboard();
  $("leaderboardQuery").addEventListener("keydown", event => { if (event.key === "Enter") requestLeaderboard(); });
  $("btnLobbySeason").onclick = openSeason;
  $("btnProfileSeason").onclick = openSeason;
  $("btnSeasonClose").onclick = closeSeason;
  $("btnResultSkip").onclick = completeResultSequence;
  $("btnResultDetails").onclick = () => {
    $("resultDetails").hidden = !$("resultDetails").hidden;
    $("btnResultDetails").textContent = $("resultDetails").hidden ? "Подробнее" : "Скрыть расчёт";
  };
  $("btnAgain").onclick = () => {
    acknowledgeCurrentResult(); clearResultTimers(); $("overlay").hidden = true; showLobby(false);
    if (progressionCapable("profile_v1")) sendWithDeck("queue_join");
  };
  $("btnLobby").addEventListener("click", () => { acknowledgeCurrentResult(); clearResultTimers(); });
  const overlay = $("overlay");
  overlay.addEventListener("keydown", event => {
    if (event.key !== "Tab") return;
    const items = resultFocusableElements();
    if (!items.length) { event.preventDefault(); return; }
    const first = items[0], last = items[items.length - 1];
    if (!items.includes(document.activeElement)) {
      event.preventDefault(); (event.shiftKey ? last : first).focus();
    } else if (event.shiftKey && document.activeElement === first) {
      event.preventDefault(); last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault(); first.focus();
    }
  });
  const card = $("lobbyProfileCard");
  card.addEventListener("click", event => {
    if (event.target.closest && event.target.closest("button, a, input, select")) return;
    openProfile();
  });
  card.addEventListener("keydown", event => {
    if (event.target !== card) return;
    if (event.key === "Enter" || event.key === " ") { event.preventDefault(); openProfile(); }
  });
}
