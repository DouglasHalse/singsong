import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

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

function rootTokens(css) {
  const match = css.match(/:root\s*\{([^}]*)\}/s);
  assert.ok(match, "missing :root block");
  const tokens = {};
  for (const part of match[1].split(";")) {
    const entry = part.match(/^\s*(--[\w-]+)\s*:\s*(.+?)\s*$/);
    if (entry) tokens[entry[1]] = entry[2].replace(/\s+/g, " ");
  }
  return tokens;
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
