# Routes — SingSong

Server: FastAPI app built in `singsong/app.py` (`create_app`) serving HTML pages, static assets, SSE
state streams and JSON APIs. Local-only pages/APIs are guarded by `require_local(request)`;
room-scoped guest APIs by `require_room(room)`.

## HTML pages

| URL | File | JS entry | Stylesheet | Notes |
|---|---|---|---|---|
| `/` | `singsong/web/index.html` | `/static/js/guest.js` | `/static/app.css` | Guest phone page (`?room=CODE`). No local guard. |
| `/start` | `singsong/web/start.html` | `/static/js/setup.js` | `/static/app.css` | Setup wizard / settings (`?edit=1` from host). Local only. |
| `/host` | `singsong/web/host.html` | `/static/js/host.js` | `/static/app.css` | TV host screen. Local only. |
| `/display` | `singsong/web/display.html` | `/static/js/display.js` | `/cast-assets/display.css` | Browser TV display fallback (`?room=CODE`). |
| (cast receiver, not served by app) | `cast/receiver/index.html` | `receiver.js` (CAF) | `display.css` | Deployed to Cast console; same `display-core.js` markup. |

Static mounts:

- `/static` → `singsong/web/static` (`app.css`, `js/*.js`)
- `/cast-assets` → `cast/receiver` (`display-core.js`, `display.css`, `receiver.js`)

## API endpoints

| Method | Path | Served pages | Purpose |
|---|---|---|---|
| GET | `/api/health` | desktop | `{app, server_version, setup_complete}` |
| GET | `/api/room` | host | `{room_code, guest_url, qr_svg, state, setup_complete, mic_device_ids, cast_app_id}` |
| GET/PATCH | `/api/setup` | start | setup payload / update settings |
| POST | `/api/setup/complete` | start | mark setup done (409 if steps missing) |
| POST | `/api/setup/firewall` | start | start firewall helper |
| GET | `/api/time` | display | `{now_ms}` used for clock offset |
| GET | `/api/display` | display, host (cast sender) | display snapshot (mode, now, queue, qr_svg, playback) |
| GET | `/api/display/events` | display | SSE `display` events |
| POST | `/api/host/playback` | host | report `{song_id, playing, position_sec}` |
| GET | `/api/state` | — | full room state |
| GET | `/api/search` | guest | YouTube search `?q=` → `{results}` |
| POST | `/api/queue` | guest | add song (409 on duplicate) |
| DELETE | `/api/queue/{song_id}` | guest | remove waiting song |
| POST | `/api/host/advance` | host | skip to next song |
| POST | `/api/host/fallback` | host | fall back to original video |
| GET | `/api/events` | guest, host | SSE `state` events (room state JSON) |

## Notes for design work

- Host `/host` and `/start` are desktop/TV surfaces (1920×1080 host; setup is a desktop browser page).
- `/` is phone-first (390×844 target).
- `/display` and the Cast receiver share `display-core.js` markup + `display.css` tokens; any new visual
  language must cover both.
- Desktop control center (`desktop/index.html`) is a separate Tauri Vite app on its own stylesheet, window
  760×660.
