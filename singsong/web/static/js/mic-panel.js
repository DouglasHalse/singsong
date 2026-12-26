import { MicMixer } from "./mics.js";

export class MicPanel {
  constructor(root, { onStateChange } = {}) {
    this.root = root;
    this.onStateChange = onStateChange;
    this.mixer = new MicMixer();
    this.deviceIds = [];
    this.active = false;
    this.render();

    this.root.addEventListener("click", (event) => {
      const action = event.target.closest("[data-mic-action]")?.dataset.micAction;
      if (action === "close") this.close();
      if (action === "enable") this.enable();
    });

    const meterLoop = () => {
      this.drawMeters();
      requestAnimationFrame(meterLoop);
    };
    requestAnimationFrame(meterLoop);
  }

  setDevices(deviceIds) {
    this.deviceIds = (deviceIds || []).filter(Boolean).slice(0, 2);
    this.render();
  }

  open() {
    this.root.hidden = false;
    this.render();
  }

  close() {
    this.root.hidden = true;
  }

  async enable() {
    if (!this.deviceIds.length) {
      this._showError("No microphones configured. Open Setup and choose microphones.");
      return false;
    }
    try {
      await this.mixer.start(this.deviceIds);
      this.active = true;
      const status = this.root.querySelector("#mic-status");
      if (status) status.textContent = `Microphones active (${this.mixer.channels.length}).`;
      this._showError("");
      this.onStateChange?.(this.active);
      return true;
    } catch {
      this.active = false;
      this._showError(
        "Could not start microphones. Check browser permission or reconnect the USB mics.",
      );
      this.onStateChange?.(this.active);
      return false;
    }
  }

  _showError(message) {
    const element = this.root.querySelector("#mic-error");
    if (element) element.textContent = message;
  }

  render() {
    const count = this.deviceIds.length;
    this.root.innerHTML = `<div class="drawer-card">
      <div class="drawer-head">
        <div><div class="eyebrow">Audio</div><h2>Microphones</h2></div>
        <button class="btn ghost" data-mic-action="close">Close</button>
      </div>
      <p class="muted small">${count ? `${count} microphone${count === 1 ? "" : "s"} configured. They are mixed into the TV output by this browser. Keep speaker volume moderate and point mics away from the TV to avoid feedback.` : "No microphones are configured yet."}</p>
      <button class="btn primary" data-mic-action="enable">${this.active ? "Restart microphones" : "Enable microphones"}</button>
      <a class="btn ghost" href="/start?edit=1" target="_blank" rel="noopener">Change microphones in Setup</a>
      <div class="mic-controls" ${count ? "" : "hidden"}>
        ${this.meterHtml(0, "Mic 1")}
        ${this.meterHtml(1, "Mic 2")}
        <p class="small muted" id="mic-status">${this.active ? "Microphones active." : "Not started for this session."}</p>
        <p class="small error" id="mic-error"></p>
      </div>
    </div>`;

    this.root.querySelectorAll("input[data-gain]").forEach((input) => {
      input.addEventListener("input", () => {
        if (this.active) {
          this.mixer.setGain(Number(input.dataset.gain), Number(input.value));
        }
      });
    });
    this.root.querySelectorAll("input[data-mute]").forEach((input) => {
      input.addEventListener("change", () => {
        if (this.active) {
          this.mixer.setMuted(Number(input.dataset.mute), input.checked);
        }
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

  drawMeters() {
    if (!this.active) return;
    this.root.querySelectorAll("[data-meter]").forEach((bar) => {
      const level = this.mixer.level(Number(bar.dataset.meter));
      bar.style.width = `${Math.round(level * 100)}%`;
    });
  }
}
