import test from "node:test";
import assert from "node:assert/strict";
import {
  cardStatus,
  clampPercent,
  historyChipMarkup,
  initials,
  isYouTubeLink,
  joinUrl,
  lyricsPillMarkup,
  needsNamePrompt,
  nowCardMarkup,
  progressRowMarkup,
  progressVisible,
  queueCardMarkup,
  queueSummaryText,
  recentSearchesMarkup,
  resultRowMarkup,
  resultState,
  singerLineMarkup,
  singerMarkup,
  videoNoticeNeeded,
} from "../../singsong/web/static/js/guest-view.js";

const READY = {
  id: "s1",
  video_id: "origAAAAAAA",
  title: "Wonderwall",
  artist: "Oasis",
  singer: "Alex",
  duration_sec: 258,
  phase: "ready",
  tier: "instrumental_verified",
  progress: 100,
};

const PREPARING = {
  id: "s2",
  video_id: "origBBBBBBB",
  title: "Take On Me",
  artist: "a-ha",
  singer: "Maya",
  duration_sec: 226,
  phase: "separating_vocals",
  tier: null,
  progress: 64,
};

const WAITING = {
  id: "s3",
  video_id: "origCCCCCCC",
  title: "Sweet Caroline",
  artist: "Neil Diamond",
  singer: "Jordan",
  duration_sec: 201,
  phase: "queued",
  tier: null,
  progress: 0,
};

const STATE = {
  now_playing: READY,
  queue: [WAITING, PREPARING],
  history: [],
};

test("cardStatus keeps the tier class but no text once ready, and the phase name while preparing", () => {
  assert.deepEqual(cardStatus(READY), {
    label: "",
    cls: "tier-verified",
    ready: true,
  });
  assert.deepEqual(cardStatus(PREPARING), {
    label: "Removing vocals…",
    cls: "tier-wait",
    ready: false,
  });
  assert.deepEqual(cardStatus(WAITING), {
    label: "Waiting",
    cls: "tier-wait",
    ready: false,
  });
});

test("progressVisible and progressRowMarkup cover only preparing phases", () => {
  assert.equal(progressVisible(READY), false);
  assert.equal(progressVisible(WAITING), false);
  assert.equal(progressVisible(PREPARING), true);
  assert.equal(progressRowMarkup(READY), "");
  const row = progressRowMarkup(PREPARING);
  assert.ok(row.includes('data-progress="s2"'));
  assert.ok(row.includes("width:64%"));
  assert.ok(row.includes(">64%<"));
  assert.equal(progressRowMarkup({ ...PREPARING, progress: 140 }).includes("width:100%"), true);
  assert.equal(clampPercent(-5), 0);
  assert.equal(clampPercent("bad"), 0);
});

test("nowCardMarkup shows the song, singer and progress for the playing song, with no tier text", () => {
  const html = nowCardMarkup(READY, { mine: true });
  assert.ok(html.includes('class="swipe-row now-swipe"'));
  assert.ok(html.includes('data-skip-now="s1"'));
  assert.ok(html.includes("<span>Skip</span>"));
  assert.ok(html.includes('class="transport g-transport"'));
  assert.ok(html.includes('data-transport="back"'));
  assert.ok(html.includes('data-transport="toggle"'));
  assert.ok(html.includes('data-transport="skip"'));
  assert.ok(html.includes('data-playing="true"'));
  assert.ok(html.includes('aria-label="Pause"'));
  assert.ok(html.includes("tp-play") && html.includes("tp-pause"));
  assert.ok(html.includes('class="g-card now tier-verified"'));
  assert.ok(html.includes("g-live"));
  assert.ok(html.includes('<span class="eq" aria-hidden="true">'));
  assert.ok(!html.includes("is-paused"));
  const paused = nowCardMarkup(READY, { mine: true, playing: false });
  assert.ok(paused.includes('<span class="eq is-paused" aria-hidden="true">'));
  assert.ok(paused.includes('data-playing="false"'));
  assert.ok(paused.includes('aria-label="Play"'));
  assert.ok(html.includes("Wonderwall"));
  assert.ok(html.includes("Oasis"));
  assert.ok(html.includes("Alex"));
  assert.ok(html.includes("you-chip"));
  assert.ok(!html.includes("g-tier"));
  assert.ok(!html.includes("Instrumental · verified sync"));
  assert.ok(!html.includes("data-progress"));
  assert.ok(!html.includes("data-remove"));

  const preparing = nowCardMarkup({ ...PREPARING, phase: "separating_vocals", progress: 64 }, { mine: false });
  assert.ok(preparing.includes('class="g-tier tier-wait">Removing vocals…</div>'));
  assert.ok(preparing.includes('data-progress="s2"'));
  assert.ok(preparing.includes("width:64%"));
  assert.ok(!preparing.includes("you-chip"));
  assert.ok(!preparing.includes("data-skip-now"));
  assert.ok(!preparing.includes("data-transport"));
  assert.ok(!preparing.includes("swipe-row"));
});

test("nowCardMarkup escapes the song fields", () => {
  const html = nowCardMarkup({ ...READY, title: "<b>hi</b>", artist: "A & B", singer: "x\"y" });
  assert.ok(html.includes("&lt;b&gt;hi&lt;/b&gt;"));
  assert.ok(html.includes("A &amp; B"));
  assert.ok(html.includes("x&quot;y"));
});

test("queueCardMarkup wraps your own songs in a swipe row with a Remove action", () => {
  const mine = queueCardMarkup({ ...WAITING, singer: "Alex" }, 0, { mine: true });
  assert.ok(mine.includes('class="swipe-row"'));
  assert.ok(mine.includes('class="swipe-action remove"'));
  assert.ok(mine.includes("<span>Remove</span>"));
  assert.ok(mine.includes("swipe-hint"));
  assert.ok(mine.includes('class="g-card tier-wait mine"'));
  assert.ok(mine.includes("you-chip"));
  assert.ok(mine.includes('data-remove="s3"'));
  assert.ok(mine.includes("Waiting"));

  const other = queueCardMarkup(WAITING, 1, { mine: false });
  assert.ok(other.includes('class="g-card tier-wait"'));
  assert.ok(other.includes("Jordan"));
  assert.ok(!other.includes("you-chip"));
  assert.ok(!other.includes("data-remove"));
  assert.ok(!other.includes("swipe-row"));
  assert.ok(!other.includes("swipe-hint"));

  const ready = queueCardMarkup({ ...READY, id: "s4" }, 2, { mine: false });
  assert.ok(ready.includes(">3<"));
  assert.ok(ready.includes('class="g-card tier-verified"'));
  assert.ok(!ready.includes("g-tier"));
  assert.ok(!ready.includes("Instrumental · verified sync"));
  assert.ok(!ready.includes("data-progress"));

  const preparing = queueCardMarkup(PREPARING, 3);
  assert.ok(preparing.includes('data-progress="s2"'));
});

test("guest control makes every waiting song and the playing song swipeable", () => {
  const foreign = queueCardMarkup(WAITING, 0, { mine: false, removable: true });
  assert.ok(foreign.includes('class="swipe-row"'));
  assert.ok(foreign.includes('data-remove="s3"'));
  assert.ok(foreign.includes("<span>Remove</span>"));
  assert.ok(!foreign.includes(" mine\""));
  assert.ok(!foreign.includes("you-chip"));

  const now = nowCardMarkup(READY, { mine: false, swipeable: true });
  assert.ok(now.includes('class="swipe-row now-swipe"'));
  assert.ok(now.includes('data-skip-now="s1"'));
  assert.ok(now.includes("<span>Skip</span>"));
  assert.ok(now.includes('data-transport="toggle"'));
  assert.ok(!now.includes("you-chip"));

  const plain = nowCardMarkup(READY, { mine: false, swipeable: false });
  assert.ok(!plain.includes("data-skip-now"));
  assert.ok(!plain.includes("data-transport"));
  assert.ok(!plain.includes("swipe-row"));
});

test("legacy songs without a singer keep the artist line clean", () => {
  const html = queueCardMarkup({ ...WAITING, singer: "" }, 0);
  assert.ok(html.includes("Neil Diamond"));
  assert.ok(!html.includes("<span class=\"sep\">"));
  assert.ok(!html.includes("who"));
});

test("singerMarkup and initials render the singer chip", () => {
  assert.equal(initials("alex"), "A");
  assert.equal(initials(""), "?");
  const mine = singerMarkup("Alex", true);
  assert.ok(mine.includes("avatar sm me"));
  assert.ok(mine.includes(">A</span>Alex</span>"));
  assert.ok(mine.includes("you-chip"));
  const other = singerMarkup("Jordan");
  assert.ok(other.includes(">J</span>Jordan</span>"));
  assert.ok(!other.includes("you-chip"));
  assert.equal(singerMarkup(""), "");
});

test("queueSummaryText reports the waiting count and minutes", () => {
  assert.equal(queueSummaryText({ queue: [] }), "");
  assert.equal(queueSummaryText({ queue: [WAITING] }), "1 song · ~3 min");
  assert.equal(queueSummaryText({ queue: [WAITING, PREPARING, READY] }), "3 songs · ~11 min");
});

test("resultState and resultRowMarkup know what is already playing or queued", () => {
  const matchNow = { ...READY };
  const matchQueue = { ...PREPARING, video_id: PREPARING.video_id };
  const fresh = { ...READY, video_id: "freshAAAAAA", title: "Wonderwall (Live)", channel: "Oasis" };

  assert.equal(resultState(matchNow, STATE), "now");
  assert.equal(resultState(matchQueue, STATE), "queued");
  assert.equal(resultState(fresh, STATE), "");

  const nowRow = resultRowMarkup(matchNow, STATE);
  assert.ok(nowRow.includes("is-set"));
  assert.ok(nowRow.includes("Now singing"));
  assert.ok(nowRow.includes("disabled"));
  assert.ok(!nowRow.includes("data-result"));

  const queuedRow = resultRowMarkup(matchQueue, STATE);
  assert.ok(queuedRow.includes("In queue"));
  assert.ok(queuedRow.includes("disabled"));

  const addable = resultRowMarkup(fresh, STATE);
  assert.ok(addable.includes('data-result="freshAAAAAA"'));
  assert.ok(addable.includes("res-add"));
  assert.ok(addable.includes("Wonderwall (Live)"));
  assert.ok(addable.includes('<span class="res-dur">4:18</span>'));
  assert.ok(addable.includes('<span class="res-channel">Oasis</span>'));
  assert.ok(!addable.includes("res-lp"));
  assert.ok(addable.includes('<span class="res-kind is-video" title="YouTube video upload">Video</span>'));
  assert.ok(!addable.includes(">Audio<"));

  const audio = resultRowMarkup({ ...fresh, kind: "song" }, STATE);
  assert.ok(audio.includes('<span class="res-kind" title="Official audio track">Audio</span>'));
  assert.ok(!audio.includes("is-video"));
  assert.ok(audio.includes('<span class="res-dur">4:18</span>'));
  assert.ok(audio.includes('<span class="res-channel">Oasis</span>'));
});

test("resultRowMarkup gives the channel its own line below the meta row", () => {
  const fresh = { ...READY, video_id: "freshAAAAAA", title: "Wonderwall (Live)", channel: "Oasis", kind: "song" };

  const row = resultRowMarkup(fresh, STATE, "line");
  assert.ok(row.includes('<span class="res-meta">'));
  assert.ok(row.includes('<span class="res-channel">Oasis</span>'));
  assert.ok(row.indexOf('class="res-meta"') < row.indexOf('class="res-channel"'));
  assert.ok(!row.includes("res-sub"));
  assert.ok(!row.includes("4:18 · Oasis"));

  const noChannel = resultRowMarkup({ ...fresh, channel: "" }, STATE, "line");
  assert.ok(!noChannel.includes("res-channel"));
});

test("resultRowMarkup renders the lyrics level pill between the kind tag and the duration", () => {
  const fresh = { ...READY, video_id: "freshAAAAAA", title: "Wonderwall (Live)", channel: "Oasis", kind: "song" };

  const word = resultRowMarkup(fresh, STATE, "word");
  assert.ok(word.includes('<span class="res-lp tier-verified" title="LRCLIB word-level timing — best for karaoke">Word sync</span>'));
  assert.ok(word.indexOf("Audio</span>") < word.indexOf("res-lp"));
  assert.ok(word.indexOf("res-lp") < word.indexOf('<span class="res-dur">4:18</span>'));
  assert.ok(word.indexOf('<span class="res-dur">') < word.indexOf('<span class="res-channel">'));

  assert.ok(resultRowMarkup(fresh, STATE, "line").includes("tier-vocal") && resultRowMarkup(fresh, STATE, "line").includes(">Synced<"));
  assert.ok(resultRowMarkup(fresh, STATE, "plain").includes("tier-plain") && resultRowMarkup(fresh, STATE, "plain").includes(">Text only<"));
  assert.ok(resultRowMarkup(fresh, STATE, "none").includes("tier-none") && resultRowMarkup(fresh, STATE, "none").includes(">No lyrics<"));
  const generated = resultRowMarkup(fresh, STATE, "generated");
  assert.ok(generated.includes('<span class="res-lp tier-generated" title="No LRCLIB record — lyrics generated from the audio after queueing">Generated lyrics</span>'));

  const checking = resultRowMarkup(fresh, STATE, "checking");
  assert.ok(checking.includes('class="res-lp tier-wait"'));
  assert.ok(checking.includes('<span class="res-lp-dot" aria-hidden="true"></span>'));
  assert.ok(checking.includes(">Checking<"));

  const unknown = resultRowMarkup(fresh, STATE, "unknown");
  assert.ok(unknown.includes("res-lp tier-wait is-unknown"));
  assert.ok(unknown.includes(">Not checked<"));
});

test("lyricsPillMarkup is empty for unknown pill states", () => {
  assert.equal(lyricsPillMarkup(""), "");
  assert.equal(lyricsPillMarkup(undefined), "");
  assert.equal(lyricsPillMarkup("bogus"), "");
});

test("resultRowMarkup escapes titles and thumbnails", () => {
  const row = resultRowMarkup(
    {
      video_id: "freshAAAAAA",
      title: "<img onerror=1>",
      channel: 'Ch "x"',
      duration_sec: 61,
      thumbnail_url: "https://i.ytimg.com/vi/x/mqdefault.jpg?a=1&b=2",
    },
    STATE,
  );
  assert.ok(row.includes("&lt;img onerror=1&gt;"));
  assert.ok(row.includes("Ch &quot;x&quot;"));
  assert.ok(row.includes("a=1&amp;b=2"));
});

test("historyChipMarkup renders a sing-again chip per played song", () => {
  const html = historyChipMarkup({
    video_id: "origAAAAAAA",
    title: "Don't Stop Me Now",
    artist: "Queen",
    thumbnail_url: "https://i.ytimg.com/vi/origAAAAAAA/mqdefault.jpg",
  });
  assert.ok(html.includes('data-sing-again="origAAAAAAA"'));
  assert.ok(html.includes("Don&#39;t Stop Me Now"));
  assert.ok(html.includes("Queen"));
  assert.ok(html.includes("again-title"));
  assert.ok(html.includes("again-go"));
});

test("recentSearchesMarkup escapes the saved queries", () => {
  const html = recentSearchesMarkup(['<b>queen</b>', "wonderwall"]);
  assert.ok(html.includes("&lt;b&gt;queen&lt;/b&gt;"));
  assert.ok(html.includes('data-search="wonderwall"'));
});

test("singerLineMarkup shows who is singing or asks for a name", () => {
  const named = singerLineMarkup("Alex");
  assert.ok(named.includes("Singing as <strong>Alex</strong>"));
  assert.ok(named.includes("avatar sm me"));
  const anonymous = singerLineMarkup("");
  assert.ok(anonymous.includes('id="sheet-name"'));
  assert.ok(!anonymous.includes("Singing as"));
});

test("videoNoticeNeeded warns for video picks until the guest ticks don't show again", () => {
  assert.equal(videoNoticeNeeded({ kind: "video" }, ""), true);
  assert.equal(videoNoticeNeeded({}, ""), true);
  assert.equal(videoNoticeNeeded({ kind: "video" }, "1"), false);
  assert.equal(videoNoticeNeeded({ kind: "song" }, ""), false);
  assert.equal(videoNoticeNeeded({ kind: "song" }, "1"), false);
});

test("needsNamePrompt asks only when no name is saved and the phone has not answered", () => {
  assert.equal(needsNamePrompt("", ""), true);
  assert.equal(needsNamePrompt("   ", ""), true);
  assert.equal(needsNamePrompt("Alex", ""), false);
  assert.equal(needsNamePrompt("", "1"), false);
  assert.equal(needsNamePrompt("Alex", "1"), false);
});

test("joinUrl builds the room link on the origin the guest is already using", () => {
  assert.equal(joinUrl("http://192.168.1.50:8765", "K7QP"), "http://192.168.1.50:8765/?room=K7QP");
  assert.equal(joinUrl("http://127.0.0.1:8816/", "K7QP"), "http://127.0.0.1:8816/?room=K7QP");
  assert.equal(joinUrl("http://host:8765", " A B "), "http://host:8765/?room=A%20B");
  assert.equal(joinUrl("", "K7QP"), "/?room=K7QP");
});

test("isYouTubeLink detects the link shapes the server parses", () => {
  for (const value of [
    "https://www.youtube.com/watch?v=origAAAAAAA",
    "youtube.com/watch?v=origAAAAAAA",
    "https://youtu.be/origAAAAAAA",
    "youtu.be/origAAAAAAA?t=12",
    "https://music.youtube.com/watch?v=origAAAAAAA",
    "https://m.youtube.com/shorts/origAAAAAAA",
    "https://www.youtube-nocookie.com/embed/origAAAAAAA",
  ]) {
    assert.equal(isYouTubeLink(value), true, value);
  }
  for (const value of [
    "",
    "wonderwall oasis",
    "https://example.com/watch?v=origAAAAAAA",
    "youtube.com",
    "https://www.youtube.com",
    "two words",
  ]) {
    assert.equal(isYouTubeLink(value), false, value);
  }
});

test("cardStatus prefers the prep sub-state while preparing", () => {
  assert.equal(cardStatus({ ...PREPARING, prep_stage: "fetch" }).label, "Downloading audio…");
  assert.equal(cardStatus({ ...PREPARING, prep_stage: "separate" }).label, "Removing vocals…");
  assert.equal(cardStatus({ ...PREPARING, prep_stage: "transcribe" }).label, "Transcribing lyrics…");
  assert.equal(cardStatus({ ...PREPARING, prep_stage: "web" }).label, "Searching lyrics online…");
  assert.equal(cardStatus({ ...PREPARING, prep_stage: "encode" }).label, "Encoding backing track…");
  assert.equal(cardStatus({ ...PREPARING }).label, "Removing vocals…"); // phase fallback
  assert.equal(cardStatus({ ...PREPARING, prep_stage: "mystery" }).label, "Removing vocals…");
  const html = nowCardMarkup({ ...PREPARING, prep_stage: "predict", progress: 88 }, { mine: false });
  assert.ok(html.includes("Refining lyrics…"));
  assert.ok(!html.includes("Removing vocals…"));
});
