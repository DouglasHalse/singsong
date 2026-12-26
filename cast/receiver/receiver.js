import {
  DISPLAY_NAMESPACE,
  currentLineIndex,
  displayMarkup,
  isPlaybackStale,
  lyricsMarkup,
  structureKey,
} from "./display-core.js";

const app = document.getElementById("app");
let snapshot = null;
let clockOffsetMs = 0;
let lastKey = "";
let lastLine = -2;

function renderAll() {
  if (!snapshot) return;
  const hostNow = Date.now() + clockOffsetMs;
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
