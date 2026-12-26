"""Measure alignment for one real original/instrumental pair.

Usage:
    uv run python scripts/check_alignment.py <original_id> <instrumental_id> [--cookies-from-browser chrome]
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from singsong.align import AudioAligner
from singsong.youtube import YouTubeGateway


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("original", help="11-character YouTube video id of the vocal original")
    parser.add_argument("instrumental", help="11-character YouTube video id of the instrumental")
    parser.add_argument("--cookies-from-browser", default=None)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="singsong-align-") as tmp:
        youtube = YouTubeGateway(
            Path(tmp),
            cookies_from_browser=args.cookies_from_browser,
        )
        result = AudioAligner(youtube).align(args.original, args.instrumental)
        print(json.dumps(result.model_dump(), indent=2))


if __name__ == "__main__":
    main()
