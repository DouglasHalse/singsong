# Design System — Vinyl Lounge (`vinyl-lounge`)

**Direction:** Cream paper and oxblood editorial retro. A record-sleeve sleeve-and-label aesthetic: display
serif headlines, clean body type, gold hairlines, generous margins, liner-note details. Warm, analog,
grown-up — the karaoke lounge after hours, not a nightclub.

## 1. Palette

| Token | Hex | Usage |
|---|---|---|
| `--bg` | `#F4EADB` | cream paper page background |
| `--bg-grain` | repeating linear-gradient (0deg, rgba(43,27,20,0.035) 0 1px, transparent 1px 4px) | faint paper ruling across the stage |
| `--surface` | `#FBF4E8` | sleeve cards, panels, queue cards |
| `--surface2` | `#EADBC4` | inner-sleeve rows, inputs, index bubbles |
| `--line` | `rgba(43, 27, 20, 0.18)` | ink hairline borders |
| `--ink` | `#2B1B14` | primary text (espresso) |
| `--muted` | `#6B5546` | secondary text, artist lines, hints |
| `--accent` | `#7B1E2B` | oxblood: primary buttons, eyebrows, room code block, side rail panel |
| `--accent-ink` | `#FBF4E8` | text on oxblood fills |
| `--gold` | `#8A6414` | text-safe gold (labels, room code on paper) |
| `--gold-deco` | `#C79A3C` | decorative rules, hairline double borders, fills only (never text on cream) |
| `--ok` | `#2F6B45` | verified tier, success |
| `--bad` | `#9E2B2B` | error, no-lyrics tier |

### Tier palette

| Tier | Hex | Contrast on `--surface` |
|---|---|---|
| verified | `#2F6B45` | 5.80 |
| unverified | `#8A5A12` | 5.41 |
| vocal | `#274C7A` | 8.00 |
| plain | `#4C3A6B` | 9.04 |
| none | `#9E2B2B` | 6.78 |
| wait | `#7A6A5C` | 4.75 |

### Contrast-verified text pairs (WCAG 2.x)

| Foreground | Background | Ratio | Verdict |
|---|---|---|---|
| `#2B1B14` ink | `#F4EADB` bg | 13.89 | AAA |
| `#2B1B14` ink | `#FBF4E8` surface | 15.13 | AAA |
| `#2B1B14` ink | `#EADBC4` surface2 | 12.15 | AAA |
| `#6B5546` muted | `#F4EADB` bg | 5.85 | AA |
| `#6B5546` muted | `#FBF4E8` surface | 6.37 | AA |
| `#6B5546` muted | `#EADBC4` surface2 | 5.12 | AA |
| `#7B1E2B` oxblood | `#F4EADB` bg | 8.55 | AAA |
| `#7B1E2B` oxblood | `#FBF4E8` surface | 9.31 | AAA |
| `#FBF4E8` on `#7B1E2B` oxblood fill | — | 9.31 | AAA |
| `#7B1E2B` oxblood | `#EADBC4` surface2 | 7.48 | AAA |
| `#8A6414` gold text | `#FBF4E8` surface | 4.91 | AA |
| `#8A6414` gold text | `#F4EADB` bg | 4.51 | AA (large / labels only) |
| `#2B1B14` ink on `#C79A3C` deco gold fill | — | 6.39 | AA |
| tier colors (table above) | `#FBF4E8` surface | 4.75–9.04 | AA/AAA |

Rule: `#C79A3C` deco gold is never used for text on cream (2.96) — only for rules, double-line borders,
badge fills carrying ink text, and small ornaments.

## 2. Typography

- **Display / headlines / lyric current line:** `"DM Serif Display", Georgia, "Times New Roman", serif`
  (single 400 weight; size does the work). Editorial, high-contrast, warm.
- **Body / UI:** `"Source Sans 3", ui-sans-serif, system-ui, "Segoe UI", sans-serif` — weights 400–700;
  small-caps labels via `text-transform: uppercase; letter-spacing: 0.12em`.
- **Mono (room code, URL, times):** `"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace`.
- **Loading:** Google Fonts `<link>` for DM Serif Display (400), Source Sans 3 (400;600;700), IBM Plex Mono (500).

### TV host / display scale (1920×1080)

| Role | Size | Weight | Notes |
|---|---|---|---|
| current lyric | clamp(3.2rem, 6.6vw, 7.8rem) | 400 DM Serif Display | espresso ink `#2B1B14`, line-height 1.06, letter-spacing -0.015em, no glow — warm soft shadow `0 2px 0 rgba(123,30,43,0.12)` for print feel |
| previous lyric | clamp(1.5rem, 2.6vw, 2.8rem) | 400 serif | muted, opacity .55 |
| next lyric | clamp(1.6rem, 2.8vw, 3rem) | 400 serif | muted, opacity .8 |
| stage meta (song · artist) | 1.15rem–1.5rem | 400 serif italic | muted |
| tier badge | 0.78rem–0.92rem | 700 Source Sans 3 | uppercase 0.12em, pill with tier-color beaded border |
| lobby headline | clamp(3rem, 6.2vw, 6.8rem) | 400 serif | "Scan to add a song" |
| guest URL | clamp(1.05rem, 1.7vw, 1.7rem) | 500 mono | oxblood `#7B1E2B` |
| queue card title | 1rem–1.15rem | 600 Source Sans 3 | ink |
| queue card artist | 0.85rem–0.95rem | 400 | muted |
| top bar brand | 1.6rem | 400 serif | "SingSong" + gold "EST. 2026"-style sublabel chip optional |

### Other surfaces

- Guest phone: header title 1.9rem DM Serif Display; body 1rem Source Sans 3; buttons 0.95rem 700.
- Setup page: h1 2.3rem serif; step h2 1.3rem 700 Source Sans 3; step numerals ("01/02/03") 2rem serif oxblood.
- Desktop control center: h1 2.1rem serif; tile labels small-caps muted; values 0.95rem 700.

## 3. Spacing & layout

- 4px base scale: 4, 8, 12, 16, 20, 24, 32, 48, 64.
- Host shell grid: 76px top bar; stage `1fr` / side rail `minmax(300px, 26vw)`; queue rail `minmax(150px, 22vh)`.
  Stage padding 32px 48px; queue rail padding 16px 48px 22px.
- The stage is a record sleeve: cream paper with faint horizontal ruling, a double oxblood rule (2px + gap
  4px + 1px) along the top of the stage; generous left margin (48px) and clear vertical rhythm.
- Side rail is an oxblood panel (`--accent`) with cream text: 16:9 video frame with 6px cream mat border,
  "Now singing" liner card in cream on oxblood (title serif, artist italic muted-oxblood cream tint
  `rgba(251,244,232,0.82)`), tier badge on cream.
- Queue rail reads like liner notes: each card is a cream "sleeve entry" with a 1px ink hairline, 4px tier
  left strip, serif index numeral (41px) and dotted leader line between title and badge.
- QR card: cream card framed in oxblood with gold corner ornaments, radius 8px (editorial, less rounded).
- Lobby copy sits on paper: eyebrow small-caps gold, headline serif ink, guest URL oxblood mono,
  steps as gold-outlined chips.

## 4. Radii & borders

`6px` inputs/small buttons · `8px` buttons, badges, QR card · `10px` cards/queue cards · `16px` bottom sheet
top corners · `999px` only for tiny status dots and step chips.
Borders are decisive: 1px ink hairlines plus 2px oxblood rules and 1px gold double-rules. No glowing borders.

## 5. Shadows & elevation

- Paper card shadow: `0 1px 0 rgba(43,27,20,0.06), 0 10px 24px rgba(43,27,20,0.10)` (soft, print-like)
- QR card: `0 16px 40px rgba(43,27,20,0.18)`
- Oxblood side panel: `0 20px 50px rgba(43,27,20,0.22)`
- No glows anywhere. Depth comes from hairlines and light shadows.

## 6. Motion

- Ease: `cubic-bezier(0.25, 0.1, 0.25, 1)`; durations 200–300ms (relaxed, analog).
- Preparing bar: oxblood fill sweeping over a gold track at 1.4s ease-in-out; no pulse.
- Lyric line change: 240ms cross-dissolve with a 6px upward drift for the incoming current line.
- Record rotation motif (optional, subtle): a 28px oxblood vinyl disc beside "Now singing" that rotates
  12s linear infinite while playing.
- Respect `prefers-reduced-motion`: freeze the disc and bar; opacity-only lyric change.

## 7. TV legibility rules

- Minimum readable size on TV: 26px meta, 40px secondary lyric lines, 72px current lyric at 1920w.
- Lyrics always espresso ink on cream — never oxblood for the current lyric (oxblood is for labels and accents).
- Serif current lyric is 400 weight; never add text-shadow glow, only the subtle warm print shadow.
- Keep ≥ 48px margins on all TV surfaces; never let text touch the paper edge.
- Max two families on TV (DM Serif Display + Source Sans 3) plus mono for room code/URL.

## 8. Phone touch targets

- Minimum 48×48px hit area; primary buttons 52px tall, 8px radius, oxblood fill.
- Sticky search row 56px tall, cream input with ink hairline, oxblood Search button.
- Search result rows min-height 84px; thumbnails 112×63 with 4px radius and 4px cream mat.
- Bottom sheet: cream panel with double oxblood top rule, 16px top radius, safe-area padding.

## 9. Component styles

- **Primary button:** oxblood `#7B1E2B` fill, cream text, 8px radius, 700 Source Sans 3, uppercase 0.08em;
  hover darkens to `#651722`.
- **Secondary / ghost:** transparent with 1px ink hairline; hover adds 6% ink fill.
- **Badge:** pill with tier-color text and a 1px tier-color border on `--surface2` fill; uppercase 0.12em.
- **Queue card:** cream sleeve entry with 1px hairline, 4px tier left strip, serif index numeral, dotted
  leader, badge right; active card gets oxblood 2px border and a small "ON AIR" gold-fill chip with ink text.
- **Lyrics block:** vertically centered three-line stack; current line espresso serif; prev/next serif muted.
- **Now-singing card:** cream card on oxblood rail; "Now singing" small-caps oxblood; title serif ink;
  artist italic muted; tier badge.
- **QR card:** cream card with 1px oxblood frame + 1px inner gold rule, 8px radius.
- **Toast:** ink `#2B1B14` pill with cream text and gold left dot.

## 10. Surface notes

- **Host `/host`:** paper stage (lyrics hero), oxblood side rail (video frame + now card), liner-note queue
  rail; top bar on paper with double bottom rule; top-bar buttons as small ghost buttons with ink hairlines.
- **`/display` + Cast receiver:** same paper + oxblood tokens; larger lyric clamp (up to 8.2rem); footer queue
  rail as liner notes; lobby QR framed in oxblood with gold double rule.
- **Guest phone:** paper background, oxblood primary actions, `--surface` cards with ink hairlines; header
  small-caps eyebrow in gold, title serif.
- **Setup page:** step panels as "sleeve inserts" with big serif step numerals, Done chip in `--ok`;
  join-info aside is an oxblood panel with cream text and cream QR frame.
- **Desktop control center:** paper shell, oxblood primary button, 3 stat tiles with serif values, update panel
  with oxblood progress bar on gold track.

## 11. Do / Don't

- Do treat every surface like printed record packaging: hairlines, rules, small caps, serif display.
- Do keep oxblood for large blocks/labels and espresso ink for reading text.
- Don't use glows, neon, gradients-on-text or glassmorphism anywhere.
- Don't use rounded-pill buttons or >10px radii on cards — this direction is squarer by design.
- Don't use pure black or pure white; everything is cream and espresso.
