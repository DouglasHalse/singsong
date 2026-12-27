// Remote-processing connection status pill for the host header. State tokens match the
// Setup status pill (`#remover-remote-status`, `.status-pill[data-state]` in app.css):
// idle | checking | ok | error. `normalizeRemoteState` also maps semantic aliases
// (connected, connecting, disconnected, failed) onto those tokens.
//
// Consumed from host.js:
//   <button class="remote-pill" id="remote-pill" type="button" hidden></button>
//   const pill = mountRemoteStatusPill($("#remote-pill"), {
//     onActivate: () => popup.open("setup"),
//   });
//   pill.update({ state, url, message, version, hidden });
//
// `state`/`url`/`message`/`version` come from the same remote-processing data the Setup
// pill uses: `/api/setup` `vocal_remover.remote` plus the `POST /api/remover/remote/test`
// probe result (`ok` → ok, `message`, `version`). The pill is a native <button>, so Enter
// and Space activate it and it takes the global :focus-visible outline.
import { esc } from "./shared.js";

export const REMOTE_STATUS_STATES = Object.freeze(["idle", "checking", "ok", "error"]);

const STATE_ALIASES = Object.freeze({
  idle: "idle",
  disconnected: "idle",
  offline: "idle",
  off: "idle",
  checking: "checking",
  connecting: "checking",
  pending: "checking",
  ok: "ok",
  connected: "ok",
  online: "ok",
  error: "error",
  failed: "error",
});

export function normalizeRemoteState(value) {
  const key = String(value ?? "").trim().toLowerCase();
  return STATE_ALIASES[key] || "idle";
}

const SVG_ATTRS =
  'viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" focusable="false" aria-hidden="true"';

export const REMOTE_STATUS_ICONS = Object.freeze({
  ok: `<svg ${SVG_ATTRS}><path d="M5.5 2.5v3M10.5 2.5v3"/><path d="M3.8 5.5h8.4v1.3a4.2 4.2 0 0 1-8.4 0V5.5Z"/><path d="M8 11v2.5"/></svg>`,
  checking: `<svg ${SVG_ATTRS}><circle cx="8" cy="8" r="5.8" opacity="0.25"/><path d="M8 2.2a5.8 5.8 0 0 1 5.8 5.8"/></svg>`,
  error: `<svg ${SVG_ATTRS}><circle cx="8" cy="8" r="5.9"/><path d="M8 4.7v3.9"/><circle cx="8" cy="11.1" r="0.9" fill="currentColor" stroke="none"/></svg>`,
  idle: `<svg ${SVG_ATTRS}><path d="M8 2.2v5.5"/><path d="M4.8 4.3a5 5 0 1 0 6.4 0"/></svg>`,
});

const STATE_WORD = Object.freeze({
  idle: "Not configured",
  checking: "Connecting",
  ok: "Connected",
  error: "Error",
});

const FALLBACK_TEXT = Object.freeze({
  idle: "Not configured",
  checking: "Connecting…",
  ok: "Connected",
  error: "Unavailable",
});

export function remoteStatusView({ state, url, message, version } = {}) {
  const nextState = normalizeRemoteState(state);
  const fullUrl = String(url ?? "").trim();
  const detail = String(message ?? "").trim();
  const serverVersion = String(version ?? "").trim().replace(/^[vV]/, "");

  let statusLine;
  if (nextState === "ok") {
    statusLine = serverVersion ? `Connected · v${serverVersion}` : "Connected";
  } else if (nextState === "checking") {
    statusLine = "Checking connection…";
  } else if (nextState === "error") {
    statusLine = detail || "Connection failed.";
  } else {
    statusLine = "No server configured";
  }

  const titleParts = [statusLine];
  if (fullUrl) titleParts.push(fullUrl);
  if (detail && detail !== statusLine) titleParts.push(detail);
  const title = titleParts.join(" — ");

  // The visible text is the server URL; CSS ellipsizes it when the header is tight.
  const text = fullUrl || FALLBACK_TEXT[nextState];
  const word = STATE_WORD[nextState];
  const ariaLabel = `Remote processing: ${word}${fullUrl ? ` — ${fullUrl}` : ""}${detail ? `. ${detail}` : ""}`;

  return {
    state: nextState,
    url: fullUrl,
    text,
    stateWord: word,
    statusLine,
    title,
    ariaLabel,
    icon: REMOTE_STATUS_ICONS[nextState],
  };
}

function pillInnerHtml(view) {
  return `<span class="remote-pill-icon" aria-hidden="true">${view.icon}</span><span class="remote-pill-url">${esc(view.text)}</span>`;
}

export function remoteStatusPillHtml(props = {}) {
  const view = remoteStatusView(props);
  return `<button class="remote-pill" type="button" data-state="${view.state}" title="${esc(view.title)}" aria-label="${esc(view.ariaLabel)}">${pillInnerHtml(view)}</button>`;
}

export function mountRemoteStatusPill(root, options = {}) {
  const el = resolvePill(root);
  if (!el) return inertController();

  const onActivate = typeof options.onActivate === "function" ? options.onActivate : null;
  let props = { ...options };
  delete props.onActivate;

  function render() {
    const view = remoteStatusView(props);
    el.dataset.state = view.state;
    el.title = view.title;
    el.setAttribute("aria-label", view.ariaLabel);
    const icon = typeof el.querySelector === "function" ? el.querySelector(".remote-pill-icon") : null;
    const text = typeof el.querySelector === "function" ? el.querySelector(".remote-pill-url") : null;
    if (!icon || !text) {
      el.innerHTML = pillInnerHtml(view);
    } else {
      icon.innerHTML = view.icon;
      text.textContent = view.text;
    }
    if (props.hidden !== undefined) el.hidden = Boolean(props.hidden);
  }

  function update(next = {}) {
    props = { ...props, ...next };
    render();
    return remoteStatusView(props);
  }

  function onClick(event) {
    if (onActivate) onActivate(event, remoteStatusView(props));
  }

  function destroy() {
    el.removeEventListener?.("click", onClick);
  }

  render();
  if (onActivate) el.addEventListener?.("click", onClick);
  return { el, update, destroy };
}

function resolvePill(root) {
  if (!root) return null;
  let target = root;
  if (typeof root === "string") {
    target = typeof document === "undefined" ? null : document.querySelector(root);
  }
  if (!target) return null;
  if (target.tagName === "BUTTON") {
    target.classList?.add("remote-pill");
    return target;
  }
  const existing = typeof target.querySelector === "function" ? target.querySelector(".remote-pill") : null;
  if (existing) return existing;
  if (typeof document === "undefined") return null;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "remote-pill";
  target.appendChild(button);
  return button;
}

function inertController() {
  return {
    el: null,
    update(next = {}) {
      return remoteStatusView(next);
    },
    destroy() {},
  };
}
