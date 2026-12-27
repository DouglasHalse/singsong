import pytest

from singsong.youtube import (
    YouTubeError,
    YouTubeGateway,
    _entry_to_result,
    caption_word_count,
)


class YDLFactory:
    def __init__(self, *, entries=None, fail=False, write_path=None):
        self.entries = entries or []
        self.fail = fail
        self.write_path = write_path
        self.opts = []
        self.urls = []

    def __call__(self, opts):
        self.opts.append(opts)
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def extract_info(self, url, download=False):
        self.urls.append(url)
        if self.fail:
            raise RuntimeError("blocked")
        if download and self.write_path:
            self.write_path.write_bytes(b"fake audio")
        return {"entries": self.entries}


def test_entry_to_result_normalizes_fields():
    result = _entry_to_result(
        {
            "id": "origAAAAAAA",
            "title": "Creep",
            "duration": 239.4,
            "channel": "Radiohead",
        }
    )
    assert result is not None
    assert result.video_id == "origAAAAAAA"
    assert result.duration_sec == 239
    assert result.channel == "Radiohead"
    assert result.thumbnail_url == "https://i.ytimg.com/vi/origAAAAAAA/mqdefault.jpg"
    assert result.view_count == 0


def test_entry_to_result_keeps_view_count():
    result = _entry_to_result(
        {
            "id": "origAAAAAAA",
            "title": "Creep",
            "duration": 239.4,
            "channel": "Radiohead",
            "view_count": 246311,
        }
    )
    assert result is not None and result.view_count == 246311


def test_entry_to_result_collects_identity_metadata():
    description = "x" * 500
    result = _entry_to_result(
        {
            "id": "origAAAAAAA",
            "title": "Creep (Instrumental)",
            "duration": 239,
            "channel": "Radiohead - Topic",
            "channel_id": "UC1234567890",
            "channel_is_verified": True,
            "description": description,
        }
    )
    assert result is not None
    assert result.channel_id == "UC1234567890"
    assert result.channel_is_verified is True
    assert len(result.description) == 200
    assert result.description == description[:200]


def test_entry_to_result_defaults_identity_metadata_when_absent():
    result = _entry_to_result({"id": "origAAAAAAA", "title": "Creep", "duration": 239, "channel": "Radiohead"})
    assert result is not None
    assert result.channel_id == ""
    assert result.channel_is_verified is False
    assert result.description == ""


def test_caption_word_count_ignores_music_tags_and_speaker_markers():
    payload = (
        '{"events":[{"segs":[{"utf8":"[music] >> Wind me up, put me down"},'
        '{"utf8":" [applause] >> sooner than you know"}]}]}'
    )
    assert caption_word_count(payload, "json3") == 10


def test_has_sung_vocals_detects_asr_lyrics(tmp_path, monkeypatch):
    class InfoFactory(YDLFactory):
        def extract_info(self, url, download=False):
            return {"automatic_captions": {"en": [{"ext": "json3", "url": "https://example.test/c.json3"}]}}

    class Response:
        text = '{"events":[{"segs":[{"utf8":"wind me up put me down start me off and watch me go I will be running circles around you sooner than you know"}]}]}'

        def raise_for_status(self):
            return None

    monkeypatch.setattr("singsong.youtube.httpx.get", lambda *args, **kwargs: Response())
    gateway = YouTubeGateway(tmp_path, ydl_factory=InfoFactory())
    assert gateway.has_sung_vocals("XOB0r6n_rEg") is True


def test_has_sung_vocals_returns_false_without_captions(tmp_path):
    class InfoFactory(YDLFactory):
        def extract_info(self, url, download=False):
            return {"automatic_captions": {}}

    gateway = YouTubeGateway(tmp_path, ydl_factory=InfoFactory())
    assert gateway.has_sung_vocals("6P83Ignwdck") is False


@pytest.mark.parametrize(
    "entry",
    [
        {"id": "origAAAAAAA", "title": "No duration"},
        {"id": "origAAAAAAA", "title": "Too short", "duration": 12},
        {"id": "origAAAAAAA", "title": "Live", "duration": 239, "live_status": "is_live"},
        {"id": "short", "title": "Bad id", "duration": 239},
        {"title": "No id", "duration": 239},
    ],
)
def test_entry_to_result_rejects_unusable_entries(entry):
    assert _entry_to_result(entry) is None


def test_search_uses_flat_ytsearch(tmp_path):
    entries = [{"id": "origAAAAAAA", "title": "Creep", "duration": 239, "channel": "Radiohead"}]
    factory = YDLFactory(entries=entries)
    gateway = YouTubeGateway(tmp_path, ydl_factory=factory)
    results = gateway.search("Creep", 3)
    assert [r.video_id for r in results] == ["origAAAAAAA"]
    assert factory.urls == ["ytsearch3:Creep"]
    assert factory.opts[0]["extract_flat"] == "in_playlist"
    assert factory.opts[0]["skip_download"] is True


def test_fetch_audio_returns_cached_file_without_download(tmp_path):
    cached = tmp_path / "origAAAAAAA.webm"
    cached.write_bytes(b"cached")
    factory = YDLFactory()
    gateway = YouTubeGateway(tmp_path, ydl_factory=factory)
    assert gateway.fetch_audio("origAAAAAAA") == cached
    assert factory.opts == [] and factory.urls == []


def test_fetch_audio_downloads_bestaudio(tmp_path):
    target = tmp_path / "instBBBBBBB.m4a"
    factory = YDLFactory(write_path=target)
    gateway = YouTubeGateway(tmp_path, ydl_factory=factory)
    found = gateway.fetch_audio("instBBBBBBB")
    assert found == target
    assert factory.opts[0]["format"] == "bestaudio/best"
    assert "instBBBBBBB" in factory.urls[0]


def test_search_failure_is_wrapped(tmp_path):
    gateway = YouTubeGateway(tmp_path, ydl_factory=YDLFactory(fail=True))
    with pytest.raises(YouTubeError):
        gateway.search("anything", 3)


def test_base_opts_use_bundled_quickjs_runtime_when_configured(tmp_path, monkeypatch):
    monkeypatch.setenv("SINGSONG_JS_RUNTIME_PATH", "/opt/singsong/jsrt/qjs")
    factory = YDLFactory(entries=[])
    gateway = YouTubeGateway(tmp_path, ydl_factory=factory)
    gateway.search("Creep", 1)
    assert factory.opts[0]["js_runtimes"] == {
        "quickjs": {"path": "/opt/singsong/jsrt/qjs"},
        "deno": {},
        "node": {},
    }


def test_base_opts_fall_back_to_system_js_runtimes(tmp_path, monkeypatch):
    monkeypatch.delenv("SINGSONG_JS_RUNTIME_PATH", raising=False)
    factory = YDLFactory(entries=[])
    gateway = YouTubeGateway(tmp_path, ydl_factory=factory)
    gateway.search("Creep", 1)
    assert factory.opts[0]["js_runtimes"] == {"deno": {}, "node": {}}


class FlakyDownloadFactory(YDLFactory):
    def __init__(self, *, failures, write_path):
        super().__init__(write_path=write_path)
        self.failures = failures

    def extract_info(self, url, download=False):
        self.urls.append(url)
        if self.failures > 0:
            self.failures -= 1
            raise RuntimeError("unable to download video data: HTTP Error 403: Forbidden")
        if download and self.write_path:
            self.write_path.write_bytes(b"fake audio")
        return {"entries": self.entries}


def test_fetch_audio_retries_a_transient_download_failure(tmp_path, monkeypatch):
    import singsong.youtube as youtube_module

    monkeypatch.setattr(youtube_module, "AUDIO_RETRY_DELAY_SEC", 0.0)
    target = tmp_path / "flakyAAAAAA.m4a"
    factory = FlakyDownloadFactory(failures=1, write_path=target)
    gateway = YouTubeGateway(tmp_path, ydl_factory=factory)
    assert gateway.fetch_audio("flakyAAAAAA") == target
    assert len(factory.urls) == 2


def test_fetch_audio_gives_up_after_the_configured_attempts(tmp_path, monkeypatch):
    import singsong.youtube as youtube_module

    monkeypatch.setattr(youtube_module, "AUDIO_RETRY_DELAY_SEC", 0.0)
    factory = FlakyDownloadFactory(failures=5, write_path=tmp_path / "never.webm")
    gateway = YouTubeGateway(tmp_path, ydl_factory=factory)
    with pytest.raises(YouTubeError, match="Audio download failed for flakyAAAAAA"):
        gateway.fetch_audio("flakyAAAAAA")
    assert len(factory.urls) == youtube_module.AUDIO_DOWNLOAD_ATTEMPTS
