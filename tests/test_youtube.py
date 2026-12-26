import pytest

from singsong.youtube import YouTubeError, YouTubeGateway, _entry_to_result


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
