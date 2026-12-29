from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path = Path("data")
    host: str = "0.0.0.0"
    port: int = 8765
    cookies_from_browser: str | None = None
    prep_timeout_sec: float = 90.0
    max_align_attempts: int = 3
    vocal_check_timeout_sec: float = 180.0
    remover_timeout_sec: float = 1800.0

    @property
    def state_path(self) -> Path:
        return self.data_dir / "state.json"

    @property
    def config_path(self) -> Path:
        return self.data_dir / "config.json"

    @property
    def audio_cache_dir(self) -> Path:
        return self.data_dir / "audio_cache"

    @property
    def prep_cache_dir(self) -> Path:
        return self.data_dir / "prep_cache"

    @property
    def lyrics_levels_path(self) -> Path:
        return self.data_dir / "lyrics_levels.json"

    @property
    def vocal_cache_dir(self) -> Path:
        return self.data_dir / "vocal_cache"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def log_path(self) -> Path:
        return self.data_dir / "logs" / "host.log"
