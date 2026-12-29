import test from "node:test";
import assert from "node:assert/strict";

// Minimal DOM for host-search.js: elements are looked up by id through the mount container,
// and listeners fire from emit(). Enough to drive the search -> result -> add -> queued flow.
class FakeElement {
  constructor(id = "") {
    this.id = id;
    this.hidden = false;
    this.disabled = false;
    this.checked = false;
    this.value = "";
    this.textContent = "";
    this.innerHTML = "";
    this.src = "";
    this.dataset = {};
    this._listeners = {};
  }
  addEventListener(type, fn) {
    (this._listeners[type] ||= []).push(fn);
  }
  emit(type, event = {}) {
    for (const fn of this._listeners[type] || []) fn(event);
  }
  focus() {}
}

let elements = new Map();
const el = (id) => {
  if (!elements.has(id)) elements.set(id, new FakeElement(id));
  return elements.get(id);
};

function freshDom() {
  elements = new Map();
  return {
    innerHTML: "",
    querySelector(selector) {
      const match = /^#([\w-]+)$/.exec(selector);
      return match ? el(match[1]) : null;
    },
  };
}

globalThis.document = { addEventListener() {} };
globalThis.localStorage = {
  _items: new Map(),
  getItem(key) {
    return this._items.has(key) ? this._items.get(key) : null;
  },
  setItem(key, value) {
    this._items.set(key, String(value));
  },
};

const RESULT = {
  video_id: "dQw4w9WgXcQ",
  title: "Never Gonna Give You Up",
  channel: "Rick Astley",
  duration_sec: 213,
  thumbnail_url: "https://i.ytimg.com/vi/dQw4w9WgXcQ/hq.jpg",
  kind: "song",
};

let routes = {};
let levelRequests = [];
globalThis.fetch = async (url, opts = {}) => {
  const path = String(url).split("?")[0];
  const handler = routes[path];
  if (!handler) throw new Error(`unexpected fetch: ${url}`);
  if (path === "/api/search/levels") levelRequests.push(JSON.parse(opts.body));
  const { ok = true, body = {} } = await handler();
  return { ok, json: async () => body };
};

const { mountHostSearch } = await import("../../singsong/web/static/js/host-search.js");

function mount({ queueResponse = { ok: true, body: { now_playing: null, queue: [] } } } = {}) {
  const container = freshDom();
  const state = { now_playing: null, queue: [] };
  const calls = { onState: [], toasts: [], toastTones: [] };
  routes = {
    "/api/search": async () => ({ body: { results: [RESULT] } }),
    "/api/queue": async () => queueResponse,
  };
  levelRequests = [];
  const api = mountHostSearch(container, {
    getRoom: () => "K7QP",
    getState: () => state,
    onState: (next) => calls.onState.push(next),
    showToast: (message, action, tone) => {
      calls.toasts.push(message);
      calls.toastTones.push(tone);
    },
  });
  return { api, calls };
}

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
async function waitFor(predicate, tries = 50) {
  for (let i = 0; i < tries; i += 1) {
    if (predicate()) return true;
    await tick();
  }
  return false;
}

async function searchToAddDialog() {
  el("host-search-input").value = "never gonna";
  el("host-search-form").emit("submit", { preventDefault() {} });
  assert.ok(await waitFor(() => el("host-search-results").innerHTML.includes(RESULT.video_id)));
  el("host-search-results").emit("click", {
    target: { closest: (selector) => (selector === "[data-result]" ? { dataset: { result: RESULT.video_id } } : null) },
  });
  assert.equal(el("host-add-dialog").hidden, false);
}

test("the search window closes once the song is queued", async () => {
  const { api, calls } = mount();
  api.open();
  assert.equal(el("host-search-dialog").hidden, false);
  await searchToAddDialog();

  el("host-add-artist").value = "Rick Astley";
  el("host-add-title").value = "Never Gonna Give You Up";
  el("host-add-singer").value = "";
  el("host-add-form").emit("submit", { preventDefault() {} });
  assert.ok(await waitFor(() => calls.onState.length === 1));

  assert.equal(el("host-search-dialog").hidden, true);
  assert.equal(el("host-add-dialog").hidden, true);
  assert.deepEqual(calls.toasts, ["Queued Never Gonna Give You Up"]);
  assert.deepEqual(calls.onState, [{ now_playing: null, queue: [] }]);
  api.sync();
});

test("a failed add leaves the search window and add dialog open", async () => {
  const { api, calls } = mount({
    queueResponse: { ok: false, body: { detail: "Room is full." } },
  });
  api.open();
  await searchToAddDialog();

  el("host-add-artist").value = "Rick Astley";
  el("host-add-title").value = "Never Gonna Give You Up";
  el("host-add-form").emit("submit", { preventDefault() {} });
  assert.ok(await waitFor(() => calls.toasts.length === 1));

  assert.equal(el("host-search-dialog").hidden, false);
  assert.equal(el("host-add-dialog").hidden, false);
  assert.equal(el("host-add-submit").disabled, false);
  assert.equal(el("host-add-submit").textContent, "Add to queue");
  assert.deepEqual(calls.toasts, ["Room is full."]);
  assert.equal(calls.onState.length, 0);
});

test("a video result still closes the search window after the notice is accepted", async () => {
  const { api, calls } = mount();
  routes["/api/search"] = async () => ({ body: { results: [{ ...RESULT, kind: "video" }] } });
  api.open();
  el("host-search-input").value = "never gonna";
  el("host-search-form").emit("submit", { preventDefault() {} });
  assert.ok(await waitFor(() => el("host-search-results").innerHTML.includes(RESULT.video_id)));
  el("host-search-results").emit("click", {
    target: { closest: (selector) => (selector === "[data-result]" ? { dataset: { result: RESULT.video_id } } : null) },
  });
  assert.equal(el("host-video-dialog").hidden, false);

  el("host-video-ack").checked = false;
  el("host-video-form").emit("submit", { preventDefault() {} });
  assert.equal(el("host-add-dialog").hidden, false);
  el("host-add-artist").value = "Rick Astley";
  el("host-add-title").value = "Never Gonna Give You Up";
  el("host-add-form").emit("submit", { preventDefault() {} });
  assert.ok(await waitFor(() => calls.onState.length === 1));
  assert.equal(el("host-search-dialog").hidden, true);
  assert.equal(el("host-add-dialog").hidden, true);
});

test("search rows show a lyrics level pill from the level probe", async () => {
  const { api } = mount();
  routes["/api/search/levels"] = async () => ({
    body: {
      levels: { [RESULT.video_id]: "word" },
      pending: [],
      rate_limited: false,
      retry_after: null,
    },
  });
  api.open();
  el("host-search-input").value = "never gonna";
  el("host-search-form").emit("submit", { preventDefault() {} });
  assert.ok(await waitFor(() => el("host-search-results").innerHTML.includes("Word sync")));
  assert.equal(levelRequests.length, 1);
  assert.equal(levelRequests[0].room, "K7QP");
  assert.deepEqual(levelRequests[0].rows, [
    {
      video_id: RESULT.video_id,
      artist: "Rick Astley",
      title: "Never Gonna Give You Up",
      duration_sec: 213,
    },
  ]);
  api.close();
});

test("a rate-limited level probe shows Not checked pills and a warning toast", async () => {
  const { api, calls } = mount();
  routes["/api/search/levels"] = async () => ({
    body: {
      levels: {},
      pending: [RESULT.video_id],
      rate_limited: true,
      retry_after: 20,
    },
  });
  api.open();
  el("host-search-input").value = "never gonna";
  el("host-search-form").emit("submit", { preventDefault() {} });
  assert.ok(await waitFor(() => el("host-search-results").innerHTML.includes("Not checked")));
  assert.equal(calls.toasts.at(-1), "Lyrics search is rate limited — retrying in 20 s");
  assert.equal(calls.toastTones.at(-1), "warn");
  api.close();
});
