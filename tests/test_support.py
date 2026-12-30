import subprocess
import json

import pytest

from singsong.support import (
    YOUTUBE_SIGNIN_URL,
    AutostartManager,
    close_youtube_signin_window,
    devtools_active_port,
    devtools_cookies,
    devtools_websocket_url,
    diagnostics_text,
    innertube_account,
    linux_desktop_entry,
    linux_distro_name,
    open_chrome_window,
    platform_label,
    sapisid_authorization,
    windows_autostart_command,
    youtube_account_from_payload,
    youtube_account_from_profile,
    youtube_cookie_jar,
    youtube_cookies_signed_in,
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


def test_open_chrome_window_launches_an_app_window_of_the_singsong_profile(tmp_path):
    calls = []

    def spawn(argv, **kwargs):
        calls.append((argv, kwargs))

    profile = tmp_path / "chrome-profile"
    assert open_chrome_window("C:/Chrome/chrome.exe", str(profile), YOUTUBE_SIGNIN_URL, spawn=spawn)
    argv, kwargs = calls[0]
    assert argv[0] == "C:/Chrome/chrome.exe"
    assert argv[1] == f"--app={YOUTUBE_SIGNIN_URL}"
    assert argv[2] == f"--user-data-dir={profile}"
    assert "--disable-blink-features=AutomationControlled" in argv
    assert "--test-type" in argv
    assert "--no-first-run" in argv
    assert "--no-default-browser-check" in argv
    assert kwargs["stdout"] is subprocess.DEVNULL
    assert kwargs["stderr"] is subprocess.DEVNULL
    assert profile.is_dir()


def test_open_chrome_window_returns_false_without_chrome_or_profile():
    calls = []
    spawn = lambda *args, **kwargs: calls.append(args)  # noqa: E731
    assert not open_chrome_window(None, "/tmp/profile", YOUTUBE_SIGNIN_URL, spawn=spawn)
    assert not open_chrome_window("/opt/chrome", None, YOUTUBE_SIGNIN_URL, spawn=spawn)
    assert not open_chrome_window("", "", YOUTUBE_SIGNIN_URL, spawn=spawn)
    assert calls == []


def test_open_chrome_window_reports_a_failed_spawn(tmp_path):
    def spawn(argv, **kwargs):
        raise OSError("Chrome went missing")

    assert not open_chrome_window("/opt/chrome", str(tmp_path / "p"), YOUTUBE_SIGNIN_URL, spawn=spawn)


class FakeDevtoolsSocket:
    def __init__(self, responses):
        self.responses = list(responses)
        self.sent = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def send(self, text):
        self.sent.append(json.loads(text))

    def recv(self, timeout=None):
        return json.dumps(self.responses.pop(0))


def test_devtools_websocket_url_reads_the_port_file(tmp_path):
    (tmp_path / "DevToolsActivePort").write_text("5678\n/devtools/browser/abc-123\n", encoding="utf-8")
    assert devtools_websocket_url(tmp_path) == "ws://127.0.0.1:5678/devtools/browser/abc-123"
    assert devtools_websocket_url(None) is None
    assert devtools_websocket_url(tmp_path / "missing") is None


def test_devtools_websocket_url_rejects_malformed_port_files(tmp_path):
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "DevToolsActivePort").write_text("not-a-port\n/devtools/browser/x\n", encoding="utf-8")
    assert devtools_websocket_url(bad) is None
    (bad / "DevToolsActivePort").write_text("5678\n/some/other/path\n", encoding="utf-8")
    assert devtools_websocket_url(bad) is None
    (bad / "DevToolsActivePort").write_text("5678\n", encoding="utf-8")
    assert devtools_websocket_url(bad) is None


def test_youtube_cookies_signed_in_requires_login_info_and_a_sapisid_cookie():
    login = {"domain": ".youtube.com", "name": "LOGIN_INFO", "value": "v"}
    sapisid = {"domain": ".youtube.com", "name": "SAPISID", "value": "abc"}
    assert youtube_cookies_signed_in([login, sapisid])
    assert youtube_cookies_signed_in(
        [login, {"domain": "www.youtube.com", "name": "__Secure-3PAPISID", "value": "x"}]
    )
    assert not youtube_cookies_signed_in([sapisid])
    assert not youtube_cookies_signed_in([login])
    assert not youtube_cookies_signed_in(
        [login, {"domain": ".youtube.com", "name": "VISITOR_INFO1_LIVE", "value": "v"}]
    )
    # Google-domain cookies are not sent to youtube.com.
    assert not youtube_cookies_signed_in(
        [login, {"domain": ".google.com", "name": "SAPISID", "value": "abc"}]
    )


def test_youtube_cookie_jar_keeps_only_youtube_cookies_with_values():
    jar = youtube_cookie_jar(
        [
            {"domain": ".youtube.com", "name": "SAPISID", "value": "abc"},
            {"domain": "www.youtube.com", "name": "PREF", "value": "f1=1"},
            {"domain": ".google.com", "name": "SID", "value": "google-only"},
            {"domain": ".youtube.com", "name": "EMPTY", "value": ""},
        ]
    )
    assert jar == {"SAPISID": "abc", "PREF": "f1=1"}


def test_sapisid_authorization_uses_the_sapisidhash_scheme():
    import hashlib

    timestamp = 1700000000
    expected = hashlib.sha1(f"{timestamp} abc https://www.youtube.com".encode()).hexdigest()
    assert sapisid_authorization("abc", timestamp) == f"SAPISIDHASH {timestamp}_{expected}"


def test_youtube_account_from_payload_reads_the_selected_account():
    payload = {
        "actions": [
            {
                "updateAccountsList": {
                    "contents": [
                        {
                            "accountItem": {
                                "accountName": {"simpleText": "Other Channel"},
                                "accountByline": {"simpleText": "other@gmail.com"},
                                "isSelected": False,
                            }
                        },
                        {
                            "accountItem": {
                                "accountName": {"runs": [{"text": "Douglas "}, {"text": "Halse"}]},
                                "accountByline": {"runs": [{"text": "singer@gmail.com"}]},
                                "isSelected": True,
                            }
                        },
                    ]
                }
            }
        ]
    }
    assert youtube_account_from_payload(payload) == {
        "email": "singer@gmail.com",
        "name": "Douglas Halse",
    }
    assert youtube_account_from_payload({"selectText": "Sign in"}) == {}
    only_handle = {"accountItem": {"accountName": {"simpleText": "Channel"}, "accountByline": {"simpleText": "@handle"}}}
    assert youtube_account_from_payload({"x": only_handle}) == {"name": "Channel"}
    name_is_email = {"accountItem": {"accountName": {"simpleText": "me@gmail.com"}}}
    assert youtube_account_from_payload({"x": name_is_email}) == {"email": "me@gmail.com"}


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def test_innertube_account_posts_the_account_switcher_request():
    calls = []
    payload = {
        "actions": [
            {
                "accountItem": {
                    "accountName": {"simpleText": "Douglas"},
                    "accountByline": {"simpleText": "singer@gmail.com"},
                    "isSelected": True,
                }
            }
        ]
    }

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(200, payload)

    cookies = [
        {"domain": ".youtube.com", "name": "LOGIN_INFO", "value": "v"},
        {"domain": ".youtube.com", "name": "SAPISID", "value": "abc"},
        {"domain": ".youtube.com", "name": "VISITOR_INFO1_LIVE", "value": "visitor"},
    ]
    assert innertube_account(cookies, post=post) == {"email": "singer@gmail.com", "name": "Douglas"}
    url, kwargs = calls[0]
    assert url.endswith("/youtubei/v1/account/accounts_list?prettyPrint=false")
    headers = kwargs["headers"]
    assert headers["Authorization"].startswith("SAPISIDHASH ")
    assert "SAPISID=abc" in headers["Cookie"]
    assert kwargs["json"]["accountReadMask"]["returnOwner"] is True
    assert kwargs["json"]["context"]["client"]["clientName"] == "WEB"


def test_innertube_account_returns_empty_when_the_request_fails():
    cookies = [{"domain": ".youtube.com", "name": "SAPISID", "value": "abc"}]
    assert innertube_account(cookies, post=lambda url, **kw: FakeResponse(401, {})) == {}
    assert innertube_account(cookies, post=lambda url, **kw: FakeResponse(200, {"selectText": "x"})) == {}

    def boom(url, **kwargs):
        raise OSError("offline")

    assert innertube_account(cookies, post=boom) == {}
    assert innertube_account(
        [{"domain": ".youtube.com", "name": "LOGIN_INFO", "value": "v"}], post=boom
    ) == {}


def test_devtools_cookies_reads_cookies_from_the_browser_endpoint(tmp_path):
    (tmp_path / "DevToolsActivePort").write_text("5678\n/devtools/browser/abc-123\n", encoding="utf-8")
    cookie = {"domain": ".youtube.com", "name": "LOGIN_INFO", "value": "v"}
    socket = FakeDevtoolsSocket(
        [
            {"method": "some.event"},
            {"id": 1, "result": {"cookies": [cookie]}},
        ]
    )
    calls = []

    def connect(url, **kwargs):
        calls.append((url, kwargs))
        return socket

    assert devtools_cookies(tmp_path, connect=connect) == [cookie]
    assert calls[0][0] == "ws://127.0.0.1:5678/devtools/browser/abc-123"
    assert socket.sent == [{"id": 1, "method": "Storage.getCookies"}]


def test_devtools_cookies_is_none_without_an_answer(tmp_path):
    (tmp_path / "DevToolsActivePort").write_text("5678\n/devtools/browser/abc-123\n", encoding="utf-8")

    def refusing(url, **kwargs):
        raise OSError("connection refused")

    assert devtools_cookies(tmp_path, connect=refusing) is None
    assert devtools_cookies(None, connect=refusing) is None
    assert devtools_cookies(tmp_path / "missing", connect=refusing) is None


def test_youtube_account_from_profile_is_none_until_signed_in(tmp_path):
    (tmp_path / "DevToolsActivePort").write_text("5678\n/devtools/browser/abc-123\n", encoding="utf-8")
    called = []

    def post(url, **kwargs):
        called.append(url)
        return FakeResponse(200, {})

    visitor_only = [{"domain": ".youtube.com", "name": "VISITOR_INFO1_LIVE", "value": "v"}]
    socket = FakeDevtoolsSocket([{"id": 1, "result": {"cookies": visitor_only}}])
    assert youtube_account_from_profile(tmp_path, connect=lambda url, **kw: socket, post=post) is None
    assert called == []


def test_youtube_account_from_profile_reads_the_account_once_signed_in(tmp_path):
    (tmp_path / "DevToolsActivePort").write_text("5678\n/devtools/browser/abc-123\n", encoding="utf-8")
    signed_in = [
        {"domain": ".youtube.com", "name": "LOGIN_INFO", "value": "v"},
        {"domain": ".youtube.com", "name": "SAPISID", "value": "abc"},
    ]
    socket = FakeDevtoolsSocket([{"id": 1, "result": {"cookies": signed_in}}])
    payload = {
        "accountItem": {
            "accountName": {"simpleText": "Douglas"},
            "accountByline": {"simpleText": "singer@gmail.com"},
            "isSelected": True,
        }
    }

    def post(url, **kwargs):
        return FakeResponse(200, payload)

    assert youtube_account_from_profile(
        tmp_path, connect=lambda url, **kw: socket, post=post
    ) == {"email": "singer@gmail.com", "name": "Douglas"}

    def refusing(url, **kwargs):
        raise OSError("connection refused")

    assert youtube_account_from_profile(tmp_path, connect=refusing) is None


class FakeDevtoolsReply:
    def __init__(self, payload=None):
        self._payload = payload

    def json(self):
        return self._payload


def test_devtools_active_port_parses_the_port_file(tmp_path):
    (tmp_path / "DevToolsActivePort").write_text("5678\n/devtools/browser/abc-123\n", encoding="utf-8")
    assert devtools_active_port(tmp_path) == (5678, "/devtools/browser/abc-123")
    assert devtools_active_port(None) is None
    assert devtools_active_port(tmp_path / "missing") is None


def test_close_youtube_signin_window_closes_only_google_pages(tmp_path):
    (tmp_path / "DevToolsActivePort").write_text("5678\n/devtools/browser/abc-123\n", encoding="utf-8")
    targets = [
        {"id": "host", "type": "page", "url": "http://localhost:8765/host?v=1"},
        {"id": "google", "type": "page", "url": "https://accounts.google.com/v3/signin/identifier"},
        {"id": "youtube", "type": "page", "url": "https://www.youtube.com/"},
        {"id": "worker", "type": "service_worker", "url": "https://www.youtube.com/sw.js"},
        {"id": "", "type": "page", "url": "https://www.youtube.com/"},
    ]
    calls = []

    def get(url):
        calls.append(url)
        return FakeDevtoolsReply(targets if url.endswith("/json/list") else None)

    assert close_youtube_signin_window(tmp_path, get=get)
    assert calls == [
        "http://127.0.0.1:5678/json/list",
        "http://127.0.0.1:5678/json/close/google",
        "http://127.0.0.1:5678/json/close/youtube",
    ]


def test_close_youtube_signin_window_is_false_without_a_window_or_browser(tmp_path):
    assert not close_youtube_signin_window(None)
    assert not close_youtube_signin_window(tmp_path / "missing")
    (tmp_path / "DevToolsActivePort").write_text("5678\n/devtools/browser/abc-123\n", encoding="utf-8")

    def refusing(url):
        raise OSError("connection refused")

    assert not close_youtube_signin_window(tmp_path, get=refusing)
    host_only = lambda url: FakeDevtoolsReply(  # noqa: E731
        [{"id": "host", "type": "page", "url": "http://localhost:8765/host"}]
    )
    assert not close_youtube_signin_window(tmp_path, get=host_only)
