import test from "node:test";
import assert from "node:assert/strict";
import { TIER_META, esc, formatDuration, itemStatus, parseSongMetadata } from "../../singsong/web/static/js/shared.js";

test("esc escapes HTML metacharacters", () => {
  assert.equal(esc(`<a href="x">'&`), "&lt;a href=&quot;x&quot;&gt;&#39;&amp;");
  assert.equal(esc(null), "");
});

test("formatDuration formats minutes and seconds", () => {
  assert.equal(formatDuration(0), "0:00");
  assert.equal(formatDuration(239), "3:59");
  assert.equal(formatDuration(3601), "60:01");
  assert.equal(formatDuration(-5), "0:00");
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

test("itemStatus maps ready tiers and prep phases", () => {
  assert.equal(itemStatus({ phase: "ready", tier: "instrumental_verified" }).cls, "tier-verified");
  assert.equal(itemStatus({ phase: "ready", tier: "no_lyrics" }).short, "No lyrics");
  assert.match(itemStatus({ phase: "aligning" }).label, /Checking sync/);
  for (const tier of [
    "instrumental_verified",
    "instrumental_unverified",
    "vocal_synced",
    "plain_lyrics",
    "no_lyrics",
  ]) {
    assert.ok(TIER_META[tier]?.label, `missing metadata for ${tier}`);
  }
});
