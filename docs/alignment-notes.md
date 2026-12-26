# Alignment calibration notes

Measured 2026-12-26 on real YouTube audio through `singsong/align.py`
(`audio-offset-finder` defaults: `fs=8000`, `hop_length=128`, `win_length=256`, `max_frames=2000`),
downloaded with `YouTubeGateway` and yt-dlp 2026.12.12.

```
uv run python -m yt_dlp --flat-playlist --print "%(id)s | %(duration)s | %(title)s" "ytsearch5:<artist> <title> official audio"
uv run python -m yt_dlp --flat-playlist --print "%(id)s | %(duration)s | %(title)s" "ytsearch5:<artist> <title> instrumental"
uv run python scripts/check_alignment.py <ORIGINAL_ID> <INSTRUMENTAL_ID>
```

## Downloads

- No cookies were used. `--cookies-from-browser chrome` and `--cookies-from-browser edge` both fail on this
  host with `Failed to decrypt with DPAPI` (yt-dlp issue 10927, App-Bound cookie encryption).
- Without a JS runtime yt-dlp 2026.12.12 returns `HTTP Error 403: Forbidden` for the media URL.
  `YouTubeGateway` passes `js_runtimes={"deno": {}, "node": {}}` and `remote_components=["ejs:github"]`;
  the challenge solver script is fetched once into `~/.cache/yt-dlp/challenge-solver` and reused.
  Node 24.16.0 is on PATH on this machine; deno is not installed.

## Calibration pairs

| Song | Original id | Instrumental id | offset_sec | standard_score | duration_delta_sec | Listener verdict | cookies needed |
|---|---|---|---|---|---|---|---|
| Radiohead — Creep | XFkzRNyygfk | bGn0ELQgz3I | 0.000 | 10.60 | 0.06 | plausible | no |
| Oasis — Wonderwall | FVdjZYfDuLE | yHCgqO5l_QI | 0.064 | 6.03 | 0.42 | plausible (below threshold) | no |
| Adele — Someone Like You | 22c3_LoIfZQ | dNS1bK9f2GA | 0.032 | 12.79 | 0.10 | plausible | no |

Upstream channels: Radiohead (official), SoundCanvas; Oasis (official), Absolute Instrumentals;
Adele - Topic, Official Album Instrumentals.

The verdict column was adjudicated without listening: each pair was cross-checked with an independent
onset-strength envelope cross-correlation (librosa, 11.6 ms hop, ±8 s) and the instrumentals are confirmed to
share transients with the originals (r 0.45–0.90). A by-ear pass by the host has not been done.

**Gate:** 2 of 3 pairs have a plausible offset and `standard_score >= 10`, so the thresholds in
`singsong/quality.py` are kept (`MIN_VERIFIED_SCORE = 10.0`, `MIN_SHIFT_SCORE = 5.0`).

### JSON from `scripts/check_alignment.py`

Creep (`XFkzRNyygfk`, `bGn0ELQgz3I`):

```json
{
  "offset_sec": 0.0,
  "standard_score": 10.595578581414347,
  "duration_delta_sec": 0.060000000000002274
}
```

Wonderwall (`FVdjZYfDuLE`, `yHCgqO5l_QI`):

```json
{
  "offset_sec": 0.064,
  "standard_score": 6.032392949731003,
  "duration_delta_sec": 0.4200000000000159
}
```

Someone Like You (`22c3_LoIfZQ`, `dNS1bK9f2GA`):

```json
{
  "offset_sec": 0.032,
  "standard_score": 12.792858662247092,
  "duration_delta_sec": 0.0999999999999659
}
```

## Other pair candidates

| Song | Original id | Instrumental id | offset_sec | standard_score | duration_delta_sec | Verdict | onset r |
|---|---|---|---|---|---|---|---|
| Coldplay — Yellow | tdVAqxNLXiw (Somber Sounds upload) | 7-4qKAseIXQ | 0.176 | 8.45 | 0.78 | not same recording | 0.050 (no peak) |
| Coldplay — Yellow | yKNxeF4KMsY (Coldplay, official video) | 7-4qKAseIXQ | -1.760 | 8.35 | 4.14 | not same recording | 0.051 (no peak) |
| Coldplay — Yellow | tdVAqxNLXiw | M66dZHJgMD8 | -0.176 | 8.38 | 0.76 | not same recording | 0.050 (no peak) |
| Coldplay — Yellow | O70-xOKIxMs | 7-4qKAseIXQ | 0.288 | 8.40 | 2.02 | not same recording | 0.049 (no peak) |
| Coldplay — Yellow | q7mlB-adMBc | 7-4qKAseIXQ | 0.208 | 8.71 | 0.46 | not same recording | 0.041 (no peak) |
| Coldplay — Yellow | yKNxeF4KMsY | M66dZHJgMD8 | -2.192 | 8.23 | 4.16 | not same recording | 0.051 (no peak) |
| Radiohead — Creep | XFkzRNyygfk | -bWCGATg3mU | 0.208 | 10.59 | 0.72 | plausible | 0.886 @ 0.209 s |
| Radiohead — Creep | XFkzRNyygfk | gSqwsyfl6A8 | -0.048 | 5.92 | 4.38 | plausible (below threshold) | 0.810 @ -0.058 s |
| Radiohead — Creep | XFkzRNyygfk | 3WLy3AblvmQ (karaoke, +8.9 s intro) | 8.864 | 3.35 | 21.28 | plausible offset, below `MIN_SHIFT_SCORE` | 0.489 @ 8.858 s |
| Oasis — Wonderwall | FVdjZYfDuLE | WjZPnWWQH1Y | 0.000 | 5.72 | 0.06 | plausible (below threshold) | 0.846 @ 0.000 s |

The Yellow "official instrumental" uploads (ColdplayInstrumental, Coldplay Instrumentals) share no transients
with any of the four Coldplay originals tested — they are re-recorded/re-created backing tracks. Their
standard scores (8.23–8.71) sit below the 10.0 cutoff, so they are rejected as `instrumental_verified`,
but above the true Wonderwall (6.03) and alternative Creep (5.92) pairs.

## Score distribution

| Case | standard_score |
|---|---|
| identical file vs itself | 14.32 |
| same studio recording, two uploads (`fAuT8_dboWo` vs `XFkzRNyygfk`) | 11.54 |
| same-recording instrumental pairs (6 uploads, 3 songs) | 5.72 – 12.79 |
| karaoke with 8.9 s extra intro, same backing | 3.35 |
| re-recorded "instrumental" (Yellow) | 8.23 – 8.71 |
| unrelated songs | 2.13 – 3.89 |

- The score depends on the upload, not only on the pair: the same Creep original scores 10.60, 10.59 and 5.92
  with three different instrumental uploads. A true pair landing below 10 is graded `instrumental_unverified`
  and now plays the original video with synced lyrics (`shift_sec = 0`, candidate id cleared): a score that
  uncertain cannot distinguish the same recording from another song.
- The ceiling is 14.32 (a file against itself), so 10.0 is a high bar. The score does not identify a
  same-recording pair — it only says the MFCC match is strong. True-pair scores and re-recorded backing
  track scores overlap in the wrong order (true Wonderwall 6.03 vs re-recorded Yellow 8.45).
- The karaoke upload with an 8.9 s intro scored 3.35 (below the verified cutoff): its correctly measured offset
  (8.864 s, onset-confirmed at 8.858 s) is not applied because the item grades `instrumental_unverified` and
  falls back to the original video.

## Sign convention and offset accuracy

Synthetic edits of the Creep pair (ffmpeg delay/trim), run through `find_offset_between_files`:

| Edit | Expected | offset_sec | standard_score |
|---|---|---|---|
| instrumental delayed 5 s (silence prepended) | +5 | +4.992 | 10.58 |
| original delayed 5 s (silence prepended) | -5 | -5.008 | 10.13 |
| original trimmed 5 s at start | +5 | +4.992 | 9.35 |
| instrumental trimmed 5 s at start | -5 | -4.992 | 9.26 |
| arguments swapped (original, instrumental) | 0 | 0.000 | 10.60 |

Positive `offset_sec` means the original's content starts that many seconds after the instrumental's start,
which is the convention `find_alignment` documents and `quality.decide_quality` copies into `shift_sec`.
MFCC offsets agree with the onset-envelope cross-check within 0.06 s on every pair tested (including the
8.9 s karaoke intro and the 1.264 s / 1.265 s two-uploads control).

## Controls

| Job | offset_sec | standard_score |
|---|---|---|
| identical file (`bGn0ELQgz3I` vs itself) | 0.000 | 14.32 |
| two uploads of the same studio recording (`fAuT8_dboWo` vs `XFkzRNyygfk`) | 1.264 | 11.54 |
| unrelated: Creep instrumental vs Yellow original | 175.568 | 3.89 |
| unrelated: Creep instrumental vs Wonderwall original | 164.112 | 2.13 |

## Section 8 chroma-CENS fallback (evaluated, not adopted)

Scratch implementation of the plan's section-8 recipe (ffmpeg mono 22 050 Hz float32, `chroma_cens` with
`hop_length=2048`, `win_len_smooth=41`, columns decimated by 3 → 0.279 s per frame, Pearson over the overlap
for every lag in ±30 s), run on the same cached files:

| Pair | chroma lag (s) | z | Pearson r | MFCC offset / score |
|---|---|---|---|---|
| Creep | 0.000 | 2.38 | 0.972 | 0.000 / 10.60 |
| Wonderwall | 0.000 | 3.80 | 0.924 | 0.064 / 6.03 |
| Someone Like You | 0.000 | 3.76 | 0.870 | 0.032 / 12.79 |
| same recording, two uploads | 1.393 | 2.45 | 0.990 | 1.264 / 11.54 |
| instrumental delayed +5 s | 5.016 | 2.39 | 0.966 | 4.992 / 10.58 |
| unrelated Creep vs Yellow | 7.245 | 2.14 | 0.192 | 175.568 / 3.89 |
| unrelated Creep vs Wonderwall | -16.440 | 2.18 | -0.039 | 164.112 / 2.13 |
| Yellow (re-recorded instrumental) | -1.672 | 2.96 | 0.839 | 0.176 / 8.45 |

- True-pair lags match MFCC within one chroma frame and the sign convention is the same; raw Pearson r
  separates unrelated audio (≤ 0.19) from same-song audio (≥ 0.84).
- It cannot separate a re-recorded backing track (Yellow r 0.839) from a real pair, because chroma tracks
  harmony, which any cover shares.
- Its z-score is not usable as a threshold (true pairs 2.38–3.82 vs unrelated 2.14–2.18).
- An onset-strength envelope cross-correlation, used here only as the adjudicator, separates real pairs
  (r 0.45–0.90) from re-recordings (r 0.05) and reproduced every MFCC offset within 0.06 s; that is the
  candidate if the finder is ever replaced.
- Not adopted: `singsong/align.py` keeps `audio-offset-finder`, thresholds unchanged.
