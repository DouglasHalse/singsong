#!/usr/bin/env python3
import re
import sys
from pathlib import Path


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: release-notes.py <version-without-v>")
    version = sys.argv[1].lstrip("v")
    text = Path("CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(
        rf"^## \[{re.escape(version)}\].*?\n(.*?)(?=^## \[|\Z)",
        text,
        re.M | re.S,
    )
    notes = match.group(1).strip() if match else ""
    print(notes or "See the SingSong changelog.")
    if not match:
        raise SystemExit(f"CHANGELOG.md has no section for {version}")


if __name__ == "__main__":
    main()
