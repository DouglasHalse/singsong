import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def load_manifest_module():
    spec = importlib.util.spec_from_file_location(
        "update_manifest", ROOT / "scripts" / "update-manifest.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


manifest = load_manifest_module()
URL_BASE = "https://github.com/DouglasHalse/singsong/releases/download/v0.1.0"


def windows_fragment(**overrides):
    data = manifest.make_fragment(
        platform="windows-x86_64",
        version="0.1.0",
        asset="SingSong_0.1.0_x64-setup.exe",
        signature="WINDOWS_SIG",
        url_base=URL_BASE,
        notes="Release notes",
        pub_date="2026-12-26T10:00:00Z",
    )
    data.update(overrides)
    return data


def linux_fragment(**overrides):
    data = manifest.make_fragment(
        platform="linux-x86_64",
        version="0.1.0",
        asset="SingSong_0.1.0_amd64.AppImage",
        signature="LINUX_SIG",
        url_base=URL_BASE,
        notes="Release notes",
        pub_date="2026-12-26T10:05:00Z",
    )
    data.update(overrides)
    return data


def test_fragment_builds_updater_entry():
    fragment = linux_fragment()
    assert fragment["platform"] == "linux-x86_64"
    assert fragment["url"] == f"{URL_BASE}/SingSong_0.1.0_amd64.AppImage"
    assert fragment["signature"] == "LINUX_SIG"
    assert fragment["version"] == "0.1.0"


def test_fragment_trims_signature_and_rejects_mismatched_asset():
    fragment = manifest.make_fragment(
        platform="windows-x86_64",
        version="0.1.0",
        asset="SingSong_0.1.0_x64-setup.exe",
        signature="  SIG\n",
        url_base=URL_BASE,
    )
    assert fragment["signature"] == "SIG"
    with pytest.raises(manifest.ManifestError):
        manifest.make_fragment(
            platform="windows-x86_64",
            version="0.1.0",
            asset="SingSong_0.1.0_amd64.AppImage",
            signature="SIG",
            url_base=URL_BASE,
        )
    with pytest.raises(manifest.ManifestError):
        manifest.make_fragment(
            platform="linux-x86_64",
            version="0.1.0",
            asset="SingSong_0.1.0_amd64.AppImage",
            signature="",
            url_base=URL_BASE,
        )


def test_merge_combines_windows_and_linux_platforms():
    merged = manifest.merge_manifest(
        [windows_fragment(), linux_fragment()],
        require=("windows-x86_64", "linux-x86_64"),
    )
    assert merged["version"] == "0.1.0"
    assert merged["notes"] == "Release notes"
    assert merged["pub_date"] == "2026-12-26T10:05:00Z"
    assert set(merged["platforms"]) == {"windows-x86_64", "linux-x86_64"}
    assert merged["platforms"]["windows-x86_64"]["signature"] == "WINDOWS_SIG"
    assert merged["platforms"]["windows-x86_64"]["url"].endswith(
        "SingSong_0.1.0_x64-setup.exe"
    )
    assert merged["platforms"]["linux-x86_64"]["signature"] == "LINUX_SIG"
    assert merged["platforms"]["linux-x86_64"]["url"].endswith(
        "SingSong_0.1.0_amd64.AppImage"
    )


def test_merge_rejects_missing_platform():
    with pytest.raises(manifest.ManifestError):
        manifest.merge_manifest(
            [windows_fragment()],
            require=("windows-x86_64", "linux-x86_64"),
        )


def test_merge_rejects_version_mismatch_and_duplicates():
    with pytest.raises(manifest.ManifestError):
        manifest.merge_manifest([windows_fragment(version="0.1.1"), linux_fragment()])
    with pytest.raises(manifest.ManifestError):
        manifest.merge_manifest([windows_fragment(), windows_fragment()])


def test_merge_notes_file_overrides_fragment_notes():
    merged = manifest.merge_manifest(
        [windows_fragment(notes=""), linux_fragment(notes="")],
        notes="From changelog",
    )
    assert merged["notes"] == "From changelog"


def test_merge_rejects_disagreeing_notes():
    with pytest.raises(manifest.ManifestError):
        manifest.merge_manifest(
            [windows_fragment(notes="A"), linux_fragment(notes="B")]
        )


def test_verify_accepts_combined_manifest_with_matching_assets(tmp_path):
    merged = manifest.merge_manifest(
        [windows_fragment(), linux_fragment()],
        require=("windows-x86_64", "linux-x86_64"),
    )
    (tmp_path / "SingSong_0.1.0_x64-setup.exe").write_bytes(b"exe")
    (tmp_path / "SingSong_0.1.0_x64-setup.exe.sig").write_text("WINDOWS_SIG", encoding="utf-8")
    (tmp_path / "SingSong_0.1.0_amd64.AppImage").write_bytes(b"appimage")
    (tmp_path / "SingSong_0.1.0_amd64.AppImage.sig").write_text("LINUX_SIG", encoding="utf-8")
    assert (
        manifest.verify_manifest(
            merged,
            require=("windows-x86_64", "linux-x86_64"),
            assets_dir=tmp_path,
        )
        == []
    )


def test_verify_reports_missing_signature_asset_and_platform(tmp_path):
    merged = manifest.merge_manifest(
        [windows_fragment(), linux_fragment()],
        require=("windows-x86_64", "linux-x86_64"),
    )
    (tmp_path / "SingSong_0.1.0_x64-setup.exe").write_bytes(b"exe")
    (tmp_path / "SingSong_0.1.0_x64-setup.exe.sig").write_text("WRONG", encoding="utf-8")
    problems = manifest.verify_manifest(merged, assets_dir=tmp_path)
    joined = "\n".join(problems)
    assert "signature file missing: SingSong_0.1.0_amd64.AppImage.sig" in joined
    assert "asset file missing: SingSong_0.1.0_amd64.AppImage" in joined
    assert "does not match SingSong_0.1.0_x64-setup.exe.sig" in joined

    merged["platforms"]["linux-x86_64"]["signature"] = ""
    problems = manifest.verify_manifest(merged, require=("windows-x86_64", "linux-x86_64", "darwin-aarch64"))
    joined = "\n".join(problems)
    assert "linux-x86_64: signature is missing or empty" in joined
    assert "missing required platform: darwin-aarch64" in joined


def test_cli_fragment_merge_verify_round_trip(tmp_path, monkeypatch):
    sig = tmp_path / "SingSong_0.1.0_x64-setup.exe.sig"
    sig.write_text("WIN_SIG\n", encoding="utf-8")
    asset = tmp_path / "SingSong_0.1.0_x64-setup.exe"
    asset.write_bytes(b"exe")
    win_fragment = tmp_path / "fragment-windows.json"
    assert (
        manifest.main(
            [
                "fragment",
                "--platform",
                "windows-x86_64",
                "--version",
                "0.1.0",
                "--asset",
                str(asset),
                "--signature",
                str(sig),
                "--url-base",
                URL_BASE,
                "--notes",
                "notes",
                "--pub-date",
                "2026-12-26T10:00:00Z",
                "--out",
                str(win_fragment),
            ]
        )
        == 0
    )
    linux_sig = tmp_path / "SingSong_0.1.0_amd64.AppImage.sig"
    linux_sig.write_text("LIN_SIG\n", encoding="utf-8")
    linux_asset = tmp_path / "SingSong_0.1.0_amd64.AppImage"
    linux_asset.write_bytes(b"appimage")
    linux_fragment_path = tmp_path / "fragment-linux.json"
    assert (
        manifest.main(
            [
                "fragment",
                "--platform",
                "linux-x86_64",
                "--version",
                "0.1.0",
                "--asset",
                str(linux_asset),
                "--signature",
                str(linux_sig),
                "--url-base",
                URL_BASE,
                "--notes",
                "notes",
                "--pub-date",
                "2026-12-26T10:05:00Z",
                "--out",
                str(linux_fragment_path),
            ]
        )
        == 0
    )

    combined = tmp_path / "latest.json"
    assert (
        manifest.main(
            [
                "merge",
                "--out",
                str(combined),
                "--require",
                "windows-x86_64",
                "--require",
                "linux-x86_64",
                str(win_fragment),
                str(linux_fragment_path),
            ]
        )
        == 0
    )
    data = json.loads(combined.read_text(encoding="utf-8"))
    assert set(data["platforms"]) == {"windows-x86_64", "linux-x86_64"}

    assert (
        manifest.main(
            [
                "verify",
                str(combined),
                "--require",
                "windows-x86_64",
                "--require",
                "linux-x86_64",
                "--assets-dir",
                str(tmp_path),
            ]
        )
        == 0
    )
    data["platforms"]["linux-x86_64"]["signature"] = ""
    combined.write_text(json.dumps(data), encoding="utf-8")
    assert manifest.main(["verify", str(combined)]) == 1
