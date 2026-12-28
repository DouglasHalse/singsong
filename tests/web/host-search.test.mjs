import test from "node:test";
import assert from "node:assert/strict";
import { queuePayload, searchRequestUrl } from "../../singsong/web/static/js/host-search.js";

const RESULT = {
  video_id: "dQw4w9WgXcQ",
  title: "Never Gonna Give You Up",
  channel: "Rick Astley",
  duration_sec: 213,
  thumbnail_url: "https://i.ytimg.com/vi/dQw4w9WgXcQ/hq.jpg",
  kind: "song",
};

test("searchRequestUrl routes pasted YouTube links to lookup and text to search", () => {
  assert.equal(
    searchRequestUrl("K7QP", "espresso sabrina"),
    "/api/search?room=K7QP&q=espresso%20sabrina",
  );
  assert.equal(
    searchRequestUrl("K7QP", "  https://www.youtube.com/watch?v=dQw4w9WgXcQ  "),
    "/api/lookup?room=K7QP&url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DdQw4w9WgXcQ",
  );
  assert.equal(
    searchRequestUrl("K7QP", "https://youtu.be/dQw4w9WgXcQ"),
    "/api/lookup?room=K7QP&url=https%3A%2F%2Fyoutu.be%2FdQw4w9WgXcQ",
  );
});

test("queuePayload mirrors the guest queue request for a host-added song", () => {
  assert.deepEqual(
    queuePayload({
      room: "K7QP",
      result: RESULT,
      title: "Never Gonna Give You Up",
      artist: "Rick Astley",
      singer: "  Alex  ",
    }),
    {
      room: "K7QP",
      singer: "Alex",
      device: "",
      song: {
        video_id: "dQw4w9WgXcQ",
        title: "Never Gonna Give You Up",
        artist: "Rick Astley",
        duration_sec: 213,
        thumbnail_url: "https://i.ytimg.com/vi/dQw4w9WgXcQ/hq.jpg",
        kind: "song",
      },
    },
  );

  const unnamed = queuePayload({
    room: "K7QP",
    result: { ...RESULT, kind: undefined },
    title: "T",
    artist: "A",
    singer: undefined,
  });
  assert.equal(unnamed.singer, "");
  assert.equal(unnamed.song.kind, "video");
  assert.equal(unnamed.device, "");

  const long = queuePayload({
    room: "K7QP",
    result: RESULT,
    title: "T",
    artist: "A",
    singer: "x".repeat(40),
  });
  assert.equal(long.singer.length, 20);
});
