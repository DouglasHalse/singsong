// The host stage's lyrics timeline: a thin progress rail under the lyrics with a tick at each
// lyric line start. Hovering previews the nearest line; dragging scrubs the lyric view through
// the player's preview clock and commits one seek on release (YouTube seeks are slow and cancel
// each other when fired continuously).

const STEP_SEC = 5;
const COARSE_STEP_SEC = 15;

export function fmtTime(sec) {
  const value = Math.max(0, Math.floor((Number(sec) || 0) + 1e-6));
  return `${Math.floor(value / 60)}:${String(value % 60).padStart(2, "0")}`;
}

// Index of the last tick whose start is <= time, or -1 before the first line.
export function tickIndexAt(ticks, time) {
  let lo = 0;
  let hi = ticks.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (ticks[mid].start <= time) {
      ans = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return ans;
}

// Index of the tick whose start is closest to time.
export function nearestTickIndex(ticks, time) {
  let best = 0;
  for (let i = 1; i < ticks.length; i += 1) {
    if (Math.abs(ticks[i].start - time) < Math.abs(ticks[best].start - time)) best = i;
  }
  return best;
}

export function mountHostTimeline(container, { player, getNow, onSeek = null }) {
  let root = null;
  let bar = null;
  let fill = null;
  let knob = null;
  let hoverDot = null;
  let card = null;
  let cardTime = null;
  let cardLine = null;
  let rawTicks = []; // { start (lyric clock), text, el }
  let ticks = []; // { start (media clock), text, el } laid out for the current duration
  let duration = 0;
  let shift = NaN;
  let laid = false;
  let activeTick = -2;
  let lastSec = -1;
  let lastDuration = -1;
  let dragging = false;
  let dragTime = 0;

  const clamp01 = (value) => Math.max(0, Math.min(1, value));
  const pct = (ratio) => `${(clamp01(ratio) * 100).toFixed(3)}%`;

  function ratioFromEvent(event) {
    const rect = bar.getBoundingClientRect();
    if (!rect.width) return 0;
    return clamp01((event.clientX - rect.left) / rect.width);
  }

  function clearNear() {
    ticks.forEach((tick) => tick.el.classList.remove("near"));
  }

  function mediaDuration() {
    const playerDuration = Number(player?.durationSec?.()) || 0;
    if (playerDuration > 0) return playerDuration;
    const songDuration = Number(getNow()?.duration_sec) || 0;
    return songDuration > 0 ? songDuration : 0;
  }

  // Ticks are timed in the lyric document's clock; media time adds the shift_sec the player
  // subtracts when painting lyrics (instrumental videos can be offset from the original).
  function layoutTicks() {
    ticks = [];
    const shiftSec = Number.isFinite(shift) ? shift : 0;
    for (const raw of rawTicks) {
      const start = raw.start + shiftSec;
      const inside = duration > 0 && start >= 0 && start <= duration;
      raw.el.hidden = !inside;
      if (!inside) continue;
      raw.el.style.left = pct(start / duration);
      ticks.push({ start, text: raw.text, el: raw.el });
    }
    activeTick = -2;
  }

  function paintAt(position) {
    if (!(duration > 0) || !bar) return;
    const clamped = Math.max(0, Math.min(position, duration));
    const ratio = clamped / duration;
    fill.style.width = pct(ratio);
    knob.style.left = pct(ratio);
    const second = Math.round(clamped);
    if (second !== lastSec || duration !== lastDuration) {
      lastSec = second;
      lastDuration = duration;
      bar.setAttribute("aria-valuenow", String(second));
      bar.setAttribute("aria-valuemax", String(Math.round(duration)));
      bar.setAttribute("aria-valuetext", `${fmtTime(clamped)} of ${fmtTime(duration)}`);
    }
    const idx = tickIndexAt(ticks, clamped);
    if (idx !== activeTick) {
      activeTick = idx;
      for (let i = 0; i < ticks.length; i += 1) {
        ticks[i].el.classList.toggle("on", i <= idx);
        ticks[i].el.classList.toggle("cur", i === idx);
      }
    }
  }

  function cardFor(time) {
    const idx = tickIndexAt(ticks, time);
    if (idx >= 0) return { time: fmtTime(ticks[idx].start), text: ticks[idx].text, empty: false };
    if (ticks.length === 0) return { time: fmtTime(time), text: "", empty: true };
    return { time: "0:00", text: "Intro", empty: true };
  }

  function showCard(time, ratio) {
    if (!card || !bar) return;
    const info = cardFor(time);
    card.classList.toggle("is-empty", info.empty);
    cardTime.textContent = info.time;
    cardLine.textContent = info.text;
    cardLine.hidden = !info.text;
    const width = bar.getBoundingClientRect().width;
    const half = (card.offsetWidth || 0) / 2;
    const left = width > 0 ? Math.max(half + 2, Math.min(width - half - 2, ratio * width)) : 0;
    card.style.left = `${left.toFixed(1)}px`;
  }

  function updateHover(event) {
    if (!(duration > 0)) return;
    const ratio = ratioFromEvent(event);
    const time = ratio * duration;
    if (hoverDot) hoverDot.style.left = pct(ratio);
    showCard(time, ratio);
    if (ticks.length) {
      const near = nearestTickIndex(ticks, time);
      ticks.forEach((tick, i) => tick.el.classList.toggle("near", i === near));
    }
  }

  function dragTo(ratio) {
    dragTime = clamp01(ratio) * duration;
    player.scrub(dragTime);
    showCard(dragTime, clamp01(ratio));
    paintAt(dragTime);
  }

  function seekTo(target) {
    if (!(duration > 0) || !player.item) return;
    const clamped = Math.max(0, Math.min(duration, target));
    player.seek(clamped);
    onSeek?.();
    paintAt(clamped);
  }

  function stepBy(delta) {
    if (!(duration > 0) || !player.item) return;
    seekTo(player.positionSec() + delta);
  }

  function startDrag(event) {
    if (event.button !== 0 || !(duration > 0) || !player.item) return;
    dragging = true;
    root.classList.add("is-drag");
    root.classList.add("is-hot");
    clearNear();
    try {
      bar.setPointerCapture(event.pointerId);
    } catch {}
    dragTo(ratioFromEvent(event));
    event.preventDefault();
  }

  function finishDrag(event) {
    if (!dragging) return;
    dragging = false;
    root.classList.remove("is-drag");
    try {
      bar.releasePointerCapture(event.pointerId);
    } catch {}
    if (player.item) {
      player.seek(dragTime);
      onSeek?.();
      paintAt(dragTime);
    }
    const rect = bar.getBoundingClientRect();
    const inside =
      event.type === "pointerup" &&
      event.clientX >= rect.left &&
      event.clientX <= rect.right &&
      event.clientY >= rect.top &&
      event.clientY <= rect.bottom;
    if (inside) {
      updateHover(event);
    } else {
      root.classList.remove("is-hot");
      clearNear();
    }
  }

  function bindBar() {
    bar.addEventListener("pointerenter", (event) => {
      if (dragging || !(duration > 0)) return;
      root.classList.add("is-hot");
      updateHover(event);
    });
    bar.addEventListener("pointermove", (event) => {
      if (dragging) {
        dragTo(ratioFromEvent(event));
        return;
      }
      if (!(duration > 0)) return;
      root.classList.add("is-hot");
      updateHover(event);
    });
    bar.addEventListener("pointerleave", () => {
      if (dragging) return;
      root.classList.remove("is-hot");
      if (hoverDot) hoverDot.style.left = "0%";
      clearNear();
    });
    bar.addEventListener("pointerdown", startDrag);
    bar.addEventListener("pointerup", finishDrag);
    bar.addEventListener("pointercancel", finishDrag);
    bar.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft" || event.key === "ArrowDown") stepBy(-STEP_SEC);
      else if (event.key === "ArrowRight" || event.key === "ArrowUp") stepBy(STEP_SEC);
      else if (event.key === "PageDown") stepBy(-COARSE_STEP_SEC);
      else if (event.key === "PageUp") stepBy(COARSE_STEP_SEC);
      else if (event.key === "Home") seekTo(0);
      else if (event.key === "End") seekTo(duration - 0.05);
      else return;
      event.preventDefault();
    });
  }

  // Reads the timeline the stage currently holds; the stage HTML is rebuilt per song/mode.
  function refresh() {
    const next = container.querySelector("#timeline");
    if (next === root) return;
    root = next;
    bar = fill = knob = hoverDot = card = cardTime = cardLine = null;
    rawTicks = [];
    ticks = [];
    duration = 0;
    shift = NaN;
    laid = false;
    activeTick = -2;
    lastSec = -1;
    dragging = false;
    if (!root) return;
    bar = root.querySelector(".tl-bar");
    fill = root.querySelector(".tl-fill");
    knob = root.querySelector(".tl-knob");
    hoverDot = root.querySelector(".tl-hover");
    card = root.querySelector(".tl-card");
    cardTime = root.querySelector(".tl-card-time");
    cardLine = root.querySelector(".tl-card-line");
    rawTicks = Array.from(root.querySelectorAll(".tl-tick"))
      .map((el) => ({ start: Number(el.dataset.start), text: el.dataset.text || "", el }))
      .filter((tick) => Number.isFinite(tick.start));
    bindBar();
  }

  function frame() {
    requestAnimationFrame(frame);
    if (!bar || !bar.isConnected || dragging) return;
    const now = getNow();
    if (!now) return;
    const nextDuration = mediaDuration();
    const nextShift = Number(now.shift_sec) || 0;
    if (!laid || nextDuration !== duration || nextShift !== shift) {
      duration = nextDuration;
      shift = nextShift;
      laid = true;
      layoutTicks();
    }
    if (!(duration > 0)) return;
    paintAt(player.positionSec());
  }

  requestAnimationFrame(frame);
  return { refresh };
}
