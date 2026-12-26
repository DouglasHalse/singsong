# Design System — Midnight Minimal (`midnight-minimal`)

**Status:** chosen by Douglas on 2026-12-26 as the SingSong visual direction (final design approval pending —
`docs/design/README.md`). This file is the chosen system; `.superdesign/design-system.md` currently documents
the shipped functional-UI baseline and takes this system's content in Task 22 step 7.

**Direction:** Monochrome ink and glass, soft restrained highlights, quiet premium control-room feel.
Almost no color: grayscale typography, frosted glass panels over a deep ink field, thin light hairlines,
one soft white highlight for primary actions. Calm, precise, expensive.

## 1. Palette

| Token | Hex | Usage |
|---|---|---|
| `--bg` | `#090B0F` | deep neutral ink page background |
| `--bg-glow` | radial at 50% -20%, `#1B2028` → `#090B0F` 62% | very soft top light wash |
| `--glass` | `rgba(255, 255, 255, 0.045)` + `backdrop-filter: blur(18px)` | glass panels over the ink field |
| `--glass-strong` | `rgba(255, 255, 255, 0.075)` + blur(22px) | raised glass (drawer, sheet, modal) |
| `--surface-solid` | `#12151B` | opaque fallback / cards where blur is not possible |
| `--line` | `rgba(255, 255, 255, 0.08)` | light hairline borders |
| `--line-strong` | `rgba(255, 255, 255, 0.16)` | active hairline |
| `--text` | `#F2F4F7` | primary text (soft white) |
| `--muted` | `#8C94A1` | secondary text, artist lines, hints |
| `--accent` | `#E8EBEF` | soft white highlight: primary buttons, focus ring, room code |
| `--accent-ink` | `#0B0D11` | text on highlight fills |
| `--accent2` | `#A9B6C7` | cool gray-blue for secondary emphasis / links |
| `--ok` | `#8FC9A6` | verified tier, success (desaturated green) |
| `--bad` | `#E39191` | error, no-lyrics tier (desaturated red) |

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
| tier colors (table above) | `#12151B` surface | 5.46–10.48 | AA/AAA |

Glass note: glass panels over `--bg` composite to roughly `#1A1D23` (4.5% white over `#090B0F`), on which
`#F2F4F7` is 15.4:1 and `#8C94A1` is 5.6:1 — still AA. Keep glass tint ≤ 7.5% white.

## 2. Typography

- **Display / UI:** `"Inter Tight", "Inter", ui-sans-serif, system-ui, "Segoe UI", sans-serif` — weights
  500–650, tight tracking (-0.02em to -0.035em) for large headings.
- **Body / lyrics:** `"Inter", ui-sans-serif, system-ui, "Segoe UI", sans-serif` — weights 400–650.
- **Mono (room code, URL, timers):** `"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace`.
- **Loading:** Google Fonts `<link>` for Inter Tight (500;600), Inter (400;600), JetBrains Mono (500).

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
| top bar brand | 1.35rem | 600 Inter Tight | "SingSong" with a 6px soft-white dot |

### Other surfaces

- Guest phone: header title 1.75rem Inter Tight 600; body 1rem Inter; buttons 0.95rem 600.
- Setup page: h1 2.1rem Inter Tight; step h2 1.2rem 600; body 0.92rem.
- Desktop control center: h1 1.9rem Inter Tight; tile values 0.95rem 600; labels 0.72rem uppercase muted.

## 3. Spacing & layout

- 4px base scale: 4, 8, 12, 16, 20, 24, 32, 48.
- Host shell grid: 68px top bar (transparent glass with bottom hairline); stage `1fr` / side rail
  `minmax(300px, 26vw)`; queue rail `minmax(150px, 21vh)` glass footer. Stage padding 28px 40px.
- Negative space is the point: the lyric stack is centered (both axes) with generous gap
  (clamp(20px, 3vh, 36px)); no decorative ornaments, no background patterns.
- Glass panels: `background: rgba(255,255,255,0.045); backdrop-filter: blur(18px); border: 1px solid rgba(255,255,255,0.08);`
  — side rail cards, drawer, bottom sheet, desktop tiles, setup panels.
- A single 1px vertical hairline may separate stage and side rail; queue footer separated by a hairline only.
- Active state: instead of color, use a 1px `--line-strong` outline plus a soft white inner glow
  (`inset 0 1px 0 rgba(255,255,255,0.12)`).

## 4. Radii & borders

`10px` inputs/small buttons · `12px` buttons · `16px` glass cards & queue cards · `22px` drawer, sheet,
prompt card, QR card · `999px` badges, progress, chips. Hairlines only (1px), no thick borders; tier shown as a
2px tinted left edge on queue cards at 60% opacity.

## 5. Shadows & light

- Glass card: `0 1px 0 rgba(255,255,255,0.06) inset, 0 18px 40px rgba(0,0,0,0.35)`
- Raised glass (drawer/sheet): `0 24px 70px rgba(0,0,0,0.55)`
- Highlight button: `inset 0 1px 0 rgba(255,255,255,0.6), 0 6px 20px rgba(232,235,239,0.16)`
- Lyric bloom: `text-shadow: 0 0 60px rgba(232,235,239,0.14)`
- QR card: white card with `0 20px 60px rgba(0,0,0,0.55)` — the only white block on the screen.

## 6. Motion

- Ease: `cubic-bezier(0.2, 0, 0, 1)`; durations 180–240ms; nothing bounces.
- Preparing bar: 2px hairline track with a soft white segment sliding 1.6s ease-in-out both directions.
- Lyric line change: 200ms cross-fade, current line settles with a 4px rise and bloom fade-in.
- Glass blur transitions on drawer/sheet open (fade + 12px translate), 220ms.
- Respect `prefers-reduced-motion`: opacity-only transitions, no blur transitions.

## 7. TV legibility rules

- Minimum readable size on TV: 24px meta, 38px secondary lyric lines, 68px current lyric at 1920w.
- Current lyric is `#F2F4F7` at 600 weight — never lighter than 500 for lyrics on TV.
- Muted text never smaller than 22px on TV and never darker than `#8C94A1`.
- Keep glass tint ≤ 7.5% white and always over the ink field (never over video or QR).
- Max two families on TV (Inter Tight + Inter) plus mono for room code/URL.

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
  gets `--line-strong` outline + soft white inner top highlight.
- **Lyrics block:** three-line stack centered; current line soft white with bloom; prev/next muted.
- **Now-singing card:** glass card with "Now singing" small uppercase muted label, title 600, artist muted.
- **QR card:** white, 22px radius, 16px padding; the lobby keeps the QR as the only bright object, everything
  else is ink/glass.
- **Toast:** `--glass-strong` pill with soft-white text and 1px `--line-strong` border.

## 10. Surface notes

- **Host `/host`:** ink stage with glass top bar, glass side rail (video frame with 1px hairline + now card),
  glass queue footer. Almost everything is tone-on-tone; the lyrics and QR are the bright focal points.
- **Host lobby (`/host`, no song playing):** side rail hidden; white QR card on the left with the join copy
  beside it (eyebrow, "Scan to add a song", mono guest URL, room note, step chips); the queue footer shows
  the muted empty-queue line.
- **Host preparing (`/host`, song in flight):** side rail hidden; eyebrow "Preparing song", song title
  (Inter Tight 600, 6.2rem), artist muted, a 2px hairline track with a soft-white sliding segment, the phase
  label, and a glass "Skip this song" button; queue cards carry the tier-wait "Waiting" badge.
- **`/display` + Cast receiver:** same tokens; lyric clamp up to 7.6rem, queue footer hairline only, lobby QR
  centered-left with generous negative space, no side rail.
- **Guest phone:** ink background with glass cards; soft-white primary buttons; tier shown only via a subtle
 2px left edge and a small tinted badge.
- **Setup page:** step panels as glass cards; Done chips in `--ok` tint; join-info aside glass panel with white QR.
- **Desktop control center:** 3 glass stat tiles, one soft-white primary action, update panel glass with a
  soft-white progress bar; everything else ghost buttons.

## 11. Do / Don't

- Do keep color almost absent: grayscale first, tier hues as small desaturated signals only.
- Do rely on hairlines, spacing, and one bright focal element per screen.
- Don't add gradients (other than the body wash), glows on panels, or any saturated accent.
- Don't use pure white (#FFFFFF) for large surfaces or body text — use `#F2F4F7` / `#E8EBEF`.
- Don't exceed 7.5% white tint on glass; beyond that it reads gray instead of glass.
