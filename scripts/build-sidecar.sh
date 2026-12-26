#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
uv sync
exec uv run python scripts/build_sidecar.py "$@"
