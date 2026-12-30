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
  documentElement: { dataset: {} },
  querySelector(selector) {
    const match = /^#([\w-]+)$/.exec(selector);
    return match ? el(match[1]) : null;
  },
  addEventListener() {},
};
globalThis.window = { confirm: () => true };
globalThis.requestAnimationFrame = () => 0;

const { HostPopup, LLM_REFINE_WARNING, YOUTUBE_SIGNIN_LABEL, YOUTUBE_WAITING_LABEL, YOUTUBE_SIGNED_NONE, delayResultMarkup, youtubeSignInView } = await import(
  "../../singsong/web/static/js/host-popup.js"
);

function resetDom() {
  ids = new Map();
  return new HostPopup(new FakeElement("root"));
}

function setupPayload({
  backing_mode = "vocal_remover",
  lyrics_source = "llm_refine",
  force_generated_lyrics = false,
  llm = false,
  available = true,
  asr = { ready: true, installable: false },
  install = { state: "idle", percent: 0, stage: "", error: null },
  llm_base_url = null,
  llm_model = null,
  setup_complete = true,
  youtube_confirmed = true,
  youtube_account_email = "",
  youtube_account_name = "",
  youtube_verify = true,
  network_confirmed = true,
  guest_control = false,
  theme = "midnight",
  mic_device_ids = [],
  missing = [],
} = {}) {
  return {
    config: {
      setup_complete,
      youtube_confirmed,
      youtube_account_email,
      youtube_account_name,
      network_confirmed,
      guest_control,
      theme,
      mic_device_ids,
      advertise_host: null,
      cast_app_id: null,
      backing_mode,
      lyrics_source,
      force_generated_lyrics,
      llm_base_url,
      llm_model,
    },
    missing,
    youtube_verify,
    room_code: "ABCD",
    guest_url: "http://192.168.1.50:8765/guest",
    display_url: "http://192.168.1.50:8765/display?room=ABCD",
    qr_svg: "<svg></svg>",
    detected_ip: "192.168.1.50",
    candidate_ips: ["192.168.1.50"],
    firewall: { platform: "win32" },
    vocal_remover: {
      available,
      reason: available ? null : "Vocal remover is not installed yet.",
      llm,
      installable: !available,
      install,
      asr,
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
  assert.equal(el("backing-status").textContent, "");

  popup.applyPayload(setupPayload({ backing_mode: "vocal_remover", llm: false }));
  assert.equal(box.hidden, false);
  assert.deepEqual(radios().map((input) => input.value), ["qwen_asr", "llm_refine", "raw_whisper"]);
  assert.deepEqual(selected(), ["llm_refine"]);
  assert.equal(el("lyrics-source-llm-fields").hidden, false);
  assert.equal(el("llm-base-url").value, "");
  assert.equal(el("llm-model").value, "");
  assert.equal(warning.hidden, false);
  assert.equal(warning.textContent, LLM_REFINE_WARNING);
  assert.match(warning.textContent, /LLM URL/);
  assert.match(warning.textContent, /model name/);
  assert.doesNotMatch(el("backing-status").textContent, /No text-prediction LLM/);

  popup.applyPayload(setupPayload({ backing_mode: "instrumental_search", llm: false }));
  assert.equal(box.hidden, true);
  assert.deepEqual(radios(), []);

  popup.applyPayload(
    setupPayload({ backing_mode: "vocal_remover", lyrics_source: "raw_whisper", llm: false }),
  );
  assert.equal(box.hidden, false);
  assert.deepEqual(radios().map((input) => input.value), ["qwen_asr", "llm_refine", "raw_whisper"]);
  assert.deepEqual(selected(), ["raw_whisper"]);
  assert.equal(el("lyrics-source-llm-fields").hidden, true);
  assert.equal(warning.hidden, true);
  assert.equal(warning.textContent, "");

  popup.applyPayload(setupPayload({ backing_mode: "instrumental_search", lyrics_source: "raw_whisper" }));
  assert.equal(box.hidden, true);
  assert.deepEqual(radios(), []);

  popup.applyPayload(
    setupPayload({
      backing_mode: "vocal_remover",
      lyrics_source: "llm_refine",
      llm: true,
      llm_base_url: "http://127.0.0.1:8081/v1",
      llm_model: "Qwen4",
    }),
  );
  assert.equal(box.hidden, false);
  assert.deepEqual(selected(), ["llm_refine"]);
  assert.equal(el("lyrics-source-llm-fields").hidden, false);
  assert.equal(el("llm-base-url").value, "http://127.0.0.1:8081/v1");
  assert.equal(el("llm-model").value, "Qwen4");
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
      ["qwen_asr", "llm_refine", "raw_whisper"],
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
    assert.equal(el("lyrics-source-llm-fields").hidden, true);
  } finally {
    delete globalThis.fetch;
  }
});

test("Qwen3-ASR selection shows download progress and a retry button only when needed", async () => {
  const popup = resetDom();
  popup.applyPayload(
    setupPayload({
      backing_mode: "vocal_remover",
      lyrics_source: "qwen_asr",
      asr: { ready: true, installable: false },
    }),
  );
  assert.equal(el("lyrics-source-llm-fields").hidden, true);
  assert.equal(el("lyrics-source-asr-note").hidden, true);
  assert.equal(el("lyrics-source-asr-note").textContent, "");
  assert.equal(el("lyrics-source-asr-retry").hidden, true);

  popup.applyPayload(
    setupPayload({
      backing_mode: "vocal_remover",
      lyrics_source: "qwen_asr",
      asr: { ready: false, installable: true },
    }),
  );
  assert.equal(el("lyrics-source-asr-note").hidden, true);
  assert.equal(el("lyrics-source-asr-retry").hidden, true);

  popup.applyPayload(
    setupPayload({
      backing_mode: "vocal_remover",
      lyrics_source: "qwen_asr",
      asr: { ready: false, installable: true },
      install: { state: "installing", percent: 93, stage: "Downloading speech model (2.5 GB)…", error: null },
    }),
  );
  assert.equal(el("lyrics-source-asr-note").hidden, false);
  assert.equal(el("lyrics-source-asr-note").textContent, "Downloading speech model (2.5 GB)… · 93%");
  assert.equal(el("lyrics-source-asr-retry").hidden, true);

  popup.applyPayload(
    setupPayload({
      backing_mode: "vocal_remover",
      lyrics_source: "qwen_asr",
      asr: { ready: false, installable: true },
      install: { state: "error", percent: 12, stage: "", error: "network reset" },
    }),
  );
  assert.equal(el("lyrics-source-asr-note").hidden, false);
  assert.equal(el("lyrics-source-asr-note").textContent, "Download failed: network reset");
  assert.match(el("lyrics-source-asr-note").className, /error/);
  assert.equal(el("lyrics-source-asr-retry").hidden, false);

  popup.applyPayload(setupPayload({ backing_mode: "vocal_remover", lyrics_source: "llm_refine" }));
  assert.equal(el("lyrics-source-asr-note").hidden, true);
  assert.equal(el("lyrics-source-asr-retry").hidden, true);
  assert.equal(el("lyrics-source-llm-fields").hidden, false);
});

test("the speech model retry button posts to /api/remover/install", async () => {
  const requests = [];
  globalThis.fetch = async (path, options = {}) => {
    requests.push({ path, method: options.method || "GET" });
    return {
      ok: true,
      json: async () =>
        setupPayload({
          backing_mode: "vocal_remover",
          lyrics_source: "qwen_asr",
          asr: { ready: false, installable: true },
          install: { state: "installing", percent: 90, stage: "Downloading llama.cpp runtime…", error: null },
        }),
    };
  };
  try {
    const popup = resetDom();
    popup.applyPayload(
      setupPayload({
        backing_mode: "vocal_remover",
        lyrics_source: "qwen_asr",
        asr: { ready: false, installable: true },
        install: { state: "error", percent: 12, stage: "", error: "network reset" },
      }),
    );
    assert.equal(el("lyrics-source-asr-retry").hidden, false);
    const button = { closest: (selector) => (selector === "#lyrics-source-asr-retry" ? button : null) };
    el("lyrics-source").emit("click", { target: button, preventDefault() {} });
    await nextTick();
    assert.deepEqual(requests, [{ path: "/api/remover/install", method: "POST" }]);
    assert.equal(el("lyrics-source-asr-note").textContent, "Downloading llama.cpp runtime… · 90%");
    assert.equal(el("lyrics-source-asr-retry").hidden, true);
    // Installing starts the install poll interval; settle on a finished payload to clear it.
    popup.applyPayload(
      setupPayload({
        backing_mode: "vocal_remover",
        lyrics_source: "qwen_asr",
        asr: { ready: true, installable: false },
      }),
    );
  } finally {
    delete globalThis.fetch;
  }
});

test("saving LLM URL and model PATCHes the fields and clears the warning", async () => {
  const requests = [];
  let saved = { llm_base_url: null, llm_model: null, llm: false };
  globalThis.fetch = async (path, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    requests.push({ path, method: options.method || "GET", body });
    if (body) {
      saved = {
        llm_base_url: body.llm_base_url,
        llm_model: body.llm_model,
        llm: Boolean(body.llm_base_url && body.llm_model),
      };
    }
    return {
      ok: true,
      json: async () =>
        setupPayload({
          backing_mode: "vocal_remover",
          lyrics_source: "llm_refine",
          llm: saved.llm,
          llm_base_url: saved.llm_base_url,
          llm_model: saved.llm_model,
        }),
    };
  };
  try {
    const popup = resetDom();
    popup.applyPayload(setupPayload({ backing_mode: "vocal_remover", llm: false }));
    assert.equal(el("lyrics-source-llm-fields").hidden, false);
    assert.equal(el("lyrics-source-warning").hidden, false);

    el("llm-base-url").value = "  http://127.0.0.1:8081/v1  ";
    el("llm-model").value = " Qwen4 ";
    const save = { closest: (selector) => (selector === "#lyrics-source-save" ? save : null) };
    el("lyrics-source").emit("click", { target: save });
    await nextTick();
    assert.deepEqual(requests, [
      {
        path: "/api/setup",
        method: "PATCH",
        body: { llm_base_url: "http://127.0.0.1:8081/v1", llm_model: "Qwen4" },
      },
    ]);
    assert.equal(el("llm-base-url").value, "http://127.0.0.1:8081/v1");
    assert.equal(el("llm-model").value, "Qwen4");
    assert.equal(el("lyrics-source-warning").hidden, true);
    assert.equal(el("lyrics-source-status").textContent, "LLM settings saved.");

    el("llm-model").value = "OtherModel";
    const field = {
      closest: (selector) => (selector === "#lyrics-source-llm-fields" ? field : null),
    };
    el("lyrics-source").emit("keydown", { key: "Enter", target: field, preventDefault() {} });
    await nextTick();
    assert.deepEqual(requests[1], {
      path: "/api/setup",
      method: "PATCH",
      body: { llm_base_url: "http://127.0.0.1:8081/v1", llm_model: "OtherModel" },
    });
  } finally {
    delete globalThis.fetch;
  }
});

test("Test connection posts the typed URL/model and shows a ready result", async () => {
  const requests = [];
  let release;
  const gate = new Promise((resolve) => {
    release = resolve;
  });
  globalThis.fetch = async (path, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    requests.push({ path, method: options.method || "GET", body });
    await gate;
    return {
      ok: true,
      json: async () => ({
        ok: true,
        message: "Connection ready — Qwen4 responded in 0.1 s.",
        latency_ms: 100,
      }),
    };
  };
  try {
    const popup = resetDom();
    popup.applyPayload(
      setupPayload({ backing_mode: "vocal_remover", lyrics_source: "llm_refine" }),
    );
    el("llm-base-url").value = "  http://127.0.0.1:8081/v1  ";
    el("llm-model").value = " Qwen4 ";
    const button = el("lyrics-source-test");
    button.textContent = "Test connection";
    const target = { closest: (selector) => (selector === "#lyrics-source-test" ? target : null) };
    el("lyrics-source").emit("click", { target });
    await nextTick();
    assert.deepEqual(requests, [
      {
        path: "/api/llm/test",
        method: "POST",
        body: { base_url: "http://127.0.0.1:8081/v1", model: "Qwen4" },
      },
    ]);
    assert.equal(button.disabled, true);
    assert.equal(button.textContent, "Testing…");
    assert.equal(el("lyrics-source-status").textContent, "Testing connection…");

    release();
    await nextTick();
    assert.equal(button.disabled, false);
    assert.equal(button.textContent, "Test connection");
    assert.equal(
      el("lyrics-source-status").textContent,
      "Connection ready — Qwen4 responded in 0.1 s.",
    );
    assert.equal(el("lyrics-source-status").className, "small ok");
  } finally {
    delete globalThis.fetch;
  }
});

test("Test connection shows a failed probe message and restores the button", async () => {
  globalThis.fetch = async () => ({
    ok: true,
    json: async () => ({
      ok: false,
      message:
        "LLM returned HTTP 404: model not found — check that the URL includes the API prefix (e.g. http://127.0.0.1:8081/v1).",
      latency_ms: 5,
    }),
  });
  try {
    const popup = resetDom();
    popup.applyPayload(setupPayload({ backing_mode: "vocal_remover" }));
    const button = el("lyrics-source-test");
    button.textContent = "Test connection";
    const target = { closest: (selector) => (selector === "#lyrics-source-test" ? target : null) };
    el("lyrics-source").emit("click", { target });
    await nextTick();
    assert.equal(button.disabled, false);
    assert.equal(button.textContent, "Test connection");
    assert.match(el("lyrics-source-status").textContent, /HTTP 404/);
    assert.equal(el("lyrics-source-status").className, "small error");
  } finally {
    delete globalThis.fetch;
  }
});

function remotePayload({
  location = "local",
  url = null,
  token = null,
  localAvailable = false,
  installable = true,
} = {}) {
  const payload = setupPayload({ backing_mode: "vocal_remover", available: localAvailable });
  payload.config.remover_location = location;
  payload.config.remover_remote_url = url;
  payload.config.remover_remote_token = token;
  payload.vocal_remover.remote = { configured: Boolean(url), url };
  payload.vocal_remover.local = {
    available: localAvailable,
    reason: localAvailable ? null : "Vocal remover is not installed yet.",
  };
  payload.vocal_remover.installable = installable && !localAvailable;
  payload.vocal_remover.available =
    (location === "remote" ? Boolean(url) : localAvailable) || (location === "remote" && localAvailable);
  return payload;
}

test("Remote processing shows the server fields and keeps Vocal remover selectable without a local install", () => {
  const popup = resetDom();
  popup.applyPayload(remotePayload({ location: "remote", url: "https://singsong.example.com" }));
  const box = el("remover-location");
  assert.equal(box.hidden, false);
  const radios = box.querySelectorAll('input[name="remover-location"]');
  assert.deepEqual(radios.map((input) => input.value), ["local", "remote"]);
  assert.deepEqual(radios.filter((input) => input.checked).map((input) => input.value), ["remote"]);
  assert.equal(el("remover-remote-fields").hidden, false);
  assert.equal(el("remover-remote-url").value, "https://singsong.example.com");
  assert.equal(el("remover-remote-hint").hidden, true);
  // A configured server is probed automatically; the pill starts in the checking state.
  assert.equal(el("remover-remote-status").dataset.state, "checking");
  assert.equal(el("remover-remote-status-text").textContent, "Checking connection…");
  assert.equal(el("backing-status").textContent, "");
  assert.equal(el("state-backing").textContent, "Vocal remover (remote processing)");
  // LLM URL/model belong to the local remover; remote processing uses the server's own LLM.
  assert.equal(el("lyrics-source-llm-fields").hidden, true);
  const removerRadio = popup.root
    .querySelectorAll('input[name="backing-mode"]')
    .find((input) => input.value === "vocal_remover");
  assert.equal(removerRadio.disabled, false);
  // Local install panel still offers installing the local environment.
  assert.equal(el("backing-install").hidden, false);
});

test("switching to Remote processing auto-saves the server and the status pill shows the version", async () => {
  const requests = [];
  let payload = remotePayload({ location: "local" });
  globalThis.fetch = async (path, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    requests.push({ path, method: options.method || "GET", body });
    if (path === "/api/remover/remote/test") {
      return {
        ok: true,
        json: async () => ({
          ok: true,
          message: "Remote vocal remover ready (0.3.0; LLM lyrics enabled).",
          version: "0.3.0",
          llm: true,
        }),
      };
    }
    if (body) {
      if ("remover_location" in body) payload.config.remover_location = body.remover_location;
      if ("remover_remote_url" in body) {
        payload.config.remover_remote_url = body.remover_remote_url;
        payload.vocal_remover.remote = {
          configured: Boolean(body.remover_remote_url),
          url: body.remover_remote_url,
        };
      }
      if ("remover_remote_token" in body) payload.config.remover_remote_token = body.remover_remote_token;
    }
    return { ok: true, json: async () => payload };
  };
  try {
    const popup = resetDom();
    popup.applyPayload(payload);
    const box = el("remover-location");
    assert.equal(el("remover-remote-fields").hidden, true);
    const remoteRadio = box
      .querySelectorAll('input[name="remover-location"]')
      .find((input) => input.value === "remote");
    remoteRadio.checked = true;
    box.emit("change", {
      target: {
        closest: (selector) =>
          selector === 'input[name="remover-location"]' ? remoteRadio : null,
      },
    });
    await nextTick();
    assert.deepEqual(requests.pop(), {
      path: "/api/setup",
      method: "PATCH",
      body: { remover_location: "remote" },
    });
    assert.equal(el("remover-remote-fields").hidden, false);
    assert.equal(el("remover-remote-hint").hidden, false);
    assert.match(el("backing-status").textContent, /Enter the remote processing server URL/);
    // No URL yet: idle pill and no probe.
    assert.equal(el("remover-remote-status").dataset.state, "idle");
    assert.equal(el("remover-remote-status-text").textContent, "No server configured");
    assert.equal(requests.some((r) => r.path === "/api/remover/remote/test"), false);

    // Leaving the URL field saves URL and token (the Save server button is gone).
    el("remover-remote-url").value = " singsong.douglashalse.com ";
    el("remover-remote-token").value = " s3cret ";
    const urlTarget = { closest: (selector) => (selector === "#remover-remote-url" ? urlTarget : null) };
    box.emit("change", { target: urlTarget });
    await nextTick();
    await nextTick();
    assert.deepEqual(
      requests.find((r) => r.path === "/api/setup" && r.body && "remover_remote_url" in r.body),
      {
        path: "/api/setup",
        method: "PATCH",
        body: { remover_remote_url: "singsong.douglashalse.com", remover_remote_token: "s3cret" },
      },
    );
    assert.deepEqual(requests.filter((r) => r.path === "/api/remover/remote/test").pop(), {
      path: "/api/remover/remote/test",
      method: "POST",
      body: { url: "singsong.douglashalse.com", token: "s3cret" },
    });
    assert.equal(el("remover-remote-status").dataset.state, "ok");
    assert.equal(el("remover-remote-status-text").textContent, "Connected · v0.3.0");
    assert.equal(
      el("remover-remote-status").title,
      "Remote vocal remover ready (0.3.0; LLM lyrics enabled).",
    );
    assert.equal(el("remover-remote-hint").hidden, true);

    // A later payload for the same server keeps the result without probing again.
    popup.applyPayload(payload);
    await nextTick();
    assert.equal(requests.filter((r) => r.path === "/api/remover/remote/test").length, 1);
    assert.equal(el("remover-remote-status-text").textContent, "Connected · v0.3.0");
  } finally {
    delete globalThis.fetch;
  }
});

test("the remote status pill shows a failed probe message", async () => {
  globalThis.fetch = async () => ({
    ok: true,
    json: async () => ({ ok: false, message: "Could not reach https://singsong.example.com: timed out" }),
  });
  try {
    const popup = resetDom();
    popup.applyPayload(remotePayload({ location: "remote", url: "https://singsong.example.com" }));
    assert.equal(el("remover-remote-status").dataset.state, "checking");
    await nextTick();
    await nextTick();
    assert.equal(el("remover-remote-status").dataset.state, "error");
    assert.equal(
      el("remover-remote-status-text").textContent,
      "Could not reach https://singsong.example.com: timed out",
    );
  } finally {
    delete globalThis.fetch;
  }
});

test("re-entering the same server does not PATCH again", async () => {
  const requests = [];
  const payload = remotePayload({ location: "remote", url: "https://singsong.example.com" });
  globalThis.fetch = async (path, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    requests.push({ path, method: options.method || "GET", body });
    if (path === "/api/remover/remote/test") {
      return { ok: true, json: async () => ({ ok: true, message: "ready", version: null }) };
    }
    return { ok: true, json: async () => payload };
  };
  try {
    const popup = resetDom();
    popup.applyPayload(payload);
    el("remover-remote-url").value = " https://singsong.example.com ";
    const urlTarget = { closest: (selector) => (selector === "#remover-remote-url" ? urlTarget : null) };
    el("remover-location").emit("change", { target: urlTarget });
    await nextTick();
    assert.equal(requests.some((r) => r.path === "/api/setup"), false);
    assert.equal(el("remover-remote-status").dataset.state, "ok");
    assert.equal(el("remover-remote-status-text").textContent, "Connected");
  } finally {
    delete globalThis.fetch;
  }
});

function sharePayload({ enabled = false, running = false, port = 8790, error = null, localAvailable = true } = {}) {
  const payload = setupPayload({ backing_mode: "vocal_remover", available: localAvailable });
  payload.config.remover_share = enabled;
  payload.config.remover_share_port = port;
  payload.config.remover_share_token = null;
  payload.vocal_remover.local = {
    available: localAvailable,
    reason: localAvailable ? null : "Vocal remover is not installed yet.",
  };
  payload.vocal_remover.share = {
    enabled,
    running,
    port,
    url: `http://192.168.1.50:${port}`,
    token: false,
    error,
  };
  return payload;
}

test("Host processing shows the serving URL in a status pill while the worker runs", () => {
  const popup = resetDom();
  popup.applyPayload(sharePayload({ enabled: true, running: true }));
  assert.equal(el("remover-share").hidden, false);
  assert.equal(el("remover-share-toggle").checked, true);
  assert.equal(el("remover-share-toggle").disabled, false);
  assert.equal(el("remover-share-fields").hidden, false);
  assert.equal(el("remover-share-port").value, "8790");
  assert.equal(el("remover-share-status").dataset.state, "ok");
  assert.equal(el("remover-share-status-text").textContent, "Serving on http://192.168.1.50:8790");
  assert.equal(
    el("remover-share-status").title,
    "On the other computer choose Vocal remover, Remote processing and enter http://192.168.1.50:8790.",
  );
});

test("Host processing idle pill states", () => {
  let popup = resetDom();
  popup.applyPayload(sharePayload({ enabled: false, localAvailable: true }));
  assert.equal(el("remover-share-toggle").disabled, false);
  assert.equal(el("remover-share-status").dataset.state, "idle");
  assert.equal(el("remover-share-status-text").textContent, "Not sharing this PC");

  popup = resetDom();
  popup.applyPayload(sharePayload({ enabled: false, localAvailable: false }));
  assert.equal(el("remover-share-toggle").disabled, true);
  assert.equal(el("remover-share-fields").hidden, true);
  assert.equal(el("remover-share-status").dataset.state, "idle");
  assert.equal(
    el("remover-share-status-text").textContent,
    "Install the vocal remover on this PC before sharing it.",
  );
});

test("Host processing surfaces the share error from the server", () => {
  const popup = resetDom();
  popup.applyPayload(
    sharePayload({ enabled: true, running: false, error: "Port 8790 is already in use." }),
  );
  assert.equal(el("remover-share-toggle").checked, true);
  assert.equal(el("remover-share-status").dataset.state, "error");
  assert.equal(el("remover-share-status-text").textContent, "Port 8790 is already in use.");
});

test("Host processing shows an error pill when the worker is enabled but not running", () => {
  const popup = resetDom();
  popup.applyPayload(sharePayload({ enabled: true, running: false }));
  assert.equal(el("remover-share-status").dataset.state, "error");
  assert.equal(el("remover-share-status-text").textContent, "The remover server is not running.");
});

test("toggling Host processing PATCHes the share settings and then shows the serving URL", async () => {
  const requests = [];
  let payload = sharePayload({ enabled: false, localAvailable: true });
  globalThis.fetch = async (path, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    requests.push({ path, method: options.method || "GET", body });
    if (body && "remover_share" in body) {
      payload = sharePayload({
        enabled: body.remover_share,
        running: body.remover_share,
        port: body.remover_share_port,
      });
    }
    return { ok: true, json: async () => payload };
  };
  try {
    const popup = resetDom();
    popup.applyPayload(payload);
    const toggle = el("remover-share-toggle");
    assert.equal(toggle.checked, false);
    assert.equal(el("remover-share-status-text").textContent, "Not sharing this PC");
    toggle.checked = true;
    el("remover-location").emit("change", {
      target: { closest: (selector) => (selector === "#remover-share-toggle" ? toggle : null) },
    });
    await nextTick();
    assert.deepEqual(requests.pop(), {
      path: "/api/setup",
      method: "PATCH",
      body: { remover_share: true, remover_share_port: 8790, remover_share_token: null },
    });
    assert.equal(el("remover-share-fields").hidden, false);
    assert.equal(el("remover-share-status").dataset.state, "ok");
    assert.equal(el("remover-share-status-text").textContent, "Serving on http://192.168.1.50:8790");
  } finally {
    delete globalThis.fetch;
  }
});

test("leaving the Port field saves the share settings; unchanged values do not PATCH", async () => {
  const requests = [];
  let payload = sharePayload({ enabled: true, running: true, port: 8790 });
  globalThis.fetch = async (path, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    requests.push({ path, method: options.method || "GET", body });
    if (body && "remover_share_port" in body) {
      payload = sharePayload({ enabled: true, running: true, port: body.remover_share_port });
      payload.config.remover_share_token = body.remover_share_token;
    }
    return { ok: true, json: async () => payload };
  };
  try {
    const popup = resetDom();
    popup.applyPayload(payload);
    const box = el("remover-location");
    // Same port re-entered: no request.
    el("remover-share-port").value = " 8790 ";
    const portTarget = { closest: (selector) => (selector === "#remover-share-port" ? portTarget : null) };
    box.emit("change", { target: portTarget });
    await nextTick();
    assert.equal(requests.length, 0);
    assert.equal(el("remover-share-status-text").textContent, "Serving on http://192.168.1.50:8790");

    // New port + token: saved on change, no Save button.
    el("remover-share-port").value = "8795";
    el("remover-share-token").value = " s3cret ";
    const tokenTarget = { closest: (selector) => (selector === "#remover-share-token" ? tokenTarget : null) };
    box.emit("change", { target: tokenTarget });
    await nextTick();
    assert.deepEqual(requests.pop(), {
      path: "/api/setup",
      method: "PATCH",
      body: { remover_share_port: 8795, remover_share_token: "s3cret" },
    });
    assert.equal(el("remover-share-status").dataset.state, "ok");
    assert.equal(el("remover-share-status-text").textContent, "Serving on http://192.168.1.50:8795");
    assert.match(el("remover-share-status").title, /with the token/);
  } finally {
    delete globalThis.fetch;
  }
});

test("an out-of-range share port is rejected without a request", async () => {
  const requests = [];
  globalThis.fetch = async (path, options = {}) => {
    requests.push({ path, options });
    return { ok: true, json: async () => sharePayload({ enabled: true, running: true }) };
  };
  try {
    const popup = resetDom();
    popup.applyPayload(sharePayload({ enabled: true, running: true }));
    el("remover-share-port").value = "80";
    const portTarget = { closest: (selector) => (selector === "#remover-share-port" ? portTarget : null) };
    el("remover-location").emit("change", { target: portTarget });
    await nextTick();
    assert.equal(requests.length, 0);
    assert.equal(el("remover-share-status").dataset.state, "error");
    assert.equal(el("remover-share-status-text").textContent, "Port must be between 1024 and 65535.");
  } finally {
    delete globalThis.fetch;
  }
});

test("opening the share firewall port POSTs and writes the guidance beside the button", async () => {
  const requests = [];
  globalThis.fetch = async (path, options = {}) => {
    requests.push({ path, method: options.method || "GET" });
    return { ok: true, json: async () => ({ started: true, port: 8790, guidance: "Approve the prompt." }) };
  };
  try {
    const popup = resetDom();
    popup.applyPayload(sharePayload({ enabled: true, running: true }));
    const button = { closest: (selector) => (selector === "#remover-share-firewall" ? button : null) };
    el("remover-location").emit("click", { target: button });
    await nextTick();
    assert.deepEqual(requests.pop(), { path: "/api/remover/share/firewall", method: "POST" });
    assert.equal(el("remover-share-firewall-status").textContent, "Approve the prompt.");
    assert.equal(el("remover-share-firewall-status").className, "small ok");
    // the serving pill is left alone
    assert.equal(el("remover-share-status-text").textContent, "Serving on http://192.168.1.50:8790");
    assert.equal(el("remover-share-status").dataset.state, "ok");
  } finally {
    delete globalThis.fetch;
  }
});

test("Settings shell is organized into categories with a Get started guide", () => {
  const popup = resetDom();
  const html = popup.root.innerHTML;
  for (const tab of ["get-started", "playback", "microphones", "guests", "display", "app"]) {
    assert.match(html, new RegExp(`data-tab="${tab}"`));
    assert.match(html, new RegExp(`data-pane="${tab}"`));
  }
  assert.match(html, /class="settings-nav"/);
  assert.match(html, />Get started</);
  assert.match(html, />Playback</);
  assert.match(html, />Guests</);
  assert.match(html, />Display</);
  assert.match(html, />App</);
  assert.match(html, /class="check-list"/);
  assert.equal((html.match(/Sign in with Google/g) || []).length, 2);
  assert.match(html, /class="btn google" id="youtube-signin-step"/);
  assert.match(html, /class="btn google" id="youtube-signin"/);
  assert.doesNotMatch(html, /Open YouTube/);
  assert.doesNotMatch(html, /Sign into Premium in this browser/);
});

test("Get started shows only while setup is needed and disappears after finishing", () => {
  const popup = resetDom();
  popup.applyPayload(
    setupPayload({
      setup_complete: false,
      youtube_confirmed: false,
      network_confirmed: false,
      missing: ["youtube", "microphones", "network"],
    }),
  );
  assert.equal(el("tab-get-started").hidden, false);
  assert.equal(el("nav-get-started-count").textContent, "3");
  assert.equal(el("nav-get-started-count").hidden, false);
  assert.equal(el("step-youtube").classList.contains("done"), false);
  assert.equal(el("step-mics").classList.contains("done"), false);
  assert.equal(el("step-network").classList.contains("done"), false);
  assert.equal(el("finish-setup").hidden, false);
  assert.equal(el("finish-setup").disabled, true);

  popup.applyPayload(
    setupPayload({ setup_complete: false, youtube_confirmed: true, missing: ["network"] }),
  );
  assert.equal(el("nav-get-started-count").textContent, "1");
  assert.equal(el("step-youtube").classList.contains("done"), true);

  popup.applyPayload(setupPayload({ setup_complete: true, missing: [] }));
  assert.equal(el("tab-get-started").hidden, true);
  assert.equal(el("finish-setup").hidden, true);
});

test("finishing setup returns from Get started to Playback", () => {
  const popup = resetDom();
  popup.applyPayload(
    setupPayload({
      setup_complete: false,
      youtube_confirmed: false,
      network_confirmed: false,
      missing: ["youtube", "network"],
    }),
  );
  popup.selectTab("get-started");
  assert.equal(popup.currentTab, "get-started");
  popup.applyPayload(setupPayload({ setup_complete: true, missing: [] }));
  assert.equal(popup.currentTab, "playback");
});

test("opening Settings lands on Get started while setup is needed and Playback afterwards", async () => {
  const notReady = setupPayload({
    setup_complete: false,
    youtube_confirmed: false,
    network_confirmed: false,
    missing: ["youtube"],
  });
  globalThis.fetch = async () => ({ ok: true, json: async () => notReady });
  try {
    const popup = resetDom();
    popup.open();
    await nextTick();
    await nextTick();
    assert.equal(popup.currentTab, "get-started");

    const ready = setupPayload();
    globalThis.fetch = async () => ({ ok: true, json: async () => ready });
    popup.close();
    popup.open();
    await nextTick();
    await nextTick();
    assert.equal(popup.currentTab, "playback");
  } finally {
    delete globalThis.fetch;
  }
});

test("youtubeSignInView maps the reactive button states", () => {
  assert.deepEqual(youtubeSignInView({ youtube_confirmed: false }, true, false), {
    state: "idle",
    label: YOUTUBE_SIGNIN_LABEL,
    fallback: false,
  });
  assert.deepEqual(youtubeSignInView({ youtube_confirmed: false }, true, true), {
    state: "waiting",
    label: YOUTUBE_WAITING_LABEL,
    fallback: false,
  });
  assert.deepEqual(youtubeSignInView({ youtube_confirmed: false }, false, false), {
    state: "idle",
    label: YOUTUBE_SIGNIN_LABEL,
    fallback: true,
  });
  assert.deepEqual(
    youtubeSignInView({ youtube_confirmed: true, youtube_account_email: "singer@gmail.com" }, true, true),
    { state: "done", prefix: "Signed in as ", email: "singer@gmail.com", fallback: false },
  );
  assert.deepEqual(youtubeSignInView({ youtube_confirmed: true }, true, false), {
    state: "done",
    prefix: YOUTUBE_SIGNED_NONE,
    email: "",
    fallback: false,
  });
});

test("YouTube step and card show Signed in as <email> once signed in", () => {
  const popup = resetDom();
  popup.applyPayload(
    setupPayload({ setup_complete: false, youtube_confirmed: false, missing: ["youtube"] }),
  );
  assert.equal(el("youtube-signin").hidden, false);
  assert.equal(el("youtube-signin-step").hidden, false);
  assert.equal(el("youtube-signin").disabled, false);
  assert.equal(el("youtube-signed").hidden, true);
  assert.equal(el("youtube-step-signed").hidden, true);
  assert.equal(el("youtube-copy").hidden, false);
  assert.equal(el("youtube-step-copy").hidden, false);
  assert.equal(el("state-youtube").textContent, "Pending");
  assert.equal(el("step-youtube").classList.contains("done"), false);

  popup.applyPayload(
    setupPayload({
      setup_complete: false,
      youtube_confirmed: true,
      youtube_account_email: "singer@gmail.com",
      missing: ["microphones"],
    }),
  );
  assert.equal(el("youtube-signin").hidden, true);
  assert.equal(el("youtube-signin-step").hidden, true);
  assert.equal(el("youtube-copy").hidden, true);
  assert.equal(el("youtube-step-copy").hidden, true);
  assert.equal(el("state-youtube").textContent, "Done");
  assert.equal(el("step-youtube").classList.contains("done"), true);
  assert.equal(el("youtube-signed").hidden, false);
  assert.equal(el("youtube-signed-prefix").textContent, "Signed in as ");
  assert.equal(el("youtube-signed-email").textContent, "singer@gmail.com");
  assert.equal(el("youtube-signed-email").hidden, false);
  assert.equal(el("youtube-step-signed").hidden, false);
  assert.equal(el("youtube-step-signed-prefix").textContent, "Signed in as ");
  assert.equal(el("youtube-step-signed-email").textContent, "singer@gmail.com");

  popup.applyPayload(
    setupPayload({ setup_complete: false, youtube_confirmed: true, missing: ["microphones"] }),
  );
  assert.equal(el("youtube-signed-prefix").textContent, YOUTUBE_SIGNED_NONE);
  assert.equal(el("youtube-signed-email").textContent, "");
  assert.equal(el("youtube-signed-email").hidden, true);
});

test("the manual I'm signed in button only exists where the server cannot verify the profile", () => {
  const popup = resetDom();
  popup.applyPayload(
    setupPayload({ setup_complete: false, youtube_confirmed: false, missing: ["youtube"] }),
  );
  assert.equal(el("youtube-confirm").hidden, true);
  assert.equal(el("youtube-confirm-step").hidden, true);

  popup.applyPayload(
    setupPayload({
      setup_complete: false,
      youtube_confirmed: false,
      youtube_verify: false,
      missing: ["youtube"],
    }),
  );
  assert.equal(el("youtube-confirm").hidden, false);
  assert.equal(el("youtube-confirm-step").hidden, false);
  assert.match(popup.root.innerHTML, /id="youtube-confirm"[^>]*>I'm signed in</);
  assert.match(popup.root.innerHTML, /id="youtube-confirm-step"[^>]*>I'm signed in</);
  assert.equal(el("youtube-confirm").disabled, false);
});

test("Sign in with Google enters the waiting state; window.open covers source runs", async () => {
  const popup = resetDom();
  popup.root.hidden = false;
  popup.applyPayload(
    setupPayload({ setup_complete: false, youtube_confirmed: false, missing: ["youtube"] }),
  );
  const calls = [];
  globalThis.fetch = async (path, options = {}) => {
    calls.push([path, options.method || "GET"]);
    return { ok: true, json: async () => ({ started: true, url: "https://accounts.google.com/x" }) };
  };
  const opened = [];
  globalThis.window.open = (...args) => {
    opened.push(args);
    return {};
  };
  try {
    el("youtube-signin-step").emit("click");
    assert.equal(el("youtube-signin-step").disabled, true, "disabled as soon as it is pressed");
    await nextTick();
    await nextTick();
    assert.deepEqual(calls, [["/api/youtube/signin", "POST"]]);
    assert.deepEqual(opened, [], "the server opened the sign-in window itself");
    assert.equal(el("youtube-signin-step").disabled, true);
    assert.equal(el("youtube-signin").disabled, true);
    assert.match(el("youtube-signin-step").innerHTML, /class="spinner"/);
    assert.match(el("youtube-signin-step").innerHTML, /Waiting for Google sign-in…/);
    assert.ok(popup.youtubePoll, "waiting starts the verification poll");
    popup.close();
    assert.equal(popup.youtubePoll, null);
    assert.equal(popup.youtubeWaiting, false);

    popup.root.hidden = false;
    popup.applyPayload(
      setupPayload({
        setup_complete: false,
        youtube_confirmed: false,
        youtube_verify: false,
        missing: ["youtube"],
      }),
    );
    globalThis.fetch = async () => ({
      ok: true,
      json: async () => ({ started: false, url: "https://accounts.google.com/x" }),
    });
    el("youtube-signin").emit("click");
    await nextTick();
    await nextTick();
    assert.deepEqual(opened, [["https://accounts.google.com/x", "_blank", "noopener"]]);
    assert.equal(el("youtube-signin").disabled, false, "no waiting state without verification");
    assert.equal(el("youtube-signin").hidden, false);
    assert.equal(el("youtube-confirm").hidden, false);
    assert.equal(popup.youtubePoll, null);
  } finally {
    popup.close();
    delete globalThis.fetch;
    delete globalThis.window.open;
  }
});

test("a failed sign-in request shows the error and releases the button", async () => {
  const popup = resetDom();
  popup.applyPayload(
    setupPayload({ setup_complete: false, youtube_confirmed: false, missing: ["youtube"] }),
  );
  globalThis.fetch = async () => ({ ok: false, status: 500, json: async () => ({ detail: "Chrome failed to start" }) });
  try {
    el("youtube-signin-step").emit("click");
    await nextTick();
    await nextTick();
    assert.equal(el("youtube-signin-step").disabled, false);
    assert.equal(el("youtube-step-error").hidden, false);
    assert.equal(el("youtube-step-error").textContent, "Chrome failed to start");
  } finally {
    popup.close();
    delete globalThis.fetch;
  }
});

test("the background poll resolves the button to Signed in as <email>", async () => {
  const notReady = setupPayload({
    setup_complete: false,
    youtube_confirmed: false,
    missing: ["youtube"],
  });
  const verified = setupPayload({
    setup_complete: false,
    youtube_confirmed: true,
    youtube_account_email: "singer@gmail.com",
    missing: ["microphones"],
  });
  globalThis.fetch = async (path) => ({
    ok: true,
    json: async () => (path === "/api/youtube/status" ? verified : notReady),
  });
  try {
    const popup = resetDom();
    popup.root.hidden = false;
    popup.applyPayload(notReady);
    popup.syncYouTubePoll();
    assert.ok(popup.youtubePoll, "the dialog polls /api/youtube/status while unconfirmed");
    await popup.refreshYouTubeStatus();
    assert.equal(popup.youtubePoll, null, "confirming stops the poll");
    assert.equal(el("step-youtube").classList.contains("done"), true);
    assert.equal(el("youtube-signin").hidden, true);
    assert.equal(el("youtube-step-signed").hidden, false);
    assert.equal(el("youtube-step-signed-prefix").textContent, "Signed in as ");
    assert.equal(el("youtube-step-signed-email").textContent, "singer@gmail.com");

    const pending = resetDom();
    pending.root.hidden = false;
    globalThis.fetch = async () => ({ ok: true, json: async () => notReady });
    pending.applyPayload(notReady);
    await pending.refreshYouTubeStatus();
    assert.equal(el("step-youtube").classList.contains("done"), false);
    pending.syncYouTubePoll();
    assert.ok(pending.youtubePoll);
    pending.close();
    assert.equal(pending.youtubePoll, null, "closing the dialog stops the poll");

    const unverifiable = resetDom();
    unverifiable.applyPayload(
      setupPayload({
        setup_complete: false,
        youtube_confirmed: false,
        youtube_verify: false,
        missing: ["youtube"],
      }),
    );
    unverifiable.root.hidden = false;
    unverifiable.syncYouTubePoll();
    assert.equal(unverifiable.youtubePoll, null, "no polling without verification");
  } finally {
    delete globalThis.fetch;
  }
});

test("Microphone instructions collapse once microphones are saved", () => {
  const popup = resetDom();
  popup.applyPayload(setupPayload({ mic_device_ids: [] }));
  assert.equal(el("mic-intro").hidden, false);
  assert.equal(el("state-mics").textContent, "Pending");
  assert.equal(el("mic-step-status").textContent, "No microphones saved yet.");

  popup.applyPayload(setupPayload({ mic_device_ids: ["mic-1"] }));
  assert.equal(el("mic-intro").hidden, true);
  assert.equal(el("state-mics").textContent, "Done");
  assert.equal(el("step-mics").classList.contains("done"), true);
  assert.equal(el("mic-step-status").textContent, "1 microphone saved.");
});

test("Cast setup reference hides once an App ID is saved", () => {
  const popup = resetDom();
  popup.applyPayload(setupPayload());
  assert.equal(el("cast-setup-ref").hidden, false);
  assert.equal(el("state-cast").textContent, "Off");

  const payload = setupPayload();
  payload.config.cast_app_id = "ABCD1234";
  popup.applyPayload(payload);
  assert.equal(el("cast-setup-ref").hidden, true);
  assert.equal(el("state-cast").textContent, "Configured");
  assert.equal(el("cast-app-id").value, "ABCD1234");
});

test("network confirmation updates both the guide step and the Guests card", () => {
  const popup = resetDom();
  popup.applyPayload(
    setupPayload({
      setup_complete: false,
      network_confirmed: false,
      missing: ["network"],
    }),
  );
  assert.equal(el("state-network").textContent, "Pending");
  assert.equal(el("network-confirm").disabled, false);
  assert.equal(el("step-network").classList.contains("done"), false);

  popup.applyPayload(
    setupPayload({ setup_complete: false, network_confirmed: true, missing: [] }),
  );
  assert.equal(el("state-network").textContent, "Done");
  assert.equal(el("network-confirm").disabled, true);
  assert.equal(el("network-confirm").textContent, "Checked");
  assert.equal(el("step-network").classList.contains("done"), true);
});

test("Get started vocal remover step markup carries the copy, pill, disclaimer and controls", () => {
  const popup = resetDom();
  const html = popup.root.innerHTML;
  assert.match(html, /id="step-remover"/);
  assert.match(
    html,
    /<h3>Vocal remover <span class="rec-pill" id="remover-step-pill">Recommended<\/span><\/h3>/,
  );
  assert.match(
    html,
    /SingSong can create instrumental versions of any song\. Requires a one-time ~8 GB download\./,
  );
  assert.match(html, /might not find one for every song you play\. The vocal remover creates an instrumental for any song\./);
  assert.match(html, /id="remover-step-install"[^>]*>Install vocal remover<\/button>/);
  assert.match(html, /id="remover-step-search"[^>]*>Use instrumental search instead<\/button>/);
  assert.match(html, /id="remover-step-playback"[^>]*>Open Playback<\/button>/);
  assert.doesNotMatch(html, /Four steps to get the party going/);
  assert.doesNotMatch(html, /Setup steps remaining/);
  assert.doesNotMatch(html, /id="setup-banner"/);
});

test("Get started vocal remover step follows install, search, speech-model and error states", () => {
  const popup = resetDom();
  popup.applyPayload(
    setupPayload({
      setup_complete: false,
      youtube_confirmed: true,
      lyrics_source: "qwen_asr",
      available: false,
      asr: { ready: false, installable: false },
      install: { state: "idle", percent: 0, stage: "", error: null },
      missing: ["vocal_remover", "microphones", "network"],
    }),
  );
  assert.equal(el("step-remover").classList.contains("done"), false);
  assert.equal(el("remover-step-pill").hidden, false);
  assert.equal(el("remover-step-copy").hidden, false);
  assert.equal(el("remover-step-warning").hidden, true);
  assert.equal(el("remover-step-status").hidden, true);
  assert.equal(el("remover-step-error").hidden, true);
  assert.equal(el("remover-step-install").hidden, false);
  assert.equal(el("remover-step-install").textContent, "Install vocal remover");
  assert.equal(el("remover-step-search").hidden, false);
  assert.equal(el("remover-step-playback").hidden, true);
  assert.equal(el("remover-step-progress").hidden, true);

  popup.applyPayload(
    setupPayload({
      setup_complete: false,
      youtube_confirmed: true,
      lyrics_source: "qwen_asr",
      available: false,
      asr: { ready: false, installable: false },
      install: { state: "installing", percent: 62, stage: "Downloading packages…", error: null },
      missing: ["vocal_remover", "microphones", "network"],
    }),
  );
  assert.equal(el("step-remover").classList.contains("done"), false);
  assert.equal(el("remover-step-progress").hidden, false);
  assert.equal(el("remover-step-fill").style.width, "62%");
  assert.equal(el("remover-step-stage").textContent, "Downloading packages… · 62%");
  assert.equal(el("remover-step-install").hidden, true);
  assert.equal(el("remover-step-search").hidden, true);

  popup.applyPayload(
    setupPayload({
      setup_complete: false,
      youtube_confirmed: true,
      lyrics_source: "qwen_asr",
      available: true,
      asr: { ready: true, installable: false },
      mic_device_ids: ["mic-1"],
      network_confirmed: true,
      missing: [],
    }),
  );
  assert.equal(el("step-remover").classList.contains("done"), true);
  assert.equal(el("remover-step-pill").hidden, true);
  assert.equal(el("remover-step-copy").hidden, true);
  assert.equal(el("remover-step-status").hidden, false);
  assert.equal(el("remover-step-status").textContent, "Installed in the SingSong data folder.");
  assert.equal(el("remover-step-install").hidden, true);
  assert.equal(el("remover-step-progress").hidden, true);

  popup.applyPayload(
    setupPayload({
      setup_complete: false,
      youtube_confirmed: true,
      lyrics_source: "qwen_asr",
      available: true,
      asr: { ready: false, installable: true },
      install: { state: "idle", percent: 0, stage: "", error: null },
      missing: ["vocal_remover", "microphones", "network"],
    }),
  );
  assert.equal(el("step-remover").classList.contains("done"), false);
  assert.equal(el("remover-step-status").textContent, "The Qwen3-ASR speech model is not installed yet.");
  assert.equal(el("remover-step-install").hidden, false);
  assert.equal(el("remover-step-install").textContent, "Install speech model");
  assert.equal(el("remover-step-search").hidden, false);

  popup.applyPayload(
    setupPayload({
      setup_complete: false,
      youtube_confirmed: true,
      backing_mode: "instrumental_search",
      lyrics_source: "qwen_asr",
      available: false,
      missing: ["microphones", "network"],
    }),
  );
  assert.equal(el("step-remover").classList.contains("done"), true);
  assert.equal(el("remover-step-warning").hidden, false);
  assert.equal(el("remover-step-copy").hidden, true);
  assert.equal(el("remover-step-install").hidden, false);
  assert.equal(el("remover-step-install").textContent, "Install vocal remover");
  assert.equal(el("remover-step-search").hidden, true);

  popup.applyPayload(
    setupPayload({
      setup_complete: false,
      youtube_confirmed: true,
      lyrics_source: "qwen_asr",
      available: false,
      install: { state: "error", percent: 0, stage: "", error: "disk full" },
      missing: ["vocal_remover", "microphones", "network"],
    }),
  );
  assert.equal(el("step-remover").classList.contains("done"), false);
  assert.equal(el("remover-step-error").hidden, false);
  assert.equal(el("remover-step-error").textContent, "Install failed: disk full");
  assert.equal(el("remover-step-install").textContent, "Retry install");
  assert.equal(el("remover-step-search").hidden, false);
});

test("the Get started vocal remover buttons PATCH backing mode and start the install", async () => {
  const requests = [];
  let mode = "vocal_remover";
  globalThis.fetch = async (path, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    requests.push({ path, method: options.method || "GET", body });
    if (body?.backing_mode) mode = body.backing_mode;
    return {
      ok: true,
      json: async () =>
        setupPayload({
          setup_complete: false,
          youtube_confirmed: true,
          backing_mode: mode,
          lyrics_source: "qwen_asr",
          available: false,
          missing: ["vocal_remover", "microphones", "network"],
        }),
    };
  };
  try {
    const popup = resetDom();
    popup.applyPayload(
      setupPayload({
        setup_complete: false,
        youtube_confirmed: true,
        backing_mode: "vocal_remover",
        lyrics_source: "qwen_asr",
        available: false,
        missing: ["vocal_remover", "microphones", "network"],
      }),
    );
    el("remover-step-search").emit("click");
    await nextTick();
    assert.deepEqual(requests, [
      { path: "/api/setup", method: "PATCH", body: { backing_mode: "instrumental_search" } },
    ]);
    assert.equal(mode, "instrumental_search");

    requests.length = 0;
    el("remover-step-install").emit("click");
    await nextTick();
    await nextTick();
    assert.deepEqual(requests, [
      { path: "/api/setup", method: "PATCH", body: { backing_mode: "vocal_remover" } },
      { path: "/api/remover/install", method: "POST", body: null },
    ]);
  } finally {
    delete globalThis.fetch;
  }
});

test("an install finishing while the dialog is open refreshes the Get started badge, banner and Finish button", async () => {
  let available = false;
  let asrReady = false;
  let missing = ["vocal_remover"];
  globalThis.fetch = async () => ({
    ok: true,
    json: async () =>
      setupPayload({
        setup_complete: false,
        youtube_confirmed: true,
        mic_device_ids: ["mic-1"],
        network_confirmed: true,
        lyrics_source: "qwen_asr",
        available,
        asr: { ready: asrReady, installable: !asrReady },
        install: available
          ? { state: "done", percent: 100, stage: "Installed", error: null }
          : { state: "installing", percent: 62, stage: "Downloading packages…", error: null },
        missing,
      }),
  });
  try {
    const popup = resetDom();
    popup.applyPayload(
      setupPayload({
        setup_complete: false,
        youtube_confirmed: true,
        mic_device_ids: ["mic-1"],
        network_confirmed: true,
        lyrics_source: "qwen_asr",
        available: false,
        install: { state: "installing", percent: 62, stage: "Downloading packages…", error: null },
        missing: ["vocal_remover"],
      }),
    );
    popup.selectTab("get-started");
    assert.equal(el("nav-get-started-count").textContent, "1");
    assert.equal(el("finish-setup").disabled, true);

    await popup.refreshRemoverState();
    assert.equal(el("remover-step-progress").hidden, false);

    available = true;
    asrReady = true;
    missing = [];
    await popup.refreshRemoverState();
    assert.equal(el("step-remover").classList.contains("done"), true);
    assert.equal(el("nav-get-started-count").hidden, true);
    assert.equal(el("finish-setup").disabled, false);
    assert.equal(el("finish-setup").hidden, false);
    popup.pollRemoverInstall(false);
  } finally {
    delete globalThis.fetch;
  }
});

test("Queue control toggle PATCHes guest_control and follows the saved config", async () => {
  const requests = [];
  let guestControl = false;
  globalThis.fetch = async (path, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    requests.push({ path, method: options.method || "GET", body });
    if (body && "guest_control" in body) guestControl = body.guest_control;
    return { ok: true, json: async () => setupPayload({ guest_control: guestControl }) };
  };
  const popup = resetDom();
  popup.applyPayload(setupPayload());
  assert.match(popup.root.innerHTML, /id="guest-control-card"/);
  assert.match(popup.root.innerHTML, /Let any guest control the playing song and remove any waiting song/);
  const toggle = el("guest-control-toggle");
  assert.equal(toggle.checked, false);

  toggle.checked = true;
  toggle.emit("change", { target: toggle });
  await nextTick();
  assert.deepEqual(requests, [
    { path: "/api/setup", method: "PATCH", body: { guest_control: true } },
  ]);
  assert.equal(el("guest-control-toggle").checked, true);
  assert.match(el("guest-control-status").textContent, /skip the playing song and remove any waiting song/);

  popup.applyPayload(setupPayload({ guest_control: false }));
  assert.equal(el("guest-control-toggle").checked, false);
});

test("the Appearance pane switches the theme and PATCHes /api/setup", async () => {
  const popup = resetDom();
  assert.match(popup.root.innerHTML, /id="tab-appearance" data-tab="appearance"/);

  popup.applyPayload(setupPayload({ theme: "midnight" }));
  const radios = () => popup.root.querySelectorAll('input[name="theme"]');
  assert.equal(radios().length, 5);
  assert.equal(radios().find((input) => input.value === "midnight").checked, true);
  assert.equal(radios().find((input) => input.value === "stage-lights").checked, false);

  const requests = [];
  globalThis.fetch = async (path, options = {}) => {
    requests.push({
      path: String(path),
      method: options.method || "GET",
      body: options.body ? JSON.parse(options.body) : null,
    });
    return { ok: true, status: 200, json: async () => setupPayload({ theme: "stage-lights" }) };
  };
  try {
    const pick = radios().find((input) => input.value === "stage-lights");
    pick.checked = true;
    el("theme-options").emit("change", { target: pick });
    await nextTick();
    assert.deepEqual(requests, [
      { path: "/api/setup", method: "PATCH", body: { theme: "stage-lights" } },
    ]);
    assert.equal(pick.checked, true);
    assert.equal(radios().find((input) => input.value === "midnight").checked, false);
    assert.equal(el("theme-status").textContent, "");
  } finally {
    delete globalThis.fetch;
  }
});

test("a failed theme PATCH restores the saved theme and radio", async () => {
  const popup = resetDom();
  popup.applyPayload(setupPayload({ theme: "midnight" }));
  globalThis.fetch = async () => ({
    ok: false,
    status: 422,
    json: async () => ({ detail: "theme: Input should be a valid literal" }),
  });
  try {
    const pick = popup.root
      .querySelectorAll('input[name="theme"]')
      .find((input) => input.value === "neon-arcade");
    pick.checked = true;
    el("theme-options").emit("change", { target: pick });
    assert.equal(globalThis.document.documentElement.dataset.theme, "neon-arcade");
    await nextTick();
    assert.equal(globalThis.document.documentElement.dataset.theme, "midnight");
    assert.equal(pick.checked, false);
    assert.match(el("theme-status").textContent, /theme: Input should be a valid literal/);
  } finally {
    delete globalThis.fetch;
  }
});

test("Display pane shows the Remote display address and copies it", async () => {
  const popup = resetDom();
  const html = popup.root.innerHTML;
  assert.match(html, /id="remote-display-card"/);
  assert.match(html, /id="display-url"/);
  assert.match(html, /id="copy-display-url"/);
  assert.match(html, />Remote display</);
  assert.match(html, /Open this address in the browser of a TV or another device on the same Wi-Fi/);
  assert.match(html, /audio and microphones stay on this device/);
  assert.match(html, /id="step-cast" hidden/);

  popup.applyPayload(setupPayload());
  assert.equal(el("display-url").textContent, "http://192.168.1.50:8765/display?room=ABCD");

  const moved = setupPayload();
  moved.display_url = "http://10.0.0.7:8765/display?room=ABCD";
  popup.applyPayload(moved);
  assert.equal(el("display-url").textContent, "http://10.0.0.7:8765/display?room=ABCD");

  const copied = [];
  globalThis.navigator.clipboard = {
    writeText: async (text) => {
      copied.push(text);
    },
  };
  try {
    await popup.copyDisplayUrl();
    assert.deepEqual(copied, ["http://10.0.0.7:8765/display?room=ABCD"]);
    assert.equal(el("display-url-status").textContent, "Copied to the clipboard.");
  } finally {
    delete globalThis.navigator.clipboard;
  }

  globalThis.navigator.clipboard = {
    writeText: async () => {
      throw new Error("clipboard denied");
    },
  };
  try {
    await popup.copyDisplayUrl();
    assert.equal(
      el("display-url-status").textContent,
      "Could not copy — select the address and copy it.",
    );
  } finally {
    delete globalThis.navigator.clipboard;
  }
});

test("Playback lists Vocal remover above Instrumental search", () => {
  const popup = resetDom();
  const html = popup.root.innerHTML;
  const remover = html.indexOf('id="backing-option-remover"');
  const search = html.indexOf('id="backing-option-search"');
  assert.ok(remover >= 0 && search >= 0, "both backing track options exist");
  assert.ok(remover < search, "Vocal remover sits above Instrumental search");
});

test("a config without backing_mode selects Vocal remover, the default", () => {
  const popup = resetDom();
  const payload = setupPayload();
  delete payload.config.backing_mode;
  popup.applyPayload(payload);
  assert.equal(el("backing-remover").checked, true);
  assert.equal(el("backing-search").checked, false);
  assert.equal(el("state-backing").textContent, "Vocal remover (local processing)");
  assert.equal(el("remover-location").hidden, false);
  assert.equal(el("lyrics-source").hidden, false);

  popup.applyPayload(setupPayload({ backing_mode: "instrumental_search" }));
  assert.equal(el("state-backing").textContent, "Instrumental search");
  assert.equal(el("backing-remover").checked, false);
  assert.equal(el("backing-search").checked, true);
  assert.equal(el("remover-location").hidden, true);
});

test("Show diagnostics turns into Close diagnostics and closes the panel", async () => {
  globalThis.fetch = async () => ({
    ok: true,
    json: async () => ({ text: "server: ok\nplatform: win32" }),
  });
  try {
    resetDom();
    const button = el("show-diagnostics");
    const panel = el("diagnostics");
    button.textContent = "Show diagnostics";
    panel.hidden = true;

    button.emit("click");
    await nextTick();
    assert.equal(panel.hidden, false);
    assert.equal(panel.textContent, "server: ok\nplatform: win32");
    assert.equal(button.textContent, "Close diagnostics");

    button.emit("click");
    await nextTick();
    assert.equal(panel.hidden, true);
    assert.equal(button.textContent, "Show diagnostics");
  } finally {
    delete globalThis.fetch;
  }
});

test("App tab cache buttons show cache sizes and refresh after clearing", async () => {
  const popup = resetDom();
  const requests = [];
  let sizes = { audio: 12345678, prep: 69632 };
  globalThis.fetch = async (path, options = {}) => {
    const method = options.method || "GET";
    requests.push(`${method} ${path}`);
    if (path === "/api/support/clear-cache") {
      sizes = { ...sizes, audio: 0 };
      return { ok: true, json: async () => ({ ok: true }) };
    }
    if (path === "/api/app") {
      return {
        ok: true,
        json: async () => ({
          app_version: "1.0.0",
          platform: "Windows",
          os_name: null,
          data_dir: "D:/data",
          logs_dir: "D:/data/logs",
          chrome_path: null,
          chrome_note: null,
          chrome_profile: null,
          autostart: { supported: true, enabled: false },
          caches: sizes,
        }),
      };
    }
    return { ok: true, json: async () => ({}) };
  };
  try {
    await popup.loadApp();
    assert.equal(el("clear-audio").textContent, "Clear audio cache - 11.8 MB");
    assert.equal(el("clear-prep").textContent, "Clear processing cache - 68 KB");
    el("clear-audio").emit("click", {});
    await nextTick();
    assert.deepEqual(requests, [
      "GET /api/app",
      "POST /api/support/clear-cache",
      "GET /api/app",
    ]);
    assert.equal(el("clear-audio").textContent, "Clear audio cache - 0 B");
    assert.equal(el("clear-prep").textContent, "Clear processing cache - 68 KB");
  } finally {
    delete globalThis.fetch;
  }
});

test("About shows only the GitHub repository link", () => {
  const popup = resetDom();
  const html = popup.root.innerHTML;
  assert.match(
    html,
    /<a href="https:\/\/github\.com\/DouglasHalse\/singsong" target="_blank" rel="noopener">github\.com\/DouglasHalse\/singsong<\/a>/,
  );
  assert.ok(!html.includes("Hermes Agent"));
  assert.ok(!html.includes("THIRD_PARTY_NOTICES"));
});


test("Force generated lyrics checkbox renders from config and PATCHes the toggle", async () => {
  const requests = [];
  let force = false;
  globalThis.fetch = async (path, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    requests.push({ path, method: options.method || "GET", body });
    force = body?.force_generated_lyrics ?? force;
    return {
      ok: true,
      json: async () => setupPayload({ backing_mode: "vocal_remover", force_generated_lyrics: force }),
    };
  };
  try {
    const popup = resetDom();
    popup.applyPayload(setupPayload({ backing_mode: "vocal_remover", force_generated_lyrics: false }));
    assert.equal(el("lyrics-force").checked, false);
    popup.applyPayload(setupPayload({ backing_mode: "vocal_remover", force_generated_lyrics: true }));
    assert.equal(el("lyrics-force").checked, true);
    popup.applyPayload(setupPayload({ backing_mode: "vocal_remover", force_generated_lyrics: false }));
    assert.equal(el("lyrics-force").checked, false);

    const target = {
      checked: true,
      closest: (selector) => (selector === "#lyrics-force" ? target : null),
    };
    el("lyrics-source").emit("change", { target });
    await nextTick();
    assert.deepEqual(requests, [
      { path: "/api/setup", method: "PATCH", body: { force_generated_lyrics: true } },
    ]);
    assert.equal(el("lyrics-force").checked, true);

    popup.applyPayload(setupPayload({ backing_mode: "instrumental_search" }));
    assert.equal(el("lyrics-source").hidden, true);
  } finally {
    delete globalThis.fetch;
  }
});

function fakeMixer(channels = [{ label: "Logitech USB Microphone Mono" }]) {
  return {
    channels,
    monitorOutput: true,
    outputLevels: [1, 1],
    async start() {},
    setGain() {},
    setMuted() {},
    setOutputLevel(index, value) {
      this.outputLevels[index] = value;
    },
    setMonitorOutput(value) {
      this.monitorOutput = value;
    },
  };
}

test("starting microphones hands monitoring to the server when PipeWire takes over", async () => {
  const requests = [];
  globalThis.fetch = async (path, options = {}) => {
    requests.push({
      path,
      method: options.method || "GET",
      body: options.body ? JSON.parse(options.body) : null,
    });
    return { ok: true, json: async () => ({ mode: "pipewire" }) };
  };
  try {
    const popup = resetDom();
    popup.mixer = fakeMixer();
    popup.gains = [0.5, 1];
    popup.mutes = [false, false];
    assert.equal(await popup.startMixer(["mic-1"]), true);
    assert.deepEqual(requests, [
      {
        path: "/api/mics/monitor",
        method: "POST",
        body: {
          mics: [{ label: "Logitech USB Microphone Mono" }],
          gains: [0.5],
          mutes: [false],
        },
      },
    ]);
    assert.equal(popup.nativeMonitor, true);
    assert.equal(popup.mixer.monitorOutput, false);
  } finally {
    delete globalThis.fetch;
  }
});

test("a browser fallback answer keeps the Web Audio monitor connected", async () => {
  globalThis.fetch = async () => ({ ok: true, json: async () => ({ mode: "browser" }) });
  try {
    const popup = resetDom();
    popup.mixer = fakeMixer();
    assert.equal(await popup.startMixer(["mic-1"]), true);
    assert.equal(popup.nativeMonitor, false);
    assert.equal(popup.mixer.monitorOutput, true);
  } finally {
    delete globalThis.fetch;
  }
});

test("a failed monitor request falls back to the browser monitor", async () => {
  globalThis.fetch = async () => ({ ok: false, json: async () => ({ detail: "nope" }) });
  try {
    const popup = resetDom();
    popup.mixer = fakeMixer();
    assert.equal(await popup.startMixer(["mic-1"]), true);
    assert.equal(popup.nativeMonitor, false);
    assert.equal(popup.mixer.monitorOutput, true);
  } finally {
    delete globalThis.fetch;
  }
});

test("gain changes sync to the native monitor after it takes over", async () => {
  const requests = [];
  globalThis.fetch = async (path, options = {}) => {
    requests.push({
      path,
      method: options.method || "GET",
      body: options.body ? JSON.parse(options.body) : null,
    });
    return { ok: true, json: async () => ({ mode: "pipewire" }) };
  };
  try {
    const popup = resetDom();
    popup.mixer = fakeMixer([{ label: "Mic A" }, { label: "Mic B" }]);
    await popup.startMixer(["mic-1", "mic-2"]);
    requests.length = 0;
    popup.gains[1] = 0.25;
    popup.scheduleMonitorSync();
    assert.equal(requests.length, 0);
    await new Promise((resolve) => setTimeout(resolve, 150));
    assert.deepEqual(requests, [
      {
        path: "/api/mics/monitor",
        method: "POST",
        body: {
          mics: [{ label: "Mic A" }, { label: "Mic B" }],
          gains: [1, 0.25],
          mutes: [false, false],
        },
      },
    ]);
  } finally {
    delete globalThis.fetch;
  }
});

test("browser fallback clears the native monitor and restores the browser output", async () => {
  const requests = [];
  globalThis.fetch = async (path, options = {}) => {
    requests.push({ path, method: options.method || "GET" });
    return { ok: true, json: async () => ({ mode: "browser" }) };
  };
  try {
    const popup = resetDom();
    popup.mixer = fakeMixer([]);
    popup.mixer.monitorOutput = false;
    popup.nativeMonitor = true;
    await popup.stopNativeMonitor();
    assert.deepEqual(requests, [{ path: "/api/mics/monitor", method: "DELETE" }]);
    assert.equal(popup.nativeMonitor, false);
    assert.equal(popup.mixer.monitorOutput, true);
  } finally {
    delete globalThis.fetch;
  }
});

test("wasapi mode also hands monitoring to the server", async () => {
  globalThis.fetch = async () => ({ ok: true, json: async () => ({ mode: "wasapi" }) });
  try {
    const popup = resetDom();
    popup.mixer = fakeMixer();
    assert.equal(await popup.startMixer(["mic-1"]), true);
    assert.equal(popup.nativeMonitor, true);
    assert.equal(popup.mixer.monitorOutput, false);
  } finally {
    delete globalThis.fetch;
  }
});


test("a saved microphone missing from the device list shows as not connected", async () => {
  const popup = resetDom();
  popup.mixer = {
    ...fakeMixer([]),
    listInputs: async () => [{ deviceId: "mic-new", label: "USB Mic" }],
  };
  popup.applyPayload(setupPayload({ mic_device_ids: ["stale-id"] }));
  await popup.askPermission();
  assert.match(
    el("mic-select-0").innerHTML,
    /<option value="stale-id" selected>Saved microphone — not connected<\/option>/,
  );
  assert.match(el("mic-select-1").innerHTML, /^<option value="">Off<\/option>/);
});

test("a pick in Mic 2 saves when Mic 1's saved microphone is not connected", async () => {
  const requests = [];
  globalThis.fetch = async (path, options = {}) => {
    requests.push({
      path,
      method: options.method || "GET",
      body: options.body ? JSON.parse(options.body) : null,
    });
    return { ok: true, json: async () => setupPayload({ mic_device_ids: ["mic-new"] }) };
  };
  try {
    const popup = resetDom();
    popup.mixer = {
      ...fakeMixer([]),
      listInputs: async () => [{ deviceId: "mic-new", label: "USB Mic" }],
    };
    popup.applyPayload(setupPayload({ mic_device_ids: ["stale-id"] }));
    await popup.askPermission();
    el("mic-select-0").value = "stale-id";
    el("mic-select-1").value = "mic-new";
    await popup.saveMics();
    assert.deepEqual(requests, [
      { path: "/api/setup", method: "PATCH", body: { mic_device_ids: ["mic-new"] } },
    ]);
    assert.equal(el("mic-select-error").textContent, "");
    assert.equal(el("mic-select-status").textContent, "Microphones saved.");
    assert.match(el("mic-select-0").innerHTML, /value="mic-new" selected/);
    assert.match(el("mic-select-1").innerHTML, /^<option value="">Off<\/option>/);
  } finally {
    delete globalThis.fetch;
  }
});

test("another /api/setup response keeps a pending microphone pick", async () => {
  const popup = resetDom();
  popup.mixer = {
    ...fakeMixer([]),
    listInputs: async () => [
      { deviceId: "mic-a", label: "Mic A" },
      { deviceId: "mic-b", label: "Mic B" },
    ],
  };
  popup.applyPayload(setupPayload({ mic_device_ids: ["mic-a"] }));
  await popup.askPermission();
  el("mic-select-0").value = "mic-a";
  el("mic-select-1").value = "mic-b";
  popup.applyPayload(setupPayload({ mic_device_ids: ["mic-a"], guest_control: true }));
  assert.match(el("mic-select-1").innerHTML, /value="mic-b" selected/);
  assert.match(el("mic-select-0").innerHTML, /value="mic-a" selected/);
});

test("picking the same microphone in both slots clears the other slot and saves one id", async () => {
  const requests = [];
  globalThis.fetch = async (path, options = {}) => {
    requests.push({
      path,
      method: options.method || "GET",
      body: options.body ? JSON.parse(options.body) : null,
    });
    return { ok: true, json: async () => setupPayload({ mic_device_ids: ["mic-a"] }) };
  };
  try {
    const popup = resetDom();
    popup.mixer = {
      ...fakeMixer([]),
      listInputs: async () => [
        { deviceId: "mic-a", label: "Mic A" },
        { deviceId: "mic-b", label: "Mic B" },
      ],
    };
    popup.applyPayload(setupPayload({ mic_device_ids: ["mic-a"] }));
    await popup.askPermission();
    el("mic-select-0").value = "mic-a";
    el("mic-select-1").value = "mic-a";
    el("mic-select-1").emit("change");
    assert.equal(el("mic-select-0").value, "");
    el("mic-select-0").value = "mic-a";
    el("mic-select-1").value = "mic-a";
    await popup.saveMics();
    assert.deepEqual(requests[0].body, { mic_device_ids: ["mic-a"] });
  } finally {
    delete globalThis.fetch;
  }
});

test("a microphone plugged in after Enable microphone access appears after devicechange", async () => {
  const listeners = {};
  const media = {
    addEventListener(type, fn) {
      (listeners[type] ||= []).push(fn);
    },
    enumerateDevices: async () => [
      { kind: "audioinput", deviceId: "mic-a", label: "Mic A" },
      { kind: "audioinput", deviceId: "mic-new", label: "USB Mic" },
    ],
  };
  const originalNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: { mediaDevices: media },
  });
  try {
    const popup = resetDom();
    popup.mixer = {
      ...fakeMixer([]),
      listInputs: async () => [{ deviceId: "mic-a", label: "Mic A" }],
      enumerateInputs: async () =>
        (await media.enumerateDevices()).map(({ deviceId, label }) => ({ deviceId, label })),
    };
    popup.applyPayload(setupPayload({ mic_device_ids: ["mic-a"] }));
    await popup.askPermission();
    assert.doesNotMatch(el("mic-select-1").innerHTML, /mic-new/);
    el("mic-select-0").value = "mic-a";
    for (const listener of listeners.devicechange || []) listener();
    await new Promise((resolve) => setTimeout(resolve, 0));
    assert.match(el("mic-select-1").innerHTML, /value="mic-new"/);
    assert.match(el("mic-select-0").innerHTML, /value="mic-a" selected/);
  } finally {
    if (originalNavigator) Object.defineProperty(globalThis, "navigator", originalNavigator);
  }
});

test("the live mix skips a saved microphone that is no longer listed", async () => {
  globalThis.fetch = async () => ({ ok: true, json: async () => ({ mode: "browser" }) });
  try {
    const started = [];
    const popup = resetDom();
    popup.mixer = {
      ...fakeMixer([]),
      listInputs: async () => [{ deviceId: "mic-a", label: "Mic A" }],
      async start(ids) {
        started.push(ids);
      },
    };
    await popup.askPermission();
    assert.equal(await popup.startMixer(["gone", "mic-a"]), true);
    assert.deepEqual(started, [["mic-a"]]);
    assert.equal(await popup.startMixer(["gone"]), false);
    assert.deepEqual(started, [["mic-a"]]);
  } finally {
    delete globalThis.fetch;
  }
});

test("the Microphones pane carries the delay test card", () => {
  const popup = resetDom();
  const html = popup.root.innerHTML;
  assert.match(html, /id="mic-delay-card"/);
  assert.match(html, /<h3>Delay test<\/h3>/);
  assert.match(html, /id="mic-delay-run"[^>]*>Play test tone</);
  assert.match(html, /id="mic-delay-results" hidden/);
});

test("delayResultMarkup renders milliseconds or no response", () => {
  assert.equal(
    delayResultMarkup({ label: "Mic 1", ms: 186.6 }),
    '<div class="delay-row"><span class="mic-label">Mic 1</span><span class="delay-value">187 ms</span></div>',
  );
  assert.equal(
    delayResultMarkup({ label: "Mic 2", ms: null }),
    '<div class="delay-row"><span class="mic-label">Mic 2</span><span class="delay-value is-missing">No response</span></div>',
  );
});

test("the delay test stays idle until microphones are running", () => {
  const popup = resetDom();
  popup.applyPayload(setupPayload({ mic_device_ids: ["mic-1"] }));
  assert.equal(el("mic-delay-run").disabled, true);
  assert.equal(el("mic-delay-run").textContent, "Play test tone");
  assert.equal(el("mic-delay-status").textContent, "Enable microphones first.");
  assert.equal(el("mic-delay-results").hidden, true);

  popup.mixer = fakeMixer([{ label: "Mic A", source: "src-a" }]);
  popup.setMicMode("test");
  assert.equal(el("mic-delay-run").disabled, false);
  assert.equal(el("mic-delay-status").textContent, "");
});

test("the delay test silences the browser monitor while measuring and restores it", async () => {
  const popup = resetDom();
  popup.mixer = fakeMixer([
    { label: "Mic A", source: "src-a" },
    { label: "Mic B", source: "src-b" },
  ]);
  popup.mixer.ctx = { id: "ctx" };
  let during = null;
  let sources = null;
  popup.measureDelay = async (ctx, list) => {
    during = popup.mixer.monitorOutput;
    sources = list;
    assert.equal(popup.delayRunning, true);
    assert.equal(el("mic-delay-run").disabled, true);
    assert.equal(el("mic-delay-run").textContent, "Playing tone…");
    return [187.4, null];
  };
  await popup.runDelayTest();
  assert.equal(during, false);
  assert.deepEqual(sources, ["src-a", "src-b"]);
  assert.equal(popup.mixer.monitorOutput, true);
  assert.equal(popup.delayRunning, false);
  assert.equal(el("mic-delay-run").disabled, false);
  assert.equal(el("mic-delay-run").textContent, "Play test tone");
  assert.equal(el("mic-delay-status").textContent, "");
  assert.equal(el("mic-delay-results").hidden, false);
  assert.match(
    el("mic-delay-results").innerHTML,
    /<span class="mic-label">Mic 1<\/span><span class="delay-value">187 ms<\/span>/,
  );
  assert.match(
    el("mic-delay-results").innerHTML,
    /<span class="mic-label">Mic 2<\/span><span class="delay-value is-missing">No response<\/span>/,
  );
});

test("the delay test pauses the native monitor before measuring and restores it afterwards", async () => {
  const requests = [];
  globalThis.fetch = async (path, options = {}) => {
    requests.push({
      path,
      method: options.method || "GET",
      body: options.body ? JSON.parse(options.body) : null,
    });
    return { ok: true, json: async () => ({ mode: "pipewire" }) };
  };
  try {
    const popup = resetDom();
    popup.mixer = fakeMixer([{ label: "Mic A", source: "src-a" }]);
    popup.mixer.ctx = {};
    popup.mixer.monitorOutput = false;
    popup.nativeMonitor = true;
    let atMeasure = null;
    let during = null;
    popup.measureDelay = async () => {
      atMeasure = requests.map((r) => `${r.method} ${r.path}`);
      during = popup.mixer.monitorOutput;
      return [168];
    };
    await popup.runDelayTest();
    assert.deepEqual(atMeasure, ["DELETE /api/mics/monitor"]);
    assert.equal(during, false);
    assert.deepEqual(
      requests.map((r) => `${r.method} ${r.path}`),
      ["DELETE /api/mics/monitor", "POST /api/mics/monitor"],
    );
    assert.deepEqual(requests[1].body, { mics: [{ label: "Mic A" }], gains: [1], mutes: [false] });
    assert.equal(popup.nativeMonitor, true);
    assert.equal(popup.mixer.monitorOutput, false);
    assert.match(el("mic-delay-results").innerHTML, /168 ms/);
  } finally {
    delete globalThis.fetch;
  }
});

test("the delay test stops when the native monitor cannot be paused", async () => {
  globalThis.fetch = async () => ({ ok: false, json: async () => ({ detail: "nope" }) });
  try {
    const popup = resetDom();
    popup.mixer = fakeMixer([{ label: "Mic A", source: "src-a" }]);
    popup.mixer.ctx = {};
    popup.mixer.monitorOutput = false;
    popup.nativeMonitor = true;
    let measured = false;
    popup.measureDelay = async () => {
      measured = true;
      return [100];
    };
    await popup.runDelayTest();
    assert.equal(measured, false);
    assert.equal(el("mic-delay-status").textContent, "Could not pause microphone monitoring.");
    assert.equal(popup.nativeMonitor, true);
    assert.equal(popup.mixer.monitorOutput, false);
    assert.equal(el("mic-delay-run").disabled, false);
    assert.equal(el("mic-delay-results").hidden, true);
  } finally {
    delete globalThis.fetch;
  }
});

test("the delay test reports a failed measurement and still restores the monitor", async () => {
  const popup = resetDom();
  popup.mixer = fakeMixer([{ label: "Mic A", source: "src-a" }]);
  popup.mixer.ctx = {};
  popup.measureDelay = async () => {
    throw new Error("no worklet");
  };
  await popup.runDelayTest();
  assert.equal(el("mic-delay-status").textContent, "Could not run the delay test.");
  assert.equal(popup.mixer.monitorOutput, true);
  assert.equal(el("mic-delay-results").hidden, true);
  assert.equal(el("mic-delay-run").disabled, false);
});

test("restarting the microphones clears a previous delay result", async () => {
  globalThis.fetch = async () => ({ ok: true, json: async () => ({ mode: "browser" }) });
  try {
    const popup = resetDom();
    popup.mixer = fakeMixer([{ label: "Mic A", source: "src-a" }]);
    popup.mixer.ctx = {};
    popup.measureDelay = async () => [150];
    await popup.runDelayTest();
    assert.equal(el("mic-delay-results").hidden, false);
    assert.equal(await popup.startMixer(["mic-1"]), true);
    assert.equal(el("mic-delay-results").hidden, true);
    assert.equal(popup.delayResults, null);
  } finally {
    delete globalThis.fetch;
  }
});

test("the host mix mic levels scale each microphone's monitor output and native monitor gain", async () => {
  const requests = [];
  globalThis.fetch = async (path, options = {}) => {
    requests.push({
      path,
      method: options.method || "GET",
      body: options.body ? JSON.parse(options.body) : null,
    });
    return { ok: true, json: async () => ({ mode: "pipewire" }) };
  };
  try {
    const popup = resetDom();
    popup.mixer = fakeMixer([{ label: "Mic A" }, { label: "Mic B" }]);
    popup.gains = [0.8, 1.5];
    popup.setMicLevels([0.5, 0.25]);
    assert.deepEqual(popup.micLevels, [0.5, 0.25]);
    assert.deepEqual(popup.mixer.outputLevels, [0.5, 0.25]);

    assert.equal(await popup.startMixer(["mic-1", "mic-2"]), true);
    assert.deepEqual(popup.mixer.outputLevels, [0.5, 0.25]);
    assert.deepEqual(requests.at(-1).body.gains, [0.4, 0.375]);

    requests.length = 0;
    popup.setMicLevels([0.25, 1]);
    assert.deepEqual(popup.mixer.outputLevels, [0.25, 1]);
    await new Promise((resolve) => setTimeout(resolve, 150));
    assert.deepEqual(requests.at(-1).body.gains, [0.2, 1.5]);

    // Out-of-range levels clamp into 0..1; a missing second level reads full volume.
    popup.setMicLevels([3]);
    assert.deepEqual(popup.micLevels, [1, 1]);
    assert.deepEqual(popup.mixer.outputLevels, [1, 1]);
    popup.setMicLevels(["nope", -2]);
    assert.deepEqual(popup.micLevels, [1, 0]);
    assert.deepEqual(popup.mixer.outputLevels, [1, 0]);
    await new Promise((resolve) => setTimeout(resolve, 150));
  } finally {
    delete globalThis.fetch;
  }
});

test("the delay test card shows the native monitor delay from the server", async () => {
  globalThis.fetch = async () => ({
    ok: true,
    json: async () => ({ mode: "wasapi", latency_ms: 64 }),
  });
  try {
    const popup = resetDom();
    popup.mixer = fakeMixer([{ label: "Mic A", source: "src-a" }]);
    popup.mixer.ctx = {};
    popup.setMicMode("test");
    assert.equal(el("mic-delay-monitor").hidden, true);

    await popup.syncNativeMonitor();
    assert.equal(el("mic-delay-monitor").hidden, false);
    assert.equal(el("mic-delay-monitor").textContent, "Monitor delay 64 ms (WASAPI)");
    assert.equal(popup.monitorLatencyMs, 64);
  } finally {
    delete globalThis.fetch;
  }
});

test("the monitor delay line names PipeWire and clears on the browser monitor", async () => {
  let answer = { mode: "pipewire", latency_ms: 20.4 };
  globalThis.fetch = async () => ({ ok: true, json: async () => answer });
  try {
    const popup = resetDom();
    popup.mixer = fakeMixer([{ label: "Mic A", source: "src-a" }]);
    popup.mixer.ctx = {};
    popup.setMicMode("test");

    await popup.syncNativeMonitor();
    assert.equal(el("mic-delay-monitor").textContent, "Monitor delay 20 ms (PipeWire)");

    answer = { mode: "browser" };
    await popup.syncNativeMonitor();
    assert.equal(el("mic-delay-monitor").hidden, true);
    assert.equal(el("mic-delay-monitor").textContent, "");
    assert.equal(popup.monitorLatencyMs, null);
  } finally {
    delete globalThis.fetch;
  }
});

test("stopping the native monitor clears the delay line", async () => {
  globalThis.fetch = async (path, options = {}) => ({
    ok: true,
    json: async () =>
      options.method === "DELETE"
        ? { mode: "browser", latency_ms: null }
        : { mode: "wasapi", latency_ms: 64 },
  });
  try {
    const popup = resetDom();
    popup.mixer = fakeMixer([{ label: "Mic A", source: "src-a" }]);
    popup.mixer.ctx = {};
    popup.setMicMode("test");
    await popup.syncNativeMonitor();
    assert.equal(el("mic-delay-monitor").hidden, false);

    await popup.stopNativeMonitor();
    assert.equal(el("mic-delay-monitor").hidden, true);
    assert.equal(el("mic-delay-monitor").textContent, "");
    assert.equal(popup.monitorLatencyMs, null);
  } finally {
    delete globalThis.fetch;
  }
});
