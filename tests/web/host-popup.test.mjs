import test from "node:test";
import assert from "node:assert/strict";
import {
  cacheButtonLabels,
  formatCacheSize,
  LLM_REFINE_WARNING,
  lyricsSourceHtml,
  lyricsSourceView,
  REMOVER_SEARCH_WARNING,
  REMOVER_STEP_COPY,
  removerInstallView,
  removerLocationHtml,
  removerLocationView,
  removerShareView,
  removerStepView,
  themeOptionsHtml,
} from "../../singsong/web/static/js/host-popup.js";

test("themeOptionsHtml renders one radio per theme with its swatch palette", () => {
  const html = themeOptionsHtml("stage-lights");
  assert.equal((html.match(/name="theme"/g) || []).length, 5);
  assert.match(html, /value="stage-lights" checked/);
  assert.match(html, /class="theme-option is-selected" data-theme-id="stage-lights"/);
  assert.match(html, /--sw-bg:#120906;--sw-surface:#1D0F09;--sw-accent:#FFB347;--sw-text:#FFF4E6/);
  assert.match(html, /--sw-bg:#07130E;--sw-surface:#0D2118;--sw-accent:#45D68A;--sw-text:#F1F8F2/);
  assert.match(html, />Green Room</);
  assert.match(html, />Stage Lights</);
  assert.match(themeOptionsHtml("bogus"), /value="midnight" checked/);
});

test("removerInstallView hides the install panel once the remover is available or not installable", () => {
  assert.equal(removerInstallView({ available: true, installable: true }).visible, false);
  assert.equal(removerInstallView({ available: false, installable: false }).visible, false);
  assert.equal(removerInstallView(undefined).visible, false);
});

test("removerInstallView shows an idle install button when the remover can be installed", () => {
  const view = removerInstallView({ available: false, installable: true });
  assert.deepEqual(view, {
    visible: true,
    running: false,
    percent: 0,
    buttonHidden: false,
    buttonDisabled: false,
    buttonLabel: "Install vocal remover",
    hintHidden: false,
    progressHidden: true,
    stageText: "",
  });
});

test("removerInstallView reports stage and percentage while installing", () => {
  const view = removerInstallView({
    available: false,
    installable: true,
    install: { state: "installing", percent: 42, stage: "Installing packages", error: null },
  });
  assert.equal(view.running, true);
  assert.equal(view.percent, 42);
  assert.equal(view.buttonHidden, true);
  assert.equal(view.buttonDisabled, true);
  assert.equal(view.hintHidden, true);
  assert.equal(view.progressHidden, false);
  assert.equal(view.stageText, "Installing packages · 42%");
  assert.equal(
    removerInstallView({
      available: false,
      installable: true,
      install: { state: "installing", percent: 7 },
    }).stageText,
    "Installing… · 7%",
  );
});

test("removerInstallView offers a retry with the error text after a failed install", () => {
  const view = removerInstallView({
    available: false,
    installable: true,
    install: { state: "error", percent: 0, stage: "", error: "disk full" },
  });
  assert.equal(view.running, false);
  assert.equal(view.buttonLabel, "Retry install");
  assert.equal(view.hintHidden, true);
  assert.equal(view.progressHidden, false);
  assert.equal(view.stageText, "Install failed: disk full");
  assert.equal(
    removerInstallView({
      available: false,
      installable: true,
      install: { state: "error", error: null },
    }).stageText,
    "Install failed: unknown error",
  );
});

test("removerInstallView clamps bogus percentages to 0..100", () => {
  const install = (percent) =>
    removerInstallView({
      available: false,
      installable: true,
      install: { state: "installing", percent, stage: "" },
    }).percent;
  assert.equal(install(150), 100);
  assert.equal(install(-5), 0);
  assert.equal(install("nope"), 0);
  assert.equal(install(undefined), 0);
});

test("removerStepView offers the recommended install and the instrumental-search skip on a fresh install", () => {
  const view = removerStepView(
    { backing_mode: "vocal_remover", lyrics_source: "qwen_asr" },
    {
      available: false,
      reason: "Vocal remover is not installed yet.",
      installable: true,
      install: { state: "idle", percent: 0, stage: "", error: null },
      asr: { ready: false, installable: false },
      local: { available: false, reason: "Vocal remover is not installed yet." },
    },
  );
  assert.equal(view.state, "fresh");
  assert.equal(view.done, false);
  assert.equal(view.showRecommended, true);
  assert.equal(view.showCopy, true);
  assert.equal(view.showInstall, true);
  assert.equal(view.installLabel, "Install vocal remover");
  assert.equal(view.showSkip, true);
  assert.equal(view.showPlayback, false);
  assert.equal(view.showProgress, false);
  assert.equal(view.showWarning, false);
  assert.match(REMOVER_STEP_COPY, /instrumental versions of any song/);
  assert.match(REMOVER_SEARCH_WARNING, /might not find one for every song/);
});

test("removerStepView shows the download progress and stage while installing", () => {
  const view = removerStepView(
    { backing_mode: "vocal_remover" },
    {
      available: false,
      installable: true,
      install: { state: "installing", percent: 62, stage: "Downloading packages…", error: null },
      local: { available: false },
    },
  );
  assert.equal(view.state, "installing");
  assert.equal(view.running, true);
  assert.equal(view.showProgress, true);
  assert.equal(view.showInstall, false);
  assert.equal(view.showSkip, false);
  assert.equal(view.percent, 62);
  assert.equal(view.stageText, "Downloading packages… · 62%");
});

test("removerStepView ticks the step once the remover and the Qwen3-ASR speech runtime are ready", () => {
  const view = removerStepView(
    { backing_mode: "vocal_remover", lyrics_source: "qwen_asr" },
    {
      available: true,
      installable: false,
      local: { available: true },
      asr: { ready: true, installable: false },
    },
  );
  assert.equal(view.state, "installed");
  assert.equal(view.done, true);
  assert.equal(view.statusText, "Installed in the SingSong data folder.");
  assert.equal(view.showCopy, false);
  assert.equal(view.showRecommended, false);
  assert.equal(view.showInstall, false);
  assert.equal(view.showSkip, false);
});

test("removerStepView keeps the step open while the Qwen3-ASR speech model is missing", () => {
  const remover = {
    available: true,
    installable: false,
    local: { available: true },
    asr: { ready: false, installable: true },
  };
  const waiting = removerStepView(
    { backing_mode: "vocal_remover", lyrics_source: "qwen_asr" },
    remover,
  );
  assert.equal(waiting.state, "asr-missing");
  assert.equal(waiting.done, false);
  assert.equal(waiting.statusText, "The Qwen3-ASR speech model is not installed yet.");
  assert.equal(waiting.showInstall, true);
  assert.equal(waiting.installLabel, "Install speech model");
  assert.equal(waiting.showSkip, true);

  const software = removerStepView(
    { backing_mode: "vocal_remover", lyrics_source: "llm_refine" },
    remover,
  );
  assert.equal(software.state, "installed");
  assert.equal(software.done, true);
});

test("removerStepView marks instrumental search done with its disclaimer and an install button", () => {
  const view = removerStepView(
    { backing_mode: "instrumental_search" },
    { available: false, installable: true, local: { available: false } },
  );
  assert.equal(view.state, "search");
  assert.equal(view.done, true);
  assert.equal(view.showWarning, true);
  assert.equal(view.showCopy, false);
  assert.equal(view.showInstall, true);
  assert.equal(view.installLabel, "Install vocal remover");
  assert.equal(view.showSkip, false);
});

test("removerStepView accepts a configured remote server and asks for Playback otherwise", () => {
  const remote = { available: false, local: { available: false } };
  const missingView = removerStepView({ remover_location: "remote" }, remote);
  assert.equal(missingView.state, "remote-missing");
  assert.equal(missingView.done, false);
  assert.equal(missingView.showPlayback, true);
  const ready = removerStepView(
    { remover_location: "remote", remover_remote_url: "http://worker.example:8790" },
    remote,
  );
  assert.equal(ready.state, "remote");
  assert.equal(ready.done, true);
  assert.equal(ready.statusText, "Using remote processing.");
});

test("removerStepView offers Retry after a failed install and the search skip when it cannot install", () => {
  const failed = removerStepView(
    { backing_mode: "vocal_remover" },
    {
      available: false,
      installable: true,
      install: { state: "error", percent: 0, stage: "", error: "disk full" },
      local: { available: false },
    },
  );
  assert.equal(failed.state, "error");
  assert.equal(failed.errorText, "Install failed: disk full");
  assert.equal(failed.showInstall, true);
  assert.equal(failed.installLabel, "Retry install");
  assert.equal(failed.showSkip, true);

  const unavailable = removerStepView(
    { backing_mode: "vocal_remover" },
    {
      available: false,
      installable: false,
      reason: "environment missing",
      local: { available: false, reason: "environment missing" },
    },
  );
  assert.equal(unavailable.state, "unavailable");
  assert.equal(unavailable.done, false);
  assert.equal(unavailable.showInstall, false);
  assert.equal(unavailable.showSkip, true);
  assert.match(unavailable.statusText, /environment missing/);
});

test("lyricsSourceView hides the setting when Instrumental search is selected", () => {
  const view = lyricsSourceView(
    { backing_mode: "instrumental_search", lyrics_source: "llm_refine" },
    { llm: false },
  );
  assert.equal(view.visible, false);
  assert.equal(view.showLlmFields, false);
  assert.equal(view.warning, "");
});

test("lyricsSourceView treats a missing backing_mode as the Vocal remover default", () => {
  const view = lyricsSourceView({ lyrics_source: "llm_refine" }, { llm: true });
  assert.equal(view.visible, true);
  assert.equal(view.showLlmFields, true);
});

test("lyricsSourceView shows LLM fields only for llm_refine and warns without an LLM", () => {
  const refine = { backing_mode: "vocal_remover", lyrics_source: "llm_refine" };
  const quiet = { showAsr: false, asrNote: "", forceGenerated: false, webLyrics: false, asrError: false, asrRetryVisible: false };
  assert.deepEqual(lyricsSourceView(refine, { llm: true }), {
    visible: true,
    source: "llm_refine",
    showLlmFields: true,
    llmUrl: "",
    llmModel: "",
    warning: "",
    ...quiet,
  });
  assert.deepEqual(lyricsSourceView(refine, { llm: false }), {
    visible: true,
    source: "llm_refine",
    showLlmFields: true,
    llmUrl: "",
    llmModel: "",
    warning: LLM_REFINE_WARNING,
    ...quiet,
  });
  assert.deepEqual(
    lyricsSourceView({ backing_mode: "vocal_remover", lyrics_source: "raw_whisper" }, { llm: false }),
    {
      visible: true,
      source: "raw_whisper",
      showLlmFields: false,
      llmUrl: "",
      llmModel: "",
      warning: "",
      ...quiet,
    },
  );
  assert.deepEqual(
    lyricsSourceView(
      {
        backing_mode: "vocal_remover",
        lyrics_source: "llm_refine",
        llm_base_url: " http://127.0.0.1:8081/v1 ",
        llm_model: " Qwen4 ",
      },
      { llm: false },
    ),
    {
      visible: true,
      source: "llm_refine",
      showLlmFields: true,
      llmUrl: "http://127.0.0.1:8081/v1",
      llmModel: "Qwen4",
      warning: LLM_REFINE_WARNING,
      ...quiet,
    },
  );
  assert.equal(lyricsSourceView({ backing_mode: "vocal_remover" }, { llm: true }).source, "qwen_asr");
  assert.equal(
    lyricsSourceView(
      { backing_mode: "vocal_remover", force_generated_lyrics: true },
      { llm: true },
    ).forceGenerated,
    true,
  );
  assert.equal(lyricsSourceView({ backing_mode: "vocal_remover" }, { llm: true }).forceGenerated, false);
  assert.match(LLM_REFINE_WARNING, /LLM URL/);
  assert.match(LLM_REFINE_WARNING, /model name/);
  assert.doesNotMatch(LLM_REFINE_WARNING, /SINGSONG_LLM_/);
});

test("lyricsSourceView reports the Qwen3-ASR runtime state and retry action", () => {
  const qwen = { backing_mode: "vocal_remover", lyrics_source: "qwen_asr" };
  const ready = lyricsSourceView(qwen, { asr: { ready: true, installable: false } });
  assert.equal(ready.source, "qwen_asr");
  assert.equal(ready.showLlmFields, false);
  assert.equal(ready.showAsr, true);
  assert.equal(ready.asrRetryVisible, false);
  assert.equal(ready.asrNote, "");

  const missing = lyricsSourceView(qwen, { asr: { ready: false, installable: true } });
  assert.equal(missing.asrRetryVisible, false);
  assert.equal(missing.asrNote, "");

  const installing = lyricsSourceView(qwen, {
    asr: { ready: false, installable: true },
    install: { state: "installing", percent: 93, stage: "Downloading speech model (2.5 GB)…" },
  });
  assert.equal(installing.asrRetryVisible, false);
  assert.equal(installing.asrNote, "Downloading speech model (2.5 GB)… · 93%");

  const failed = lyricsSourceView(qwen, {
    asr: { ready: false, installable: true },
    install: { state: "error", percent: 40, stage: "", error: "disk full" },
  });
  assert.equal(failed.asrError, true);
  assert.equal(failed.asrRetryVisible, true);
  assert.equal(failed.asrNote, "Download failed: disk full");

  const unavailable = lyricsSourceView(qwen, {
    asr: { ready: false, installable: false },
    install: { state: "error", percent: 40, stage: "", error: "disk full" },
  });
  assert.equal(unavailable.asrRetryVisible, false);

  const hidden = lyricsSourceView({ backing_mode: "instrumental_search", lyrics_source: "qwen_asr" }, {});
  assert.equal(hidden.showAsr, false);
  assert.equal(hidden.asrNote, "");
  assert.equal(hidden.asrRetryVisible, false);
});

test("lyricsSourceHtml renders the lyrics sources and the LLM URL/model inputs", () => {
  const html = lyricsSourceHtml();
  assert.match(html, /name="lyrics-source" value="llm_refine"/);
  assert.match(html, /name="lyrics-source" value="qwen_asr"/);
  assert.match(html, /name="lyrics-source" value="raw_whisper"/);
  assert.doesNotMatch(html, /id="lyrics-source-asr"/);
  assert.doesNotMatch(html, /lyrics-source-asr-install/);
  assert.doesNotMatch(html, /Install speech model/);
  assert.doesNotMatch(html, /No LLM needed/);
  assert.match(html, /id="lyrics-source-asr-note"/);
  assert.match(html, /id="lyrics-source-asr-retry"/);
  assert.match(html, />Retry download</);
  assert.match(html, /id="lyrics-force"/);
  assert.doesNotMatch(html, /id="lyrics-force"[^>]*checked/);
  assert.match(html, /id="llm-base-url"/);
  assert.match(html, /id="llm-model"/);
  assert.match(html, /id="lyrics-source-save"/);
  assert.match(html, /id="lyrics-source-test"/);
  assert.match(html, />Test connection</);
  assert.ok(!html.includes("Vocal remover is on"));
});

test("removerLocationView is only visible for vocal remover and defaults to this PC", () => {
  const search = removerLocationView(
    { backing_mode: "instrumental_search" },
    { remote: { configured: false, url: null } },
  );
  assert.equal(search.visible, false);
  assert.equal(search.showRemoteFields, false);
  assert.equal(search.location, "local");
  assert.equal(
    removerLocationView({}, {}).visible,
    true,
    "a missing backing_mode defaults to Vocal remover",
  );
  assert.deepEqual(
    removerLocationView(
      { backing_mode: "vocal_remover" },
      { remote: { configured: false, url: null } },
    ),
    {
      visible: true,
      location: "local",
      showRemoteFields: false,
      url: "",
      token: "",
      configured: false,
    },
  );
});

test("removerLocationView shows the remote fields and server URL for remote processing", () => {
  const view = removerLocationView(
    {
      backing_mode: "vocal_remover",
      remover_location: "remote",
      remover_remote_url: " https://singsong.example.com ",
      remover_remote_token: " secret ",
    },
    { remote: { configured: true, url: "https://singsong.example.com" } },
  );
  assert.equal(view.visible, true);
  assert.equal(view.location, "remote");
  assert.equal(view.showRemoteFields, true);
  assert.equal(view.url, "https://singsong.example.com");
  assert.equal(view.token, "secret");
  assert.equal(view.configured, true);

  const unset = removerLocationView(
    { backing_mode: "vocal_remover", remover_location: "remote" },
    {},
  );
  assert.equal(unset.showRemoteFields, true);
  assert.equal(unset.configured, false);
  assert.equal(unset.url, "");
});

test("removerLocationHtml renders both processing choices and the remote server fields", () => {
  const html = removerLocationHtml();
  assert.match(html, /name="remover-location" value="local"/);
  assert.match(html, /name="remover-location" value="remote"/);
  assert.match(html, />Local processing</);
  assert.match(html, />Remote processing</);
  assert.match(html, /Request processing from remote processing server/);
  assert.match(html, /id="remover-remote-url"/);
  assert.match(html, /id="remover-remote-token"/);
  assert.match(html, /id="remover-remote-status"/);
  assert.match(html, /id="remover-remote-status-text">No server configured</);
  assert.doesNotMatch(html, /remover-remote-save|remover-remote-test/);
  assert.doesNotMatch(html, /Save server|Test connection/);
});

test("removerShareView gates the share toggle on Vocal remover and local availability", () => {
  assert.equal(removerShareView({ backing_mode: "instrumental_search" }, {}).visible, false);
  assert.equal(removerShareView({}, {}).visible, true);
  const off = removerShareView(
    { backing_mode: "vocal_remover" },
    { local: { available: true }, share: { running: false, port: 8790, url: "http://192.168.1.50:8790", error: null } },
  );
  assert.deepEqual(off, {
    visible: true,
    enabled: false,
    port: 8790,
    token: "",
    localAvailable: true,
    running: false,
    url: "http://192.168.1.50:8790",
    error: "",
    showFields: false,
    canEnable: true,
  });
  const on = removerShareView(
    {
      backing_mode: "vocal_remover",
      remover_share: true,
      remover_share_port: 9000,
      remover_share_token: " tok ",
    },
    { local: { available: true }, share: { running: true, error: null } },
  );
  assert.equal(on.enabled, true);
  assert.equal(on.port, 9000);
  assert.equal(on.token, "tok");
  assert.equal(on.running, true);
  assert.equal(on.showFields, true);
  assert.equal(on.canEnable, true);
  const unavailable = removerShareView(
    { backing_mode: "vocal_remover" },
    { local: { available: false }, share: { running: false, error: null } },
  );
  assert.equal(unavailable.localAvailable, false);
  assert.equal(unavailable.canEnable, false);
  const failed = removerShareView(
    { backing_mode: "vocal_remover", remover_share: true },
    { local: { available: true }, share: { running: false, error: "Port 8790 is already in use." } },
  );
  assert.equal(failed.error, "Port 8790 is already in use.");
  assert.equal(failed.canEnable, true);
});

test("removerLocationHtml renders the share block with port, token and firewall actions", () => {
  const html = removerLocationHtml();
  assert.match(html, />Host processing</);
  assert.match(html, /class="lyrics-llm-fields share-fields"/);
  assert.match(html, /Accept remote processing requests from other SingSong hosts on this network/);
  assert.match(html, /id="remover-share-toggle"/);
  assert.match(html, /id="remover-share-port"/);
  assert.match(html, /id="remover-share-token"/);
  assert.match(html, /id="remover-share-firewall"/);
  assert.match(html, />Open firewall for this port</);
  assert.match(html, /id="remover-share-firewall-status"/);
  assert.match(html, /class="status-pill" id="remover-share-status" data-state="idle"/);
  assert.match(html, /id="remover-share-status-text"/);
  assert.doesNotMatch(html, /remover-share-save|Save share settings/);
});

test("formatCacheSize renders byte sizes with one decimal below 100", () => {
  assert.equal(formatCacheSize(0), "0 B");
  assert.equal(formatCacheSize(undefined), "0 B");
  assert.equal(formatCacheSize(1023), "1023 B");
  assert.equal(formatCacheSize(1024), "1 KB");
  assert.equal(formatCacheSize(1536), "1.5 KB");
  assert.equal(formatCacheSize(69632), "68 KB");
  assert.equal(formatCacheSize(12345678), "11.8 MB");
  assert.equal(formatCacheSize(5 * 1024 ** 3), "5 GB");
});

test("cacheButtonLabels names both caches with their sizes", () => {
  assert.deepEqual(cacheButtonLabels({ audio: 12 * 1024 * 1024, prep: 68 * 1024 }), {
    audio: "Clear audio cache - 12 MB",
    prep: "Clear processing cache - 68 KB",
  });
  assert.deepEqual(cacheButtonLabels(undefined), {
    audio: "Clear audio cache - 0 B",
    prep: "Clear processing cache - 0 B",
  });
});


test("lyricsSourceView reports the web lyrics setting and renders its checkbox", () => {
  assert.equal(
    lyricsSourceView({ backing_mode: "vocal_remover", web_lyrics: true }, { llm: true }).webLyrics,
    true,
  );
  assert.equal(
    lyricsSourceView({ backing_mode: "vocal_remover" }, { llm: true }).webLyrics,
    false,
  );
  assert.match(lyricsSourceHtml(), /id="lyrics-web"/);
});
