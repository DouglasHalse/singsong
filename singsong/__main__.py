from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn

from .app import create_app
from .config import Settings
from .logging_config import build_log_config
from .resources import configure_bundled_ffmpeg, configure_bundled_js_runtime
from .support import ShellContext


def main(argv: list[str] | None = None) -> None:
    configure_bundled_ffmpeg()
    configure_bundled_js_runtime()
    parser = argparse.ArgumentParser(prog="singsong")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--cookies-from-browser", default=None)
    parser.add_argument("--app-exe", default=None)
    parser.add_argument("--chrome-path", default=None)
    parser.add_argument("--chrome-profile", default=None)
    parser.add_argument("--chrome-note", default=None)
    args = parser.parse_args(argv)
    settings = Settings(
        data_dir=args.data_dir,
        host=args.host,
        port=args.port,
        cookies_from_browser=args.cookies_from_browser,
    )
    context = {
        "app_exe": args.app_exe,
        "chrome_path": args.chrome_path,
        "chrome_profile": args.chrome_profile,
        "chrome_note": args.chrome_note,
    }
    shell = ShellContext(**context) if any(context.values()) else None
    app = create_app(settings, shell=shell)
    config = uvicorn.Config(
        app,
        host=settings.host,
        port=settings.port,
        log_level="info",
        log_config=build_log_config(),
        # The host page keeps an SSE stream open; without a grace cap uvicorn waits for it forever.
        timeout_graceful_shutdown=3.0,
    )
    server = uvicorn.Server(config)
    app.state.uvicorn_server = server
    server.run()


if __name__ == "__main__":
    main()
