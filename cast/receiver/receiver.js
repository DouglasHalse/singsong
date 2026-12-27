import {
  DISPLAY_NAMESPACE,
  displayMarkup,
  isPlaybackStale,
  lyricFrame,
  positionLyricsView,
  setupMarquees,
  structureKey,
  updateLyricsView,
} from "./display-core.js";

const app = document.getElementById("app");
let snapshot = null;
let clockOffsetMs = 0;
let lastKey = "";
let lastLine = -2;
let lastWord = -2;

function renderAll() {
  if (!snapshot) return;
  const hostNow = Date.now() + clockOffsetMs;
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

const context = window.cast.framework.CastReceiverContext.getInstance();

context.addCustomMessageListener(DISPLAY_NAMESPACE, (event) => {
  let message;
  try {
    message = JSON.parse(event.data);
  } catch {
    return;
  }
  if (message.type === "state" && message.snapshot) {
    snapshot = message.snapshot;
    renderAll();
  } else if (message.type === "ping") {
    context.sendCustomMessage(DISPLAY_NAMESPACE, event.senderId, {
      type: "pong",
      id: message.id,
      host_ms: message.host_ms,
      receiver_ms: Date.now(),
    });
  } else if (message.type === "clock") {
    const offset = Number(message.offset_ms);
    if (Number.isFinite(offset)) clockOffsetMs = offset;
  }
});

const options = new window.cast.framework.CastReceiverOptions();
options.disableIdleTimeout = true;
context.start(options);
requestAnimationFrame(tick);
