#!/usr/bin/env python3
"""Build and validate Tauri updater manifests for Windows and Linux releases."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

PLATFORMS = (
    "windows-x86_64",
    "linux-x86_64",
    "linux-aarch64",
    "darwin-x86_64",
    "darwin-aarch64",
)
ASSET_PATTERNS = {
    "windows-x86_64": r"^SingSong_.+_x64-setup\.exe$",
    "linux-x86_64": r"^SingSong_.+_amd64\.AppImage$",
    "linux-aarch64": r"^SingSong_.+_aarch64\.AppImage$",
}
REQUIRED_FRAGMENT_FIELDS = ("version", "platform", "url", "signature")


class ManifestError(ValueError):
    pass


def parse_timestamp(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ManifestError("pub_date must be a non-empty ISO-8601 timestamp")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ManifestError(f"pub_date is not ISO-8601: {value!r}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def format_timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_asset_name(platform: str, url: str) -> None:
    pattern = ASSET_PATTERNS.get(platform)
    if pattern is None:
        return
    name = Path(url.split("?", 1)[0]).name
    if not re.match(pattern, name):
        raise ManifestError(
            f"asset name {name!r} does not match the expected pattern for {platform}"
        )


def make_fragment(
    *,
    platform: str,
    version: str,
    asset: str | Path,
    signature: str,
    url_base: str,
    notes: str = "",
    pub_date: str | None = None,
) -> dict:
    if platform not in PLATFORMS:
        raise ManifestError(f"unknown updater platform: {platform}")
    asset_name = Path(asset).name
    url = f"{url_base.rstrip('/')}/{asset_name}"
    validate_asset_name(platform, url)
    signature = signature.strip()
    if not signature:
        raise ManifestError("updater signature is empty")
    version = version.lstrip("v").strip()
    if not version:
        raise ManifestError("version is empty")
    timestamp = pub_date or format_timestamp(datetime.now(timezone.utc))
    parse_timestamp(timestamp)
    return {
        "version": version,
        "notes": notes.strip(),
        "pub_date": timestamp,
        "platform": platform,
        "url": url,
        "signature": signature,
    }


def validate_fragment(fragment: dict) -> None:
    if not isinstance(fragment, dict):
        raise ManifestError("fragment must be a JSON object")
    for field in REQUIRED_FRAGMENT_FIELDS:
        if field not in fragment:
            raise ManifestError(f"fragment is missing {field!r}")
    if fragment["platform"] not in PLATFORMS:
        raise ManifestError(f"unknown updater platform: {fragment['platform']}")
    if not str(fragment["version"]).strip():
        raise ManifestError("fragment version is empty")
    if not str(fragment["signature"]).strip():
        raise ManifestError("fragment signature is empty")
    validate_asset_name(fragment["platform"], str(fragment["url"]))
    parse_timestamp(str(fragment.get("pub_date", "")))


def merge_manifest(
    fragments: list[dict],
    *,
    require: tuple[str, ...] = (),
    notes: str | None = None,
) -> dict:
    if not fragments:
        raise ManifestError("no fragments to merge")
    for fragment in fragments:
        validate_fragment(fragment)

    versions = {str(fragment["version"]).strip() for fragment in fragments}
    if len(versions) != 1:
        raise ManifestError(f"fragments disagree on version: {sorted(versions)}")
    version = versions.pop()

    seen: dict[str, dict] = {}
    for fragment in fragments:
        platform = fragment["platform"]
        if platform in seen:
            raise ManifestError(f"duplicate fragment for platform {platform}")
        seen[platform] = fragment
    missing = [platform for platform in require if platform not in seen]
    if missing:
        raise ManifestError(f"missing required platform fragments: {missing}")

    note_values = {str(fragment.get("notes", "")).strip() for fragment in fragments}
    note_values.discard("")
    if notes is not None:
        merged_notes = notes.strip()
    elif len(note_values) > 1:
        raise ManifestError("fragments disagree on release notes")
    else:
        merged_notes = note_values.pop() if note_values else ""

    latest_date = max(
        (parse_timestamp(str(fragment["pub_date"])) for fragment in fragments)
    )
    platforms = {
        platform: {
            "signature": str(seen[platform]["signature"]).strip(),
            "url": str(seen[platform]["url"]).strip(),
        }
        for platform in sorted(seen)
    }
    return {
        "version": version,
        "notes": merged_notes,
        "pub_date": format_timestamp(latest_date),
        "platforms": platforms,
    }


def verify_manifest(
    manifest: dict,
    *,
    require: tuple[str, ...] = (),
    assets_dir: str | Path | None = None,
) -> list[str]:
    problems: list[str] = []
    if not isinstance(manifest, dict):
        return ["manifest must be a JSON object"]
    if not str(manifest.get("version", "")).strip():
        problems.append("manifest version is missing")
    if not isinstance(manifest.get("notes"), str):
        problems.append("manifest notes must be a string")
    try:
        parse_timestamp(str(manifest.get("pub_date", "")))
    except ManifestError as exc:
        problems.append(str(exc))
    platforms = manifest.get("platforms")
    if not isinstance(platforms, dict) or not platforms:
        problems.append("manifest platforms must be a non-empty object")
        return problems

    directory = Path(assets_dir) if assets_dir else None
    for platform in require:
        if platform not in platforms:
            problems.append(f"missing required platform: {platform}")
    for platform, entry in platforms.items():
        if platform not in PLATFORMS:
            problems.append(f"unknown platform key: {platform}")
            continue
        if not isinstance(entry, dict):
            problems.append(f"{platform}: entry must be an object")
            continue
        signature = entry.get("signature")
        url = entry.get("url")
        if not isinstance(signature, str) or not signature.strip():
            problems.append(f"{platform}: signature is missing or empty")
            continue
        if not isinstance(url, str) or not url.strip():
            problems.append(f"{platform}: url is missing")
            continue
        try:
            validate_asset_name(platform, url)
        except ManifestError as exc:
            problems.append(f"{platform}: {exc}")
            continue
        if directory is not None:
            asset_name = Path(url.split("?", 1)[0]).name
            asset_path = directory / asset_name
            sig_path = directory / f"{asset_name}.sig"
            if not asset_path.is_file():
                problems.append(f"{platform}: asset file missing: {asset_name}")
            if not sig_path.is_file():
                problems.append(f"{platform}: signature file missing: {asset_name}.sig")
            elif sig_path.read_text(encoding="utf-8").strip() != signature.strip():
                problems.append(
                    f"{platform}: manifest signature does not match {asset_name}.sig"
                )
    return problems


def _read_json(path: str | Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError(f"cannot read JSON from {path}: {exc}") from exc


def _notes_from_file(path: str | None) -> str:
    return Path(path).read_text(encoding="utf-8").strip() if path else ""


def command_fragment(args: argparse.Namespace) -> int:
    signature = Path(args.signature).read_text(encoding="utf-8")
    fragment = make_fragment(
        platform=args.platform,
        version=args.version,
        asset=args.asset,
        signature=signature,
        url_base=args.url_base,
        notes=_notes_from_file(args.notes_file) or (args.notes or ""),
        pub_date=args.pub_date,
    )
    Path(args.out).write_text(json.dumps(fragment, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote fragment for {fragment['platform']} to {args.out}")
    return 0


def command_merge(args: argparse.Namespace) -> int:
    fragments = [_read_json(path) for path in args.fragments]
    manifest = merge_manifest(
        fragments,
        require=tuple(args.require or ()),
        notes=_notes_from_file(args.notes_file) if args.notes_file else None,
    )
    Path(args.out).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(
        f"Wrote combined manifest {manifest['version']} with platforms: "
        + ", ".join(manifest["platforms"])
    )
    return 0


def command_verify(args: argparse.Namespace) -> int:
    manifest = _read_json(args.manifest)
    problems = verify_manifest(
        manifest,
        require=tuple(args.require or ()),
        assets_dir=args.assets_dir,
    )
    if problems:
        for problem in problems:
            print(f"ERROR: {problem}", file=sys.stderr)
        return 1
    print(
        f"Manifest {manifest['version']} OK for platforms: "
        + ", ".join(sorted(manifest["platforms"]))
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    fragment = sub.add_parser("fragment", help="Write one platform manifest fragment")
    fragment.add_argument("--platform", required=True, choices=PLATFORMS)
    fragment.add_argument("--version", required=True)
    fragment.add_argument("--asset", required=True)
    fragment.add_argument("--signature", required=True)
    fragment.add_argument("--url-base", required=True)
    fragment.add_argument("--notes-file")
    fragment.add_argument("--notes")
    fragment.add_argument("--pub-date")
    fragment.add_argument("--out", required=True)
    fragment.set_defaults(func=command_fragment)

    merge = sub.add_parser("merge", help="Merge platform fragments into latest.json")
    merge.add_argument("--out", required=True)
    merge.add_argument("--notes-file")
    merge.add_argument("--require", action="append", default=[])
    merge.add_argument("fragments", nargs="+")
    merge.set_defaults(func=command_merge)

    verify = sub.add_parser("verify", help="Validate a combined latest.json")
    verify.add_argument("manifest")
    verify.add_argument("--require", action="append", default=[])
    verify.add_argument("--assets-dir")
    verify.set_defaults(func=command_verify)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ManifestError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
