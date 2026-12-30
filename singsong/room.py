from __future__ import annotations

import json
import os
import secrets
import uuid
from pathlib import Path
from typing import Callable

from .models import (
    BackingSource,
    LyricsDoc,
    Phase,
    Playback,
    PlayedSong,
    RoomState,
    SongInput,
    SongItem,
    Tier,
)

from .quality import synced_lyrics_tier

ROOM_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # no I/O
HISTORY_LIMIT = 12
PLAYED_LIMIT = 12


class DuplicateSongError(ValueError):
    """Raised when a video is already active in the room."""


def backing_available(source: BackingSource | None) -> bool:
    if source is None:
        return False
    if source.playback is Playback.INSTRUMENTAL:
        return source.tier is Tier.INSTRUMENTAL_VERIFIED and bool(source.instrumental_video_id)
    if source.playback is Playback.GENERATED:
        return source.tier is Tier.INSTRUMENTAL_GENERATED and bool(source.instrumental_audio)
    return False


def make_room_code(length: int = 4) -> str:
    return "".join(secrets.choice(ROOM_ALPHABET) for _ in range(length))


class RoomStore:
    def __init__(
        self,
        path: Path,
        *,
        room_code: str | None = None,
        id_factory: Callable[[], str] | None = None,
    ) -> None:
        self.path = Path(path)
        self._owners_path = self.path.with_name(f"{self.path.stem}.owners.json")
        self._id_factory = id_factory or (lambda: uuid.uuid4().hex[:10])
        # Owner device ids live in a sidecar file so they survive a restart without ever being
        # written to state.json or broadcast to guests.
        self._owners: dict[str, str] = {}
        self._state = self._load_or_create(room_code)
        self._owners = self._load_owners()

    @property
    def state(self) -> RoomState:
        return self._state

    def owner_of(self, song_id: str) -> str:
        return self._owners.get(song_id, "")

    def _load_or_create(self, room_code: str | None) -> RoomState:
        if self.path.exists():
            state = RoomState.model_validate_json(self.path.read_text(encoding="utf-8"))
            if self._drop_unverified_playback(state):
                self._write(state)
            return state
        state = RoomState(room_code=room_code or make_room_code())
        self._write(state)
        return state

    def _drop_unverified_playback(self, state: RoomState) -> bool:
        """Older versions played unverified instrumentals; never resume one."""

        def safe(item: SongItem) -> SongItem:
            # A stale or unverified snapshot must not become a switchable backing.
            if item.backing is not None and not backing_available(item.backing):
                item = item.model_copy(update={"backing": None})
            if item.playback is Playback.INSTRUMENTAL and (
                item.tier is not Tier.INSTRUMENTAL_VERIFIED or not item.instrumental_video_id
            ):
                return self._downgrade_to_original(item)
            if item.playback is Playback.GENERATED and (
                item.tier is not Tier.INSTRUMENTAL_GENERATED or not item.instrumental_audio
            ):
                return self._downgrade_to_original(item)
            return item

        changed = False
        if state.now_playing is not None:
            updated = safe(state.now_playing)
            changed = changed or updated is not state.now_playing
            state.now_playing = updated
        queue = []
        for item in state.queue:
            updated = safe(item)
            changed = changed or updated is not item
            queue.append(updated)
        state.queue = queue
        played = []
        for item in state.played:
            updated = safe(item)
            changed = changed or updated is not item
            played.append(updated)
        state.played = played
        return changed

    def _write(self, state: RoomState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(state.model_dump_json(indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def save(self) -> None:
        self._state.revision += 1
        self._write(self._state)
        self._save_owners()

    def _load_owners(self) -> dict[str, str]:
        if not self._owners_path.exists():
            return {}
        try:
            raw = json.loads(self._owners_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(raw, dict):
            return {}
        active = self._remembered_song_ids()
        return {str(song_id): str(device) for song_id, device in raw.items() if song_id in active and device}

    def _save_owners(self) -> None:
        active = self._remembered_song_ids()
        self._owners = {song_id: device for song_id, device in self._owners.items() if song_id in active}
        self._owners_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._owners_path.with_name(self._owners_path.name + ".tmp")
        tmp.write_text(json.dumps(self._owners, indent=2), encoding="utf-8")
        os.replace(tmp, self._owners_path)

    def _active_songs(self) -> list[SongItem]:
        items = list(self._state.queue)
        if self._state.now_playing is not None:
            items.insert(0, self._state.now_playing)
        return items

    # Owned songs include the Back replay stack so a restored song keeps its requester's controls.
    def _remembered_song_ids(self) -> set[str]:
        ids = {item.id for item in self._active_songs()}
        ids.update(item.id for item in self._state.played)
        return ids

    def _location(self, song_id: str) -> tuple[str, int | None]:
        if self._state.now_playing is not None and self._state.now_playing.id == song_id:
            return ("now_playing", None)
        for index, item in enumerate(self._state.queue):
            if item.id == song_id:
                return ("queue", index)
        raise KeyError(song_id)

    def find_song(self, song_id: str) -> SongItem | None:
        try:
            where, index = self._location(song_id)
        except KeyError:
            return None
        if where == "now_playing":
            return self._state.now_playing
        return self._state.queue[index] if index is not None else None

    def add_song(
        self,
        song: SongInput,
        *,
        singer: str = "",
        added_by: str = "",
        index: int | None = None,
    ) -> SongItem:
        if any(item.video_id == song.video_id for item in self._active_songs()):
            raise DuplicateSongError(song.video_id)
        item = SongItem(**song.model_dump(), id=self._id_factory(), singer=singer)
        if index is not None and self._state.now_playing is not None:
            # Undo path: put a removed request back where it was in the queue.
            position = max(0, min(index, len(self._state.queue)))
            self._state.queue.insert(position, item)
        elif self._state.now_playing is None:
            self._state.now_playing = item
        else:
            self._state.queue.append(item)
        if added_by:
            self._owners[item.id] = added_by
        self.save()
        return item

    def remove_queued(self, song_id: str) -> bool:
        before = len(self._state.queue)
        self._state.queue = [item for item in self._state.queue if item.id != song_id]
        if len(self._state.queue) == before:
            return False
        self._owners.pop(song_id, None)
        self.save()
        return True

    def _remember_played(self, item: SongItem) -> None:
        entry = PlayedSong(
            video_id=item.video_id,
            title=item.title,
            artist=item.artist,
            duration_sec=item.duration_sec,
            thumbnail_url=item.thumbnail_url,
            singer=item.singer,
        )
        history = [entry] + [song for song in self._state.history if song.video_id != entry.video_id]
        self._state.history = history[:HISTORY_LIMIT]

    def advance(self) -> SongItem | None:
        if self._state.now_playing is None and not self._state.queue:
            return None
        if self._state.now_playing is not None:
            self._remember_played(self._state.now_playing)
            self._remember_previous(self._state.now_playing)
        self._state.now_playing = self._state.queue.pop(0) if self._state.queue else None
        self.save()
        return self._state.now_playing

    def _remember_previous(self, item: SongItem) -> None:
        snapshot = item.model_copy(deep=True)
        played = [snapshot] + [song for song in self._state.played if song.id != snapshot.id]
        self._state.played = played[:PLAYED_LIMIT]

    def previous(self) -> SongItem | None:
        """Replay the last played song; the interrupted song goes to the front of the queue."""
        if not self._state.played:
            return None
        item = self._state.played.pop(0)
        self._state.history = [song for song in self._state.history if song.video_id != item.video_id]
        if self._state.now_playing is not None:
            interrupted = self._state.now_playing
            self._state.queue = [song for song in self._state.queue if song.video_id != interrupted.video_id]
            self._state.queue.insert(0, interrupted)
        self._state.queue = [song for song in self._state.queue if song.video_id != item.video_id]
        self._state.now_playing = item
        self.save()
        return item

    def next_unprepared_id(self) -> str | None:
        if self._state.now_playing is not None and self._state.now_playing.phase is not Phase.READY:
            return self._state.now_playing.id
        for item in self._state.queue:
            if item.phase is not Phase.READY:
                return item.id
        return None

    def update_song(self, song_id: str, **changes) -> SongItem | None:
        try:
            where, index = self._location(song_id)
        except KeyError:
            return None
        current = self._state.now_playing if where == "now_playing" else self._state.queue[index]
        updated = SongItem.model_validate({**current.model_dump(), **changes})
        if where == "now_playing":
            self._state.now_playing = updated
        else:
            self._state.queue[index] = updated
        self.save()
        return updated

    def _reset_item(self, item: SongItem) -> SongItem:
        return SongItem.model_validate(
            {
                **item.model_dump(),
                "phase": Phase.QUEUED,
                "tier": None,
                "playback": None,
                "backing": None,
                "instrumental_video_id": None,
                "instrumental_audio": None,
                "shift_sec": 0.0,
                "lyrics": None,
                "alignment": None,
                "skip_suggested": False,
                "note": None,
                "progress": 0,
                "prep_stage": None,
                "prep_version": None,
            }
        )

    def reset_in_progress(self, prep_version: int | None = None) -> None:
        """Requeue unfinished songs; with `prep_version`, also redo outcomes from older app versions."""

        def stale(item: SongItem) -> bool:
            if item.phase is not Phase.READY:
                return True
            return prep_version is not None and item.prep_version != prep_version

        changed = False
        if self._state.now_playing is not None and stale(self._state.now_playing):
            self._state.now_playing = self._reset_item(self._state.now_playing)
            changed = True
        for index, item in enumerate(self._state.queue):
            if stale(item):
                self._state.queue[index] = self._reset_item(item)
                changed = True
        played = []
        for item in self._state.played:
            if stale(item):
                played.append(self._reset_item(item))
                changed = True
            else:
                played.append(item)
        self._state.played = played
        if changed:
            self.save()

    def requeue_queue_outcomes(self) -> int:
        """Drop prepared outcomes of waiting songs so prep redoes them (backing source changed)."""
        changed = 0
        queue: list[SongItem] = []
        for item in self._state.queue:
            reset = self._reset_item(item)
            if reset.model_dump() != item.model_dump():
                changed += 1
            queue.append(reset)
        self._state.queue = queue
        if changed:
            self.save()
        return changed

    def _backing_from_item(self, item: SongItem) -> BackingSource | None:
        if item.playback is Playback.INSTRUMENTAL and item.instrumental_video_id:
            source = BackingSource(
                playback=Playback.INSTRUMENTAL,
                tier=item.tier or Tier.INSTRUMENTAL_VERIFIED,
                instrumental_video_id=item.instrumental_video_id,
                shift_sec=item.shift_sec,
                alignment=item.alignment,
            )
        elif item.playback is Playback.GENERATED and item.instrumental_audio:
            source = BackingSource(
                playback=Playback.GENERATED,
                tier=item.tier or Tier.INSTRUMENTAL_GENERATED,
                instrumental_audio=item.instrumental_audio,
            )
        else:
            return None
        return source if backing_available(source) else None

    def _downgrade_to_original(self, item: SongItem) -> SongItem:
        lyrics: LyricsDoc | None = item.lyrics
        if lyrics is not None and lyrics.synced:
            tier = synced_lyrics_tier(lyrics)
        elif lyrics is not None:
            tier = Tier.PLAIN_LYRICS
        else:
            tier = Tier.NO_LYRICS
        backing = self._backing_from_item(item) or item.backing
        return SongItem.model_validate(
            {
                **item.model_dump(),
                "playback": Playback.ORIGINAL,
                "backing": backing,
                "instrumental_video_id": None,
                "instrumental_audio": None,
                "shift_sec": 0.0,
                "alignment": None,
                "tier": tier,
                "skip_suggested": tier is Tier.NO_LYRICS,
                "note": "Using the original video.",
            }
        )

    def _restore_backing(self, item: SongItem) -> SongItem | None:
        backing = item.backing
        if not backing_available(backing):
            return None
        if (
            item.playback is backing.playback
            and item.tier is backing.tier
            and item.instrumental_video_id == backing.instrumental_video_id
            and item.instrumental_audio == backing.instrumental_audio
        ):
            return item
        return SongItem.model_validate(
            {
                **item.model_dump(),
                "playback": backing.playback,
                "instrumental_video_id": backing.instrumental_video_id,
                "instrumental_audio": backing.instrumental_audio,
                "shift_sec": backing.shift_sec,
                "alignment": backing.alignment,
                "tier": backing.tier,
                "skip_suggested": False,
                "note": None,
            }
        )

    def set_backing(self, song_id: str, source: str) -> SongItem | None:
        """Switch the now-playing song between the original video and its prepared backing."""
        item = self._state.now_playing
        if item is None or item.id != song_id:
            return None
        if source == "original":
            # Already on the original video: leave its tier and note alone.
            updated = self._downgrade_to_original(item) if self._backing_from_item(item) else item
        elif source == "instrumental":
            updated = self._restore_backing(item)
            if updated is None:
                return None
        else:
            raise ValueError(f"unknown backing source: {source}")
        if updated is not item:
            self._state.now_playing = updated
            self.save()
        return updated

    def fallback_to_original(self, song_id: str) -> SongItem | None:
        return self.set_backing(song_id, "original")
