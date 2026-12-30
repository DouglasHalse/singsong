from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator

BackingMode = Literal["instrumental_search", "vocal_remover"]
LyricsSource = Literal["raw_whisper", "llm_refine", "qwen_asr"]
RemoverLocation = Literal["local", "remote"]
REMOVER_LOCATION_LOCAL = "local"
REMOVER_LOCATION_REMOTE = "remote"
# Colour themes: Midnight is the default palette in app.css / display.css; the others
# override its colour tokens.
Theme = Literal["midnight", "stage-lights", "neon-arcade", "green-room", "vinyl-lounge"]


def normalize_remote_url(value: object) -> str | None:
    """`singsong.example.com/` -> `https://singsong.example.com`; empty -> None."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if "://" not in text:
        text = f"https://{text}"
    text = text.rstrip("/")
    parts = urlsplit(text)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValueError("Enter a URL like https://singsong.example.com")
    return text


class SetupConfig(BaseModel):
    setup_complete: bool = False
    youtube_confirmed: bool = False
    # Account reported by YouTube once the sign-in was verified; shown as "Signed in as <email>".
    youtube_account_email: str = ""
    youtube_account_name: str = ""
    network_confirmed: bool = False
    mic_device_ids: list[str] = Field(default_factory=list, max_length=2)
    advertise_host: str | None = None
    # When true any guest phone can skip the playing song and remove any waiting song.
    guest_control: bool = False
    # Colour theme for the host page, the phone page and the TV display.
    theme: Theme = "midnight"
    cast_app_id: str | None = None
    backing_mode: BackingMode = "vocal_remover"
    # qwen_asr is the default engine: local Qwen3-ASR speech model on the vocal stem, lines
    # broken with the Whisper word clock, no LLM. llm_refine needs an OpenAI-compatible
    # endpoint (without one it stays on the raw Whisper transcript); raw_whisper skips both.
    lyrics_source: LyricsSource = "qwen_asr"
    # Bumped when stored defaults change; older config files are migrated once in SetupStore._load.
    config_version: int = 2
    # Generate lyrics even when synced lyrics were found, for checking accuracy on any song.
    force_generated_lyrics: bool = False
    # Search the web (Genius) for the lyric text when the providers miss, before
    # falling back to generated lyrics.
    web_lyrics: bool = True
    # OpenAI-compatible endpoint used for LLM-refined lyrics; the SINGSONG_LLM_* env vars remain a fallback.
    llm_base_url: str | None = None
    llm_model: str | None = None
    # Where the vocal remover runs: this PC, or a remote SingSong remover server on the
    # tailnet (see singsong/remover_server.py).
    remover_location: RemoverLocation = REMOVER_LOCATION_LOCAL
    remover_remote_url: str | None = None
    remover_remote_token: str | None = None
    # Host processing: share this PC as a remover worker for other SingSong hosts
    # (singsong/remover_share.py serves the remover_server API inside the app process).
    remover_share: bool = False
    remover_share_port: int = Field(default=8790, ge=1024, le=65535)
    remover_share_token: str | None = None

    @field_validator("remover_remote_url", mode="before")
    @classmethod
    def _normalize_remover_remote_url(cls, value: object) -> str | None:
        return normalize_remote_url(value)

    @field_validator("remover_remote_token", "remover_share_token", mode="before")
    @classmethod
    def _strip_remover_token(cls, value: object) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None


def asr_required(config: SetupConfig) -> bool:
    """Whether the Qwen3-ASR speech runtime is needed for the configured pipelines."""
    return (
        config.lyrics_source == "qwen_asr" and config.remover_location == REMOVER_LOCATION_LOCAL
    ) or config.remover_share


def remover_step_ready(
    config: SetupConfig, *, local_available: bool = False, asr_ready: bool = False
) -> bool:
    if config.backing_mode == "instrumental_search":
        return True
    if config.remover_location == REMOVER_LOCATION_REMOTE:
        return bool(config.remover_remote_url)
    if not local_available:
        return False
    if asr_required(config):
        return asr_ready
    return True


def missing_setup_steps(config: SetupConfig, *, remover_ready: bool = False) -> list[str]:
    missing: list[str] = []
    if not config.youtube_confirmed:
        missing.append("youtube")
    if not remover_ready:
        missing.append("vocal_remover")
    if not config.mic_device_ids:
        missing.append("microphones")
    if not config.network_confirmed:
        missing.append("network")
    return missing


def setup_needed(config: SetupConfig, *, remover_ready: bool = False) -> bool:
    return (not config.setup_complete) or bool(
        missing_setup_steps(config, remover_ready=remover_ready)
    )


CONFIG_VERSION = 2


class SetupStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._config = self._load()

    @property
    def config(self) -> SetupConfig:
        return self._config

    def _load(self) -> SetupConfig:
        if not self.path.exists():
            return SetupConfig()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return SetupConfig()
        if not isinstance(data, dict):
            return SetupConfig()
        try:
            config = SetupConfig.model_validate(data)
        except Exception:
            return SetupConfig()
        if "config_version" not in data or config.config_version < CONFIG_VERSION:
            config = self._migrate(config)
            self._config = config
            try:
                self._write(config)
            except OSError:
                pass
        return config

    def _migrate(self, config: SetupConfig) -> SetupConfig:
        """One-time upgrade of stored defaults.

        The generated-lyrics default moved from llm_refine to qwen_asr, so configs still on
        llm_refine switch once; saved LLM settings stay, and llm_refine is one radio away.
        """
        updates: dict = {"config_version": CONFIG_VERSION}
        if config.lyrics_source == "llm_refine":
            updates["lyrics_source"] = "qwen_asr"
        return config.model_copy(update=updates)

    def _write(self, config: SetupConfig) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(config.model_dump_json(indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def update(self, **changes) -> SetupConfig:
        payload = {**self._config.model_dump(), **changes}
        raw_mics = payload.get("mic_device_ids") or []
        payload["mic_device_ids"] = list(
            dict.fromkeys(str(value).strip() for value in raw_mics if str(value).strip())
        )
        host = payload.get("advertise_host")
        if host is None:
            payload["advertise_host"] = None
        else:
            payload["advertise_host"] = str(host).strip() or None
        cast_id = payload.get("cast_app_id")
        payload["cast_app_id"] = (
            None if cast_id is None else (str(cast_id).strip() or None)
        )
        for key in (
            "llm_base_url",
            "llm_model",
            "remover_remote_url",
            "remover_remote_token",
            "remover_share_token",
        ):
            value = payload.get(key)
            payload[key] = None if value is None else (str(value).strip() or None)
        config = SetupConfig.model_validate(payload)
        self._config = config
        self._write(config)
        return config
