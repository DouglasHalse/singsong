# SingSong design exploration — Task 22 (card T10)

Status: **awaiting Douglas's direction choice** (baseline + four 16:9 TV host concepts are on the Superdesign
canvas).

## Drafts

| # | Draft | Project | Draft id | Version | Canvas | Preview (live render) |
|---|---|---|---|---|---|---|
| 0 | Current TV host — 1920×1080 player state (baseline reproduction) | `caafcfe6-843c-495c-96e6-407f50145b47` | `66a0f204-c02f-4ef1-9227-9e99bca94a27` | v3 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/caafcfe6-843c-495c-96e6-407f50145b47 | https://p.superdesign.dev/draft/66a0f204-c02f-4ef1-9227-9e99bca94a27 |
| 1 | **Stage Lights** — TV host | `5ef75ce7-1b45-4810-96f5-1422e3f87837` | `484c25dd-743c-4efe-aee3-619ab93fadf7` | v2 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/5ef75ce7-1b45-4810-96f5-1422e3f87837 | https://p.superdesign.dev/draft/484c25dd-743c-4efe-aee3-619ab93fadf7 |
| 2 | **Neon Arcade** — TV host | `6acc9f39-ff39-4cc5-bf14-af140d0ce60c` | `1a984be0-ca11-44cc-90f0-f25be3819168` | v2 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/6acc9f39-ff39-4cc5-bf14-af140d0ce60c | https://p.superdesign.dev/draft/1a984be0-ca11-44cc-90f0-f25be3819168 |
| 3 | **Vinyl Lounge** — TV host | `198d27ca-4345-4e1e-8ed4-56c913b30711` | `10fa685e-c44b-4a53-b5a8-f15e272b941e` | v2 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/198d27ca-4345-4e1e-8ed4-56c913b30711 | https://p.superdesign.dev/draft/10fa685e-c44b-4a53-b5a8-f15e272b941e |
| 4 | **Midnight Minimal** — TV host | `620c3430-a961-4936-9e8f-f47c9a64a45e` | `40ab3d3b-4bf7-4224-9fea-002881042b56` | v2 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/620c3430-a961-4936-9e8f-f47c9a64a45e | https://p.superdesign.dev/draft/40ab3d3b-4bf7-4224-9fea-002881042b56 |

| # | Design system file | Fonts | Palette summary | Direction note |
|---|---|---|---|---|
| 0 | `.superdesign/design-system.md` | system sans + system mono | current app tokens (`#090b12` ink, `#ffb35c` amber) | ground truth, pixel reproduction of `app.css` + `host.js` |
| 1 | `.superdesign/design-systems/stage-lights.md` | Fraunces · Manrope · JetBrains Mono | deep ink `#120906`, amber `#FFB347`, coral `#FF6B5A`, cream `#FFF4E6` | warm amber/coral spotlights, oversized serif lyric stage, theatrical but legible across a room |
| 2 | `.superdesign/design-systems/neon-arcade.md` | Chakra Petch · Space Grotesk · JetBrains Mono | indigo `#06081A`, cyan `#22E1FF`, magenta `#FF3DBE`, yellow `#FFE14D` | electric cyan/magenta, chamfered geometric panels, arcade karaoke energy, playful not childish |
| 3 | `.superdesign/design-systems/vinyl-lounge.md` | DM Serif Display · Source Sans 3 · IBM Plex Mono | cream paper `#F4EADB`, oxblood `#7B1E2B`, espresso ink `#2B1B14`, gold text `#8A6414` / deco `#C79A3C` | cream/oxblood editorial retro, record-sleeve warmth, liner-note queue |
| 4 | `.superdesign/design-systems/midnight-minimal.md` | Inter Tight · Inter · JetBrains Mono | ink `#090B0F`, glass 4.5–7.5% white, soft-white highlight `#E8EBEF`, muted `#8C94A1` | monochrome ink/glass, hairline restraint, quiet premium control room |

## Model choice

- CLI: `npx --yes @superdesign/cli@latest` (superdesign v0.14.0), team "Personal".
- Chosen draft model: **`claude-sonnet-5`** ("Opus-level coding at Sonnet price", pro tier). Reason: the
  screen is plain HTML/CSS that has to follow a written design system precisely, so a strong coding model at
  Sonnet price was preferred over the two "Slow & expensive" flagships (`claude-opus-4-8`, `gpt-5.6-sol`),
  and one model was used for all generated drafts so they stay comparable. `gpt-5.6-sol` was used for one
  baseline retry (see below) because it was the only model that reproduced the attached CSS tokens verbatim.
- `--user-request` on the four concept generations: "Once the functionalities are in place we will make a
  design update to make the application look nice. We will use the skill superdesign to let you create a bunch
  of mockup alternatives of designs i will choose from."

## How the drafts on the canvas were produced (honest record)

1. **Baseline reproduction — v1** (`create-design-draft`, `claude-sonnet-5`, 12.5 credits) and **v2** (retry,
   `gpt-5.6-sol`, 44 credits): both generations re-imagined the host screen instead of reproducing it — new
   class names, invented songs, extra "Live"/avatars/thumbnails, Tailwind CDN. Following the skill's
   *design-with-your-model* fallback, the reproduction HTML was authored directly from `app.css` +
   `host.js`/`lyrics-view.js` and imported into the same draft as **v3** (`import-design-draft --into`,
   no credits). v3 contains the app's real CSS rules and DOM structure; the fetch-back is byte-identical to
   the authored file.
2. **Four concepts — v1** (`create-design-draft`, `claude-sonnet-5`, 16 + 16.5 + 15.5 + 14.5 credits each):
   the generator returned finished screens but ignored the attached design-system files — wrong fonts and
   palettes, Tailwind CDN + iconify + Unsplash stock images, other songs, no Cast button or mic status.
   The next generation call then failed with:
   `✗ You're out of credits, so this generation was blocked.` (exit 4). Total generated spend: 119 credits;
   the team's API credit balance is now empty.
3. **Four concepts — v2**: to deliver the four requested directions without more credits, each concept was
   authored to its `.superdesign/design-systems/<slug>.md` tokens and the common sample state, then imported
   as **v2** of the same draft (`import-design-draft --into`, `--generated-by deepseek-v4-flash`, no credits).
   Every v2 was rendered in headless Chrome at 1920×1080 and checked for clipped/overlapping content.
4. The AI-generated v1 screens stay in each draft's version history (`superdesign revert-design-draft
   --draft-id <id> --to-version 1` restores them) if you want to compare them with the spec-following v2s.

## Common sample state (all five drafts, 1920×1080)

- Room code `K7QP`, guest URL `192.168.1.50:8765/?room=K7QP`.
- Now playing **Wonderwall · Oasis**, tier badge `Instrumental · verified sync`.
- Lyrics: previous "Today is gonna be the day", current "That they're gonna throw it back to you",
  next "By now you should've somehow".
- Top bar: wordmark, room chip, join hint, mic status `Mics 1 + 2 live`, controls `Cast display`,
  `Pause / Resume`, `Skip`, `Setup`, `Microphones`.
- Side rail: 16:9 video frame (black placeholder) + "Now singing" card.
- Queue rail: 1) Don't Stop Me Now · Queen · Verified (active), 2) Sweet Caroline · Neil Diamond ·
  Instrumental, 3) Take On Me · a-ha · Vocals.

## Contrast verification (WCAG 2.x relative-luminance ratios)

All candidate palettes were checked before any design work; every text pair meets AA (≥ 4.5:1) and body
text meets AAA (≥ 7:1).

| Direction | text / bg | text / surface | muted / surface | accent / surface | accent-ink / accent | worst tier / surface |
|---|---|---|---|---|---|---|
| Stage Lights | 18.11 | 17.19 | 9.50 | 10.49 | 10.68 | 8.06 (wait) |
| Neon Arcade | 18.35 | 16.30 | 8.80 | 11.16 | 12.15 | 6.44 (wait) |
| Vinyl Lounge (light) | 13.89 | 15.13 | 6.37 | 9.31 | 9.31 | 4.75 (wait) |
| Midnight Minimal | 17.87 | 16.59 | 5.98 | 15.29 | 16.26 | 5.46 (wait) |

Notes: Vinyl Lounge decorative gold `#C79A3C` is never used as text on cream (2.96) — only as fills/rules;
gold text is `#8A6414` (4.91 on `#FBF4E8`). Neon cyan never sits on magenta (1.99). Midnight glass tint is
capped at 7.5% white so muted text stays ≥ 5.4:1.

## Selection

**pending Douglas** — choose Stage Lights, Neon Arcade, Vinyl Lounge or Midnight Minimal (or ask for another
round). After the choice: the chosen design system is copied into `.superdesign/design-system.md` and the
remaining surfaces (lobby/queue host state, `/display` + Cast receiver, guest phone 390×844, setup page,
Tauri control center 760×660) are designed from the chosen direction.

## Files

- `.superdesign/init/{components,layouts,routes,theme,pages,extractable-components}.md` — repo analysis
- `.superdesign/design-system.md` — baseline (current functional UI) design system
- `.superdesign/design-systems/{stage-lights,neon-arcade,vinyl-lounge,midnight-minimal}.md` — four candidates
- `.superdesign/resume.json` — project/draft ids, context bundles and fingerprints
- `.gitignore` — ignores `.superdesign/tmp/`
