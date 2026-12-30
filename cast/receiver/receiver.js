import {
  DISPLAY_NAMESPACE,
  createDisplaySurface,
  positionLyricsView,
  setupMarquees,
  setupPeekLines,
} from "./display-core.js";

const app = document.getElementById("app");
let snapshot = null;
let clockOffsetMs = 0;
const surface = createDisplaySurface(app);

function renderAll() {
  if (!snapshot) return;
  surface.draw(snapshot, Date.now() + clockOffsetMs);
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
