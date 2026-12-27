import xml.etree.ElementTree as ET

from singsong.qr import display_url, guest_url, make_qr_svg


def test_guest_url_includes_room():
    assert guest_url("192.168.1.50", 8765, "ABCD") == "http://192.168.1.50:8765/?room=ABCD"


def test_display_url_includes_room():
    assert (
        display_url("192.168.1.50", 8765, "ABCD")
        == "http://192.168.1.50:8765/display?room=ABCD"
    )


def test_guest_url_can_include_cache_busting_version():
    assert (
        guest_url("192.168.1.50", 8765, "ABCD", "0.1.5")
        == "http://192.168.1.50:8765/?room=ABCD&v=0.1.5"
    )


def test_make_qr_svg_is_parseable_svg():
    svg = make_qr_svg("http://192.168.1.50:8765/?room=ABCD")
    root = ET.fromstring(svg)
    assert root.tag.rsplit("}", 1)[-1] == "svg"
    assert "<path" in svg
