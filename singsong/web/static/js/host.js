import { applyTheme, esc, isStaleState, itemStatus, prepLabel, setupMarquees, setupPeekLines, writeClipboard } from "./shared.js";
import { joinCardMarkup, joinHintMarkup, mixPanelMarkup, nowCardMarkup, playerHeadMarkup, qualityBadgePopoverMarkup, queueRailMarkup, timelineMarkup, transportMarkup } from "./host-view.js";
import { HostPlayer } from "./player.js";
import { AudioMix } from "./mix.js";
import { mountHostTimeline } from "./host-timeline.js";
import { HostPopup } from "./host-popup.js";
import { CastSender } from "./cast-sender.js";
import { mountVersionWidget } from "./update-widget.js";
import { mountRemoteStatusPill } from "./remote-status-pill.js";
import { mountHostSearch } from "./host-search.js";

const $ = (selector) => document.querySelector(selector);
const app = $("#app");

let roomInfo = null;
let room = "";
let state = null;
let renderedStageKey = "";
let renderedHeadKey = "";
let renderedNowCardKey = "";
let renderedJoinKey = "";
let forcedPlayFor = null;
let advancing = false;
let reportingPlayback = false;
let switchingBacking = false;
let sessionStarted = false;
let setupNeeded = false;
let toastTimer = 0;
let playbackTimer = 0;
let castSender = null;
let wakeLock = null;
let qualityPopFor = null;
let currentMode = "lobby";
let lastTransportId = 0;

app.innerHTML = `
  <div class="host-shell">
    <header class="host-top">
      <div class="brand">SingSong <span class="room-chip" id="room-chip"></span></div>
      <button class="join-hint" id="join-hint" type="button" title="Copy the join link" aria-label="Copy the join link"></button>
      <div class="top-actions">
        <button class="remote-pill" id="remote-pill" type="button" hidden></button>
        <button class="mic-pill off" id="mic-pill" type="button" hidden><i></i><span id="mic-pill-text"></span></button>
        <span class="mix-wrap" id="mix-wrap">
          <button class="mix-pill" id="mix-pill" type="button" aria-haspopup="dialog" aria-controls="mix-pop" aria-expanded="false">Mix</button>
          <div class="mix-pop" id="mix-pop" role="dialog" aria-label="Audio mix" hidden></div>
        </span>
        ${transportMarkup()}
        <button class="btn ghost" id="cast-open" hidden>Cast display</button>
        <button class="btn ghost" id="setup-open" type="button" aria-haspopup="dialog" aria-controls="host-popup" aria-expanded="false">Settings</button>
        <span class="version-wrap">
          <button class="version-widget" id="version-widget" type="button" aria-haspopup="dialog" aria-expanded="false" title="SingSong version">v—</button>
        </span>
      </div>
    </header>
    <main class="stage" id="stage"></main>
    <aside class="side">
      <div class="video-frame hidden" id="video-frame"><div id="yt-player"></div></div>
      <audio id="local-audio" preload="auto" hidden></audio>
      <div class="now-card" id="now-card" hidden></div>
      <div class="join-card" id="join-card" hidden></div>
    </aside>
    <section class="queue-rail" id="queue-rail"></section>
  </div>
  <div class="session-gate" id="session-gate">
    <div class="gate-card">
      <div class="eyebrow" id="gate-eyebrow">SingSong host</div>
      <h2 id="gate-title">Start the party</h2>
      <p class="muted" id="gate-copy">One click unlocks audio playback and starts the saved microphones for this session.</p>
      <button class="btn primary" id="session-start">Enable sound &amp; microphones</button>
    </div>
  </div>
  <div class="popup-backdrop" id="host-popup" hidden></div>
  <div id="host-search"></div>
  <div class="qbadge-pop" id="quality-pop" role="dialog" aria-label="Quality summary" hidden></div>
  <div class="stage-overlay" id="quit-overlay" hidden>
    <div class="gate-card">
      <div class="eyebrow">SingSong</div>
      <h2 id="quit-overlay-text">SingSong has quit — you can close this window.</h2>
    </div>
  </div>
  <div class="toast" id="toast" hidden></div>`;

const popup = new HostPopup($("#host-popup"), {
  onMicStateChange: renderMicPill,
  onSetupChange: applySetupPayload,
  onRemoteStateChange: (state) => remotePill?.update(state),
  onOpenChange: (open) => $("#setup-open").setAttribute("aria-expanded", String(open)),
  onQuit: () => {
    popup.close();
    $("#quit-overlay").hidden = false;
  },
});
// The header pill reads the popup's remote-processing state (setup payload + connection probe);
// activating it opens Setup on the Backing track → Processing section.
const remotePill = mountRemoteStatusPill($("#remote-pill"), {
  onActivate: () => popup.open("setup", { reveal: "#remover-location" }),
});
const player = new HostPlayer({
  onEnded: () => advance(),
  onInstrumentalError: () => setBacking("original"),
  onFatalError: (message) => {
    showToast(message);
    advance();
  },
});
// Master scales both the song player and the microphone monitor; the levels persist locally.
const mix = new AudioMix({ onChange: applyMix });
$("#mix-pop").addEventListener("input", (event) => {
  const input = event.target.closest("input[data-mix]");
  if (!input) return;
  const key = input.dataset.mix;
  const percent = Number(input.value);
  const value = $(`#mix-pop [data-mix-value="${key}"]`);
  if (value) value.textContent = `${percent}%`;
  mix.set(key, percent / 100);
});

function applyMix() {
  player.setVolume(mix.songGain());
  popup.setMicLevels(mix.micGains());
}

// One microphone fader per configured microphone, like the header's Mic pill.
let renderedMixMics = -1;

function mixMicCount() {
  return Math.min(2, (roomInfo?.mic_device_ids || []).filter(Boolean).length);
}

function renderMixPanel() {
  const count = mixMicCount();
  if (count === renderedMixMics) return;
  renderedMixMics = count;
  $("#mix-pop").innerHTML = mixPanelMarkup(mix.levels, count);
}

function setMixPop(open) {
  const pop = $("#mix-pop");
  const pill = $("#mix-pill");
  pop.hidden = !open;
  pill.setAttribute("aria-expanded", String(open));
}

$("#mix-pill").addEventListener("click", () => setMixPop($("#mix-pop").hidden));
document.addEventListener("click", (event) => {
  if (!$("#mix-pop").hidden && !event.target.closest?.("#mix-wrap")) setMixPop(false);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !$("#mix-pop").hidden) {
    setMixPop(false);
    $("#mix-pill").focus();
  }
});
const timeline = mountHostTimeline($("#stage"), {
  player,
  getNow: () => state?.now_playing || null,
  onSeek: () => window.setTimeout(reportPlayback, 200),
});
const hostSearch = mountHostSearch($("#host-search"), {
  getRoom: () => room,
  getState: () => state,
  onState: applyState,
  showToast,
});

$("#stage").addEventListener("click", (event) => {
  const badge = event.target.closest(".qbadge[data-qbadge]");
  if (badge) {
    toggleQualityPop(badge);
    return;
  }
  const button = event.target.closest("[data-action]");
  if (!button) return;
  if (button.dataset.action === "skip") advance();
  if (button.dataset.action === "set-backing") setBacking(button.dataset.source);
  if (button.dataset.action === "play-anyway") {
    forcedPlayFor = state?.now_playing?.id ?? null;
    renderedStageKey = "";
    render();
  }
});
$("#now-card").addEventListener("click", (event) => {
  const badge = event.target.closest(".qbadge[data-qbadge]");
  if (badge) {
    toggleQualityPop(badge);
    return;
  }
  const button = event.target.closest("[data-action='set-backing']");
  if (button) setBacking(button.dataset.source);
});
$("#queue-rail").addEventListener("click", (event) => {
  if (event.target.closest("[data-open-search]")) {
    hostSearch.open();
    return;
  }
  const removeButton = event.target.closest("[data-remove]");
  if (removeButton) {
    void removeQueuedSong(removeButton.dataset.remove);
    return;
  }
  const again = event.target.closest("[data-sing-again]");
  if (again) void singAgain(again.dataset.singAgain);
});
$("#join-hint").addEventListener("click", () => void copyJoinLink());
$("#host-skip").addEventListener("click", () => advance());
$("#host-toggle").addEventListener("click", () => {
  player.togglePause();
  syncTransport();
  window.setTimeout(reportPlayback, 200);
});
$("#host-back").addEventListener("click", () => void goBack());

function applyState(next) {
  if (isStaleState(state, next)) return;
  state = next;
  render();
}

// Standard transport convention: Back restarts the current song once it has played a few
// seconds, and jumps to the previously played song when pressed again near the start.
const RESTART_WINDOW_SEC = 3;
let goingBack = false;

function syncTransport() {
  const playing = player.playbackState().playing;
  const button = $("#host-toggle");
  if (button) {
    const next = playing ? "true" : "false";
    if (button.dataset.playing !== next) {
      button.dataset.playing = next;
      const label = playing ? "Pause" : "Play";
      button.title = label;
      button.setAttribute("aria-label", label);
    }
  }
  syncNowCardPlayback(playing);
}

// The Now singing card's equalizer and Live pill follow the same play/pause state.
function syncNowCardPlayback(playing) {
  const card = $("#now-card");
  if (!card) return;
  const next = playing ? "true" : "false";
  if (card.dataset.playing !== next) card.dataset.playing = next;
  const meta = card.querySelector(".live-meta");
  if (meta) meta.classList.toggle("paused", !playing);
  const label = card.querySelector(".live-label");
  const text = playing ? "Live" : "Paused";
  if (label && label.textContent !== text) label.textContent = text;
}
$("#setup-open").addEventListener("click", () => popup.open());
$("#mic-pill").addEventListener("click", () => popup.open("microphones"));
$("#cast-open").addEventListener("click", async () => {
  if (!roomInfo?.cast_app_id || !castSender) return;
  if (castSender.connected) {
    await castSender.disconnect();
    return;
  }
  try {
    await castSender.connect(roomInfo.cast_app_id);
  } catch {
    showToast(
      "Could not start Cast. Check the Cast App ID and that a Cast device is on this Wi-Fi.",
    );
  }
});
$("#session-start").addEventListener("click", () => {
  if (setupNeeded) {
    popup.open();
    return;
  }
  startSession();
});

function startSession() {
  if (sessionStarted) return;
  sessionStarted = true;
  $("#session-gate").hidden = true;
  render();
  popup.enableMics().then((ok) => {
    if (!ok) showToast("Microphones need attention — open Microphones.");
  });
  reportPlayback();
  window.clearInterval(playbackTimer);
  // 4 Hz: the /display extrapolates lyric timing from the newest report, and a 1 s gap left it
  // up to a second behind whenever its page was not painting frames (hidden/occluded window).
  playbackTimer = window.setInterval(() => {
    if (sessionStarted) reportPlayback();
  }, 250);
  requestWakeLock();
}

function showToast(message, action = null, tone = "") {
  const toast = $("#toast");
  toast.innerHTML = "";
  toast.classList.toggle("is-warn", tone === "warn");
  const text = document.createElement("span");
  text.textContent = message;
  toast.appendChild(text);
  if (action) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "toast-action";
    button.textContent = action.label;
    button.addEventListener(
      "click",
      () => {
        dismissToast();
        action.onClick?.();
      },
      { once: true },
    );
    toast.appendChild(button);
  }
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(dismissToast, action ? 6000 : 3500);
}

function dismissToast() {
  clearTimeout(toastTimer);
  $("#toast").hidden = true;
}

function itemForBadge(id) {
  if (!state || !id) return null;
  const now = state.now_playing;
  if (now && now.id === id) return now;
  return (state.queue || []).find((item) => item.id === id) || null;
}

function closeQualityPop() {
  const pop = $("#quality-pop");
  if (pop) {
    pop.hidden = true;
    pop.innerHTML = "";
  }
  qualityPopFor = null;
  document.querySelectorAll(".qbadge[aria-expanded='true']").forEach((button) => button.setAttribute("aria-expanded", "false"));
}

function toggleQualityPop(button) {
  const pop = $("#quality-pop");
  const id = button?.dataset?.qbadge;
  if (!pop || !id) return;
  if (qualityPopFor === id && !pop.hidden) {
    closeQualityPop();
    return;
  }
  const item = itemForBadge(id);
  if (!item) return;
  closeQualityPop();
  pop.innerHTML = qualityBadgePopoverMarkup(item);
  pop.hidden = false;
  qualityPopFor = id;
  button.setAttribute("aria-expanded", "true");
  const rect = button.getBoundingClientRect();
  const box = pop.getBoundingClientRect();
  const margin = 8;
  const center = rect.left + rect.width / 2;
  const left = Math.min(Math.max(margin, center - box.width / 2), window.innerWidth - box.width - margin);
  const below = rect.bottom + 10;
  const above = rect.top - box.height - 10;
  const placeAbove = below + box.height > window.innerHeight - margin && above >= margin;
  const top = placeAbove ? above : Math.min(below, window.innerHeight - box.height - margin);
  pop.classList.toggle("is-above", placeAbove);
  pop.style.left = `${Math.round(left)}px`;
  pop.style.top = `${Math.round(Math.max(margin, top))}px`;
  const arrow = Math.min(Math.max(14, center - left - 4.5), box.width - 24);
  pop.style.setProperty("--arrow-x", `${Math.round(arrow)}px`);
}

document.addEventListener("click", (event) => {
  if (!qualityPopFor) return;
  if (event.target.closest?.("#quality-pop") || event.target.closest?.(".qbadge")) return;
  closeQualityPop();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && qualityPopFor) closeQualityPop();
});
window.addEventListener("resize", () => {
  if (qualityPopFor) closeQualityPop();
});
document.addEventListener("scroll", () => {
  if (qualityPopFor) closeQualityPop();
}, true);

async function reportPlayback() {
  const now = state?.now_playing;
  if (!room || !now || reportingPlayback) return;
  reportingPlayback = true;
  try {
    const playback = player.playbackState();
    syncTransport();
    const response = await fetch(`/api/host/playback?room=${encodeURIComponent(room)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        song_id: now.id,
        playing: sessionStarted && playback.playing,
        // The lyric clock holds a timeline seek target while the player catches up, so the
        // display follows a scrub release at the same moment the host does.
        position_sec: sessionStarted ? player.positionSec() : 0,
      }),
    });
    if (response.ok) await pushCastDisplay();
  } catch {
  } finally {
    reportingPlayback = false;
  }
}

async function pushCastDisplay() {
  if (!castSender?.connected) return;
  try {
    const response = await fetch(`/api/display?room=${encodeURIComponent(room)}`);
    if (response.ok) await castSender.sendSnapshot(await response.json());
  } catch {}
}

async function requestWakeLock() {
  try {
    if ("wakeLock" in navigator) {
      wakeLock = await navigator.wakeLock.request("screen");
    }
  } catch {}
}

function applySetupNeeded() {
  const button = $("#setup-open");
  button.classList.toggle("attention", setupNeeded);
  button.dataset.setupNeeded = setupNeeded ? "true" : "false";
  button.title = setupNeeded ? "Setup needed" : "";
  renderGate();
}

function renderGate() {
  const gate = $("#session-gate");
  gate.hidden = sessionStarted;
  if (sessionStarted) return;
  if (setupNeeded) {
    $("#gate-title").textContent = "Set up SingSong";
    $("#gate-copy").textContent =
      "Confirm YouTube Premium, install the vocal remover, choose your microphones, and check that phones can join on the same Wi-Fi.";
    $("#session-start").textContent = "Open setup";
  } else {
    $("#gate-title").textContent = "Start the party";
    $("#gate-copy").textContent =
      "One click unlocks audio playback and starts the saved microphones for this session.";
    $("#session-start").textContent = "Enable sound & microphones";
  }
}

function applySetupPayload(payload) {
  if (!roomInfo || !payload) return;
  const config = payload.config || {};
  applyTheme(config.theme);
  const needed =
    payload.setup_needed ?? (!config.setup_complete || (payload.missing || []).length > 0);
  roomInfo.setup_needed = Boolean(needed);
  roomInfo.mic_device_ids = config.mic_device_ids || [];
  roomInfo.guest_url = payload.guest_url;
  roomInfo.qr_svg = payload.qr_svg;
  roomInfo.room_code = payload.room_code;
  room = payload.room_code;
  setupNeeded = Boolean(needed);
  applySetupNeeded();
  renderMicPill();
  renderMixPanel();
  syncCast(config.cast_app_id);
  $("#room-chip").textContent = room;
  $("#join-hint").innerHTML = joinHintMarkup(roomInfo.guest_url);
  renderedJoinKey = "";
  if (renderedStageKey === "lobby") {
    renderedStageKey = "";
    render();
  } else {
    renderJoinCard(state?.now_playing, Boolean(state?.now_playing));
  }
}

function renderMicPill() {
  const pill = $("#mic-pill");
  const count = Math.min((roomInfo?.mic_device_ids || []).filter(Boolean).length, 2);
  pill.hidden = !roomInfo || count === 0;
  pill.classList.toggle("off", !popup.active);
  const label = count === 2 ? "Mics 1 + 2" : "Mic 1";
  $("#mic-pill-text").textContent = popup.active ? `${label} live` : label;
}

let castConfiguredAppId = null;

function syncCast(castAppId) {
  const next = castAppId || null;
  const button = $("#cast-open");
  roomInfo.cast_app_id = next;
  if (next === castConfiguredAppId) return;
  castConfiguredAppId = next;
  if (next) {
    if (!castSender) {
      castSender = new CastSender({
        onStateChange: (connected) => {
          button.textContent = connected ? "Stop casting" : "Cast display";
          if (connected) void pushCastDisplay();
        },
      });
    }
    button.hidden = false;
    castSender.prepare(next).catch(() => {});
  } else {
    if (castSender?.connected) void castSender.disconnect();
    castSender = null;
    button.hidden = true;
    button.textContent = "Cast display";
  }
}

function renderQueue() {
  const rail = $("#queue-rail");
  rail.innerHTML = queueRailMarkup({
    queue: state?.queue || [],
    history: state?.history || [],
  });
  setupMarquees(rail);
  document.fonts?.ready?.then(() => {
    if (rail.isConnected) setupMarquees(rail);
  });
}

let removingSong = false;

async function removeQueuedSong(songId) {
  if (removingSong) return;
  removingSong = true;
  try {
    const response = await fetch(
      `/api/host/queue/${encodeURIComponent(songId)}?room=${encodeURIComponent(room)}`,
      { method: "DELETE" },
    );
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Could not remove the song.");
    applyState(data);
    const removed = data.removed;
    const index = Number(data.index) || 0;
    showToast(`Removed ${removed.title}`, {
      label: "Undo",
      onClick: () => restoreQueuedSong(removed, index),
    });
  } catch (error) {
    showToast(error.message || "Could not remove the song.");
  } finally {
    removingSong = false;
  }
}

async function restoreQueuedSong(song, index) {
  await queueSong(song, { index, done: `Restored ${song.title}` });
}

async function singAgain(videoId) {
  const item = (state?.history || []).find((entry) => entry.video_id === videoId);
  if (!item) return;
  await queueSong(item, { done: `Queued ${item.title}` });
}

async function queueSong(song, { index = null, done = "Queued song" } = {}) {
  try {
    const payload = {
      room,
      song: {
        video_id: song.video_id,
        title: song.title,
        artist: song.artist,
        duration_sec: song.duration_sec,
        thumbnail_url: song.thumbnail_url,
        kind: song.kind || "video",
      },
      singer: song.singer || "",
      device: "",
    };
    if (index !== null) payload.index = index;
    const response = await fetch("/api/queue", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Could not queue the song.");
    applyState(data);
    showToast(done);
  } catch (error) {
    showToast(error.message || "Could not queue the song.");
  }
}

async function copyJoinLink() {
  const url = roomInfo?.guest_url || "";
  if (!url) return;
  try {
    await writeClipboard(url);
    showToast("Join link copied");
  } catch {
    showToast("Could not copy the join link");
  }
}

window.addEventListener("resize", () => {
  const rail = $("#queue-rail");
  if (rail) setupMarquees(rail);
  const stage = $("#stage");
  if (stage) setupPeekLines(stage);
});

function lobbyHtml() {
  return `<section class="screen lobby-screen">
    <div class="qr-card">${roomInfo.qr_svg}</div>
    <div class="lobby-copy">
      <div class="eyebrow">SingSong host</div>
      <h1>Scan to add a song</h1>
      <p class="lobby-url">${esc(roomInfo.guest_url)}</p>
      <p class="muted">Room <strong>${esc(room)}</strong>. Open the link on your phone on the same Wi-Fi, choose a song, and tap Add to queue.</p>
      <div class="steps"><span>1 · Scan the code</span><span>2 · Search a song</span><span>3 · Join the queue</span></div>
    </div>
  </section>`;
}

function prepProgress(now) {
  const value = Number(now?.progress);
  return Number.isFinite(value) ? Math.max(0, Math.min(100, Math.round(value))) : 0;
}

function preparingHtml(now) {
  const pct = prepProgress(now);
  return `<section class="screen prep-screen">
    <div class="eyebrow">Preparing song</div>
    <h1 class="prep-title peek-line"><span class="peek-text">${esc(now.title)}</span></h1>
    <div class="prep-artist peek-line"><span class="peek-text">${esc(now.artist)}</span></div>
    <div class="prep-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><span id="prep-bar-fill" style="width:${pct}%"></span></div>
    <div class="prep-phase" id="prep-phase">${esc(prepLabel(now))} · ${pct}%</div>
    <button class="btn ghost" data-action="skip">Skip this song</button>
  </section>`;
}

function updatePrepProgress(now) {
  const pct = prepProgress(now);
  const fill = $("#prep-bar-fill");
  const bar = fill?.parentElement;
  if (fill) fill.style.width = `${pct}%`;
  if (bar) bar.setAttribute("aria-valuenow", String(pct));
  const phase = $("#prep-phase");
  if (phase) phase.textContent = `${prepLabel(now)} · ${pct}%`;
}

function promptHtml(now) {
  return `<section class="screen prompt-screen"><div class="prompt-card">
    <div class="eyebrow">No lyrics found</div>
    <h2>${esc(now.title)}</h2>
    <p class="muted">We could not find lyrics for this song. Skip it, or play it as a sing-from-memory track.</p>
    <div class="actions">
      <button class="btn primary" data-action="skip">Skip song</button>
      <button class="btn ghost" data-action="play-anyway">Play anyway</button>
    </div>
  </div></section>`;
}

function renderStage(mode, now) {
  const stage = $("#stage");
  if (mode === "lobby") {
    stage.innerHTML = lobbyHtml();
    return;
  }
  if (mode === "preparing") {
    stage.innerHTML = preparingHtml(now);
    return;
  }
  if (mode === "prompt") {
    stage.innerHTML = promptHtml(now);
    return;
  }
  stage.innerHTML = `<section class="screen player-screen">
    <div class="player-head">${playerHeadMarkup(now)}</div>
    <div id="lyrics" class="lyrics"></div>
    ${timelineMarkup(now)}
  </section>`;
}

function playerStateKey(now) {
  return `${now.id}:${now.tier}:${now.playback}:${now.instrumental_video_id}:${now.singer || ""}:${now.backing ? 1 : 0}`;
}

function renderNowCard(now) {
  const key = playerStateKey(now);
  if (key === renderedNowCardKey) return;
  renderedNowCardKey = key;
  $("#now-card").innerHTML = nowCardMarkup(now);
}

function renderJoinCard(now, visible) {
  const card = $("#join-card");
  if (!card) return;
  if (!visible || !roomInfo) {
    card.hidden = true;
    return;
  }
  const key = `${roomInfo.guest_url || ""}|${room || ""}`;
  if (key !== renderedJoinKey) {
    renderedJoinKey = key;
    card.innerHTML = joinCardMarkup({
      qr_svg: roomInfo.qr_svg,
      guest_url: roomInfo.guest_url,
      room_code: room,
    });
  }
  card.hidden = !card.innerHTML;
}

function render() {
  if (!state) return;
  if (qualityPopFor && !itemForBadge(qualityPopFor)) closeQualityPop();
  const now = state.now_playing;
  $("#room-chip").textContent = room;
  renderQueue();
  hostSearch.sync();

  let mode = "lobby";
  let stageKey = "lobby";
  if (now && now.phase !== "ready") {
    mode = "preparing";
    stageKey = `preparing:${now.id}:${now.phase}`;
  } else if (now && now.tier === "no_lyrics" && forcedPlayFor !== now.id) {
    mode = "prompt";
    stageKey = `prompt:${now.id}`;
  } else if (now) {
    mode = "player";
    stageKey = `player:${now.id}`;
  }

  // The right panel stays up whenever there is a current song: the join QR card is shown
  // during preparing and prompt screens too, so guests can still scan while a song processes.
  currentMode = mode;
  const sideVisible = mode !== "lobby";
  $(".host-shell")?.classList.toggle("has-side", sideVisible);

  if (mode !== "player") {
    player.stop();
    $("#video-frame").classList.add("hidden");
    $("#now-card").hidden = true;
    renderJoinCard(now, sideVisible);
    $("#host-transport").hidden = true;
  } else {
    $("#video-frame").classList.remove("hidden");
    $("#now-card").hidden = false;
    $("#host-transport").hidden = false;
    renderNowCard(now);
    renderJoinCard(now, sideVisible);
    syncTransport();
  }

  if (stageKey !== renderedStageKey) {
    renderedStageKey = stageKey;
    renderedHeadKey = mode === "player" ? playerStateKey(now) : "";
    renderStage(mode, now);
    timeline.refresh();
    setupPeekLines($("#stage"));
    document.fonts?.ready?.then(() => setupPeekLines($("#stage")));
  } else if (mode === "preparing") {
    updatePrepProgress(now);
  } else if (mode === "player") {
    // Tier/playback can change for the same song (fallback to original); refresh the header without rebuilding the stage.
    const headKey = playerStateKey(now);
    if (headKey !== renderedHeadKey) {
      renderedHeadKey = headKey;
      const head = $("#stage .player-head");
      if (head) {
        head.innerHTML = playerHeadMarkup(now);
        setupPeekLines(head);
      }
    }
  }
  if (mode === "player" && sessionStarted) {
    player.setSong(now).catch(() => showToast("YouTube player failed to load."));
  }
  void pushCastDisplay();
}

async function advance() {
  if (advancing) return;
  advancing = true;
  forcedPlayFor = null;
  try {
    const response = await fetch(
      `/api/host/advance?room=${encodeURIComponent(room)}`,
      { method: "POST" },
    );
    if (!response.ok) throw new Error("advance failed");
    applyState(await response.json());
    window.setTimeout(reportPlayback, 250);
  } catch {
    showToast("Could not advance the queue.");
  } finally {
    advancing = false;
  }
}

async function goBack() {
  if (!state?.now_playing || goingBack) return;
  if (player.playbackState().positionSec > RESTART_WINDOW_SEC) {
    player.restart();
    syncTransport();
    window.setTimeout(reportPlayback, 200);
    return;
  }
  goingBack = true;
  try {
    const response = await fetch(
      `/api/host/previous?room=${encodeURIComponent(room)}`,
      { method: "POST" },
    );
    if (!response.ok) throw new Error("previous failed");
    const data = await response.json();
    const wentBack = Boolean(data.went_back);
    delete data.went_back;
    applyState(data);
    if (!wentBack) {
      player.restart();
      syncTransport();
      window.setTimeout(reportPlayback, 200);
      return;
    }
    window.setTimeout(reportPlayback, 250);
  } catch {
    showToast("Could not go back.");
  } finally {
    goingBack = false;
  }
}

// Guest phones send pause/play/back through the room payload; only the host page owns the player.
const TRANSPORT_MAX_AGE_MS = 10000;

function handleTransport(request) {
  const id = Number(request?.id);
  if (!Number.isFinite(id) || id <= lastTransportId) return;
  lastTransportId = id;
  const now = state?.now_playing;
  const fresh = Date.now() - Number(request.at_ms || 0) <= TRANSPORT_MAX_AGE_MS;
  if (fresh && now && request.song_id === now.id && currentMode === "player") {
    if (request.action === "pause") setPlaying(false);
    else if (request.action === "play") setPlaying(true);
    else if (request.action === "back") void goBack();
  }
  void ackTransport(id);
}

async function ackTransport(id) {
  try {
    await fetch(`/api/host/transport/ack?room=${encodeURIComponent(room)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
    });
  } catch {}
}

function setPlaying(playing) {
  player.setPlaying(playing);
  syncTransport();
  window.setTimeout(reportPlayback, 200);
}

async function setBacking(source) {
  if (switchingBacking) return;
  switchingBacking = true;
  try {
    const response = await fetch(
      `/api/host/backing?room=${encodeURIComponent(room)}&source=${encodeURIComponent(source)}`,
      { method: "POST" },
    );
    if (!response.ok) throw new Error("backing switch failed");
    applyState(await response.json());
    window.setTimeout(reportPlayback, 250);
  } catch {
    showToast(
      source === "original"
        ? "Could not switch to the original video."
        : "Could not switch to the instrumental.",
    );
  } finally {
    switchingBacking = false;
  }
}

async function pollSetupNeeded() {
  try {
    const response = await fetch("/api/health");
    if (!response.ok) return;
    const health = await response.json();
    if (typeof health.setup_needed !== "boolean" || health.setup_needed === setupNeeded) return;
    setupNeeded = health.setup_needed;
    if (roomInfo) roomInfo.setup_needed = setupNeeded;
    applySetupNeeded();
  } catch {}
}

async function boot() {
  try {
    const response = await fetch("/api/room");
    if (!response.ok) throw new Error("room failed");
    roomInfo = await response.json();
  } catch {
    app.innerHTML = `<main class="stage"><p class="error">Could not reach the SingSong server.</p></main>`;
    return;
  }
  room = roomInfo.room_code;
  state = roomInfo.state;
  applyTheme(roomInfo.theme);
  mountVersionWidget($("#version-widget"), { current: roomInfo.server_version });
  $("#join-hint").innerHTML = joinHintMarkup(roomInfo.guest_url);
  popup.setDevices(roomInfo.mic_device_ids || []);
  renderMixPanel();
  applyMix();
  // Microphones start only from the session gate, so a native loopback left behind by a
  // previous page load is stale.
  void popup.stopNativeMonitor();
  setupNeeded = Boolean(roomInfo.setup_needed);
  applySetupNeeded();
  renderMicPill();
  syncCast(roomInfo.cast_app_id);
  const events = new EventSource(`/api/events?room=${encodeURIComponent(room)}`);
  events.addEventListener("state", (event) => {
    const data = JSON.parse(event.data);
    applyState(data);
    handleTransport(data.transport);
  });
  render();
  window.setInterval(pollSetupNeeded, 5000);
  // Seeds the header remote-processing pill with the saved server and its connection probe.
  void popup.loadSetup();
}

document.addEventListener("visibilitychange", () => {
  if (sessionStarted && document.visibilityState === "visible") {
    requestWakeLock();
  }
});

window.addEventListener("pagehide", () => {
  void popup.stopNativeMonitor();
});

boot();
