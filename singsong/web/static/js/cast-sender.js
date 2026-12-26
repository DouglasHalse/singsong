import {
  DISPLAY_NAMESPACE,
  clockOffsetFromPong,
  stripWordTiming,
} from "/cast-assets/display-core.js";

const SENDER_SDK =
  "https://www.gstatic.com/cv/js/sender/v1/cast_sender.js?loadCastFramework=1";
let sdkPromise = null;

function loadCastSdk() {
  if (window.cast?.framework?.CastContext) return Promise.resolve();
  if (sdkPromise) return sdkPromise;
  sdkPromise = new Promise((resolve, reject) => {
    window.__onGCastApiAvailable = (available) => {
      if (available) resolve();
      else reject(new Error("Google Cast is not available in this browser."));
    };
    const script = document.createElement("script");
    script.src = SENDER_SDK;
    script.onerror = () =>
      reject(new Error("Google Cast sender SDK failed to load."));
    document.head.appendChild(script);
  });
  return sdkPromise;
}

export class CastSender {
  constructor({ onStateChange } = {}) {
    this.onStateChange = onStateChange;
    this.context = null;
    this.session = null;
    this.connected = false;
    this.pingTimer = null;
    this.pingId = 0;
    this.pendingPings = new Map();
  }

  async prepare(appId) {
    if (this.context) return;
    if (!appId) throw new Error("No Cast App ID configured in Setup.");
    await loadCastSdk();
    if (!window.cast?.framework?.CastContext) {
      throw new Error("Google Cast is not available in this browser.");
    }
    this.context = window.cast.framework.CastContext.getInstance();
    this.context.setOptions({
      receiverApplicationId: appId,
      autoJoinPolicy: window.chrome.cast.AutoJoinPolicy.ORIGIN_SCOPED,
    });
    this.context.addEventListener(
      window.cast.framework.CastContextEventType.SESSION_STATE_CHANGED,
      (event) => this._onSessionState(event.sessionState),
    );
  }

  async connect(appId) {
    await this.prepare(appId);
    try {
      await this.context.requestSession();
    } catch {
      throw new Error("No Cast device selected.");
    }
  }

  async disconnect() {
    if (!this.context) return;
    try {
      this.context.endCurrentSession(true);
    } catch {}
  }

  _onSessionState(state) {
    const S = window.cast.framework.SessionState;
    if (state === S.SESSION_STARTED || state === S.SESSION_RESUMED) {
      this.session = this.context.getCurrentSession();
      if (!this.session) return;
      this.session.addMessageListener(
        DISPLAY_NAMESPACE,
        (_namespace, message) => this._onReceiverMessage(message),
      );
      this.connected = true;
      this._startPings();
      this.onStateChange?.(true);
    } else if (state === S.SESSION_ENDED || state === S.SESSION_START_FAILED) {
      this.session = null;
      this.connected = false;
      this._stopPings();
      this.onStateChange?.(false);
    }
  }

  _startPings() {
    this._stopPings();
    const ping = () => {
      if (!this.session) return;
      const id = ++this.pingId;
      const hostMs = Date.now();
      this.pendingPings.set(id, hostMs);
      this.session
        .sendMessage(
          DISPLAY_NAMESPACE,
          JSON.stringify({ type: "ping", id, host_ms: hostMs }),
        )
        .catch(() => {});
    };
    ping();
    this.pingTimer = window.setInterval(ping, 5000);
  }

  _stopPings() {
    if (this.pingTimer) window.clearInterval(this.pingTimer);
    this.pingTimer = null;
  }

  _onReceiverMessage(message) {
    let data;
    try {
      data = typeof message === "string" ? JSON.parse(message) : message;
    } catch {
      return;
    }
    if (data.type !== "pong") return;
    const hostSent = this.pendingPings.get(data.id);
    if (hostSent === undefined) return;
    this.pendingPings.delete(data.id);
    const offset = clockOffsetFromPong(
      hostSent,
      Date.now(),
      Number(data.receiver_ms),
    );
    if (Number.isFinite(offset)) {
      this.session
        ?.sendMessage(
          DISPLAY_NAMESPACE,
          JSON.stringify({ type: "clock", offset_ms: offset }),
        )
        .catch(() => {});
    }
  }

  async sendSnapshot(snapshot) {
    if (!this.connected || !this.session) return;
    try {
      // Cast stays line-synced: word tokens would add ~10-40 KB per message and Cast's
      // message latency is too high for word-level highlighting.
      await this.session.sendMessage(
        DISPLAY_NAMESPACE,
        JSON.stringify({ type: "state", snapshot: stripWordTiming(snapshot) }),
      );
    } catch {}
  }
}
