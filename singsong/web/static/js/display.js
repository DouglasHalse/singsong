import {
  currentLineIndex,
  displayMarkup,
  estimateServerOffset,
  isPlaybackStale,
  lyricsMarkup,
  structureKey,
} from "/cast-assets/display-core.js";

const app = document.getElementById("app");
const room = new URLSearchParams(location.search).get("room") || "";
let snapshot = null;
let serverOffsetMs = 0;
let lastKey = "";
let lastLine = -2;

async function syncClock() {
  const samples = [];
  for (let i = 0; i < 3; i += 1) {
    const t0 = Date.now();
    const response = await fetch("/api/time");
    const data = await response.json();
    samples.push({ t0, t1: Date.now(), serverMs: Number(data.now_ms) || 0 });
  }
  serverOffsetMs = estimateServerOffset(samples);
}

function renderAll() {
  if (!snapshot) return;
  const hostNow = Date.now() + serverOffsetMs;
  const stale = isPlaybackStale(snapshot, hostNow);
  const lineIdx = currentLineIndex(snapshot, hostNow);
  const key = `${structureKey(snapshot)}|${stale}`;
  if (key !== lastKey) {
    lastKey = key;
    lastLine = lineIdx;
    app.innerHTML = displayMarkup(snapshot, lineIdx, { stale });
    return;
  }
  if (snapshot.mode === "player" && lineIdx !== lastLine) {
    lastLine = lineIdx;
    const box = document.getElementById("disp-lyrics");
    if (box) box.innerHTML = lyricsMarkup(snapshot, lineIdx);
  }
}

function tick() {
  requestAnimationFrame(tick);
  if (snapshot?.mode === "player") renderAll();
}

async function boot() {
  if (!room) {
    app.textContent = "Open /display?room=CODE from the host screen.";
    return;
  }
  try {
    await syncClock();
    const response = await fetch(`/api/display?room=${encodeURIComponent(room)}`);
    if (!response.ok) throw new Error("Display unavailable");
    snapshot = await response.json();
    renderAll();
    const events = new EventSource(
      `/api/display/events?room=${encodeURIComponent(room)}`,
    );
    events.addEventListener("display", (event) => {
      snapshot = JSON.parse(event.data);
      renderAll();
    });
    requestAnimationFrame(tick);
  } catch {
    app.textContent =
      "Could not load the SingSong display. Check the room code and that the host is running.";
  }
}

boot();
