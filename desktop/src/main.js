import { invoke } from "@tauri-apps/api/core";
import "./styles.css";

const root = document.querySelector("#fallback");
const boot = window.__SINGSONG_BOOT_ERROR__ ?? {
  kind: "server",
  message: "SingSong could not start.",
};

const card = document.createElement("section");
card.className = "fallback-card";

const eyebrow = document.createElement("div");
eyebrow.className = "eyebrow";
eyebrow.textContent = "SingSong";

const heading = document.createElement("h1");
heading.textContent =
  boot.kind === "chrome" ? "Google Chrome is required" : "SingSong could not start";

const message = document.createElement("p");
message.className = "message";
message.textContent = boot.message || "";

const logs = document.createElement("p");
logs.className = "small muted";
logs.textContent = "Logs: ";
const logsPath = document.createElement("code");
logsPath.textContent = boot.logsDir || "unknown";
logs.append(logsPath);

const error = document.createElement("p");
error.className = "error";
error.hidden = true;

const actions = document.createElement("div");
actions.className = "actions";

const retry = document.createElement("button");
retry.className = "primary";
retry.type = "button";
retry.textContent = "Retry";
retry.addEventListener("click", async () => {
  error.hidden = true;
  retry.disabled = true;
  try {
    await invoke("retry_host");
  } catch (failure) {
    error.textContent = String(failure);
    error.hidden = false;
  } finally {
    retry.disabled = false;
  }
});

const quit = document.createElement("button");
quit.type = "button";
quit.textContent = "Quit SingSong";
quit.addEventListener("click", () => {
  invoke("quit_app").catch(() => {});
});

actions.append(retry, quit);
card.append(eyebrow, heading, message, logs, error, actions);
root.append(card);
