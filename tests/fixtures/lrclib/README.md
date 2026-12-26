# LRCLIB fixtures

Captured from the live `lrclib.net` API on 2026-12-26 for the v0.1.2 lyrics lookup fix.

- `calliope_off_with_their_heads_search_q.json` — `/api/search?q=Off With Their Heads Calliope Mori`
  (4 records, `Mori Calliope - Off With Their Heads`).
- `calliope_off_with_their_heads_get.json` — `/api/get?artist_name=Mori Calliope&track_name=Off With Their Heads&duration=219`.
- `iggy_pop_private_hell_get.json` — `/api/get?artist_name=Iggy Pop&track_name=Private Hell&duration=171`.
- `iggy_pop_private_hell_search_q.json` — representative subset of `/api/search?q=Iggy Pop Private Hell`.
- `private_hell_search_track.json` — representative subset of `/api/search?track_name=Private Hell`
  (includes other artists' songs with the same title).
- `track_not_found.json` — `/api/get` 404 body.
- `private_hell_versions.json` — synthetic LRCLIB-shaped records for ranking tests
  (clean studio record plus live, acoustic, cover, radio edit and long-version records).
- `word_sync_get.json` — synthetic LRCLIB `/api/get` record for word-sync tests:
  `hasWordSync: true` with a `lyricsfile` YAML of ten invented lines and `words[]` tokens.
  It deliberately keeps YAML 1.1 traps (`text: on`, `text: 12:30`) and trailing-space tokens
  that the real API emits.

Lyrics bodies in the captured fixtures are trimmed to the first three lines; metadata fields
(`id`, `artistName`, `trackName`, `albumName`, `duration`, `instrumental`, `hasWordSync`) are
verbatim from the API.
