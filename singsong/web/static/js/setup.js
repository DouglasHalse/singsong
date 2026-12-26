import { MicMixer } from "./mics.js";
import { describeFirewall, firewallResultMessage } from "./setup-helpers.js";
import { esc } from "./shared.js";

const $ = (selector) => document.querySelector(selector);
const mixer = new MicMixer();
let info = null;
let devices = [];

function detailMessage(data, fallback) {
  if (typeof data?.detail === "string") return data.detail;
  if (data?.detail?.message) return data.detail.message;
  if (Array.isArray(data?.detail)) return "The request was not valid.";
  return fallback;
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(detailMessage(data, "Request failed."));
  return data;
}

function jsonOptions(method, body) {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

function setState(selector, done) {
  const element = $(selector);
  element.textContent = done ? "Done" : "Pending";
  element.classList.toggle("done", Boolean(done));
}

function micOptions(selected) {
  const options = [`<option value="">Off</option>`];
  for (const device of devices) {
    options.push(
      `<option value="${esc(device.deviceId)}" ${device.deviceId === selected ? "selected" : ""}>${esc(device.label)}</option>`,
    );
  }
  return options.join("");
}

function populateMicSelects() {
  const [saved1 = "", saved2 = ""] = info.config.mic_device_ids || [];
  $("#mic-select-0").innerHTML = micOptions(saved1);
  $("#mic-select-1").innerHTML = micOptions(saved2);
}

function renderFirewall(firewall) {
  const status = $("#firewall-status");
  const command = $("#firewall-command");
  const commandText = $("#firewall-command-text");
  status.textContent = describeFirewall(firewall);
  const text = firewall?.command || "";
  commandText.textContent = text;
  command.hidden = !text;
}

function render() {
  const config = info.config;
  const missing = info.missing || [];
  $("#setup-room").textContent = `Room ${info.room_code}`;
  $("#room-code").textContent = info.room_code;
  $("#aside-url").textContent = info.guest_url;
  $("#aside-qr").innerHTML = info.qr_svg;
  $("#setup-banner").textContent = config.setup_complete
    ? "Setup complete. Open the TV display when you are ready."
    : missing.length
      ? `Setup steps remaining: ${missing.join(", ")}.`
      : "Everything is ready. Finish setup to open the TV display.";

  setState("#state-youtube", config.youtube_confirmed);
  setState("#state-mics", config.mic_device_ids.length > 0);
  setState("#state-network", config.network_confirmed);
  $("#youtube-confirm").disabled = config.youtube_confirmed;
  $("#youtube-confirm").textContent = config.youtube_confirmed ? "Confirmed" : "I'm signed in";
  $("#network-confirm").disabled = config.network_confirmed;
  $("#network-confirm").textContent = config.network_confirmed
    ? "Checked"
    : "I've checked from a phone";
  $("#cast-app-id").value = config.cast_app_id || "";
  const castState = $("#state-cast");
  castState.textContent = config.cast_app_id ? "Configured" : "Off";
  castState.classList.toggle("done", Boolean(config.cast_app_id));
  renderBacking(config);
  $("#finish-setup").hidden = config.setup_complete;
  $("#finish-setup").disabled = missing.length > 0;
  $("#open-tv").hidden = !config.setup_complete;
  $("#mic-controls").hidden = devices.length === 0;

  const host = config.advertise_host || "";
  const options = [`<option value="">Auto (${esc(info.detected_ip)})</option>`];
  for (const ip of info.candidate_ips) {
    options.push(
      `<option value="${esc(ip)}" ${ip === host ? "selected" : ""}>${esc(ip)}</option>`,
    );
  }
  $("#host-select").innerHTML = options.join("");
  if (host) $("#host-select").value = host;
  renderFirewall(info.firewall);

  if (devices.length) {
    populateMicSelects();
  } else if (config.mic_device_ids.length) {
    const count = config.mic_device_ids.length;
    $("#mic-status").textContent = `${count} microphone${count === 1 ? "" : "s"} saved. Enable microphone access to test or change them.`;
  } else {
    $("#mic-status").textContent = "";
  }
}

async function load() {
  try {
    info = await api("/api/setup");
    render();
  } catch (error) {
    $("#setup-banner").textContent = error.message || "Could not load setup.";
  }
}

async function patchSetup(changes, statusSelector) {
  const target = $(statusSelector);
  if (target) target.textContent = "";
  try {
    info = await api("/api/setup", jsonOptions("PATCH", changes));
    render();
    return true;
  } catch (error) {
    if (target) target.textContent = error.message || "Could not save.";
    return false;
  }
}

function renderBacking(config) {
  const remover = info.vocal_remover || {
    available: false,
    reason: "Vocal remover status unavailable.",
    llm: false,
    installable: false,
    install: { state: "idle", percent: 0, stage: "", error: null },
  };
  const install = remover.install || { state: "idle", percent: 0, stage: "", error: null };
  const installing = install.state === "installing";
  const mode = config.backing_mode || "instrumental_search";
  const searchInput = $("#backing-search");
  const removerInput = $("#backing-remover");
  if (searchInput) searchInput.checked = mode === "instrumental_search";
  if (removerInput) {
    removerInput.checked = mode === "vocal_remover";
    removerInput.disabled = !remover.available || installing;
  }
  $("#backing-option-remover")?.classList.toggle("is-disabled", !remover.available || installing);
  const state = $("#state-backing");
  state.textContent = mode === "vocal_remover" ? "Vocal remover" : "Instrumental search";
  state.classList.toggle("done", mode === "vocal_remover" && remover.available);
  renderInstallPanel(remover);
  const status = $("#backing-status");
  if (!remover.available) {
    status.textContent = remover.installable
      ? "Vocal remover is not installed yet: install it here once (it stays in the SingSong data folder)."
      : `Vocal remover is unavailable on this PC: ${remover.reason || "environment missing"}`;
  } else if (mode === "vocal_remover" && !remover.llm) {
    status.textContent =
      "Vocal remover is on. No text-prediction LLM is configured (SINGSONG_LLM_BASE_URL / SINGSONG_LLM_MODEL), so generated lyrics stay as the raw Whisper transcript.";
  } else if (mode === "vocal_remover") {
    status.textContent =
      "Vocal remover is on: queued songs are prepared from the song's own audio.";
  } else {
    status.textContent =
      "Instrumental search is on: SingSong looks for a karaoke or instrumental video on YouTube.";
  }
}

let installPoll = null;
let installWasRunning = false;

function renderInstallPanel(remover) {
  const install = remover.install || { state: "idle", percent: 0, stage: "", error: null };
  const box = $("#backing-install");
  const canInstall = Boolean(remover.installable) && !remover.available;
  if (box) box.hidden = !canInstall;
  if (canInstall) {
    const running = install.state === "installing";
    const percent = Math.max(0, Math.min(100, Number(install.percent) || 0));
    const button = $("#backing-install-btn");
    const hint = $("#backing-install-hint");
    const progress = $("#backing-install-progress");
    const fill = $("#backing-install-fill");
    const bar = $("#backing-install-bar");
    const stage = $("#backing-install-stage");
    if (button) {
      button.hidden = running;
      button.disabled = running;
      button.textContent = install.state === "error" ? "Retry install" : "Install vocal remover";
    }
    if (hint) hint.hidden = running || install.state === "error";
    if (progress) progress.hidden = !running && install.state !== "error";
    if (fill) fill.style.width = `${percent}%`;
    if (bar) bar.setAttribute("aria-valuenow", String(percent));
    if (stage) {
      stage.textContent = running
        ? `${install.stage || "Installing…"} · ${percent}%`
        : install.state === "error"
          ? `Install failed: ${install.error || "unknown error"}`
          : "";
    }
  }
  pollRemoverInstall(canInstall && install.state === "installing");
}

function pollRemoverInstall(running) {
  if (running) {
    installWasRunning = true;
    if (!installPoll) installPoll = setInterval(refreshRemoverState, 1200);
    return;
  }
  if (!installPoll) return;
  clearInterval(installPoll);
  installPoll = null;
  if (!installWasRunning) return;
  installWasRunning = false;
  const remover = info?.vocal_remover;
  if (remover?.available && info.config.backing_mode !== "vocal_remover") {
    patchSetup({ backing_mode: "vocal_remover" }, "#backing-status").then((saved) => {
      if (saved) render();
    });
  }
}

async function refreshRemoverState() {
  try {
    info = await api("/api/setup");
    renderBacking(info.config);
  } catch {
    /* transient fetch error: keep polling */
  }
}

$("#backing-install-btn")?.addEventListener("click", async () => {
  const button = $("#backing-install-btn");
  if (button) button.disabled = true;
  try {
    info = await api("/api/remover/install", { method: "POST" });
    render();
  } catch (error) {
    const stage = $("#backing-install-stage");
    if (stage) stage.textContent = error.message || "Could not start the install.";
    if (button) button.disabled = false;
  }
});

for (const input of document.querySelectorAll('input[name="backing-mode"]')) {
  input.addEventListener("change", async () => {
    if (!input.checked) return;
    const saved = await patchSetup({ backing_mode: input.value }, "#backing-status");
    if (saved) render();
  });
}

$("#youtube-confirm").addEventListener("click", () =>
  patchSetup({ youtube_confirmed: true }, "#finish-status"),
);

$("#mic-permission").addEventListener("click", async () => {
  $("#mic-error").textContent = "";
  try {
    devices = await mixer.listInputs();
    render();
    $("#mic-status").textContent = devices.length
      ? "Choose Mic 1 and optional Mic 2, then test the selected mics."
      : "No microphone inputs were found.";
  } catch {
    $("#mic-error").textContent =
      "Microphone access was not granted. Allow it in the browser and try again.";
  }
});

$("#mic-test").addEventListener("click", async () => {
  const first = $("#mic-select-0").value;
  const second = $("#mic-select-1").value;
  $("#mic-error").textContent = "";
  if (!first) {
    $("#mic-error").textContent = "Choose a microphone for Mic 1.";
    return;
  }
  try {
    await mixer.start([first, second].filter(Boolean));
    $("#mic-status").textContent = "Testing — speak into each mic and watch its meter.";
  } catch {
    $("#mic-error").textContent = "Could not start the selected microphones.";
  }
});

$("#mic-save").addEventListener("click", async () => {
  const first = $("#mic-select-0").value;
  const second = $("#mic-select-1").value;
  if (!first) {
    $("#mic-error").textContent = "Choose a microphone for Mic 1.";
    return;
  }
  const ids = [first, second].filter(Boolean);
  await mixer.close();
  devices = [];
  const saved = await patchSetup({ mic_device_ids: ids }, "#mic-error");
  if (saved) {
    $("#mic-status").textContent = "Microphones saved.";
    $("#mic-error").textContent = "";
  }
});

$("#host-save").addEventListener("click", async () => {
  const custom = $("#host-custom").value.trim();
  const selected = $("#host-select").value || null;
  const saved = await patchSetup({ advertise_host: custom || selected }, "#network-status");
  if (saved) {
    $("#network-status").textContent =
      "Guest address updated. The QR code on the right matches it.";
  }
});

$("#firewall-open").addEventListener("click", async () => {
  try {
    const result = await api("/api/setup/firewall", { method: "POST" });
    renderFirewall(result);
    $("#network-status").textContent = firewallResultMessage(result);
  } catch (error) {
    $("#network-status").textContent = error.message || "Could not open the firewall prompt.";
  }
});

$("#network-confirm").addEventListener("click", () =>
  patchSetup({ network_confirmed: true }, "#network-status"),
);

$("#finish-setup").addEventListener("click", async () => {
  try {
    info = await api("/api/setup/complete", { method: "POST" });
    render();
    $("#finish-status").textContent =
      "Setup complete. Open the TV display and move that window to the TV.";
  } catch (error) {
    $("#finish-status").textContent = error.message || "Finish the remaining steps first.";
  }
});

$("#cast-save").addEventListener("click", async () => {
  const value = $("#cast-app-id").value.trim() || null;
  const saved = await patchSetup({ cast_app_id: value }, "#cast-status");
  if (saved) {
    $("#cast-status").textContent = value
      ? "Cast App ID saved. Reload the TV host page to show the Cast display button."
      : "Cast App ID cleared. Reload the TV host page.";
  }
});

$("#open-tv").addEventListener("click", () => {
  window.open("/host", "singsong_tv");
});

const drawMeters = () => {
  for (const index of [0, 1]) {
    const bar = $(`#setup-meter-${index}`);
    if (bar) bar.style.width = `${Math.round(mixer.level(index) * 100)}%`;
  }
  requestAnimationFrame(drawMeters);
};
requestAnimationFrame(drawMeters);

window.addEventListener("pagehide", () => {
  mixer.close().catch(() => {});
});

load();
