# Design System — Stage Lights (`stage-lights`)

**Direction:** Warm amber and coral spotlights on deep ink. An oversized lyric stage that feels theatrical
but stays readable from across the room. Think a dim jazz club: velvet darkness, warm pools of light, one
hero line under a spotlight.

## 1. Palette

| Token | Hex | Usage |
|---|---|---|
| `--bg` | `#120906` | deep warm ink page background |
| `--bg-glow` | radial at 15% -10%, `#3A1B0E` → `#120906` 60% | warm spotlight wash from top-left |
| `--surface` | `#1D0F09` | cards, panels, queue rail cards |
| `--surface2` | `#2C1710` | buttons, inputs, nested rows, index bubbles |
| `--line` | `rgba(255, 196, 128, 0.14)` | warm hairline borders |
| `--text` | `#FFF4E6` | primary text (warm cream) |
| `--muted` | `#D3B39A` | secondary text, artist lines, hints |
| `--accent` | `#FFB347` | amber: primary buttons, eyebrows, room code, lyric under-glow |
| `--accent-ink` | `#1A0D05` | text on amber fills |
| `--accent2` | `#FF6B5A` | coral: active/playing marker, progress bar, hover highlights |
| `--accent2-ink` | `#1A0D05` | text on coral fills |
| `--ok` | `#8CE0A8` | verified tier, success |
| `--bad` | `#FF8A80` | error, no-lyrics tier |

### Tier palette

| Tier | Hex | Contrast on `--surface` |
|---|---|---|
| verified | `#8CE0A8` | 11.87 |
| unverified | `#FFC857` | 12.14 |
| vocal | `#8FB8FF` | 9.31 |
| plain | `#CDB8FF` | 10.58 |
| none | `#FF8A80` | 8.18 |
| wait | `#B9A79B` | 8.06 |

### Contrast-verified text pairs (WCAG 2.x)

| Foreground | Background | Ratio | Verdict |
|---|---|---|---|
| `#FFF4E6` text | `#120906` bg | 18.11 | AAA |
| `#FFF4E6` text | `#1D0F09` surface | 17.19 | AAA |
| `#FFF4E6` text | `#2C1710` surface2 | 15.63 | AAA |
| `#D3B39A` muted | `#120906` bg | 10.01 | AAA |
| `#D3B39A` muted | `#1D0F09` surface | 9.50 | AAA |
| `#D3B39A` muted | `#2C1710` surface2 | 8.64 | AAA |
| `#FFB347` accent | `#120906` bg | 11.05 | AAA |
| `#FFB347` accent | `#1D0F09` surface | 10.49 | AAA |
| `#1A0D05` on `#FFB347` amber fill | — | 10.68 | AAA |
| `#FF6B5A` coral | `#1D0F09` surface | 6.67 | AA |
| `#FF6B5A` coral | `#120906` bg | 7.03 | AAA |
| `#1A0D05` on `#FF6B5A` coral fill | — | 6.80 | AA |
| tier colors (table above) | `#1D0F09` surface | 8.06–12.14 | AA/AAA |

## 2. Typography

- **Display / lyrics:** `"Fraunces", "Iowan Old Style", Georgia, "Times New Roman", serif` — soft "old style"
  serif with optical size axis; weight 700–900. Theatrical, warm, still very legible at 100px+.
- **Body / UI:** `"Manrope", ui-sans-serif, system-ui, "Segoe UI", sans-serif` — weight 500–800, tight
  uppercase labels for kickers.
- **Mono (room code, URL, timers):** `"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace`.
- **Loading:** Google Fonts `<link>` for Fraunces (opsz, wght 700;900), Manrope (500;700;800), JetBrains
  Mono (600). Fallback stacks as above.

### TV host / display scale (1920×1080)

| Role | Size | Weight | Notes |
|---|---|---|---|
| current lyric | clamp(3rem, 6.4vw, 7.5rem) | 900 | cream `#FFF4E6`, line-height 1.05, letter-spacing -0.02em, warm amber text-shadow `0 0 90px rgba(255,179,71,.35)`, text-wrap balance |
| previous lyric | clamp(1.5rem, 2.6vw, 2.8rem) | 600 | muted, opacity .55, italic optional |
| next lyric | clamp(1.6rem, 2.8vw, 3rem) | 650 | muted, opacity .8 |
| song title in top-of-stage meta | 1.1rem–1.5rem | 700 | muted |
| tier badge | 0.82rem–1rem | 800 | uppercase, 0.08em tracking |
| lobby headline | clamp(3rem, 6.5vw, 7rem) | 900 | "Scan to add a song" |
| guest URL | clamp(1.1rem, 1.8vw, 1.8rem) | 600 mono | amber |
| queue card title | 1rem–1.15rem | 750 | cream |
| queue card artist | 0.85rem–0.95rem | 600 | muted |
| top bar brand | 1.5rem | 800 | "SingSong" in Fraunces + small amber spotlight dot |

### Other surfaces

- Guest phone: page title 1.8rem Fraunces 800; body 1rem Manrope; result title 0.98rem 750; buttons 0.95rem 800.
- Setup page: h1 2.2rem Fraunces; step h2 1.3rem Manrope 800; body 0.92rem.
- Desktop control center (760×660): h1 2rem Fraunces; tile value 0.95rem 750; buttons 0.9rem 800.

## 3. Spacing & layout

- 4px base scale: 4, 8, 12, 16, 20, 24, 32, 40, 56.
- Host shell grid (same topology as today): 72px top bar; stage `1fr` / side rail `minmax(300px, 27vw)`;
  queue rail `minmax(150px, 23vh)`. Stage padding 28px 40px; queue rail padding 16px 40px 22px.
- The lyric stage owns the screen: the current line is the largest thing on the TV; generous vertical rhythm
  between prev / current / next (clamp(18px, 2.8vh, 34px)).
- Spotlight motif: a soft radial amber glow behind the lyric block (top-center ellipse, ~55% opacity peak),
  and a 2px coral "now playing" underline on the active queue card.
- QR card: white card with 20px padding, radius 28px, subtle warm shadow; steps as outlined amber pills.

## 4. Radii & borders

`10px` tiny buttons · `14px` buttons/inputs · `16px` chips/badges (999px for pills) · `20px` cards &
queue items · `28px` QR card, prompt card, bottom sheet · `999px` progress bars.
Borders are 1px `rgba(255,196,128,0.14)`; active/focused elements get a 2px amber ring or a 4px coral left strip.

## 5. Shadows & glow

- Card shadow: `0 18px 50px rgba(0,0,0,0.45)`
- QR card: `0 30px 90px rgba(0,0,0,0.5), 0 0 120px rgba(255,179,71,0.12)`
- Primary button: `0 10px 30px rgba(255,179,71,0.28)`
- Spotlight glow behind lyrics: `radial-gradient(closest-side, rgba(255,179,71,0.18), transparent)`
- Lyric text-shadow: `0 0 90px rgba(255,179,71,0.35)`

## 6. Motion

- Ease: `cubic-bezier(0.22, 1, 0.36, 1)` for entrances, `ease-out` for hovers; durations 160–260ms.
- Preparing bar: coral→amber gradient bar with slow breathing glow (`box-shadow` pulse 1.6s infinite alternate).
- Lyric line change: current line fades/rises in from 12px below over 220ms; prev/next cross-fade 180ms.
- Spotlight beams in lobby: two very soft, slow-drifting radial gradients (18s loop, 4% opacity drift) — pure CSS,
  no images.
- Respect `prefers-reduced-motion`: freeze beams, use opacity-only lyric changes.

## 7. TV legibility rules

- Minimum readable size on TV: 24px for meta text, 40px for secondary lyric lines, 72px for current lyric at 1920w.
- Never place lyric text over busy imagery: lyric stage sits on solid `--bg` with the radial glow only.
- Contrast handheld check: current lyric cream on `#120906` is 18:1; never drop muted below `#D3B39A`.
- Max 2 font families visible on TV (Fraunces + Manrope); mono only for room code and URL.
- No thin weights below 500 on TV; display serif always ≥ 700.

## 8. Phone touch targets

- Minimum 48×48px hit area for all tappable rows/buttons; primary buttons 52px tall.
- Bottom sheet bottom padding respects `env(safe-area-inset-bottom)` + 20px.
- Sticky search row stays 56px tall with a 16px-radius input and 48px amber Search button.
- Search result rows min-height 84px (thumbnail 112×63, radius 12px).

## 9. Component styles

- **Primary button:** amber `#FFB347` fill, `--accent-ink` text, 14px radius, 12px 20px padding, Manrope 800.
- **Ghost button:** transparent, 1px warm line border, muted→cream on hover.
- **Badge:** tier color at 12% fill, 50% border, tier-colored text, uppercase 0.08em, radius 999px.
- **Queue card:** `--surface`, 1px line, 4px left border in tier color, radius 20px, index bubble in `--surface2`
  with amber numeral.
- **Lyrics block:** three stacked lines, centered vertically in stage; current line in Fraunces 900 cream with
  amber glow; prev/next in Manrope 600/650 muted.
- **Now-singing card (side rail):** "Now singing" eyebrow in amber uppercase, title Fraunces 800, artist muted,
  tier badge; 16:9 video frame above with 2px warm border and coral corner dot when playing.
- **QR card:** white, 28px radius, 20px padding; lobby headline Fraunces 900; guest URL amber mono.
- **Toast:** dark `--surface2` pill with amber left dot (keep dark, unlike current white toast).

## 10. Surface notes

- **Host `/host`:** hero = lyric stage. Top bar: Fraunces wordmark + amber spotlight dot, room chip mono amber,
  muted join hint, ghost controls. Side rail: 16:9 video frame + now card. Queue rail: cream titles on ink
  cards with tier strips; active card gets coral underline and tiny "NOW" chip.
- **`/display` + Cast receiver:** same tokens; bigger lyric clamps (current up to 8rem), no top bar, queue
  footer min 100px, lobby with large QR + "Scan to add a song".
- **Guest phone:** ink background with a warm top glow; oxblood-free — amber primary buttons; cards `--surface`.
- **Setup page:** step panels with amber step numerals ("01", "02", "03") in Fraunces; Done chips in `--ok`;
  sticky join-info aside with white QR card.
- **Desktop control center:** 3 tiles, amber primary action, update panel with coral progress bar.

## 11. Do / Don't

- Do keep the warm spotlight glow subtle — it frames the lyric, never competes with it.
- Do keep all text warm (cream, not pure white).
- Don't use cool blues/greens as surface colors; greens are reserved for verified/success only.
- Don't add more than two hues: amber + coral on deep ink. Tier colors are the only other accents.
- Don't use Fraunces below 700 weight on TV.
