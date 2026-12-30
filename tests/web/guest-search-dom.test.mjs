import test from "node:test";
import assert from "node:assert/strict";

// Minimal DOM for guest.js: selectors auto-create fake elements, so boot() and the render
// helpers run untouched while the test drives the search -> add-sheet -> queued flow.
class FakeElement {
  constructor(selector = "") {
    this.selector = selector;
    this.hidden = false;
    this.disabled = false;
    this.value = "";
    this.textContent = "";
    this.innerHTML = "";
    this.placeholder = "";
    this.src = "";
    this.scrollTop = 0;
    this.dataset = {};
    this.style = { setProperty() {}, transform: "" };
    this._listeners = {};
    this._classes = new Set();
    this.classList = {
      toggle: (name, force) => {
        const on = force === undefined ? !this._classes.has(name) : Boolean(force);
        if (on) this._classes.add(name);
        else this._classes.delete(name);
        return on;
      },
      add: (name) => this._classes.add(name),
      remove: (name) => this._classes.delete(name),
      contains: (name) => this._classes.has(name),
    };
  }
  addEventListener(type, fn) {
    (this._listeners[type] ||= []).push(fn);
  }
  emit(type, event = {}) {
    for (const fn of this._listeners[type] || []) fn(event);
  }
  setAttribute() {}
  focus() {}
  select() {}
  append() {}
  querySelector() {
    return null;
  }
  querySelectorAll() {
    return [];
  }
}

let elements = new Map();
const el = (selector) => {
  if (!elements.has(selector)) elements.set(selector, new FakeElement(selector));
  return elements.get(selector);
};

// The toast (3.2 s) and search (15 s) timers would hold the test process open; only short
// waits (the tick loop) run for real.
const realSetTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms, ...args) =>
  ms >= 3000 ? { long: true, ms } : realSetTimeout(fn, ms, ...args);

const eventSources = [];
class FakeEventSource {
  constructor(url) {
    this.url = url;
    this.listeners = {};
    this.closed = false;
    eventSources.push(this);
  }
  addEventListener(type, fn) {
    (this.listeners[type] ||= []).push(fn);
  }
  emit(type, event = {}) {
    for (const fn of this.listeners[type] || []) fn(event);
  }
  close() {
    this.closed = true;
  }
}

function installGlobals() {
  elements = new Map();
  eventSources.length = 0;
  globalThis.location = { search: "?room=K7QP", origin: "http://192.168.0.5:8765" };
  globalThis.document = {
    visibilityState: "visible",
    querySelector: (selector) => el(selector),
    querySelectorAll: () => [],
    createElement: () => new FakeElement(),
    addEventListener() {},
  };
  globalThis.window = { addEventListener() {} };
  globalThis.EventSource = FakeEventSource;
  const store = new Map([
    ["singsong:name", "Alex"],
    ["singsong:name-asked", "1"],
    ["singsong:device", "dev-1"],
  ]);
  globalThis.localStorage = {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => store.set(key, String(value)),
  };
}

const RESULT = {
  video_id: "dQw4w9WgXcQ",
  title: "Never Gonna Give You Up",
  channel: "Rick Astley",
  duration_sec: 213,
  thumbnail_url: "https://i.ytimg.com/vi/dQw4w9WgXcQ/hq.jpg",
  kind: "song",
};
const QUEUED = {
  id: "s9",
  video_id: "dQw4w9WgXcQ",
  title: "Never Gonna Give You Up",
  artist: "Rick Astley",
  singer: "Alex",
  duration_sec: 213,
  thumbnail_url: "https://i.ytimg.com/vi/dQw4w9WgXcQ/hq.jpg",
  kind: "song",
  phase: "queued",
};

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
async function waitFor(predicate, tries = 100) {
  for (let i = 0; i < tries; i += 1) {
    if (predicate()) return true;
    await tick();
  }
  return false;
}

async function loadGuest(tag, routes) {
  installGlobals();
  const calls = [];
  globalThis.fetch = async (url, options = {}) => {
    const path = String(url).split("?")[0];
    calls.push({
      path,
      method: options.method || "GET",
      body: options.body ? JSON.parse(options.body) : null,
    });
    const route = routes[path];
    if (!route) throw new Error(`unexpected fetch: ${url}`);
    return {
      ok: route.ok ?? true,
      status: route.status ?? 200,
      json: async () => route.body ?? {},
    };
  };
  await import(new URL(`../../singsong/web/static/js/guest.js?case=${tag}`, import.meta.url).href);
  return calls;
}

async function searchToAddSheet() {
  el("#open-search").emit("click");
  assert.equal(el("#search-overlay").hidden, false);
  el("#search-input").value = "never gonna";
  el("#search-form").emit("submit", { preventDefault() {} });
  assert.ok(await waitFor(() => el("#search-results").innerHTML.includes(RESULT.video_id)));
  el("#search-results").emit("click", {
    target: {
      closest: (selector) => (selector === "[data-result]" ? { dataset: { result: RESULT.video_id } } : null),
    },
  });
  assert.equal(el("#confirm-sheet").hidden, false);
  el("#confirm-artist").value = "Rick Astley";
  el("#confirm-title").value = "Never Gonna Give You Up";
}

test("queueing a song closes the guest search overlay and returns to the queue", async () => {
  const calls = await loadGuest("success", {
    "/api/search": { body: { results: [RESULT] } },
    "/api/queue": { body: { now_playing: null, queue: [QUEUED] } },
  });
  await searchToAddSheet();

  el("#confirm-sheet").emit("submit", { preventDefault() {} });
  assert.ok(await waitFor(() => el("#guest-toast").textContent.startsWith("Added ")));

  assert.equal(el("#search-overlay").hidden, true);
  assert.equal(el("#confirm-sheet").hidden, true);
  assert.equal(el("#scrim").hidden, true);
  assert.equal(el("#search-results").innerHTML, "");
  assert.equal(el("#guest-toast").hidden, false);
  assert.equal(el("#guest-toast").textContent, "Added Never Gonna Give You Up — preparing it now");
  assert.match(el("#queue-list").innerHTML, /Never Gonna Give You Up/);

  const queuePost = calls.find((call) => call.path === "/api/queue");
  assert.equal(queuePost.method, "POST");
  assert.equal(queuePost.body.song.video_id, RESULT.video_id);
  assert.equal(queuePost.body.song.kind, "song");
});

test("a failed add keeps the guest search overlay and add sheet open", async () => {
  await loadGuest("failure", {
    "/api/search": { body: { results: [RESULT] } },
    "/api/queue": { ok: false, status: 500, body: { detail: "Room is full." } },
  });
  await searchToAddSheet();

  el("#confirm-sheet").emit("submit", { preventDefault() {} });
  assert.ok(await waitFor(() => el("#guest-toast").textContent === "Room is full."));

  assert.equal(el("#search-overlay").hidden, false);
  assert.equal(el("#confirm-sheet").hidden, false);
  assert.equal(el("#confirm-add").disabled, false);
  assert.match(el("#search-results").innerHTML, new RegExp(RESULT.video_id));
});

test("the phone page covers itself with the Reconnecting overlay while the stream is down", async () => {
  await loadGuest("reconnect", {});
  const source = eventSources[0];
  const overlay = el("#reconnect-overlay");
  overlay.hidden = true;
  const pause = (ms) => new Promise((resolve) => realSetTimeout(resolve, ms));

  source.emit("open");
  assert.equal(overlay.hidden, true);
  await pause(750);
  assert.equal(overlay.hidden, true);

  source.emit("error");
  await pause(50);
  assert.equal(overlay.hidden, true); // still inside the grace window
  await pause(700);
  assert.equal(overlay.hidden, false);

  source.emit("state", {
    data: JSON.stringify({ room_code: "K7QP", revision: 1, now_playing: null, queue: [], history: [] }),
  });
  assert.equal(overlay.hidden, true);

  source.emit("error");
  await pause(750);
  assert.equal(overlay.hidden, false);

  source.emit("open");
  assert.equal(overlay.hidden, true);
});
