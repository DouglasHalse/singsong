import test from "node:test";
import assert from "node:assert/strict";
import {
  canInstallUpdate,
  formatBytes,
  progressPercent,
  updateBlockedReason,
} from "../../desktop/src/update-logic.js";

test("canInstallUpdate requires an update, no download, and an idle party", () => {
  assert.equal(canInstallUpdate({ available: true, downloading: false, busy: false }), true);
  assert.equal(canInstallUpdate({ available: false, downloading: false, busy: false }), false);
  assert.equal(canInstallUpdate({ available: true, downloading: true, busy: false }), false);
  assert.equal(canInstallUpdate({ available: true, downloading: false, busy: true }), false);
  assert.equal(canInstallUpdate(), false);
});

test("canInstallUpdate refuses package-managed Linux builds", () => {
  assert.equal(
    canInstallUpdate({ available: true, downloading: false, busy: false, selfUpdate: false }),
    false,
  );
  assert.equal(
    canInstallUpdate({ available: true, downloading: false, busy: false, selfUpdate: true }),
    true,
  );
});

test("updateBlockedReason explains busy and package-managed builds", () => {
  assert.equal(updateBlockedReason({ busy: false, selfUpdate: true }), "");
  assert.match(
    updateBlockedReason({ busy: true, selfUpdate: false, hint: "ignored while busy" }),
    /Finish or skip/,
  );
  assert.equal(
    updateBlockedReason({
      busy: false,
      selfUpdate: false,
      hint: "Download the latest .deb from GitHub Releases.",
    }),
    "Download the latest .deb from GitHub Releases.",
  );
  assert.match(updateBlockedReason({ busy: false, selfUpdate: false }), /cannot install updates in-app/);
});

test("progressPercent clamps and handles missing totals", () => {
  assert.equal(progressPercent({ contentLength: 100, chunkLength: 42 }), 42);
  assert.equal(progressPercent({ contentLength: 0, chunkLength: 42 }), 0);
  assert.equal(progressPercent({ contentLength: 100, chunkLength: 150 }), 100);
  assert.equal(progressPercent(null), 0);
});

test("formatBytes formats B, KB, and MB", () => {
  assert.equal(formatBytes(512), "512 B");
  assert.equal(formatBytes(2048), "2.0 KB");
  assert.equal(formatBytes(5 * 1024 * 1024), "5.0 MB");
  assert.equal(formatBytes(-10), "0 B");
});
