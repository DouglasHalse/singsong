# Extractable Components — SingSong

Components that recur across surfaces or define the shared visual language. Source is plain HTML+CSS+JS,
so "extraction" means lifting the markup template + class contract into a reusable Superdesign DraftComponent.
There is no framework component tree; CSS classes are the reusable contract.

## Layout Components

### HostTopBar
- Source: `singsong/web/static/js/host.js` (lines 23–33), `app.css` `.host-top`, `.brand`, `.room-chip`, `.join-hint`, `.top-actions`
- Category: layout
- Description: 64px top bar of the TV host screen: brand + room code chip, guest URL hint, action buttons.
- Extractable props: roomCode (string, default "ABC123"), joinHint (string, default "192.168.1.50:8765"), showSkip (bool), showPause (bool), showCast (bool), castLabel (string, default "Cast display")
- Hardcoded: "SingSong" wordmark, button labels "Pause / Resume", "Skip", "Setup", "Microphones", all CSS

### HostSidePanel
- Source: `singsong/web/static/js/host.js` (lines 35–38, 230–236), `app.css` `.side`, `.video-frame`, `.now-card`
- Category: layout
- Description: Right column of the host screen: 16:9 YouTube video frame plus "Now singing" card with title, artist, tier badge.
- Extractable props: title (string), artist (string), tierClass (string), tierLabel (string)
- Hardcoded: "Now singing" eyebrow, 16:9 frame ratio, card styling

### HostQueueRail
- Source: `singsong/web/static/js/host.js` (lines 39, 154–171), `app.css` `.queue-rail`, `.q-card`, `.q-empty`
- Category: layout
- Description: Bottom horizontal rail of queued songs (index circle, title/artist, tier badge, 4px tier left border).
- Extractable props: queue items [{index, title, artist, tierClass, tierShort}], emptyText
- Hardcoded: card sizing `min(320px, 30vw)`, rail background

### GuestHeader
- Source: `singsong/web/index.html` (lines 11–17), `app.css` `.guest-wrap`, `.guest-header`, `.room-pill`
- Category: layout
- Description: Phone page header with eyebrow, page title and room pill.
- Extractable props: eyebrow (string, default "SingSong"), title (string, default "Pick a song"), roomCode (string)
- Hardcoded: layout max-width 720px, pill styling

### SetupJoinAside
- Source: `singsong/web/start.html` (lines 94–102), `app.css` `.setup-aside`, `.setup-room-code`, `.qr-card`
- Category: layout
- Description: Sticky right rail of the setup page: room code, guest URL, QR card, Wi-Fi note.
- Extractable props: roomCode (string), guestUrl (string), qrSvg (string)
- Hardcoded: copy "Join info", "Room", "Guest URL", Wi-Fi note

### DisplayShell
- Source: `cast/receiver/display-core.js` (lines 164–199), `cast/receiver/display.css` `.display-shell`, `.disp-stage`, `.disp-queue`
- Category: layout
- Description: TV display grid: stage (lobby / preparing / prompt / player) with a bottom queue footer and optional stale pill.
- Extractable props: mode ("lobby"|"preparing"|"prompt"|"player"), stale (bool), roomCode, guestUrl, qrSvg, now, queue
- Hardcoded: layout grid, footer styling, "Waiting for the host…" pill

## Basic Components

### TierBadge
- Source: `singsong/web/static/js/shared.js` (TIER_META, itemStatus), `app.css` `.badge`, `.tier-*`
- Category: basic
- Description: Pill badge colored by song tier (verified / unverified / vocal / plain / none / wait).
- Extractable props: tierClass (string), label (string)
- Hardcoded: pill shape, color-mix tint formula, font size/weight

### EyebrowLabel
- Source: `app.css` `.eyebrow`, `display.css` `.disp-eyebrow`, `desktop/src/styles.css` `.eyebrow`
- Category: basic
- Description: Uppercase amber section kicker.
- Extractable props: text (string)
- Hardcoded: uppercase, 0.14em tracking, amber color

### Button
- Source: `app.css` `.btn` (+ `.primary`, `.ghost`, `.tiny`); `desktop/src/styles.css` `button`
- Category: basic
- Description: Rounded button with amber primary, ghost and tiny variants.
- Extractable props: label (string), variant ("default"|"primary"|"ghost"), tiny (bool), hidden (bool)
- Hardcoded: radius 12px, padding, hover colors

### QueueCard
- Source: `host.js` `renderQueue()` + `app.css` `.q-card`; display twin `.disp-q-card`
- Category: basic
- Description: Compact queued-song card with index bubble, title/artist and tier badge.
- Extractable props: index (number), title, artist, tierClass, tierShort
- Hardcoded: grid columns, border-left tier strip, ellipsis behavior

### LyricsBlock
- Source: `singsong/web/static/js/lyrics-view.js` (`lyricsMarkup`), `app.css` `.lyric-prev/.lyric-current/.lyric-next`
- Category: basic
- Description: Three-line lyric stage: previous (dim, 55%), current (huge white with amber glow), next (80%).
- Extractable props: prevLine, currentLine, nextLine
- Hardcoded: clamp font sizes, weight 900, text-shadow glow

### NowStrip
- Source: `singsong/web/index.html` (line 25) + `guest.js` `renderState()` + `app.css` `.now-strip`
- Category: basic
- Description: Guest-page now-playing strip with title, artist and tier badge.
- Extractable props: title, artist, tierClass, tierShort
- Hardcoded: "Now" eyebrow, layout

### ResultRow
- Source: `guest.js` `renderResults()` + `app.css` `.result`
- Category: basic
- Description: Search result row: 112×63 thumbnail, two-line title clamp, channel · duration.
- Extractable props: thumbnailUrl, title, subtitle
- Hardcoded: thumbnail size, grid layout

### BottomSheet
- Source: `singsong/web/index.html` (lines 40–51) + `app.css` `.sheet`
- Category: basic
- Description: Guest add-to-queue confirmation sheet sliding from the bottom.
- Extractable props: heading, artistValue, titleValue
- Hardcoded: "Add to queue" eyebrow, "Cancel", "Add to queue" submit

### StepCard
- Source: `singsong/web/start.html` (steps 1–3) + `app.css` `.panel.setup-step`, `.step-head`, `.step-state`
- Category: basic
- Description: Setup step panel with eyebrow, title, state chip and action row.
- Extractable props: stepLabel ("Step 1"), title, state ("Pending"|"Done"|"Off"), done (bool)
- Hardcoded: panel styling, chip styling

### MicRow
- Source: `mic-panel.js` `meterHtml()` + `app.css` `.mic-row`, `.meter`
- Category: basic
- Description: Microphone channel row: label, gain slider, mute checkbox, level meter.
- Extractable props: index, label, gainValue (default 1)
- Hardcoded: slider range 0–1.5 step 0.05, meter gradient

### StatTile
- Source: `desktop/index.html` (lines 18–22) + `desktop/src/styles.css` `.tile`
- Category: basic
- Description: Desktop status tile (Server / Setup / Party) with uppercase label and state value.
- Extractable props: label, value, stateClass ("ok"|"warn"|"bad")
- Hardcoded: tile styling, uppercase label
