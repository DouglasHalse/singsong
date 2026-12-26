# Changelog

## [0.1.7]

- Fixed the lyrics view being blank until the first line started (host, `/display`, Cast): runtime-sized top/bottom spacers were measured before their height reached flex layout, shifting the whole track below the viewport until a line became active. The scrolling track now positions directly from stable line offsets with no spacers, so upcoming lines are visible immediately during long intros.
- Instrumental search now runs ten query variants per song instead of four (artist + title instrumental/karaoke/instrumental version/minus one, quoted exact artist + title, and title-only instrumental/karaoke/backing track/minus one/off vocal), eight results each instead of six, de-duplicated, bounded by a 45 s search budget (15 s per query) so prep cannot hang on YouTube search.
- Candidate matching (`singsong/instrumental.py`) normalizes title, artist and credits before comparing: case, punctuation, Unicode folding, apostrophes, `feat.`/`ft.`/`featuring`/`with` credits and `Official Video/Audio` noise are folded away while meaningful parentheticals ("Snow (Hey Oh)") stay required title words. Every significant title word is still required, whole tokens now instead of substrings.
- Artist identity is scored and conflicts reject a candidate: a foreign artist named in the title credit ("Simple Plan • Welcome To My Life", "Faber Drive - Tongue Tied", "Die Krupps - Crossfire"), a Topic/VEVO channel of another artist, a description whose `Artist:` field names someone else (vocal reuploads such as "Tongue Tied FABER DRIVE Karaoke"), or a verified channel of another artist when the title names no requested artist are rejected. Anonymous karaoke channels without the artist in the title still pass, collaborators ("Porter Robinson & Madeon") and one-letter misspellings ("Caesers" for Caesars) are tolerated, and title/channel/description artist matches add to the score.
- Version qualifiers are handled deliberately instead of rejecting every "remix": a plain song rejects candidates carrying a version it did not ask for ("(Roosevelt Remix) Instrumental", "(Live) [Instrumental]", "(Acoustic Version) Instrumental", "(Radio Edit)"), neutral "(Original Mix)"/"(Instrumental Mix)" blocks pass, and a remix song ("Flame (Roosevelt Remix)", "From Nowhere (Baardsen Remix)") requires the full remix title and accepts its genuine instrumental. Partial stems and non-song uploads are rejected more broadly (drums backing, drumless, vocals backing, isolated vocals, acapella, tribute, type beat, piano karaoke).
- Recording search fixtures: `tests/fixtures/instrumental_search/` stores the recorded YouTube search metadata (queries, titles, channels, durations, view counts, descriptions; no audio) for the 37-song testset plus Grouplove "Welcome To Your Life" and Caesars "Jerk It Out", with manual review labels; `tests/test_instrumental_search.py` ranks them offline and deterministically. On those recordings the wrong/vocal candidates in the six-candidate shortlist drop from 45 to 23, songs whose shortlist holds only genuine right-song candidates rise from 18 to 26 of 39 (testset positives 4/11 to 7/11), negatives (no genuine instrumental) with a clean shortlist rise from 14/27 to 19/27, wrong/vocal candidates admitted at any rank drop from 58 to 32, and every verified positive candidate stays in the top six (12/12). The remix fix also surfaces five genuine Baardsen Remix instrumentals/karaoke for "From Nowhere".
- Prep cache version bumped to 8 (0.1.6 used 7) so cached candidate choices are recomputed.

## [0.1.6]

- Instrumental candidates are now verified on their audio, not only by title and auto-captions: after the caption prefilter, the candidate's audio is transcribed locally with Whisper `tiny` (`faster-whisper`, CPU, `int8`, no API key) and matched against the song's own lyric lines. A candidate whose transcript sings many lyric words in sequence (>= 8 distinct content words or >= 4 lyric bigrams) is rejected as a vocal upload; Whisper's stock filler over instrumental music ("thank you for watching", "the end of the video", repeated filler lines) matches almost none of the lyrics and still passes. Tested against 21 clips: the vocal uploads `XOB0r6n_rEg`, `MKYEYKYWRaM` and the official vocal video `w869Avr_fXI` (no auto-captions, so the caption gate alone would have admitted it) are rejected; `6P83Ignwdck` and the ten testset instrumentals with a lyrics source are accepted. Instrumental playback now needs both the verified alignment from 0.1.5 and this clean vocal check.
- Vocal check failures fail safe: if the model is not cached and cannot be downloaded, the runtime is missing, decoding fails or the check exceeds its timeout (180 s per candidate), the candidate is treated as unverified and the original video plays with synced lyrics instead of trusting the title. A candidate rejected by the audio check does not consume an alignment attempt.
- Vocal check results (verdict, word count, matched lyric words and bigrams, detector id) are cached per candidate video + detector version under `vocal_cache/` and keyed on the song's lyric lines, so the audio is not transcribed again for the same song and a lyrics change invalidates the entry. The model (~78 MB, MIT) is downloaded once from Hugging Face into `models/` under the data root; an already-cached model loads without touching the network.
- Prep cache version bumped to 7 (0.1.5 used 6) so cached outcomes from versions without the audio vocal check are re-prepared; `audio_cache/`, `vocal_cache/` and `models/` are untouched by the bump.
- Package changes: `faster-whisper>=1.2` added (CTranslate2, PyAV, tokenizers, huggingface_hub); the PyInstaller sidecar collects those packages and excludes `onnxruntime` (only faster-whisper's unused VAD filter needs it), `av` (PyAV's FFmpeg libs; the bundled ffmpeg decodes candidate audio) and `hf_xet` (Hugging Face falls back to plain HTTPS downloads).
- Synced lyrics now render as a vertically scrolling track: every lyric line uses the same font size, weight and wrapping whether it is upcoming, current or past, so lines no longer reflow/re-wrap when they become active. The active line stays at a fixed focal position, the track glides up smoothly (~500 ms) as lines advance, past lines fade out above and several upcoming lines stay readable below. Host, `/display` and the Cast receiver share the layout; word/syllable token highlighting and plain/no-lyrics views are preserved.
- The host now hides the YouTube video preview entirely (`App` audio-only): the IFrame player remains mounted offscreen at a real box size so playback and the API continue to work, while the stage is dedicated to the scrolling lyrics and the sidebar shows only the now-playing card.

## [0.1.5]

- Guest phone page now keeps a single SSE connection tied to page visibility: it closes on `pagehide`/hidden and reconnects on `pageshow`/visible, so reopened or backgrounded tabs no longer pile up EventSource connections and stall new searches. Search UI state (button/status/in-flight request) is reset when the page resumes.
- Guest search now aborts after 15 s with a visible "Search timed out — try again" message instead of leaving the button stuck; the server bounds yt-dlp searches at 20 s (504 timeout) and caches identical queries for 45 s.
- SSE keep-alive interval tightened to 5 s so disconnected guest streams are dropped sooner.
- Static assets are served under a versioned URL (`/static/<version>/...`), HTML pages are `Cache-Control: no-store` with versioned asset links, the guest QR URL carries `&v=<version>`, and Chrome launches `/host`/`/start` with `?v=<version>`. Packaged files have an epoch mtime that made browsers cache pre-0.1.5 JS (line-level lyrics / old guest page) for years; versioned URLs force fresh assets after each update.
- Instrumental playback is safe by default: `Playback.INSTRUMENTAL` is selected only when the alignment is verified (score >= 10 and duration delta <= 12 s). Moderate/low-score or otherwise unverified candidates fall back to the original vocal video with synced lyrics and no shift; the unverified candidate id is cleared so it can never be the played video.
- The `instrumental_unverified` tier is now labelled **Original vocals · instrumental unverified** on the host, guest page, `/display` and Cast, and no longer claims instrumental playback. A saved state left by an older version with unverified instrumental playback is downgraded to the original on load.
- Host now-card and player header show the active backing source (`Backing: original video` / `Backing: instrumental`); while a verified instrumental plays, a **Use original** button calls `POST /api/host/fallback` to switch to the original video (lyrics stay synced, shift cleared, pause/resume and playback reporting unchanged).
- Prep cache version bumped to 6 (0.1.4 used 5) so cached outcomes that chose an unverified instrumental are re-prepared; `audio_cache/` is untouched.

## [0.1.4]

- Audio alignment sanity: offsets larger than the plausible lead/trim window (capped at 30 s and leaving at least 80% overlap of the shorter file) are rejected, so a spurious MFCC peak like the -232.5 s match on *Beneath the Mask* is skipped and the next candidate or original-vocals fallback is used. Prep cache version bumped to 5.

## [0.1.3]

- Instrumental candidate selection: candidates must include every significant song-title word, partial-stem uploads (`bass backing track`, `guitar only`, etc.) are rejected, and higher-view uploads get a popularity prior so credible instrumentals outrank low-view uploads.
- Candidates whose YouTube auto-generated captions transcribe sung lyrics are skipped before audio alignment; a vocal upload titled "instrumental" (e.g. a reuploaded vocal mix) can no longer be selected as the backing track.
- Prep cache version bumped to 4 so cached songs are re-prepared with the stricter instrumental selection.

- Word/syllable-level lyric highlighting on the host and `/display`: when the lyrics source carries word timing, the current line renders token by token with past, active and upcoming words; songs without word timing keep the existing line-level highlight and markup.
- LRCLIB `lyricsfile` YAML is now parsed (PyYAML dependency): `lines[]` and `words[]` supply word timing when `hasWordSync` is set, with YAML 1.1 bare tokens such as `no`/`on`/`12:30` kept as lyric text and words validated (monotonic starts inside the line, non-empty text) before use; invalid words fall back to the line.
- Better Lyrics TTML keeps `<span begin end>` word tokens (`itunes:timing="Word"`); line-only TTML output is unchanged, nested background-vocal spans are flattened, and untimed/malformed spans degrade to plain text.
- Lyrics source selection: a word-timed LRCLIB record (or a word-timed Better Lyrics document) wins over a line-timed hit only when the record matches artist/title and is within 3 seconds of the video duration; a line-only `/api/get` hit gets one strict search probe for a same-duration word-timed alternate, and unrelated radio/live edits are never used for word timing.
- Cast display remains line-synced: Cast snapshots strip `words` before sending (measured snapshot growth with words: 11–63 KB vs 4–12 KB stripped), while `/display` and the host use word highlighting.
- Prep cache version bumped to invalidate cached songs for the new word timing and instrumental validation; `audio_cache/` is untouched. Sidecar spec collects `yaml`.

## [0.1.2]

- YouTube metadata parsing now strips channel decorations (`Official`, `Official Artist Channel`, `VEVO`, `- Topic`, `Ch. …`, `hololive`) and detects reversed `Song - Artist` video titles from the channel name; noisy or swapped artist/title values on saved queue items are normalized again on the server before any lyrics provider call.
- LRCLIB lookup falls back from `/api/get` and strict two-field search to `q=` word search, title-only search, and swapped artist/title variants; candidates are ranked by artist/title token similarity and duration closeness, and live, acoustic, cover, radio-edit and far-duration records are rejected.
- Better Lyrics requests send the album (`al`) when known (album candidates come from the matched LRCLIB records or the iTunes Search API); 401/404/422/429 responses are treated as cache misses and fall through to LRCLIB, and a reliable LRCLIB match wins over a guessed-album Better Lyrics hit.
- Lyrics provider outcomes (status, cache miss/hit, lookup strategy, source) are now written to `server.log`.
- Prep cache version bumped to 2: songs previously cached as `no_lyrics` are looked up again on the next queue; `audio_cache/` is untouched.

## [0.1.1]

- Linux AppImage: external processes started by the control center (`xdg-open`, the Chromium window, the bundled server and `kill`) no longer inherit the AppImage runtime environment (`APPDIR`, `APPIMAGE`, `LD_LIBRARY_PATH`, `LD_PRELOAD`, GTK/GIO/GSettings paths, `GTK_THEME`, and the AppImage entries in `PATH`/`XDG_DATA_DIRS`), which crashed host file managers and dialogs with library version and symbol errors.
- Linux: native Google Chrome and native Chromium now rank above snap Chromium when picking the karaoke window browser.
- Linux: snap Chromium is supported with a snap-writable profile under `~/snap/chromium/common/SingSongData/chrome-profile` instead of failing on the unreachable `~/.local/share` profile.
- Control center diagnostics now report the effective Chrome profile directory.
- Release workflow fixes from the v0.1.0 run: nested artifacts from the platform build jobs are collected before publishing, and the workflow actions run on Node 24.

## [0.1.0]

- Initial private release: local karaoke host, YouTube playback, synced lyrics, two-mic mixing, phone queue, Cast display.
- Windows NSIS installer and Linux AppImage/.deb packages (same features; signed in-app updates on Windows and Linux AppImage, combined multi-platform `latest.json`).
