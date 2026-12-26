# SingSong — Design System (approved direction: Midnight Minimal)

> **Implementation status — implemented (Task 23).** This file is the single design source for the
> design-update task (plan Task 23). It records the **Midnight Minimal** direction Douglas chose on
> 2026-12-26 and approved by Douglas on 2026-12-26 (`docs/design/README.md`). `singsong/`, `desktop/` and
> `cast/` now implement these tokens and styles; the applied token table, files touched and visual-QA
> record are in `docs/design/README.md` (section "Applied design — Task 23 implementation"). The baseline
> system remains documented in `.superdesign/init/theme.md`, `.superdesign/init/components.md` and
> `.superdesign/init/layouts.md` (and reproduced in Superdesign project
> `caafcfe6-843c-495c-96e6-407f50145b47`, draft `66a0f204-c02f-4ef1-9227-9e99bca94a27`).

**Direction (Midnight Minimal, `midnight-minimal`):** Monochrome ink and glass, soft restrained highlights,
quiet premium control-room feel. Almost no color: grayscale typography, frosted glass panels over a deep ink
field, thin light hairlines, one soft white highlight for primary actions. Calm, precise, expensive.
Source of this file: `.superdesign/design-systems/midnight-minimal.md` (identical system content).

**Canvas (Superdesign project `620c3430-a961-4936-9e8f-f47c9a64a45e`):**
https://superdesign.dev/teams/6371f672-ab35-4d2a-9fc3-5faa786499cc/projects/620c3430-a961-4936-9e8f-f47c9a64a45e

| Surface | Viewport | Draft id | Role in the system |
|---|---|---|---|
| Host — player | 1920×1080 | `40ab3d3b-4bf7-4224-9fea-002881042b56` | chosen round-1 concept: now-playing with synced lyrics, video frame, now card, queue rail |
| Host — lobby | 1920×1080 | `a9412fe5-e8c4-493e-9cd3-1e31960e322c` | idle / attract: white QR card + join copy, empty queue line |
| Host — preparing & queue | 1920×1080 | `09463b93-c338-49a8-bf7c-aaef87a94b4b` | transition (song in flight) + queue rail with `Waiting` badges |
| Display — player | 1920×1080 | `aa2f228c-ff7b-4610-b384-e4a3f557331d` | `/display` + Cast receiver: lyrics stage, hairline queue footer |
| Display — lobby | 1920×1080 | `fc7cb423-4142-4dd8-9f30-d3646b402271` | `/display` + Cast receiver: QR lobby |
| Guest phone | 390×844 | `398b594d-54e0-40c8-8298-af65fab4d6cc` | phone controller: search, results, up-next cards |
| Setup page | 1280×1621 | `bff18719-ef33-4849-92c8-58b894839375` | desktop settings page: step panels + join-info aside |
| Control center | 760×660 | `4062f321-5a4b-48e9-b7a1-4cb2052339f6` | desktop shell (Tauri): tiles, actions, updates, settings, about |

Preview URL per draft: `https://p.superdesign.dev/draft/<draft-id>`.

## 1. Palette

| Token | Hex | Usage |
|---|---|---|
| `--bg` | `#090B0F` | deep neutral ink page background |
| `--bg-glow` | radial at 50% -20%, `#1B2028` → `#090B0F` 62% | very soft top light wash |
| `--glass` | `rgba(255, 255, 255, 0.045)` + `backdrop-filter: blur(18px)` | glass panels over the ink field |
| `--glass-strong` | `rgba(255, 255, 255, 0.075)` + blur(22px) | raised glass (drawer, sheet, modal, toast) |
| `--surface-solid` | `#12151B` | opaque fallback / cards where blur is not possible |
| `--surface-2` | `#1A1E26` | nested surface (input fills, rows inside a glass card) |
| `--line` | `rgba(255, 255, 255, 0.08)` | light hairline borders |
| `--line-strong` | `rgba(255, 255, 255, 0.16)` | active hairline |
| `--text` | `#F2F4F7` | primary text (soft white) |
| `--muted` | `#8C94A1` | secondary text, artist lines, hints |
| `--accent` | `#E8EBEF` | soft white highlight: primary buttons, focus ring, room code |
| `--accent-ink` | `#0B0D11` | text on highlight fills |
| `--accent2` | `#A9B6C7` | cool gray-blue for secondary emphasis / links |
| `--ok` | `#8FC9A6` | verified tier, success (desaturated green) |
| `--warn` | `#D6C38B` | unverified tier, caution (desaturated warm gold) |
| `--bad` | `#E39191` | error, no-lyrics tier (desaturated red) |

Canvas mocks name the same tokens `--highlight` (`--accent`), `--highlight-ink` (`--accent-ink`) and `--solid`
(`--surface-solid`); the canonical names for implementation are the ones in this table.

### Tier palette (monochrome-friendly, desaturated)

| Tier | Hex | Contrast on `--surface-solid` |
|---|---|---|
| verified | `#8FC9A6` | 9.64 |
| unverified | `#D6C38B` | 10.48 |
| vocal | `#9DB9E0` | 9.10 |
| plain | `#B9ACD9` | 8.67 |
| none | `#E39191` | 7.59 |
| wait | `#8C94A1` | 5.98 |

### Contrast-verified text pairs (WCAG 2.x)

| Foreground | Background | Ratio | Verdict |
|---|---|---|---|
| `#F2F4F7` text | `#090B0F` bg | 17.87 | AAA |
| `#F2F4F7` text | `#12151B` surface | 16.59 | AAA |
| `#F2F4F7` text | `#1A1E26` surface2 | 15.15 | AAA |
| `#8C94A1` muted | `#090B0F` bg | 6.44 | AA |
| `#8C94A1` muted | `#12151B` surface | 5.98 | AA |
| `#8C94A1` muted | `#1A1E26` surface2 | 5.46 | AA |
| `#E8EBEF` highlight | `#090B0F` bg | 16.47 | AAA |
| `#E8EBEF` highlight | `#12151B` surface | 15.29 | AAA |
| `#0B0D11` on `#E8EBEF` highlight fill | — | 16.26 | AAA |
| `#A9B6C7` accent2 | `#12151B` surface | 8.88 | AAA |
| `#A9B6C7` accent2 | `#090B0F` bg | 9.57 | AAA |
| `#D6C38B` warn | `#12151B` surface | 10.48 | AAA |
| `#E39191` bad | `#12151B` surface | 7.59 | AAA |
| tier colors (table above) | `#12151B` surface | 5.46–10.48 | AA/AAA |

Glass note: glass panels over `--bg` composite to roughly `#1A1D23` (4.5% white over `#090B0F`), on which
`#F2F4F7` is 15.4:1 and `#8C94A1` is 5.6:1 — still AA. Keep glass tint ≤ 7.5% white.

## 2. Typography

- **Display / UI:** `"Inter Tight", "Inter", ui-sans-serif, system-ui, "Segoe UI", sans-serif` — weights
  500–650, tight tracking (-0.02em to -0.035em) for large headings.
- **Body / lyrics:** `"Inter", ui-sans-serif, system-ui, "Segoe UI", sans-serif` — weights 400–650.
- **Mono (room code, URL, timers):** `"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace`.
- **Loading:** Google Fonts `<link>` for Inter Tight (500;600), Inter (400;600), JetBrains Mono (500).
  Production app is local/offline (desktop app + LAN): bundle the three families as woff2 with the app
  (`singsong/web/static/fonts`, `cast/receiver/…`, `desktop/…`); never depend on a network font at runtime.

### TV host / display scale (1920×1080)

| Role | Size | Weight | Notes |
|---|---|---|---|
| current lyric | clamp(3rem, 6.2vw, 7.2rem) | 600 Inter Tight | `#F2F4F7`, line-height 1.05, letter-spacing -0.03em, soft white bloom `0 0 60px rgba(232,235,239,0.14)` |
| previous lyric | clamp(1.4rem, 2.4vw, 2.6rem) | 500 | muted, opacity .5 |
| next lyric | clamp(1.5rem, 2.6vw, 2.8rem) | 500 | muted, opacity .75 |
| stage meta (song · artist) | 1.05rem–1.35rem | 500 | muted, tracking 0.02em |
| tier badge | 0.78rem–0.9rem | 600 | lowercase-ish label (no uppercase shouting), 999px, 1px tier-alpha border, glass fill |
| lobby headline | clamp(2.8rem, 5.8vw, 6.2rem) | 600 Inter Tight | "Scan to add a song", tracking -0.035em |
| guest URL | clamp(1rem, 1.6vw, 1.6rem) | 500 mono | `#E8EBEF` |
| queue card title | 0.95rem–1.1rem | 600 | `#F2F4F7` |
| queue card artist | 0.82rem–0.92rem | 400 | muted |
| top bar brand | 1.35rem | 600 Inter Tight | "SingSong" with a 9px soft-white dot (`0 0 18px` bloom) |
| top bar buttons | 0.84rem–1rem | 600 | glass fill, 12px radius |
| eyebrow | 0.68rem–0.78rem | 500 uppercase | 0.16em tracking, muted |

### Other surfaces

- Guest phone: header title 1.75rem Inter Tight 600; body 1rem Inter; buttons 0.95rem 600.
- Setup page: h1 2.1rem Inter Tight; step h2 1.2rem 600; body 0.92rem.
- Desktop control center: h1 1.9rem Inter Tight; tile values 0.95rem 600; labels 0.72rem uppercase muted.

## 3. Spacing & layout

- 4px base scale: 4, 8, 12, 16, 20, 24, 32, 48.
- Host shell grid: 68px top bar (transparent glass with bottom hairline); stage `1fr` / side rail
  `minmax(300px, 26vw)` (440px at 1920); queue rail `minmax(150px, 21vh)` (160px at 1080) glass footer.
  Stage padding 28px 40px–32px 64px; side rail 28px 32px 26px.
- Negative space is the point: the lyric stack is centered (both axes) with generous gap
  (clamp(20px, 3vh, 36px)); no decorative ornaments, no background patterns.
- Glass panels: `background: rgba(255,255,255,0.045); backdrop-filter: blur(18px); border: 1px solid rgba(255,255,255,0.08);`
  — side rail cards, drawer, bottom sheet, desktop tiles, setup panels.
- A single 1px vertical hairline may separate stage and side rail; queue footer separated by a hairline only.
- Active state: instead of color, use a 1px `--line-strong` outline plus a soft white inner glow
  (`inset 0 1px 0 rgba(255,255,255,0.12)`).
- TV safe area: keep every critical element ≥ 40px from the left/right edge and ≥ 24px from the bottom
  (top bar padding 0 40px 0 48px, queue rail padding 16px 40px 24px 48px); assume 5% overscan on a TV — no
  text or control may sit inside the outer 40px band.
- Desktop control center: `.shell` max-width 720px in a 760×660 window (content measures 625px tall, no
  scroll); setup page max-width 1120px with a sticky 320px join-info aside.

## 4. Radii & borders

`10px` inputs/small buttons · `12px` buttons · `16px` glass cards & queue cards & video frame · `22px` drawer, sheet,
prompt card, QR card · `999px` badges, progress, chips. Hairlines only (1px), no thick borders; tier shown as a
2px tinted left edge on queue cards at 60% opacity.

## 5. Elevation & light

Four levels, all built from hairlines and soft black shadows — never a glow on a panel:

| Level | Surface | Treatment |
|---|---|---|
| L0 — field | body / root | `#090B0F` ink + one radial wash `#1B2028` at 50% -20% → transparent 62–68% |
| L1 — glass | cards, rails, tiles, panels | glass 4.5% white + blur(18px) + 1px `--line`; shadow `0 1px 0 rgba(255,255,255,0.06) inset, 0 18px 40px rgba(0,0,0,0.35)` |
| L2 — raised glass | drawer, sheet, toast | glass-strong 7.5% white + blur(22px); shadow `0 24px 70px rgba(0,0,0,0.55)` |
| L3 — white object | QR card, toast pill | `#FFFFFF` block, 22px radius, `0 20px 60px rgba(0,0,0,0.55)` — the only bright object on its screen |

- Highlight (primary) button: `inset 0 1px 0 rgba(255,255,255,0.6), 0 6px 20px rgba(232,235,239,0.16)`.
- Active queue card: 1px `--line-strong` + `inset 0 1px 0 rgba(255,255,255,0.12), 0 12px 30px rgba(0,0,0,0.3)`.
- Lyric bloom: `text-shadow: 0 0 60px rgba(232,235,239,0.14)` on the current line only.
- Brand dot / mic-live dot: 6–9px soft-white or `--ok` dot with `0 0 18px` halo.

## 6. Motion

- Ease: `cubic-bezier(0.2, 0, 0, 1)`; durations 180–240ms; nothing bounces.
- Preparing / transition bar: 2px hairline track with a soft white segment sliding 1.6s ease-in-out both directions.
- Lyric line change: 200ms cross-fade, current line settles with a 4px rise and bloom fade-in.
- Glass blur transitions on drawer/sheet open (fade + 12px translate), 220ms.
- Respect `prefers-reduced-motion`: opacity-only transitions, no blur transitions, no slide/rise.

## 7. TV legibility rules

- Minimum readable size on TV: 24px meta, 38px secondary lyric lines, 68px current lyric at 1920w.
- Current lyric is `#F2F4F7` at 600 weight — never lighter than 500 for lyrics on TV.
- Muted text never smaller than 22px on TV and never darker than `#8C94A1`.
- Keep glass tint ≤ 7.5% white and always over the ink field (never over video or QR).
- Max two families on TV (Inter Tight + Inter) plus mono for room code/URL.
- Lyric stack shows three lines maximum; the current line gets `text-wrap: balance` and at most two lines
  before wrapping (1920w: ~18–20 characters per line at 118px).
- Queue cards truncate with ellipsis on one line each (title, artist); never let the rail scroll horizontally
  on a TV — `flex: 1 1 0; min-width: 0` cards shrink instead.

## 8. Phone touch targets

- Minimum 48×48px hit area; primary buttons 52px tall, 12px radius, soft-white fill with ink text.
- Sticky search row 56px tall, glass input with visible hairline, soft-white Search button.
- Search result rows min-height 84px; thumbnails 112×63 with 10px radius, hairline border.
- Bottom sheet: `--glass-strong` panel with hairline top edge, 22px top radius, safe-area padding.

## 9. Component styles

- **Primary button:** `#E8EBEF` fill, `#0B0D11` text, 12px radius, 600 weight; hover `#FFFFFF`.
- **Secondary button:** glass fill with 1px `--line` border; hover raises border to `--line-strong`.
- **Ghost:** transparent; text muted → `--text` on hover.
- **Badge:** glass pill, 1px tier-color border at 45% alpha, tier-color text at 90% intensity, 999px.
- **Queue card:** glass panel, 2px tier left edge, radius 16px, index numeral in `--muted` mono; active card
  gets `--line-strong` outline + soft white inner top highlight, plus a tiny `Now` chip (12px uppercase,
  `--line-strong` border).
- **Lyrics block:** three-line stack centered; current line soft white with bloom; prev/next muted.
- **Now-singing card:** glass card with "Now singing" small uppercase muted label, title 600, artist muted.
- **Mic pill:** glass pill with an 8px `--ok` dot (`Mics 1 + 2 live`); tier badges carry tier-colored text and
  border only, no dot.
- **QR card:** white, 22px radius, 16px padding; the lobby keeps the QR as the only bright object, everything
  else is ink/glass.
- **Toast:** `--glass-strong` pill with soft-white text and 1px `--line-strong` border.
- **Progress (preparing / updates):** 2px hairline track with 38–40% soft-white sliding segment; width
  transitions 0.12s linear when numeric.
- **Meter (mic):** 6px pill track `rgba(255,255,255,0.06)` with 1px `--line` border, soft-white (`--accent`)
  fill; keep the real meter behavior from `mic-panel.js`.

## 10. Surface notes

- **Host `/host` — player (now playing):** ink stage with glass top bar, glass side rail (16:9 video frame with
  1px hairline + now-singing card), glass queue rail footer. Stage: meta line (tier badge + `Song · Artist`),
  centred three-line lyric stack. Almost everything is tone-on-tone; the lyrics are the bright focal point.
  Top bar: brand + room chip + guest URL, mic pill, `Cast display`, `Pause/Resume`, `Skip`, `Setup`,
  `Microphones`.
- **Host `/host` — lobby (idle / attract, no song playing):** side rail hidden; white QR card on the left with
  the join copy beside it (eyebrow `SingSong host`, "Scan to add a song", mono guest URL, room note, step
  chips); the queue footer shows the muted empty-queue line. Top bar has no Pause/Skip.
- **Host `/host` — transition (preparing; `now.phase !== "ready"`, between songs):** side rail hidden;
  eyebrow "Preparing song", song title (Inter Tight 600, 6.2rem), artist muted, a 2px hairline track with a
  soft-white sliding segment, the phase label (`Finding lyrics…` / `Finding instrumental…` / `Checking sync…`),
  and a glass "Skip this song" button; queue cards carry the tier-wait `Waiting` badge. The queue rail is
  visible in the same frame — this single mock covers the transition and the queue state.
- **Host `/host` — prompt (no lyrics found; `tier === "no_lyrics"`):** centred glass prompt card on the ink
  field, 22px radius, 1px `--line-strong` hairline, title Inter Tight 600, muted body, primary `Skip song`
  (soft-white) + ghost `Play anyway`. No dedicated canvas mock (same tokens as the preparing draft).
- **`/display` + Cast receiver:** same tokens; lyric clamp up to 7.6rem, queue footer hairline only, lobby QR
  left with generous negative space, no side rail. Player: centred meta line (tier badge + `Song · Artist`),
  lyric stack 44 / 121 / 46px at 1920; lobby: eyebrow `SingSong`, "Scan to add a song", mono URL,
  `Room K7QP · phones on the same Wi-Fi`. Same lobby/player/preparing/prompt states on the Cast web receiver
  (`cast/receiver/index.html` + `display.css`).
- **Guest phone:** ink background with glass cards; soft-white primary buttons; tier shown only via a subtle
  2px left edge and a small tinted badge; header `SingSong` eyebrow + "Pick a song" title + `Room K7QP` pill;
  now strip; sticky search row with `Search` soft-white button; result rows with 112×63 black thumbs; `Up next`
  cards with badge and `Remove`.
- **Setup page:** step panels as glass cards; `Done` chips in `--ok` tint; join-info aside glass panel with
  white QR; banner line above the steps.
- **Desktop control center:** 3 glass stat tiles, one soft-white primary action (`Start party`), ghost/secondary
  buttons, updates panel glass with a soft-white progress bar, settings & support glass panel, about glass
  panel, data-path footer line.

## 11. `--ss-*` implementation tokens (Task 23 parity test)

The design-update card's `tests/web/design-tokens.test.mjs` requires these 15 tokens with identical values in
`singsong/web/static/app.css`, `cast/receiver/display.css` and `desktop/src/styles.css`:

| Token | Midnight Minimal value |
|---|---|
| `--ss-bg` | `#090B0F` |
| `--ss-surface` | `#12151B` |
| `--ss-surface-2` | `#1A1E26` |
| `--ss-text` | `#F2F4F7` |
| `--ss-muted` | `#8C94A1` |
| `--ss-line` | `rgba(255, 255, 255, 0.08)` |
| `--ss-accent` | `#E8EBEF` |
| `--ss-accent-contrast` | `#0B0D11` |
| `--ss-ok` | `#8FC9A6` |
| `--ss-warn` | `#D6C38B` |
| `--ss-bad` | `#E39191` |
| `--ss-font-display` | `"Inter Tight", "Inter", ui-sans-serif, system-ui, "Segoe UI", sans-serif` |
| `--ss-font-body` | `"Inter", ui-sans-serif, system-ui, "Segoe UI", sans-serif` |
| `--ss-radius-card` | `16px` |
| `--ss-radius-pill` | `999px` |

Additional local tokens used by the glass system: `--ss-glass: rgba(255,255,255,0.045)`,
`--ss-glass-strong: rgba(255,255,255,0.075)`, `--ss-line-strong: rgba(255,255,255,0.16)`,
`--ss-accent-2: #A9B6C7`, `--ss-font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace`.

## 12. Do / Don't

- Do keep color almost absent: grayscale first, tier hues as small desaturated signals only.
- Do rely on hairlines, spacing, and one bright focal element per screen.
- Don't add gradients (other than the body wash), glows on panels, or any saturated accent.
- Don't use pure white (#FFFFFF) for large surfaces or body text — use `#F2F4F7` / `#E8EBEF`.
- Don't exceed 7.5% white tint on glass; beyond that it reads gray instead of glass.
- Don't let the redesign change behavior: every ID/class/JS hook in the shipped app stays.
