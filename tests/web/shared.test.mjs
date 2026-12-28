import test from "node:test";
import assert from "node:assert/strict";
import { TIER_META, esc, formatDuration, initials, isStaleState, itemStatus, marqueeMetrics, parseSongMetadata, queueSummary } from "../../singsong/web/static/js/shared.js";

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
