import test from "node:test";
import assert from "node:assert/strict";
import { backingMarkup, backingStatus } from "../../singsong/web/static/js/shared.js";
import {
  joinCardMarkup,
  nowCardMarkup,
  playerHeadMarkup,
} from "../../singsong/web/static/js/host-view.js";

const VERIFIED_INSTRUMENTAL = {
  id: "s1",
  video_id: "origAAAAAAA",
  title: "Creep",
  artist: "Radiohead",
  phase: "ready",
  tier: "instrumental_verified",
  playback: "instrumental",
  instrumental_video_id: "instBBBBBBB",
  shift_sec: 4.2,
};

const ORIGINAL = {
  ...VERIFIED_INSTRUMENTAL,
  tier: "vocal_synced",
  playback: "original",
  instrumental_video_id: null,
  shift_sec: 0,
};

test("backingStatus follows the played video source", () => {
  assert.deepEqual(backingStatus(VERIFIED_INSTRUMENTAL), {
    source: "instrumental",
    label: "Backing: instrumental",
    canUseOriginal: true,
  });
  assert.deepEqual(backingStatus(ORIGINAL), {
    source: "original",
    label: "Backing: original video",
    canUseOriginal: false,
  });
  // Without an instrumental id the player falls back to the original video.
  assert.equal(
    backingStatus({ ...ORIGINAL, playback: "instrumental" }).source,
    "original",
  );
  assert.equal(backingStatus({ ...ORIGINAL, phase: "aligning", tier: null }).source, "original");
});

test("backingMarkup shows the source and only offers Use original for instrumental playback", () => {
  const instrumental = backingMarkup(VERIFIED_INSTRUMENTAL);
  assert.ok(instrumental.includes('data-backing="instrumental"'));
  assert.ok(instrumental.includes("Backing: <strong>instrumental</strong>"));
  assert.ok(instrumental.includes('data-action="use-original"'));
  assert.ok(instrumental.includes(">Use original</button>"));

  const original = backingMarkup(ORIGINAL);
  assert.ok(original.includes('data-backing="original"'));
  assert.ok(original.includes("Backing: <strong>original video</strong>"));
  assert.ok(!original.includes("data-action"));
  assert.ok(!original.includes("Use original"));
});

test("playerHeadMarkup renders tier badge, escaped track and backing source", () => {
  const html = playerHeadMarkup({
    ...VERIFIED_INSTRUMENTAL,
    title: "Rock <&> Roll",
    artist: "A\"B",
  });
  assert.ok(html.includes('class="badge tier-verified"'));
  assert.ok(html.includes("Instrumental · verified sync"));
  assert.ok(html.includes("Rock &lt;&amp;&gt; Roll · A&quot;B"));
  assert.ok(html.includes('data-backing="instrumental"'));
  assert.ok(html.includes('data-action="use-original"'));
});

test("nowCardMarkup labels the unverified fallback honestly and offers no instrumental button", () => {
  const unverified = {
    ...ORIGINAL,
    tier: "instrumental_unverified",
    note: "candidate rejected",
  };
  const html = nowCardMarkup(unverified);
  assert.ok(html.includes("Now singing"));
  assert.ok(html.includes('class="now-badge badge tier-unverified"'));
  assert.ok(html.includes("Original vocals · instrumental unverified"));
  assert.ok(!html.includes("Instrumental · "));
  assert.ok(html.includes("Backing: <strong>original video</strong>"));
  assert.ok(!html.includes("data-action"));
});


const GENERATED_INSTRUMENTAL = {
  ...ORIGINAL,
  tier: "instrumental_generated",
  playback: "generated",
  instrumental_video_id: null,
  instrumental_audio: "/media/backing/origAAAAAAA.mp3",
  shift_sec: 0,
};

test("backingStatus reports the generated vocal-removed backing", () => {
  assert.deepEqual(backingStatus(GENERATED_INSTRUMENTAL), {
    source: "generated",
    label: "Backing: vocal removed",
    canUseOriginal: true,
  });
  // Generated playback without an audio URL falls back to the original video.
  assert.equal(
    backingStatus({ ...GENERATED_INSTRUMENTAL, instrumental_audio: null }).source,
    "original",
  );
  const markup = backingMarkup(GENERATED_INSTRUMENTAL);
  assert.ok(markup.includes('data-backing="generated"'));
  assert.ok(markup.includes("Backing: <strong>vocal removed</strong>"));
  assert.ok(markup.includes('data-action="use-original"'));
});

test("joinCardMarkup shows the QR under the now card with the join URL and room", () => {
  const html = joinCardMarkup({
    qr_svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 222 222"></svg>',
    guest_url: "http://192.168.1.29:8765/?room=QDVJ&v=0.3.5",
    room_code: "QDVJ",
  });
  assert.match(html, /class="join-qr"/);
  assert.match(html, /<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" viewBox="0 0 222 222"><\/svg>/);
  assert.match(html, /Join the queue/);
  assert.match(html, /192\.168\.1\.29:8765\/\?room=QDVJ&amp;v=0\.3\.5/);
  assert.match(html, /Room QDVJ/);
});

test("joinCardMarkup escapes text and drops non-svg QR payloads", () => {
  const html = joinCardMarkup({
    qr_svg: "<script>alert(1)</script>",
    guest_url: "https://example.test/?room=<b>",
    room_code: "<i>X</i>",
  });
  assert.doesNotMatch(html, /<script>/);
  assert.doesNotMatch(html, /<b>/);
  assert.match(html, /example\.test\/\?room=&lt;b&gt;/);
  assert.match(html, /Room &lt;i&gt;X&lt;\/i&gt;/);
  assert.equal(joinCardMarkup({}), "");
  assert.equal(joinCardMarkup(), "");
  assert.equal(joinCardMarkup({ qr_svg: "", guest_url: "", room_code: "QDVJ" }), "");
});
