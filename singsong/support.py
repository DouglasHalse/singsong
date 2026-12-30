"""Desktop-shell support helpers: platform labels, folders, autostart and diagnostics."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx
from websockets.sync.client import connect as websocket_connect

AUTOSTART_VALUE_NAME = "SingSong"
WINDOWS_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
DESKTOP_FILE_NAME = "SingSong.desktop"
YOUTUBE_SIGNIN_URL = (
    "https://accounts.google.com/ServiceLogin?service=youtube"
    "&continue=https%3A%2F%2Fwww.youtube.com%2F"
)
# A signed-in YouTube session carries LOGIN_INFO plus a SAPISID cookie (yt-dlp's rule).
YOUTUBE_LOGIN_COOKIE = "LOGIN_INFO"
YOUTUBE_SAPISID_COOKIES = ("SAPISID", "__Secure-3PAPISID", "__Secure-1PAPISID")
YOUTUBE_ORIGIN = "https://www.youtube.com"
INNERTUBE_ACCOUNTS_URL = (
    "https://www.youtube.com/youtubei/v1/account/accounts_list?prettyPrint=false"
)
# Fallback when yt-dlp (which keeps the WEB client version current) cannot be read.
YOUTUBE_CLIENT_VERSION = "2.20260708.00.00"
YOUTUBE_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
)


@dataclass(frozen=True)
class ShellContext:
    """Assets the Tauri shell passes to its bundled sidecar at spawn time."""

    app_exe: str | None = None
    chrome_path: str | None = None
    chrome_profile: str | None = None
    chrome_note: str | None = None


def platform_label(platform: str | None = None) -> str:
    name = platform or sys.platform
    if name.startswith("win"):
        return "Windows"
    if name == "darwin":
        return "macOS"
    return "Linux"


def linux_distro_name(content: str) -> str | None:
    for line in content.splitlines():
        if line.startswith("PRETTY_NAME="):
            value = line.split("=", 1)[1].strip().strip('"')
            if value:
                return value
    return None


def os_name(path: Path = Path("/etc/os-release")) -> str | None:
    try:
        content = path.read_text(encoding="utf-8")
    except OSError:
        return None
    return linux_distro_name(content)


def directory_size(path: str | Path) -> int:
    """Total bytes of the files under `path`, 0 when it does not exist."""
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path):
        for name in filenames:
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                continue
    return total


def open_folder(path: str | Path) -> None:
    """Create the folder if missing and open it with the OS file manager, detached."""
    target = Path(path)
    target.mkdir(parents=True, exist_ok=True)
    if sys.platform.startswith("win"):
        os.startfile(str(target))  # type: ignore[attr-defined]
        return
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.Popen(
        [opener, str(target)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def open_chrome_window(
    chrome_path: str | None,
    chrome_profile: str | None,
    url: str,
    *,
    spawn=subprocess.Popen,
) -> bool:
    """Open `url` as an app-style Chrome window of the SingSong profile.

    False when the sidecar has no Chrome path or profile (source runs) or Chrome fails to
    start: the page then opens the URL itself, in the window whose profile already holds the
    YouTube session.
    """
    if not chrome_path or not chrome_profile:
        return False
    try:
        Path(chrome_profile).mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    kwargs: dict[str, object] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform.startswith("win"):
        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: no console window, survives the request.
        kwargs["creationflags"] = 0x00000008 | 0x00000200
    else:
        kwargs["start_new_session"] = True
    try:
        spawn(
            [
                chrome_path,
                f"--app={url}",
                f"--user-data-dir={chrome_profile}",
                "--disable-blink-features=AutomationControlled",
                "--test-type",
                "--no-first-run",
                "--no-default-browser-check",
            ],
            **kwargs,
        )
    except OSError:
        return False
    return True


def devtools_active_port(chrome_profile: str | Path | None) -> tuple[int, str] | None:
    """(port, browser path) Chrome wrote to `<profile>/DevToolsActivePort`; None when absent or stale."""
    if not chrome_profile:
        return None
    try:
        lines = (Path(chrome_profile) / "DevToolsActivePort").read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    if len(lines) < 2:
        return None
    try:
        port = int(lines[0].strip())
    except ValueError:
        return None
    path = lines[1].strip()
    if not 0 < port < 65536 or not path.startswith("/devtools/browser/"):
        return None
    return port, path


def devtools_websocket_url(chrome_profile: str | Path | None) -> str | None:
    """Browser-level DevTools WebSocket of the Chrome running the SingSong profile.

    Chrome writes `<profile>/DevToolsActivePort` (port, then the browser path) when it starts
    with `--remote-debugging-port=0`; a stale file from a closed browser fails to connect.
    """
    active = devtools_active_port(chrome_profile)
    if active is None:
        return None
    port, path = active
    return f"ws://127.0.0.1:{port}{path}"


def youtube_cookie_jar(cookies: list[dict]) -> dict[str, str]:
    """Cookies a browser would send to www.youtube.com."""
    jar: dict[str, str] = {}
    for cookie in cookies:
        domain = str(cookie.get("domain") or "").lstrip(".").lower()
        name = str(cookie.get("name") or "")
        value = str(cookie.get("value") or "")
        if not name or not value:
            continue
        if domain == "youtube.com" or domain.endswith(".youtube.com"):
            jar.setdefault(name, value)
    return jar


def youtube_cookies_signed_in(cookies: list[dict]) -> bool:
    jar = youtube_cookie_jar(cookies)
    return YOUTUBE_LOGIN_COOKIE in jar and any(
        jar.get(name) for name in YOUTUBE_SAPISID_COOKIES
    )


def devtools_cookies(
    chrome_profile: str | Path | None,
    *,
    connect=None,
    timeout: float = 1.5,
) -> list[dict] | None:
    """Cookies of the running SingSong Chrome, or None when its DevTools endpoint is unreachable."""
    url = devtools_websocket_url(chrome_profile)
    if url is None:
        return None
    opener = connect or websocket_connect
    try:
        with opener(url, open_timeout=timeout, max_size=None) as socket:
            socket.send(json.dumps({"id": 1, "method": "Storage.getCookies"}))
            for _ in range(50):
                message = json.loads(socket.recv(timeout=timeout))
                if message.get("id") == 1:
                    return (message.get("result") or {}).get("cookies") or []
    except Exception:
        return None
    return None


def youtube_client_version() -> str:
    try:
        from yt_dlp.extractor.youtube._base import INNERTUBE_CLIENTS

        version = INNERTUBE_CLIENTS["web"]["INNERTUBE_CONTEXT"]["client"]["clientVersion"]
        if isinstance(version, str) and version:
            return version
    except Exception:
        pass
    return YOUTUBE_CLIENT_VERSION


def sapisid_authorization(sapisid: str, timestamp: int, origin: str = YOUTUBE_ORIGIN) -> str:
    digest = hashlib.sha1(f"{timestamp} {sapisid} {origin}".encode()).hexdigest()
    return f"SAPISIDHASH {timestamp}_{digest}"


def _runs_text(value: object) -> str:
    if isinstance(value, str):
        return value
    if not isinstance(value, dict):
        return ""
    if isinstance(value.get("simpleText"), str):
        return value["simpleText"]
    runs = value.get("runs")
    if isinstance(runs, list):
        return "".join(str(run.get("text", "")) for run in runs if isinstance(run, dict))
    return ""


def _email_of(text: str) -> str:
    local, at, domain = text.partition("@")
    return text if at and local and "." in domain else ""


def youtube_account_from_payload(payload: object) -> dict[str, str]:
    """`{"email", "name"}` of the selected account in an accounts_list response."""
    items: list[dict] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            item = node.get("accountItem")
            if isinstance(item, dict):
                items.append(item)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(payload)
    chosen = next(
        (item for item in items if item.get("isSelected") is True),
        items[0] if items else None,
    )
    if chosen is None:
        return {}
    name = _runs_text(chosen.get("accountName"))
    email = _email_of(_runs_text(chosen.get("accountByline")))
    if not email:
        found = _email_of(name)
        email, name = found, "" if found else name
    return {key: value for key, value in (("email", email), ("name", name)) if value}


def innertube_account(cookies: list[dict], *, post=None) -> dict[str, str]:
    """Signed-in account's email and name from YouTube's account switcher (empty when unknown)."""
    jar = youtube_cookie_jar(cookies)
    sapisid = jar.get("SAPISID") or jar.get("__Secure-3PAPISID")
    if not sapisid:
        return {}
    version = youtube_client_version()
    headers = {
        "Content-Type": "application/json",
        "Origin": YOUTUBE_ORIGIN,
        "Referer": f"{YOUTUBE_ORIGIN}/",
        "User-Agent": YOUTUBE_USER_AGENT,
        "X-Youtube-Client-Name": "1",
        "X-Youtube-Client-Version": version,
        "Cookie": "; ".join(f"{name}={value}" for name, value in jar.items()),
        "Authorization": sapisid_authorization(sapisid, int(time.time())),
    }
    body = {
        "context": {
            "client": {
                "clientName": "WEB",
                "clientVersion": version,
                "hl": "en",
                "gl": "US",
            }
        },
        "accountReadMask": {
            "returnOwner": True,
            "returnBrandAccounts": True,
            "returnPersonaAccounts": False,
        },
        "callCircumstance": "SWITCHING_USERS_FULL",
    }
    sender = post or (lambda url, **kwargs: httpx.post(url, timeout=5, **kwargs))
    try:
        response = sender(INNERTUBE_ACCOUNTS_URL, json=body, headers=headers)
    except Exception:
        return {}
    if getattr(response, "status_code", 0) != 200:
        return {}
    try:
        return youtube_account_from_payload(response.json())
    except Exception:
        return {}


def youtube_account_from_profile(
    chrome_profile: str | Path | None,
    *,
    connect=None,
    post=None,
) -> dict[str, str] | None:
    """None while YouTube is not signed in; account details once it is (fields may be empty)."""
    cookies = devtools_cookies(chrome_profile, connect=connect)
    if cookies is None or not youtube_cookies_signed_in(cookies):
        return None
    return innertube_account(cookies, post=post)


# Sign-in pages the SingSong Chrome window can be sitting on once the Google sign-in completes.
YOUTUBE_SIGNIN_WINDOW_PREFIXES = (
    "https://accounts.google.com/",
    "https://accounts.youtube.com/",
    "https://www.youtube.com/",
    "https://youtube.com/",
    "https://m.youtube.com/",
)


def close_youtube_signin_window(
    chrome_profile: str | Path | None,
    *,
    get=None,
) -> bool:
    """Close the Google/YouTube window SingSong opened in the host browser, once the sign-in is verified.

    The sign-in window is a page target of the host browser process (same profile), so the
    browser's DevTools HTTP endpoint lists it and closes it. False when the host browser is not
    reachable or holds no such window.
    """
    active = devtools_active_port(chrome_profile)
    if active is None:
        return False
    port = active[0]
    sender = get or (lambda url: httpx.get(url, timeout=1.5))
    try:
        targets = sender(f"http://127.0.0.1:{port}/json/list").json()
    except Exception:
        return False
    closed = False
    for target in targets if isinstance(targets, list) else []:
        if not isinstance(target, dict) or target.get("type") != "page":
            continue
        if not str(target.get("url") or "").startswith(YOUTUBE_SIGNIN_WINDOW_PREFIXES):
            continue
        target_id = str(target.get("id") or "")
        if not target_id:
            continue
        try:
            sender(f"http://127.0.0.1:{port}/json/close/{target_id}")
            closed = True
        except Exception:
            continue
    return closed


def windows_autostart_command(app_exe: str) -> str:
    return f'"{app_exe}" --hidden'


def linux_desktop_entry(app_exe: str) -> str:
    exec_line = f'"{app_exe}" --hidden' if " " in app_exe else f"{app_exe} --hidden"
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Version=1.0\n"
        "Name=SingSong\n"
        "Comment=SingSong startup script\n"
        f"Exec={exec_line}\n"
        "StartupNotify=false\n"
        "Terminal=false\n"
    )


class RegistryAdapter(Protocol):
    def get(self, name: str) -> str | None: ...

    def set(self, name: str, value: str) -> None: ...

    def delete(self, name: str) -> None: ...


class WindowsRunRegistry:
    """HKCU Run registry access for the autostart entry."""

    def __init__(self, key_path: str = WINDOWS_RUN_KEY) -> None:
        self.key_path = key_path

    def get(self, name: str) -> str | None:
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, self.key_path, 0, winreg.KEY_READ
            ) as key:
                value, _ = winreg.QueryValueEx(key, name)
                return str(value)
        except FileNotFoundError:
            return None

    def set(self, name: str, value: str) -> None:
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.key_path) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)

    def delete(self, name: str) -> None:
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, self.key_path, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, name)
        except FileNotFoundError:
            pass


class AutostartManager:
    """Start-at-login entry for the installed desktop app (Windows Run key or XDG autostart)."""

    def __init__(
        self,
        app_exe: str | None,
        platform: str | None = None,
        home: Path | None = None,
        registry: RegistryAdapter | None = None,
    ) -> None:
        self.app_exe = app_exe
        self.platform = platform or sys.platform
        self.home = Path(home) if home is not None else None
        self._registry = registry
        self.supported = bool(app_exe) and self.platform in {"win32", "linux"}

    def _registry_adapter(self) -> RegistryAdapter:
        return self._registry if self._registry is not None else WindowsRunRegistry()

    @property
    def desktop_path(self) -> Path:
        if self.home is None:
            config_home = os.environ.get("XDG_CONFIG_HOME")
            base = Path(config_home) if config_home else Path.home() / ".config"
        else:
            base = self.home / ".config"
        return base / "autostart" / DESKTOP_FILE_NAME

    def enabled(self) -> bool:
        if not self.supported:
            return False
        if self.platform == "win32":
            return self._registry_adapter().get(AUTOSTART_VALUE_NAME) is not None
        return self.desktop_path.is_file()

    def state(self) -> dict:
        return {"supported": self.supported, "enabled": self.enabled()}

    def enable(self) -> None:
        if not self.supported:
            raise ValueError(
                "Start at login is only available in the installed desktop app."
            )
        if self.platform == "win32":
            self._registry_adapter().set(
                AUTOSTART_VALUE_NAME, windows_autostart_command(str(self.app_exe))
            )
            return
        path = self.desktop_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(linux_desktop_entry(str(self.app_exe)), encoding="utf-8")

    def disable(self) -> None:
        if not self.supported:
            raise ValueError(
                "Start at login is only available in the installed desktop app."
            )
        if self.platform == "win32":
            self._registry_adapter().delete(AUTOSTART_VALUE_NAME)
            return
        try:
            self.desktop_path.unlink()
        except FileNotFoundError:
            pass


def sidecar_label() -> str:
    return sys.executable if getattr(sys, "frozen", False) else "source run"


def diagnostics_text(
    *,
    app_version: str,
    server_version: str,
    platform: str,
    os_name_value: str | None,
    desktop_shell: bool,
    setup_complete: bool,
    setup_needed: bool,
    now_playing_title: str | None,
    queue_length: int,
    chrome_path: str | None,
    chrome_note: str | None,
    chrome_profile: str | None,
    sidecar: str,
    data_dir: str,
    logs_dir: str,
) -> str:
    platform_line = f"{platform} ({os_name_value})" if os_name_value else platform
    party_busy = now_playing_title is not None or queue_length > 0
    lines = [
        f"SingSong {app_version}",
        f"Server version: {server_version}",
        f"Platform: {platform_line}",
        f"Desktop shell: {'yes' if desktop_shell else 'no'}",
        f"Setup complete: {setup_complete}",
        f"Setup needed: {setup_needed}",
        f"Party busy: {party_busy}",
        f"Now playing: {now_playing_title or 'none'}",
        f"Queue length: {queue_length}",
        f"Chrome: {chrome_path or 'not found'}",
        f"Chrome note: {chrome_note or 'none'}",
        f"Chrome profile: {chrome_profile or 'not found'}",
        f"Sidecar: {sidecar}",
        f"Data: {data_dir}",
        f"Logs: {logs_dir}",
    ]
    return "\n".join(lines) + "\n"
