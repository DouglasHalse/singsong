import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  REMOTE_STATUS_ICONS,
  REMOTE_STATUS_STATES,
  mountRemoteStatusPill,
  normalizeRemoteState,
  remoteStatusPillHtml,
  remoteStatusView,
} from "../../singsong/web/static/js/remote-status-pill.js";

const appCss = readFileSync("singsong/web/static/app.css", "utf8");

class FakeButton {
  constructor() {
    this.tagName = "BUTTON";
    this.dataset = {};
    this.attributes = {};
    this.listeners = {};
    this.title = "";
    this.hidden = false;
    this.classed = [];
    this._children = {};
    this._innerHTML = "";
    this.classList = {
      add: (...names) => this.classed.push(...names),
      contains: (name) => this.classed.includes(name),
    };
  }
  get innerHTML() {
    return this._innerHTML;
  }
  set innerHTML(html) {
    this._innerHTML = String(html);
    this._children = {
      ".remote-pill-icon": { innerHTML: "" },
      ".remote-pill-url": { textContent: "" },
    };
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }
  addEventListener(type, fn) {
    (this.listeners[type] ||= []).push(fn);
  }
  removeEventListener(type, fn) {
    this.listeners[type] = (this.listeners[type] || []).filter((entry) => entry !== fn);
  }
  click() {
    for (const fn of [...(this.listeners.click || [])]) fn({ type: "click" });
  }
  querySelector(selector) {
    return this._children[selector] || null;
  }
}

function cssBlock(css, selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = new RegExp(`(?:^|\\n)${escaped} \\{([^}]*)\\}`).exec(css);
  assert.ok(match, `missing rule ${selector}`);
  return match[0];
}

function mediaBlock(css, query) {
  const start = css.indexOf(`@media (${query}) {`);
  assert.ok(start >= 0, `missing media query ${query}`);
  const rest = css.slice(start);
  const next = rest.indexOf("\n@media", 1);
  return next >= 0 ? rest.slice(0, next) : rest;
}

test("normalizeRemoteState keeps the Setup pill state tokens and maps aliases", () => {
  assert.deepEqual(REMOTE_STATUS_STATES, ["idle", "checking", "ok", "error"]);
  for (const state of REMOTE_STATUS_STATES) assert.equal(normalizeRemoteState(state), state);
  assert.equal(normalizeRemoteState("connected"), "ok");
  assert.equal(normalizeRemoteState("Connecting"), "checking");
  assert.equal(normalizeRemoteState("disconnected"), "idle");
  assert.equal(normalizeRemoteState("failed"), "error");
  assert.equal(normalizeRemoteState("nonsense"), "idle");
  assert.equal(normalizeRemoteState(null), "idle");
});

test("remoteStatusView renders the URL and a state word for every connection state", () => {
  const url = "http://100.98.113.89:8790";

  const ok = remoteStatusView({ state: "ok", url, version: "0.3.8", message: "Remote vocal remover ready." });
  assert.equal(ok.state, "ok");
  assert.equal(ok.text, url);
  assert.equal(ok.statusLine, "Connected · v0.3.8");
  assert.equal(ok.title, `Connected · v0.3.8 — ${url} — Remote vocal remover ready.`);
  assert.equal(ok.ariaLabel, `Remote processing: Connected — ${url}. Remote vocal remover ready.`);
  assert.equal(ok.icon, REMOTE_STATUS_ICONS.ok);

  const checking = remoteStatusView({ state: "checking", url });
  assert.equal(checking.state, "checking");
  assert.equal(checking.text, url);
  assert.equal(checking.statusLine, "Checking connection…");
  assert.equal(checking.title, `Checking connection… — ${url}`);
  assert.equal(checking.ariaLabel, `Remote processing: Connecting — ${url}`);
  assert.equal(checking.icon, REMOTE_STATUS_ICONS.checking);

  const failed = remoteStatusView({
    state: "error",
    url,
    message: "Could not reach http://100.98.113.89:8790: timed out",
  });
  assert.equal(failed.state, "error");
  assert.equal(failed.text, url);
  assert.equal(failed.statusLine, "Could not reach http://100.98.113.89:8790: timed out");
  assert.equal(failed.title, `Could not reach http://100.98.113.89:8790: timed out — ${url}`);
  assert.equal(failed.ariaLabel, `Remote processing: Error — ${url}. Could not reach http://100.98.113.89:8790: timed out`);
  assert.equal(failed.icon, REMOTE_STATUS_ICONS.error);

  const idle = remoteStatusView({ state: "idle", url: "" });
  assert.equal(idle.state, "idle");
  assert.equal(idle.text, "Not configured");
  assert.equal(idle.statusLine, "No server configured");
  assert.equal(idle.title, "No server configured");
  assert.equal(idle.ariaLabel, "Remote processing: Not configured");
  assert.equal(idle.icon, REMOTE_STATUS_ICONS.idle);
});

test("remoteStatusView accepts semantic state aliases and defaults the error text", () => {
  assert.equal(remoteStatusView({ state: "connected", url: "http://a:8790" }).state, "ok");
  assert.equal(remoteStatusView({ state: "connecting", url: "http://a:8790" }).state, "checking");
  assert.equal(remoteStatusView({ state: "disconnected", url: "http://a:8790" }).state, "idle");
  assert.equal(remoteStatusView({ state: "connected", url: "http://a:8790" }).statusLine, "Connected");
  const failed = remoteStatusView({ state: "error", url: "http://a:8790" });
  assert.equal(failed.statusLine, "Connection failed.");
  assert.equal(failed.title, "Connection failed. — http://a:8790");
  // The version prefix is normalised so a server that sends "v0.3.8" never renders "vv0.3.8".
  assert.equal(remoteStatusView({ state: "ok", version: "v0.3.8" }).statusLine, "Connected · v0.3.8");
});

test("remoteStatusPillHtml renders a focusable button with a state icon and full-URL tooltip", () => {
  const url = "https://singsong.example.com/remote?x=1&y=\"two\"";
  for (const state of REMOTE_STATUS_STATES) {
    const html = remoteStatusPillHtml({ state, url });
    assert.match(html, /^<button class="remote-pill" type="button"/);
    assert.ok(html.includes(`data-state="${state}"`));
    assert.ok(html.includes(`title="`));
    assert.ok(html.includes("https://singsong.example.com/remote?x=1&amp;y=&quot;two&quot;"));
    assert.ok(html.includes('aria-label="Remote processing:'));
    assert.ok(html.includes('<span class="remote-pill-icon" aria-hidden="true"><svg'));
    assert.ok(html.includes('<span class="remote-pill-url">'));
    assert.match(html, /aria-hidden="true"/);
  }
  const labels = REMOTE_STATUS_STATES.map((state) => remoteStatusPillHtml({ state, url }));
  assert.equal(new Set(labels).size, REMOTE_STATUS_STATES.length);
});

test("state icons are distinct stroke SVGs that inherit the text color", () => {
  const icons = REMOTE_STATUS_STATES.map((state) => REMOTE_STATUS_ICONS[state]);
  assert.equal(new Set(icons).size, REMOTE_STATUS_STATES.length);
  for (const icon of icons) {
    assert.match(icon, /^<svg /);
    assert.ok(icon.includes('stroke="currentColor"'));
    assert.ok(icon.includes('aria-hidden="true"'));
    assert.ok(!/#[0-9a-f]{3,6}/i.test(icon));
  }
});

test("mountRemoteStatusPill repaints in place, handles clicks and supports hiding", () => {
  const el = new FakeButton();
  const activations = [];
  let initial = true;
  const controller = mountRemoteStatusPill(el, {
    state: "checking",
    url: "http://100.98.113.89:8790",
    hidden: false,
    onActivate: (event, view) => activations.push({ event, view, initial }),
  });
  initial = false;
  assert.equal(controller.el, el);
  assert.deepEqual(el.classed, ["remote-pill"]);
  assert.equal(el.dataset.state, "checking");
  assert.equal(el.hidden, false);
  assert.equal(el.attributes["aria-label"], "Remote processing: Connecting — http://100.98.113.89:8790");

  const iconNode = el.querySelector(".remote-pill-icon");
  const urlNode = el.querySelector(".remote-pill-url");
  controller.update({ state: "ok", version: "0.3.8", message: "Remote vocal remover ready." });
  assert.equal(el.dataset.state, "ok");
  assert.equal(urlNode.textContent, "http://100.98.113.89:8790");
  assert.equal(iconNode.innerHTML, REMOTE_STATUS_ICONS.ok);
  assert.ok(el.title.includes("http://100.98.113.89:8790"));
  assert.equal(el.querySelector(".remote-pill-icon"), iconNode);

  controller.update({ state: "error", message: "Could not reach the server." });
  assert.equal(el.dataset.state, "error");
  assert.equal(iconNode.innerHTML, REMOTE_STATUS_ICONS.error);
  assert.equal(el.attributes["aria-label"], "Remote processing: Error — http://100.98.113.89:8790. Could not reach the server.");

  el.click();
  assert.equal(activations.length, 1);
  assert.equal(activations[0].event.type, "click");
  assert.equal(activations[0].view.state, "error");

  controller.update({ hidden: true });
  assert.equal(el.hidden, true);
  controller.destroy();
  el.click();
  assert.equal(activations.length, 1);
});

test("mountRemoteStatusPill fills an existing container and returns an inert controller for a missing root", () => {
  const created = new FakeButton();
  globalThis.document = { createElement: () => created };
  try {
    const container = {
      children: [],
      querySelector: () => null,
      appendChild(child) {
        this.children.push(child);
      },
    };
    const controller = mountRemoteStatusPill(container, { state: "idle" });
    assert.equal(container.children.length, 1);
    assert.equal(controller.el, created);
    assert.equal(created.dataset.state, "idle");
    assert.equal(created.title, "No server configured");
  } finally {
    delete globalThis.document;
  }

  const inert = mountRemoteStatusPill(null, { state: "ok" });
  assert.equal(inert.el, null);
  assert.equal(inert.update({ state: "error" }).state, "error");
  assert.doesNotThrow(() => inert.destroy());
});

test("remote-pill CSS truncates the URL and colors states with design tokens", () => {
  const pill = cssBlock(appCss, ".remote-pill");
  assert.match(pill, /min-width: \d+px/);
  assert.match(pill, /flex: 0 1 auto/);
  assert.match(pill, /max-width: clamp\(/);
  assert.match(pill, /white-space: nowrap/);
  assert.match(pill, /border-radius: var\(--ss-radius-pill\)/);
  // The actions row may shrink so the pill (not the buttons beside it) gives up width first.
  assert.match(cssBlock(appCss, ".top-actions"), /min-width: 0/);

  const url = cssBlock(appCss, ".remote-pill-url");
  assert.match(url, /min-width: 0/);
  assert.match(url, /overflow: hidden/);
  assert.match(url, /text-overflow: ellipsis/);
  assert.match(url, /white-space: nowrap/);

  assert.match(cssBlock(appCss, '.remote-pill[data-state="ok"]'), /var\(--ss-ok\)/);
  assert.match(cssBlock(appCss, '.remote-pill[data-state="checking"]'), /var\(--ss-warn\)/);
  assert.match(cssBlock(appCss, '.remote-pill[data-state="error"]'), /var\(--ss-bad\)/);
  assert.match(appCss, /\.remote-pill\[data-state="checking"\] \.remote-pill-icon \{ animation:/);

  // No raw color values in the component's CSS: every color comes from a token.
  for (const match of appCss.matchAll(/\.remote-pill[^{]*\{[^}]*\}/g)) {
    assert.ok(!/#[0-9a-f]{3,8}\b/i.test(match[0]), `raw hex in ${match[0]}`);
    assert.ok(!/rgba?\(/i.test(match[0]), `raw rgb in ${match[0]}`);
  }
});

test("remote-pill stays compact at narrow header widths and stops its spinner under reduced motion", () => {
  const medium = mediaBlock(appCss, "max-width: 900px");
  assert.match(medium, /\.host-shell \.remote-pill \{[^}]*max-width:/s);
  const narrow = mediaBlock(appCss, "max-width: 700px");
  assert.match(narrow, /\.host-shell \.remote-pill \{[^}]*max-width:/s);

  const reduced = mediaBlock(appCss, "prefers-reduced-motion: reduce");
  assert.match(reduced, /\.remote-pill\[data-state="checking"\] \.remote-pill-icon/);
  assert.match(reduced, /animation: none !important/);
});
