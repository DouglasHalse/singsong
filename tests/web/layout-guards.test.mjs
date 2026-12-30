import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Layout regression guards for the responsive host sidebar, queue rail and TV display.
// They assert the CSS rules that keep every widget visible across sizes and aspect ratios
// stay in place (see the layout matrix in the PR that introduced them).
const appCss = readFileSync("singsong/web/static/app.css", "utf8");
const displayCss = readFileSync("cast/receiver/display.css", "utf8");
const displayHtml = readFileSync("singsong/web/display.html", "utf8");
const receiverHtml = readFileSync("cast/receiver/index.html", "utf8");
const displayJs = readFileSync("singsong/web/static/js/display.js", "utf8");
const displayCoreJs = readFileSync("cast/receiver/display-core.js", "utf8");
const popupJs = readFileSync("singsong/web/static/js/host-popup.js", "utf8");
const hostJs = readFileSync("singsong/web/static/js/host.js", "utf8");

function block(css, selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = new RegExp(`(?:^|\\n)${escaped} \\{([^}]*)\\}`).exec(css);
  assert.ok(match, `missing rule ${selector}`);
  return match[0];
}

test("host sidebar scales with viewport height and scrolls instead of clipping", () => {
  const side = block(appCss, ".side");
  assert.match(side, /min-width: 0/);
  assert.match(side, /overflow-y: auto/);
  assert.match(side, /clamp\([^)]*vh/);
  assert.match(block(appCss, ".now-title"), /overflow-wrap: anywhere/);
  assert.match(block(appCss, ".now-card .badge"), /white-space: normal/);
  assert.match(block(appCss, ".now-card .backing"), /flex-wrap: wrap/);
  assert.match(block(appCss, ".join-qr"), /min\([^)]*vh/);
  assert.match(appCss, /@media \(max-height: 680px\)/);
});

test("queue rail keeps readable card widths and scrolls horizontally", () => {
  const rail = block(appCss, ".queue-rail");
  assert.match(rail, /overflow-x: auto/);
  assert.match(rail, /min-height: clamp/);
  assert.match(block(appCss, ".q-card"), /min-width: clamp\(/);
  assert.match(block(appCss, ".host-shell"), /grid-template-rows: 68px minmax\(0, 1fr\) auto/);
});

test("narrow host layouts stack the sidebar row and keep header actions in view", () => {
  assert.match(appCss, /@media \(max-width: 900px\)/);
  assert.match(appCss, /\.host-shell \.side \{[^}]*flex-direction: row/s);
  assert.match(appCss, /\.host-shell \.side \.now-card \{[^}]*width: auto/s);
  assert.match(appCss, /@media \(max-width: 700px\)/);
  assert.match(block(appCss, ".update-card"), /width: min\(380px, calc\(100vw - 32px\)\)/);
});

test("host right panel and join QR stay visible while a song is preparing", () => {
  assert.match(block(appCss, ".host-shell:not(.has-side)"), /grid-template-columns: minmax\(0, 1fr\)/);
  assert.match(appCss, /\.host-shell:not\(\.has-side\) \.side \{ display: none; \}/);
  assert.doesNotMatch(appCss, /\.host-shell:not\(\.is-playing\)/);
  assert.match(hostJs, /const sideVisible = mode !== "lobby";/);
  assert.match(hostJs, /classList\.toggle\("has-side", sideVisible\)/);
  assert.match(hostJs, /renderJoinCard\(now, sideVisible\);/);
});

test("TV display fills the viewport and never relies on :has for placeholder padding", () => {
  const shell = block(displayCss, ".display-shell");
  assert.match(shell, /grid-template-columns: minmax\(0, 1fr\)/);
  assert.match(block(displayCss, ".disp-queue"), /overflow-x: auto/);
  assert.match(block(displayCss, ".disp-q-card"), /min-width: clamp\(/);
  assert.match(displayCss, /\.display-status \{ padding: 40px/);
  assert.doesNotMatch(displayCss, /\.display-missing\s*\{/);
  assert.match(displayHtml, /class="display-status"/);
  assert.match(receiverHtml, /class="display-status"/);
  assert.match(displayCoreJs, /classList\.remove\("display-missing"\)/);
  assert.match(displayJs, /class="display-status">Could not load/);
});

test("TV display preparing screen has a determinate progress bar like the host", () => {
  assert.match(block(displayCss, ".disp-bar"), /height: 4px/);
  assert.match(block(displayCss, ".disp-bar"), /overflow: hidden/);
  const fill = block(displayCss, ".disp-bar-fill");
  assert.match(fill, /width: 0%/);
  assert.match(fill, /transition: width 0\.35s/);
  assert.match(displayCoreJs, /class="disp-bar" role="progressbar"/);
  assert.match(displayCoreJs, /class="disp-bar-fill"/);
  assert.match(block(displayCss, ".disp-prep-main"), /display: flex/);
  assert.match(block(displayCss, ".disp-prep-main"), /flex: 1 1 0/);
  assert.match(displayCoreJs, /class="disp-center disp-prep-main"/);
});

test("TV display shows the join QR rail beside the lyrics and stacks it on narrow screens", () => {
  assert.match(block(displayCss, ".disp-player-body"), /display: flex/);
  const card = block(displayCss, ".disp-join-card");
  assert.match(card, /width: clamp\(180px, min\(17vw, 31vh\), 340px\)/);
  assert.match(block(displayCss, ".disp-join-copy .disp-eyebrow"), /clamp\([^)]*vh/);
  assert.match(
    displayCss,
    /@media \(max-width: 900px\)[\s\S]*?\.disp-join-card \{[^}]*flex-direction: row/,
  );
  assert.match(displayCss, /\.disp-join-qr svg \{ display: block; width: 100%; height: auto/);
});

test("share Port input uses the styled number field at a compact width", () => {
  assert.match(appCss, /input\[type="number"\],\r?\nselect \{/);
  assert.match(appCss, /input\[type="number"\]::-webkit-inner-spin-button/);
  assert.match(
    block(appCss, ".remover-share .lyrics-llm-fields"),
    /grid-template-columns: minmax\(96px, 132px\) minmax\(0, 1fr\)/,
  );
  assert.match(popupJs, /class="lyrics-llm-fields share-fields"/);
});

test("Vocal remover description no longer ends with the timing note", () => {
  assert.match(popupJs, /Generate the instrumental from the song's own audio/);
  assert.ok(!popupJs.includes("Takes a little longer"));
});

test("header mounts the remote-processing pill immediately left of the mic status pill", () => {
  const actions = /<div class="top-actions">([\s\S]*?)<\/div>/.exec(hostJs);
  assert.ok(actions, "missing .top-actions header markup");
  const inner = actions[1];
  const remoteAt = inner.indexOf('id="remote-pill"');
  const micAt = inner.indexOf('id="mic-pill"');
  assert.ok(remoteAt >= 0, "remote pill missing from the header actions");
  assert.ok(micAt > remoteAt, "remote pill must sit left of the mic pill");
  assert.match(
    inner,
    /<button class="remote-pill" id="remote-pill" type="button" hidden><\/button>\s*<button class="mic-pill off" id="mic-pill"/,
  );
  assert.match(hostJs, /import \{ mountRemoteStatusPill \} from "\.\/remote-status-pill\.js"/);
  assert.match(
    hostJs,
    /mountRemoteStatusPill\(\$\("#remote-pill"\), \{\s*onActivate: \(\) => popup\.open\("setup", \{ reveal: "#remover-location" \}\),\s*\}\)/,
  );
  assert.match(hostJs, /onRemoteStateChange: \(state\) => remotePill\?\.update\(state\)/);
  // The pill is seeded from the same /api/setup hook the Setup status pill uses, not a poller.
  assert.match(hostJs, /void popup\.loadSetup\(\);/);
  assert.doesNotMatch(hostJs, /setInterval\([^)]*remote/i);
});

test("Settings popup uses a sidebar category rail that collapses to a top bar on narrow windows", () => {
  assert.match(block(appCss, ".popup"), /grid-template-columns: 216px minmax\(0, 1fr\)/);
  assert.match(block(appCss, ".settings-nav"), /flex-direction: column/);
  assert.match(block(appCss, ".settings-nav"), /border-right: 1px solid var\(--ss-line\)/);
  assert.match(block(appCss, ".nav-item"), /text-align: left/);
  assert.match(appCss, /@media \(max-width: 760px\)[\s\S]*?\.settings-nav \{[\s\S]*?flex-direction: row/);
  for (const tab of ["get-started", "playback", "microphones", "guests", "display", "appearance", "app"]) {
    assert.match(popupJs, new RegExp(`navItem\\("${tab}"`));
  }
});

test("the update popup and the Settings dialog sit on solid dark panels", () => {
  const updateCard = block(appCss, ".update-card");
  assert.match(
    updateCard,
    /linear-gradient\(var\(--ss-glass-strong\), var\(--ss-glass-strong\)\),\s+var\(--ss-bg\)/,
  );
  assert.doesNotMatch(updateCard, /backdrop-filter:/);
  assert.match(block(appCss, ".popup"), /var\(--ss-panel\)/);
  assert.match(appCss, /--ss-panel: rgba\(9, 11, 15, 0\.88\);/);
});

test("the host search dialogs sit on opaque panels above the host surfaces", () => {
  const dialog = block(appCss, ".search-dialog");
  assert.match(dialog, /var\(--ss-panel\)/);
  assert.doesNotMatch(dialog, /backdrop-filter:/);
  assert.match(block(appCss, ".search-backdrop"), /z-index: 41/);
  assert.match(block(appCss, ".add-backdrop"), /z-index: 42/);
  assert.match(block(appCss, ".rail-search"), /margin-left: auto/);
  assert.match(hostJs, /import \{ mountHostSearch \} from "\.\/host-search\.js"/);
  assert.match(hostJs, /const hostSearch = mountHostSearch\(\$\("#host-search"\), \{/);
  assert.match(hostJs, /if \(event\.target\.closest\("\[data-open-search\]"\)\)/);
  assert.match(hostJs, /hostSearch\.sync\(\);/);
});

test("host header uses Back, Play/Pause and Skip forward transport buttons instead of text Pause/Skip", () => {
  assert.doesNotMatch(hostJs, /id="host-pause"/);
  assert.match(hostJs, /import \{[^}]*transportMarkup[^}]*\} from "\.\/host-view\.js"/);
  assert.match(hostJs, /\$\{transportMarkup\(\)\}/);
  assert.match(hostJs, /const RESTART_WINDOW_SEC = 3;/);
  assert.match(hostJs, /\/api\/host\/previous\?room=/);
  const transport = block(appCss, ".transport");
  assert.match(transport, /border-radius: var\(--ss-radius-pill\)/);
  assert.match(appCss, /\.transport-btn\[data-playing="true"\] \.tp-play \{ display: none; \}/);
  assert.match(appCss, /\.transport-btn\[data-playing="true"\] \.tp-pause \{ display: block; \}/);
});

test("the phone's Now singing card carries the host's Back, Play/Pause and Skip transport buttons", () => {
  const guestViewJs = readFileSync("singsong/web/static/js/guest-view.js", "utf8");
  const guestJs = readFileSync("singsong/web/static/js/guest.js", "utf8");
  const transport = block(appCss, ".g-transport");
  assert.match(transport, /grid-column: 1 \/ -1/);
  assert.match(transport, /justify-self: center/);
  assert.match(block(appCss, ".g-transport .transport-btn"), /width: 40px; height: 40px/);
  assert.match(guestViewJs, /function transportRowMarkup\(playing\)/);
  assert.match(guestViewJs, /const controls = status\.ready && swipeable;/);
  assert.match(guestViewJs, /data-transport="back"/);
  assert.match(guestViewJs, /data-transport="toggle"/);
  assert.match(guestViewJs, /data-transport="skip"/);
  assert.match(guestJs, /\/api\/queue\/transport/);
  assert.match(guestJs, /function controlPlayback\(action\)/);
  assert.match(guestJs, /closest\("\.swipe-action"\) \|\| event\.target\.closest\("\.g-transport"\)/);
  assert.match(hostJs, /handleTransport\(data\.transport\)/);
  assert.match(hostJs, /\/api\/host\/transport\/ack\?room=/);
  assert.match(hostJs, /player\.setPlaying\(playing\)/);
});

test("equalizers stop animating while the host has the song paused", () => {
  assert.match(hostJs, /function syncNowCardPlayback\(playing\)/);
  assert.match(hostJs, /label\.textContent !== text/);
  assert.match(appCss, /\.eq\.is-paused i,\s*\n\.now-card\[data-playing="false"\] \.eq i \{ animation-play-state: paused; \}/);
  assert.match(appCss, /\.now-card\[data-playing="false"\] \.eq \{ opacity: 0\.45; \}/);
  assert.match(appCss, /\.live-meta\.paused \.live-dot \{ background: var\(--ss-muted\); box-shadow: none; \}/);
});

test("the phone page drops the Now singing header and covers itself with Reconnecting when not live", () => {
  const guestJs = readFileSync("singsong/web/static/js/guest.js", "utf8");
  const guestHtml = readFileSync("singsong/web/index.html", "utf8");
  const guestViewJs = readFileSync("singsong/web/static/js/guest-view.js", "utf8");
  const overlay = block(appCss, ".reconnect-overlay");
  assert.match(overlay, /position: fixed/);
  assert.match(overlay, /inset: 0/);
  assert.match(overlay, /z-index: 45/);
  assert.match(appCss, /\.reconnect-overlay\[hidden\] \{ display: none; \}/);
  assert.match(block(appCss, ".reconnect-ring"), /animation: signin-spin/);
  assert.match(appCss, /\.guest-overlay,\s*\n\s*\.reconnect-overlay,\s*\n\s*\.reconnect-ring,/);
  assert.match(
    guestHtml,
    /<div class="reconnect-overlay" id="reconnect-overlay" role="status" aria-live="polite" hidden>\s*<span class="reconnect-ring" aria-hidden="true"><\/span>\s*<span>Reconnecting…<\/span>\s*<\/div>/,
  );
  assert.ok(!guestHtml.includes("live-meta"));
  assert.ok(!guestHtml.includes("<h2>Now singing</h2>"));
  assert.ok(!guestJs.includes("syncNowLive"));
  assert.match(guestJs, /function setLive\(live\)/);
  assert.match(guestJs, /source\.addEventListener\("open"/);
  assert.match(guestJs, /source\.addEventListener\("error"/);
  assert.match(guestJs, /setLive\(false\);/);
  assert.match(guestJs, /setLive\(true\);/);
  assert.ok(!guestViewJs.includes("g-tier"));
  assert.ok(!guestViewJs.includes("g-prog"));
  assert.ok(!guestViewJs.includes("progressRowMarkup"));
  assert.ok(!guestJs.includes("patchProgress"));
  assert.ok(!appCss.includes(".g-tier"));
  assert.ok(!appCss.includes(".g-prog"));
});

test("host lyrics timeline keeps its hairline rail, tick emphasis and hover preview", () => {
  assert.match(hostJs, /import \{[^}]*timelineMarkup[^}]*\} from "\.\/host-view\.js"/);
  assert.match(hostJs, /import \{ mountHostTimeline \} from "\.\/host-timeline\.js"/);
  assert.match(hostJs, /mountHostTimeline\(\$\("#stage"\), \{/);
  assert.match(hostJs, /\$\{timelineMarkup\(now\)\}/);
  assert.match(hostJs, /renderStage\(mode, now\);\s*\n?\s*timeline\.refresh\(\);/);
  const rail = block(appCss, ".tl-rail");
  assert.match(rail, /align-self: stretch/);
  assert.match(rail, /margin-top: calc\(-1 \* clamp\(18px, 2\.8vh, 30px\)\)/);
  const bar = block(appCss, ".tl-bar");
  assert.match(bar, /height: 30px/);
  assert.match(bar, /touch-action: none/);
  assert.match(block(appCss, ".tl-tick"), /height: 9px/);
  assert.match(appCss, /\.tl-tick\.cur \{ background: var\(--ss-accent\); height: 12px; \}/);
  assert.match(appCss, /\.tl\.is-hot \.tl-tick\.near \{ height: 15px; \}/);
  assert.match(appCss, /\.tl\.is-hot \.tl-card,\s*\r?\n\.tl\.is-drag \.tl-card \{ opacity: 1; \}/);
  assert.match(block(appCss, ".tl-card"), /pointer-events: none/);
  assert.match(block(appCss, ".tl-knob"), /opacity: 0/);
});

test("TV display carries the passive lyrics timeline under the lyrics", () => {
  const displayCss = readFileSync("cast/receiver/display.css", "utf8");
  assert.match(displayCss, /\.disp-lyrics-col \{[\s\S]*?flex-direction: column/);
  const rail = block(displayCss, ".disp-timeline");
  assert.match(rail, /flex: none/);
  assert.match(rail, /height: clamp\(22px, 2\.8vh, 34px\)/);
  assert.match(
    displayCss,
    /\.disp-timeline \.tl-tick\.on \{ background: color-mix\(in srgb, var\(--ss-accent\) 50%, transparent\); \}/,
  );
  assert.match(displayCss, /\.disp-timeline \.tl-tick\.cur \{ background: var\(--ss-accent\);/);
  assert.match(displayCoreJs, /export function timelineMarkup\(snapshot, positionSec = 0\)/);
  assert.match(displayCoreJs, /export function timelineTicks\(snapshot\)/);
  assert.match(displayCoreJs, /<div class="disp-lyrics-col">/);
  assert.match(displayCoreJs, /\$\{timelineMarkup\(snapshot, positionSec\)\}/);
  assert.match(displayCoreJs, /bindTimeline\(\);/);
  assert.match(displayCoreJs, /paintTimeline\(snapshot, hostNowMs\)/);
});

test("long titles and artist lines keep one peek-scrolling line on the host and the display", () => {
  for (const css of [appCss, displayCss]) {
    const line = block(css, ".peek-line");
    assert.match(line, /overflow: hidden/);
    assert.match(line, /white-space: nowrap/);
    assert.match(line, /text-overflow: clip/);
    assert.match(line, /max-width: 100%/);
    assert.match(
      css,
      /\.peek-line\.is-scrolling \{[\s\S]*?mask-image: linear-gradient\(to right, transparent 0, #000 30px, #000 calc\(100% - 30px\), transparent 100%\)/,
    );
    assert.match(css, /\.peek-line\.is-scrolling > \.peek-text \{[^}]*animation: peek-scroll var\(--peek-duration, 9s\)/);
    assert.match(
      css,
      /@keyframes peek-scroll \{\s*0%, 12% \{ transform: translateX\(0\); \}\s*88%, 100% \{ transform: translateX\(calc\(-1 \* var\(--peek-distance, 0px\)\)\); \}/,
    );
    assert.match(
      css,
      /prefers-reduced-motion: reduce[\s\S]*\.peek-line\.is-scrolling > \.peek-text \{[\s\S]*?text-overflow: ellipsis/,
    );
  }
  assert.doesNotMatch(block(appCss, ".prep-title"), /max-width: 20ch/);
  assert.doesNotMatch(block(appCss, ".prep-title"), /text-wrap: balance/);
  assert.doesNotMatch(block(appCss, ".track"), /text-overflow: ellipsis/);
  assert.match(block(displayCss, ".disp-center h1.peek-line"), /max-width: 100%/);
  assert.match(block(displayCss, ".disp-meta-main"), /flex-wrap: nowrap/);
  assert.doesNotMatch(block(displayCss, ".disp-track"), /text-overflow: ellipsis/);
  assert.match(hostJs, /class="prep-title peek-line"><span class="peek-text">/);
  assert.match(hostJs, /class="prep-artist peek-line"><span class="peek-text">/);
  assert.match(hostJs, /setupPeekLines\(\$\("#stage"\)\)/);
  assert.match(hostJs, /setupPeekLines\(head\)/);
  assert.match(displayCoreJs, /<h1 class="peek-line"><span class="peek-text">/);
  assert.match(displayCoreJs, /class="disp-sub peek-line"><span class="peek-text">/);
  assert.match(displayCoreJs, /class="disp-track peek-line"><span class="peek-text">/);
  assert.match(displayCoreJs, /setupPeekLines\(root\)/);
  assert.match(displayJs, /setupPeekLines\(app\)/);
});

test("the host audio mix opens from a header Mix pill with Master, Song and one fader per microphone", () => {
  assert.match(
    hostJs,
    /<span class="mix-wrap" id="mix-wrap">\s*<button class="mix-pill" id="mix-pill" type="button" aria-haspopup="dialog" aria-controls="mix-pop" aria-expanded="false">Mix<\/button>\s*<div class="mix-pop" id="mix-pop" role="dialog" aria-label="Audio mix" hidden><\/div>\s*<\/span>/,
  );
  assert.match(hostJs, /import \{ AudioMix \} from "\.\/mix\.js";/);
  assert.match(hostJs, /import \{[^}]*mixPanelMarkup[^}]*\} from "\.\/host-view\.js";/);
  assert.match(hostJs, /const mix = new AudioMix\(\{ onChange: applyMix \}\);/);
  assert.match(hostJs, /\$\("#mix-pop"\)\.addEventListener\("input"/);
  assert.match(hostJs, /function mixMicCount\(\)/);
  assert.match(hostJs, /\$\("#mix-pop"\)\.innerHTML = mixPanelMarkup\(mix\.levels, count\);/);
  assert.match(hostJs, /function setMixPop\(open\)/);
  assert.match(hostJs, /!event\.target\.closest\?\.\("#mix-wrap"\)\) setMixPop\(false\);/);
  assert.match(hostJs, /player\.setVolume\(mix\.songGain\(\)\);/);
  assert.match(hostJs, /popup\.setMicLevels\(mix\.micGains\(\)\);/);
  const wrap = block(appCss, ".mix-wrap");
  assert.match(wrap, /position: relative/);
  const pop = block(appCss, ".mix-pop");
  assert.match(pop, /position: absolute/);
  assert.match(pop, /top: calc\(100% \+ 8px\)/);
  assert.match(pop, /right: 0/);
  assert.match(pop, /z-index: 30/);
  assert.match(pop, /width: min\(300px, calc\(100vw - 32px\)\)/);
  assert.match(pop, /linear-gradient\(var\(--ss-glass-strong\), var\(--ss-glass-strong\)\),\s+var\(--ss-bg\)/);
  assert.doesNotMatch(pop, /backdrop-filter:/);
  assert.match(block(appCss, ".mix-row"), /grid-template-columns: 56px minmax\(0, 1fr\) 40px/);
  assert.match(block(appCss, '.mix-row input[type="range"]'), /accent-color: var\(--ss-accent\)/);
  assert.match(appCss, /\.host-shell \.mix-pill,[\s\S]*?padding: 9px 11px; font-size: 0\.8rem/);
  assert.match(appCss, /\.host-shell \.mix-pill,[\s\S]*?padding: 8px 9px; font-size: 0\.76rem/);
});
