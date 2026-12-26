import { esc, itemStatus, PHASE_LABEL, setupMarquees } from "./shared.js";
import { nowCardMarkup, playerHeadMarkup } from "./host-view.js";
import { HostPlayer } from "./player.js";
import { MicPanel } from "./mic-panel.js";
import { CastSender } from "./cast-sender.js";

const $ = (selector) => document.querySelector(selector);
const app = $("#app");

let roomInfo = null;
let room = "";
let state = null;
let renderedStageKey = "";
let renderedHeadKey = "";
let renderedNowCardKey = "";
let forcedPlayFor = null;
let advancing = false;
let fallingBack = false;
let sessionStarted = false;
let toastTimer = 0;
let playbackTimer = 0;
let castSender = null;
let wakeLock = null;

app.innerHTML = `
  <div class="host-shell">
    <header class="host-top">
      <div class="brand">SingSong <span class="room-chip" id="room-chip"></span></div>
      <div class="join-hint" id="join-hint"></div>
      <div class="top-actions">
        <span class="mic-pill off" id="mic-pill" hidden><i></i><span id="mic-pill-text"></span></span>
        <button class="btn ghost" id="host-pause" hidden>Pause / Resume</button>
        <button class="btn ghost" id="host-skip" hidden>Skip</button>
        <button class="btn ghost" id="cast-open" hidden>Cast display</button>
        <a class="btn ghost" href="/start?edit=1" target="_blank" rel="noopener">Setup</a>
        <button class="btn ghost hi" id="mic-open">Microphones</button>
      </div>
    </header>
    <main class="stage" id="stage"></main>
    <aside class="side">
      <div class="video-frame hidden" id="video-frame"><div id="yt-player"></div></div>
      <audio id="local-audio" preload="auto" hidden></audio>
      <div class="now-card" id="now-card" hidden></div>
    </aside>
    <section class="queue-rail" id="queue-rail"></section>
  </div>
  <div class="session-gate" id="session-gate">
    <div class="gate-card">
      <div class="eyebrow">SingSong host</div>
      <h2>Start the party</h2>
      <p class="muted">One click unlocks audio playback and starts the saved microphones for this session.</p>
      <button class="btn primary" id="session-start">Enable sound &amp; microphones</button>
    </div>
  </div>
  <div class="drawer" id="mic-drawer" hidden></div>
  <div class="toast" id="toast" hidden></div>`;

const micPanel = new MicPanel($("#mic-drawer"), { onStateChange: renderMicPill });
const player = new HostPlayer({
  onEnded: () => advance(),
  onInstrumentalError: () => fallbackToOriginal(),
  onFatalError: (message) => {
    showToast(message);
    advance();
  },
});

$("#stage").addEventListener("click", (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  if (button.dataset.action === "skip") advance();
  if (button.dataset.action === "use-original") fallbackToOriginal();
  if (button.dataset.action === "play-anyway") {
    forcedPlayFor = state?.now_playing?.id ?? null;
    renderedStageKey = "";
    render();
  }
});
$("#now-card").addEventListener("click", (event) => {
  if (event.target.closest("[data-action='use-original']")) fallbackToOriginal();
});
$("#host-skip").addEventListener("click", () => advance());
$("#host-pause").addEventListener("click", () => {
  player.togglePause();
  window.setTimeout(reportPlayback, 200);
});
$("#mic-open").addEventListener("click", () => micPanel.open());
$("#cast-open").addEventListener("click", async () => {
  if (!roomInfo?.cast_app_id) return;
  if (castSender?.connected) {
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
$("#session-start").addEventListener("click", startSession);

function startSession() {
  if (sessionStarted) return;
  sessionStarted = true;
  $("#session-gate").hidden = true;
  render();
  micPanel.enable().then((ok) => {
    if (!ok) showToast("Microphones need attention — open Microphones.");
  });
  reportPlayback();
  window.clearInterval(playbackTimer);
  playbackTimer = window.setInterval(() => {
    if (sessionStarted) reportPlayback();
  }, 1000);
  requestWakeLock();
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.hidden = true;
  }, 3500);
}

async function reportPlayback() {
  const now = state?.now_playing;
  if (!room || !now) return;
  const playback = player.playbackState();
  try {
    const response = await fetch(`/api/host/playback?room=${encodeURIComponent(room)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        song_id: now.id,
        playing: sessionStarted && playback.playing,
        position_sec: sessionStarted ? playback.positionSec : 0,
      }),
    });
    if (response.ok) await pushCastDisplay();
  } catch {}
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

function renderMicPill() {
  const pill = $("#mic-pill");
  const count = Math.min((roomInfo?.mic_device_ids || []).filter(Boolean).length, 2);
  pill.hidden = !roomInfo || count === 0;
  pill.classList.toggle("off", !micPanel.active);
  const label = count === 2 ? "Mics 1 + 2" : "Mic 1";
  $("#mic-pill-text").textContent = micPanel.active ? `${label} live` : label;
}

function renderQueue() {
  const rail = $("#queue-rail");
  const now = state?.now_playing;
  const waiting = state?.queue || [];
  const items = now ? [now, ...waiting] : waiting;
  if (items.length === 0) {
    rail.innerHTML = `<div class="q-empty">Queue is empty — scan the QR code to add songs.</div>`;
    return;
  }
  rail.innerHTML = items
    .map((item, index) => {
      const meta = itemStatus(item);
      const active = Boolean(now) && item.id === now.id;
      return `<article class="q-card ${meta.cls}${active ? " active" : ""}">
        <div class="q-index">${index + 1}</div>
        <div class="q-main"><div class="q-title"><span class="marquee-text">${esc(item.title)}</span></div><div class="q-artist"><span class="marquee-text">${esc(item.artist)}</span></div></div>
        <div class="q-tags">${active ? `<span class="q-now">Now</span>` : ""}<div class="q-badge badge ${meta.cls}">${esc(meta.short)}</div></div>
      </article>`;
    })
    .join("");
  setupMarquees(rail);
  document.fonts?.ready?.then(() => {
    if (rail.isConnected) setupMarquees(rail);
  });
}

window.addEventListener("resize", () => {
  const rail = $("#queue-rail");
  if (rail) setupMarquees(rail);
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
    <h1 class="prep-title">${esc(now.title)}</h1>
    <div class="prep-artist">${esc(now.artist)}</div>
    <div class="prep-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><span id="prep-bar-fill" style="width:${pct}%"></span></div>
    <div class="prep-phase" id="prep-phase">${esc(PHASE_LABEL[now.phase] || now.phase)} · ${pct}%</div>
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
  if (phase) phase.textContent = `${PHASE_LABEL[now.phase] || now.phase} · ${pct}%`;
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
  </section>`;
}

function playerStateKey(now) {
  return `${now.id}:${now.tier}:${now.playback}:${now.instrumental_video_id}`;
}

function renderNowCard(now) {
  const key = playerStateKey(now);
  if (key === renderedNowCardKey) return;
  renderedNowCardKey = key;
  $("#now-card").innerHTML = nowCardMarkup(now);
}

function render() {
  if (!state) return;
  const now = state.now_playing;
  $("#room-chip").textContent = room;
  $("#host-skip").hidden = !now;
  renderQueue();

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

  if (mode !== "player") {
    $(".host-shell")?.classList.remove("is-playing");
    player.stop();
    $("#video-frame").classList.add("hidden");
    $("#now-card").hidden = true;
    $("#host-pause").hidden = true;
  } else {
    $(".host-shell")?.classList.add("is-playing");
    $("#video-frame").classList.remove("hidden");
    $("#now-card").hidden = false;
    $("#host-pause").hidden = false;
    renderNowCard(now);
  }

  if (stageKey !== renderedStageKey) {
    renderedStageKey = stageKey;
    renderedHeadKey = mode === "player" ? playerStateKey(now) : "";
    renderStage(mode, now);
  } else if (mode === "preparing") {
    updatePrepProgress(now);
  } else if (mode === "player") {
    // Tier/playback can change for the same song (fallback to original); refresh the header without rebuilding the stage.
    const headKey = playerStateKey(now);
    if (headKey !== renderedHeadKey) {
      renderedHeadKey = headKey;
      const head = $("#stage .player-head");
      if (head) head.innerHTML = playerHeadMarkup(now);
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
    state = await response.json();
    renderedStageKey = "";
    render();
    window.setTimeout(reportPlayback, 250);
  } catch {
    showToast("Could not advance the queue.");
  } finally {
    advancing = false;
  }
}

async function fallbackToOriginal() {
  if (fallingBack) return;
  fallingBack = true;
  try {
    const response = await fetch(
      `/api/host/fallback?room=${encodeURIComponent(room)}`,
      { method: "POST" },
    );
    if (!response.ok) throw new Error("fallback failed");
    state = await response.json();
    render();
    window.setTimeout(reportPlayback, 250);
  } catch {
    showToast("Could not switch to the original video.");
  } finally {
    fallingBack = false;
  }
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
  $("#join-hint").textContent = roomInfo.guest_url.replace(/^https?:\/\//, "");
  micPanel.setDevices(roomInfo.mic_device_ids || []);
  renderMicPill();
  if (roomInfo.cast_app_id) {
    castSender = new CastSender({
      onStateChange: (connected) => {
        $("#cast-open").textContent = connected ? "Stop casting" : "Cast display";
        if (connected) void pushCastDisplay();
      },
    });
    $("#cast-open").hidden = false;
    castSender.prepare(roomInfo.cast_app_id).catch(() => {});
  }
  const events = new EventSource(`/api/events?room=${encodeURIComponent(room)}`);
  events.addEventListener("state", (event) => {
    state = JSON.parse(event.data);
    render();
  });
  render();
}

document.addEventListener("visibilitychange", () => {
  if (sessionStarted && document.visibilityState === "visible") {
    requestWakeLock();
  }
});

boot();
