import {
  displayMarkup,
  estimateServerOffset,
  isPlaybackStale,
  lyricFrame,
  positionLyricsView,
  setupMarquees,
  structureKey,
  updateLyricsView,
} from "../cast/display-core.js";

const app = document.getElementById("app");
const room = new URLSearchParams(location.search).get("room") || "";
let snapshot = null;
let serverOffsetMs = 0;
let lastKey = "";
let lastLine = -2;
let lastWord = -2;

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
  const frame = lyricFrame(snapshot, hostNow);
  const key = `${structureKey(snapshot)}|${stale}`;
  if (key !== lastKey) {
    lastKey = key;
    lastLine = frame.lineIdx;
    lastWord = frame.wordIdx;
    app.classList.remove("display-missing");
    app.innerHTML = displayMarkup(snapshot, frame.lineIdx, {
      stale,
      timeSec: frame.timeSec,
    });
    const box = document.getElementById("disp-lyrics");
    if (box) positionLyricsView(box, { animate: false });
    setupMarquees(app);
    document.fonts?.ready?.then(() => setupMarquees(app));
    return;
  }
  if (
    snapshot.mode === "player" &&
    (frame.lineIdx !== lastLine || frame.wordIdx !== lastWord)
  ) {
    const lineChanged = frame.lineIdx !== lastLine;
    lastLine = frame.lineIdx;
    lastWord = frame.wordIdx;
    const box = document.getElementById("disp-lyrics");
    if (box) {
      updateLyricsView(box, snapshot, frame.lineIdx, frame.timeSec, {
        animate: lineChanged,
      });
    }
  }
}

function tick() {
  requestAnimationFrame(tick);
  if (snapshot?.mode === "player") renderAll();
}

window.addEventListener("resize", () => {
  const box = document.getElementById("disp-lyrics");
  if (box) positionLyricsView(box, { animate: false });
  setupMarquees(app);
});

async function boot() {
  if (!room) {
    app.innerHTML = '<div class="display-status">Open /display?room=CODE from the host screen.</div>';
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
    app.innerHTML =
      '<div class="display-status">Could not load the SingSong display. Check the room code and that the host is running.</div>';
  }
}

boot();
