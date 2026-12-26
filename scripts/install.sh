#!/usr/bin/env bash
# Developer source-run setup on Linux/macOS (no desktop build). The installed
# AppImage/.deb bundles Python and FFmpeg and is the recommended user path.
set -euo pipefail
cd "$(dirname "$0")/.."

missing=0

check_required() {
  if command -v "$1" >/dev/null 2>&1; then
    echo "ok: $1 ($(command -v "$1"))"
  else
    echo "missing: $1 — $2"
    missing=1
  fi
}

check_required uv "install from https://docs.astral.sh/uv/"
check_required ffmpeg "install ffmpeg (for example: sudo apt install ffmpeg)"
check_required ffprobe "ships with ffmpeg"

chrome_found=""
for candidate in google-chrome google-chrome-stable chromium chromium-browser; do
  if command -v "$candidate" >/dev/null 2>&1; then
    chrome_found="$(command -v "$candidate")"
    break
  fi
done
if [ -n "$chrome_found" ]; then
  echo "ok: Chrome/Chromium ($chrome_found)"
else
  echo "warning: Google Chrome or Chromium was not found on PATH."
  echo "         The host window (YouTube Premium, microphones, Cast) needs Chrome/Chromium."
  echo "         Install google-chrome-stable and reopen, or use any browser for a quick test."
fi

if [ "$missing" -ne 0 ]; then
  echo
  echo "Install the missing tools above, then run scripts/install.sh again."
  exit 1
fi

uv sync

cat <<'EOF'

SingSong source environment is ready.

Run the server in the foreground (uses the repo data/ folder):
  uv run python -m singsong

Or start the server and open /start or /host in your default browser:
  uv run python -m singsong.launch

For the packaged desktop app (bundled Python + FFmpeg, Chrome windows, tray, updates),
see the Linux section of README.md.
EOF
