import test from "node:test";
import assert from "node:assert/strict";

// Minimal DOM for host-popup.js, enough to construct HostPopup and drive the remote-processing
// status path (applyPayload → renderBacking → renderRemoverLocation → probeRemoteServer) plus the
// click-through open("setup", { reveal }).
class FakeElement {
  constructor(id = "") {
    this.id = id;
    this.hidden = false;
    this.disabled = false;
    this.checked = false;
    this.value = "";
    this.textContent = "";
    this.title = "";
    this.tagName = "DIV";
    this.dataset = {};
    this.style = {};
    this.focusCalls = [];
    this.scrollCalls = [];
    this._html = "";
    this._listeners = {};
    this.classList = { toggle() {}, add() {}, remove() {}, contains: () => false };
  }
  get innerHTML() {
    return this._html;
  }
  set innerHTML(html) {
    this._html = String(html);
  }
  get firstChild() {
    return this._html.length ? {} : null;
  }
  querySelector(selector) {
    return globalThis.document.querySelector(selector);
  }
  querySelectorAll() {
    return [];
  }
  addEventListener(type, fn) {
    (this._listeners[type] ||= []).push(fn);
  }
  emit(type, event = { type }) {
    for (const fn of this._listeners[type] || []) fn(event);
  }
  setAttribute() {}
  focus(options = true) {
    this.focusCalls.push(options);
  }
  scrollIntoView(options) {
    this.scrollCalls.push(options);
  }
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

const { HostPopup, remotePillView } = await import(
  "../../singsong/web/static/js/host-popup.js"
);
const { mountRemoteStatusPill } = await import(
  "../../singsong/web/static/js/remote-status-pill.js"
);

const nextTick = () => new Promise((resolve) => setTimeout(resolve, 0));

function setupPayload({
  backing_mode = "vocal_remover",
  location = "local",
  url = null,
  token = null,
  available = false,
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
      lyrics_source: "raw_whisper",
      llm_base_url: null,
      llm_model: null,
      remover_location: location,
      remover_remote_url: url,
      remover_remote_token: token,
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
      llm: false,
      installable: !available,
      install: { state: "idle", percent: 0, stage: "", error: null },
      local: {
        available,
        reason: available ? null : "Vocal remover is not installed yet.",
      },
      remote: { configured: Boolean(url), url },
    },
  };
}

function makePopup(onRemoteStateChange) {
  ids = new Map();
  return new HostPopup(new FakeElement("root"), { onRemoteStateChange });
}

test("remotePillView hides the pill unless Vocal remover uses Remote processing with a URL", () => {
  const removerFor = (config) => ({
    remote: {
      configured: Boolean(config?.remover_remote_url),
      url: config?.remover_remote_url ?? null,
    },
  });
  for (const config of [
    undefined,
    { backing_mode: "instrumental_search", remover_location: "remote", remover_remote_url: "https://a" },
    { backing_mode: "vocal_remover", remover_location: "local", remover_remote_url: "https://a" },
    { backing_mode: "vocal_remover", remover_location: "remote", remover_remote_url: null },
    { backing_mode: "vocal_remover", remover_location: "remote", remover_remote_url: "  " },
  ]) {
    assert.deepEqual(remotePillView(config, removerFor(config), null), {
      hidden: true,
      state: "idle",
      url: "",
      message: "",
      version: "",
    });
  }
});

test("remotePillView maps the setup pill probe result onto the header pill props", () => {
  const config = {
    backing_mode: "vocal_remover",
    remover_location: "remote",
    remover_remote_url: "http://100.98.113.89:8790",
    remover_remote_token: "s3cret",
  };
  const remover = { remote: { configured: true, url: config.remover_remote_url } };
  const key = "http://100.98.113.89:8790\ns3cret";

  // Configured but not probed yet: the probe is about to run.
  assert.deepEqual(remotePillView(config, remover, null), {
    hidden: false,
    state: "checking",
    url: "http://100.98.113.89:8790",
    message: "",
    version: "",
  });

  assert.deepEqual(
    remotePillView(config, remover, {
      key,
      state: "ok",
      message: "Remote vocal remover ready.",
      version: "0.3.8",
    }),
    {
      hidden: false,
      state: "ok",
      url: "http://100.98.113.89:8790",
      message: "Remote vocal remover ready.",
      version: "0.3.8",
    },
  );

  assert.equal(
    remotePillView(config, remover, { key, state: "error", message: "timed out", version: "" })
      .state,
    "error",
  );

  // A probe answering for an older URL/token is stale: show checking until the new probe returns.
  assert.equal(
    remotePillView(config, remover, { key: "http://old\n", state: "ok", message: "", version: "1" })
      .state,
    "checking",
  );

  // An unkeyed probe records a failed save and is shown as an error.
  const failedSave = remotePillView(config, remover, {
    key: null,
    state: "error",
    message: "Could not save the server settings.",
    version: "",
  });
  assert.equal(failedSave.state, "error");
  assert.equal(failedSave.message, "Could not save the server settings.");
});

test("HostPopup pushes live remote state to the header pill for each transition", async () => {
  const seen = [];
  globalThis.fetch = async (path) => {
    if (path === "/api/remover/remote/test") {
      return {
        ok: true,
        json: async () => ({
          ok: true,
          message: "Remote vocal remover ready (0.3.0; LLM lyrics enabled).",
          version: "0.3.0",
        }),
      };
    }
    throw new Error(`unexpected ${path}`);
  };
  try {
    const popup = makePopup((state) => seen.push(state));
    const configured = setupPayload({
      location: "remote",
      url: "https://singsong.example.com",
    });

    popup.applyPayload(configured);
    assert.deepEqual(seen.at(-1), {
      hidden: false,
      state: "checking",
      url: "https://singsong.example.com",
      message: "",
      version: "",
    });

    await nextTick();
    await nextTick();
    assert.deepEqual(seen.at(-1), {
      hidden: false,
      state: "ok",
      url: "https://singsong.example.com",
      message: "Remote vocal remover ready (0.3.0; LLM lyrics enabled).",
      version: "0.3.0",
    });

    // Re-applying the same payload does not re-emit or re-probe.
    const before = seen.length;
    popup.applyPayload(configured);
    await nextTick();
    assert.equal(seen.length, before);

    // Switching the backing source away from Vocal remover hides the pill.
    popup.applyPayload(setupPayload({ backing_mode: "instrumental_search", location: "remote", url: "https://singsong.example.com" }));
    assert.equal(seen.at(-1).hidden, true);

    // Back to Vocal remover with Local processing: still hidden.
    popup.applyPayload(setupPayload({ location: "local", url: "https://singsong.example.com" }));
    assert.equal(seen.at(-1).hidden, true);
  } finally {
    delete globalThis.fetch;
  }
});

test("HostPopup pushes a failed remote probe as the error state", async () => {
  const seen = [];
  globalThis.fetch = async (path) => {
    assert.equal(path, "/api/remover/remote/test");
    return {
      ok: true,
      json: async () => ({
        ok: false,
        message: "Could not reach https://singsong.example.com: timed out",
      }),
    };
  };
  try {
    const popup = makePopup((state) => seen.push(state));
    popup.applyPayload(setupPayload({ location: "remote", url: "https://singsong.example.com" }));
    assert.equal(seen.at(-1).state, "checking");
    await nextTick();
    await nextTick();
    assert.deepEqual(seen.at(-1), {
      hidden: false,
      state: "error",
      url: "https://singsong.example.com",
      message: "Could not reach https://singsong.example.com: timed out",
      version: "",
    });
  } finally {
    delete globalThis.fetch;
  }
});

test("saving a remote server in Setup shows the pill and re-probes without a reload", async () => {
  const seen = [];
  let payload = setupPayload({ location: "remote" });
  globalThis.fetch = async (path, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    if (path === "/api/remover/remote/test") {
      return {
        ok: true,
        json: async () => ({ ok: true, message: "Remote vocal remover ready.", version: "0.3.8" }),
      };
    }
    assert.equal(path, "/api/setup");
    if (body && "remover_remote_url" in body) {
      payload = setupPayload({
        location: "remote",
        url: body.remover_remote_url,
        token: body.remover_remote_token,
      });
    }
    return { ok: true, json: async () => payload };
  };
  try {
    const popup = makePopup((state) => seen.push(state));
    popup.applyPayload(payload);
    // Remote processing selected without a server URL: hidden like an unconfigured mic pill.
    assert.equal(seen.at(-1).hidden, true);
    assert.equal(el("remover-remote-status").dataset.state, "idle");

    el("remover-remote-url").value = " singsong.douglashalse.com ";
    el("remover-remote-token").value = "";
    const target = { closest: (selector) => (selector === "#remover-remote-url" ? target : null) };
    el("remover-location").emit("change", { target });
    await nextTick();
    await nextTick();
    await nextTick();

    assert.deepEqual(
      seen.filter((state) => !state.hidden).map((state) => state.state),
      ["checking", "ok"],
    );
    assert.equal(seen.at(-1).url, "singsong.douglashalse.com");
    assert.equal(seen.at(-1).version, "0.3.8");
  } finally {
    delete globalThis.fetch;
  }
});

test("clicking the header pill opens Setup at the Processing section", async () => {
  const payload = setupPayload({ location: "remote", url: "https://singsong.example.com" });
  globalThis.fetch = async (path) => {
    if (path === "/api/remover/remote/test") {
      return { ok: true, json: async () => ({ ok: true, message: "ready", version: "0.3.8" }) };
    }
    assert.equal(path, "/api/setup");
    return { ok: true, json: async () => payload };
  };
  try {
    const popup = makePopup();
    const button = new FakeElement("remote-pill");
    button.tagName = "BUTTON";
    const pill = mountRemoteStatusPill(button, {
      onActivate: () => popup.open("setup", { reveal: "#remover-location" }),
    });
    pill.update({ hidden: false, state: "ok", url: "https://singsong.example.com" });
    assert.equal(button.dataset.state, "ok");

    assert.equal(popup.root.hidden, false); // isOpen is true on the fake root already
    popup.root.hidden = true;
    button.emit("click");
    await nextTick();
    await nextTick();

    assert.equal(popup.root.hidden, false);
    assert.equal(el("remover-location").hidden, false);
    assert.deepEqual(el("remover-location").scrollCalls, [{ block: "start" }]);
    assert.deepEqual(el("remover-location").focusCalls, [{ preventScroll: true }]);
  } finally {
    delete globalThis.fetch;
  }
});

test("opening Setup without a reveal target does not scroll the popup", async () => {
  const payload = setupPayload({ location: "remote", url: "https://singsong.example.com" });
  globalThis.fetch = async (path) => {
    if (path === "/api/remover/remote/test") {
      return { ok: true, json: async () => ({ ok: true, message: "ready", version: "0.3.8" }) };
    }
    return { ok: true, json: async () => payload };
  };
  try {
    const popup = makePopup();
    await popup.open("setup");
    assert.deepEqual(el("remover-location").scrollCalls, []);
  } finally {
    delete globalThis.fetch;
  }
});
