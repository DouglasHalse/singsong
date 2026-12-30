# Cast display setup

SingSong can cast the lobby QR, queue, preparing status, and big lyrics to a Chromecast/Google TV/Cast-built-in TV. **Only the display is cast.** YouTube playback, song preparation, the two microphones, and all audio stay on the laptop. This feature needs a Cast-capable device on the same Wi-Fi and a Google Cast Custom Web Receiver.

> **Status:** the **Cast display** card is hidden in **Settings → Display** for now — Cast is not supported yet. This guide documents the receiver shipped in `cast/receiver/` for when the option is re-enabled.

## What you need

- A Chromecast, Google TV device, or Cast-enabled TV on the same Wi-Fi as the laptop.
- Chrome on the laptop (the desktop app opens the karaoke host in Chrome with its dedicated SingSong profile; Chrome has the Cast sender support, which Edge on Windows does not). On Linux, install Google Chrome (`google-chrome-stable`); Chromium has Cast support too, but a snap-confined Chromium may not be able to use the SingSong profile under `~/.local/share/SingSongData/chrome-profile` — if the Cast button is missing or the window cannot keep your sign-in, switch to Google Chrome.
- A Google account for the Google Cast SDK Developer Console. Creating a developer account has historically required a one-time, non-refundable $5 fee and can take up to 48 hours to process — check the current console terms.
- A static HTTPS host for the `cast/receiver/` folder. Cloudflare Pages, Netlify, or any HTTPS static host works; the folder contains no secrets and never contacts the laptop. GitHub Pages is fine if your account/repo visibility supports it.

## 1. Deploy the receiver

Upload the contents of `cast/receiver/` as the root of an HTTPS static site. The site must load an `index.html` at its root URL, for example `https://singsong-cast.example.com/`. All four root files are required:

- `index.html`
- `receiver.js`
- `display-core.js`
- `display.css`

Also upload the `fonts/` folder next to them (bundled Inter, Inter Tight and JetBrains Mono woff2 files and their SIL OFL license texts, referenced by `display.css`).

No build step. Do not add auth secrets or server code to this folder.

## 2. Register the Custom Web Receiver

1. Sign in at <https://cast.google.com/publish> with the developer Google account.
2. Register the developer account if prompted (wait for processing to finish).
3. Create a new application → **Custom Receiver**.
4. Name it `SingSong Display`; set the receiver URL to your deployed HTTPS root URL.
5. Save and copy the **Application ID** (for example `ABC12345`).

## 3. Register the Cast device for testing (unpublished receiver)

Unpublished receivers only run on Cast devices registered to the developer account.

1. Put the Cast device and laptop on the same Wi-Fi and note the device's Cast serial number (for Android TV/Google TV use its Cast/software serial, not the hardware serial).
2. In the Cast Developer Console, add the device serial as a new device with a friendly name.
3. Wait about 15 minutes; restart the Cast device (power cycle). Its status should be ready for testing.
4. If you later publish the receiver to all devices, the developer registration is no longer needed for this step.

## 4. Configure SingSong

1. Open the host screen (`http://localhost:8765/host`) and click **Settings** in the header.
2. Open **Display**, paste the Application ID under **Cast display** and click **Save Cast App ID**. The **Cast display** button appears in the host header immediately.

## 5. Cast

1. Start a party (`/host` → **Enable sound & microphones**). Audio and microphones are now live on the laptop.
2. Click **Cast display** and choose your Cast device. The TV shows “Waiting for SingSong…” and then the lobby QR/queue.
3. Guests scan the TV QR and queue songs. When a song is ready, the TV lyric display advances from its own synced clock.
4. The button reads **Stop casting** while connected. Click it to end the session.

## Notes and troubleshooting

- **No Cast button**: Cast App ID not saved, or the browser has no Cast sender support (use Chrome on the host laptop). Saving the App ID under **Settings → Display** shows the button without a reload.
- **Cast sender on localhost**: Google's Web Sender documentation requires HTTPS for production origins; `http://localhost` is treated as a secure context and is normally accepted. If Chrome exposes no Cast devices at all, first confirm casting works from another Cast-enabled page in the same browser, update Chrome, and remember the `/display` fallback and HDMI `/host` window do not depend on Cast sender support.
- **No devices found**: same Wi-Fi? Multicast/AP isolation enabled? Cast device and Chrome must discover each other on the LAN. A VPN on the laptop can interfere.
- **Receiver stuck on “Waiting for SingSong…”**: receiver URL must be HTTPS and registered; for an unpublished receiver the Cast device serial must be registered and the device rebooted after ~15 minutes.
- **Lyrics appear late or jump**: line-level lyrics tolerate roughly 100–300 ms of Cast latency; this is not word/syllable sync. If “Waiting for the host…” appears, the host tab is asleep, throttled, or closed — keep it awake (SingSong requests a Screen Wake Lock while the session is active) and click Cast again if the session ended.
- **Audio is still on the laptop**: by design. Connect a wired speaker to the laptop if the laptop speakers are not loud enough. Casting audio/YouTube/mics is out of scope because live microphone monitoring cannot tolerate Cast buffering.
- **No HDMI alternative**: `/display?room=CODE` in a TV browser works without Cast registration, provided the TV browser can reach the host's LAN URL; **Settings → Display** shows that address (with **Copy link**).
