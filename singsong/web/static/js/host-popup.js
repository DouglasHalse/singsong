import { MicMixer } from "./mics.js";
import { describeFirewall, firewallResultMessage } from "./setup-helpers.js";
import { esc } from "./shared.js";

const $ = (selector) => document.querySelector(selector);

const TABS = ["setup", "microphones", "app"];
const MIC_LIVE_ERROR =
  "Could not start microphones. Check browser permission or reconnect the USB mics.";
const STEP_LABELS = {
  youtube: "YouTube Premium",
  microphones: "Microphones",
  network: "Phones and network",
};
const ABOUT_HTML = `SingSong is a private karaoke host. The application code was written with Hermes Agent (Nous Research) under human direction; the human set requirements, tested the TV/mics/Cast hardware, and judged the results. Third-party libraries and services are not AI work — see <code>THIRD_PARTY_NOTICES.md</code>. Audio stays on this laptop when the TV display is cast.`;

export function setupBannerText(config, missing = []) {
  if (config?.setup_complete && missing.length === 0) {
    return "Setup complete. You can reopen this popup any time to change microphones, the guest address, or the backing track.";
  }
  if (missing.length > 0) {
    return `Setup steps remaining: ${missing.map((step) => STEP_LABELS[step] || step).join(", ")}.`;
  }
  return "Everything is ready. Press Finish setup.";
}

export function removerInstallView(remover) {
  const install = remover?.install || { state: "idle", percent: 0, stage: "", error: null };
  const canInstall = Boolean(remover?.installable) && !remover?.available;
  const running = install.state === "installing";
  const percent = Math.max(0, Math.min(100, Number(install.percent) || 0));
  return {
    visible: canInstall,
    running,
    percent,
    buttonHidden: running,
    buttonDisabled: running,
    buttonLabel: install.state === "error" ? "Retry install" : "Install vocal remover",
    hintHidden: running || install.state === "error",
    progressHidden: !running && install.state !== "error",
    stageText: running
      ? `${install.stage || "Installing…"} · ${percent}%`
      : install.state === "error"
        ? `Install failed: ${install.error || "unknown error"}`
        : "",
  };
}

export const LLM_REFINE_WARNING =
  "LLM refine is selected, but the LLM URL and model name are not set: generated lyrics stay as the raw Whisper transcript. Enter both above, or choose Raw Whisper transcript.";

export function lyricsSourceView(config, remover) {
  const visible = (config?.backing_mode || "instrumental_search") === "vocal_remover";
  const source = config?.lyrics_source === "raw_whisper" ? "raw_whisper" : "llm_refine";
  const showLlmFields = visible && source === "llm_refine";
  const llmUrl = (config?.llm_base_url || "").trim();
  const llmModel = (config?.llm_model || "").trim();
  const warning = showLlmFields && !remover?.llm ? LLM_REFINE_WARNING : "";
  return { visible, source, showLlmFields, llmUrl, llmModel, warning };
}

export function lyricsSourceHtml() {
  return `<div class="eyebrow">Generated lyrics</div>
  <div class="backing-options" role="radiogroup" aria-label="Generated lyrics source">
    <label class="backing-option" id="lyrics-source-option-llm">
      <input type="radio" name="lyrics-source" value="llm_refine" id="lyrics-source-llm">
      <span><strong>LLM refine</strong><span class="small muted">Polish the Whisper transcript into corrected, punctuated lyric lines with the configured LLM.</span></span>
    </label>
    <label class="backing-option" id="lyrics-source-option-raw">
      <input type="radio" name="lyrics-source" value="raw_whisper" id="lyrics-source-raw">
      <span><strong>Raw Whisper transcript</strong><span class="small muted">Keep Whisper's transcript verbatim and skip the LLM.</span></span>
    </label>
  </div>
  <div class="lyrics-llm" id="lyrics-source-llm-fields" hidden>
    <div class="lyrics-llm-fields">
      <label>LLM URL<input id="llm-base-url" type="text" maxlength="512" placeholder="http://127.0.0.1:8081/v1" autocomplete="off" spellcheck="false"></label>
      <label>Model name<input id="llm-model" type="text" maxlength="256" placeholder="model name" autocomplete="off" spellcheck="false"></label>
    </div>
    <div class="step-actions">
      <button class="btn ghost" id="lyrics-source-save" type="button">Save LLM settings</button>
      <button class="btn ghost" id="lyrics-source-test" type="button">Test connection</button>
      <span class="small muted" id="lyrics-source-status"></span>
    </div>
  </div>
  <p class="small warning" id="lyrics-source-warning" hidden></p>`;
}

export function removerLocationView(config, remover) {
  const visible = (config?.backing_mode || "instrumental_search") === "vocal_remover";
  const location = config?.remover_location === "remote" ? "remote" : "local";
  const remote = remover?.remote || {};
  const url = (remote.url ?? config?.remover_remote_url ?? "").trim();
  const token = (config?.remover_remote_token || "").trim();
  return {
    visible,
    location,
    showRemoteFields: visible && location === "remote",
    url,
    token,
    configured: Boolean(remote.configured ?? url),
  };
}

// Props for the header remote-processing pill, derived from the same state the Setup status pill
// paints: the `/api/setup` remote config plus the latest `POST /api/remover/remote/test` probe.
// Remote processing only runs for Vocal remover, so the pill stays hidden until Vocal remover,
// Remote processing and a server URL are all saved — the mic pill's hidden-until-configured rule.
export function remotePillView(config, remover, probe) {
  const mode = config?.backing_mode || "instrumental_search";
  const location = config?.remover_location === "remote" ? "remote" : "local";
  const remote = remover?.remote || {};
  const url = (remote.url ?? config?.remover_remote_url ?? "").trim();
  const token = (config?.remover_remote_token || "").trim();
  if (mode !== "vocal_remover" || location !== "remote" || !url) {
    return { hidden: true, state: "idle", url: "", message: "", version: "" };
  }
  const key = `${url}\n${token}`;
  // An unkeyed probe is a failed save; a probe for another server is stale.
  const current = probe && (probe.key === key || !probe.key) ? probe : null;
  return {
    hidden: false,
    state: current?.state || "checking",
    url,
    message: current?.message || "",
    version: current?.version || "",
  };
}

export function removerLocationHtml() {
  return `<div class="eyebrow">Processing</div>
  <div class="backing-options" role="radiogroup" aria-label="Vocal remover processing">
    <label class="backing-option" id="remover-location-option-local">
      <input type="radio" name="remover-location" value="local" id="remover-location-local">
      <span><strong>Local processing</strong><span class="small muted">Run the vocal remover on this computer.</span></span>
    </label>
    <label class="backing-option" id="remover-location-option-remote">
      <input type="radio" name="remover-location" value="remote" id="remover-location-remote">
      <span><strong>Remote processing</strong><span class="small muted">Request processing from remote processing server</span></span>
    </label>
  </div>
  <div class="lyrics-llm" id="remover-remote-fields" hidden>
    <div class="lyrics-llm-fields">
      <label>Server URL<input id="remover-remote-url" type="text" maxlength="512" placeholder="https://singsong.example.com" autocomplete="off" spellcheck="false"></label>
      <label>Token (optional)<input id="remover-remote-token" type="text" maxlength="256" placeholder="token" autocomplete="off" spellcheck="false"></label>
    </div>
    <div class="status-pill" id="remover-remote-status" data-state="idle" role="status" aria-live="polite"><span class="status-dot" aria-hidden="true"></span><span id="remover-remote-status-text">No server configured</span></div>
  </div>
  <p class="small muted" id="remover-remote-hint" hidden></p>
  <div class="remover-share" id="remover-share">
    <div class="eyebrow">Host processing</div>
    <label class="check-row"><input type="checkbox" id="remover-share-toggle"> Accept remote processing requests from other SingSong hosts on this network</label>
    <div class="lyrics-llm" id="remover-share-fields" hidden>
      <div class="lyrics-llm-fields share-fields">
        <label>Port<input id="remover-share-port" type="number" min="1024" max="65535" step="1" placeholder="8790"></label>
        <label>Token (optional)<input id="remover-share-token" type="text" maxlength="256" placeholder="token" autocomplete="off" spellcheck="false"></label>
      </div>
      <div class="step-actions">
        <button class="btn ghost" id="remover-share-firewall" type="button">Open firewall for this port</button>
        <span class="small muted" id="remover-share-firewall-status"></span>
      </div>
    </div>
    <div class="status-pill" id="remover-share-status" data-state="idle" role="status" aria-live="polite"><span class="status-dot" aria-hidden="true"></span><span id="remover-share-status-text"></span></div>
  </div>`;
}

export function removerShareView(config, remover) {
  const visible = (config?.backing_mode || "instrumental_search") === "vocal_remover";
  const share = remover?.share || {};
  const localAvailable = Boolean(remover?.local?.available ?? remover?.available);
  const enabled = Boolean(config?.remover_share);
  return {
    visible,
    enabled,
    port: Number(config?.remover_share_port) || 8790,
    token: (config?.remover_share_token || "").trim(),
    localAvailable,
    running: Boolean(share.running),
    url: (share.url || "").trim(),
    error: share.error || "",
    showFields: visible && enabled,
    canEnable: localAvailable || enabled,
  };
}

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

function popupShellHtml() {
  return `<section class="popup" role="dialog" aria-modal="true" aria-label="Setup and settings">
    <header class="popup-head">
      <div class="tabs" role="tablist" aria-label="Setup sections">
        <button class="tab" role="tab" type="button" data-tab="setup" aria-selected="true">Setup</button>
        <button class="tab" role="tab" type="button" data-tab="microphones" aria-selected="false">Microphones</button>
        <button class="tab" role="tab" type="button" data-tab="app" aria-selected="false">App</button>
      </div>
      <button class="btn ghost tiny" id="popup-close" type="button">Close</button>
    </header>
    <div class="popup-body">
      <section class="tab-pane" data-pane="setup">${setupPaneHtml()}</section>
      <section class="tab-pane" data-pane="microphones" hidden>${microphonesPaneHtml()}</section>
      <section class="tab-pane" data-pane="app" hidden>${appPaneHtml()}</section>
    </div>
  </section>`;
}

function setupPaneHtml() {
  return `<div class="panel setup-banner" id="setup-banner">Loading setup…</div>

<section class="panel setup-step" id="step-youtube">
  <div class="step-head">
    <div><div class="eyebrow">Step 1</div><h2>YouTube Premium</h2></div>
    <span class="step-state" id="state-youtube">Pending</span>
  </div>
  <p class="muted small">SingSong plays songs through YouTube's embedded player. Sign into Premium in this browser so playback is not interrupted by ads.</p>
  <div class="step-actions">
    <a class="btn ghost" href="https://www.youtube.com" target="_blank" rel="noopener">Open YouTube</a>
    <button class="btn primary" id="youtube-confirm" type="button">I'm signed in</button>
  </div>
</section>

<section class="panel setup-step" id="step-mics">
  <div class="step-head">
    <div><div class="eyebrow">Step 2</div><h2>Microphones</h2></div>
    <span class="step-state" id="state-mics">Pending</span>
  </div>
  <p class="muted small" id="mic-step-status">No microphones saved yet.</p>
  <div class="step-actions">
    <button class="btn ghost" id="mic-jump" type="button">Set up microphones</button>
  </div>
</section>

<section class="panel setup-step" id="step-network">
  <div class="step-head">
    <div><div class="eyebrow">Step 3</div><h2>Phones and network</h2></div>
    <span class="step-state" id="state-network">Pending</span>
  </div>
  <p class="muted small">Guests join from the same Wi-Fi by scanning the QR code. Pick the PC's LAN address, allow the firewall if needed, and check that a phone can open the guest URL.</p>
  <div class="popup-join">
    <div class="popup-join-info">
      <p class="small muted">Room</p>
      <p class="popup-room-code" id="popup-room-code"></p>
      <p class="small muted">Guest URL</p>
      <p class="lobby-url small" id="popup-guest-url"></p>
      <p class="small muted">The QR updates when the guest address changes. Phones must be on the same Wi-Fi as this PC.</p>
    </div>
    <div class="qr-card popup-qr" id="popup-qr"></div>
  </div>
  <div class="setup-network">
    <label>Guest address<select id="host-select"></select></label>
    <label>Custom address (optional)<input id="host-custom" type="text" maxlength="255" placeholder="192.168.1.50"></label>
    <div class="step-actions">
      <button class="btn ghost" id="host-save" type="button">Use this address</button>
      <button class="btn ghost" id="firewall-open" type="button">Open firewall for guests</button>
      <button class="btn primary" id="network-confirm" type="button">I've checked from a phone</button>
    </div>
  </div>
  <p class="small muted" id="network-status"></p>
  <p class="small muted" id="firewall-status"></p>
  <p class="small muted" id="firewall-command" hidden>Firewall command: <code id="firewall-command-text"></code></p>
</section>

<section class="panel setup-step" id="step-backing">
  <div class="step-head">
    <div><div class="eyebrow">Playback</div><h2>Backing track</h2></div>
    <span class="step-state" id="state-backing">Instrumental search</span>
  </div>
  <p class="muted small">How SingSong gets the karaoke backing for a queued song.</p>
  <div class="backing-options" role="radiogroup" aria-label="Backing track source">
    <label class="backing-option" id="backing-option-search">
      <input type="radio" name="backing-mode" value="instrumental_search" id="backing-search">
      <span><strong>Instrumental search</strong><span class="small muted">Find a karaoke or instrumental video on YouTube and verify it against the song.</span></span>
    </label>
    <label class="backing-option" id="backing-option-remover">
      <input type="radio" name="backing-mode" value="vocal_remover" id="backing-remover">
      <span><strong>Vocal remover</strong><span class="small muted">Generate the instrumental from the song's own audio with neural vocal separation. When no lyrics are found, Whisper transcribes the vocals and an optional LLM polishes the lyrics.</span></span>
    </label>
  </div>
  <p class="small muted" id="backing-status"></p>
  <div class="remover-location" id="remover-location" hidden></div>
  <div class="lyrics-source" id="lyrics-source" hidden></div>
  <div class="remover-install" id="backing-install" hidden>
    <div class="step-actions">
      <button class="btn primary" id="backing-install-btn" type="button">Install vocal remover</button>
      <span class="small muted" id="backing-install-hint">One-time download (~4 GB) into the SingSong data folder.</span>
    </div>
    <div id="backing-install-progress" hidden>
      <div class="prep-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" id="backing-install-bar"><span id="backing-install-fill"></span></div>
      <p class="small muted" id="backing-install-stage"></p>
    </div>
  </div>
</section>

<section class="panel setup-step" id="step-cast">
  <div class="step-head">
    <div><div class="eyebrow">Optional</div><h2>Cast display</h2></div>
    <span class="step-state" id="state-cast">Off</span>
  </div>
  <p class="muted small">Paste your Google Cast receiver App ID to cast the lobby QR, queue, and lyrics to a Chromecast. Audio stays on this laptop. You can save or change the App ID here at any time; the Cast display button in the host header appears immediately. Setup instructions: <code>docs/cast-setup.md</code>.</p>
  <label>Cast receiver App ID<input id="cast-app-id" type="text" maxlength="64" placeholder="XXXXXXXX" autocomplete="off"></label>
  <div class="step-actions">
    <button class="btn primary" id="cast-save" type="button">Save Cast App ID</button>
  </div>
  <p class="small muted" id="cast-status"></p>
</section>

<div class="setup-finish">
  <button class="btn primary" id="finish-setup" type="button">Finish setup</button>
  <p class="small muted" id="finish-status"></p>
</div>`;
}

function microphonesPaneHtml() {
  return `<section class="panel setup-step" id="mic-tab">
  <div class="step-head">
    <div><div class="eyebrow">Audio</div><h2>Microphones</h2></div>
  </div>
  <p class="muted small">Allow microphone access, choose up to two USB microphones, and test that each meter moves when you speak into it. They are mixed into the TV output by this browser. Keep speaker volume moderate and point mics away from the TV to avoid feedback.</p>
  <div class="step-actions">
    <button class="btn primary" id="mic-permission" type="button">Enable microphone access</button>
  </div>
  <p class="small muted" id="mic-select-status"></p>
  <div class="mic-selects" id="mic-selects" hidden>
    <label>Mic 1<select id="mic-select-0"></select></label>
    <label>Mic 2 (optional)<select id="mic-select-1"></select></label>
    <div class="step-actions">
      <button class="btn ghost" id="mic-test" type="button">Test selected mics</button>
      <button class="btn primary" id="mic-save" type="button">Save microphones</button>
    </div>
  </div>
  <p class="small error" id="mic-select-error"></p>
  <div class="live-mix">
    <button class="btn primary" id="mic-enable" type="button">Enable microphones</button>
    <div class="mic-rows" id="mic-rows"></div>
    <p class="small muted" id="mic-live-status">Not started for this session.</p>
    <p class="small error" id="mic-live-error"></p>
  </div>
</section>`;
}

function appPaneHtml() {
  return `<section class="panel setup-step" id="app-tab">
  <div class="step-head">
    <div><div class="eyebrow">SingSong</div><h2>App</h2></div>
  </div>
  <div class="app-status">
    <div class="app-row"><span class="app-label">Server</span><span class="app-value" id="app-server">…</span></div>
    <div class="app-row"><span class="app-label">App</span><span class="app-value" id="app-version">…</span></div>
    <div class="app-row"><span class="app-label">Platform</span><span class="app-value" id="app-platform">…</span></div>
  </div>
  <h3>Files</h3>
  <div class="app-rows">
    <div class="app-row"><span class="app-label">Data folder</span><code id="app-data-path">…</code><button class="btn ghost tiny" id="open-data" type="button">Open data folder</button></div>
    <div class="app-row"><span class="app-label">Logs</span><code id="app-logs-path">…</code><button class="btn ghost tiny" id="open-logs" type="button">Open logs</button></div>
    <div class="app-row"><span class="app-label">Chrome</span><code id="app-chrome-path">…</code></div>
    <div class="app-row"><span class="app-label">Chrome profile</span><code id="app-chrome-profile">…</code></div>
  </div>
  <p class="small muted" id="app-chrome-note" hidden></p>
  <h3>Maintenance</h3>
  <div class="step-actions">
    <button class="btn ghost" id="clear-audio" type="button">Clear audio cache</button>
    <button class="btn ghost" id="clear-prep" type="button">Clear prep cache</button>
    <button class="btn ghost" id="show-diagnostics" type="button">Show diagnostics</button>
  </div>
  <pre id="diagnostics" hidden></pre>
  <h3>Settings</h3>
  <label class="check-row"><input type="checkbox" id="autostart-toggle"> Start SingSong at login (minimized to tray)</label>
  <p class="small muted" id="autostart-hint" hidden>Start at login is only available in the installed desktop app.</p>
  <h3>About</h3>
  <div class="about"><p class="small muted">${ABOUT_HTML}</p></div>
  <div class="step-actions">
    <button class="btn ghost" id="quit-app" type="button">Quit SingSong</button>
  </div>
  <p class="small error" id="app-error"></p>
</section>`;
}

export class HostPopup {
  constructor(
    root,
    { onMicStateChange, onSetupChange, onRemoteStateChange, onOpenChange, onQuit } = {},
  ) {
    this.root = root;
    this.onMicStateChange = onMicStateChange;
    this.onSetupChange = onSetupChange;
    this.onRemoteStateChange = onRemoteStateChange;
    this.onOpenChange = onOpenChange;
    this.onQuit = onQuit;
    this.lastRemotePill = null;
    this.mixer = new MicMixer();
    this.info = null;
    this.devices = [];
    this.savedIds = [];
    this.mode = "idle";
    this.gains = [1, 1];
    this.mutes = [false, false];
    this.selectStatus = null;
    this.selectError = "";
    this.liveError = "";
    this.rowsCount = -1;
    this.returnFocus = null;
    this.installPoll = null;
    this.installWasRunning = false;

    this.root.innerHTML = popupShellHtml();
    this.bind();
    this.renderMicStatus();
    this.renderLiveRows();
    this.renderLiveStatus();
    this.renderMicErrors();
    this.startMeterLoop();
  }

  get active() {
    return this.mode === "live";
  }

  get isOpen() {
    return !this.root.hidden;
  }

  bind() {
    this.root.addEventListener("click", (event) => {
      if (event.target === this.root) this.close();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && this.isOpen) this.close();
    });
    this.root.querySelectorAll(".tab").forEach((tab) => {
      tab.addEventListener("click", () => this.selectTab(tab.dataset.tab));
    });

    $("#popup-close").addEventListener("click", () => this.close());
    $("#youtube-confirm").addEventListener("click", () =>
      this.patchSetup({ youtube_confirmed: true }, "#finish-status"),
    );
    $("#mic-jump").addEventListener("click", () => this.selectTab("microphones"));
    $("#host-save").addEventListener("click", () => this.saveHost());
    $("#firewall-open").addEventListener("click", () => this.openFirewall());
    $("#network-confirm").addEventListener("click", () =>
      this.patchSetup({ network_confirmed: true }, "#network-status"),
    );
    this.root.querySelectorAll('input[name="backing-mode"]').forEach((input) => {
      input.addEventListener("change", () => {
        if (!input.checked) return;
        void this.patchSetup({ backing_mode: input.value }, "#backing-status");
      });
    });
    this.root.querySelector("#lyrics-source").addEventListener("change", (event) => {
      const input = event.target.closest?.('input[name="lyrics-source"]');
      if (!input || !input.checked) return;
      void this.patchSetup({ lyrics_source: input.value }, "#backing-status");
    });
    this.root.querySelector("#lyrics-source").addEventListener("click", (event) => {
      if (event.target.closest?.("#lyrics-source-save")) {
        void this.saveLlmSettings();
      } else if (event.target.closest?.("#lyrics-source-test")) {
        void this.testLlmConnection();
      }
    });
    this.root.querySelector("#lyrics-source").addEventListener("keydown", (event) => {
      if (event.key !== "Enter" || !event.target.closest?.("#lyrics-source-llm-fields")) return;
      event.preventDefault();
      void this.saveLlmSettings();
    });
    this.root.querySelector("#remover-location").addEventListener("change", (event) => {
      const input = event.target.closest?.('input[name="remover-location"]');
      if (input) {
        if (input.checked) {
          void this.patchSetup({ remover_location: input.value }, "#backing-status");
        }
        return;
      }
      if (event.target.closest?.("#remover-share-toggle")) {
        void this.toggleShare();
      } else if (
        event.target.closest?.("#remover-remote-url") ||
        event.target.closest?.("#remover-remote-token")
      ) {
        void this.saveRemoteServer();
      } else if (
        event.target.closest?.("#remover-share-port") ||
        event.target.closest?.("#remover-share-token")
      ) {
        void this.saveShare();
      }
    });
    this.root.querySelector("#remover-location").addEventListener("click", (event) => {
      if (event.target.closest?.("#remover-share-firewall")) {
        void this.openShareFirewall();
      }
    });
    this.root.querySelector("#remover-location").addEventListener("keydown", (event) => {
      if (event.key !== "Enter") return;
      if (event.target.closest?.("#remover-remote-fields")) {
        event.preventDefault();
        void this.saveRemoteServer();
      } else if (event.target.closest?.("#remover-share-fields")) {
        event.preventDefault();
        void this.saveShare();
      }
    });
    $("#backing-install-btn").addEventListener("click", () => this.startRemoverInstall());
    $("#finish-setup").addEventListener("click", () => this.finishSetup());
    $("#cast-save").addEventListener("click", () => this.saveCast());

    $("#mic-permission").addEventListener("click", () => this.askPermission());
    $("#mic-test").addEventListener("click", () => this.testSelected());
    $("#mic-save").addEventListener("click", () => this.saveMics());
    $("#mic-enable").addEventListener("click", () => this.enableMics());

    $("#open-data").addEventListener("click", () => this.openFolder("data"));
    $("#open-logs").addEventListener("click", () => this.openFolder("logs"));
    $("#clear-audio").addEventListener("click", () => this.clearCache("audio"));
    $("#clear-prep").addEventListener("click", () => this.clearCache("prep"));
    $("#show-diagnostics").addEventListener("click", () => this.showDiagnostics());
    $("#autostart-toggle").addEventListener("change", (event) =>
      this.setAutostart(event.target),
    );
    $("#quit-app").addEventListener("click", () => this.quitApp());
  }

  async open(tab = "setup", { reveal } = {}) {
    if (!this.isOpen) this.returnFocus = document.activeElement;
    this.root.hidden = false;
    this.selectTab(TABS.includes(tab) ? tab : "setup");
    this.onOpenChange?.(true);
    const activeTab = this.root.querySelector('.tab[aria-selected="true"]');
    if (activeTab) activeTab.focus();
    try {
      await this.loadSetup();
    } finally {
      if (reveal) this.reveal(reveal);
    }
  }

  // Scrolls a rendered settings section into view and focuses its selected control, e.g. the
  // header remote pill clicking through to Processing (#remover-location in the Backing track step).
  reveal(selector) {
    const target = this.root.querySelector?.(selector) || $(selector);
    if (!target) return;
    target.scrollIntoView?.({ block: "start" });
    const control = target.querySelector?.("input:checked") || target;
    control.focus?.({ preventScroll: true });
  }

  close() {
    if (!this.isOpen) return;
    if (this.installPoll) {
      clearInterval(this.installPoll);
      this.installPoll = null;
    }
    this.root.hidden = true;
    if (this.returnFocus?.focus) this.returnFocus.focus();
    this.returnFocus = null;
    this.onOpenChange?.(false);
  }

  selectTab(name) {
    if (!TABS.includes(name)) return;
    for (const tab of this.root.querySelectorAll(".tab")) {
      tab.setAttribute("aria-selected", String(tab.dataset.tab === name));
    }
    for (const pane of this.root.querySelectorAll(".tab-pane")) {
      pane.hidden = pane.dataset.pane !== name;
    }
    if (name === "app") void this.loadApp();
  }

  setDevices(deviceIds) {
    this.savedIds = (deviceIds || []).filter(Boolean).slice(0, 2);
    if (this.devices.length) this.populateMicSelects();
    this.renderMicStatus();
    this.renderLiveRows();
    this.renderLiveStatus();
  }

  async loadSetup() {
    try {
      const payload = await api("/api/setup");
      this.applyPayload(payload);
    } catch (error) {
      $("#setup-banner").textContent = error.message || "Could not load setup.";
    }
  }

  applyPayload(payload) {
    this.info = payload;
    this.savedIds = (payload.config?.mic_device_ids || []).filter(Boolean).slice(0, 2);
    this.renderSetup();
    this.renderMic();
    this.onSetupChange?.(payload);
  }

  renderSetup() {
    const info = this.info;
    if (!info) return;
    const config = info.config;
    const missing = info.missing || [];
    const needed = info.setup_needed ?? (!config.setup_complete || missing.length > 0);

    $("#setup-banner").textContent = setupBannerText(config, missing);
    $("#popup-room-code").textContent = info.room_code || "";
    $("#popup-guest-url").textContent = info.guest_url || "";
    $("#popup-qr").innerHTML = info.qr_svg || "";

    this.setStepState("#state-youtube", config.youtube_confirmed);
    const micCount = this.savedIds.length;
    this.setStepState("#state-mics", micCount > 0);
    $("#mic-step-status").textContent = micCount
      ? `${micCount} microphone${micCount === 1 ? "" : "s"} saved.`
      : "No microphones saved yet.";
    this.setStepState("#state-network", config.network_confirmed);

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
    this.renderBacking(config);

    $("#finish-setup").hidden = !needed;
    $("#finish-setup").disabled = missing.length > 0;

    const host = config.advertise_host || "";
    const options = [`<option value="">Auto (${esc(info.detected_ip)})</option>`];
    for (const ip of info.candidate_ips || []) {
      options.push(`<option value="${esc(ip)}" ${ip === host ? "selected" : ""}>${esc(ip)}</option>`);
    }
    $("#host-select").innerHTML = options.join("");
    if (host) $("#host-select").value = host;
    this.renderFirewall(info.firewall);
  }

  setStepState(selector, done) {
    const element = $(selector);
    element.textContent = done ? "Done" : "Pending";
    element.classList.toggle("done", Boolean(done));
  }

  renderBacking(config) {
    const remover = this.info?.vocal_remover || {
      available: false,
      reason: "Vocal remover status unavailable.",
      llm: false,
      installable: false,
      install: { state: "idle", percent: 0, stage: "", error: null },
      local: { available: false, reason: "Vocal remover status unavailable." },
      remote: { configured: false, url: null },
    };
    const local = remover.local || { available: remover.available, reason: remover.reason };
    const install = remover.install || { state: "idle", percent: 0, stage: "", error: null };
    const installing = install.state === "installing";
    const mode = config.backing_mode || "instrumental_search";
    const location = removerLocationView(config, remover);
    const usingRemote = mode === "vocal_remover" && location.location === "remote";
    const searchInput = $("#backing-search");
    const removerInput = $("#backing-remover");
    if (searchInput) searchInput.checked = mode === "instrumental_search";
    if (removerInput) {
      removerInput.checked = mode === "vocal_remover";
      removerInput.disabled = installing;
    }
    $("#backing-option-remover")?.classList.toggle("is-disabled", installing);
    const state = $("#state-backing");
    state.textContent =
      mode === "vocal_remover"
        ? usingRemote
          ? "Vocal remover (remote processing)"
          : "Vocal remover (local processing)"
        : "Instrumental search";
    state.classList.toggle(
      "done",
      mode === "vocal_remover" && (usingRemote ? location.configured : local.available),
    );
    this.renderInstallPanel({ ...remover, available: local.available });
    this.renderRemoverLocation(location);
    this.renderRemoverShare(removerShareView(config, remover));
    this.renderLyricsSource(lyricsSourceView(config, remover));
    if (location.showRemoteFields) {
      const fields = $("#lyrics-source-llm-fields");
      if (fields) fields.hidden = true;
    }
    const status = $("#backing-status");
    if (mode === "vocal_remover") {
      if (usingRemote) {
        status.textContent = location.configured
          ? ""
          : "Enter the remote processing server URL below, or choose Local processing.";
      } else if (local.available) {
        status.textContent = "";
      } else if (local.installable) {
        status.textContent =
          "Vocal remover is not installed yet on this PC: install it here once, or choose Remote processing below.";
      } else {
        status.textContent = `Vocal remover is unavailable on this PC (${local.reason || "environment missing"}): choose Remote processing below if you have a remover server.`;
      }
    } else {
      status.textContent = "";
    }
  }

  renderRemoverLocation(view) {
    const box = $("#remover-location");
    if (!box) {
      this.remoteProbe = null;
      this.notifyRemoteState();
      return;
    }
    box.hidden = !view.visible;
    if (!view.visible) {
      if (box.firstChild) box.innerHTML = "";
      this.remoteProbe = null;
      this.notifyRemoteState();
      return;
    }
    if (!box.firstChild) box.innerHTML = removerLocationHtml();
    for (const input of box.querySelectorAll('input[name="remover-location"]')) {
      input.checked = input.value === view.location;
    }
    const fields = $("#remover-remote-fields");
    if (fields) fields.hidden = !view.showRemoteFields;
    const url = $("#remover-remote-url");
    if (url) url.value = view.url;
    const token = $("#remover-remote-token");
    if (token) token.value = view.token;
    const hint = $("#remover-remote-hint");
    if (hint) {
      const showHint = view.showRemoteFields && !view.configured;
      hint.hidden = !showHint;
      hint.textContent = showHint
        ? "Run the remote processing server (python -m singsong.remover_server) and enter its URL, e.g. https://singsong.example.com. See docs/remote-processing.md."
        : "";
    }
    if (view.showRemoteFields) {
      this.renderRemoteStatus(view);
    } else {
      this.remoteProbe = null;
      this.notifyRemoteState();
    }
  }

  remotePillState() {
    return remotePillView(this.info?.config, this.info?.vocal_remover, this.remoteProbe);
  }

  // Single source of truth for the header pill: the popup's remote config + probe result, pushed
  // whenever either changes so the header updates live without polling.
  notifyRemoteState() {
    if (!this.onRemoteStateChange) return;
    const view = this.remotePillState();
    const key = JSON.stringify(view);
    if (key === this.lastRemotePill) return;
    this.lastRemotePill = key;
    this.onRemoteStateChange(view);
  }

  renderRemoteStatus(view) {
    if (!view.url) {
      this.remoteProbe = null;
      this.paintRemoteStatus();
      return;
    }
    const key = `${view.url}\n${view.token}`;
    if (!this.remoteProbe || this.remoteProbe.key !== key) {
      this.remoteProbe = { key, state: "checking", message: "", version: "" };
      this.paintRemoteStatus();
      void this.probeRemoteServer(key, view.url, view.token);
    } else {
      this.paintRemoteStatus();
    }
  }

  paintRemoteStatus() {
    const box = $("#remover-remote-status");
    const label = $("#remover-remote-status-text");
    if (!box || !label) return;
    const probe = this.remoteProbe;
    const state = probe?.state || "idle";
    box.dataset.state = state;
    if (state === "checking") {
      label.textContent = "Checking connection…";
      box.title = "";
    } else if (state === "ok") {
      label.textContent = probe.version ? `Connected · v${probe.version}` : "Connected";
      box.title = probe.message || "";
    } else if (state === "error") {
      label.textContent = probe.message || "Connection failed.";
      box.title = probe.message || "";
    } else {
      label.textContent = "No server configured";
      box.title = "";
    }
    this.notifyRemoteState();
  }

  async probeRemoteServer(key, url, token) {
    let result;
    try {
      result = await api("/api/remover/remote/test", jsonOptions("POST", { url, token }));
    } catch (error) {
      result = { ok: false, message: error.message || "Could not test the connection." };
    }
    if (!this.remoteProbe || this.remoteProbe.key !== key) return;
    this.remoteProbe = {
      key,
      state: result?.ok ? "ok" : "error",
      message: result?.message || "",
      version: result?.version || "",
    };
    this.paintRemoteStatus();
  }

  renderRemoverShare(view) {
    const box = $("#remover-share");
    if (!box) return;
    box.hidden = !view.visible;
    if (!view.visible) return;
    const toggle = $("#remover-share-toggle");
    if (toggle) {
      toggle.checked = view.enabled;
      toggle.disabled = !view.canEnable;
    }
    const fields = $("#remover-share-fields");
    if (fields) fields.hidden = !view.showFields;
    const port = $("#remover-share-port");
    if (port && document.activeElement !== port) port.value = String(view.port);
    const token = $("#remover-share-token");
    if (token && document.activeElement !== token) token.value = view.token;
    if (!view.canEnable) {
      this.paintSharePill("idle", "Install the vocal remover on this PC before sharing it.");
    } else if (!view.enabled) {
      this.paintSharePill("idle", "Not sharing this PC");
    } else if (view.error) {
      this.paintSharePill("error", view.error);
    } else if (view.running) {
      this.paintSharePill(
        "ok",
        `Serving on ${view.url}`,
        `On the other computer choose Vocal remover, Remote processing and enter ${view.url}${view.token ? " with the token" : ""}.`,
      );
    } else {
      this.paintSharePill("error", "The remover server is not running.");
    }
  }

  paintSharePill(state, text, title = "") {
    const box = $("#remover-share-status");
    const label = $("#remover-share-status-text");
    if (!box || !label) return;
    box.dataset.state = state;
    label.textContent = text;
    box.title = title;
  }

  sharePortValue() {
    const raw = ($("#remover-share-port")?.value || "").trim();
    if (!raw) return 8790;
    const port = Number(raw);
    return Number.isInteger(port) ? port : NaN;
  }

  shareTokenValue() {
    return ($("#remover-share-token")?.value || "").trim() || null;
  }

  async toggleShare() {
    const toggle = $("#remover-share-toggle");
    const port = this.sharePortValue();
    if (!Number.isInteger(port) || port < 1024 || port > 65535) {
      if (toggle) toggle.checked = !toggle.checked;
      this.paintSharePill("error", "Port must be between 1024 and 65535.");
      return;
    }
    try {
      const payload = await api(
        "/api/setup",
        jsonOptions("PATCH", {
          remover_share: Boolean(toggle?.checked),
          remover_share_port: port,
          remover_share_token: this.shareTokenValue(),
        }),
      );
      this.applyPayload(payload);
    } catch (error) {
      this.paintSharePill("error", error.message || "Could not save the share settings.");
    }
  }

  async saveShare() {
    const config = this.info?.config || {};
    const port = this.sharePortValue();
    const token = this.shareTokenValue();
    if (!Number.isInteger(port) || port < 1024 || port > 65535) {
      this.paintSharePill("error", "Port must be between 1024 and 65535.");
      return;
    }
    const savedPort = Number(config.remover_share_port) || 8790;
    const savedToken = (config.remover_share_token || "").trim() || null;
    if (port === savedPort && token === savedToken) return;
    try {
      const payload = await api(
        "/api/setup",
        jsonOptions("PATCH", { remover_share_port: port, remover_share_token: token }),
      );
      this.applyPayload(payload);
    } catch (error) {
      this.paintSharePill("error", error.message || "Could not save the share settings.");
    }
  }

  async openShareFirewall() {
    const status = $("#remover-share-firewall-status");
    try {
      const result = await api("/api/remover/share/firewall", { method: "POST" });
      if (status) {
        status.textContent = firewallResultMessage(result) || "Could not open the firewall.";
        status.className = result?.started ? "small ok" : "small error";
      }
    } catch (error) {
      if (status) {
        status.textContent = error.message || "Could not open the firewall.";
        status.className = "small error";
      }
    }
  }

  async saveRemoteServer() {
    const url = ($("#remover-remote-url")?.value || "").trim() || null;
    const token = ($("#remover-remote-token")?.value || "").trim() || null;
    const config = this.info?.config || {};
    const savedUrl = (config.remover_remote_url || "").trim() || null;
    const savedToken = (config.remover_remote_token || "").trim() || null;
    if (url === savedUrl && token === savedToken) return;
    try {
      const payload = await api(
        "/api/setup",
        jsonOptions("PATCH", { remover_remote_url: url, remover_remote_token: token }),
      );
      this.applyPayload(payload);
    } catch (error) {
      this.remoteProbe = {
        key: null,
        state: "error",
        message: error.message || "Could not save the server settings.",
        version: "",
      };
      this.paintRemoteStatus();
    }
  }

  renderLyricsSource(view) {
    const box = $("#lyrics-source");
    if (!box) return;
    box.hidden = !view.visible;
    if (!view.visible) {
      if (box.firstChild) box.innerHTML = "";
      return;
    }
    if (!box.firstChild) box.innerHTML = lyricsSourceHtml();
    for (const input of box.querySelectorAll('input[name="lyrics-source"]')) {
      input.checked = input.value === view.source;
    }
    const fields = $("#lyrics-source-llm-fields");
    if (fields) fields.hidden = !view.showLlmFields;
    const url = $("#llm-base-url");
    if (url) url.value = view.llmUrl;
    const model = $("#llm-model");
    if (model) model.value = view.llmModel;
    const warning = $("#lyrics-source-warning");
    if (warning) {
      warning.hidden = !view.warning;
      warning.textContent = view.warning;
    }
  }

  async saveLlmSettings() {
    const status = $("#lyrics-source-status");
    const saved = await this.patchSetup(
      {
        llm_base_url: ($("#llm-base-url")?.value || "").trim() || null,
        llm_model: ($("#llm-model")?.value || "").trim() || null,
      },
      "#lyrics-source-status",
    );
    if (saved && status) {
      status.textContent = "LLM settings saved.";
      status.className = "small muted";
    } else if (!saved && status) {
      status.className = "small error";
    }
  }

  async testLlmConnection() {
    const button = $("#lyrics-source-test");
    const status = $("#lyrics-source-status");
    if (button) {
      button.disabled = true;
      button.textContent = "Testing…";
    }
    if (status) {
      status.textContent = "Testing connection…";
      status.className = "small muted";
    }
    try {
      const result = await api(
        "/api/llm/test",
        jsonOptions("POST", {
          base_url: ($("#llm-base-url")?.value || "").trim(),
          model: ($("#llm-model")?.value || "").trim(),
        }),
      );
      if (status) {
        status.textContent = result?.message || (result?.ok ? "Connection ready." : "Connection failed.");
        status.className = result?.ok ? "small ok" : "small error";
      }
    } catch (error) {
      if (status) {
        status.textContent = error.message || "Could not test the connection.";
        status.className = "small error";
      }
    } finally {
      if (button) {
        button.disabled = false;
        button.textContent = "Test connection";
      }
    }
  }

  renderInstallPanel(remover) {
    const view = removerInstallView(remover);
    const box = $("#backing-install");
    box.hidden = !view.visible;
    if (view.visible) {
      const button = $("#backing-install-btn");
      const hint = $("#backing-install-hint");
      const progress = $("#backing-install-progress");
      const fill = $("#backing-install-fill");
      const bar = $("#backing-install-bar");
      button.hidden = view.buttonHidden;
      button.disabled = view.buttonDisabled;
      button.textContent = view.buttonLabel;
      hint.hidden = view.hintHidden;
      progress.hidden = view.progressHidden;
      fill.style.width = `${view.percent}%`;
      bar.setAttribute("aria-valuenow", String(view.percent));
      $("#backing-install-stage").textContent = view.stageText;
    }
    this.pollRemoverInstall(view.running);
  }

  pollRemoverInstall(running) {
    if (running) {
      this.installWasRunning = true;
      if (!this.installPoll) {
        this.installPoll = setInterval(() => void this.refreshRemoverState(), 1200);
      }
      return;
    }
    if (this.installPoll) {
      clearInterval(this.installPoll);
      this.installPoll = null;
    }
    if (!this.installWasRunning) return;
    this.installWasRunning = false;
    const remover = this.info?.vocal_remover;
    const localAvailable = remover?.local?.available ?? remover?.available;
    if (localAvailable && this.info?.config?.backing_mode !== "vocal_remover") {
      void this.patchSetup({ backing_mode: "vocal_remover" }, "#backing-status");
    }
  }

  async refreshRemoverState() {
    try {
      const payload = await api("/api/setup");
      this.info = payload;
      this.renderBacking(payload.config);
    } catch {
      /* transient fetch error: keep polling */
    }
  }

  async startRemoverInstall() {
    const button = $("#backing-install-btn");
    if (button) button.disabled = true;
    try {
      const payload = await api("/api/remover/install", { method: "POST" });
      this.applyPayload(payload);
    } catch (error) {
      const stage = $("#backing-install-stage");
      if (stage) stage.textContent = error.message || "Could not start the install.";
      if (button) button.disabled = false;
    }
  }

  renderFirewall(firewall) {
    $("#firewall-status").textContent = describeFirewall(firewall);
    const text = firewall?.command || "";
    $("#firewall-command-text").textContent = text;
    $("#firewall-command").hidden = !text;
  }

  async patchSetup(changes, statusSelector) {
    const target = statusSelector ? $(statusSelector) : null;
    if (target) target.textContent = "";
    try {
      const payload = await api("/api/setup", jsonOptions("PATCH", changes));
      this.applyPayload(payload);
      return true;
    } catch (error) {
      if (target) target.textContent = error.message || "Could not save.";
      return false;
    }
  }

  async saveHost() {
    const custom = $("#host-custom").value.trim();
    const selected = $("#host-select").value || null;
    const saved = await this.patchSetup({ advertise_host: custom || selected }, "#network-status");
    if (saved) {
      $("#host-custom").value = "";
      $("#network-status").textContent =
        "Guest address updated. The QR code and lobby now use this address.";
    }
  }

  async openFirewall() {
    try {
      const result = await api("/api/setup/firewall", { method: "POST" });
      this.renderFirewall(result);
      $("#network-status").textContent = firewallResultMessage(result);
    } catch (error) {
      $("#network-status").textContent = error.message || "Could not open the firewall prompt.";
    }
  }

  async finishSetup() {
    try {
      const payload = await api("/api/setup/complete", { method: "POST" });
      this.applyPayload(payload);
      $("#finish-status").textContent = "Setup complete.";
    } catch (error) {
      $("#finish-status").textContent = error.message || "Finish the remaining steps first.";
    }
  }

  async saveCast() {
    const value = $("#cast-app-id").value.trim() || null;
    const saved = await this.patchSetup({ cast_app_id: value }, "#cast-status");
    if (saved) {
      $("#cast-status").textContent = value
        ? "Cast App ID saved. The Cast display button is now available."
        : "Cast App ID cleared.";
    }
  }

  micOptions(selected) {
    const options = [`<option value="">Off</option>`];
    for (const device of this.devices) {
      options.push(
        `<option value="${esc(device.deviceId)}" ${device.deviceId === selected ? "selected" : ""}>${esc(device.label)}</option>`,
      );
    }
    return options.join("");
  }

  populateMicSelects() {
    const [saved1 = "", saved2 = ""] = this.savedIds;
    $("#mic-select-0").innerHTML = this.micOptions(saved1);
    $("#mic-select-1").innerHTML = this.micOptions(saved2);
  }

  renderMic() {
    const enumerated = this.devices.length > 0;
    $("#mic-selects").hidden = !enumerated;
    if (enumerated) this.populateMicSelects();
    this.renderMicStatus();
    this.renderMicErrors();
    this.renderLiveRows();
    this.renderLiveStatus();
  }

  renderMicStatus() {
    if (this.selectStatus !== null) {
      $("#mic-select-status").textContent = this.selectStatus;
      return;
    }
    const count = this.savedIds.length;
    $("#mic-select-status").textContent = count
      ? `${count} microphone${count === 1 ? "" : "s"} saved. Enable microphone access to test or change them.`
      : "";
  }

  renderMicErrors() {
    $("#mic-select-error").textContent = this.selectError;
    $("#mic-live-error").textContent = this.liveError;
  }

  renderLiveRows() {
    const count = Math.min(2, this.mixer.channels.length || this.savedIds.length);
    if (count === this.rowsCount) return;
    this.rowsCount = count;
    const container = $("#mic-rows");
    container.innerHTML = Array.from({ length: count }, (_, index) =>
      this.meterHtml(index, index === 0 ? "Mic 1" : "Mic 2"),
    ).join("");
    container.querySelectorAll("input[data-gain]").forEach((input) => {
      const index = Number(input.dataset.gain);
      input.value = String(this.gains[index]);
      input.addEventListener("input", () => {
        this.gains[index] = Number(input.value);
        if (this.mixer.channels.length) this.mixer.setGain(index, this.gains[index]);
      });
    });
    container.querySelectorAll("input[data-mute]").forEach((input) => {
      const index = Number(input.dataset.mute);
      input.checked = Boolean(this.mutes[index]);
      input.addEventListener("change", () => {
        this.mutes[index] = input.checked;
        if (this.mixer.channels.length) this.mixer.setMuted(index, this.mutes[index]);
      });
    });
  }

  meterHtml(index, label) {
    return `<div class="mic-row">
      <span class="mic-label">${label}</span>
      <input type="range" min="0" max="1.5" step="0.05" value="1" data-gain="${index}" aria-label="${label} volume">
      <label class="inline-check"><input type="checkbox" data-mute="${index}"> Mute</label>
      <div class="meter"><span data-meter="${index}"></span></div>
    </div>`;
  }

  renderLiveStatus() {
    const status = $("#mic-live-status");
    const enable = $("#mic-enable");
    if (this.mode === "live") {
      status.textContent = `Microphones active (${this.mixer.channels.length}).`;
      enable.textContent = "Restart microphones";
    } else {
      status.textContent = "Not started for this session.";
      enable.textContent = "Enable microphones";
    }
    enable.disabled = this.savedIds.length === 0;
  }

  startMeterLoop() {
    const draw = () => {
      if (this.mixer.channels.length) {
        for (const bar of this.root.querySelectorAll("[data-meter]")) {
          const level = this.mixer.level(Number(bar.dataset.meter));
          bar.style.width = `${Math.round(level * 100)}%`;
        }
      }
      requestAnimationFrame(draw);
    };
    requestAnimationFrame(draw);
  }

  async startMixer(ids) {
    try {
      await this.mixer.start(ids);
    } catch {
      return false;
    }
    for (let index = 0; index < this.mixer.channels.length; index += 1) {
      this.mixer.setGain(index, this.gains[index] ?? 1);
      this.mixer.setMuted(index, Boolean(this.mutes[index]));
    }
    return true;
  }

  setMicMode(mode) {
    const wasActive = this.mode === "live";
    this.mode = mode;
    const active = this.mode === "live";
    this.renderLiveRows();
    this.renderLiveStatus();
    if (active !== wasActive) this.onMicStateChange?.(active);
  }

  async enableMics() {
    if (!this.savedIds.length) return false;
    const ok = await this.startMixer(this.savedIds);
    if (!ok) {
      this.liveError = MIC_LIVE_ERROR;
      this.setMicMode("idle");
      this.renderMicErrors();
      return false;
    }
    this.liveError = "";
    this.setMicMode("live");
    this.renderMicErrors();
    return true;
  }

  async askPermission() {
    this.selectError = "";
    this.renderMicErrors();
    try {
      this.devices = await this.mixer.listInputs();
      this.selectStatus = this.devices.length
        ? "Choose Mic 1 and optional Mic 2, then test the selected mics."
        : "No microphone inputs were found.";
      this.renderMic();
    } catch {
      this.selectError =
        "Microphone access was not granted. Allow it in the browser and try again.";
      this.renderMicErrors();
    }
  }

  async testSelected() {
    const first = $("#mic-select-0").value;
    const second = $("#mic-select-1").value;
    this.selectError = "";
    this.renderMicErrors();
    if (!first) {
      this.selectError = "Choose a microphone for Mic 1.";
      this.renderMicErrors();
      return;
    }
    const ok = await this.startMixer([first, second].filter(Boolean));
    if (!ok) {
      this.selectError = "Could not start the selected microphones.";
      this.renderMicErrors();
      return;
    }
    this.liveError = "";
    this.selectStatus = "Testing — speak into each mic and watch its meter.";
    this.setMicMode("test");
    this.renderMicStatus();
    this.renderMicErrors();
  }

  async saveMics() {
    const first = $("#mic-select-0").value;
    const second = $("#mic-select-1").value;
    if (!first) {
      this.selectError = "Choose a microphone for Mic 1.";
      this.renderMicErrors();
      return;
    }
    this.selectError = "";
    this.renderMicErrors();
    const ids = [first, second].filter(Boolean);
    const wasRunning = this.mixer.channels.length > 0;
    let payload;
    try {
      payload = await api("/api/setup", jsonOptions("PATCH", { mic_device_ids: ids }));
    } catch (error) {
      this.selectError = error.message || "Could not save.";
      this.renderMicErrors();
      return;
    }
    this.selectStatus = "Microphones saved.";
    this.applyPayload(payload);
    if (wasRunning) {
      const ok = await this.startMixer(this.savedIds);
      if (ok) {
        this.liveError = "";
        this.setMicMode("live");
      } else {
        this.liveError = MIC_LIVE_ERROR;
        this.setMicMode("idle");
      }
      this.renderMicErrors();
    }
  }

  async loadApp() {
    try {
      const data = await api("/api/app");
      this.renderApp(data);
    } catch (error) {
      this.setAppError(error.message || "Could not load app info.");
    }
  }

  renderApp(data) {
    $("#app-server").textContent = `Running · v${data.app_version}`;
    $("#app-version").textContent = `v${data.app_version}`;
    $("#app-platform").textContent = data.os_name
      ? `${data.platform} (${data.os_name})`
      : data.platform;
    $("#app-data-path").textContent = data.data_dir || "…";
    $("#app-logs-path").textContent = data.logs_dir || "…";
    $("#app-chrome-path").textContent = data.chrome_path || "not found";
    $("#app-chrome-profile").textContent = data.chrome_profile || "not found";
    const note = $("#app-chrome-note");
    note.hidden = !data.chrome_note;
    note.textContent = data.chrome_note || "";
    const autostart = data.autostart || { supported: false, enabled: false };
    const toggle = $("#autostart-toggle");
    toggle.checked = Boolean(autostart.enabled);
    toggle.disabled = !autostart.supported;
    $("#autostart-hint").hidden = Boolean(autostart.supported);
  }

  setAppError(message) {
    $("#app-error").textContent = message || "";
  }

  async openFolder(kind) {
    this.setAppError("");
    try {
      await api("/api/support/open-folder", jsonOptions("POST", { kind }));
    } catch (error) {
      this.setAppError(error.message || "Could not open the folder.");
    }
  }

  async clearCache(kind) {
    const prompt =
      kind === "audio"
        ? "Delete the cached analysis audio? Songs will analyze again when needed."
        : "Delete prepared-song results? Queued songs will be prepared again.";
    if (!window.confirm(prompt)) return;
    this.setAppError("");
    try {
      await api("/api/support/clear-cache", jsonOptions("POST", { kind }));
    } catch (error) {
      this.setAppError(error.message || "Could not clear the cache.");
    }
  }

  async showDiagnostics() {
    this.setAppError("");
    try {
      const data = await api("/api/support/diagnostics");
      const node = $("#diagnostics");
      node.textContent = data.text || "";
      node.hidden = false;
    } catch (error) {
      this.setAppError(error.message || "Could not load diagnostics.");
    }
  }

  async setAutostart(input) {
    this.setAppError("");
    try {
      const result = await api(
        "/api/support/autostart",
        jsonOptions("POST", { enabled: input.checked }),
      );
      input.checked = Boolean(result.enabled);
      input.disabled = !result.supported;
      $("#autostart-hint").hidden = Boolean(result.supported);
    } catch (error) {
      input.checked = !input.checked;
      this.setAppError(error.message || "Could not change the startup setting.");
    }
  }

  async quitApp() {
    if (!window.confirm("Quit SingSong? The party server will stop.")) return;
    this.setAppError("");
    try {
      await api("/api/app/quit", { method: "POST" });
      this.onQuit?.();
    } catch (error) {
      this.setAppError(error.message || "Could not quit SingSong.");
    }
  }
}
