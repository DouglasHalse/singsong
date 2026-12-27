"""Serve the vocal remover worker API from inside the SingSong app.

Setup -> Backing track -> Vocal remover -> Host processing turns this host into the same worker
`singsong/remover_server.py` runs standalone: the worker HTTP API on its own port (default
8790) inside the app process. It shares this app's data dir (models, audio cache, backing work
dir), the local remover instance and the configured LLM, so other SingSong hosts on the
network can pick Another PC and point at http://<this-pc-ip>:<port>.
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from pathlib import Path
from typing import Any

import uvicorn

from .remover_server import create_remover_server

logger = logging.getLogger(__name__)

SHARE_HOST = "0.0.0.0"
START_TIMEOUT_SEC = 5.0
MIN_PORT = 1024
MAX_PORT = 65535


def _port_problem(port: int) -> str | None:
    if not (MIN_PORT <= port <= MAX_PORT):
        return f"Pick a port between {MIN_PORT} and {MAX_PORT}."
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind((SHARE_HOST, port))
    except OSError:
        return f"Port {port} is already in use."
    finally:
        probe.close()
    return None


class SharedRemoverServer:
    """Owns the optional in-app worker: one uvicorn server on a background thread."""

    def __init__(
        self,
        *,
        data_dir: Path,
        remover: Any,
        llm_getter: Any | None = None,
        max_jobs: int = 20,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.remover = remover
        self.llm_getter = llm_getter
        self.max_jobs = max_jobs
        self.enabled = False
        self.port: int | None = None
        self.token: str | None = None
        self.error: str | None = None
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        server, thread = self._server, self._thread
        return bool(
            server is not None and thread is not None and thread.is_alive() and server.started
        )

    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._status_locked()

    def _status_locked(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "running": self.running,
            "port": self.port,
            "token": bool(self.token),
            "error": self.error,
        }

    def apply(self, *, enabled: bool, port: int, token: str | None) -> dict[str, Any]:
        token = (token or "").strip() or None
        with self._lock:
            self.port = int(port)
            self.token = token
            if not enabled:
                self._stop_locked()
                self.enabled = False
                self.error = None
                return self._status_locked()
            if self.running and self._server_port == self.port and self._server_token == token:
                self.enabled = True
                self.error = None
                return self._status_locked()
            self._stop_locked()
            self.enabled = True
            self._start_locked()
            return self._status_locked()

    def shutdown(self) -> None:
        with self._lock:
            self._stop_locked()
            self.enabled = False

    # -- internals (call with self._lock held) -------------------------------------------

    _server_port: int | None = None
    _server_token: str | None = None

    def _start_locked(self) -> None:
        self.error = None
        port = int(self.port or 0)
        remover_status = self.remover.status() if self.remover is not None else None
        if remover_status is None or not remover_status.available:
            self.error = "Install the vocal remover on this PC first."
            return
        problem = _port_problem(port)
        if problem:
            self.error = problem
            return
        app = create_remover_server(
            data_dir=self.data_dir,
            remover=self.remover,
            token=self.token,
            max_jobs=self.max_jobs,
            llm_getter=self.llm_getter,
        )
        config = uvicorn.Config(
            app,
            host=SHARE_HOST,
            port=port,
            log_level="warning",
            log_config=None,
            access_log=False,
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(
            target=self._serve, args=(server,), name="remover-share", daemon=True
        )
        self._server, self._thread = server, thread
        self._server_port, self._server_token = port, self.token
        thread.start()
        deadline = time.monotonic() + START_TIMEOUT_SEC
        while time.monotonic() < deadline:
            if server.started:
                logger.info("sharing the vocal remover on %s:%s", SHARE_HOST, port)
                return
            if not thread.is_alive():
                break
            time.sleep(0.02)
        if not server.started:
            server.should_exit = True
            thread.join(timeout=1.0)
            self._server = self._thread = None
            self.error = self.error or "The remover server did not start."
            logger.warning("remover share server failed to start on port %s", port)

    def _serve(self, server: uvicorn.Server) -> None:
        try:
            server.run()
        except BaseException as exc:  # uvicorn raises SystemExit when the port cannot be bound
            detail = str(exc).strip() or exc.__class__.__name__
            self.error = self.error or f"The remover server stopped: {detail}"
            logger.warning("remover share server exited: %s", detail)

    def _stop_locked(self) -> None:
        server, thread = self._server, self._thread
        self._server = self._thread = None
        self._server_port = self._server_token = None
        if server is None:
            return
        server.should_exit = True
        if thread is not None:
            thread.join(timeout=5.0)
        logger.info("stopped sharing the vocal remover")
