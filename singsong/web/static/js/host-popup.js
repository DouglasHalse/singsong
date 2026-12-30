import { MicMixer } from "./mics.js";
import { measureMicDelays } from "./mic-delay.js";
import { describeFirewall, firewallResultMessage } from "./setup-helpers.js";
import { DEFAULT_THEME, THEMES, applyTheme, esc, themeFor } from "./shared.js";

const $ = (selector) => document.querySelector(selector);

export const SETTINGS_TABS = ["get-started", "playback", "microphones", "guests", "display", "appearance", "app"];
const TABS = SETTINGS_TABS;
const MIC_LIVE_ERROR =
  "Could not start microphones. Check browser permission or reconnect the USB mics.";
const REPO_URL = "https://github.com/DouglasHalse/singsong";

export function formatCacheSize(bytes) {
  const value = Math.max(0, Number(bytes) || 0);
  if (value < 1024) return `${Math.round(value)} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let size = value / 1024;
  let index = 0;
  while (size >= 1024 && index < units.length - 1) {
    size /= 1024;
    index += 1;
  }
  const rounded = size >= 100 ? Math.round(size) : Math.round(size * 10) / 10;
  return `${rounded} ${units[index]}`;
}

export function cacheButtonLabels(caches) {
  return {
    audio: `Clear audio cache - ${formatCacheSize(caches?.audio)}`,
    prep: `Clear processing cache - ${formatCacheSize(caches?.prep)}`,
  };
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

export const REMOVER_STEP_COPY =
  "SingSong can create instrumental versions of any song. Requires a one-time ~8 GB download.";

export const REMOVER_SEARCH_WARNING =
  "Using instrumental search: SingSong looks for existing instrumental videos on YouTube and might not find one for every song you play. The vocal remover creates an instrumental for any song.";

const YOUTUBE_PREMIUM_COPY =
  "SingSong plays songs through YouTube's embedded player. Sign in with the Google account that has YouTube Premium so playback is not interrupted by ads.";

export const YOUTUBE_SIGNIN_LABEL = "Sign in with Google";
export const YOUTUBE_WAITING_LABEL = "Waiting for Google sign-in…";
export const YOUTUBE_SIGNED_NONE = "Signed in to YouTube";

const GOOGLE_G_SVG =
  '<svg class="google-g" viewBox="0 0 48 48" width="18" height="18" aria-hidden="true" focusable="false">' +
  '<path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/>' +
  '<path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/>' +
  '<path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/>' +
  '<path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/>' +
  "</svg>";

// The two Google sign-in controls: the Get started step and the Playback card.
export const YOUTUBE_CONTROLS = {
  step: {
    signin: "#youtube-signin-step",
    confirm: "#youtube-confirm-step",
    signed: "#youtube-step-signed",
    prefix: "#youtube-step-signed-prefix",
    email: "#youtube-step-signed-email",
    error: "#youtube-step-error",
  },
  card: {
    signin: "#youtube-signin",
    confirm: "#youtube-confirm",
    signed: "#youtube-signed",
    prefix: "#youtube-signed-prefix",
    email: "#youtube-signed-email",
    error: "#youtube-error",
  },
};

// idle -> waiting -> done ("Signed in as <email>"). The manual confirm button only exists
// where the server cannot verify the Chrome profile.
export function youtubeSignInView(config, verifyAvailable, waiting) {
  if (config?.youtube_confirmed) {
    const email = String(config.youtube_account_email || "");
    return {
      state: "done",
      prefix: email ? "Signed in as " : YOUTUBE_SIGNED_NONE,
      email,
      fallback: false,
    };
  }
  return {
    state: waiting ? "waiting" : "idle",
    label: waiting ? YOUTUBE_WAITING_LABEL : YOUTUBE_SIGNIN_LABEL,
    fallback: !verifyAvailable,
  };
}

function youtubeSignInHtml(ids) {
  const id = (selector) => selector.slice(1);
  return `<div class="step-actions">
    <button class="btn google" id="${id(ids.signin)}" type="button">${GOOGLE_G_SVG}<span class="btn-label">${YOUTUBE_SIGNIN_LABEL}</span></button>
    <button class="btn ghost" id="${id(ids.confirm)}" type="button">I'm signed in</button>
  </div>
  <span class="signin-status" id="${id(ids.signed)}" hidden>
    <span class="signin-tick" aria-hidden="true">✓</span>
    <span><span id="${id(ids.prefix)}"></span><span class="signin-email" id="${id(ids.email)}"></span></span>
  </span>
  <p class="small warning" id="${id(ids.error)}" hidden></p>`;
}

// Get started vocal remover step. Done when the remover is usable for the selected backing mode:
// instrumental search chosen, remote processing configured, or the local install is ready
// (including the Qwen3-ASR speech runtime when the configured pipeline needs it).
export function removerStepView(config, remover) {
  const cfg = config || {};
  const mode = cfg.backing_mode || "vocal_remover";
  const location = cfg.remover_location === "remote" ? "remote" : "local";
  const local = remover?.local || {
    available: Boolean(remover?.available),
    reason: remover?.reason,
  };
  const remote = remover?.remote || {};
  const remoteUrl = (remote.url ?? cfg.remover_remote_url ?? "").trim();
  const remoteConfigured = Boolean(remote.configured ?? remoteUrl);
  const install = remover?.install || { state: "idle", percent: 0, stage: "", error: null };
  const running = install.state === "installing";
  const percent = Math.max(0, Math.min(100, Number(install.percent) || 0));
  const asr = remover?.asr || {};
  const source =
    cfg.lyrics_source === "llm_refine" || cfg.lyrics_source === "raw_whisper"
      ? cfg.lyrics_source
      : "qwen_asr";
  const asrNeeded = (source === "qwen_asr" && location === "local") || Boolean(cfg.remover_share);
  const localReady = Boolean(local.available) && (!asrNeeded || Boolean(asr.ready));
  const base = {
    state: "fresh",
    done: false,
    running,
    showRecommended: true,
    showCopy: true,
    showWarning: false,
    statusText: "",
    errorText: "",
    showInstall: false,
    installLabel: "Install vocal remover",
    showSkip: false,
    showPlayback: false,
    showProgress: false,
    percent,
    stageText: running ? `${install.stage || "Installing…"} · ${percent}%` : "",
  };
  if (mode === "instrumental_search") {
    return {
      ...base,
      state: "search",
      done: true,
      showRecommended: false,
      showCopy: false,
      showWarning: true,
      showInstall: !running,
      showProgress: running,
    };
  }
  if (location === "remote") {
    if (remoteConfigured) {
      return {
        ...base,
        state: "remote",
        done: true,
        showRecommended: false,
        showCopy: false,
        statusText: "Using remote processing.",
      };
    }
    return {
      ...base,
      state: "remote-missing",
      showRecommended: false,
      showCopy: false,
      statusText:
        "Enter the remote processing server URL under Playback, or install the vocal remover on this PC.",
      showPlayback: true,
    };
  }
  if (localReady) {
    return {
      ...base,
      state: "installed",
      done: true,
      showRecommended: false,
      showCopy: false,
      statusText: "Installed in the SingSong data folder.",
    };
  }
  if (running) {
    return { ...base, state: "installing", showProgress: true };
  }
  if (install.state === "error") {
    return {
      ...base,
      state: "error",
      errorText: `Install failed: ${install.error || "unknown error"}`,
      showInstall: true,
      installLabel: "Retry install",
      showSkip: true,
    };
  }
  if (local.available) {
    return {
      ...base,
      state: "asr-missing",
      statusText: "The Qwen3-ASR speech model is not installed yet.",
      showInstall: Boolean(asr.installable),
      installLabel: "Install speech model",
      showSkip: true,
    };
  }
  if (remover?.installable) {
    return { ...base, state: "fresh", showInstall: true, showSkip: true };
  }
  return {
    ...base,
    state: "unavailable",
    showRecommended: false,
    statusText: `Vocal remover is unavailable on this PC (${remover?.reason || local.reason || "environment missing"}).`,
    showSkip: true,
  };
}

export const LLM_REFINE_WARNING =
  "LLM refine is selected, but the LLM URL and model name are not set: generated lyrics stay as the raw Whisper transcript. Enter both above, or choose Raw Whisper transcript.";

export function lyricsSourceView(config, remover) {
  const visible = (config?.backing_mode || "vocal_remover") === "vocal_remover";
  const requested = config?.lyrics_source;
  const source = requested === "raw_whisper" || requested === "llm_refine" ? requested : "qwen_asr";
  const showLlmFields = visible && source === "llm_refine";
  const llmUrl = (config?.llm_base_url || "").trim();
  const llmModel = (config?.llm_model || "").trim();
  const forceGenerated = Boolean(config?.force_generated_lyrics);
  const webLyrics = Boolean(config?.web_lyrics);
  const warning = showLlmFields && !remover?.llm ? LLM_REFINE_WARNING : "";
  const showAsr = visible && source === "qwen_asr";
  const asr = remover?.asr || {};
  const asrReady = Boolean(asr.ready);
  const asrInstallable = Boolean(asr.installable);
  const install = remover?.install || {};
  const installing = install.state === "installing";
  const asrInstalling = showAsr && !asrReady && asrInstallable && installing;
  const asrError = showAsr && !asrReady && !asrInstalling && install.state === "error";
  let asrNote = "";
  if (asrInstalling) {
    const percent = Math.max(0, Math.min(100, Number(install.percent) || 0));
    asrNote = `${install.stage || "Installing…"} · ${percent}%`;
  } else if (asrError) {
    asrNote = `Download failed: ${install.error || "unknown error"}`;
  }
  return {
    visible,
    source,
    showLlmFields,
    llmUrl,
    llmModel,
    forceGenerated,
    webLyrics,
    warning,
    showAsr,
    asrNote,
    asrError,
    asrRetryVisible: asrError && asrInstallable,
  };
}

export function lyricsSourceHtml() {
  return `<div class="eyebrow">Generated lyrics</div>
  <div class="backing-options" role="radiogroup" aria-label="Generated lyrics source">
    <label class="backing-option" id="lyrics-source-option-qwen">
      <input type="radio" name="lyrics-source" value="qwen_asr" id="lyrics-source-qwen">
      <span><strong>Qwen3-ASR</strong><span class="small muted">Transcribe the vocal stem with the Qwen3-ASR speech model and break lines with the Whisper word clock.</span><span class="small muted asr-status" id="lyrics-source-asr-note" hidden></span><button class="btn ghost asr-retry" id="lyrics-source-asr-retry" type="button" hidden>Retry download</button></span>
    </label>
    <label class="backing-option" id="lyrics-source-option-llm">
      <input type="radio" name="lyrics-source" value="llm_refine" id="lyrics-source-llm">
      <span><strong>LLM refine</strong><span class="small muted">Polish the Whisper transcript into corrected, punctuated lyric lines with the configured LLM.</span></span>
    </label>
    <label class="backing-option" id="lyrics-source-option-raw">
      <input type="radio" name="lyrics-source" value="raw_whisper" id="lyrics-source-raw">
      <span><strong>Raw Whisper transcript</strong><span class="small muted">Keep Whisper's transcript verbatim and skip the LLM.</span></span>
    </label>
  </div>
  <label class="check-row" id="lyrics-force-row"><input type="checkbox" id="lyrics-force"> Force generated lyrics for every song, even when synced lyrics are found</label>
  <label class="check-row" id="lyrics-web-row"><input type="checkbox" id="lyrics-web"> Search the web for the lyrics when no synced lyrics are found</label>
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
  const visible = (config?.backing_mode || "vocal_remover") === "vocal_remover";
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
  const mode = config?.backing_mode || "vocal_remover";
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
  const visible = (config?.backing_mode || "vocal_remover") === "vocal_remover";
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

export function themeOptionsHtml(current) {
  const active = themeFor(current).id;
  return THEMES.map((theme) => {
    const selected = theme.id === active;
    const swatch = `--sw-bg:${theme.bg};--sw-surface:${theme.surface};--sw-accent:${theme.accent};--sw-text:${theme.text}`;
    return `<label class="theme-option${selected ? " is-selected" : ""}" data-theme-id="${theme.id}"><span class="theme-swatch" style="${swatch}" aria-hidden="true"><span class="theme-swatch-card"><span class="theme-swatch-bar"></span><span class="theme-swatch-text"></span></span></span><span class="theme-option-name"><input type="radio" name="theme" value="${theme.id}"${selected ? " checked" : ""}>${esc(theme.label)}</span></label>`;
  }).join("");
}

function navItem(tab, label, { selected = false, hidden = false, badge = false } = {}) {
  const count = badge ? `<span class="nav-count" id="nav-get-started-count" hidden></span>` : "";
  return `<button class="nav-item tab" role="tab" type="button" id="tab-${tab}" data-tab="${tab}" aria-controls="pane-${tab}" aria-selected="${selected}"${hidden ? " hidden" : ""}><span class="nav-label">${label}</span>${count}</button>`;
}

function popupShellHtml() {
  return `<section class="popup settings-popup" role="dialog" aria-modal="true" aria-label="Settings">
    <aside class="settings-nav">
      <div class="settings-brand">
        <div class="eyebrow">SingSong</div>
        <div class="settings-title">Settings</div>
      </div>
      <nav class="settings-tabs" role="tablist" aria-label="Settings categories" aria-orientation="vertical">
        ${navItem("get-started", "Get started", { hidden: true, badge: true })}
        ${navItem("playback", "Playback", { selected: true })}
        ${navItem("microphones", "Microphones")}
        ${navItem("guests", "Guests")}
        ${navItem("display", "Display")}
        ${navItem("appearance", "Appearance")}
        ${navItem("app", "App")}
      </nav>
      <button class="btn ghost tiny settings-close" id="popup-close" type="button">Close</button>
    </aside>
    <div class="popup-body">
      <section class="tab-pane" id="pane-get-started" data-pane="get-started" hidden>${getStartedPaneHtml()}</section>
      <section class="tab-pane" id="pane-playback" data-pane="playback">${playbackPaneHtml()}</section>
      <section class="tab-pane" id="pane-microphones" data-pane="microphones" hidden>${microphonesPaneHtml()}</section>
      <section class="tab-pane" id="pane-guests" data-pane="guests" hidden>${guestsPaneHtml()}</section>
      <section class="tab-pane" id="pane-display" data-pane="display" hidden>${displayPaneHtml()}</section>
      <section class="tab-pane" id="pane-appearance" data-pane="appearance" hidden>${appearancePaneHtml()}</section>
      <section class="tab-pane" id="pane-app" data-pane="app" hidden>${appPaneHtml()}</section>
    </div>
  </section>`;
}

function getStartedPaneHtml() {
  return `<div class="pane-head">
    <div class="eyebrow">First run</div>
    <h2>Get started</h2>
  </div>
  <ol class="check-list">
    <li class="check-item" id="step-youtube">
      <span class="check-index" aria-hidden="true"><span class="check-num">1</span></span>
      <div class="check-body">
        <h3>YouTube Premium</h3>
        <p class="muted small" id="youtube-step-copy">${YOUTUBE_PREMIUM_COPY}</p>
        ${youtubeSignInHtml(YOUTUBE_CONTROLS.step)}
      </div>
    </li>
    <li class="check-item" id="step-remover">
      <span class="check-index" aria-hidden="true"><span class="check-num">2</span></span>
      <div class="check-body">
        <h3>Vocal remover <span class="rec-pill" id="remover-step-pill">Recommended</span></h3>
        <p class="muted small" id="remover-step-copy">${REMOVER_STEP_COPY}</p>
        <p class="warning small" id="remover-step-warning" hidden>${REMOVER_SEARCH_WARNING}</p>
        <p class="muted small" id="remover-step-status" hidden></p>
        <p class="warning small" id="remover-step-error" hidden></p>
        <div class="step-actions">
          <button class="btn primary" id="remover-step-install" type="button" hidden>Install vocal remover</button>
          <button class="btn ghost" id="remover-step-search" type="button" hidden>Use instrumental search instead</button>
          <button class="btn" id="remover-step-playback" type="button" hidden>Open Playback</button>
        </div>
        <div class="remover-install" id="remover-step-progress" hidden>
          <div class="prep-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" id="remover-step-bar"><span id="remover-step-fill"></span></div>
          <p class="small muted" id="remover-step-stage"></p>
        </div>
      </div>
    </li>
    <li class="check-item" id="step-mics">
      <span class="check-index" aria-hidden="true"><span class="check-num">3</span></span>
      <div class="check-body">
        <h3>Microphones</h3>
        <p class="muted small" id="mic-step-status">No microphones saved yet.</p>
        <div class="step-actions">
          <button class="btn" id="mic-jump" type="button">Set up microphones</button>
        </div>
      </div>
    </li>
    <li class="check-item" id="step-network">
      <span class="check-index" aria-hidden="true"><span class="check-num">4</span></span>
      <div class="check-body">
        <h3>Phones and network</h3>
        <p class="muted small">Guests join from the same Wi-Fi by scanning the lobby QR code. Check the guest address and firewall in Guests, then confirm a phone can open the link.</p>
        <div class="step-actions">
          <button class="btn" id="guests-jump" type="button">Open guests</button>
        </div>
      </div>
    </li>
  </ol>
  <div class="setup-finish">
    <button class="btn primary" id="finish-setup" type="button">Finish setup</button>
    <p class="small muted" id="finish-status"></p>
  </div>`;
}

function playbackPaneHtml() {
  return `<div class="pane-head">
    <div class="eyebrow">Karaoke</div>
    <h2>Playback</h2>
    <p class="muted small">How SingSong turns a queued song into lyrics and a backing track.</p>
  </div>

<section class="settings-card" id="step-backing">
  <div class="card-head">
    <h3>Backing track</h3>
    <span class="step-state" id="state-backing">Vocal remover</span>
  </div>
  <div class="backing-options" role="radiogroup" aria-label="Backing track source">
    <label class="backing-option" id="backing-option-remover">
      <input type="radio" name="backing-mode" value="vocal_remover" id="backing-remover">
      <span><strong>Vocal remover</strong><span class="small muted">Generate the instrumental from the song's own audio with neural vocal separation. When no lyrics are found, Whisper transcribes the vocals and an optional LLM polishes the lyrics.</span></span>
    </label>
    <label class="backing-option" id="backing-option-search">
      <input type="radio" name="backing-mode" value="instrumental_search" id="backing-search">
      <span><strong>Instrumental search</strong><span class="small muted">Find a karaoke or instrumental video on YouTube and verify it against the song.</span></span>
    </label>
  </div>
  <p class="small muted" id="backing-status"></p>
  <div class="remover-location" id="remover-location" hidden></div>
  <div class="lyrics-source" id="lyrics-source" hidden></div>
  <div class="remover-install" id="backing-install" hidden>
    <div class="step-actions">
      <button class="btn primary" id="backing-install-btn" type="button">Install vocal remover</button>
      <span class="small muted" id="backing-install-hint">One-time download (~8 GB) into the SingSong data folder.</span>
    </div>
    <div id="backing-install-progress" hidden>
      <div class="prep-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" id="backing-install-bar"><span id="backing-install-fill"></span></div>
      <p class="small muted" id="backing-install-stage"></p>
    </div>
  </div>
</section>

<section class="settings-card" id="youtube-card">
  <div class="card-head">
    <h3>YouTube Premium</h3>
    <span class="step-state" id="state-youtube">Pending</span>
  </div>
  <p class="muted small" id="youtube-copy">${YOUTUBE_PREMIUM_COPY}</p>
  ${youtubeSignInHtml(YOUTUBE_CONTROLS.card)}
</section>`;
}

function microphonesPaneHtml() {
  return `<div class="pane-head">
    <div class="eyebrow">Audio</div>
    <h2>Microphones</h2>
  </div>
  <p class="muted small" id="mic-intro">Allow microphone access, choose up to two USB microphones, and test that each meter moves when you speak into it. They are mixed into the TV output by this browser. Keep speaker volume moderate and point mics away from the TV to avoid feedback.</p>
  <section class="settings-card" id="mic-tab">
    <div class="card-head">
      <h3>Microphone setup</h3>
      <span class="step-state" id="state-mics">Pending</span>
    </div>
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
  </section>
  <section class="settings-card" id="mic-live-card">
    <div class="card-head">
      <h3>Live mix</h3>
    </div>
    <div class="live-mix">
      <button class="btn primary" id="mic-enable" type="button">Enable microphones</button>
      <div class="mic-rows" id="mic-rows"></div>
      <p class="small muted" id="mic-live-status">Not started for this session.</p>
      <p class="small error" id="mic-live-error"></p>
    </div>
  </section>
  <section class="settings-card" id="mic-delay-card">
    <div class="card-head">
      <h3>Delay test</h3>
    </div>
    <div class="delay-test">
      <div class="step-actions">
        <button class="btn ghost" id="mic-delay-run" type="button" disabled>Play test tone</button>
        <span class="small muted" id="mic-delay-status"></span>
      </div>
      <p class="small muted" id="mic-delay-monitor" hidden></p>
      <div class="delay-results" id="mic-delay-results" hidden></div>
    </div>
  </section>`;
}

export function delayResultMarkup({ label, ms }) {
  const ok = Number.isFinite(ms);
  return `<div class="delay-row"><span class="mic-label">${esc(label)}</span><span class="delay-value${ok ? "" : " is-missing"}">${ok ? `${Math.round(ms)} ms` : "No response"}</span></div>`;
}

function guestsPaneHtml() {
  return `<div class="pane-head">
    <div class="eyebrow">Room</div>
    <h2>Guests</h2>
  </div>
  <section class="settings-card" id="room-join">
    <div class="card-head">
      <h3>Join SingSong</h3>
    </div>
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
  </section>
  <section class="settings-card" id="network-card">
    <div class="card-head">
      <h3>Guest address</h3>
      <span class="step-state" id="state-network">Pending</span>
    </div>
    <p class="muted small">Pick this computer's address on the local network, allow SingSong through the firewall if needed, then confirm a phone can open the guest URL.</p>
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
  <section class="settings-card" id="guest-control-card">
    <div class="card-head">
      <h3>Queue control</h3>
    </div>
    <label class="check-row"><input type="checkbox" id="guest-control-toggle"> Let any guest control the playing song and remove any waiting song</label>
    <p class="small muted">When off, guests can control only the playing song they requested and remove only the waiting songs they added. Turn this on when anyone should be able to run the queue from their phone.</p>
    <p class="small muted" id="guest-control-status"></p>
  </section>`;
}

function displayPaneHtml() {
  return `<div class="pane-head">
    <div class="eyebrow">Output</div>
    <h2>Display</h2>
  </div>
  <section class="settings-card" id="remote-display-card">
    <div class="card-head">
      <h3>Remote display</h3>
    </div>
    <p class="muted small">Open this address in the browser of a TV or another device on the same Wi-Fi. It shows the lobby QR, queue, and lyrics; audio and microphones stay on this device.</p>
    <div class="display-url-row">
      <code id="display-url"></code>
      <button class="btn ghost tiny" id="copy-display-url" type="button">Copy link</button>
    </div>
    <p class="small muted" id="display-url-status"></p>
  </section>
  <!-- Cast display is hidden for now: Cast is not supported yet. Remove the hidden attribute to bring the card back. -->
  <section class="settings-card" id="step-cast" hidden>
    <div class="card-head">
      <h3>Cast display</h3>
      <span class="step-state" id="state-cast">Off</span>
    </div>
    <p class="muted small">Cast the lobby QR, queue, and lyrics to a Chromecast. Audio stays on this laptop.</p>
    <p class="small muted" id="cast-setup-ref">Setup instructions: <code>docs/cast-setup.md</code>.</p>
    <label>Cast receiver App ID<input id="cast-app-id" type="text" maxlength="64" placeholder="XXXXXXXX" autocomplete="off"></label>
    <div class="step-actions">
      <button class="btn primary" id="cast-save" type="button">Save Cast App ID</button>
    </div>
    <p class="small muted" id="cast-status"></p>
  </section>`;
}

function appearancePaneHtml() {
  return `<div class="pane-head">
    <div class="eyebrow">Look</div>
    <h2>Appearance</h2>
  </div>
  <section class="settings-card" id="theme-card">
    <div class="card-head">
      <h3>Theme</h3>
    </div>
    <div class="theme-options" id="theme-options" role="radiogroup" aria-label="Theme">${themeOptionsHtml(DEFAULT_THEME)}</div>
    <p class="small error" id="theme-status"></p>
  </section>`;
}

function appPaneHtml() {
  return `<div class="pane-head">
    <div class="eyebrow">SingSong</div>
    <h2>App</h2>
  </div>
  <section class="settings-card" id="app-tab">
    <div class="card-head">
      <h3>Status</h3>
    </div>
    <div class="app-status">
      <div class="app-row"><span class="app-label">Server</span><span class="app-value" id="app-server">…</span></div>
      <div class="app-row"><span class="app-label">App</span><span class="app-value" id="app-version">…</span></div>
      <div class="app-row"><span class="app-label">Platform</span><span class="app-value" id="app-platform">…</span></div>
    </div>
  </section>
  <section class="settings-card" id="app-files">
    <div class="card-head">
      <h3>Files</h3>
    </div>
    <div class="app-rows">
      <div class="app-row"><span class="app-label">Data folder</span><code id="app-data-path">…</code><button class="btn ghost tiny" id="open-data" type="button">Open data folder</button></div>
      <div class="app-row"><span class="app-label">Logs</span><code id="app-logs-path">…</code><button class="btn ghost tiny" id="open-logs" type="button">Open logs</button></div>
      <div class="app-row"><span class="app-label">Chrome</span><code id="app-chrome-path">…</code></div>
      <div class="app-row"><span class="app-label">Chrome profile</span><code id="app-chrome-profile">…</code></div>
    </div>
    <p class="small muted" id="app-chrome-note" hidden></p>
  </section>
  <section class="settings-card" id="app-maintenance">
    <div class="card-head">
      <h3>Maintenance</h3>
    </div>
    <div class="step-actions">
      <button class="btn ghost" id="clear-audio" type="button">Clear audio cache</button>
      <button class="btn ghost" id="clear-prep" type="button">Clear processing cache</button>
      <button class="btn ghost" id="show-diagnostics" type="button">Show diagnostics</button>
    </div>
    <pre id="diagnostics" hidden></pre>
  </section>
  <section class="settings-card" id="app-startup">
    <div class="card-head">
      <h3>Startup</h3>
    </div>
    <label class="check-row"><input type="checkbox" id="autostart-toggle"> Start SingSong at login (minimized to tray)</label>
    <p class="small muted" id="autostart-hint" hidden>Start at login is only available in the installed desktop app.</p>
  </section>
  <section class="settings-card" id="app-about">
    <div class="card-head">
      <h3>About</h3>
    </div>
    <div class="about"><p class="small muted"><a href="${REPO_URL}" target="_blank" rel="noopener">github.com/DouglasHalse/singsong</a></p></div>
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
    this.nativeMonitor = false;
    this.monitorMode = "";
    this.monitorLatencyMs = null;
    this.monitorSyncTimer = 0;
    this.info = null;
    this.devices = [];
    this.savedIds = [];
    this.resetMicPicks = false;
    this.deviceWatch = null;
    this.mode = "idle";
    this.gains = [1, 1];
    this.mutes = [false, false];
    // Master × per-mic level from the host mix: scales each mic's monitor output (browser and native).
    this.micLevels = [1, 1];
    this.selectStatus = null;
    this.selectError = "";
    this.liveError = "";
    this.rowsCount = -1;
    this.delayRunning = false;
    this.delayResults = null;
    this.delayError = "";
    this.pausedMonitor = null;
    this.measureDelay = measureMicDelays;
    this.returnFocus = null;
    this.installPoll = null;
    this.installWasRunning = false;
    this.youtubePoll = null;
    this.youtubeWaiting = false;
    this.currentTab = "playback";
    this.explicitTab = null;
    this.pendingAuto = false;

    this.root.innerHTML = popupShellHtml();
    this.bind();
    this.watchDevices();
    this.renderMicStatus();
    this.renderLiveRows();
    this.renderLiveStatus();
    this.renderMicErrors();
    this.renderDelayTest();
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
      tab.addEventListener("click", () => {
        this.explicitTab = tab.dataset.tab;
        this.pendingAuto = false;
        this.selectTab(tab.dataset.tab);
      });
    });

    $("#popup-close").addEventListener("click", () => this.close());
    $("#youtube-signin").addEventListener("click", () =>
      this.startYouTubeSignin("card"),
    );
    $("#youtube-signin-step").addEventListener("click", () =>
      this.startYouTubeSignin("step"),
    );
    $("#youtube-confirm").addEventListener("click", () =>
      this.patchSetup({ youtube_confirmed: true }, null),
    );
    $("#youtube-confirm-step").addEventListener("click", () =>
      this.patchSetup({ youtube_confirmed: true }, "#finish-status"),
    );
    $("#mic-jump").addEventListener("click", () => this.selectTab("microphones"));
    $("#guests-jump").addEventListener("click", () => this.selectTab("guests"));
    $("#host-save").addEventListener("click", () => this.saveHost());
    $("#firewall-open").addEventListener("click", () => this.openFirewall());
    $("#network-confirm").addEventListener("click", () =>
      this.patchSetup({ network_confirmed: true }, "#network-status"),
    );
    $("#guest-control-toggle").addEventListener("change", (event) =>
      this.setGuestControl(event.target),
    );
    this.root.querySelector("#theme-options").addEventListener("change", (event) => {
      if (event.target?.checked) void this.setTheme(event.target);
    });
    this.root.querySelectorAll('input[name="backing-mode"]').forEach((input) => {
      input.addEventListener("change", () => {
        if (!input.checked) return;
        void this.patchSetup({ backing_mode: input.value }, "#backing-status");
      });
    });
    this.root.querySelector("#lyrics-source").addEventListener("change", (event) => {
      if (event.target.closest?.("#lyrics-web")) {
        void this.patchSetup(
          { web_lyrics: Boolean(event.target.checked) },
          "#backing-status",
        );
        return;
      }
      if (event.target.closest?.("#lyrics-force")) {
        void this.patchSetup(
          { force_generated_lyrics: Boolean(event.target.checked) },
          "#backing-status",
        );
        return;
      }
      const input = event.target.closest?.('input[name="lyrics-source"]');
      if (!input || !input.checked) return;
      void this.patchSetup({ lyrics_source: input.value }, "#backing-status");
    });
    this.root.querySelector("#lyrics-source").addEventListener("click", (event) => {
      if (event.target.closest?.("#lyrics-source-save")) {
        void this.saveLlmSettings();
      } else if (event.target.closest?.("#lyrics-source-test")) {
        void this.testLlmConnection();
      } else if (event.target.closest?.("#lyrics-source-asr-retry")) {
        event.preventDefault?.();
        void this.startRemoverInstall();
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
    $("#remover-step-install").addEventListener("click", () => void this.installFromStep());
    $("#remover-step-search").addEventListener("click", () =>
      this.patchSetup({ backing_mode: "instrumental_search" }, "#remover-step-status"),
    );
    $("#remover-step-playback").addEventListener("click", () => this.selectTab("playback"));
    $("#finish-setup").addEventListener("click", () => this.finishSetup());
    $("#cast-save").addEventListener("click", () => this.saveCast());
    $("#copy-display-url").addEventListener("click", () => this.copyDisplayUrl());

    $("#mic-permission").addEventListener("click", () => this.askPermission());
    $("#mic-test").addEventListener("click", () => this.testSelected());
    $("#mic-save").addEventListener("click", () => this.saveMics());
    $("#mic-select-0").addEventListener("change", () => this.micPickChanged(0));
    $("#mic-select-1").addEventListener("change", () => this.micPickChanged(1));
    $("#mic-enable").addEventListener("click", () => this.enableMics());
    $("#mic-delay-run").addEventListener("click", () => this.runDelayTest());

    $("#open-data").addEventListener("click", () => this.openFolder("data"));
    $("#open-logs").addEventListener("click", () => this.openFolder("logs"));
    $("#clear-audio").addEventListener("click", () => this.clearCache("audio"));
    $("#clear-prep").addEventListener("click", () => this.clearCache("prep"));
    $("#show-diagnostics").addEventListener("click", () => this.toggleDiagnostics());
    $("#autostart-toggle").addEventListener("change", (event) =>
      this.setAutostart(event.target),
    );
    $("#quit-app").addEventListener("click", () => this.quitApp());
  }

  needsOnboarding() {
    const info = this.info;
    if (!info) return false;
    const config = info.config || {};
    return Boolean(info.setup_needed ?? (!config.setup_complete || (info.missing || []).length > 0));
  }

  defaultTab() {
    return this.needsOnboarding() ? "get-started" : "playback";
  }

  async open(tab = null, { reveal } = {}) {
    if (!this.isOpen) this.returnFocus = document.activeElement;
    this.root.hidden = false;
    const known = TABS.includes(tab) ? tab : null;
    // Legacy "setup" callers (the header remote pill) target Backing track in Playback.
    this.explicitTab = known || (reveal ? "playback" : null);
    this.pendingAuto = !this.explicitTab;
    this.selectTab(this.explicitTab || this.defaultTab());
    this.onOpenChange?.(true);
    const activeTab = this.root.querySelector('.tab[aria-selected="true"]');
    if (activeTab) activeTab.focus();
    try {
      await this.loadSetup();
    } finally {
      if (reveal) this.reveal(reveal);
    }
    this.syncYouTubePoll();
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
    this.stopYouTubePoll();
    this.youtubeWaiting = false;
    this.root.hidden = true;
    if (this.returnFocus?.focus) this.returnFocus.focus();
    this.returnFocus = null;
    this.onOpenChange?.(false);
  }

  selectTab(name) {
    if (!TABS.includes(name)) return;
    this.currentTab = name;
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
      const status = $("#finish-status");
      if (status) status.textContent = error.message || "Could not load setup.";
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

    const getStartedTab = $("#tab-get-started");
    if (getStartedTab) getStartedTab.hidden = !needed;
    const count = $("#nav-get-started-count");
    if (count) {
      count.hidden = missing.length === 0;
      count.textContent = missing.length ? String(missing.length) : "";
      count.title = missing.length
        ? `${missing.length} step${missing.length === 1 ? "" : "s"} remaining`
        : "";
    }
    if (this.pendingAuto) {
      this.pendingAuto = false;
      this.selectTab(needed ? "get-started" : "playback");
    } else if (!needed && this.currentTab === "get-started") {
      this.selectTab("playback");
    }

    $("#popup-room-code").textContent = info.room_code || "";
    $("#popup-guest-url").textContent = info.guest_url || "";
    $("#popup-qr").innerHTML = info.qr_svg || "";

    this.renderYouTube();

    const micCount = this.savedIds.length;
    this.setCheckItem("#step-mics", micCount > 0);
    $(
      "#mic-step-status",
    ).textContent = micCount
      ? `${micCount} microphone${micCount === 1 ? "" : "s"} saved.`
      : "No microphones saved yet.";

    const networkDone = Boolean(config.network_confirmed);
    this.setStepState("#state-network", networkDone);
    this.setCheckItem("#step-network", networkDone);
    const networkConfirm = $("#network-confirm");
    if (networkConfirm) {
      networkConfirm.disabled = networkDone;
      networkConfirm.textContent = networkDone ? "Checked" : "I've checked from a phone";
    }

    $(
      "#cast-app-id",
    ).value = config.cast_app_id || "";
    const guestControl = $("#guest-control-toggle");
    if (guestControl) guestControl.checked = Boolean(config.guest_control);
    const castState = $("#state-cast");
    castState.textContent = config.cast_app_id ? "Configured" : "Off";
    castState.classList.toggle("done", Boolean(config.cast_app_id));
    const castRef = $("#cast-setup-ref");
    if (castRef) castRef.hidden = Boolean(config.cast_app_id);
    const displayUrl = $("#display-url");
    if (displayUrl) displayUrl.textContent = info.display_url || "";
    this.renderBacking(config);
    this.renderTheme(config);

    $(
      "#finish-setup",
    ).hidden = !needed;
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
    if (!element) return;
    element.textContent = done ? "Done" : "Pending";
    element.classList.toggle("done", Boolean(done));
  }

  setCheckItem(selector, done) {
    const item = $(selector);
    if (item) item.classList.toggle("done", Boolean(done));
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
    const mode = config.backing_mode || "vocal_remover";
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
    this.renderRemoverStep(config);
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

  renderRemoverStep(config) {
    const view = removerStepView(config, this.info?.vocal_remover);
    this.setCheckItem("#step-remover", view.done);
    const pill = $("#remover-step-pill");
    if (pill) pill.hidden = !view.showRecommended;
    const copy = $("#remover-step-copy");
    if (copy) copy.hidden = !view.showCopy;
    const warning = $("#remover-step-warning");
    if (warning) warning.hidden = !view.showWarning;
    const status = $("#remover-step-status");
    if (status) {
      status.hidden = !view.statusText;
      status.textContent = view.statusText;
    }
    const error = $("#remover-step-error");
    if (error) {
      error.hidden = !view.errorText;
      error.textContent = view.errorText;
    }
    const install = $("#remover-step-install");
    if (install) {
      install.hidden = !view.showInstall;
      install.textContent = view.installLabel;
    }
    const skip = $("#remover-step-search");
    if (skip) skip.hidden = !view.showSkip;
    const playback = $("#remover-step-playback");
    if (playback) playback.hidden = !view.showPlayback;
    const progress = $("#remover-step-progress");
    if (progress) progress.hidden = !view.showProgress;
    if (view.showProgress) {
      const fill = $("#remover-step-fill");
      if (fill) fill.style.width = `${view.percent}%`;
      const bar = $("#remover-step-bar");
      if (bar) bar.setAttribute("aria-valuenow", String(view.percent));
      const stage = $("#remover-step-stage");
      if (stage) stage.textContent = view.stageText;
    }
    this.pollRemoverInstall(view.running);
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
    const force = $("#lyrics-force");
    if (force) force.checked = Boolean(view.forceGenerated);
    const web = $("#lyrics-web");
    if (web) web.checked = Boolean(view.webLyrics);
    const fields = $("#lyrics-source-llm-fields");
    if (fields) fields.hidden = !view.showLlmFields;
    const asrNote = $("#lyrics-source-asr-note");
    if (asrNote) {
      asrNote.textContent = view.asrNote || "";
      asrNote.hidden = !view.asrNote;
      asrNote.className = view.asrError ? "small error asr-status" : "small muted asr-status";
    }
    const asrRetry = $("#lyrics-source-asr-retry");
    if (asrRetry) asrRetry.hidden = !view.asrRetryVisible;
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
      this.syncSetupProgress();
    } catch {
      /* transient fetch error: keep polling */
    }
  }

  // An install finishing while the dialog is open changes the server's `missing` list (the vocal
  // remover step feeds it); refresh the Get started rail badge, banner and Finish button without
  // re-rendering the whole dialog.
  syncSetupProgress() {
    const info = this.info;
    if (!info) return;
    const config = info.config || {};
    const missing = info.missing || [];
    const needed = info.setup_needed ?? (!config.setup_complete || missing.length > 0);
    const getStartedTab = $("#tab-get-started");
    if (getStartedTab) getStartedTab.hidden = !needed;
    const count = $("#nav-get-started-count");
    if (count) {
      count.hidden = missing.length === 0;
      count.textContent = missing.length ? String(missing.length) : "";
      count.title = missing.length
        ? `${missing.length} step${missing.length === 1 ? "" : "s"} remaining`
        : "";
    }
    if (!needed && this.currentTab === "get-started") this.selectTab("playback");
    const finish = $("#finish-setup");
    if (finish) {
      finish.hidden = !needed;
      finish.disabled = missing.length > 0;
    }
  }

  async startRemoverInstall() {
    const button = $("#backing-install-btn");
    if (button) button.disabled = true;
    try {
      const payload = await api("/api/remover/install", { method: "POST" });
      this.applyPayload(payload);
    } catch (error) {
      const message = error.message || "Could not start the install.";
      const stage = $("#backing-install-stage");
      if (stage) stage.textContent = message;
      const stepError = $("#remover-step-error");
      if (stepError) {
        stepError.textContent = message;
        stepError.hidden = false;
      }
      if (button) button.disabled = false;
    }
  }

  // The Get started step installs the vocal remover (and the speech runtime when needed) and
  // switches a saved instrumental-search choice back to the vocal remover first, so the step
  // shows the download progress instead of staying on the search state.
  async installFromStep() {
    if ((this.info?.config?.backing_mode || "vocal_remover") !== "vocal_remover") {
      const saved = await this.patchSetup(
        { backing_mode: "vocal_remover" },
        "#remover-step-status",
      );
      if (!saved) return;
    }
    await this.startRemoverInstall();
  }

  renderFirewall(firewall) {
    $("#firewall-status").textContent = describeFirewall(firewall);
    const text = firewall?.command || "";
    $("#firewall-command-text").textContent = text;
    $("#firewall-command").hidden = !text;
  }

  async setGuestControl(input) {
    const saved = await this.patchSetup({ guest_control: input.checked }, "#guest-control-status");
    if (!saved) {
      input.checked = Boolean(this.info?.config?.guest_control);
      return;
    }
    $("#guest-control-status").textContent = input.checked
      ? "Guests can now skip the playing song and remove any waiting song."
      : "Guests can skip and remove only their own songs again.";
  }

  renderTheme(config) {
    const active = themeFor(config?.theme).id;
    for (const input of this.root.querySelectorAll('input[name="theme"]')) {
      const selected = input.value === active;
      if (input.checked !== selected) input.checked = selected;
      input.closest?.(".theme-option")?.classList.toggle("is-selected", selected);
    }
  }

  async setTheme(input) {
    const value = themeFor(input?.value).id;
    const previous = themeFor(this.info?.config?.theme).id;
    if (value === previous) return;
    // Paint the choice while the PATCH is in flight; fall back to the saved theme if it fails.
    applyTheme(value);
    const saved = await this.patchSetup({ theme: value }, "#theme-status");
    if (!saved) {
      applyTheme(previous);
      this.renderTheme(this.info?.config);
    }
  }

  async startYouTubeSignin(key) {
    const ids = YOUTUBE_CONTROLS[key] || YOUTUBE_CONTROLS.card;
    const error = $(ids.error);
    if (error) {
      error.textContent = "";
      error.hidden = true;
    }
    this.youtubeWaiting = true;
    this.renderYouTube();
    try {
      const data = await api("/api/youtube/signin", { method: "POST" });
      if (!data.started && data.url) window.open(data.url, "_blank", "noopener");
      if (!this.info?.youtube_verify) {
        this.youtubeWaiting = false;
        this.renderYouTube();
      }
      this.syncYouTubePoll();
    } catch (failure) {
      this.youtubeWaiting = false;
      this.renderYouTube();
      if (error) {
        error.textContent = failure.message || "Could not open the Google sign-in window.";
        error.hidden = false;
      }
    }
  }

  renderYouTube() {
    const config = this.info?.config || {};
    const view = youtubeSignInView(
      config,
      Boolean(this.info?.youtube_verify),
      this.youtubeWaiting,
    );
    const done = view.state === "done";
    if (done) this.stopYouTubePoll();
    this.setStepState("#state-youtube", done);
    this.setCheckItem("#step-youtube", done);
    for (const selector of ["#youtube-copy", "#youtube-step-copy"]) {
      const copy = $(selector);
      if (copy) copy.hidden = done;
    }
    for (const ids of Object.values(YOUTUBE_CONTROLS)) {
      const signin = $(ids.signin);
      if (signin) {
        signin.hidden = done;
        signin.disabled = view.state === "waiting";
        const shown = done ? "hidden" : view.state;
        if (signin.dataset.state !== shown) {
          signin.dataset.state = shown;
          signin.innerHTML =
            view.state === "waiting"
              ? `<span class="spinner" aria-hidden="true"></span><span class="btn-label">${YOUTUBE_WAITING_LABEL}</span>`
              : `${GOOGLE_G_SVG}<span class="btn-label">${YOUTUBE_SIGNIN_LABEL}</span>`;
        }
      }
      const confirm = $(ids.confirm);
      if (confirm) confirm.hidden = done || !view.fallback;
      const signed = $(ids.signed);
      if (signed) signed.hidden = !done;
      const prefix = $(ids.prefix);
      if (prefix) prefix.textContent = done ? view.prefix : "";
      const email = $(ids.email);
      if (email) {
        email.textContent = done ? view.email : "";
        email.hidden = !done || !view.email;
      }
    }
  }

  // The sign-in lives in the SingSong Chrome profile; the server verifies it over the browser's
  // DevTools endpoint and confirms `youtube_confirmed`, so the button resolves without a press.
  syncYouTubePoll() {
    const verifiable = Boolean(this.info?.youtube_verify);
    const confirmed = Boolean(this.info?.config?.youtube_confirmed);
    if (!this.isOpen || confirmed || !verifiable) {
      this.stopYouTubePoll();
      return;
    }
    if (!this.youtubePoll) {
      this.youtubePoll = setInterval(() => void this.refreshYouTubeStatus(), 2500);
    }
  }

  stopYouTubePoll() {
    if (!this.youtubePoll) return;
    clearInterval(this.youtubePoll);
    this.youtubePoll = null;
  }

  async refreshYouTubeStatus() {
    if (!this.isOpen) return this.stopYouTubePoll();
    try {
      const payload = await api("/api/youtube/status");
      if (!payload?.config?.youtube_confirmed) return;
      this.youtubeWaiting = false;
      this.applyPayload(payload);
    } catch {
      /* transient fetch error: keep polling */
    }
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

  async copyDisplayUrl() {
    const status = $("#display-url-status");
    const url = ($("#display-url")?.textContent || "").trim();
    if (!url) return;
    if (status) status.textContent = "";
    try {
      await navigator.clipboard.writeText(url);
      if (status) status.textContent = "Copied to the clipboard.";
    } catch {
      if (status) status.textContent = "Could not copy — select the address and copy it.";
    }
  }

  micOptions(selected) {
    const options = [`<option value="">Off</option>`];
    let matched = false;
    for (const device of this.devices) {
      const active = device.deviceId === selected;
      if (active) matched = true;
      options.push(
        `<option value="${esc(device.deviceId)}"${active ? " selected" : ""}>${esc(device.label)}</option>`,
      );
    }
    if (selected && !matched) {
      // A saved id the browser no longer lists (unplugged, or moved to another USB port,
      // which gives the device a new id on Windows). Keep the slot explicit instead of
      // letting the select fall back to "Off".
      options.push(
        `<option value="${esc(selected)}" selected>Saved microphone — not connected</option>`,
      );
    }
    return options.join("");
  }

  populateMicSelects() {
    const hadOptions = Boolean($("#mic-select-0").innerHTML);
    const keep = hadOptions && !this.resetMicPicks;
    this.resetMicPicks = false;
    const [saved1 = "", saved2 = ""] = this.savedIds;
    const [first, second] = this.distinctPicks(
      keep ? $("#mic-select-0").value : saved1,
      keep ? $("#mic-select-1").value : saved2,
    );
    $("#mic-select-0").innerHTML = this.micOptions(first);
    $("#mic-select-1").innerHTML = this.micOptions(second);
  }

  // The same device cannot fill both slots: the server saves one id and two streams would
  // record the same microphone.
  distinctPicks(first, second) {
    if (!first || first !== second) return [first || "", second || ""];
    return [first, ""];
  }

  micPickChanged(changed) {
    const other = changed === 0 ? $("#mic-select-1") : $("#mic-select-0");
    const pick = $(`#mic-select-${changed}`).value;
    if (pick && other.value === pick) other.value = "";
  }

  // Device ids picked in the selects that the browser can actually open: a "not connected"
  // saved id is left out, and the same device picked in both slots counts once.
  pickedMicIds() {
    const picks = [
      ...new Set([$("#mic-select-0").value, $("#mic-select-1").value].filter(Boolean)),
    ];
    if (!this.devices.length) return picks;
    const available = new Set(this.devices.map((device) => device.deviceId));
    return picks.filter((id) => available.has(id));
  }

  // Chrome fires devicechange when a microphone is plugged in, unplugged or moved to another
  // USB port; the list read at "Enable microphone access" is stale by then.
  watchDevices() {
    const media = globalThis.navigator?.mediaDevices;
    if (!media?.addEventListener || this.deviceWatch) return;
    this.deviceWatch = () => void this.refreshDevices();
    media.addEventListener("devicechange", this.deviceWatch);
  }

  async refreshDevices() {
    if (!this.devices.length) return;
    try {
      this.devices = await this.mixer.enumerateInputs();
    } catch {
      return;
    }
    this.renderMic();
  }

  renderMic() {
    const enumerated = this.devices.length > 0;
    $(
      "#mic-selects",
    ).hidden = !enumerated;
    if (enumerated) this.populateMicSelects();
    const intro = $("#mic-intro");
    if (intro) intro.hidden = this.savedIds.length > 0;
    this.setStepState("#state-mics", this.savedIds.length > 0);
    this.renderMicStatus();
    this.renderMicErrors();
    this.renderLiveRows();
    this.renderLiveStatus();
    this.renderDelayTest();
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
        this.scheduleMonitorSync();
      });
    });
    container.querySelectorAll("input[data-mute]").forEach((input) => {
      const index = Number(input.dataset.mute);
      input.checked = Boolean(this.mutes[index]);
      input.addEventListener("change", () => {
        this.mutes[index] = input.checked;
        if (this.mixer.channels.length) this.mixer.setMuted(index, this.mutes[index]);
        this.scheduleMonitorSync();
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
    const available = new Set(this.devices.map((device) => device.deviceId));
    const openable = ids.filter(Boolean).filter((id) => !available.size || available.has(id));
    if (!openable.length) return false;
    try {
      await this.mixer.start(openable);
    } catch {
      void this.stopNativeMonitor();
      this.renderDelayTest();
      return false;
    }
    for (let index = 0; index < this.mixer.channels.length; index += 1) {
      this.mixer.setGain(index, this.gains[index] ?? 1);
      this.mixer.setMuted(index, Boolean(this.mutes[index]));
      this.mixer.setOutputLevel(index, this.micLevels[index] ?? 1);
    }
    this.delayResults = null;
    this.delayError = "";
    await this.syncNativeMonitor();
    this.renderDelayTest();
    return true;
  }

  setMicLevels(levels) {
    const list = Array.isArray(levels) ? levels : [];
    this.micLevels = [0, 1].map((index) => {
      const level = Number(list[index] ?? 1);
      return Number.isFinite(level) ? Math.max(0, Math.min(1, level)) : 1;
    });
    for (let index = 0; index < this.mixer.channels.length; index += 1) {
      this.mixer.setOutputLevel(index, this.micLevels[index]);
    }
    this.scheduleMonitorSync();
  }

  // Native monitoring: on Linux the sidecar loops each microphone through PipeWire
  // (pw-loopback, ~10 ms), on Windows through WASAPI streams (~50 ms), instead of the
  // browser Web Audio path (~200 ms). The server answers which backend took over; when one
  // did, the browser monitor is silenced.
  async syncNativeMonitor() {
    const count = this.mixer.channels.length;
    const payload = {
      mics: this.mixer.channels.map((channel) => ({ label: channel.label || "" })),
      gains: this.gains.slice(0, count).map((gain, index) => gain * (this.micLevels[index] ?? 1)),
      mutes: this.mutes.slice(0, count),
    };
    try {
      const result = await api("/api/mics/monitor", jsonOptions("POST", payload));
      const mode = result?.mode;
      const native = mode === "pipewire" || mode === "wasapi";
      this.setNativeMonitor(native);
      this.monitorMode = native ? mode : "";
      this.monitorLatencyMs = native && Number.isFinite(result?.latency_ms) ? result.latency_ms : null;
    } catch {
      this.setNativeMonitor(false);
    }
    this.renderDelayTest();
  }

  setNativeMonitor(active) {
    this.nativeMonitor = Boolean(active);
    if (!this.nativeMonitor) {
      this.monitorMode = "";
      this.monitorLatencyMs = null;
    }
    this.mixer.setMonitorOutput(!this.nativeMonitor);
  }

  scheduleMonitorSync() {
    if (!this.nativeMonitor || this.monitorSyncTimer) return;
    this.monitorSyncTimer = setTimeout(() => {
      this.monitorSyncTimer = 0;
      void this.syncNativeMonitor();
    }, 80);
  }

  async stopNativeMonitor() {
    if (this.monitorSyncTimer) {
      clearTimeout(this.monitorSyncTimer);
      this.monitorSyncTimer = 0;
    }
    this.setNativeMonitor(false);
    try {
      await api("/api/mics/monitor", { method: "DELETE" });
    } catch {}
    this.renderDelayTest();
  }

  setMicMode(mode) {
    const wasActive = this.mode === "live";
    this.mode = mode;
    const active = this.mode === "live";
    this.renderLiveRows();
    this.renderLiveStatus();
    this.renderDelayTest();
    if (active !== wasActive) this.onMicStateChange?.(active);
  }

  renderDelayTest() {
    const active = this.mixer.channels.length > 0;
    const button = $("#mic-delay-run");
    if (button) {
      button.disabled = this.delayRunning || !active;
      button.textContent = this.delayRunning ? "Playing tone…" : "Play test tone";
    }
    const status = $("#mic-delay-status");
    if (status) {
      status.textContent = this.delayError || (active ? "" : "Enable microphones first.");
    }
    const monitor = $("#mic-delay-monitor");
    if (monitor) {
      const delay = active && Number.isFinite(this.monitorLatencyMs) ? this.monitorLatencyMs : null;
      monitor.hidden = delay === null;
      monitor.textContent =
        delay === null
          ? ""
          : `Monitor delay ${Math.round(delay)} ms (${this.monitorMode === "pipewire" ? "PipeWire" : "WASAPI"})`;
    }
    const results = $("#mic-delay-results");
    if (results) {
      const rows = active ? this.delayResults || [] : [];
      results.hidden = rows.length === 0;
      results.innerHTML = rows.map(delayResultMarkup).join("");
    }
  }

  // The tone must not be monitored while it plays, or the speakers and mics feed back.
  async pauseMonitor() {
    if (this.monitorSyncTimer) {
      clearTimeout(this.monitorSyncTimer);
      this.monitorSyncTimer = 0;
    }
    const paused = { native: this.nativeMonitor, output: this.mixer.monitorOutput };
    if (this.nativeMonitor) {
      try {
        await api("/api/mics/monitor", { method: "DELETE" });
      } catch {
        return false;
      }
      this.nativeMonitor = false;
    }
    this.pausedMonitor = paused;
    this.mixer.setMonitorOutput(false);
    return true;
  }

  async resumeMonitor() {
    const paused = this.pausedMonitor || { native: false, output: true };
    this.pausedMonitor = null;
    if (paused.native) {
      await this.syncNativeMonitor();
      return;
    }
    this.mixer.setMonitorOutput(paused.output);
  }

  async runDelayTest() {
    if (this.delayRunning || this.mixer.channels.length === 0) return;
    const channels = this.mixer.channels.slice();
    this.delayRunning = true;
    this.delayResults = null;
    this.delayError = "";
    this.renderDelayTest();
    try {
      if (!(await this.pauseMonitor())) {
        this.delayError = "Could not pause microphone monitoring.";
        return;
      }
      try {
        const delays = await this.measureDelay(
          this.mixer.ctx,
          channels.map((channel) => channel.source),
        );
        this.delayResults = delays.map((ms, index) => ({
          label: index === 0 ? "Mic 1" : "Mic 2",
          ms,
        }));
      } catch {
        this.delayError = "Could not run the delay test.";
      } finally {
        await this.resumeMonitor();
      }
    } finally {
      this.delayRunning = false;
      this.renderDelayTest();
    }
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
    this.selectError = "";
    this.renderMicErrors();
    const ids = this.pickedMicIds();
    if (!ids.length) {
      this.selectError = "Choose a microphone for Mic 1.";
      this.renderMicErrors();
      return;
    }
    const ok = await this.startMixer(ids);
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
    this.selectError = "";
    this.renderMicErrors();
    const ids = this.pickedMicIds();
    if (!ids.length) {
      this.selectError = "Choose a microphone for Mic 1.";
      this.renderMicErrors();
      return;
    }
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
    this.resetMicPicks = true;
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
    const labels = cacheButtonLabels(data.caches);
    $("#clear-audio").textContent = labels.audio;
    $("#clear-prep").textContent = labels.prep;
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
      await this.loadApp();
    } catch (error) {
      this.setAppError(error.message || "Could not clear the cache.");
    }
  }

  async toggleDiagnostics() {
    const node = $("#diagnostics");
    const button = $("#show-diagnostics");
    if (!node.hidden) {
      node.hidden = true;
      button.textContent = "Show diagnostics";
      return;
    }
    this.setAppError("");
    try {
      const data = await api("/api/support/diagnostics");
      node.textContent = data.text || "";
      node.hidden = false;
      button.textContent = "Close diagnostics";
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
