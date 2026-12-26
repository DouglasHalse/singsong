# SingSong — Design System (baseline: current functional UI)

## Product context

SingSong is a private, LAN-only karaoke host that runs on Douglas's Windows PC and is driven from the TV.
Guests join by scanning a QR code on the TV with their phone (same Wi-Fi), search YouTube for a song, and
add it to the queue. The host machine plays the YouTube video (instrumental where available) through a
dedicated Chrome window, mixes up to two USB microphones into the output, and shows synced lyrics big
enough to read from the sofa. A Cast receiver / `/display` page can mirror lobby, queue and lyrics to a
Chromecast while audio stays on the laptop.

### Surfaces (JTBD)

| Surface | Viewport | Job |
|---|---|---|
| `/host` TV host screen | 1920×1080, full screen, no chrome | Show lobby QR, preparing progress, or the current song's lyrics + queue; host controls in the top bar |
| `/` guest phone | 390×844 | Search, confirm metadata, queue songs, see what is playing |
| `/display` + Cast receiver | 1920×1080 TV | Mirror lobby QR / lyrics / queue for the room (no host controls) |
| `/start` setup | desktop browser | YouTube Premium check, mic selection + meters, network/QR check, optional Cast App ID |
| Desktop control center (Tauri) | 760×660 | Start/stop server, open host/setup windows, autostart, updates, diagnostics |

### Non-negotiables

- TV legibility first: current lyric line must be readable from across a room (current clamp up to 5.6rem
  on host, 7rem on display at 1920×1080).
- Phone touch targets: primary controls ≥ 44px tall (buttons use 10–12px vertical padding + 16px text),
  bottom sheet pinned to the thumb zone.
- Dark stage: the UI is used in dim rooms; backgrounds are near-black ink with a soft radial glow.
- Zero visual chrome on TV while playing — no scrollbars; overflow hidden on host and display bodies.

## Branding & styling (as built)

- **Mood:** dark stage / late-night control room. Ink navy-black surfaces, hairline borders, one warm
  amber accent (`#ffb35c`) used for eyebrows, primary actions, room codes and the lyric glow.
- **Fonts:** system UI sans stack (`ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif`); monospace stack for room codes, URLs, version pills and diagnostics.
  No webfonts are loaded today.
- **Color tokens:** see `.superdesign/init/theme.md` Part 1 for the exact table (`--bg #090b12`,
  `--bg2 #0e1220`, `--panel #131827`, `--panel2 #1b2134`, `--text #f5f7fb`, `--muted #96a0b5`,
  `--line rgba(255,255,255,0.09)`, `--accent #ffb35c`, `--accent-ink #211405`, `--ok #4ade80`,
  `--bad #fb7185`).
- **Page background:** `radial-gradient(1200px 700px at 15% -10%, #1b2440 0, var(--bg) 55%) fixed`.
- **Tier system:** every song carries a quality tier shown as a tinted pill badge and, in queue cards, a
  4px left border: verified `#4ade80`, unverified `#fbbf24`, vocal `#60a5fa`, plain `#c4b5fd`,
  no-lyrics `#fb7185`, waiting `#94a3b8`.
- **Shapes:** radius 12px controls, 14–16px cards, 24px sheets/QR/prompt cards, 999px pills.
  Shadows: QR card `0 30px 80px rgba(0,0,0,.35)`, toast `0 12px 40px rgba(0,0,0,.45)`,
  bottom sheet `0 -24px 70px rgba(0,0,0,.55)`.
- **Borders:** 1px `--line` hairlines; no gradients on surfaces except the body glow, the animated
  preparing bar (`amber → #ff8d6b`) and the mic meter (`green → amber → red`).
- **Status chips & labels:** `.eyebrow` (uppercase amber kicker), `.step-state` (Pending/Done/Off),
  `.badge`.

## Layout structure

- **Host shell:** CSS grid — 64px top bar spanning both columns; stage (`minmax(0,1fr)`) left, side panel
  (`minmax(280px, 28vw)`) right with 16:9 video frame + now-singing card; full-width queue rail at the
  bottom (`minmax(132px, 22vh)`).
- **Guest:** single column max 720px, sticky search row, result rows (112×63 thumbnail), "Up next" list,
  fixed bottom sheet for confirmation.
- **Setup:** two-column max 1120px (steps 1fr / join-info aside 320px sticky).
- **Display:** stage + queue footer rail (min 96px), `.disp-stale` pill top-right when host is silent.
- **Desktop:** single column max 720px: header + version pill, 3 stat tiles, actions, update panel,
  settings panel, about, footer.

## Components

See `.superdesign/init/components.md` (Button, Input/Select, Badge/Tier, Panel, Toast, Meter, QueueCard,
LyricsBlock, ResultRow, GuestQueueCard, BottomSheet, StepCard, MicRow, QRCard, shared status helpers) and
`.superdesign/init/extractable-components.md` for the extractable list.

## Motion

- Button hover/active transitions (0.15s / 0.05s), subtle `translateY(1px)` press.
- Preparing bar slides horizontally (1.2s ease-in-out infinite alternate).
- Mic meters update at 60fps via rAF width transitions (0.06s linear).
- Desktop update progress width 0.12s linear.
- Lyrics swap instantly (no cross-fade) per line change; current line has a soft amber text glow.

## Current gaps (why this exploration exists)

The functional UI uses one flat dark theme with system fonts and a single amber accent on every surface.
The aim of Task 22 is to explore distinct visual identities for the TV host screen, choose one, and extend
it to the lobby, `/display` + Cast receiver, guest phone, setup page and the Tauri control center.
