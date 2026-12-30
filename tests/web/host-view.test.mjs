import test from "node:test";
import assert from "node:assert/strict";
import { backingMarkup, backingStatus } from "../../singsong/web/static/js/shared.js";
import {
  hostSearchMarkup,
  joinCardMarkup,
  joinHintMarkup,
  lyricTicks,
  mixPanelMarkup,
  mixRowMarkup,
  nowCardMarkup,
  playerHeadMarkup,
  qualityBadgePopoverMarkup,
  qualityStackMarkup,
  queueCardMarkup,
  queueRailMarkup,
  timelineMarkup,
  transportMarkup,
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

const ORIGINAL_WITH_BACKING = {
  ...ORIGINAL,
  backing: {
    playback: "instrumental",
    tier: "instrumental_verified",
    instrumental_video_id: "instBBBBBBB",
    shift_sec: 4.2,
  },
};

test("backingStatus follows the played source and offers the prepared backing", () => {
  assert.deepEqual(backingStatus(VERIFIED_INSTRUMENTAL), {
    source: "instrumental",
    canInstrumental: true,
  });
  assert.deepEqual(backingStatus(ORIGINAL), {
    source: "original",
    canInstrumental: false,
  });
  assert.deepEqual(backingStatus(ORIGINAL_WITH_BACKING), {
    source: "original",
    canInstrumental: true,
  });
  // Without an instrumental id the player falls back to the original video.
  assert.equal(
    backingStatus({ ...ORIGINAL, playback: "instrumental" }).source,
    "original",
  );
  assert.equal(backingStatus({ ...ORIGINAL, phase: "aligning", tier: null }).source, "original");
});

test("backingMarkup renders a two-option toggle for the instrumental and the original", () => {
  const instrumental = backingMarkup(VERIFIED_INSTRUMENTAL);
  assert.ok(instrumental.includes('data-backing="instrumental"'));
  assert.ok(instrumental.includes("Backing:"));
  assert.ok(instrumental.includes('class="backing-switch"'));
  assert.ok(instrumental.includes('data-source="instrumental" aria-pressed="true"'));
  assert.ok(instrumental.includes('data-source="original" aria-pressed="false"'));
  assert.ok(instrumental.includes(">Instrumental</button>"));
  assert.ok(instrumental.includes(">Original</button>"));
  assert.ok(!instrumental.includes("Use original"));

  const original = backingMarkup(ORIGINAL_WITH_BACKING);
  assert.ok(original.includes('data-backing="original"'));
  assert.ok(original.includes('data-source="instrumental" aria-pressed="false"'));
  assert.ok(original.includes('data-source="original" aria-pressed="true"'));

  const plain = backingMarkup(ORIGINAL);
  assert.ok(plain.includes("Backing: <strong>Original</strong>"));
  assert.ok(!plain.includes("data-action"));
  assert.ok(!plain.includes("backing-switch"));
});

test("playerHeadMarkup renders only the escaped track", () => {
  const html = playerHeadMarkup({
    ...VERIFIED_INSTRUMENTAL,
    title: "Rock <&> Roll",
    artist: "A\"B",
  });
  assert.equal(html, '<span class="track peek-line"><span class="peek-text">Rock &lt;&amp;&gt; Roll · A&quot;B</span></span>');
  assert.ok(!html.includes("qbadge"));
  assert.ok(!html.includes("badge"));
  assert.ok(!html.includes("backing"));
});

test("nowCardMarkup carries the backing toggle for a song with an instrumental", () => {
  const html = nowCardMarkup(VERIFIED_INSTRUMENTAL);
  assert.ok(html.includes('class="backing-switch"'));
  assert.ok(html.includes('data-action="set-backing" data-source="instrumental" aria-pressed="true"'));
  const fallenBack = nowCardMarkup(ORIGINAL_WITH_BACKING);
  assert.ok(fallenBack.includes('data-action="set-backing" data-source="instrumental" aria-pressed="false"'));
});

test("nowCardMarkup labels the unverified fallback honestly and offers no instrumental button", () => {
  const unverified = {
    ...ORIGINAL,
    tier: "instrumental_unverified",
    note: "candidate rejected",
    lyrics: { source: "lrclib", synced: true, timing: "line" },
  };
  const html = nowCardMarkup(unverified);
  assert.ok(html.includes("Now singing"));
  assert.ok(html.includes('class="qbadge qbadge-stack"'));
  assert.ok(html.includes('class="qbdot bg-unverified"'));
  assert.ok(html.includes(">Original<"));
  assert.ok(html.includes("Found"));
  assert.ok(html.includes("Synced · line"));
  assert.ok(!html.includes("Instrumental · "));
  assert.ok(html.includes("Backing: <strong>Original</strong>"));
  assert.ok(!html.includes("data-action=\"set-backing\""));
});

test("qualityStackMarkup renders the three quality rows and the popover explains them", () => {
  const item = {
    id: "s9",
    video_id: "origBBBBBBB",
    phase: "ready",
    tier: "instrumental_generated",
    playback: "generated",
    instrumental_audio: "/media/backing/origBBBBBBB.mp3",
    lyrics: { source: "neural-karaoke", synced: true, timing: "line" },
  };
  const stack = qualityStackMarkup(item);
  assert.ok(stack.includes('class="qbadge qbadge-stack"'));
  assert.ok(stack.includes('data-qbadge="s9"'));
  assert.ok(stack.includes('aria-expanded="false"'));
  for (const label of ["Backing", "Lyrics", "Sync"]) assert.ok(stack.includes(`>${label}</span>`));
  assert.ok(stack.includes('class="qbdot bg-generated"'));
  assert.match(stack, />Generated</);
  assert.ok(stack.includes('class="qbdot lg-generated"'));
  assert.ok(stack.includes('class="qbdot sg-synced"'));
  assert.ok(stack.includes("Synced · line"));

  const pop = qualityBadgePopoverMarkup(item);
  assert.ok(pop.includes(">Backing<"));
  assert.ok(pop.includes('<span class="qbadge-kind">Backing</span><span>Generated</span>'));
  assert.ok(pop.includes("Made from this song&#39;s own audio with the vocal remover."));
  assert.ok(pop.includes('<span class="qbadge-kind">Lyrics</span><span>Generated</span>'));
  assert.ok(pop.includes("Transcribed from this song&#39;s audio."));
  assert.ok(pop.includes("Timings from the Whisper word clock."));
  assert.equal((pop.match(/class="qbadge-prow"/g) || []).length, 3);
});

test("qualityBadgePopoverMarkup signs the shift and names the provider", () => {
  const item = {
    ...READY_SONG,
    id: "q9",
    tier: "instrumental_verified",
    playback: "instrumental",
    instrumental_video_id: "instBBBBBBB",
    shift_sec: -3.2,
    lyrics: { source: "betterlyrics", synced: true, timing: "word" },
  };
  const pop = qualityBadgePopoverMarkup(item);
  assert.ok(pop.includes("aligned 3.2 s earlier"));
  assert.ok(pop.includes('<span class="qbadge-kind">Lyrics</span><span>Found</span>'));
  assert.ok(pop.includes("Lyrics from Better Lyrics."));
  assert.ok(pop.includes("Synced · word"));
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
    canInstrumental: true,
  });
  // Generated playback without an audio URL falls back to the original video.
  assert.equal(
    backingStatus({ ...GENERATED_INSTRUMENTAL, instrumental_audio: null }).source,
    "original",
  );
  const markup = backingMarkup(GENERATED_INSTRUMENTAL);
  assert.ok(markup.includes('data-backing="generated"'));
  assert.ok(markup.includes('data-source="instrumental" aria-pressed="true"'));
  assert.ok(markup.includes('data-source="original" aria-pressed="false"'));
  // After switching to the original, the kept backing offers the way back.
  const fallenBack = backingMarkup({
    ...ORIGINAL,
    backing: {
      playback: "generated",
      tier: "instrumental_generated",
      instrumental_audio: "/media/backing/origAAAAAAA.mp3",
    },
  });
  assert.ok(fallenBack.includes('data-backing="original"'));
  assert.ok(fallenBack.includes('data-source="instrumental" aria-pressed="false"'));
  assert.ok(fallenBack.includes('data-source="original" aria-pressed="true"'));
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


const READY_SONG = {
  id: "q1",
  video_id: "origBBBBBBB",
  title: "Sweet Caroline",
  artist: "Neil Diamond",
  singer: "Jordan",
  duration_sec: 201,
  phase: "ready",
  tier: "instrumental_verified",
  playback: "original",
  instrumental_video_id: null,
  shift_sec: 0,
};

test("nowCardMarkup adds the live equalizer row and the singer line", () => {
  const html = nowCardMarkup({ ...ORIGINAL, singer: "Alex" });
  assert.ok(html.includes('class="now-eyebrow-row"'));
  assert.ok(html.includes("Now singing"));
  assert.ok(html.includes('class="live-meta"'));
  assert.ok(html.includes('<span class="live-label">Live</span>'));
  assert.ok(html.includes('class="eq"'));
  assert.ok(html.includes('class="now-who"'));
  assert.ok(html.includes(">A</span>Alex"));
  const noSinger = nowCardMarkup({ ...ORIGINAL, singer: "" });
  assert.ok(!noSinger.includes("now-who"));
});

test("queueCardMarkup shows singer, prep progress and the remove button, with no badge", () => {
  const waiting = queueCardMarkup(READY_SONG, 1);
  assert.ok(waiting.includes('data-remove="q1"'));
  assert.ok(waiting.includes('class="q-singer"'));
  assert.ok(waiting.includes(">J</span>Jordan"));
  assert.ok(!waiting.includes("q-prog"));
  assert.ok(!waiting.includes("q-tags"));
  assert.ok(!waiting.includes("q-now"));
  assert.ok(!waiting.includes("qbadge"));
  assert.ok(!waiting.includes("q-badge"));
  assert.ok(!waiting.includes("data-qbadge"));
  assert.ok(!waiting.includes(">Verified<"));

  const preparing = queueCardMarkup(
    { ...READY_SONG, id: "q2", phase: "separating_vocals", tier: null, progress: 64, singer: "" },
    2,
  );
  assert.ok(preparing.includes('class="q-prog"'));
  assert.ok(preparing.includes("Removing vocals…"));
  assert.ok(preparing.includes("width:64%"));
  assert.ok(!preparing.includes("q-singer"));
  assert.ok(!preparing.includes("q-badge"));
  assert.ok(!preparing.includes(">64%</div>"));

  const transcribing = queueCardMarkup(
    { ...READY_SONG, id: "q3", phase: "separating_vocals", tier: null, progress: 71, prep_stage: "transcribe", singer: "" },
    3,
  );
  assert.ok(transcribing.includes("Transcribing lyrics…"));
  assert.ok(!transcribing.includes("Removing vocals…"));
});

test("queueRailMarkup lists waiting songs only, with the header, cards and Recently sang chips", () => {
  const html = queueRailMarkup({
    now: { ...READY_SONG, id: "now1", title: "Wonderwall" },
    queue: [READY_SONG, { ...READY_SONG, id: "q2", title: "Take <On> Me" }],
    history: [{ video_id: "origCCCCCCC", title: "Don't Stop Me Now", artist: "Queen", singer: "Maya" }],
  });
  assert.match(html, /<h2>Up next<\/h2>/);
  assert.ok(html.includes("2 songs · ~7 min"));
  assert.ok(html.includes(">1</div>"));
  assert.ok(html.includes(">2</div>"));
  assert.ok(html.includes("Take &lt;On&gt; Me"));
  assert.ok(!html.includes("Wonderwall"));
  assert.ok(!html.includes("q-now"));
  assert.ok(!html.includes("qbadge"));
  assert.ok(!html.includes("q-tags"));
  assert.ok(html.includes('class="recent-row"'));
  assert.ok(html.includes("Recently sang"));
  assert.ok(html.includes('data-sing-again="origCCCCCCC"'));
  assert.ok(html.includes("Sing again"));

  const empty = queueRailMarkup({});
  assert.ok(empty.includes("Queue is empty"));
  assert.ok(empty.includes('<span class="rail-meta" id="rail-meta"></span>'));
  assert.ok(!empty.includes("recent-row"));

  const many = queueRailMarkup({ history: new Array(7).fill({ video_id: "origCCCCCCC", title: "T", artist: "A" }) });
  assert.equal((many.match(/data-sing-again=/g) || []).length, 5);
});

test("joinHintMarkup strips the scheme and adds the copy glyph", () => {
  const html = joinHintMarkup("http://192.168.1.50:8765/?room=K7QP");
  assert.ok(html.includes("192.168.1.50:8765/?room=K7QP"));
  assert.ok(html.includes("<svg"));
  assert.ok(joinHintMarkup("https://h/?room=<b>").includes("h/?room=&lt;b&gt;"));
});

test("transportMarkup renders Back, Play/Pause and Skip forward icon buttons", () => {
  const html = transportMarkup();
  assert.ok(html.includes('id="host-transport" hidden'));
  assert.ok(html.includes('id="host-back"'));
  assert.ok(html.includes('id="host-toggle"'));
  assert.ok(html.includes('id="host-skip"'));
  assert.ok(html.includes('data-playing="false"'));
  assert.ok(html.includes('class="tp-play"'));
  assert.ok(html.includes('class="tp-pause"'));
  assert.ok(html.includes('aria-label="Restart song or play the previous song"'));
  assert.ok(html.includes('aria-label="Pause"'));
  assert.ok(html.includes('aria-label="Skip song"'));
  assert.equal((html.match(/<svg/g) || []).length, 4);
  // No text Pause/Skip buttons remain in the header transport.
  assert.ok(!html.includes(">Pause<"));
  assert.ok(!html.includes(">Skip<"));
  assert.ok(!html.includes("Resume"));
});

test("queueRailMarkup puts the host search button in the Up next header", () => {
  const html = queueRailMarkup({ now: READY_SONG, queue: [READY_SONG] });
  const head = /<div class="rail-head">([\s\S]*?)<\/div>/.exec(html);
  assert.ok(head, "missing .rail-head");
  assert.ok(head[1].includes('data-open-search'));
  assert.ok(head[1].includes('class="rail-search"'));
  assert.ok(head[1].includes("Search a song"));
  assert.ok(head[1].includes("<svg"));

  const empty = queueRailMarkup({});
  assert.ok(empty.includes("search for a song or scan the QR code"));
});

test("hostSearchMarkup renders the search, add-to-queue and video-track dialogs", () => {
  const html = hostSearchMarkup();
  for (const id of [
    "host-search-dialog",
    "host-search-close",
    "host-search-form",
    "host-search-input",
    "host-search-status",
    "host-search-results",
    "host-recent-searches",
    "host-recent-chips",
    "host-add-dialog",
    "host-add-form",
    "host-add-cancel",
    "host-add-thumb",
    "host-add-heading",
    "host-add-sub",
    "host-add-singer",
    "host-add-edit",
    "host-add-fields",
    "host-add-artist",
    "host-add-title",
    "host-add-submit",
    "host-video-dialog",
    "host-video-form",
    "host-video-ack",
    "host-video-back",
    "host-video-continue",
  ]) {
    assert.ok(html.includes(`id="${id}"`), `missing #${id}`);
  }
  assert.ok(html.includes('role="dialog"'));
  assert.ok(html.includes("Add a song"));
  assert.ok(html.includes("Search for a song or paste a YouTube link"));
  assert.ok(html.includes("This one is a video"));
  assert.ok(html.includes("Don't show this again"));
  assert.equal((html.match(/class="search-backdrop/g) || []).length, 3);
  assert.equal((html.match(/ add-backdrop"/g) || []).length, 2);
});

test("lyricTicks keeps timed lines that have text, in the lyric clock", () => {
  const ticks = lyricTicks({
    lyrics: {
      synced: true,
      lines: [
        { start_sec: 0, text: "  Hello   world\n" },
        { start_sec: 4.5, text: "   " },
        { start_sec: 8, text: "" },
        { start_sec: 12.25, text: "Second line" },
        { text: "no time" },
        { start_sec: -3, text: "before zero" },
      ],
    },
  });
  assert.deepEqual(ticks, [
    { start: 0, text: "Hello world" },
    { start: 12.25, text: "Second line" },
  ]);
  assert.deepEqual(lyricTicks({ lyrics: { synced: false, lines: [] } }), []);
  assert.deepEqual(lyricTicks({ lyrics: { synced: false, plain_text: "a\nb" } }), []);
  assert.deepEqual(lyricTicks(null), []);
  assert.deepEqual(lyricTicks({}), []);
});

test("timelineMarkup renders the seek rail with a tick per lyric line", () => {
  const html = timelineMarkup({
    lyrics: {
      synced: true,
      lines: [
        { start_sec: 10, text: "Rock <&> Roll" },
        { start_sec: 40, text: 'She said "go"' },
      ],
    },
  });
  assert.ok(html.includes('id="timeline"'));
  assert.ok(html.includes('class="tl tl-rail"'));
  assert.ok(html.includes('class="tl-bar" role="slider" tabindex="0"'));
  assert.ok(html.includes('aria-label="Seek in song"'));
  assert.ok(html.includes('data-start="10" data-text="Rock &lt;&amp;&gt; Roll"'));
  assert.ok(html.includes('data-start="40" data-text="She said &quot;go&quot;"'));
  assert.equal((html.match(/class="tl-tick"/g) || []).length, 2);
  for (const part of [
    "tl-base",
    "tl-fill",
    "tl-ticks",
    "tl-hover",
    "tl-knob",
    "tl-card",
    "tl-card-time",
    "tl-card-line",
  ]) {
    assert.ok(html.includes(`class="${part}"`), `missing .${part}`);
  }

  // Plain lyrics keep the rail (it still seeks) with no ticks to show.
  const plain = timelineMarkup({ lyrics: { synced: false, plain_text: "just words" } });
  assert.ok(plain.includes('id="timeline"'));
  assert.ok(!plain.includes('class="tl-tick"'));
});

test("mixPanelMarkup renders Master and Song plus one fader per connected microphone", () => {
  const two = mixPanelMarkup({ master: 1, song: 0.6, mic1: 0.8, mic2: 0 }, 2);
  assert.ok(two.includes('<span class="eyebrow">Audio mix</span>'));
  assert.ok(
    two.includes(
      '<input type="range" min="0" max="100" step="1" value="100" data-mix="master" aria-label="Master level">',
    ),
  );
  assert.ok(
    two.includes(
      '<input type="range" min="0" max="100" step="1" value="60" data-mix="song" aria-label="Song level">',
    ),
  );
  assert.ok(
    two.includes(
      '<input type="range" min="0" max="100" step="1" value="80" data-mix="mic1" aria-label="Mic 1 level">',
    ),
  );
  assert.ok(
    two.includes(
      '<input type="range" min="0" max="100" step="1" value="0" data-mix="mic2" aria-label="Mic 2 level">',
    ),
  );
  assert.ok(two.includes('<span class="mix-label">Master</span>'));
  assert.ok(two.includes('<span class="mix-label">Song</span>'));
  assert.ok(two.includes('<span class="mix-label">Mic 1</span>'));
  assert.ok(two.includes('<span class="mix-label">Mic 2</span>'));
  assert.ok(two.includes('data-mix-value="master">100%</span>'));
  assert.ok(two.includes('data-mix-value="song">60%</span>'));
  assert.ok(two.includes('data-mix-value="mic1">80%</span>'));
  assert.ok(two.includes('data-mix-value="mic2">0%</span>'));
  assert.equal((two.match(/class="mix-row"/g) || []).length, 4);

  // One microphone, two microphones, none: only the connected microphones get a fader.
  const one = mixPanelMarkup({ master: 1, song: 1, mic1: 0.5, mic2: 0.5 }, 1);
  assert.equal((one.match(/class="mix-row"/g) || []).length, 3);
  assert.ok(one.includes('data-mix="mic1"'));
  assert.ok(!one.includes('data-mix="mic2"'));
  const none = mixPanelMarkup({}, 0);
  assert.equal((none.match(/class="mix-row"/g) || []).length, 2);
  assert.ok(!none.includes('data-mix="mic1"'));
  assert.equal((mixPanelMarkup({}, 5).match(/class="mix-row"/g) || []).length, 4);

  // Missing levels read full volume; out-of-range values clamp and round.
  const defaults = mixPanelMarkup({}, 2);
  assert.equal((defaults.match(/value="100"/g) || []).length, 4);
  const clamped = mixRowMarkup({ mic1: 0.678 }, "mic1");
  assert.ok(clamped.includes('value="68"'));
  assert.ok(clamped.includes(">68%</span>"));
});
