# Releasing SingSong

Releases are built on GitHub Actions from a `v*.*.*` tag. One tag produces Windows and
Linux packages and a single combined `latest.json` updater manifest.

## One-time setup

1. The repo `DouglasHalse/singsong` is public; GitHub Releases on it are the update feed. No separate releases repo or PAT is needed — the workflow's `GITHUB_TOKEN` has `contents: write` on the publish job only.
2. Generate a Tauri updater keypair from `desktop/`:

   ```bash
   npm run tauri -- signer generate -w "$HOME/.tauri/singsong.key"
   ```

   Add `TAURI_SIGNING_PRIVATE_KEY` (contents of the private key file) and `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` as repository secrets in `DouglasHalse/singsong`. Never commit the private key or its password. The same key signs the Windows installer and the Linux AppImage. The updater plugin is no longer bundled (the desktop shell is tray-only and updates go through the release page), so the public key is no longer embedded in `tauri.conf.json`; `bundle.createUpdaterArtifacts: true` keeps producing the `.sig` files and `latest.json` for release verification.
3. The host screen's version widget reads `https://api.github.com/repos/DouglasHalse/singsong/releases/latest` (public, no token) and its update card opens the GitHub release page.

## Cut a release

1. Add a `## [x.y.z]` section to `CHANGELOG.md` (keep-a-changelog style).
2. Bump the version in all five places: `pyproject.toml`, `singsong/__init__.py`, `desktop/package.json`, `desktop/src-tauri/tauri.conf.json`, `desktop/src-tauri/Cargo.toml`. `uv run python scripts/check-version.py x.y.z` must pass. (`tauri.linux.conf.json` carries no version; the base config is shared.)
3. Commit, tag `vx.y.z`, and push the tag:

   ```bash
   git tag vx.y.z
   git push origin vx.y.z
   ```

4. GitHub Actions runs four jobs in `.github/workflows/release.yml`:
   - **checks** (`ubuntu-22.04`): version check, `uv run pytest -q`, JS tests, a local frontend build plus sidecar placeholder (the Tauri build script needs both at compile time), and Rust unit tests (`cargo test --release`).
   - **build-windows** (`windows-latest`): `scripts/fetch_ffmpeg.py` (LGPL Windows FFmpeg, sha256 verified against BtbN's `checksums.sha256`), `scripts/fetch_js_runtime.py`, `scripts/build-sidecar.ps1`, `npm ci && npm run build`, `npm run tauri -- build --target x86_64-pc-windows-msvc` with the signing secrets, then writes `manifest-windows.json`. The NSIS installer packs the sidecar with zlib compression (`bundle.windows.nsis.compression`): faster to build than the default LZMA, at the cost of a larger setup exe.
   - **build-linux** (`ubuntu-22.04`): the Linux LGPL FFmpeg and sidecar build (`scripts/build-sidecar.sh` also writes `resources/singsong-server.tar.gz`), `npm ci && npm run build`, then `npm run tauri -- build` (bundles AppImage + `.deb` and signs both; the AppImage carries the sidecar archive because linuxdeploy cannot scan a PyInstaller tree, and the app unpacks it to `~/.local/share/SingSongData/runtime/<version>/` on first launch), then writes `manifest-linux.json`. Building on `ubuntu-22.04` sets the glibc 2.35 floor, so the packages run on Ubuntu 22.04+/Debian 12+ (validated locally on Ubuntu 24.04).
   - **publish** (`ubuntu-22.04`, needs `checks` and both builds, `contents: write`): downloads the artifacts, merges the two fragments with `scripts/update-manifest.py merge --require windows-x86_64 --require linux-x86_64` into one `latest.json`, runs `scripts/update-manifest.py verify --assets-dir release-assets` (both platform keys present, signatures non-empty and equal to the `.sig` files, asset names matching the expected installer/AppImage names), extracts release notes, and creates the GitHub Release once (`gh release create`; a re-run uses `gh release upload --clobber`). No two jobs ever write `latest.json`.

   `checks` and both build jobs restore compiled Rust dependencies from the Actions cache (`~/.cargo` registry index/cache and the release `deps`/`build`/`.fingerprint` target directories) with `actions/cache/restore`, so a release only recompiles the app crate. Cache entries are scoped to the ref that saved them and a tag run cannot read another tag's cache, so the cache is written on `main` by `.github/workflows/cargo-cache.yml` (on pushes touching `desktop/src-tauri/Cargo.toml`/`Cargo.lock`, i.e. version bumps and dependency changes, or manually via `workflow_dispatch`); the release jobs read it from the default-branch scope. A tag cut before the first main-scoped cache exists compiles cold, like before.
5. Watch the workflow finish. Existing installs see the update on their next check/launch. The public release must be fully published (not draft/prerelease) for `releases/latest/download/latest.json` to resolve.

## Release assets

| Asset | Platform | Notes |
| --- | --- | --- |
| `SingSong_<version>_x64-setup.exe` (+ `.sig`) | Windows | NSIS per-user installer |
| `SingSong_<version>_amd64.AppImage` (+ `.AppImage.sig`) | Linux | Primary Linux package |
| `SingSong_<version>_amd64.deb` | Linux | Package-managed install (menu entry + icon); upgrade with `sudo apt install ./SingSong_<version>_amd64.deb` |
| `latest.json` | both | Combined manifest: `platforms.windows-x86_64` and `platforms.linux-x86_64`, each with `signature` and `url`; top-level `version`, `notes`, `pub_date` |

The manifest is assembled from `manifest-windows.json` and `manifest-linux.json`; each
fragment carries the version, notes, pub_date, platform key, asset URL and the contents
of the matching `.sig` file.

## Verify an update (Windows)

1. Install the previous version from GitHub Releases (`DouglasHalse/singsong`).
2. Publish the new version.
3. Launch the old app; the host screen header version widget should highlight once the automatic check finds the new release (or click the widget → **Check now**). The update card shows `Update available: v<new>` and the release notes.
4. Click **Install v<new>**: the card shows `Downloading v<new>… n%`, then `Installing…` and `Restarting SingSong…`; the Tauri updater verifies the signature against `latest.json`, runs the NSIS installer and the app restarts into the new version. (Without the desktop shell the button is **Download v<new>** and opens the release page.)
5. Verify **Settings → App** (`Show diagnostics` when needed) shows the new app + server versions and that `%LOCALAPPDATA%\SingSongData` (config, state, logs, chrome-profile) is preserved; app binaries live separately under `%LOCALAPPDATA%\SingSong`.

## Verify an update (Linux)

AppImage:

1. Download the previous AppImage, `chmod +x`, and launch it from the file (`./SingSong_<old>_amd64.AppImage`).
2. Publish the new version.
3. The host screen header version widget should highlight with the new version; click it to read the release notes.
4. Click **Install v<new>**: the card shows download progress, the updater replaces the running AppImage file in place (the desktop entry keeps pointing at it) and the app restarts into the new version. Without the desktop shell the button opens the release page instead.
5. **Settings → App → Show diagnostics** should show the new app + server versions and `~/.local/share/SingSongData` (config, state, logs, chrome-profile) preserved.

`.deb`:

1. `sudo apt install ./SingSong_<old>_amd64.deb`; launch SingSong from the menu.
2. The version widget reports the new version when it is published; the card keeps **Download v<new>** (the updater cannot replace a `.deb`; the server only enables the Install button inside an AppImage) and the release page carries the new `.deb`.
3. `sudo apt install ./SingSong_<new>_amd64.deb` upgrades; `~/.local/share/SingSongData` is preserved.

## Local manifest tooling

```bash
python scripts/update-manifest.py fragment --platform linux-x86_64 --version 0.1.0 \
  --asset desktop/src-tauri/target/release/bundle/appimage/SingSong_0.1.0_amd64.AppImage \
  --signature desktop/src-tauri/target/release/bundle/appimage/SingSong_0.1.0_amd64.AppImage.sig \
  --url-base https://github.com/DouglasHalse/singsong/releases/download/v0.1.0 \
  --notes-file release-notes.md --out manifest-linux.json
python scripts/update-manifest.py merge --out latest.json \
  --require windows-x86_64 --require linux-x86_64 manifest-windows.json manifest-linux.json
python scripts/update-manifest.py verify latest.json --assets-dir release-assets \
  --require windows-x86_64 --require linux-x86_64
```

`tests/test_update_manifest.py` covers fragment validation, merge/version/notes rules
and asset/signature verification.

If a build fails before publishing, fix and push a new tag; never move an already
published tag. The current installed version remains usable if download, signature
verification, or install fails.
