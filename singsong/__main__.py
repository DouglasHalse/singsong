from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn

from .app import create_app
from .config import Settings
from .logging_config import build_log_config
from .resources import configure_bundled_ffmpeg


def main(argv: list[str] | None = None) -> None:
    configure_bundled_ffmpeg()
    parser = argparse.ArgumentParser(prog="singsong")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--cookies-from-browser", default=None)
    args = parser.parse_args(argv)
    settings = Settings(
        data_dir=args.data_dir,
        host=args.host,
        port=args.port,
        cookies_from_browser=args.cookies_from_browser,
    )
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_level="info",
        log_config=build_log_config(),
    )


if __name__ == "__main__":
    main()
