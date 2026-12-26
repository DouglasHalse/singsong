import subprocess
from types import SimpleNamespace

from singsong.firewall import (
    firewall_command,
    firewall_plan,
    firewall_status,
    request_firewall_rule,
)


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

    assert (
        request_firewall_rule(
            8765, popen=fake_popen, platform_name="linux", which=lambda name: None
        )
        is False
    )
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


class FakeRun:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        key = " ".join(cmd)
        return self.responses.get(key, SimpleNamespace(returncode=1, stdout="", stderr=""))


def which_from(*names):
    available = set(names)
    return lambda name: f"/usr/bin/{name}" if name in available else None


def test_linux_ufw_active_and_allowed():
    run = FakeRun(
        {
            "ufw status": SimpleNamespace(
                returncode=0,
                stdout="Status: active\n\nTo Action From\n-- ---\n8765/tcp ALLOW Anywhere\n",
                stderr="",
            )
        }
    )
    plan = firewall_plan(8765, platform_name="linux", which=which_from("ufw"), run=run)
    assert plan.backend == "ufw"
    assert plan.active is True
    assert plan.allowed is True
    assert plan.command == "sudo ufw allow 8765/tcp"
    assert plan.auto is True
    assert plan.auto_command == ("pkexec", "ufw", "allow", "8765/tcp")
    assert "already allows" in plan.guidance


def test_linux_ufw_active_not_allowed_yet():
    run = FakeRun(
        {
            "ufw status": SimpleNamespace(
                returncode=0,
                stdout="Status: active\n\nTo Action From\n-- ---\n22/tcp ALLOW Anywhere\n",
                stderr="",
            )
        }
    )
    plan = firewall_plan(8765, platform_name="linux", which=which_from("ufw"), run=run)
    assert plan.backend == "ufw"
    assert plan.active is True
    assert plan.allowed is False
    assert "does not allow" in plan.guidance


def test_linux_ufw_inactive():
    run = FakeRun(
        {"ufw status": SimpleNamespace(returncode=0, stdout="Status: inactive\n", stderr="")}
    )
    plan = firewall_plan(8765, platform_name="linux", which=which_from("ufw"), run=run)
    assert plan.active is False
    assert plan.allowed is None
    assert "inactive" in plan.guidance


def test_linux_ufw_requires_root_is_reported_as_unknown():
    run = FakeRun(
        {
            "ufw status": SimpleNamespace(
                returncode=1,
                stdout="",
                stderr="ERROR: You need to be root to run this script\n",
            )
        }
    )
    plan = firewall_plan(8765, platform_name="linux", which=which_from("ufw"), run=run)
    assert plan.active is None
    assert plan.allowed is None
    assert plan.auto is True
    assert plan.command == "sudo ufw allow 8765/tcp"


def test_linux_firewalld_running_and_allowed():
    run = FakeRun(
        {
            "firewall-cmd --state": SimpleNamespace(returncode=0, stdout="running\n", stderr=""),
            "firewall-cmd --query-port=8765/tcp": SimpleNamespace(
                returncode=0, stdout="yes\n", stderr=""
            ),
        }
    )
    plan = firewall_plan(
        8765, platform_name="linux", which=which_from("firewall-cmd"), run=run
    )
    assert plan.backend == "firewalld"
    assert plan.active is True
    assert plan.allowed is True
    assert "--permanent --add-port=8765/tcp" in plan.command
    assert "--reload" in plan.command
    assert plan.auto is True
    assert plan.auto_command is not None and plan.auto_command[0] == "pkexec"


def test_linux_firewalld_not_running():
    run = FakeRun(
        {
            "firewall-cmd --state": SimpleNamespace(
                returncode=252, stdout="", stderr="FirewallD is not running\n"
            )
        }
    )
    plan = firewall_plan(
        8765, platform_name="linux", which=which_from("firewall-cmd"), run=run
    )
    assert plan.backend == "firewalld"
    assert plan.active is False
    assert plan.allowed is None
    assert "not running" in plan.guidance


def test_linux_fallback_guidance_when_no_backend_found():
    plan = firewall_plan(8765, platform_name="linux", which=lambda name: None, run=FakeRun({}))
    assert plan.backend == "iptables"
    assert plan.auto is False
    assert plan.auto_command is None
    assert "iptables" in plan.command and "8765" in plan.command
    assert "ufw" in plan.guidance and "firewalld" in plan.guidance


def test_linux_detection_does_not_raise_on_timeout():
    def timing_out(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout", 2))

    plan = firewall_plan(8765, platform_name="linux", which=which_from("ufw"), run=timing_out)
    assert plan.backend == "ufw"
    assert plan.active is None
    assert plan.allowed is None


def test_windows_plan_keeps_netsh_command():
    plan = firewall_plan(8765, platform_name="win32")
    assert plan.backend == "netsh"
    assert plan.auto is True
    assert plan.command == " ".join(firewall_command(8765))
    assert "UAC" in plan.guidance
    status = firewall_status(8765, platform_name="win32")
    assert status["platform"] == "win32"
    assert status["auto"] is True
    assert status["command"] == plan.command


def test_request_firewall_rule_linux_uses_pkexec_when_available():
    calls = []
    run = FakeRun(
        {"ufw status": SimpleNamespace(returncode=0, stdout="Status: inactive\n", stderr="")}
    )

    def fake_popen(args, **kwargs):
        calls.append((args, kwargs))

    result = request_firewall_rule(
        8765,
        popen=fake_popen,
        platform_name="linux",
        which=which_from("ufw", "pkexec"),
        run=run,
    )
    assert result is True
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == ["pkexec", "ufw", "allow", "8765/tcp"]
    assert kwargs["stdout"] is not None


def test_request_firewall_rule_linux_without_pkexec_returns_false():
    calls = []
    run = FakeRun(
        {"ufw status": SimpleNamespace(returncode=0, stdout="Status: inactive\n", stderr="")}
    )

    def fake_popen(*args, **kwargs):
        calls.append((args, kwargs))

    assert (
        request_firewall_rule(
            8765,
            popen=fake_popen,
            platform_name="linux",
            which=which_from("ufw"),
            run=run,
        )
        is False
    )
    assert calls == []


def test_request_firewall_rule_linux_pkexec_failure_returns_false():
    run = FakeRun(
        {"ufw status": SimpleNamespace(returncode=0, stdout="Status: inactive\n", stderr="")}
    )

    def failing_popen(*args, **kwargs):
        raise OSError("pkexec failed")

    assert (
        request_firewall_rule(
            8765,
            popen=failing_popen,
            platform_name="linux",
            which=which_from("ufw", "pkexec"),
            run=run,
        )
        is False
    )


def test_request_firewall_rule_linux_generic_backend_returns_false():
    calls = []

    def fake_popen(*args, **kwargs):
        calls.append((args, kwargs))

    assert (
        request_firewall_rule(
            8765,
            popen=fake_popen,
            platform_name="linux",
            which=which_from("pkexec"),
            run=FakeRun({}),
        )
        is False
    )
    assert calls == []
