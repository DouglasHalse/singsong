import test from "node:test";
import assert from "node:assert/strict";
import { PlaybackClock } from "../../singsong/web/static/js/clock.js";

test("interpolates while playing", () => {
  const ref = { t: 0 };
  const clock = new PlaybackClock({ now: () => ref.t });
  clock.sync(10, true);
  ref.t = 0.5;
  assert.equal(clock.time(), 10.5);
});

test("freezes while paused", () => {
  const ref = { t: 0 };
  const clock = new PlaybackClock({ now: () => ref.t });
  clock.sync(10, true);
  ref.t = 0.5;
  clock.sync(10.5, false);
  ref.t = 2;
  assert.equal(clock.time(), 10.5);
});

test("snaps to a large correction", () => {
  const ref = { t: 0 };
  const clock = new PlaybackClock({ now: () => ref.t });
  clock.sync(10, true);
  ref.t = 1;
  clock.sync(20, true);
  assert.equal(clock.time(), 20);
});

test("starts at the first sample when playing", () => {
  const ref = { t: 0 };
  const clock = new PlaybackClock({ now: () => ref.t });
  clock.sync(5, true);
  assert.equal(clock.time(), 5);
});
