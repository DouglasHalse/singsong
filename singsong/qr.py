from __future__ import annotations

import io
from functools import lru_cache

import segno


def guest_url(host: str, port: int, room_code: str, version: str | None = None) -> str:
    url = f"http://{host}:{port}/?room={room_code}"
    if version:
        url += f"&v={version}"
    return url


def display_url(host: str, port: int, room_code: str) -> str:
    return f"http://{host}:{port}/display?room={room_code}"


# Every display snapshot carries the QR SVG and the host republishes snapshots four times a
# second while a song plays; the SVG only depends on the URL.
@lru_cache(maxsize=8)
def make_qr_svg(data: str) -> str:
    qr = segno.make(data, error="m")
    buffer = io.BytesIO()
    qr.save(
        buffer,
        kind="svg",
        scale=6,
        border=2,
        dark="#090b12",
        light="#ffffff",
        xmldecl=False,
        svgns=True,
        omitsize=True,
    )
    return buffer.getvalue().decode("utf-8")
