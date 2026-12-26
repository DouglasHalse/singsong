import pytest

from singsong.support import (
    AutostartManager,
    diagnostics_text,
    linux_desktop_entry,
    linux_distro_name,
    platform_label,
    windows_autostart_command,
)


class FakeRegistry:
    def __init__(self):
        self.values = {}

    def get(self, name):
        return self.values.get(name)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        self.values.pop(name, None)


def test_linux_desktop_entry_formatting():
    entry = linux_desktop_entry("/opt/singsong/singsong")
    assert entry == (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Version=1.0\n"
        "Name=SingSong\n"
        "Comment=SingSong startup script\n"
        "Exec=/opt/singsong/singsong --hidden\n"
        "StartupNotify=false\n"
        "Terminal=false\n"
    )
    spaced = linux_desktop_entry("/home/me/My Apps/SingSong")
    assert 'Exec="/home/me/My Apps/SingSong" --hidden\n' in spaced


def test_windows_autostart_command_quotes_the_exe_path():
    assert (
        windows_autostart_command(r"C:\Apps\SingSong\SingSong.exe")
        == r'"C:\Apps\SingSong\SingSong.exe" --hidden'
    )


def test_autostart_manager_linux_writes_reads_and_removes_desktop_entry(tmp_path):
    manager = AutostartManager("/usr/bin/singsong", platform="linux", home=tmp_path)
    assert manager.supported is True
    assert manager.state() == {"supported": True, "enabled": False}
    manager.enable()
    desktop = tmp_path / ".config" / "autostart" / "SingSong.desktop"
    assert desktop.is_file()
    assert "Exec=/usr/bin/singsong --hidden" in desktop.read_text(encoding="utf-8")
    assert manager.enabled() is True
    assert manager.state() == {"supported": True, "enabled": True}
    manager.disable()
    assert not desktop.exists()
    manager.disable()
    assert manager.state() == {"supported": True, "enabled": False}


def test_autostart_manager_linux_quotes_paths_with_spaces(tmp_path):
    manager = AutostartManager("/home/me/My Apps/SingSong", platform="linux", home=tmp_path)
    manager.enable()
    text = (tmp_path / ".config" / "autostart" / "SingSong.desktop").read_text(encoding="utf-8")
    assert 'Exec="/home/me/My Apps/SingSong" --hidden' in text


def test_autostart_manager_windows_uses_injected_registry():
    registry = FakeRegistry()
    manager = AutostartManager(
        r"C:\Apps\SingSong\SingSong.exe",
        platform="win32",
        registry=registry,
    )
    assert manager.state() == {"supported": True, "enabled": False}
    manager.enable()
    assert registry.values["SingSong"] == r'"C:\Apps\SingSong\SingSong.exe" --hidden'
    assert manager.state() == {"supported": True, "enabled": True}
    manager.disable()
    assert "SingSong" not in registry.values
    assert manager.state() == {"supported": True, "enabled": False}


def test_autostart_manager_unsupported_cases():
    source_run = AutostartManager(None, platform="win32")
    assert source_run.supported is False
    assert source_run.state() == {"supported": False, "enabled": False}
    with pytest.raises(ValueError):
        source_run.enable()
    with pytest.raises(ValueError):
        source_run.disable()
    macos = AutostartManager("/Applications/SingSong.app", platform="darwin")
    assert macos.supported is False
    with pytest.raises(ValueError):
        macos.enable()


def test_platform_and_os_name_helpers():
    assert platform_label("win32") == "Windows"
    assert platform_label("linux") == "Linux"
    assert platform_label("darwin") == "macOS"
    content = 'NAME="Ubuntu"\nPRETTY_NAME="Ubuntu 24.04.3 LTS"\nID=ubuntu\n'
    assert linux_distro_name(content) == "Ubuntu 24.04.3 LTS"
    assert linux_distro_name('NAME="NoPretty"') is None


def test_diagnostics_text_lines():
    text = diagnostics_text(
        app_version="0.2.0",
        server_version="0.2.0",
        platform="Linux",
        os_name_value="Ubuntu 24.04.3 LTS",
        desktop_shell=True,
        setup_complete=False,
        setup_needed=True,
        now_playing_title=None,
        queue_length=0,
        chrome_path=None,
        chrome_note="snap note",
        chrome_profile=None,
        sidecar="source run",
        data_dir="/data",
        logs_dir="/data/logs",
    )
    assert text.splitlines() == [
        "SingSong 0.2.0",
        "Server version: 0.2.0",
        "Platform: Linux (Ubuntu 24.04.3 LTS)",
        "Desktop shell: yes",
        "Setup complete: False",
        "Setup needed: True",
        "Party busy: False",
        "Now playing: none",
        "Queue length: 0",
        "Chrome: not found",
        "Chrome note: snap note",
        "Chrome profile: not found",
        "Sidecar: source run",
        "Data: /data",
        "Logs: /data/logs",
    ]
    busy = diagnostics_text(
        app_version="0.2.0",
        server_version="0.2.0",
        platform="Windows",
        os_name_value=None,
        desktop_shell=False,
        setup_complete=True,
        setup_needed=False,
        now_playing_title="Creep",
        queue_length=2,
        chrome_path=r"C:\Chrome\chrome.exe",
        chrome_note=None,
        chrome_profile=r"C:\Data\chrome-profile",
        sidecar=bootstrap_sidecar(),
        data_dir="/data",
        logs_dir="/data/logs",
    )
    lines = busy.splitlines()
    assert "Platform: Windows" in lines
    assert "Desktop shell: no" in lines
    assert "Party busy: True" in lines
    assert "Now playing: Creep" in lines
    assert "Queue length: 2" in lines
    assert r"Chrome: C:\Chrome\chrome.exe" in lines
    assert "Chrome note: none" in lines


def bootstrap_sidecar():
    from singsong.support import sidecar_label

    return sidecar_label()
