import { invoke } from "@tauri-apps/api/core";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { disable, enable, isEnabled } from "@tauri-apps/plugin-autostart";
import { check } from "@tauri-apps/plugin-updater";
import { relaunch } from "@tauri-apps/plugin-process";
import { canInstallUpdate, formatBytes, progressPercent, updateBlockedReason } from "./update-logic.js";
import "./styles.css";

const $ = (selector) => document.querySelector(selector);

let current = null;

function showError(message) {
  const node = $("#server-error");
  node.hidden = !message;
  node.textContent = message || "";
}

async function refresh() {
  try {
    const status = await invoke("desktop_status");
    current = status;
    $("#app-version").textContent = `v${status.app_version}`;

    const server = $("#server-state");
    server.textContent = status.server_running
      ? `Running${status.server_version ? ` · v${status.server_version}` : ""}`
      : "Not running";
    server.className = `tile-value ${status.server_running ? "ok" : "bad"}`;

    const setup = $("#setup-state");
    setup.textContent = status.setup_complete ? "Complete" : "Needed";
    setup.className = `tile-value ${status.setup_complete ? "ok" : "warn"}`;

    const party = $("#party-state");
    party.textContent = status.busy
      ? `Active · ${status.now_playing_title || "preparing"}`
      : "Idle";
    party.title = status.queue_length ? `${status.queue_length} waiting` : "";
    const partySub = $("#party-sub");
    partySub.hidden = !status.queue_length;
    partySub.textContent = status.queue_length ? `${status.queue_length} waiting` : "";

    $("#data-path").textContent = status.data_dir;
    $("#chrome-profile-path").textContent = status.chrome_profile || "not found";
    const chromeWarning = $("#chrome-warning");
    chromeWarning.hidden = Boolean(status.chrome_path);
    if (!status.chrome_path && status.chrome_help) {
      chromeWarning.textContent = status.chrome_help;
    }
    showError(status.server_error || "");

    const primary = $("#primary-action");
    primary.textContent = status.setup_complete ? "Start party" : "Set up SingSong";
    primary.dataset.action = status.setup_complete ? "open-host" : "open-setup";
    primary.disabled = !status.chrome_path || !status.server_running;
    $("#open-host").disabled = !status.chrome_path || !status.server_running;
    $("#open-setup").disabled = !status.chrome_path || !status.server_running;
    renderUpdate();
  } catch (error) {
    showError(String(error));
    $("#server-state").textContent = "Desktop error";
    $("#server-state").className = "tile-value bad";
  }
}

let availableUpdate = null;
const update = {
  checking: false,
  downloading: false,
  checked: false,
  contentLength: 0,
  downloaded: 0,
  version: "",
  notes: "",
  error: "",
};

function renderUpdate() {
  const status = $("#update-status");
  const button = $("#install-update");
  const notes = $("#update-notes");
  const progress = $("#update-progress");
  const bar = $("#update-progress-bar");
  const error = $("#update-error");
  error.hidden = !update.error;
  error.textContent = update.error;
  $("#check-updates").disabled = update.checking || update.downloading;
  button.hidden = !availableUpdate;
  const selfUpdate = current?.can_self_update !== false;
  const busy = Boolean(current?.busy);
  const blocked = updateBlockedReason({ busy, selfUpdate, hint: current?.update_hint || "" });
  if (!availableUpdate) {
    status.textContent = update.checking
      ? "Checking GitHub Releases…"
      : !selfUpdate && !update.checked
        ? blocked || "In-app updates are not available for this build."
        : update.checked
          ? "SingSong is up to date."
          : "Updates come from GitHub Releases.";
    notes.hidden = true;
    progress.hidden = true;
    return;
  }
  notes.hidden = !update.notes;
  notes.textContent = update.notes || "";
  if (update.downloading) {
    const percent = progressPercent({
      contentLength: update.contentLength,
      chunkLength: update.downloaded,
    });
    status.textContent = `Downloading v${update.version}… ${percent}% (${formatBytes(update.downloaded)} of ${formatBytes(update.contentLength)})`;
    progress.hidden = false;
    bar.style.width = `${percent}%`;
    button.hidden = true;
    return;
  }
  progress.hidden = true;
  status.textContent = blocked
    ? `Update v${update.version} is available. ${blocked}`
    : `Update available: v${update.version}`;
  button.hidden = false;
  button.textContent = `Download & install v${update.version}`;
  button.disabled = !canInstallUpdate({ available: true, downloading: false, busy, selfUpdate });
  button.title = blocked;
}

async function checkForUpdates() {
  if (update.checking || update.downloading) return;
  update.checking = true;
  update.error = "";
  renderUpdate();
  try {
    const candidate = await check();
    availableUpdate = candidate;
    update.version = candidate?.version || "";
    update.notes = candidate?.body || "";
  } catch (error) {
    update.error = `Update check failed: ${String(error)}`;
  } finally {
    update.checking = false;
    update.checked = !update.error;
    renderUpdate();
  }
}

async function installUpdate() {
  await refresh();
  const selfUpdate = current?.can_self_update !== false;
  const busy = Boolean(current?.busy);
  if (
    !availableUpdate ||
    !canInstallUpdate({ available: true, downloading: update.downloading, busy, selfUpdate })
  ) {
    const reason = updateBlockedReason({ busy, selfUpdate, hint: current?.update_hint || "" });
    if (reason) {
      update.error = reason;
      renderUpdate();
    }
    return;
  }
  update.downloading = true;
  update.downloaded = 0;
  update.contentLength = 0;
  update.error = "";
  renderUpdate();
  try {
    await invoke("stop_server");
    await availableUpdate.downloadAndInstall((event) => {
      if (event.event === "Started") {
        update.contentLength = Number(event.data.contentLength) || 0;
        update.downloaded = 0;
      } else if (event.event === "Progress") {
        update.downloaded += Number(event.data.chunkLength) || 0;
      } else if (event.event === "Finished") {
        update.downloaded = update.contentLength || update.downloaded;
      }
      renderUpdate();
    });
    await relaunch();
  } catch (error) {
    update.downloading = false;
    update.error = `Update failed: ${String(error)}`;
    renderUpdate();
    try {
      await invoke("start_server");
    } catch {}
  }
}

async function run(action) {
  try {
    if (action === "open-host") await invoke("open_host");
    else if (action === "open-setup") await invoke("open_setup");
    else if (action === "open-data") await invoke("open_data_dir");
    else if (action === "open-logs") await invoke("open_logs");
    else if (action === "quit") await invoke("quit_app");
  } catch (error) {
    showError(String(error));
  }
}

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-action]");
  if (button) run(button.dataset.action);
});
$("#refresh").addEventListener("click", refresh);
window.setInterval(refresh, 3000);
$("#check-updates").addEventListener("click", checkForUpdates);
$("#install-update").addEventListener("click", installUpdate);
window.setTimeout(checkForUpdates, 5000);
window.setInterval(() => {
  if (!update.downloading) checkForUpdates();
}, 6 * 60 * 60 * 1000);

const appWindow = getCurrentWindow();
appWindow.onCloseRequested(async (event) => {
  event.preventDefault();
  await appWindow.hide();
});

async function syncAutostart() {
  try {
    $("#autostart-toggle").checked = await isEnabled();
  } catch {}
}

$("#autostart-toggle").addEventListener("change", async (event) => {
  try {
    if (event.target.checked) await enable();
    else await disable();
  } catch (error) {
    event.target.checked = !event.target.checked;
    showError(`Could not change startup setting: ${String(error)}`);
  }
});

$("#clear-audio").addEventListener("click", async () => {
  if (!window.confirm("Delete the cached analysis audio? Songs will analyze again when needed.")) return;
  try {
    await invoke("clear_cache", { kind: "audio" });
    await refresh();
  } catch (error) {
    showError(String(error));
  }
});

$("#clear-prep").addEventListener("click", async () => {
  if (!window.confirm("Delete prepared-song results? Queued songs will be prepared again.")) return;
  try {
    await invoke("clear_cache", { kind: "prep" });
    await refresh();
  } catch (error) {
    showError(String(error));
  }
});

$("#show-diagnostics").addEventListener("click", async () => {
  try {
    const text = await invoke("diagnostics");
    const node = $("#diagnostics");
    node.textContent = text;
    node.hidden = false;
  } catch (error) {
    showError(String(error));
  }
});

syncAutostart();
refresh();
