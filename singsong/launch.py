"""Start SingSong's local server when needed and open the right browser page."""

from __future__ import annotations

import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any

import httpx

BASE_URL = "http://localhost:8765"


def _parse_health(status_code: int, payload: Any) -> dict | None:
    if status_code != 200 or not isinstance(payload, dict):
        return None
    if payload.get("app") != "singsong":
        return None
    return payload


def fetch_health(
    base_url: str = BASE_URL,
    *,
    client_factory=httpx.Client,
    timeout: float = 0.5,
) -> dict | None:
    try:
        with client_factory(timeout=timeout) as client:
            response = client.get(base_url + "/api/health")
            try:
                payload = response.json()
            except ValueError:
                return None
            return _parse_health(response.status_code, payload)
    except Exception:
        return None


def target_path(health: dict | None) -> str:
    # The host screen is the only screen; it shows the setup gate while setup is incomplete.
    return "/host"


def wait_for_health(
    base_url: str = BASE_URL,
    timeout_sec: float = 25.0,
    *,
    fetch=fetch_health,
    clock=time.monotonic,
    sleep=time.sleep,
    step: float = 0.25,
) -> dict | None:
    deadline = clock() + timeout_sec
    while clock() < deadline:
        health = fetch(base_url)
        if health is not None:
            return health
        sleep(step)
    return fetch(base_url)


def ensure_and_open(
    base_url: str = BASE_URL,
    *,
    repo_root=None,
    python_executable: str | None = None,
    log_path=None,
    fetch=fetch_health,
    wait=wait_for_health,
    spawn=subprocess.Popen,
    opener=webbrowser.open,
    platform_name: str = sys.platform,
) -> str:
    health = fetch(base_url)
    if health is not None:
        opener(base_url + target_path(health))
        return "already-running"

    root = Path(repo_root or Path(__file__).resolve().parents[1])
    python = python_executable or sys.executable
    logs = Path(log_path) if log_path else root / "data" / "logs" / "host.log"
    logs.parent.mkdir(parents=True, exist_ok=True)

    kwargs: dict[str, Any] = {
        "cwd": str(root),
        "stdin": subprocess.DEVNULL,
        "close_fds": True,
    }
    if platform_name == "win32":
        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: keep the server alive
        # after the launcher exits and avoid a console window.
        kwargs["creationflags"] = 0x00000008 | 0x00000200

    with logs.open("ab") as log:
        kwargs["stdout"] = log
        kwargs["stderr"] = log
        spawn([python, "-m", "singsong"], **kwargs)

    health = wait(base_url)
    if health is None:
        raise RuntimeError(
            f"SingSong did not start within the timeout. See {logs} for details."
        )
    opener(base_url + target_path(health))
    return "started"


def main() -> None:
    try:
        ensure_and_open()
    except Exception as exc:
        message = str(exc)
        try:
            if sys.platform == "win32":
                import ctypes

                ctypes.windll.user32.MessageBoxW(None, message, "SingSong", 0x10)
            else:
                print(message, file=sys.stderr)
        except Exception:
            pass


if __name__ == "__main__":
    main()
