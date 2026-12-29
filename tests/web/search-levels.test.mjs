import test from "node:test";
import assert from "node:assert/strict";
import { levelRowsFor, trackLyricsLevels } from "../../singsong/web/static/js/search-levels.js";

const RESULT = {
  video_id: "dQw4w9WgXcQ",
  title: "Never Gonna Give You Up",
  channel: "Rick Astley",
  duration_sec: 213,
  kind: "song",
};
const RESULT_2 = {
  video_id: "abcDEF12345",
  title: "Bohemian Rhapsody",
  channel: "Queen",
  duration_sec: 355,
  kind: "song",
};

function stubFetch(responses) {
  const calls = [];
  globalThis.fetch = async (url, options = {}) => {
    calls.push({ url, body: options.body ? JSON.parse(options.body) : null });
    const next = responses.shift();
    if (!next) throw new Error("unexpected fetch");
    if (next.throwError) throw new Error("network down");
    return { ok: next.ok ?? true, json: async () => next.body ?? {} };
  };
  return calls;
}

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

test("levelRowsFor parses artist and title the way the add sheet does", () => {
  assert.deepEqual(levelRowsFor([RESULT]), [
    {
      video_id: "dQw4w9WgXcQ",
      artist: "Rick Astley",
      title: "Never Gonna Give You Up",
      duration_sec: 213,
    },
  ]);
});

test("levels resolve in one round and call onChange with the pill states", async () => {
  const calls = stubFetch([
    { body: { levels: { dQw4w9WgXcQ: "word" }, pending: [], rate_limited: false, retry_after: null } },
  ]);
  const updates = [];
  const tracker = trackLyricsLevels({
    room: "K7QP",
    results: [RESULT],
    onChange: (levels) => updates.push(new Map(levels)),
    onToast: () => {},
  });
  assert.equal(tracker.levels.get("dQw4w9WgXcQ"), "checking");
  await tick();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "/api/search/levels");
  assert.deepEqual(calls[0].body, {
    room: "K7QP",
    rows: [
      {
        video_id: "dQw4w9WgXcQ",
        artist: "Rick Astley",
        title: "Never Gonna Give You Up",
        duration_sec: 213,
      },
    ],
  });
  assert.equal(updates.length, 1);
  assert.equal(updates[0].get("dQw4w9WgXcQ"), "word");
});

test("a rate-limited answer marks pending rows unknown, toasts once and schedules a retry", async () => {
  const calls = stubFetch([
    {
      body: {
        levels: { dQw4w9WgXcQ: "line" },
        pending: ["abcDEF12345"],
        rate_limited: true,
        retry_after: 30,
      },
    },
  ]);
  const toasts = [];
  const updates = [];
  const tracker = trackLyricsLevels({
    room: "K7QP",
    results: [RESULT, RESULT_2],
    onChange: (levels) => updates.push(new Map(levels)),
    onToast: (message) => toasts.push(message),
  });
  await tick();
  assert.equal(calls.length, 1);
  assert.equal(tracker.levels.get("dQw4w9WgXcQ"), "line");
  assert.equal(tracker.levels.get("abcDEF12345"), "unknown");
  assert.deepEqual(toasts, ["Lyrics search is rate limited — retrying in 30 s"]);
  assert.equal(updates.length, 1);
  tracker.stop();
});

test("pending rows keep polling and resolve on a later round", async () => {
  const calls = stubFetch([
    { body: { levels: {}, pending: ["dQw4w9WgXcQ"], rate_limited: false, retry_after: null } },
    {
      body: {
        levels: { dQw4w9WgXcQ: "plain" },
        pending: [],
        rate_limited: false,
        retry_after: null,
      },
    },
  ]);
  const updates = [];
  const tracker = trackLyricsLevels({
    room: "K7QP",
    results: [RESULT],
    onChange: (levels) => updates.push(new Map(levels)),
    onToast: () => {},
  });
  await new Promise((resolve) => setTimeout(resolve, 500));
  assert.equal(calls.length, 2);
  assert.equal(tracker.levels.get("dQw4w9WgXcQ"), "plain");
  assert.equal(updates.at(-1).get("dQw4w9WgXcQ"), "plain");
});

test("a failed levels request clears the checking pills without throwing", async () => {
  stubFetch([{ throwError: true }]);
  const updates = [];
  const tracker = trackLyricsLevels({
    room: "K7QP",
    results: [RESULT],
    onChange: (levels) => updates.push(new Map(levels)),
    onToast: () => {},
  });
  await tick();
  assert.equal(tracker.levels.get("dQw4w9WgXcQ"), "");
  assert.equal(updates.length, 1);
});
