# Releasing SingSong

## One-time setup

1. The repo `DouglasHalse/singsong` is public; GitHub Releases on it are the update feed. No separate releases repo or PAT is needed — the workflow's `GITHUB_TOKEN` has `contents: write`.
2. Generate a Tauri updater keypair from `desktop/`:

   ```bash
   npm run tauri -- signer generate -w "$HOME/.tauri/singsong.key"
   ```

   Put the contents of `singsong.key.pub` in `desktop/src-tauri/tauri.conf.json` under `plugins.updater.pubkey`. Add `TAURI_SIGNING_PRIVATE_KEY` (contents of the private key file) and `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` as repository secrets in `DouglasHalse/singsong`. Never commit the private key or its password.
3. Confirm the updater endpoint is `https://github.com/DouglasHalse/singsong/releases/latest/download/latest.json` and the release workflow has `permissions: contents: write`.

## Cut a release

1. Add a `## [x.y.z]` section to `CHANGELOG.md` (keep-a-changelog style).
2. Bump the version in all five places: `pyproject.toml`, `singsong/__init__.py`, `desktop/package.json`, `desktop/src-tauri/tauri.conf.json`, `desktop/src-tauri/Cargo.toml`. `uv run python scripts/check-version.py x.y.z` must pass.
3. Commit, tag `vx.y.z`, and push the tag:

   ```bash
   git tag vx.y.z
   git push origin vx.y.z
   ```

4. GitHub Actions runs tests, downloads the LGPL FFmpeg build, builds the sidecar, builds the Tauri app, signs updater artifacts, and publishes a GitHub Release in `DouglasHalse/singsong` with installer, signature, `latest.json`, and changelog notes.
5. Watch the workflow finish. Existing installs see the update on their next check/launch. The public release must be fully published (not draft/prerelease) for `releases/latest/download/latest.json` to resolve.

## Verify an update

1. Install the previous version from GitHub Releases (`DouglasHalse/singsong`).
2. Publish the new version.
3. Launch the old app; the control center update panel should show the new version and notes.
4. Start a song/queue to make the party busy; the install button must disable and explain to finish first.
5. Finish/clear the queue, click **Download & install**, accept restart.
6. Verify About/status shows the new app + server versions and that `%LOCALAPPDATA%\SingSongData` (config, state, logs, chrome-profile) is preserved; app binaries live separately under `%LOCALAPPDATA%\SingSong`.

If a build fails before publishing, fix and push a new tag; never reuse a tag. The current installed version remains usable if download, signature verification, or install fails.
