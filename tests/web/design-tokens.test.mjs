import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { THEMES } from "../../singsong/web/static/js/shared.js";
import { THEME_IDS } from "../../cast/receiver/display-core.js";

const files = [
  "singsong/web/static/app.css",
  "cast/receiver/display.css",
  "desktop/src/styles.css",
];

const required = [
  "--ss-bg",
  "--ss-surface",
  "--ss-surface-2",
  "--ss-text",
  "--ss-muted",
  "--ss-line",
  "--ss-accent",
  "--ss-accent-contrast",
  "--ss-ok",
  "--ss-warn",
  "--ss-bad",
  "--ss-font-display",
  "--ss-font-body",
  "--ss-radius-card",
  "--ss-radius-pill",
];

// Every theme block must override this whole colour token set (fonts, radii and layout
// stay on the :root defaults).
const colorTokens = [
  ...required.filter((token) => !token.startsWith("--ss-font-") && !token.startsWith("--ss-radius-")),
  "--ss-accent-2",
  "--ss-accent-hover",
  "--ss-glass",
  "--ss-glass-strong",
  "--ss-line-strong",
  "--ss-bg-glow",
  "--ss-tint-rgb",
  "--ss-ink-rgb",
  "--ss-pop",
  "--ss-panel",
  "--ss-tier-verified",
  "--ss-tier-unverified",
  "--ss-tier-generated",
  "--ss-tier-vocal",
  "--ss-tier-plain",
  "--ss-tier-none",
  "--ss-tier-wait",
];

function parseTokens(body) {
  const tokens = {};
  for (const part of body.split(";")) {
    const entry = part.match(/^\s*(--[\w-]+)\s*:\s*(.+?)\s*$/);
    if (entry) tokens[entry[1]] = entry[2].replace(/\s+/g, " ");
  }
  return tokens;
}

function rootTokens(css) {
  const match = css.match(/:root\s*\{([^}]*)\}/s);
  assert.ok(match, "missing :root block");
  return parseTokens(match[1]);
}

function themeTokens(css, id) {
  const match = css.match(new RegExp(`:root\\[data-theme="${id}"\\]\\s*\\{([^}]*)\\}`));
  assert.ok(match, `missing :root[data-theme="${id}"] block`);
  return parseTokens(match[1]);
}

test("core design tokens are defined consistently across web, Cast and desktop", () => {
  const maps = files.map((file) => [file, rootTokens(readFileSync(file, "utf8"))]);
  for (const token of required) {
    const values = maps.map(([file, tokens]) => {
      assert.ok(token in tokens, `${file} is missing ${token}`);
      return tokens[token];
    });
    assert.equal(new Set(values).size, 1, `${token} differs: ${values.join(" | ")}`);
  }
});

test("every theme overrides the same colour tokens in app.css and display.css", () => {
  const appCss = readFileSync("singsong/web/static/app.css", "utf8");
  const displayCss = readFileSync("cast/receiver/display.css", "utf8");
  const themed = THEMES.filter((theme) => theme.id !== "midnight");
  for (const css of [appCss, displayCss]) {
    const blocks = css.match(/:root\[data-theme="/g) || [];
    assert.equal(blocks.length, themed.length, "theme blocks and THEMES disagree");
  }
  for (const theme of themed) {
    const app = themeTokens(appCss, theme.id);
    const cast = themeTokens(displayCss, theme.id);
    for (const token of colorTokens) {
      assert.ok(token in app, `app.css ${theme.id} is missing ${token}`);
      assert.ok(token in cast, `display.css ${theme.id} is missing ${token}`);
      assert.equal(app[token], cast[token], `${theme.id} ${token} differs: ${app[token]} | ${cast[token]}`);
    }
  }
});

test("theme ids and swatch colours match the stylesheets", () => {
  const appCss = readFileSync("singsong/web/static/app.css", "utf8");
  const defaults = rootTokens(appCss);
  assert.deepEqual(THEME_IDS, THEMES.map((theme) => theme.id));
  for (const theme of THEMES) {
    const tokens = theme.id === "midnight" ? defaults : themeTokens(appCss, theme.id);
    for (const key of ["bg", "surface", "accent", "text"]) {
      assert.equal(
        theme[key].toUpperCase(),
        tokens[`--ss-${key}`].toUpperCase(),
        `${theme.id} swatch ${key} differs from --ss-${key}`,
      );
    }
  }
});

test("the light theme switches the native colour scheme on both stylesheets", () => {
  for (const file of ["singsong/web/static/app.css", "cast/receiver/display.css"]) {
    assert.match(
      readFileSync(file, "utf8"),
      /html\[data-theme="vinyl-lounge"\] \{ color-scheme: light; \}/,
    );
  }
});
