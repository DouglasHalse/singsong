import test from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_THEME, THEMES, TIER_META, applyTheme, esc, formatDuration, formatShift, initials, isStaleState, itemStatus, marqueeMetrics, parseSongMetadata, prepLabel, qualityBadgeView, queueSummary, setupPeekLines, themeFor } from "../../singsong/web/static/js/shared.js";

test("THEMES lists the palettes with Midnight as the default", () => {
  assert.equal(DEFAULT_THEME, "midnight");
  assert.deepEqual(
    THEMES.map((theme) => theme.id),
    ["midnight", "stage-lights", "neon-arcade", "green-room", "vinyl-lounge"],
  );
  assert.equal(themeFor("neon-arcade").label, "Neon Arcade");
  assert.equal(themeFor(undefined).id, "midnight");
  assert.equal(themeFor("bogus").id, "midnight");
});

test("applyTheme sets data-theme on <html> and the theme-color meta", () => {
  const dataset = {};
  const meta = { content: "", setAttribute(name, value) { this[name] = value; } };
  const previous = globalThis.document;
  globalThis.document = {
    documentElement: { dataset },
    querySelector: (selector) => (selector === 'meta[name="theme-color"]' ? meta : null),
  };
  try {
    assert.equal(applyTheme("vinyl-lounge"), "vinyl-lounge");
    assert.equal(dataset.theme, "vinyl-lounge");
    assert.equal(meta.content, "#F4EADB");
    assert.equal(applyTheme("bogus"), "midnight");
    assert.equal(dataset.theme, "midnight");
    assert.equal(meta.content, "#090B0F");
  } finally {
    if (previous === undefined) delete globalThis.document;
    else globalThis.document = previous;
  }
  // Without a document the helper still normalises the id.
  assert.equal(applyTheme("stage-lights"), "stage-lights");
});

test("esc escapes HTML metacharacters", () => {
  assert.equal(esc(`<a href="x">'&`), "&lt;a href=&quot;x&quot;&gt;&#39;&amp;");
  assert.equal(esc(null), "");
});

test("queueSummary and initials back the shared meta and avatars", () => {
  assert.equal(queueSummary([]), "");
  assert.equal(queueSummary(null), "");
  assert.equal(queueSummary([{ duration_sec: 200 }]), "1 song · ~3 min");
  assert.equal(queueSummary([{ duration_sec: 201 }, { duration_sec: 244 }]), "2 songs · ~7 min");
  assert.equal(queueSummary([{ duration_sec: 0 }]), "1 song · ~1 min");
  assert.equal(initials("alex"), "A");
  assert.equal(initials(""), "?");
  assert.equal(initials(undefined), "?");
});

test("formatDuration formats minutes and seconds", () => {
  assert.equal(formatDuration(0), "0:00");
  assert.equal(formatDuration(239), "3:59");
  assert.equal(formatDuration(3601), "60:01");
  assert.equal(formatDuration(-5), "0:00");
});

test("marqueeMetrics scrolls only overflowing text and bounds the duration", () => {
  assert.equal(marqueeMetrics(200, 200), null);
  assert.equal(marqueeMetrics(201, 200), null);
  assert.equal(marqueeMetrics(300, 0), null);
  assert.deepEqual(marqueeMetrics(300, 200), { distance: 100, durationSec: 4 });
  assert.deepEqual(marqueeMetrics(900, 200), { distance: 700, durationSec: 18 });
  assert.deepEqual(marqueeMetrics(520, 200), { distance: 320, durationSec: 10 });
});

function fakePeekLine(scrollWidth, clientWidth) {
  const classes = new Set();
  const props = new Map();
  return {
    scrollWidth,
    clientWidth,
    classList: {
      add: (name) => classes.add(name),
      remove: (name) => classes.delete(name),
      contains: (name) => classes.has(name),
    },
    style: {
      setProperty: (name, value) => props.set(name, value),
      removeProperty: (name) => props.delete(name),
      getPropertyValue: (name) => props.get(name) || "",
    },
  };
}

test("setupPeekLines scrolls only overflowing lines with the marquee maths", () => {
  const overflowing = fakePeekLine(1293, 800);
  const fitting = fakePeekLine(600, 800);
  let asked = "";
  const root = {
    querySelectorAll: (selector) => {
      asked = selector;
      return [overflowing, fitting];
    },
  };
  setupPeekLines(root);
  assert.equal(asked, ".peek-line");
  assert.equal(overflowing.classList.contains("is-scrolling"), true);
  assert.equal(overflowing.style.getPropertyValue("--peek-distance"), "493px");
  assert.equal(overflowing.style.getPropertyValue("--peek-duration"), "15.4s");
  assert.equal(fitting.classList.contains("is-scrolling"), false);
  assert.equal(fitting.style.getPropertyValue("--peek-distance"), "");

  // A line that fits again (wider window) drops the scroll state and its custom properties.
  overflowing.scrollWidth = 800;
  setupPeekLines(root);
  assert.equal(overflowing.classList.contains("is-scrolling"), false);
  assert.equal(overflowing.style.getPropertyValue("--peek-distance"), "");
  assert.equal(overflowing.style.getPropertyValue("--peek-duration"), "");

  setupPeekLines(null);
});

test("parseSongMetadata splits artist and title from bracketed titles", () => {
  assert.deepEqual(parseSongMetadata("Radiohead - Creep (Official Video)", "Radiohead"), {
    artist: "Radiohead",
    title: "Creep",
  });
  assert.deepEqual(parseSongMetadata("Tom Petty - Free Fallin’ [Official Music Video]", "TomPettyVEVO"), {
    artist: "Tom Petty",
    title: "Free Fallin’",
  });
});

test("parseSongMetadata strips trailing noise and cleans channel names", () => {
  assert.deepEqual(parseSongMetadata("Coldplay - Viva La Vida Official Audio", "Coldplay"), {
    artist: "Coldplay",
    title: "Viva La Vida",
  });
  assert.deepEqual(parseSongMetadata("Adele - Hello", "AdeleVEVO"), {
    artist: "Adele",
    title: "Hello",
  });
});

test("parseSongMetadata falls back to the channel for titles without a dash", () => {
  assert.deepEqual(parseSongMetadata("Bohemian Rhapsody", "Queen - Topic"), {
    artist: "Queen",
    title: "Bohemian Rhapsody",
  });
});

test("parseSongMetadata strips channel decorations from the artist", () => {
  assert.deepEqual(parseSongMetadata("Private Hell", "Iggy Pop Official"), {
    artist: "Iggy Pop",
    title: "Private Hell",
  });
  assert.deepEqual(parseSongMetadata("Private Hell", "Iggy Pop - Official Artist Channel"), {
    artist: "Iggy Pop",
    title: "Private Hell",
  });
  assert.deepEqual(parseSongMetadata("Private Hell", "Iggy Pop VEVO"), {
    artist: "Iggy Pop",
    title: "Private Hell",
  });
  assert.deepEqual(parseSongMetadata("Private Hell", "Iggy Pop Ch. hololive"), {
    artist: "Iggy Pop",
    title: "Private Hell",
  });
  assert.deepEqual(parseSongMetadata("Mixed Nuts", "Official HIGE DANdism"), {
    artist: "Official HIGE DANdism",
    title: "Mixed Nuts",
  });
});

test("parseSongMetadata detects reversed Song - Artist titles from the channel", () => {
  assert.deepEqual(
    parseSongMetadata("[ORIGINAL SONG] Off With Their Heads - Calliope Mori", "Mori Calliope Ch. hololive"),
    { artist: "Mori Calliope", title: "Off With Their Heads" },
  );
  assert.deepEqual(parseSongMetadata("Off With Their Heads - Calliope Mori", "Calliope Mori - Topic"), {
    artist: "Calliope Mori",
    title: "Off With Their Heads",
  });
  assert.deepEqual(parseSongMetadata("Calliope Mori - Off With Their Heads", "Mori Calliope Ch. hololive"), {
    artist: "Calliope Mori",
    title: "Off With Their Heads",
  });
});

test("parseSongMetadata keeps Artist - Title order for standard videos", () => {
  assert.deepEqual(parseSongMetadata('Grouplove - "Ways to Go" [OFFICIAL MUSIC VIDEO]', "GrouploveVEVO"), {
    artist: "Grouplove",
    title: "Ways to Go",
  });
  assert.deepEqual(parseSongMetadata("Smash Into Pieces - Six Feet Under", "Smash Into Pieces"), {
    artist: "Smash Into Pieces",
    title: "Six Feet Under",
  });
});

test("itemStatus maps ready tiers and prep phases", () => {
  assert.equal(itemStatus({ phase: "ready", tier: "instrumental_verified" }).cls, "tier-verified");
  assert.equal(itemStatus({ phase: "ready", tier: "no_lyrics" }).short, "No lyrics");
  assert.equal(itemStatus({ phase: "ready", tier: "instrumental_unverified" }).short, "Unverified");
  assert.match(
    itemStatus({ phase: "ready", tier: "instrumental_unverified" }).label,
    /^Original vocals/,
  );
  assert.match(itemStatus({ phase: "aligning" }).label, /Checking sync/);
  for (const tier of [
    "instrumental_verified",
    "instrumental_unverified",
    "instrumental_generated",
    "neural_synced",
    "vocal_synced",
    "plain_lyrics",
    "no_lyrics",
  ]) {
    assert.ok(TIER_META[tier]?.label, `missing metadata for ${tier}`);
  }
  assert.equal(TIER_META.neural_synced.label, "Neural synced lyrics");
  assert.equal(itemStatus({ phase: "ready", tier: "neural_synced" }).label, "Neural synced lyrics");
});


test("itemStatus shows processing progress instead of a tier while preparing", () => {
  const preparing = itemStatus({ phase: "separating_vocals", progress: 42, tier: null });
  assert.equal(preparing.short, "42%");
  assert.equal(preparing.label, "Processing · 42%");
  assert.equal(preparing.cls, "tier-wait");
  assert.equal(itemStatus({ phase: "aligning", progress: 150 }).short, "100%");
  // Waiting songs keep their phase label; ready songs show the compatibility tier.
  assert.equal(itemStatus({ phase: "queued", progress: 0 }).short, "Waiting");
  assert.equal(
    itemStatus({ phase: "ready", progress: 100, tier: "instrumental_generated" }).short,
    "Neural",
  );
});

test("isStaleState rejects snapshots older than the one already shown", () => {
  assert.equal(isStaleState({ revision: 5 }, { revision: 4 }), true);
  assert.equal(isStaleState({ revision: 5 }, { revision: 5 }), false);
  assert.equal(isStaleState({ revision: 5 }, { revision: 6 }), false);
  assert.equal(isStaleState(null, { revision: 1 }), false);
  assert.equal(isStaleState({ revision: 5 }, {}), false);
  assert.equal(isStaleState({}, { revision: 1 }), false);
});

test("formatShift signs a one-decimal shift and hides zero", () => {
  assert.equal(formatShift(-3.2), "-3.2s");
  assert.equal(formatShift(2.4), "+2.4s");
  assert.equal(formatShift(0), "");
  assert.equal(formatShift(0.01), "");
  assert.equal(formatShift(undefined), "");
});

test("qualityBadgeView reports backing, lyrics and sync for a verified instrumental", () => {
  const item = {
    phase: "ready",
    tier: "instrumental_verified",
    playback: "instrumental",
    instrumental_video_id: "instBBBBBBB",
    shift_sec: 4.2,
    lyrics: { source: "betterlyrics", synced: true, timing: "word" },
  };
  const view = qualityBadgeView(item);
  assert.equal(view.backing.dot, "bg-verified");
  assert.equal(view.backing.value, "Instrumental +4.2s");
  assert.equal(view.backing.title, "Instrumental +4.2s");
  assert.equal(
    view.backing.sentence,
    "A separate YouTube instrumental, aligned 4.2 s later.",
  );
  assert.equal(view.lyrics.dot, "lg-found");
  assert.equal(view.lyrics.value, "Found");
  assert.equal(view.lyrics.title, "Found");
  assert.equal(view.lyrics.sentence, "Lyrics from Better Lyrics.");
  assert.equal(view.sync.dot, "sg-synced");
  assert.equal(view.sync.value, "Synced · word");
  assert.equal(view.sync.sentence, "Word timings matched this song.");

  const earlier = qualityBadgeView({ ...item, shift_sec: -3.2 });
  assert.equal(earlier.backing.value, "Instrumental -3.2s");
  assert.match(earlier.backing.sentence, /aligned 3\.2 s earlier/);

  const unshifted = qualityBadgeView({ ...item, shift_sec: 0 });
  assert.equal(unshifted.backing.value, "Instrumental");
  assert.equal(unshifted.backing.title, "Instrumental");
  assert.equal(unshifted.backing.sentence, "A separate YouTube instrumental, matched to this song.");
});

test("qualityBadgeView reports generated lyrics over a generated separation", () => {
  const view = qualityBadgeView({
    phase: "ready",
    tier: "instrumental_generated",
    playback: "generated",
    instrumental_audio: "/media/backing/x.mp3",
    lyrics: { source: "neural-karaoke", synced: true, timing: "line" },
  });
  assert.equal(view.backing.dot, "bg-generated");
  assert.equal(view.backing.value, "Generated");
  assert.equal(view.lyrics.dot, "lg-generated");
  assert.equal(view.lyrics.value, "Generated");
  assert.equal(view.lyrics.title, "Generated");
  assert.equal(view.lyrics.sentence, "Transcribed from this song's audio.");
  assert.equal(view.sync.value, "Synced · line");
  assert.equal(view.sync.sentence, "Timings from the Whisper word clock.");
});

test("qualityBadgeView reports plain, inferred and missing lyrics", () => {
  const base = {
    phase: "ready",
    tier: "plain_lyrics",
    playback: "original",
    lyrics: { source: "lrclib", synced: false, timing: null },
  };
  const plain = qualityBadgeView(base);
  assert.equal(plain.backing.dot, "bg-original");
  assert.equal(plain.lyrics.title, "Found");
  assert.equal(plain.sync.dot, "sg-plain");
  assert.equal(plain.lyrics.sentence, "Lyrics from LRCLIB.");
  assert.equal(plain.sync.value, "Text only");
  assert.equal(plain.sync.sentence, "Lyrics shown without timings.");

  const inferred = qualityBadgeView({
    ...base,
    tier: "neural_synced",
    lyrics: { source: "neural-sync", synced: true, timing: "line" },
  });
  assert.equal(inferred.lyrics.value, "Found");
  assert.equal(inferred.lyrics.title, "Found");
  assert.equal(inferred.lyrics.sentence, "Lyrics from a lyrics database.");
  assert.equal(inferred.sync.value, "Synced · inferred");
  assert.equal(inferred.sync.sentence, "Line timings inferred from this song's audio.");

  const none = qualityBadgeView({ phase: "ready", tier: "no_lyrics", playback: "original", lyrics: null });
  assert.equal(none.lyrics.dot, "lg-none");
  assert.equal(none.lyrics.value, "None");
  assert.equal(none.sync.dot, "sg-none");
  assert.equal(none.lyrics.sentence, "No lyrics were found for this song.");
  assert.equal(none.sync.value, "None");
  assert.equal(none.sync.sentence, "No timed lyrics, so the song is skipped.");
});

test("qualityBadgeView keeps an unverified candidate on Original and ignores preparing songs", () => {
  const unverified = qualityBadgeView({
    phase: "ready",
    tier: "instrumental_unverified",
    playback: "original",
    lyrics: { source: "lrclib", synced: true, timing: "line" },
  });
  assert.equal(unverified.backing.dot, "bg-unverified");
  assert.equal(unverified.backing.value, "Original");
  assert.equal(unverified.backing.title, "Original");
  assert.equal(unverified.backing.sentence, "An instrumental candidate couldn't be verified, so the original plays.");
  assert.equal(unverified.sync.value, "Synced · line");
  assert.equal(unverified.sync.sentence, "Line timings matched this song.");

  const syllable = qualityBadgeView({
    phase: "ready",
    tier: "vocal_synced",
    playback: "original",
    lyrics: { source: "lrclib", synced: true, timing: "syllable" },
  });
  assert.equal(syllable.sync.value, "Synced · syllable");
  assert.equal(syllable.sync.sentence, "Syllable timings matched this song.");

  assert.equal(qualityBadgeView({ phase: "separating_vocals", tier: null }), null);
  assert.equal(qualityBadgeView(null), null);
});


test("qualityBadgeView reports web-found lyrics as Web with inferred sync", () => {
  const view = qualityBadgeView({
    phase: "ready",
    tier: "vocal_synced",
    playback: "original",
    lyrics: { source: "web-lyrics", synced: true, timing: "line" },
  });
  assert.equal(view.lyrics.dot, "lg-found");
  assert.equal(view.lyrics.value, "Web");
  assert.equal(view.lyrics.sentence, "Lyrics found on the web and matched to this song's audio.");
  assert.equal(view.sync.value, "Synced · inferred");
  assert.equal(view.sync.sentence, "Line timings inferred from this song's audio.");
  assert.equal(view.backing.value, "Original");
});


test("prepLabel prefers the prep sub-state and falls back to the phase label", () => {
  assert.equal(prepLabel({ phase: "separating_vocals", prep_stage: "fetch" }), "Downloading audio…");
  assert.equal(prepLabel({ phase: "separating_vocals", prep_stage: "decode" }), "Preparing audio…");
  assert.equal(prepLabel({ phase: "separating_vocals", prep_stage: "separate" }), "Removing vocals…");
  assert.equal(prepLabel({ phase: "separating_vocals", prep_stage: "transcribe" }), "Transcribing lyrics…");
  assert.equal(prepLabel({ phase: "separating_vocals", prep_stage: "web" }), "Searching lyrics online…");
  assert.equal(prepLabel({ phase: "separating_vocals", prep_stage: "qwen" }), "Transcribing lyrics…");
  assert.equal(prepLabel({ phase: "separating_vocals", prep_stage: "predict" }), "Refining lyrics…");
  assert.equal(prepLabel({ phase: "separating_vocals", prep_stage: "encode" }), "Encoding backing track…");
  assert.equal(prepLabel({ phase: "finding_lyrics", prep_stage: "timing" }), "Checking lyric timing…");
  assert.equal(prepLabel({ phase: "finding_lyrics", prep_stage: "sync" }), "Syncing lyrics…");
  assert.equal(prepLabel({ phase: "separating_vocals", prep_stage: "wait" }), "Waiting for the remote PC…");
  assert.equal(prepLabel({ phase: "separating_vocals", prep_stage: "upload" }), "Uploading audio…");
  // A missing or unknown sub-state falls back to the phase label.
  assert.equal(prepLabel({ phase: "separating_vocals" }), "Removing vocals…");
  assert.equal(prepLabel({ phase: "separating_vocals", prep_stage: "mystery" }), "Removing vocals…");
  assert.equal(prepLabel({ phase: "queued" }), "Waiting");
  assert.equal(prepLabel({}), "Waiting");
});
