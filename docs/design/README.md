# SingSong design exploration — Task 22 (card T10)

Status: **direction chosen — Midnight Minimal** (Douglas, 2026-12-26). Final design approval: **pending**.

## Directions at a glance — round 1 (all on the Superdesign canvas)

| Direction | Intent | Canvas URL | Status |
|---|---|---|---|
| Current UI (baseline) | Pixel reproduction of the shipped 1920×1080 host player screen — validates the pipeline and context fidelity | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/caafcfe6-843c-495c-96e6-407f50145b47 | baseline draft v3 |
| Stage Lights | Warm amber/coral spotlights on deep ink, oversized serif lyric stage — theatrical but legible from across a room | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/5ef75ce7-1b45-4810-96f5-1422e3f87837 | not chosen |
| Neon Arcade | Electric cyan/magenta and chamfered geometric panels — arcade karaoke energy, playful not childish | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/6acc9f39-ff39-4cc5-bf14-af140d0ce60c | not chosen |
| Vinyl Lounge | Cream/oxblood editorial retro, display serif and liner-note queue — record-sleeve warmth | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/198d27ca-4345-4e1e-8ed4-56c913b30711 | not chosen |
| Midnight Minimal | Monochrome ink/glass, hairline restraint — quiet premium control room | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/620c3430-a961-4936-9e8f-f47c9a64a45e | **chosen** (Douglas, 2026-12-26) |

## Chosen direction — Midnight Minimal surfaces (Superdesign project `620c3430-a961-4936-9e8f-f47c9a64a45e`)

| # | Surface | Viewport | Draft id | Version | Canvas | Preview (live render) |
|---|---|---|---|---|---|---|
| C | TV host · player (chosen concept from round 1) | 1920×1080 | `40ab3d3b-4bf7-4224-9fea-002881042b56` | v2 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/620c3430-a961-4936-9e8f-f47c9a64a45e | https://p.superdesign.dev/draft/40ab3d3b-4bf7-4224-9fea-002881042b56 |
| 1 | Host — lobby (empty room, QR) | 1920×1080 | `a9412fe5-e8c4-493e-9cd3-1e31960e322c` | v1 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/620c3430-a961-4936-9e8f-f47c9a64a45e?node=draft-variant-a9412fe5-e8c4-493e-9cd3-1e31960e322c | https://p.superdesign.dev/draft/a9412fe5-e8c4-493e-9cd3-1e31960e322c |
| 2 | Host — preparing & queue | 1920×1080 | `09463b93-c338-49a8-bf7c-aaef87a94b4b` | v1 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/620c3430-a961-4936-9e8f-f47c9a64a45e?node=draft-variant-09463b93-c338-49a8-bf7c-aaef87a94b4b | https://p.superdesign.dev/draft/09463b93-c338-49a8-bf7c-aaef87a94b4b |
| 3 | Display — player (`/display` + Cast receiver, shared tokens) | 1920×1080 | `aa2f228c-ff7b-4610-b384-e4a3f557331d` | v1 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/620c3430-a961-4936-9e8f-f47c9a64a45e?node=draft-variant-aa2f228c-ff7b-4610-b384-e4a3f557331d | https://p.superdesign.dev/draft/aa2f228c-ff7b-4610-b384-e4a3f557331d |
| 4 | Display — lobby (`/display` + Cast receiver) | 1920×1080 | `fc7cb423-4142-4dd8-9f30-d3646b402271` | v1 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/620c3430-a961-4936-9e8f-f47c9a64a45e?node=draft-variant-fc7cb423-4142-4dd8-9f30-d3646b402271 | https://p.superdesign.dev/draft/fc7cb423-4142-4dd8-9f30-d3646b402271 |
| 5 | Guest phone | 390×844 | `398b594d-54e0-40c8-8298-af65fab4d6cc` | v1 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/620c3430-a961-4936-9e8f-f47c9a64a45e?node=draft-variant-398b594d-54e0-40c8-8298-af65fab4d6cc | https://p.superdesign.dev/draft/398b594d-54e0-40c8-8298-af65fab4d6cc |
| 6 | Setup page | 1280×1621 (full page) | `bff18719-ef33-4849-92c8-58b894839375` | v1 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/620c3430-a961-4936-9e8f-f47c9a64a45e?node=draft-variant-bff18719-ef33-4849-92c8-58b894839375 | https://p.superdesign.dev/draft/bff18719-ef33-4849-92c8-58b894839375 |
| 7 | Tauri control center | 760×660 | `4062f321-5a4b-48e9-b7a1-4cb2052339f6` | v1 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/620c3430-a961-4936-9e8f-f47c9a64a45e?node=draft-variant-4062f321-5a4b-48e9-b7a1-4cb2052339f6 | https://p.superdesign.dev/draft/4062f321-5a4b-48e9-b7a1-4cb2052339f6 |

**Design source right now:** the chosen direction **Midnight Minimal** is
`.superdesign/design-systems/midnight-minimal.md` (status line and the two host-state surface notes included).
`.superdesign/design-system.md` holds the **shipped functional-UI baseline** (Task 22 step 2, card t_1d099760)
and the TV host context bundle is `.superdesign/contexts/tv-host.md`; Task 22 step 7 copies the chosen system
over `design-system.md` as the single design source for the design-update task.

### Sample state per surface

- **Host lobby** — empty room: top bar (wordmark, `K7QP` chip, join hint, `Mics 1 + 2 live`, `Cast display`,
  `Setup`, `Microphones`), white QR card (Segno QR of `http://192.168.1.50:8765/?room=K7QP`), eyebrow
  `SingSong host`, `Scan to add a song`, mono guest URL, room note, step chips `1 · Scan the code` /
  `2 · Search a song` / `3 · Join the queue`, queue rail `Queue is empty — scan the QR code to add songs.`
- **Host preparing & queue** — `Wonderwall` / `Oasis`, eyebrow `Preparing song`, hairline progress track with a
  soft-white segment, `Finding instrumental…`, `Skip this song`; top bar adds `Skip` (no pause in this state);
  queue rail: `Sweet Caroline` / `Neil Diamond` and `Take On Me` / `a-ha`, both tier-wait badge `Waiting`.
- **Display player** — centered meta (`Instrumental · verified sync` + `Wonderwall · Oasis`), prev/current/next
  lyrics `Today is gonna be the day` / `That they're gonna throw it back to you` / `By now you should've somehow`
  at 44 / 121 / 46px, glass queue footer with `Don't Stop Me Now` / Queen / Verified, `Sweet Caroline` /
  Neil Diamond / Instrumental, `Take On Me` / a-ha / Vocals.
- **Display lobby** — QR card, eyebrow `SingSong`, `Scan to add a song`, mono guest URL,
  `Room K7QP · phones on the same Wi-Fi`, queue footer empty-queue line.
- **Guest phone** — `SingSong` / `Pick a song` + `Room K7QP` pill; Now strip `Wonderwall` / `Oasis` / `Verified`;
  sticky search row with `wonderwall oasis` and soft-white `Search`; three results with black 112×63 thumbnails
  (`Oasis - Wonderwall (Official Video)`, `Wonderwall (Live at Knebworth, 1996)`, `Wonderwall — acoustic cover`);
  `Up next` with `Sweet Caroline` (Instrumental) and `Take On Me` (Vocals) cards and `Remove`.
- **Setup page** — banner `Setup complete. Open the TV display when you are ready.`; Step 1 YouTube Premium `Done`
  with disabled `Confirmed`; Step 2 Microphones `Done` with Mic 1/Mic 2 selects, `Test selected mics` /
  `Save microphones`, meters at 62% and 28%, `Microphones saved.`; Step 3 Phones and network `Done` (`Checked`);
  Optional Cast display `Configured` (`7B3F2C1A`, saved status); `Open TV display`; Join info aside with room
  code, guest URL and white QR card.
- **Control center** — `Server` `Running · v1.0.0`, `Setup` `Complete`, `Party` `Active · Wonderwall` (2 waiting);
  `Start party` primary + `Open host window` / `Open setup`; ghost row `Open data folder`, `Open logs`, `Refresh`,
  `Quit SingSong`; Updates panel `Downloading v1.1.0… 62% (37.2 MB of 60.0 MB)` with soft-white progress bar;
  Settings & support (`Start SingSong at login (minimized to tray)` checked, cache + diagnostics buttons); About;
  data path footer.

## Round 1 alternatives (all still on the canvas)

| # | Draft | Project | Draft id | Version | Canvas | Preview (live render) |
|---|---|---|---|---|---|---|
| 0 | Current TV host — 1920×1080 player state (baseline reproduction) | `caafcfe6-843c-495c-96e6-407f50145b47` | `66a0f204-c02f-4ef1-9227-9e99bca94a27` | v3 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/caafcfe6-843c-495c-96e6-407f50145b47 | https://p.superdesign.dev/draft/66a0f204-c02f-4ef1-9227-9e99bca94a27 |
| 1 | **Stage Lights** — TV host | `5ef75ce7-1b45-4810-96f5-1422e3f87837` | `484c25dd-743c-4efe-aee3-619ab93fadf7` | v2 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/5ef75ce7-1b45-4810-96f5-1422e3f87837 | https://p.superdesign.dev/draft/484c25dd-743c-4efe-aee3-619ab93fadf7 |
| 2 | **Neon Arcade** — TV host | `6acc9f39-ff39-4cc5-bf14-af140d0ce60c` | `1a984be0-ca11-44cc-90f0-f25be3819168` | v2 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/6acc9f39-ff39-4cc5-bf14-af140d0ce60c | https://p.superdesign.dev/draft/1a984be0-ca11-44cc-90f0-f25be3819168 |
| 3 | **Vinyl Lounge** — TV host | `198d27ca-4345-4e1e-8ed4-56c913b30711` | `10fa685e-c44b-4a53-b5a8-f15e272b941e` | v2 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/198d27ca-4345-4e1e-8ed4-56c913b30711 | https://p.superdesign.dev/draft/10fa685e-c44b-4a53-b5a8-f15e272b941e |
| 4 | **Midnight Minimal** — TV host (chosen) | `620c3430-a961-4936-9e8f-f47c9a64a45e` | `40ab3d3b-4bf7-4224-9fea-002881042b56` | v2 | https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/620c3430-a961-4936-9e8f-f47c9a64a45e | https://p.superdesign.dev/draft/40ab3d3b-4bf7-4224-9fea-002881042b56 |

| # | Design system file | Fonts | Palette summary | Direction note |
|---|---|---|---|---|
| 0 | `.superdesign/design-system.md` — shipped functional-UI baseline | system UI sans · system mono (no webfonts) | ink `#090b12`, panel `#131827`, amber `#ffb35c`, text `#f5f7fb`, muted `#96a0b5` | ground truth for the baseline reproduction: shipped-UI tokens, type scale, components |
| 1 | `.superdesign/design-systems/stage-lights.md` | Fraunces · Manrope · JetBrains Mono | deep ink `#120906`, amber `#FFB347`, coral `#FF6B5A`, cream `#FFF4E6` | warm amber/coral spotlights, oversized serif lyric stage, theatrical but legible across a room |
| 2 | `.superdesign/design-systems/neon-arcade.md` | Chakra Petch · Space Grotesk · JetBrains Mono | indigo `#06081A`, cyan `#22E1FF`, magenta `#FF3DBE`, yellow `#FFE14D` | electric cyan/magenta, chamfered geometric panels, arcade karaoke energy, playful not childish |
| 3 | `.superdesign/design-systems/vinyl-lounge.md` | DM Serif Display · Source Sans 3 · IBM Plex Mono | cream paper `#F4EADB`, oxblood `#7B1E2B`, espresso ink `#2B1B14`, gold text `#8A6414` / deco `#C79A3C` | cream/oxblood editorial retro, record-sleeve warmth, liner-note queue |
| 4 | `.superdesign/design-systems/midnight-minimal.md` (chosen) | Inter Tight · Inter · JetBrains Mono | ink `#090B0F`, glass 4.5–7.5% white, soft-white highlight `#E8EBEF`, muted `#8C94A1` | monochrome ink/glass, hairline restraint, quiet premium control room |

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
   The AI-generated v1 screens stay in each draft's version history (`superdesign revert-design-draft
   --draft-id <id> --to-version 1` restores them).
4. **Douglas chose Midnight Minimal** (unblock comment on card T10, 2026-12-26).
5. **Extension — generation blocked again**: `execute-flow-pages` on the chosen draft
   (`40ab3d3b-4bf7-4224-9fea-002881042b56`, five requested surfaces, `--context-file
   .superdesign/design-systems/midnight-minimal.md`) returned, verbatim:
   `✗ You're out of credits, so this generation was blocked.` / `Upgrade your plan to keep generating designs:`
   `https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/billing?gate=api_credits` (exit 4).
6. **Extension — surfaces 1–7**: following the skill's *design-with-your-model* fallback, each surface was
   authored to the Midnight Minimal design-system file (same tokens, fonts and component styles as the chosen
   TV concept, plus the app's real markup/copy) and imported as a **new draft** in the chosen project
   (`import-design-draft --project-id 620c3430-a961-4936-9e8f-f47c9a64a45e --width W --height H
   --generated-by deepseek-v4-flash`, no credits; no import warnings; every fetch-back is byte-identical to
   the authored HTML). Viewports: 1920×1080 (host/display), 390×844 (guest phone), 1280×1621 (setup full page,
   measured content height), 760×660 (control center window; measured content 625px, fits without scrolling).
7. Every surface was rendered in headless Chrome at its viewport and visually checked for clipped/overlapping
   content. The QR in the lobby/display/setup drafts is a real Segno QR of the sample guest URL, not a
   placeholder image.

## Contrast verification (WCAG 2.x relative-luminance ratios)

All candidate palettes were checked before any design work; every text pair meets AA (≥ 4.5:1) and body
text meets AAA (≥ 7:1).

| Direction | text / bg | text / surface | muted / surface | accent / surface | accent-ink / accent | worst tier / surface |
|---|---|---|---|---|---|---|
| Stage Lights | 18.11 | 17.19 | 9.50 | 10.49 | 10.68 | 8.06 (wait) |
| Neon Arcade | 18.35 | 16.30 | 8.80 | 11.16 | 12.15 | 6.44 (wait) |
| Vinyl Lounge (light) | 13.89 | 15.13 | 6.37 | 9.31 | 9.31 | 4.75 (wait) |
| Midnight Minimal (chosen) | 17.87 | 16.59 | 5.98 | 15.29 | 16.26 | 5.46 (wait) |

Notes: Vinyl Lounge decorative gold `#C79A3C` is never used as text on cream (2.96) — only as fills/rules;
gold text is `#8A6414` (4.91 on `#FBF4E8`). Neon cyan never sits on magenta (1.99). Midnight glass tint is
capped at 7.5% white so muted text stays ≥ 5.4:1.

## Selection

**Chosen: Midnight Minimal** — Douglas, 2026-12-26. **Final design approval: pending Douglas.**

After explicit final approval this file is updated to `Approved by Douglas on <date>` and the design-update
task (implementation in `singsong/**`, `desktop/**`, `cast/**`) starts.

## Files

- `.superdesign/init/{components,layouts,routes,theme,pages,extractable-components}.md` — repo analysis
- `.superdesign/design-system.md` — shipped functional-UI baseline (Task 22 step 2); takes the chosen system in step 7
- `.superdesign/contexts/tv-host.md` — 16:9 TV host target context bundle: viewport, safe areas, TV type scale, states, copy
- `.superdesign/design-systems/{stage-lights,neon-arcade,vinyl-lounge,midnight-minimal}.md` — four candidates; `midnight-minimal.md` is the chosen direction's system
- `.superdesign/resume.json` — project/board metadata, draft ids, per-surface targets, context bundles and fingerprints
- `.gitignore` — ignores `.superdesign/tmp/` (authored HTML, screenshots, import logs)
