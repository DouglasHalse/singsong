const RELEASES_URL = "https://api.github.com/repos/DouglasHalse/singsong/releases/latest";
const REQUEST_TIMEOUT_MS = 8000;
const CHECK_DELAY_MS = 3000;
const CHECK_INTERVAL_MS = 6 * 60 * 60 * 1000;
const BASE_TITLE = "SingSong version";

function parseVersionParts(value) {
  if (typeof value !== "string") return null;
  let core = value.trim();
  if (!core) return null;
  if (core[0] === "v" || core[0] === "V") core = core.slice(1);
  if (!/^\d/.test(core)) return null;
  core = core.split(/[-+]/, 1)[0];
  return core.split(".").map((part) => {
    const digits = /^\d+/.exec(part.trim());
    return digits ? Number(digits[0]) : 0;
  });
}

export function compareVersions(a, b) {
  const left = parseVersionParts(a);
  const right = parseVersionParts(b);
  if (!left || !right) return 0;
  const length = Math.max(left.length, right.length);
  for (let index = 0; index < length; index += 1) {
    const x = left[index] ?? 0;
    const y = right[index] ?? 0;
    if (x !== y) return x < y ? -1 : 1;
  }
  return 0;
}

export function parseRelease(payload) {
  if (!payload || typeof payload !== "object") return null;
  if (payload.draft === true || payload.prerelease === true) return null;
  const tag = typeof payload.tag_name === "string" ? payload.tag_name.trim() : "";
  const version = tag.replace(/^[vV]/, "");
  if (!parseVersionParts(version)) return null;
  const url = typeof payload.html_url === "string" ? payload.html_url.trim() : "";
  if (!url) return null;
  return {
    version,
    notes: typeof payload.body === "string" ? payload.body : "",
    url,
    publishedAt: typeof payload.published_at === "string" ? payload.published_at : null,
  };
}

function formatCheckedAt(value) {
  if (value === null || value === undefined) return "";
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const hours = String(date.getHours()).padStart(2, "0");
  const minutes = String(date.getMinutes()).padStart(2, "0");
  return `${hours}:${minutes}`;
}

export function updateView({ status = "idle", current = "", release = null, checkedAt = null } = {}) {
  const version = typeof current === "string" ? current.trim().replace(/^[vV]/, "") : "";
  const known = Boolean(parseVersionParts(version));
  const pillLabel = known ? `v${version}` : "v—";
  const checked = formatCheckedAt(checkedAt);
  const checkedMeta = checked ? `Checked ${checked}` : "";
  const currentMeta = known ? `Current ${pillLabel}` : "";
  const latest = release && typeof release.version === "string" ? release.version : "";
  const newer = known && latest ? compareVersions(latest, version) > 0 : false;

  if (status === "checking") {
    return {
      level: "checking",
      highlight: false,
      pillLabel,
      title: "Checking for updates…",
      meta: currentMeta,
      notes: "",
      actionLabel: "",
      actionUrl: "",
    };
  }

  // A failed check never retracts an update that was already announced.
  if ((status === "ok" || status === "error") && newer) {
    return {
      level: "available",
      highlight: true,
      pillLabel,
      title: `Update available: v${latest}`,
      meta: checkedMeta || currentMeta,
      notes: typeof release.notes === "string" ? release.notes : "",
      actionLabel: `Download v${latest}`,
      actionUrl: typeof release.url === "string" ? release.url : "",
    };
  }

  if (status === "ok" && known) {
    return {
      level: "up_to_date",
      highlight: false,
      pillLabel,
      title: `SingSong ${pillLabel} is up to date.`,
      meta: checkedMeta || currentMeta,
      notes: "",
      actionLabel: "",
      actionUrl: "",
    };
  }

  return {
    level: "unknown",
    highlight: false,
    pillLabel,
    title: "Couldn't check for updates.",
    meta: currentMeta,
    notes: "",
    actionLabel: "",
    actionUrl: "",
  };
}

export async function checkLatestRelease({
  // `current` is accepted so callers can pass the same object shape as updateView.
  current = "",
  fetchImpl = globalThis.fetch,
  timeoutMs = REQUEST_TIMEOUT_MS,
} = {}) {
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  let timer = 0;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => {
      controller?.abort();
      reject(new Error("update check timed out"));
    }, Math.max(0, Number(timeoutMs) || 0));
  });
  const request = Promise.resolve()
    .then(() =>
      fetchImpl(RELEASES_URL, {
        method: "GET",
        headers: { Accept: "application/vnd.github+json" },
        cache: "no-store",
        signal: controller?.signal,
      }),
    )
    .then((response) => (response && response.ok === true ? response.json() : null))
    .then((payload) => {
      const release = payload === null ? null : parseRelease(payload);
      return release ? { status: "ok", release } : { status: "error", release: null };
    });
  try {
    return await Promise.race([request, timeout]);
  } catch {
    return { status: "error", release: null };
  } finally {
    clearTimeout(timer);
  }
}

export function mountVersionWidget(root, options = {}) {
  const {
    current = "",
    fetchImpl = globalThis.fetch,
    checkDelayMs = CHECK_DELAY_MS,
    intervalMs = CHECK_INTERVAL_MS,
  } = options;
  const pill = resolvePill(root);
  if (!pill) return inertController();

  const wrap = ensureWrap(pill);
  const card = buildCard();
  wrap.appendChild(card);

  const titleNode = card.querySelector("#update-title");
  const metaNode = card.querySelector("#update-meta");
  const notesNode = card.querySelector("#update-notes");
  const checkButton = card.querySelector("#update-check");
  const actionButton = card.querySelector("#update-action");

  const state = {
    status: "idle",
    current: resolveCurrent(current),
    release: null,
    checkedAt: null,
  };
  let open = false;
  let destroyed = false;
  let lastCompletedAt = 0;
  let firstTimer = 0;
  let intervalTimer = 0;

  function getState() {
    return {
      ...state,
      release: state.release ? { ...state.release } : null,
    };
  }

  function render() {
    const view = updateView(state);
    pill.textContent = view.pillLabel;
    pill.classList.toggle("attention", view.highlight);
    pill.dataset.updateAvailable = view.highlight ? "true" : "false";
    pill.title = view.highlight ? `Update v${state.release.version} available` : BASE_TITLE;
    pill.setAttribute("aria-expanded", String(open));
    titleNode.textContent = view.title;
    metaNode.textContent = view.meta;
    metaNode.hidden = !view.meta;
    notesNode.textContent = view.notes;
    notesNode.hidden = !view.notes;
    checkButton.disabled = view.level === "checking";
    actionButton.hidden = !view.actionLabel;
    actionButton.textContent = view.actionLabel || "Download";
  }

  function setOpen(next) {
    open = next;
    card.hidden = !open;
    render();
  }

  async function checkNow() {
    if (destroyed || state.status === "checking") return getState();
    if (!parseVersionParts(state.current)) return getState();
    state.status = "checking";
    render();
    const result = await checkLatestRelease({ current: state.current, fetchImpl });
    if (destroyed) return getState();
    if (result.status === "ok" && result.release) {
      state.status = "ok";
      state.release = result.release;
      state.checkedAt = new Date();
    } else {
      state.status = "error";
    }
    lastCompletedAt = Date.now();
    render();
    return getState();
  }

  function onOnline() {
    if (destroyed || state.status === "checking") return;
    const stale = !lastCompletedAt || Date.now() - lastCompletedAt >= intervalMs;
    if (state.status === "error" || stale) void checkNow();
  }

  function onPillClick() {
    const next = !open;
    setOpen(next);
    if (next && state.status === "idle") void checkNow();
  }

  function onCheckClick() {
    void checkNow();
  }

  function onActionClick() {
    const view = updateView(state);
    if (view.actionUrl) window.open(view.actionUrl, "_blank", "noopener");
  }

  function onOutsideClick(event) {
    if (!open || wrap.contains(event.target)) return;
    setOpen(false);
  }

  function onKeydown(event) {
    if (!open || event.key !== "Escape") return;
    setOpen(false);
    pill.focus?.();
  }

  function destroy() {
    if (destroyed) return;
    destroyed = true;
    clearTimeout(firstTimer);
    clearInterval(intervalTimer);
    window.removeEventListener("online", onOnline);
    document.removeEventListener("click", onOutsideClick);
    document.removeEventListener("keydown", onKeydown);
    pill.removeEventListener("click", onPillClick);
    checkButton.removeEventListener("click", onCheckClick);
    actionButton.removeEventListener("click", onActionClick);
    card.remove();
    pill.classList.remove("attention");
    pill.dataset.updateAvailable = "false";
    pill.title = BASE_TITLE;
    pill.setAttribute("aria-expanded", "false");
  }

  pill.addEventListener("click", onPillClick);
  checkButton.addEventListener("click", onCheckClick);
  actionButton.addEventListener("click", onActionClick);
  window.addEventListener("online", onOnline);
  document.addEventListener("click", onOutsideClick);
  document.addEventListener("keydown", onKeydown);

  if (parseVersionParts(state.current)) {
    firstTimer = setTimeout(() => {
      void checkNow();
    }, checkDelayMs);
    intervalTimer = setInterval(() => {
      void checkNow();
    }, intervalMs);
  }

  render();
  return { checkNow, destroy, getState };
}

function resolvePill(root) {
  if (!root) return null;
  if (typeof root === "string") return document.querySelector(root);
  if (root.id === "version-widget") return root;
  return typeof root.querySelector === "function" ? root.querySelector("#version-widget") : null;
}

function ensureWrap(pill) {
  const existing = typeof pill.closest === "function" ? pill.closest(".version-wrap") : null;
  if (existing) return existing;
  const wrap = document.createElement("span");
  wrap.className = "version-wrap";
  pill.parentNode?.insertBefore(wrap, pill);
  wrap.appendChild(pill);
  return wrap;
}

function resolveCurrent(current) {
  const raw = typeof current === "string" ? current.trim().replace(/^[vV]/, "") : "";
  if (parseVersionParts(raw)) return raw;
  if (typeof location !== "undefined" && typeof location.search === "string") {
    const param = new URLSearchParams(location.search).get("v");
    const fromUrl = typeof param === "string" ? param.trim().replace(/^[vV]/, "") : "";
    if (parseVersionParts(fromUrl)) return fromUrl;
  }
  return "";
}

function buildCard() {
  const card = document.createElement("div");
  card.id = "update-card";
  card.className = "update-card";
  card.hidden = true;
  card.setAttribute("role", "dialog");
  card.setAttribute("aria-label", "SingSong updates");

  const title = document.createElement("div");
  title.id = "update-title";
  title.className = "update-title";

  const meta = document.createElement("div");
  meta.id = "update-meta";
  meta.className = "update-meta small muted";

  const notes = document.createElement("div");
  notes.id = "update-notes";
  notes.className = "update-notes";
  notes.hidden = true;

  const actions = document.createElement("div");
  actions.className = "update-actions";

  const check = document.createElement("button");
  check.id = "update-check";
  check.className = "btn ghost";
  check.type = "button";
  check.textContent = "Check now";

  const action = document.createElement("button");
  action.id = "update-action";
  action.className = "btn primary";
  action.type = "button";
  action.hidden = true;

  actions.append(check, action);
  card.append(title, meta, notes, actions);
  return card;
}

function inertController() {
  const state = { status: "idle", current: "", release: null, checkedAt: null };
  return {
    checkNow: async () => ({ ...state }),
    destroy: () => {},
    getState: () => ({ ...state }),
  };
}
