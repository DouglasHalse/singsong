from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass

FIREWALL_RULE_NAME = "SingSong"
DETECT_TIMEOUT_SEC = 2.0


def firewall_command(port: int = 8765) -> list[str]:
    return [
        "netsh",
        "advfirewall",
        "firewall",
        "add",
        "rule",
        f"name={FIREWALL_RULE_NAME} {port}",
        "dir=in",
        "action=allow",
        "protocol=TCP",
        f"localport={port}",
        "profile=private",
    ]


@dataclass(frozen=True)
class FirewallPlan:
    platform: str
    backend: str
    active: bool | None
    allowed: bool | None
    command: str
    auto: bool
    auto_command: tuple[str, ...] | None
    guidance: str

    def to_public(self) -> dict:
        return {
            "platform": self.platform,
            "backend": self.backend,
            "active": self.active,
            "allowed": self.allowed,
            "command": self.command,
            "auto": self.auto,
            "guidance": self.guidance,
        }


def _output(result) -> str:
    stdout = getattr(result, "stdout", "") or ""
    stderr = getattr(result, "stderr", "") or ""
    return f"{stdout}\n{stderr}".strip()


def _run(cmd: list[str], *, run, timeout: float = DETECT_TIMEOUT_SEC) -> tuple[int, str]:
    try:
        result = run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return -1, ""
    return getattr(result, "returncode", -1), _output(result)


def _windows_plan(port: int) -> FirewallPlan:
    return FirewallPlan(
        platform="win32",
        backend="netsh",
        active=True,
        allowed=None,
        command=" ".join(firewall_command(port)),
        auto=True,
        auto_command=None,
        guidance=(
            "Windows asks for permission with a UAC prompt. Click Yes, then test "
            "the guest URL from a phone."
        ),
    )


def _ufw_plan(port: int, *, which, run) -> FirewallPlan | None:
    if not which("ufw"):
        return None
    command = f"sudo ufw allow {port}/tcp"
    auto_command = ("pkexec", "ufw", "allow", f"{port}/tcp")
    code, output = _run(["ufw", "status"], run=run)
    lower = output.lower()
    if code != 0 or "status:" not in lower:
        return FirewallPlan(
            platform="linux",
            backend="ufw",
            active=None,
            allowed=None,
            command=command,
            auto=True,
            auto_command=auto_command,
            guidance=(
                "ufw could not be checked without an administrator password. Approve the "
                "password prompt or run the command below, then test the guest URL from a phone."
            ),
        )
    if "status: active" not in lower:
        return FirewallPlan(
            platform="linux",
            backend="ufw",
            active=False,
            allowed=None,
            command=command,
            auto=True,
            auto_command=auto_command,
            guidance=(
                "ufw is installed but inactive, so no rule is needed. If a phone still "
                "cannot connect, check another firewall on this PC."
            ),
        )
    allowed = False
    for line in output.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] in {f"{port}/tcp", str(port)} and parts[1].upper() == "ALLOW":
            allowed = True
            break
    return FirewallPlan(
        platform="linux",
        backend="ufw",
        active=True,
        allowed=allowed,
        command=command,
        auto=True,
        auto_command=auto_command,
        guidance=(
            f"ufw is active and already allows TCP {port}."
            if allowed
            else f"ufw is active and does not allow TCP {port} yet. Approve the password prompt "
            "or run the command below, then test the guest URL from a phone."
        ),
    )


def _firewalld_plan(port: int, *, which, run) -> FirewallPlan | None:
    if not which("firewall-cmd"):
        return None
    command = (
        f"sudo firewall-cmd --permanent --add-port={port}/tcp && sudo firewall-cmd --reload"
    )
    auto_command = (
        "pkexec",
        "sh",
        "-c",
        f"firewall-cmd --permanent --add-port={port}/tcp && firewall-cmd --reload",
    )
    code, output = _run(["firewall-cmd", "--state"], run=run)
    lower = output.lower()
    active = code == 0 and "running" in lower and "not running" not in lower
    if not active:
        return FirewallPlan(
            platform="linux",
            backend="firewalld",
            active=False,
            allowed=None,
            command=command,
            auto=True,
            auto_command=auto_command,
            guidance=(
                "firewalld is not running, so no rule is needed. If a phone still cannot "
                "connect, check another firewall on this PC."
            ),
        )
    _, query = _run(["firewall-cmd", f"--query-port={port}/tcp"], run=run)
    allowed = query.strip().lower().splitlines()[-1].strip() == "yes" if query.strip() else False
    return FirewallPlan(
        platform="linux",
        backend="firewalld",
        active=True,
        allowed=allowed,
        command=command,
        auto=True,
        auto_command=auto_command,
        guidance=(
            f"firewalld is running and already allows TCP {port}."
            if allowed
            else f"firewalld is running and does not allow TCP {port} yet. Approve the password "
            "prompt or run the command below, then test the guest URL from a phone."
        ),
    )


def _generic_linux_plan(port: int) -> FirewallPlan:
    return FirewallPlan(
        platform="linux",
        backend="iptables",
        active=None,
        allowed=None,
        command=f"sudo iptables -I INPUT -p tcp --dport {port} -j ACCEPT",
        auto=False,
        auto_command=None,
        guidance=(
            "No ufw or firewalld was detected. Allow inbound TCP port "
            f"{port} in your firewall (use the command below for iptables, or add "
            f"'tcp dport {port} accept' to the input chain with nftables) and make the rule "
            "persistent, then test the guest URL from a phone."
        ),
    )


def firewall_plan(
    port: int = 8765,
    *,
    platform_name: str = sys.platform,
    which=shutil.which,
    run=subprocess.run,
) -> FirewallPlan:
    if platform_name == "win32":
        return _windows_plan(port)
    if platform_name.startswith("linux"):
        return (
            _ufw_plan(port, which=which, run=run)
            or _firewalld_plan(port, which=which, run=run)
            or _generic_linux_plan(port)
        )
    return FirewallPlan(
        platform=platform_name,
        backend="unsupported",
        active=None,
        allowed=None,
        command="",
        auto=False,
        auto_command=None,
        guidance=(
            f"Automatic firewall setup is not available on this platform. Allow inbound TCP "
            f"port {port} in your firewall manually, then test the guest URL from a phone."
        ),
    )


def firewall_status(
    port: int = 8765,
    *,
    platform_name: str = sys.platform,
    which=shutil.which,
    run=subprocess.run,
) -> dict:
    return firewall_plan(port, platform_name=platform_name, which=which, run=run).to_public()


def request_firewall_rule(
    port: int = 8765,
    *,
    popen=subprocess.Popen,
    platform_name: str = sys.platform,
    which=shutil.which,
    run=subprocess.run,
) -> bool:
    """Ask the OS to allow inbound TCP traffic for guests.

    Only launches the elevation prompt; it cannot confirm the user accepted it.
    Setup treats the phone check as the real confirmation.
    """
    if platform_name == "win32":
        args = firewall_command(port)
        quoted_args = ",".join("'" + part.replace("'", "''") + "'" for part in args[1:])
        script = (
            "Start-Process -Verb RunAs -WindowStyle Hidden "
            f"-FilePath '{args[0]}' -ArgumentList @({quoted_args})"
        )
        popen(
            ["powershell", "-NoProfile", "-Command", script],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    if not platform_name.startswith("linux"):
        return False
    plan = firewall_plan(port, platform_name=platform_name, which=which, run=run)
    if not plan.auto or plan.auto_command is None:
        return False
    if not which("pkexec"):
        return False
    try:
        popen(
            list(plan.auto_command),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return True
