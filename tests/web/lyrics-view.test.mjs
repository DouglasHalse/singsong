import test from "node:test";
import assert from "node:assert/strict";
import {
  activeLineIndex,
  activeWordIndex,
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

test("lyricsMarkup renders a scrolling track with active/past lines and escapes text", () => {
  const item = {
    lyrics: {
      synced: true,
      lines: [{ text: "first" }, { text: "<b> & c" }, { text: "last" }],
    },
  };
  const html = lyricsMarkup(item, 1);
  assert.ok(html.includes('<div class="lyrics-track" data-active-line="1">'));
  assert.ok(html.includes('class="lyrics-spacer lyrics-spacer-top"'));
  assert.ok(html.includes('<div class="lyrics-line past" data-line="0">first</div>'));
  assert.ok(html.includes('<div class="lyrics-line active" data-line="1">&lt;b&gt; &amp; c</div>'));
  assert.ok(html.includes('<div class="lyrics-line" data-line="2">last</div>'));
  assert.ok(html.includes('class="lyrics-spacer lyrics-spacer-bottom"'));
  const before = lyricsMarkup(item, -1);
  assert.ok(before.includes('data-active-line="-1"'));
  assert.ok(!before.includes("lyrics-line active"));
  assert.ok(!before.includes("lyrics-line past"));
  assert.ok(before.includes('<div class="lyrics-line" data-line="0">first</div>'));
});

test("lyricsMarkup handles plain text and missing lyrics", () => {
  assert.ok(lyricsMarkup({ lyrics: null }, 0).includes("No lyrics"));
  const html = lyricsMarkup({ lyrics: { synced: false, plain_text: "one\ntwo" } }, 0);
  assert.ok(html.includes("one<br>two"));
});

const WORDS = [
  { start_sec: 10, text: "All " },
  { start_sec: 12.5, text: "my " },
  { start_sec: 15, text: "friends" },
];

test("activeWordIndex handles before, at and after word boundaries", () => {
  assert.equal(activeWordIndex(WORDS, 9.9), -1);
  assert.equal(activeWordIndex(WORDS, 10), 0);
  assert.equal(activeWordIndex(WORDS, 12.49), 0);
  assert.equal(activeWordIndex(WORDS, 12.5), 1);
  assert.equal(activeWordIndex(WORDS, 14.99), 1);
  assert.equal(activeWordIndex(WORDS, 15), 2);
  assert.equal(activeWordIndex(WORDS, 100), 2);
  assert.equal(activeWordIndex([], 10), -1);
  assert.equal(activeWordIndex(null, 10), -1);
  assert.equal(activeWordIndex(WORDS, Number.NaN), -1);
});

test("lyricsMarkup renders word spans with active and past classes, escaping text", () => {
  const item = {
    lyrics: {
      synced: true,
      lines: [
        {
          text: "All my <friends> & co",
          words: [
            { start_sec: 10, text: "All " },
            { start_sec: 12, text: "my " },
            { start_sec: 13, text: "<b>& c" },
            { start_sec: 14, text: '<img src=x onerror="x">' },
          ],
        },
        { start_sec: 20, text: "next <line>" },
      ],
    },
  };
  const html = lyricsMarkup(item, 0, 12.6);
  assert.ok(html.includes('data-active-line="0"'));
  assert.ok(html.includes('class="lyrics-line active" data-line="0"'));
  assert.ok(html.includes('<span class="lyric-word past">All </span>'));
  assert.ok(html.includes('<span class="lyric-word active">my </span>'));
  assert.ok(html.includes('<span class="lyric-word">&lt;b&gt;&amp; c</span>'));
  assert.ok(
    html.includes('<span class="lyric-word">&lt;img src=x onerror=&quot;x&quot;&gt;</span>'),
  );
  assert.ok(!html.includes("<img"));
  assert.ok(html.includes('<div class="lyrics-line" data-line="1">next &lt;line&gt;</div>'));

  const before = lyricsMarkup(item, 0, 9);
  assert.ok(before.includes('<span class="lyric-word">All </span>'));
  assert.ok(!before.includes("lyric-word active"));
  assert.ok(!before.includes("lyric-word past"));

  const after = lyricsMarkup(item, 0, 50);
  assert.ok(after.includes('<span class="lyric-word active">&lt;img src=x onerror=&quot;x&quot;&gt;</span>'));
  assert.equal(after.match(/lyric-word past/g).length, 3);
});

test("lyricsMarkup renders every line as a uniform scrollable row", () => {
  const item = {
    lyrics: {
      synced: true,
      lines: [
        { start_sec: 1, text: "a" },
        { start_sec: 2, text: "b" },
      ],
    },
  };
  assert.equal(
    lyricsMarkup(item, 0, 1.5),
    '<div class="lyrics-track" data-active-line="0"><div class="lyrics-spacer lyrics-spacer-top"></div><div class="lyrics-line active" data-line="0">a</div><div class="lyrics-line" data-line="1">b</div><div class="lyrics-spacer lyrics-spacer-bottom"></div></div>',
  );
  assert.equal(
    lyricsMarkup(item, 1, 2.5),
    '<div class="lyrics-track" data-active-line="1"><div class="lyrics-spacer lyrics-spacer-top"></div><div class="lyrics-line past" data-line="0">a</div><div class="lyrics-line active" data-line="1">b</div><div class="lyrics-spacer lyrics-spacer-bottom"></div></div>',
  );
  assert.equal(
    lyricsMarkup({ lyrics: { synced: true, lines: [] } }, -1),
    '<div class="lyrics-track" data-active-line="-1"><div class="lyrics-spacer lyrics-spacer-top"></div><div class="lyrics-line">♪</div><div class="lyrics-spacer lyrics-spacer-bottom"></div></div>',
  );
});
