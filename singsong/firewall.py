from __future__ import annotations

import subprocess
import sys

FIREWALL_RULE_NAME = "SingSong"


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


def request_firewall_rule(
    port: int = 8765,
    *,
    popen=subprocess.Popen,
    platform_name: str = sys.platform,
) -> bool:
    """Ask Windows for elevation and add the private-network inbound rule.

    This only launches the UAC prompt; it cannot confirm the user accepted it.
    Setup treats the phone check as the real confirmation.
    """
    if platform_name != "win32":
        return False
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
