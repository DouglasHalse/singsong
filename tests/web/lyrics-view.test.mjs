import test from "node:test";
import assert from "node:assert/strict";
import {
  activeLineIndex,
  lyricsMarkup,
  playerVideoId,
} from "../../singsong/web/static/js/lyrics-view.js";

const LINES = [
  { start_sec: 5, text: "a" },
  { start_sec: 10, text: "b" },
  { start_sec: 20, text: "c" },
];

test("activeLineIndex handles boundaries", () => {
  assert.equal(activeLineIndex(LINES, 4.9), -1);
  assert.equal(activeLineIndex(LINES, 5), 0);
  assert.equal(activeLineIndex(LINES, 15), 1);
  assert.equal(activeLineIndex(LINES, 100), 2);
  assert.equal(activeLineIndex([], 10), -1);
  assert.equal(activeLineIndex(null, 10), -1);
});

test("activeLineIndex works on many lines", () => {
  const many = Array.from({ length: 100 }, (_, i) => ({ start_sec: i * 2, text: String(i) }));
  assert.equal(activeLineIndex(many, 0), 0);
  assert.equal(activeLineIndex(many, 99), 49);
  assert.equal(activeLineIndex(many, 198), 99);
  assert.equal(activeLineIndex(many, 500), 99);
});

test("playerVideoId prefers the instrumental only when present", () => {
  assert.equal(
    playerVideoId({
      video_id: "origAAAAAAA",
      playback: "instrumental",
      instrumental_video_id: "instBBBBBBB",
    }),
    "instBBBBBBB",
  );
  assert.equal(
    playerVideoId({
      video_id: "origAAAAAAA",
      playback: "original",
      instrumental_video_id: "instBBBBBBB",
    }),
    "origAAAAAAA",
  );
  assert.equal(
    playerVideoId({
      video_id: "origAAAAAAA",
      playback: "instrumental",
      instrumental_video_id: null,
    }),
    "origAAAAAAA",
  );
});

test("lyricsMarkup renders three-line synced view and escapes text", () => {
  const item = {
    lyrics: {
      synced: true,
      lines: [{ text: "first" }, { text: "<b> & c" }, { text: "last" }],
    },
  };
  const html = lyricsMarkup(item, 1);
  assert.ok(html.includes('class="lyric-prev">first<'));
  assert.ok(html.includes('class="lyric-current">&lt;b&gt; &amp; c<'));
  assert.ok(html.includes('class="lyric-next">last<'));
  const before = lyricsMarkup(item, -1);
  assert.ok(before.includes('class="lyric-current">♪<'));
  assert.ok(before.includes('class="lyric-next">first<'));
});

test("lyricsMarkup handles plain text and missing lyrics", () => {
  assert.ok(lyricsMarkup({ lyrics: null }, 0).includes("No lyrics"));
  const html = lyricsMarkup({ lyrics: { synced: false, plain_text: "one\ntwo" } }, 0);
  assert.ok(html.includes("one<br>two"));
});
