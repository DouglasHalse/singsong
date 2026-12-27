"""Desktop-shell support helpers: platform labels, folders, autostart and diagnostics."""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

AUTOSTART_VALUE_NAME = "SingSong"
WINDOWS_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
DESKTOP_FILE_NAME = "SingSong.desktop"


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
