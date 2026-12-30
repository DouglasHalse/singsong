import {
  createDisplaySurface,
  estimateServerOffset,
  positionLyricsView,
  setupMarquees,
  setupPeekLines,
} from "../cast/display-core.js";

const app = document.getElementById("app");
const room = new URLSearchParams(location.search).get("room") || "";
let snapshot = null;
let serverOffsetMs = 0;
const surface = createDisplaySurface(app);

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
  surface.draw(snapshot, Date.now() + serverOffsetMs);
}

function tick() {
  requestAnimationFrame(tick);
  renderAll();
}

window.addEventListener("resize", () => {
  const box = document.getElementById("disp-lyrics");
  if (box) positionLyricsView(box, { animate: false });
  setupMarquees(app);
  setupPeekLines(app);
});

// A display that slept or sat on another screen re-anchors its clock when it comes back.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") {
    syncClock()
      .then(renderAll)
      .catch(() => {});
  }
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
