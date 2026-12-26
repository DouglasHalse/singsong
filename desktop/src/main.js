import { invoke } from "@tauri-apps/api/core";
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

    $("#data-path").textContent = status.data_dir;
    $("#chrome-warning").hidden = Boolean(status.chrome_path);
    showError(status.server_error || "");

    const primary = $("#primary-action");
    primary.textContent = status.setup_complete ? "Start party" : "Set up SingSong";
    primary.dataset.action = status.setup_complete ? "open-host" : "open-setup";
    primary.disabled = !status.chrome_path || !status.server_running;
    $("#open-host").disabled = !status.chrome_path || !status.server_running;
    $("#open-setup").disabled = !status.chrome_path || !status.server_running;
  } catch (error) {
    showError(String(error));
    $("#server-state").textContent = "Desktop error";
    $("#server-state").className = "tile-value bad";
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
refresh();
