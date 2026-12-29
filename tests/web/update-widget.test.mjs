import test from "node:test";
import assert from "node:assert/strict";
import {
  checkLatestRelease,
  compareVersions,
  parseRelease,
  updateView,
} from "../../singsong/web/static/js/update-widget.js";

const RELEASES_URL = "https://api.github.com/repos/DouglasHalse/singsong/releases/latest";

function releasePayload(overrides = {}) {
  return {
    tag_name: "v0.3.0",
    body: "- Faster lyric lookup\n- Bug fixes",
    html_url: "https://github.com/DouglasHalse/singsong/releases/tag/v0.3.0",
    published_at: "2026-12-27T10:00:00Z",
    draft: false,
    prerelease: false,
    ...overrides,
  };
}

function release(overrides = {}) {
  return {
    version: "0.3.0",
    notes: "- Faster lyric lookup",
    url: "https://github.com/DouglasHalse/singsong/releases/tag/v0.3.0",
    publishedAt: "2026-12-27T10:00:00Z",
    ...overrides,
  };
}

function jsonResponse(payload, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  };
}

test("compareVersions orders numeric cores and handles the v prefix", () => {
  assert.equal(compareVersions("0.10.0", "0.9.0"), 1);
  assert.equal(compareVersions("0.9.0", "0.10.0"), -1);
  assert.equal(compareVersions("v0.3.0", "0.2.0"), 1);
  assert.equal(compareVersions("V0.2.0", "v0.2.0"), 0);
  assert.equal(compareVersions("0.2.0", "0.2.0"), 0);
  assert.equal(compareVersions("0.2", "0.2.0"), 0);
  assert.equal(compareVersions("1.0.0.1", "1.0.0"), 1);
});

test("compareVersions orders prereleases below their release and ignores build metadata", () => {
  assert.equal(compareVersions("0.3.0-beta.1", "0.2.9"), 1);
  assert.equal(compareVersions("0.6.0-rc.2", "0.6.0"), -1);
  assert.equal(compareVersions("0.6.0", "0.6.0-rc.2"), 1);
  assert.equal(compareVersions("0.6.0-rc.10", "0.6.0-rc.2"), 1);
  assert.equal(compareVersions("0.6.0-rc.2", "0.6.0-rc.1"), 1);
  assert.equal(compareVersions("0.6.0-rc.2", "0.6.0-rc.2"), 0);
  assert.equal(compareVersions("0.6.0-alpha", "0.6.0-beta"), -1);
  assert.equal(compareVersions("0.6.0-alpha", "0.6.0-alpha.1"), -1);
  assert.equal(compareVersions("0.6.0-1", "0.6.0-alpha"), -1);
  assert.equal(compareVersions("0.6.0-rc.2+build.7", "0.6.0-rc.2"), 0);
  assert.equal(compareVersions("0.2.0+build.5", "0.2.0"), 0);
  assert.equal(compareVersions("0.2.x", "0.2.0"), 0);
});

test("compareVersions treats unparseable versions as equal", () => {
  assert.equal(compareVersions("nightly", "0.2.0"), 0);
  assert.equal(compareVersions("0.2.0", "nightly"), 0);
  assert.equal(compareVersions("v", "0.2.0"), 0);
  assert.equal(compareVersions("", "0.2.0"), 0);
  assert.equal(compareVersions(null, "0.2.0"), 0);
  assert.equal(compareVersions(undefined, "0.2.0"), 0);
});

test("parseRelease returns the release fields from a GitHub payload", () => {
  assert.deepEqual(parseRelease(releasePayload()), {
    version: "0.3.0",
    notes: "- Faster lyric lookup\n- Bug fixes",
    url: "https://github.com/DouglasHalse/singsong/releases/tag/v0.3.0",
    publishedAt: "2026-12-27T10:00:00Z",
  });
});

test("parseRelease ignores drafts and prereleases", () => {
  assert.equal(parseRelease(releasePayload({ draft: true })), null);
  assert.equal(parseRelease(releasePayload({ prerelease: true })), null);
});

test("parseRelease rejects payloads with missing fields or unusable tags", () => {
  assert.equal(parseRelease(releasePayload({ tag_name: "" })), null);
  assert.equal(parseRelease(releasePayload({ tag_name: "nightly" })), null);
  assert.equal(parseRelease(releasePayload({ tag_name: undefined })), null);
  assert.equal(parseRelease(releasePayload({ html_url: "" })), null);
  assert.equal(parseRelease(releasePayload({ html_url: undefined })), null);
  assert.equal(parseRelease(null), null);
  assert.equal(parseRelease(undefined), null);
  assert.equal(parseRelease("not json"), null);
  assert.equal(parseRelease([]), null);
});

test("parseRelease defaults optional notes and publishedAt", () => {
  assert.deepEqual(
    parseRelease(releasePayload({ body: undefined, published_at: undefined })),
    {
      version: "0.3.0",
      notes: "",
      url: "https://github.com/DouglasHalse/singsong/releases/tag/v0.3.0",
      publishedAt: null,
    },
  );
});

test("updateView reports unknown when no check succeeded", () => {
  const idle = updateView({ status: "idle", current: "0.2.0" });
  assert.equal(idle.level, "unknown");
  assert.equal(idle.highlight, false);
  assert.equal(idle.pillLabel, "v0.2.0");
  assert.equal(idle.title, "Couldn't check for updates.");
  assert.equal(idle.actionLabel, "");
  assert.equal(idle.actionUrl, "");
  assert.equal(idle.notes, "");

  const failed = updateView({ status: "error", current: "0.2.0", release: null });
  assert.equal(failed.level, "unknown");
  assert.equal(failed.highlight, false);
  assert.equal(failed.title, "Couldn't check for updates.");
});

test("updateView reports checking while a check is in flight", () => {
  const view = updateView({ status: "checking", current: "0.2.0" });
  assert.equal(view.level, "checking");
  assert.equal(view.highlight, false);
  assert.equal(view.pillLabel, "v0.2.0");
  assert.equal(view.title, "Checking for updates…");
});

test("updateView reports up_to_date without highlighting", () => {
  const checkedAt = new Date(2026, 11, 27, 9, 5);
  const view = updateView({
    status: "ok",
    current: "0.2.0",
    release: release({ version: "0.2.0" }),
    checkedAt,
  });
  assert.equal(view.level, "up_to_date");
  assert.equal(view.highlight, false);
  assert.equal(view.pillLabel, "v0.2.0");
  assert.equal(view.title, "SingSong v0.2.0 is up to date.");
  assert.equal(view.meta, "Checked 09:05");
  assert.equal(view.notes, "");
  assert.equal(view.actionLabel, "");
  assert.equal(view.actionUrl, "");
});

test("updateView highlights and exposes the release when a newer version exists", () => {
  const checkedAt = new Date(2026, 11, 27, 14, 30);
  const view = updateView({
    status: "ok",
    current: "0.2.0",
    release: release(),
    checkedAt,
  });
  assert.equal(view.level, "available");
  assert.equal(view.highlight, true);
  assert.equal(view.pillLabel, "v0.2.0");
  assert.equal(view.title, "Update available: v0.3.0");
  assert.equal(view.meta, "Checked 14:30");
  assert.equal(view.notes, "- Faster lyric lookup");
  assert.equal(view.actionLabel, "Download v0.3.0");
  assert.equal(view.actionUrl, "https://github.com/DouglasHalse/singsong/releases/tag/v0.3.0");
});

test("updateView offers the final release from an installed release candidate", () => {
  const view = updateView({
    status: "ok",
    current: "0.6.0-rc.2",
    release: release({ version: "0.6.0" }),
    checkedAt: new Date(2026, 11, 29, 12, 0),
    shell: true,
  });
  assert.equal(view.level, "available");
  assert.equal(view.highlight, true);
  assert.equal(view.pillLabel, "v0.6.0-rc.2");
  assert.equal(view.title, "Update available: v0.6.0");
  assert.equal(view.actionKind, "install");
  assert.equal(view.actionLabel, "Install v0.6.0");
});

test("updateView keeps a release candidate ahead of the last stable release", () => {
  const view = updateView({
    status: "ok",
    current: "0.6.0-rc.2",
    release: release({ version: "0.5.1" }),
  });
  assert.equal(view.level, "up_to_date");
  assert.equal(view.highlight, false);
});

test("updateView highlights only for the available level", () => {
  const views = [
    updateView({ status: "idle", current: "0.2.0" }),
    updateView({ status: "checking", current: "0.2.0" }),
    updateView({ status: "ok", current: "0.2.0", release: release({ version: "0.2.0" }) }),
    updateView({ status: "ok", current: "0.2.0", release: release() }),
    updateView({ status: "error", current: "0.2.0", release: null }),
  ];
  assert.deepEqual(
    views.map((view) => view.highlight),
    [false, false, false, true, false],
  );
});

test("a failed check keeps an announced update but drops up_to_date to unknown", () => {
  const announced = updateView({
    status: "error",
    current: "0.2.0",
    release: release(),
    checkedAt: new Date(2026, 11, 27, 9, 5),
  });
  assert.equal(announced.level, "available");
  assert.equal(announced.highlight, true);
  assert.equal(announced.title, "Update available: v0.3.0");
  assert.equal(announced.meta, "Checked 09:05");

  const wasCurrent = updateView({
    status: "error",
    current: "0.2.0",
    release: release({ version: "0.2.0" }),
    checkedAt: new Date(2026, 11, 27, 9, 5),
  });
  assert.equal(wasCurrent.level, "unknown");
  assert.equal(wasCurrent.highlight, false);
  assert.equal(wasCurrent.title, "Couldn't check for updates.");
});

test("updateView shows an unknown current version without highlighting", () => {
  const view = updateView({ status: "ok", current: "", release: release() });
  assert.equal(view.level, "unknown");
  assert.equal(view.highlight, false);
  assert.equal(view.pillLabel, "v—");
  assert.equal(view.actionLabel, "");
});

test("updateView falls back to the current label when checkedAt is missing or invalid", () => {
  const noStamp = updateView({ status: "ok", current: "0.2.0", release: release({ version: "0.2.0" }) });
  assert.equal(noStamp.meta, "Current v0.2.0");
  const badStamp = updateView({
    status: "ok",
    current: "0.2.0",
    release: release({ version: "0.2.0" }),
    checkedAt: "not a date",
  });
  assert.equal(badStamp.meta, "Current v0.2.0");
});

test("checkLatestRelease returns the parsed release from a successful response", async () => {
  const calls = [];
  const result = await checkLatestRelease({
    current: "0.2.0",
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      return jsonResponse(releasePayload());
    },
  });
  assert.equal(result.status, "ok");
  assert.deepEqual(result.release, {
    version: "0.3.0",
    notes: "- Faster lyric lookup\n- Bug fixes",
    url: "https://github.com/DouglasHalse/singsong/releases/tag/v0.3.0",
    publishedAt: "2026-12-27T10:00:00Z",
  });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, RELEASES_URL);
  assert.equal(calls[0].init.headers.Accept, "application/vnd.github+json");
  assert.equal(calls[0].init.headers.Authorization, undefined);
  assert.ok(calls[0].init.signal, "uses an AbortController signal");
});

test("checkLatestRelease resolves error without throwing on HTTP failures", async () => {
  for (const status of [403, 404, 500]) {
    const result = await checkLatestRelease({
      current: "0.2.0",
      fetchImpl: async () => jsonResponse({ message: "rate limit" }, status),
    });
    assert.deepEqual(result, { status: "error", release: null });
  }
});

test("checkLatestRelease resolves error on network failures and invalid JSON", async () => {
  const offline = await checkLatestRelease({
    current: "0.2.0",
    fetchImpl: async () => {
      throw new TypeError("Failed to fetch");
    },
  });
  assert.deepEqual(offline, { status: "error", release: null });

  const syncThrow = await checkLatestRelease({
    current: "0.2.0",
    fetchImpl: () => {
      throw new Error("dns");
    },
  });
  assert.deepEqual(syncThrow, { status: "error", release: null });

  const badJson = await checkLatestRelease({
    current: "0.2.0",
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      json: async () => {
        throw new SyntaxError("Unexpected token");
      },
    }),
  });
  assert.deepEqual(badJson, { status: "error", release: null });

  const draft = await checkLatestRelease({
    current: "0.2.0",
    fetchImpl: async () => jsonResponse(releasePayload({ draft: true })),
  });
  assert.deepEqual(draft, { status: "error", release: null });
});

test("checkLatestRelease resolves error when the request times out", async () => {
  let aborted = false;
  const result = await checkLatestRelease({
    current: "0.2.0",
    timeoutMs: 10,
    fetchImpl: (url, init) =>
      new Promise(() => {
        init.signal.addEventListener("abort", () => {
          aborted = true;
        });
      }),
  });
  assert.deepEqual(result, { status: "error", release: null });
  assert.equal(aborted, true);
});

test("checkLatestRelease swallows failures silently", async () => {
  const originalError = console.error;
  const originalWarn = console.warn;
  const logged = [];
  console.error = (...args) => logged.push(["error", ...args]);
  console.warn = (...args) => logged.push(["warn", ...args]);
  try {
    await checkLatestRelease({
      current: "0.2.0",
      fetchImpl: async () => {
        throw new TypeError("offline");
      },
    });
    await checkLatestRelease({
      current: "0.2.0",
      fetchImpl: async () => jsonResponse({}, 403),
    });
  } finally {
    console.error = originalError;
    console.warn = originalWarn;
  }
  assert.deepEqual(logged, []);
});

test("updateView offers an in-app install when the desktop shell is available", () => {
  const view = updateView({
    status: "ok",
    current: "0.3.0",
    release: release({ version: "0.3.1" }),
    checkedAt: new Date(2026, 11, 27, 9, 5),
    shell: true,
  });
  assert.equal(view.level, "available");
  assert.equal(view.canInstall, true);
  assert.equal(view.actionKind, "install");
  assert.equal(view.actionLabel, "Install v0.3.1");
  assert.equal(view.actionUrl, "https://github.com/DouglasHalse/singsong/releases/tag/v0.3.0");
  assert.equal(view.busy, false);
  assert.equal(view.installError, "");
});

test("updateView keeps the release-page link without the desktop shell", () => {
  const view = updateView({ status: "ok", current: "0.3.0", release: release({ version: "0.3.1" }) });
  assert.equal(view.canInstall, false);
  assert.equal(view.actionKind, "link");
  assert.equal(view.actionLabel, "Download v0.3.1");
});

test("updateView reports install progress titles while an update is in flight", () => {
  const base = { status: "ok", current: "0.3.0", release: release({ version: "0.3.1" }), shell: true };
  const requested = updateView({ ...base, install: { state: "requested" } });
  assert.equal(requested.title, "Starting update…");
  assert.equal(requested.busy, true);
  assert.equal(requested.actionLabel, "");
  assert.equal(requested.highlight, true);

  const downloading = updateView({
    ...base,
    install: { state: "downloading", downloaded: 500, total: 1000 },
  });
  assert.equal(downloading.title, "Downloading v0.3.1… 50%");
  assert.equal(downloading.busy, true);
  assert.equal(updateView({ ...base, install: { state: "downloading" } }).title, "Downloading v0.3.1…");
  assert.equal(
    updateView({ ...base, install: { state: "downloading", downloaded: 9, total: 0 } }).title,
    "Downloading v0.3.1…",
  );
  assert.equal(updateView({ ...base, install: { state: "installing" } }).title, "Installing v0.3.1…");
  assert.equal(updateView({ ...base, install: { state: "restarting" } }).title, "Restarting SingSong…");
});

test("updateView shows an install error with a retry action", () => {
  const view = updateView({
    status: "ok",
    current: "0.3.0",
    release: release({ version: "0.3.1" }),
    shell: true,
    install: { state: "error", error: "signature verification failed" },
  });
  assert.equal(view.level, "available");
  assert.equal(view.title, "Update available: v0.3.1");
  assert.equal(view.installError, "signature verification failed");
  assert.equal(view.actionKind, "install");
  assert.equal(view.actionLabel, "Retry update v0.3.1");
  assert.equal(view.busy, false);
  assert.equal(
    updateView({
      status: "ok",
      current: "0.3.0",
      release: release({ version: "0.3.1" }),
      shell: true,
      install: { state: "error", error: "" },
    }).installError,
    "The update failed.",
  );
  // Without the desktop shell an install error is irrelevant (no install can be requested).
  assert.equal(
    updateView({
      status: "ok",
      current: "0.3.0",
      release: release({ version: "0.3.1" }),
      install: { state: "error", error: "x" },
    }).installError,
    "",
  );
});

test("updateView ignores install progress when the shell cannot install", () => {
  const view = updateView({
    status: "ok",
    current: "0.3.0",
    release: release({ version: "0.3.1" }),
    install: { state: "downloading", downloaded: 1, total: 2 },
  });
  assert.equal(view.actionKind, "link");
  assert.equal(view.actionLabel, "Download v0.3.1");
  assert.equal(view.busy, false);
});
