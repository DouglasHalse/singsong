import test from "node:test";
import assert from "node:assert/strict";

// Minimal DOM for host-timeline.js: the timeline nodes the mounter looks up, driven by emit()
// for pointer/keyboard input and a manual animation-frame queue.
class FakeClassList {
  constructor(names = []) {
    this.names = new Set(names);
  }
  add(...names) {
    for (const name of names) this.names.add(name);
  }
  remove(...names) {
    for (const name of names) this.names.delete(name);
  }
  contains(name) {
    return this.names.has(name);
  }
  toggle(name, force) {
    if (force === undefined) {
      if (this.names.has(name)) this.names.delete(name);
      else this.names.add(name);
    } else if (force) {
      this.names.add(name);
    } else {
      this.names.delete(name);
    }
  }
}

class FakeElement {
  constructor({ classes = [], dataset = {}, offsetWidth = 0 } = {}) {
    this.classList = new FakeClassList(classes);
    this.dataset = dataset;
    this.style = { left: "", width: "" };
    this.attrs = {};
    this.hidden = false;
    this.textContent = "";
    this.offsetWidth = offsetWidth;
    this.isConnected = true;
    this.rect = { left: 0, top: 0, width: 1000, height: 30, right: 1000, bottom: 30 };
    this._listeners = {};
  }
  addEventListener(type, fn) {
    (this._listeners[type] ||= []).push(fn);
  }
  emit(type, event = {}) {
    const evt = {
      type,
      defaultPrevented: false,
      preventDefault() {
        evt.defaultPrevented = true;
      },
      ...event,
    };
    for (const fn of this._listeners[type] || []) fn(evt);
    return evt;
  }
  setAttribute(name, value) {
    this.attrs[name] = String(value);
  }
  getAttribute(name) {
    return name in this.attrs ? this.attrs[name] : null;
  }
  getBoundingClientRect() {
    return this.rect;
  }
  setPointerCapture() {}
  releasePointerCapture() {}
}

let frames = [];
globalThis.requestAnimationFrame = (fn) => {
  frames.push(fn);
  return frames.length;
};
function runFrame() {
  const pending = frames;
  frames = [];
  for (const fn of pending) fn(0);
}

const { fmtTime, mountHostTimeline, nearestTickIndex, tickIndexAt } = await import(
  "../../singsong/web/static/js/host-timeline.js"
);

function makeTimeline({ ticks = [] } = {}) {
  const tickEls = ticks.map(
    (tick) => new FakeElement({ dataset: { start: String(tick.start), text: tick.text } }),
  );
  const bar = new FakeElement();
  const parts = {
    ".tl-bar": bar,
    ".tl-fill": new FakeElement(),
    ".tl-knob": new FakeElement(),
    ".tl-hover": new FakeElement(),
    ".tl-card": new FakeElement({ offsetWidth: 200 }),
    ".tl-card-time": new FakeElement(),
    ".tl-card-line": new FakeElement(),
  };
  const root = new FakeElement({ classes: ["tl", "tl-rail"] });
  root.querySelector = (selector) => parts[selector] || null;
  root.querySelectorAll = (selector) => (selector === ".tl-tick" ? tickEls : []);
  const container = { querySelector: (selector) => (selector === "#timeline" ? root : null) };
  return { container, root, bar, parts, tickEls };
}

function mountTimeline(options = {}) {
  const dom = makeTimeline(options);
  const calls = { scrub: [], seek: [], onSeek: 0 };
  const clock = { position: 0, duration: 200, songDuration: 200, shift: 0 };
  const player = {
    item: { id: "song-1" },
    durationSec: () => clock.duration,
    positionSec: () => clock.position,
    scrub(sec) {
      calls.scrub.push(sec);
    },
    seek(sec) {
      calls.seek.push(sec);
    },
  };
  const timeline = mountHostTimeline(dom.container, {
    player,
    getNow: () => ({ duration_sec: clock.songDuration, shift_sec: clock.shift }),
    onSeek: () => {
      calls.onSeek += 1;
    },
  });
  timeline.refresh();
  return { ...dom, timeline, player, clock, calls };
}

const THREE_TICKS = [
  { start: 10, text: "One" },
  { start: 50, text: "Two" },
  { start: 120, text: "Three" },
];

test("fmtTime formats whole seconds as minutes and seconds", () => {
  assert.equal(fmtTime(0), "0:00");
  assert.equal(fmtTime(9.9), "0:09");
  assert.equal(fmtTime(60), "1:00");
  assert.equal(fmtTime(199.99), "3:19");
  assert.equal(fmtTime(-5), "0:00");
  assert.equal(fmtTime(Number.NaN), "0:00");
});

test("tickIndexAt and nearestTickIndex pick the line at or nearest a time", () => {
  const ticks = [{ start: 10 }, { start: 50 }, { start: 120 }];
  assert.equal(tickIndexAt(ticks, 0), -1);
  assert.equal(tickIndexAt(ticks, 10), 0);
  assert.equal(tickIndexAt(ticks, 49.9), 0);
  assert.equal(tickIndexAt(ticks, 50), 1);
  assert.equal(tickIndexAt(ticks, 500), 2);
  assert.equal(tickIndexAt([], 5), -1);
  assert.equal(nearestTickIndex(ticks, 12), 0);
  assert.equal(nearestTickIndex(ticks, 31), 1);
  assert.equal(nearestTickIndex(ticks, 500), 2);
});

test("lays lyric ticks out against the player duration and the alignment shift", () => {
  const tl = mountTimeline({ ticks: THREE_TICKS });
  runFrame();
  assert.equal(tl.tickEls[0].style.left, "5.000%");
  assert.equal(tl.tickEls[1].style.left, "25.000%");
  assert.equal(tl.tickEls[2].style.left, "60.000%");
  assert.equal(tl.tickEls.some((el) => el.hidden), false);
  assert.equal(tl.bar.getAttribute("aria-valuemax"), "200");
  assert.equal(tl.parts[".tl-fill"].style.width, "0.000%");

  // An instrumental alignment shifts the lyric clock against the media clock.
  tl.clock.shift = 20;
  runFrame();
  assert.equal(tl.tickEls[0].style.left, "15.000%");
  assert.equal(tl.tickEls[2].style.left, "70.000%");

  // Ticks shifted before the start of the media are hidden.
  tl.clock.shift = -25;
  runFrame();
  assert.equal(tl.tickEls[0].hidden, true);
  assert.equal(tl.tickEls[1].hidden, false);
  assert.equal(tl.tickEls[1].style.left, "12.500%");

  // The playing media's duration wins over the queued song's duration.
  tl.clock.shift = 0;
  tl.clock.duration = 250;
  runFrame();
  assert.equal(tl.tickEls[1].style.left, "20.000%");
  assert.equal(tl.bar.getAttribute("aria-valuemax"), "250");
});

test("paints fill, knob, lit ticks and slider values from the player position", () => {
  const tl = mountTimeline({ ticks: THREE_TICKS });
  runFrame();
  tl.clock.position = 60;
  runFrame();
  assert.equal(tl.parts[".tl-fill"].style.width, "30.000%");
  assert.equal(tl.parts[".tl-knob"].style.left, "30.000%");
  assert.equal(tl.bar.getAttribute("aria-valuenow"), "60");
  assert.equal(tl.bar.getAttribute("aria-valuetext"), "1:00 of 3:20");
  assert.deepEqual(tl.tickEls.map((el) => el.classList.contains("on")), [true, true, false]);
  assert.deepEqual(tl.tickEls.map((el) => el.classList.contains("cur")), [false, true, false]);

  tl.clock.position = 400;
  runFrame();
  assert.equal(tl.parts[".tl-fill"].style.width, "100.000%");
  assert.equal(tl.bar.getAttribute("aria-valuenow"), "200");
  assert.equal(tl.bar.getAttribute("aria-valuetext"), "3:20 of 3:20");
  assert.deepEqual(tl.tickEls.map((el) => el.classList.contains("cur")), [false, false, true]);
});

test("hovering previews the lyric line and emphasises the nearest tick", () => {
  const tl = mountTimeline({ ticks: THREE_TICKS });
  runFrame();
  tl.bar.emit("pointerenter", { clientX: 260 }); // 26 % of 200 s = 52 s
  assert.equal(tl.root.classList.contains("is-hot"), true);
  assert.equal(tl.parts[".tl-hover"].style.left, "26.000%");
  assert.equal(tl.parts[".tl-card-time"].textContent, "0:50");
  assert.equal(tl.parts[".tl-card-line"].textContent, "Two");
  assert.equal(tl.parts[".tl-card-line"].hidden, false);
  assert.equal(tl.parts[".tl-card"].classList.contains("is-empty"), false);
  assert.deepEqual(tl.tickEls.map((el) => el.classList.contains("near")), [false, true, false]);

  // Before the first line the card says Intro, clamped inside the rail at the left end.
  tl.bar.emit("pointermove", { clientX: 5 });
  assert.equal(tl.parts[".tl-card-time"].textContent, "0:00");
  assert.equal(tl.parts[".tl-card-line"].textContent, "Intro");
  assert.equal(tl.parts[".tl-card"].classList.contains("is-empty"), true);
  assert.equal(tl.parts[".tl-card"].style.left, "102.0px");
  assert.deepEqual(tl.tickEls.map((el) => el.classList.contains("near")), [true, false, false]);

  // And clamps at the right end.
  tl.bar.emit("pointermove", { clientX: 990 });
  assert.equal(tl.parts[".tl-card-time"].textContent, "2:00");
  assert.equal(tl.parts[".tl-card-line"].textContent, "Three");
  assert.equal(tl.parts[".tl-card"].style.left, "898.0px");
  assert.deepEqual(tl.tickEls.map((el) => el.classList.contains("near")), [false, false, true]);

  tl.bar.emit("pointerleave");
  assert.equal(tl.root.classList.contains("is-hot"), false);
  assert.equal(tl.tickEls.some((el) => el.classList.contains("near")), false);
});

test("untimed lyrics keep the seek rail and show only the hover time", () => {
  const tl = mountTimeline({ ticks: [] });
  runFrame();
  tl.bar.emit("pointerenter", { clientX: 250 });
  assert.equal(tl.parts[".tl-card-time"].textContent, "0:50");
  assert.equal(tl.parts[".tl-card-line"].hidden, true);
  assert.equal(tl.parts[".tl-card"].classList.contains("is-empty"), true);
  tl.clock.position = 100;
  runFrame();
  assert.equal(tl.parts[".tl-fill"].style.width, "50.000%");
  assert.equal(tl.bar.getAttribute("aria-valuetext"), "1:40 of 3:20");
});

test("dragging scrubs through the player preview clock and commits one seek on release", () => {
  const tl = mountTimeline({ ticks: THREE_TICKS });
  runFrame();
  tl.bar.emit("pointerdown", { clientX: 600, clientY: 15, button: 0, pointerId: 7 });
  assert.equal(tl.root.classList.contains("is-drag"), true);
  assert.equal(tl.root.classList.contains("is-hot"), true);
  assert.deepEqual(tl.calls.scrub, [120]);
  assert.deepEqual(tl.calls.seek, []);
  assert.equal(tl.parts[".tl-fill"].style.width, "60.000%");
  assert.equal(tl.parts[".tl-knob"].style.left, "60.000%");
  assert.equal(tl.parts[".tl-card-time"].textContent, "2:00");
  assert.equal(tl.parts[".tl-card-line"].textContent, "Three");
  assert.equal(tl.tickEls.some((el) => el.classList.contains("near")), false);

  tl.bar.emit("pointermove", { clientX: 300, clientY: 15, pointerId: 7 });
  assert.deepEqual(tl.calls.scrub, [120, 60]);
  assert.equal(tl.parts[".tl-card-line"].textContent, "Two");
  assert.equal(tl.parts[".tl-card-time"].textContent, "0:50");

  // The frame loop leaves the lyric view to the drag while the media position is stale.
  tl.clock.position = 12;
  runFrame();
  assert.equal(tl.parts[".tl-fill"].style.width, "30.000%");

  tl.bar.emit("pointerup", { clientX: 300, clientY: 15, pointerId: 7 });
  assert.deepEqual(tl.calls.seek, [60]);
  assert.equal(tl.calls.onSeek, 1);
  assert.equal(tl.root.classList.contains("is-drag"), false);
  assert.equal(tl.root.classList.contains("is-hot"), true); // pointer still over the bar
  assert.equal(tl.parts[".tl-hover"].style.left, "30.000%");

  // Releasing outside the bar drops the hover state; a cancel still commits the drag position.
  tl.bar.emit("pointerdown", { clientX: 900, clientY: 15, button: 0, pointerId: 8 });
  tl.bar.emit("pointerup", { clientX: 900, clientY: 90, pointerId: 8 });
  assert.deepEqual(tl.calls.seek, [60, 180]);
  assert.equal(tl.root.classList.contains("is-hot"), false);
  tl.bar.emit("pointerdown", { clientX: 700, clientY: 15, button: 0, pointerId: 9 });
  tl.bar.emit("pointercancel", { clientX: 0, clientY: 0, pointerId: 9 });
  assert.deepEqual(tl.calls.seek, [60, 180, 140]);
  assert.equal(tl.root.classList.contains("is-drag"), false);

  // Secondary buttons and songs without a loaded player never start a drag.
  tl.bar.emit("pointerdown", { clientX: 500, clientY: 15, button: 2, pointerId: 10 });
  assert.equal(tl.root.classList.contains("is-drag"), false);
  tl.player.item = null;
  tl.bar.emit("pointerdown", { clientX: 500, clientY: 15, button: 0, pointerId: 11 });
  assert.equal(tl.root.classList.contains("is-drag"), false);
  assert.deepEqual(tl.calls.scrub, [120, 60, 180, 140]);
});

test("keyboard steps the seek and Home/End jump to the ends", () => {
  const tl = mountTimeline({ ticks: [] });
  runFrame();
  tl.clock.position = 80;
  const first = tl.bar.emit("keydown", { key: "ArrowRight" });
  assert.equal(first.defaultPrevented, true);
  tl.bar.emit("keydown", { key: "ArrowLeft" });
  tl.bar.emit("keydown", { key: "ArrowDown" });
  tl.bar.emit("keydown", { key: "ArrowUp" });
  tl.bar.emit("keydown", { key: "PageUp" });
  tl.bar.emit("keydown", { key: "PageDown" });
  tl.bar.emit("keydown", { key: "Home" });
  tl.bar.emit("keydown", { key: "End" });
  assert.deepEqual(tl.calls.seek, [85, 75, 75, 85, 95, 65, 0, 199.95]);
  assert.equal(tl.calls.onSeek, 8);

  const other = tl.bar.emit("keydown", { key: "a" });
  assert.equal(other.defaultPrevented, false);
  assert.equal(tl.calls.seek.length, 8);

  tl.player.item = null;
  tl.bar.emit("keydown", { key: "ArrowRight" });
  assert.equal(tl.calls.seek.length, 8);
});

test("refresh re-reads the stage's timeline and survives a stage without one", () => {
  const tl = mountTimeline({ ticks: [{ start: 20, text: "First" }] });
  runFrame();
  assert.equal(tl.tickEls[0].style.left, "10.000%");

  // The next song rebuilds the stage: refresh() picks up the new bar, fill and ticks.
  const tickEls = [new FakeElement({ dataset: { start: "100", text: "Later" } })];
  const bar = new FakeElement();
  const fill = new FakeElement();
  const parts = {
    ".tl-bar": bar,
    ".tl-fill": fill,
    ".tl-knob": new FakeElement(),
    ".tl-hover": new FakeElement(),
    ".tl-card": new FakeElement({ offsetWidth: 120 }),
    ".tl-card-time": new FakeElement(),
    ".tl-card-line": new FakeElement(),
  };
  const root = new FakeElement({ classes: ["tl", "tl-rail"] });
  root.querySelector = (selector) => parts[selector] || null;
  root.querySelectorAll = (selector) => (selector === ".tl-tick" ? tickEls : []);
  tl.container.querySelector = (selector) => (selector === "#timeline" ? root : null);
  tl.timeline.refresh();
  tl.clock.position = 50;
  runFrame();
  assert.equal(tickEls[0].style.left, "50.000%");
  assert.equal(fill.style.width, "25.000%");
  bar.emit("keydown", { key: "ArrowRight" });
  assert.deepEqual(tl.calls.seek, [55]);

  // Leaving the player stage removes the timeline; the loop stops painting (the fill keeps
  // the 55 s the keyboard step painted above).
  tl.container.querySelector = () => null;
  tl.timeline.refresh();
  tl.clock.position = 150;
  runFrame();
  assert.equal(fill.style.width, "27.500%");
});
