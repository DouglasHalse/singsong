import json

import pytest

from singsong.models import (
    Alignment,
    LyricLine,
    LyricsDoc,
    Phase,
    Playback,
    RoomState,
    SongInput,
    SongItem,
    Tier,
)
from singsong.room import ROOM_ALPHABET, DuplicateSongError, RoomStore, make_room_code


def song(video_id="origAAAAAAA", title="Creep", artist="Radiohead", duration=239):
    return SongInput(
        video_id=video_id,
        title=title,
        artist=artist,
        duration_sec=duration,
        thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
    )


def new_store(tmp_path):
    ids = iter(["song-1", "song-2", "song-3"])
    return RoomStore(
        tmp_path / "state.json",
        room_code="ABCD",
        id_factory=lambda: next(ids),
    )


def synced_lyrics():
    return LyricsDoc(
        source="test",
        synced=True,
        lines=[LyricLine(start_sec=1.0, end_sec=2.0, text="hello")],
    )


def test_room_code_is_four_unambiguous_letters():
    for _ in range(50):
        code = make_room_code()
        assert len(code) == 4
        assert set(code) <= set(ROOM_ALPHABET)
        assert "I" not in code and "O" not in code


def test_first_song_becomes_now_playing_and_second_queues(tmp_path):
    s = new_store(tmp_path)
    a = s.add_song(song("origAAAAAAA"))
    b = s.add_song(song("origBBBBBBB"))
    assert s.state.now_playing is not None
    assert s.state.now_playing.id == a.id == "song-1"
    assert [item.id for item in s.state.queue] == ["song-2"]
    assert b.id == "song-2"


def test_duplicate_active_song_rejected(tmp_path):
    s = new_store(tmp_path)
    s.add_song(song("origAAAAAAA"))
    with pytest.raises(DuplicateSongError):
        s.add_song(song("origAAAAAAA"))


def test_remove_only_removes_queued_songs(tmp_path):
    s = new_store(tmp_path)
    a = s.add_song(song("origAAAAAAA"))
    b = s.add_song(song("origBBBBBBB"))
    assert s.remove_queued(a.id) is False
    assert s.remove_queued(b.id) is True
    assert s.state.queue == []
    assert s.state.now_playing.id == a.id
    reloaded = RoomStore(tmp_path / "state.json")
    assert reloaded.state.now_playing.id == a.id
    assert reloaded.state.queue == []


def test_advance_promotes_next_then_clears(tmp_path):
    s = new_store(tmp_path)
    s.add_song(song("origAAAAAAA"))
    s.add_song(song("origBBBBBBB"))
    nxt = s.advance()
    assert nxt is not None and nxt.video_id == "origBBBBBBB"
    assert s.state.now_playing.video_id == "origBBBBBBB"
    assert s.state.queue == []
    assert s.advance() is None
    assert s.state.now_playing is None


def test_next_unprepared_prioritises_now_playing_then_queue_order(tmp_path):
    s = new_store(tmp_path)
    a = s.add_song(song("origAAAAAAA"))
    b = s.add_song(song("origBBBBBBB"))
    c = s.add_song(song("origCCCCCCC"))
    assert s.next_unprepared_id() == a.id
    s.update_song(a.id, phase=Phase.READY)
    assert s.next_unprepared_id() == b.id
    s.update_song(b.id, phase=Phase.READY)
    assert s.next_unprepared_id() == c.id
    s.update_song(c.id, phase=Phase.READY)
    assert s.next_unprepared_id() is None


def test_reset_in_progress_requeues_non_ready_and_clears_results(tmp_path):
    s = new_store(tmp_path)
    a = s.add_song(song("origAAAAAAA"))
    b = s.add_song(song("origBBBBBBB"))
    s.update_song(
        a.id,
        phase=Phase.ALIGNING,
        tier=Tier.INSTRUMENTAL_VERIFIED,
        playback=Playback.INSTRUMENTAL,
        instrumental_video_id="instBBBBBBB",
        shift_sec=4.2,
        lyrics=synced_lyrics(),
        skip_suggested=True,
        note="partial",
    )
    s.update_song(b.id, phase=Phase.READY, tier=Tier.PLAIN_LYRICS, playback=Playback.ORIGINAL)
    s.reset_in_progress()
    a = s.find_song(a.id)
    b = s.find_song(b.id)
    assert a is not None and a.phase is Phase.QUEUED
    assert a.tier is None and a.playback is None and a.lyrics is None
    assert a.instrumental_video_id is None and a.shift_sec == 0.0
    assert a.skip_suggested is False and a.note is None
    assert b is not None and b.phase is Phase.READY and b.tier is Tier.PLAIN_LYRICS


def test_reset_in_progress_requeues_outcomes_from_an_older_prep_version(tmp_path):
    s = new_store(tmp_path)
    a = s.add_song(song("origAAAAAAA"))
    s.update_song(
        a.id,
        phase=Phase.READY,
        tier=Tier.INSTRUMENTAL_UNVERIFIED,
        playback=Playback.ORIGINAL,
        progress=100,
        prep_version=9,
    )
    s.reset_in_progress(10)
    a = s.find_song(a.id)
    assert a is not None and a.phase is Phase.QUEUED
    assert a.tier is None and a.playback is None and a.prep_version is None and a.progress == 0

    s.update_song(
        a.id,
        phase=Phase.READY,
        tier=Tier.INSTRUMENTAL_GENERATED,
        playback=Playback.GENERATED,
        prep_version=10,
    )
    s.reset_in_progress(10)
    a = s.find_song(a.id)
    assert a is not None and a.phase is Phase.READY and a.prep_version == 10


def test_fallback_to_original_downgrades_instrumental(tmp_path):
    s = new_store(tmp_path)
    a = s.add_song(song("origAAAAAAA"))
    b = s.add_song(song("origBBBBBBB"))
    s.update_song(
        a.id,
        phase=Phase.READY,
        tier=Tier.INSTRUMENTAL_VERIFIED,
        playback=Playback.INSTRUMENTAL,
        instrumental_video_id="instBBBBBBB",
        shift_sec=4.2,
        lyrics=synced_lyrics(),
    )
    updated = s.fallback_to_original(a.id)
    assert updated is not None
    assert updated.playback is Playback.ORIGINAL
    assert updated.instrumental_video_id is None
    assert updated.shift_sec == 0.0
    assert updated.tier is Tier.VOCAL_SYNCED
    assert updated.note
    assert updated.backing is not None
    assert updated.backing.playback is Playback.INSTRUMENTAL
    assert updated.backing.tier is Tier.INSTRUMENTAL_VERIFIED
    assert updated.backing.instrumental_video_id == "instBBBBBBB"
    assert updated.backing.shift_sec == 4.2
    assert s.fallback_to_original(b.id) is None


def test_fallback_to_original_keeps_neural_sync_tier(tmp_path):
    s = new_store(tmp_path)
    a = s.add_song(song("origAAAAAAA"))
    s.update_song(
        a.id,
        phase=Phase.READY,
        tier=Tier.INSTRUMENTAL_VERIFIED,
        playback=Playback.INSTRUMENTAL,
        instrumental_video_id="instBBBBBBB",
        shift_sec=0.0,
        lyrics=synced_lyrics().model_copy(update={"source": "neural-sync"}),
    )
    updated = s.fallback_to_original(a.id)
    assert updated is not None
    assert updated.playback is Playback.ORIGINAL
    assert updated.tier is Tier.NEURAL_SYNCED


def test_set_backing_switches_between_original_and_instrumental(tmp_path):
    s = new_store(tmp_path)
    a = s.add_song(song("origAAAAAAA"))
    alignment = Alignment(offset_sec=4.2, standard_score=12.5, duration_delta_sec=2.0)
    s.update_song(
        a.id,
        phase=Phase.READY,
        tier=Tier.INSTRUMENTAL_VERIFIED,
        playback=Playback.INSTRUMENTAL,
        instrumental_video_id="instBBBBBBB",
        shift_sec=4.2,
        alignment=alignment,
        lyrics=synced_lyrics(),
    )
    original = s.set_backing(a.id, "original")
    assert original is not None
    assert original.playback is Playback.ORIGINAL
    assert original.backing is not None and original.backing.instrumental_video_id == "instBBBBBBB"

    restored = s.set_backing(a.id, "instrumental")
    assert restored is not None
    assert restored.playback is Playback.INSTRUMENTAL
    assert restored.tier is Tier.INSTRUMENTAL_VERIFIED
    assert restored.instrumental_video_id == "instBBBBBBB"
    assert restored.shift_sec == 4.2
    assert restored.alignment is not None and restored.alignment.offset_sec == 4.2
    assert restored.note is None

    # Switching to the active source is a no-op and keeps the backing snapshot.
    again = s.set_backing(a.id, "instrumental")
    assert again is not None and again.playback is Playback.INSTRUMENTAL
    assert again.backing == restored.backing
    assert s.set_backing("missing", "original") is None
    with pytest.raises(ValueError):
        s.set_backing(a.id, "karaoke")


def test_set_backing_restores_generated_audio_and_keeps_lyrics(tmp_path):
    s = new_store(tmp_path)
    a = s.add_song(song("origAAAAAAA"))
    s.update_song(
        a.id,
        phase=Phase.READY,
        tier=Tier.INSTRUMENTAL_GENERATED,
        playback=Playback.GENERATED,
        instrumental_audio="/media/backing/origAAAAAAA.mp3",
        lyrics=synced_lyrics(),
    )
    original = s.set_backing(a.id, "original")
    assert original is not None
    assert original.playback is Playback.ORIGINAL
    assert original.instrumental_audio is None
    assert original.backing is not None and original.backing.playback is Playback.GENERATED

    restored = s.set_backing(a.id, "instrumental")
    assert restored is not None
    assert restored.playback is Playback.GENERATED
    assert restored.tier is Tier.INSTRUMENTAL_GENERATED
    assert restored.instrumental_audio == "/media/backing/origAAAAAAA.mp3"
    assert restored.lyrics is not None and restored.lyrics.synced


def test_set_backing_without_an_instrumental_is_rejected(tmp_path):
    s = new_store(tmp_path)
    a = s.add_song(song("origAAAAAAA"))
    s.update_song(
        a.id,
        phase=Phase.READY,
        tier=Tier.VOCAL_SYNCED,
        playback=Playback.ORIGINAL,
        lyrics=synced_lyrics(),
    )
    assert s.set_backing(a.id, "instrumental") is None
    assert s.set_backing(a.id, "original").tier is Tier.VOCAL_SYNCED


def test_loaded_state_drops_an_unverified_backing_snapshot(tmp_path):
    s = new_store(tmp_path)
    a = s.add_song(song("origAAAAAAA"))
    s.update_song(
        a.id,
        phase=Phase.READY,
        tier=Tier.VOCAL_SYNCED,
        playback=Playback.ORIGINAL,
        lyrics=synced_lyrics(),
    )
    data = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    data["now_playing"]["backing"] = {
        "playback": "instrumental",
        "tier": "instrumental_unverified",
        "instrumental_video_id": "instBBBBBBB",
        "shift_sec": 2.0,
    }
    (tmp_path / "state.json").write_text(json.dumps(data), encoding="utf-8")
    reloaded = RoomStore(tmp_path / "state.json")
    assert reloaded.state.now_playing.backing is None
    assert reloaded.state.now_playing.playback is Playback.ORIGINAL


def test_loaded_state_never_resumes_unverified_instrumental(tmp_path):
    s = new_store(tmp_path)
    a = s.add_song(song("origAAAAAAA"))
    b = s.add_song(song("origBBBBBBB"))
    s.update_song(
        a.id,
        phase=Phase.READY,
        tier=Tier.INSTRUMENTAL_UNVERIFIED,
        playback=Playback.INSTRUMENTAL,
        instrumental_video_id="instBBBBBBB",
        shift_sec=4.2,
        lyrics=synced_lyrics(),
    )
    s.update_song(
        b.id,
        phase=Phase.READY,
        tier=Tier.VOCAL_SYNCED,
        playback=Playback.INSTRUMENTAL,
        instrumental_video_id="instCCCCCCC",
    )
    reloaded = RoomStore(tmp_path / "state.json")
    now = reloaded.state.now_playing
    queued = reloaded.state.queue[0]
    for item in (now, queued):
        assert item.playback is Playback.ORIGINAL
        assert item.instrumental_video_id is None
        assert item.shift_sec == 0.0
    assert now.tier is Tier.VOCAL_SYNCED
    assert now.lyrics is not None and now.lyrics.synced
    assert queued.tier is Tier.NO_LYRICS and queued.skip_suggested is True


def test_loaded_state_keeps_verified_instrumental(tmp_path):
    s = new_store(tmp_path)
    a = s.add_song(song("origAAAAAAA"))
    s.update_song(
        a.id,
        phase=Phase.READY,
        tier=Tier.INSTRUMENTAL_VERIFIED,
        playback=Playback.INSTRUMENTAL,
        instrumental_video_id="instBBBBBBB",
        shift_sec=4.2,
        lyrics=synced_lyrics(),
    )
    reloaded = RoomStore(tmp_path / "state.json")
    now = reloaded.state.now_playing
    assert now.playback is Playback.INSTRUMENTAL
    assert now.instrumental_video_id == "instBBBBBBB"
    assert now.shift_sec == pytest.approx(4.2)


def test_state_is_persisted_to_disk(tmp_path):
    path = tmp_path / "state.json"
    s = RoomStore(path, room_code="WXYZ", id_factory=iter(["only-1"]).__next__)
    s.add_song(song("origAAAAAAA"))
    reloaded = RoomStore(path)
    assert reloaded.state.room_code == "WXYZ"
    assert reloaded.state.now_playing is not None
    assert reloaded.state.now_playing.id == "only-1"


def test_loaded_state_never_resumes_generated_playback_without_audio(tmp_path):
    from singsong.models import LyricLine, LyricsDoc, SongInput

    def generated_item(song_id, audio):
        return SongItem(
            id=song_id,
            video_id="genAAAAAAAA",
            title="Gen",
            artist="X",
            duration_sec=200,
            thumbnail_url="x",
            phase=Phase.READY,
            tier=Tier.INSTRUMENTAL_GENERATED,
            playback=Playback.GENERATED,
            instrumental_audio=audio,
            lyrics=LyricsDoc(
                source="neural-karaoke",
                synced=True,
                lines=[LyricLine(start_sec=1.0, text="hello")],
            ),
        )

    path = tmp_path / "state.json"
    state = RoomState(
        room_code="ABCD",
        now_playing=generated_item("ok", "/media/backing/genAAAAAAAA.mp3"),
        queue=[generated_item("bad", None)],
    )
    path.write_text(state.model_dump_json(), encoding="utf-8")
    store = RoomStore(path)
    assert store.state.now_playing.playback is Playback.GENERATED
    assert store.state.now_playing.tier is Tier.INSTRUMENTAL_GENERATED
    assert store.state.queue[0].playback is Playback.ORIGINAL
    assert store.state.queue[0].tier is Tier.VOCAL_SYNCED
    assert store.state.queue[0].instrumental_audio is None


def test_requeue_queue_outcomes_resets_only_waiting_songs(tmp_path):
    store = RoomStore(tmp_path / "state.json", room_code="ABCD")
    first = store.add_song(
        SongInput(video_id="vidAAAAAAAA", title="A", artist="X", duration_sec=200, thumbnail_url="x")
    )
    second = store.add_song(
        SongInput(video_id="vidBBBBBBBB", title="B", artist="X", duration_sec=200, thumbnail_url="x")
    )
    store.update_song(
        first.id,
        phase=Phase.READY,
        tier=Tier.INSTRUMENTAL_GENERATED,
        playback=Playback.GENERATED,
        instrumental_audio="/media/backing/vidAAAAAAAA.mp3",
        progress=100,
    )
    store.update_song(
        second.id,
        phase=Phase.READY,
        tier=Tier.VOCAL_SYNCED,
        playback=Playback.ORIGINAL,
        progress=100,
    )
    changed = store.requeue_queue_outcomes()
    assert changed == 1
    assert store.state.now_playing.tier is Tier.INSTRUMENTAL_GENERATED
    assert store.state.now_playing.instrumental_audio == "/media/backing/vidAAAAAAAA.mp3"
    queued = store.find_song(second.id)
    assert queued is not None
    assert queued.phase is Phase.QUEUED
    assert queued.tier is None and queued.playback is None
    assert queued.progress == 0
    assert store.requeue_queue_outcomes() == 0


def test_fallback_clears_generated_instrumental_audio(tmp_path):
    store = RoomStore(tmp_path / "state.json", room_code="ABCD")
    item = store.add_song(
        SongInput(video_id="vidAAAAAAAA", title="A", artist="X", duration_sec=200, thumbnail_url="x")
    )
    store.update_song(
        item.id,
        phase=Phase.READY,
        tier=Tier.INSTRUMENTAL_GENERATED,
        playback=Playback.GENERATED,
        instrumental_audio="/media/backing/vidAAAAAAAA.mp3",
        lyrics=LyricsDoc(
            source="test", synced=True, lines=[LyricLine(start_sec=1.0, text="hello")]
        ),
    )
    updated = store.fallback_to_original(item.id)
    assert updated is not None
    assert updated.playback is Playback.ORIGINAL
    assert updated.tier is Tier.VOCAL_SYNCED
    assert updated.instrumental_audio is None
    assert updated.backing is not None
    assert updated.backing.playback is Playback.GENERATED
    assert updated.backing.instrumental_audio == "/media/backing/vidAAAAAAAA.mp3"


def test_add_song_records_the_singer_on_the_item(tmp_path):
    store = new_store(tmp_path)
    item = store.add_song(song("origAAAAAAA"), singer="Alex", added_by="device-1")
    assert item.singer == "Alex"
    assert store.state.now_playing.singer == "Alex"
    assert store.owner_of(item.id) == "device-1"


def test_remove_queued_clears_the_owner_and_advance_remembers_history(tmp_path):
    store = new_store(tmp_path)
    first = store.add_song(song("origAAAAAAA", title="Creep"), singer="Alex", added_by="d1")
    second = store.add_song(song("origBBBBBBB", title="Other"), singer="Jordan", added_by="d2")
    assert store.remove_queued(second.id) is True
    assert store.owner_of(second.id) == ""
    store.advance()
    assert [entry.video_id for entry in store.state.history] == ["origAAAAAAA"]
    assert store.state.history[0].singer == "Alex"
    # The advanced song stays on the Back replay stack, so its requester keeps it.
    assert store.owner_of(first.id) == "d1"


def test_owner_is_dropped_once_the_replay_stack_evicts_the_song(tmp_path):
    store = RoomStore(tmp_path / "state.json", room_code="ABCD")
    first = store.add_song(song("origAAAAAAA"), added_by="d1")
    for index in range(13):
        store.add_song(song(f"vid{index + 1:08d}"))
        store.advance()
    assert first.id not in [item.id for item in store.state.played]
    assert store.owner_of(first.id) == ""


def test_history_dedupes_newest_first_and_is_bounded(tmp_path):
    store = RoomStore(tmp_path / "state.json", room_code="ABCD")
    for index in range(15):
        video_id = f"vid{index:08d}"[:11]
        store.add_song(song(video_id, title=f"Song {index}"))
        store.advance()
    assert len(store.state.history) == 12
    assert store.state.history[0].title == "Song 14"
    assert store.state.history[-1].title == "Song 3"
    # Singing the same video again moves it to the front instead of duplicating it.
    again = store.state.history[3]
    store.add_song(song(again.video_id, title=again.title))
    store.advance()
    assert store.state.history[0].video_id == again.video_id
    ids = [entry.video_id for entry in store.state.history]
    assert len(ids) == len(set(ids))


def test_restore_inserts_a_removed_song_at_its_index(tmp_path):
    store = RoomStore(tmp_path / "state.json", room_code="ABCD")
    store.add_song(song("origAAAAAAA"))
    second = store.add_song(song("origBBBBBBB", title="Other"))
    third = store.add_song(song("origCCCCCCC", title="Third"))
    store.remove_queued(second.id)
    restored = store.add_song(
        SongInput(**second.model_dump(
            include={"video_id", "title", "artist", "duration_sec", "thumbnail_url"}
        )),
        singer="Jordan",
        added_by="d2",
        index=0,
    )
    assert store.state.now_playing.video_id == "origAAAAAAA"
    assert [item.video_id for item in store.state.queue] == [
        restored.video_id,
        third.video_id,
    ]
    assert store.state.queue[0].singer == "Jordan"
    # Duplicate checks still apply to the restore path.
    with pytest.raises(DuplicateSongError):
        store.add_song(song("origBBBBBBB"), index=0)


def test_restore_without_now_playing_promotes_the_song(tmp_path):
    store = new_store(tmp_path)
    item = store.add_song(song("origAAAAAAA"), index=3)
    assert store.state.now_playing is not None
    assert store.state.now_playing.id == item.id


def test_request_ownership_survives_reload_without_entering_state(tmp_path):
    store = RoomStore(tmp_path / "state.json", room_code="ABCD")
    first = store.add_song(song("origAAAAAAA"), added_by="device-1")
    second = store.add_song(song("origBBBBBBB"), added_by="device-2")
    assert "device-1" not in (tmp_path / "state.json").read_text(encoding="utf-8")
    owners_file = tmp_path / "state.owners.json"
    assert owners_file.exists()

    reloaded = RoomStore(tmp_path / "state.json")
    assert reloaded.owner_of(first.id) == "device-1"
    assert reloaded.owner_of(second.id) == "device-2"

    reloaded.remove_queued(second.id)
    reloaded.advance()
    again = RoomStore(tmp_path / "state.json")
    assert again.owner_of(second.id) == ""
    # The advanced song is on the Back replay stack and keeps its requester's ownership.
    assert again.owner_of(first.id) == "device-1"
    assert json.loads(owners_file.read_text(encoding="utf-8")) == {first.id: "device-1"}


def test_previous_keeps_request_ownership_for_the_restored_and_interrupted_songs(tmp_path):
    ids = iter(["song-1", "song-2"])
    store = ready_store(tmp_path, ids)
    a = store.add_song(song("origAAAAAAA"), singer="Alex", added_by="d1")
    b = store.add_song(song("origBBBBBBB", title="Other"), singer="Jordan", added_by="d2")
    mark_ready(store, a.id)
    mark_ready(store, b.id)
    store.advance()  # b playing, a on the replay stack
    assert store.owner_of(b.id) == "d2"
    restored = store.previous()
    assert restored is not None and restored.id == a.id
    assert store.owner_of(a.id) == "d1"
    # The interrupted song returns to Up next and keeps its requester too.
    assert store.state.queue[0].id == b.id
    assert store.owner_of(b.id) == "d2"
    reloaded = RoomStore(tmp_path / "state.json")
    assert reloaded.owner_of(a.id) == "d1"
    assert reloaded.owner_of(b.id) == "d2"


def test_state_revision_increments_on_every_save_and_persists(tmp_path):
    store = RoomStore(tmp_path / "state.json", room_code="ABCD")
    assert store.state.revision == 0
    store.add_song(song("origAAAAAAA"))
    assert store.state.revision == 1
    second = store.add_song(song("origBBBBBBB"))
    assert store.state.revision == 2
    store.remove_queued(second.id)
    assert store.state.revision == 3

    reloaded = RoomStore(tmp_path / "state.json")
    assert reloaded.state.revision == 3
    reloaded.advance()
    assert reloaded.state.revision == 4


def ready_store(tmp_path, ids):
    store = RoomStore(
        tmp_path / "state.json",
        room_code="ABCD",
        id_factory=lambda: next(ids),
    )
    return store


def mark_ready(store, item_id, title="hello", **extra):
    changes = {
        "phase": Phase.READY,
        "tier": Tier.VOCAL_SYNCED,
        "playback": Playback.ORIGINAL,
        "lyrics": LyricsDoc(
            source="test",
            synced=True,
            lines=[LyricLine(start_sec=1.0, text=title)],
        ),
        "prep_version": 13,
    }
    changes.update(extra)
    return store.update_song(item_id, **changes)


def test_previous_replays_ready_snapshots_and_returns_interrupted_songs_to_the_queue(tmp_path):
    ids = iter(["song-1", "song-2", "song-3"])
    store = ready_store(tmp_path, ids)
    a = store.add_song(song("origAAAAAAA", title="Creep"), singer="Alex", added_by="d1")
    b = store.add_song(song("origBBBBBBB", title="Other"), singer="Jordan", added_by="d2")
    c = store.add_song(song("origCCCCCCC", title="Third"), singer="Sam")
    mark_ready(store, a.id, "a line")
    mark_ready(store, b.id, "b line")
    store.advance()  # b playing, a remembered
    mark_ready(store, b.id, "b line")
    store.advance()  # c playing, played = [b, a]
    assert [entry.video_id for entry in store.state.history] == ["origBBBBBBB", "origAAAAAAA"]

    restored = store.previous()
    assert restored is not None and restored.id == b.id
    assert store.state.now_playing.id == b.id
    assert store.state.now_playing.phase is Phase.READY
    assert store.state.now_playing.lyrics.lines[0].text == "b line"
    assert store.state.now_playing.singer == "Jordan"
    assert [item.video_id for item in store.state.queue] == ["origCCCCCCC"]
    assert store.state.queue[0].singer == "Sam"
    assert [song.video_id for song in store.state.played] == ["origAAAAAAA"]
    # The replaying song is no longer "Recently sang".
    assert [entry.video_id for entry in store.state.history] == ["origAAAAAAA"]

    older = store.previous()
    assert older is not None and older.id == a.id
    assert store.state.now_playing.lyrics.lines[0].text == "a line"
    assert [item.video_id for item in store.state.queue] == ["origBBBBBBB", "origCCCCCCC"]
    assert store.state.played == []
    assert store.state.history == []

    assert store.previous() is None
    assert store.state.now_playing.id == a.id
    assert [item.video_id for item in store.state.queue] == ["origBBBBBBB", "origCCCCCCC"]


def test_previous_without_a_played_song_keeps_the_room_unchanged(tmp_path):
    store = new_store(tmp_path)
    a = store.add_song(song("origAAAAAAA"))
    assert store.previous() is None
    assert store.state.now_playing.id == a.id
    assert store.state.queue == []
    assert store.state.played == []


def test_previous_keeps_a_backed_up_choice_and_drops_a_waiting_duplicate(tmp_path):
    ids = iter(["song-1", "song-2", "song-3"])
    store = ready_store(tmp_path, ids)
    a = store.add_song(song("origAAAAAAA"))
    b = store.add_song(song("origBBBBBBB", title="Other"))
    mark_ready(
        store,
        a.id,
        backing={
            "playback": "generated",
            "tier": "instrumental_generated",
            "instrumental_audio": "/media/backing/origAAAAAAA.mp3",
        },
    )
    store.advance()  # b playing, a in played
    # Queueing the played song again while it waits in the replay stack.
    again = store.add_song(song("origAAAAAAA"), singer="Maya")
    restored = store.previous()
    assert restored is not None and restored.id == a.id
    assert restored.backing is not None
    assert restored.backing.instrumental_audio == "/media/backing/origAAAAAAA.mp3"
    assert [item.video_id for item in store.state.queue] == ["origBBBBBBB"]
    assert again.id not in [item.id for item in store.state.queue]
    # The duplicate check still sees the restored song as active.
    with pytest.raises(DuplicateSongError):
        store.add_song(song("origAAAAAAA"))


def test_played_stack_survives_a_reload_and_resets_stale_snapshots(tmp_path):
    ids = iter(["song-1", "song-2"])
    store = ready_store(tmp_path, ids)
    a = store.add_song(song("origAAAAAAA"))
    store.add_song(song("origBBBBBBB", title="Other"))
    mark_ready(store, a.id)
    store.advance()
    reloaded = RoomStore(tmp_path / "state.json")
    assert [song.id for song in reloaded.state.played] == [a.id]
    assert reloaded.state.played[0].phase is Phase.READY
    reloaded.reset_in_progress(14)
    assert reloaded.state.played[0].phase is Phase.QUEUED
    assert reloaded.state.played[0].prep_version is None


def test_played_stack_dedupes_and_is_bounded(tmp_path):
    store = RoomStore(tmp_path / "state.json", room_code="ABCD")
    for index in range(15):
        video_id = f"vid{index:08d}"[:11]
        store.add_song(song(video_id, title=f"Song {index}"))
        store.advance()
    assert len(store.state.played) == 12
    assert store.state.played[0].title == "Song 14"
    assert store.state.played[-1].title == "Song 3"
    # No duplicate snapshot ids.
    ids = [item.id for item in store.state.played]
    assert len(ids) == len(set(ids))
