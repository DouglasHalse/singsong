import { applyTheme, esc, formatDuration, isStaleState, parseSongMetadata, writeClipboard } from "./shared.js";
import {
  historyChipMarkup,
  isYouTubeLink,
  joinUrl,
  needsNamePrompt,
  nowCardMarkup,
  queueCardMarkup,
  queueSummaryText,
  recentSearchesMarkup,
  resultRowMarkup,
  singerLineMarkup,
  videoNoticeNeeded,
} from "./guest-view.js";
import { trackLyricsLevels } from "./search-levels.js";

const $ = (selector) => document.querySelector(selector);
const room = new URLSearchParams(location.search).get("room") || "";

const SEARCH_TIMEOUT_MS = 15000;
const RECENT_SEARCH_LIMIT = 5;
const KEY_NAME = "singsong:name";
const KEY_NAME_ASKED = "singsong:name-asked";
const KEY_DEVICE = "singsong:device";
const KEY_VIDEO_ACK = "singsong:video-ack";
const keyMine = () => `singsong:mine:${room}`;
const keyRecent = () => `singsong:recent:${room}`;

let state = null;
let lastResults = [];
let lyricsLevels = new Map();
let lyricsTracker = null;
let selectedResult = null;
let pendingVideoResult = null;
let searchAbort = null;
let searchSeq = 0;
let events = null;
let toastTimer = 0;
let undoState = null;
let nowKey = "";
let queueKey = "";
let recentKey = "";

function readStore(key) {
  try {
    return localStorage.getItem(key) || "";
  } catch {
    return "";
  }
}
function writeStore(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Private browsing can refuse storage; the page still works without remembering.
  }
}
function readList(key) {
  try {
    const parsed = JSON.parse(localStorage.getItem(key) || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}
function writeList(key, list) {
  try {
    localStorage.setItem(key, JSON.stringify(list));
  } catch {
    // ignore
  }
}

function getMe() {
  return readStore(KEY_NAME).trim();
}
function setMe(name) {
  writeStore(KEY_NAME, String(name || "").trim().slice(0, 20));
  writeStore(KEY_NAME_ASKED, "1");
}
function makeDeviceId() {
  const bytes = new Uint8Array(12);
  if (globalThis.crypto?.getRandomValues) globalThis.crypto.getRandomValues(bytes);
  else for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}
function getDevice() {
  let id = readStore(KEY_DEVICE);
  if (!id) {
    id = makeDeviceId();
    writeStore(KEY_DEVICE, id);
  }
  return id;
}
function mySongIds() {
  return readList(keyMine());
}
function rememberMySong(id) {
  if (!id) return;
  const ids = mySongIds().filter((value) => value !== id);
  ids.push(id);
  writeList(keyMine(), ids.slice(-50));
}
function forgetMySong(id) {
  writeList(keyMine(), mySongIds().filter((value) => value !== id));
}
function isMine(id) {
  return Boolean(id) && mySongIds().includes(id);
}
function guestControl() {
  return Boolean(state?.guest_control);
}

function recentSearches() {
  return readList(keyRecent()).filter((query) => typeof query === "string" && query.trim());
}
function rememberRecentSearch(query) {
  const recent = [query, ...recentSearches().filter((value) => value !== query)].slice(
    0,
    RECENT_SEARCH_LIMIT,
  );
  writeList(keyRecent(), recent);
  renderRecentSearches();
}

function showToast(message, action, tone = "") {
  const node = $("#guest-toast");
  node.textContent = message;
  node.classList.toggle("is-warn", tone === "warn");
  if (action) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "toast-action";
    button.textContent = action.label;
    button.addEventListener("click", action.run);
    node.append(button);
  }
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(
    () => {
      node.hidden = true;
    },
    action ? 4800 : 3200,
  );
}

/* Header identity chip */
function renderMeChip() {
  const name = getMe();
  $("#me-name").textContent = name || "Add your name";
  $("#me-initial").textContent = name ? name.slice(0, 1).toUpperCase() : "?";
  $("#me-chip").classList.toggle("unnamed", !name);
}
function startNameEdit() {
  const input = $("#me-input");
  $("#me-chip").hidden = true;
  input.hidden = false;
  input.value = getMe();
  input.focus();
  input.select();
}
function finishNameEdit(save) {
  const input = $("#me-input");
  if (save && input.value.trim()) setMe(input.value);
  input.hidden = true;
  $("#me-chip").hidden = false;
  renderMeChip();
}

/* First-open name prompt */
function openNamePrompt() {
  const input = $("#name-prompt-input");
  input.value = "";
  $("#name-save").disabled = true;
  $("#name-sheet").hidden = false;
  $("#scrim").hidden = false;
  input.focus();
}
function closeNamePrompt() {
  $("#name-sheet").hidden = true;
  if ($("#confirm-sheet").hidden) $("#scrim").hidden = true;
}
function saveNamePrompt() {
  const input = $("#name-prompt-input");
  const name = input.value.trim();
  if (!name) return;
  setMe(name);
  closeNamePrompt();
  renderMeChip();
}
function skipNamePrompt() {
  writeStore(KEY_NAME_ASKED, "1");
  closeNamePrompt();
}

/* Queue / now / history rendering */
function applyState(next) {
  if (isStaleState(state, next)) return;
  state = next;
  applyTheme(state.theme);
  render();
}

function render() {
  if (!state) return;
  renderMeChip();
  renderNow();
  renderQueue();
  renderRecent();
}

function renderNow() {
  const now = state.now_playing;
  const section = $("#now-section");
  if (!now) {
    section.hidden = true;
    $("#now-card").innerHTML = "";
    nowKey = "";
    return;
  }
  section.hidden = false;
  const mine = isMine(now.id);
  const swipeable = mine || guestControl();
  const playing = state.playing !== false;
  const key = [now.id, now.phase, now.prep_stage || "", now.tier, now.singer, now.title, now.artist, mine ? "1" : "0", swipeable ? "1" : "0", playing ? "1" : "0"].join("|");
  if (key !== nowKey) {
    $("#now-card").innerHTML = nowCardMarkup(now, { mine, swipeable, playing });
    nowKey = key;
  }
  patchProgress($("#now-card"), now);
  applySwipeState();
}

function renderQueue() {
  const queue = state.queue || [];
  const list = $("#queue-list");
  const control = guestControl();
  $("#queue-meta").textContent = queue.length ? queueSummaryText(state) : "";
  const key =
    (control ? "ctrl|" : "own|") +
    queue
      .map((item) =>
        [item.id, item.phase, item.prep_stage || "", item.tier, item.singer, item.title, item.artist, isMine(item.id) || control ? "1" : "0"].join("~"),
      )
      .join("|");
  if (key !== queueKey) {
    const top = list.scrollTop;
    list.innerHTML = queue.length
      ? queue
          .map((item, index) => {
            const mine = isMine(item.id);
            return queueCardMarkup(item, index, { mine, removable: mine || control });
          })
          .join("")
      : '<p class="muted small q-empty">Queue is empty. Add the first song.</p>';
    queueKey = key;
    list.scrollTop = top;
  }
  for (const item of queue) patchProgress(list, item);
  applySwipeState();
}

function renderRecent() {
  const history = state.history || [];
  const section = $("#recent-section");
  if (history.length === 0) {
    section.hidden = true;
    $("#recent-list").innerHTML = "";
    recentKey = "";
    return;
  }
  section.hidden = false;
  const key = history.map((item) => item.video_id).join("|");
  if (key !== recentKey) {
    $("#recent-list").innerHTML = history.map(historyChipMarkup).join("");
    recentKey = key;
  }
}

// Prepping songs push a state event per progress step; patch the bar instead of rebuilding the card.
function patchProgress(root, item) {
  const row = root.querySelector(`[data-progress="${item.id}"]`);
  if (!row) return;
  const pct = Math.max(0, Math.min(100, Math.round(Number(item.progress) || 0)));
  const fill = row.querySelector(".g-bar > span");
  const label = row.querySelector(".g-prog-label");
  if (fill) fill.style.width = `${pct}%`;
  if (label) label.textContent = `${pct}%`;
}

/* Swipe actions: reveal Remove on removable waiting songs and Skip on the playing song */
let openSwipeId = null;
let swipeDrag = null;

function applySwipeState() {
  let found = false;
  document.querySelectorAll(".swipe-row[data-swipe]").forEach((row) => {
    const card = row.querySelector(".g-card");
    const id = card?.dataset.songId || "";
    const open = Boolean(openSwipeId) && id === openSwipeId;
    row.classList.toggle("is-open", open);
    const action = row.querySelector(".swipe-action");
    if (action) action.tabIndex = open ? 0 : -1;
    if (open) found = true;
  });
  if (!found) openSwipeId = null;
}

function openSwipeRow(row, id, width) {
  row.style.setProperty("--swipe-w", `${Math.round(width)}px`);
  openSwipeId = id;
  applySwipeState();
}

function closeOpenSwipe() {
  openSwipeId = null;
  applySwipeState();
}

function installSwipe(container) {
  container.addEventListener("pointerdown", (event) => {
    if (event.button !== undefined && event.button !== 0) return;
    if (event.target.closest(".swipe-action") || event.target.closest(".g-transport")) return;
    const card = event.target.closest(".swipe-row[data-swipe] > .g-card");
    if (!card) {
      if (openSwipeId) closeOpenSwipe();
      return;
    }
    const row = card.parentElement;
    const id = card.dataset.songId || "";
    const width = row.querySelector(".swipe-actions")?.getBoundingClientRect().width || 92;
    const startOpen = openSwipeId === id;
    if (openSwipeId && !startOpen) closeOpenSwipe();
    swipeDrag = {
      row,
      card,
      id,
      width,
      startX: event.clientX,
      startY: event.clientY,
      base: startOpen ? -width : 0,
      decided: false,
      horizontal: false,
    };
  });
}

function onSwipeMove(event) {
  const drag = swipeDrag;
  if (!drag) return;
  const dx = event.clientX - drag.startX;
  const dy = event.clientY - drag.startY;
  if (!drag.decided) {
    if (Math.abs(dx) < 6 && Math.abs(dy) < 6) return;
    drag.decided = true;
    if (Math.abs(dy) >= Math.abs(dx)) {
      swipeDrag = null;
      return;
    }
    drag.horizontal = true;
    drag.row.classList.add("is-dragging");
  }
  if (!drag.horizontal) return;
  const offset = Math.min(0, Math.max(-drag.width, drag.base + dx));
  drag.card.style.transform = `translateX(${offset}px)`;
}

function onSwipeEnd() {
  const drag = swipeDrag;
  swipeDrag = null;
  if (!drag) return;
  drag.row.classList.remove("is-dragging");
  const match = /translateX\((-?[\d.]+)px\)/.exec(drag.card.style.transform || "");
  const offset = match ? Number(match[1]) : drag.base;
  drag.card.style.transform = "";
  if (!drag.horizontal) {
    if (openSwipeId === drag.id) closeOpenSwipe();
    return;
  }
  if (offset <= -drag.width * 0.45) openSwipeRow(drag.row, drag.id, drag.width);
  else if (openSwipeId === drag.id) closeOpenSwipe();
  else applySwipeState();
}

async function copyJoinLink() {
  try {
    await writeClipboard(joinUrl(location.origin, room));
    showToast("Join link copied");
  } catch {
    showToast("Could not copy the join link");
  }
}

async function skipNow(songId) {
  const title = state?.now_playing?.title || "Song";
  try {
    const response = await fetch("/api/queue/skip", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ room, device: getDevice(), song_id: songId }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Could not skip the song.");
    openSwipeId = null;
    applyState(data);
    showToast(`Skipped ${title}`);
  } catch (error) {
    showToast(error.message || "Could not skip the song.");
  }
}

// Pause/Play and Back are relayed to the host page, which owns the player.
async function controlPlayback(action) {
  const now = state?.now_playing;
  if (!now) return;
  try {
    const response = await fetch("/api/queue/transport", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ room, device: getDevice(), song_id: now.id, action }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Could not control playback.");
    applyState(data);
  } catch (error) {
    showToast(error.message || "Could not control playback.");
  }
}

/* Live state stream */
// The page is live while its EventSource is open and delivering frames. When it is not,
// the Reconnecting overlay covers the page; a short grace keeps a page load or a wake-up
// reconnect from flashing it.
const RECONNECT_GRACE_MS = 600;
let reconnectTimer = 0;

function setLive(live) {
  clearTimeout(reconnectTimer);
  const overlay = $("#reconnect-overlay");
  if (live) {
    overlay.hidden = true;
  } else if (document.visibilityState !== "hidden") {
    reconnectTimer = setTimeout(() => {
      overlay.hidden = false;
    }, RECONNECT_GRACE_MS);
  }
}

function openEvents() {
  if (events || !room) return;
  setLive(false);
  const source = new EventSource(`/api/events?room=${encodeURIComponent(room)}`);
  events = source;
  source.addEventListener("open", () => {
    if (events === source) setLive(true);
  });
  source.addEventListener("state", (event) => {
    if (events !== source) return;
    setLive(true);
    try {
      applyState(JSON.parse(event.data));
    } catch {
      // ignore a malformed frame; the next state event replaces it
    }
  });
  source.addEventListener("error", () => {
    if (events === source) setLive(false);
  });
}
function closeEvents() {
  if (!events) return;
  events.close();
  events = null;
  setLive(false);
}

/* Search overlay */
function setSearchStatus(text) {
  $("#search-status").textContent = text;
}

function renderSearchResults() {
  $("#search-results").innerHTML = lastResults
    .map((result) => resultRowMarkup(result, state, lyricsLevels.get(result.video_id) || ""))
    .join("");
}

function stopLyricsLevels() {
  if (lyricsTracker) {
    lyricsTracker.stop();
    lyricsTracker = null;
  }
}

// Start pills as "checking" right away, then follow the level answers for this result list.
function startLyricsLevels(seq) {
  stopLyricsLevels();
  lyricsLevels = new Map(lastResults.map((result) => [result.video_id, "checking"]));
  if (!lastResults.length) return;
  lyricsTracker = trackLyricsLevels({
    room,
    results: lastResults,
    onChange: (levels) => {
      if (seq !== searchSeq) return;
      lyricsLevels = levels;
      renderSearchResults();
    },
    onToast: (message, tone) => showToast(message, null, tone),
  });
}

function renderRecentSearches() {
  const searches = recentSearches();
  const box = $("#recent-searches");
  if (searches.length === 0) {
    box.hidden = true;
    $("#recent-search-chips").innerHTML = "";
    return;
  }
  box.hidden = false;
  $("#recent-search-chips").innerHTML = recentSearchesMarkup(searches);
}

function openSearch(mode = "song") {
  const input = $("#search-input");
  const link = mode === "link";
  closeOpenSwipe();
  $("#search-overlay").hidden = false;
  input.placeholder = link ? "Paste a YouTube link" : "Song or artist";
  input.setAttribute("aria-label", link ? "Paste a YouTube link" : "Search or paste a YouTube link");
  $("#search-hint").textContent = link ? "Paste a YouTube link to request that exact video." : "";
  $("#search-hint").hidden = !link;
  input.value = "";
  lastResults = [];
  stopLyricsLevels();
  lyricsLevels = new Map();
  $("#search-results").innerHTML = "";
  setSearchStatus("");
  renderRecentSearches();
  input.focus();
}

function closeSearch() {
  $("#search-overlay").hidden = true;
  resetSearchUi();
  stopLyricsLevels();
  lyricsLevels = new Map();
  setSearchStatus("");
  lastResults = [];
  $("#search-results").innerHTML = "";
}

async function doSearch(rawQuery) {
  const query = String(rawQuery || "").trim();
  if (query.length < 2) return;
  if (searchAbort) searchAbort.abort();
  stopLyricsLevels();
  const controller = new AbortController();
  searchAbort = controller;
  const seq = ++searchSeq;
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, SEARCH_TIMEOUT_MS);
  setSearchStatus("Searching…");
  const asLink = isYouTubeLink(query);
  try {
    const url = asLink
      ? `/api/lookup?room=${encodeURIComponent(room)}&url=${encodeURIComponent(query)}`
      : `/api/search?room=${encodeURIComponent(room)}&q=${encodeURIComponent(query)}`;
    const response = await fetch(url, { signal: controller.signal });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Search failed.");
    if (seq !== searchSeq) return;
    lastResults = data.results || [];
    if (!asLink) rememberRecentSearch(query);
    startLyricsLevels(seq);
    renderSearchResults();
    setSearchStatus(lastResults.length ? "" : "No results. Try another spelling.");
  } catch (error) {
    if (seq !== searchSeq) return;
    if (error.name === "AbortError") {
      if (!timedOut) return;
      lastResults = [];
      lyricsLevels = new Map();
      $("#search-results").innerHTML = "";
      setSearchStatus("Search timed out — try again.");
      return;
    }
    lastResults = [];
    lyricsLevels = new Map();
    $("#search-results").innerHTML = "";
    setSearchStatus(error.message || "Search failed.");
  } finally {
    clearTimeout(timer);
    if (searchAbort === controller) searchAbort = null;
  }
}

function resetSearchUi() {
  searchSeq += 1;
  if (searchAbort) {
    searchAbort.abort();
    searchAbort = null;
  }
  if ($("#search-status")?.textContent === "Searching…") setSearchStatus("");
}

/* Add sheet */
function openConfirm(result) {
  selectedResult = result;
  const parsed = parseSongMetadata(result.title, result.channel);
  $("#confirm-heading").textContent = result.title;
  $("#confirm-sub").textContent = `${result.channel} · ${formatDuration(result.duration_sec)}`;
  $("#confirm-thumb").src = result.thumbnail_url;
  $("#confirm-artist").value = parsed.artist;
  $("#confirm-title").value = parsed.title;
  $("#confirm-singer").innerHTML = singerLineMarkup(getMe());
  $("#edit-fields").hidden = true;
  $("#confirm-edit").textContent = "Edit title & artist";
  $("#confirm-add").disabled = false;
  $("#confirm-sheet").hidden = false;
  $("#scrim").hidden = false;
}

function closeConfirm() {
  selectedResult = null;
  $("#confirm-sheet").hidden = true;
  $("#scrim").hidden = true;
}

/* Video-track notice */
function openVideoNotice(result) {
  pendingVideoResult = result;
  $("#video-ack").checked = false;
  $("#video-sheet").hidden = false;
  $("#scrim").hidden = false;
}

function closeVideoNotice() {
  pendingVideoResult = null;
  $("#video-sheet").hidden = true;
  if ($("#confirm-sheet").hidden && $("#name-sheet").hidden) $("#scrim").hidden = true;
}

function continueFromVideoNotice() {
  if ($("#video-ack").checked) writeStore(KEY_VIDEO_ACK, "1");
  const result = pendingVideoResult;
  pendingVideoResult = null;
  $("#video-sheet").hidden = true;
  if (result) openConfirm(result);
  else if ($("#confirm-sheet").hidden && $("#name-sheet").hidden) $("#scrim").hidden = true;
}

function toggleEditFields() {
  const fields = $("#edit-fields");
  fields.hidden = !fields.hidden;
  $("#confirm-edit").textContent = fields.hidden ? "Edit title & artist" : "Done editing";
}

function addedSongId(data, videoId) {
  const now = data?.now_playing;
  if (now && now.video_id === videoId) return now.id;
  const match = (data?.queue || []).filter((item) => item.video_id === videoId).pop();
  return match ? match.id : "";
}

async function addSelected(event) {
  event.preventDefault();
  if (!selectedResult) return;
  const nameInput = $("#sheet-name");
  if (nameInput && nameInput.value.trim()) setMe(nameInput.value);
  const artist = $("#confirm-artist").value.trim();
  const title = $("#confirm-title").value.trim();
  if (!artist || !title) {
    showToast("Artist and title are required.");
    return;
  }
  const result = selectedResult;
  const button = $("#confirm-add");
  button.disabled = true;
  setSearchStatus("Adding…");
  try {
    const response = await fetch("/api/queue", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        room,
        singer: getMe(),
        device: getDevice(),
        song: {
          video_id: result.video_id,
          title,
          artist,
          duration_sec: result.duration_sec,
          thumbnail_url: result.thumbnail_url,
          kind: result.kind || "video",
        },
      }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Could not add the song.");
    rememberMySong(addedSongId(data, result.video_id));
    applyState(data);
    closeConfirm();
    closeSearch();
    showToast(`Added ${title} — preparing it now`);
  } catch (error) {
    button.disabled = false;
    setSearchStatus("");
    showToast(error.message || "Could not add the song.");
  }
}

/* Remove + undo */
async function removeSong(id) {
  const queue = state?.queue || [];
  const index = queue.findIndex((item) => item.id === id);
  const item = index >= 0 ? queue[index] : null;
  try {
    const url = `/api/queue/${encodeURIComponent(id)}?room=${encodeURIComponent(room)}&device=${encodeURIComponent(getDevice())}`;
    const response = await fetch(url, { method: "DELETE" });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Could not remove the song.");
    applyState(data);
    forgetMySong(id);
    if (item) {
      undoState = { item, index };
      showToast(`Removed ${item.title}`, { label: "Undo", run: undoRemove });
    }
  } catch (error) {
    showToast(error.message || "Could not remove the song.");
  }
}

async function undoRemove() {
  if (!undoState) return;
  const { item, index } = undoState;
  undoState = null;
  try {
    const response = await fetch("/api/queue", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        room,
        index: Math.max(0, index),
        singer: item.singer || "",
        device: getDevice(),
        song: {
          video_id: item.video_id,
          title: item.title,
          artist: item.artist,
          duration_sec: item.duration_sec,
          thumbnail_url: item.thumbnail_url,
          kind: item.kind || "video",
        },
      }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Could not restore the song.");
    rememberMySong(addedSongId(data, item.video_id));
    applyState(data);
    showToast(`Restored ${item.title}`);
  } catch (error) {
    showToast(error.message || "Could not restore the song.");
  }
}

/* Recently sang -> sing again */
async function singAgain(videoId) {
  const item = (state?.history || []).find((entry) => entry.video_id === videoId);
  if (!item) return;
  try {
    const response = await fetch("/api/queue", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        room,
        singer: getMe(),
        device: getDevice(),
        song: {
          video_id: item.video_id,
          title: item.title,
          artist: item.artist,
          duration_sec: item.duration_sec,
          thumbnail_url: item.thumbnail_url,
          kind: item.kind || "video",
        },
      }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Could not add the song.");
    rememberMySong(addedSongId(data, item.video_id));
    applyState(data);
    showToast(`Added ${item.title} — up next`);
  } catch (error) {
    showToast(error.message || "Could not add the song.");
  }
}

function boot() {
  if (!room) {
    $("#no-room").hidden = false;
    return;
  }
  $("#room-code").textContent = `Room ${room}`;
  $("#app").hidden = false;
  renderMeChip();
  renderRecentSearches();

  $("#me-chip").addEventListener("click", startNameEdit);
  $("#room-pill").addEventListener("click", copyJoinLink);
  $("#me-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      finishNameEdit(true);
    }
    if (event.key === "Escape") finishNameEdit(false);
  });
  $("#me-input").addEventListener("blur", () => {
    if (!$("#me-input").hidden) finishNameEdit(true);
  });

  $("#open-search").addEventListener("click", () => openSearch("song"));
  $("#open-link").addEventListener("click", () => openSearch("link"));
  $("#search-close").addEventListener("click", closeSearch);
  $("#search-form").addEventListener("submit", (event) => {
    event.preventDefault();
    doSearch($("#search-input").value);
  });
  $("#search-results").addEventListener("click", (event) => {
    const button = event.target.closest("[data-result]");
    if (!button) return;
    const result = lastResults.find((item) => item.video_id === button.dataset.result);
    if (!result) return;
    if (videoNoticeNeeded(result, readStore(KEY_VIDEO_ACK))) openVideoNotice(result);
    else openConfirm(result);
  });
  $("#recent-search-chips").addEventListener("click", (event) => {
    const button = event.target.closest("[data-search]");
    if (!button) return;
    const query = button.dataset.search;
    $("#search-input").value = query;
    doSearch(query);
  });
  $("#recent-list").addEventListener("click", (event) => {
    const button = event.target.closest("[data-sing-again]");
    if (button) singAgain(button.dataset.singAgain);
  });
  $("#queue-list").addEventListener("click", (event) => {
    const button = event.target.closest("[data-remove]");
    if (button) removeSong(button.dataset.remove);
  });
  $("#confirm-sheet").addEventListener("submit", addSelected);
  $("#confirm-cancel").addEventListener("click", closeConfirm);
  $("#confirm-edit").addEventListener("click", toggleEditFields);
  $("#video-sheet").addEventListener("submit", (event) => {
    event.preventDefault();
    continueFromVideoNotice();
  });
  $("#video-back").addEventListener("click", closeVideoNotice);
  $("#now-card").addEventListener("click", (event) => {
    const skip = event.target.closest("[data-skip-now]");
    if (skip) {
      skipNow(skip.dataset.skipNow);
      return;
    }
    const button = event.target.closest("[data-transport]");
    if (!button) return;
    const action = button.dataset.transport;
    if (action === "skip") skipNow(state?.now_playing?.id);
    else if (action === "toggle") controlPlayback(state?.playing === false ? "play" : "pause");
    else if (action === "back") controlPlayback("back");
  });
  installSwipe($("#queue-list"));
  installSwipe($("#now-card"));
  window.addEventListener("pointermove", onSwipeMove);
  window.addEventListener("pointerup", onSwipeEnd);
  window.addEventListener("pointercancel", onSwipeEnd);
  $("#scrim").addEventListener("click", () => {
    if (!$("#name-sheet").hidden) {
      skipNamePrompt();
      return;
    }
    if (!$("#video-sheet").hidden) {
      closeVideoNotice();
      return;
    }
    closeConfirm();
  });

  const nameInput = $("#name-prompt-input");
  nameInput.addEventListener("input", () => {
    $("#name-save").disabled = !nameInput.value.trim();
  });
  nameInput.addEventListener("keydown", (event) => {
    if (event.key === "Escape") skipNamePrompt();
  });
  $("#name-sheet").addEventListener("submit", (event) => {
    event.preventDefault();
    saveNamePrompt();
  });
  $("#name-skip").addEventListener("click", skipNamePrompt);

  if (needsNamePrompt(getMe(), readStore(KEY_NAME_ASKED) === "1")) openNamePrompt();

  openEvents();
}

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") {
    closeEvents();
    resetSearchUi();
  } else {
    resetSearchUi();
    openEvents();
  }
});

window.addEventListener("pagehide", () => {
  closeEvents();
  resetSearchUi();
});

window.addEventListener("pageshow", (event) => {
  if (document.visibilityState !== "visible") return;
  if (event.persisted) {
    resetSearchUi();
    openEvents();
  } else if (!events) {
    openEvents();
  }
});

boot();
