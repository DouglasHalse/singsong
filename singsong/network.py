from __future__ import annotations

import socket


def detect_lan_ip() -> str:
    """Best-effort IPv4 address the OS would use for the default route.

    UDP connect() sends no packet. If this picks a VPN/Docker/Tailscale adapter,
    the host overrides it in Setup with one of candidate_lan_ips() or a manual IP.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        address = sock.getsockname()[0]
        return "127.0.0.1" if address.startswith("127.") else address
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def candidate_lan_ips() -> list[str]:
    found: list[str] = []
    detected = detect_lan_ip()
    if detected and detected != "127.0.0.1":
        found.append(detected)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in found and not ip.startswith("127.") and not ip.startswith("169.254."):
                found.append(ip)
    except OSError:
        pass
    return found or ["127.0.0.1"]
