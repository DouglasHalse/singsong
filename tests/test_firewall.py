from singsong.firewall import firewall_command, request_firewall_rule


def test_firewall_command_contains_private_rule():
    cmd = firewall_command(8765)
    assert cmd[0] == "netsh"
    assert "name=SingSong 8765" in cmd
    assert "localport=8765" in cmd
    assert "profile=private" in cmd
    assert "protocol=TCP" in cmd


def test_firewall_is_windows_only():
    calls = []

    def fake_popen(*args, **kwargs):
        calls.append((args, kwargs))

    assert request_firewall_rule(8765, popen=fake_popen, platform_name="linux") is False
    assert calls == []


def test_firewall_uses_elevated_powershell_on_windows():
    calls = []

    def fake_popen(args, **kwargs):
        calls.append((args, kwargs))

    assert request_firewall_rule(8765, popen=fake_popen, platform_name="win32") is True
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args[0] == "powershell"
    script = args[-1]
    assert "-Verb RunAs" in script
    assert "netsh" in script
    assert "localport=8765" in script
    assert kwargs["stdout"] is not None
