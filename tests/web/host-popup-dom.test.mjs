import test from "node:test";
import assert from "node:assert/strict";

// Minimal DOM for host-popup.js: an element registry keyed by id, plus <input> elements parsed
// out of innerHTML. Enough to drive the Setup tab's Generated lyrics gating (renderBacking,
// renderLyricsSource and the radio change handlers bind() wires up).
function makeInput(attrs) {
  return {
    id: attrs.id || "",
    type: attrs.type || "text",
    name: attrs.name || "",
    value: attrs.value || "",
    checked: "checked" in attrs,
    disabled: false,
    dataset: {},
    style: {},
    classList: { toggle() {}, add() {}, remove() {} },
    _listeners: {},
    addEventListener(type, fn) {
      (this._listeners[type] ||= []).push(fn);
    },
    emit(type) {
      for (const fn of this._listeners[type] || []) fn({ target: this });
    },
    closest(selector) {
      const wanted = /^input\[name="([^"]+)"\]$/.exec(selector);
      return wanted && wanted[1] === this.name ? this : null;
    },
    setAttribute() {},
    focus() {},
  };
}

function parseInputs(html) {
  const inputs = [];
  for (const match of String(html).matchAll(/<input\b[^>]*>/g)) {
    const attrs = Object.fromEntries(
      [...match[0].matchAll(/([\w-]+)="([^"]*)"/g)].map((m) => [m[1], m[2]]),
    );
    inputs.push(makeInput(attrs));
  }
  return inputs;
}

class FakeElement {
  constructor(id = "") {
    this.id = id;
    this.hidden = false;
    this.disabled = false;
    this.checked = false;
    this.value = "";
    this.textContent = "";
    this.dataset = {};
    this.style = {};
    this._html = "";
    this._inputs = [];
    this._listeners = {};
    this.classList = { toggle() {}, add() {}, remove() {} };
  }
  get innerHTML() {
    return this._html;
  }
  set innerHTML(html) {
    this._html = String(html);
    this._inputs = parseInputs(this._html);
  }
  get firstChild() {
    return this._html.length ? {} : null;
  }
  querySelector(selector) {
    return globalThis.document.querySelector(selector);
  }
  querySelectorAll(selector) {
    const wanted = /^input\[name="([^"]+)"\]$/.exec(selector);
    if (wanted) return this._inputs.filter((input) => input.name === wanted[1]);
    return [];
  }
  addEventListener(type, fn) {
    (this._listeners[type] ||= []).push(fn);
  }
  emit(type, event) {
    for (const fn of this._listeners[type] || []) fn(event);
  }
  setAttribute() {}
  focus() {}
}

let ids = new Map();
const el = (id) => {
  if (!ids.has(id)) ids.set(id, new FakeElement(id));
  return ids.get(id);
};

globalThis.document = {
  activeElement: null,
  querySelector(selector) {
    const match = /^#([\w-]+)$/.exec(selector);
    return match ? el(match[1]) : null;
  },
  addEventListener() {},
};
globalThis.window = { confirm: () => true };
globalThis.requestAnimationFrame = () => 0;

const { HostPopup, LLM_REFINE_WARNING } = await import(
  "../../singsong/web/static/js/host-popup.js"
);

function resetDom() {
  ids = new Map();
  return new HostPopup(new FakeElement("root"));
}

function setupPayload({
  backing_mode = "instrumental_search",
  lyrics_source = "llm_refine",
  llm = false,
  available = true,
} = {}) {
  return {
    config: {
      setup_complete: true,
      youtube_confirmed: true,
      network_confirmed: true,
      mic_device_ids: [],
      advertise_host: null,
      cast_app_id: null,
      backing_mode,
      lyrics_source,
    },
    missing: [],
    room_code: "ABCD",
    guest_url: "http://192.168.1.50:8765/guest",
    qr_svg: "<svg></svg>",
    detected_ip: "192.168.1.50",
    candidate_ips: ["192.168.1.50"],
    firewall: { platform: "win32" },
    vocal_remover: {
      available,
      reason: available ? null : "Vocal remover is not installed yet.",
      llm,
      installable: !available,
      install: { state: "idle", percent: 0, stage: "", error: null },
    },
  };
}

const nextTick = () => new Promise((resolve) => setTimeout(resolve, 0));

test("Generated lyrics setting exists only while Vocal remover is selected, across toggles", () => {
  const popup = resetDom();
  const box = el("lyrics-source");
  const warning = el("lyrics-source-warning");
  const radios = () => box.querySelectorAll('input[name="lyrics-source"]');
  const selected = () => radios().filter((input) => input.checked).map((input) => input.value);

  popup.applyPayload(setupPayload({ backing_mode: "instrumental_search" }));
  assert.equal(box.hidden, true);
  assert.equal(box.firstChild, null);
  assert.deepEqual(radios(), []);
  assert.match(el("backing-status").textContent, /Instrumental search is on/);

  popup.applyPayload(setupPayload({ backing_mode: "vocal_remover", llm: false }));
  assert.equal(box.hidden, false);
  assert.deepEqual(radios().map((input) => input.value), ["llm_refine", "raw_whisper"]);
  assert.deepEqual(selected(), ["llm_refine"]);
  assert.equal(warning.hidden, false);
  assert.equal(warning.textContent, LLM_REFINE_WARNING);
  assert.match(warning.textContent, /SINGSONG_LLM_BASE_URL/);
  assert.match(warning.textContent, /SINGSONG_LLM_MODEL/);
  assert.doesNotMatch(el("backing-status").textContent, /No text-prediction LLM/);

  popup.applyPayload(setupPayload({ backing_mode: "instrumental_search", llm: false }));
  assert.equal(box.hidden, true);
  assert.deepEqual(radios(), []);

  popup.applyPayload(
    setupPayload({ backing_mode: "vocal_remover", lyrics_source: "raw_whisper", llm: false }),
  );
  assert.equal(box.hidden, false);
  assert.deepEqual(radios().map((input) => input.value), ["llm_refine", "raw_whisper"]);
  assert.deepEqual(selected(), ["raw_whisper"]);
  assert.equal(warning.hidden, true);
  assert.equal(warning.textContent, "");

  popup.applyPayload(setupPayload({ backing_mode: "instrumental_search", lyrics_source: "raw_whisper" }));
  assert.equal(box.hidden, true);
  assert.deepEqual(radios(), []);

  popup.applyPayload(setupPayload({ backing_mode: "vocal_remover", lyrics_source: "llm_refine", llm: true }));
  assert.equal(box.hidden, false);
  assert.deepEqual(selected(), ["llm_refine"]);
  assert.equal(warning.hidden, true);
});

test("picking a lyrics radio PATCHes lyrics_source; picking Vocal remover PATCHes backing_mode", async () => {
  const requests = [];
  let lyricsSource = "llm_refine";
  let backingMode = "instrumental_search";
  globalThis.fetch = async (path, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    requests.push({ path, method: options.method || "GET", body });
    lyricsSource = body?.lyrics_source ?? lyricsSource;
    backingMode = body?.backing_mode ?? backingMode;
    return {
      ok: true,
      json: async () => setupPayload({ backing_mode: backingMode, lyrics_source: lyricsSource }),
    };
  };
  try {
    const popup = resetDom();
    popup.applyPayload(setupPayload({ backing_mode: "instrumental_search" }));
    const box = el("lyrics-source");
    const rootRadios = popup.root.querySelectorAll('input[name="backing-mode"]');
    const vocal = rootRadios.find((input) => input.value === "vocal_remover");
    vocal.checked = true;
    vocal.emit("change");
    await nextTick();
    assert.deepEqual(requests, [
      { path: "/api/setup", method: "PATCH", body: { backing_mode: "vocal_remover" } },
    ]);
    assert.equal(box.hidden, false);
    assert.deepEqual(
      box.querySelectorAll('input[name="lyrics-source"]').map((input) => input.value),
      ["llm_refine", "raw_whisper"],
    );

    const raw = box
      .querySelectorAll('input[name="lyrics-source"]')
      .find((input) => input.value === "raw_whisper");
    raw.checked = true;
    box.emit("change", { target: raw });
    await nextTick();
    assert.deepEqual(requests[1], {
      path: "/api/setup",
      method: "PATCH",
      body: { lyrics_source: "raw_whisper" },
    });
    assert.deepEqual(
      box
        .querySelectorAll('input[name="lyrics-source"]')
        .filter((input) => input.checked)
        .map((input) => input.value),
      ["raw_whisper"],
    );
    assert.equal(el("lyrics-source-warning").hidden, true);
  } finally {
    delete globalThis.fetch;
  }
});
