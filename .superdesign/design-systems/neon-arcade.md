# Design System — Neon Arcade (`neon-arcade`)

**Direction:** Electric cyan and magenta on midnight indigo, bold geometric shapes and arcade energy.
Playful and high-energy like a rhythm-game cabinet — confident and graphic, never childish. Chunky panels,
sharp diagonal cuts, glowing outlines, pixel-free (no bitmap fonts, no emoji).

## 1. Palette

| Token | Hex | Usage |
|---|---|---|
| `--bg` | `#06081A` | midnight indigo page background |
| `--bg-glow` | radial at 80% -15%, `#2A1560` → `transparent` | magenta-violet wash top-right |
| `--surface` | `#10153A` | cards, panels, queue cards |
| `--surface2` | `#1B2258` | buttons, inputs, nested rows, index bubbles |
| `--line` | `rgba(34, 225, 255, 0.18)` | cyan hairline borders |
| `--text` | `#F2F6FF` | primary text (cool white) |
| `--muted` | `#A7B6E6` | secondary text, artist lines, hints |
| `--accent` | `#22E1FF` | electric cyan: primary buttons, eyebrows, room code, focus |
| `--accent-ink` | `#03101A` | text on cyan fills |
| `--accent2` | `#FF3DBE` | magenta: active/playing marker, highlights, progress |
| `--accent2-ink` | `#03101A` | text on magenta fills |
| `--accent3` | `#FFE14D` | yellow pop: coin/now badge, small emphasis only |
| `--ok` | `#3DFFA2` | verified tier, success |
| `--bad` | `#FF6B8A` | error, no-lyrics tier |

### Tier palette

| Tier | Hex | Contrast on `--surface` |
|---|---|---|
| verified | `#3DFFA2` | 13.46 |
| unverified | `#FFE14D` | 13.55 |
| vocal | `#7FB6FF` | 8.43 |
| plain | `#C9A6FF` | 8.72 |
| none | `#FF6B8A` | 6.49 |
| wait | `#8E9BC7` | 6.44 |

### Contrast-verified text pairs (WCAG 2.x)

| Foreground | Background | Ratio | Verdict |
|---|---|---|---|
| `#F2F6FF` text | `#06081A` bg | 18.35 | AAA |
| `#F2F6FF` text | `#10153A` surface | 16.30 | AAA |
| `#F2F6FF` text | `#1B2258` surface2 | 13.70 | AAA |
| `#A7B6E6` muted | `#06081A` bg | 9.91 | AAA |
| `#A7B6E6` muted | `#10153A` surface | 8.80 | AAA |
| `#A7B6E6` muted | `#1B2258` surface2 | 7.40 | AAA |
| `#22E1FF` cyan | `#06081A` bg | 12.56 | AAA |
| `#22E1FF` cyan | `#10153A` surface | 11.16 | AAA |
| `#22E1FF` cyan | `#1B2258` surface2 | 9.38 | AAA |
| `#03101A` on `#22E1FF` cyan fill | — | 12.15 | AAA |
| `#FF3DBE` magenta | `#10153A` surface | 5.60 | AA |
| `#FF3DBE` magenta | `#06081A` bg | 6.30 | AA |
| `#03101A` on `#FF3DBE` magenta fill | — | 6.10 | AA |
| tier colors (table above) | `#10153A` surface | 6.44–13.55 | AA/AAA |

Note: cyan text never sits on magenta fill (1.99) — magenta fills always carry `--accent-ink` text.

## 2. Typography

- **Display / lyrics / labels:** `"Chakra Petch", "Trebuchet MS", ui-sans-serif, sans-serif` — squared
  techno-geometric; weights 600–800. Uppercase for labels/eyebrows with 0.1em tracking.
- **Body / UI:** `"Space Grotesk", ui-sans-serif, system-ui, "Segoe UI", sans-serif` — weight 500–700.
- **Mono (room code, URL, timers):** `"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace`.
- **Loading:** Google Fonts `<link>` for Chakra Petch (600;700), Space Grotesk (500;700), JetBrains Mono (600).

### TV host / display scale (1920×1080)

| Role | Size | Weight | Notes |
|---|---|---|---|
| current lyric | clamp(2.8rem, 6vw, 7rem) | 700 Chakra Petch | cool white `#F2F6FF`, UP-original casing (never uppercase lyrics), line-height 1.08, cyan glow `0 0 80px rgba(34,225,255,.4)` + magenta soft shadow `0 0 140px rgba(255,61,190,.25)` |
| previous lyric | clamp(1.4rem, 2.4vw, 2.6rem) | 600 | muted, opacity .55 |
| next lyric | clamp(1.5rem, 2.6vw, 2.8rem) | 600 | muted, opacity .8 |
| stage meta (song · artist) | 1.05rem–1.4rem | 600 | muted, uppercase 0.08em |
| tier badge | 0.8rem–0.95rem | 700 | uppercase, 0.1em tracking |
| lobby headline | clamp(3rem, 6.4vw, 7rem) | 800 | Chakra Petch uppercase "SCAN TO ADD A SONG" |
| guest URL | clamp(1.05rem, 1.7vw, 1.7rem) | 600 mono | cyan |
| queue card title | 0.95rem–1.1rem | 700 | Space Grotesk |
| queue card artist | 0.82rem–0.92rem | 500 | muted |
| top bar brand | 1.5rem | 800 | Chakra Petch uppercase "SINGSONG" with cyan/magenta double slash mark |

### Other surfaces

- Guest phone: header title 1.7rem Chakra Petch 800 uppercase; body 1rem Space Grotesk; buttons uppercase 0.06em.
- Setup page: h1 2.1rem Chakra Petch; step h2 1.25rem; "STEP 1" labels in cyan chips.
- Desktop control center: h1 1.9rem Chakra Petch; tile labels uppercase cyan; values Space Grotesk 700.

## 3. Spacing & layout

- 4px base scale: 4, 8, 12, 16, 20, 24, 32, 48.
- Host shell grid: 68px top bar (with a 3px cyan→magenta gradient bottom rule); stage `1fr` / side rail
  `minmax(300px, 27vw)`; queue rail `minmax(150px, 22vh)` with a stepped "tile" rhythm (cards clipped with
  an 8px corner cut on the top-right using `clip-path`).
- Stage padding 24px 36px; queue rail padding 14px 36px 20px.
- Geometric motifs: diagonal stripe accents (repeating-linear-gradient 45deg, 6px pitch, 6% opacity) inside
  the side rail header strip; chamfered card corners via `clip-path: polygon(0 0, calc(100% - 14px) 0, 100% 14px, 100% 100%, 0 100%)`
  on queue cards and primary panels. Badges stay pill-shaped for legibility.
- Progress bars: 10px tall, 3px radius, cyan→magenta gradient fill with outer glow.

## 4. Radii & borders

`8px` inputs/small buttons · `10px` buttons · `14px` panels/cards (plus corner chamfer where noted) ·
`999px` badges, chips, progress. Borders: 1px cyan-alpha hairlines; active elements get a 2px cyan border +
`box-shadow: 0 0 0 3px rgba(34,225,255,0.18), 0 0 24px rgba(34,225,255,0.35)`.

## 5. Shadows & glow

- Panel glow: `0 0 0 1px rgba(34,225,255,0.12), 0 20px 50px rgba(0,0,0,0.5)`
- Primary button glow: `0 0 24px rgba(34,225,255,0.45)`
- Active queue card: magenta border + `0 0 30px rgba(255,61,190,0.35)`
- QR card: white card with cyan outer glow `0 0 60px rgba(34,225,255,0.25)`
- Lyric glow: cyan `0 0 80px rgba(34,225,255,0.4)` + magenta `0 0 140px rgba(255,61,190,0.25)`

## 6. Motion

- Ease: `cubic-bezier(0.34, 1.56, 0.64, 1)` (slight overshoot) for entrances, `ease-out` hovers; 140–240ms.
- Preparing bar: cyan→magenta gradient bar sweeping with a 1s linear loop; three blinking "loading squares".
- Lyric line change: current line pops in (scale 0.96 → 1, 180ms overshoot) with a quick cyan flash underline
  that fades over 300ms.
- Arcade ticker: the "NOW" chip pulses magenta glow 1.2s infinite alternate.
- Respect `prefers-reduced-motion`: remove overshoot/pulses; keep opacity transitions only.

## 7. TV legibility rules

- Minimum readable size on TV: 24px meta, 38px secondary lyric lines, 68px current lyric at 1920w.
- Lyrics are never uppercase — only labels/headlines use uppercase Chakra Petch.
- Never stack cyan text on magenta or vice-versa; fills use `--accent-ink` text (contrast ≥ 6.1).
- Keep glow halos behind, not around, glyph strokes: keep text shadows ≥ 40px blur.
- Max two families on TV (Chakra Petch + Space Grotesk) plus mono for room code/URL.

## 8. Phone touch targets

- Minimum 48×48px hit area; primary buttons 52px tall, uppercase labels.
- Sticky search row 56px tall; Search button cyan fill with `--accent-ink` text, 48px tall.
- Search result rows min-height 84px, 112×63 thumbnail with 8px radius and 1px cyan hairline.
- Bottom sheet: `--surface` panel with 3px cyan→magenta top rule, 20px radius on top corners.

## 9. Component styles

- **Primary button:** cyan `#22E1FF` fill, `--accent-ink` text, 10px radius, uppercase Chakra Petch 700,
  cyan glow on hover.
- **Secondary / ghost:** transparent with 1px cyan-alpha border; hover adds cyan text + faint cyan fill (8%).
- **Magenta action (destructive/stop):** `#FF3DBE` fill with ink text; used sparingly (e.g. "Stop casting").
- **Badge:** tier color text, 12% fill, 50% border, 999px, uppercase Chakra Petch 700.
- **Queue card:** `--surface` with chamfered top-right corner, 4px left border in tier color, index bubble
  `--surface2` with cyan numeral; active card gets magenta outline + "NOW" yellow chip.
- **Lyrics block:** vertically centered, prev/next muted Space Grotesk 600, current Chakra Petch 700 white
  with cyan/magenta glow.
- **Now-singing card:** header strip with diagonal stripes; title Chakra Petch 700, artist muted, tier badge.
- **QR card:** white 20px-radius card with a corner bracket motif (four cyan L-shaped corners outside the card).
- **Toast:** `--surface2` pill with cyan left bar and ink/white text.

## 10. Surface notes

- **Host `/host`:** hero lyric stage with cyan/magenta glow; top bar with gradient underline; side rail video
  frame (1px cyan border, black inside) + now card; queue rail with chamfered cards and "NOW" chip.
- **`/display` + Cast receiver:** same tokens, larger lyric clamp (up to 7.5rem), queue footer min 100px,
  lobby headline uppercase with corner brackets around QR.
- **Guest phone:** indigo bg with magenta top glow; cyan primary buttons; cards chamfered slightly (10px)
  with hairline borders.
- **Setup page:** step cards with "STEP 1/2/3" cyan chips; Done chip in `--ok`; join-info aside QR with corner
  brackets; Cast card with magenta "OPTIONAL" chip.
- **Desktop control center:** 3 tiles with cyan numerals, cyan primary action, update panel with gradient
  progress bar.

## 11. Do / Don't

- Do keep magenta for active/secondary emphasis only — cyan is the primary action color.
- Do keep shapes geometric (chamfers, hairlines, brackets) and corner radii moderate.
- Don't use comic/pixel/bitmap fonts, emoji or cartoon mascots — playful comes from geometry and glow.
- Don't apply glow to body text smaller than 40px.
- Don't introduce purple/violet surfaces beyond the background wash.
